"""
Tests for the lists (word and character counts, headings, and notes) output (makeLists in BibleWriter.py and Formats/BibleLists.py).

The word counts come from the discovery results, and the character counts are counted in createListFiles.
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
    """
    Read a character counts csv file (after its heading row)
        and return (character, code point, name, count) tuples.
    The sort key (count or character) is in the first column.
    """
    with open( filepath, 'rt', encoding='utf-8', newline='' ) as csvFile:
        rows = list( csv.reader( csvFile ) )
    if filepath.stem.endswith( '_sorted_by_count' ):
        assert rows[0] == ['Count','Character','CodePoint','Name']
        return [(char,codePoint,name,int(count)) for count,char,codePoint,name in rows[1:]]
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
        for typeString in ('All_character_counts','Main_text_character_counts','All_word_counts','Main_text_word_counts'):
            for sortName in (('character','count') if 'character' in typeString else ('word','count')):
                for folder,extension in (('TXT','txt'),('CSV','csv'),('XML','xml'),('HTML','html')):
                    self.assertTrue( self.outputFolder.joinpath( folder, f'{typeString}_sorted_by_{sortName}.{extension}' ).is_file() )

    def test_htmlCharset(self) -> None:
        # Browsers need to be told that these are UTF-8
        htmlFilepaths = list( self.outputFolder.joinpath( 'HTML' ).glob( '*.html' ) )
        self.assertIn( 'Footnotes.html', [filepath.name for filepath in htmlFilepaths] )
        for filepath in htmlFilepaths:
            with self.subTest( filename=filepath.name ):
                html = filepath.read_text( encoding='utf-8' )
                self.assertTrue( html.startswith( '<!DOCTYPE html>\n<html><head><meta charset="utf-8"><title>' ) )
                self.assertTrue( html.endswith( '</body></html>' ) )

    def test_mainTextCounts(self) -> None:
        counts = { char:count for char,_codePoint,_name,count in readCounts( self.outputFolder.joinpath( 'CSV', 'Main_text_character_counts_sorted_by_character.csv' ) ) }
        # The heading and the verse text (with the markers and word attributes removed),
        #   but not the chapter and verse numbers, the notes, or the figure
        self.assertEqual( counts, {'':3, 'A':1, 'E':1, 'H':1, 'b':1, 'c':1, 'd':1, 'e':2, 'g':2, 'h':1, 'k':1, '◌\u0301':1} )

    def test_allCounts(self) -> None:
        rows = readCounts( self.outputFolder.joinpath( 'CSV', 'All_character_counts_sorted_by_count.csv' ) )
        counts = { char:count for char,_codePoint,_name,count in rows }
        # The footnote and cross-reference are added (without their callers)
        self.assertEqual( (counts['Z'], counts['z'], counts['M'], counts['1'], counts['2'], counts[':'], counts['.']), (1, 1, 1, 5, 1, 3, 1) )
        for char in ('+', '-', '|', '\\', '=', 'Q'): self.assertNotIn( char, counts ) # No callers, attributes, markers, or figure
        self.assertEqual( [count for _char,_codePoint,_name,count in rows], sorted( counts.values() ) ) # Sorted by count
        self.assertIn( ('', 'U+0020', 'SPACE', 6), rows )
        self.assertIn( ('◌\u0301', 'U+0301', 'COMBINING ACUTE ACCENT', 1), rows )

    def test_wordCounts(self) -> None:
        # The combined (ALL) discovery results include the word counts
        mainText = self.outputFolder.joinpath( 'TXT', 'Main_text_word_counts_sorted_by_word.txt' ).read_text( encoding='utf-8' ).lstrip( BibleOrgSysGlobals.BOM )
        self.assertIn( 'Ab 1\n', mainText )
        self.assertIn( 'gg 1\n', mainText )
        self.assertNotIn( 'Zz', mainText ) # That's in the footnote
        self.assertIn( 'Zz', self.outputFolder.joinpath( 'TXT', 'All_word_counts_sorted_by_word.txt' ).read_text( encoding='utf-8' ) )

    def test_sortKeyFirst(self) -> None:
        # The sort key (word, character, or count) is the first column
        def readFile( folder:str, filename:str ) -> list[str]:
            return self.outputFolder.joinpath( folder, filename ).read_text( encoding='utf-8' ).lstrip( BibleOrgSysGlobals.BOM ).splitlines()
        self.assertEqual( readFile( 'CSV', 'Main_text_word_counts_sorted_by_word.csv' )[:2], ['Word,Count', 'Ab,1'] )
        self.assertEqual( readFile( 'CSV', 'Main_text_word_counts_sorted_by_count.csv' )[0], 'Count,Word' )
        self.assertEqual( readFile( 'TXT', 'Main_text_word_counts_sorted_by_count.txt' )[-1], '1 ke\u0301' ) # Then sorted by word
        self.assertEqual( readFile( 'TXT', 'All_character_counts_sorted_by_count.txt' )[-1], '6\t\tU+0020\tSPACE' )
        self.assertEqual( readFile( 'TXT', 'All_character_counts_sorted_by_character.txt' )[0], '\tU+0020\tSPACE\t6' )
        self.assertIn( '<entry><count>6</count><character></character><codePoint>U+0020</codePoint><name>SPACE</name></entry>',
                        readFile( 'XML', 'All_character_counts_sorted_by_count.xml' ) )
        self.assertIn( '<tr><td>6</td><td></td><td>U+0020</td><td>SPACE</td></tr>', readFile( 'HTML', 'All_character_counts_sorted_by_count.html' ) )

    def test_missingWordCounts(self) -> None:
        # Missing word counts in the discovery results are logged, and the result is False if there are none
        sourceFolder = self.tempFolder.joinpath( 'source' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        bible.discover()
        del bible.discoveryResults['ALL']['mainTextWordCounts']
        with self.assertLogs( 'BibleLists', level='ERROR' ) as logs:
            self.assertTrue( bible.makeLists( self.tempFolder.joinpath( 'out2' ) ) )
        self.assertEqual( len(logs.records), 1 )
        self.assertIn( "'mainTextWordCounts'", logs.output[0] )
        for key in ('allWordCounts','allCaseInsensitiveWordCounts','mainTextCaseInsensitiveWordCounts'):
            del bible.discoveryResults['ALL'][key]
        with self.assertLogs( 'BibleLists', level='ERROR' ) as logs:
            self.assertFalse( bible.makeLists( self.tempFolder.joinpath( 'out3' ) ) )
        self.assertEqual( len(logs.records), 4 )

    def test_notes(self) -> None:
        def readRows( typeString:str ) -> list[list[str]]:
            with open( self.outputFolder.joinpath( 'CSV', f'{typeString}.csv' ), 'rt', encoding='utf-8', newline='' ) as csvFile:
                return list( csv.reader( csvFile ) )
        self.assertEqual( readRows( 'Footnotes' ), [['Book','Chapter','Verse','Type','Caller','Origin','Footnote'],
                                                    ['JHN','1','1','fn','+','1:1','Zz.']] )
        self.assertEqual( readRows( 'Cross-references' ), [['Book','Chapter','Verse','Caller','Origin','Cross-references'],
                                                           ['JHN','1','2','-','1:2','Mk 1:1']] )
        self.assertIn( 'JHN 1:1\tfn\t+\t1:1\tZz.\n', self.outputFolder.joinpath( 'TXT', 'Footnotes.txt' ).read_text( encoding='utf-8' ) )
        self.assertIn( '<entry><book>JHN</book><chapter>1</chapter><verse>2</verse><caller>-</caller><origin>1:2</origin><crossReferences>Mk 1:1</crossReferences></entry>',
                        self.outputFolder.joinpath( 'XML', 'Cross-references.xml' ).read_text( encoding='utf-8' ) )
# end of ListsExportTestCase


HEADINGS_USFM = '\\id MRK\n\\mt2 The Good News\n\\mt1 Mark\n\\is1 Introduction\n\\ip Some intro.\n' \
                '\\c 1\n\\ms1 Part One\n\\s1 John the Baptist\n\\r (Mat 3:1-12)\n\\p\n\\v 1 One.\\f + \\ft Plain note.\\f*\\x - \\xo 1:1: a \\xt Mat 3:1; \\xo b \\xt Luk 3:2.\\x*\\x + \\x*\n\\v 2 Two\n' \
                '\\s1 Split Verse\n\\p Two more.\n\\v 3 Three.\n\\s1\n\\p\n\\v 4 Four.\n\\mte1 End of Mark\n'


class HeadingsListsTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_ListsExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '42MRKTEST.SFM' ).write_text( HEADINGS_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        cls.outputFolder = cls.tempFolder.joinpath( 'out' )
        cls.result = bible.makeLists( cls.outputFolder )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def readRows( self, typeString:str, columnNames:tuple[str,...]=('Book','Chapter','Verse','Marker','Heading','References') ) -> list[list[str]]:
        with open( self.outputFolder.joinpath( 'CSV', f'{typeString}.csv' ), 'rt', encoding='utf-8', newline='' ) as csvFile:
            rows = list( csv.reader( csvFile ) )
        self.assertEqual( rows[0], list(columnNames) )
        return rows[1:]

    def test_files(self) -> None:
        self.assertTrue( self.result )
        for typeString in ('Main_headings','Section_headings','Footnotes','Cross-references'):
            for folder,extension in (('TXT','txt'),('CSV','csv'),('XML','xml'),('HTML','html')):
                self.assertTrue( self.outputFolder.joinpath( folder, f'{typeString}.{extension}' ).is_file() )

    def test_mainHeadings(self) -> None:
        self.assertEqual( self.readRows( 'Main_headings' ), [['MRK','','','mt2','The Good News',''], ['MRK','','','mt1','Mark',''],
                                                             ['MRK','1','4','mte1','End of Mark',''] ] ) # The ending title is after the last verse

    def test_sectionHeadings(self) -> None:
        self.assertEqual( self.readRows( 'Section_headings' ), [['MRK','','','is1','Introduction',''], # Before chapter one
                ['MRK','1','1','ms1','Part One',''], ['MRK','1','1','s1','John the Baptist','(Mat 3:1-12)'], # With the parallel reference
                ['MRK','1','2','s1','Split Verse',''] ] ) # In the middle of verse two (and the blank heading is ignored)
        self.assertIn( 'MRK 1:1\ts1\tJohn the Baptist\t(Mat 3:1-12)\n',
                        self.outputFolder.joinpath( 'TXT', 'Section_headings.txt' ).read_text( encoding='utf-8' ) )

    def test_notes(self) -> None:
        self.assertEqual( self.readRows( 'Footnotes', ('Book','Chapter','Verse','Type','Caller','Origin','Footnote') ),
                            [['MRK','1','1','fn','+','','Plain note.']] ) # Without an origin
        self.assertEqual( self.readRows( 'Cross-references', ('Book','Chapter','Verse','Caller','Origin','Cross-references') ),
                            [['MRK','1','1','-','1:1: a','Mat 3:1; b Luk 3:2.']] ) # The first origin (as given), and later sub-labels kept (and the empty one is ignored)
# end of HeadingsListsTestCase


if __name__ == '__main__':
    unittest.main()
