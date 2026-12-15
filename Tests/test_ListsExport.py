"""
Tests for the lists (word and character counts) output (makeLists in BibleWriter.py).

The word counts come from the discovery results, and the character counts are counted in makeLists.
"""
import unittest
import csv
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible


SOURCE_USFM = '\\id JHN\n\\c 1\n\\s1 Hh\n\\p\n' \
                '\\v 1 Ab \\wj cd \\+nd Ee\\+nd*\\wj* \\w gg|strong="G1"\\w*\\f + \\fr 1:1 \\ft Zz.\\f*\n' \
                '\\v 2 ke\u0301\\x - \\xo 1:2 \\xt Mk 1:1\\x* \\fig Qq|src="x.jpg" size="col" ref="1:2"\\fig*\n'


def readCounts( filepath:Path ) -> list[tuple[str,str,str,int]]:
    """ Read a character counts csv file (after its heading row). """
    with open( filepath, 'rt', encoding='utf-8', newline='' ) as csvFile:
        rows = list( csv.reader( csvFile ) )
    assert rows[0] == ['Character','CodePoint','Name','Count']
    return [(char,codePoint,name,int(count)) for char,codePoint,name,count in rows[1:]]
# end of readCounts


class ListsExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_ListsExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '44JHNTEST.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        cls.outputFolder = cls.tempFolder.joinpath( 'out' )
        cls.result = bible.makeLists( cls.outputFolder )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_files(self) -> None:
        self.assertTrue( self.result )
        for typeString in ('All_charactercounts','Main_text_charactercounts','All_wordcounts','Main_text_wordcounts'):
            for sortName in (('character','count') if 'character' in typeString else ('word','count')):
                for folder,extension in (('TXT','txt'),('CSV','csv'),('XML','xml'),('HTML','html')):
                    self.assertTrue( self.outputFolder.joinpath( folder, f'{typeString}_sorted_by_{sortName}.{extension}' ).is_file() )

    def test_mainTextCounts(self) -> None:
        counts = { char:count for char,_codePoint,_name,count in readCounts( self.outputFolder.joinpath( 'CSV', 'Main_text_charactercounts_sorted_by_character.csv' ) ) }
        # The heading and the verse text (with the markers and word attributes removed),
        #   but not the chapter and verse numbers, the notes, or the figure
        self.assertEqual( counts, {'':3, 'A':1, 'E':1, 'H':1, 'b':1, 'c':1, 'd':1, 'e':2, 'g':2, 'h':1, 'k':1, '◌\u0301':1} )

    def test_allCounts(self) -> None:
        rows = readCounts( self.outputFolder.joinpath( 'CSV', 'All_charactercounts_sorted_by_count.csv' ) )
        counts = { char:count for char,_codePoint,_name,count in rows }
        # The footnote and cross-reference are added (without their callers)
        self.assertEqual( (counts['Z'], counts['z'], counts['M'], counts['1'], counts['2'], counts[':'], counts['.']), (1, 1, 1, 5, 1, 3, 1) )
        for char in ('+', '-', '|', '\\', '=', 'Q'): self.assertNotIn( char, counts ) # No callers, attributes, markers, or figure
        self.assertEqual( [count for _char,_codePoint,_name,count in rows], sorted( counts.values() ) ) # Sorted by count
        self.assertIn( ('', 'U+0020', 'SPACE', 6), rows )
        self.assertIn( ('◌\u0301', 'U+0301', 'COMBINING ACUTE ACCENT', 1), rows )

    def test_wordCounts(self) -> None:
        # The combined (ALL) discovery results include the word counts
        mainText = self.outputFolder.joinpath( 'TXT', 'Main_text_wordcounts_sorted_by_word.txt' ).read_text( encoding='utf-8' ).lstrip( BibleOrgSysGlobals.BOM )
        self.assertIn( 'Ab 1\n', mainText )
        self.assertIn( 'gg 1\n', mainText )
        self.assertNotIn( 'Zz', mainText ) # That's in the footnote
        self.assertIn( 'Zz', self.outputFolder.joinpath( 'TXT', 'All_wordcounts_sorted_by_word.txt' ).read_text( encoding='utf-8' ) )
# end of ListsExportTestCase


if __name__ == '__main__':
    unittest.main()
