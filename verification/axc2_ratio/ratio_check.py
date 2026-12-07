"""A x C2 ratio check (usage: python ratio_check.py [nmin nmax], default 4 23).

For every combo X = [2,1] u A at degree n, compare with A
at degree n-2.

Unlabelled ratio  R  = classes(X) / classes(A)
Labelled ratio    RL = (c+1) * L(X) / (C(n,2) * L(A)),   c = #[2,1] blocks of A

Exact facts used as hard checks (G runs over labelled subgroups with combo A,
r(G) = rank of G/[G,G]G^2):
  * (c+1) L(X) = C(n,2) * sum_G 2^r(G)  [remove any one of the c+1 C2-orbits of
    H; H <-> subdirect subgroups of G x C2 = 1 + (2^r - 1) of them]
    => RL = mean of 2^r(G), and (c+1) L(X) must be divisible by C(n,2).
  * G maps onto every block group T_i, so r(G) >= r(T_i):  RL >= 2^max r(T_i).
  * G -> G x C2 is injective on classes: R >= 1.
  * For (2,1)-free A, each class G gives 1 + #(N-orbits on index-2 subgroups),
    so R == 1  <=>  no G has an index-2 subgroup  <=>  RL == 1, and if some
    block has a C2 quotient then every G does: R >= 2.
"""
import csv, gzip, sys, math
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
CSV = HERE.parent.parent / "combo_class_counts_s2_s23.csv.gz"
NMIN, NMAX = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (4, 23)
NS = range(NMIN, NMAX + 1)

# tg_c2rank.txt: "d t r |T|" per transitive group T = TransitiveGroup(d, t),
# r = number of even abelian invariants = rank of T/[T,T]T^2 (from tg_c2rank.g).
rk, order = {}, {}
for l in open(HERE / "tg_c2rank.txt"):
    d, t, r, o = map(int, l.split())
    rk[(d, t)] = r
    order[(d, t)] = o

def blocks(c):
    return tuple(tuple(map(int, b.strip("[]").split(","))) for b in c.split("_"))

tbl = {}
with gzip.open(CSV, "rt", newline="") as f:
    for r in csv.DictReader(f):
        tbl[blocks(r["combo"])] = (int(r["n"]), int(r["classes"]), int(r["labelled_sum"]))

is2 = lambda x: x & (x - 1) == 0
rows = []
fails = []
for X, (n, k, L) in tbl.items():
    if n not in NS or (2, 1) not in X:
        continue
    Xl = list(X); Xl.remove((2, 1)); A = tuple(Xl)
    if not A:
        continue
    if A not in tbl:
        fails.append((n, X, "A missing")); continue
    m, kA, LA = tbl[A]
    c = A.count((2, 1))
    num, den = (c + 1) * L, math.comb(n, 2) * LA
    R = Fraction(k, kA)
    RL = Fraction(num, den)
    maxr = max(rk[b] for b in A)
    free = c == 0
    two = all(is2(order[b]) for b in A)
    rec = dict(n=n, X=X, A=A, k=k, kA=kA, R=R, RL=RL, maxr=maxr, free=free, two=two, c=c)
    rows.append(rec)
    bad = []
    if num % math.comb(n, 2):
        bad.append("(c+1)L(X) not divisible by C(n,2)")
    if RL < 2 ** maxr:
        bad.append(f"RL={float(RL):.4f} < 2^maxr={2**maxr}")
    if R < 1:
        bad.append("R < 1")
    if free:
        if (R == 1) != (RL == 1):
            bad.append(f"R==1 xor RL==1 (R={R}, RL={float(RL)})")
        if maxr >= 1 and R < 2:
            bad.append(f"block has C2 quotient but R={float(R):.4f} < 2")
    if bad:
        fails.append((n, X, "; ".join(bad)))

def s(c): return "_".join(f"[{d},{t}]" for d, t in c)

print(f"checked {len(rows)} combos X = [2,1] u A, n in {NS.start}..{NS.stop-1}")
print(f"HARD-CHECK FAILURES: {len(fails)}")
for f in fails[:50]:
    print("  FAIL", f[0], s(f[1]), f[2])

for n in NS:
    R = [r for r in rows if r["n"] == n]
    if not R:
        continue
    fr = [r for r in R if r["free"]]
    print(f"\n=== n={n}: {len(R)} combos ({len(fr)} with (2,1)-free A) ===")
    groups = defaultdict(list)
    for r in fr:
        key = ("no C2-quot block" if r["maxr"] == 0 else f"max block r={min(r['maxr'],3)}{'+' if r['maxr']>=3 else ''}") + \
              (" / 2-group A" if r["two"] else "")
        groups[key].append(float(r["R"]))
    for key in sorted(groups):
        v = sorted(groups[key])
        print(f"  {key:32s} n={len(v):6d} min={v[0]:8.3f} med={v[len(v)//2]:8.3f} max={v[-1]:10.3f}")
    ones = [r for r in fr if r["R"] == 1]
    lt2 = [r for r in fr if 1 < r["R"] < 2]
    print(f"  R == 1: {len(ones)} (all blocks C2-quotient-free: {all(r['maxr']==0 for r in ones)})")
    print(f"  1 < R < 2: {len(lt2)} (all blocks C2-quotient-free: {all(r['maxr']==0 for r in lt2)})")
    for r in sorted(lt2, key=lambda r: r["R"]):
        print(f"     R={float(r['R']):.4f} RL={float(r['RL']):.4f} A={s(r['A'])} ({r['kA']} cls)")
    print("  highest R (all X):")
    for r in sorted(R, key=lambda r: -r["R"])[:12]:
        print(f"     R={float(r['R']):9.3f} RL={float(r['RL']):9.3f} 2grp={r['two']!s:5} c={r['c']} maxr={r['maxr']} A={s(r['A'])} ({r['kA']}->{r['k']})")
    print("  highest R with A NOT a 2-group:")
    for r in sorted([r for r in R if not r["two"]], key=lambda r: -r["R"])[:8]:
        print(f"     R={float(r['R']):9.3f} RL={float(r['RL']):9.3f} c={r['c']} maxr={r['maxr']} A={s(r['A'])} ({r['kA']}->{r['k']})")
