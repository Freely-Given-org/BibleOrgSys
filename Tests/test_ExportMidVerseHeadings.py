# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests for exporting verses that have a section heading in the middle of them (e.g., Song of Songs 1:4),
        (where a blank line after the heading makes our internal verse end marker come before it)
    two section headings together, and less common paragraph markers in PhotoBible.
"""
import re
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Internals.ExportHelpers import getVerseEndIndexes, splitOffPreviousVerse
from BibleOrgSys.Internals.ExportVersificationMapper import ExportVersificationMapper

SONG = '''\\id SNG - Test
\\h Song
\\toc1 Song
\\toc2 Song
\\toc3 Sng
\\mt1 Song
\\c 1
\\s1 Opening
\\sr 1:1-5
\\s1 (Second line)
\\q1
\\v 1 Onea,
\\q2 oneb.
\\s2 Friends
\\q1
\\v 2 Twoa,
\\q2 twob.
\\s2 Bride
\\b
\\q1 Twoc,
\\q2 twod.
\\s2 Groom
\\b
\\q1 Twoe.
\\s2 Bride again
\\pmo
\\v 3-4 Threea.
\\s2 Heading
\\b
\\qr Threeb.
\\p
\\v 5 Fivea.
\\s2 Last
\\b
\\p Fiveb.
\\c 2
\\s1 Next
\\p
\\v 1 Six.
\\v 2 Seven.
\\b
\\iex Not translated yet.
\\b
\\p Eight.
'''
VERSE_TEXTS = { '1:1':'Onea, oneb.', '1:2':'Twoa, twob. Twoc, twod. Twoe.', '1:3':'Threea. Threeb.', '1:5':'Fivea. Fiveb.', '2:1':'Six.', '2:2':'Seven. Eight.' }


def textWords( text:str ) -> str:
    return ' '.join( text.split() )


class MidVerseHeadingTests( unittest.TestCase ):
    def setUp( self ) -> None:
        temporaryFolder = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryFolder.cleanup )
        self.folder = Path( temporaryFolder.name )

    def getBible( self, versification=None ) -> USFMBible:
        sourceFolder = self.folder.joinpath( 'Source' )
        sourceFolder.mkdir( exist_ok=True )
        sourceFolder.joinpath( '22-SNG.usfm' ).write_text( SONG, encoding='utf-8' )
        thisBible = USFMBible( sourceFolder, 'Test', 'TST', versification=versification ) if versification else USFMBible( sourceFolder, 'Test', 'TST' )
        thisBible.loadBooks()
        return thisBible

    def export( self, methodName:str, globPattern:str ) -> str:
        outputFolder = self.folder.joinpath( methodName )
        outputFolder.mkdir()
        self.assertTrue( getattr( self.getBible(), methodName )( outputFolder ) )
        return next( outputFolder.glob( globPattern ) ).read_text( encoding='utf-8-sig' )

    def checkVersesInXML( self, xml:str, startRE:str, endRE:str ) -> None:
        """ Everything between the start and end milestones, without the headings """
        xml = re.sub( r'<title[^>]*>.*?</title>|<para style="(?:s\d|iex)">.*?</para>|<p type="x-iex".*?</p>', '', xml, flags=re.DOTALL )
        found = {}
        for match in re.finditer( startRE + r'(.*?)' + endRE, xml, re.DOTALL ):
            found[f'{match[1]}:{match[2]}'] = textWords( re.sub( '<[^>]*>', ' ', match[3] ) )
        self.assertEqual( found, VERSE_TEXTS )


    def test_getVerseEndIndexes( self ) -> None:
        lines = list( self.getBible().books['SNG']._processedLines )
        endTexts = [lines[ix].getCleanText() for ix in sorted( getVerseEndIndexes( lines ) ) if lines[ix].getMarker()=='v~']
        self.assertEqual( endTexts, ['Twoe.', 'Threeb.', 'Fiveb.', 'Eight.'] )

    def test_splitOffPreviousVerse( self ) -> None:
        entries = list( self.getBible().getContextVerseData( ('SNG','1','2') )[0] )
        self.assertEqual( splitOffPreviousVerse( entries ), ([], entries) )

    def test_mapper( self ) -> None:
        for versification in (None, 'org'): # Without and with remapping
            thisBible = self.getBible( versification )
            mapper = ExportVersificationMapper( thisBible, 'KJV', 'test' )
            self.assertEqual( mapper.active, versification is not None )
            getVerseData = mapper.getBookVerseDataFunction( 'SNG', [5,2] )
            for reference,expectedText in VERSE_TEXTS.items():
                with self.subTest( versification=versification, reference=reference ):
                    entries = getVerseData( *(int(x) for x in reference.split( ':' )) )
                    self.assertEqual( textWords( ' '.join( entry.getCleanText() for entry in entries if entry.getMarker()=='v~' ) ), expectedText )
            headings = [entry.getCleanText() for entry in getVerseData( 1, 2 ) if entry.getMarker()=='s2']
            self.assertEqual( headings, ['Friends', 'Bride', 'Groom'] )

    def test_USX( self ) -> None:
        xml = self.export( 'toUSXXML', '**/*.usx' )
        self.checkVersesInXML( xml, r'<verse number="[^"]*" style="v" sid="SNG (\d+):(\d+)[^"]*" ?/>', r'<verse eid="SNG \1:\2[^"]*" ?/>' )

    def test_OSIS( self ) -> None:
        xml = self.export( 'toOSISXML', '**/*.xml' )
        self.checkVersesInXML( xml, r'<verse sID="Song\.(\d+)\.(\d+)[^"]*"[^>]*>', r'<verse eID="Song\.\1\.\2[^"]*" ?/>' )

    def test_BibleDoor_headings_together( self ) -> None:
        with self.assertNoLogs( level='CRITICAL' ):
            text = self.export( 'toBibleDoor', '**/SNG*.txt' )
        self.assertIn( 's1=Opening\nsr=1:1-5\ns1=(Second line)\n', text )

    def test_PhotoBible_paragraph_markers( self ) -> None:
        with self.assertLogs( level='INFO' ) as logs:
            self.assertTrue( self.getBible().toPhotoBible( self.folder.joinpath( 'Photo' ) ) )
        self.assertFalse( [line for line in logs.output if 'pmo' in line or "'qr'" in line] )


if __name__ == '__main__': unittest.main()
