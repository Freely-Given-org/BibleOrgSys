"""
Tests for the SoftProjector .spb export (toSPB in BibleWriter.py and Formats/SoftProjectorBible.py)
    and for reading it back in with VPLBible.
"""
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.VPLBible import VPLBibleFileCheck
from BibleOrgSys.UnknownBible import UnknownBible


SOURCE_PSA_USFM = '\\id PSA\n\\c 3\n\\d A Psalm.\n\\p\n' \
    '\\v 1 Yahweh, how my \\w adversaries|strong="H6862"\\w* have increased!\n' \
    '\\v 2 Many \\add are\\add* saying.\n'
SOURCE_MAT_USFM = '\\id MAT\n\\c 3\n\\p\n' \
    '\\v 15 But Jesus said, \\wj Allow \\+add it\\+add* now.\\wj* Then he allowed him.\n'


class SPBExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_SPBExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( SOURCE_PSA_USFM, encoding='utf-8' )
        sourceFolder.joinpath( '41MATTEST.SFM' ).write_text( SOURCE_MAT_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        bible.settingsDict['Copyright'] = 'Copyright line 1\nCopyright line 2'
        bible.settingsDict['RightToLeft'] = '1'
        cls.outputFolder = cls.tempFolder.joinpath( 'out' )
        cls.result = bible.toSPB( cls.outputFolder )
        cls.lines = cls.outputFolder.joinpath( 'TEST.spb' ).read_text( encoding='utf-8' ).splitlines()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_fileContents(self) -> None:
        self.assertTrue( self.result )
        self.assertEqual( self.lines, [
            '##spDataVersion:\t1',
            '##Title:\tTEST',
            '##Abbreviation:\tTEST',
            '##Information:\tCopyright line 1@%Copyright line 2',
            '##RightToLeft:\t1',
            '19\tPsalms\t3',
            '40\tMatthew\t3',
            '-----',
            'B019C003V001\t19\t3\t1\tYahweh, how my adversaries have increased!',
            'B019C003V002\t19\t3\t2\tMany are saying.',
            'B040C003V015\t40\t3\t15\tBut Jesus said, Allow it now. Then he allowed him.',
            ] )

    def test_roundTrip(self) -> None:
        reloadedBible = VPLBibleFileCheck( self.outputFolder, autoLoadBooks=True )
        self.assertEqual( list( reloadedBible.books ), ['PSA','MAT'] )
        self.assertEqual( reloadedBible.getVerseText(('PSA','3','1','')),
                          'Yahweh, how my adversaries have increased!' )
        self.assertEqual( reloadedBible.getVerseText(('MAT','3','15','')),
                          'But Jesus said, Allow it now. Then he allowed him.' )
        self.assertEqual( reloadedBible.settingsDict['Copyright'],
                          'Copyright line 1\nCopyright line 2' )
        self.assertEqual( reloadedBible.settingsDict['RightToLeft'], '1' )

    def test_tablesAndOptionalLineBreaks(self) -> None:
        sourceFolder = self.tempFolder.joinpath( 'tableSource' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '15EZRTEST.SFM' ).write_text( '\\id EZR\n\\c 2\n\\p\n\\v 1 There, // were:\n'
                    '\\tr \\tc1 Parosh \\tcr2 2,172\n\\tr \\tc1\n\\v 2 Arah \\tcr2 775\n\\p\n\\v 3 After.\n', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TABLE' )
        bible.load()
        outputFolder = self.tempFolder.joinpath( 'tableOut' )
        self.assertTrue( bible.toSPB( outputFolder ) )
        lines = outputFolder.joinpath( 'TABLE.spb' ).read_text( encoding='utf-8' ).splitlines()
        self.assertEqual( [line.split( '\t' )[-1] for line in lines[-3:]], ['There, were: Parosh 2,172', 'Arah 775', 'After.'] )

    def test_unknownBibleDetection(self) -> None:
        unknownBible = UnknownBible( self.outputFolder )
        reloadedBible = unknownBible.search( strictCheck=True, autoLoadBooks=True )
        self.assertEqual( unknownBible.foundType, 'VPL Bible' )
        self.assertEqual( list( reloadedBible.books ), ['PSA','MAT'] )
# end of SPBExportTestCase


if __name__ == '__main__':
    unittest.main()
