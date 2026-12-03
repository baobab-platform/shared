"""Source-only compatibility of provider claims with an independently selected profile."""
from collections.abc import Mapping

from jsonschema import Draft202012Validator


def compatible(schema, profile, *, repository, workload, platform, versions):
    """Compare a claim with a caller-selected normative profile; never qualify a provider.

    The schema and profile must be selected independently of the claim being checked.
    A claim must enumerate exactly the profile's capabilities: unknown, missing,
    malformed, or non-string version entries are incompatible.
    """
    Draft202012Validator(schema).validate(profile)

    if not all(isinstance(value, str) for value in (repository, workload, platform)):
        return False
    if (repository, workload, platform) != (
        profile["repository"], profile["workload"], profile["platform"]
    ):
        return False
    if not isinstance(versions, Mapping):
        return False

    required = profile["capabilities"]
    if set(versions) != set(required):
        return False
    if not all(isinstance(value, str) for value in versions.values()):
        return False

    return all(versions[capability] in allowed
               for capability, allowed in required.items())
