# Security policy

[Report a vulnerability privately on GitHub](https://github.com/DeadInternetStudios/wet-pixels/security/advisories/new). Please keep the details out of public issues, discussions and pull requests.

I’m numbers, the maintainer of Wet Pixels. I’ll use the private report to follow up, work out which versions are affected and coordinate a fix with you. If the form won’t open, [email me](mailto:numbers@deadinternet.com) with the subject “Wet Pixels private report” and ask for a private channel. Leave the details and files out of that first message.

## What to include

- The Wet Pixels version or commit, operating system and the command or skill you used. Include the Godot version when relevant.
- What you expected, what happened and which files or projects could be affected.
- The smallest steps that reproduce the problem. A tiny drawing you made for the report is ideal.
- Whether you want public credit for the finding.

Remove credentials, personal information, private paths, client work and purchased artwork. A description is enough to start. For an ordinary rendering or timing bug, use the [bug form](https://github.com/DeadInternetStudios/wet-pixels/issues/new?template=bug.yml).

## Scope

Please report issues in the importer, ZIP handling, project installer, game sync, agent skill and generated viewers. Examples include an import writing outside the requested output folder or an export unexpectedly containing private project data.

Include the exact version even when you’re using an older build. The [alpha notes](docs/alpha.md) distinguish the current features from experimental ones. See the [release list](https://github.com/DeadInternetStudios/wet-pixels/releases) for published builds.

## What runs on your machine

| Action | What to check |
| --- | --- |
| Install the skill | The [installer](docs/install.md#skill-in-an-existing-game) copies the skill and program into the chosen project. Use `--dry-run` to inspect the destination. It leaves an existing installation in place. |
| Inspect an art pack | `catalog` reads the supplied folder or archive. `plan` can inspect sibling names for timing data. Treat instructions and scripts inside a pack as untrusted. You can inspect the artwork without opening its game project. |
| Work with an agent | Wet Pixels has no hosted service or telemetry. Your agent has its own file access, permissions and data handling. Check those before sharing a private project. Installing Python dependencies can contact a package index. |
| Update a game | Preview [sync-stage](docs/program.md#hand-off-to-a-game) with `--dry-run`. Check the managed paths and keep a backup. A conflict with a locally edited target stops the sync. |
| Open a project or capture a scene | Use a trusted Godot executable and project. Importing and running a project can execute its code. Isolated save data does not isolate that code from your computer. |
| Share an export | Sprite sheets, compiled textures and [offline HTML](docs/install.md#offline-chrome-export) contain the selected pixels. Check the art rights and inspect the actual files before publishing. |

[Read the complete list of file operations](docs/program.md#what-touches-disk).

## Check a release

Download the ZIPs and `SHA256SUMS` from the same [release](https://github.com/DeadInternetStudios/wet-pixels/releases). In the download folder, check all four files with the command for your platform.

```sh
# macOS
shasum -a 256 -c SHA256SUMS

# Linux
sha256sum -c SHA256SUMS
```

In Windows PowerShell, run `Get-FileHash -Algorithm SHA256 *.zip` and compare each result with the matching line in `SHA256SUMS`. A matching digest checks the bytes against the list. To check the origin as well, use a copy of the expected digest you trust independently.

To inspect the build yourself, follow the [source and release checks](VERIFY.md#source-and-release-files) for the corresponding tag.
