# Contributing to Wet Pixels

I’m numbers. I maintain Wet Pixels, and contributors help me build, test and review it. If a foot slides for one frame or the wrong pixels light up, showing me exactly when it happens is a useful contribution.

## Where to start

| You want to… | Start here |
| --- | --- |
| Ask how to do something | [Ask in Discussions](https://github.com/DeadInternetStudios/wet-pixels/discussions/categories/q-a) |
| Show a wrong result | [Report a bug](https://github.com/DeadInternetStudios/wet-pixels/issues/new?template=bug.yml) |
| Explain where a command or agent stopped | [Report a failed run](https://github.com/DeadInternetStudios/wet-pixels/issues/new?template=failed-run.yml) |
| Report a barrier | [Accessibility](ACCESSIBILITY.md) |
| Suggest a new tool | [Describe the problem](https://github.com/DeadInternetStudios/wet-pixels/issues/new?template=feature.yml) |
| Share a game, scene or tool | [Built with Wet Pixels](https://github.com/DeadInternetStudios/wet-pixels/issues/new?template=built-with.yml) |

If you’d like to help cover the cost of testing across hardware, you can also [sponsor Dead Internet Studios](https://github.com/sponsors/DeadInternetStudios).

Issues and discussions are public. Use the private channels in the [security policy](SECURITY.md) or [code of conduct](CODE_OF_CONDUCT.md#reporting-an-issue) for sensitive reports.

## Show the smallest scene that breaks

For a misplaced sprite, one opaque mark and a few transparent cells can explain more than a whole character. For a lighting bug, give the frame time in milliseconds, native size, renderer, GPU and Godot version. Two pictures of the same pose under different lights help isolate the change.

Replace private artwork with something you can share. Leave out purchased packs, receipts, credentials, personal paths and raw agent transcripts.

## Try a fix

A small fix can go straight to a pull request. For a larger change, open a discussion first so we can agree on the problem and a way to test it.

After [installing from source](docs/install.md#from-the-source-folder), run these commands from the repository root with the environment active.

```sh
python pixel.py doctor
python -m unittest discover -s tests -p "test_wet_pixels_stage_parts.py" -v
```

The second command checks how painted layers fit together. Pick the test file closest to your change. For a bug, reproduce the failure first and keep the fixture small enough to run without someone else’s art library.

## Open a pull request

Explain what a user saw, what changed and how you checked it. If motion changed, include a short clip or the relevant frames at native scale. Tell reviewers which platforms and export paths you actually tried.

The [contributor guide](docs/contributing.md) maps the source files to the checks. The [verification guide](VERIFY.md) covers the full release. If a check needs hardware you don’t have, say which part remains untested.

## Working together

Please follow the [Contributor Covenant](CODE_OF_CONDUCT.md). Keep feedback about the work and give the person on the other end enough detail to act on it.

Contributions to the software and documentation are under the [MIT license](LICENSE). Only submit material you have the right to share. See [credits and scope](NOTICE.md) for the separate terms that apply to other material.

## Update the README

The [page specification](readme.spec.json) sets the order, cover and cards. Edit the prose and media links in [readme](readme/). The [claims file](readme/claims.json) points to the documentation and tests used to check the copy.

To rebuild, use Node with the studio’s `github-readmes-system` checkout beside this repository, or set `GITHUB_READMES` to its path. Run `node tools/readme.mjs` and then `node tools/readme.mjs --check`. This authoring tool is optional. Reading the checked-in page and using Wet Pixels need neither Node nor the design system.

The [cover renderer](tools/readme-cover.mjs) places the [wordmark](readme/wordmark.png) and red lips over the studio skyline. The [sprite sheet](readme/mark-sheet.png) holds 15 columns and 14 rows of 96 × 96 frames. Read across each row at 30 fps for a seven-second loop. Keep the [still mark](readme/mark.png) identical to the first frame. Both README sizes use that pose for reduced motion and the [GitHub social preview](docs/img/brand/social-preview.png) uses it too.

After changing the cover, run `node tools/readme.mjs --social` and `node tools/readme.mjs --check --social` with Playwright Chromium installed in the design system. The PNG is a separate 1280 × 640 upload for the repository’s **Settings → Social preview**.

Keep each silent looping WebP with its matching still for reduced motion and a link to the full MP4. Each image in [Screenshots](README.md#screenshots) opens its full-size PNG. The build reports the size of the page and cards separately from the media. Check the layout on narrow screens and open each video link before release.
