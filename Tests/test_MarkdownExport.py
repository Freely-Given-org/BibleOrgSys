"""
Tests for the Markdown export (toMarkdown in BibleWriter.py and Formats/MarkdownBible.py).
"""
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.MarkdownBible import formatEmphasis, ITALIC_OPEN, ITALIC_CLOSE, BOLD_OPEN, BOLD_CLOSE
from BibleOrgSys.Formats.USFMBible import USFMBible


SOURCE_USFM = '\\id GEN\n\\c 4\n\\s1 Heading\n\\p\n' \
    '\\v 18 Mətūshā\\sup ʼēl\\sup* fathered \\bd Lemek\\bd* \\+nd x\\+nd* \\w word|strong="H1"\\w* the 3\\ord rd\\ord*.' \
        '\\f + \\fr 4:18 \\ft A \\bd bold\\bd* note \\fv 3\\fv*.\\f*\n' \
    '\\v 19 \\wj Some \\+add added\\+add* \\+it words\\+it*\\wj*\n' \
    '\\tr \\th1 Day \\thr2 Count\n\\tr \\tc1 First \\tcr2 1\n\\tr \\tc1 Second|x \\tcr2 22\n' \
    '\\v 20 \\vp 20a\\vp* After.\\f + \\fr 4:20 \\fk Keyword: \\ft or \\fqa an alternative\\ft  here.\\f*' \
        '\\x - \\xo 4:20: a \\xt Mat 3:1; \\xo b \\xt Luk 3:2.\\x* Then\\fe + \\fr 4:20 \\ft An end note.\\fe*\\x + \\x* more\\f + Plain note\\f*.\n'


class MarkdownExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_MarkdownExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '01GENTEST.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        with cls().assertNoLogs( 'BibleWriter', level='ERROR' ): # e.g., no "unprocessed code" errors
            cls.result = bible.toMarkdown( cls.tempFolder.joinpath( 'out' ) )
        cls.lines = cls.tempFolder.joinpath( 'out', 'BOS-BibleWriter-GEN.md' ).read_text( encoding='utf-8' ).splitlines()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_characterFormatting(self) -> None:
        self.assertTrue( self.result )
        self.assertIn( '18 Mətūshā<sup>ʼēl</sup> fathered **Lemek** x word the 3<sup>rd</sup>.[^fn1]', self.lines )
        self.assertIn( '19 Some *added* *words*', self.lines ) # Nested markers

    def test_noRepeatedNumbers(self) -> None:
        # The chapter and verse numbers aren't repeated (from the c#, v=, and ¬v lines)
        self.assertEqual( [line for line in self.lines if line], ['Chapter 4', '### Heading',
            '18 Mətūshā<sup>ʼēl</sup> fathered **Lemek** x word the 3<sup>rd</sup>.[^fn1]', '19 Some *added* *words*',
            '| Day | Count |', '| --- | ---: |', '| First | 1 |', '| Second\\|x | 22 |',
            '20a After.[^fn2][^xr1] Then[^en1] more[^fn3].', # The published verse number (and the empty cross-reference is ignored)
            '[^fn1]: **4:18** A **bold** note 3.', '[^fn2]: **4:20** **Keyword:** or *an alternative* here.',
            '[^xr1]: **4:20: a** Mat 3:1; b Luk 3:2.', '[^en1]: **4:20** An end note.', '[^fn3]: Plain note'] )

    def test_linesWithOnlyANote(self) -> None:
        sourceFolder = self.tempFolder.joinpath( 'source2' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '44ACTTEST.SFM' ).write_text( '\\id ACT\n\\c 8\n\\p\n\\v 1 \\f + \\ft Some have verse 1.\\f*\n\\v 2 \\x - \\xo 8:2 \\xt Gen 1:1\\x*\n'
            '\\q1\n\\v 3 Three\n\\q1 \\f + \\ft Note.\\f*\n\\v 4 Four.\n', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        self.assertTrue( bible.toMarkdown( self.tempFolder.joinpath( 'out2' ) ) )
        lines = self.tempFolder.joinpath( 'out2', 'BOS-BibleWriter-ACT.md' ).read_text( encoding='utf-8' ).splitlines()
        self.assertEqual( [line for line in lines if line], ['Chapter 8', '1 [^fn1]', '2 [^xr1]', '3 Three[^fn2]', '4 Four.',
            '[^fn1]: Some have verse 1.', '[^xr1]: **8:2** Gen 1:1', '[^fn2]: Note.'] )

    def test_notes(self) -> None:
        # GFM footnotes (for footnotes, endnotes, and cross-references) are at the end of the book after a blank line
        firstNoteIndex = self.lines.index( '[^fn1]: **4:18** A **bold** note 3.' )
        self.assertEqual( self.lines[firstNoteIndex-1], '' )
        self.assertTrue( all( line.startswith( '[^' ) for line in self.lines[firstNoteIndex:] ) )

    def test_table(self) -> None:
        tableStart = self.lines.index( '| Day | Count |' )
        self.assertEqual( self.lines[tableStart-1], '' ) # A blank line before
        self.assertEqual( self.lines[tableStart+4], '' ) # and after the table

    def test_versesInsideTableRows(self) -> None:
        sourceFolder = self.tempFolder.joinpath( 'source3' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '04NUMTEST.SFM' ).write_text( '\\id NUM\n\\h Numbers\n\\c 7\n\\p\n\\v 1 Intro.\n\\tr \\th1 Day \\thr2 Count\n'
            '\\tr \\tc1 \\v 2 One \\tcr2 1\\f + \\ft Note.\\f*\n'         # A verse at the start of the row
            '\\tr \\tc1 Two \\tcr2 \\v 3 \\vp 3a\\vp* 2|2\n'              # or in a later cell
            '\\tr \\v 4 \\tc1 Three \\tcr2 3 \\v 5 more\n'                # or before the first cell, or in the middle of a cell
            '\\tr \\tc1 Four \\tcr2 4\n\\v 6 After.\n', encoding='utf-8' ) # but not after the table
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        expectedTable = ['| Day | Count |', '| --- | ---: |', '| 2 One | 1[^fn1] |', '| Two | 3a 2\\|2 |', '| 4 Three | 3 5 more |', '| Four | 4 |', '']
        for forObsidian, pattern in ( (False,'*NUM.md'), (True,'**/Numbers 7.md') ):
            with self.subTest( forObsidian=forObsidian ):
                outputFolder = self.tempFolder.joinpath( f'out3{forObsidian}' )
                self.assertTrue( bible.toMarkdown( outputFolder, forObsidian=forObsidian ) )
                lines = next( outputFolder.glob( pattern ) ).read_text( encoding='utf-8' ).replace( '&#124;', '\\|' ).splitlines()
                tableStart = lines.index( '| Day | Count |' )
                self.assertEqual( lines[tableStart-1], '' )
                self.assertEqual( lines[tableStart:tableStart+7], expectedTable )
                self.assertIn( 'After.', ' '.join( lines[tableStart+7:] ) )
                self.assertFalse( any( '\x1f' in line for line in lines ) )

    def test_emphasis(self) -> None:
        def f( text:str ) -> str: return formatEmphasis( text.replace( '{', ITALIC_OPEN ).replace( '}', ITALIC_CLOSE ).replace( '[', BOLD_OPEN ).replace( ']', BOLD_CLOSE ) )
        for text, expected in ( ('a {b} c', 'a *b* c'), ('{ b }c', ' *b* c'), ('x{b}y', 'x*b*y'), ('{a}{b}', '*ab*'), ('{a {b} c}', '*a b c*'),
                                ('[{b}]', '***b***'), ('[a]{b}', '<strong>a</strong><em>b</em>'), # because **a***b* wouldn't work
                                ('x{(b)}', 'x<em>(b)</em>'), ('x {(b)} y', 'x *(b)* y'), ('{(b)}x', '<em>(b)</em>x'),
                                ('a { } b', 'a   b'), ('a {b', 'a *b*'), ('a} b', 'a b'), ('plain', 'plain') ):
            with self.subTest( text=text ): self.assertEqual( f( text ), expected )

    def test_literalCharacters(self) -> None:
        """ The text's own underscores and asterisks (e.g., in the OET-LV) aren't taken as emphasis. """
        sourceFolder = self.tempFolder.joinpath( 'source4' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '08RUTTEST.SFM' ).write_text( '\\id RUT\n\\c 1\n\\s1 A_b *c*\n\\p\n'
            '\\v 1 the_man \\add was\\add*_Elimelek *star* \\nd Lord\\nd*\\f + \\ft Note_a _b \\fqa quote_\\f*\n', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        with self.assertNoLogs( 'MarkdownBible', level='ERROR' ):
            self.assertTrue( bible.toMarkdown( self.tempFolder.joinpath( 'out4' ) ) )
        lines = self.tempFolder.joinpath( 'out4', 'BOS-BibleWriter-RUT.md' ).read_text( encoding='utf-8' ).splitlines()
        self.assertIn( '### A_b \\*c\\*', lines )
        self.assertIn( '1 the_man *was*\\_Elimelek \\*star\\* Lord[^fn1]', lines )
        self.assertIn( '[^fn1]: Note_a \\_b *quote\\_*', lines )
# end of MarkdownExportTestCase


if __name__ == '__main__':
    unittest.main()
