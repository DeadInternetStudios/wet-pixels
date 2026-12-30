#!/usr/bin/env python3
"""Install the Wet Pixels skill into an existing local project."""

import argparse
import shutil
import stat
import sys
from contextlib import suppress
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL_DIRECTORY = Path(".agents/skills/pixel")
_SKILL_DIRECTORIES = {"codex": SKILL_DIRECTORY, "claude": Path(".claude/skills/pixel")}


def _require_local_directory(path: Path) -> None:
    info = path.lstat()
    reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    if not stat.S_ISDIR(info.st_mode) or reparse:
        raise ValueError(f"Expected a local directory without symbolic links: {path}")


def _copy_skill(files: dict[Path, Path], destination: Path) -> None:
    subdirectories = sorted({parent for relative in files for parent in relative.parents[:-1]})
    created_directories = []
    created_files = []
    try:
        for parent in (destination.parent.parent, destination.parent):
            try:
                parent.mkdir()
            except FileExistsError:
                _require_local_directory(parent)
            else:
                created_directories.append(parent)

        for directory in (destination, *(destination / path for path in subdirectories)):
            directory.mkdir()
            created_directories.append(directory)

        # Publish SKILL.md once its supporting files are in place.
        manifest = Path("SKILL.md")
        for relative in sorted(files, key=lambda path: path == manifest):
            target = destination / relative
            with files[relative].open("rb") as source, target.open("xb") as output:
                created_files.append(target)
                shutil.copyfileobj(source, output)
    except BaseException:
        for path in reversed(created_files):
            with suppress(OSError):
                path.unlink()
        for path in reversed(created_directories):
            with suppress(OSError):
                path.rmdir()
        raise


def install_skill(project: Path, *, agent: str = "codex", dry_run: bool = False) -> tuple[Path, int]:
    from tools.package_core import skill_files

    skill_directory = _SKILL_DIRECTORIES.get(agent)
    if skill_directory is None:
        raise ValueError(f"Unknown agent: {agent!r}")
    project = project.expanduser()
    if not project.is_dir():
        raise ValueError(f"Project directory does not exist: {project.absolute()}")
    destination = project.resolve() / skill_directory
    for parent in (destination.parent.parent, destination.parent):
        with suppress(FileNotFoundError):
            _require_local_directory(parent)
    with suppress(FileNotFoundError):
        destination.lstat()
        raise FileExistsError(f"Skill destination already exists: {destination}")

    skill = ROOT / "skills" / "pixel"
    files = {path.relative_to(skill): path for path in skill_files(ROOT)}
    if not dry_run:
        _copy_skill(files, destination)
    return destination, len(files)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path, help="Existing local project directory")
    parser.add_argument(
        "--agent",
        choices=tuple(_SKILL_DIRECTORIES),
        default="codex",
        help="Project agent (default: %(default)s)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Show the destination without writing files")
    options = parser.parse_args()
    try:
        destination, count = install_skill(options.project, agent=options.agent, dry_run=options.dry_run)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    action = "Would install" if options.dry_run else "Installed"
    print(f"{action} {count} Wet Pixels skill files into {destination}")


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    main()
