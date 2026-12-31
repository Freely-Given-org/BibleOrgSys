"""
Tests for the theWord export (createTheWordModule in Formats/theWordBible.py),
    and for loading theWord modules (including the export) with theWordBible.
"""
import unittest
import shutil
import tempfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Internals.NotKept import takeNotKeptCounts
from BibleOrgSys.Formats.theWordBible import handleRTFLine, theWordBible, theWordXrefTags, makeTheWordBookNameMap, \
                    theWordAdjustLine, _appendTheWordBreak, theWordOTBookLines, theWordOTTotalLines, theWordNTTotalLines, \
                    THEWORD_XREFS_RE, _convertTheWordXrefs, THEWORD_WORD_TAGS_RE, _convertTheWordWordTags
from BibleOrgSys.Formats.USFMBible import USFMBible
from Tests.test_ZefaniaXMLExport import SAMPLE_USFM

PSA_START_LINE = sum( theWordOTBookLines[:18] ) # Line index of Psalm 1:1 in a theWord .ot file

# A small hand-made NT module (MAT 1:1-5 then blank lines) in the styles found in real theWord modules
SAMPLE_THEWORD_LINES = [
    '<TS>The Genealogy<Ts>The book of the <FI>genealogy<Fi> of Jesus Christ.<RF>Or, <i>birth</i>.<Rf><CM>',
    'Abraham became the father of Isaac.<RX 1.21.3><RX 1.25.26-28>',
    '<sup>(3-4)</sup> Judah became the father of Perez &amp; Zerah.',
    '',
    '<PI>A poetry line<CI><PI2>and another one.<CL>',
    'βιβλος<WG976><WTN-NSF> γενεσεως,<WG1078>', # Strong's numbers and morphology after the words
    ]
SAMPLE_THEWORD_INFO = ['title=Sample Bible', 'short.title=SMPL', 'about=First line\\', 'second line', 'lang=en']


def getEntries( bible, BBB:str ) -> list[tuple[str,str]]:
    """ Return the (marker, text) entries of the book without the added BOS markers. """
    return [(entry.getMarker(), entry.getAdjustedText()) for entry in bible.books[BBB]._processedLines
                if entry.getMarker()[0] != '¬' and entry.getMarker() not in ('v=','c#','intro','chapters','headers','id','h')]


class theWordHelpersTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_theWordExport', '0.1' )
        cls.bookNameMap = makeTheWordBookNameMap()

    def test_xrefTags(self) -> None:
        self.assertEqual( theWordXrefTags( 'Ps 90:2; Isa 40:21-22; Heb 1:10; 11:3', 'GEN', self.bookNameMap ),
                            '<RX 19.90.2><RX 23.40.21-22><RX 58.1.10><RX 58.11.3>' ) # 11:3 stays in Hebrews
        self.assertEqual( theWordXrefTags( 'Mat 5:3, 5.', 'GEN', self.bookNameMap ), '<RX 40.5.3><RX 40.5.5>' ) # 5 is a verse
        self.assertEqual( theWordXrefTags( '1.Chron. 3.4.', 'GEN', self.bookNameMap ), '<RX 13.3.4>' )
        self.assertEqual( theWordXrefTags( 'Chap. 18.4.', 'EXO', self.bookNameMap ), '<RX 2.18.4>' ) # The same book
        self.assertEqual( theWordXrefTags( '2:4', 'JHN', self.bookNameMap ), '<RX 43.2.4>' )
        self.assertIsNone( theWordXrefTags( 'Rom 3', 'GEN', self.bookNameMap ) ) # No chapter-only references
        self.assertIsNone( theWordXrefTags( 'Xyz 3:4', 'GEN', self.bookNameMap ) )

    def test_appendBreak(self) -> None:
        self.assertEqual( _appendTheWordBreak( 'text ', '<CM>' ), 'text<CM>' )
        self.assertEqual( _appendTheWordBreak( 'text<CM>', '<CI>' ), 'text<CM>' ) # Already have a paragraph break
        self.assertEqual( _appendTheWordBreak( 'text<CL>', '<CM>' ), 'text<CM>' ) # A paragraph is stronger than a line break

    def test_adjustLine(self) -> None:
        self.assertEqual( theWordAdjustLine( 'GEN', '1', '1', 'a < b' ), 'a &lt; b' )
        self.assertEqual( theWordAdjustLine( 'GEN', '1', '1', 'Text\\f + \\fr 1:1 \\ft Or, \\fq happy\\fq* one.\\f* more' ),
                            'Text<RF>Or, <i>happy</i> one.<Rf> more' )
        self.assertEqual( theWordAdjustLine( 'GEN', '1', '1', 'Text\\x - \\xo 1:1 \\xt Ps 1:2\\x* more' ), 'Text<RX 19.1.2> more' )
        self.assertEqual( theWordAdjustLine( 'GEN', '1', '1', 'Text\\x - \\xt See elsewhere\\x*' ), 'Text<RF>See elsewhere<Rf>' ) # Kept as a note
        self.assertEqual( theWordAdjustLine( 'GEN', '1', '1', 'Empty\\x +\\x* xref' ), 'Empty xref' )
        self.assertEqual( theWordAdjustLine( 'GEN', '1', '1', 'the \\nd Lord\\nd* \\sup th\\sup*' ), 'the <font size=-1>Lord</font> <sup>th</sup>' )
        self.assertEqual( theWordAdjustLine( 'GEN', '1', '1', 'an \\xyz unknown\\xyz* marker' ), 'an unknown marker' ) # Keep the text

    def test_readerConversions(self) -> None:
        self.assertEqual( THEWORD_XREFS_RE.sub( _convertTheWordXrefs, 'a<RX 1.2.3-4:5><RX 19.1.2-ff> b<RX 40.1.2b-4> c<RX43.1.1>' ),
                            'a\\x - \\xt Gen 2:3-4:5; Ps 1:2ff\\x* b\\x - \\xt Matt 1:2b-4\\x* c\\x - \\xt John 1:1\\x*' )
        self.assertEqual( THEWORD_WORD_TAGS_RE.sub( _convertTheWordWordTags, 'βιβλος<WG976><WTN-NSF> αβρααμ,<WG11> up' ),
                            '\\w βιβλος|strong="G976" x-morph="N-NSF"\\w* \\w αβρααμ|strong="G11"\\w*, up' )


class theWordExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_theWordExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( SAMPLE_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        cls.result = bible.totheWord( cls.tempFolder.joinpath( 'out' ) )
        cls.filepath = cls.tempFolder.joinpath( 'out', 'TEST.ot' ) # Only OT books, so an OT module
        cls.fileText = cls.filepath.read_text( encoding='utf-8' )
        cls.lines = cls.fileText.lstrip( '﻿' ).split( '\n' )

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_structure(self) -> None:
        self.assertTrue( self.result )
        self.assertTrue( self.fileText.startswith( '﻿' ) ) # theWord needs the BOM
        self.assertTrue( self.tempFolder.joinpath( 'out', 'TEST.ot.zip' ).is_file() )
        self.assertEqual( len(self.lines), theWordOTTotalLines + 3 ) # Verse lines then the information lines
        self.assertEqual( self.lines[theWordOTTotalLines:], ['short.title=TEST', f"publish.date={self.lines[-2].split('=')[1]}", ''] )
        self.assertEqual( sum( 1 for line in self.lines[:theWordOTTotalLines] if line ), 5 )

    def test_verses(self) -> None:
        psalms = self.lines[PSA_START_LINE:]
        self.assertEqual( psalms[0], '<TS1>Psalms<Ts><TS1>The two ways<Ts><CI><PI>Blessed is the man who doesn’t walk in the counsel of the wicked,'
                                        '<RF>Or, <i>happy</i> is the one.<Rf><CI><PI2>nor stand on the path of sinners,' )
        self.assertEqual( psalms[1], 'but his delight is in <font size=-1>Yahweh</font>’s law.<RX 19.119.1-2><RX 1.1.1><CM>' ) # New paragraph after this
        self.assertEqual( psalms[2], '<sup>(3-4)</sup> He will be like a tree &lt; planted &gt; by the streams.' )
        self.assertEqual( psalms[3], '' ) # Covered by the verse bridge (not repeated)
        self.assertEqual( psalms[6], '<TS3>For the director.<RF>A title note.<Rf><Ts>Why do the <FR>nations<Fr> rage?' )
        self.assertEqual( psalms[7], 'The kings rise<WH3320> up.' )

    def test_loadBack(self) -> None: # Load the export back in with our theWord reader
        bible = theWordBible( str(self.filepath.parent), self.filepath.name )
        bible.load()
        self.assertEqual( list(bible.books), ['PSA'] )
        self.assertEqual( bible.suppliedMetadata['theWord']['short.title'], 'TEST' )
        entries = getEntries( bible, 'PSA' )
        self.assertEqual( entries[:16], [('mt1','Psalms'), ('mt1','The two ways'), ('c','1'),
            ('q1',''), ('v','1'), ('v~','Blessed is the man who doesn’t walk in the counsel of the wicked,'), ('q2',''), ('v~','nor stand on the path of sinners,'),
            ('v','2'), ('v~','but his delight is in \\sc Yahweh\\sc*’s law.'),
            ('p',''), ('v','3-4'), ('v~','He will be like a tree < planted > by the streams.'),
            ('c','2'), ('s3','For the director.'), ('p','')] )
        self.assertEqual( entries[16:20], [('v','1'), ('v~','Why do the \\wj nations\\wj* rage?'), ('v','2'), ('v~','The kings rise up.')] )
        self.assertEqual( [entry[0] for entry in entries].count( 'v' ), 5 ) # No empty verses
        extras = [(extra.getType(), extra.getText()) for entry in bible.books['PSA']._processedLines for extra in (entry.getExtras() or [])]
        self.assertIn( ('xr', '- \\xt Ps 119:1-2; Gen 1:1'), extras )
        self.assertIn( ('ww', 'rise|strong="H3320"'), extras ) # The Strong's number comes back


class theWordHeadingsTestCase(unittest.TestCase):
    def load( self, line:str, **ourGlobals ) -> list[tuple[str,str]]:
        lines:list[tuple[str,str]] = []
        class Book:
            def addLine( self, marker:str, text:str ) -> None: lines.append( (marker,' '.join( text.split() )) )
        handleRTFLine( 'test', 'GEN', 1, 1, line, Book(), { 'haveParagraph':False, **ourGlobals } )
        return lines

    def test_first_headings( self ) -> None:
        text = [('p',''),('v','1 One.')]
        self.assertEqual( self.load( '<TS2>The Creation<Ts>One.', hasTS1=False ), [('c','1'),('s2','The Creation')]+text ) # LEB
        self.assertEqual( self.load( '<TS2>The Creation<Ts><TS3>Day One<Ts>One.' ), [('c','1'),('s2','The Creation'),('s3','Day One')]+text )
        self.assertEqual( self.load( '<TS2>To the Romans<Ts>One.', hasTS1=True ), [('mt2','To the Romans'),('c','1')]+text ) # The module has other titles
        self.assertEqual( self.load( '<TS>The Creation<Ts>One.', hasTS1=True ), [('c','1'),('s1','The Creation')]+text )
        self.assertEqual( self.load( '<TS>Genesis<Ts>One.', hasTS=True ), [('mt1','Genesis'),('c','1')]+text ) # e-Sword
        self.assertEqual( self.load( '<TS2>The Gospel of<Ts><TS1>Mark<Ts>One.', hasTS1=True ), [('mt2','The Gospel of'),('mt1','Mark'),('c','1')]+text )

    def test_later_headings( self ) -> None:
        """ Only the first headings can be titles """
        for first,expected in ( ('<TS2>Prologue<Ts>',[('c','1'),('s2','Prologue')]), ('<TS1>Ecclesiastes<Ts1>',[('mt1','Ecclesiastes'),('c','1')]) ):
            self.assertEqual( self.load( f'{first}One.<TS3>Motto<Ts>' ), expected+[('p',''),('v','1 One.'),('s3','Motto')] )


class theWordReaderTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_theWordExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        lines = SAMPLE_THEWORD_LINES + [''] * (theWordNTTotalLines - len(SAMPLE_THEWORD_LINES)) + SAMPLE_THEWORD_INFO
        cls.tempFolder.joinpath( 'sample.nt' ).write_text( '﻿' + '\r\n'.join( lines ) + '\r\n', encoding='utf-8' )
        cls.bible = theWordBible( str(cls.tempFolder), 'sample.nt' )
        cls.bible.load()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_metadata(self) -> None:
        self.assertEqual( self.bible.suppliedMetadata['theWord'],
                            {'title':'Sample Bible', 'short.title':'SMPL', 'about':'First line\\second line', 'lang':'en'} )

    def test_verses(self) -> None:
        self.assertEqual( list(self.bible.books), ['MAT'] ) # Other books are empty
        entries = getEntries( self.bible, 'MAT' )
        self.assertEqual( entries, [('c','1'), ('s1','The Genealogy'), ('p',''),
            ('v','1'), ('v~','The book of the \\add genealogy\\add* of Jesus Christ.'),
            ('p',''), ('v','2'), ('v~','Abraham became the father of Isaac.'),
            ('v','3-4'), ('v~','Judah became the father of Perez & Zerah.'),
            ('q1',''), ('v','5'), ('v~','A poetry line'), ('q2',''), ('v~','and another one.'),
            ('m',''), ('v','6'), ('v~','βιβλος γενεσεως,')] )
        extras = [(extra.getType(), extra.getText()) for entry in self.bible.books['MAT']._processedLines for extra in (entry.getExtras() or [])]
        self.assertIn( ('ww', 'βιβλος|strong="G976" x-morph="N-NSF"'), extras )
        self.assertIn( ('ww', 'γενεσεως|strong="G1078"'), extras )
        self.assertIn( ('xr', '- \\xt Gen 21:3; Gen 25:26-28'), extras )
        self.assertIn( ('fn', '+ \\ft Or, \\it birth\\it*.'), extras )


class theWordModuleTagsTestCase(unittest.TestCase):
    """ Lines in the styles found in particular theWord modules """

    def convert( self, line:str, BBB:str='MAT', C:int=2, V:int=1, name:str='test' ) -> list:
        class Collector:
            def __init__( self ) -> None: self.lines = []
            def addLine( self, marker, text ) -> None: self.lines.append( f'{marker} {text}'.rstrip() )
        takeNotKeptCounts() # Forget any old ones
        collector = Collector()
        handleRTFLine( name, BBB, C, V, line, collector, {'haveParagraph':False} )
        self.notKept = dict( takeNotKeptCounts() )
        return [entry for entry in collector.lines if entry != f'c {C}']

    def test_wordTags( self ) -> None:
        self.assertEqual( self.convert( '<wt>βιβλος<WG976><WTN-NSF l="βιβλος">, <wt>ο<WG3588><WTT-NSM l="ο">' ),
                    ['v 1 \\w βιβλος|lemma="βιβλος" strong="G976" x-morph="N-NSF"\\w*, \\w ο|lemma="ο" strong="G3588" x-morph="T-NSM"\\w*'] )
        self.assertEqual( self.convert( '<FO>Behold<Fo><WG2400><FO>, a virgin<Fo><WG3933>' ), # Used to give \\w Behold\\qt|strong="G2400"\\w**
                    ['v 1 \\qt \\+w Behold|strong="G2400"\\+w*, a \\+w virgin|strong="G3933"\\+w*\\qt*'] )
        self.assertEqual( self.convert( '<WG1161> In<WG1722> those' ), ['v 1 \\w In|strong="G1161,G1722"\\w* those'] )
        self.assertEqual( self.convert( '<wh>יְשׁוּפְךָ֣<WH7779><l=שׁוף> <wh>עָקֵֽב׃    ס  <WH6119><l=עקב>', 'GEN' ), # The vowel point stays in the word
                    ['v 1 \\w יְשׁוּפְךָ֣|lemma="שׁוף" strong="H7779"\\w* \\w עָקֵֽב|lemma="עקב" strong="H6119"\\w*׃    ס'] )
        self.assertEqual( self.notKept, {} )

    def test_ketivQere( self ) -> None:
        self.assertEqual( self.convert( '<wh><K>הוצא<k><WH3318> <wh><R>הַיְצֵ֣א<r><WH3318> <wh>אִתָּ֑ךְ<WH854>', 'GEN' ),
                    ['v 1 \\w הוצא|strong="H3318"\\w*\\f + \\ft Q \\+w הַיְצֵ֣א|strong="H3318"\\+w*\\f* \\w אִתָּ֑ךְ|strong="H854"\\w*'] )

    def test_alternativeVerseNumbers( self ) -> None:
        for tag in ('<V 32:3>','<A32:3>','<A 32.3>','<WTH32:3> ','<WTH32-3> ','<font color=blue>(32:3)</font> ','<22-Song of Songs.32.03>'):
            with self.subTest( tag ): self.assertEqual( self.convert( f'{tag}Text', 'GEN' ), ['v 1 \\va 32:3\\va* Text'] )
        self.assertEqual( self.convert( '<22-Song of Songs.02.01>Text', 'SNG' ), ['v 1 Text'] ) # It's the same verse
        self.assertEqual( self.notKept, {} )

    def test_variants( self ) -> None:
        self.assertEqual( self.convert( '<V1{>εγινωσκεν<V1}><V2«wt»εγνω«WG1097»«RF q="β."»«Rf»> αυτην' ),
                    ['v 1 εγινωσκεν\\f + \\fq εγινωσκεν \\ft Variant (β.): \\+w εγνω|strong="G1097"\\+w*\\f* αυτην'] )
        self.assertEqual( self.convert( 'τον <V1>| αχας </V1> |<V2> αχαζ | </V2> δε' ), ['v 1 τον αχας\\f + \\fq αχας \\ft Variant: αχαζ\\f* δε'] )
        self.assertEqual( self.convert( '<v>δαυιδ</v><NB>αβ<Nb> <v>δαβιδ</v><NB>τσ<Nb>' ), ['v 1 δαυιδ\\f + \\fq δαυιδ \\ft αβ\\f* δαβιδ\\f + \\fq δαβιδ \\ft τσ\\f*'] )
        self.assertEqual( self.convert( 'τὸν <AF⸂{\\b Βόες... Βόες} WH ] Βοὸς RP>Βόες ἐκ <AF⸀{\\b τῆς} WH ] omit RP>τῆς, Βόες<AU⸃> δὲ' ),
                    ['v 1 τὸν Βόες ἐκ τῆς,\\f + \\fq τῆς \\ft WH ] omit RP\\f* Βόες\\f + \\fq Βόες... Βόες \\ft WH ] Βοὸς RP\\f* δὲ'] )
        self.assertEqual( self.notKept, {} )

    def test_notes( self ) -> None:
        self.assertEqual( self.convert( 'the <z1>edge of the <FI>sword<Fi><z2>.”<RF>Literally “mouth”<Rf>' ), ['v 1 the edge of the \\add sword\\add*.”\\f + \\fq edge of the sword \\ft Literally “mouth”\\f*'] )
        self.assertEqual( self.convert( 'loi.<RX 1.9.6><AX Viis.2:23>' ), ['v 1 loi.\\x - \\xt Gen 9:6; Viis. 2:23\\x*'] )
        self.assertEqual( self.convert( '<CT>aaa part missing<CG> Dhe' ), ['v 1 \\f + \\ft aaa part missing\\f* Dhe'] )

    def test_titlesAndColours( self ) -> None:
        self.assertEqual( self.convert( '<font color=green>«<FI>Salmo<Fi> de David»</font> ¡Oh Jehová!', 'PSA' ), ['d «\\add Salmo\\add* de David»', 'p', 'v 1 ¡Oh Jehová!'] )
        self.assertEqual( self.convert( 'He said, <font color="red">Come.</font>' ), ['v 1 He said, \\wj Come.\\wj*'] )
        self.assertEqual( self.convert( '<font color=green>Come.</font>' ), ['v 1 Come.'] )
        self.assertEqual( self.notKept, {'text colours':1} )


if __name__ == '__main__':
    unittest.main()
