"""
Tests for alternate chapter numbers (\\ca) like those in the UHB (unfoldingWord® Hebrew Bible) JOL:
    - a \\ca that's not after a \\c halts loading in strict mode (but just gives an error otherwise)
    - the plain text export shows alternate chapter and verse numbers in brackets
        rather than running them into the text or into the chapter number (both the Rust and the Python exporters)
"""
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible
import bible_organisational_system


USFM_TEXT = '''\\id JOL Test
\\usfm 3.0
\\h Joel
\\mt Joel
\\c 2
\\p
\\v 27 You will know that I am the Lord.
\\ca 3\\ca*
\\p
\\v 28 \\va 3:1\\va* And afterward
\\c 3
\\ca 4\\ca*
\\p
\\v 1 \\va 4:1\\va* For behold
'''


class AlternateChapterNumbersTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_AlternateChapterNumbers', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        cls.tempFolder = Path( tempfile.mkdtemp() )
        cls.tempFolder.joinpath( '29-JOL.usfm' ).write_text( USFM_TEXT, encoding='utf-8' )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def loadBible( self ) -> USFMBible:
        bible = USFMBible( self.tempFolder, givenAbbreviation='TST' )
        bible.preload()
        bible.loadBook( 'JOL' )
        return bible

    def test_misplacedCAHaltsLoadingInStrictMode( self ) -> None:
        savedFlag = BibleOrgSysGlobals.strictCheckingFlag
        BibleOrgSysGlobals.strictCheckingFlag = True
        try:
            with self.assertRaises( ValueError ) as context: self.loadBible()
        finally: BibleOrgSysGlobals.strictCheckingFlag = savedFlag
        self.assertIn( 'JOL 2:27', str(context.exception) )

    def test_misplacedCALoadsInNormalMode( self ) -> None:
        savedFlag = BibleOrgSysGlobals.strictCheckingFlag
        BibleOrgSysGlobals.strictCheckingFlag = False
        try: bible = self.loadBible()
        finally: BibleOrgSysGlobals.strictCheckingFlag = savedFlag
        self.assertIn( 'JOL', bible.books )

    def test_plainTextShowsAlternateNumbersInBrackets( self ) -> None:
        savedFlag = BibleOrgSysGlobals.strictCheckingFlag
        BibleOrgSysGlobals.strictCheckingFlag = False
        try: bible = self.loadBible()
        finally: BibleOrgSysGlobals.strictCheckingFlag = savedFlag
        for useRust in (True, False):
            with self.subTest( useRust=useRust ):
                outputFolder = self.tempFolder.joinpath( f'Text_{useRust}' )
                if useRust: bible.toText( outputFolder )
                else: # Make toText use its Python code
                    savedExport = bible_organisational_system.exportToText
                    del bible_organisational_system.exportToText
                    try: bible.toText( outputFolder )
                    finally: bible_organisational_system.exportToText = savedExport
                text = outputFolder.joinpath( 'BOS-BibleWriter-JOL.txt' ).read_text( encoding='utf-8-sig' )
                self.assertIn( 'I am the Lord. (3)\n28 (3:1) And afterward', text )
                self.assertIn( 'Chapter 3 (4)\n1 (4:1) For behold', text )
# end of AlternateChapterNumbersTestCase class


if __name__ == '__main__':
    unittest.main()
