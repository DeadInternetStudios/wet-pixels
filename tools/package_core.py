#!/usr/bin/env python3
"""Build a self-contained source tree and reproducible archives from a reviewed file list."""

import argparse
import hashlib
import os
import shutil
import stat
import sys
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.package_program import package_program, write_archive

ROOT = Path(__file__).resolve().parents[1]
SKILL = Path("skills/pixel")
LIST = Path("tools/core-files.txt")


def _regular(root, path):
    current = root
    for part in path.parts:
        current /= part
        info = current.lstat()
        if (
            stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError(f"Linked release path: {current}")
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"Expected a regular release file: {current}")
    return current


def _files(root, *, skill_only=False):
    root = Path(root).absolute()
    if root.is_symlink() or not root.is_dir():
        raise ValueError(f"Choose a checkout directory: {root}")
    records = _regular(root, LIST).read_text(encoding="utf-8").splitlines()
    result = []
    seen = set()
    for line in records:
        if not line or line.startswith("#"):
            continue
        name = PurePosixPath(line)
        if (
            not name.parts
            or name.is_absolute()
            or name.as_posix() != line
            or ".." in name.parts
            or "\\" in line
            or ":" in line
            or any(part.rstrip(" .") != part for part in name.parts)
            or line.casefold() in seen
        ):
            raise ValueError(f"Invalid or duplicate release path: {line!r}")
        seen.add(line.casefold())
        if not skill_only or name.is_relative_to(SKILL.as_posix()):
            result.append(_regular(root, name))
    if not {"skills/pixel/skill.md", "skills/pixel/scripts/wet_pixels/cli.py"}.issubset(seen):
        raise ValueError("Incomplete core skill file list")
    return sorted(result, key=lambda p: p.relative_to(root).as_posix())


def skill_files(root: Path) -> list[Path]:
    """Absolute source paths below skills/pixel. Shared with the project installer."""
    return _files(root, skill_only=True)


def package(output: Path, root: Path = ROOT):
    root = Path(root).absolute()
    output = Path(output).expanduser().absolute()
    if output.exists() or output.is_symlink():
        raise ValueError(f"Choose a new release directory: {output}")
    sources = _files(root)
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(prefix=".pixel-release-", dir=output.parent) as temp:
        dest = Path(temp) / "release"
        checkout = dest / "wet-pixels"
        files = []
        for source in sources:
            relative = source.relative_to(root)
            path = checkout / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, path)
            files.append((f"wet-pixels/{relative.as_posix()}", path))
        write_archive(dest / "wet-pixels-source.zip", files, "wet-pixels/")
        package_program(dest, root=checkout)
        skill = [(f"pixel/{p.relative_to(checkout / SKILL).as_posix()}", p) for p in skill_files(checkout)]
        write_archive(dest / "pixel.zip", skill, "pixel/")
        sums = []
        for archive in sorted(dest.glob("*.zip")):
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            sums.append(f"{digest}  {archive.name}\n")
        (dest / "SHA256SUMS").write_bytes("".join(sums).encode("ascii"))
        if output.exists() or output.is_symlink():
            raise ValueError(f"Release directory already exists: {output}")
        os.rename(dest, output)
    return len(sources)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", "-o", required=True, type=Path, help="New folder for the source and ZIPs")
    args = parser.parse_args()
    try:
        count = package(args.out)
    except (OSError, ValueError, BadZipFile) as exc:
        parser.error(str(exc))
    print(f"{count} files in {args.out / 'wet-pixels'}")
    print(f"Four archives and SHA256SUMS in {args.out}")


if __name__ == "__main__":
    main()
