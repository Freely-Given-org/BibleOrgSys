"""
Tests for the TeX export (toTeX in BibleWriter.py and Formats/TeXBible.py).
"""
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible


SOURCE_USFM = '\\id PSA\n\\mt1 Psalms\n\\c 3\n\\d A \\+add Psalm\\+add* by David.\n\\q1\n' \
    '\\v 1 \\nd Yahweh\\nd*, how my \\w adversaries|strong="H6862"\\w* have increased! \\qs Selah.\\qs*\n' \
    '\\q2\n\\v 2 Costs 5% & $3 #1 a_b {x}\\f + \\fr 3:2 \\fk Key:\\fk* \\ft A \\+bd bold\\+bd* note.\\f*\\x - \\xo 3:2 \\xt Gen 1:1.\\x*\n' \
    '\\s1 A \\bd heading\\bd*\n\\p\n\\v 3 \\vp 3a\\vp* Third \\wj unclosed\n' \
    '\\tr \\th1 Day \\thr2 Count\n\\b\n\\m\n\\v 4 \\zz custom\\zz* \\fig A caption|src="a.jpg" size="col" ref="3:4"\\fig* end.\n'


class TeXExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_TeXExport', '0.1' ) # Note: This doesn't preload the USFM marker lists
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        cls.outputFolder = cls.tempFolder.joinpath( 'out' )
        with cls().assertLogs( 'TeXBible', level='WARNING' ) as logContext:
            cls.result = bible.toTeX( str(cls.outputFolder) )
        cls.logOutput = logContext.output
        cls.texLines = cls.outputFolder.joinpath( '00-PSA_BOS-BibleWriter.tex' ).read_text( encoding='utf-8' ).splitlines()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_characterMarkers(self) -> None:
        self.assertTrue( self.result )
        self.assertIn( '\\BibleDescriptiveTitle{A \\BibleCharacterStyleADD{Psalm} by David.}', self.texLines )
        self.assertIn( '\\chapterNumber{3}\\BibleCharacterStyleND{Yahweh}, how my adversaries have increased! \\BibleCharacterStyleQS{Selah.}', self.texLines ) # \\w with no attributes
        # The chapter number (a drop capital) goes with the first verse (not before the Psalm title)
        self.assertEqual( self.texLines[self.texLines.index('\\BibleText')+1:][:2], ['\\BibleDescriptiveTitle{A \\BibleCharacterStyleADD{Psalm} by David.}', '\\BibleParagraphStyleQ'] )
        self.assertIn( '\\verseNumber{3a}Third \\BibleCharacterStyleWJ{unclosed}', self.texLines ) # Closed at the end of the line

    def test_escapesAndNotes(self) -> None:
        self.assertIn( '\\verseNumber{2}' + 'Costs 5\\% \\& \\$3 \\#1 a\\_b \\{x\\}'
                    + '\\BibleFootnote{\\BibleFootnoteAnchor{3:2 }\\BibleCharacterStyleKW{Key:} A \\BibleCharacterStyleBD{bold} note.}'
                    + '\\BibleCrossReference{\\BibleCrossReferenceAnchor{3:2 }Gen 1:1.}', self.texLines )

    def test_paragraphs(self) -> None:
        self.assertIn( '\\BibleSectionHeading{A \\BibleCharacterStyleBD{heading}}', self.texLines )
        self.assertIn( '\\addcontentsline{toc}{section}{A heading}', self.texLines )
        self.assertIn( '\\verseNumber{3a}', ''.join( self.texLines ) ) # The published verse number
        self.assertIn( 'Day \\BibleTableCellSeparator Count', self.texLines )
        self.assertIn( '\\BibleBlankLine', self.texLines )
        self.assertIn( '\\verseNumber{4}custom \\BibleFigure{A caption} end.', ''.join( self.texLines ) )
        self.assertLess( self.texLines.index( '\\BibleTitlePageEnd' ), self.texLines.index( '\\BibleText' ) )
        self.assertLess( self.texLines.index( '\\BibleTextEnd' ), self.texLines.index( '\\BibleBookEnd' ) )

    def test_warnings(self) -> None:
        self.assertEqual( [line for line in self.logOutput if 'know how to encode' in line or 'lost text' in line], [] )
        self.assertTrue( any( "Unhandled markers were {'zz'}" in line for line in self.logOutput ) ) # Only reported once

    @unittest.skipUnless( shutil.which( 'xelatex' ), "xelatex isn't installed" )
    def test_xelatex(self) -> None:
        for style in ('Bible1','Bible2'):
            logText = self.outputFolder.joinpath( f'00-PSA_BOS-BibleWriter.{style}.log' ).read_text( encoding='utf-8', errors='replace' )
            self.assertNotIn( '\n! ', logText, f"xelatex errors with {style}.cls" )
            self.assertTrue( self.outputFolder.joinpath( f'00-PSA_BOS-BibleWriter.{style}.pdf' ).is_file() )
# end of TeXExportTestCase


if __name__ == '__main__':
    unittest.main()
