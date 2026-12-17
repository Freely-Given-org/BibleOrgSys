# Publishing

## PyPI

BibleOrgSys is four packages on PyPI. `bibleorgsys` can't be installed without the other three, so they must be published first.

| Package | Folder | Workflow | Started by | PyPI environment |
|---|---|---|---|---|
| `bibleorgsys-rust` | `Rust/bible_organisational_system` | `publish-rust-packages.yml` | Running it by hand | `pypi-bibleorgsys-rust` |
| `bos_books_codes_py` | `Rust/bos_books_codes_py` | `publish-rust-packages.yml` | Running it by hand | `pypi-bos_books_codes_py` |
| `usfm_markers_py` | `Rust/usfm_markers_py` | `publish-rust-packages.yml` | Running it by hand | `pypi-usfm_markers_py` |
| `bibleorgsys` | (top level) | `publish.yml` | Publishing a GitHub release | (none) |

### Setting up PyPI (once only)

The workflows use [trusted publishing](https://docs.pypi.org/trusted-publishers/), so there are no passwords or tokens to store.

1. At <https://pypi.org/manage/account/publishing/>, add a pending GitHub publisher for each of the three Rust packages: owner `Freely-Given-org`, repository `BibleOrgSys`, workflow `publish-rust-packages.yml`, and the environment from the table. The environments must be different, because PyPI doesn't allow two pending publishers with the same details. A pending publisher doesn't reserve the name.
2. At <https://pypi.org/manage/project/bibleorgsys/settings/publishing/>, check that there's a GitHub publisher with workflow `publish.yml` and no environment.

GitHub creates the environments when the workflow first publishes. To have to approve each upload, create them beforehand (Settings → Environments) and add a required reviewer.

### Making a PyPI release

PyPI versions can't be replaced once they're uploaded, so test first.

1. Increase the version in `Cargo.toml` of each Rust package that has changed (including changes to `bos-internals`, `bos_books_codes`, or `usfm_markers`, which are compiled into them). If `bibleorgsys` needs the new version, also increase the minimum version in the top-level `pyproject.toml`.
2. Merge to `main`.
3. Run **Publish Rust packages** from the Actions tab with **publish** off. This builds and tests everything, but uploads nothing.
4. Run it again from `main` with **publish** on. Versions that are already on PyPI are skipped, so **if a package changed but its version didn't, the change isn't published**.
5. Publish a GitHub release for a tag on `main`. `publish.yml` first installs the new `bibleorgsys` with its dependencies from PyPI, and stops without uploading if that fails. If PyPI just hadn't caught up with step 4 yet, re-run the failed job.

GitHub uses the workflow file from the tagged commit, so the tag must include the current `publish.yml`.

## crates.io

`bos_books_codes` and `usfm_markers` are also on [crates.io](https://crates.io/), for Rust programmers who don't use BOS. They're published by hand, and don't depend on each other.

1. Increase the version in the crate's `Cargo.toml`, and commit everything. (Before 1.0, increase the middle number if the change could break programs that use it.)
2. Test the package without uploading it. It warns that it's ignoring `build.rs`, which is correct.

        cargo publish --dry-run -p bos_books_codes

3. Run `cargo login` if you haven't before, with a token from <https://crates.io/settings/tokens>. Then publish with the same command but without `--dry-run`. Published versions can't be replaced or deleted, only yanked.
