#!/opt/venv/bin/python
"""Smoke test for the IDA 9.5 / idalib Docker image.

Checks the library version and the baked-in EULA acceptance.  With
``--analyze`` it also opens a real ELF, counts functions and (with
``--decompile``) decompiles one function through Hex-Rays.  That exercises
the patched license check end to end, so a successful run means the image is
actually usable rather than merely containing the right files.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

EXPECTED_VERSION = (9, 5)
EULA_KEY = "EULA 95"


def fail(message: str) -> None:
    print(f"ida-check: {message}", file=sys.stderr)
    raise SystemExit(1)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check IDA 9.5 and its idalib environment.",
    )
    parser.add_argument(
        "--analyze",
        action="store_true",
        help="open an ELF file and run auto-analysis (requires a license)",
    )
    parser.add_argument(
        "--decompile",
        action="store_true",
        help="also decompile one function with Hex-Rays (implies --analyze)",
    )
    parser.add_argument(
        "--sample",
        default="/usr/bin/true",
        help="ELF file used by --analyze (default: /usr/bin/true)",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="enable IDA console messages",
    )
    return parser.parse_args()


def analyze(sample: Path, decompile: bool) -> None:
    import ida_funcs

    if not sample.is_file():
        fail(f"sample file not found: {sample}")

    with tempfile.TemporaryDirectory(prefix="ida-check-") as directory:
        target = Path(directory) / sample.name
        shutil.copy2(sample, target)

        status = idapro.open_database(str(target), True)
        if status != 0:
            fail(f"could not open {sample} (status {status})")

        try:
            functions = ida_funcs.get_func_qty()
            if functions <= 0:
                fail("auto-analysis produced no functions")
            print(f"ida-check: analysis OK ({functions} functions in {sample})")

            if decompile:
                import ida_hexrays

                if not ida_hexrays.init_hexrays_plugin():
                    fail("Hex-Rays decompiler is not available")
                start = ida_funcs.get_func_ea_by_num(0)
                if not start:
                    fail("could not get the first function address")
                try:
                    cfunc = ida_hexrays.decompile(start)
                except Exception as exc:  # noqa: BLE001 - report the real error
                    fail(f"Hex-Rays decompilation failed: {exc}")
                if cfunc is None:
                    fail("Hex-Rays decompilation returned no output")
                print("ida-check: Hex-Rays decompiler OK")
        finally:
            idapro.close_database(False)


def main() -> None:
    args = parse_args()

    # idapro must be imported before any ida_* module: importing it loads
    # libidalib and initializes the IDA kernel.
    global idapro
    import idapro
    import ida_registry

    idapro.enable_console_messages(args.verbose)

    version = idapro.get_library_version()
    if not version or tuple(version[:2]) != EXPECTED_VERSION:
        fail(f"unexpected IDA version: {version!r}")

    if ida_registry.reg_read_int(EULA_KEY, 0) != 1:
        fail(f'IDA {EXPECTED_VERSION[0]}.{EXPECTED_VERSION[1]} EULA is not accepted for this user')

    print(
        f"ida-check: IDA {version[0]}.{version[1]}.{version[2]}, "
        "idalib initialized, EULA accepted"
    )

    if args.decompile:
        args.analyze = True

    if args.analyze:
        analyze(Path(args.sample), args.decompile)

    print("ida-check: OK")


if __name__ == "__main__":
    main()
