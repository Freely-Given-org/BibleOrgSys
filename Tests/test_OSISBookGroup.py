"""
Tests that an OSIS Bible with all the books lumped into one <div type="bookGroup">
    (with no <div type="book"> elements, as in the Czech KMS OSIS Bible)
    is split into books at the chapter elements by both the Rust and the Python loaders.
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
  <osisText osisIDWork="TEST" osisRefWork="bible" xml:lang="en" canonical="true">
    <header><work osisWork="TEST"><title>Test</title></work></header>
    <div type="bookGroup" canonical="true"><title>Law</title><chapter osisID="Gen.1" canonical="true"/><verse sID="Gen.1.1" osisID="Gen.1.1"/>In the beginning God created the heavens and the earth.<p>¶</p><verse sID="Gen.1.2" osisID="Gen.1.2"/>The earth was empty.<chapter osisID="Gen.2" canonical="true"/><verse sID="Gen.2.1" osisID="Gen.2.1"/>So the heavens were finished.<title>Out of Egypt</title><chapter osisID="Exod.1" canonical="true"/><verse sID="Exod.1.1" osisID="Exod.1.1"/>These are the names.<chapter osisID="Matt.1" canonical="true"/><verse sID="Matt.1.1" osisID="Matt.1.1"/>The book of the genealogy.</div>
  </osisText>
</osis>
'''


class OSISBookGroupTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_OSISBookGroup', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        cls.filepath = cls.tempFolder.joinpath( 'Test.osis.xml' )
        cls.filepath.write_text( OSIS_TEXT, encoding='utf-8' )
        cls.bible = OSISXMLBible( cls.filepath ) # A single file, so loaded by the Rust parser
        cls.bible.loadBooks()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_booksAreFound( self ) -> None:
        self.assertEqual( list(self.bible.books), ['GEN','EXO','MAT'] )

    def test_versesGoToTheRightBooks( self ) -> None:
        self.assertIn( 'So the heavens were finished.', self.bible.getVerseText( ('GEN','2','1') ) )
        self.assertIn( 'These are the names.', self.bible.getVerseText( ('EXO','1','1') ) )
        self.assertIn( 'The book of the genealogy.', self.bible.getVerseText( ('MAT','1','1') ) )

    def test_rustAndPythonLoadersAgree( self ) -> None:
        def withoutProgramName( lines ):
            return [(marker, re.sub(' converted to USFM from OSIS by .*','',text) if marker=='id' else text) for marker,text in lines]
        rustBooks = { BBB:withoutProgramName(lines) for BBB,lines in parseOsis( str(self.filepath) )['books'].items() }
        pythonBooks = { bookObject.BBB:withoutProgramName(bookObject._rawLines)
                        for bookObject,_loadErrors in OSISXMLBible( self.filepath )._OSISXMLBible__loadFile( self.filepath ) }
        self.assertEqual( list(pythonBooks), ['GEN','EXO','MAT'] )
        self.assertEqual( rustBooks, pythonBooks )
        self.assertEqual( pythonBooks['EXO'][2:4], [('mt1','Out of Egypt'), ('c','1')] )
# end of OSISBookGroupTestCase class


if __name__ == '__main__':
    unittest.main()
