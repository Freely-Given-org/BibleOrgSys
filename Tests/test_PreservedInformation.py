#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Check that information from other formats is kept when they're loaded, i.e.,
    reference targets, study notes, alternate and published numbers, peripheral divisions, figures, morphology, etc.,
    and that the exports either write it properly or else leave it out (rather than showing USFM markers in the text).
"""
import contextlib
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest
from xml.etree.ElementTree import fromstring

sys.path.append( str( Path( __file__ ).resolve().parent.parent ) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.ESFMBible import ESFMBible
from BibleOrgSys.Formats.HaggaiXMLBible import HaggaiXMLBible
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible
from BibleOrgSys.Formats.SwordResources import filterOSISVerseLine
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USFXXMLBible import USFXXMLBible
from BibleOrgSys.Formats.USXXMLBible import USXXMLBible
from BibleOrgSys.Formats.ZefaniaXMLBible import ZefaniaXMLBible
from BibleOrgSys.Formats.theWordBible import theWordBible
from BibleOrgSys.Internals.InlineMarkup import getFigureFields, simplifyStudyNotes


MARK_USX = '''<?xml version="1.0" encoding="utf-8"?>
<usx version="3.0">
<book code="MRK" style="id">test</book>
<para style="h">Mark</para><para style="mt1">Mark</para>
<periph alt="Cover" id="cover"><para style="ip">Cover text</para></periph>
<chapter number="1" altnumber="9" style="c" sid="MRK 1"/>
<para style="r">(<ref loc="MIC 6:8" gen="true">6:8</ref>; <ref loc="LUK 3:21,22">Luke 3.21,22</ref>)</para>
<para style="p"><verse number="1" altnumber="2" pubnumber="1b" style="v" sid="MRK 1:1"/>In <char style="w" strong="G5485" x-morph="N">grace</char><note caller="-" style="ef" category="People"><char style="fr">1.1 </char><char style="ft">See <ref loc="GEN 2:3">2:3</ref>.</char></note> <optbreak/>and go<figure style="fig" file="a.jpg" size="col" ref="1:1 " alt="Alt text">Cap</figure>. <verse eid="MRK 1:1"/></para>
<table vid="MRK 1:1"><row style="tr"><cell style="tc1" align="start">A <char style="it">b</char> c</cell><cell style="tcr2" align="end"><verse number="2" style="v" sid="MRK 1:2"/>D</cell><cell style="tc3" colspan="2">F</cell></row></table>
<para style="p"><verse number="3" style="v" sid="MRK 1:3"/>End<note caller="-" style="ex"><char style="xo">1.3 </char><char style="xt"><ref loc="GEN 2:5">Gen 2:5</ref></char></note><verse eid="MRK 1:3"/></para>
<chapter eid="MRK 1"/>
</usx>'''

USFX = '''<?xml version="1.0" encoding="utf-8"?>
<usfx xmlns:xsi="http://eBible.org/usfx.xsd"><languageCode>eng</languageCode><book id="MAT"><id id="MAT">Test</id><h>Matthew</h>
<c id="1"/><p><v id="1"/>See <ref tgt="ISA.7.14">7:14</ref>, <ref tgt="ISA.7.14-ISA.7.15">7:14-15</ref>, and <ref tgt="ISA.7.14-ISA.8.2">there</ref>.<ve/></p></book></usfx>'''

ZEFANIA = '''<?xml version="1.0" encoding="utf-8"?>
<XMLBIBLE xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" biblename="Test" type="x-bible"><INFORMATION><title>Test</title></INFORMATION>
<BIBLEBOOK bnumber="40" bname="Matthew"><CHAPTER cnumber="1"><VERS vnumber="1"><gr str="976" rmac="N-NSF">Book</gr> of <gr rmac="N-GSF">birth</gr></VERS></CHAPTER></BIBLEBOOK></XMLBIBLE>'''
HAGGAI = '''<?xml version="1.0" encoding="utf-8"?>
<XMLBIBLE xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="haggai_20130620.xsd" biblename="Test"><INFORMATION><title>Test</title></INFORMATION>
<BIBLEBOOK bnumber="40" bname="Matthew"><CHAPTER cnumber="1"><PARAGRAPH><VERSE vnumber="1"><GRAM str="976" rmac="N-NSF">Book</GRAM> of <GRAM rmac="N-GSF">birth</GRAM></VERSE></PARAGRAPH></CHAPTER></BIBLEBOOK></XMLBIBLE>'''

OSIS = '''<?xml version="1.0" encoding="utf-8"?>
<osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace"><osisText osisRefWork="Bible" xml:lang="he" osisIDWork="TEST"><header>
<work osisWork="TEST"><title>Test Bible</title><rights>Bible rights</rights></work>
<work osisWork="Strong"><title>Lexicon</title><description>A lexicon</description><rights>Lexicon rights</rights></work>
<workPrefix path="//w/@lemma" osisWork="Strong"/></header>
<div type="book" osisID="Ruth"><chapter osisID="Ruth.2"><verse osisID="Ruth.2.1"><w lemma="3045" type="x-ketiv" id="08Zu8">מידע</w><note type="variant"><catchWord>מידע</catchWord><rdg type="x-qere"><w lemma="4129 b" morph="HNcmsa" id="08QyS">מוֹדַ֣ע</w></rdg></note></verse></chapter></div>
</osisText></osis>'''


class PreservedInformationTestCase( unittest.TestCase ):
    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.preloadCommonData()
        cls.tempFolder = Path( tempfile.mkdtemp() )
        cls.USXBible = USXXMLBible( cls.makeFolder( 'usx', 'MRK.usx', MARK_USX ), givenName='Test' )
        cls.USXBible.loadBooks()
        cls.USXBible.abbreviation = 'TST'

    @classmethod
    def tearDownClass(cls) -> None: shutil.rmtree( cls.tempFolder )

    @classmethod
    def makeFolder( cls, name:str, filename:str, contents:str ) -> Path:
        folder = cls.tempFolder.joinpath( name )
        folder.mkdir()
        folder.joinpath( filename ).write_text( contents, encoding='utf-8' )
        return folder

    def getEntries( self, bible, BBB:str ) -> list[tuple[str,str]]:
        if not bible.books[BBB]._processedFlag: bible.books[BBB].processLines()
        return [(entry.getMarker(),entry.getOriginalText() or '') for entry in bible.books[BBB]._processedLines if '¬' not in entry.getMarker()]

    def export( self, exportName:str, pattern:str, bible=None ) -> str:
        """ Do the export and return the text from the first file that matches the pattern """
        outputFolder = Path( tempfile.mkdtemp( dir=self.tempFolder ) )
        getattr( bible or self.USXBible, exportName )( outputFolder )
        filepath = sorted( outputFolder.glob( f'**/{pattern}' ) )[0]
        if filepath.suffix in ('.SQLite3','.mybible'):
            database = sqlite3.connect( filepath )
            table = 'verses' if filepath.suffix == '.SQLite3' else 'Bible'
            result = '\n'.join( str( row[-1] ) for row in database.execute( f'SELECT * FROM {table}' ) )
            database.close()
            return result
        return filepath.read_text( encoding='utf-8-sig' )


    def test_USX_import(self) -> None:
        entries = self.getEntries( self.USXBible, 'MRK' )
        self.assertIn( ('periph','Cover|id="cover"'), entries )
        self.assertIn( ('ip','Cover text'), entries )
        self.assertIn( ('c~','\\ca 9\\ca*'), entries )
        self.assertIn( ('r','(\\ref 6:8|MIC 6:8\\ref*; \\ref Luke 3.21,22|LUK 3:21,22\\ref*)'), entries )
        verse1 = next( text for marker,text in entries if marker=='v~' )
        for field in ( '\\va 2\\va*', '\\vp 1b\\vp*', '\\w grace|strong="G5485" x-morph="N"\\w*', '\\ef - \\cat People\\cat*\\fr 1.1',
                       'See \\ref 2:3|GEN 2:3\\ref*.', ' //and', '\\fig Cap|src="a.jpg" size="col" ref="1:1" alt="Alt text"\\fig*' ):
            self.assertIn( field, verse1 )

    def test_clean_text(self) -> None:
        cleanTexts = [entry.getCleanText() for entry in self.USXBible.books['MRK']._processedLines if entry.getMarker() in ('r','v~','tr','periph')]
        self.assertEqual( [' '.join( text.split() ) for text in cleanTexts], ['Cover', '(6:8; Luke 3.21,22)', 'In grace and go.', 'A b c', 'D F', 'End'] )

    def test_USX_round_trip(self) -> None:
        xml = self.export( 'toUSXXML', '*.usx' )
        fromstring( xml ) # Check that it's well-formed
        for field in ( '<periph alt="Cover" id="cover">', '<chapter number="1" style="c" altnumber="9" sid="MRK 1" />',
                       '(<ref loc="MIC 6:8">6:8</ref>; <ref loc="LUK 3:21">Luke 3.21</ref>,<ref loc="LUK 3:22">22</ref>)',
                       '<verse number="1" style="v" altnumber="2" pubnumber="1b" sid="MRK 1:1" />',
                       '<note caller="-" style="ef" category="People">', 'See <ref loc="GEN 2:3">2:3</ref>.', '<optbreak/>and',
                       '<figure style="fig" file="a.jpg" size="col" ref="1:1" alt="Alt text">Cap</figure>',
                       '<note caller="-" style="ex">', '<ref loc="GEN 2:5">Gen 2:5</ref>', 'colspan="2">F' ):
            self.assertIn( field, xml )
        self.assertNotIn( '\\', xml )

    def test_exports_without_leftovers(self) -> None:
        for exportName, pattern in ( ('toUSX2XML','*.usx'), ('toUSFXXML','*.xml'), ('toOSISXML','*.xml'), ('toZefaniaXML','*.xml'), ('toHaggaiXML','*.xml'),
                                     ('toHTML5','*MRK.html'), ('toMarkdown','*MRK.md'), ('toText','*MRK.txt'), ('toVPL','*.txt'), ('toYET','*.yet'),
                                     ('totheWord','*.nt'), ('toMySword','*.mybible'), ('toMyBible','*.SQLite3'), ('toSPB','*.spb'), ('toOnlineBible','*.exp') ):
            with self.subTest( exportName=exportName ):
                text = self.export( exportName, pattern )
                self.assertIn( 'grace', text )
                self.assertNotRegex( text, r'\\(?:\+?ref|cat|ef|ex|va|ca|vp|tc)\b|ENCODING ERROR|People(?! around)|\|GEN|\|id=' )
                if exportName not in ('toUSX2XML','toUSFXXML'): self.assertNotRegex( text, r'(?<=\s)//and|<optbreak' )
                self.assertNotRegex( text, r'\btc3-4\b' )

    def test_alternate_verse_numbers_are_in_brackets(self) -> None:
        for exportName, pattern in ( ('toVPL','*.txt'), ('toSPB','*.spb'), ('totheWord','*.nt'), ('toMyBible','*.SQLite3'), ('toZefaniaXML','*.xml') ):
            with self.subTest( exportName=exportName ): self.assertIn( '(2)', self.export( exportName, pattern ) )

    def test_USFM2_figure(self) -> None:
        self.assertIn( '\\fig Alt text|a.jpg|col|||Cap|1:1\\fig*', self.export( 'toUSFM2', '*.usfm' ) )
        self.assertEqual( getFigureFields( '|a.jpg|col|||Cap|1:1' ), ['','a.jpg','col','','','Cap','1:1'] )

    def test_simplifyStudyNotes(self) -> None:
        self.assertEqual( simplifyStudyNotes( 'A\\ef - \\cat People\\cat*\\ft See \\+ref 2:3|GEN 2:3\\+ref*\\ef* b\\efe + \\ft E\\efe* c\\ex - \\xt F\\ex* \\em d\\em*' ),
                          'A\\f - \\ft See 2:3\\f* b\\fe + \\ft E\\fe* c\\x - \\xt F\\x* \\em d\\em*' )


    def test_USFX(self) -> None:
        bible = USFXXMLBible( self.makeFolder( 'usfx', 'test_usfx.xml', USFX ), 'test_usfx' )
        bible.load()
        self.assertIn( ('v~','See \\ref 7:14|ISA 7:14\\ref*, \\ref 7:14-15|ISA 7:14-15\\ref*, and \\ref there|ISA 7:14-8:2\\ref*.'), self.getEntries( bible, 'MAT' ) )

    def test_USFX_endnote_export(self) -> None:
        bible = USFMBible( self.makeFolder( 'endnote', '41MATTEST.SFM', '\\id MAT\n\\c 1\n\\p\n\\v 1 One\\fe + \\fr 1:1 \\ft An endnote.\\fe* two.\n' ), givenAbbreviation='TST' )
        bible.load()
        self.assertRegex( self.export( 'toUSFXXML', '*.xml', bible ), r'One<fe caller="\+"><fr>1:1 </fr><ft>An endnote\.</ft></fe> two\.' )

    def test_morphology(self) -> None:
        for name, cls, xml in ( ('Zefania',ZefaniaXMLBible,ZEFANIA), ('Haggai',HaggaiXMLBible,HAGGAI) ):
            with self.subTest( name=name ):
                bible = cls( self.makeFolder( name, f'{name}.xml', xml ), f'{name}.xml' )
                bible.load()
                self.assertIn( ('v~','\\w Book|strong="G976" x-morph="robinson:N-NSF"\\w* of \\w birth|x-morph="robinson:N-GSF"\\w*'), self.getEntries( bible, 'MAT' ) )

    def test_theWord_web_link(self) -> None:
        lines = ['See <a href="https://Example.org/a">the notes</a> here.'] + ['Text.']*7956 # The NT has 7,957 lines
        bible = theWordBible( self.makeFolder( 'theWord', 'Test.nt', '\n'.join( lines ) + '\n\nabout=Test\n' ), 'Test.nt' )
        bible.load()
        self.assertIn( ('v~','See \\jmp the notes|link-href="https://Example.org/a"\\jmp* here.'), self.getEntries( bible, 'MAT' ) )
        entry = next( entry for entry in bible.books['MAT']._processedLines if entry.getMarker()=='v~' )
        self.assertEqual( entry.getCleanText(), 'See the notes here.' )

    def test_OSIS(self) -> None:
        folder = self.makeFolder( 'osis', 'Ruth.xml', OSIS )
        for useRust in (True,False):
            with self.subTest( useRust=useRust ):
                bible = OSISXMLBible( folder, givenName='Test' )
                if useRust: bible.load()
                else: # Force the Python fallback
                    from unittest.mock import patch
                    with patch( 'BibleOrgSys.Formats.OSISXMLBible.parseOsis', side_effect=RuntimeError( 'test' ) ): bible.load()
                self.assertEqual( bible.suppliedMetadata['OSIS']['Rights'], 'Bible rights' )
                self.assertEqual( bible.suppliedMetadata['OSIS']['Title'], 'Test Bible' )
                self.assertNotIn( 'Description', bible.suppliedMetadata['OSIS'] )
                self.assertEqual( bible.suppliedMetadata['OSISOtherWorks']['Strong']['Rights'], 'Lexicon rights' )
                self.assertIsNone( bible.getSetting( 'Strong' ) ) # Used by toMyBible to mean something else
                exportFolder = self.makeFolder( f'MyBible{useRust}', 'unused.txt', '' )
                self.assertTrue( bible.toMyBible( exportFolder ) )
                with contextlib.closing( sqlite3.connect( next( Path( exportFolder ).rglob( '*.SQLite3' ) ) ) ) as connection:
                    self.assertEqual( connection.execute( "SELECT value FROM info WHERE name='strong_numbers'" ).fetchall(), [('true',)] )
                    self.assertIn( '<S>3045</S>', connection.execute( 'SELECT text FROM verses' ).fetchone()[0] )
                verse = next( text for marker,text in self.getEntries( bible, 'RUT' ) if marker=='v~' )
                self.assertIn( 'x-id="08Zu8"\\w*', verse )
                self.assertIn( '\\fqa \\+w מוֹדַ֣ע|strong="4129 b" x-morph="HNcmsa" x-id="08QyS"\\+w*\\fqa*', verse )
                notes = [extra.getText() for entry in bible.books['RUT']._processedLines for extra in entry.getExtras() or () if extra.getType()=='fn']
                self.assertEqual( notes, ['+ \\fq מידע\\fq* \\fqa מוֹדַ֣ע\\fqa*'] ) # The word isn't doubled

    def test_Sword_words(self) -> None:
        def convert( text:str ) -> str: return filterOSISVerseLine( text, 'TEST', 'GEN', '1', '1' )
        self.assertEqual( convert( '<w savlm="strong:G3588 lemma.TR:ο" src="1" morph="robinson:T-NSM">the</w> <w savlm="strong:G2316">God</w>' ),
                          '\\w the|strong="G3588" lemma="ο" x-morph="robinson:T-NSM" x-src="1"\\w* \\w God|strong="G2316"\\w*' )
        self.assertEqual( convert( '<w lemma="strong:H0853" src="3"/>went' ), '\\str H0853\\str*went' ) # There's no word to attach it to

    def test_ESFM_deuterocanonical_word_table(self) -> None:
        folder = self.makeFolder( 'dc', 'X_DC_word_table.tsv', 'Ref\tWord\nTOB_1:1w1\tbook\n' )
        bible = ESFMBible( folder )
        bible.sourceFolder, bible.OTsourceFolder, bible.NTsourceFolder = None, str( self.tempFolder ), str( folder )
        bible.loadESFMWordFile( 'X_DC_word_table.tsv' )
        self.assertEqual( len(bible.ESFMWordTables['X_DC_word_table.tsv']), 2 )

    def test_warning_about_alignments(self) -> None:
        bible = USFMBible( self.makeFolder( 'aligned', '41-MAT.usfm', '\\id MAT\n\\usfm 3.0\n\\c 1\n\\p\n\\v 1 \\zaln-s |x-strong="G09760" x-lemma="βίβλος" x-morph="Gr,N,,,,,NFS," x-occurrence="1" x-occurrences="1" x-content="βίβλος"\\*\\w Book|x-occurrence="1" x-occurrences="1"\\w*\\zaln-e\\*.\n' ), givenAbbreviation='TST' )
        bible.load()
        with self.assertLogs( level='WARNING' ) as logs: self.export( 'toUSFM3', '*.usfm', bible )
        self.assertTrue( any( 'alignments in 1 book(s) (MAT)' in message for message in logs.output ), logs.output )


if __name__ == '__main__':
    unittest.main()
