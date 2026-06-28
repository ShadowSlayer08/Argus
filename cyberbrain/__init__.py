"""cyberbrain — the portable local-LLM brain + retrieval kit for cyber tools.

ONE local-only, fail-soft inference client (Ollama) plus the vector/RAG
primitives, lifted out of TRINETRA so any sibling project drops it in:

    from cyberbrain import cyber, brain, VectorStore, retrieve, answer

    cyber().judge(prompt)            # task-routed inference over the local fleet
    vec = cyber().embed(text)        # embeddings
    store = VectorStore(conn)        # generic cosine store
    hits = retrieve(store, vec)      # top-k nearest
    txt  = answer(brain(), q, docs)  # grounded, citation-required answer

Config is data (INV #1): defaults live in a project's config/llm.yaml; point a
sibling project at its own file with the CYBERBRAIN_CONFIG env var. Stays local
(INV #7) and never crashes the caller (INV #3) — both enforced in brain.py.
"""
from .brain import (  # noqa: F401
    LLM, CyberBrain, cyber, brain, load_config, assert_local, LOCAL_HOSTS,
)
from .vectors import cosine, dot, norm, unit, VectorStore, retrieve  # noqa: F401
from .rag import answer, grounded_prompt, REFUSAL  # noqa: F401

__all__ = [
    "LLM", "CyberBrain", "cyber", "brain", "load_config", "assert_local",
    "LOCAL_HOSTS", "cosine", "dot", "norm", "unit", "VectorStore", "retrieve",
    "answer", "grounded_prompt", "REFUSAL",
]
