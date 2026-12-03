"""Check a source-only toolchain snapshot against its immutable provider."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import os
import stat
import subprocess
import yaml

from development_environment import unique

ROOT = Path(__file__).resolve().parents[1]
REPOS = {'baobab-dev', 'shared', 'baobab-cp', 'baobab-pulse', 'baobab-erp', 'baobab-subscriptions', 'baobab-payments', 'baobab-trade', 'thamani', 'zuribeans', 'baobab-tms', 'infrastructure', 'nabhold'}

def require(condition, message):
    if not condition:
        raise ValueError(message)


MAX_EVIDENCE_BYTES = 1024 * 1024  # Per source configuration document.


def read_provider_files(root, expected):
    files = {}
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    # Keep directory descriptors open so a rename cannot redirect a later read.
    root_fd = os.open(root, directory_flags)
    try:
        config_fd = os.open("config", directory_flags, dir_fd=root_fd)
        try:
            for name, key in (
                ("capabilities.yaml", "capabilities_sha256"),
                ("versions.lock", "versions_lock_sha256"),
            ):
                path = f"config/{name}"
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=config_fd)
                try:
                    info = os.fstat(fd)
                    require(stat.S_ISREG(info.st_mode), f"expected regular evidence file: {path}")
                    require(info.st_size <= MAX_EVIDENCE_BYTES, f"oversize evidence file: {path}")
                    with os.fdopen(fd, "rb", closefd=False) as stream:
                        data = stream.read(MAX_EVIDENCE_BYTES + 1)
                    require(len(data) <= MAX_EVIDENCE_BYTES, f"oversize evidence file: {path}")
                    require(hashlib.sha256(data).hexdigest() == expected[key], f"provider evidence digest mismatch: {path}")
                    files[path] = data
                finally:
                    os.close(fd)
        finally:
            os.close(config_fd)
    finally:
        os.close(root_fd)
    return files


def check_provider_profiles(capabilities):
    raw = yaml.safe_load(capabilities)['capabilities']

    def flatten(value, prefix=''):
        return [cap for key, child in value.items() if key != 'extends' for cap in (flatten(child, prefix + key + '.') if isinstance(child, dict) else [prefix + key])]

    catalogue = json.loads((ROOT / '.baobab/environment-profiles.json').read_text())
    for name, policy in catalogue['profiles'].items():
        expected = flatten(raw[name])
        if 'extends' in raw[name]:
            expected += flatten(raw[raw[name]['extends']])
        require(set(policy['capabilities']) == set(expected), 'profile capability drift')


def check_read_model():
    matrix = json.loads((ROOT / '.baobab/dev10-toolchain-matrix.json').read_text())
    require(matrix['schema'] == 'dev10-toolchain-matrix.v1', 'invalid DEV-10 matrix')
    require(matrix['purpose'] == 'READ_MODEL_NOT_AUTHORITY', 'invalid DEV-10 matrix')
    for key in ('clean_codespace_qualified', 'fleet_upgrade_qualified', 'postgres_physical_migration_qualified', 'production_authorized'):
        require(matrix[key] is False, 'invalid DEV-10 matrix')
    targets = json.loads((ROOT / '.baobab/dev10-target-toolchains.json').read_text())
    require(targets['schema'] == 'dev10-target-toolchains.v1', 'invalid DEV-10 target policy')
    require(targets['state'] == 'PREFERRED_TARGET_NOT_ENGINEERING_QUALIFIED', 'targets must not claim adoption')
    require(targets['provider_source_sha'] == matrix['provider']['source_sha'], 'target/provider baseline mismatch')
    require(targets['current_effective_source']['pnpm'] == matrix['provider']['source_configuration']['pnpm'], 'effective pnpm drift')
    require(targets['current_effective_source']['node'] == matrix['provider']['source_configuration']['node_major'], 'effective Node drift')
    require(targets['targets']['node']['series'] == '26' and targets['targets']['node']['lts'] == 'ACTIVE_LTS', 'Node LTS target missing')
    require(targets['targets']['pnpm']['series'] == '12', 'pnpm 12 target missing')
    require(targets['targets']['postgresql']['major'] == 17, 'PG17 target missing')
    require(targets['targets']['java']['major'] == 21, 'Java21 target missing')
    require(matrix['provider']['merge_observation']['merged_main_sha'] == matrix['provider']['source_sha'], 'merged owner source mismatch')
    rows = matrix['repositories']
    require(len(rows) == len(REPOS) and {r['repo'] for r in rows} == REPOS, 'invalid DEV-10 matrix')
    for r in rows:
        require(re.fullmatch('[a-f0-9]{40}', r['source_sha']), 'invalid DEV-10 matrix')
        require(r['fresh_codespace_observed'] is False and r['upgrade_branch_qualified'] is False, 'invalid DEV-10 matrix')
        require(r['evidence_urls'] == ['https://github.com/baobab-platform/' + r['repo'] + '/tree/' + r['source_sha']], 'invalid DEV-10 matrix')
    return matrix['provider']


def check(provider=None):
    source = check_read_model()
    if provider is None:
        print('VALID_DEV10_MATRIX_READ_MODEL; provider source unchecked')
        return

    sha = subprocess.run(['git', '-C', str(provider), 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
    require(sha == source['source_sha'], 'provider checkout must equal observed immutable source')
    files = read_provider_files(provider, source)
    check_provider_profiles(files['config/capabilities.yaml'])
    print('VALID_DEV10_SOURCE_MATRIX; no Codespace, fleet upgrade or database migration qualification')


def preflight(snapshot, policy_path, expected_policy_digest):
    policy_bytes = policy_path.read_bytes()
    require(
        hashlib.sha256(policy_bytes).hexdigest() == expected_policy_digest,
        'recovery policy digest does not match the independently supplied digest',
    )
    policy = json.loads(policy_bytes, object_pairs_hook=unique)
    evidence_fields = {
        'source_sha': 40,
        'capabilities_sha256': 64,
        'versions_lock_sha256': 64,
    }
    require(
        isinstance(policy, dict) and set(policy) == {'schema', 'repository', *evidence_fields},
        'invalid recovery policy fields',
    )
    require(policy['schema'] == 'dev10-source-recovery-preflight.v1', 'unsupported recovery policy')
    require(policy['repository'] == 'baobab-platform/baobab-dev', 'unexpected provider repository')
    source = check_read_model()
    for field, length in evidence_fields.items():
        value = policy[field]
        require(
            isinstance(value, str) and len(value) == length and re.fullmatch(r'[a-f0-9]+', value),
            f'invalid recovery policy value: {field}',
        )
        require(value == source[field], f'protected recovery policy and matrix disagree: {field}')

    files = read_provider_files(snapshot, policy)
    check_provider_profiles(files['config/capabilities.yaml'])
    print(json.dumps({
        'status': 'PREFLIGHT_PASSED',
        'qualification': 'BLOCKED_UNVERIFIED_PROVENANCE',
        'repository': policy['repository'],
        'source_sha': policy['source_sha'],
        'policy_sha256': expected_policy_digest,
    }, sort_keys=True))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group()
    source.add_argument('--provider-root', type=Path)
    source.add_argument('--snapshot-preflight', type=Path)
    p.add_argument('--recovery-policy', type=Path)
    p.add_argument('--expected-recovery-policy-sha256')
    args = p.parse_args()
    if args.snapshot_preflight is not None:
        if args.recovery_policy is None or not re.fullmatch(
            '[a-f0-9]{64}', args.expected_recovery_policy_sha256 or ''
        ):
            p.error('snapshot preflight requires a recovery policy and its independently supplied SHA-256')
        preflight(args.snapshot_preflight, args.recovery_policy, args.expected_recovery_policy_sha256)
    else:
        if args.recovery_policy is not None or args.expected_recovery_policy_sha256 is not None:
            p.error('recovery policy arguments require --snapshot-preflight')
        check(args.provider_root)
