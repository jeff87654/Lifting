# A × C2 ratio check (`n = 4..23`)

This check compares every combo `X = [2,1] ∪ A` at degree `n` with the combo
`A` at degree `n − 2`. It uses only the published per-combo counts in
`combo_class_counts_s2_s23.csv.gz`, plus one small table of transitive-group
data. It has no free parameters, so it can be rerun by anyone in a few
seconds. Over all 416,849 such pairs for `n = 4..23`, **no exact identity
failed**, and every unusually low or high ratio has a structural explanation.

## What is compared

For a combo `A`, let `k(A)` be its number of conjugacy classes (`# deduped:`)
and `L(A)` its number of labelled subgroups (`# class_sum:`). Let `c` be the
number of `[2,1]` blocks in `A`, and for a group `G` let `r(G)` be the rank
of `G/[G,G]G²`, which is the number of independent `C_2` quotients. Write

* `R = k(X) / k(A)` (unlabelled ratio),
* `RL = (c+1) · L(X) / (C(n,2) · L(A))` (labelled ratio).

## The exact checks

1. **Labelled identity.** Let `H` be a labelled subgroup with combo `X`. It
   has `c + 1` orbits of size 2. Remove one of them, and `H` is a subdirect
   subgroup of `G × C_2`, where `G` (the projection of `H` to the other
   `n − 2` points) has combo `A`. For a given `G` there are exactly
   `2^r(G)` such subgroups: `G × C_2` itself, and one graph for each of the
   `2^r(G) − 1` surjections `G → C_2`. Counting the pairs (H, removed orbit)
   both ways gives

   `(c+1) · L(X) = C(n,2) · Σ_G 2^r(G)`,

   where `G` runs over the labelled subgroups with combo `A`. So `C(n,2)`
   must divide `(c+1) · L(X)`, and `RL` is the average of `2^r(G)`.
2. **Lower bound.** Each `G` maps onto every block group `T_i` of `A`, so
   `r(G) ≥ r(T_i)` and `RL ≥ 2^(max_i r(T_i))`.
3. **`R ≥ 1`.** `G ↦ G × C_2` is injective on conjugacy classes.
4. **`[2,1]`-free `A`.** If `A` has no `[2,1]` block, each class `G` of `A`
   gives `1 + #(orbits of N(G) on index-2 subgroups of G)` classes of `X`. So
   `R = 1` exactly when no `G` has an index-2 subgroup, which happens exactly
   when `RL = 1`. And if some block of `A` has a `C_2` quotient, then every
   `G` does, so `R ≥ 2`.

`ratio_check.py` tests all four on every pair. **Result: 0 failures** over
416,849 pairs (`ratio_report.txt`).

## Ratios that look unusual

* **High ratios** come from 2-groups `A` with many `C_2` quotients. The
  largest `R` is 52.7, for `A = [4,3]_[16,1547]` at `n = 22`, whose block
  `[16,1547]` has `r = 6`. When `A` is not a 2-group, the largest `R` is
  36.45, for `A = [3,2]_[8,22]_[8,22]` and for the same shape with `[4,5]`
  or `[5,2]` in place of `[3,2]`. All three have the same counts
  (7,898 → 287,867 classes).
* **`R = 1`** happens 1,680 times at `n = 23` (1,109 at `n = 22`), always for
  an `A` with no block that has a `C_2` quotient, as check 4 requires.
* **`1 < R < 2`** is the interesting case. Such an `A` has no block with a
  `C_2` quotient, but some of its subdirect subgroups have one anyway. These
  occur at `n = 18` (2 combos), 19 (1), 20 (1), 21 (2), 22 (8) and 23 (9), and
  nowhere for `n ≤ 17`.

Every block in these combos has abelianization `C_3` (`block_structure.txt`,
from `block_structure.g`). Some of these blocks are `A_4 = [4,4]` or a
passenger block of coprime order (`[3,1]`, `[5,1]`, `[5,4]`). Every other
block belongs to one of two families. Each family maps onto a group `Q` with
abelianization `C_3` and a central `C_2`:

| `Q` | blocks mapping onto `Q` |
|---|---|
| `SL(2,3)` (`[24,3]`) | `[8,12]`, `[9,23]`, `[12,57]`, `[12,122]`, `[12,232]` |
| `[96,204]` (the `[8,32]` group itself) | `[8,32]`, `[12,144]`, `[12,271]` |

Each outlier pairs two blocks from the same family. Let `π_1`, `π_2` be the
maps from the two blocks onto `Q`, and `Z` the central `C_2` of `Q`. The
subdirect subgroup `{ (a, b) : π_1(a) ≡ π_2(b) mod Z }` has the homomorphism
`(a, b) ↦ π_1(a) π_2(b)⁻¹ ∈ Z` onto `C_2`, so it has an index-2 subgroup even
though neither block does.

The first outliers are `[8,12]_[8,12]` (`R = 1.25`) and `[8,32]_[8,32]`
(`R = 1.1053`) at `n = 18`, where the counts agree with OEIS. The later ones
are these same shapes with extra blocks, and many have the same ratios. For
example, `A = [5,1]_[8,12]_[8,12]` at `n = 23` has `R = 1.25` and
`[5,1]_[8,32]_[8,32]` has `R = 1.1053`.

## Brute-force check of the outliers

The combos `[2,1] ∪ A` for the outliers were also run through the brute-force
GAP oracle of [`../n22/`](../n22/README.md) (full subgroup lattice of `P`,
compared with both published counts):

| `n` | combos | match | disagree | did not finish |
|---:|---:|---:|---:|---:|
| 22 | 10 (`outliers_n22.json`) | 5 | 0 | 5 (1-hour limit) |
| 23 | 8, in the [`n = 23` sample](../n23/README.md) | 6 | 0 | 2 (2-hour limit) |

Every `SL(2,3)`-family outlier that was run finished and matched. The ones
that did not finish involve `[8,32]`, `[12,144]`, `[12,271]` or `[16,1330]`.
The `n = 22` list also has two `[16,1330]` combos. Those are not
`1 < R < 2` outliers: they are the highest-`R` cases with `A` not a 2-group
(`R = 32` and 33).

## Files and rerunning

* `ratio_check.py`: the check. `python ratio_check.py [nmin nmax]` (default
  `4 23`) reads `../../combo_class_counts_s2_s23.csv.gz` and
  `tg_c2rank.txt`, and prints the report.
* `ratio_report.txt`: its output for `n = 4..23`.
* `tg_c2rank.g` → `tg_c2rank.txt`: `d t r |T|` for every transitive group
  of degree 2 to 21 (4,886 groups).
* `block_structure.g` → `block_structure.txt`: the structure and the
  central-`C_2` quotients of the outlier blocks.
* `outliers_n22.json`, `outliers_n22_results.jsonl`: the `n = 22` oracle run.
  To rerun it (this needs the unpublished `n = 22` combo files):

  ```
  cd ../n22
  python run_oracle.py --tree <dir> --sample ../axc2_ratio/outliers_n22.json \
      --out ../axc2_ratio/outliers_n22_results.jsonl --timeout 3600
  ```
