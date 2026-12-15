"""
Tests for the e-Sword Bible export (createESwordBibleModule in Formats/ESwordBible.py),
    and for loading e-Sword Bible modules (including the export) with ESwordBible.
"""
import unittest
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.ESwordBible import ESwordBible, rtfEscapeText, theWordLineToESwordRTF, eSwordRTFToTheWord
from BibleOrgSys.Formats.USFMBible import USFMBible
from Tests.test_ZefaniaXMLExport import SAMPLE_USFM
from Tests.test_theWordExport import getEntries

# A small hand-made module (in the styles found in real e-Sword modules): Book, Chapter, Verse, Scripture
SAMPLE_ESWORD_ROWS = [
    (40, 1, 1, '\\viewkind4\\uc1\\pard\\nowidctlpar\\tx720\\cf10\\lang1033\\b\\i\\f0 The Genealogy\\cf0\\b0\\i0\\line   \\\'b6 The book of the \\cf15\\i genealogy\\cf0\\i0  of Jesus Christ. \\cf0\\i0\\b0\\ulnone\\nosupersub'),
    (40, 1, 2, '\\viewkind4\\uc1\\pard\\nowidctlpar\\lang1033\\f0 Abraham became the father of Isaac,\\line   \\ldblquote and\\rdblquote  so on.'),
    (40, 1, 3, 'Judah became the father of Perez {\\cf2\\super [1]} \\u8212?and Zerah.'), # A note (with nothing to link to) and a Unicode character
    (43, 1, 1, 'In the beginning was the Word & the Word was with God.'), # Plain text
    ]


class ESwordConversionTestCase(unittest.TestCase):

    def test_rtfEscapeText(self) -> None:
        self.assertEqual( rtfEscapeText( 'a\\b {c} ’ 𝄞' ), 'a\\\\b \\{c\\} \\u8217? \\u-10188?\\u-8930?' )

    def test_theWordLineToESwordRTF(self) -> None:
        self.assertEqual( theWordLineToESwordRTF( '<TS1>Title <FI>added<Fi><Ts><CI>The <FI>added<Fi> &lt;word&gt;.<RF>A note<Rf><RX 19.1.2><CM>' ),
                            '\\cf10\\b\\i Title added\\cf0\\b0\\i0\\line The \\cf15\\i added\\cf0\\i0  <word>.\\par' )

    def test_eSwordRTFToTheWord(self) -> None:
        self.assertEqual( eSwordRTFToTheWord( SAMPLE_ESWORD_ROWS[0][3] ),
                            '<TS>The Genealogy<Ts> ¶ The book of the <FI>genealogy<Fi> of Jesus Christ.' )
        self.assertEqual( eSwordRTFToTheWord( 'a {\\b bold} \\i it\\i0 , \\u233?t\\\'e9 \\scaps Lord\\scaps0  <x>' ),
                            'a <b>bold</b> <i>it</i>, été <font size=-1>Lord</font> &lt;x&gt;' )
        for line in ( '<TS>Heading<Ts>Text <FI>added<Fi> “quoted” 𝄞 {braces}\\<CM>', '<sup>(3-4)</sup> He <i>x</i><CL>y' ): # Round trips
            self.assertEqual( eSwordRTFToTheWord( theWordLineToESwordRTF( line ) ), line )


class ESwordExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_ESwordExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( SAMPLE_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        cls.result = bible.toESword( cls.tempFolder.joinpath( 'out' ) )
        cls.filepath = cls.tempFolder.joinpath( 'out', 'TEST.bblx' )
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
        self.assertEqual( list(self.details), ['Description','Abbreviation','Comments','Version','Font','RightToLeft','OT','NT','Apocrypha','Strong'] )
        self.assertEqual( (self.details['Description'], self.details['Abbreviation'], self.details['Font']), ('TEST', 'TEST', 'DEFAULT') )
        self.assertEqual( (self.details['OT'], self.details['NT'], self.details['Strong'], self.details['RightToLeft']), (1, 0, 0, 0) )
        with zipfile.ZipFile( self.filepath.with_name( self.filepath.name+'.zip' ) ) as zf:
            self.assertEqual( zf.read( self.filepath.name ), self.filepath.read_bytes() )

    def test_verses(self) -> None:
        self.assertEqual( [row[:3] for row in self.rows], [(19,1,1), (19,1,2), (19,1,3), (19,2,1), (19,2,2)] ) # Only verses with text
        self.assertTrue( all( row[3].isascii() and '<' not in row[3].replace( '< planted >', '' ) for row in self.rows ) ) # RTF (with no theWord tags)
        self.assertEqual( self.rows[0][3], '\\cf10\\b\\i Psalms\\cf0\\b0\\i0\\line \\cf10\\b\\i The two ways\\cf0\\b0\\i0\\line '
                                            'Blessed is the man who doesn\\u8217?t walk in the counsel of the wicked,\\line nor stand on the path of sinners,' )
        self.assertEqual( self.rows[1][3], 'but his delight is in \\scaps Yahweh\\scaps0 \\u8217?s law.\\par' ) # No cross-references
        self.assertEqual( self.rows[2][3], '\\super (3-4)\\nosupersub  He will be like a tree < planted > by the streams.' ) # Verse 4 isn't repeated

    def test_loadBack(self) -> None:
        bible = ESwordBible( str(self.filepath.parent), self.filepath.name )
        bible.preload()
        bible.load()
        self.assertEqual( list(bible.books), ['PSA'] )
        entries = getEntries( bible, 'PSA' )
        self.assertEqual( entries[:13], [('mt1','Psalms'), ('mt1','The two ways'), ('c','1'),
            ('p',''), ('v','1'), ('v~','Blessed is the man who doesn’t walk in the counsel of the wicked,'), ('m',''), ('v~','nor stand on the path of sinners,'),
            ('v','2'), ('v~','but his delight is in \\sc Yahweh\\sc*’s law.'),
            ('p',''), ('v','3-4'), ('v~','He will be like a tree < planted > by the streams.')] )
        self.assertEqual( [entry[0] for entry in entries].count( 'v' ), 5 )


class ESwordReaderTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_ESwordExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        for filename, rows in ( ('sample.bblx', SAMPLE_ESWORD_ROWS), ('encrypted.bblx', [(40,1,1,b'\x8b\xa3\x0en')]) ):
            connection = sqlite3.connect( cls.tempFolder.joinpath( filename ) )
            connection.execute( 'CREATE TABLE Details(Description NVARCHAR(255), Abbreviation NVARCHAR(50), Comments TEXT, Version TEXT, Font TEXT, RightToLeft BOOL, OT BOOL, NT BOOL, Apocrypha BOOL, Strong BOOL)' )
            connection.execute( 'INSERT INTO Details VALUES(?,?,?,?,?,?,?,?,?,?)', ('Sample Bible','SMPL',None,'1','DEFAULT',0,0,1,0,0) )
            connection.execute( 'CREATE TABLE Bible(Book INT, Chapter INT, Verse INT, Scripture TEXT)' )
            connection.executemany( 'INSERT INTO Bible VALUES(?,?,?,?)', rows )
            if filename == 'encrypted.bblx': connection.execute( 'CREATE TABLE sqliteplus_license(Name TEXT)' )
            connection.commit()
            connection.close()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_load(self) -> None:
        bible = ESwordBible( str(self.tempFolder), 'sample.bblx' )
        bible.preload()
        self.assertEqual( bible.suppliedMetadata['e-Sword-Bible']['Abbreviation'], 'SMPL' )
        bible.load()
        self.assertEqual( list(bible.books), ['MAT','JHN'] )
        self.assertEqual( getEntries( bible, 'MAT' ), [('mt1','The Genealogy'), ('c','1'), ('p',''),
            ('v','1'), ('v~','The book of the \\add genealogy\\add* of Jesus Christ.'),
            ('v','2'), ('v~','Abraham became the father of Isaac,'), ('m',''), ('v~','“and” so on.'),
            ('v','3'), ('v~','Judah became the father of Perez —and Zerah.')] )
        self.assertEqual( getEntries( bible, 'JHN' ), [('c','1'), ('v','1'), ('v~','In the beginning was the Word & the Word was with God.')] )

    def test_loadBook(self) -> None:
        bible = ESwordBible( str(self.tempFolder), 'sample.bblx' )
        bible.preload()
        bible.loadBook( 'JHN' )
        self.assertEqual( list(bible.books), ['JHN'] )

    def test_encrypted(self) -> None:
        bible = ESwordBible( str(self.tempFolder), 'encrypted.bblx' )
        with self.assertLogs( level='CRITICAL' ):
            bible.preload()
            bible.load()
        self.assertTrue( bible.encrypted )
        self.assertEqual( list(bible.books), [] )


if __name__ == '__main__':
    unittest.main()
