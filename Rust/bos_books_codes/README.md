Rust package: bos_books_codes
(PyO3 package is in bos_books_codes_py)

# To update source table
The master file is BibleOrgSys/DataFiles/BibleBooksCodes.xml. After changing it, from the BibleOrgSys folder:

uv run python -m BibleOrgSys.Reference.Converters.BibleBooksCodesConverter --export

Copy the new files (the program displays where they are) into BibleOrgSys/DataFiles/DerivedFiles/, then

cp -a BibleOrgSys/DataFiles/DerivedFiles/BibleBooksCodes_Tables.tsv Rust/bos_books_codes/

# To test
clear; cargo test --package bos_books_codes --lib -- tests --show-output
