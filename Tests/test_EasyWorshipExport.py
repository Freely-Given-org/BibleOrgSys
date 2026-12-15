"""
Tests for the EasyWorship Bible export (createEasyWorshipBible in Formats/EasyWorshipBible.py),
    and for loading EasyWorship Bible (.ewb) files (including the export) with EasyWorshipBible.

The format is described at https://github.com/ben221199/EasyWorship-Docs/blob/master/files/EWB.md
"""
import unittest
import shutil
import struct
import tempfile
import zlib
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.EasyWorshipBible import EasyWorshipBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from Tests.test_ZefaniaXMLExport import SAMPLE_USFM
from Tests.test_theWordExport import getEntries


def makeEWB( books:dict[int,str], language:bytes=b'', version:int=0, workName:str='ezFreeTEST', encoding:str='utf-8' ) -> bytes:
    """
    Make the bytes of a small (old format) EasyWorship Bible file
        with the given text for some book numbers (1-66), e.g., '1:1 In the beginning…\\r\\n\\r\\n'.
    """
    bookBlocks = []
    for bookNumber in range( 1, 66+1 ):
        textBytes = books.get( bookNumber, '1:1 -\r\n\r\n' ).encode( encoding )
        bookBlocks.append( zlib.compress( textBytes, 9 ) + b'QK\x03\x04' + struct.pack( '<I', len(textBytes) ) + b'\x08\x00' )
    nameBlock = zlib.compress( workName.encode( 'ascii' ), 9 ) + b'QK\x03\x04' + struct.pack( 'B', len(workName) ) + b'\x00'
    header = b'EasyWorship Bible Text\x1a\x02<\x00\x00\x00\xe0\x00\x00\x00' + language.ljust( 52, b'\x00' ) + struct.pack( '<I', version )
    bookAddress = len(header) + 224*66 + 4 + len(nameBlock) + 4
    bookTable = b''
    for bookBlock in bookBlocks:
        bookTable += b''.ljust( 51, b'\x00' ) + b'\x01\x01'.ljust( 157, b'\x00' ) + struct.pack( '<QQ', bookAddress, len(bookBlock) )
        bookAddress += len(bookBlock)
    nameOffset = len(header) + len(bookTable)
    return header + bookTable + struct.pack( '<I', len(workName)+18 ) + nameBlock + b'\x00\x00\x08\x00' \
            + b''.join( bookBlocks ) + struct.pack( '<Q', nameOffset ) + b'ezwBible'
# end of makeEWB


class EasyWorshipExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_EasyWorshipExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( SAMPLE_USFM, encoding='utf-8' )
        sourceFolder.joinpath( '44JHNTEST.SFM' ).write_text( '\\id JHN\n\\c 1\n\\p\n\\v 1 Au commencement était la Parole.\n', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        bible.settingsDict['Language'], bible.settingsDict['Version'] = 'English', '7'
        cls.result = bible.toEasyWorshipBible( cls.tempFolder.joinpath( 'out' ) )
        cls.filepath = cls.tempFolder.joinpath( 'out', 'test.ewb' )
        cls.fileBytes = cls.filepath.read_bytes()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_header(self) -> None:
        self.assertTrue( self.result )
        self.assertEqual( self.fileBytes[:32], b'EasyWorship Bible Text\x1a\x02<\x00\x00\x00\xe0\x00\x00\x00' )
        self.assertEqual( self.fileBytes[32:84], b'English'.ljust( 52, b'\x00' ) ) # The language (not the name)
        self.assertEqual( struct.unpack( '<I', self.fileBytes[84:88] )[0], 7 ) # The version
        self.assertEqual( self.fileBytes[-16:], struct.pack( '<Q', 14872 ) + b'ezwBible' ) # The offset of the work name block

    def test_loadBack(self) -> None:
        bible = EasyWorshipBible( str(self.filepath.parent), self.filepath.name )
        bible.load()
        self.assertEqual( (bible.getSetting('Language'), bible.getSetting('Version'), bible.getSetting('WorkName')), ('English', '7', 'ezFreeTEST') )
        self.assertEqual( [entry for entry in getEntries( bible, 'PSA' ) if entry[0] in ('c','v','v~')][:7], [('c','1'),
            ('v','1'), ('v~',"Blessed is the man who doesn't walk in the counsel of the wicked, nor stand on the path of sinners,"), # Both lines of verse 1 (and curly quotes become straight ones)
            ('v','2'), ('v~',"but his delight is in Yahweh's law."),
            ('v','3'), ('v~','(3-4) He will be like a tree < planted > by the streams.')] ) # The bridged text is copied into each verse
        self.assertEqual( [entry for entry in getEntries( bible, 'JHN' ) if entry[0] in ('c','v','v~')],
                            [('c','1'), ('v','1'), ('v~','Au commencement était la Parole.')] ) # The length (in the file) is in bytes, not characters


class EasyWorshipReaderTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_EasyWorshipExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        cls.tempFolder.joinpath( 'sample.ewb' ).write_bytes( makeEWB( {
                1: '1:1 Au commencement, Dieu créa les cieux et la terre.\r\n\r\n1:2 La terre était informe.\r\n\r\n',
                43: '1:1 Au commencement était la Parole.\r\n\r\n2:1 Trois jours après.\r\n\r\n1:3 Hors de place.\r\n\r\n' }, # A bad chapter number
            language=b'French', version=6, encoding='cp1252' ) ) # Like in many non-English modules

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_load(self) -> None:
        bible = EasyWorshipBible( str(self.tempFolder), 'sample.ewb' )
        with self.assertLogs( level='ERROR' ): # for the bad chapter number
            bible.load()
        self.assertEqual( bible.suppliedMetadata['EasyWorship'], {'Version':'6', 'Language':'French', 'WorkName':'ezFreeTEST'} )
        self.assertEqual( bible.name, 'ezFreeTEST' )
        self.assertEqual( len(bible.books), 66 )
        self.assertEqual( [entry for entry in getEntries( bible, 'GEN' ) if entry[0] in ('c','v','v~')], [('c','1'),
            ('v','1'), ('v~','Au commencement, Dieu créa les cieux et la terre.'), ('v','2'), ('v~','La terre était informe.')] ) # Windows-1252
        self.assertEqual( [entry for entry in getEntries( bible, 'JHN' ) if entry[0] in ('c','v','v~')], [('c','1'),
            ('v','1'), ('v~','Au commencement était la Parole.'), ('c','2'), ('v','1'), ('v~','Trois jours après.'),
            ('v','3'), ('v~','Hors de place.')] ) # Kept in chapter 2


if __name__ == '__main__':
    unittest.main()
