"""
Tests for the character markers in the HTML5 (Rust) and BibleDoor (Python) exports in BibleWriter.py.
"""
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleWriter import BibleWriter
from BibleOrgSys.Formats.USFMBible import USFMBible


SOURCE_USFM = '\\id GEN\n\\mt1 Genesis\n\\c 3\n\\s1 The \\em fall\\em*\n\\p\n' \
    '\\v 15 Enmity; \\em he\\em* will crush your head. \\wj Not \\+em this\\+em* \\+no one\\+no*\\wj*\n' \
    '\\v 16 \\vp 16a\\vp* \\pn Eve\\pn* went to \\png Eden\\png* on the \\ord 1st\\ord* day. \\zz Custom\\zz* end.\n' \
    '\\tr \\th1 Day \\thr2 Count\n\\tr \\tc1 One \\tcr2 \\em 1\\em*\n'

formatHTMLVerseText = BibleWriter._BibleWriter__formatHTMLVerseText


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
        with self.assertLogs( 'BibleWriter', level='WARNING' ) as logContext:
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
        self.assertNotIn( '16a', html ) # The published verse number isn't repeated in the text

    def test_BibleDoor(self) -> None:
        outputFolder = self.tempFolder.joinpath( 'bd' )
        self.bible._toBibleDoorJSONCHTML( outputFolder )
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
