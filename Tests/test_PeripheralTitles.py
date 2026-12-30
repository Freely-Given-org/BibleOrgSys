"""
Tests that the titles of peripheral divisions, e.g., \\periph Preface, are exported.
"""
import html
import re
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible


SOURCE_USFM = '\\id FRT\n\\h Front\n\\periph Title Page|id="title"\n\\mt1 My Bible\n\\p Words.\n\\periph Preface & more|id="preface"\n\\s1 Heading\n\\p Some text.\n'


class PeripheralTitlesTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_PeripheralTitles', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( 'FRTTEST.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_HTML5(self) -> None:
        self.bible.toHTML5( self.tempFolder.joinpath( 'html' ) )
        htmlText = next( self.tempFolder.joinpath( 'html' ).rglob( '*FRT*.html' ) ).read_text( encoding='utf-8' )
        self.assertEqual( [html.unescape( title ) for title in re.findall( r'<h2 class="peripheralContent">([^<]*)</h2>', htmlText )], ['Title Page','Preface & more'] )

    def test_markdown(self) -> None:
        for forObsidian in (False, True):
            with self.subTest( forObsidian=forObsidian ):
                outputFolder = self.tempFolder.joinpath( f'md{forObsidian}' )
                self.assertTrue( self.bible.toMarkdown( outputFolder, forObsidian=forObsidian ) )
                lines = '\n'.join( filepath.read_text( encoding='utf-8' ) for filepath in outputFolder.rglob( '*.md' ) ).splitlines()
                self.assertIn( '## Title Page', lines )
                self.assertIn( '## Preface & more', lines )

    def test_TeX(self) -> None:
        with self.assertNoLogs( 'TeXBible', level='WARNING' ):
            self.bible.toTeX( str( self.tempFolder.joinpath( 'tex' ) ) )
        tex = self.tempFolder.joinpath( 'tex', '00-FRT_BOS-BibleWriter.tex' ).read_text( encoding='utf-8' )
        self.assertRegex( tex, r'\\BibleTitlePage\n\n\\BibleMainSectionHeading\{Title Page\}\n[^\n]*\n\\BibleMainTitle\{My Bible\}' ) # on the same page
        self.assertIn( '\\BibleMainSectionHeading{Preface \\& more}', tex )
        self.assertEqual( tex.count( '\\BibleTitlePage\n' ), 1 )
        self.assertEqual( tex.count( '\\BibleTitlePageEnd\n' ), 1 )
# end of PeripheralTitlesTestCase


if __name__ == '__main__':
    unittest.main()
