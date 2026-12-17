# bos_books_codes

Bible books codes, with conversions between many different systems: BibleOrgSys (BOS), USFM, USX, OSIS, Sword, SBL, NET Bible, Logos, CCEL, Unbound Bible, Bibledit, Drupal, and Byzantine.

The tables are compiled in, so there's nothing to load, and lookups use perfect hashing. You don't need any other part of BibleOrgSys.

## Usage

```rust
use bos_books_codes::*;

// Convert other systems to BOS book codes
assert_eq!(usfm_abbrev_to_bos_book_code("1CO", false), Ok("CO1"));
assert_eq!(osis_book_code_to_bos_book_code("1Cor", true), Ok("CO1"));
assert_eq!(english_name_to_bos_book_code("1 Corinthians"), Some("CO1"));

// Convert BOS book codes to other systems
assert_eq!(bos_book_code_to_usfm_abbrev("CO1"), Ok(Some("1Co")));
assert_eq!(bos_to_osis_book_code("CO1"), Some("1Cor"));
assert_eq!(get_usx_num_str("CO1"), Some("046"));

// Get information about a book
assert_eq!(get_english_name_nr("CO1"), Some("1 Corinthians"));
assert_eq!(get_expected_chapters_list("PSA"), [150, 151]); // It depends on the tradition
assert!(is_single_chapter_book("JDE"));
```

## BOS book codes

BOS book codes are the hub for all the conversions: to get from OSIS to USFM, convert to BOS first.

- They always have three characters, and letters are always UPPERCASE.
- They always start with a letter, so 2 Corinthians is `CO2`, not `2CO`. That means they can be used as identifiers in most computer languages, and as HTML IDs.
- They include deuterocanonical and other ancient books, individual and combined books (e.g., `SA1`, `SA2`, and `SAM`), and front and back matter.

A BOS book code is often called `BBB` in the documentation.

## Notes

- Not every system has a code for every book, so many functions return an `Option`.
- The `strict` parameter of some functions controls whether the code must match exactly, including its case.
- Functions ending with `_nr` are 'not recommended'. They're handy, but the answer really depends on the versification or translation.
- English names are only intended for basic processing, not for showing to users.

## Python

The same functions are available in Python as [bos_books_codes_py](https://pypi.org/project/bos-books-codes-py/).

## Licence

[Mozilla Public License 2.0](https://github.com/Freely-Given-org/BibleOrgSys/blob/main/LICENSE). (Versions before 0.7 on crates.io had a completely different API, and were MIT or Apache-2.0.)

This is part of the [Bible Organisational System](https://github.com/Freely-Given-org/BibleOrgSys). Please report any errors in the tables [there](https://github.com/Freely-Given-org/BibleOrgSys/issues). `src/lib.rs` is generated, so see [its source files](https://github.com/Freely-Given-org/BibleOrgSys/tree/main/Rust/bos_books_codes) if you want to change it.
