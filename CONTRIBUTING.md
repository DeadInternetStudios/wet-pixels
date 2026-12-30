# Contributing to Wet Pixels

Start with the smallest reproducible input. For registration bugs a tiny opaque mark and a few transparent cells often explain more than an entire character. For lighting bugs include the plan, native size, Godot version, renderer, GPU, and the precise time in milliseconds. Use a substitute when the real art is private.

## Run a change

1. Set up Python and Pillow using [Install](docs/install.md). Use `python pixel.py` to run the checkout directly.
2. Add a regression test for the observable behavior. Keep the fixture local to the test. Avoid depending on the artist's files, a particular desktop path or an online service.
3. For renderer changes inspect the [graphics check](VERIFY.md#graphics-check) at native size. Check the lit and unlit states, the transition itself and the frame just before it.
4. If you add a program file, test or document, include its path in [tools/core-files.txt](tools/core-files.txt). The public source, standalone program and installed skill must work away from the development checkout.
5. Follow [verification](VERIFY.md) from a fresh release folder. State which operating systems, Godot versions and export paths you actually tested.

Keep source artwork and game logic independent. A change to the stage must preserve native pixel pitch, alpha holes, animation holds and existing registration unless the author explicitly changes them. Never include third-party packs, payment records, local paths or private project archives in a bug report or contribution.

The core is in `skills/pixel/scripts/wet_pixels`. `cli.py` defines the commands. `stage_plan.py` writes the editable input. `stage.py` compiles it, `stage_paint.py` packs registered maps, and `stage_transfer.py` samples surfaces for indirect lighting. `addons/wet_pixels` contains the Godot runtime. The optional [skill](skills/pixel/SKILL.md) calls the same program.

## Update the README

The [page specification](readme.spec.json) sets the order, cover and cards. Edit the prose and media links in [readme](readme/). The [claims file](readme/claims.json) points to the documentation and tests used to check the copy.

To rebuild, use Node with the studio’s `github-readmes-system` checkout beside this repository, or set `GITHUB_READMES` to its path. Run `node tools/readme.mjs` and then `node tools/readme.mjs --check`. This authoring tool is optional. Reading the checked-in page and using Wet Pixels need neither Node nor the design system.

The top card fills the README column. Its two SVG sizes and motion settings share the same headline as the [GitHub social preview](docs/img/brand/social-preview.png). After changing the headline or mark, run `node tools/readme.mjs --social` and `node tools/readme.mjs --check --social` with Playwright Chromium installed in the design system. The PNG is a separate 1280 × 640 upload for the repository’s **Settings → Social preview**.

Keep each silent looping WebP with its matching still for reduced motion and a link to the full MP4. The three gallery pictures are independent of those two posters. The build reports the size of the page and cards separately from the media. Check the layout on narrow screens and open both video links before release.
