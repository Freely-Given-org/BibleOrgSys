"""
Tests for the BibleDoor text export (createBibleDoorTextFiles in Formats/BibleDoorBible.py).
"""
import unittest
import json
import logging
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

    def test_introductionSections(self) -> None:
        """ Each section must have its own place in the index, or else apps can't go to it """
        sourceFolder = self.tempFolder.joinpath( 'introSource' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '107INTTEST.SFM' ).write_text( '\\id INT\n\\periph First Introduction\n\\mt1 First\n\\p Aaa.\n'
                '\\periph Second Introduction|id="intbible"\n\\s1 Second\n\\p Bbb.\n\\s1 Third\n\\p Ccc.\n\\periph Last Introduction\n\\mt1 Last\n\\p Ddd.\n', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        outputFolder = self.tempFolder.joinpath( 'introOut' )
        with self.assertNoLogs( level=logging.ERROR ): self.assertTrue( createBibleDoorTextFiles( bible, outputFolder ) )
        textFolder = outputFolder.joinpath( 'ByBook.1.BDTXT' )
        text = textFolder.joinpath( 'INT.1.bd.txt' ).read_text( encoding='utf-8' )
        index = json.loads( textFolder.joinpath( 'INT.1.bd.idx' ).read_text( encoding='utf-8' ) )
        self.assertEqual( [text[offset:offset+length] for _C,_V,offset,length,*_ in index],
                            ['ms1=First Introduction\nmt1=First\np=Aaa.', 'ms1=Second Introduction\ns1=Second\np=Bbb.', 's1=Third\np=Ccc.', 'ms1=Last Introduction\nmt1=Last\np=Ddd.'] )
        self.assertEqual( index[0][:2], [-1,1] )
        for entry,nextEntry in zip( index, index[1:] ):
            self.assertLessEqual( entry[1], entry[4] )
            self.assertLess( entry[4], nextEntry[1] ) # No overlaps
# end of BibleDoorTextExportTestCase


if __name__ == '__main__':
    unittest.main()
