#!/usr/bin/env python3
"""Apply the IDA 9.5 license-check patch to an installed IDA tree.

The patch is the same 128-byte search/replace pair used by
``ida95/kg_patch/keygen.js``.  We apply it to the *stock* libraries that the
official installer produced instead of copying the pre-patched binaries from
``kg_patch/x64linux``.  That keeps the build auditable and, more importantly,
makes the build fail loudly if the installer revision changes.

Supported IDA 9.5 build 261026 Linux installers:

* x64 Linux  (``ida-pro_95_x64linux.run``)
* ARM64 Linux (``ida-pro_95_armlinux.run``)

The expected SHA-256 values below prove that applying the patch produces
exactly the binaries derived from the official installers; for x64 they match
``ida95/kg_patch/x64linux`` as well.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import stat
import tempfile
from pathlib import Path

# 128-byte sequences from keygen.js.
SEARCH = bytes.fromhex(
    "29f4481f796f9f66f2ff13cc4ab5b54f60845db603ba2c0bac8a9bc4b6cbdefc"
    "5c62bfc2f5ee850ac45ea97ad347e8b56dba5085af8c8aad9cc2ec626ca78a06"
    "8006d658f68651da31a0a77c65a70ed73a40d53b08edd403c095aa0bcffa52f3"
    "13ebcacaaa2ce5024a4e2b9aa70fc6092f38ae094d71e43f7690b5ddd3e9e4f7"
)
REPLACE = bytes.fromhex(
    "a107b71c8a08ba5350934f7cf6e81be3a24dc2e35f7200d80cbd70b37ed6811d"
    "d2146d3cb7e20ad19b2544c0ef14c5c66ffbbdf226ec3f3d544c04385303ca4a"
    "7179299340022f5d50948bcf8a60307e2c196329e51a5296dc419e40fef3ef7c"
    "6f015a09ebd979e79615338985643e666c14897f9f597e11f44341f496d56861"
)

# arch -> filename -> (stock sha256, patched sha256, number of patch sites)
TARGETS = {
    "amd64": {
        "libida.so": (
            "9e191e725442e5647151cc4e6847b0e944c5e6a1d713ebc1d206256ef0d3b4ba",
            "e3b5d00fcf1bb97c5289749c77150b41a6a91f9f7017aff9dcee84352bf37994",
            2,
        ),
        "libida32.so": (
            "913cc64fbd4e38587fce2ae0c6c2c9c6ab453fd29faa8bb73bded8f6419a031d",
            "2ac2e659e018f5146f6d9844d4ea4c57b3c5a5f0cc43f4fda60d320128ed1222",
            2,
        ),
    },
    "arm64": {
        "libida.so": (
            "91cfaf89e11db52d90b2340dd3d456f8684a63696df0170fdd2305128f2cd9a9",
            "0d0bb69e624f16df1082a2accbef97fd17a70ed953f52690a4587d89c77f247e",
            2,
        ),
        "libida32.so": (
            "ff2c32410d01150cc878a5842b68fc40b6f62a7d97b9f44bcf77c222a2d41475",
            "e31748e63ed469ba55b9a4affadb2827a0e5b26f889da11e13bfa07d1eb206cf",
            2,
        ),
    },
}

ELF_MACHINES = {0x3E: "amd64", 0xB7: "arm64"}
ARCH_ALIASES = {
    "amd64": "amd64",
    "x86_64": "amd64",
    "arm64": "arm64",
    "aarch64": "arm64",
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def detect_arch(install_dir: Path) -> str:
    """Detect the architecture from the ELF header of libida.so."""
    path = install_dir / "libida.so"
    if not path.is_file():
        raise SystemExit(f"missing library: {path}")

    header = path.read_bytes()[:20]
    if len(header) < 20 or header[:4] != b"\x7fELF":
        raise SystemExit(f"{path}: not an ELF file")
    if header[4] != 2 or header[5] != 1:
        raise SystemExit(f"{path}: expected a little-endian ELF64 file")

    machine = int.from_bytes(header[18:20], "little")
    arch = ELF_MACHINES.get(machine)
    if arch is None:
        raise SystemExit(
            f"{path}: unsupported ELF machine 0x{machine:02x} "
            f"(supported: amd64, arm64)"
        )
    return arch


def patch_file(
    path: Path,
    arch: str,
    stock_sha: str,
    patched_sha: str,
    sites: int,
) -> None:
    data = path.read_bytes()
    digest = sha256(data)

    if digest == patched_sha:
        print(f"{path.name}: already patched")
        return

    if digest != stock_sha:
        raise SystemExit(
            f"{path.name}: unexpected SHA-256\n"
            f"  got      {digest}\n"
            f"  expected {stock_sha} (stock IDA 9.5 build 261026, {arch})\n"
            f"  or       {patched_sha} (already patched)\n"
            "The installer is not the revision this image was pinned to. "
            "Update TARGETS in patch_ida.py before building."
        )

    found = data.count(SEARCH)
    if found != sites:
        raise SystemExit(
            f"{path.name}: found {found} patch sites, expected {sites}"
        )

    patched = data.replace(SEARCH, REPLACE)
    if patched.count(SEARCH) != 0:
        raise SystemExit(f"{path.name}: patch did not remove every site")
    if len(patched) != len(data):
        raise SystemExit(f"{path.name}: patch changed the file size")
    if sha256(patched) != patched_sha:
        raise SystemExit(
            f"{path.name}: patched result hashing mismatch\n"
            f"  got      {sha256(patched)}\n"
            f"  expected {patched_sha}"
        )

    mode = stat.S_IMODE(path.stat().st_mode)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(patched)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass
        raise

    print(f"{path.name}: patched ({found} sites, {arch}), sha256 {patched_sha}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "install_dir",
        nargs="?",
        default="/opt/ida",
        type=Path,
        help="IDA installation directory (default: /opt/ida)",
    )
    parser.add_argument(
        "--arch",
        default="auto",
        choices=["auto", *ARCH_ALIASES],
        help="target architecture, or auto-detect from libida.so (default: auto)",
    )
    args = parser.parse_args()

    if not args.install_dir.is_dir():
        raise SystemExit(f"not an IDA installation directory: {args.install_dir}")

    if args.arch == "auto":
        arch = detect_arch(args.install_dir)
    else:
        arch = ARCH_ALIASES[args.arch]

    targets = TARGETS[arch]
    for name, (stock_sha, patched_sha, sites) in targets.items():
        path = args.install_dir / name
        if not path.is_file():
            raise SystemExit(f"missing library: {path}")
        patch_file(path, arch, stock_sha, patched_sha, sites)

    print(f"patch_ida: {arch}: all libraries patched and verified")


if __name__ == "__main__":
    main()
