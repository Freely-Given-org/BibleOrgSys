"""
Tests for the footnote content markers in the USX and USFX exports (in Formats/USXXMLBible.py and Formats/USFXXMLBible.py).
"""
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible


SOURCE_USFM = '\\id KI1\n\\c 14\n\\p\n' \
    '\\v 26 He took everything.\\f + \\fr 14:26 \\fl Gr. \\ft arms. \\fw word \\fdc extra \\fm a\\fm*\\f*\n' \
    '\\v 27 So he made shields.\\f + \\fr 14:27 \\ft First.\\fp Second paragraph.\\f*\n'


class USXUSFXFootnotesTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_USXUSFXFootnotes', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '11KI1TEST.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def checkFootnoteMarkers(self, xml:str) -> None:
        for marker in ('fr','fl','ft','fw','fdc','fm','fp'):
            self.assertIn( f'<char style="{marker}"', xml )
        self.assertIn( '<char style="fl" closed="false">Gr. </char>', xml )
        self.assertNotIn( '\\', xml )

    def test_USX(self) -> None:
        outputFolder = self.tempFolder.joinpath( 'usx' )
        with self.assertNoLogs( 'BibleWriter', level='CRITICAL' ):
            self.bible.toUSX2XML( outputFolder )
        xml = next( outputFolder.glob( '**/*.usx' ) ).read_text( encoding='utf-8' )
        self.checkFootnoteMarkers( xml )

    def test_USFX(self) -> None:
        outputFolder = self.tempFolder.joinpath( 'usfx' )
        with self.assertNoLogs( 'BibleWriter', level='CRITICAL' ):
            self.bible.toUSFXXML( outputFolder )
        xml = next( outputFolder.glob( '**/*.xml' ) ).read_text( encoding='utf-8' )
        for expected in ('<f caller="+"><fr>14:26 </fr><fl>Gr. </fl><ft>arms. </ft>','<cs sfm="fw">word </cs>','<fdc>','<fm>','<fp>'):
            self.assertIn( expected, xml )
        self.assertNotIn( '\\', xml )


if __name__ == '__main__':
    unittest.main()
