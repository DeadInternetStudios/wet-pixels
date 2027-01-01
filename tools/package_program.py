#!/usr/bin/env python3
"""Build reproducible standalone Wet Pixels and Godot add-on archives."""

import argparse
import json
import stat
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
IGNORED_DIRECTORIES = {"__pycache__", "cache", "caches", ".godot"}
IGNORED_SUFFIXES = (".uid", ".import", ".pyc", ".pyo", ".tmp", ".temp", "~")
SCREEN_ASSETS = {
    "screen/reel.html",
    "screen/reel.css",
    "screen/reel.js",
    "screen/ghost.png",
    "screen/ballot.html",
    "screen/ballot.css",
    "screen/ballot.js",
    "screen/web.html",
    "screen/web_boot.js",
    "screen/web_notices.gd",
}
REQUIRED = {
    "wet_pixels/__init__.py",
    "wet_pixels/cli.py",
    "wet_pixels/addons/wet_pixels/plugin.cfg",
    "wet_pixels/addons/wet_pixels/plugin.gd",
    "pixel.py",
}


def files_in(directory: Path) -> Iterator[Path]:
    """Walk regular files without following or silently accepting symbolic links."""
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f"Expected a local directory ({directory}).")
    for path in directory.iterdir():
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode):
            raise ValueError(f"Symbolic links are forbidden ({path}).")
        name = path.name.casefold()
        if name.startswith(".") or name.endswith(IGNORED_SUFFIXES):
            continue
        if stat.S_ISDIR(mode):
            if name not in IGNORED_DIRECTORIES:
                yield from files_in(path)
        elif stat.S_ISREG(mode):
            yield path
        else:
            raise ValueError(f"Expected a regular file or directory ({path}).")


def program_files(package: Path) -> Iterator[Path]:
    addon = package / "addons" / "wet_pixels"
    compat = package / "compat_020"
    flume_source = package / "flume.cpp"
    manifest = compat / "manifest.json"
    paths = list(files_in(package))
    frozen = set()
    if manifest in paths:
        release = json.loads(manifest.read_bytes())
        if not isinstance(release, dict) or not isinstance(files := release.get("files"), dict):
            raise ValueError(f"Invalid legacy add-on manifest ({manifest}).")
        frozen = {manifest, *(compat / name for name in files)}
    for path in paths:
        relative = path.relative_to(package)
        if relative.parts[0] == "screen":
            if relative.as_posix() in SCREEN_ASSETS:
                yield path
        elif relative.parts[0] == compat.name:
            if path in frozen:
                yield path
        elif path.suffix == ".py" or path == flume_source or addon in path.parents:
            yield path


def zip_entry(name: str, mode: int) -> ZipInfo:
    entry = ZipInfo(name, ZIP_TIMESTAMP)
    entry.create_system = 3
    entry.external_attr = mode << 16
    if stat.S_ISDIR(mode):
        entry.external_attr |= 0x10
    return entry


def write_archive(output: Path, entries: list[tuple[str, Path]], root_directory: str) -> None:
    names = [name for name, _ in entries]
    if len(set(names)) != len(names) or any("\\" in name or ":" in name for name in names):
        raise ValueError("Invalid or duplicate archive member name.")
    with ZipFile(output, "w") as archive:
        archive.writestr(zip_entry(root_directory, stat.S_IFDIR | 0o755), b"")
        for name, path in entries:
            archive.writestr(zip_entry(name, stat.S_IFREG | 0o644), path.read_bytes())
    with ZipFile(output) as archive:
        if archive.namelist() != [root_directory, *names]:
            raise ValueError("The ZIP member list differs from the source files.")
        if corrupt := archive.testzip():
            raise ValueError(f"The ZIP failed its CRC check ({corrupt}).")


def package_program(output_dir: Path, root: Path = ROOT) -> tuple[int, int]:
    package = root / "skills" / "pixel" / "scripts" / "wet_pixels"
    addon = package / "addons" / "wet_pixels"
    launcher = root / "pixel.py"
    for path in (
        root / "skills",
        root / "skills" / "pixel",
        package.parent,
        package,
        package / "addons",
        addon,
    ):
        if path.is_symlink():
            raise ValueError(f"Symbolic links are forbidden ({path}).")
    if launcher.is_symlink() or not launcher.is_file():
        raise ValueError(f"Expected a regular launcher file ({launcher}).")
    if output_dir.is_symlink():
        raise ValueError(f"The output directory is a symbolic link ({output_dir}).")
    standalone = sorted(
        [(f"wet_pixels/{path.relative_to(package).as_posix()}", path) for path in program_files(package)]
        + [("pixel.py", launcher)]
    )
    godot = sorted(
        (f"addons/wet_pixels/{path.relative_to(addon).as_posix()}", path) for path in files_in(addon)
    )
    if missing := REQUIRED.difference(name for name, _ in standalone):
        raise ValueError(f"Missing required program files ({', '.join(sorted(missing))}).")
    output_dir.mkdir(parents=True, exist_ok=True)
    destinations = [output_dir / "wet-pixels.zip", output_dir / "wet-pixels-godot.zip"]
    if any(path.is_symlink() for path in destinations):
        raise ValueError("An output archive is a symbolic link.")
    with TemporaryDirectory(prefix=".wet-pixels-package-", dir=output_dir) as directory:
        temporary = [Path(directory) / path.name for path in destinations]
        write_archive(temporary[0], standalone, "wet_pixels/")
        write_archive(temporary[1], godot, "addons/")
        for source, destination in zip(temporary, destinations):
            source.replace(destination)
    return len(standalone), len(godot)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=ROOT / "dist", help="Output directory (default dist)"
    )
    options = parser.parse_args()
    try:
        standalone, godot = package_program(options.output_dir.expanduser().absolute())
    except (OSError, ValueError, BadZipFile) as error:
        parser.error(str(error))
    print(f"Packaged {standalone} program files and {godot} Godot files into {options.output_dir}")


if __name__ == "__main__":
    main()
