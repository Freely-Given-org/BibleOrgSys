"""
Tests for OSISXMLBibleFileCheck finding one Bible split into per-book OSIS files
    (like the WLC/morphhb Gen.xml, Exod.xml, … plus VerseMap.xml).
"""
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible, OSISXMLBibleFileCheck, findOSISBookCodeInFilename


def bookFileText( osisBkCode:str ) -> str:
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace">
  <osisText osisIDWork="TEST" osisRefWork="Bible" xml:lang="en">
    <header><work osisWork="TEST"><title>Test</title></work></header>
    <div type="book" osisID="{osisBkCode}">
      <chapter osisID="{osisBkCode}.1">
        <verse osisID="{osisBkCode}.1.1">In {osisBkCode} one.</verse>
        <verse osisID="{osisBkCode}.1.2">In {osisBkCode} two.</verse>
      </chapter>
    </div>
  </osisText>
</osis>
'''

VERSE_MAP_TEXT = '''<?xml version="1.0" encoding="UTF-8"?>
<verseMap xmlns="http://www.APTBibleTools.com/namespace">
</verseMap>
'''


class OSISBookFilesTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_OSISBookFiles', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def makeFolder( self, name:str, osisBkCodes, extras=None ) -> Path:
        folder = self.tempFolder.joinpath( name )
        folder.mkdir()
        for osisBkCode in osisBkCodes:
            folder.joinpath( f'{osisBkCode}.xml' ).write_text( bookFileText( osisBkCode ), encoding='utf-8' )
        for filename,text in (extras or {}).items():
            folder.joinpath( filename ).write_text( text, encoding='utf-8' )
        return folder

    def test_findOSISBookCodeInFilename(self) -> None:
        for filename,expected in (('Gen.xml','Gen'), ('1Chr.xml','1Chr'), ('1John.xml','1John'),
                                    ('Jonah.xml','Jonah'), ('Zeph.xml','Zeph'), ('PS.XML','Ps'),
                                    ('VerseMap.xml',None)):
            self.assertEqual( findOSISBookCodeInFilename( filename ), expected, filename )

    def test_bookFilesWithVerseMap(self) -> None:
        folder = self.makeFolder( 'wlcLike', ('Gen','Exod','1Chr','Ps','1John'), {'VerseMap.xml':VERSE_MAP_TEXT} )
        for strictCheck in (True, False):
            self.assertEqual( OSISXMLBibleFileCheck( folder, strictCheck=strictCheck ), 1, f'{strictCheck=}' )
        bible = OSISXMLBibleFileCheck( folder, autoLoad=True )
        self.assertIsInstance( bible, OSISXMLBible )
        self.assertEqual( bible.possibleFilenames, ['Gen.xml','Exod.xml','1Chr.xml','Ps.xml','1John.xml'] )
        self.assertEqual( bible.availableBBBs, {'GEN','EXO','CH1','PSA','JN1'} )

    def test_bookFilesOneLevelDown(self) -> None:
        parent = self.tempFolder.joinpath( 'parent' )
        parent.mkdir()
        folder = self.makeFolder( 'parent/WLC', ('Gen','Exod'), {'VerseMap.xml':VERSE_MAP_TEXT} )
        bible = OSISXMLBibleFileCheck( parent, autoLoad=True )
        self.assertIsInstance( bible, OSISXMLBible )
        self.assertEqual( Path(bible.sourceFolder), folder )

    def test_wholeBibleBesideBookFilesIsNotMerged(self) -> None:
        folder = self.makeFolder( 'mixed', ('Gen','Exod'), {'wholeBible.xml':bookFileText('Gen')} )
        self.assertEqual( OSISXMLBibleFileCheck( folder ), 3 )


if __name__ == '__main__':
    unittest.main()
