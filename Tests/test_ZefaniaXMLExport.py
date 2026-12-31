"""
Tests for the Zefania XML export (createZefaniaXMLFile and its helpers in Formats/ZefaniaXMLBible.py),
    and for loading the export back in (ZefaniaXMLBible).
"""
import unittest
import shutil
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.ZefaniaXMLBible import convertUSFMCharacterMarkersToZefania, OSISRefToZefaniaScopes, \
                                                escapeXMLText, ZEFANIA_NOTE_PLACEHOLDER, \
                                                ZefaniaXMLBible, getZefaniaStyleMarker, zefaniaScopeToText
from BibleOrgSys.Formats.USFMBible import USFMBible

SCHEMA_FILEPATH = Path( __file__ ).parent.parent.joinpath( 'ExternalSchemas', 'zef2005.xsd' )

SAMPLE_USFM = r"""\id PSA Zefania export test
\h Psalms
\mt1 Psalms
\ip The \bk Psalms\bk* are songs & prayers.
\c 1
\s1 The two ways
\q1
\v 1 Blessed is the man who doesn’t walk in the counsel of the wicked,\f + \fr 1:1 \ft Or, \fq happy\fq* is the one.\f*
\q2 nor stand on the path of sinners,
\v 2 but his delight is in \nd Yahweh\nd*’s law.\x - \xo 1:2 \xt Ps 119:1-2; Gen 1:1.\x*
\p
\v 3-4 He will be like a tree < planted > by the streams.
\c 2
\d For the director.\f + \ft A title note.\f*
\v 1 Why do the \wj nations\wj* rage?
\v 2 The kings \w rise|strong="H3320"\w* up.
"""


class ZefaniaHelpersTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_ZefaniaXMLExport', '0.1' )

    def test_escape(self) -> None:
        self.assertEqual( escapeXMLText( 'a & b < c > "d"' ), 'a &amp; b &lt; c &gt; "d"' )
        self.assertEqual( escapeXMLText( '"d"', escapeQuotes=True ), '&quot;d&quot;' )

    def test_characterMarkers(self) -> None:
        self.assertEqual( convertUSFMCharacterMarkersToZefania( 'No markers' ), 'No markers' )
        self.assertEqual( convertUSFMCharacterMarkersToZefania( 'He said \\wj Come\\wj* now' ), 'He said <STYLE css="color:#FF0000">Come</STYLE> now' )
        self.assertEqual( convertUSFMCharacterMarkersToZefania( '\\add a \\+nd LORD\\+nd* b\\add*' ),
                          '<STYLE css="font-style:italic">a <STYLE id="cl:divineName">LORD</STYLE> b</STYLE>' )
        self.assertEqual( convertUSFMCharacterMarkersToZefania( 'y\\sup e\\sup* \\pn Paul\\pn*' ), 'y<SUP art="x-sup">e</SUP> Paul' )
        self.assertEqual( convertUSFMCharacterMarkersToZefania( '\\w rise|strong="H3320"\\w* \\w up|lemma="up"\\w*' ), '<gr str="3320">rise</gr> up' )

    def test_unbalancedMarkers(self) -> None: # e.g., \\wj continuing over a verse boundary
        self.assertEqual( convertUSFMCharacterMarkersToZefania( 'end\\wj* more' ), '<STYLE css="color:#FF0000">end</STYLE> more' )
        self.assertEqual( convertUSFMCharacterMarkersToZefania( '\\wj start' ), '<STYLE css="color:#FF0000">start</STYLE>' )

    def test_contexts(self) -> None:
        # Styles are closed around notes (which can't go inside STYLE elements)
        self.assertEqual( convertUSFMCharacterMarkersToZefania( f'\\wj a{ZEFANIA_NOTE_PLACEHOLDER} b\\wj*' ),
                          f'<STYLE css="color:#FF0000">a</STYLE>{ZEFANIA_NOTE_PLACEHOLDER}<STYLE css="color:#FF0000"> b</STYLE>' )
        # XREF elements can't contain markup, and note markers are left for the note processing
        self.assertEqual( convertUSFMCharacterMarkersToZefania( '- \\xo 1:1 \\xt \\+bk Ps\\+bk* 1\\xt*', 'XREF' ), '- \\xo 1:1 \\xt Ps 1\\xt*' )
        self.assertEqual( convertUSFMCharacterMarkersToZefania( '\\sup a \\+sup b\\+sup*\\sup*' ), '<SUP art="x-sup">a b</SUP>' )

    def test_readerHelpers(self) -> None:
        self.assertEqual( getZefaniaStyleMarker( 'font-style: italic;', None, None ), 'it' )
        self.assertEqual( getZefaniaStyleMarker( 'color:#FF0000', None, None ), 'wj' )
        self.assertEqual( getZefaniaStyleMarker( None, 'cl:divineName', None ), 'nd' )
        self.assertEqual( getZefaniaStyleMarker( None, None, 'bold' ), 'bd' )
        self.assertIsNone( getZefaniaStyleMarker( 'color:green', None, None ) )
        self.assertEqual( zefaniaScopeToText( '3;19;9-10 5;24;19 ' ), 'LEV 19:9-10; DEU 24:19' )

    def test_scopes(self) -> None:
        self.assertEqual( OSISRefToZefaniaScopes( 'Lev.19.9-Lev.19.10 Deut.24.19' ), ['3;19;9-10', '5;24;19'] )
        self.assertEqual( OSISRefToZefaniaScopes( 'Gen.1 Gen.1.1-Gen.2.3 Xyz.1.1' ), [] ) # Chapters, ranges across chapters and unknown books are left out


class ZefaniaExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_ZefaniaXMLExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( SAMPLE_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        cls.result = bible.toZefaniaXML( cls.tempFolder.joinpath( 'out' ),
                                validationSchema=str(SCHEMA_FILEPATH) if shutil.which( 'xmllint' ) else None )
        cls.xmlFilepath = next( filepath for filepath in cls.tempFolder.joinpath( 'out' ).iterdir() if filepath.suffix != '.zip' )
        cls.root = ET.parse( cls.xmlFilepath ).getroot()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_validates(self) -> None:
        if shutil.which( 'xmllint' ):
            self.assertEqual( self.result[0], 0, self.result )

    def test_structure(self) -> None:
        book = self.root.find( 'BIBLEBOOK' )
        self.assertEqual( book.get('bnumber'), '19' )
        chapters = book.findall( 'CHAPTER' )
        self.assertEqual( [chapter.get('cnumber') for chapter in chapters], ['1','2'] )
        self.assertEqual( [(verse.get('vnumber'),verse.get('enumber')) for verse in chapters[0].findall('VERS')], [('1',None), ('2',None), ('3','4')] )
        # The introduction, and the headings before their verses
        self.assertEqual( [child.tag for child in chapters[0]], ['PROLOG','CAPTION','VERS','VERS','VERS'] )
        self.assertIn( 'songs & prayers', ''.join( chapters[0].find('PROLOG').itertext() ) )
        self.assertEqual( chapters[0].find('CAPTION').get('type'), 'x-h2' )
        self.assertEqual( chapters[1].find('CAPTION').text, 'For the director.' )

    def test_verses(self) -> None:
        verses = self.root.find( 'BIBLEBOOK' ).findall( 'CHAPTER/VERS' )
        verse1 = verses[0]
        self.assertEqual( verse1.find('BR').get('art'), 'x-nl' ) # The q2 line
        self.assertEqual( ''.join( verse1.find('NOTE').itertext() ), 'Or, happy is the one.' )
        self.assertEqual( verse1.find('NOTE/STYLE').text, 'happy' )
        xref = verses[1].find( 'XREF' )
        self.assertEqual( xref.text, 'Ps 119:1-2; Gen 1:1.' )
        self.assertEqual( xref.get('mscope'), '19;119;1-2 1;1;1 ' )
        self.assertEqual( verses[1].find('STYLE').get('id'), 'cl:divineName' )
        self.assertIn( 'tree < planted >', ''.join( verses[2].itertext() ) )
        # The footnote in the Psalm title goes at the start of the next verse
        self.assertEqual( verses[3][0].tag, 'NOTE' )
        self.assertEqual( verses[4].find('gr').get('str'), '3320' )

    def test_loadBack(self) -> None: # Load the export back in with our Zefania reader
        bible = ZefaniaXMLBible( str(self.xmlFilepath.parent), self.xmlFilepath.name )
        bible.load()
        entries = [(entry.getMarker(), entry.getAdjustedText(), [(extra.getType(),extra.getText()) for extra in (entry.getExtras() or [])])
                        for entry in bible.books['PSA']._processedLines if entry.getMarker()[0] not in '¬' and entry.getMarker() not in ('v=','c#','intro','chapters')]
        self.assertEqual( [entry[0] for entry in entries[:5]], ['headers','h','toc2','toc3','mt1'] ) # Has the book names
        self.assertEqual( entries[5], ('ip', 'The \\it Psalms\\it* are songs & prayers.', []) )
        self.assertIn( ('s1', 'The two ways', []), entries )
        self.assertIn( ('v~', 'Blessed is the man who doesn’t walk in the counsel of the wicked,', [('fn', '+ \\ft Or, \\+it happy\\+it* is the one.')]), entries )
        self.assertIn( ('m', '', []), entries ) # The poetry line break
        self.assertIn( ('v~', 'but his delight is in \\nd Yahweh\\nd*’s law.', [('xr', '- \\xt Ps 119:1-2; Gen 1:1.')]), entries )
        self.assertIn( ('v', '3-4', []), entries )
        self.assertIn( ('d', 'For the director.', []), entries )
        self.assertIn( ('v~', 'The kings rise up.', [('ww', 'rise|strong="H3320"')]), entries )
