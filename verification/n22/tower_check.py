"""Recount n = 22 [2,1]^a u CORE cells with the C2-tower engine and compare
with the published counts (classes AND labelled class_sum).

Usage: python tower_check.py --source <tree> [--shard i --nshards k]
                             [--out tower_results.jsonl]

<tree> must hold the CORE files <tree>/<m>/<partition>/<core>.g for every
core in tower_cells.json (m = 22 - 2a, so m = 8..20): the published
parallel_sn_1_17 / _18 / _19 archives and the s20-results release, extracted
into one directory.  The engine (../../run_c2_tower_path.py) harvests each
core file once in GAP (cached under _tower_aux/, or PRED_TOWER_AUX_DIR), then
counts every [2,1]^a extension by orbit counting on F2-linear configurations
-- an independent method from the Goursat engines that built n = 22.
Re-running skips cells already in the output file.
"""
import argparse, json, sys, time
from common import HERE, REPO

sys.path.insert(0, str(REPO))
import run_c2_tower_path as T  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--nshards", type=int, default=1)
    ap.add_argument("--out", default="tower_results.jsonl")
    ap.add_argument("--only", action="append", help="check just this combo (repeatable)")
    a = ap.parse_args()
    cells = json.load(open(HERE / "tower_cells.json"))
    # shard by core so each core is harvested by exactly one process
    cores_all = sorted({c["core"] for c in cells})
    mine = set(cores_all[a.shard::a.nshards])
    cells = [c for c in cells if c["core"] in mine and (not a.only or c["combo"] in a.only)]
    out_path = HERE / a.out
    done = set()
    if out_path.exists():
        done = {json.loads(l)["combo"] for l in open(out_path) if l.strip()}
    cells = [c for c in cells if c["combo"] not in done]
    cores = sorted({T.parse_combo(c["core"]) for c in cells})
    t0 = time.time()
    T.harvest_many(cores, a.source)
    print(f"harvested {len(cores)} cores in {time.time() - t0:.0f}s", flush=True)
    with open(out_path, "a", newline="\n") as out:
        for c in cells:
            rec = dict(c)
            try:
                res = T.process_target(T.parse_combo(c["core"]), (1,) * c["a"], a.source)
                st, exp = T.validate_result(res)
                rec.update(status=st, ours=[res["classes"], str(res["class_sum"])],
                           csv=[exp[0], str(exp[1])] if exp else None)
            except Exception as e:  # recorded, not fatal
                rec.update(status="skip", err=f"{type(e).__name__}: {str(e)[:160]}")
            out.write(json.dumps(rec) + "\n")
            out.flush()
            print(rec["status"], c["combo"], rec.get("ours"), flush=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
