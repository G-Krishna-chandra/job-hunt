#!/usr/bin/env python3
"""
Compile a tailored resume data file into a PDF.

Usage:
    python scripts/build_resume.py --data resumes/Stripe_SWE.yaml --out resumes/Stripe_SWE.pdf

The data file is the SELECTED subset produced per job (see content/portfolio.yaml
for the master library and resumes/EXAMPLE.yaml for the schema). Works with either
the `typst` CLI binary or the `typst` pip package, whichever is installed.
"""
import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = os.path.join(ROOT, "templates", "resume.typ")


def rel_to_root(path: str) -> str:
    """Return a root-relative Typst path (leading slash) for --input data=..."""
    abspath = os.path.abspath(path)
    return "/" + os.path.relpath(abspath, ROOT).replace(os.sep, "/")


def compile_with_cli(data_path: str, out_path: str) -> bool:
    if shutil.which("typst") is None:
        return False
    cmd = [
        "typst", "compile", TEMPLATE, out_path,
        "--root", ROOT,
        "--input", f"data={rel_to_root(data_path)}",
    ]
    subprocess.run(cmd, check=True)
    return True


def compile_with_pkg(data_path: str, out_path: str) -> bool:
    try:
        import typst  # type: ignore
    except ImportError:
        return False
    typst.compile(
        TEMPLATE, output=out_path, root=ROOT,
        sys_inputs={"data": rel_to_root(data_path)},
    )
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="tailored resume data (.yaml)")
    ap.add_argument("--out", required=True, help="output .pdf path")
    args = ap.parse_args()

    if not os.path.exists(args.data):
        print(f"data file not found: {args.data}", file=sys.stderr)
        return 1
    if rel_to_root(args.data).startswith("/.."):
        print(
            f"data file must live inside the repo (Typst root is {ROOT}).\n"
            f"Move it under resumes/ and retry.",
            file=sys.stderr,
        )
        return 1
    os.makedirs(os.path.dirname(os.path.abspath(args.out)) or ".", exist_ok=True)

    if compile_with_cli(args.data, args.out) or compile_with_pkg(args.data, args.out):
        print(f"wrote {args.out}")
        return 0

    print(
        "No Typst found. Install one of:\n"
        "  - CLI:  brew install typst   (or: cargo install typst-cli)\n"
        "  - pip:  pip install typst",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
