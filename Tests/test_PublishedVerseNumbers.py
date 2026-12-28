#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Check that exports for people to read show published verse numbers (\\vp fields), i.e.,
    instead of the verse number if they're at the start of a verse, or else in brackets inside the text.
"""
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.append( str( Path( __file__ ).resolve().parent.parent ) )
from bible_organisational_system import withPublishedVerseNumbers
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible


MATTHEW = r'''\id MAT
\usfm 3.0
\h Matthew
\mt1 Matthew
\c 1
\p
\v 1 \vp 71a\vp* Alpha one.
\v 2 Beta two \vp 72b\vp* gamma.
\q1
\v 3
\q1 \vp 73c\vp* Delta three.
\p
\v 4 \va 64\va* \vp 74d\vp* Epsilon four.
\p \vp 75)\vp* Zeta four.
\v 5 \f + \fr 1:5 \ft Note.\f*\vp 76f\vp* Eta five.
\v 6
\v 7 \vp 77g\vp* Iota seven.
'''
EXPECTED_NUMBERS_AND_TEXT = '71a Alpha one. 2 Beta two (72b) gamma. 73c Delta three. 74d (64) Epsilon four. (75) Zeta four. 76f Eta five. 6 77g Iota seven.'


class PublishedVerseNumbersTestCase( unittest.TestCase ):
    @classmethod
    def setUpClass( cls ) -> None:
        BibleOrgSysGlobals.preloadCommonData()
        cls.tempFolder = Path( tempfile.mkdtemp() )
        cls.bible = cls.load( 'published', MATTHEW )
        cls.plainBible = cls.load( 'plain', re.sub( r'\\vp .*?\\vp\* ?', '', MATTHEW ) )

    @classmethod
    def tearDownClass( cls ) -> None: shutil.rmtree( cls.tempFolder )

    @classmethod
    def load( cls, name:str, USFM:str ) -> USFMBible:
        folder = cls.tempFolder.joinpath( name )
        folder.mkdir()
        folder.joinpath( '41-MAT.usfm' ).write_text( USFM, encoding='utf-8' )
        bible = USFMBible( folder, givenName='Test', givenAbbreviation='TST' )
        bible.load()
        return bible

    def export( self, exportName:str, pattern:str ) -> str:
        outputFolder = Path( tempfile.mkdtemp( dir=self.tempFolder ) )
        getattr( self.bible, exportName )( outputFolder )
        return sorted( outputFolder.glob( f'**/{pattern}' ) )[0].read_text( encoding='utf-8-sig' )

    def checkText( self, text:str ) -> None:
        text = re.sub( r'<a [^>]*>.*?</a>|\[\^fn1\]', '', text ) # Remove the footnote caller
        text = ' '.join( re.sub( r'<[^>]*>', '', text ).replace( '&nbsp;', ' ' ).split() )
        self.assertIn( EXPECTED_NUMBERS_AND_TEXT, text )


    def test_text_and_HTML( self ) -> None:
        for exportName, pattern in ( ('toText','*MAT.txt'), ('toHTML5','*MAT.html') ):
            with self.subTest( exportName=exportName ): self.checkText( self.export( exportName, pattern ) )
            with self.subTest( exportName=exportName, fallback=True ): # Without the Rust exporters
                with patch.dict( sys.modules, { 'bible_organisational_system':None } ): text = self.export( exportName, pattern )
                self.checkText( text )

    def test_HTML_links( self ) -> None:
        html = self.export( 'toHTML5', '*MAT.html' )
        for V in range( 1, 8 ): self.assertIn( f'id="C1V{V}"', html ) # Not the published numbers

    def test_Markdown( self ) -> None: self.checkText( self.export( 'toMarkdown', '*MAT.md' ) )

    def test_BibleDoor( self ) -> None:
        with patch( 'BibleOrgSys.Formats.BibleDoorBible.formatHTMLVerseText', side_effect=lambda BBB,C,V,text,extras,ourGlobals: f'{C}:{V}={text}' ) as formatter:
            self.export( 'toBibleDoor', 'BDBook.MAT*.chtml' )
        texts = [call.args[3] for call in formatter.call_args_list]
        self.assertIn( r'Beta two \va 72b\va* gamma.', texts )
        html = self.export( 'toBibleDoor', 'BDBook.MAT*.chtml' )
        for number in ('71a','(72b)','73c','74d','(75)','76f','77g'): self.assertIn( number, html )

    def test_TeX( self ) -> None:
        tex = self.export( 'toTeX', '00-MAT*.tex' )
        for expected in ( '\\verseNumber{71a}Alpha one.', '\\verseNumber{2}Beta two \\BibleCharacterStyleVA{72b} gamma.', '\\verseNumber{73c}',
                            '\\verseNumber{74d}\\BibleCharacterStyleVA{64} Epsilon', '\\BibleCharacterStyleVA{75} Zeta', '\\verseNumber{6}', '\\verseNumber{77g}Iota' ):
            self.assertIn( expected, tex )

    def test_EPUB( self ) -> None:
        import zipfile
        outputFolder = Path( tempfile.mkdtemp( dir=self.tempFolder ) )
        self.bible.toEPUB( outputFolder )
        with zipfile.ZipFile( next( outputFolder.glob( '**/*.epub' ) ) ) as epub:
            html = next( contents for name in epub.namelist() if 'MAT' in name and 'Alpha' in (contents:=epub.read( name ).decode()) )
        self.checkText( html )

    def test_bible_without_published_numbers( self ) -> None:
        entries = self.plainBible.books['MAT']._processedLines
        self.assertIs( withPublishedVerseNumbers( entries ), entries )

    def test_the_loaded_text_is_not_changed( self ) -> None:
        entries = self.bible.books['MAT']._processedLines
        self.assertGreater( len(withPublishedVerseNumbers( entries )), len(entries) )
        self.assertNotIn( 'vp#', [entry.getMarker() for entry in entries] )
        self.assertIn( r'\v 1 \vp 71a\vp* Alpha one.', self.export( 'toUSFM3', '*.usfm' ) )


if __name__ == '__main__':
    unittest.main()
