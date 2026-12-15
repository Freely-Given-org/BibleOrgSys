"""
Tests for the MySword export (createMySwordModule in Formats/MySwordBible.py),
    and for loading MySword Bible modules (including the export) with MySwordBible.
"""
import unittest
import gzip
import shutil
import sqlite3
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.MySwordBible import MySwordBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from Tests.test_ZefaniaXMLExport import SAMPLE_USFM
from Tests.test_theWordExport import getEntries

# A small hand-made module (in the styles found in real MySword modules): Book, Chapter, Verse, Scripture
SAMPLE_MYSWORD_ROWS = [
    (40, 1, 1, '<TS>The Genealogy<Ts>The book of the <FI>genealogy<Fi> of Jesus Christ.<RF>Or, <i>birth</i>.<Rf><CM>'),
    (40, 1, 2, 'Abraham became the father of Isaac.<RX 1.21.3>\r\n'),
    (40, 1, 3, '<sup>(3-4)</sup> Judah became the father of Perez.'),
    (40, 2, 1, '<PI>A poetry line<CI><PI2>and another one.'),
    (43, 1, 1, 'In the beginning was the Word.'),
    ]


class MySwordExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_MySwordExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( SAMPLE_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        cls.result = bible.toMySword( cls.tempFolder.joinpath( 'out' ) )
        cls.filepath = cls.tempFolder.joinpath( 'out', 'TEST.bbl.mybible' )
        connection = sqlite3.connect( cls.filepath )
        cursor = connection.execute( 'select * from Details' )
        cls.details = dict( zip( [column[0] for column in cursor.description], cursor.fetchone() ) )
        cls.rows = connection.execute( 'select Book, Chapter, Verse, Scripture from Bible order by Book, Chapter, Verse' ).fetchall()
        connection.close()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_structure(self) -> None:
        self.assertTrue( self.result )
        self.assertEqual( self.details['Title'], 'TEST' )
        self.assertEqual( self.details['Abbreviation'], 'TEST' )
        self.assertEqual( (self.details['OT'], self.details['NT'], self.details['Strong'], self.details['RightToLeft']), (1, 0, 1, 0) )
        # The compressed copy is the database itself (not a tar archive)
        self.assertEqual( gzip.decompress( self.filepath.with_name( self.filepath.name+'.gz' ).read_bytes() ), self.filepath.read_bytes() )

    def test_verses(self) -> None:
        self.assertEqual( [row[:3] for row in self.rows], [(19,1,1), (19,1,2), (19,1,3), (19,2,1), (19,2,2)] ) # Only verses with text
        self.assertEqual( self.rows[1][3], 'but his delight is in <font size=-1>Yahweh</font>’s law.<RX 19.119.1-2><RX 1.1.1><CM>' )
        self.assertEqual( self.rows[2][3], '<sup>(3-4)</sup> He will be like a tree &lt; planted &gt; by the streams.' ) # Verse 4 isn't repeated
        self.assertEqual( self.rows[4][3], 'The kings rise<WH3320> up.' )

    def test_loadBack(self) -> None:
        bible = MySwordBible( str(self.filepath.parent), self.filepath.name )
        bible.preload()
        bible.load()
        self.assertEqual( list(bible.books), ['PSA'] )
        entries = getEntries( bible, 'PSA' )
        self.assertEqual( entries[:13], [('mt1','Psalms'), ('mt1','The two ways'), ('c','1'),
            ('q1',''), ('v','1'), ('v~','Blessed is the man who doesn’t walk in the counsel of the wicked,'), ('q2',''), ('v~','nor stand on the path of sinners,'),
            ('v','2'), ('v~','but his delight is in \\sc Yahweh\\sc*’s law.'),
            ('p',''), ('v','3-4'), ('v~','He will be like a tree < planted > by the streams.')] )
        self.assertEqual( [entry[0] for entry in entries].count( 'v' ), 5 )


class MySwordReaderTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_MySwordExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        connection = sqlite3.connect( cls.tempFolder.joinpath( 'sample.bbl.mybible' ) )
        connection.execute( 'CREATE TABLE Details(Description NVARCHAR(255), Abbreviation NVARCHAR(50), Comments TEXT, Version TEXT, RightToLeft BOOL, OT BOOL, NT BOOL, Strong BOOL)' )
        connection.execute( 'INSERT INTO Details VALUES(?,?,?,?,?,?,?,?)', ('Sample Bible','SMPL',None,'1.0',0,0,1,0) )
        connection.execute( 'CREATE TABLE Bible(Book INT, Chapter INT, Verse INT, Scripture TEXT, Primary Key(Book,Chapter,Verse))' )
        connection.executemany( 'INSERT INTO Bible VALUES(?,?,?,?)', SAMPLE_MYSWORD_ROWS )
        connection.commit()
        connection.close()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_load(self) -> None:
        bible = MySwordBible( str(self.tempFolder), 'sample.bbl.mybible' )
        bible.preload()
        self.assertEqual( bible.suppliedMetadata['MySword']['Abbreviation'], 'SMPL' )
        bible.load()
        self.assertEqual( list(bible.books), ['MAT','JHN'] )
        self.assertEqual( getEntries( bible, 'MAT' ), [('mt1','The Genealogy'), ('c','1'), ('p',''),
            ('v','1'), ('v~','The book of the \\add genealogy\\add* of Jesus Christ.'),
            ('p',''), ('v','2'), ('v~','Abraham became the father of Isaac.'),
            ('v','3-4'), ('v~','Judah became the father of Perez.'),
            ('c','2'), ('q1',''), ('v','1'), ('v~','A poetry line'), ('q2',''), ('v~','and another one.')] )
        extras = [(extra.getType(), extra.getText()) for entry in bible.books['MAT']._processedLines for extra in (entry.getExtras() or [])]
        self.assertIn( ('xr', '- \\xt Gen 21:3'), extras )

    def test_loadBook(self) -> None:
        bible = MySwordBible( str(self.tempFolder), 'sample.bbl.mybible' )
        bible.preload()
        bible.loadBook( 'JHN' )
        self.assertEqual( list(bible.books), ['JHN'] )
        self.assertEqual( getEntries( bible, 'JHN' ), [('c','1'), ('v','1'), ('v~','In the beginning was the Word.')] )


if __name__ == '__main__':
    unittest.main()
