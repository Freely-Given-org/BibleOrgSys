# bos_books_codes_py

[![PyPI version](https://img.shields.io/pypi/v/bos-books-codes-py)](https://pypi.org/project/bos-books-codes-py/)
[![Licence](https://img.shields.io/github/license/Freely-Given-org/BibleOrgSys?label=licence)](https://github.com/Freely-Given-org/BibleOrgSys/blob/main/LICENSE)

Python bindings for the Rust `bos_books_codes` library, which handles the three-character Bible books codes of the [Bible Organisational System](https://github.com/Freely-Given-org/BibleOrgSys) (BibleOrgSys or BOS), and converts them to and from other systems such as USFM and OSIS.

```python
import bos_books_codes_py

bos_books_codes_py.is_valid_bos_book_code( 'JN1' ) # True
bos_books_codes_py.usfm_abbrev_to_bos_book_code( '1JN' ) # 'JN1'
```

This package is installed automatically with `bibleorgsys`.
