# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests for exporting section headings that come just before a chapter number (e.g., OEB Jonah 2),
    plus the references in the USX messages about empty verses.
"""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible

JONAH = '\\id JON\n\\h Jonah\n\\mt1 Jonah\n\\c 1\n\\s1 Runs away\n\\p\n\\v 1 One.\n\\s1 Middle\n\\p\n\\v 17 Fish.\n' \
    '\\s1 Song\n\\r (Psalm 42)\n\\c 2\n\\p\n\\v 1 Prayed.\n\\v 10 Dry land.\n\\ms1 Part two\n\\s1 Message\n\\c 3\n\\p\n\\v 1 Again.\n\\v 2   \n\\p\n\\v 3 Went.\n\\s1 The end\n'


class HeadingBeforeChapterTests( unittest.TestCase ):

    @classmethod
    def setUpClass( cls ) -> None:
        BibleOrgSysGlobals.setup( 'test_ExportHeadingBeforeChapter', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        temporaryFolder = tempfile.TemporaryDirectory()
        cls.addClassCleanup( temporaryFolder.cleanup )
        cls.folder = Path( temporaryFolder.name )
        sourceFolder = cls.folder.joinpath( 'source' ); sourceFolder.mkdir()
        sourceFolder.joinpath( '32JONTEST.SFM' ).write_text( JONAH, encoding='utf-8' )
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()

    def getVerses( self, methodName:str, suffix:str, query:str ) -> dict[tuple[int,int],str]:
        outputFolder = self.folder.joinpath( methodName ); outputFolder.mkdir()
        self.assertTrue( getattr( self.bible, methodName )( outputFolder ) )
        filepath = next( path for path in outputFolder.iterdir() if path.name.endswith( suffix ) and '.commentaries.' not in path.name )
        connection = sqlite3.connect( filepath )
        self.addCleanup( connection.close )
        return { (C,V):text for C,V,text in connection.execute( query ) }

    def checkVerses( self, verses:dict[tuple[int,int],str] ) -> None:
        for heading,CV,nextWord in ( ('Middle',(1,17),'Fish'), ('Song',(2,1),'Prayed'), ('Psalm 42',(2,1),'Prayed'), ('Part two',(3,1),'Again'), ('Message',(3,1),'Again') ):
            with self.subTest( heading=heading ):
                self.assertEqual( [thisCV for thisCV,text in verses.items() if heading in text], [CV] )
                self.assertLess( verses[CV].index( heading ), verses[CV].index( nextWord ) )
        self.assertLess( verses[(3,1)].index( 'Part two' ), verses[(3,1)].index( 'Message' ) )
        self.assertEqual( [CV for CV,text in verses.items() if 'The end' in text], [(3,3)] ) # Nowhere else to go

    def test_MyBible( self ) -> None:
        self.checkVerses( self.getVerses( 'toMyBible', '.SQLite3', 'SELECT chapter,verse,text FROM verses' ) )

    def test_MySword( self ) -> None: # Uses the same lines as theWord
        self.checkVerses( self.getVerses( 'toMySword', '.mybible', 'SELECT Chapter,Verse,Scripture FROM Bible WHERE Book=32' ) )

    def test_ESword( self ) -> None:
        self.checkVerses( self.getVerses( 'toESword', '.bblx', 'SELECT Chapter,Verse,Scripture FROM Bible WHERE Book=32' ) )

    def test_BibleDoor( self ) -> None:
        outputFolder = self.folder.joinpath( 'BibleDoor' )
        self.bible.toBibleDoor( outputFolder )
        text = next( outputFolder.rglob( 'JNA.1.bd.txt' ) ).read_text( encoding='utf-8' )
        index = json.loads( next( outputFolder.rglob( 'JNA.1.bd.idx' ) ).read_text( encoding='utf-8' ) )
        starts = { (C,V):text[offset:offset+length] for C,V,offset,length,*_ in index }
        self.assertTrue( starts[(1,1)].startswith( 's1=Runs away' ) )
        self.assertTrue( starts[(2,1)].startswith( 's1=Song' ) )
        self.assertTrue( starts[(3,1)].startswith( 's1=Message' ) )

    def test_USXMessages( self ) -> None:
        with self.assertLogs( 'USXXMLBibleHandler', level='WARNING' ) as logContext: self.bible.toUSXXML( self.folder.joinpath( 'USX' ) )
        messages = [line for line in logContext.output if 'Missing text' in line]
        self.assertTrue( all( 'in JNA 3:2' in line for line in messages ), messages )
        self.assertTrue( messages )
# end of HeadingBeforeChapterTests


if __name__ == '__main__':
    unittest.main()
