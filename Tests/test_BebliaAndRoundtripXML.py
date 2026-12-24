"""
Tests for the import and export of Beblia XML and (BibleMultiConverter) RoundtripXML Bibles.
"""
import shutil
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.BebliaXMLBible import BebliaXMLBibleFileCheck
from BibleOrgSys.Formats.RoundtripXMLBible import RoundtripXMLBibleFileCheck
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.UnknownBible import UnknownBible


SOURCE_USFM = '\\id RUT\n\\h Ruth\n\\mt1 Ruth\n\\ip Introduction\n\\c 1\n\\s1 Heading\n\\p\n\\v 1 The \\nd Lord\\nd* & \\add some\\add* \\w words|strong="H1"\\w*.\\f + \\ft Note\\f*\n' \
    '\\q1\n\\v 2 First\n\\s3 Minor heading\n\\q2 second.\n\\c 3\n\\p\n\\v 1-2 Range.\n'
ROUNDTRIP_XML = '''<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<bible name="Test" xmlns="urn:BibleMultiConverter.RoundtripXML"><book abbr="Rut" id="Ruth" shortName="Ruth" longName="Ruth"><chapter>
<verse number="1"><headline depth="1">Heading</headline>In <formattingInstruction kind="bold">the</formattingInstruction> days<footnote>A <formattingInstruction kind="italic">note</formattingInstruction></footnote>,<lineBreak kind="newline"/>then.</verse>
</chapter></book></bible>
'''


class BebliaAndRoundtripXMLTestCase(unittest.TestCase):

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_BebliaAndRoundtripXML', '0.1' )
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.addCleanup( shutil.rmtree, self.tempFolder )

    def getLines(self, bible, BBB:str='RUT') -> list[tuple[str,str]]:
        return [(entry.getMarker(),entry.getFullText()) for entry in bible.books[BBB]._processedLines
                    if entry.getMarker() in ('c','v','v~','p~','s1')]

    def test_exportAndImport(self) -> None:
        sourceFolder = self.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '08RUT.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        sourceFolder.joinpath( 'GLS.SFM' ).write_text( '\\id GLO\n\\h Glossary\n\\mt1 Glossary\n\\p \\k Word\\k* Meaning\n', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        for function, checker, typeName, secondChapterNumber, lastV in (
                (bible.toBebliaXML, BebliaXMLBibleFileCheck, 'Beblia XML Bible', '3', '1'), # Doesn't allow verse ranges
                (bible.toRoundtripXML, RoundtripXMLBibleFileCheck, 'Roundtrip XML Bible', '3', '1-2') ):
            with self.subTest( typeName=typeName ):
                outputFolder = self.tempFolder.joinpath( typeName )
                self.assertTrue( function( outputFolder ) )
                self.assertEqual( UnknownBible( outputFolder ).search(), 1 )
                unknownBible = UnknownBible( outputFolder )
                newBible = unknownBible.search( autoLoad=True, autoLoadBooks=True )
                self.assertEqual( unknownBible.foundType, typeName ) # Used to be found as OpenSong as well
                self.assertEqual( list( newBible.books ), ['RUT'] )
                lines = [line for line in self.getLines( newBible ) if line!=('c','2')] # Roundtrip XML must include the empty chapter
                self.assertEqual( lines, [('c','1'), ('v','1'),('v~','The Lord & some words.'), ('v','2'),('v~','First second.'),
                                            ('c',secondChapterNumber), ('v',lastV),('v~','Range.')] )
                self.assertEqual( checker( outputFolder ), 1 )

    def test_formattedRoundtripXML(self) -> None:
        self.tempFolder.joinpath( 'test.xml' ).write_text( ROUNDTRIP_XML, encoding='utf-8' )
        bible = RoundtripXMLBibleFileCheck( self.tempFolder, autoLoadBooks=True )
        self.assertEqual( self.getLines( bible ), [('c','1'), ('s1','Heading'), ('v','1'),
                                            ('v~','In \\bd the\\bd* days\\f + \\ft A note\\f*, then.')] )

    def test_OpenSongStillFound(self) -> None:
        self.tempFolder.joinpath( 'test.xml' ).write_text( '<?xml version="1.0"?>\n<bible>\n<b n="Ruth">\n<c n="1">\n<v n="1">Text</v>\n</c>\n</b>\n</bible>\n' )
        unknownBible = UnknownBible( self.tempFolder )
        unknownBible.search()
        self.assertEqual( unknownBible.foundType, 'OpenSong XML Bible' )


if __name__ == '__main__':
    unittest.main()
