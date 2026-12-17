#!/usr/bin/env python3
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# smokeTestInstalledPackages.py
#
# Check that the installed BibleOrgSys packages can be imported and used
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Check that the installed BibleOrgSys packages can be imported and used.

This is for testing built packages before they're published to PyPI,
    so it must only find the installed packages, not this repository's source files.
Hence run it with Python's -I (isolated) option, i.e.,
    python -I Tests/smokeTestInstalledPackages.py             # Only the three Rust packages
    python -I Tests/smokeTestInstalledPackages.py bibleorgsys # BibleOrgSys as well
"""
from importlib.metadata import metadata
from pathlib import Path
import sys
import tempfile


RUST_PACKAGE_NAMES = ( 'bibleorgsys-rust', 'bos_books_codes_py', 'usfm_markers_py' )


def checkInstalled( module ) -> None:
    """
    Fail if the module wasn't loaded from the environment's site-packages folder.
    """
    if not Path( module.__file__ ).resolve().is_relative_to( Path( sys.prefix ).resolve() ):
        raise SystemExit( f"{module.__name__} was loaded from {module.__file__}, not from {sys.prefix}" )
# end of checkInstalled


def checkEqual( description:str, actual, expected ) -> None:
    """
    (Not using assert, because that's ignored with -O)
    """
    if actual != expected: raise SystemExit( f"{description} gave {actual!r} instead of {expected!r}" )
# end of checkEqual


def checkRustPackages() -> None:
    """
    """
    import bible_organisational_system, bos_books_codes_py, usfm_markers_py
    for module in ( bible_organisational_system, bos_books_codes_py, usfm_markers_py ): checkInstalled( module )

    checkEqual( "usfm_abbrev_to_bos_book_code", bos_books_codes_py.usfm_abbrev_to_bos_book_code( '1JN' ), 'JN1' )
    checkEqual( "is_valid_bos_book_code", bos_books_codes_py.is_valid_bos_book_code( 'JN1' ), True )
    checkEqual( "is_newline_marker", usfm_markers_py.is_newline_marker( 'q1' ), True )
    checkEqual( "is_note_marker", usfm_markers_py.is_note_marker( 'f' ), True )
    checkEqual( "InternalBibleEntryList length", len( bible_organisational_system.InternalBibleEntryList() ), 0 )
# end of checkRustPackages


def checkBibleOrgSys() -> None:
    """
    Load the data files as well, because they could be missing from the package.
    """
    import BibleOrgSys
    checkInstalled( BibleOrgSys )
    from BibleOrgSys import BibleOrgSysGlobals
    from BibleOrgSys.Formats.USFMBible import USFMBible
    from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem

    BOS = BibleOrganisationalSystem( 'GENERIC-KJV-66-ENG' )
    checkEqual( "getNumVerses", BOS.getNumVerses( 'JN3', '1' ), 14 )

    with tempfile.TemporaryDirectory() as folder:
        Path( folder, '65-3JN.usfm' ).write_text( '\\id 3JN\n\\h 3 John\n\\mt1 3 John\n\\c 1\n\\p\n\\v 1 The elder.\n\\v 2 Beloved.\n', encoding='utf-8' )
        thisBible = USFMBible( folder, 'Smoke test' )
        thisBible.load()
        checkEqual( "Loaded books", list( thisBible.books ), ['JN3'] )
        checkEqual( "Verse text", thisBible.getVerseText( ('JN3','1','2','') ), 'Beloved.' )
# end of checkBibleOrgSys


if __name__ == '__main__':
    packageNames = RUST_PACKAGE_NAMES + tuple( sys.argv[1:] )
    for packageName in packageNames:
        packageMetadata = metadata( packageName )
        print( packageName, packageMetadata['Version'], packageMetadata['License-Expression'] )
    checkRustPackages()
    if 'bibleorgsys' in packageNames: checkBibleOrgSys()
    print( f"All {len(packageNames)} packages work with Python {sys.version.split()[0]} on {sys.platform}" )
# end of smokeTestInstalledPackages.py
