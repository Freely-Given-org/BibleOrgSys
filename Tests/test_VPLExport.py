"""
Tests for the verse-per-line export (toVPL in BibleWriter.py and Formats/VPLBible.py)
    and for reading it back in with VPLBible.
"""
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.VPLBible import VPLBibleFileCheck


SOURCE_PSA_USFM = '\\id PSA\n\\c 3\n\\d A \\+add Psalm\\+add* by David.\n\\p\n' \
    '\\v 1 \\nd Yahweh\\nd*, how my \\w adversaries|strong="H6862"\\w* have increased!\n\\q2\n\\v 2 Many \\add are\\add* saying.\n' \
    '\\v 3 \\f + \\fr 3:3 \\ft A note.\\f*Third\\x - \\xo 3:3 \\xt Gen 1:1\\x* verse,\n\\q2 continued.\n' \
    '\\v 4\n\\s1 A heading\n\\p\n\\v 5 Fifth \\+bd verse\\+bd*.\n'
SOURCE_MAT_USFM = '\\id MAT\n\\c 3\n\\p\n\\v 15 But Jesus said, \\wj Allow \\+add it\\+add* now.\\wj* Then he allowed him.\n' \
    '\\v 16-17 A verse range.\n'


class VPLExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_VPLExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( SOURCE_PSA_USFM, encoding='utf-8' )
        sourceFolder.joinpath( '41MATTEST.SFM' ).write_text( SOURCE_MAT_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        cls.outputFolder = cls.tempFolder.joinpath( 'out' )
        cls.result = bible.toVPL( cls.outputFolder )
        cls.lines = cls.outputFolder.joinpath( 'TEST_vpl.txt' ).read_text( encoding='utf-8' ).splitlines()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_lines(self) -> None:
        self.assertTrue( self.result )
        self.assertTrue( self.outputFolder.joinpath( 'TEST_vpl.txt.zip' ).is_file() )
        self.assertEqual( self.lines, [
            'PSA 3:1 «A [Psalm] by David.» ¶ Yahweh, how my adversaries have increased!', # Title, then paragraph, and no attributes
            'PSA 3:2 Many [are] saying.', # Poetry lines aren't paragraphs
            'PSA 3:3 Third verse, continued.', # No notes, and no paragraph mark inside a verse
            'PSA 3:5 ¶ Fifth verse.', # Empty verse 4 and the heading are omitted
            'MAT 3:15 ¶ But Jesus said, <Allow [it] now.> Then he allowed him.',
            'MAT 3:16 A verse range.',
            ] )

    def test_roundTrip(self) -> None:
        reloadedBible = VPLBibleFileCheck( self.outputFolder, autoLoadBooks=True )
        self.assertEqual( list( reloadedBible.books ), ['PSA','MAT'] )
        psalmLines = [(entry.getMarker(),entry.getAdjustedText()) for entry in reloadedBible.books['PSA']._processedLines
                        if entry.getMarker() in ('c','d','p','v','v~')]
        self.assertEqual( psalmLines[:4], [('c','3'), ('d','A \\add Psalm\\add* by David.'), ('p',''), ('v','1')] ) # Title after \\c
        self.assertIn( ('v~','Many \\add are\\add* saying.'), psalmLines )
        matthewTexts = [entry.getAdjustedText() for entry in reloadedBible.books['MAT']._processedLines if entry.getMarker()=='v~']
        self.assertEqual( matthewTexts[0], 'But Jesus said, \\wj Allow \\add it\\add* now.\\wj* Then he allowed him.' )

    def test_emptyVerseLine(self) -> None:
        # VPLBible reads a verse line with no text as an empty verse (rather than repeating the previous line)
        folder = self.tempFolder.joinpath( 'emptyVerse' )
        folder.mkdir()
        folder.joinpath( 'Empty_vpl.txt' ).write_text( 'GEN 1:1 First.\nGEN 1:2\nGEN 1:3 Third.\nGEN 1:4 Fourth.\n', encoding='utf-8' )
        reloadedBible = VPLBibleFileCheck( folder, autoLoadBooks=True )
        verses = [entry.getCleanText() for entry in reloadedBible.books['GEN']._processedLines if entry.getMarker() in ('v','v~')]
        self.assertEqual( verses, ['1', 'First.', '2', '', '3', 'Third.', '4', 'Fourth.'] )
# end of VPLExportTestCase


if __name__ == '__main__':
    unittest.main()
