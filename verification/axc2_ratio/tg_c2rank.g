# Writes tg_c2rank.txt: one line "d t r |T|" for every transitive group
# T = TransitiveGroup(d, t), d = 2..21, where r = rank of T/[T,T]T^2
# (the number of even abelian invariants of T).
# Usage: gap -q tg_c2rank.g > tg_c2rank.txt
SizeScreen([4096, 100]);
for d in [2..21] do
  for t in [1..NrTransitiveGroups(d)] do
    G := TransitiveGroup(d, t);
    Print(d, " ", t, " ", Number(AbelianInvariants(G), x -> x mod 2 = 0), " ", Size(G), "\n");
  od;
od;
QUIT;
