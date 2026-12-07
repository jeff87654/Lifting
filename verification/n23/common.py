"""Shared paths/helpers for the n = 22 and n = 23 verification scripts.

REPO is the repository root (two levels up).  Per-combo counts come from
the published combo_class_counts_s2_s23.csv.gz.  GAP is the Cygwin build
that ships with GAP 4.15.1 for Windows; set GAP_ROOT to point elsewhere.
"""
import csv
import gzip
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
COUNTS = REPO / "combo_class_counts_s2_s23.csv.gz"
TG_ORDERS = REPO / "database" / "tg_orders.json"
GAP_RUNTIME = Path(os.environ.get("GAP_ROOT", r"C:\Program Files\GAP-4.15.1\runtime"))
GAP_HOME_CYG = "/cygdrive/c/Program Files/GAP-4.15.1/runtime/opt/gap-4.15.1"


def tg_orders():
    """{degree: [order of TransitiveGroup(degree, t) for t = 1..]}"""
    return {int(d): v for d, v in json.load(open(TG_ORDERS)).items()}


def count_rows(n=None):
    """Yield the published per-combo rows (optionally only degree n)."""
    with gzip.open(COUNTS, "rt", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if n is None or int(r["n"]) == n:
                yield r


def blocks(combo):
    """"[2,1]_[4,3]" -> ((2, 1), (4, 3))"""
    return tuple(tuple(map(int, b.strip("[]").split(","))) for b in combo.split("_"))


def combo_str(bl):
    return "_".join(f"[{d},{t}]" for d, t in bl)


def is_pow2(x):
    return x & (x - 1) == 0


def to_cyg(p):
    s = str(p).replace("\\", "/")
    return f"/cygdrive/{s[0].lower()}{s[2:]}" if len(s) > 1 and s[1] == ":" else s
