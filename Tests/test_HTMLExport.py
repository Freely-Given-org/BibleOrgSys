"""
Tests for the character markers in the HTML5 (Rust) and BibleDoor (Python) exports in Formats/HTML5Bible.py and Formats/BibleDoorBible.py.
"""
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.BibleDoorBible import createBibleDoorCHTMLFiles
from BibleOrgSys.Formats.HTML5Bible import formatHTMLVerseText
from BibleOrgSys.Formats.USFMBible import USFMBible


SOURCE_USFM = '\\id GEN\n\\mt1 Genesis\n\\c 3\n\\s1 The \\em fall\\em*\n\\p\n' \
    '\\v 15 Enmity; \\em he\\em* will crush your head. \\wj Not \\+em this\\+em* \\+no one\\+no*\\wj*\n' \
    '\\v 16 \\vp 16a\\vp* \\pn Eve\\pn* went to \\png Eden\\png* on the \\ord 1st\\ord* day. \\zz Custom\\zz* end.\n' \
    '\\tr \\th1 Day \\thr2 Count\n\\tr \\tc1 One \\tcr2 \\em 1\\em*\n'


class HTMLExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_HTMLExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '01GENTEST.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_formatHTMLVerseText(self) -> None:
        with self.assertLogs( 'HTML5Bible', level='WARNING' ) as logContext:
            html = formatHTMLVerseText( 'GEN', '3', '15', 'A \\em he\\em* B \\+no one\\+no* C \\vp 15a\\vp*D \\zz E\\zz* \\qac F\\qac*', [], {} )
        self.assertEqual( html, 'A <span class="emphasis">he</span> B <span class="normal">one</span> C D E <span class="acrosticCharacter">F</span>' )
        self.assertEqual( len(logContext.output), 1 )
        self.assertIn( "Ignored unexpected '\\zz' marker at GEN 3:15", logContext.output[0] ) # Only the unknown marker

    def test_HTML5(self) -> None:
        outputFolder = self.tempFolder.joinpath( 'html' )
        self.assertTrue( self.bible.toHTML5( outputFolder ) )
        html = next( outputFolder.joinpath( 'Website' ).glob( '*GEN.html' ) ).read_text( encoding='utf-8' )
        self.assertNotIn( '\\', html )
        for expected in ( '<span class="emphasis">fall</span>', '<span class="emphasis">he</span>', '<span class="emphasis">this</span>',
                          '<span class="normal">one</span>', '<span class="properName">Eve</span>',
                          '<span class="geographicName">Eden</span>', '<span class="ordinal">1st</span>', 'Custom end.' ):
            self.assertIn( expected, html )
        self.assertIn( '<span class="verseNumber">16a</span>', html ) # The published verse number is shown instead of the verse number
        self.assertEqual( html.count( '16a' ), 1 ) # and isn't repeated in the text
        # Table rows
        compactHTML = ''.join( line.strip() for line in html.split('\n') )
        self.assertIn( '<table><tr><th>Day</th><th class="tableCellRight">Count</th></tr>'
                       '<tr><td>One</td><td class="tableCellRight"><span class="emphasis">1</span></td></tr></table>', compactHTML )

    def test_HTML5Links(self) -> None:
        sourceFolder = self.tempFolder.joinpath( 'linkSource' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '01GENTEST.SFM' ).write_text( '\\id GEN\n\\mt1 Genesis\n\\ip Intro: see \\jmp Selah|link-href="https://a.org/Selah"\\jmp* for more.\n'
            '\\io1 Outline \\jmp part|link-href="https://a.org/io"\\jmp* 1:1\n\\c 1\n\\ms1 Major \\em one\\em*\n\\sp The \\nd Lord\\nd*\n\\p\n'
            '\\v 1 One\\f + \\fr 1:1 \\ft See \\jmp the "best" notes|link-href="http://b.org/?x=1&y=2"\\jmp*.\\f* two \\jmp bad|link-href="javascript:alert(1)"\\jmp* three\\f + \\ft Last\\f* end.\n',
            encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        outputFolder = self.tempFolder.joinpath( 'linkHTML' )
        self.assertTrue( bible.toHTML5( outputFolder ) )
        html = next( outputFolder.joinpath( 'Website' ).glob( '*GEN.html' ) ).read_text( encoding='utf-8' )
        for expected in ( 'Intro: see <a class="link" href="https://a.org/Selah">Selah</a> for more.', 'Outline <span class="link">part</span> <a class="CVReference" href="#C1V1">1:1</a>',
                          'Major <span class="emphasis">one</span>', 'The <span class="divineName">Lord</span>',
                          'title="See the &quot;best&quot; notes."', 'See <a class="link" href="http://b.org/?x=1&amp;y=2">the &quot;best&quot; notes</a>.',
                          'two <span class="link">bad</span> three<a class="footnoteLinkSymbol"' ): # The second note is still in the right place
            self.assertIn( expected, html )
        for unexpected in ( 'link-href', 'javascript', '\\', '\x1c', '\x1d', '\x1f' ): self.assertNotIn( unexpected, html )

    def test_HTML5TableWithVerse(self) -> None:
        sourceFolder = self.tempFolder.joinpath( 'tableSource' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '04NUMTEST.SFM' ).write_text( '\\id NUM\n\\c 7\n\\p\n\\v 1 Intro.\n\\tr \\th1 Day \\thr2 Count\n'
                    '\\tr \\tc1 \\v 2 One \\tcr2 \\em 1\\em*\\f + \\ft Note.\\f*\n\\p\n\\v 3 After.\n', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        outputFolder = self.tempFolder.joinpath( 'tableHTML' )
        self.assertTrue( bible.toHTML5( outputFolder ) )
        html = next( outputFolder.joinpath( 'Website' ).glob( '*NUM.html' ) ).read_text( encoding='utf-8' )
        compactHTML = ''.join( line.strip() for line in html.split('\n') )
        # The verse inside the table row stays in its cell, and the paragraph after the table is outside it
        self.assertIn( '<tr><td><span class="verse" id="C7V2">', compactHTML )
        self.assertIn( 'One</span></td><td class="tableCellRight"><span class="emphasis">1</span><a class="footnoteLinkSymbol"', compactHTML )
        self.assertIn( '</td></tr></table><p class="proseParagraph"><span class="verse" id="C7V3">', compactHTML )

    def test_HTML5Nesting(self) -> None:
        """
        Check that the elements in the HTML5 export are always properly closed and nested.
        """
        sourceFolder = self.tempFolder.joinpath( 'nestingSource' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '18JOBTEST.SFM' ).write_text( '\\id JOB\n\\mt1 Job\n\\is1 Introduction\n\\ip Some introduction.\n'
                    '\\ili1 First item\n\\ili1 Second item\n\\ip More introduction.\n\\ib\n\\ie\n'
                    '\\c 3\n\\s1 Heading\n\\p\n\\v 1 Prose \\pro pronunciation\\pr* text.\n\\sp Job\n\\v 2 Job answered:\n'
                    '\\li1\n\\v 3 A list item.\n\\li2\n\\v 4 A second level item.\n\\d A title\n\\v 5 After the title.\n'
                    '\\q1\n\\v 6 Poetry \\wj unclosed\n\\b\n\\mte1 The end\n', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        outputFolder = self.tempFolder.joinpath( 'nestingHTML' )
        self.assertTrue( bible.toHTML5( outputFolder ) )
        html = next( outputFolder.joinpath( 'Website' ).glob( '*JOB.html' ) ).read_text( encoding='utf-8' )

        from html.parser import HTMLParser
        VOID_ELEMENTS = ('meta','link','img','br','hr')
        openElements, problems = [], []
        class NestingChecker( HTMLParser ):
            def handle_starttag( self, tag, attrs ):
                if tag == 'p' and 'p' in openElements: problems.append( f"<p> inside <p> at {self.getpos()}" )
                if tag not in VOID_ELEMENTS: openElements.append( tag )
            def handle_endtag( self, tag ):
                if openElements and openElements[-1] == tag: openElements.pop()
                else: problems.append( f"</{tag}> at {self.getpos()} with {openElements[-3:]} open" )
        NestingChecker().feed( html )
        self.assertEqual( problems, [] )
        self.assertEqual( openElements, [] )
        self.assertIn( 'Prose <span class="pronunciation">pronunciation text.</span>', html ) # Closed at the end of the verse

    def test_BibleDoor(self) -> None:
        outputFolder = self.tempFolder.joinpath( 'bd' )
        createBibleDoorCHTMLFiles( self.bible, outputFolder )
        chtml = outputFolder.joinpath( 'BySection.1.CHTML', 'BDBook.GEN.1.chtml' ).read_text( encoding='utf-8' )
        self.assertNotIn( '\\', chtml )
        self.assertIn( 'emphasis', chtml )
        self.assertNotIn( '<tc>', chtml ) # Table cells
        self.assertIn( 'Day</th>', chtml )
        self.assertIn( 'Count</th>', chtml )
        self.assertIn( 'One</td>', chtml )
# end of HTMLExportTestCase


if __name__ == '__main__':
    unittest.main()
