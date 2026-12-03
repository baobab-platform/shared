# Repository engineering profile

Shared selects the exact repository, workload, platform and permitted capability versions. Each version string is an explicit member of the approved set. Equality is literal. Adding a newer or older version requires an independently reviewed profile change. Existing environment.yaml declarations continue under their original schema.

The compatibility function accepts a separately selected normative profile and a map of observed or declared versions. A match is a source comparison only. Provider identity, approved selection, provenance, observed execution and scoped qualification must be established separately. No provider is enrolled by this increment. The fixture versions are synthetic.


Compatibility is exact-set comparison: the claim must provide one string version for every profile capability and no undeclared capability. Missing, additional, malformed or non-string claim entries are incompatible. The normative profile and schema are selected independently by the caller; this predicate does not select a provider or issue qualification.
