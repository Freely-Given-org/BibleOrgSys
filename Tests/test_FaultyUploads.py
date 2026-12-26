"""
Tests for loading Bibles with various faults or less common layouts (all found in files sent to the Bible Drop Box).

One mistake in a file shouldn't cause a crash or the loss of the entire Bible.
"""
import logging
import pickle
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.DBLBible import DBLBible
from BibleOrgSys.Formats.EasyWorshipBible import EasyWorshipBible
from BibleOrgSys.Formats.MyBibleBible import MyBibleBibleFileCheck, balanceWJ, BOOKNUMBER_TABLE
from BibleOrgSys.Formats.MySwordBible import MySwordBible
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible, convertUSFMCharacterMarkersToOSIS
from BibleOrgSys.Formats.SwordModules import SwordModuleConfiguration
from BibleOrgSys.Formats.UnboundBible import UnboundBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USXXMLBible import USXXMLBible, splitNoteCaller
from BibleOrgSys.Formats.ZefaniaXMLBible import ZefaniaXMLBible
from BibleOrgSys.Internals.MalformedXML import keepWellFormedBooks
from BibleOrgSys.Reference.BibleBooksNames import BibleBooksNamesSystems
from BibleOrgSys.UnknownBible import UnknownBible


def makeUSX( bookCode:str, body:str|None=None ) -> str:
    if body is None: body = f'<chapter number="1" style="c" sid="{bookCode} 1"/>\n<para style="p"><verse number="1" style="v" sid="{bookCode} 1:1"/>Text of {bookCode}.<verse eid="{bookCode} 1:1"/></para>\n<chapter eid="{bookCode} 1"/>'
    return f'<?xml version="1.0" encoding="utf-8"?>\n<usx version="3.0">\n<book code="{bookCode}" style="id"/>\n{body}\n</usx>\n'
# end of makeUSX

def makeOSIS( books:str, declaration:str='<?xml version="1.0" encoding="UTF-8"?>\n' ) -> str:
    return f'''{declaration}<osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace">
<osisText osisIDWork="Test" osisRefWork="Bible" xml:lang="en">
<header><work osisWork="Test"><title>Test</title></work></header>
{books}
</osisText>
</osis>
'''
# end of makeOSIS

def makeOSISBook( osisID:str, ending:str='</div>' ) -> str:
    return f'<div type="book" osisID="{osisID}"><chapter osisID="{osisID}.1">\n<verse osisID="{osisID}.1.1">Text of {osisID}.</verse></chapter>{ending}'

def getText( bible, BBB:str, C:str='1', V:str='1' ) -> str:
    verseData, _context = bible.getContextVerseData( (BBB,C,V) )
    return ' '.join( entry.getCleanText() for entry in verseData if entry.getMarker()=='v~' )


class FaultyUploadsTestCase(unittest.TestCase):

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_FaultyUploads', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        self.savedMaxProcesses = BibleOrgSysGlobals.maxProcesses
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.sourceFolder = self.tempFolder.joinpath( 'source' )
        self.sourceFolder.mkdir()
        logging.disable( logging.CRITICAL )

    def tearDown(self) -> None:
        logging.disable( logging.NOTSET )
        BibleOrgSysGlobals.maxProcesses = self.savedMaxProcesses
        shutil.rmtree( self.tempFolder )

    def write(self, filename:str, text:str) -> Path:
        filepath = self.sourceFolder.joinpath( filename )
        filepath.parent.mkdir( parents=True, exist_ok=True )
        filepath.write_text( text, encoding='utf-8' )
        return filepath

    def loadUnknown(self):
        return UnknownBible( self.sourceFolder ).search( autoLoadAlways=True, autoLoadBooks=True )

    # Detection
    def test_multipleBiblesGiveAString(self) -> None:
        for name in ('One','Two'): self.write( f'{name}.osis.xml', makeOSIS( makeOSISBook( 'Gen' ) ) )
        self.assertEqual( self.loadUnknown(), 'Multiple found: OSIS XML Bibles' )

    def test_mySwordCommentaryIsNotABible(self) -> None:
        self.write( 'Notes.cmt.mybible', '' )
        self.assertEqual( self.loadUnknown(), 'None found' )

    # DBL
    def test_DBL(self) -> None:
        for release,license in (('release/',False),('',True)):
            with self.subTest( release=release, license=license ):
                shutil.rmtree( self.sourceFolder )
                self.write( 'metadata.xml', f'''<?xml version="1.0"?>
<DBLMetadata version="2.2.1" id="0123456789abcdef" revision="12">
<identification><name>Test Bible</name><abbreviation>TST</abbreviation></identification>
<language><iso>eng</iso><name>English</name></language>
<copyright><fullStatement><statementContent type="plain">None</statementContent></fullStatement></copyright>
<publications><publication id="p1" default="true"><name>Test</name>
<canonicalContent><book code="RUT"/><book code="MRK"/></canonicalContent>
<structure><content src="{release}USX_1/RUT.usx" role="RUT"/><content src="{release}USX_1/MRK.usx" role="MRK"/></structure>
</publication></publications>
</DBLMetadata>
''' )
                if license: self.write( 'license.xml', '<license id="1234"><dateLicense>2020-01-01</dateLicense></license>' )
                self.write( f'{release}versification.vrs', '# Comment\nRUT 1:22 2:23 3:18 4:22\n' )
                for bookCode in ('RUT','MRK'): self.write( f'{release}USX_1/{bookCode}.usx', makeUSX( bookCode ) )
                bible = self.loadUnknown()
                self.assertIsInstance( bible, DBLBible )
                self.assertEqual( list(bible.books), ['RUT','MRK'] )
                self.assertEqual( getText( bible, 'MRK' ), 'Text of MRK.' )
                self.assertEqual( bible.abbreviation, 'TST' )
                self.assertEqual( bible.suppliedMetadata['DBL']['Versifications']['versification']['VerseCounts']['RUT']['4'], '22' )
                self.assertEqual( 'License' in bible.suppliedMetadata['DBL'], license )

    # Malformed books
    def test_malformedUSXBook(self) -> None:
        self.write( 'RUT.usx', makeUSX( 'RUT' ) )
        self.write( 'MRK.usx', makeUSX( 'MRK', '<chapter number="1" style="c"/><para style="p"><note></para>' ) )
        self.write( 'LUK.usx', makeUSX( 'LUK' ) )
        for maxProcesses in (1,2):
            for missionCriticalFlag in (False,True):
                with self.subTest( maxProcesses=maxProcesses, missionCriticalFlag=missionCriticalFlag ):
                    BibleOrgSysGlobals.maxProcesses, savedFlag = maxProcesses, BibleOrgSysGlobals.missionCriticalFlag
                    BibleOrgSysGlobals.missionCriticalFlag = missionCriticalFlag
                    try:
                        bible = USXXMLBible( self.sourceFolder )
                        bible.loadBooks()
                    finally: BibleOrgSysGlobals.missionCriticalFlag = savedFlag
                    self.assertEqual( list(bible.books), ['RUT','LUK'] )
                    self.assertEqual( len( bible.checkResultsDictionary['Load Errors'] ), 1 )
                    self.assertRegex( bible.checkResultsDictionary['Load Errors'][0], 'Left out MRK .*mismatched tag' )

    def test_USXWithWrongVerseIds(self) -> None:
        self.write( 'LEV.usx', makeUSX( 'LEV', '<para style="p"><verse number="1" style="v" sid="LEV 1:1"/>One.<verse eid="LEV 1:1"/></para>\n'
                                        '<chapter number="2" style="c" sid="LEV 2"/><para style="p"><verse number="1" style="v" sid="LEV 2:1"/>Two.<verse eid="LEV 2:1"/></para><chapter eid="LEV 2"/>' ) )
        bible = USXXMLBible( self.sourceFolder )
        bible.loadBooks()
        self.assertEqual( getText( bible, 'LEV', '2' ), 'Two.' )
        errors = [error for error in bible.books['LEV'].checkResultsDictionary['Load Errors'] if 'KR62' in error]
        self.assertEqual( len(errors), 1, errors )

    def test_malformedOSIS(self) -> None:
        for good in (makeOSISBook( 'Gen' ) + makeOSISBook( 'Exod', '' ) + makeOSISBook( 'Lev' ),
                     f'<div type="testament"><div type="bookGroup">{makeOSISBook( "Gen" )}</verse>{makeOSISBook( "Lev" )}</div></div>'):
            filepath = self.write( 'Test.xml', makeOSIS( good ) )
            bible = OSISXMLBible( self.sourceFolder, 'Test.xml' )
            bible.loadBooks()
            self.assertEqual( list(bible.books), ['GEN','LEV'] )
            self.assertEqual( getText( bible, 'LEV' ), 'Text of Lev.' )
            self.assertIn( 'Malformed XML', bible.checkResultsDictionary['Load Errors'][0] )
        filepath.write_text( makeOSIS( makeOSISBook( 'Gen', '' ) ), encoding='utf-8' )
        bible = OSISXMLBible( self.sourceFolder, 'Test.xml' )
        bible.loadBooks()
        self.assertEqual( len(bible.books), 0 )
        self.assertTrue( bible.checkResultsDictionary['Load Errors'] )

    def test_malformedZefania(self) -> None:
        def book( number:int, name:str, ending:str='</BIBLEBOOK>' ) -> str:
            return f'<BIBLEBOOK bnumber="{number}" bname="{name}">\n<CHAPTER cnumber="1"><VERS vnumber="1">Text of {name}.</VERS></CHAPTER>\n{ending}\n'
        self.write( 'Test.xml', '<?xml version="1.0" encoding="utf-8"?>\n<XMLBIBLE xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" biblename="Test">\n'
                    '<INFORMATION><title>Test</title></INFORMATION>\n' + book( 1, 'Genesis' ) + book( 2, 'Exodus', '</book>' ) + book( 3, 'Leviticus' ) + '</XMLBIBLE>\n' )
        bible = ZefaniaXMLBible( self.sourceFolder, 'Test.xml' )
        bible.load()
        self.assertEqual( list(bible.books), ['GEN','LEV'] )
        self.assertEqual( getText( bible, 'LEV' ), 'Text of Leviticus.' )
        self.assertRegex( bible.checkResultsDictionary['Load Errors'][1], 'Left out malformed book .*Exodus.* starting at line 7 ' )

    def test_keepWellFormedBooksDoesNotChangeAnyText(self) -> None:
        books = [f'<b n="{n}" x="a>b">Ünï &amp; <i>{n}</i>\n\n</b>' for n in range( 3 )]
        filepath = self.write( 'Test.xml', f'<a>\n{books[0]}<b n="bad"><i></b>{books[1]}\n{books[2]}</a>' )
        result, problems = keepWellFormedBooks( filepath, r'<b\b[^>]*>' )
        for book in books: self.assertIn( book, result )
        self.assertEqual( len( ElementTree.fromstring( result ) ), 3 )
        self.assertEqual( len(problems), 1 )

    # OSIS
    def test_OSISWithoutXMLDeclaration(self) -> None:
        for text in (makeOSIS( makeOSISBook( 'Gen' ), declaration='' ), makeOSIS( makeOSISBook( 'Gen' ), declaration='' ).replace( '\n', '' ),
                     makeOSIS( makeOSISBook( 'Gen' ) ).replace( '\n', '' ),
                     makeOSIS( f'<div type="testament"><title>Old Testament</title>{makeOSISBook( "Gen" )}</div>' )):
            self.write( 'Test.xml', text )
            bible = self.loadUnknown()
            self.assertIsInstance( bible, OSISXMLBible )
            self.assertEqual( getText( bible, 'GEN' ), 'Text of Gen.' )

    def test_OSISAttributesInsideNestedMarkup(self) -> None:
        result = convertUSFMCharacterMarkersToOSIS( '\\fig \\bd One|x="y"\\bd*' )
        self.assertEqual( result.count( '<seg' ), result.count( '</seg>' ) )
        ElementTree.fromstring( f'<p>{result}</p>' )

    # Sword
    def test_SwordConfEncoding(self) -> None:
        for encoding,expected in (('utf-8','Biblia de Jünemann'),('iso-8859-15','Biblia de Jünemann')):
            confText = '[Test]\nDescription=Biblia de Jünemann\nModDrv=zText\nDataPath=./modules/texts/ztext/jünemann/\n' + ('Encoding=UTF-8\n' if encoding=='utf-8' else '')
            filepath = self.sourceFolder.joinpath( 'mods.d', 'test.conf' )
            filepath.parent.mkdir( exist_ok=True )
            filepath.write_bytes( confText.encode( encoding ) )
            configuration = SwordModuleConfiguration( 'test', str(self.sourceFolder) )
            configuration.loadConf()
            self.assertEqual( configuration.confDict['Description'], expected )

    # MyBible
    def makeMyBible(self, filename:str, bookNumbers:list[int]) -> None:
        connection = sqlite3.connect( self.sourceFolder.joinpath( filename ) )
        connection.execute( 'create table info (name text, value text)' )
        connection.executemany( 'insert into info values (?,?)', [('language','ru'),('description','Test')] )
        connection.execute( 'create table books_all (book_number numeric, short_name text, long_name text, title text, book_color text, is_present numeric, sorting_order numeric)' )
        connection.executemany( 'insert into books_all values (?,?,?,?,?,?,?)', [(n,f'B{n}',f'Book {n}','','#ffffff',1,j) for j,n in enumerate(bookNumbers)] )
        connection.execute( 'create table verses (book_number numeric, chapter numeric, verse numeric, text text)' )
        connection.executemany( 'insert into verses values (?,1,1,?)', [(n,f'Text of {n}.') for n in bookNumbers] )
        connection.commit(); connection.close()

    def test_MyBibleColumnsAndBookOrder(self) -> None:
        # Russian Bibles have the general epistles before Romans
        ot = [n for n,stuff in BOOKNUMBER_TABLE.items() if n<=460 and stuff[0] in OT_BOOKS]
        nt = [470,480,490,500,510,660,670,680,690,700,710,720,520,530,540,550,560,570,580,590,600,610,620,630,640,650,730]
        self.assertEqual( len(ot)+len(nt), 66 )
        self.makeMyBible( 'Test.SQLite3', ot + nt )
        self.sourceFolder.joinpath( 'Test.commentaries.SQLite3' ).write_bytes( b'' )
        self.assertEqual( MyBibleBibleFileCheck( self.sourceFolder ), 1 )
        bible = self.loadUnknown()
        self.assertEqual( len(bible.books), 66 )
        self.assertEqual( getText( bible, 'JAM' ), 'Text of 660.' )
        self.assertEqual( getText( bible, 'ROM' ), 'Text of 520.' )

    def test_balanceWJ(self) -> None:
        self.assertEqual( balanceWJ( '\\wj He said:\n\\qm1 Quote\n\\m \\wj*' ), '\\wj He said:\\wj*\n\\qm1 \\wj Quote\\wj*\n\\m ' )
        self.assertEqual( balanceWJ( '\\wj One\\wj* two\n\\p three' ), '\\wj One\\wj* two\n\\p three' )

    # Pickling and exporting
    def test_singletonsCanBePickled(self) -> None:
        names = BibleBooksNamesSystems().loadData()
        self.assertIs( pickle.loads( pickle.dumps( names ) ), names )

    def test_MySwordBibleCanBePickled(self) -> None:
        connection = sqlite3.connect( self.sourceFolder.joinpath( 'Test.bbl.mybible' ) )
        connection.execute( 'create table Details (Description text, Abbreviation text)' )
        connection.execute( "insert into Details values ('Test','TST')" )
        connection.execute( 'create table Bible (Book int, Chapter int, Verse int, Scripture text)' )
        connection.execute( "insert into Bible values (40,1,1,'Text.')" )
        connection.commit(); connection.close()
        bible = self.loadUnknown()
        self.assertIsInstance( bible, MySwordBible )
        restored = pickle.loads( pickle.dumps( bible ) )
        self.assertEqual( getText( restored, 'MAT' ), 'Text.' )

    def loadUSFM(self, text:str, abbreviation:str='TEST') -> USFMBible:
        self.write( '42MRKTEST.SFM', text )
        bible = USFMBible( self.sourceFolder, givenAbbreviation=abbreviation )
        bible.load()
        return bible

    def test_USXNotes(self) -> None:
        self.assertEqual( splitNoteCaller( '+ ' ), ('+','') )
        self.assertEqual( splitNoteCaller( '+ <char style="nd">Lord</char> or' ), ('+','<char style="nd">Lord</char> or') )
        self.assertEqual( splitNoteCaller( 'Concluding words' ), ('+','Concluding words') )
        self.assertEqual( splitNoteCaller( '&quot; words' ), ('&quot;','words') )
        self.assertEqual( splitNoteCaller( '"' ), ('&quot;','') )
        bible = self.loadUSFM( '\\id MRK\n\\c 1\n\\p\n\\v 1 The \\w word|x-tw="a" x-tw="a" lemma="b"\\w* is.\\f + \\nd Lord\\nd* or \\ft master.\\f*\n'
                               '\\v 2 End.\\fe + \\fr 1:2 \\ft Endnote.\\fe*\n' )
        for functionName in ('toUSXXML','toUSX2XML','toOSISXML'):
            with self.subTest( functionName=functionName ):
                outputFolder = self.tempFolder.joinpath( functionName )
                getattr( bible, functionName )( outputFolder )
                filepaths = [filepath for filepath in outputFolder.glob( '**/*' ) if filepath.suffix in ('.usx','.xml')]
                self.assertTrue( filepaths )
                for filepath in filepaths:
                    text = filepath.read_text( encoding='utf-8-sig' )
                    ElementTree.fromstring( text ) # Checks that it's well-formed
                    self.assertNotIn( 'UNKNOWN', text )
                    self.assertIn( 'Endnote.', text )
                    if functionName == 'toUSXXML':
                        self.assertIn( '<char style="ft" closed="false"><char style="nd">Lord</char> or', text )
                        self.assertEqual( text.count( 'x-tw="a"' ), 1 )
                        self.assertIn( 'style="fe"', text )

    def test_EasyWorshipNames(self) -> None:
        longName = 'ᱢᱟᱨᱠᱩᱥ ' * 6 # Over 51 bytes but under 51 characters
        bible = self.loadUSFM( f'\\id MRK\n\\toc2 {longName}\n\\c 1\n\\p\n\\v 1 Text.\n', abbreviation='kuni/boazi' )
        outputFolder = self.tempFolder.joinpath( 'EW' )
        self.assertTrue( bible.toEasyWorshipBible( outputFolder ) )
        filepath = outputFolder.joinpath( 'kuni-boazi.ewb' )
        self.assertTrue( filepath.is_file() )
        reloaded = EasyWorshipBible( outputFolder, filepath.name )
        reloaded.load()
        self.assertIn( 'MRK', reloaded.books )

    def getMarkersAndTexts(self, bible, BBB:str) -> list[tuple[str,str]]:
        """ Just the paragraph and verse lines, etc., in order. """
        return [(entry.getMarker(),entry.getCleanText()) for entry in bible.books[BBB]._processedLines
                    if entry.getMarker() in ('p','m','q1','s1','c','v','v~','NEW')]

    def test_USXUnknownParagraphStyle(self) -> None:
        # Mission-critical mode (as used by the Bible Drop Box) leaves out paragraphs with unknown styles, but must never lose any verses
        body = """<chapter number="1" style="c"/>
<para style="p"><verse number="1" style="v"/>One.</para>
<para style="NEW" status="unknown">Another draft.</para>
<para style="NEW" status="unknown">More of one. <verse number="2" style="v"/>Two. <verse number="3" style="v"/>Three.</para>
<para style="NEW"><verse number="4" style="v"/>Four.</para>
<para style="p"><verse number="5" style="v"/>Five.</para>"""
        self.write( 'MRK.usx', makeUSX( 'MRK', body ) )
        for missionCriticalFlag in (False,True):
            with self.subTest( missionCriticalFlag=missionCriticalFlag ):
                savedFlag = BibleOrgSysGlobals.missionCriticalFlag
                BibleOrgSysGlobals.setMissionCriticalFlag( missionCriticalFlag )
                try:
                    bible = USXXMLBible( self.sourceFolder )
                    bible.load()
                    for V,text in (('2','Two.'),('3','Three.'),('4','Four.'),('5','Five.')):
                        self.assertEqual( getText( bible, 'MRK', '1', V ), text )
                    texts = ' '.join( text for _marker,text in self.getMarkersAndTexts( bible, 'MRK' ) )
                    self.assertIn( 'More of one.', texts )
                    self.assertEqual( 'Another draft.' in texts, not missionCriticalFlag )
                    errors = str( bible.books['MRK'].checkResultsDictionary['Priority Errors'] )
                    self.assertEqual( 'Left out' in errors, missionCriticalFlag )

                    outputFolder = self.tempFolder.joinpath( f'Exports{missionCriticalFlag}' )
                    for functionName in ('toUSFM3','toUSXXML','toOSISXML'):
                        getattr( bible, functionName )( outputFolder.joinpath( functionName ) )
                        exported = ''.join( filepath.read_text( encoding='utf-8-sig' ) for filepath in outputFolder.joinpath( functionName ).glob( '**/*' )
                                            if filepath.suffix.lower() in ('.usfm','.sfm','.usx','.xml') )
                        for text in ('More of one.','Two.','Three.','Four.','Five.'): self.assertIn( text, exported, functionName )
                finally: BibleOrgSysGlobals.setMissionCriticalFlag( savedFlag )

    # Unbound Bible
    def test_UnboundBible(self) -> None:
        header = '#THE UNBOUND BIBLE (www.unboundbible.org)\r\n#name\tEnglish: Test\r\n#filetype\tUnmapped-BCVS\r\n#copyright\tPublic Domain.\r\n#abbreviation\t\r\n#language\teng\r\n#note\t\r\n'
        verses = '#columns\torig_book_index\torig_chapter\torig_verse\torig_subverse\torder_by\ttext\r\n08O\t1\t1\t\t10\tText of Ruth.\r\n41N\t1\t1\t\t20\tText of Mark.\r\n'
        for folder in ('','test/'):
            with self.subTest( folder=folder ):
                shutil.rmtree( self.sourceFolder )
                self.write( f'{folder}Readme.txt', 'The file ending in .html gives any known version details' )
                self.write( f'{folder}test.html', '<html></html>' )
                self.write( f'{folder}book_names.txt', '08O\tRuth\r\n41N\tMark\r\n' )
                self.write( f'{folder}test_mapping_to_NRSVA.txt', '#columns\r\n' )
                self.write( f'{folder}test_utf8_mapped_to_NRSVA.txt', '\r\n' + header )
                self.write( f'{folder}test_utf8.txt', header + verses )
                bible = self.loadUnknown()
                self.assertIsInstance( bible, UnboundBible )
                self.assertEqual( list(bible.books), ['RUT','MRK'] )
                self.assertEqual( getText( bible, 'MRK' ), 'Text of Mark.' )

    # OSIS
    def test_prettyPrintedOSISParagraphs(self) -> None:
        verses = [f'<verse sID="Mark.1.{v}" osisID="Mark.1.{v}"/>\n   Text {v}.\n   <verse eID="Mark.1.{v}"/>\n' for v in (1,2,3,4)]
        chapterStart, chapterEnd = '<div type="book" osisID="Mark">\n<chapter osisID="Mark.1">\n', '</chapter>\n</div>'
        expected = [('c','1'),('p',''),('v','1'),('v~','Text 1.'),('v','2'),('v~','Text 2.'),('p',''),('v','3'),('v~','Text 3.'),('v','4'),('v~','Text 4.')]
        for name,separator in (('Spaced','\n   '),('Compact','')):
            with self.subTest( name=name ):
                filepath = self.write( 'Mark.xml', makeOSIS( f'{chapterStart}<p>{separator}{verses[0]}{verses[1]}</p>\n<p>{separator}{verses[2]}{verses[3]}</p>\n{chapterEnd}' ) )
                bible = OSISXMLBible( filepath.parent, filepath.name )
                bible.load()
                self.assertEqual( self.getMarkersAndTexts( bible, 'MRK' ), expected )

    # USFM
    def test_unclosedFormattingInNotes(self) -> None:
        bible = self.loadUSFM( '\\id MRK\n\\c 1\n\\p\n\\v 1 Text\\f + \\fr 1:1 \\it Manase: \\ft it means \\bd this\\f* here.\n\\v 2 End.\n' )
        noteTexts = [extra.getText() for entry in bible.books['MRK']._processedLines for extra in (entry.getExtras() or ())]
        self.assertEqual( noteTexts, ['+ \\fr 1:1 \\it Manase:\\it* \\ft it means \\bd this\\bd*'] )
        for functionName in ('toOSISXML','toZefaniaXML','toHaggaiXML','toUSXXML','toUSFXXML'):
            with self.subTest( functionName=functionName ):
                outputFolder = self.tempFolder.joinpath( functionName )
                getattr( bible, functionName )( outputFolder )
                filepaths = [filepath for filepath in outputFolder.glob( '**/*' ) if filepath.suffix in ('.usx','.xml')]
                self.assertTrue( filepaths )
                for filepath in filepaths:
                    text = filepath.read_text( encoding='utf-8-sig' )
                    ElementTree.fromstring( text ) # Checks that it's well-formed
                    self.assertIn( 'it means', text )


OT_BOOKS = ('GEN','EXO','LEV','NUM','DEU','JOS','JDG','RUT','SA1','SA2','KI1','KI2','CH1','CH2','EZR','NEH','EST','JOB','PSA','PRO','ECC','SNG',
            'ISA','JER','LAM','EZE','DAN','HOS','JOL','AMO','OBA','JNA','MIC','NAH','HAB','ZEP','HAG','ZEC','MAL')


if __name__ == '__main__':
    unittest.main()
