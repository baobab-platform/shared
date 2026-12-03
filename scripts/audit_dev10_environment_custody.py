"""Read-only, non-secret audit of DEV-10 Actions Environment custody."""
import argparse
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


API = "https://api.github.com"
SECRET_NAME = "DEV10_QUALIFICATION_APP_PRIVATE_KEY"
ENVIRONMENT = "dev10-qualification"


class AuditError(RuntimeError):
    pass


def request(token, path):
    if not path.startswith("/") or path.startswith("//"):
        raise AuditError("invalid API path")
    req = urllib.request.Request(
        API + path,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            payload = response.read(2_000_001)
            if len(payload) > 2_000_000:
                raise AuditError("GitHub API response exceeded the size limit")
            return json.loads(payload) if payload else {}
    except urllib.error.HTTPError as error:
        # Never include request headers or response bodies: they are not needed
        # for this metadata-only audit and could contain sensitive information.
        raise AuditError("GitHub API returned HTTP " + str(error.code) +
                         " for " + path.split("?")[0]) from None
    except urllib.error.URLError:
        raise AuditError("GitHub API request failed for " + path.split("?")[0]) from None


def secret_names(token, path):
    names = set()
    page = 1
    while True:
        result = request(token, path + "?per_page=100&page=" + str(page))
        secrets = result.get("secrets")
        if not isinstance(secrets, list):
            raise AuditError("GitHub secret metadata response is incomplete")
        names.update(item["name"] for item in secrets
                     if isinstance(item, dict) and isinstance(item.get("name"), str))
        total = result.get("total_count")
        if not isinstance(total, int) or total < 0:
            raise AuditError("GitHub secret metadata omitted total_count")
        if len(names) >= total:
            return names
        if not secrets:
            raise AuditError("GitHub secret metadata pagination is incomplete")
        page += 1
        if page > 100:
            raise AuditError("GitHub secret metadata pagination exceeded safety limit")


def audit(token, repository, environment, expected_reviewer):
    parts = repository.split("/")
    if len(parts) != 2 or not all(parts):
        raise AuditError("repository must be owner/name")
    owner, repo = parts
    env_path = urllib.parse.quote(environment, safe="")
    encoded_repo = owner + "/" + repo

    env = request(token, "/repos/" + encoded_repo + "/environments/" + env_path)
    env_secrets = secret_names(
        token, "/repos/" + encoded_repo + "/environments/" + env_path + "/secrets")
    repo_secrets = secret_names(token, "/repos/" + encoded_repo + "/actions/secrets")
    org_secrets = secret_names(token, "/orgs/" + owner + "/actions/secrets")
    reviewer = request(token, "/users/" + urllib.parse.quote(expected_reviewer, safe=""))

    rules = env.get("protection_rules")
    if not isinstance(rules, list):
        raise AuditError("Environment protection rules are not observable")
    reviewers = []
    prevent_self_review = []
    for rule in rules:
        if not isinstance(rule, dict):
            continue
        if rule.get("type") == "required_reviewers":
            prevent_self_review.append(rule.get("prevent_self_review") is True)
            for item in rule.get("reviewers", []):
                if isinstance(item, dict):
                    identity = item.get("reviewer") or {}
                    reviewers.append({
                        "type": item.get("type"),
                        "id": identity.get("id"),
                        "name": identity.get("name") or identity.get("login"),
                    })

    branch_policy = env.get("deployment_branch_policy")
    expected_id = reviewer.get("id")
    expected_present = any(
        item.get("type") == "User" and item.get("id") == expected_id
        for item in reviewers
    )
    self_review_protected = bool(prevent_self_review) and all(prevent_self_review)
    branch_restricted = (
        isinstance(branch_policy, dict) and
        branch_policy.get("protected_branches") is True
    )
    no_admin_bypass = env.get("can_admins_bypass") is False

    checks = {
        "environment_secret_present": SECRET_NAME in env_secrets,
        "repository_secret_absent": SECRET_NAME not in repo_secrets,
        "organisation_secret_absent": SECRET_NAME not in org_secrets,
        "expected_independent_reviewer_configured": expected_present,
        "prevent_self_review_enabled": self_review_protected,
        "protected_branch_deployment_policy_enabled": branch_restricted,
        "administrator_bypass_disabled": no_admin_bypass,
    }
    return {
        "schema": "dev10-environment-custody-witness.v1",
        "observed_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "repository": repository,
        "environment": environment,
        "environment_id": env.get("id"),
        "secret_name": SECRET_NAME,
        "secret_values_read": False,
        "secret_values_emitted": False,
        "environment_protection": {
            "can_admins_bypass": env.get("can_admins_bypass"),
            "deployment_branch_policy": branch_policy,
            "required_reviewers": reviewers,
            "expected_reviewer_login": expected_reviewer,
            "prevent_self_review_rules": prevent_self_review,
        },
        "checks": checks,
        "result": "PASS" if all(checks.values()) else "FAIL",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="baobab-platform/shared")
    parser.add_argument("--environment", default=ENVIRONMENT)
    parser.add_argument("--expected-reviewer", required=True,
                        help="GitHub login of the independently designated Environment reviewer")
    args = parser.parse_args()
    token = os.environ.get("GH_TOKEN")
    if not token:
        print("UNVERIFIED: GH_TOKEN is required; no secret values are read.", file=sys.stderr)
        return 2
    try:
        result = audit(token, args.repo, args.environment, args.expected_reviewer)
    except AuditError as error:
        print("UNVERIFIED: " + str(error) + "; no secret values are read.", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
