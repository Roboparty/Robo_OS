#!/usr/bin/env python3

# SPDX-License-Identifier: GPL-3.0
# Copyright (C) 2026 RoboParty

"""Publish whole-device images from the APT host's nginx root.

The APT host already serves /srv/apt over HTTPS, so whole-device images can
share that host instead of a second object store. Layout:

    /srv/apt/images/<channel>/<version>/<file>
    /srv/apt/images/<channel>/<version>/SHA256SUMS
    /srv/apt/images/index.json

Direct URLs work because nginx root is /srv/apt:

    https://apt.roboparty.com/images/<channel>/<version>/<file>

Old versions are pruned per channel to bound disk use.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_ROOT = Path("/srv/apt/images")
DEFAULT_BASE_URL = "https://apt.roboparty.com/images"
INDEX_NAME = "index.json"
SIDECAR_SUFFIXES = (".sha256", ".sha256sum", ".asc", ".sig")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def safe_component(value: str, label: str) -> str:
    if not value or value in {".", ".."} or "/" in value or "\\" in value:
        raise SystemExit(f"invalid {label}: {value!r}")
    return value


def load_index(root: Path) -> dict:
    path = root / INDEX_NAME
    if not path.is_file():
        return {"updated": now(), "images": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise SystemExit(f"cannot read {path}: {exc}")
    data.setdefault("images", [])
    return data


def write_index(root: Path, base_url: str, index: dict) -> None:
    index["updated"] = now()
    index["base_url"] = base_url
    index["images"].sort(key=lambda item: (item["channel"], item["version"], item["file"]))
    (root / INDEX_NAME).write_text(
        json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def publish_file(source: Path, dest_dir: Path) -> Path:
    dest = dest_dir / source.name
    if source.resolve() == dest.resolve():
        return dest
    if dest.exists() and dest.stat().st_size == source.stat().st_size and sha256(dest) == sha256(source):
        return dest
    tmp = dest.with_name(dest.name + ".tmp")
    shutil.copy2(source, tmp)
    tmp.replace(dest)
    return dest


def is_artifact(name: str) -> bool:
    return not name.lower().endswith(SIDECAR_SUFFIXES)


def update_sha256sums(version_dir: Path) -> None:
    lines = []
    for item in sorted(version_dir.iterdir()):
        if not item.is_file() or not is_artifact(item.name):
            continue
        lines.append(f"{sha256(item)}  {item.name}")
    (version_dir / "SHA256SUMS").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def prune(root: Path, index: dict, keep: int) -> list[str]:
    if keep <= 0:
        return []
    by_channel: dict[str, dict[str, str]] = {}
    for item in index["images"]:
        channel, version = item["channel"], item["version"]
        stamp = item.get("published_at", "")
        by_channel.setdefault(channel, {})
        by_channel[channel][version] = max(by_channel[channel].get(version, ""), stamp)

    removed: list[str] = []
    kept_versions: set[tuple[str, str]] = set()
    for channel, versions in by_channel.items():
        ordered = sorted(versions.items(), key=lambda pair: (pair[1], pair[0]), reverse=True)
        for version, _ in ordered[:keep]:
            kept_versions.add((channel, version))
        for version, _ in ordered[keep:]:
            version_dir = root / channel / version
            if version_dir.is_dir():
                shutil.rmtree(version_dir)
            removed.append(f"{channel}/{version}")

    if removed:
        index["images"] = [
            item for item in index["images"]
            if (item["channel"], item["version"]) in kept_versions
        ]
        for channel_dir in root.iterdir():
            if channel_dir.is_dir() and not any(channel_dir.iterdir()):
                channel_dir.rmdir()
    return removed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path, help="local image files to publish")
    parser.add_argument("--version", required=True)
    parser.add_argument("--channel", default="stable")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--keep", type=int, default=3, help="versions to keep per channel (0 = keep all)")
    args = parser.parse_args()

    version = safe_component(args.version, "version")
    channel = safe_component(args.channel, "channel")

    for source in args.sources:
        if not source.is_file():
            raise SystemExit(f"source not found: {source}")

    version_dir = args.root / channel / version
    version_dir.mkdir(parents=True, exist_ok=True)

    index = load_index(args.root)
    base_url = args.base_url.rstrip("/")
    stamp = now()
    for source in args.sources:
        dest = publish_file(source, version_dir)
        if not is_artifact(dest.name):
            print(f"copied   {dest.name} (sidecar)")
            continue
        url = f"{base_url}/{channel}/{version}/{dest.name}"
        digest = sha256(dest)
        (version_dir / f"{dest.name}.sha256").write_text(f"{digest}  {dest.name}\n", encoding="utf-8")
        index["images"] = [
            item for item in index["images"]
            if not (item["channel"] == channel and item["version"] == version and item["file"] == dest.name)
        ]
        index["images"].append({
            "channel": channel,
            "version": version,
            "file": dest.name,
            "size": dest.stat().st_size,
            "sha256": digest,
            "url": url,
            "published_at": stamp,
        })
        print(f"published {url}")

    update_sha256sums(version_dir)
    removed = prune(args.root, index, args.keep)
    write_index(args.root, base_url, index)
    if removed:
        print("pruned: " + ", ".join(removed))
    print(f"index: {base_url}/{INDEX_NAME}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
