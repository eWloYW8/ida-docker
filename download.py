#!/usr/bin/env python3
"""Download the IDA 9.5 build media selected from ``ida95.torrent``.

The torrent is part of this repository.  Only the files needed by the image
build are downloaded (the selected installer(s) and the generated license),
using the requested ``aria2c -x 16 -s 16 -k 1M`` invocation.

By default the torrent's top-level directory is created inside the repository,
i.e. ``ida-docker/ida95/``, which is also the default media directory used by
``build.sh``.  Every downloaded file is verified against the SHA-256 pinned in
the Dockerfile / patch script; a mismatch is a hard error.
"""

from __future__ import annotations

import argparse
import hashlib
import platform
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_TORRENT = PROJECT_DIR / "ida95.torrent"
DEFAULT_DEST = PROJECT_DIR

# relative path inside the torrent's top-level directory -> SHA-256
# Keep these in sync with build.sh and Dockerfile.
EXPECTED = {
    "ida-pro_95_x64linux.run": (
        "f8bbc7904ab7ab1b864bbaa698374396d52afacd3c39403db6dff2d0cf355075"
    ),
    "ida-pro_95_armlinux.run": (
        "50d73d89faf0509313e823c9385ba8ded5639b8dcc8e2071357ce873e6000709"
    ),
    "kg_patch/idapro.hexlic": (
        "aec1cdf51d9aed668517760c8f2bf01bfb5582baec198a43dd56c500026ef9dd"
    ),
}

ARCH_FILES = {
    "amd64": ["ida-pro_95_x64linux.run", "kg_patch/idapro.hexlic"],
    "arm64": ["ida-pro_95_armlinux.run", "kg_patch/idapro.hexlic"],
    "all": [
        "ida-pro_95_x64linux.run",
        "ida-pro_95_armlinux.run",
        "kg_patch/idapro.hexlic",
    ],
}

ARCH_ALIASES = {
    "amd64": "amd64",
    "x86_64": "amd64",
    "arm64": "arm64",
    "aarch64": "arm64",
}


def bdecode(data: bytes, offset: int = 0):
    """Minimal bencode decoder (enough for a .torrent file)."""
    char = data[offset : offset + 1]

    if char == b"i":
        end = data.index(b"e", offset + 1)
        return int(data[offset + 1 : end]), end + 1

    if char == b"l":
        offset += 1
        result = []
        while data[offset : offset + 1] != b"e":
            value, offset = bdecode(data, offset)
            result.append(value)
        return result, offset + 1

    if char == b"d":
        offset += 1
        result = {}
        while data[offset : offset + 1] != b"e":
            key, offset = bdecode(data, offset)
            value, offset = bdecode(data, offset)
            result[key] = value
        return result, offset + 1

    if char.isdigit():
        colon = data.index(b":", offset)
        length = int(data[offset:colon])
        start = colon + 1
        return data[start : start + length], start + length

    raise ValueError(f"invalid bencode at offset {offset}")


def load_torrent(path: Path):
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise SystemExit(f"cannot read torrent {path}: {exc}") from exc

    try:
        torrent, _ = bdecode(data)
    except (ValueError, IndexError) as exc:
        raise SystemExit(f"cannot parse torrent {path}: {exc}") from exc

    info = torrent.get(b"info")
    if not isinstance(info, dict):
        raise SystemExit(f"{path}: missing info dictionary")

    name = info.get(b"name")
    files = info.get(b"files")
    if not isinstance(name, bytes) or not isinstance(files, list):
        raise SystemExit(f"{path}: expected a multi-file torrent with info.name")

    top = name.decode("utf-8")
    if top in ("", ".", "..") or "/" in top or "\\" in top:
        raise SystemExit(f"{path}: unsafe torrent top-level name: {top!r}")

    entries = {}
    for index, entry in enumerate(files, 1):
        if not isinstance(entry, dict):
            raise SystemExit(f"{path}: malformed file entry {index}")
        raw_parts = entry.get(b"path")
        length = entry.get(b"length")
        if not isinstance(raw_parts, list) or not isinstance(length, int):
            raise SystemExit(f"{path}: malformed file entry {index}")
        parts = [part.decode("utf-8") for part in raw_parts]
        if not parts or any(part in ("", ".", "..") for part in parts):
            raise SystemExit(f"{path}: unsafe path in file entry {index}")
        rel = "/".join(parts)
        if rel in entries:
            raise SystemExit(f"{path}: duplicate path {rel}")
        entries[rel] = {"index": index, "length": length}

    return top, entries


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_ok(path: Path, length: int, expected: str) -> bool:
    return path.is_file() and path.stat().st_size == length and sha256_file(path) == expected


def resolve_arch(arch: str) -> str:
    if arch != "auto":
        return ARCH_ALIASES.get(arch, arch)
    machine = platform.machine().lower()
    return ARCH_ALIASES.get(machine, machine)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Download the IDA 9.5 build media from ida95.torrent with aria2c.",
    )
    parser.add_argument(
        "--arch",
        default="auto",
        choices=["auto", *ARCH_ALIASES, "all"],
        help="files to download: auto (host), amd64, arm64 or all (default: auto)",
    )
    parser.add_argument(
        "--torrent",
        default=str(DEFAULT_TORRENT),
        type=Path,
        help=f"torrent file (default: {DEFAULT_TORRENT})",
    )
    parser.add_argument(
        "--dest",
        default=str(DEFAULT_DEST),
        type=Path,
        help="parent directory for the torrent's top-level 'ida95' directory "
        f"(default: {DEFAULT_DEST})",
    )
    parser.add_argument("--aria2c", default="aria2c", help="aria2c executable")
    parser.add_argument("--dry-run", action="store_true", help="print the aria2c command and exit")
    parser.add_argument("--verify-only", action="store_true", help="only verify existing files")
    parser.add_argument("--force", action="store_true", help="re-download selected files")
    args = parser.parse_args()

    arch = resolve_arch(args.arch)
    if arch not in ARCH_FILES:
        raise SystemExit(
            f"cannot determine architecture {arch!r}; use --arch amd64, arm64 or all"
        )

    top, entries = load_torrent(args.torrent)
    media_dir = args.dest.resolve() / top

    selected = []
    for rel in ARCH_FILES[arch]:
        if rel not in entries:
            raise SystemExit(f"torrent does not contain {rel!r}")
        entry = entries[rel]
        selected.append(
            {
                "rel": rel,
                "index": entry["index"],
                "length": entry["length"],
                "sha256": EXPECTED[rel],
                "path": media_dir / rel,
            }
        )

    print(f"torrent:   {args.torrent}")
    print(f"media dir: {media_dir}")
    for item in selected:
        print(f"  idx {item['index']:>2}  {item['rel']}")

    if args.verify_only:
        failed = False
        for item in selected:
            if file_ok(item["path"], item["length"], item["sha256"]):
                print(f"OK       {item['path']}")
            else:
                failed = True
                if not item["path"].exists():
                    print(f"MISSING  {item['path']}", file=sys.stderr)
                else:
                    print(f"BAD      {item['path']}", file=sys.stderr)
        raise SystemExit(1 if failed else 0)

    todo = selected
    if not args.force:
        todo = []
        for item in selected:
            if file_ok(item["path"], item["length"], item["sha256"]):
                print(f"already  {item['path']}")
            else:
                todo.append(item)

    if not todo:
        print("all requested files are present and verified")
        return

    indices = ",".join(str(item["index"]) for item in todo)
    command = [
        args.aria2c,
        "-x", "16",
        "-s", "16",
        "-k", "1M",
        "--dir", str(args.dest.resolve()),
        "--select-file", indices,
        "--seed-time=0",
        "--continue=true",
        "--file-allocation=none",
        str(args.torrent.resolve()),
    ]

    if args.dry_run:
        print("+ " + " ".join(command))
        return

    if shutil.which(args.aria2c) is None:
        raise SystemExit(
            f"aria2c not found ({args.aria2c}); install it with 'apt-get install aria2'"
        )

    args.dest.mkdir(parents=True, exist_ok=True)

    if args.force:
        for item in todo:
            if item["path"].exists():
                item["path"].unlink()
    else:
        # A corrupt partial file must not be resumed.
        for item in todo:
            if item["path"].exists():
                print(f"removing invalid file: {item['path']}")
                item["path"].unlink()

    print("+ " + " ".join(command))
    result = subprocess.run(command, check=False)
    if result.returncode != 0:
        print(f"aria2c exited with {result.returncode}; verifying files anyway", file=sys.stderr)

    failed = False
    for item in selected:
        if file_ok(item["path"], item["length"], item["sha256"]):
            print(f"OK       {item['path']}")
        else:
            failed = True
            print(f"BAD      {item['path']}", file=sys.stderr)

    if failed:
        raise SystemExit("one or more downloaded files failed verification")

    print(f"media ready in {media_dir}")


if __name__ == "__main__":
    main()
