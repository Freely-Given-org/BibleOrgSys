"""
Tests for the OpenSong XML export (createOpenSongXML in Formats/OpenSongXMLBible.py),
    and for loading OpenSong files (including the export) with OpenSongXMLBible.
"""
import unittest
import shutil
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.OpenSongXMLBible import OpenSongXMLBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from Tests.test_ZefaniaXMLExport import SAMPLE_USFM

# A small hand-made file in the styles found in real OpenSong Bibles
SAMPLE_OPENSONG = '''<?xml version="1.0" encoding="UTF-8"?>
<bible n="Sample">
<b n="Matthew">
<c n="1">
<v n="1">The book of the genealogy of <i>Jesus</i> Christ.</v>
<v n="2" t="3">Abraham became the father of Isaac.</v>
<v n="4">First line
second line</v>
<v n="5">A repeated</v>
<v n="5">verse number</v>
</c>
</b>
</bible>
'''


def getEntries( bible, BBB:str ) -> list[tuple[str,str]]:
    """ Return the (marker, text) entries of the book without the added BOS markers. """
    return [(entry.getMarker(), entry.getAdjustedText()) for entry in bible.books[BBB]._processedLines
                if entry.getMarker()[0] != '¬' and entry.getMarker() not in ('v=','c#','intro','chapters','headers','id','h','mt1')]


class OpenSongExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_OpenSongXMLExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( SAMPLE_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        cls.result = bible.toOpenSongXML( cls.tempFolder.joinpath( 'out' ) )
        cls.xmlFilepath = next( filepath for filepath in cls.tempFolder.joinpath( 'out' ).iterdir() if filepath.suffix != '.zip' )
        cls.root = ET.parse( cls.xmlFilepath ).getroot()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_structure(self) -> None:
        self.assertTrue( self.result )
        self.assertEqual( self.root.tag, 'bible' ) # OpenSong uses lowercase
        books = self.root.findall( 'b' )
        self.assertEqual( [book.get('n') for book in books], ['Psalms'] ) # The short book name (from \\h)
        chapters = books[0].findall( 'c' )
        self.assertEqual( [chapter.get('n') for chapter in chapters], ['1','2'] )
        self.assertEqual( [(verse.get('n'),verse.get('t')) for verse in chapters[0].findall('v')], [('1',None), ('2',None), ('3','4')] )

    def test_verses(self) -> None:
        verses = list( self.root.iter( 'v' ) )
        # Just the verse text (no notes, headings or formatting) with poetry lines on new lines
        self.assertEqual( verses[0].text, 'Blessed is the man who doesn’t walk in the counsel of the wicked,\nnor stand on the path of sinners,' )
        self.assertEqual( verses[1].text, 'but his delight is in Yahweh’s law.' )
        self.assertEqual( verses[2].text, 'He will be like a tree < planted > by the streams.' )
        self.assertEqual( verses[3].text, 'Why do the nations rage?' )
        self.assertEqual( verses[4].text, 'The kings rise up.' )

    def test_loadBack(self) -> None: # Load the export back in with our OpenSong reader
        bible = OpenSongXMLBible( str(self.xmlFilepath.parent), self.xmlFilepath.name )
        bible.load()
        entries = getEntries( bible, 'PSA' )
        start = entries.index( ('v','1') )
        self.assertEqual( entries[start:start+4], [('v','1'), ('v~','Blessed is the man who doesn’t walk in the counsel of the wicked,'),
                                                    ('q1',''), ('v~','nor stand on the path of sinners,')] ) # BOS puts the poetry line text in v~
        self.assertIn( ('v', '3-4'), entries )
        self.assertIn( ('v~', 'The kings rise up.'), entries )


class OpenSongReaderTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_OpenSongXMLExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        cls.tempFolder.joinpath( 'Sample.xmm' ).write_text( SAMPLE_OPENSONG, encoding='utf-8' )
        cls.bible = OpenSongXMLBible( str(cls.tempFolder), 'Sample.xmm' )
        cls.bible.load()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_verses(self) -> None:
        entries = getEntries( self.bible, 'MAT' )
        self.assertEqual( entries[:3], [('c','1'), ('v','1'), ('v~','The book of the genealogy of \\it Jesus\\it* Christ.')] )
        self.assertIn( ('v', '2-3'), entries ) # From the t attribute
        start = entries.index( ('v','4') )
        self.assertEqual( entries[start:start+4], [('v','4'), ('v~','First line'), ('q1',''), ('v~','second line')] ) # Newlines are poetry lines
        self.assertEqual( entries[-4:], [('v','5'), ('v~','A repeated'), ('q1',''), ('v~','verse number')] ) # A repeated verse number continues the verse
        self.assertEqual( sum( 1 for marker,_text in entries if marker=='q1' ), 3 ) # The XML indenting doesn't make poetry lines
