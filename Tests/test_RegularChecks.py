# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# test_RegularChecks.py
#
# Module testing the regular Bible checks
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Checks that the regular Bible checks report the things that might affect the loading of a Bible,
    without false alarms, and without mentioning any markers that aren't in the source files.
"""
import pytest

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible


LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH

HEADERS = '\\id GEN Test\n\\usfm 3.0\n\\h Genesis\n\\toc1 Genesis\n\\mt1 Genesis\n'


def getErrors( folderpath, bookText:str, checkTextFlag:bool=False ) -> dict[str,list]:
    """ Loads and checks the book, then returns only the lists of errors. """
    BibleOrgSysGlobals.setup( 'test_RegularChecks', '0.01', LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.verbosityLevel = 0
    folderpath.joinpath( '01-GEN.usfm' ).write_text( HEADERS+bookText, encoding='utf-8' )
    thisBible = USFMBible( f'{folderpath}/', 'Test', encoding='utf-8' )
    thisBible.preload()
    thisBible.loadBooks()
    thisBible.check( checkTextFlag=checkTextFlag )
    return {key:value for key,value in thisBible.getCheckResults()['ByBook']['All Books'].items() if key.endswith( 'Errors' ) and value}


@pytest.mark.parametrize( 'bookText', (
    # A plain Bible, with introduction (and no iot), paragraphs, poetry, lists, and headings
    '\\is1 Introduction\n\\ip Intro text\n\\io1 First\n\\io1 Second\n\\ie\n\\c 1\n\\s1 Heading\n\\p\n\\v 1 Verse one\n\\v 2 Verse two\n\\q1 Some\n\\q2 more\n\\b\n\\m\n\\v 3 Three\n\\li1 Item\n\\c 2\n\\nb\n\\v 1 One\n',
    '\\cl Psalm\n\\c 1\n\\cp A\n\\p\n\\v 1 One \\vp 1b\\vp*here\n\\rem A late remark\n\\p\n\\v 2 Two\n', # BOS makes c#, cl¤, etc. from these
    '\\c 1\n\\d\n\\v 1 The title is verse one\n\\p\n\\v 2 Two\n',
    '\\c 1\n\\q1 \\v 1 One\n\\q1 \\v 2 Two\n\\c 2\n\\q1 \\v 1 One\n', # Newlines are the same as spaces in USFM
    '\\c 1\n\\p\n\\v 1 \\wj Said \\+add this\\+add* one\\wj*.\n\\v 2a First\n\\p\n\\v 2b Second\n\\v 3-4 Bridge\n\\v 5 Five\n',
    ) )
def test_no_false_alarms( tmp_path, bookText ) -> None:
    assert getErrors( tmp_path, bookText ) == {}


@pytest.mark.parametrize( 'bookText,category,expectedError', (
    ( '\\c 1\n\\p\n\\v 1 One\n\\c 1\n\\p\n\\v 1 One\n', 'Versification Errors', 'GEN 1:0 Duplicated chapter number 1' ),
    ( '\\c 1\n\\p\n\\v 1 One\n\\c 3\n\\p\n\\v 1 One\n', 'Versification Errors', 'GEN 3:0 Chapter numbers out of sequence: 3 after 1' ),
    ( '\\c 1\n\\p\n\\v 1 One\n\\v 1 Two\n', 'Versification Errors', 'GEN 1:1 Duplicated verse number' ),
    ( '\\c 1\n\\p\n\\v 1 One\n\\v 3 Three\n\\v 2 Two\n', 'Versification Errors', 'GEN 1:2 Verse numbers out of sequence: 2 after 3' ),
    ( '\\c 1\n\\p\n\\v 1 One\n\\v 5 Five\n', 'Versification Errors', 'GEN 1:5 Missing verses 2–4' ),
    ( '\\p\n\\v 1 One\n\\v 2 Two\n', 'Versification Errors', 'GEN -1:1 Missing chapter number field before first verse' ),
    ( '\\c 1\n\\r\n\\p\n\\v 1 One\n', 'Newline Marker Errors', 'GEN 1:0 Marker \\r should always have text' ),
    ( '\\c 1\n\\p\n\\v 1 One\n\\mt1 Title\n\\p\n\\v 2 Two\n', 'Newline Marker Errors', "GEN 1:1 Didn't expect Header section after Numbering section (with \\mt1 marker)" ),
    ) )
def test_loading_errors( tmp_path, bookText, category, expectedError ) -> None:
    errors = getErrors( tmp_path, bookText )
    assert errors[category].count( expectedError ) == 1, errors
    if category == 'Versification Errors': assert errors['Priority Errors']
    for errorList in errors.values():
        for error in errorList:
            for internalMarker in ('¬','~','c#','v=','cl¤','chapters'): assert internalMarker not in str(error)


@pytest.mark.parametrize( 'bookText', (
    '\\ip See \\jmp here|link-href="https://x.org#V1\\jmp* now\n\\c 1\n\\p\n\\v 1 One\n', # In an introduction
    '\\c 1\n\\p\n\\v 1 See \\jmp here|link-href="https://x.org#V1\\jmp* now\n',
    '\\c 1\n\\p\n\\v 1 One\\f + \\fr 1:1 \\ft See \\jmp here|link-href="https://x.org#V1\\jmp*\\f* now\n',
    '\\c 1\n\\p\n\\v 1 One \\w word|strong="H1\\w* now\n',
    ) )
def test_missing_quote_in_attributes( tmp_path, bookText ) -> None:
    errors = getErrors( tmp_path, bookText )
    assert len( errors['Internal Marker Errors'] ) == 1, errors
    assert "attributes aren't formatted correctly (maybe a missing quote mark): |" in errors['Internal Marker Errors'][0]


def test_newline_marker_inside_text( tmp_path ) -> None:
    errors = getErrors( tmp_path, '\\c 1\n\\p\n\\v 1 One \\v 2 Two \\v 3 Three\n' )
    assert len( errors['Load Errors'] ) == 1
    assert "NewLine marker 'v' shouldn't appear within line" in errors['Load Errors'][0]


def test_repeated_load_errors_are_combined( tmp_path ) -> None:
    errors = getErrors( tmp_path, '\\c 1\n\\p\n\\v 1 One\n\\f + \\fr 1:1 \\ft Note\\f*\n\\ts\\*\n\\v 2 Two\n\\f + \\fr 1:2 \\ft Note\\f*\n' )
    assert sorted( errors['Load Errors'] ) == ["GEN 1:1 Removed '\\ts\\*' Door43 chunking marker",
                                               "GEN Found '\\f' note marker at beginning of line 2 times: 1:1, 1:2"]


def test_pictures_do_not_need_text( tmp_path ) -> None:
    figure = '\\fig |src="logo.png" size="span" alt="Our logo"\\fig*'
    chapter = '\\c 1\n\\p\n\\v 1 One\n'
    lines = ''.join( f'\\{marker} {{}}\n' for marker in ('mt4','imt1','ip') )
    assert getErrors( tmp_path, lines.format( figure, figure, figure ) + chapter ) == {}
    errors = getErrors( tmp_path, lines.format( '', '', '' ) + chapter )
    assert errors['Heading Errors'] == ['GEN -1:-1 Missing title text for marker \\mt4']
    assert len( errors['Introduction Errors'] ) == 2
    # A footnote isn't a title
    errors = getErrors( tmp_path, '\\mt4 \\f + \\ft Note.\\f*\n' + chapter )
    assert errors['Heading Errors'] == ['GEN -1:-1 Missing title text for marker \\mt4']


def test_text_is_only_checked_if_requested( tmp_path ) -> None:
    bookText = '\\c 1\n\\s1 Heading.\n\\p\n\\v 1 The the “word\n'
    assert getErrors( tmp_path, bookText ) == {}
    errors = getErrors( tmp_path, bookText, checkTextFlag=True )
    assert any( 'repeated word' in error for error in errors['Word Errors'] )
    assert errors['Heading Errors'] == ['GEN 1:0 \\s1 heading ends with a period: Heading.']
