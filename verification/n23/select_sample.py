"""Pick the stratified n = 23 sample for the brute-force oracle (-> sample.json).

Usage: python select_sample.py --tree <dir containing 23/<partition>/<combo>.g>

The tree is only read for each file's `# engine:` header, which decides the
stratum.  Seeded (random.seed(23)), so it reproduces the published
sample.json from the same tree.
"""
import argparse, json, math, random, re
from collections import defaultdict
from common import HERE, blocks, count_rows, is_pow2, tg_orders


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", required=True)
    a = ap.parse_args()
    TG = tg_orders()
    pool = []
    for r in count_rows(23):
        bl = blocks(r["combo"])
        if len(bl) < 2:
            continue
        P = math.prod(TG[d][t - 1] for d, t in bl)
        pool.append(dict(part=r["partition"], combo=r["combo"], k=int(r["classes"]), P=P, bl=bl,
                         two=all(is_pow2(TG[d][t - 1]) for d, t in bl)))

    def engine(p):
        with open(f"{a.tree}/23/{p['part']}/{p['combo']}.g", "rb") as f:
            h = f.read(2048)
        m = re.search(rb"# engine:\s*(\S+)", h)
        return m.group(1).decode() if m else "2factor/other"

    small = [p for p in pool if 10 <= p["k"] <= 20000 and p["P"] <= (1 << 16 if p["two"] else 150000)]
    for p in small:
        p["eng"] = engine(p)

    def fam(p):
        big2 = sum(1 for d, t in p["bl"] if d >= 4 and is_pow2(TG[d][t - 1]))
        if any(b == (3, 2) for b in p["bl"]) and big2 >= 2:
            return "S3+2grp-cluster"
        nonpow2 = [(d, t) for d, t in p["bl"] if not is_pow2(TG[d][t - 1])]
        if big2 >= 2 and len(nonpow2) == 1 and nonpow2[0][0] % 2 == 1:
            return "odd1+2grp-cluster"
        if p["two"] and big2 >= 2:
            return "2grp-glue:" + p["eng"]
        return "mixed:" + p["eng"]

    strata = defaultdict(list)
    for p in small:
        strata[fam(p)].append(p)
    random.seed(23)
    want = {"S3+2grp-cluster": 10, "odd1+2grp-cluster": 12}
    sel = []
    for s, L in sorted(strata.items()):
        q = want.get(s, 12 if s.startswith("2grp") else 6)
        pick = random.sample(L, min(q, len(L)))
        sel += [dict(stratum=s, part=p["part"], combo=p["combo"], k=p["k"], P=p["P"]) for p in pick]
        print(f"{s:32s} pool={len(L):6d} picked={len(pick)}")
    extra = ["[2,1]_[5,1]_[8,32]_[8,32]", "[2,1]_[5,4]_[8,32]_[8,32]", "[2,1]_[4,4]_[8,12]_[9,23]",
             "[2,1]_[3,1]_[9,23]_[9,23]", "[2,1]_[9,23]_[12,122]", "[2,1]_[9,23]_[12,232]",
             "[2,1]_[9,23]_[12,57]", "[2,1]_[5,1]_[8,12]_[8,12]"]
    byc = {p["combo"]: p for p in pool}
    have = {x["combo"] for x in sel}
    for e in extra:
        if e not in have:
            p = byc[e]
            sel.append(dict(stratum="AxC2-ratio-outlier", part=p["part"], combo=e, k=p["k"], P=p["P"]))
    sel.sort(key=lambda x: x["P"] * x["k"])
    json.dump(sel, open(HERE / "sample.json", "w"), indent=1)
    print(len(sel), "combos; total classes", sum(x["k"] for x in sel))


if __name__ == "__main__":
    main()
