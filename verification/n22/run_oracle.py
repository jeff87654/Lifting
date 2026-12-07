"""Run the brute-force oracle (oracle.g.tmpl) over sample.json.

Usage: python run_oracle.py --tree <dir with 22/<partition>/<combo>.g>
                            [--workers 3] [--timeout 7200] [--only COMBO]
                            [--out oracle_results.jsonl] [--sample sample.json]

Per combo, GAP computes ConjugacyClassesSubgroups(P) for P = the product of
the block groups, keeps the subdirect classes, and counts N-classes with
N = N_{S_22}(P) via  #N-classes = sum |class| * |N_N(H)| / |N|  and the
labelled sum via  22!/|N| * #subdirect subgroups.  It also recomputes the
file's labelled sum from normalisers and RA-dedups the file's groups under
N.  MATCH = all of these equal the published header; DISAGREE = any differ;
ERROR/TIMEOUT = GAP did not finish (memory or time).  Re-running skips
combos that already have MATCH/DISAGREE.
"""
import argparse, json, os, re, subprocess, threading, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from common import GAP_HOME_CYG, GAP_RUNTIME, HERE, count_rows, to_cyg

TMPL = (HERE / "oracle.g.tmpl").read_text()
lock = threading.Lock()


def run_one(job, hdr, a):
    combo = job["combo"]
    tag = combo.replace("[", "").replace("]", "").replace(",", ".")
    logs = HERE / "logs"
    log, gfile = (logs / f"{tag}.log").as_posix(), logs / f"{tag}.g"
    spec = "[" + ",".join("[" + b.strip("[]") + "]" for b in combo.split("_")) + "]"
    combo_file = (Path(a.tree) / "22" / job["part"] / f"{combo}.g").resolve().as_posix()
    gfile.write_text(TMPL.replace("__LOG__", log).replace("__COMBO_FILE__", combo_file)
                     .replace("__N__", "22").replace("__SPEC__", spec))
    if os.path.exists(log):
        os.remove(log)
    env = os.environ.copy()
    env["PATH"] = str(GAP_RUNTIME / "bin") + ";" + env.get("PATH", "")
    env["CYGWIN"] = "nodosfilewarning"
    t0, status = time.time(), "ok"
    try:
        subprocess.run([str(GAP_RUNTIME / "bin" / "bash.exe"), "--login", "-c",
                        f'cd "{GAP_HOME_CYG}" && timeout -s KILL {a.timeout} '
                        f'./gap.exe -q -o {a.mem} "{to_cyg(gfile.resolve())}"'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       env=env, cwd=str(GAP_RUNTIME), timeout=a.timeout + 120)
    except subprocess.TimeoutExpired:
        status = "timeout"
    if status == "ok" and time.time() - t0 >= a.timeout:
        status = "timeout"
    text = open(log).read() if os.path.exists(log) else ""
    m = re.search(r"RESULT lines=(\d+) distinct=(\d+) brute=(\S+) file_cs=(\d+) "
                  r"brute_cs=(\S+) bad_species=(\d+) same_layout=(\w+)", text.replace("\\\n", ""))
    rec = dict(job, status=status, secs=round(time.time() - t0, 1))
    hd, hcs = hdr[combo]
    rec.update(header_deduped=hd, header_cs=str(hcs))
    if m:
        lines, distinct, brute, fcs, bcs, bad, lay = m.groups()
        rec.update(lines=int(lines), distinct=int(distinct), brute=brute, file_cs=fcs,
                   brute_cs=bcs, bad_species=int(bad), same_layout=lay)
        ok = (int(lines) == hd and int(distinct) == hd and brute == str(hd)
              and fcs == str(hcs) and bcs == str(hcs) and int(bad) == 0)
        rec["verdict"] = "MATCH" if ok else "DISAGREE"
    else:
        rec["verdict"] = "ERROR" if status == "ok" else "TIMEOUT"
        rec["err"] = re.findall(r"(RESULT_ERR.*|Error.*)", text)[:3]
    with lock:
        with open(HERE / a.out, "a") as f:
            f.write(json.dumps(rec) + "\n")
        print(f"{rec['verdict']:8s} {rec['secs']:8.1f}s k={job['k']:6d} {job['stratum']:28s} {combo}",
              flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=7200)
    ap.add_argument("--mem", default="8g", help="GAP -o heap cap")
    ap.add_argument("--only")
    ap.add_argument("--out", default="oracle_results.jsonl")
    ap.add_argument("--sample", default="sample.json", help="job list (JSON), relative to this folder")
    a = ap.parse_args()
    (HERE / "logs").mkdir(exist_ok=True)
    jobs = json.load(open(HERE / a.sample))
    done = set()
    if (HERE / a.out).exists():
        for l in open(HERE / a.out):
            r = json.loads(l)
            if r["verdict"] in ("MATCH", "DISAGREE"):
                done.add(r["combo"])
    jobs = [j for j in jobs if j["combo"] not in done and (not a.only or j["combo"] == a.only)]
    hdr = {r["combo"]: (int(r["classes"]), int(r["labelled_sum"])) for r in count_rows(22)}
    print(f"{len(jobs)} jobs, {a.workers} workers", flush=True)
    with ThreadPoolExecutor(a.workers) as ex:
        list(ex.map(lambda j: run_one(j, hdr, a), jobs))
    print("ALL DONE", flush=True)


if __name__ == "__main__":
    main()
