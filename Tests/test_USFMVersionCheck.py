# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# test_USFMVersionCheck.py
#
# Module testing the check for markers that are newer than the file's USFM version
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Checks that we're warned about markers that were added to USFM
    after the version given in the file's \\usfm line.
"""
import pytest

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USFM2Bible import USFM2Bible


LAST_MODIFIED_DATE = '2026-12-17' # by Claude for RJH

BOOK_TEXT = r"""\h Genesis
\toca1 Alternative title
\mt1 Genesis
\c 1
\p
\v 1 Text \sup a\sup* more\f + \fr 1:1 \ft See \ref Gen 2|GEN 2\ref*\f*
\lim1 Item \add \+sup b\+sup*\add*
\mi2
\v 2 The end
"""


def loadBook( BibleClass, folderpath, versionLine:str, bookText:str=BOOK_TEXT ):
    """ Writes a USFM file, then loads it and returns the book object. """
    BibleOrgSysGlobals.setup( 'test_USFMVersionCheck', '0.01', LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.verbosityLevel = 0
    folderpath.joinpath( '01-GEN.usfm' ).write_text( f'\\id GEN Test\n{versionLine}{bookText}', encoding='utf-8' )
    thisBible = BibleClass( f'{folderpath}/', 'Test', encoding='utf-8' )
    thisBible.preload()
    thisBible.loadBooks()
    return thisBible.books['GEN']


@pytest.mark.parametrize( 'versionLine,expectedMarkers', (
    ( '', ['toca1','sup','ref','lim1','mi2'] ), # Assumed to be USFM2
    ( '\\usfm 3.0\n', ['ref','mi2'] ),
    ( '\\usfm 3.1\n', [] ),
    ( '\\usfm 3.1.1\n', [] ),
    ( '\\usfm nonsense\n', [] ), # We can't compare with this
    ) )
def test_newer_markers( tmp_path, versionLine, expectedMarkers ) -> None:
    thisBook = loadBook( USFMBible, tmp_path, versionLine )
    thisBook.checkBook()
    errors = thisBook.checkResultsDictionary.get( 'USFM Version Errors', [] )
    assert [error.split( "'" )[1] for error in errors] == [f'\\{marker}' for marker in expectedMarkers]
    priorityErrors = [error for error in thisBook.checkResultsDictionary['Priority Errors'] if 'marker needs USFM' in error[1]]
    assert len( priorityErrors ) == len( expectedMarkers ) # Just one for each different marker


def test_error_messages( tmp_path ) -> None:
    thisBook = loadBook( USFMBible, tmp_path, '\\usfm 3.0\n' )
    thisBook.checkBook()
    assert thisBook.checkResultsDictionary['USFM Version Errors'][0] == r"GEN '\ref' marker needs USFM 3.1 but file says \usfm 3.0 (found 1)"


def test_old_markers_give_no_errors( tmp_path ) -> None:
    thisBook = loadBook( USFMBible, tmp_path, '', '\\h Genesis\n\\mt1 Genesis\n\\c 1\n\\p\n\\v 1 Text \\add more\\add*\n' )
    thisBook.checkBook()
    assert 'USFM Version Errors' not in thisBook.checkResultsDictionary


def test_USFM2_load_finds_numbered_markers( tmp_path ) -> None:
    """ These used to be missed, because only the unnumbered forms were looked for. """
    thisBook = loadBook( USFM2Bible, tmp_path, '' )
    loadErrors = ' '.join( thisBook.checkResultsDictionary['Load Errors'] )
    for marker,count in (('toca1',1), ('sup',2), ('ref',1), ('lim1',1), ('mi2',1)):
        assert f"Found {count} USFM3 '\\{marker}' marker" in loadErrors
    thisBook.checkBook()
    assert 'USFM Version Errors' not in thisBook.checkResultsDictionary # They're not reported twice
# end of test_USFMVersionCheck.py
