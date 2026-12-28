#!/usr/bin/env python3

# SPDX-License-Identifier: GPL-3.0
# Copyright (C) 2026 wentywenty

"""route_debs.py - 下载所有 repo 的 deb，集中后按 routing.yaml 分拣到 incoming/<suite>/"""

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

import yaml

TMP_DIR = 'tmp_debs'
MANIFEST_FILE = 'manifest.json'
DOWNLOAD_TIMEOUT = int(os.environ.get('ROUTE_DEBS_TIMEOUT', '900'))
DOWNLOAD_RETRIES = max(1, int(os.environ.get('ROUTE_DEBS_RETRIES', '3')))
# Optional release-asset mirror, e.g. https://ghfast.top. The GitHub API still
# lists assets; only the asset host is rewritten.
ASSET_MIRRORS = [
    item.strip().rstrip('/')
    for item in os.environ.get(
        'ROUTE_DEBS_ASSET_MIRRORS',
        os.environ.get('ROUTE_DEBS_ASSET_MIRROR', ''),
    ).split(',')
    if item.strip()
]


def _deb_field(deb_path: str, field: str) -> str:
    try:
        r = subprocess.run(
            ['dpkg-deb', '-f', deb_path, field],
            capture_output=True, text=True, timeout=10,
        )
        return r.stdout.strip()
    except Exception:
        return "?"


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _is_missing(text):
    lower = text.lower()
    return (
        'http 404' in lower
        or 'release not found' in lower
        or 'no assets match' in lower
        or 'no assets to download' in lower
    )


def _gh_json(args, env):
    detail = ''
    for attempt in range(1, DOWNLOAD_RETRIES + 1):
        try:
            ret = subprocess.run(['gh', *args], capture_output=True, text=True,
                                 timeout=60, env=env)
        except subprocess.TimeoutExpired:
            detail = 'gh api timeout'
        else:
            if ret.returncode == 0:
                try:
                    return json.loads(ret.stdout), None
                except json.JSONDecodeError as exc:
                    detail = f'bad JSON: {exc}'
            else:
                detail = (ret.stderr or ret.stdout).strip()
                if _is_missing(detail):
                    return None, detail
        if attempt < DOWNLOAD_RETRIES:
            time.sleep(2 * attempt)
    return None, detail


def _normalize_repo(entry):
    """Return (repo, tag) for a repos entry.

    An entry is either "owner/name" (latest release) or a mapping with
    "repo" and an optional "tag" that pins a specific release.
    """
    if isinstance(entry, str):
        return entry, None
    if isinstance(entry, dict):
        repo = entry.get('repo')
        if not repo:
            raise ValueError(f'repos entry missing "repo": {entry!r}')
        return repo, entry.get('tag') or None
    raise ValueError(f'invalid repos entry: {entry!r}')


ROS_DISTROS = ('foxy', 'humble', 'iron', 'jazzy', 'kilted', 'rolling')
DEB_ARCHES = ('amd64', 'arm64', 'armhf', 'armel', 'i386', 'riscv64', 'ppc64el', 's390x')


def _filter_reason(basename, filters):
    """Return why the asset is rejected, or None when it passes the filters."""
    if not filters:
        return None

    distro = (filters.get('ros_distro') or '').strip()
    if distro:
        match = re.search(r'_(' + '|'.join(ROS_DISTROS) + r')\.deb$', basename)
        if match and match.group(1) != distro:
            return f'ROS {match.group(1)}'

    archs = filters.get('architectures') or []
    if archs:
        match = re.search(
            r'_(' + '|'.join(DEB_ARCHES) + r')(?:_|\.deb$)', basename)
        if match and match.group(1) not in archs:
            return f'arch {match.group(1)}'

    return None


def _download_with_mirror(repo, env, tag=None):
    failures = []
    endpoint = f'repos/{repo}/releases/tags/{tag}' if tag else f'repos/{repo}/releases/latest'
    data, error = _gh_json(['api', endpoint], env)
    if error:
        if _is_missing(error):
            print('   ⏭️ 无 release，跳过。')
        else:
            print(f'   ❌ API 失败: {error[:500]}')
            failures.append(f'{repo}: API: {error[:200]}')
        return failures
    assets = data.get('assets', []) if isinstance(data, dict) else []
    debs = [item for item in assets if str(item.get('name', '')).endswith('.deb')]
    if not debs:
        print('   ⏭️ release 无 .deb 资产，跳过。')
        return failures
    for asset in debs:
        name = asset['name']
        dest = os.path.join(TMP_DIR, name)
        downloaded = False
        errors = []
        for mirror in ASSET_MIRRORS:
            url = f"{mirror}/{asset['browser_download_url']}"
            command = [
                'curl', '-L', '--fail', '--silent', '--show-error',
                '--retry', str(DOWNLOAD_RETRIES), '--retry-delay', '3',
                '--connect-timeout', '20', '--max-time', str(DOWNLOAD_TIMEOUT),
                '-o', dest, url,
            ]
            try:
                ret = subprocess.run(command, capture_output=True, text=True,
                                     timeout=DOWNLOAD_TIMEOUT + 60, env=env)
            except subprocess.TimeoutExpired:
                errors.append(f'{mirror}: timeout')
                print(f'   ❌ 下载超时（{DOWNLOAD_TIMEOUT}s）: {name} via {mirror}')
                continue
            if ret.returncode == 0:
                downloaded = True
                break
            detail = (ret.stderr or ret.stdout).strip()
            errors.append(f'{mirror}: {detail[:160]}')
            print(f'   ❌ 下载失败: {name} via {mirror}: {detail[:300]}')
        if not downloaded:
            failures.append(f'{repo}/{name}: download failed ({"; ".join(errors)})')
            continue
        digest = str(asset.get('digest') or '')
        if digest.startswith('sha256:') and _sha256(dest) != digest[7:]:
            print(f'   ❌ 校验失败: {name}')
            os.remove(dest)
            failures.append(f'{repo}/{name}: digest mismatch')
            continue
        print(f'   ✅ {name}')
    return failures


def _download_with_gh(repo, env, tag=None):
    detail = ''
    command = ['gh', 'release', 'download']
    if tag:
        command.append(tag)
    command += ['-R', repo, '-p', '*.deb', '-D', TMP_DIR]
    for attempt in range(1, DOWNLOAD_RETRIES + 1):
        try:
            ret = subprocess.run(
                command,
                capture_output=True, text=True, timeout=DOWNLOAD_TIMEOUT, env=env,
            )
        except subprocess.TimeoutExpired:
            detail = f'timeout after {DOWNLOAD_TIMEOUT}s'
            print(f'   ❌ 下载超时（{DOWNLOAD_TIMEOUT}s），第 {attempt} 次')
        else:
            if ret.returncode == 0:
                return []
            detail = (ret.stderr or ret.stdout).strip()
            if _is_missing(detail):
                print('   ⏭️ 无 release/deb 资产，跳过。')
                return []
            print(f'   ❌ 第 {attempt} 次下载失败: {detail[:300]}')
        if attempt < DOWNLOAD_RETRIES:
            time.sleep(3 * attempt)
    print('   ❌ 跳过该仓库')
    return [f'{repo}: download failed: {detail[:200]}']


def _release_tag(repo, env, tag=None):
    """Return the release tag that will be downloaded, or None."""
    endpoint = f'repos/{repo}/releases/tags/{tag}' if tag else f'repos/{repo}/releases/latest'
    data, error = _gh_json(['api', endpoint], env)
    if error or not data:
        return None
    return data.get('tag_name') or tag


def download_all(repos, state_path=None):
    if os.path.exists(TMP_DIR):
        shutil.rmtree(TMP_DIR)
    os.makedirs(TMP_DIR)

    # Do not inject a default localhost proxy: CI servers and the APT host may
    # have direct GitHub access. Set ROUTE_DEBS_PROXY (or HTTPS_PROXY) only when
    # an outbound proxy is actually required.
    env = dict(os.environ)
    proxy = os.environ.get('ROUTE_DEBS_PROXY')
    if proxy:
        env['HTTPS_PROXY'] = proxy
        env['https_proxy'] = proxy

    if ASSET_MIRRORS:
        print(f'ℹ️ 使用 Release 资产镜像: {", ".join(ASSET_MIRRORS)}')

    # Optional allow-list: a scheduled job can refresh a single package without
    # touching every other repo's latest release.
    only = {
        item.strip()
        for item in os.environ.get('ROUTE_DEBS_ONLY_REPOS', '').split(',')
        if item.strip()
    }
    if only:
        print(f'ℹ️ 仅同步仓库: {", ".join(sorted(only))}')

    failures = []
    state = {}
    if state_path and os.path.isfile(state_path):
        try:
            with open(state_path) as stream:
                state = json.load(stream)
        except (OSError, json.JSONDecodeError):
            state = {}
    force = os.environ.get('ROUTE_DEBS_FORCE') == '1'
    state_dirty = False

    for entry in repos:
        repo, tag = _normalize_repo(entry)
        if only and repo not in only:
            continue
        label = f'{repo}@{tag}' if tag else repo
        current = _release_tag(repo, env, tag)
        # TMP_DIR is recreated on every run and bot_inject.sh may remove
        # unreferenced packages. A release tag being unchanged does not mean
        # its assets are still present in the APT repository, so never skip a
        # release solely because it was seen in .route_state.json.
        if not force and current and state.get(repo) == current:
            print(f'♻️ {label} 已同步过（{current}），重新校验并下载资产')
        print(f'📥 拉取 {label} ...')
        before = len(failures)
        if ASSET_MIRRORS:
            failures.extend(_download_with_mirror(repo, env, tag))
        else:
            failures.extend(_download_with_gh(repo, env, tag))
        if len(failures) == before and current:
            state[repo] = current
            state_dirty = True

    if state_path and state_dirty:
        try:
            os.makedirs(os.path.dirname(state_path) or '.', exist_ok=True)
            with open(state_path, 'w') as stream:
                json.dump(state, stream, indent=2, sort_keys=True)
        except OSError as exc:
            print(f'⚠️ 无法写入同步状态 {state_path}: {exc}')
    return failures


def route_all(routing, incoming, filters=None):
    suites = list(routing.keys())
    for s in suites:
        os.makedirs(os.path.join(incoming, s), exist_ok=True)

    debs = sorted(f for f in os.listdir(TMP_DIR) if f.endswith('.deb'))
    if not debs:
        print('(无 .deb 包)')
        return []

    manifest = []

    for basename in debs:
        src = os.path.join(TMP_DIR, basename)
        reason = _filter_reason(basename, filters)
        if reason:
            print(f'   ⛔ 全局过滤（{reason}）: {basename}')
            continue
        dests = []
        matched_pattern = False

        for suite in suites:
            for entry in routing[suite]:
                p = entry['pattern']
                ver = entry.get('version', 'auto')
                if fnmatch.fnmatch(basename, p):
                    matched_pattern = True
                    if ver != 'auto' and ver not in basename:
                        continue
                    if suite not in dests:
                        dests.append(suite)
                    break

        if not dests:
            if matched_pattern:
                print(f'   ⏭️ 版本不符合 routing 规则，跳过: {basename}')
            else:
                print(f'   ⏭️ 无匹配规则，跳过: {basename}')
            continue

        for s in dests:
            print(f'   📍 {basename} -> {s}')
            shutil.copy2(src, os.path.join(incoming, s, basename))

        manifest.append({
            'deb': basename,
            'suites': dests,
            'package': _deb_field(src, 'Package'),
            'version': _deb_field(src, 'Version'),
            'architecture': _deb_field(src, 'Architecture'),
        })

    return manifest


def print_version_summary(manifest, incoming):
    """GitHub Actions log-friendly version table."""
    print()
    print('=' * 80)
    print('  阶段 3: 版本汇总')
    print('=' * 80)
    print(f'{"Package":<32} {"Version":<18} {"Arch":<8} {"Suite":<12}')
    print('-' * 80)
    for item in manifest:
        basename = item['deb']
        suite = ','.join(item['suites'])
        for s in item['suites']:
            deb_path = os.path.join(incoming, s, basename)
            if os.path.isfile(deb_path):
                pkg = _deb_field(deb_path, 'Package')
                ver = _deb_field(deb_path, 'Version')
                arch = _deb_field(deb_path, 'Architecture')
                print(f'{pkg:<32} {ver:<18} {arch:<8} {suite:<12}')
                break

    print('-' * 80)
    print(f'  共 {len(manifest)} 个 deb 包')
    print('=' * 80)


def main():
    argv = [arg for arg in sys.argv[1:] if arg != '--strict']
    strict = len(argv) != len(sys.argv) - 1

    if '--print-expected' in argv:
        idx = argv.index('--print-expected')
        if idx + 2 >= len(argv):
            print('Usage: route_debs.py --print-expected <routing.yaml> <suite>', file=sys.stderr)
            return 1
        config_path = argv[idx + 1]
        suite = argv[idx + 2]
        with open(config_path) as f:
            config = yaml.safe_load(f)
        routing = config.get('routing', {})
        if suite in routing:
            packages = set()
            for entry in routing[suite]:
                pkg = entry['pattern'].split('_*')[0]
                packages.add(pkg)
            for pkg in sorted(packages):
                print(pkg)
        return 0

    if len(argv) < 2:
        print('Usage: route_debs.py [--strict] <routing.yaml> <incoming_dir>')
        return 1

    config_path = argv[0]
    incoming = argv[1]

    with open(config_path) as f:
        config = yaml.safe_load(f)

    repos = config['repos']
    routing = config['routing']
    filters = config.get('filters') or {}

    print('=' * 50)
    print('  阶段 1: 下载所有仓库的 release .deb')
    print('=' * 50)
    if filters:
        distro = filters.get('ros_distro') or 'any'
        archs = ','.join(filters.get('architectures') or []) or 'any'
        print(f'ℹ️ 全局过滤: ros={distro} arch={archs}')
    failures = download_all(repos, os.path.join(incoming, '.route_state.json'))

    print()
    print('=' * 50)
    print('  阶段 2: 按 routing.yaml 分拣')
    print('=' * 50)
    manifest = route_all(routing, incoming, filters)

    print_version_summary(manifest, incoming)

    shutil.rmtree(TMP_DIR, ignore_errors=True)

    manifest_path = os.path.join(incoming, MANIFEST_FILE)
    with open(manifest_path, 'w') as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    print(f'\n✅ 分拣完成，共 {len(manifest)} 个包，清单: {manifest_path}')

    if failures:
        print(f'\n❌ {len(failures)} 个下载/校验失败:')
        for failure in failures:
            print(f'  - {failure}')
        if strict:
            print('❌ strict 模式：下载或校验失败，退出非零')
            return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
