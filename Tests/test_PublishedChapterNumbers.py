#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Check that published chapter numbers (\\cp fields, e.g., Psalm 151 in PS2) are kept and exported,
    and that self-closed milestones like \\ts\\* can be in the middle of a verse without losing the rest of it.
"""
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.append( str( Path( __file__ ).resolve().parent.parent ) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.ESFMBible import ESFMBible
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible, isPublishedChapterNumber
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USXXMLBible import USXXMLBible


MARK = r'''\id MRK
\usfm 3.0
\h Mark
\mt1 Mark
\c 1
\cp A
\p
\v 1 One start \ts\* one end.
\v 2 Two.
\c 2
\ca 3\ca*
\cp B
\s1 Heading
\p
\v 1 Last.
'''


class PublishedChapterNumbersTestCase( unittest.TestCase ):
    def setUp( self ) -> None:
        temporaryFolder = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryFolder.cleanup )
        self.folder = Path( temporaryFolder.name )
        source = self.folder.joinpath( 'source/' ); source.mkdir()
        source.joinpath( '41-MRK.usfm' ).write_text( MARK, encoding='utf-8' )
        self.bible = USFMBible( source, 'Test', 'TST' )
        self.bible.loadBooks()

    def export( self, exportName:str, pattern:str ) -> str:
        folder = self.folder.joinpath( f'{exportName}/' ); folder.mkdir()
        getattr( self.bible, exportName )( folder )
        return next( folder.rglob( pattern ) ).read_text( encoding='utf-8' )

    @staticmethod
    def getChapterLines( bible ) -> list[tuple[str,str]]:
        return [(entry.getMarker(),entry.getCleanText()) for entry in bible.books['MRK']._processedLines if entry.getMarker() in ('c','cp','c#')]

    EXPECTED_LINES = [('c','1'),('cp','A'),('c#','A'),('c','2'),('cp','B'),('c#','B')]

    def test_loading( self ) -> None:
        self.assertEqual( self.getChapterLines( self.bible ), self.EXPECTED_LINES )
        verseText = ' '.join( entry.getCleanText() for entry in self.bible.books['MRK'].getContextVerseData( ('MRK','1','1') )[0] if entry.getMarker()=='v~' )
        self.assertEqual( verseText, 'One start one end.' )

    def test_USFM( self ) -> None:
        for exportName,pattern in (('toUSFM2','*.usfm'),('toUSFM3','*.usfm'),('toESFM','*.ESFM')):
            with self.subTest( exportName=exportName ):
                text = self.export( exportName, pattern )
                self.assertIn( '\\c 1\n\\cp A\n', text )
                self.assertIn( '\\c 2 \\ca 3\\ca*\n\\cp B\n', text )
                self.assertIn( '\\v 1 One start one end.' if exportName=='toUSFM2' else '\\v 1 One start \\ts\\* one end.', text )

    def test_text( self ) -> None:
        for exportName,pattern in (('toText','*.txt'),('toMarkdown','*.md')):
            with self.subTest( exportName=exportName ):
                text = self.export( exportName, pattern )
                self.assertEqual( re.findall( 'Chapter .', text ), ['Chapter A','Chapter B'] )
                self.assertIn( '1 One start one end.\n', text )
        self.assertIn( 'MRK 1:1 ¶ One start one end.\n', self.export( 'toVPL', '*.txt' ) )

    def test_HTML5_verse_links( self ) -> None:
        text = self.export( 'toHTML5', '*MRK.html' )
        self.assertIn( '>A</span>', text )
        self.assertIn( 'id="C1V1"', text )
        self.assertIn( 'id="C2V1"', text )

    def test_USX_round_trip( self ) -> None:
        text = self.export( 'toUSXXML', '*.usx' )
        self.assertIn( '<chapter number="2" style="c" altnumber="3" pubnumber="B" sid="MRK 2" />', text )
        self.assertNotIn( 'style="cp"', text )
        bible = USXXMLBible( next( self.folder.joinpath( 'toUSXXML/' ).rglob( '*.usx' ) ).parent, 'Test' )
        bible.loadBooks()
        self.assertEqual( self.getChapterLines( bible ), self.EXPECTED_LINES )

    def test_OSIS_round_trip( self ) -> None:
        text = self.export( 'toOSISXML', '*OSIS*.xml' )
        self.assertIn( 'osisID="Mark.1" n="A"', text )
        path = next( self.folder.joinpath( 'toOSISXML/' ).rglob( '*OSIS*.xml' ) )
        bible = OSISXMLBible( path.parent, 'Test', 'TST' )
        bible.load()
        self.assertEqual( self.getChapterLines( bible ), self.EXPECTED_LINES )

    def test_OSIS_labels( self ) -> None:
        for chapterN,expected in (('A',True),('151',True),('1',False),(' 1 ',False),('Psalm 1',False),('',False),(None,False)):
            with self.subTest( chapterN=chapterN ): self.assertIs( isPublishedChapterNumber( chapterN, '1' ), expected )

    def test_ESFM_milestone( self ) -> None:
        source = self.folder.joinpath( 'ESFM/' ); source.mkdir()
        source.joinpath( 'TST_MRK.ESFM' ).write_text( MARK.replace( '\\h Mark', '\\rem ESFM v0.6 MRK\n\\h Mark' ), encoding='utf-8' )
        bible = ESFMBible( source, 'Test', 'TST' )
        bible.loadBooks()
        self.assertEqual( self.getChapterLines( bible ), self.EXPECTED_LINES )
        self.assertIn( 'One start one end.', [entry.getCleanText() for entry in bible.books['MRK']._processedLines] )
# end of PublishedChapterNumbersTestCase class


if __name__ == '__main__':
    BibleOrgSysGlobals.verbosityLevel = 0
    unittest.main()
