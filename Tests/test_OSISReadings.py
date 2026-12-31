"""
Tests that OSIS <note><catchWord>…</catchWord><rdg>…</rdg></note> readings
    (as in the WLC/morphhb dual accents and ketiv/qere) load as \\fq …\\fq* \\fqa …\\fqa*
    rather than running the two words together.

The first test case uses a folder of per-book files (like WLC) which are loaded by the Python code.
The second loads a single (pretty-printed) OSIS file, which goes through the Rust parser,
    and also checks that the Rust and Python loaders give the same raw lines.
"""
import re
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible
from bible_organisational_system import parseOsis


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



# Pretty-printed (with formatting whitespace inside the notes), plus a KJV-style study note
PRETTY_OSIS_TEXT = OSIS_TEXT.replace( '<note type="alternative"><catchWord>printed</catchWord><rdg type="x-accent">accented</rdg></note>',
    """<note type="alternative">
            <catchWord>printed</catchWord>
            <rdg type="x-accent">accented</rdg>
          </note>""" ).replace( '<note type="variant"><catchWord>ketiv</catchWord><rdg type="x-qere">',
    """<note type="variant">
            <catchWord>ketiv</catchWord>
            <rdg type="x-qere">
              """ ).replace( '<w lemma="5">three</w></rdg></note>', """<w lemma="5">three</w>
            </rdg>
          </note>""" ).replace( '</chapter>', """  <verse osisID="Exod.20.4">
          <w lemma="7">divided</w>.<note type="study"><catchWord>the light from…</catchWord>: Heb. <rdg type="x-literal">between the light</rdg></note>
        </verse>
        <verse osisID="Exod.20.5">
          <w lemma="strong:H0853 strong:H01254">created</w> <w lemma="strong:G3588 strong:G2464 lemma.TR:τον lemma.TR:ισαακ" src="1 2">Isaac</w> <w lemma="strong:G746 lemma:ἀρχή" xlit="Archē">Ἀρχὴ</w> <w lemma="strong:4129 b">many</w>
        </verse>
      </chapter>""" )


class OSISSingleFileReadingsTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_OSISReadings', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        cls.filepath = cls.tempFolder.joinpath( 'Exod.osis.xml' )
        cls.filepath.write_text( PRETTY_OSIS_TEXT, encoding='utf-8' )
        cls.bible = OSISXMLBible( cls.filepath )
        cls.bible.loadBooks()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def getNote( self, V:str ) -> str:
        notes = [extra.noteText for entry in self.bible.getContextVerseData( ('EXO','20',V) )[0]
                                for extra in (entry.getExtras() or []) if extra.myType == 'fn']
        self.assertEqual( len(notes), 1, V )
        return notes[0]

    def test_readingsIgnoreFormattingWhitespace(self) -> None:
        self.assertEqual( self.getNote('1'), '+ \\fq printed\\fq* \\fqa accented\\fqa*' )
        self.assertEqual( self.getNote('2'), '+ \\fq ketiv\\fq* \\fqa one־two ׀ three\\fqa*' )
        self.assertEqual( self.getNote('3'), '+ \\fq unread\\fq*' )

    def test_studyNoteKeepsCatchword(self) -> None:
        self.assertEqual( self.getNote('4'), '+ \\fq the light from…\\fq* : Heb. \\fqa between the light\\fqa*' )

    def test_wordAttributes(self) -> None:
        text = ' '.join( entry.getFullText() for entry in self.bible.getContextVerseData( ('EXO','20','5') )[0] )
        for expected in ( '\\w created|strong="H0853,H01254"\\w*', '\\w Isaac|strong="G3588,G2464" lemma="τον ισαακ" x-src="1 2"\\w*',
                          '\\w Ἀρχὴ|strong="G746" lemma="ἀρχή" x-xlit="Archē"\\w*', '\\w many|strong="4129 b"\\w*' ):
            with self.subTest( expected=expected ): self.assertIn( expected, text )

    def test_rustAndPythonLoadersAgree(self) -> None:
        def withoutIdSuffix( lines ):
            return [(m, re.sub( ' converted to USFM from OSIS by .*', '', t ) if m=='id' else t) for m,t in lines]
        rustBooks = parseOsis( str(self.filepath) )['books']
        pythonBooks = { bBook.BBB:bBook._rawLines for bBook,_errors in OSISXMLBible( self.filepath )._OSISXMLBible__loadFile( self.filepath ) }
        self.assertEqual( list(rustBooks), list(pythonBooks) )
        for BBB, rustLines in rustBooks.items():
            self.assertEqual( withoutIdSuffix(rustLines), withoutIdSuffix(pythonBooks[BBB]), BBB )


if __name__ == '__main__':
    unittest.main()
