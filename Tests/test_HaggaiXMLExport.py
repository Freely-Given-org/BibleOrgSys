"""
Tests for the Haggai XML export (createHaggaiXMLFile in Formats/HaggaiXMLBible.py),
    and for loading the export back in (HaggaiXMLBible).
"""
import unittest
import shutil
import tempfile
from pathlib import Path
import xml.etree.ElementTree as ET

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.HaggaiXMLBible import HaggaiXMLBible, HAGGAI_MARKUP
from BibleOrgSys.Formats.ZefaniaXMLBible import convertUSFMCharacterMarkersToZefania, ZEFANIA_NOTE_PLACEHOLDER
from BibleOrgSys.Formats.USFMBible import USFMBible
from Tests.test_ZefaniaXMLExport import SAMPLE_USFM

SCHEMA_FILEPATH = Path( __file__ ).parent.parent.joinpath( 'ExternalSchemas', 'haggai_20130620.xsd' )


class HaggaiHelpersTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_HaggaiXMLExport', '0.1' )

    def test_characterMarkers(self) -> None:
        def convert( text:str, context:str='VERSE' ) -> str: return convertUSFMCharacterMarkersToZefania( text, context, HAGGAI_MARKUP )
        self.assertEqual( convert( 'He said \\wj Come\\wj* now' ), 'He said <STYLE id="cl:wordsOfJesus">Come</STYLE> now' )
        self.assertEqual( convert( '\\add a \\+nd LORD\\+nd* b\\add*' ), '<STYLE fs="italic">a <STYLE fs="divineName">LORD</STYLE> b</STYLE>' )
        self.assertEqual( convert( '\\bdit x\\bdit* y\\sup e\\sup*' ), '<STYLE fs="bold"><STYLE fs="italic">x</STYLE></STYLE> y<STYLE fs="super">e</STYLE>' )
        self.assertEqual( convert( '\\w rise|strong="H3320"\\w*' ), '<GRAM str="3320">rise</GRAM>' )
        # GRAM isn't allowed in STYLE or CAPTION elements so the word just keeps its text
        self.assertEqual( convert( '\\it a \\+w rise|strong="H3320"\\+w*\\it*' ), '<STYLE fs="italic">a rise</STYLE>' )
        self.assertEqual( convert( '\\w rise|strong="H3320"\\w*', 'CAPTION' ), 'rise' )
        # Styles are closed around notes
        self.assertEqual( convert( f'\\wj a{ZEFANIA_NOTE_PLACEHOLDER} b\\wj*' ),
                          f'<STYLE id="cl:wordsOfJesus">a</STYLE>{ZEFANIA_NOTE_PLACEHOLDER}<STYLE id="cl:wordsOfJesus"> b</STYLE>' )


class HaggaiExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_HaggaiXMLExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( SAMPLE_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        cls.result = bible.toHaggaiXML( cls.tempFolder.joinpath( 'out' ),
                                validationSchema=str(SCHEMA_FILEPATH) if shutil.which( 'xmllint' ) else None )
        cls.xmlFilepath = next( filepath for filepath in cls.tempFolder.joinpath( 'out' ).iterdir() if filepath.suffix != '.zip' )
        cls.root = ET.parse( cls.xmlFilepath ).getroot()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def test_validates(self) -> None:
        self.assertEqual( self.root.tag, 'XMLBIBLE' )
        if shutil.which( 'xmllint' ):
            self.assertEqual( self.result[0], 0, self.result )

    def test_structure(self) -> None:
        book = self.root.find( 'BIBLEBOOK' )
        self.assertEqual( (book.get('bnumber'), book.get('bsname')), ('19', 'Ps') )
        # The book title and introduction come before the chapters
        self.assertEqual( [child.tag for child in book], ['CAPTION','PROLOG','CHAPTER','CHAPTER'] )
        self.assertEqual( book.find('CAPTION').text, 'Psalms' )
        self.assertIn( 'songs & prayers', ''.join( book.find('PROLOG').itertext() ) )
        chapters = book.findall( 'CHAPTER' )
        # The section heading, then a new paragraph at \\p (Haggai only has one verse number for 3-4)
        self.assertEqual( [child.tag for child in chapters[0]], ['CAPTION','PARAGRAPH','PARAGRAPH'] )
        self.assertEqual( [[verse.get('vnumber') for verse in paragraph] for paragraph in chapters[0].findall('PARAGRAPH')], [['1','2'], ['3']] )
        self.assertEqual( chapters[1].find('CAPTION').text, 'For the director.' )

    def test_verses(self) -> None:
        verses = list( self.root.iter( 'VERSE' ) )
        verse1 = verses[0]
        self.assertIsNotNone( verse1.find('BR') ) # The q2 line
        self.assertEqual( ''.join( verse1.find('NOTE').itertext() ), 'Or, happy is the one.' )
        self.assertEqual( verse1.find('NOTE/STYLE').get('fs'), 'italic' )
        xrefNote = verses[1].find( 'NOTE' )
        self.assertEqual( (xrefNote.get('type'), xrefNote.find('XREF').text), ('crossReference', 'Ps 119:1-2; Gen 1:1.') )
        self.assertEqual( verses[1].find('STYLE').get('fs'), 'divineName' )
        self.assertIn( 'tree < planted >', ''.join( verses[2].itertext() ) )
        # The footnote in the Psalm title goes at the start of the next verse
        self.assertEqual( verses[3][0].tag, 'NOTE' )
        self.assertEqual( verses[3].find('STYLE').get('id'), 'cl:wordsOfJesus' )
        self.assertEqual( verses[4].find('GRAM').get('str'), '3320' )

    def test_loadBack(self) -> None: # Load the export back in with our Haggai reader
        bible = HaggaiXMLBible( str(self.xmlFilepath.parent), self.xmlFilepath.name )
        bible.load()
        entries = [(entry.getMarker(), entry.getAdjustedText(), [(extra.getType(),extra.getText()) for extra in (entry.getExtras() or [])])
                        for entry in bible.books['PSA']._processedLines if entry.getMarker()[0] not in '¬' and entry.getMarker() not in ('v=','c#','intro','chapters','headers')]
        self.assertEqual( entries[:2], [('mt1', 'Psalms', []), ('ip', 'The \\it Psalms\\it* are songs & prayers.', [])] )
        self.assertIn( ('d', 'The two ways', []), entries ) # Haggai captions have no level, so a caption before the first verse of a Psalm is taken as its title
        self.assertIn( ('v~', 'Blessed is the man who doesn’t walk in the counsel of the wicked,', [('fn', '+ \\ft Or, \\+it happy\\+it* is the one.')]), entries )
        self.assertIn( ('m', '', []), entries ) # The poetry line break
        self.assertIn( ('v~', 'but his delight is in \\nd Yahweh\\nd*’s law.', [('xr', '- \\xt Ps 119:1-2; Gen 1:1.')]), entries )
        self.assertIn( ('v', '3', []), entries )
        self.assertIn( ('d', 'For the director.', []), entries )
        self.assertIn( ('v~', 'Why do the \\wj nations\\wj* rage?', [('fn', '+ \\ft A title note.')]), [(m,t.strip(),x) for m,t,x in entries] )
        self.assertIn( ('v~', 'The kings rise up.', [('ww', 'rise|strong="H3320"')]), entries )
