# Independent check of `n = 22` (December 2026)

This check was done before `A000637(22) = FPF(22) = 1,652,548,953` was
submitted to OEIS. It recomputes part of the `n = 22` data with methods that
the `n = 22` build did not use, and compares the results with the published
per-combo counts in `combo_class_counts_s2_s23.csv.gz`. In every finished
comparison, the class count and the labelled sum both agreed exactly.
**Nothing disagreed.**

| part | what is recomputed | combos | result |
|---|---|---:|---|
| 1. brute-force oracle | the whole subgroup lattice of `P`, using GAP's own `ConjugacyClassesSubgroups` | 70 sampled | 39 match, 0 disagree, 31 did not finish |
| 2. C2-tower recount | `[2,1]^a ∪ core` cells counted by orbits on F2-linear configurations | 927 | 927 match, 0 disagree |

Together, the matched combos hold 360,959,341 of the 1,652,548,953 FPF
classes of degree 22, or 21.8%.

## 1. Brute-force oracle (`oracle.g.tmpl`, `run_oracle.py`)

The sample is 70 combos with 10 to 20,000 classes each, drawn from these
strata:

* identity routes, mixed-prime combos and the streaming glue engines;
* `2grp-glue`: every block a 2-group, with at least two blocks of degree ≥ 4.
  This is the shape where the two historic undercounts lived (see
  "History of the n = 21 value" in the top-level README);
* `S3+2grp-cluster`: an `S_3` block next to a cluster of 2-groups. This is
  the shape of the first, wrong `a(21)`.

`select_sample.py` (seeded) chooses the sample and writes `sample.json`.

For each combo, `P = T_1 × … × T_k` is the product of the block groups as
they are laid out in the published file, and `N = N_{S_22}(P)`. GAP then
computes all `P`-classes of subgroups of `P` and keeps the subdirect ones,
`H` (those that project onto every block). From these it computes:

* `#N-classes = Σ |P-class of H| · |N_N(H)| / |N|`, which should equal the
  `# deduped:` count;
* `labelled = 22! / |N| · #(subdirect subgroups)`, which should equal
  `# class_sum:`.

The oracle also reads the published representatives and recomputes their
labelled sum from normalisers. It then deduplicates them pairwise with
`RepresentativeAction` under `N`, after bucketing them by invariants; this
found no two conjugate representatives.

`oracle_results.jsonl` has one line per combo. 39 `MATCH`, 0 `DISAGREE`,
25 `ERROR`, 6 `TIMEOUT`. The errors and timeouts are all combos where GAP ran
out of memory (8 GB heap cap) or hit the 2-hour limit while computing the
full lattice of a large `P`. Either `P` is a 2-group of order `2^11` or more,
or it is a mixed product of order at least 9,216 whose 2-part is at least
`2^9`. Those combos are
inconclusive, not failures, and are what part 2 is for. Twelve of them are
among the 927 cells that part 2 checked.

The oracle needs the `n = 22` combo files, which are not published (see the
top-level README):

```
python run_oracle.py --tree <dir containing 22/<partition>/<combo>.g> --workers 3
```

## 2. C2-tower recount (`tower_select.py`, `tower_check.py`)

`../../run_c2_tower_path.py` takes a combo with no `[2,1]` block, called the
*core*, and counts every combo `[2,1]^a ∪ core` from one pass over the
core's class list. For a core class `G` at degree `m`, the FPF subdirect
subgroups of `G × C_2^a` that project onto `G` correspond to pairs `(C, φ)`.
Here `C ≤ F_2^a` is a linear code and `φ` is a linear map
`G/[G,G]G^2 → F_2^a / C`. Two pairs give conjugate subgroups exactly when
they lie in the same orbit of `N̄(G) × S_a`. So
`classes = #orbits` and `labelled = Σ 22! · |orbit| / (2^a · a! · |N_{S_m}(G)|)`.
This is a different method from the Goursat engines that built `n = 22`
(`c2_glue`, `c2_glue2`, the identity routes and the two-factor engine). The
`n = 22` build did not use the tower engine, which joined the pipeline later.

`tower_select.py` picks the cells. There are 6,331 candidate cells: `n = 22`
combos `[2,1]^a ∪ core` with `a ≥ 1`, where every core block is a 2-group or
`S_3 = [3,2]`, and at least two core blocks are 2-groups of degree ≥ 4. Of
these, the check covers:

* every cell whose core has at most 20,000 classes and that has `a ≥ 2` or an
  `S_3` block;
* 212 random `a = 1` cells (seeded).

That makes 927 cells (`tower_cells.json`), covering `a = 1..7`, and 99 of
them have an `S_3` block. The largest are `[2,1]^3_[4,3]^4` with 56,694,219
classes, `[2,1]^3_[4,3]^2_[8,22]` with 40,135,941, and
`[2,1]^3_[4,2]_[4,3]^3` with 38,284,272.

`tower_results.jsonl` gives the engine's count (`ours`) and the published one
(`csv`) for each cell. All 927 are `PASS` on both the class count and the
labelled sum.

To rerun it, extract the published `n ≤ 20` trees (the
`parallel_sn_1_17`, `_18` and `_19` archives and the `s20-results` release)
into one directory `<tree>/<m>/<partition>/<combo>.g`. Then:

```
python tower_check.py --source <tree> [--shard 0 --nshards 3]
```

The core files are harvested once in GAP (about 20 minutes per shard when
run with 3 shards). After that, the counting is pure Python.

## What this does not cover

* The tower engine reads its cores from the build's own trees, at
  `m = 22 − 2a ≤ 20`. Part 2 therefore checks the gluing step at `n = 22`,
  not the cores. The cores rest on the earlier checks: OEIS up to `n = 18`,
  and two builds agreeing combo by combo for 19 to 21.
* About 78% of the `n = 22` classes were not recomputed by a second method
  here. For those, the evidence is still that two independent builds (June
  and July 2026) agree combo by combo on all 352,857 combos.
