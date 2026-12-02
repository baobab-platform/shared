"""Source-only compatibility of provider claims with an independently selected profile."""
from jsonschema import Draft202012Validator


def compatible(schema, profile, *, repository, workload, platform, versions):
    """Callers must select the normative schema and profile outside the candidate."""
    Draft202012Validator(schema).validate(profile)
    if (repository, workload, platform) != (
        profile["repository"], profile["workload"], profile["platform"]
    ):
        return False
    return all(versions.get(capability) in allowed
               for capability, allowed in profile["capabilities"].items())
