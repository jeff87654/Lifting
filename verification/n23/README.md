# Independent check of `n = 23` (December 2026)

This check was done before `A000637(23) = FPF(23) = 2,880,197,973` was
submitted to OEIS. It is the brute-force part of the `n = 22` check (see
[`../n22/`](../n22/README.md)), rerun on a sample of `n = 23` combos and
compared with the published per-combo counts in
`combo_class_counts_s2_s23.csv.gz`. In every finished comparison, the class
count and the labelled sum both agreed exactly. **Nothing disagreed.**

| what is recomputed | combos | result |
|---|---:|---|
| the whole subgroup lattice of `P`, using GAP's own `ConjugacyClassesSubgroups` | 66 sampled | 35 match, 0 disagree, 31 did not finish |

## The sample (`select_sample.py`, `sample.json`)

The sample is seeded (`random.seed(23)`) and drawn from these strata:

* six combos each from the identity routes (`id_product`, `id_absorb`,
  `id_transfer`), the `c2_glue` and `c2_glue2` streaming engines, and the
  two-factor engine;
* `S3+2grp-cluster` (10): an `S_3` block next to a cluster of 2-groups, the
  shape of the first, wrong `a(21)`;
* `odd1+2grp-cluster` (12): one block of odd degree next to a cluster of at
  least two 2-groups of degree ≥ 4. Since 23 is odd, no `n = 23` combo is
  made only of 2-groups, so this is where 2-group glue lives at `n = 23`;
* `AxC2-ratio-outlier` (8): 8 of the 9 combos `[2,1] ∪ A` whose class count is
  strictly between one and two times that of `A` at `n = 21`. In these, `A`
  has blocks like `SL(2,3)` (`[8,12]`, `[8,32]`, `[9,23]`) that have no `C_2`
  quotient but map onto a group with a central `C_2`. See [`../axc2_ratio/`](../axc2_ratio/README.md).

## Method (`oracle.g.tmpl`, `run_oracle.py`)

The method is the same as for `n = 22`. `P` is the product of the block
groups as laid out in the combo file, `N = N_{S_23}(P)`, and GAP computes all
`P`-classes of subgroups of `P`, keeping the subdirect ones `H`. Then

* `#N-classes = Σ |P-class of H| · |N_N(H)| / |N|` is compared with
  `# deduped:`;
* `labelled = 23! / |N| · #(subdirect subgroups)` is compared with
  `# class_sum:`.

## Results (`oracle_results.jsonl`)

One line per combo: 35 `MATCH`, 0 `DISAGREE`, 25 `ERROR`, 6 `TIMEOUT`.

| stratum | match | did not finish |
|---|---:|---:|
| `odd1+2grp-cluster` | 6 | 6 |
| `S3+2grp-cluster` | 1 | 9 |
| `AxC2-ratio-outlier` | 6 | 2 |
| `c2_glue` / `c2_glue2` | 8 | 4 |
| identity routes | 10 | 8 |
| two-factor / other | 4 | 2 |

Every error is GAP reaching its 8 GB memory cap, and every timeout is the
2-hour limit. Both happen while computing the full lattice of a large `P`
(`|P|` from 4,608 to about 1.1 million, usually with a large 2-part). These
combos are inconclusive, not failures. The matched combos have 5 to 472
classes each and 3,233 in total.

To rerun (the `n = 23` combo files are not published):

```
python select_sample.py --tree <dir containing 23/<partition>/<combo>.g>
python run_oracle.py --tree <same dir> --workers 3 --timeout 7200
```

## What else supports `a(23)`

* **Two builds agree on the totals.** A second, from-scratch build of
  `n = 2..23` (August 2026, by a later version of the pipeline that routes
  most `[2,1]`-containing combos through the C2-tower engine instead of
  `c2_glue`/`c2_glue2`) gave the same `FPF(23) = 2,880,197,973` and the same
  labelled total `L_FPF(23)`. Its tree was not kept, so the two builds were
  compared on totals only, not combo by combo.
* The brute-force sample covers only small combos. Unlike `n = 22`, no
  C2-tower recount was run separately at `n = 23`, because the second build
  already used the tower engine for those cells.
