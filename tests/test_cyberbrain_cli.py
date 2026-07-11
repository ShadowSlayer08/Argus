"""cyberbrain standalone CLI — wiring + handlers over a mocked (no-network) brain."""
import pytest

from cyberbrain import cli
from cyberbrain.rag import REFUSAL
from tests.conftest import FakeLLM


_ARGVS = [["models"], ["health"], ["gen", "hi"], ["ask", "q"],
          ["embed", "x"], ["similar", "q", "--file", "f.txt"]]


@pytest.mark.parametrize("argv", _ARGVS, ids=[a[0] for a in _ARGVS])
def test_subcommand_parses_and_binds_handler(argv):
    ns = cli.build_parser().parse_args(argv)
    assert callable(getattr(ns, "func", None))


def test_unknown_command_rejected():
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["definitely-not-a-command"])


class _Down:
    """A brain that is unreachable — everything fails soft to None."""
    host = "http://127.0.0.1:11434"
    model = "m"
    embed_model = "e"

    def models(self):
        return None

    def generate(self, *a, **k):
        return None

    def embed(self, *a, **k):
        return None


def _patch(monkeypatch, fake):
    monkeypatch.setattr(cli, "_make_brain", lambda args: fake)


def test_models_lists(monkeypatch, capsys):
    _patch(monkeypatch, FakeLLM(model="reason-27b", embed_model="bge-m3"))
    assert cli.main(["models"]) == 0
    out = capsys.readouterr().out
    assert "reason-27b" in out and "bge-m3" in out


def test_models_unreachable_exits_nonzero(monkeypatch, capsys):
    _patch(monkeypatch, _Down())
    assert cli.main(["models"]) == 1
    assert "unreachable" in capsys.readouterr().out


def test_health_up_and_down(monkeypatch, capsys):
    _patch(monkeypatch, FakeLLM())
    assert cli.main(["health"]) == 0
    assert "UP" in capsys.readouterr().out
    _patch(monkeypatch, _Down())
    assert cli.main(["health"]) == 1
    assert "DOWN" in capsys.readouterr().out


def test_gen_prints_response(monkeypatch, capsys):
    _patch(monkeypatch, FakeLLM(gen=lambda p: "T1566 is phishing."))
    assert cli.main(["gen", "explain T1566"]) == 0
    assert "T1566 is phishing." in capsys.readouterr().out


def test_gen_unreachable(monkeypatch, capsys):
    _patch(monkeypatch, _Down())
    assert cli.main(["gen", "x"]) == 1
    assert "no response" in capsys.readouterr().out


def test_ask_grounds_on_passages(monkeypatch, capsys, tmp_path):
    seen = {}

    def _gen(prompt):
        seen["prompt"] = prompt
        return "India was targeted [1]."

    _patch(monkeypatch, FakeLLM(gen=_gen))
    f = tmp_path / "p.txt"
    f.write_text("India suffered an intrusion.\nChina denied involvement.\n", encoding="utf-8")
    assert cli.main(["ask", "who was targeted?", "--file", str(f)]) == 0
    assert "India was targeted [1]." in capsys.readouterr().out
    # the grounded prompt wrapped the passages as untrusted data + numbered them
    assert "<data>" in seen["prompt"] and "[1] India suffered an intrusion." in seen["prompt"]


def test_ask_without_passages_refuses_without_calling_brain(monkeypatch, capsys):
    calls = []
    _patch(monkeypatch, FakeLLM(gen=lambda p: calls.append(p) or "nope"))
    assert cli.main(["ask", "anything?"]) == 0
    assert REFUSAL in capsys.readouterr().out
    assert calls == []                                   # no passages -> brain never invoked


def test_embed_prints_dim_and_preview(monkeypatch, capsys):
    _patch(monkeypatch, FakeLLM(embed=lambda t: [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]))
    assert cli.main(["embed", "hello"]) == 0
    out = capsys.readouterr().out
    assert "dim=9" in out and "0.1000" in out and "…" in out    # preview truncates at 8


def test_embed_full_dumps_json(monkeypatch, capsys):
    _patch(monkeypatch, FakeLLM(embed=lambda t: [1.0, 2.0]))
    assert cli.main(["embed", "hi", "--full"]) == 0
    assert "[1.0, 2.0]" in capsys.readouterr().out


def test_embed_unreachable(monkeypatch, capsys):
    _patch(monkeypatch, _Down())
    assert cli.main(["embed", "x"]) == 1
    assert "no embedding" in capsys.readouterr().out


def test_similar_ranks_by_cosine(monkeypatch, capsys, tmp_path):
    vecs = {
        "credential phishing": [1.0, 0.0, 0.0],
        "phishing email lure": [0.9, 0.1, 0.0],       # closest to query
        "credential theft rat": [0.8, 0.0, 0.1],      # second
        "rupee macro news": [0.0, 1.0, 0.0],          # orthogonal
    }
    _patch(monkeypatch, FakeLLM(embed=lambda t: vecs[t]))
    f = tmp_path / "c.txt"
    f.write_text("phishing email lure\ncredential theft rat\nrupee macro news\n", encoding="utf-8")
    assert cli.main(["similar", "credential phishing", "--file", str(f), "-k", "2"]) == 0
    lines = [ln for ln in capsys.readouterr().out.splitlines() if ln.strip()]
    ranked = [ln.split(None, 1)[1] for ln in lines[1:]]   # drop the "top N …" header
    assert ranked == ["phishing email lure", "credential theft rat"]   # orthogonal one excluded by k
