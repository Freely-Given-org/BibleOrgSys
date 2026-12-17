"""
Tests for the BOS JSON export (toBOSJSONBible in BibleWriter.py and Formats/JSONBible.py).
"""
import unittest
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible


SOURCE_USFM = '\\id MAT JSON test\n\\h Matthew\n\\mt1 Matthew\n\\c 17\n\\p\n' \
    '\\v 20 He said \\wj “Because\\wj* of your little faith.”\\f + \\fr 17:20 \\ft A note.\\f*\n' \
    '\\v 22 They gathered.\n'


class BOSJSONExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_BOSJSONExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '40MATTEST.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_BOSJSON(self) -> None:
        outputFolder = self.tempFolder.joinpath( 'json' )
        self.assertTrue( self.bible.toBOSJSONBible( outputFolder, sourceURL='https://example.org/test', licenceString='CC0' ) )
        self.assertEqual( sorted( fp.name for fp in outputFolder.iterdir() ),
                            ['BibleInfo.json', 'BibleVersion.json', 'MAT.json', 'TEST.BOSJSONBible.1.zip'] )
        with zipfile.ZipFile( outputFolder.joinpath( 'TEST.BOSJSONBible.1.zip' ) ) as zf:
            self.assertEqual( sorted( zf.namelist() ), ['BibleInfo.json', 'BibleVersion.json', 'MAT.json'] )

        version = json.loads( outputFolder.joinpath( 'BibleVersion.json' ).read_text( encoding='utf-8' ) )
        self.assertEqual( (version['format'], version['formatVersion'], version['bookList'], version['licence']),
                            ('BOSJSONBible', 1, ['MAT'], 'CC0') )
        self.assertEqual( json.loads( outputFolder.joinpath( 'BibleInfo.json' ).read_text( encoding='utf-8' ) )['abbreviation'], 'TEST' )

        book = json.loads( outputFolder.joinpath( 'MAT.json' ).read_text( encoding='utf-8' ) )
        self.assertEqual( book['BBB'], 'MAT' )
        processedLines = self.bible.books['MAT']._processedLines
        self.assertEqual( len(book['processedLines']), len(processedLines) )
        # The index finds the verse lines, and the verse text keeps its markers and footnote
        index = { (C,V):(ix,count) for C,V,ix,count,_context in book['CVIndex'] }
        ix, count = index[('17','20')]
        verseLines = book['processedLines'][ix:ix+count]
        verseText = next( line for line in verseLines if line['marker'] == 'v~' )
        self.assertEqual( verseText['originalMarker'], 'v' )
        self.assertIn( '\\wj “Because\\wj*', verseText['text'] )
        self.assertNotIn( '\\', verseText['cleanText'] )
        self.assertEqual( [ extra['type'] for extra in verseText['extras'] ], ['fn'] )
        self.assertIn( 'A note.', verseText['extras'][0]['text'] )
        self.assertIn( ('17','22'), index )


if __name__ == '__main__':
    unittest.main()
