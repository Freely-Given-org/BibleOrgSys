# Developing usfm_markers

(The PyO3 package is in [usfm_markers_py](../usfm_markers_py).)

The files that generate `src/lib.rs` aren't in the crate published on crates.io, so its users don't need Python. [Publishing.md](../../Documentation/Publishing.md) describes how to publish it.

`README.md` is also the front page of the crate's documentation, and `cargo test` runs its examples.

# Source table

`USFM3Markers_Tables.tsv` is the master list of USFM markers, so make any changes there.
`build_static_tables.py` (run automatically by cargo) uses it with `lib.src.rs` to create `src/lib.rs`, so don't edit that file.

It's a tab-separated file with one header line. Fields that contain quotes or line breaks are quoted (like in a CSV file), so use a spreadsheet or CSV program if you're changing those descriptions.

| Column | Values |
|---|---|
| nameEnglish | A brief English name |
| marker | The actual (lowercase) marker, without the backslash, and without the digits for numbered markers, e.g., `q1`, `q2`, and `q3` are only listed as `q` |
| compulsory | `Yes` or `No` |
| level | `Newline` (called 'paragraph' type in USFM3), `Internal` (within a line, called 'character' type in USFM3), or `Note` (footnotes, cross-references, etc.) |
| highestNumberSuffix | `None` or the highest digit(s) that can follow the marker |
| nests | `Yes` or `No`: `Yes` for character markers which can occur with `+` inside other character markers |
| hasContent | `Always`, `Sometimes`, or `Never` (on the same line after a space) |
| printed | `Yes` or `No` |
| closed | `No`, `Always`, `Optional`, or `Self` (for milestones, which end with `\*`) |
| occursIn | A brief description of the context where the marker can be used |
| versionAdded | The USFM version that added the marker, e.g., `3.0` or `3.1.1`, or blank if that's not known (see below) |
| deprecated | `Yes` or `No` |
| description | (Optional) More information about how the marker is recommended to be used |

Notes:

- `v`: USFM3 considers this to be a 'character' marker, but BOS needs it to be a `Newline` marker.
- `toc1`, `toca1`, etc. are listed individually (not as numbered markers), because each one has a different meaning.
- `h1`, `h2`, and `h3` (deprecated), and `p1`, `p2`, `k1`, and `k2` (peripherals) are also listed individually.
- `versionAdded` comes from the 'Added' field on each marker's page in the [USFM 3.2 documentation](https://docs.usfm.bible/usfm/3.2/). It's used to find markers that are newer than the version in a file's `\usfm` line.
  - Versions before 3.0 are only a guide, because the marker pages and the [release notes](https://docs.usfm.bible/usfm/latest/release-notes.html) don't always agree. (That doesn't affect the checks, because `\usfm` was only added in 3.0.)
  - `periph` is blank because its page says 3.0, but it was already in USFM 2.4.
  - `mi` is an old marker, but its numbered levels (`mi1` to `mi3`) were added in 3.1. `to_standard_marker` gives `mi1` like other numbered markers, so USFM writers should write it as `\mi` for older software.
- `fn` wasn't in the USFM 2.4 document, but was found in NET08 in Paratext 7.5.

See also [USFM3Compliance.md](../../Documentation/USFM3Compliance.md).

# To test

From the BibleOrgSys folder:

    cargo test --package usfm_markers
    uv run pytest Tests/test_USFMMarkersData.py

# History and licence

This table came from `USFM3Markers.xml`, which was removed in December 2026 because it was no longer used or up to date.
The marker names and descriptions are based on the [USFM documentation](https://ubsicap.github.io/usfm/) (© Copyright 2018, United Bible Societies). Our work on the table is in the public domain.
