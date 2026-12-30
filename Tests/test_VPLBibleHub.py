"""
Tests for loading verse-per-line files from BibleHub.com (vplType 6 in Formats/VPLBible.py), e.g., BLB and SLT.
"""
import shutil
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.VPLBible import VPLBible, VPLBibleFileCheck
from BibleOrgSys.UnknownBible import UnknownBible


NT_ONLY_TEXT = 'The Holy Bible, Test Literal Bible, Copyright 2022. Licence: http://example.com/licence.htm\t\n' \
    'This is a draft version.\t\nVerse\tTest Literal Bible\n' \
    'Genesis 1:1\t\nGenesis 1:2\t\nMalachi 1:1\t\n' \
    'Matthew 1:1\t<i>The</i> book of <i>the</i> genealogy\nMatthew 1:2\t\nMatthew 1:3\tThird verse\n' \
    '1 John 1:1\tThat which was from <i>the</i> beginning\n'
WHOLE_TEXT = '\ufeffSLT\nSmith\'s Literal Translation\nGenesis 1:1\tIn the beginning\nGenesis 1:2\tAnd the earth\nExodus 1:1\tAnd these\n'


class VPLBibleHubTestCase(unittest.TestCase):

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_VPLBibleHub', '0.1' )
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.addCleanup( shutil.rmtree, self.tempFolder )

    def makeFile(self, text:str, subfolder:str='') -> None:
        self.tempFolder.joinpath( subfolder ).mkdir( exist_ok=True )
        self.tempFolder.joinpath( subfolder, 'test.modified.txt' ).write_text( text, encoding='utf-8' )

    def getLines(self, bible, BBB:str) -> list[tuple[str,str]]:
        return [(entry.getMarker(),entry.getOriginalText()) for entry in bible.books[BBB]._processedLines]

    def test_unknownBibleFindsThem(self) -> None:
        for text, books in ( (NT_ONLY_TEXT,['MAT','JN1']), (WHOLE_TEXT,['GEN','EXO']) ):
            with self.subTest( books=books ):
                self.makeFile( text )
                bible = UnknownBible( str(self.tempFolder) ).search( autoLoadAlways=True, autoLoadBooks=True )
                self.assertIsInstance( bible, VPLBible )
                self.assertEqual( list( bible.books ), books ) # Without the books that don't have any text

    def test_fileCheckOneLevelDown(self) -> None:
        self.makeFile( NT_ONLY_TEXT, 'BLB' )
        self.assertEqual( VPLBibleFileCheck( str(self.tempFolder) ), 1 )

    def test_addedWordsAndEmptyVerses(self) -> None:
        self.makeFile( NT_ONLY_TEXT )
        bible = VPLBibleFileCheck( str(self.tempFolder), autoLoadBooks=True )
        lines = self.getLines( bible, 'MAT' )
        self.assertIn( ('v~','\\add The\\add* book of \\add the\\add* genealogy'), lines )
        self.assertIn( ('v','2'), lines ) # An empty verse is kept if the book has other text
        self.assertIn( ('v~','That which was from \\add the\\add* beginning'), self.getLines( bible, 'JN1' ) )

    def test_namesAndInformation(self) -> None:
        self.makeFile( NT_ONLY_TEXT )
        bible = VPLBibleFileCheck( str(self.tempFolder), autoLoadBooks=True )
        lines = self.getLines( bible, 'JN1' )
        self.assertIn( ('id','1JN'), lines )
        for marker in ('h','toc1','mt1'): self.assertIn( (marker,'1 John'), lines )
        self.assertEqual( bible.workName, 'Test Literal Bible' )
        self.assertEqual( bible.suppliedMetadata['VPL']['INFORMATION'],
            'The Holy Bible, Test Literal Bible, Copyright 2022. Licence: http://example.com/licence.htm\nThis is a draft version.' )
# end of VPLBibleHubTestCase class


if __name__ == '__main__':
    unittest.main()
