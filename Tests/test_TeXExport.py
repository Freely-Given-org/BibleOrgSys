"""
Tests for the TeX export (toTeX in BibleWriter.py and Formats/TeXBible.py).
"""
import unittest
from unittest.mock import patch
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats import TeXBible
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
        with cls().assertNoLogs( 'TeXBible', level='WARNING' if shutil.which( 'xelatex' ) else 'ERROR' ): # Custom markers, e.g., \\zz, don't need a warning
            cls.result = bible.toTeX( str(cls.outputFolder) )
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
        self.assertIn( '\\verseNumber{2}' + 'Costs 5\\% \\& \\$3 \\#1 a\\_\\BibleWordBreak{}b \\{x\\}'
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

    def test_wordBreaksAndHeaders(self) -> None:
        self.assertNotIn( '\x1e', ''.join( self.texLines ) ) # Our placeholder
        for style in ('Bible1','Bible2'): # The class files have to define everything that we use
            classText = Path( BibleOrgSysGlobals.__file__ ).parent.parent.joinpath( f'ControlFiles/{style}.cls' ).read_text( encoding='utf-8' )
            for command in ('BibleWordBreak','BibleSyllableBreak','BibleTryScriptFont','BibleScriptText','BibleRTLScriptText','BibleSymbolText','BibleLineBreakLocale','BibleBookName'):
                self.assertRegex( classText, r'\\(newcommand|DeclareRobustCommand)\{\\'+command+r'\}', f"{command} in {style}" )

    def test_otherScripts(self) -> None:
        """ The main font only has Latin (and similar) characters. """
        sourceFolder = self.tempFolder.joinpath( 'scripts' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '08RUTTEST.SFM' ).write_text( '\\id RUT\n\\h Ruth\n\\mt1 रूत\n\\c 1\n\\p\n\\v 1 न्यायियों के दिनों में ◘ தமிழ் end.\n', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='SCR' )
        bible.load()
        outputFolder = self.tempFolder.joinpath( 'scriptsOut' )
        self.assertTrue( bible.toTeX( str(outputFolder) ) )
        texts = [path.read_text( encoding='utf-8' ) for path in outputFolder.glob( '*RUT*.tex' )]
        self.assertTrue( texts )
        for text in texts:
            self.assertRegex( text, r'\\BibleTryScriptFont.*Deva' )
            self.assertRegex( text, r'\\BibleTryScriptFont.*Tam' )
            self.assertNotRegex( text, r'\\BibleTryScriptFont.*Thai' ) # We only want the ones that are used
            self.assertIn( '\\BibleSymbolText', text )
        if shutil.which( 'xelatex' ):
            for logFilepath in outputFolder.glob( '*RUT*.log' ):
                self.assertNotIn( '\n! ', logFilepath.read_text( encoding='utf-8', errors='replace' ) )

    def exportText( self, name:str, USFMText:str ) -> tuple[Path,str]:
        """ Returns the output folder and the TeX code of the (only) book """
        sourceFolder = self.tempFolder.joinpath( name )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '08RUTTEST.SFM' ).write_text( USFMText, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation=name )
        bible.load()
        outputFolder = self.tempFolder.joinpath( f'{name}Out' )
        self.assertTrue( bible.toTeX( str(outputFolder) ) )
        return outputFolder, next( outputFolder.glob( '*RUT*.tex' ) ).read_text( encoding='utf-8' )

    def test_rightToLeft(self) -> None:
        outputFolder, text = self.exportText( 'RTL', '\\id RUT\n\\h Ruth\n\\mt1 רות\n\\c 1\n\\s1 כותרת\n\\p\n\\v 1 ויהי (בימי) some words here שפט השפטים\\f + \\ft See (this) word: ויהי.\\f* ויהי.\n' )
        self.assertIn( '\\BibleRightToLeft\n', text )
        self.assertIn( '\\renewcommand{\\BibleHeaderDirection}{L}', text ) # The book name is in English
        self.assertIn( '\\BibleHebrewText{ויהי} )\\BibleHebrewText{בימי}( \\BibleLTRText{some words here} ', text ) # XeTeX doesn't mirror the brackets
        self.assertIn( '\\BibleFootnote{\\BibleLTRText{See (this) word: \\BibleHebrewText{ויהי}.}}', text )
        for logFilepath in outputFolder.glob( '*.log' ): self.assertNotIn( '\n! ', logFilepath.read_text( encoding='utf-8', errors='replace' ) )
        self.assertNotIn( '\\BibleRightToLeft', '\n'.join( self.texLines ) )

    def test_contents(self) -> None:
        """ We need headings before we can have a table of contents, and the page numbers have to be right """
        _outputFolder, text = self.exportText( 'NoHeadings', '\\id RUT\n\\h Ruth\n\\mt1 Ruth\n\\c 1\n\\p\n\\v 1 Some text.\n' )
        self.assertNotIn( 'BibleBookTableOfContents', text )
        chapters = ''.join( f'\\c {C}\n\\s1 Heading {C}\n\\p\n' + ''.join( f'\\v {V} {"Some more words. "*20}\n' for V in range( 1, 30 ) ) for C in range( 1, 5 ) )
        outputFolder, text = self.exportText( 'Headings', f'\\id RUT\n\\h Ruth\n\\mt1 Ruth\n{chapters}' )
        self.assertIn( '\\BibleBookTableOfContents\n', text )
        self.assertFalse( list( outputFolder.glob( '*.toc' ) ) + list( outputFolder.glob( '*.aux' ) ) )
        if not shutil.which( 'xelatex' ) or not shutil.which( 'pdftotext' ): return
        for style in ('Bible1','Bible2'):
            pages = subprocess.run( ['pdftotext','-layout',str(next( outputFolder.glob( f'*RUT*.{style}.pdf' ) )),'-'], stdout=subprocess.PIPE, text=True, check=True ).stdout.split( '\f' )
            contents = re.findall( r'Heading (\d) [. ]+ (\d+)', next( page for page in pages if 'Contents' in page ) )
            self.assertEqual( [C for C,_pageNumber in contents], ['1','2','3','4'], style )
            for C,pageNumber in contents:
                headingPage = next( page for page in pages if re.search( rf'Heading {C}(?! [. ]*\.)', page ) and 'Contents' not in page )
                self.assertIn( pageNumber, headingPage.lstrip().split( '\n' )[0].split(), f"{style} heading {C}" ) # At the top of the page

    @unittest.skipUnless( shutil.which( 'xelatex' ), "xelatex isn't installed" )
    def test_timeout(self) -> None:
        with patch.object( TeXBible, 'TEX_BOOK_TIMEOUT_SECONDS', 0.01 ), self.assertLogs( 'TeXBible', level='ERROR' ) as logs:
            self.exportText( 'Timeout', '\\id RUT\n\\h Ruth\n\\mt1 Ruth\n\\c 1\n\\p\n\\v 1 Some text.\n' )
        self.assertIn( "Couldn't make the Bible1 PDF for RUT (xelatex timed out", '\n'.join( logs.output ) )

    @unittest.skipUnless( shutil.which( 'xelatex' ), "xelatex isn't installed" )
    def test_xelatex(self) -> None:
        for style in ('Bible1','Bible2'):
            logText = self.outputFolder.joinpath( f'00-PSA_BOS-BibleWriter.{style}.log' ).read_text( encoding='utf-8', errors='replace' )
            self.assertNotIn( '\n! ', logText, f"xelatex errors with {style}.cls" )
            self.assertTrue( self.outputFolder.joinpath( f'00-PSA_BOS-BibleWriter.{style}.pdf' ).is_file() )
# end of TeXExportTestCase


if __name__ == '__main__':
    unittest.main()
