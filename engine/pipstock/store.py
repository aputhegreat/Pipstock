"""Output storage. The website only reads files from output/; every file
carries generated_at, the sources used and a schema version."""

import json
import math
import os
import tempfile
from datetime import datetime, timezone

from . import path

SCHEMA = 1


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _finite(x):
    """NaN and Infinity are not valid JSON; write them as null."""
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {k: _finite(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_finite(v) for v in x]
    return x


def write(name, payload, sources=None):
    """Atomically write output/<name>.json with a standard envelope."""
    out = path("output")
    target = os.path.join(out, name + ".json")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    doc = _finite({"schema": SCHEMA, "generated_at": now_iso(), "sources": sorted(set(sources or [])), "data": payload})
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(target), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, default=str, allow_nan=False)
    os.replace(tmp, target)
    return doc


def write_if_changed(name, payload, sources=None):
    """write(), but leave the file alone when the data is unchanged (keeps git history small)."""
    p = path("output", name + ".json")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                old = json.load(f).get("data")
            if json.dumps(old, sort_keys=True, default=str) == json.dumps(_finite(json.loads(json.dumps(payload, default=str))), sort_keys=True, default=str):
                return None
        except (OSError, ValueError):
            pass
    return write(name, payload, sources)


def write_private(name, payload):
    """Per-user data (portfolios, reviews). Lives in private/, which git ignores and
    the workflow never publishes. In production use a database with access control."""
    d = path("private")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name + ".json")
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"generated_at": now_iso(), "data": payload}, f, ensure_ascii=False, default=str)
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def read(name, default=None):
    p = path("output", name + ".json")
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f).get("data", default)


def append_history(name, record, keep=None):
    """Append-only JSON-lines log (signals, snapshots) so nothing is edited later. With `keep`, only
    the newest `keep` lines are kept, for logs that would otherwise grow without end."""
    d = path("output", "history")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name + ".jsonl")
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    if keep:
        with open(p, encoding="utf-8") as f:
            lines = f.readlines()
        if len(lines) > keep * 1.1:   # trimmed in steps, not on every write
            with open(p, "w", encoding="utf-8") as f:
                f.writelines(lines[-keep:])


def read_history(name):
    p = path("output", "history", name + ".jsonl")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]
