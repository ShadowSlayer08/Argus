"""The local-LLM "brain" — shared inference client for every cyber tool.

ONE place that talks to a local model (Ollama). TRINETRA's enrich/judge layers
use it, and any sibling cyber tool can `from cyberbrain import brain` and get
the same configured, local-only, fail-soft client.

Design rules:
  * STAY LOCAL (INV #7): refuses any non-localhost host AND never follows an
    HTTP redirect (a redirect could push a request off-box). Nothing leaves it.
  * NEVER CRASH (INV #3 spirit): every call is fail-soft — on any network/parse
    error it logs and returns None/[]; callers degrade, they don't blow up.
  * CONFIG IS DATA (INV #1): all defaults live in config/llm.yaml; point a
    sibling project at its own file via the CYBERBRAIN_CONFIG env var.
  * stdlib only — urllib, json. No `requests`, no `ollama` package.

Switching models (the "which brain" question):
  * GROUP LEVEL  — change `model:` in config/llm.yaml; every tool follows.
  * PER PROJECT  — define a block under `profiles:` and call LLM(profile="name")
                   / brain(profile="name"); or just override per call with
                   LLM(model="...") or generate(..., model="...").

Capabilities (an actual brain, not just a text box):
    generate()  - completion (optional system preamble, optional JSON mode)
    json()      - generate + parse a JSON object (with salvage)
    chat()      - multi-turn /api/chat with roles
    embed()     - vector for clustering / correlation (best-effort)
    health()/models() - liveness + inventory
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

import yaml

# Portable config: a sibling project sets CYBERBRAIN_CONFIG=/path/to/llm.yaml;
# otherwise default to the config/ dir next to this package (TRINETRA's layout).
_DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "llm.yaml"
_CONFIG_PATH = Path(os.environ["CYBERBRAIN_CONFIG"]) if os.environ.get("CYBERBRAIN_CONFIG") else _DEFAULT_CONFIG_PATH
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

_DEFAULTS = {
    "host": "http://127.0.0.1:11434",
    "model": "hauhaucs-cybersec-27b:latest",
    "embed_model": "hauhaucs-cybersec-27b:latest",
    "think": False,
    "options": {"temperature": 0},
    "budgets": {"default": 256},
    "timeouts": {"default": 180, "embed": 60},
    "retries": 1,
    "profiles": {},
}


def load_config(path: Path = _CONFIG_PATH) -> dict:
    cfg = {k: (dict(v) if isinstance(v, dict) else v) for k, v in _DEFAULTS.items()}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            user = yaml.safe_load(fh) or {}
        for k, v in user.items():                       # shallow + one nested level
            cfg[k] = {**cfg.get(k, {}), **v} if isinstance(v, dict) and isinstance(cfg.get(k), dict) else v
    except FileNotFoundError:
        pass
    except yaml.YAMLError as exc:
        print(f"  [llm] bad config/llm.yaml ({exc}); using defaults")
    return cfg


def assert_local(host: str):
    """INV #7: refuse any non-local (or unparseable) host. Raises ValueError."""
    name = (urlparse(host).hostname or "").lower()
    if not name:
        raise ValueError(
            f"LLM host {host!r} has no parseable hostname - need a local URL "
            f"like http://127.0.0.1:11434")
    if name not in LOCAL_HOSTS:
        raise ValueError(f"refusing non-local LLM host {name!r} - the brain stays on-box")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """INV #7: a (compromised/odd) local responder must not redirect us off-box."""
    def redirect_request(self, *args, **kwargs):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


class LLM:
    """A configured, local-only, fail-soft handle to a local model."""

    def __init__(self, *, host: str | None = None, model: str | None = None,
                 options: dict | None = None, think: bool | None = None,
                 profile: str | None = None, config: dict | None = None):
        cfg = config or load_config()
        prof = (cfg.get("profiles") or {}).get(profile, {}) if profile else {}
        if profile and not prof:
            print(f"  [llm] unknown profile {profile!r}; using base config")

        def pick(key, fallback):
            return prof.get(key, cfg.get(key, fallback))

        self.profile = profile
        self.host = (host or pick("host", _DEFAULTS["host"])).rstrip("/")
        assert_local(self.host)                          # fail fast on a bad host
        self.model = model or pick("model", _DEFAULTS["model"])
        self.embed_model = pick("embed_model", self.model)
        self.think = pick("think", False) if think is None else think
        self.options = {**cfg.get("options", {}), **prof.get("options", {}), **(options or {})}
        self.budgets = {**cfg.get("budgets", {}), **prof.get("budgets", {})}
        self.timeouts = {**cfg.get("timeouts", {}), **prof.get("timeouts", {})}
        self.retries = max(0, int(pick("retries", 1)))

    # --- low-level transport (the only place that does HTTP) ---------------
    def _post(self, path: str, payload: dict, timeout: int) -> dict | None:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.host + path, data=data,
            headers={"Content-Type": "application/json"}, method="POST")
        last = None
        for attempt in range(self.retries + 1):
            try:
                with _OPENER.open(req, timeout=timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except (urllib.error.URLError, TimeoutError, ConnectionError,
                    json.JSONDecodeError, OSError) as exc:
                last = exc
                code = getattr(exc, "code", None)        # HTTPError carries .code
                if isinstance(code, int) and 400 <= code < 500:
                    break                                # deterministic client error: don't retry
                if attempt < self.retries:
                    time.sleep(0.4 * (attempt + 1))
        print(f"  [llm-skip] {path}: {type(last).__name__}: {last}")
        return None

    def _budget(self, task: str, override: int | None) -> int:
        if override is not None:
            return override
        return self.budgets.get(task, self.budgets.get("default", 256))

    def _timeout(self, task: str, override: int | None) -> int:
        if override is not None:
            return override
        return self.timeouts.get(task, self.timeouts.get("default", 180))

    # --- completion --------------------------------------------------------
    def generate(self, prompt: str, *, system: str | None = None, task: str = "default",
                 num_predict: int | None = None, temperature: float | None = None,
                 as_json: bool = False, model: str | None = None, images: list[str] | None = None,
                 timeout: int | None = None) -> str | None:
        """One completion. Returns text, or None on any failure (never raises).

        `images` = list of base64-encoded images for a multimodal model (OSINT
        screenshots, satellite/map imagery, scanned docs). Ignored if None.
        """
        opts = dict(self.options)
        opts["num_predict"] = self._budget(task, num_predict)
        if temperature is not None:
            opts["temperature"] = temperature
        payload = {"model": model or self.model, "prompt": prompt, "stream": False, "options": opts}
        if self.think is not None:          # omit for non-reasoner models (they error on it)
            payload["think"] = self.think
        if system:
            payload["system"] = system
        if images:
            payload["images"] = images
        if as_json:
            payload["format"] = "json"
        body = self._post("/api/generate", payload, self._timeout(task, timeout))
        if body is None:
            return None
        return (body.get("response") or "").strip()

    def json(self, prompt: str, **kw) -> dict | None:
        """generate() in JSON mode, parsed to a dict (salvages stray prose)."""
        return _parse_json(self.generate(prompt, as_json=True, **kw))

    # --- chat --------------------------------------------------------------
    def chat(self, messages: list[dict], *, task: str = "default", model: str | None = None,
             num_predict: int | None = None, as_json: bool = False,
             timeout: int | None = None) -> str | None:
        """Multi-turn chat. messages = [{'role':'system'|'user'|'assistant','content':...}]."""
        opts = dict(self.options)
        opts["num_predict"] = self._budget(task, num_predict)
        payload = {"model": model or self.model, "messages": messages, "stream": False, "options": opts}
        if self.think is not None:          # omit for non-reasoner models (they error on it)
            payload["think"] = self.think
        if as_json:
            payload["format"] = "json"
        body = self._post("/api/chat", payload, self._timeout(task, timeout))
        if body is None:
            return None
        return ((body.get("message") or {}).get("content") or "").strip()

    def chat_json(self, messages: list[dict], **kw) -> dict | None:
        return _parse_json(self.chat(messages, as_json=True, **kw))

    # --- embeddings (best-effort; needs an embedding-capable model) --------
    def embed(self, text: str, *, model: str | None = None,
              timeout: int | None = None) -> list[float] | None:
        body = self._post("/api/embeddings",
                          {"model": model or self.embed_model, "prompt": text},
                          self._timeout("embed", timeout))
        if not body:
            return None
        vec = body.get("embedding")
        return vec if isinstance(vec, list) and vec else None

    # --- introspection -----------------------------------------------------
    def models(self) -> list[str] | None:
        """Installed model names, or None if the brain is unreachable."""
        try:
            with _OPENER.open(self.host + "/api/tags", timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return [m["name"] for m in data.get("models", []) if isinstance(m, dict) and "name" in m]
        except (urllib.error.URLError, TimeoutError, ConnectionError,
                json.JSONDecodeError, OSError, TypeError, AttributeError):
            return None

    def health(self) -> bool:
        return self.models() is not None


def _parse_json(txt: str | None) -> dict | None:
    """Parse a JSON object, tolerating ```json fences and stray prose/braces.

    A reasoner can leak text containing '{' before the real object, so a naive
    first-'{'/last-'}' slice fails. Scan from each '{' and return the first
    BALANCED object that decodes.
    """
    if not txt:
        return None
    try:
        obj = json.loads(txt)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    for i, ch in enumerate(txt):
        if ch != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(txt[i:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj
    return None


_BRAIN: LLM | None = None


def brain(**kw) -> LLM:
    """Process-wide default brain (lazy singleton). Pass kwargs to force a fresh one.

    The singleton is read-only after construction, so concurrent reuse across
    threads is safe; pass kwargs (e.g. profile=/model=) to get an independent
    instance instead of the shared default.
    """
    global _BRAIN
    if kw:
        return LLM(**kw)
    if _BRAIN is None:
        _BRAIN = LLM()
    return _BRAIN


# --- the unified router: one "cyber brain", routed by TASK -------------------
# You can't MERGE four different-architecture models into one checkpoint, so the
# "one brain" is orchestration: ask for a capability, the router picks the model.
# Thin layer over LLM/profiles — no duplicated transport. Each task maps to a
# profile in config/llm.yaml (embeddings use embed_model, not a profile).
_TASK_PROFILE = {
    "triage": "fast", "classify": "fast", "tag": "fast",
    "summarize": "reason", "judge": "reason", "chat": "reason",
    "vision": "vision", "judge_alt": "reason-alt",
}


class CyberBrain:
    """Task-routed facade over the local fleet. cyber().judge(...) / .embed(...) / ..."""

    def __init__(self, host: str | None = None):
        self._host = host
        self._cache: dict[str, LLM] = {}

    def llm_for(self, task: str) -> LLM:
        """The LLM the router would use for `task` (profile resolved per config)."""
        profile = _TASK_PROFILE.get(task)
        key = profile or "_default"
        if key not in self._cache:
            self._cache[key] = LLM(host=self._host, profile=profile) if profile else LLM(host=self._host)
        return self._cache[key]

    # vectors — the only task that uses the embedder, not a chat model
    def embed(self, text: str, **kw):
        return self.llm_for("embed").embed(text, **kw)    # "embed" -> default LLM (uses embed_model)

    def triage(self, prompt: str, **kw):
        return self.llm_for("triage").json(prompt, **kw)

    def summarize(self, prompt: str, **kw):
        return self.llm_for("summarize").json(prompt, **kw)

    def judge(self, prompt: str, **kw):
        return self.llm_for("judge").json(prompt, task="judgment", **kw)

    def judge_alt(self, prompt: str, **kw):
        return self.llm_for("judge_alt").json(prompt, task="judgment", **kw)

    def vision(self, prompt: str, images: list[str], **kw):
        return self.llm_for("vision").generate(prompt, images=images, **kw)

    def chat(self, messages: list[dict], **kw):
        return self.llm_for("chat").chat(messages, **kw)

    def available(self) -> list | None:
        return self.llm_for("models").models()            # default LLM, not the fast chat profile

    def has_model(self, needle: str) -> bool:
        return any(needle in m for m in (self.available() or []))


_CYBER: CyberBrain | None = None


def cyber(host: str | None = None) -> CyberBrain:
    """Process-wide task-routed cyber brain (lazy singleton)."""
    global _CYBER
    if host:
        return CyberBrain(host)
    if _CYBER is None:
        _CYBER = CyberBrain()
    return _CYBER
