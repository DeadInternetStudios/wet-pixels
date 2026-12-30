#!/usr/bin/env python3
"""Verify that Codex discovers the project-local Wet Pixels skill ($pixel)."""

import argparse
import asyncio
import json
import os
import stat
import subprocess
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


SKILL_DIRECTORY = Path(".agents/skills/pixel")
REPLY_TIMEOUT = 15
SHUTDOWN_TIMEOUT = 2


def unpack_skill(archive_path: Path, destination: Path) -> None:
    with ZipFile(archive_path) as archive:
        names = set()
        for member in archive.infolist():
            name = member.orig_filename
            parts = name.removesuffix("/").split("/")
            if (
                parts[0] != "pixel"
                or any(part in {"", ".", ".."} for part in parts)
                or any(character in name for character in "\\:\0")
                or (len(parts) == 1 and not member.is_dir())
            ):
                raise ValueError(f"Invalid ZIP member path {name!r}. Expected a path under pixel/.")

            file_type = stat.S_IFMT(member.external_attr >> 16)
            expected_type = stat.S_IFDIR if member.is_dir() else stat.S_IFREG
            if file_type not in {0, expected_type}:
                raise ValueError(f"Invalid ZIP member type for {name!r}.")

            key = name.removesuffix("/")
            if key in names:
                raise ValueError(f"Duplicate ZIP member path {name!r}.")
            names.add(key)

        if "pixel/SKILL.md" not in archive.namelist():
            raise ValueError("The ZIP is missing pixel/SKILL.md.")
        archive.extractall(destination)


async def query_skills(server: asyncio.subprocess.Process, project: Path) -> dict:
    def send(method: str, request_id: int | None = None, **params) -> None:
        message = {"method": method, "params": params}
        if request_id is not None:
            message["id"] = request_id
        server.stdin.write((json.dumps(message) + "\n").encode("utf-8"))

    async def request(method: str, request_id: int, **params) -> dict:
        send(method, request_id, **params)
        await server.stdin.drain()
        while line := await server.stdout.readline():
            reply = json.loads(line)
            if reply.get("id") != request_id:
                continue
            if "error" in reply:
                raise RuntimeError(f"Codex {method} failed ({reply['error']}).")
            result = reply.get("result")
            if not isinstance(result, dict):
                raise RuntimeError(f"Codex {method} returned an invalid result.")
            return result
        raise RuntimeError(f"Codex closed its output before responding to {method}.")

    await request("initialize", 0, clientInfo={"name": "pixel_install_check", "version": "1.0"})
    send("initialized")
    return await request("skills/list", 1, cwds=[str(project)], forceReload=True)


async def list_skills(project: Path, codex_home: Path) -> dict:
    try:
        server = await asyncio.create_subprocess_exec(
            "codex",
            "app-server",
            "--stdio",
            cwd=project,
            env=dict(os.environ, CODEX_HOME=str(codex_home), CODEX_SQLITE_HOME=str(codex_home)),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=16 * 1024 * 1024,
        )
    except FileNotFoundError as error:
        raise RuntimeError("The codex CLI is required on PATH.") from error

    try:
        return await asyncio.wait_for(query_skills(server, project), REPLY_TIMEOUT)
    except asyncio.TimeoutError as error:
        raise RuntimeError(f"Codex did not list skills within {REPLY_TIMEOUT} seconds.") from error
    finally:
        server.stdin.close()
        try:
            await asyncio.wait_for(server.communicate(), SHUTDOWN_TIMEOUT)
        except asyncio.TimeoutError:
            with suppress(ProcessLookupError):
                server.kill()
            await asyncio.wait_for(server.communicate(), SHUTDOWN_TIMEOUT)


def verify_install(project: Path, codex_home: Path) -> Path:
    if not project.is_dir():
        raise ValueError(f"Project directory does not exist ({project}).")
    installed = project / SKILL_DIRECTORY / "SKILL.md"
    if not installed.is_file():
        raise ValueError(f"Expected a project-local skill at {installed}.")

    expected = installed.resolve()
    response = asyncio.run(list_skills(project, codex_home))
    details = []
    for entry in response["data"]:
        for skill in entry["skills"]:
            if skill["name"] != "pixel":
                continue
            path = Path(skill["path"])
            if skill["enabled"] is True and path.resolve() == expected:
                return expected
            details.append(f"found {path} (enabled={skill['enabled']})")
        for error in entry.get("errors", []):
            if Path(error["path"]).resolve() == expected:
                details.append(error["message"])

    reason = f" ({', '.join(details)})" if details else ""
    raise RuntimeError(f"Codex did not list an enabled $pixel skill at {installed}{reason}.")


def prepare_zip_project(archive_path: Path, project: Path) -> None:
    project.mkdir()
    unpack_skill(archive_path, project / SKILL_DIRECTORY.parent)
    # Repository-specific Git overrides can redirect initialization.
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    try:
        subprocess.run(
            ["git", "init", "--quiet", "--template="],
            cwd=project,
            env=environment,
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
    except FileNotFoundError as error:
        raise RuntimeError("The git CLI is required on PATH for --zip.") from error
    except subprocess.CalledProcessError as error:
        message = f"Could not initialize the temporary project ({error.stderr.strip()})."
        raise RuntimeError(message) from error


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "project",
        nargs="?",
        type=Path,
        help="project containing .agents/skills/pixel/SKILL.md (default: current directory)",
    )
    source.add_argument(
        "--zip",
        type=Path,
        metavar="PIXEL.ZIP",
        help="verify a trusted skill ZIP from tools/package_core.py in a temporary Git project",
    )
    options = parser.parse_args()

    try:
        with TemporaryDirectory(prefix="pixel-install-") as temporary:
            root = Path(temporary).resolve()
            codex_home = root / "codex-home"
            codex_home.mkdir()
            if options.zip is None:
                project = (options.project or Path.cwd()).expanduser().resolve()
            else:
                project = root / "project with spaces"
                prepare_zip_project(options.zip.expanduser(), project)
            expected = verify_install(project, codex_home)
    except (OSError, ValueError, RuntimeError, BadZipFile, subprocess.TimeoutExpired) as error:
        parser.error(str(error))
    print(f"Codex found enabled $pixel at {expected}")


if __name__ == "__main__":
    main()
