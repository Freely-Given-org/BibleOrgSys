#!/usr/bin/env python3
# -\*- coding: utf-8 -\*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
#
# test_USFMMilestones.py
#
# Test loading and exporting of USFM3 milestones and attributes
#
# Author: Claude for Robert Hunt <Freely.Given.org+BOS@gmail.com>

"""
Tests that milestones (e.g., \\qt-s |who="Pilate"\\*) and attributes (e.g., |lang="ro" in \\wl word|lang="ro"\\wl*)
    are kept when a file is loaded and exported again as USFM3 or USX3,
    but don't get into the text that people read.
"""
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest
from bible_organisational_system import InternalBibleExtra, InternalBibleExtraList

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USXXMLBible import USXXMLBible
from BibleOrgSys.Internals.InlineMarkup import parseAttributes, removeMilestonesAndAttributes


LAST_MODIFIED_DATE = '2026-12-17' # by Claude for RJH
PROGRAM_NAME = "Test USFM milestones"
PROGRAM_VERSION = '0.10'

SAMPLE_USFM = r'''\id MRK Test
\usfm 3.2
\h Mark
\mt1 Mark
\c 1
\ts-s\*
\s1 The Seed
\p
\v 1 \pl Growth\pl* He said \qt-s |who="Jesus"\*the \ta color|a-uk="colour"\ta* of \nd God\nd*\f + \fr 1:1 \ft Or \wl deus|lang="la"\wl* here.\f*\qt-e\* it.
\vid|MRK 1:1\*
\q1 And \wl amen|he\wl* then.
\list-s\*
\li1
\v 2 First
\list-e\* \p
\v 3 Night.
\b
\ts-s |sid="a1"\*
\p
\qt-s |who="Pilate"\*
\v 4 What?
\qt-e\* he asked.
'''


@pytest.fixture(scope='module', autouse=True)
def setupBOS():
    BibleOrgSysGlobals.setup( 'test_USFMMilestones', PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.preloadCommonData()


@pytest.fixture(scope='module')
def sampleBible( tmp_path_factory ) -> USFMBible:
    folder = tmp_path_factory.mktemp( 'USFM' )
    folder.joinpath( '41-MRK.usfm' ).write_text( SAMPLE_USFM, encoding='utf-8' )
    bible = USFMBible( folder, 'Test', encoding='utf-8' )
    bible.preload()
    bible.loadBooks()
    return bible


def getEntries( bible ) -> list[tuple[str,str,str]]:
    """ Returns a list of (marker, adjustedText, cleanText) without the nesting markers and empty lines. """
    return [(entry.getMarker(), entry.getAdjustedText(), entry.getCleanText())
                    for entry in bible.books['MRK']._processedLines if entry.getAdjustedText()]


def test_milestones_stay_with_their_text( sampleBible ) -> None:
    """ A milestone at the beginning of a line doesn't start a new paragraph, and doesn't lose the text after it. """
    adjustedText = '\n'.join( entry[1] for entry in getEntries( sampleBible ) )
    for milestone in (r'\ts-s\*', r'\qt-s |who="Jesus"\*', r'\qt-e\*', r'\vid|MRK 1:1\*', r'\list-s\*', r'\list-e\*', r'\ts-s |sid="a1"\*', r'\qt-s |who="Pilate"\*'):
        assert milestone in adjustedText
    assert 'he asked.' in adjustedText


def test_clean_text_has_no_markup( sampleBible ) -> None:
    cleanTexts = [cleanText for marker,_adjustedText,cleanText in getEntries( sampleBible ) if marker=='v~' or marker=='p~']
    assert cleanTexts == ['Growth He said the color of God it.', 'And amen then.', 'First', 'Night.', 'What? he asked.']


def test_USFM3_export( sampleBible, tmp_path ) -> None:
    sampleBible.toUSFM3( tmp_path )
    exportedUSFM = next( tmp_path.glob( '*.usfm' ) ).read_text( encoding='utf-8' )
    for field in (r'\ts-s\*', r'\qt-s |who="Jesus"\*', r'\qt-e\* it.', r'\vid|MRK 1:1\*', r'\ta color|a-uk="colour"\ta*', r'\wl amen|he\wl*', r'\wl deus|lang="la"\wl*',
                  r'\list-s\*', r'\list-e\*', r'\ts-s |sid="a1"\*', r'\qt-e\* he asked.'):
        assert field in exportedUSFM, field


def test_USX3_export_and_reload( sampleBible, tmp_path ) -> None:
    sampleBible.toUSXXML( tmp_path )
    filepath = next( tmp_path.rglob( '*.usx' ) )
    root = ET.parse( filepath ).getroot() # So it's well-formed XML
    milestones = [(element.get('style'), {name:value for name,value in element.attrib.items() if name!='style'}) for element in root.iter( 'ms' )]
    assert milestones == [('ts-s',{}), ('qt-s',{'who':'Jesus'}), ('qt-e',{}), ('vid',{'ref':'MRK 1:1'}), ('list-s',{}), ('list-e',{}),
                          ('ts-s',{'sid':'a1'}), ('qt-s',{'who':'Pilate'}), ('qt-e',{})]
    chars = { (element.get('style'),element.text):dict( element.attrib ) for element in root.iter( 'char' ) }
    assert chars[('ta','color')] == {'style':'ta', 'a-uk':'colour'}
    assert chars[('wl','amen')] == {'style':'wl', 'lang':'he'}
    footnote = next( root.iter( 'note' ) )
    assert ''.join( footnote.itertext() ) == '1:1 Or deus here.'
    assert next( char for char in footnote.iter( 'char' ) if char.get('style')=='wl' ).get( 'lang' ) == 'la'

    reloadedBible = USXXMLBible( filepath.parent, 'Test', encoding='utf-8' )
    reloadedBible.loadBooks()
    def getVerseTexts( bible ) -> list[str]: return [cleanText for marker,_adjustedText,cleanText in getEntries( bible ) if marker in ('v~','p~')]
    assert getVerseTexts( reloadedBible ) == getVerseTexts( sampleBible )
    adjustedText = '\n'.join( entry[1] for entry in getEntries( reloadedBible ) )
    for style,attributes in milestones:
        assert f'\\{style}' in adjustedText
        for name,value in attributes.items(): assert f'{name}="{value}"' in adjustedText


def test_USX3_export_without_xmllint( sampleBible, tmp_path, monkeypatch ) -> None:
    """ The export must still work if the validation program isn't installed, but mustn't say that the file is valid. """
    def missingProgram( *args, **kwargs ): raise FileNotFoundError
    monkeypatch.setattr( 'subprocess.Popen', missingProgram )
    returnCode, _output, errorOutput = sampleBible.toUSXXML( tmp_path )
    assert returnCode != 0 and 'xmllint' in errorOutput
    ET.parse( next( tmp_path.rglob( '*.usx' ) ) )


def test_USFM2_export( sampleBible, tmp_path ) -> None:
    """ USFM2 doesn't have milestones, or \\wl, \\ta, \\pl. """
    sampleBible.toUSFM2( tmp_path )
    exportedUSFM = next( tmp_path.glob( '*.usfm' ) ).read_text( encoding='utf-8' )
    assert r'\*' not in exportedUSFM and '|' not in exportedUSFM
    assert r'\v 1 Growth He said the color of \nd God\nd*\f + \fr 1:1 \ft Or \tl deus\tl* here.\f* it.' in exportedUSFM


def test_HTML5_export( sampleBible, tmp_path ) -> None:
    sampleBible.toHTML5( tmp_path )
    html = next( tmp_path.rglob( '*MRK*.html' ) ).read_text( encoding='utf-8' )
    assert '\\' not in html and '|' not in html
    assert '<span class="paragraphLabel">Growth</span> He said the color of' in html


def test_removeMilestonesAndAttributes() -> None:
    """ The indexes of footnotes, etc. must still point to the same place in the text. """
    text = r'“Hé \qt-s |who="Jesus"\*said\qt-e\* this.'
    extras = InternalBibleExtraList()
    extras.append( InternalBibleExtra( 'fn', text.index( r'\qt-e' ), r'+ \fr 1:1 \ft Note', 'Note' ) )
    newText, newExtras = removeMilestonesAndAttributes( text, extras )
    assert newText == '“Hé said this.'
    assert newText[:newExtras[0].getIndex()] == '“Hé said'
    assert removeMilestonesAndAttributes( 'Plain text' ) == ('Plain text', None)


def test_parseAttributes() -> None:
    assert parseAttributes( 'vid', 'h="Mark" ref="MRK 4:26"' ) == [('h','Mark'), ('ref','MRK 4:26')]
    assert parseAttributes( 'vid', 'MRK 4:26' ) == [('ref','MRK 4:26')]
    assert parseAttributes( 'wl', 'ro' ) == [('lang','ro')]
    assert parseAttributes( 'qt-e', None ) == []


if __name__ == '__main__':
    vPrint( 'Quiet', False, f"Run this with: pytest {Path(__file__).name}" )
