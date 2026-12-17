# Developing bos_books_codes

(The PyO3 package is in [bos_books_codes_py](../bos_books_codes_py).)

`src/lib.rs` is generated, so don't edit it. `build.rs` runs `build_static_tables.py` (which needs `python3`) to create it from `lib.src.rs` and `BibleBooksCodes_Tables.tsv`.
Those files aren't in the crate published on crates.io, so its users don't need Python. [Publishing.md](../../Documentation/Publishing.md) describes how to publish it.

`README.md` is also the front page of the crate's documentation, and `cargo test` runs its examples.

# To update source table
The master file is BibleOrgSys/DataFiles/BibleBooksCodes.xml. After changing it, from the BibleOrgSys folder:

uv run python -m BibleOrgSys.Reference.Converters.BibleBooksCodesConverter --export

Copy the new files (the program displays where they are) into BibleOrgSys/DataFiles/DerivedFiles/, then

cp -a BibleOrgSys/DataFiles/DerivedFiles/BibleBooksCodes_Tables.tsv Rust/bos_books_codes/

# To test
clear; cargo test --package bos_books_codes --lib -- tests --show-output
