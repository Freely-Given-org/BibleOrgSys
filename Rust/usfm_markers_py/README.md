# usfm_markers_py

[![PyPI version](https://img.shields.io/pypi/v/usfm-markers-py)](https://pypi.org/project/usfm-markers-py/)
[![Licence](https://img.shields.io/github/license/Freely-Given-org/BibleOrgSys?label=licence)](https://github.com/Freely-Given-org/BibleOrgSys/blob/main/LICENSE)

Python bindings for the Rust `usfm_markers` library, which gives information about [USFM](https://docs.usfm.bible/) markers for the [Bible Organisational System](https://github.com/Freely-Given-org/BibleOrgSys) (BibleOrgSys or BOS).

```python
import usfm_markers_py

usfm_markers_py.is_newline_marker( 'q1' ) # True
usfm_markers_py.is_note_marker( 'f' ) # True
```

This package is installed automatically with `bibleorgsys`.
