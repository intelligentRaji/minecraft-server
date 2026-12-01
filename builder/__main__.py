"""Developer CLI entry point (`python3 -m builder <command>`)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import modpack
from .images import DEFAULT_REGISTRY, DEFAULT_TAG, IMAGE_NAMES, build_images

REPO_ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    if raw_argv[:1] == ["modpack"]:
        return modpack.main(raw_argv[1:])

    parser = argparse.ArgumentParser(prog="python3 -m builder", description="Developer tooling for minecraft-server.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_cmd = subparsers.add_parser("build", help="Build Docker images from source.")
    build_cmd.add_argument(
        "images",
        nargs="*",
        metavar="IMAGE",
        help=f"Images to build: {', '.join(IMAGE_NAMES)} (default: all).",
    )
    build_cmd.add_argument("--tag", default=DEFAULT_TAG, help=f"Image tag (default: {DEFAULT_TAG}).")
    build_cmd.add_argument(
        "--registry", default=DEFAULT_REGISTRY, help=f"Image registry prefix (default: {DEFAULT_REGISTRY})."
    )
    build_cmd.add_argument("--dry-run", action="store_true", help="Print the docker build commands without running.")

    subparsers.add_parser("modpack", help="Validate, generate, or sync modpack.lock.json.")

    args = parser.parse_args(raw_argv)

    if args.command == "build":
        try:
            return build_images(REPO_ROOT, args.images, registry=args.registry, tag=args.tag, dry_run=args.dry_run)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    return 1


if __name__ == "__main__":
    sys.exit(main())
