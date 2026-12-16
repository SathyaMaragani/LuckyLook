"""Picks the tool schemas worth sending with a question (v1.8, off unless settings.TOOL_SELECT): the TOP tools whose
description is closest in meaning to the question (EMBED_MODEL, the one the meaning index uses), plus more_tools. If
none fit, the model calls more_tools and gets them all. If the meaning model can't be reached: all of them.

Why it's off by default: Ollama keeps the start of the prompt (system prompt + tools) cached between questions, so
an unchanging full list costs ~0.3 s a question; a list that changes with each question loses that cache. See
docs/v1.8-report.md, Phase 7."""
import json
import math

import indexer
import registry

TOP = 8
MORE = {"type": "function", "function": {
    "name": "more_tools",
    "description": "Call this when none of the other tools can do what the user asked: you then get all of them.",
    "parameters": {"type": "object", "properties": {}}}}
_vectors = {}  # tool name -> its description's meaning vector, made once


def _tool_vectors():
    missing = [s for s in registry.SCHEMAS if s["function"]["name"] not in _vectors]
    if missing:
        texts = [f"search_document: {s['function']['name'].replace('_', ' ')}: {s['function']['description']}"
                 for s in missing]
        for s, v in zip(missing, indexer.embed(texts)):
            _vectors[s["function"]["name"]] = v
    return _vectors


def pick(question, top=TOP):
    """The schemas to offer: the top closest tools plus more_tools, or all of them if the meaning model fails."""
    try:
        vectors = _tool_vectors()
        q = indexer.embed([f"search_query: {question}"])[0]
    except Exception as e:  # Ollama down, or the meaning model not downloaded: everything, as without this
        print(f"tool select: {e!r}", flush=True)
        return registry.SCHEMAS
    score = {name: sum(a * b for a, b in zip(q, v)) / (math.hypot(*q) * math.hypot(*v) or 1) for name, v in vectors.items()}
    best = sorted(registry.SCHEMAS, key=lambda s: -score[s["function"]["name"]])[:top]
    return best + [MORE]


def size(schemas):
    return len(json.dumps(schemas))
