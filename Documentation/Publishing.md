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

PyPI versions can't be replaced once they're uploaded, so test first. The `gh` commands below can be run from anywhere if you keep the `-R` option; otherwise use the GitHub web pages that are described.

#### 1. Set the versions (on your branch)

- **Rust packages:** increase `version` in the `Cargo.toml` of each one that has changed. Count changes to `bos-internals`, `bos_books_codes`, or `usfm_markers`, which are compiled into them. A change that is only documentation doesn't need a new version.

  | Package | Version is in | Compiled in |
  |---|---|---|
  | `bibleorgsys-rust` | `Rust/bible_organisational_system/Cargo.toml` | `Rust/bos-internals` |
  | `bos_books_codes_py` | `Rust/bos_books_codes_py/Cargo.toml` | `Rust/bos_books_codes` |
  | `usfm_markers_py` | `Rust/usfm_markers_py/Cargo.toml` | `Rust/usfm_markers` |

- **`bibleorgsys`:** increase `version` in the top-level `pyproject.toml`. If it needs a new Rust package version, also increase that package's minimum version in `dependencies` there.
- Run `uv lock` so that `uv.lock` matches, and update the wheel filename in `Documentation/VersificationMappings.md`.

#### 2. Merge to `main`

Merge the pull request. The tests must have passed on it.

#### 3. See which packages need publishing

Compare the versions on `main` with those on PyPI:

    git fetch origin
    git show origin/main:pyproject.toml | grep -m1 '^version'
    git show origin/main:Rust/bible_organisational_system/Cargo.toml origin/main:Rust/bos_books_codes_py/Cargo.toml origin/main:Rust/usfm_markers_py/Cargo.toml | grep '^version'
    for n in bibleorgsys bibleorgsys-rust bos-books-codes-py usfm-markers-py; do echo "$n: $(curl -s https://pypi.org/simple/$n/ | grep -o '[0-9]*\.[0-9]*\.[0-9]*\.tar\.gz' | sort -V | tail -1)"; done

If none of the Rust packages are newer than PyPI, skip to step 6.

#### 4. Test the Rust packages

Run **Publish Rust packages** on `main` with **publish** off. This builds and tests everything, but uploads nothing.

- **Web:** Actions → **Publish Rust packages** → **Run workflow** → branch `main`, **publish** not ticked → **Run workflow**.
- **Terminal:**

      gh -R Freely-Given-org/BibleOrgSys workflow run publish-rust-packages.yml --ref main -f publish=false

It takes about 11 minutes. Check that it succeeds:

    gh -R Freely-Given-org/BibleOrgSys run watch --exit-status $(gh -R Freely-Given-org/BibleOrgSys run list -w publish-rust-packages.yml -L 1 --json databaseId -q '.[0].databaseId')

#### 5. Publish the Rust packages

Run the same workflow again with **publish** on (ticked, or `-f publish=true`). It only uploads from `main`. Versions that are already on PyPI are skipped, so **if a package changed but its version didn't, the change isn't published**.

When it has finished, **wait until PyPI lists the new versions** (usually a few minutes, sometimes longer) by repeating the last command of step 3. `pypi.org/project/...` and the JSON API can show the new version before the index that `pip` uses does, so check the index as shown. If you go on too soon, step 6 fails without uploading anything; that's harmless, and you just re-run it.

#### 6. Publish `bibleorgsys`

Make a GitHub release whose new tag is `v` followed by the version in `pyproject.toml` (e.g., `v0.11.3`), made from `main`.

- **Web:** at <https://github.com/Freely-Given-org/BibleOrgSys/releases/new>, under **Choose a tag** type the tag and choose **Create new tag … on publish**, leave **Target** as `main`, set the title to `BibleOrgSys 0.11.3`, click **Generate release notes**, leave **Set as the latest release** ticked, and click **Publish release**.
- **Terminal:**

      gh -R Freely-Given-org/BibleOrgSys release create v0.11.3 --target main --title "BibleOrgSys 0.11.3" --generate-notes

This starts **Publish Python package** (`publish.yml`). It builds `bibleorgsys`, installs it with its dependencies from PyPI, and only uploads if that works. GitHub uses the workflow file from the tagged commit, so the tag must include the current `publish.yml`.

If it fails with `Could not find a version that satisfies the requirement bibleorgsys-rust>=…`, PyPI hadn't listed the new Rust package yet. Wait, check as in step 3, and re-run only the failed job (the **Re-run failed jobs** button, or `gh -R Freely-Given-org/BibleOrgSys run rerun <run ID> --failed`). Don't delete and remake the release.

#### 7. Check

Repeat step 3: PyPI should now show the versions on `main`. To check that the published packages install and work, from the top folder of this repository:

    uv venv /tmp/bostest
    uv pip install --refresh -p /tmp/bostest bibleorgsys==0.11.3
    /tmp/bostest/bin/python -I Tests/smokeTestInstalledPackages.py bibleorgsys
    rm -r /tmp/bostest

`--refresh` stops uv from using an out-of-date copy of the PyPI index.

## crates.io

`bos_books_codes` and `usfm_markers` are also on [crates.io](https://crates.io/), for Rust programmers who don't use BOS. They're published by hand, separately from PyPI, and don't depend on each other. Publish them from an up-to-date `main`, after any changes to them are merged.

To see which versions are on crates.io:

    for c in bos_books_codes usfm_markers; do echo "$c: $(cargo search --limit 1 $c 2>/dev/null | head -1)"; done

1. Increase the version in the crate's `Cargo.toml`, and commit everything. (Before 1.0, increase the middle number if the change could break programs that use it.)
2. Test the package without uploading it. It warns that it's ignoring `build.rs`, which is correct.

        cargo publish --dry-run -p bos_books_codes

3. Run `cargo login` if you haven't before, with a token from <https://crates.io/settings/tokens>. Then publish with the same command but without `--dry-run`. Published versions can't be replaced or deleted, only yanked.
