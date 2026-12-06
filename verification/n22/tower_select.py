"""Select the n = 22 cells for the C2-tower recount (-> tower_cells.json).

Candidates: n = 22 combos  [2,1]^a u CORE  with a >= 1, CORE free of [2,1],
every CORE block a 2-group or S3 = [3,2], and at least two 2-group blocks of
degree >= 4 -- the "2-group glue" shape where both of the build's historic
undercounts lived.  There are 6,331 such cells (961,301,210 classes).

Checked set (seeded): every candidate whose core has <= 20,000 classes and
that has a >= 2 or an S3 block, plus 200 random a = 1 cells with core <= 2,000
classes and 12 with 2,000 < core <= 20,000.  This gives 927 cells.
"""
import json, random
from common import HERE, blocks, combo_str, count_rows, is_pow2, tg_orders


def main():
    TG = tg_orders()
    tbl = {blocks(r["combo"]): (int(r["n"]), int(r["classes"])) for r in count_rows()}
    cells = []
    for key, (n, k) in tbl.items():
        if n != 22:
            continue
        a = key.count((2, 1))
        core = tuple(b for b in key if b != (2, 1))
        if a == 0 or not core:
            continue
        if sum(1 for d, t in core if d >= 4 and is_pow2(TG[d][t - 1])) < 2:
            continue
        if not all(is_pow2(TG[d][t - 1]) or (d, t) == (3, 2) for d, t in core):
            continue
        cells.append(dict(combo=combo_str(sorted(key)), core=combo_str(core), a=a, k=k,
                          core_lines=tbl[core][1], s3=(3, 2) in core))
    print("candidate cells", len(cells), "classes", sum(c["k"] for c in cells))
    random.seed(2222)
    pick = {c["combo"]: c for c in cells if c["core_lines"] <= 20000 and (c["a"] >= 2 or c["s3"])}
    a1 = [c for c in cells if c["a"] == 1 and not c["s3"]]
    for c in random.sample([c for c in a1 if c["core_lines"] <= 2000], 200):
        pick[c["combo"]] = c
    for c in random.sample([c for c in a1 if 2000 < c["core_lines"] <= 20000], 12):
        pick[c["combo"]] = c
    sel = sorted(pick.values(), key=lambda c: (c["a"], c["combo"]))
    json.dump(sel, open(HERE / "tower_cells.json", "w"), indent=0)
    print(len(sel), "cells,", len({c["core"] for c in sel}), "cores, classes",
          sum(c["k"] for c in sel), "s3 cells", sum(c["s3"] for c in sel))


if __name__ == "__main__":
    main()
