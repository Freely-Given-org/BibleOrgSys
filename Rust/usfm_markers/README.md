# usfm_markers

Information about the markers in [USFM](https://docs.usfm.bible/) (Unified Standard Format Markers) Bible files, up to USFM 3.2: which ones are valid, where they're used, whether they need closing, when they were added, and more.

This is a lightweight lookup table with some helper functions, not a USFM parser. The table is compiled in, so there's nothing to load, and you don't need any other part of BibleOrgSys.

## Usage

Markers are always given without the backslash.

```rust
use usfm_markers::*;

assert!(is_valid_marker("q2"));
assert!(is_newline_marker("q2"));
assert!(is_internal_marker("nd")); // Character markers
assert!(is_note_marker("f"));
assert!(!is_valid_marker("q9"));

assert_eq!(get_marker_english_name("nd"), Some("Name of God/Deity"));
assert_eq!(get_marker_closure_type("nd"), Some('A')); // Always needs \nd*
assert_eq!(to_raw_marker("q2"), Some("q"));
assert_eq!(to_standard_marker("q"), Some("q1"));
```

There are also functions for working with USFM text:

```rust
use usfm_markers::*;

let text = r"\v 1 The \nd Lord\nd* spoke.";
let markers: Vec<_> = get_marker_list_from_text(text, false, false).iter().filter_map(|info| info.marker).collect();
assert_eq!(markers, ["v", "nd", "nd"]);

// Remove a field, including its contents
assert_eq!(remove_usfm_character_field("f", r"Word\f + \ft Note\f* here", Some(true)), "Word here");

// Find markers that are too new for the file's \usfm version
let newer = get_newer_markers(r"\p \v 1 See \ref Genesis 1:1|GEN 1:1\ref*", "3.0");
assert_eq!(newer[0].marker, "ref");
```

## Notes

- Each marker is `Newline` ('paragraph' markers in USFM), `Internal` ('character' markers), or `Note` (footnotes, cross-references, and figures).
- `v` is `Newline`, because BibleOrgSys starts a new line for each verse. This is different from USFM, where a verse is inside a paragraph and doesn't need to start a new line.
- Numbered markers share one table entry, e.g., `q1` and `q2` are both in the entry for `q`.

## Python

The same functions are available in Python as [usfm_markers_py](https://pypi.org/project/usfm-markers-py/).

## Licence

[Mozilla Public License 2.0](https://github.com/Freely-Given-org/BibleOrgSys/blob/main/LICENSE). The marker names and descriptions are based on the [USFM documentation](https://ubsicap.github.io/usfm/) (© Copyright 2018, United Bible Societies).

This is part of the [Bible Organisational System](https://github.com/Freely-Given-org/BibleOrgSys). Please report any errors in the table [there](https://github.com/Freely-Given-org/BibleOrgSys/issues). `src/lib.rs` is generated, so see [its source files](https://github.com/Freely-Given-org/BibleOrgSys/tree/main/Rust/usfm_markers) if you want to change it.
