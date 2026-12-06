#!/usr/bin/env python3
"""Shared `-L lifting.ws` startup helper for every GAP-launching engine.

WHY
---
CrowdStrike EDR on this box roughly doubles the cost of a bare GAP start:
loading the full library means thousands of small `.g` file reads, each one
inspected by the filter driver.  Measured on an idle box (3 reps, see the
`-L` landing note):

    bare   `gap.exe -q -o 0 <script>`                    ~8-18 s
    saved  `gap.exe -q -o 0 -L lifting.ws <script>`      ~2-5 s

`predict_2factor_topt.py` has run under `-L` since the beginning (its
`ensure_lifting_workspace()` is the original of the logic below).  The bare
engines -- the tower harvest, the analytic 2-group engine, and both glue
writers -- did not, and they open FAR more sessions than the 2-factor engine
does: the tower alone opens one per (batch of) core at every level, and at
n <= 18 that is thousands of sessions, i.e. hours of pure startup.

WHAT THE WORKSPACE CONTAINS  (verified 2026-08-02, see the landing note)
-----------------------------------------------------------------------
`lifting.ws` is saved from a session that did nothing but `Read` the project's
`lifting_algorithm.g`, so it is a *superset* of a bare start:
  * identical GAP version (4.15.1) and identical loaded-package set -- in
    particular `transgrp` (`TransitiveGroup(8,22)` works, `NrTransitiveGroups`
    works), `smallgrp`, `primgrp`, `tomlib`;
  * plus `lifting_algorithm.g`'s 53 top-level globals, none of which collide
    with any identifier used by the tower / b2g / glue GAP scripts (scanned);
  * identical global RNG state -- `Random(1,10^6)` five times returns the same
    list bare and under `-L`, because reading a file of function definitions
    consumes no randomness.  So `-L` is not expected to perturb even the
    RNG-flavoured outputs (`SmallGeneratingSet`, randomized glue emission).

`-L` composes with everything the engines need: `-o <cap>` works in either
flag order (the tower's bounded-heap escalation ladder is unaffected), and an
`OnBreak` assigned by the script still wins over anything in the workspace,
because the script runs after the workspace is restored.

FAILURE POLICY
--------------
A workspace problem must NEVER fail a task.  `lifting_ws_flag()` returns "" and
prints a loud one-line warning whenever the workspace is missing, stale and
unbuildable, or unusable; the caller then starts bare exactly as before, just
slower.  `PRED_GAP_WORKSPACE=0` forces bare startup everywhere (escape hatch).

CONCURRENCY
-----------
Up to 8 worker processes can reach a stale workspace at the same instant.  The
build therefore writes a PID-unique temp file, probes THAT file with a real
`-L` session, and only then `os.replace()`s it into place -- so a half-written
or unloadable workspace never becomes the canonical one, and concurrent
builders just do redundant work rather than corrupting each other.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

GAP_BASH = r"C:\Program Files\GAP-4.15.1\runtime\bin\bash.exe"
GAP_HOME = "/cygdrive/c/Program Files/GAP-4.15.1/runtime/opt/gap-4.15.1"
GAP_RUNTIME = r"C:\Program Files\GAP-4.15.1\runtime"
_SUBPROC_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

_HERE = Path(__file__).resolve().parent
_MAIN_TREE = _HERE

# Resolved once per process; None means "checked and unusable, start bare".
_CACHED: list = []


def to_cyg(p) -> str:
    s = str(p).replace("\\", "/")
    if len(s) >= 2 and s[1] == ":":
        return f"/cygdrive/{s[0].lower()}{s[2:]}"
    return s


def _to_gap(p) -> str:
    return str(p).replace("\\", "/")


def workspace_root() -> Path:
    """Which checkout's `lifting.ws` / `lifting_algorithm.g` to use.

    Mirrors how the build decides which checkout the engines come from
    (`runner/constants.py:ROOT`): `BUILD_SN_ROOT` wins when set, so a
    pre-merge integration smoke launched with `BUILD_SN_ROOT=<worktree>` uses
    that worktree's workspace and not the main tree's.  Otherwise we use the
    directory THIS file lives in, which is by construction the tree the
    running engine was loaded from -- the engines' own `ROOT` constants are
    hardcoded to the main tree for read-only data (the CSV, the glue writer
    templates), which is the wrong tree to take a workspace from when the code
    under test is a worktree copy.  A candidate only counts if it actually has
    a `lifting_algorithm.g`; otherwise we fall through to the main tree.
    """
    cands = []
    env_root = os.environ.get("BUILD_SN_ROOT")
    if env_root:
        cands.append(Path(env_root))
    cands.append(_HERE)
    cands.append(_MAIN_TREE)
    for c in cands:
        try:
            if (c / "lifting_algorithm.g").exists():
                return c
        except OSError:
            continue
    return _MAIN_TREE


def _say(msg: str) -> None:
    """STDERR ONLY, always.

    `runner/predictors.py` does `json.loads(proc.stdout)` on the WHOLE stdout
    of an engine subprocess, and `runner/b2g.py` writes its result array
    straight to `sys.stdout` -- one stray informational line on stdout turns a
    completed task into a parse failure.  (That is exactly the latent hazard
    in the print this helper replaced in `predict_2factor_topt`.)"""
    print(f"[gap_workspace] {msg}", file=sys.stderr, flush=True)


def _warn(msg: str) -> None:
    _say(f"WARNING: {msg}; falling back to BARE GAP startup "
         f"(correct, ~4x slower to start)")


def _gap_env() -> dict:
    env = os.environ.copy()
    env["PATH"] = GAP_RUNTIME + r"\bin;" + env.get("PATH", "")
    env["CYGWIN"] = "nodosfilewarning"
    return env


def _probe(ws: Path, tmpdir: Path) -> bool:
    """Start a real `-L <ws>` session and check it comes up with transgrp.

    Guards the one failure mode `os.replace` alone cannot: a workspace that
    was written completely but cannot be loaded back (interrupted save, GAP
    version drift).  Cheap -- this only ever runs right after a rebuild."""
    marker = tmpdir / f"_ws_probe.{os.getpid()}.out"
    script = tmpdir / f"_ws_probe.{os.getpid()}.g"
    try:
        script.write_text(
            f'PrintTo("{_to_gap(marker)}", "OK ", Size(TransitiveGroup(8,22)),'
            f' " ", IsBound(_GoursatBuildFiberProduct), "\\n");\nQUIT;\n',
            encoding="utf-8")
        subprocess.run(
            [GAP_BASH, "--login", "-c",
             f'cd "{GAP_HOME}" && ./gap.exe -q -o 0 -L "{to_cyg(ws)}" '
             f'"{to_cyg(script)}"'],
            env=_gap_env(), capture_output=True, timeout=180,
            stdin=subprocess.DEVNULL, creationflags=_SUBPROC_FLAGS)
        if not marker.exists():
            return False
        txt = marker.read_text(errors="replace")
        return txt.startswith("OK 32 true")
    except Exception:
        return False
    finally:
        for p in (marker, script):
            try:
                p.unlink()
            except OSError:
                pass


def build_workspace(root: Path) -> bool:
    """(Re)build `<root>/lifting.ws` from `<root>/lifting_algorithm.g`.

    Returns True iff a probed-good workspace is now published at that path.
    Never raises.  This is the single implementation of the build --
    `predict_2factor_topt.ensure_lifting_workspace` calls it too, passing its
    own ROOT so the file it later hands to `-L` is the file we built."""
    root = Path(root)
    ws = root / "lifting.ws"
    src = root / "lifting_algorithm.g"
    if not src.exists():
        _warn(f"no lifting_algorithm.g under {root}")
        return False
    tmpdir = ws.parent
    tmp_ws = tmpdir / f"{ws.name}.building.{os.getpid()}"
    save_g = tmpdir / f"_build_lifting_workspace.{os.getpid()}.g"
    _say(f"building {ws} (one-time, ~15-30 s)...")
    t0 = time.time()
    try:
        save_g.write_text(
            f'Read("{_to_gap(src)}");\n'
            f'SaveWorkspace("{_to_gap(tmp_ws)}");\n'
            f'QUIT;\n', encoding="utf-8")
        subprocess.run(
            [GAP_BASH, "--login", "-c",
             f'cd "{GAP_HOME}" && ./gap.exe -q -o 0 "{to_cyg(save_g)}"'],
            env=_gap_env(), capture_output=True, timeout=600,
            stdin=subprocess.DEVNULL, creationflags=_SUBPROC_FLAGS)
        if not tmp_ws.exists() or tmp_ws.stat().st_size < 1024 * 1024:
            _warn(f"workspace build produced no usable file at {tmp_ws}")
            return False
        if not _probe(tmp_ws, tmpdir):
            _warn(f"freshly built workspace {tmp_ws} failed its load probe")
            return False
        os.replace(tmp_ws, ws)   # atomic publish
        _say(f"built {ws} in {time.time() - t0:.1f} s "
             f"({ws.stat().st_size // 1024 // 1024} MB)")
        return True
    except Exception as exc:                                # noqa: BLE001
        _warn(f"workspace build failed ({exc.__class__.__name__}: {exc})")
        return False
    finally:
        for p in (save_g, tmp_ws):
            try:
                p.unlink()
            except OSError:
                pass


def lifting_workspace() -> Path | None:
    """Path to a usable, up-to-date `lifting.ws`, or None (start bare).

    Never raises.  Result cached per process."""
    if _CACHED:
        return _CACHED[0]
    ws = None
    try:
        if os.environ.get("PRED_GAP_WORKSPACE") == "0":
            _CACHED.append(None)
            return None
        override = os.environ.get("PRED_LIFTING_WS")
        if override:
            cand = Path(override)
            ws = cand if cand.exists() else None
            if ws is None:
                _warn(f"PRED_LIFTING_WS={override} does not exist")
        else:
            root = workspace_root()
            cand = root / "lifting.ws"
            src = root / "lifting_algorithm.g"
            fresh = False
            try:
                fresh = (cand.exists() and src.exists()
                         and cand.stat().st_mtime >= src.stat().st_mtime)
            except OSError:
                fresh = False
            if fresh:
                ws = cand
            elif not src.exists():
                _warn(f"no lifting_algorithm.g under {root}")
            elif build_workspace(root):
                ws = cand
            elif cand.exists():
                # Stale but present and previously working: a stale workspace
                # only means `lifting_algorithm.g` changed, and NONE of the
                # bare engines call into it -- they want the pre-loaded GAP
                # library, not the project's lifting code.  Using it beats
                # paying full startup on every session.
                _warn(f"{cand} is stale and could not be rebuilt; using it "
                      f"anyway (bare engines do not use lifting_algorithm.g)")
                ws = cand
    except Exception as exc:                                # noqa: BLE001
        _warn(f"workspace resolution failed ({exc.__class__.__name__}: {exc})")
        ws = None
    _CACHED.append(ws)
    return ws


def lifting_ws_flag() -> str:
    """The `-L "<cygwin path>"` fragment to splice into a gap.exe command
    line, or "" when no usable workspace exists.

    Callers build e.g.
        f'./gap.exe -q -o {mem} {lifting_ws_flag()}"{script_cyg}"'
    -- the fragment already carries its own trailing space when non-empty."""
    ws = lifting_workspace()
    return f'-L "{to_cyg(ws)}" ' if ws else ""


if __name__ == "__main__":
    w = lifting_workspace()
    print(f"root      = {workspace_root()}")
    print(f"workspace = {w}")
    print(f"flag      = {lifting_ws_flag()!r}")
