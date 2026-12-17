"""
Tests for the MyBible export (createMyBibleModule in Formats/MyBibleBible.py).
"""
import logging
import unittest
import shutil
import sqlite3
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible


SOURCE_USFM = '\\id KI1\n\\c 14\n\\p\n' \
    '\\v 26 He took everything.\\f + \\fr 14:26 \\fl Gr. \\ft arms. \\fk shields\\fk* \\fw witness \\fv 27\\fv* \\fm a\\fm* end.\\f*\n' \
    '\\v 27 So he made shields.\\f c \\fr 14:27 \\ft First.\\fp Second \\+bd paragraph\\+bd*. In\\fdc extra\\fdc*\\f*\n' \
    '\\c 15\n\\p\n\\v 1 Fifteen one.\n\\v 2 Fifteen two.\n' # The last verse of each chapter is followed by missing verses


class MyBibleExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_MyBibleExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '11KI1TEST.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_footnoteFields(self) -> None:
        outputFolder = self.tempFolder.joinpath( 'mybible' )
        with self.assertLogs( level='DEBUG' ) as logContext:
            logging.debug( 'Starting the MyBible export' ) # So that assertLogs has at least one record
            self.assertTrue( self.bible.toMyBible( outputFolder ) )
        self.assertFalse( [line for line in logContext.output if 'footnote field' in line] )
        filepath = next( fp for fp in outputFolder.glob( '**/*.SQLite3' ) if '.commentaries.' not in fp.name )
        connection = sqlite3.connect( filepath )
        verses = dict( connection.execute( 'SELECT verse, text FROM verses WHERE chapter=14' ).fetchall() )
        chapter15 = dict( connection.execute( 'SELECT verse, text FROM verses WHERE chapter=15' ).fetchall() )
        connection.close()
        for text in verses.values():
            self.assertNotIn( '\\', text )
            self.assertNotIn( '[[', text )
        self.assertIn( '<i>Gr. </i>', verses[26] )
        self.assertIn( '<i>shields</i>', verses[26] )
        self.assertIn( 'witness', verses[26] )
        self.assertNotIn( '>a', verses[26] ) # The reference mark is dropped
        self.assertIn( '<n>First. Second paragraph. In extra</n>', verses[27] )
        # The verse before a missing verse isn't lost
        self.assertEqual( chapter15.get(2), 'Fifteen two.' )


if __name__ == '__main__':
    unittest.main()
