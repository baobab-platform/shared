"""Protected DEV-10 check issuer; never execute a candidate worktree."""
import argparse
import base64
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import dev10_gate_routing as routing

REPO = "baobab-platform/shared"
REPO_ID = 1330935636
APP_ID = 6035611
INSTALLATION_ID = 188482955
ACTIONS_ID = 15368
CONTEXT = "DEV-10 / Qualification Result"
APPROVAL_ENVIRONMENT = "dev10-qualification"
API = "https://api.github.com"
PREFIX = "/repos/" + REPO
FILES = (
    "scripts/dev10_gate_routing.py",
    "scripts/dev10_qualification_issuer.py",
    "scripts/check_dev10_matrix.py",
    "scripts/dev10_qualification_candidate.sh",
    "docs/engineering/templates/dev10-qualification-issuer.yml",
    "docs/engineering/dev10-routing-authority.md",
    ".github/workflows/foundation.yml",
    ".github/workflows/ci.yml",
    ".github/workflows/dev10-tooling.yml",
    ".github/workflows/experience-foundations.yml",
    "scripts/tests/test_dev10_gate_routing.py",
    "scripts/tests/test_dev10_qualification_issuer.py",
    "scripts/tests/test_dev10_qualification_candidate.sh",
    "scripts/tests/test_dev10_r1.py",
)
REQUIRED = {
    "foundation.yml": ("foundation / Foundation / Result",
                       "foundation / security / Security / PR"),
    "ci.yml": ("Canonical CI / Result",),
    "dev10-tooling.yml": ("DEV-10 / Independent Regression Result", "private-consumer"),
}
EXPERIENCE = ("Experience package build and tests",
              "Storybook / Chromium a11y and visual contracts")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value),
            "exact SHA required")
    return value


def timestamp(value):
    result = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(result.tzinfo is not None, "timezone required")
    return result


def git(root, *args, env=None):
    return subprocess.run(["git", "--no-replace-objects", "-C", str(root), *args],
                          check=True, capture_output=True, env=env).stdout


def read_authority(root, raw, now):
    def unique(items):
        result = {}
        for key, value in items:
            require(key not in result, "duplicate authority field")
            result[key] = value
        return result
    record = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(record, dict), "authority record must be a JSON object")
    expected = {"schema": "dev10-qualification-authority.v1", "repository": REPO,
                "repository_id": REPO_ID, "target_branch": "main",
                "app_id": APP_ID, "installation_id": INSTALLATION_ID,
                "check_context": CONTEXT, "policy": routing.POLICY,
                "state": "APPROVED"}
    require(all(record.get(k) == v for k, v in expected.items()), "unapproved authority")
    for key in ("approval_reference", "approver", "custodian", "revocation_source",
                "effective_at", "expires_at"):
        require(isinstance(record.get(key), str) and record[key].strip(),
                "missing authority field: " + key)
    require(timestamp(record["effective_at"]) <= now < timestamp(record["expires_at"]),
            "authority not effective or expired")
    sha(record["evaluator_commit"])
    approved_paths = approved_files(root)
    require(isinstance(record["sha256"], dict) and set(record["sha256"]) == set(approved_paths),
            "incomplete approved bundle")
    require(all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)
                for value in record["sha256"].values()),
            "invalid approved bundle digest")
    for name in approved_paths:
        path = root / name
        require(path.is_file() and not path.is_symlink(),
                "approved input must remain a regular file: " + name)
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == record["sha256"][name],
                "approval digest mismatch: " + name)
    return record


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api(token, path, method="GET", payload=None):
    require(path.startswith("/") and not path.startswith("//"), "invalid API path")
    request = urllib.request.Request(API + path, method=method,
        headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json"},
        data=None if payload is None else json.dumps(payload).encode())
    with urllib.request.build_opener(NoRedirect()).open(request, timeout=30) as response:
        data = response.read(8_000_001)
        require(len(data) <= 8_000_000, "API response too large")
        return json.loads(data) if data else None


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def authenticate(private_key):
    now = int(time.time())
    unsigned = b".".join((b64(b'{"alg":"RS256","typ":"JWT"}'),
        b64(json.dumps({"iat": now - 60, "exp": now + 480, "iss": str(APP_ID)}).encode())))
    with tempfile.TemporaryDirectory() as directory:
        key = Path(directory) / "app.pem"
        fd = os.open(key, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as stream:
            stream.write(private_key)
        signature = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key)],
                                   input=unsigned, capture_output=True, check=True).stdout
    jwt = (unsigned + b"." + b64(signature)).decode()
    app = api(jwt, "/app")
    require(app["id"] == APP_ID and app["slug"] == "baobab-qualification",
            "unexpected App identity")
    installation = api(jwt, "/app/installations/" + str(INSTALLATION_ID))
    require(installation["app_id"] == APP_ID and
            installation["account"]["login"] == "baobab-platform" and
            installation["repository_selection"] == "selected" and
            installation.get("suspended_at") is None, "invalid installation")
    # The token is limited to the permissions consumed by the issuer. Permit the
    # pre-provisioned Statuses grant at installation level, but never request it.
    allowed = {"actions": "read", "checks": "write", "contents": "read",
               "metadata": "read", "pull_requests": "read"}
    granted = installation["permissions"]
    extras = {key: value for key, value in granted.items() if key not in allowed}
    require(all(granted.get(key) == value for key, value in allowed.items()) and
            extras in ({}, {"statuses": "write"}),
            "installation grant is missing required permissions or has unapproved extras")
    issued = api(jwt, "/app/installations/" + str(INSTALLATION_ID) + "/access_tokens", "POST",
                 {"repository_ids": [REPO_ID], "permissions": {
                     "actions": "read", "checks": "write", "contents": "read",
                     "metadata": "read", "pull_requests": "read"}})
    token = issued["token"]
    try:
        print("::add-mask::" + token, flush=True)
        require(issued["permissions"] == {
            "actions": "read", "checks": "write", "contents": "read",
            "metadata": "read", "pull_requests": "read"
        }, "issued token permissions exceed the check-issuer scope")
        selected = api(token, "/installation/repositories?per_page=100")
        require(selected["total_count"] == 1 and selected["repositories"][0]["id"] == REPO_ID,
                "unexpected token repository scope")
        return token
    except Exception:
        try:
            api(token, "/installation/token", "DELETE")
        except Exception:
            # Token revocation is best-effort; preserve the original authentication failure.
            pass
        raise


def approval_reference(value):
    match = re.fullmatch(
        r"https://github\.com/baobab-platform/shared/pull/([1-9][0-9]*)"
        r"#pullrequestreview-([1-9][0-9]*)", value)
    require(match is not None, "approval reference must identify an exact Shared PR review")
    return int(match.group(1)), int(match.group(2))


def validate_release_approval(environment, pull, reviews, record, root):
    """Verify the durable release-approver review of the merged evaluator pair."""
    require(environment.get("name") == APPROVAL_ENVIRONMENT,
            "unexpected release-approver registry")
    required = [rule for rule in environment.get("protection_rules", [])
                if rule.get("type") == "required_reviewers"]
    require(len(required) == 1, "exactly one configured release-approver rule is required")
    rule = required[0]
    configured = [item.get("reviewer", {}) for item in rule.get("reviewers", [])
                  if item.get("type") == "User" and
                  item.get("reviewer", {}).get("login") == record["approver"]]
    require(len(configured) == 1 and isinstance(configured[0].get("id"), int),
            "release approver is not a unique configured reviewer")
    approver_id = configured[0]["id"]

    require(pull.get("merged_at") is not None and pull.get("base", {}).get("ref") == "main" and
            pull.get("base", {}).get("repo", {}).get("id") == REPO_ID and
            pull.get("head", {}).get("repo", {}).get("id") == REPO_ID and
            pull.get("head", {}).get("sha") == record["evaluator_commit"],
            "approval PR does not contain the exact approved evaluator commit")
    merge_commit = sha(pull["merge_commit_sha"])
    git(root, "merge-base", "--is-ancestor", merge_commit, "HEAD")

    approval_pr_number, review_id = approval_reference(record["approval_reference"])
    require(pull.get("number") == approval_pr_number,
            "approval reference PR does not match the retrieved PR")
    matches = [review for review in reviews if review.get("id") == review_id]
    require(len(matches) == 1 and len({item.get("id") for item in reviews}) == len(reviews),
            "approval review is missing, duplicated or review history is ambiguous")
    review = matches[0]
    user = review.get("user", {})
    approver_reviews = [item for item in reviews
                        if item.get("user", {}).get("id") == approver_id]
    require(approver_reviews and
            max(approver_reviews, key=lambda item: (item.get("submitted_at", ""), item.get("id", 0)))["id"] == review_id,
            "release approval was superseded or revoked by a later reviewer decision")
    policy_digest = record["sha256"]["scripts/dev10_gate_routing.py"]
    body_lines = set((review.get("body") or "").splitlines())
    require(review.get("state") == "APPROVED" and
            review.get("commit_id") == record["evaluator_commit"] and
            user.get("id") == approver_id and user.get("login") == record["approver"] and
            user.get("id") != pull.get("user", {}).get("id") and
            "RES-02-EVALUATOR-APPROVAL" in body_lines and
            "evaluator_commit: " + record["evaluator_commit"] in body_lines and
            "policy_sha256: " + policy_digest in body_lines,
            "release approver review does not authorise this exact evaluator/policy pair")
    submitted = timestamp(review["submitted_at"])
    require(timestamp(record["effective_at"]) <= submitted <
            timestamp(record["expires_at"]),
            "release approval is outside its effective period")
    return {"approver": record["approver"], "approver_id": approver_id,
            "approval_pr": pull["number"], "approval_review_id": review["id"],
            "review_commit": review["commit_id"], "submitted_at": review["submitted_at"],
            "merge_commit": merge_commit, "policy_sha256": policy_digest}


def fetch_approval_reviews(token, number):
    reviews = []
    for page in range(1, 11):
        batch = api(token, PREFIX + "/pulls/" + str(number) +
                    "/reviews?per_page=100&page=" + str(page))
        require(isinstance(batch, list) and len(batch) <= 100,
                "invalid approval review page")
        reviews.extend(batch)
        if len(batch) < 100:
            require(len({item.get("id") for item in reviews}) == len(reviews),
                    "duplicate approval review across pages")
            return reviews
    raise ValueError("approval review history exceeds bounded 1000-review limit")


def verify_release_approval(token, record, root):
    number, review_id = approval_reference(record["approval_reference"])
    pull = api(token, PREFIX + "/pulls/" + str(number))
    reviews = fetch_approval_reviews(token, number)
    environment = api(token, PREFIX + "/environments/" +
                      urllib.parse.quote(APPROVAL_ENVIRONMENT, safe=""))
    require(sum(review.get("id") == review_id for review in reviews) == 1,
            "approval reference does not resolve uniquely to a review")
    return validate_release_approval(environment, pull, reviews, record, root)


def verify_issuer_run(token):
    run_id = int(os.environ["GITHUB_RUN_ID"])
    event = os.environ["GITHUB_EVENT_NAME"]
    run = api(token, PREFIX + "/actions/runs/" + str(run_id))
    require(run.get("id") == run_id and run.get("event") == event and
            run.get("head_sha") == os.environ["GITHUB_SHA"] and
            run.get("head_branch") == "main" and run.get("status") == "in_progress" and
            run.get("run_attempt") == int(os.environ["GITHUB_RUN_ATTEMPT"]) and
            run.get("repository", {}).get("id") == REPO_ID and
            run.get("path") == ".github/workflows/dev10-qualification-issuer.yml",
            "issuer workflow run identity mismatch")
    return run


def bound_pr(token, number, base, head):
    pr = api(token, PREFIX + "/pulls/" + str(number))
    require(pr["state"] == "open" and not pr["draft"] and
            pr["base"]["repo"]["id"] == pr["head"]["repo"]["id"] == REPO_ID and
            pr["base"]["ref"] == "main" and pr["base"]["sha"] == base and
            pr["head"]["sha"] == head, "PR identity or refs changed")
    branch = api(token, PREFIX + "/branches/main")
    require(branch["protected"] is True and branch["commit"]["sha"] == base,
            "main moved or unprotected")
    return pr


def bound_open_pr(token, number, base, head):
    pr = api(token, PREFIX + "/pulls/" + str(number))
    require(pr["state"] == "open" and
            pr["base"]["repo"]["id"] == pr["head"]["repo"]["id"] == REPO_ID and
            pr["base"]["ref"] == "main" and pr["base"]["sha"] == base and
            pr["head"]["sha"] == head, "open PR refs changed")
    return pr


def associated_pr(run, number, base, head, head_ref):
    matches = [pr for pr in (run.get("pull_requests") or [])
               if isinstance(pr, dict) and pr.get("number") == number]
    if len(matches) != 1:
        return None
    pr = matches[0]
    base_data = pr.get("base") or {}
    head_data = pr.get("head") or {}
    base_repo = base_data.get("repo") or {}
    head_repo = head_data.get("repo") or {}
    if (base_data.get("sha") != base or base_data.get("ref") != "main" or
            base_repo.get("id") != REPO_ID or head_data.get("sha") != head or
            head_repo.get("id") != REPO_ID or head_data.get("ref") != head_ref):
        return None
    return pr


def run_bound(run, number, base, head, head_ref, path):
    run_sha = run.get("head_sha")
    repository = run.get("repository") or {}
    head_repository = run.get("head_repository") or {}
    attempt = run.get("run_attempt")
    return (
        run.get("event") == "pull_request" and
        isinstance(run_sha, str) and re.fullmatch(r"[0-9a-f]{40}", run_sha) is not None and
        run.get("path") == path and run.get("head_branch") == head_ref and
        repository.get("id") == REPO_ID and
        head_repository.get("id") == REPO_ID and
        isinstance(attempt, int) and attempt >= 1 and
        associated_pr(run, number, base, head, head_ref) is not None
    )


def jobs_for(token, number, base, head, head_ref, workflow):
    path = ".github/workflows/" + workflow
    runs = []
    for page in range(1, 11):
        query = urllib.parse.urlencode({
            "event": "pull_request", "branch": head_ref,
            "per_page": 100, "page": page
        })
        listing = api(token, PREFIX + "/actions/workflows/" + workflow +
                      "/runs?" + query)
        if page == 1:
            require(listing["total_count"] <= 1000, "ambiguous workflow history")
        runs.extend(listing["workflow_runs"])
        if len(listing["workflow_runs"]) < 100:
            break
    else:
        raise ValueError("workflow history exceeds bounded 1000-run search")
    matches = [run for run in runs if run_bound(run, number, base, head, head_ref, path)]
    require(matches, "missing exact PR/base/head workflow: " + workflow)
    # Never choose an older successful run over a newer pending or failing run.
    run = max(matches, key=lambda item: (item["created_at"], item["id"], item["run_attempt"]))
    require(run["status"] == "completed" and
            run.get("conclusion") in ("success", "failure"),
            "workflow is not in a supported terminal state: " + workflow)
    attempt = run["run_attempt"]
    listing = api(token, PREFIX + "/actions/runs/" + str(run["id"]) +
                  "/attempts/" + str(attempt) + "/jobs?per_page=100")
    require(listing["total_count"] <= 100, "ambiguous job history")
    jobs = {}
    for job in listing["jobs"]:
        require(job["name"] not in jobs, "duplicate job name")
        require(job["run_id"] == run["id"] and
                job["head_sha"] == run["head_sha"] and
                job["status"] == "completed" and job["run_attempt"] == attempt and
                job.get("conclusion") in ("success", "failure", "cancelled", "skipped",
                                          "timed_out", "action_required", "neutral"),
                "job identity or terminal conclusion mismatch")
        job = dict(job)
        job["source_head_sha"] = head
        job["workflow_run_head_sha"] = run["head_sha"]
        job["workflow_run_attempt"] = attempt
        jobs[job["name"]] = job
    return run, jobs


def checked_job(token, jobs, name, head):
    require(name in jobs, "missing job: " + name)
    job = jobs[name]
    require(job["source_head_sha"] == head and
            job["head_sha"] == job["workflow_run_head_sha"] and
            job["run_attempt"] == job["workflow_run_attempt"],
            "job source-head or workflow-run SHA binding mismatch: " + name)
    check = api(token, PREFIX + "/check-runs/" + str(job["id"]))
    require(check["id"] == job["id"] and check["app"]["id"] == ACTIONS_ID and
            check["head_sha"] == job["workflow_run_head_sha"] and check["name"] == name and
            check["status"] == "completed" and check["conclusion"] == job["conclusion"],
            "check identity mismatch: " + name)
    job = dict(job)
    job["check_run_id"] = check["id"]
    job["check_conclusion"] = check["conclusion"]
    return job


def provider_checkout_contract(root):
    """Read the approved immutable provider checkout contract from protected main."""
    workflow = (root / ".github" / "workflows" / "dev10-tooling.yml").read_text()
    pattern = re.compile(
        r"(?m)^      - uses: actions/checkout@([0-9a-f]{40})[^\n]*\n"
        r"        with:\n"
        r"          repository: baobab-platform/baobab-dev\n"
        r"          ref: ([0-9a-f]{40})\n"
        r"          path: \.dev10-provider\n"
        r"          persist-credentials: false(?:\r?\n|$)"
    )
    matches = list(pattern.finditer(workflow))
    require(len(matches) == 1, "approved provider checkout contract is missing or ambiguous")
    return matches[0].group(1), matches[0].group(2)


def fetch_job_logs(token, job_id):
    request = urllib.request.Request(
        API + PREFIX + "/actions/jobs/" + str(job_id) + "/logs",
        headers={"Authorization": "Bearer " + token,
                 "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=30) as response:
            data = response.read(8_000_001)
    except urllib.error.HTTPError as error:
        require(error.code == 302, "unexpected job-log response")
        location = error.headers.get("Location")
        require(isinstance(location, str), "job-log redirect missing location")
        parsed = urllib.parse.urlparse(location)
        require(parsed.scheme == "https" and parsed.hostname and
                (parsed.hostname.endswith(".blob.core.windows.net") or
                 parsed.hostname == "pipelines.actions.githubusercontent.com"),
                "job-log redirect host is not trusted")
        request = urllib.request.Request(location, headers={"Accept": "application/octet-stream"})
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=30) as response:
            data = response.read(8_000_001)
    require(len(data) <= 8_000_000, "job log too large")
    if zipfile.is_zipfile(io.BytesIO(data)):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            texts = []
            for name in archive.namelist():
                if name.endswith(".txt"):
                    texts.append(archive.read(name).decode("utf-8", errors="replace"))
            require(texts, "job log archive contains no text logs")
            return "\n".join(texts)
    return data.decode("utf-8", errors="replace")


def provider_checkout_log_matches(root, job, log, contract=None):
    if contract is None:
        try:
            contract = provider_checkout_contract(root)
        except (OSError, ValueError):
            return False
    action_sha, provider_ref = contract
    steps = job.get("steps", [])
    checkouts = [step for step in steps
                 if step.get("name", "").startswith("Run actions/checkout@")]
    validators = [step for step in steps
                  if "scripts/check_dev10_matrix.py" in step.get("name", "")]
    if not (job.get("conclusion") == "failure" and len(checkouts) == 2 and
            checkouts[0].get("conclusion") == "success" and
            checkouts[1].get("conclusion") == "failure" and
            checkouts[1].get("name") == "Run actions/checkout@" + action_sha and
            len(validators) == 1 and validators[0].get("conclusion") == "skipped"):
        return False
    groups = list(re.finditer(r"##\[group\]Run actions/checkout@([0-9a-f]{40})", log))
    if len(groups) != 2 or groups[1].group(1) != action_sha:
        return False
    end = log.find("##[group]Removing auth", groups[1].end())
    checkout_log = log[groups[1].start():end if end >= 0 else len(log)]
    expected_fatal = (
        "fatal: unable to access 'https://github.com/baobab-platform/baobab-dev/': "
        "The requested URL returned error: 403"
    )
    error_lines = [line for line in checkout_log.splitlines() if "##[error]" in line]
    return (
        "repository: baobab-platform/baobab-dev" in checkout_log and
        "ref: " + provider_ref in checkout_log and
        "path: .dev10-provider" in checkout_log and
        "persist-credentials: false" in checkout_log and
        "remote: Access to this repository has been disabled by GitHub staff." in checkout_log and
        expected_fatal in checkout_log and error_lines and
        all(expected_fatal in line or
            "The process '/usr/bin/git' failed with exit code 128" in line
            for line in error_lines)
    )


def source_acquisition_evidence(token, root, job):
    """Return auditable provider acquisition classification and log digest."""
    result = {
        "job_id": job["id"], "check_run_id": job["check_run_id"],
        "job_conclusion": job["conclusion"], "provider_repository": "baobab-platform/baobab-dev",
        "checkout_path": ".dev10-provider", "classification": "NOT_A_PROVIDER_CHECKOUT_FAILURE",
        "verified_outage": False
    }
    if job.get("conclusion") != "failure":
        return result
    try:
        contract = provider_checkout_contract(root)
    except Exception as error:
        result.update({"classification": "UNVERIFIED_CHECKOUT_CONTRACT",
                       "verified_outage": None, "failure_class": type(error).__name__})
        return result
    result["checkout_action_sha"], result["provider_ref"] = contract
    steps = job.get("steps", [])
    validators = [step for step in steps
                  if "scripts/check_dev10_matrix.py" in step.get("name", "")]
    if len(validators) != 1:
        result.update({"classification": "UNVERIFIED_VALIDATOR_STEP",
                       "verified_outage": None})
        return result
    if validators[0].get("conclusion") in ("success", "failure"):
        result.update({"classification": "PROVIDER_VALIDATOR_EXECUTED",
                       "validator_conclusion": validators[0]["conclusion"],
                       "verified_outage": False})
        return result
    if validators[0].get("conclusion") != "skipped":
        result.update({"classification": "UNVERIFIED_VALIDATOR_STATE",
                       "verified_outage": None,
                       "validator_conclusion": validators[0].get("conclusion")})
        return result
    try:
        log = fetch_job_logs(token, job["id"])
    except Exception as error:
        result.update({"classification": "UNVERIFIED_JOB_LOGS",
                       "verified_outage": None, "failure_class": type(error).__name__})
        return result
    result["job_log_sha256"] = hashlib.sha256(log.encode()).hexdigest()
    if provider_checkout_log_matches(root, job, log, contract):
        result.update({
            "classification": "GITHUB_STAFF_DISABLED_PROVIDER_REPOSITORY_HTTP_403",
            "verified_outage": True, "http_status": 403,
            "remote_message": "Access to this repository has been disabled by GitHub staff"
        })
    else:
        result.update({"classification": "UNVERIFIED_PROVIDER_CHECKOUT_FAILURE",
                       "verified_outage": None})
    return result


def source_acquisition_blocked(token, root, job):
    """Compatibility predicate: True only for the exact independently verified outage."""
    return source_acquisition_evidence(token, root, job)["verified_outage"]


def decide(route, engineering, source, experience, acquisition_blocked):
    """Return a GitHub conclusion while preserving FAIL versus BLOCKED semantics."""
    require(route in ("REQUIRED", "CANDIDATE_NOT_APPLICABLE"), "unknown applicability")

    # A completed negative engineering result is FAIL. Missing or non-terminal
    # engineering evidence is BLOCKED and must never be represented as success.
    if any(value == "failure" for value in engineering):
        return "failure", "Mandatory repository engineering evidence failed"
    if not engineering or any(value != "success" for value in engineering):
        return "action_required", "BLOCKED: mandatory engineering evidence missing or incomplete"

    if route == "CANDIDATE_NOT_APPLICABLE":
        if any(value == "failure" for value in experience):
            return "failure", "Applicable Experience checks failed"
        if len(experience) != 2 or any(value != "success" for value in experience):
            return "action_required", "BLOCKED: applicable Experience evidence missing or incomplete"
        if source == "success" or source == "skipped":
            return "success", "Provider not applicable to reviewed chart-only scope"
        if source == "failure" and acquisition_blocked is True:
            return "success", "Provider not applicable; exact external acquisition block verified"
        if source == "failure" and acquisition_blocked is None:
            return "action_required", "BLOCKED: provider acquisition failure could not be independently classified"
        if source == "failure":
            return "failure", "Unexpected provider validation failure; no exemption"
        return "action_required", "BLOCKED: provider evidence state is missing or incomplete"

    if source == "success":
        return "success", "Required source matrix and engineering evidence passed"
    if source == "failure" and acquisition_blocked is True:
        return "action_required", "BLOCKED: required provider evidence could not be acquired"
    if source == "failure" and acquisition_blocked is None:
        return "action_required", "BLOCKED: provider acquisition failure could not be independently classified"
    if source == "failure":
        return "failure", "Required provider source validation failed"
    return "action_required", "BLOCKED: required provider evidence is missing or incomplete"


def approved_files(root):
    """All issuer inputs plus tracked workflow, action, Foundation and policy files."""
    paths = set(FILES)
    tracked = git(root, "ls-files", "-z", "--", ".github/workflows",
                  ".github/actions", ".github/foundation-tests", ".baobab",
                  "scripts/codespaces", "fixtures/dev10-private-consumer")
    paths.add(".node-version")
    paths.update(item.decode("utf-8", errors="surrogateescape")
                 for item in tracked.split(bytes([0])) if item)
    return tuple(sorted(paths))


def approval_bundle(root):
    """Render the exact digest material required in the independently held authority record."""
    require(not git(root, "status", "--porcelain", "--untracked-files=no").strip(),
            "approval bundle requires a clean committed worktree")
    paths = approved_files(root)
    digests = {}
    for name in paths:
        path = root / name
        require(path.is_file() and not path.is_symlink(),
                "approval input must be a regular file: " + name)
        digests[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "evaluator_commit": git(root, "rev-parse", "HEAD").decode().strip(),
        "policy_sha256": digests["scripts/dev10_gate_routing.py"],
        "sha256": digests
    }


def changed_protected_inputs(paths):
    """Return issuer inputs and all workflow/action definitions changed by a PR."""
    return sorted(
        path for path in set(paths)
        if path in FILES or path == ".node-version" or path.startswith(
            (".github/workflows/", ".github/actions/", ".github/foundation-tests/",
             ".baobab/", "scripts/codespaces/", "fixtures/dev10-private-consumer/"))
    )


def dev10_workflow_failure_explained(run_conclusion, source, candidate):
    return (run_conclusion == "success" or
            (run_conclusion == "failure" and source in ("failure", "skipped") and
             candidate == "failure"))


def candidate_aggregate_consistent(source, regressions, consumer, candidate):
    expected = ("success" if all(value == "success"
                                 for value in (source, regressions, consumer))
                else "failure")
    return candidate == expected


def candidate_aggregate_log_matches(job, source, regressions, consumer, candidate, log):
    """Prove the trusted candidate aggregator step ran and reported its exact inputs."""
    if job.get("conclusion") != candidate:
        return False
    steps = [step for step in job.get("steps", [])
             if step.get("name") == "Evaluate existing DEV-10 evidence without granting authority"]
    if len(steps) != 1 or steps[0].get("conclusion") != candidate:
        return False
    expected = (
        "source-matrix=" + source,
        "independent-regressions=" + regressions,
        "private-consumer=" + consumer
    )
    log_lines = log.splitlines()
    if not all(any(line == value or line.endswith("Z " + value)
                   for line in log_lines) for value in expected):
        return False
    if candidate == "success":
        return ("DEV-10 evidence aggregate passed; candidate only, not protected "
                "applicability or programme acceptance") in log
    if candidate == "failure":
        return "DEV-10 evidence incomplete or unsuccessful; no qualification granted" in log
    return False


def workflow_receipt(run, base, source_head):
    return {
        "run_id": run["id"], "attempt": run["run_attempt"],
        "path": run["path"], "event": run["event"],
        "workflow_run_head_sha": run["head_sha"],
        "source_head_sha": source_head, "base_sha": base,
        "conclusion": run["conclusion"], "created_at": run["created_at"]
    }


def job_receipt(job):
    return {
        "workflow_run_id": job["run_id"],
        "workflow_run_attempt": job["workflow_run_attempt"],
        "workflow_run_head_sha": job["workflow_run_head_sha"],
        "source_head_sha": job["source_head_sha"],
        "job_id": job["id"], "check_run_id": job["check_run_id"],
        "conclusion": job["conclusion"]
    }


def evaluate(token, root, number, base, head):
    pr = bound_pr(token, number, base, head)
    head_ref = pr["head"]["ref"]
    # Fetch Git objects only. Do not checkout, import or execute candidate files.
    env = dict(os.environ, GIT_CONFIG_COUNT="1",
               GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
               GIT_CONFIG_VALUE_0="AUTHORIZATION: basic " +
               base64.b64encode(("x-access-token:" + token).encode()).decode())
    git(root, "fetch", "--no-tags", "https://github.com/" + REPO + ".git",
        "refs/pull/" + str(number) + "/head", env=env)
    require(git(root, "rev-parse", "FETCH_HEAD").decode().strip() == head, "fetched head changed")
    route = routing.evaluate(root, base, head)
    require(route["merge_base_sha"] == base, "candidate must include current base")
    route = dict(route, execution_mode="PROTECTED_ISSUER")
    changed = git(root, "diff", "--name-only", "--no-renames", "-z", base, head, "--").split(bytes([0]))
    changed = [path.decode("utf-8", errors="surrogateescape") for path in changed if path]
    protected_changes = changed_protected_inputs(changed)
    if protected_changes:
        return ("action_required",
                "BLOCKED: PR changes protected qualification evaluator, policy, workflow or tests",
                route, {"protected_inputs_modified": protected_changes})

    evidence = {"workflow_runs": {}, "jobs": {}}
    engineering = []
    runs, jobs_by_workflow = {}, {}
    for workflow in REQUIRED:
        run, jobs = jobs_for(token, number, base, head, head_ref, workflow)
        runs[workflow], jobs_by_workflow[workflow] = run, jobs
        evidence["workflow_runs"][workflow] = workflow_receipt(run, base, head)
        evidence["jobs"][workflow] = {}
        for name in REQUIRED[workflow]:
            job = checked_job(token, jobs, name, head)
            evidence["jobs"][workflow][name] = job_receipt(job)
            engineering.append(job["conclusion"])

    run_head_shas = {run["head_sha"] for run in runs.values()}
    require(len(run_head_shas) == 1,
            "required workflows did not execute against the same test commit SHA")
    evidence["qualification_check_sha"] = next(iter(run_head_shas))
    foundation_run = runs["foundation.yml"]
    ci_run = runs["ci.yml"]
    dev10_run = runs["dev10-tooling.yml"]
    if foundation_run["conclusion"] != "success" or ci_run["conclusion"] != "success":
        return ("failure",
                "Foundation or Canonical CI workflow did not conclude success",
                route, evidence)

    dev10_jobs = jobs_by_workflow["dev10-tooling.yml"]
    expected_dev10_jobs = set(REQUIRED["dev10-tooling.yml"]) | {
        "source-matrix", "DEV-10 / Qualification Candidate"
    }
    require(set(dev10_jobs) == expected_dev10_jobs,
            "DEV-10 workflow job set changed from the approved contract")
    source = checked_job(token, dev10_jobs, "source-matrix", head)
    candidate = checked_job(token, dev10_jobs, "DEV-10 / Qualification Candidate", head)
    evidence["jobs"]["dev10-tooling.yml"]["source-matrix"] = job_receipt(source)
    evidence["jobs"]["dev10-tooling.yml"]["DEV-10 / Qualification Candidate"] = job_receipt(candidate)
    acquisition_evidence = source_acquisition_evidence(token, root, source)
    acquisition = acquisition_evidence["verified_outage"]
    evidence["provider_acquisition"] = acquisition_evidence

    if source["conclusion"] not in ("success", "failure", "skipped"):
        return ("action_required", "BLOCKED: source-matrix job is not classifiable",
                route, evidence)
    if candidate["conclusion"] not in ("success", "failure"):
        return ("action_required", "BLOCKED: DEV-10 candidate aggregate is incomplete",
                route, evidence)
    if not candidate_aggregate_consistent(
            source["conclusion"], engineering[-2], engineering[-1],
            candidate["conclusion"]):
        return ("failure", "DEV-10 candidate aggregate contradicts its component jobs",
                route, evidence)
    try:
        candidate_log = fetch_job_logs(token, candidate["id"])
    except Exception:
        return ("action_required",
                "BLOCKED: DEV-10 candidate aggregate execution log is unavailable",
                route, evidence)
    if not candidate_aggregate_log_matches(
            candidate, source["conclusion"], engineering[-2], engineering[-1],
            candidate["conclusion"], candidate_log):
        return ("failure",
                "DEV-10 candidate aggregate step did not report the exact component evidence",
                route, evidence)
    if not dev10_workflow_failure_explained(
            dev10_run["conclusion"], source["conclusion"], candidate["conclusion"]):
        return ("failure",
                "DEV-10 workflow failed outside the provider source-matrix failure",
                route, evidence)

    experience = []
    if route["provider_qualification"] == "CANDIDATE_NOT_APPLICABLE":
        exp_run, exp_jobs = jobs_for(
            token, number, base, head, head_ref, "experience-foundations.yml")
        evidence["workflow_runs"]["experience-foundations.yml"] = workflow_receipt(exp_run, base, head)
        evidence["jobs"]["experience-foundations.yml"] = {}
        if exp_run["head_sha"] != evidence["qualification_check_sha"]:
            return ("action_required",
                    "BLOCKED: Experience Foundations ran against a different test commit SHA",
                    route, evidence)
        if exp_run["conclusion"] != "success":
            return ("failure", "Experience Foundations workflow did not conclude success",
                    route, evidence)
        for name in EXPERIENCE:
            job = checked_job(token, exp_jobs, name, head)
            experience.append(job["conclusion"])
            evidence["jobs"]["experience-foundations.yml"][name] = job_receipt(job)

    conclusion, reason = decide(
        route["provider_qualification"], engineering, source["conclusion"],
        experience, acquisition)
    return conclusion, reason, route, evidence


def latest_bound_run_sha(token, number, base, head, head_ref):
    """Find the latest CI test SHA for this exact PR association, even if still pending."""
    workflow = "ci.yml"
    path = ".github/workflows/" + workflow
    runs = []
    for page in range(1, 11):
        query = urllib.parse.urlencode({
            "event": "pull_request", "branch": head_ref,
            "per_page": 100, "page": page
        })
        listing = api(token, PREFIX + "/actions/workflows/" + workflow +
                      "/runs?" + query)
        if page == 1:
            require(listing["total_count"] <= 1000, "ambiguous CI workflow history")
        runs.extend(listing["workflow_runs"])
        if len(listing["workflow_runs"]) < 100:
            break
    else:
        raise ValueError("CI workflow history exceeds bounded 1000-run search")
    matches = [run for run in runs if run_bound(run, number, base, head, head_ref, path)]
    if not matches:
        return None
    run = max(matches, key=lambda item: (item["created_at"], item["id"], item["run_attempt"]))
    return run["head_sha"]


def upsert_qualification_check(token, pr_number, base, source_head, check_sha,
                                conclusion, reason, receipt):
    """Maintain one issuer check on the exact commit tested by the required workflows."""
    external_id = ("res02:" + str(pr_number) + ":" + base + ":" +
                   source_head + ":" + check_sha)
    receipt = dict(receipt, check_sha=check_sha)
    summary = "Qualification receipt:\n" + json.dumps(receipt, sort_keys=True, indent=2)
    query = urllib.parse.urlencode({
        "check_name": CONTEXT, "app_id": APP_ID, "per_page": 100
    })
    existing = api(token, PREFIX + "/commits/" + check_sha + "/check-runs?" + query)
    require(existing["total_count"] <= 100, "ambiguous existing qualification check history")
    matches = [item for item in existing["check_runs"]
               if item.get("name") == CONTEXT and item.get("app", {}).get("id") == APP_ID and
               item.get("head_sha") == check_sha and
               item.get("external_id", "").startswith("res02:" + str(pr_number) + ":")]
    require(len(matches) <= 1, "duplicate issuer checks exist for this tested commit")
    payload = {"name": CONTEXT, "head_sha": check_sha, "status": "completed",
               "conclusion": conclusion, "external_id": external_id,
               "output": {"title": reason, "summary": summary}}
    if matches:
        check = api(token, PREFIX + "/check-runs/" + str(matches[0]["id"]), "PATCH", payload)
    else:
        check = api(token, PREFIX + "/check-runs", "POST", payload)
    require(check["app"]["id"] == APP_ID and check["head_sha"] == check_sha and
            check["name"] == CONTEXT and check["conclusion"] == conclusion and
            check["external_id"] == external_id,
            "qualification check identity mismatch")
    return check


def publish_blocked(token, pr_number, base, head, authority_raw, error):
    """Publish BLOCKED and replace any prior exact-PR result on source or test-merge SHA."""
    pr = bound_open_pr(token, pr_number, base, head)
    authority_digest = hashlib.sha256(authority_raw.encode()).hexdigest()
    reason = "BLOCKED: release authority, independent approval or required CI evidence is missing, expired, revoked or unverifiable"
    receipt = {
        "repository_id": REPO_ID, "pr": pr_number, "base_sha": base, "head_sha": head,
        "issuer_app_id": APP_ID, "installation_id": INSTALLATION_ID,
        "authority_sha256": authority_digest, "decision": "BLOCKED",
        "check_conclusion": "action_required", "reason": reason,
        "failure_class": type(error).__name__
    }
    candidates = []
    try:
        tested_sha = latest_bound_run_sha(token, pr_number, base, head, pr["head"]["ref"])
        if isinstance(tested_sha, str) and re.fullmatch(r"[0-9a-f]{40}", tested_sha):
            candidates.append(tested_sha)
    except Exception:
        # Check placement is best-effort; the result remains BLOCKED on a known PR SHA.
        pass
    merge_sha = pr.get("merge_commit_sha")
    for candidate in (head, merge_sha):
        if (isinstance(candidate, str) and
                re.fullmatch(r"[0-9a-f]{40}", candidate) and candidate not in candidates):
            candidates.append(candidate)
    existing_shas = []
    query = urllib.parse.urlencode({
        "check_name": CONTEXT, "app_id": APP_ID, "per_page": 100
    })
    for candidate in candidates:
        listing = api(token, PREFIX + "/commits/" + candidate + "/check-runs?" + query)
        require(listing["total_count"] <= 100, "ambiguous prior qualification check history")
        if any(item.get("name") == CONTEXT and item.get("app", {}).get("id") == APP_ID and
               item.get("head_sha") == candidate and
               item.get("external_id", "").startswith("res02:" + str(pr_number) + ":")
               for item in listing["check_runs"]):
            existing_shas.append(candidate)
    targets = existing_shas or [candidates[0]]
    for check_sha in targets:
        check = upsert_qualification_check(
            token, pr_number, base, head, check_sha,
            "action_required", reason, receipt)
        print("Published BLOCKED check " + str(check["id"]) + " on " + check_sha)


def issue_for_pr(token, root, pr_number, base, head, authority_raw, record, approval):
    """Evaluate and publish one current PR, rechecking all authority before publication."""
    if os.environ["GITHUB_SHA"] != base:
        publish_blocked(token, pr_number, base, head, authority_raw,
                        ValueError("PR base is not the current protected main SHA"))
        return
    try:
        bound_pr(token, pr_number, base, head)
        conclusion, reason, route, evidence = evaluate(
            token, root, pr_number, base, head)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError,
            urllib.error.URLError) as error:
        publish_blocked(token, pr_number, base, head, authority_raw, error)
        return

    receipt = {
        "repository_id": REPO_ID, "pr": pr_number, "base_sha": base, "head_sha": head,
        "issuer_app_id": APP_ID, "installation_id": INSTALLATION_ID,
        "authority_sha256": hashlib.sha256(authority_raw.encode()).hexdigest(),
        "approval_reference": record["approval_reference"],
        "release_approval": approval, "custodian": record["custodian"],
        "revocation_source": record["revocation_source"],
        "authority_effective_at": record["effective_at"],
        "authority_expires_at": record["expires_at"],
        "evaluator_commit": record["evaluator_commit"],
        "evaluator_sha256": record["sha256"]["scripts/dev10_qualification_issuer.py"],
        "policy": routing.POLICY,
        "policy_sha256": record["sha256"]["scripts/dev10_gate_routing.py"],
        "decision": ("PASS" if conclusion == "success" else
                     "FAIL" if conclusion == "failure" else "BLOCKED"),
        "check_conclusion": conclusion, "reason": reason,
        "routing": route, "evidence": evidence
    }
    try:
        current_record = read_authority(
            root, authority_raw, dt.datetime.now(dt.timezone.utc))
        current_approval = verify_release_approval(token, current_record, root)
        # Re-read refs after the slower approval verification, immediately before publication.
        pr = bound_pr(token, pr_number, base, head)
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError,
            urllib.error.URLError) as error:
        publish_blocked(token, pr_number, base, head, authority_raw, error)
        return
    receipt["release_approval"] = current_approval
    receipt["authority_sha256"] = hashlib.sha256(authority_raw.encode()).hexdigest()
    check_sha = evidence.get("qualification_check_sha")
    if not isinstance(check_sha, str) or re.fullmatch(r"[0-9a-f]{40}", check_sha) is None:
        merge_sha = pr.get("merge_commit_sha")
        check_sha = (merge_sha if isinstance(merge_sha, str) and
                     re.fullmatch(r"[0-9a-f]{40}", merge_sha) else head)
    receipt["check_sha"] = check_sha
    check = upsert_qualification_check(
        token, pr_number, base, head, check_sha, conclusion, reason, receipt)
    print("Published qualification check " + str(check["id"]) + ": " + conclusion)


def sweep_open_prs(token, root, authority_raw, pre_error=None):
    """Reconcile every open same-repository PR and revoke stale exact-head receipts."""
    record = approval = None
    failure = pre_error
    if failure is None:
        try:
            record = read_authority(root, authority_raw, dt.datetime.now(dt.timezone.utc))
            approval = verify_release_approval(token, record, root)
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError,
                urllib.error.URLError) as error:
            failure = error

    processed = 0
    for page in range(1, 11):
        pulls = api(token, PREFIX + "/pulls?state=open&per_page=100&page=" + str(page))
        for pr in pulls:
            if (pr.get("state", "open") != "open" or
                    pr.get("base", {}).get("ref") != "main" or
                    pr.get("base", {}).get("repo", {}).get("id") != REPO_ID or
                    pr.get("head", {}).get("repo", {}).get("id") != REPO_ID):
                continue
            try:
                number = pr["number"]
                base = sha(pr["base"]["sha"])
                head = sha(pr["head"]["sha"])
                if failure is not None:
                    publish_blocked(token, number, base, head, authority_raw, failure)
                else:
                    issue_for_pr(token, root, number, base, head,
                                 authority_raw, record, approval)
                processed += 1
            except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError,
                    urllib.error.URLError):
                # A concurrent close or force-push is picked up on the next sweep/event.
                continue
        if len(pulls) < 100:
            print("Reconciled " + str(processed) + " open PRs")
            return 0
    raise ValueError("open PR sweep exceeded the bounded 1000-PR safety limit")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pr", type=int)
    parser.add_argument("--base")
    parser.add_argument("--head")
    parser.add_argument("--sweep", action="store_true")
    parser.add_argument("--print-approval-bundle", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.print_approval_bundle:
        print(json.dumps(approval_bundle(root), sort_keys=True, indent=2))
        return 0
    event = os.environ["GITHUB_EVENT_NAME"]
    require(os.environ["GITHUB_REF"] == "refs/heads/main" and
            event in ("workflow_dispatch", "workflow_run", "schedule") and
            os.environ["GITHUB_REPOSITORY"] == REPO and
            int(os.environ["GITHUB_REPOSITORY_ID"]) == REPO_ID and
            git(root, "rev-parse", "HEAD").decode().strip() == os.environ["GITHUB_SHA"],
            "issuer must run from exact current main")
    authority_raw = os.environ.get("DEV10_QUALIFICATION_AUTHORITY", "")
    token = authenticate(os.environ.pop("DEV10_QUALIFICATION_APP_PRIVATE_KEY"))
    try:
        verify_issuer_run(token)
        if args.sweep:
            require(event == "schedule", "sweep is reserved for scheduled revocation checks")
            try:
                require(os.environ["DEV10_QUALIFICATION_APP_ID"] == str(APP_ID) and
                        os.environ["DEV10_QUALIFICATION_INSTALLATION_ID"] == str(INSTALLATION_ID),
                        "configured issuer identity mismatch")
                return sweep_open_prs(token, root, authority_raw)
            except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError,
                    urllib.error.URLError) as error:
                return sweep_open_prs(token, root, authority_raw, error)

        require(event in ("workflow_dispatch", "workflow_run") and
                isinstance(args.pr, int) and args.pr > 0 and isinstance(args.head, str),
                "exact PR number and head are required outside the scheduled sweep")
        head = sha(args.head)
        if event == "workflow_run":
            event_pr = api(token, PREFIX + "/pulls/" + str(args.pr))
            base = sha(event_pr["base"]["sha"])
            require(event_pr["head"]["sha"] == head,
                    "workflow-run event head is no longer the current PR head")
        else:
            require(isinstance(args.base, str), "manual dispatch requires an exact base SHA")
            base = sha(args.base)
        if os.environ["GITHUB_SHA"] != base:
            publish_blocked(token, args.pr, base, head, authority_raw,
                            ValueError("PR base is not the current protected main SHA"))
            return 0

        try:
            require(os.environ["DEV10_QUALIFICATION_APP_ID"] == str(APP_ID) and
                    os.environ["DEV10_QUALIFICATION_INSTALLATION_ID"] == str(INSTALLATION_ID),
                    "configured issuer identity mismatch")
            record = read_authority(root, authority_raw, dt.datetime.now(dt.timezone.utc))
            approval = verify_release_approval(token, record, root)
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError,
                urllib.error.URLError) as error:
            publish_blocked(token, args.pr, base, head, authority_raw, error)
            return 0

        issue_for_pr(token, root, args.pr, base, head, authority_raw, record, approval)
        return 0
    finally:
        api(token, "/installation/token", "DELETE")
if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError, urllib.error.URLError) as error:
        # Do not print exception bodies, environment data, credentials or signed URLs.
        print("Qualification blocked: " + type(error).__name__)
        raise SystemExit(1)
