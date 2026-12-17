"""
Tests that OSIS <note><catchWord>…</catchWord><rdg>…</rdg></note> readings
    (as in the WLC/morphhb dual accents and ketiv/qere) load as \\fq …\\fq* \\fqa …\\fqa*
    rather than running the two words together.

This uses a folder of per-book files (like WLC) which are loaded by the Python code:
    a single OSIS file is loaded by the Rust parser instead.
"""
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible


OSIS_TEXT = '''<?xml version="1.0" encoding="UTF-8"?>
<osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace">
  <osisText osisIDWork="TEST" osisRefWork="Bible" xml:lang="he">
    <header><work osisWork="TEST"><title>Test</title></work></header>
    <div type="book" osisID="Exod">
      <chapter osisID="Exod.20">
        <verse osisID="Exod.20.1">
          <w lemma="1" morph="HTn">printed</w><note type="alternative"><catchWord>printed</catchWord><rdg type="x-accent">accented</rdg></note>
        </verse>
        <verse osisID="Exod.20.2">
          <w type="x-ketiv" lemma="2">ketiv</w><note type="variant"><catchWord>ketiv</catchWord><rdg type="x-qere"><w lemma="3">one</w><seg type="x-maqqef">־</seg><w lemma="4">two</w> <seg type="x-paseq">׀</seg><w lemma="5">three</w></rdg></note>
        </verse>
        <verse osisID="Exod.20.3">
          <w type="x-ketiv" lemma="6">unread</w><note type="variant"><catchWord>unread</catchWord><rdg type="x-qere"></rdg></note>
        </verse>
      </chapter>
    </div>
  </osisText>
</osis>
'''


class OSISReadingsTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_OSISReadings', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        cls.tempFolder.joinpath( 'Exod.xml' ).write_text( OSIS_TEXT, encoding='utf-8' )
        cls.tempFolder.joinpath( 'Lev.xml' ).write_text( OSIS_TEXT.replace('Exod','Lev'), encoding='utf-8' )
        cls.bible = OSISXMLBible( cls.tempFolder )
        cls.bible.loadBooks()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def getNote( self, V:str ) -> str:
        notes = [extra.noteText for entry in self.bible.getContextVerseData( ('EXO','20',V) )[0]
                                for extra in (entry.getExtras() or []) if extra.myType == 'fn']
        self.assertEqual( len(notes), 1, V )
        return notes[0]

    def test_accentReading(self) -> None:
        self.assertEqual( self.getNote('1'), '+ \\fq printed\\fq* \\fqa accented\\fqa*' )

    def test_qereReadingWithMaqqefAndPaseq(self) -> None:
        # The words keep no \\w attributes inside the note (they'd be displayed twice)
        self.assertEqual( self.getNote('2'), '+ \\fq ketiv\\fq* \\fqa one־two ׀ three\\fqa*' )

    def test_emptyReading(self) -> None:
        self.assertEqual( self.getNote('3'), '+ \\fq unread\\fq*' )


if __name__ == '__main__':
    unittest.main()
