# ONE violation: an address nobody put on the term list, split across a line
# break. This is the fixture for the second gap.
#
# The address that caused this control was never a contact. It belonged to a
# commit author the outreach step considered and rejected, so no list built from
# recorded people would ever have named it. A term search cannot find what
# nobody thought to list, which is why the shapes are searched too.
#
# The address below is a subdomain of a reserved example domain, so it can never
# route anywhere, and the checker still treats it as real: the synthetic list is
# anchored on whole domains, and this is not one of them. That is the safe
# direction to be wrong in.
#
# An open-source repo takes commits from outside the company. stranger@
# unlisted-host.example.org committed to a public repo and does not work there.
