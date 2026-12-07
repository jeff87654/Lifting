# Structure of the blocks that occur in the 1 < R < 2 outliers (and [16,1330],
# which gives the largest R among combos A that are not 2-groups).
# Output: block_structure.txt.  Usage: gap -q block_structure.g > block_structure.txt
SizeScreen([4096, 100]);
for p in [[4,4],[8,12],[8,32],[9,23],[12,57],[12,122],[12,144],[12,232],[12,271],[16,1330]] do
  G := TransitiveGroup(p[1], p[2]);
  Print(p, " ", StructureDescription(G), " |G|=", Size(G), " ab=", AbelianInvariants(G),
        " |Z|=", Size(Centre(G)), "\n");
od;
Print("\nQuotients Q with abelianization C3 and a centre of even order:\n");
QuotientsWithCentralC2 := function(G)
  local qs;
  qs := List(NormalSubgroups(G), N -> FactorGroup(G, N));
  qs := Filtered(qs, Q -> Size(Q) > 1 and Size(Centre(Q)) mod 2 = 0 and AbelianInvariants(Q) = [3]);
  return Set(List(qs, IdGroup));
end;
for p in [[8,12],[8,32],[9,23],[12,57],[12,122],[12,144],[12,232],[12,271]] do
  Print(p, " ", QuotientsWithCentralC2(TransitiveGroup(p[1], p[2])), "\n");
od;
QUIT;
