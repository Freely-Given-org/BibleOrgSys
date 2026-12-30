BibleOrgSys Schemas ReadMe
==========================

Last updated: 2026-12-30 by Claude for RJH

This folder contains schemas for EXTERNALLY DEFINED data files.
    (Our internal BOS schemas are in the DataFiles folder.)

usx_3.1.rnc and DerivedFiles/usx_3.1.rng are unchanged copies of grammar/usx.rnc and grammar/usx.rng
    from https://github.com/usfm-bible/tcdocs (as at 2026-06-02, commit 4b2db41e),
    copyright © 2022-2023 by the members of the USFM/USX technical committee,
    and licensed under Creative Commons Attribution 4.0 (https://creativecommons.org/licenses/by/4.0/).
    (The comment at the top of the files still says USX 3.0.7, but they're newer than our usx_3.0.7 files from UBS.)

On Linux, to convert to RNG, use
      trang xyz.rnc DerivedFiles/xyz.rng
On Linux, to validate against the .rng file, use
      xmllint --noout --relaxng DerivedFiles/xyz.rng xyz.xml
or to validate against both this and the internal DTD, use
      xmllint --noout --relaxng DerivedFiles/xyz.rng --valid xyz.xml
