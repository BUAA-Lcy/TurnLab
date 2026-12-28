"""Small utilities shared by the experiment harness. Durations use milliseconds."""
import json
import math
import os
import tempfile
from pathlib import Path


def quantile(xs, q):
    """Nearest-rank quantile for a nonempty finite sequence."""
    if not 0 < q <= 1:
        raise ValueError("q must be in (0, 1]")
    a = sorted(xs)
    if not a:
        raise ValueError("empty sample")
    return a[math.ceil(q * len(a)) - 1]


def write_text(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Never leave half a file if an interrupted run is read in another window.
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def save(path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))

