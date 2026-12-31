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
from BibleOrgSys.Formats.MyBibleBible import MyBibleBible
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

    def test_filename(self) -> None:
        """ Always the same name, including when it's one of several exports being done at once. """
        outputFolder = self.tempFolder.joinpath( 'filename' )
        BibleOrgSysGlobals.alreadyMultiprocessing = True
        try: self.assertTrue( self.bible.toMyBible( outputFolder ) )
        finally: BibleOrgSysGlobals.alreadyMultiprocessing = False
        self.assertEqual( sorted( fp.name for fp in outputFolder.rglob( 'TEST*' ) if '.commentaries.' not in fp.name ), ['TEST.SQLite3','TEST.SQLite3.zip'] )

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

    def test_noBlankVerses(self) -> None:
        """ A missing verse that only had several paragraph breaks appended isn't written. """
        sourceFolder = self.tempFolder.joinpath( 'source2' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '41MATTEST.SFM' ).write_text( '\\id MAT\n\\c 18\n\\p\n\\v 10 Ten.\n\\v 11 \\f + \\fr 18:11 \\ft Some add a verse.\\f*\n'
            '\\b\n\\p\n\\v 12 Twelve.\n\\p\n\\v 13\n\\b\n\\p\n\\b\n\\p\n\\v 14 Fourteen.\n', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        outputFolder = self.tempFolder.joinpath( 'mybible2' )
        self.assertTrue( bible.toMyBible( outputFolder ) )
        connection = sqlite3.connect( next( fp for fp in outputFolder.glob( '**/*.SQLite3' ) if '.commentaries.' not in fp.name ) )
        verses = dict( connection.execute( 'SELECT verse, text FROM verses WHERE chapter=18' ).fetchall() )
        connection.close()
        self.assertNotIn( 13, verses )
        self.assertIn( 'Fourteen.', verses[14] )
        for text in verses.values(): self.assertTrue( text.replace( '<pb/>', '' ).replace( '<br/>', '' ).strip() )

class MyBibleRoundTripTestCase(unittest.TestCase):
    """ Check that verses, books, and headings aren't lost by exporting to MyBible and then loading the module again. """

    SOURCES = {
        'PSA': '\\id PSA\n\\c 3\n\\ms1 BOOK 1\n\\mr (Psalms 1–41)\n\\d A Psalm by David.\n\\q1\n\\v 1 Yahweh, how many!\n\\c 119\n\\q1\n\\v 8 I will observe.\n\\qa BET\n\\q1\n\\v 9 How can a young man?\n',
        'SNG': '\\id SNG\n\\c 1\n\\p\n\\v 4 Take me away.\n\\sp Friends\n\\p We will be glad.\n',
        'ROM': '\\id ROM\n\\c 14\n\\p\n\\v 23 Whatever.\n\\v 24 Now to him\n\\v 25 who is able.\n', # Beyond the KJV verses
        'REV': '\\id REV\n\\c 12\n\\p\n\\v 17 The dragon.\n\\v 18 He stood.\n\\c 13\n\\p\n\\v 1 I saw.\n',
        'JDG': '\\id JDG\n\\c 1\n\\ms1 Part One\n\\mr (1:1–3:6)\n\\s1 Judah\n\\p\n\\v 1 After the death.\n\\v 2 Judah goes.\n\\ms2 Part Two\n\\p\n\\v 3 Come up.\n\\ms1 Part Three\n\\mr (1:4)\n\\s1 Attack\n\\p\n\\v 4 Judah attacked,\n\\ms1 Middle\n\\mr (1:4b)\n\\p and won.\n',
        'SIR': '\\id SIR\n\\c 50\n\\p\n\\v 29 Strong.\n\\c 51\n\\p A Prayer of Jesus.\n\\q1\n\\v 1 I will give thanks,\n\\q1 and praise you.\n',
        'ESG': '\\id ESG\n\\c 1\n\\p\n\\v 1 Greek Esther.\n',
        'PS2': '\\id PS2\n\\c 1\n\\p\n\\v 1 I was small.\n',
        'GES': '\\id 1ES\n\\c 1\n\\p\n\\v 1 Josias held.\n',
        'LES': '\\id 2ES\n\\c 1\n\\p\n\\v 1 The second book.\n',
        'MA4': '\\id 4MA\n\\c 1\n\\p\n\\v 1 Philosophy.\n' }

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_MyBibleExport', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        for n,(BBB,text) in enumerate( cls.SOURCES.items(), start=1 ):
            sourceFolder.joinpath( f'{n:02}{text[4:7]}TEST.SFM' ).write_text( text, encoding='utf-8' )
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()
        outputFolder = cls.tempFolder.joinpath( 'mybible' )
        cls.bible.toMyBible( outputFolder )
        cls.filepath = next( fp for fp in outputFolder.glob( '**/*.SQLite3' ) if '.commentaries.' not in fp.name )
        cls.reloaded = MyBibleBible( cls.filepath.parent, cls.filepath.name )
        cls.reloaded.preload()
        cls.reloaded.loadBooks()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def lines( self, BBB:str ) -> list[tuple[str,str]]:
        return [(entry.getMarker(),entry.getCleanText()) for entry in self.reloaded.books[BBB]._processedLines]

    def test_books( self ) -> None:
        self.assertEqual( set(self.bible.books), set(self.SOURCES) )
        self.assertEqual( set(self.reloaded.books), set(self.SOURCES) )
        connection = sqlite3.connect( self.filepath )
        numbers = { text:number for number,text in connection.execute( 'SELECT book_number, text FROM verses WHERE chapter=1 AND verse=1' ) }
        connection.close()
        self.assertEqual( numbers['Josias held.'], 165 ) # 1 Esdras
        self.assertEqual( numbers['The second book.'], 468 ) # 2 Esdras

    def test_versesBeyondKJV( self ) -> None:
        self.assertEqual( [text for marker,text in self.lines( 'ROM' ) if marker=='v~'], ['Whatever.', 'Now to him', 'who is able.'] )
        self.assertEqual( [text for marker,text in self.lines( 'REV' ) if marker in ('c','v','v~')], ['12', '17', 'The dragon.', '18', 'He stood.', '13', '1', 'I saw.'] )

    def test_headings( self ) -> None:
        psalms = self.lines( 'PSA' )
        self.assertIn( ('d','A Psalm by David.'), psalms )
        self.assertIn( ('qa','BET'), psalms )
        self.assertIn( ('v~','Yahweh, how many!'), psalms )
        self.assertIn( ('sp','Friends'), self.lines( 'SNG' ) )

    def test_majorHeadings( self ) -> None:
        def wanted( BBB:str ) -> list[tuple[str,str]]: return [(marker,text) for marker,text in self.lines( BBB ) if marker in ('ms1','ms2','mr','s1','d','v~')]
        self.assertEqual( wanted( 'JDG' ), [('ms1','Part One'), ('mr','(1:1–3:6)'), ('s1','Judah'), ('v~','After the death.'),
                                            ('v~','Judah goes.'), ('ms2','Part Two'), ('v~','Come up.'),
                                            ('ms1','Part Three'), ('mr','(1:4)'), ('s1','Attack'), ('v~','Judah attacked,'), ('ms1','Middle'), ('mr','(1:4b)'), ('v~','and won.')] )
        self.assertEqual( wanted( 'PSA' )[:4], [('ms1','BOOK 1'), ('mr','(Psalms 1–41)'), ('d','A Psalm by David.'), ('v~','Yahweh, how many!')] )

    def test_GreekDaniel( self ) -> None:
        """ Greek Daniel has its own number if there's also a Daniel, else it uses the Daniel number. """
        DAN = '\\id DAN\n\\h Daniel\n\\c 1\n\\p\n\\v 1 Hebrew one.\n'
        DNG = '\\id DAG\n\\h Daniel (Greek)\n\\c 1\n\\p\n\\v 1 Greek one.\n\\c 3\n\\p\n\\v 97 Promoted.\n\\c 14\n\\p\n\\v 42 Bel.\n'
        for sources,expected in ( ((DAN,DNG), {'DAN':340,'DNG':341}), ((DNG,), {'DNG':340}) ):
            with self.subTest( expected=expected ), tempfile.TemporaryDirectory() as folder:
                sourceFolder = Path( folder ).joinpath( 'source' )
                sourceFolder.mkdir()
                for n,text in enumerate( sources, start=1 ): sourceFolder.joinpath( f'{n:02}{text[4:7]}TEST.SFM' ).write_text( text, encoding='utf-8' )
                bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
                bible.load()
                bible.toMyBible( Path( folder ).joinpath( 'mybible' ) )
                filepath = next( fp for fp in Path( folder ).glob( 'mybible/**/*.SQLite3' ) if '.commentaries.' not in fp.name )
                connection = sqlite3.connect( filepath )
                rows = connection.execute( 'SELECT chapter, verse, text FROM verses WHERE book_number=? ORDER BY chapter', (expected['DNG'],) ).fetchall()
                connection.close()
                self.assertEqual( [(C,V) for C,V,_text in rows], [(1,1),(3,97),(14,42)] )
                reloaded = MyBibleBible( filepath.parent, filepath.name )
                reloaded.preload()
                self.assertEqual( {BBB:info['bookNumber'] for BBB,info in reloaded.suppliedMetadata['MyBible']['BookInfo'].items()}, expected )
                reloaded.loadBooks()
                self.assertEqual( set(reloaded.books), set(expected) )

    def test_textBeforeFirstVerse( self ) -> None:
        """ It mustn't become part of the text of verse one. """
        self.assertEqual( [(marker,text) for marker,text in self.lines( 'SIR' ) if marker in ('c','v','v~')],
            [('c','50'), ('v','29'), ('v~','Strong.'), ('c','51'), ('v~','A Prayer of Jesus.'), ('v','1'), ('v~','I will give thanks,'), ('v~','and praise you.')] )


if __name__ == '__main__':
    unittest.main()
