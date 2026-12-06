#!/usr/bin/env python3
"""
run_c2_tower_path.py — C2-tower engine: count AND emit every [2,1]^a u CORE
combo from one harvest pass over the C2-free CORE's output file.

Math (Goursat against C2^a, all a at once).  Fix a C2-free core combo R at
degree m and a class rep G of R.  An FPF subdirect G' <= G x C2^a with
R-projection G is exactly a pair
    (C, phi)   C <= F2^a a linear code (= G' n C2^a),
               phi : V_G -> F2^a / C  a linear map,
where V_G = G / [G,G]G^2 is the Frattini-style F2 quotient (rank r), via
    G' = { (g, w) : w + C = phi(g) }.
FPF on the 2-blocks <=> P := C + lift(im phi) has full coordinate support.
Two configs give S_n-conjugate G' iff they differ by the action of
    Nbar(G) x S_a,
Nbar(G) = image of N_{S_m}(G) acting on V_G, S_a permuting coordinates.
Hence per core class:
    classes  = #orbits of Nbar x S_a on valid configs
    labelled = sum over orbits of  n! * |orbit| / (2^a * a! * |N_{S_m}(G)|)
(the latter because |N_{S_n}(G')| = 2^a * |N_{S_m}(G)| * a! / |orbit|).
Emission: the orbit rep (C, A) decorates the SOURCE generator line textually:
generator k gains transpositions (m+2j-1, m+2j) at the support bits j of
phi(gen_k), and each RREF basis vector of C adds one pure-transposition
generator.  No GAP per emitted class; output is canonical (lex-min orbit
reps, source order), hence byte-deterministic across re-runs.

The per-line GAP harvest (r, |G|, |N|, |Nbar|, generator images in V_G,
Nbar action matrices) is cached in an aux file next to nothing else the
build uses, and the orbit enumeration is memoized on (a, matrices), so
repeated lines with the same action cost nothing.

Pure [2,1]^k combos are the core = empty special case (binary-code
enumeration, cf. memory b21_combo_enumeration).

Usage:
  python run_c2_tower_path.py --core "[4,3]_[4,3]" --a-list 1,2,3 --validate
  python run_c2_tower_path.py --target "[2,1]_[2,1]_[4,3]_[4,3]" --emit \
      --out-dir parallel_sn_tower_test
  python run_c2_tower_path.py --sweep 8 --a-max 4      # broad CSV gate
  python run_c2_tower_path.py --target "[2,1]_[4,3]" --emit --oracle
  python run_c2_tower_path.py --jobs-json task.json   # production dispatch
Env: PREDICT_SN_DIR overrides --source-dir default (parallel_sn_val0702).
     PRED_TOWER_AUX_DIR overrides the per-source-tree harvest cache dir
     (default _tower_aux/<tree-name>_<hash>; see aux_dir_for).
     PRED_TOWER_CHECK=0 turns off the per-line orbit/config self-check.
     PRED_TOWER_DCCHECK=0 turns off the double-coset cross-check (enumerated
     representatives vs the rep-free Burnside count), which runs on every
     (Abar,Bbar) pair an emission touches AND, since 2026-08-01, once per
     distinct q <= 4 pair on the COUNT-ONLY path production stubs take.
     BUILD_SN_TOWER_MAX_A (7) is the coordinate-width capability cap; the
     router reads the same variable (runner.constants), so they cannot skew.
     PRED_TOWER_GAP_MEM (24 -> `-o 24g`; 0 = unbounded) bounds the harvest
     GAP heap -- safe here because every aux line is a checkpoint.
     PRED_TOWER_HARVEST_RETRIES (3) bounds the no-progress harvest retries
     (30s * attempt backoff) before the task fails.
     PRED_TOWER_ORBIT_MEMO (200000) caps the in-process orbit/double-coset
     memos (cleared wholesale on overflow; pure speedups).
     PRED_TOWER_DC_SCAN_BITS (25) caps the packed visited map the q >= 5
     representative scan allocates, i.e. emission stops at q = 5.  COUNTING
     is exact at every q regardless of this cap (see dc_count), so a cell
     past it is still a complete answer in stub form.
     BUILD_SN_TOWER_EMIT=1 forces full emission for --jobs-json jobs that
     the scheduler asked to stub.
     Cross-batch harvest resume: every aux "R" line is a checkpoint, so a
     killed or recycled GAP session resumes at the last complete line, and
     harvest batches continue across GAP sessions.  Restart clauses (cf. the
     BATCH/SUPER 4-clause policy in predict_2factor_topt.py; 0 disables):
     PRED_TOWER_EPOCH_LINES (100000 harvested lines/session),
     PRED_TOWER_EPOCH_MIN (120 min wall/session),
     PRED_TOWER_MAX_WS_GB (30 GB GAP workspace),
     PRED_TOWER_CKPT_GRAN (500; workspace poll granularity in lines).
     Resume changes which line warms the per-session W/pc caches, so a
     resumed aux may differ in basis choice (gvecs/mats) from an
     uninterrupted one -- counts are basis-invariant; the correctness bar
     is exact classes + class_sum (c2_glue precedent), not aux bytes.
"""
from __future__ import annotations
import argparse
import hashlib
import itertools
import json
import math
import os
import re
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gap_workspace import lifting_ws_flag   # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE
# Per-combo counts for --validate / validate_result(): the build's local CSV
# if present, else the published combo_class_counts_s2_s23.csv.gz.
CSV_PATH = ROOT / "s2_to_s22_combo_class_counts.csv"
if not CSV_PATH.exists():
    CSV_PATH = ROOT / "combo_class_counts_s2_s23.csv.gz"
GAP_RUNTIME = Path(r"C:\Program Files\GAP-4.15.1\runtime")
GAP_BASH = GAP_RUNTIME / "bin" / "bash.exe"
GAP_DIR_CYG = "/cygdrive/c/Program Files/GAP-4.15.1/runtime/opt/gap-4.15.1"
TMP_DIR = HERE / "_tower_tmp"          # underscore prefix: gitignored
AUX_ROOT = HERE / "_tower_aux"

MAX_CONFIGS_PER_LINE = 8_000_000       # guard for the brute-force enumerator


def _env_int(name, default):
    """Tolerant int env parse: a malformed value must not kill every worker
    at import time (S24_REVIEW section 2)."""
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


# Widest coordinate space the orbit machinery supports: SubspaceTable(A)
# materializes EVERY subspace of F2^A (Galois number G_8 = 417,199 already),
# and process_target refuses A > 7.  For pure-C2 towers A = a, so a <= 7.
# Read from the SAME env var runner.constants reads (BUILD_SN_TOWER_MAX_A) so
# the router's bucket definition and the engine's capability guard can never
# skew: the router would otherwise claim combos the engine refuses (or vice
# versa), and every refusal costs a full dispatch round + an NA marker.
TOWER_MAX_A = _env_int("BUILD_SN_TOWER_MAX_A", 7)

# Version stamp on `.tower_na` markers.  Bump whenever a marker written by an
# older engine must NOT be honoured by the router (runner.tower.na_marker_active
# unlinks anything it does not recognise, so a bump is self-healing: the combo
# is retried once under the new code).  v2 = the TowerUnsupported split, i.e.
# the first version where a marker means "capability refusal", not "something
# went wrong once".
TOWER_NA_VER = 2


class TowerUnsupported(RuntimeError):
    """The engine structurally CANNOT build this cell (a capability guard
    fired: coordinate width, config-space / matrix-group / kernel-stratum
    caps, GL(q,2) element table, double-coset scan width).

    This is the ONLY exception `run_jobs_batch` turns into a permanent
    `.tower_na` marker.  Everything else -- a killed GAP session, an OOM, a
    stale aux, an invariant violation -- is transient or a bug: it must fail
    the task loudly and be retried by the scheduler's retry rounds, never be
    frozen into a permanent route demotion (S24_REVIEW P0.1)."""


# --- combo / file helpers (format mirrors run_identity_path.py) -------------

def parse_combo(combo_str):
    pairs = re.findall(r"\[\s*(\d+)\s*,\s*(\d+)\s*\]", combo_str)
    return tuple(sorted((int(d), int(t)) for d, t in pairs))


def combo_to_str(combo) -> str:
    return "_".join(f"[{d},{t}]" for d, t in combo)


def combo_header(combo) -> str:
    return "[ " + ", ".join(f"[ {d}, {t} ]" for d, t in combo) + " ]"


def source_path(source_dir, combo) -> Path:
    degs = sorted((d for d, _ in combo), reverse=True)
    part = "[" + ",".join(str(d) for d in degs) + "]"
    return (Path(source_dir).resolve() / str(sum(degs)) / part
            / (combo_to_str(combo) + ".g"))


def read_two_headers(path):
    deduped = class_sum = None
    try:
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                if not line.startswith("#"):
                    break
                m = re.match(r"#\s*deduped:\s*(\d+)", line)
                if m:
                    deduped = int(m.group(1))
                m = re.match(r"#\s*class_sum:\s*(\d+)", line)
                if m:
                    class_sum = int(m.group(1))
    except OSError:
        pass
    return deduped, class_sum


def iter_gen_lines(path):
    """Yield logical generator lines: '['-prefixed, joining trailing-\\
    continuations and unbalanced-bracket wraps."""
    buf = ""
    with path.open("r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not buf:
                if not line or line[0] != "[":
                    continue
            cont = line.endswith("\\")
            if cont:
                line = line[:-1]
            buf += line
            if not cont and buf.count("[") == buf.count("]"):
                yield buf
                buf = ""
    if buf:
        raise ValueError(f"unterminated generator line in {path}")


def split_top_gens(line):
    """'[g1,g2,...]' -> list of top-level generator strings (cycle text)."""
    inner = line.strip()[1:-1]
    out, depth, start = [], 0, 0
    for i, ch in enumerate(inner):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "," and depth == 0:
            out.append(inner[start:i])
            start = i + 1
    out.append(inner[start:])
    return [g.strip() for g in out if g.strip()]


NUM_RE = re.compile(r"\d+")


def _atomic_write(output_path, headers, body_iter):
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + f".tmp.{os.getpid()}")
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as f:
            for h in headers:
                f.write(h + "\n")
            for chunk in body_iter:
                f.write(chunk)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(out)


def _emit_with_elapsed(output_path, headers, body, t0):
    headers = [h.replace("__ELAPSED__", "%10d" % 0) for h in headers]
    _atomic_write(output_path, headers, body())
    elapsed_ms = min(int((time.time() - t0) * 1000), 9_999_999_999)
    with open(output_path, "r+b") as f:
        head = f.read(4096)
        tag = b"# elapsed_ms: "
        idx = head.find(tag)
        if idx >= 0:
            f.seek(idx + len(tag))
            f.write(b"%10d" % elapsed_ms)


# --- GAP plumbing -----------------------------------------------------------

def gap_mem_gb():
    """Hard harvest workspace cap in GB (0 = unbounded)."""
    val = str(os.environ.get("PRED_TOWER_GAP_MEM", "24")).strip().lower()
    if val in ("", "0"):
        return 0.0
    mult = 1.0
    if val.endswith("m"):
        mult, val = 1 / 1024.0, val[:-1]
    elif val.endswith("k"):
        mult, val = 1 / 1048576.0, val[:-1]
    elif val.endswith("g"):
        val = val[:-1]
    try:
        return float(val) * mult
    except ValueError:
        return 0.0


def gap_mem_flag():
    """`-o` argument for the tower HARVEST sessions — an ESCALATING cap.

    Everywhere else in this project the rule is `-o 0` (unbounded), because an
    OOM crash means silent data loss.  The harvest inverts that tradeoff: every
    aux "R" line is a checkpoint, so a memory-exceeded exit costs at most the
    in-flight line and `harvest_core` / `harvest_many` resume from the last
    complete one.  A 32.2 GB session was observed at n<=17 (S24_REVIEW P0.3);
    an unbounded GAP there takes the whole box down instead of recycling.

    A FLAT cap is wrong, though: a line whose legitimate working set exceeds
    it can never complete — kill, resume at the same line, hit the cap again,
    exhaust the retry budget, fail the task (observed live on the n=14
    degree-12 cores at a flat 24 GB, 2026-08-01).  So the cap escalates with
    the no-progress stall counter (`_HARVEST_STALL`, reset by any progress):
      stall 0  -> base (PRED_TOWER_GAP_MEM, default 24 GB)
      stall 1  -> base * 1.75              (42 GB at the default)
      stall 2+ -> unbounded (`-o 0`)       (pre-cap semantics as backstop)
    A transiently-bloated session still gets bounded first attempts; a line
    that truly needs more memory gets it by the third session instead of
    deterministically failing.  Repeated escalation prints are the operator's
    signal to raise the base.  PRED_TOWER_GAP_MEM=0 (or an unparseable value)
    restores `-o 0` everywhere."""
    gb = gap_mem_gb()
    if not gb:
        return "0"
    stalls = _HARVEST_STALL["n"]
    if stalls >= 2:
        return "0"
    if stalls == 1:
        gb *= 1.75
    return f"{int(round(gb * 1024))}m"


def run_gap(script_text, tag, timeout=0, mem="0"):
    """Run a GAP script via the Cygwin bash dance (CLAUDE.md pattern).
    Output must be written by the script itself (LogTo/streams).
    `mem` is the `-o` argument ("0" = unbounded, the project default; the
    harvest passes gap_mem_flag(), see there).

    Startup goes through the saved workspace (`-L lifting.ws`, see
    gap_workspace.py): a bare start re-reads the whole GAP library, which this
    box's EDR filter driver makes cost ~4x what restoring the workspace does,
    and the tower opens one session per (batch of) core at every level.  `-L`
    composes with `-o` in either order -- the bounded-heap escalation ladder
    above is unaffected -- and the OnBreak the script installs still wins,
    because the script runs after the workspace is restored.  If the workspace
    is unusable `lifting_ws_flag()` returns "" after a loud warning and this is
    a bare start again, just slower.

    The script file is named per PROCESS, not just per tag.  `harvest_many`
    tags its session `harvest_batch_<jobs left>`, so two concurrent engine
    processes with the same number of jobs outstanding -- routine with 8
    tower tasks at BUILD_SN_TOWER_BATCH_CORES=64, and the norm once identity
    tasks materialize bodies just in time -- wrote the SAME
    `_tower_tmp/harvest_batch_32.g` and both ran whichever won the race.  The
    loser then harvested cores it had not asked for (two sessions appending to
    one aux) while its own stayed untouched, so `harvest_many` saw "session
    made no progress" and burned its whole 30/60/90 s retry budget: measured
    49 s of work taking 539 s, every task reporting the same GAP stdout."""
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    script = TMP_DIR / f"{tag}.{os.getpid()}.g"
    script.write_text(script_text, encoding="utf-8")
    s = str(script)
    cyg = f"/cygdrive/{s[0].lower()}{s[2:]}".replace("\\", "/")
    env = os.environ.copy()
    env["PATH"] = str(GAP_RUNTIME / "bin") + ";" + env.get("PATH", "")
    env["CYGWIN"] = "nodosfilewarning"
    # CREATE_NO_WINDOW: the build-death-#7 console isolation (a Cygwin child
    # broadcasting console control events killed the parent build) was applied
    # to the scheduler's own subprocess launches but never reached the engines'
    # inner GAP launches -- this is one of them.
    proc = subprocess.Popen(
        [str(GAP_BASH), "--login", "-c",
         f'cd "{GAP_DIR_CYG}" && ./gap.exe -q -o {mem} '
         f'{lifting_ws_flag()}"{cyg}"'],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env=env, cwd=str(GAP_RUNTIME),
        creationflags=(subprocess.CREATE_NO_WINDOW
                       if os.name == "nt" else 0))
    try:
        out, err = proc.communicate(timeout=timeout if timeout else None)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise
    return proc.returncode, out, err


def gap_path(p) -> str:
    return str(Path(p).resolve()).replace("\\", "/")


def aux_dir_for(source_dir) -> Path:
    """Aux directory for one SOURCE TREE (2026-07-31).

    An aux file is keyed to the source file's LINE ORDER -- aux line i carries
    the V_G data (rank, generator images, Nbar matrices) for generator line i,
    and `body()` decorates line i with the orbit reps computed from aux line i.
    Two trees that hold the same conjugacy classes hold them in DIFFERENT
    order and with different generator choices (the v3/glue emitters are
    randomized), so an aux harvested against tree A applied to tree B emits
    groups built from mismatched data.  Counts survive that mix-up (they are
    a sum over lines of a basis-invariant orbit count, so a permutation of the
    lines is invisible) which is exactly why it would go UNNOTICED -- the
    corruption shows up only in the generators.  Keying the directory by the
    resolved source path makes the separation structural instead of a rule
    people have to remember (S24_HANDOFF B.2: "never mix _tower_aux across
    trees").  Override with --aux-dir / PRED_TOWER_AUX_DIR.
    """
    override = os.environ.get("PRED_TOWER_AUX_DIR")
    if override:
        return Path(override)
    p = Path(source_dir).resolve()
    key = re.sub(r"[^A-Za-z0-9_.-]", "_", p.name)[:40] or "tree"
    digest = hashlib.sha1(str(p).lower().encode("utf-8")).hexdigest()[:10]
    return AUX_ROOT / f"{key}_{digest}"


HARVEST_GAP = r'''
# C2-tower harvest: per core class -> rank r of V=G/[G,G]G^2, |G|, |N_Sm(G)|,
# |Nbar|, generator images in V, Nbar action matrices.  Manifest-driven.
#
# Ambient strategy (round 2, 2026-07-19): the normalizer is computed in
# W = prod_B N_{Sym(B)}(constituent_B) + same-size transporters — the
# smallest ambient guaranteed to contain N_{S_m}(G) (normalizer elements
# conjugate constituents onto constituents).  W is cached by constituent
# tuple (near-100% hit rate: emitters keep species in fixed position);
# when W is solvable the WHOLE per-line harvest runs in its pc image
# (1.53x end-to-end at m=18, 0-mismatch gated).  Fallbacks: perm-W,
# then Y = orbit-partition stabilizer (round-1 ambient, 10.5x vs S_m).
#
# Cross-batch resume (2026-07-31): every aux "R" line is a checkpoint.  A
# session stops voluntarily when a restart clause fires (harvested lines /
# wall / workspace -- the BATCH/SUPER policy from predict_2factor_topt.py;
# GAP degrades over long sessions) and Python relaunches a fresh GAP that
# resumes at start_idx = last complete aux line.  Counters are
# session-global so a batch of many small cores still recycles on budget.
HARVEST_MAX_LINES := __EPOCH_LINES__;;   # harvested lines per session (0 = off)
HARVEST_MAX_MS    := __EPOCH_MS__;;      # wall ms per session (0 = off)
HARVEST_MAX_WS_KB := __MAX_WS_KB__;;     # workspace cap in KB (0 = off)
HARVEST_CHECK_GRAN := __CHECK_GRAN__;;   # workspace poll granularity (lines)
HARVEST_STOP := false;;                  # voluntary stop: skips later batch jobs
HARVEST_NHARV := 0;;
HARVEST_T0 := NanosecondsSinceEpoch();;

# Deterministic death instead of the break loop.  The harvest runs with a
# BOUNDED workspace (-o <PRED_TOWER_GAP_MEM>g, see gap_mem_flag): a line that
# balloons past it raises "exceeded the permitted memory", which without this
# would enter the break loop and sit there.  Every aux "R" line is a
# checkpoint, so exiting costs at most the in-flight line and Python resumes.
OnBreak := function()
  Print("TOWER-HARVEST BREAK -> quitting (workspace/error)\n");
  QUIT_GAP(2);
end;;

# GasmanStatistics().full.totalkb = workspace high-water (with -o 0 it is
# never returned to the OS); 0 if unavailable.  predict_2factor_topt pattern.
CurrentWorkspaceKB := function()
  local s;
  GASMAN("collect");
  s := GasmanStatistics();
  if IsBound(s.full) then return s.full.totalkb; fi;
  return 0;
end;;

# Core-boundary workspace poll.  `harvest_many` wraps EVERY ProcessCore call
# in this (see its job-list builder): in the many-small-cores regime the
# in-loop poll above almost never fires (a one-line core advances the
# session-global counter by 1), so this is the check that actually bounds a
# batch session's footprint.  Stopping here is free: the core just finished is
# DONE on disk, and the next GAP session picks up the next core.
CheckWorkspaceAfterCore := function()
  if not HARVEST_STOP and HARVEST_MAX_WS_KB > 0
     and CurrentWorkspaceKB() >= HARVEST_MAX_WS_KB then
    HARVEST_STOP := true;
    Print("RESTART workspace after core\n");
  fi;
end;;

BuildOrbY := function(orbs)
  local gens, o, d, i;
  gens := [];
  for o in orbs do
    d := Length(o);
    if d >= 2 then
      Add(gens, MappingPermListList([o[1], o[2]], [o[2], o[1]]));
      Add(gens, MappingPermListList(o, Concatenation(o{[2..d]}, [o[1]])));
    fi;
  od;
  for i in [2..Length(orbs)] do
    if Length(orbs[i]) = Length(orbs[i-1]) then
      Add(gens, MappingPermListList(
        Concatenation(orbs[i-1], orbs[i]),
        Concatenation(orbs[i], orbs[i-1])));
    fi;
  od;
  return Group(gens);
end;;

BuildW := function(consts, orbs)
  local gens, NB, i, t0, c1, y;
  gens := [];
  for i in [1..Length(orbs)] do
    NB := Normalizer(SymmetricGroup(orbs[i]), consts[i]);
    Append(gens, GeneratorsOfGroup(NB));
  od;
  for i in [2..Length(orbs)] do
    if Length(orbs[i]) = Length(orbs[i-1]) then
      t0 := MappingPermListList(
        Concatenation(orbs[i-1], orbs[i]),
        Concatenation(orbs[i], orbs[i-1]));
      c1 := consts[i-1]^t0;
      if c1 = consts[i] then
        Add(gens, t0);
      else
        y := RepresentativeAction(SymmetricGroup(orbs[i]), c1, consts[i]);
        if y = fail then
          return fail;   # cannot align constituents: caller falls back
        fi;
        Add(gens, t0 * y);
      fi;
    fi;
  od;
  return Group(gens);
end;;

ProcessCore := function(core_path, m, aux_path, start_idx)
  local inp, out, buf, line, nopen, nclose, idx, gens, G, D, sq, K0, q, iso,
        qi, Vp, pc, r, N, gvecs, mats, x, rows, i, mm, seen, mgrp, nbar, enc,
        c, t0, orbs, lastkey, Y, consts, wkey, pos, W, isoW, Gx, gensx, amb,
        wkeys, wvals, wisos, wconsts, wi, j, rgens, bkeys, bvals, bp,
        preims, idrow;
  inp := InputTextFile(core_path);
  if inp = fail then Error("cannot open ", core_path); fi;
  out := OutputTextFile(aux_path, start_idx > 0);   # append when resuming
  if out = fail then Error("cannot open ", aux_path); fi;
  SetPrintFormattingStatus(out, false);
  enc := function(v)   # 0/1 vector -> integer bitmask (bit j-1 <-> coord j)
    local s, j;
    s := 0;
    for j in [1..Length(v)] do
      if v[j] = 1 then s := s + 2^(j-1); fi;
    od;
    return s;
  end;
  idx := 0;
  buf := "";
  lastkey := fail;
  Y := fail;
  wkeys := [];
  wvals := [];
  wisos := [];
  wconsts := [];
  bkeys := [];
  bvals := [];
  t0 := Runtime();
  line := ReadLine(inp);
  while line <> fail do
    NormalizeWhitespace(line);
    if Length(line) > 0 and (Length(buf) > 0 or line[1] = '[') then
      if line[Length(line)] = '\\' then
        Append(buf, line{[1..Length(line)-1]});
      else
        Append(buf, line);
        nopen := Number(buf, c -> c = '[');
        nclose := Number(buf, c -> c = ']');
        if nopen = nclose then
          idx := idx + 1;
          if idx <= start_idx then
            buf := "";        # already harvested in an earlier session
          else
          gens := EvalString(buf);
          buf := "";
          G := Group(gens);
          orbs := List(Orbits(G, [1..m]), SortedList);
          Sort(orbs, function(a, b)
            return Length(a) < Length(b)
                   or (Length(a) = Length(b) and a < b);
          end);
          # Per-BLOCK constituent memo (profiled 2026-08-01): building the
          # W-cache key cost `Size(const_j)` -- one stabilizer chain per block
          # per LINE -- and that was 6.3% of the whole harvest line at m=22,
          # more than the entire matrix-extraction stage.  An IDENTICAL
          # restricted generator LIST generates an identical group, so the
          # memoised group object (Size and stab chain already computed) is
          # reused verbatim: 81% of block lookups hit on the production cores,
          # and `wkey`+equality drops from 2.09 to 0.61 ms/line.
          # Why identical lists cannot alias two different blocks: every block
          # is an ORBIT of G, so the constituent is transitive on it and (all
          # parts being >= 2) the restricted generators cannot all be the
          # identity -- a non-trivial permutation list determines its support,
          # hence the block.  The W-cache key still carries `orbs` anyway.
          rgens := List(orbs, o -> List(gens, g -> RestrictedPerm(g, o)));
          consts := [];
          for j in [1..Length(rgens)] do
            while Length(bkeys) < j do
              Add(bkeys, []); Add(bvals, []);
            od;
            bp := Position(bkeys[j], rgens[j]);
            if bp = fail then
              consts[j] := Group(rgens[j]);
              if Length(bkeys[j]) < 256 then
                Add(bkeys[j], rgens[j]); Add(bvals[j], consts[j]);
              fi;
            else
              consts[j] := bvals[j][bp];
            fi;
          od;
          # W-cache key: [orbits, constituent SIZES] as a cheap bucket, then
          # EXACT group equality (stabilizer-chain membership tests -- no
          # element lists).  The old key materialized AsSSortedList(const)
          # per line: Theta(|const|) memory, ~30 GB for 12T301=S12 (the
          # 32.2 GB preflight session and the n=14 OOM observed live
          # 2026-08-01) and ~300 GB for 13T9=S13 at n=15, which no heap on
          # this box survives.  Same cache semantics: equal element lists
          # <=> equal groups <=> size-bucket + GAP group equality.
          wkey := [orbs, List(consts, Size)];
          pos := fail;
          for wi in [1..Length(wkeys)] do
            if wkeys[wi] = wkey and ForAll([1..Length(consts)],
                   j -> IsIdenticalObj(consts[j], wconsts[wi][j])
                        or consts[j] = wconsts[wi][j]) then
              pos := wi; break;
            fi;
          od;
          if pos = fail then
            W := BuildW(consts, orbs);
            isoW := fail;
            if W <> fail and IsSolvableGroup(W) then
              isoW := IsomorphismPcGroup(W);
            fi;
            if Length(wkeys) < 500 then
              Add(wkeys, wkey); Add(wvals, W); Add(wisos, isoW);
              Add(wconsts, consts);
            fi;
          else
            W := wvals[pos];
            isoW := wisos[pos];
          fi;
          Gx := G;
          gensx := gens;
          if W = fail then
            if orbs <> lastkey then
              Y := BuildOrbY(orbs);
              lastkey := orbs;
            fi;
            amb := Y;
          elif isoW <> fail then
            amb := ImagesSource(isoW);
            # Map the generators ONCE: `Image(isoW, G)` maps
            # GeneratorsOfGroup(G) itself, so computing gensx separately
            # mapped every generator twice (4.3% of the line at m=22).
            # Group(gensx) is the same group -- Image builds exactly
            # Group(List(GeneratorsOfGroup(G), img)) and G's generator list
            # IS `gens`.
            gensx := List(gens, g -> Image(isoW, g));
            Gx := Group(gensx);
          else
            amb := W;
          fi;
          D := DerivedSubgroup(Gx);
          sq := List(gensx, g -> g^2);
          K0 := ClosureGroup(D, sq);
          # NC: K0 = G'G^2 is a VERBAL (hence characteristic) subgroup built
          # from elements of Gx, so the checked wrapper's IsSubgroup + IsNormal
          # are provably true and pure overhead -- 0.46 ms/line at m=22.
          q := NaturalHomomorphismByNormalSubgroupNC(Gx, K0);
          iso := IsomorphismPcGroup(Image(q));
          qi := CompositionMapping(iso, q);
          Vp := Image(qi);
          pc := Pcgs(Vp);
          r := Length(pc);
          N := Normalizer(amb, Gx);
          gvecs := List(gensx,
                        g -> enc(ExponentsOfPcElement(pc, Image(qi, g))));
          seen := [];
          mats := [];
          # The preimages of the pc basis do not depend on x: hoisting them
          # out of the generator loop turns r * |gens(N)| PreImages calls into
          # r (16 N-generators/line at m=22).  Same for the identity row.
          preims := List([1..r], i -> PreImagesRepresentative(qi, pc[i]));
          idrow := List([1..r], i -> 2^(i-1));
          for x in GeneratorsOfGroup(N) do
            rows := List([1..r], i -> enc(ExponentsOfPcElement(pc,
                       Image(qi, preims[i]^x))));
            if rows <> idrow and not rows in seen then
              Add(seen, rows);
              Add(mats, rows);
            fi;
          od;
          if r = 0 or Length(mats) = 0 then
            nbar := 1;
          else
            mgrp := Group(List(mats, mm ->
                      ImmutableMatrix(GF(2), List([1..r], i ->
                        List([1..r], j ->
                          (QuoInt(mm[i], 2^(j-1)) mod 2) * Z(2)^0)))));
            nbar := Size(mgrp);
          fi;
          WriteLine(out, Concatenation(
            "R ", String(idx), " ", String(r), " ", String(Size(Gx)), " ",
            String(Size(N)), " ", String(nbar), " ",
            JoinStringsWithSeparator(List(gvecs, String), ","), " ",
            JoinStringsWithSeparator(List(mats,
              mm -> JoinStringsWithSeparator(List(mm, String), ",")), ";")));
          HARVEST_NHARV := HARVEST_NHARV + 1;
          if idx mod 500 = 0 then
            Print("  ", idx, " lines, ", Int((Runtime()-t0)/1000), "s\n");
          fi;
          # The workspace poll must also fire on the first few lines of a
          # session: HARVEST_NHARV is session-GLOBAL, so in the many-tiny-
          # cores regime (n = 10..17) it tops out well below one granularity
          # step and `mod GRAN = 0` never held -- the cap could not fire at
          # all where the 32.2 GB session was observed (S24_REVIEW P0.3).
          # CurrentWorkspaceKB() does a full GC, hence still rate-limited.
          if (HARVEST_MAX_LINES > 0 and HARVEST_NHARV >= HARVEST_MAX_LINES)
             or (HARVEST_MAX_MS > 0 and
                 QuoInt(NanosecondsSinceEpoch() - HARVEST_T0, 1000000)
                   >= HARVEST_MAX_MS)
             or (HARVEST_MAX_WS_KB > 0
                 and (HARVEST_NHARV mod HARVEST_CHECK_GRAN = 0
                      or HARVEST_NHARV <= 3)
                 and CurrentWorkspaceKB() >= HARVEST_MAX_WS_KB) then
            HARVEST_STOP := true;
            CloseStream(inp);
            CloseStream(out);   # flush: aux ends at this complete R line
            Print("RESTART ", aux_path, " at line ", idx, "\n");
            return;
          fi;
          fi;
        fi;
      fi;
    fi;
    line := ReadLine(inp);
  od;
  CloseStream(inp);
  WriteLine(out, Concatenation("DONE ", String(idx)));
  CloseStream(out);
  Print("harvested ", core_path, ": ", idx, " lines\n");
end;;

__JOBS__
QUIT;
'''


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _epoch_params():
    """Restart-clause tunables (0 disables a clause).

    The VOLUNTARY workspace clause must sit below the HARD `-o` cap, or GAP
    dies at the hard limit before it ever gets to recycle cleanly (default
    30 GB soft vs 24 GB hard would have inverted them).  So when the operator
    has not pinned PRED_TOWER_MAX_WS_GB, derive it as 3/4 of the hard cap."""
    hard_gb = gap_mem_gb()
    lines = _env_int("PRED_TOWER_EPOCH_LINES", 100000)
    mins = _env_float("PRED_TOWER_EPOCH_MIN", 120)
    ws_gb = _env_float("PRED_TOWER_MAX_WS_GB",
                       30 if not hard_gb else min(30.0, 0.75 * hard_gb))
    gran = max(_env_int("PRED_TOWER_CKPT_GRAN", 500), 1)
    return lines, int(mins * 60_000), int(ws_gb * 1024 * 1024), gran


def _harvest_script(jobs_text):
    lines, ms, ws_kb, gran = _epoch_params()
    return (HARVEST_GAP
            .replace("__EPOCH_LINES__", str(lines))
            .replace("__EPOCH_MS__", str(ms))
            .replace("__MAX_WS_KB__", str(ws_kb))
            .replace("__CHECK_GRAN__", str(gran))
            .replace("__JOBS__", jobs_text))


def _aux_scan(aux):
    """Stream-validate an aux file; -> (status, n_lines) with status in
    'fresh' / 'partial' / 'done'.  The valid prefix is a run of complete
    (newline-terminated) "R <idx> ..." lines with idx sequential from 1;
    'done' additionally requires a matching "DONE <n_lines>" line.  For
    'partial' the file is TRUNCATED to the valid prefix (a hard kill can
    leave a cut final line), so n_lines is the resume start_idx.  O(1)
    memory -- production aux files reach GBs."""
    try:
        f = aux.open("rb")
    except OSError:
        return "fresh", 0
    good_end = 0
    nlines = 0
    with f:
        for raw in f:
            if not raw.endswith(b"\n"):
                break
            if raw.startswith(b"DONE "):
                try:
                    if int(raw.split()[1]) == nlines:
                        return "done", nlines
                except (IndexError, ValueError):
                    pass
                break                      # DONE/count mismatch: drop it
            parts = raw.rstrip(b"\r\n").split(b" ")
            if len(parts) < 7 or parts[0] != b"R":
                break
            try:
                if int(parts[1]) != nlines + 1:
                    break
            except ValueError:
                break
            nlines += 1
            good_end += len(raw)
    if aux.stat().st_size > good_end:
        with aux.open("r+b") as f:
            f.truncate(good_end)
    return ("partial" if nlines else "fresh"), nlines


# --- aux provenance ---------------------------------------------------------
#
# aux line i carries the V_G data of SOURCE line i.  `aux_dir_for` keys the
# directory to the source TREE, but that does not catch the source FILE being
# rebuilt underneath an aux (a re-run of the same combo, a --force round, a
# repaired tree): the class count is the same, so the old `k > deduped` check
# passes, and every generator emitted from that aux then belongs to a
# different group.  Counts are basis-invariant and survive -- which is exactly
# why it would go unnoticed (S24_REVIEW P0.10).  The sidecar makes the binding
# explicit, in the `ver=` stamp tradition: verified before the aux is accepted
# or resumed, mismatch = delete + re-harvest loudly, absent = grandfather with
# a warning.

def _aux_src_path(aux) -> Path:
    return Path(str(aux) + ".src")


def _src_fingerprint(src, deduped, previous=None) -> dict:
    """Bind the whole source, hashing once per observed file generation.

    Unchanged stat identity reuses a previously stored full digest. A touch
    or compaction may cost a streaming hash, but never an unnecessary harvest
    when the bytes are unchanged. Same-size edits beyond the old 64KiB prefix
    can no longer silently retain a stale aux.
    """
    src = Path(src)
    st = src.stat()
    meta = {"size": st.st_size, "mtime_ns": st.st_mtime_ns,
            "ctime_ns": st.st_ctime_ns, "file_id": st.st_ino,
            "source_path": str(src.resolve()), "deduped": deduped}
    if (previous and isinstance(previous.get("sha256"), str)
            and re.fullmatch(r"[0-9a-f]{64}", previous["sha256"])
            and all(previous.get(k) == v for k, v in meta.items())):
        return {**previous, **meta}
    digest = hashlib.sha256()
    with src.open("rb") as f:
        head = f.read(65536)
        digest.update(head)
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    after = src.stat()
    if (after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_ino) != (
            st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino):
        raise RuntimeError(f"source changed while fingerprinting: {src}")
    return {**meta, "sha256": digest.hexdigest(),
            "head_sha1": hashlib.sha1(head).hexdigest()}


def _write_sidecar(path, data):
    tmp = Path(str(path) + f".tmp.{os.getpid()}")
    try:
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        print(f"  [harvest] WARNING: could not write {path}: {e}",
              file=sys.stderr)
        tmp.unlink(missing_ok=True)


def check_aux_provenance(aux, src, deduped, core=None):
    """Bind `aux` to the current bytes of `src`.  Deletes a mismatched aux (so
    the caller re-harvests it) and returns True in that case.  `core` is only
    used to name the core in the warnings."""
    who = combo_to_str(core) if core else Path(aux).name
    aux, side = Path(aux), _aux_src_path(aux)
    try:
        old = json.loads(side.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    if not isinstance(old, dict):
        old = None
    fp = _src_fingerprint(src, deduped, previous=old)
    if not aux.exists():
        _write_sidecar(side, fp)          # first harvest of this core
        return False
    if old is None:
        # Hashing the current source cannot prove an existing unbound aux
        # belongs to it. Rebuild once, rather than certifying unknown data.
        old = {}
    # Upgrade old prefix-only sidecars only when their recorded source
    # metadata ALSO stayed unchanged. If a legacy file was touched/rebuilt,
    # its old tail cannot be established: require re-harvesting that aux.
    matches = (all(old.get(k) == fp[k] for k in ("size", "deduped", "sha256"))
               if old.get("sha256") else
               all(old.get(k) == fp[k] for k in ("size", "deduped", "head_sha1", "mtime_ns")))
    if matches:
        if old != fp:
            _write_sidecar(side, fp)
        return False
    print(f"  [harvest] *** STALE AUX for {who} ({aux}): source {src} "
          f"changed since it "
          f"was harvested (sidecar {old} vs now {fp}) -- deleting the aux and "
          f"re-harvesting.  Generators emitted from a mismatched aux belong "
          f"to the wrong groups (counts would NOT show it).",
          file=sys.stderr)
    aux.unlink(missing_ok=True)
    side.unlink(missing_ok=True)
    _write_sidecar(side, fp)
    return True


def _harvest_retries():
    return max(_env_int("PRED_TOWER_HARVEST_RETRIES", 3), 0)


_HARVEST_STALL = {"n": 0}      # consecutive no-progress sessions, per process


def _harvest_progress():
    _HARVEST_STALL["n"] = 0


def _harvest_stall_retry(what, rc):
    """Bounded backoff after a GAP session that harvested NOTHING; False when
    the budget is spent and the caller must raise.

    The counter is per PROCESS and cleared by any progress, not per call: one
    transient (a killed session) costs one retry, but a systemic failure
    (gap.exe gone, disk full) must not let each of a task's 64 cores re-spend
    the full budget -- that would be hours of pure sleeping before the task
    finally fails."""
    total = _harvest_retries()
    _HARVEST_STALL["n"] += 1
    n = _HARVEST_STALL["n"]
    if n > total:
        return False
    nxt = gap_mem_flag()
    print(f"  [harvest] {what}: session made no progress (rc={rc}) -- "
          f"retry {n}/{total} in {30 * n}s "
          f"(escalating workspace cap to -o {nxt})", file=sys.stderr)
    time.sleep(30 * n)
    return True


def harvest_core(core, source_dir, force=False):
    """Ensure the aux file for `core` exists and is complete; return its
    path.  core = () is the pure-tower special case (synthesized, no GAP).
    Crash-consistent: resumes a partial aux at its last complete line and
    loops across GAP session ends -- voluntary (the HARVEST_* restart clauses)
    OR abnormal (an external kill, an OOM exit under the bounded workspace).
    ANY progress continues; only a session that harvested nothing counts as a
    failure, and even that is retried with backoff before raising.  A killed
    session is transient, and turning it into a raise made it a permanent
    `.tower_na` demotion at the caller (S24_REVIEW P0.1)."""
    aux_dir = aux_dir_for(source_dir)
    aux_dir.mkdir(parents=True, exist_ok=True)
    aux = aux_dir / (("EMPTY" if not core else combo_to_str(core)) + ".aux")
    if not core:
        if force or not aux.exists():
            aux.write_text("R 1 0 1 1 1  \nDONE 1\n", encoding="utf-8")
        return aux
    if force:
        aux.unlink(missing_ok=True)
        _aux_src_path(aux).unlink(missing_ok=True)
    src = source_path(source_dir, core)
    deduped, _ = read_two_headers(src)
    if deduped is None:
        raise FileNotFoundError(f"core source missing/broken: {src}")
    check_aux_provenance(aux, src, deduped, core)
    m = sum(d for d, _ in core)
    while True:
        status, k = _aux_scan(aux)
        if k > deduped:
            # NOT TowerUnsupported: a stale aux is an operator/consistency
            # problem to fix, never a capability refusal to record forever.
            raise RuntimeError(
                f"harvest {core}: aux has {k} lines but source # deduped: "
                f"{deduped} -- stale aux from another tree? delete {aux}")
        if status == "done":
            if k != deduped:
                raise RuntimeError(
                    f"harvest {core}: {k} lines vs # deduped: {deduped}")
            return aux
        if k:
            print(f"  [harvest] resuming {combo_to_str(core)} at line {k}",
                  file=sys.stderr)
        job = (f'ProcessCore("{gap_path(src)}", {m}, "{gap_path(aux)}", '
               f'{k});\n')
        rc, out, err = run_gap(_harvest_script(job),
                               "harvest_" + combo_to_str(core),
                               mem=gap_mem_flag())
        status2, k2 = _aux_scan(aux)
        if status2 == "done" or k2 > k:
            _harvest_progress()
            continue        # progress (voluntary restart, kill or OOM alike)
        if not _harvest_stall_retry(combo_to_str(core), rc):
            raise RuntimeError(
                f"harvest failed for {core}: rc={rc} lines {k}->{k2}, "
                f"no progress after {_HARVEST_STALL['n']} session(s) "
                f"(partial aux kept; re-run to resume)\n"
                f"stdout:{out[-2000:]}\nstderr:{err[-2000:]}")


def harvest_many(cores, source_dir, force=False):
    """Batch-harvest several cores, a few GAP sessions at most: jobs share
    one session until a restart clause fires, then the next session resumes
    the interrupted core at its last complete aux line and continues down
    the list (cross-batch resume).  Loops until every reachable core is
    DONE; a session that made no progress at all is retried with backoff
    (PRED_TOWER_HARVEST_RETRIES) before raising -- see harvest_core."""
    aux_dir = aux_dir_for(source_dir)
    aux_dir.mkdir(parents=True, exist_ok=True)
    if force:
        for core in cores:
            (aux_dir / (combo_to_str(core) + ".aux")).unlink(missing_ok=True)
            _aux_src_path(aux_dir / (combo_to_str(core) + ".aux")).unlink(
                missing_ok=True)
    prev_key, last_run = -1, None
    while True:
        jobs = []
        key = 0
        for core in cores:
            aux = aux_dir / (combo_to_str(core) + ".aux")
            src = source_path(source_dir, core)
            deduped = read_two_headers(src)[0]
            if deduped is None:
                continue
            check_aux_provenance(aux, src, deduped, core)
            status, k = _aux_scan(aux)
            key += k + (1 if status == "done" else 0)
            if status == "done":
                continue
            if k > deduped:
                raise RuntimeError(
                    f"harvest {core}: aux has {k} lines but source "
                    f"# deduped: {deduped} -- stale aux? delete {aux}")
            m = sum(d for d, _ in core)
            # CheckWorkspaceAfterCore: the only workspace poll that fires in
            # the many-small-cores regime (S24_REVIEW P0.3).
            jobs.append(f'if not HARVEST_STOP then ProcessCore('
                        f'"{gap_path(src)}", {m}, "{gap_path(aux)}", '
                        f'{k}); CheckWorkspaceAfterCore(); fi;')
        if not jobs:
            return
        if key <= prev_key:
            rc, out, err = last_run
            if not _harvest_stall_retry(f"batch ({len(jobs)} jobs left)", rc):
                raise RuntimeError(
                    f"batch harvest made no progress in "
                    f"{_HARVEST_STALL['n']} session(s) ({len(jobs)} jobs "
                    f"left): rc={rc}\n"
                    f"stdout:{out[-2000:]}\nstderr:{err[-2000:]}")
        else:
            _harvest_progress()
        prev_key = key
        last_run = run_gap(_harvest_script("\n".join(jobs)),
                           f"harvest_batch_{len(jobs)}", mem=gap_mem_flag())


def iter_aux(aux_path):
    """Stream the aux: yields one dict per "R" line (r, gord, nord, nbar,
    gvecs (list int), mats (tuple of row-tuple ints)).

    A GENERATOR, not a list: `[4,3]^4_[6,13]` is 7.5 M lines and slurping it
    cost 8-10 GB per core before the counting pass even started, although
    `_aux_scan` was deliberately written O(1) (S24_REVIEW P0.4c).  Callers
    that need the line count keep a counter; nothing needs random access."""
    with Path(aux_path).open("r", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if line.startswith("DONE"):
                break
            if not line.startswith("R "):
                continue
            parts = line.split(" ")
            _, idx, r, gord, nord, nbar = parts[:6]
            gvecs = [int(x) for x in parts[6].split(",")] if parts[6] else []
            mats = []
            if len(parts) > 7 and parts[7]:
                for mtxt in parts[7].split(";"):
                    mats.append(tuple(int(x) for x in mtxt.split(",")))
            yield {"i": int(idx), "r": int(r), "gord": int(gord),
                   "nord": int(nord), "nbar": int(nbar),
                   "gvecs": gvecs, "mats": tuple(mats)}


def load_aux(aux_path):
    """List form of `iter_aux` -- kept for ad-hoc/interactive use only; the
    production paths stream (memory)."""
    return list(iter_aux(aux_path))


# --- F2 machinery -----------------------------------------------------------

def rref_basis(vectors):
    """Fully-reduced RREF basis: distinct pivots (highest set bits), each
    pivot bit cleared from every other basis vector.  Canonical per span."""
    basis = []
    for v in vectors:
        for b in basis:
            if v ^ b < v:
                v ^= b
        if v:
            basis.append(v)
            basis.sort(reverse=True)
    for i in range(len(basis)):
        p = basis[i].bit_length() - 1
        for j in range(len(basis)):
            if j != i and (basis[j] >> p) & 1:
                basis[j] ^= basis[i]
    return tuple(sorted(basis, reverse=True))


def reduce_mod(w, basis):
    for b in basis:
        if w ^ b < w:
            w ^= b
    return w


class SubspaceTable:
    """All subspaces of F2^a: elements, RREF basis, support, coset reps."""
    _cache = {}

    def __new__(cls, a):
        if a in cls._cache:
            return cls._cache[a]
        self = super().__new__(cls)
        cls._cache[a] = self
        self.a = a
        full = (1 << a) - 1
        spaces = {frozenset([0])}
        frontier = [frozenset([0])]
        while frontier:
            nxt = []
            for S in frontier:
                for v in range(1, 1 << a):
                    if v not in S:
                        T = frozenset(x ^ w for x in S for w in (0, v))
                        if T not in spaces:
                            spaces.add(T)
                            nxt.append(T)
            frontier = nxt
        self.spaces = sorted(spaces, key=lambda S: (len(S), sorted(S)))
        self.index = {S: i for i, S in enumerate(self.spaces)}
        self.basis = [rref_basis(sorted(S)) for S in self.spaces]
        self.support = [self._or(S) for S in self.spaces]
        self.dim = [len(b) for b in self.basis]
        self.reps = []
        for b in self.basis:
            self.reps.append(tuple(w for w in range(1 << a)
                                   if reduce_mod(w, b) == w))
        self.full = full
        return self

    @staticmethod
    def _or(S):
        s = 0
        for x in S:
            s |= x
        return s


def vec_mat(v, M):
    """Row vector v (bitmask) times matrix M (tuple of row bitmasks)."""
    s = 0
    j = 0
    while v:
        if v & 1:
            s ^= M[j]
        v >>= 1
        j += 1
    return s


def rank_bits(vectors):
    basis = []
    for v in vectors:
        for b in basis:
            if v ^ b < v:
                v ^= b
        if v:
            basis.append(v)
            basis.sort(reverse=True)
    return len(basis)


# Generators of GL(d,2) as tuples of row bitmasks (row i = image of e_i).
GL_GENS = {
    1: [],
    2: [(2, 1), (3, 2)],                       # swap; e1 -> e1+e2
    3: [(2, 4, 1), (2, 1, 4), (3, 2, 4)],      # 3-cycle; swap; transvection
}
GL_ORDER = {1: 1, 2: 6, 3: 168}


class BlockCoords:
    """Coordinate side for a tower over elementary-abelian regular blocks.

    dims = sorted tuple of per-block F2-dimensions (1 = a [2,1] block,
    2 = a [4,2] V4 block, 3 = a C2^3 degree-8 block).  Coordinate space is
    F2^A, A = sum(dims); the acting group B = prod_d GL(d,2) wr S_{m_d}
    is given by A x A matrix generators; FPF validity = full per-block
    projection rank.  |A-group| = 2^A acts trivially (inner)."""
    _cache = {}

    def __new__(cls, dims):
        dims = tuple(sorted(dims))
        if dims in cls._cache:
            return cls._cache[dims]
        self = super().__new__(cls)
        cls._cache[dims] = self
        self.dims = dims
        self.A = sum(dims)
        offs = []
        o = 0
        for d in dims:
            offs.append(o)
            o += d
        self.offs = offs
        self.masks = [((1 << d) - 1) << o for d, o in zip(dims, offs)]
        ident = tuple(1 << j for j in range(self.A))
        gens = []
        by_dim = {}
        for i, d in enumerate(dims):
            by_dim.setdefault(d, []).append(i)
        order = 1
        for d, idxs in sorted(by_dim.items()):
            order *= GL_ORDER[d] ** len(idxs) * math.factorial(len(idxs))
            o0 = offs[idxs[0]]
            for g in GL_GENS[d]:
                rows = list(ident)
                for k in range(d):
                    rows[o0 + k] = g[k] << o0
                gens.append(tuple(rows))
            if len(idxs) >= 2:
                gens.append(self._block_perm(ident, offs, d,
                                             [idxs[0], idxs[1]]))
                if len(idxs) >= 3:
                    gens.append(self._block_perm(ident, offs, d, idxs))
        self.gens = gens
        self.order = order
        self._gen_code = None
        return self

    def gen_code(self, tab):
        """Per-generator subspace-permutation table: gen_code[gi][ci] = index
        of the image of subspace ci under coordinate generator gi.

        Depends only on the block dims, but was rebuilt from scratch in BOTH
        `_tower_orbits_brute` (on every orbit-memo miss) and `coord_side`
        (once).  At a = 6 that is 2,825 subspaces x |gens| frozenset images
        per miss.  BlockCoords instances are interned (`_cache`), so caching
        it here is shared by every line of every core in the process."""
        if self._gen_code is None:
            self._gen_code = [
                [tab.index[frozenset(vec_mat(x, T) for x in S)]
                 for S in tab.spaces]
                for T in self.gens]
        return self._gen_code

    @staticmethod
    def _block_perm(ident, offs, d, cycle_idxs):
        """Matrix cycling the listed same-dim blocks: b1->b2->...->b1."""
        rows = list(ident)
        for t, i in enumerate(cycle_idxs):
            j = cycle_idxs[(t + 1) % len(cycle_idxs)]
            for k in range(d):
                rows[offs[i] + k] = 1 << (offs[j] + k)
        return tuple(rows)

    def valid(self, vectors):
        """FPF: projection onto every block has full rank."""
        for mask, off, d in zip(self.masks, self.offs, self.dims):
            if rank_bits([(v & mask) >> off for v in vectors]) != d:
                return False
        return True


_ORBIT_MEMO = {}

# Below this config count the brute BFS is used instead of the
# subspace/double-coset enumerator.  The old hardcoded 2,000,000 was a guess
# and the crossover is far lower (S24_REVIEW 3.4): the brute path enumerates
# every valid (C, phi) and BFSes the Nbar x B action over it, so it is linear
# in the config count, while the subspace path is polynomial in the SUBSPACE
# count and reuses the global (C,P)/GL(q,2)/double-coset tables across lines
# and cores.  Measured (count-only, warm aux, identical classes AND class_sum
# at every threshold), seconds per CELL:
#     threshold      2,000,000    20,000     1,000       0
#   [2,1]^5_[4,3]^2      45.99      1.22      1.37     1.64
#   [2,1]^4_[4,3]^3   2,423.64     60.14     37.49    33.00
#   [2,1]^3_[4,3]^3         --     36.24      1.47     1.92
#   [2,1]^2_[4,3]^4         --    276.54     84.33    75.91
#   [2,1]_[4,3]^4 (a=1)   1.83      1.44      1.12     4.56
# 1,000 is the best compromise: 0 (always subspace) costs 2.5x on the a = 1
# mass path, and every value above ~1,000 pays the brute BFS on the deep-tower
# cells that dominate the a >= 2 giants.  At a = 1 the config space is
# 2^r + 1, so every line with r <= 9 (the overwhelming majority -- the
# harvested r-histograms top out at 8 on the m = 16..22 production cores)
# keeps taking exactly the same brute path it took before; an r >= 10 line
# switches to the enumerator, which at A = 1 only ever sees q <= 1.
# PRED_TOWER_BRUTE_PREF overrides; PRED_TOWER_METHOD still forces a path.
BRUTE_PREF = _env_int("PRED_TOWER_BRUTE_PREF", 1_000)

# Every memo in this module is a pure speedup, but one dispatch task walks 64
# cores x millions of lines x every kernel stratum, so the key sets are not a
# priori bounded and a task can run for days (S24_REVIEW section 3.4).  Cap
# them the way _INV_CACHE is capped: drop the whole table on overflow rather
# than grow without limit.  _MULT_TABLE gets a smaller cap because its VALUES
# are |GL(q,2)|-long lists (20,160 ints at q = 4), not single tuples.
_MEMO_MAX = _env_int("PRED_TOWER_ORBIT_MEMO", 200000)
_MULT_TABLE_MAX = max(_MEMO_MAX // 100, 1000)


def _memo_put(cache, key, value, cap=None):
    if len(cache) > (_MEMO_MAX if cap is None else cap):
        cache.clear()
    cache[key] = value
    return value


def tower_orbits(bc, r, mats, nbar=None, want_reps=True):
    """Orbits of Nbar x B on valid configs (C, A) for block coords bc.
    Returns (orbit_list, n_configs, n_orbits): orbit_list = [(code_idx, A,
    size)], canonical reps, sorted -- or None when want_reps is False, in
    which case only the two counts are built (the rep-free path is what
    lifts the enumerator past stratum q = 4; see dc_count).
    Dispatches brute BFS vs the subspace/double-coset enumerator;
    memoized on (bc.dims, r, mats).  PRED_TOWER_METHOD=brute|subspace
    forces a path; PRED_TOWER_XCHECK=1 dual-runs and compares."""
    key = (bc.dims, r, mats)
    hit = _ORBIT_MEMO.get(key)
    if hit is not None and (hit[0] is not None or not want_reps):
        return hit
    total = sum((1 << ((bc.A - d) * r)) * cnt
                for d, cnt in _dims_count(bc.A).items())
    force = os.environ.get("PRED_TOWER_METHOD")
    xcheck = os.environ.get("PRED_TOWER_XCHECK") == "1"
    if xcheck and total <= BRUTE_PREF:
        rb = _tower_orbits_brute(bc, r, mats)
        rs = _tower_orbits_subspace(bc, r, mats, nbar)
        rc = _tower_orbits_subspace(bc, r, mats, nbar, want_reps=False)
        if (len(rb[0]) != len(rs[0]) or rb[1] != rs[1]
                or sorted(s for _, _, s in rb[0])
                != sorted(s for _, _, s in rs[0])
                or rc[1:] != (rb[1], rb[2])):
            raise AssertionError(
                f"XCHECK mismatch dims={bc.dims} r={r}: "
                f"brute {len(rb[0])}/{rb[1]} vs subspace "
                f"{len(rs[0])}/{rs[1]} vs count-only {rc[2]}/{rc[1]}")
        return _memo_put(_ORBIT_MEMO, key, rb)
    if force == "subspace" or (force != "brute" and total > BRUTE_PREF):
        try:
            result = _tower_orbits_subspace(bc, r, mats, nbar,
                                            want_reps=want_reps)
        except TowerUnsupported:
            # The enumerator's REP mode needs the GL(q,2) element table, so a
            # q >= 5 stratum refuses (counting has the rep-free Burnside
            # route and does not).  When the config space is small enough for
            # the brute BFS, that is a strictly better answer than failing the
            # cell -- and lowering BRUTE_PREF must not turn a cell that used
            # to be computed by brute into a capability refusal.
            if force == "subspace" or total > MAX_CONFIGS_PER_LINE:
                raise
            result = _tower_orbits_brute(bc, r, mats)
    else:
        if total > MAX_CONFIGS_PER_LINE:
            raise TowerUnsupported(
                f"brute config space {total} over guard (dims={bc.dims}, "
                f"r={r}) and PRED_TOWER_METHOD=brute forced")
        result = _tower_orbits_brute(bc, r, mats)
    return _memo_put(_ORBIT_MEMO, key, result)


def _dims_count(A):
    """dim -> number of subspaces of F2^A of that dim (for size estim)."""
    return {d: gaussian_binom(A, d) for d in range(A + 1)}


def gaussian_binom(n, k):
    num = den = 1
    for i in range(k):
        num *= (1 << n) - (1 << i)
        den *= (1 << k) - (1 << i)
    return num // den


def _tower_orbits_brute(bc, r, mats):
    tab = SubspaceTable(bc.A)
    total = 0
    for ci in range(len(tab.spaces)):
        total += len(tab.reps[ci]) ** r
    if total > MAX_CONFIGS_PER_LINE:
        raise TowerUnsupported(
            f"config space {total} exceeds brute guard for dims={bc.dims}, "
            f"r={r}")

    valid = []
    for ci in range(len(tab.spaces)):
        reps = tab.reps[ci]
        cvecs = list(tab.basis[ci])
        if r == 0:
            if bc.valid(cvecs):
                valid.append((ci, ()))
            continue
        for A in itertools.product(reps, repeat=r):
            if bc.valid(cvecs + list(A)):
                valid.append((ci, A))
    valid_set = set(valid)

    # coordinate-gen images of each subspace (cached on the BlockCoords)
    gen_code = bc.gen_code(tab)

    def _xor_rows(A, mask):
        s = 0
        j = 0
        while mask:
            if mask & 1:
                s ^= A[j]
            mask >>= 1
            j += 1
        return s

    def neighbors(cfg):
        ci, A = cfg
        bas = tab.basis[ci]
        out = []
        for M in mats:
            A2 = tuple(reduce_mod(_xor_rows(A, M[i]), bas)
                       for i in range(r))
            out.append((ci, A2))
        for gi, T in enumerate(bc.gens):
            ci2 = gen_code[gi][ci]
            bas2 = tab.basis[ci2]
            A2 = tuple(reduce_mod(vec_mat(row, T), bas2) for row in A)
            out.append((ci2, A2))
        return out

    orbits = []
    seen = set()
    for cfg in valid:
        if cfg in seen:
            continue
        orb = {cfg}
        frontier = [cfg]
        while frontier:
            nxt = []
            for c in frontier:
                for nb in neighbors(c):
                    if nb not in orb:
                        if nb not in valid_set:
                            raise AssertionError(
                                f"action left valid set: {c} -> {nb} "
                                f"(dims={bc.dims}, r={r})")
                        orb.add(nb)
                        nxt.append(nb)
            frontier = nxt
        seen |= orb
        orbits.append((min(orb), len(orb)))
    orbits.sort(key=lambda t: t[0])
    return ([(ci, A, sz) for (ci, A), sz in orbits], len(valid), len(orbits))


# --- subspace-orbit / double-coset enumerator -------------------------------
# Config (C, phi) stratified by K = ker(phi) <= F2^r (codim q) and
# P = preimage of im(phi) (C <= P <= F2^A, dim P - dim C = q):
#   config <-> (K, (C,P), xi: V/K ~ P/C).
# Orbits of Nbar x B = sum over (K-orbit with stab image Abar <= GL(q,2))
# x ((C,P)-orbit with stab image Bbar) of double cosets Abar\GL(q,2)/Bbar
# (stabilizer (X,T) acts xi -> Xbar . xi . Tbar, row convention).
# Class sizes multiply: |orbit| = ksize * cpsize * |double coset|.

def mat_mul(M1, M2):
    return tuple(vec_mat(row, M2) for row in M1)


def group_closure(gens, dim, cap=200_000):
    ident = tuple(1 << i for i in range(dim))
    elems = {ident}
    frontier = [ident]
    while frontier:
        nxt = []
        for e in frontier:
            for g in gens:
                x = mat_mul(e, g)
                if x not in elems:
                    if len(elems) >= cap:
                        raise TowerUnsupported(
                            f"matrix group exceeds cap {cap}")
                    elems.add(x)
                    nxt.append(x)
        frontier = nxt
    return elems


_GLQ_CACHE = {}


def gl_elements(q):
    """Every element of GL(q,2), scanning all 2^(q^2) matrices.  Only the
    q <= 4 double-coset table method uses this; counting goes through
    dc_count and never builds the group."""
    if q in _GLQ_CACHE:
        return _GLQ_CACHE[q]
    if q > 4:
        raise TowerUnsupported(
            f"GL({q},2) element table unsupported (q > 4): "
            f"{gl_order(q):,} elements")
    out = []
    for rows in itertools.product(range(1 << q), repeat=q):
        if rank_bits(list(rows)) == q:
            out.append(tuple(rows))
    out.sort()
    _GLQ_CACHE[q] = out
    return out


def gen_subspaces(r, d):
    """All dim-d subspaces of F2^r as canonical fully-reduced RREF tuples
    (pivots = highest set bits, descending)."""
    if d == 0:
        yield ()
        return
    for pivots in itertools.combinations(range(r - 1, -1, -1), d):
        free = []
        for i, p in enumerate(pivots):
            free.append([j for j in range(p - 1, -1, -1)
                         if j not in pivots])
        for choice in itertools.product(
                *(range(1 << len(f)) for f in free)):
            rows = []
            for i, p in enumerate(pivots):
                v = 1 << p
                for k, j in enumerate(free[i]):
                    if choice[i] >> k & 1:
                        v |= 1 << j
                rows.append(v)
            yield tuple(rows)


def expr_in_basis(v, basis):
    """Coefficient bitmask of v over a distinct-pivot basis (desc order)."""
    coeff = 0
    for i, b in enumerate(basis):
        p = b.bit_length() - 1
        if (v >> p) & 1:
            coeff |= 1 << i
            v ^= b
    if v:
        raise AssertionError("vector not in span")
    return coeff


def _induced(M, kbasis, nppos):
    """q x q matrix induced by M (which stabilizes span(kbasis)) on the
    quotient, complement basis = std vectors at non-pivot positions."""
    rows = []
    for j in nppos:
        red = reduce_mod(vec_mat(1 << j, M), kbasis)
        w = 0
        for k, jp in enumerate(nppos):
            if (red >> jp) & 1:
                w |= 1 << k
        red2 = red
        for jp in nppos:
            red2 &= ~(1 << jp)
        if red2:
            raise AssertionError("reduction left non-complement bits")
        rows.append(w)
    return tuple(rows)


def _stab_image(elems, basis, nppos):
    """Image in GL(q,2) of the stabilizer of span(basis) within elems."""
    img = set()
    for M in elems:
        if all(reduce_mod(vec_mat(b, M), basis) == 0 for b in basis):
            img.add(_induced(M, basis, nppos))
    return img


def _nonpivot_positions(basis, width):
    piv = {b.bit_length() - 1 for b in basis}
    return [j for j in range(width) if j not in piv]


_COORD_MEMO = {}


def coord_side(bc):
    """The coordinate half of the stratification: valid (C,P) pairs bucketed
    by q = dim P/C, their B-orbits, and for each orbit the induced stabilizer
    image Bbar <= GL(q,2) plus the q-bit value table.  None of it depends on
    the core line -- only on the block dims -- yet it is the O(#subspaces^2)
    part of the enumerator (2,825 subspaces at a = 6, 29,212 at a = 7), so it
    is built once per BlockCoords and shared by every line of every core.
    -> {q: (n_pairs, [(ci, csize, cbasis, cpb, Bbar, val_table)])}."""
    hit = _COORD_MEMO.get(bc.dims)
    if hit is not None:
        return hit
    tab = SubspaceTable(bc.A)
    Belems = group_closure(bc.gens, bc.A, cap=10_000_000)
    if len(Belems) != bc.order:
        raise AssertionError(
            f"|B|={len(Belems)} != expected {bc.order} for dims={bc.dims}")
    n_sp = len(tab.spaces)
    elems_of = [frozenset(S) for S in tab.spaces]
    valid_p = [bc.valid(list(tab.basis[pi])) for pi in range(n_sp)]
    cp_by_q = {}
    for pi in range(n_sp):
        if not valid_p[pi]:
            continue
        for ci in range(n_sp):
            if tab.dim[ci] <= tab.dim[pi] and elems_of[ci] <= elems_of[pi]:
                q = tab.dim[pi] - tab.dim[ci]
                cp_by_q.setdefault(q, []).append((ci, pi))
    # gen image table for codes (cached on the BlockCoords)
    gen_code = bc.gen_code(tab)

    def cp_orbits(pairs):
        pairset = set(pairs)
        seen = set()
        out = []
        for pr in sorted(pairs):
            if pr in seen:
                continue
            orb = {pr}
            frontier = [pr]
            while frontier:
                nxt = []
                for (ci, pi) in frontier:
                    for gi in range(len(bc.gens)):
                        nb = (gen_code[gi][ci], gen_code[gi][pi])
                        if nb not in orb:
                            if nb not in pairset:
                                raise AssertionError("CP action escape")
                            orb.add(nb)
                            nxt.append(nb)
                frontier = nxt
            seen |= orb
            out.append((min(orb), len(orb)))
        return out

    out = {}
    for q, pairs in cp_by_q.items():
        cps = cp_orbits(pairs)
        if sum(s for _, s in cps) != len(pairs):
            raise AssertionError(f"(C,P) orbits don't partition at q={q}")
        rows = []
        for (ci, pi), csize in cps:
            cbasis = tab.basis[ci]
            cpb = rref_basis([reduce_mod(b, cbasis) for b in tab.basis[pi]])
            # Bbar via stabilizer of BOTH C and P
            img = set()
            for T in Belems:
                if (all(reduce_mod(vec_mat(b, T), cbasis) == 0
                        for b in cbasis)
                        and all(expr_seq_ok(vec_mat(b, T), cbasis, cpb)
                                for b in tab.basis[pi])):
                    img.add(_induced_cp(T, cbasis, cpb))
            # q-bit coord -> canonical F2^A rep mod C
            vt = []
            for w in range(1 << q):
                val = 0
                for k in range(len(cpb)):
                    if (w >> k) & 1:
                        val ^= cpb[k]
                vt.append(reduce_mod(val, cbasis))
            rows.append((ci, csize, cbasis, cpb, frozenset(img), vt))
        out[q] = (len(pairs), rows)
    _COORD_MEMO[bc.dims] = out
    return out


def _tower_orbits_subspace(bc, r, mats, nbar=None, want_reps=True):
    coord = coord_side(bc)
    Nelems = group_closure(mats, r) if r else {()}
    if nbar is not None and len(Nelems) != nbar:
        raise AssertionError(
            f"|Nbar|={len(Nelems)} != harvested {nbar}")

    # ---- kernel side per q ----
    def kernel_orbits(q):
        dim = r - q
        cnt = gaussian_binom(r, dim)
        if cnt > 3_000_000:
            raise TowerUnsupported(
                f"kernel stratum too large: [{r} choose {dim}]_2 = {cnt}")
        subs = set(gen_subspaces(r, dim))
        seen = set()
        out = []
        for K in sorted(subs):
            if K in seen:
                continue
            orb = {K}
            frontier = [K]
            while frontier:
                nxt = []
                for kb in frontier:
                    for M in mats:
                        nb = rref_basis([vec_mat(v, M) for v in kb])
                        if nb not in orb:
                            orb.add(nb)
                            nxt.append(nb)
                frontier = nxt
            seen |= orb
            out.append((min(orb), len(orb)))
        return out

    orbit_entries = []
    n_configs = 0
    n_orbits = 0
    qmax = min(r, bc.A)
    for q in range(qmax + 1):
        if q not in coord:
            continue
        n_pairs, cp_data = coord[q]
        surj = 1
        for i in range(q):
            surj *= (1 << r) - (1 << i)
        if surj != gaussian_binom(r, q) * gl_order(q):
            raise AssertionError("surjection/kernel count mismatch")
        n_configs += surj * n_pairs
        kos = kernel_orbits(q)
        # both sides must be exact partitions -- with the GL(q,2) torsor in
        # the middle that is what makes the orbit sizes below sum to the
        # stratum's config count (the identity process_target relies on when
        # it derives class_sum without materializing reps).  The (C,P) side
        # is checked in coord_side, where it is built.
        if sum(s for _, s in kos) != gaussian_binom(r, q):
            raise AssertionError(f"kernel orbits don't partition at q={q}")
        for K, ksize in kos:
            nppos = _nonpivot_positions(K, r)
            Abar = frozenset(_stab_image(Nelems, K, nppos)) if r \
                else frozenset({()})
            if not want_reps:
                for _ci, _csize, _cb, _cpb, Bbar, _vt in cp_data:
                    n_orbits += dc_count_checked(q, Abar, Bbar)
                continue
            # projection of each std basis vector of V into F2^q coords
            us = []
            for i in range(r):
                red = reduce_mod(1 << i, K)
                u = 0
                for k, jp in enumerate(nppos):
                    if (red >> jp) & 1:
                        u |= 1 << k
                us.append(u)
            for ci, csize, _cb, _cpb, Bbar, vt in cp_data:
                for xi, dcsize in dc_reps(q, Abar, Bbar):
                    arows = tuple(vt[vec_mat(u, xi)] for u in us)
                    orbit_entries.append(
                        ((ci, arows), ksize * csize * dcsize))
    if not want_reps:
        return (None, n_configs, n_orbits)
    orbit_entries.sort(key=lambda t: t[0])
    return ([(ci, A, sz) for (ci, A), sz in orbit_entries], n_configs,
            len(orbit_entries))


_SG_CACHE = {}


def small_gens(elems, dim):
    """Small generating subset of a matrix group given as a full set."""
    key = (dim, elems if isinstance(elems, frozenset) else frozenset(elems))
    if key in _SG_CACHE:
        return _SG_CACHE[key]
    ident = tuple(1 << i for i in range(dim))
    gens = []
    span = {ident}
    for e in sorted(elems):
        if e not in span:
            gens.append(e)
            span = group_closure(gens, dim, cap=len(elems) + 1)
            if len(span) == len(elems):
                break
    _SG_CACHE[key] = gens
    return gens


_DC_CACHE = {}
_GL_IDX = {}
_MULT_TABLE = {}


def gl_index(q):
    if q not in _GL_IDX:
        els = gl_elements(q)
        _GL_IDX[q] = (els, {m: i for i, m in enumerate(els)})
    return _GL_IDX[q]


def mult_table(q, side, g):
    """Index permutation of GL(q,2) under left ('L': x -> g.x) or right
    ('R': x -> x.g) multiplication by g.  Cached per generator matrix."""
    key = (q, side, g)
    hit = _MULT_TABLE.get(key)
    if hit is None:
        els, idx = gl_index(q)
        if side == "L":
            hit = [idx[mat_mul(g, x)] for x in els]
        else:
            hit = [idx[mat_mul(x, g)] for x in els]
        _memo_put(_MULT_TABLE, key, hit, cap=_MULT_TABLE_MAX)
    return hit


def double_cosets(q, Abar, Bbar, glq):
    """[(canonical rep, size)] of Abar \\ GL(q,2) / Bbar via cached
    index-permutation tables.  Cached on the stabilizer-image pair —
    the decomposition is line-independent."""
    key = (q, Abar, Bbar)
    if key in _DC_CACHE:
        return _DC_CACHE[key]
    els, _idx = gl_index(q)
    tabs = ([mult_table(q, "L", a) for a in small_gens(Abar, q)]
            + [mult_table(q, "R", b) for b in small_gens(Bbar, q)])
    n = len(els)
    visited = bytearray(n)
    out = []
    for s in range(n):
        if visited[s]:
            continue
        visited[s] = 1
        stack = [s]
        size = 0
        while stack:
            x = stack.pop()
            size += 1
            for tb in tabs:
                y = tb[x]
                if not visited[y]:
                    visited[y] = 1
                    stack.append(y)
        out.append((els[s], size))
    return _memo_put(_DC_CACHE, key, out)


# --- large-q double cosets --------------------------------------------------
#
# `double_cosets` above needs the full element list of GL(q,2): 2^(q^2)
# candidates scanned, |GL(q,2)| kept, plus an index dict and one
# |GL(q,2)|-long permutation table per generator.  That is why the stratum
# loop used to stop at q = 4 (20,160 elements): q = 5 is 9,999,360, q = 6 is
# 2.0e10, q = 7 is 1.6e14.  Two replacements, neither of which builds the
# group:
#
#   COUNT  dc_count(q, A, B) -- Burnside on the A x B action x -> a.x.b^-1:
#     #(A\G/B) = 1/(|A||B|) * sum_{a in A} |C_G(a)| * #{b in B : b ~_G a}
#     because {x : x^-1.a.x = b} is either empty or a coset of C_G(a).
#     G-conjugacy of a and b is decided by the rational canonical form (the
#     F2[x]-module structure of F2^q), and |C_G(a)| comes from the same data
#     by the classical automorphism count for a module over a discrete
#     valuation ring.  Cost O(|A| + |B|) matrix invariants at ANY q, which is
#     all the header numbers need: `# deduped:` is the orbit COUNT and
#     `# class_sum:` is n! * (config count) / denom, both rep-free.
#
#   REPS   dc_reps(q, A, B) -- only emission needs representatives.  Up to
#     q = 4 the table method above; at q = 5 an orbit BFS over packed
#     q^2-bit matrices with a bytearray visited map (no element list, no
#     index dict, 33.5 MB at q = 5), enumerating GL(q,2) in lex order so the
#     canonical rep is the same lex-minimum the table method picks.  Beyond
#     the scan cap the rep path raises (counting is unaffected).

def gl_order(q):
    """|GL(q,2)|."""
    n = 1
    for i in range(q):
        n *= (1 << q) - (1 << i)
    return n


def poly_rem(a, b):
    """Remainder of a mod b in F2[x] (bitmask coefficients, bit i = x^i)."""
    db = b.bit_length() - 1
    while a.bit_length() - 1 >= db and a:
        a ^= b << (a.bit_length() - 1 - db)
    return a


_IRRED_CACHE = {}


def irreducibles(maxdeg):
    """Monic irreducible polynomials over F2 of degree 1..maxdeg, as
    bitmasks, in increasing degree order."""
    if maxdeg in _IRRED_CACHE:
        return _IRRED_CACHE[maxdeg]
    out = []
    for d in range(1, maxdeg + 1):
        for tail in range(1 << d):
            p = (1 << d) | tail
            if d > 1 and not p & 1:
                continue                      # divisible by x
            if all(poly_rem(p, f) for f in out
                   if f.bit_length() - 1 <= d // 2):
                out.append(p)
    _IRRED_CACHE[maxdeg] = out
    return out


def mat_xor(M1, M2):
    return tuple(a ^ b for a, b in zip(M1, M2))


_INV_CACHE = {}
_INV_CACHE_MAX = int(os.environ.get("PRED_TOWER_INV_CACHE", "1000000"))


def conj_invariant(M, q):
    """GL(q,2)-conjugacy invariant of M: the elementary divisors of the
    F2[x]-module F2^q, as a sorted tuple of (irreducible f, lam') pairs
    where lam'_i = #{Jordan blocks for f of size >= i}.  Similarity over a
    field is classified exactly by this data."""
    key = (q, M)
    hit = _INV_CACHE.get(key)
    if hit is not None:
        return hit
    if len(_INV_CACHE) > _INV_CACHE_MAX:
        # one batch task walks many cores x lines x kernels, so the set of
        # stabilizer images it meets is not a priori bounded; the cache is a
        # pure speedup, so drop it rather than grow without limit.
        _INV_CACHE.clear()
    ident = tuple(1 << i for i in range(q))
    pw = [ident]
    for _ in range(q):
        pw.append(mat_mul(pw[-1], M))
    zero = (0,) * q
    inv = []
    rem = q
    for f in irreducibles(q):
        d = f.bit_length() - 1
        if d > rem:
            continue
        N = zero
        g = f
        i = 0
        while g:
            if g & 1:
                N = mat_xor(N, pw[i])
            g >>= 1
            i += 1
        k = q - rank_bits(list(N))
        if not k:
            continue
        ks = [0, k]
        cur = N
        while True:
            cur = mat_mul(cur, N)
            k = q - rank_bits(list(cur))
            if k == ks[-1]:
                break
            ks.append(k)
        lamp = []
        for i in range(1, len(ks)):
            step = ks[i] - ks[i - 1]
            if step % d:
                raise AssertionError(
                    f"kernel jump {step} not a multiple of deg {d}")
            lamp.append(step // d)
        inv.append((f, tuple(lamp)))
        rem -= d * sum(lamp)
        if not rem:
            break
    if rem:
        raise AssertionError(
            f"elementary divisors cover {q - rem} of {q} dimensions")
    inv = tuple(sorted(inv))
    _INV_CACHE[key] = inv
    return inv


def centralizer_order(inv):
    """|C_{GL(q,2)}(M)| from conj_invariant(M, q).  Per irreducible f of
    degree d the f-primary part is a module over a DVR with residue field of
    size Q = 2^d and Jordan partition lam (lam' = conjugate), and
      |Aut| = Q^{sum_i (lam'_i)^2} * prod_i prod_{k=1..m_i} (1 - Q^-k),
    m_i = #{parts of lam equal to i} = lam'_i - lam'_{i+1} (Macdonald II.1;
    the classical count of automorphisms of a finite abelian p-group).
    Distinct primary components centralize independently, so the orders
    multiply."""
    tot = 1
    for f, lamp in inv:
        Q = 1 << (f.bit_length() - 1)
        e = sum(x * x for x in lamp)
        prod = 1
        for i, x in enumerate(lamp):
            mi = x - (lamp[i + 1] if i + 1 < len(lamp) else 0)
            for k in range(1, mi + 1):
                prod *= Q ** k - 1
                e -= k
        tot *= Q ** e * prod
    return tot


_DC_COUNT_CACHE = {}


def dc_count(q, Abar, Bbar):
    """Exact #(Abar \\ GL(q,2) / Bbar) at any q, no element list (Burnside;
    see the block comment above)."""
    if q == 0:
        return 1
    key = (q, Abar, Bbar)
    hit = _DC_COUNT_CACHE.get(key)
    if hit is not None:
        return hit
    cnt_b = {}
    for b in Bbar:
        iv = conj_invariant(b, q)
        cnt_b[iv] = cnt_b.get(iv, 0) + 1
    tot = 0
    for a in Abar:
        iv = conj_invariant(a, q)
        c = cnt_b.get(iv)
        if c:
            tot += centralizer_order(iv) * c
    den = len(Abar) * len(Bbar)
    if tot % den:
        raise AssertionError(
            f"Burnside double-coset count not integral (q={q}, "
            f"|A|={len(Abar)}, |B|={len(Bbar)})")
    return _memo_put(_DC_COUNT_CACHE, key, tot // den)


_DC_XCHECKED = set()


def dc_count_checked(q, Abar, Bbar):
    """`dc_count` with the count-mode cross-check the emission path gets for
    free (S24_REVIEW section 2).

    `PRED_TOWER_DCCHECK` used to live only in `dc_reps`, which production
    stubs never reach -- so the rep-free Burnside formula, the thing that
    carries `# deduped:` at every q, ran completely unchecked on real data.
    Here it is verified against the enumerated double cosets once per distinct
    (q, Abar, Bbar) key at q <= 4, where the element table is cheap
    (|GL(4,2)| = 20,160) and the tables are cached anyway.  q >= 5 has no
    independent enumerator to compare against (that is why the count exists),
    so it stays unchecked there by construction."""
    n = dc_count(q, Abar, Bbar)
    if (0 < q <= 4 and os.environ.get("PRED_TOWER_DCCHECK") != "0"
            and (q, Abar, Bbar) not in _DC_XCHECKED):
        if len(_DC_XCHECKED) > _MEMO_MAX:
            _DC_XCHECKED.clear()
        _DC_XCHECKED.add((q, Abar, Bbar))
        enum = double_cosets(q, Abar, Bbar, gl_elements(q))
        if len(enum) != n:
            raise AssertionError(
                f"count-mode double-coset mismatch at q={q}: Burnside {n} "
                f"vs enumerated {len(enum)} (|A|={len(Abar)}, "
                f"|B|={len(Bbar)})")
        if sum(s for _, s in enum) != gl_order(q):
            raise AssertionError(
                f"double-coset sizes sum to {sum(s for _, s in enum)} "
                f"!= |GL({q},2)|")
    return n


# Widest matrix the packed-bitmap rep scan will index: q^2 bits of visited
# map (q = 5 -> 33.5 MB).  Counting is unaffected by this cap.
DC_SCAN_MAX_BITS = int(os.environ.get("PRED_TOWER_DC_SCAN_BITS", "25"))


def _gl_lex(q):
    """GL(q,2) as packed ints in lex order of the row tuple (row 0 in the
    high bits), built row by row -- never materialized as a list.  `span` is
    a bitmask over F2^q of the vectors already spanned, so a row is legal
    exactly when its bit is clear."""
    full = 1 << q
    stack = [(0, 0, 1)]                    # (depth, packed prefix, span)
    while stack:
        depth, acc, span = stack.pop()
        if depth == q:
            yield acc
            continue
        nxt = depth + 1
        for v in range(full - 1, 0, -1):   # descending push -> ascending pop
            if (span >> v) & 1:
                continue
            if nxt == q:
                stack.append((nxt, (acc << q) | v, 0))
                continue
            s2, m = span, span
            while m:
                b = m & -m
                s2 |= 1 << ((b.bit_length() - 1) ^ v)
                m ^= b
            stack.append((nxt, (acc << q) | v, s2))


def _dc_reps_scan(q, Abar, Bbar):
    """[(rep, size)] of Abar \\ GL(q,2) / Bbar by orbit BFS over packed
    matrices.  Same canonical rep (lex-minimum of the orbit) and same order
    as the table method, so the two are byte-comparable where both run."""
    bits = q * q
    if bits > DC_SCAN_MAX_BITS:
        raise TowerUnsupported(
            f"double-coset representatives at q={q} need a {bits}-bit "
            f"visited map (cap {DC_SCAN_MAX_BITS}); counting is exact at "
            f"this q but emission is not supported -- run the cell as a stub")
    mask = (1 << q) - 1
    shifts = [(q - 1 - i) * q for i in range(q)]
    agens = [a for a in small_gens(Abar, q)]
    # right generators as vector tables: row v -> v.b
    btabs = [[vec_mat(v, b) for v in range(1 << q)]
             for b in small_gens(Bbar, q)]
    visited = bytearray(1 << bits)
    out = []
    for seed in _gl_lex(q):
        if visited[seed]:
            continue
        visited[seed] = 1
        stack = [seed]
        size = 0
        while stack:
            x = stack.pop()
            size += 1
            rows = [(x >> s) & mask for s in shifts]
            for a in agens:
                y = 0
                for arow in a:
                    v = 0
                    m = arow
                    j = 0
                    while m:
                        if m & 1:
                            v ^= rows[j]
                        m >>= 1
                        j += 1
                    y = (y << q) | v
                if not visited[y]:
                    visited[y] = 1
                    stack.append(y)
            for tb in btabs:
                y = 0
                for v in rows:
                    y = (y << q) | tb[v]
                if not visited[y]:
                    visited[y] = 1
                    stack.append(y)
        out.append((tuple((seed >> s) & mask for s in shifts), size))
    return out


def dc_reps(q, Abar, Bbar):
    """Double-coset representatives + sizes, table method up to q = 4 and
    the packed scan above beyond it.  Always cross-checked against the
    rep-free count (PRED_TOWER_DCCHECK=0 to skip)."""
    if q == 0:
        return [((), 1)]
    key = (q, Abar, Bbar)
    hit = _DC_CACHE.get(key)
    if hit is None:
        if q <= 4:
            hit = double_cosets(q, Abar, Bbar, gl_elements(q))
        else:
            hit = _dc_reps_scan(q, Abar, Bbar)
            _memo_put(_DC_CACHE, key, hit)
        if os.environ.get("PRED_TOWER_DCCHECK") != "0":
            want = dc_count(q, Abar, Bbar)
            if len(hit) != want:
                raise AssertionError(
                    f"double-coset count mismatch at q={q}: enumerated "
                    f"{len(hit)} vs Burnside {want}")
            if sum(s for _, s in hit) != gl_order(q):
                raise AssertionError(
                    f"double-coset sizes sum to {sum(s for _, s in hit)} "
                    f"!= |GL({q},2)|")
    return hit


def expr_seq_ok(v, cbasis, cpb):
    """True iff v lies in span(cbasis + cpb) (i.e. in P)."""
    v = reduce_mod(reduce_mod(v, cbasis), cpb)
    return v == 0


def _induced_cp(T, cbasis, cpb):
    """Induced q x q matrix of T on P/C, complement basis cpb."""
    rows = []
    for b in cpb:
        red = reduce_mod(vec_mat(b, T), cbasis)
        rows.append(expr_in_basis(red, cpb))
    return tuple(rows)


# --- per-target counting / emission -----------------------------------------

# tower-coordinate species: F2-dim -> (degree, tg index).  dim 3 (a regular
# C2^3 block of degree 8) is wired in the math but not yet given a tg index.
DIM_SPECIES = {1: (2, 1), 2: (4, 2)}
SPECIES_DIM = {v: k for k, v in DIM_SPECIES.items()}


def block_decoration(w, bc, m):
    """Cycle text for coordinate value w: on the block of dim d at point
    offset p, value v acts on its 2^d regular points by XOR."""
    parts = []
    p = m
    for d, off in zip(bc.dims, bc.offs):
        deg = 1 << d
        v = (w >> off) & (deg - 1)
        if v:
            for i in range(deg):
                if i < (i ^ v):
                    parts.append(f"({p + i + 1},{p + (i ^ v) + 1})")
        p += deg
    return "".join(parts)


def process_target(core, blocks, source_dir, emit_path=None, check=True,
                   stub=False):
    """Count (and optionally emit) the tower over `core` with coordinate
    `blocks` (tuple of F2-dims, e.g. (1,1,2) = [2,1]^2 u [4,2]).
    Returns result dict.

    `stub=True` (with an emit_path) writes the COUNT-ONLY form: the same
    header block plus a `# tower_stub: 1` marker and no generator lines.  The
    production build routes the whole tower bucket this way (S24_HANDOFF B.1,
    user decision 2026-07-31) -- resume, the source-of-truth recount and the
    labelled harvest all read only `# deduped:` / `# class_sum:`, so a stub is
    a complete answer for everything except a consumer that streams generator
    lines.

    Memory is flat in the class count in BOTH modes (S24_REVIEW P0.4b/c): the
    aux is streamed, and emission is TWO PASSES over it -- pass 1 counts with
    `want_reps=False`, pass 2 (inside `body()`) re-streams the aux in lockstep
    with the source generator lines and recomputes the orbit reps line by
    line.  Recomputation is a memo hit for every repeated (dims, r, mats) key,
    which is the common case; what it buys is that the 62.9 M rep tuples of
    `[2,1]_[4,3]^5` are never all resident.  The correctness bar is unchanged:
    identical `# deduped:` / `# class_sum:` headers and identical bodies."""
    t0 = time.time()
    bc = BlockCoords(blocks)
    if bc.A > TOWER_MAX_A:
        raise TowerUnsupported(
            f"coordinate width {bc.A} > {TOWER_MAX_A} unsupported")
    for d in set(blocks):
        if DIM_SPECIES[d] in core:
            # N_{S_n} then contains core<->coordinate block swaps that the
            # Nbar x B quotient misses (caught by the 2026-07-17 sweep:
            # every such cell overcounted, class_sum exactly 2x).  The
            # maximal-tower decomposition is always available instead.
            raise RuntimeError(
                f"species {DIM_SPECIES[d]} appears in BOTH core and "
                "coordinates — move all its blocks into the coordinates")
    target = tuple(sorted(core + tuple(DIM_SPECIES[d] for d in blocks)))
    m = sum(d for d, _ in core)
    n = m + sum(1 << d for d in blocks)
    aux = harvest_core(core, source_dir)
    src = source_path(source_dir, core) if core else None

    n_fact = math.factorial(n)
    tab = SubspaceTable(bc.A)
    total_classes = 0
    total_configs = 0
    class_sum = Fraction(0)
    n_recs = 0

    # Pass 1: counts only, never reps -- see the docstring.
    for rec in iter_aux(aux):
        if n_recs and n_recs % 200 == 0:
            print(f"  ..{n_recs} lines, {total_classes:,} classes",
                  file=sys.stderr)
        n_recs += 1
        _reps, nconf, norb = tower_orbits(bc, rec["r"], rec["mats"],
                                          nbar=rec["nbar"], want_reps=False)
        total_classes += norb
        total_configs += nconf
        denom = (1 << bc.A) * bc.order * rec["nord"]
        # The orbits partition the valid configs, so the labelled sum over
        # them collapses to one term -- which is also what lets a count-only
        # line (no reps materialized) carry a full class_sum.
        class_sum += Fraction(n_fact * nconf, denom)

    if core:
        # Cheap re-verification of what harvest_core already enforced (aux
        # DONE count == source `# deduped:`), on the lines actually consumed.
        # Plain RuntimeError on purpose: a mismatch means the aux and the
        # source disagree -- an operator/provenance problem to fix, NOT a
        # capability refusal to freeze into a `.tower_na` marker.
        deduped_src, _ = read_two_headers(src)
        if deduped_src != n_recs:
            raise RuntimeError(f"aux/source mismatch for {core}: "
                               f"{n_recs} vs {deduped_src}")

    if class_sum.denominator != 1:
        raise AssertionError(f"class_sum not integral for {target}")
    class_sum = class_sum.numerator

    result = {"combo": combo_to_str(target), "core": combo_to_str(core),
              "blocks": "+".join(str(d) for d in bc.dims), "n": n,
              "classes": total_classes, "candidates": total_configs,
              "class_sum": class_sum}

    def headers_for(extra=()):
        return [
            f"# combo: {combo_header(target)}",
            f"# candidates: {total_configs}",
            f"# deduped: {total_classes}",
            f"# class_sum: {class_sum}",
            "# elapsed_ms: __ELAPSED__",
            "# engine: c2_tower",
            f"# core: {combo_to_str(core) if core else '(empty)'} "
            f"blocks={'+'.join(str(d) for d in bc.dims)}",
        ] + list(extra)

    if emit_path and stub:
        _emit_with_elapsed(emit_path, headers_for(["# tower_stub: 1"]),
                           lambda: iter(()), t0)
        result["output_path"] = str(emit_path)
        result["stub"] = True
    elif emit_path:
        state = {"cnt": 0}

        def body():
            if core:
                lines = iter_gen_lines(src)
            else:
                lines = iter(["[]"])
            # Pass 2: aux and source streamed in lockstep, reps recomputed per
            # line (memoized).  `zip` stops at the shorter stream, and the
            # emitted-vs-counted check after `_emit_with_elapsed` catches any
            # short read, so a truncated aux cannot silently drop classes.
            for rec in iter_aux(aux):
                reps, nconf, norb = tower_orbits(bc, rec["r"], rec["mats"],
                                                 nbar=rec["nbar"],
                                                 want_reps=True)
                if check:
                    # per-line self-check (was in the counting pass while it
                    # held reps): orbit count and orbit sizes vs the config
                    # count that fed class_sum.
                    if len(reps) != norb:
                        raise AssertionError(
                            f"orbit count {norb} != {len(reps)} reps on line "
                            f"{rec['i']} of {core}")
                    if sum(sz for _, _, sz in reps) != nconf:
                        raise AssertionError(
                            f"orbit sizes don't sum to config count on line "
                            f"{rec['i']} of {core}")
                line = next(lines)
                gens = split_top_gens(line)
                if len(gens) != len(rec["gvecs"]):
                    raise ValueError(
                        f"line {rec['i']}: {len(gens)} gens vs "
                        f"{len(rec['gvecs'])} harvested images")
                chunks = []
                for ci, A, _sz in reps:
                    bas = tab.basis[ci]
                    out = []
                    for k, g in enumerate(gens):
                        w = 0
                        gv = rec["gvecs"][k]
                        j = 0
                        while gv:
                            if gv & 1:
                                w ^= A[j]
                            gv >>= 1
                            j += 1
                        w = reduce_mod(w, bas)
                        dec = block_decoration(w, bc, m)
                        out.append((g if g != "()" else "") + dec or "()")
                    for b in bas:
                        out.append(block_decoration(b, bc, m))
                    state["cnt"] += 1
                    chunks.append("[" + ",".join(out) + "]\n")
                yield "".join(chunks)

        _emit_with_elapsed(emit_path, headers_for(), body, t0)
        if state["cnt"] != total_classes:
            Path(emit_path).unlink(missing_ok=True)
            raise AssertionError(
                f"emitted {state['cnt']} != counted {total_classes}")
        result["output_path"] = str(emit_path)
        result["stub"] = False

    result["elapsed_s"] = round(time.time() - t0, 3)
    return result


# --- CSV validation ---------------------------------------------------------

_CSV = None


def csv_table():
    global _CSV
    if _CSV is None:
        import csv as _csvmod
        _CSV = {}
        import gzip as _gz
        opener = _gz.open if CSV_PATH.suffix == ".gz" else open
        with opener(CSV_PATH, "rt", newline="", encoding="utf-8") as f:
            for row in _csvmod.DictReader(f):
                _CSV[parse_combo(row["combo"])] = (
                    int(row["classes"]), int(row["labelled_sum"]))
    return _CSV


def validate_result(res):
    """-> (status, expected) status in PASS/FAIL/n-a."""
    tbl = csv_table()
    key = parse_combo(res["combo"])
    if key not in tbl:
        return "n/a", None
    cls, lab = tbl[key]
    ok = (cls == res["classes"] and lab == res["class_sum"])
    return ("PASS" if ok else "FAIL"), (cls, lab)


# --- GAP oracle (small n): pairwise RA + structure check --------------------

ORACLE_GAP = r'''
path := "__PATH__";; n := __N__;; expected := __EXPECTED__;;
degs := __DEGS__;;   # sorted orbit-size multiset the classes must have
inp := InputTextFile(path);;
groups := [];;
line := ReadLine(inp);;
while line <> fail do
  NormalizeWhitespace(line);
  if Length(line) > 0 and line[1] = '[' then
    Add(groups, Group(EvalString(line)));
  fi;
  line := ReadLine(inp);
od;;
CloseStream(inp);;
bad := 0;;
if Length(groups) <> expected then
  Print("ORACLE FAIL count ", Length(groups), " vs ", expected, "\n");
  bad := bad + 1;
fi;
for i in [1..Length(groups)] do
  orbs := SortedList(List(Orbits(groups[i], [1..n]), Length));
  if orbs <> degs then
    Print("ORACLE FAIL line ", i, " orbits ", orbs, "\n");
    bad := bad + 1;
  fi;
od;
S := SymmetricGroup(n);;
for i in [1..Length(groups)] do
  for j in [i+1..Length(groups)] do
    if Size(groups[i]) = Size(groups[j]) then
      if RepresentativeAction(S, groups[i], groups[j]) <> fail then
        Print("ORACLE FAIL conjugate pair ", i, " ", j, "\n");
        bad := bad + 1;
      fi;
    fi;
  od;
od;
lab := Sum(groups, g -> Factorial(n) / Size(Normalizer(S, g)));;
Print("ORACLE labelled ", lab, "\n");
if bad = 0 then Print("ORACLE PASS ", Length(groups), " classes\n"); fi;
QUIT;
'''


def run_oracle(res):
    target = parse_combo(res["combo"])
    degs = sorted(d for d, _ in target)
    out_path = res.get("output_path")
    if not out_path:
        raise ValueError("oracle needs an emitted file (--emit)")
    if res["classes"] > 400:
        raise ValueError("oracle capped at 400 classes (O(k^2) RA)")
    script = (ORACLE_GAP
              .replace("__PATH__", gap_path(out_path))
              .replace("__N__", str(res["n"]))
              .replace("__EXPECTED__", str(res["classes"]))
              .replace("__DEGS__", str(degs)))
    rc, out, err = run_gap(script, "oracle_" + res["combo"], timeout=3600)
    ok = "ORACLE PASS" in out
    lab = None
    m = re.search(r"ORACLE labelled (\d+)", out)
    if m:
        lab = int(m.group(1))
    lab_ok = (lab == res["class_sum"])
    return {"oracle_pass": ok and lab_ok, "oracle_labelled": lab,
            "gap_output": out.strip()[-2000:]}


# --- sweep mode -------------------------------------------------------------

def sweep(n_max, a_max, b_max, source_dir):
    """Validate every CSV cell core + [2,1]^a + [4,2]^b for (2,1)-free
    cores with degree <= n_max (plus pure towers), count-only.  Cores may
    themselves contain [4,2] blocks, so many cells get validated via TWO
    decompositions (V4-in-core vs V4-as-coordinate) — a consistency gate."""
    tbl = csv_table()
    cores = sorted({k for k in tbl
                    if k and (2, 1) not in k
                    and sum(d for d, _ in k) <= n_max})
    harvest_many(cores, source_dir)
    results = []
    n_pass = n_fail = n_skip = 0
    for core in [()] + cores:
        for a in range(0, a_max + 1):
            for b in range(0, b_max + 1):
                if a + b == 0 or a + 2 * b > 6:
                    continue
                if b and (4, 2) in core:
                    continue     # species split core/coords is invalid
                target = tuple(sorted(core + ((2, 1),) * a + ((4, 2),) * b))
                if target not in tbl:
                    continue
                blocks = (1,) * a + (2,) * b
                try:
                    res = process_target(core, blocks, source_dir)
                except (RuntimeError, FileNotFoundError) as e:
                    n_skip += 1
                    results.append(
                        (combo_to_str(target), "skip", str(e)[:100]))
                    continue
                status, exp = validate_result(res)
                if status == "PASS":
                    n_pass += 1
                elif status == "FAIL":
                    n_fail += 1
                    results.append(
                        (combo_to_str(target), "FAIL",
                         f"ours=({res['classes']},{res['class_sum']}) "
                         f"csv={exp} core={combo_to_str(core)}"))
    print(f"\nSWEEP: {n_pass} PASS, {n_fail} FAIL, {n_skip} skipped "
          f"(cores n<={n_max}, a<={a_max}, b<={b_max})")
    for combo, st, detail in results:
        print(f"  {st:5s} {combo}  {detail}")
    return n_fail == 0


# --- production batch driver (runner/batches.py dispatches this) ------------
#
# One task covers MANY cores: `harvest_many` shares a single GAP session across
# all of them (recycling on the restart clauses), then every target is counted
# in this one Python process.  The per-core aux persists in aux_dir_for(), so
# the SAME core harvested for [2,1]^a u CORE at level n is reused for
# [2,1]^(a+1) u CORE at level n+2 -- that cross-level reuse is the tower's
# whole point, and it is why the scheduler groups by core rather than by level.

NA_SUFFIX = ".tower_na"


def na_marker_path(output_path) -> Path:
    return Path(str(output_path) + NA_SUFFIX)


def _write_na_marker(output_path, core, a, reason):
    """Record that the tower engine structurally CANNOT build this combo, so
    the router stops re-dispatching it every retry round.

    Only `TowerUnsupported` writes one -- the engine's own capability guards
    (coordinate width, config-space / matrix-group / kernel-stratum caps,
    GL(q,2) table, double-coset scan width).  A killed GAP session, an OOM, a
    stale aux, an AssertionError or a ValueError must NOT: those are transient
    or a bug, and a marker is permanent (never re-examined, `--force` does not
    clear it, and at a >= 3 it takes the combo out of the build entirely).
    That conflation was S24_REVIEW P0.1.

    `ver` + `max_a` make the marker self-invalidating: `runner.tower.
    na_marker_active` honours only a marker written by the current engine at
    the current width cap and unlinks anything else, so markers left by an
    older build (or by a wider/narrower TOWER_MAX_A) get exactly one retry
    under the new code instead of silently freezing the routing."""
    try:
        na_marker_path(output_path).write_text(
            json.dumps({"ver": TOWER_NA_VER, "max_a": TOWER_MAX_A,
                        "core": combo_to_str(core), "a": a,
                        "reason": str(reason),
                        "ts": time.strftime("%Y-%m-%d %H:%M:%S")}),
            encoding="utf-8")
    except OSError:
        pass


def run_jobs_batch(spec_path, timeout=0):
    """Run one dispatch task: `spec` = {"source_dir", "groups": [{"core",
    "jobs": [{"combo", "a", "output_path", "emit"}]}]}.  Prints a JSON LIST of
    per-job results on stdout (the batch shape runner.predictors expects); all
    progress goes to stderr."""
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    source_dir = spec["source_dir"]
    check = os.environ.get("PRED_TOWER_CHECK") != "0"
    force_emit = os.environ.get("BUILD_SN_TOWER_EMIT") == "1"
    groups = [(parse_combo(g["core"]), g["jobs"]) for g in spec["groups"]]

    # Warm every aux in as few GAP sessions as the restart clauses allow.  A
    # failure here is not fatal: process_target -> harvest_core retries the
    # core on its own and reports against the specific combo that needs it.
    cores = [c for c, _ in groups if c]
    if cores:
        try:
            harvest_many(cores, source_dir)
        except Exception as e:                      # noqa: BLE001
            print(f"[tower] batch harvest incomplete: {e}", file=sys.stderr)

    deadline = (time.time() + timeout) if timeout else None
    out = []
    for core, jobs in groups:
        for job in jobs:
            a = int(job["a"])
            emit = bool(job.get("emit")) or force_emit
            t0 = time.time()
            rec = {"combo": job["combo"], "mode": "c2_tower",
                   "core": combo_to_str(core), "a": a}
            if deadline is not None and time.time() > deadline:
                rec.update(error="tower batch timeout (deadline reached "
                                 "before this job)", elapsed_s=0.0)
                out.append(rec)
                continue
            try:
                res = process_target(core, (1,) * a, source_dir,
                                     emit_path=job["output_path"],
                                     check=check, stub=not emit)
            except TowerUnsupported as e:
                # The ONLY permanent demotion (see _write_na_marker).
                _write_na_marker(job["output_path"], core, a, e)
                rec.update(error=f"tower NA: {e}", na=True,
                           elapsed_s=round(time.time() - t0, 3))
                out.append(rec)
                continue
            except Exception as e:                  # noqa: BLE001
                # Transient (killed/OOM GAP session, stale aux, missing
                # source) or a bug: fail the TASK.  The scheduler's retry
                # rounds re-dispatch from the output tree, so the jobs this
                # task already wrote are kept and only the rest come back --
                # which is exactly what a marker here would have prevented.
                print(f"[tower] TASK FAILED on {job['combo']} "
                      f"(core={combo_to_str(core) or '(empty)'}, a={a}): "
                      f"{type(e).__name__}: {e}\n"
                      f"[tower] {len(out)} job(s) completed before it (their "
                      f"output files stand; the task's JSON is lost)",
                      file=sys.stderr, flush=True)
                raise
            rec.update(predicted=res["classes"], candidates=res["candidates"],
                       class_sum=res["class_sum"], stub=bool(res.get("stub")),
                       output_path=res.get("output_path"),
                       elapsed_s=res["elapsed_s"])
            out.append(rec)
    print(json.dumps(out))
    return out


# --- driver -----------------------------------------------------------------

def _require_source_dir(ap, source_dir):
    """Die on a missing --source-dir instead of erroring per combo.
    See the twin in run_c2_glue_path.py for why."""
    p = Path(source_dir)
    if p.is_dir():
        return
    via = ("PREDICT_SN_DIR" if os.environ.get("PREDICT_SN_DIR") == str(p)
           else "--source-dir / the built-in default")
    ap.error(
        f"source tree does not exist: {p}\n"
        f"  (resolved via {via})\n"
        f"  The canonical certified tree is "
        f"{ROOT / 'parallel_sn_val0702'}; pass --source-dir <tree> or set "
        f"PREDICT_SN_DIR.  parallel_sn_opt0610 and parallel_sn_v3only are "
        f"deleted and must not be used.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--core", help='C2-free core combo, e.g. "[4,3]_[4,3]"'
                                   ' ("" = pure [2,1]^a towers)')
    ap.add_argument("--target", help='full target combo incl. [2,1] blocks')
    ap.add_argument("--a-list", default="1",
                    help="comma list of C2 multiplicities (with --core)")
    ap.add_argument("--source-dir",
                    default=os.environ.get("PREDICT_SN_DIR",
                                           str(ROOT / "parallel_sn_val0702")))
    ap.add_argument("--emit", action="store_true")
    ap.add_argument("--out-dir", default=str(HERE / "parallel_sn_tower_test"))
    ap.add_argument("--validate", action="store_true",
                    help="compare vs s2_to_s22_combo_class_counts.csv")
    ap.add_argument("--oracle", action="store_true",
                    help="GAP pairwise-RA check of the emitted file (small)")
    ap.add_argument("--sweep", type=int, metavar="N_MAX",
                    help="validate ALL CSV cells with C2-free cores <= N_MAX")
    ap.add_argument("--a-max", type=int, default=4)
    ap.add_argument("--b-max", type=int, default=1,
                    help="max [4,2] V4 coordinate blocks in the sweep")
    ap.add_argument("--v4-in-core", action="store_true",
                    help="keep [4,2] blocks in the core instead of "
                         "treating them as tower coordinates")
    ap.add_argument("--force-harvest", action="store_true")
    ap.add_argument("--jobs-json",
                    help="production batch spec (runner/batches.py): many "
                         "cores, one shared harvest session, JSON list on "
                         "stdout")
    ap.add_argument("--stub", action="store_true",
                    help="with --emit: write the count-only header form "
                         "(# tower_stub: 1, no generator lines)")
    ap.add_argument("--aux-dir",
                    help="override the per-source-tree harvest cache dir")
    ap.add_argument("--timeout", type=int, default=0,
                    help="soft deadline in seconds, checked between jobs "
                         "(0 = none); the dispatcher's outer timeout is the "
                         "hard one")
    args = ap.parse_args()
    if args.aux_dir:
        os.environ["PRED_TOWER_AUX_DIR"] = args.aux_dir

    if args.jobs_json:
        spec_dir = json.loads(
            Path(args.jobs_json).read_text(encoding="utf-8"))["source_dir"]
        _require_source_dir(ap, spec_dir)
        run_jobs_batch(args.jobs_json, timeout=args.timeout)
        return

    _require_source_dir(ap, args.source_dir)

    if args.sweep:
        ok = sweep(args.sweep, args.a_max, args.b_max, args.source_dir)
        sys.exit(0 if ok else 1)

    if args.target:
        target = parse_combo(args.target)
        blocks, core = [], []
        for blk in target:
            if blk in SPECIES_DIM and not (blk == (4, 2)
                                           and args.v4_in_core):
                blocks.append(SPECIES_DIM[blk])
            else:
                core.append(blk)
        if not blocks:
            ap.error("--target has no tower blocks ([2,1]/[4,2])")
        pairs = [(tuple(sorted(core)), tuple(sorted(blocks)))]
    elif args.core is not None:
        core = parse_combo(args.core) if args.core else ()
        pairs = [(core, (1,) * int(x)) for x in args.a_list.split(",")]
    else:
        ap.error("need --core, --target, or --sweep")

    out = []
    for core, blocks in pairs:
        if args.force_harvest:
            harvest_core(core, args.source_dir, force=True)
        emit_path = None
        if args.emit:
            target = tuple(sorted(
                core + tuple(DIM_SPECIES[d] for d in blocks)))
            emit_path = source_path(args.out_dir, target)
        res = process_target(core, blocks, args.source_dir,
                             emit_path=emit_path, stub=args.stub,
                             check=os.environ.get("PRED_TOWER_CHECK") != "0")
        if args.validate:
            status, exp = validate_result(res)
            res["validate"] = status
            if exp:
                res["csv_classes"], res["csv_class_sum"] = exp
        if args.oracle:
            res.update(run_oracle(res))
        out.append(res)
    print(json.dumps(out if len(out) > 1 else out[0], indent=2))


if __name__ == "__main__":
    main()
