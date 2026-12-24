"""
Tests for the BibleDoor text export (createBibleDoorTextFiles in Formats/BibleDoorBible.py).
"""
import unittest
import json
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.BibleDoorBible import createBibleDoorTextFiles
from BibleOrgSys.Formats.USFMBible import USFMBible


# A chapter zero (with verses) and section headings
SOURCE_USFM = '\\id REV\n\\mt1 Revelation\n\\c 0\n\\p\n\\v 1 Chapter zero.\n\\v 2 More of it.\n' \
    '\\c 1\n\\s1 First heading\n\\p\n\\v 1 Chapter one.\n\\s1 Second heading\n\\p\n\\v 2 Next section.\n'


class BibleDoorTextExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_BibleDoorExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '67REVTEST.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()
        cls.outputFolder = cls.tempFolder.joinpath( 'out' )
        # Called directly, so without the discovery that toBibleDoor does first
        cls.result = createBibleDoorTextFiles( cls.bible, cls.outputFolder )
        textFolder = cls.outputFolder.joinpath( 'ByBook.1.BDTXT' )
        cls.text = textFolder.joinpath( 'REV.1.bd.txt' ).read_text( encoding='utf-8' )
        cls.index = json.loads( textFolder.joinpath( 'REV.1.bd.idx' ).read_text( encoding='utf-8' ) )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_chapterZero(self) -> None:
        self.assertTrue( self.result )
        self.assertIn( '{c0}{v1}Chapter zero.{v2}More of it.', self.text )
        # The introduction, chapter zero, and each section heading start a new section
        self.assertEqual( [entry[:2] for entry in self.index], [[-1,1], [0,1], [1,1], [1,2]] )
        for startC,startV,offset,length,*_ in self.index:
            sectionText = self.text[offset:offset+length]
            if startC == 0: self.assertTrue( sectionText.startswith( 'p={c0}{v1}Chapter zero.' ) )
            if (startC,startV) == (1,2): self.assertTrue( sectionText.startswith( 's1=Second heading' ) )
# end of BibleDoorTextExportTestCase


if __name__ == '__main__':
    unittest.main()
