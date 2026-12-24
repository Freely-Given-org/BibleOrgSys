"""
Tests that the BibleWriter exports cope with a pre-chapter marker (like \\iex)
    following a verse range (like \\v 38-39), as in the PEV Romans 8.
"""
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Internals.InlineMarkup import advancePrechapterV
from BibleOrgSys.Formats.USFMBible import USFMBible


SOURCE_USFM = '\\id ROM\n\\c 8\n\\p\n' \
    '\\v 37 Before the range.\n' \
    '\\v 38-39 Inside the range.\n' \
    '\\iex (The next part has not been translated yet.)\n' \
    '\\c 9\n\\p\n\\v 1 After the gap.\n'


class VerseRangeThenPrechapterMarkerTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_VerseRangeThenPrechapterMarker', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '45ROMTEST.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_advancePrechapterV(self) -> None:
        self.assertEqual( advancePrechapterV( '0' ), '1' )
        self.assertEqual( advancePrechapterV( '9' ), '10' )
        self.assertEqual( advancePrechapterV( '38-39' ), '38-39' )

    def checkExport( self, exportName:str, expectedTexts=('Inside the range.', 'has not been translated yet', 'After the gap.') ) -> str:
        outputFolder = self.tempFolder.joinpath( exportName )
        result = getattr( self.bible, exportName )( outputFolder )
        if exportName=='toUSFXXML' and shutil.which( 'xmllint' ): self.assertEqual( result[0], 0, result ) # The validation return code
        else: self.assertTrue( result[0] if isinstance(result,tuple) else result, exportName )
        allText = ''
        for filepath in outputFolder.rglob('*'):
            if filepath.is_file():
                try: allText += filepath.read_text( encoding='utf-8' )
                except UnicodeDecodeError: pass # e.g., compressed files
        for expected in expectedTexts:
            self.assertIn( expected, allText, exportName )
        return allText

    def test_USX(self) -> None: self.checkExport( 'toUSX2XML' )
    def test_USFX(self) -> None: self.checkExport( 'toUSFXXML' )
    def test_PseudoUSFM(self) -> None: self.checkExport( 'toPseudoUSFM' )
    def test_Markdown(self) -> None: self.checkExport( 'toMarkdown' )
    def test_SwordSearcher(self) -> None: # Only has verses, so no \\iex
        self.checkExport( 'toSwordSearcher', ('Inside the range.', 'After the gap.') )


if __name__ == '__main__':
    unittest.main()
