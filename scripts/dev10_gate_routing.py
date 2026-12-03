"""Evaluate proposed DEV-10 applicability against an exact Shared PR diff."""
import argparse
import json
from pathlib import Path
import re
import subprocess


POLICY = "adr-shared-047-res-02-shadow.v1"
# The Experience Foundations workflow builds, lints and tests these files.
# Release, dependency and tooling files stay outside this proposed scope.
EXPERIENCE_PATHS = {
    b"packages/experience-charts/src/index.ts",
    b"packages/experience-charts/tests/charts.test.ts",
}


def git(root, *args):
    return subprocess.run(
        ["git", "--no-replace-objects", "-C", str(root), *args],
        check=True,
        capture_output=True,
    ).stdout


def evaluate(root, base, head):
    for sha in (base, head):
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError("base and head must be exact Git commit SHAs")
        if git(root, "cat-file", "-t", sha).strip() != b"commit":
            raise ValueError("base and head must be commit objects")

    if git(root, "rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("complete Git history is required for applicability evaluation")
    merge_bases = git(root, "merge-base", "--all", base, head).splitlines()
    if len(merge_bases) != 1:
        raise ValueError("a unique merge base is required for applicability evaluation")
    merge_base = merge_bases[0].decode("ascii")

    raw = git(
        root, "diff", "--raw", "-z", "--no-renames", "--no-ext-diff",
        "--ignore-submodules=none", "--no-relative", merge_base, head, "--",
    )
    records = raw.split(b"\0")[:-1]
    if len(records) % 2:
        raise ValueError("unexpected Git diff record")
    paths = []
    for metadata, path in zip(records[::2], records[1::2], strict=True):
        old_mode, new_mode, _, _, status = metadata.split()
        is_experience_modification = (
            path in EXPERIENCE_PATHS
            and status == b"M"
            and old_mode == b":100644"
            and new_mode == b"100644"
        )
        paths.append({
            "path": path.decode("utf-8", errors="surrogateescape"),
            "reason": (
                "experience_charts_regular_file_modified" if is_experience_modification
                else "outside_reviewed_experience_file_scope"
            ),
            "engineering_only_candidate": is_experience_modification,
        })

    # An out-of-date base also requires review of changes on the target branch.
    # Keep the proposed shortcut unavailable until the head includes that base.
    candidate = base == merge_base and bool(paths) and all(
        changed["engineering_only_candidate"] for changed in paths
    )
    if base != merge_base:
        reason = "head_does_not_include_exact_base"
    elif not paths:
        reason = "empty_diff"
    elif candidate:
        reason = "all_paths_are_experience_chart_modifications"
    else:
        reason = "one_or_more_paths_require_provider_review"
    return {
        "policy": POLICY,
        "execution_mode": "SHADOW_ONLY",
        "base_sha": base,
        "head_sha": head,
        "merge_base_sha": merge_base,
        "repository_engineering": "REQUIRED",
        "provider_qualification": "CANDIDATE_NOT_APPLICABLE" if candidate else "REQUIRED",
        "reason": reason,
        "paths": paths,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, default=Path.cwd())
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args()
    try:
        report = evaluate(args.repository, args.base, args.head)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(2, f"DEV-10 routing could not be established: {error}\n")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
