#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later
#
# test_LoadedInformation.py
#
# Test that information in the source files (including the extra files beside them) is either kept or reported

import sys
import unittest
import contextlib
import io
import logging
import re
import os
from pathlib import Path
import pickle
import tempfile
from types import SimpleNamespace
from unittest import mock

sys.path.append( os.path.abspath( os.path.join( os.path.dirname(__file__), '../' ) ) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Formats.DBLBible import DBLBible
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible
from BibleOrgSys.Formats.PTX7Bible import loadPTXVersifications as loadPTX7Versifications
from BibleOrgSys.Formats.PTX8Bible import loadPTX8Versifications
from BibleOrgSys.Formats.SwordBible import SwordBible
from BibleOrgSys.Formats.SwordModules import OSISVerseImporter
from BibleOrgSys.Formats.theWordBible import handleRTFLine
from BibleOrgSys.Formats.UnboundBible import UnboundBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USFM2Bible import USFM2Bible
from BibleOrgSys.Formats.USFXXMLBible import USFXXMLBible
from BibleOrgSys.Formats.ZefaniaXMLBible import ZefaniaXMLBible
from BibleOrgSys.Internals.NotKept import takeNotKeptCounts
from BibleOrgSys.Internals.CompanionFiles import getCreativeCommonsName, parseCopyrightPage


OSIS = '''<?xml version="1.0" encoding="utf-8"?>
<osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace"><osisText osisRefWork="Bible" xml:lang="he" osisIDWork="TEST"><header>
<work osisWork="TEST"><title>Test Bible</title><contributor role="edt">Editor{0}</contributor><rights>Free</rights></work><work osisWork="Strong"><title>Lexicon</title></work></header>
<div type="book" osisID="{0}"><chapter osisID="{0}.1"><verse osisID="{0}.1.1">Text</verse></chapter></div></osisText></osis>'''
USFM = '\\id {0} <<x>> <y>\n\\h {0}\n\\mt1 {0}\n\\c 1\n\\p\n{1}'
MANIFEST = "dublin_core:\n  identifier: 'abc'\n  title: 'A Bible'\n  issued: '2026-12-08'\nchecking:\n  checking_level: '3'\nprojects: []\n"


COPYRIGHT_PAGE = '''\ufeff<!DOCTYPE html>
<html lang="ab"><head><title>Test Bible, Revised  </title><meta name="keywords" content="Test Bible, Revised, abc, Holy Bible, Scripture" /></head><body>
<ul class='tnav'><li><a href='index.htm'>^</a></li></ul><div class="main"><div class="toc"><a href="https://ebible.org/abc-x">Test Bible, Revised</a></div></br>
<h1 class='gentium'>Test Bible, Revised</h1><h2>The Test Bible in Abecedarian</h2><h2></h2>
<p>copyright © 2014 <a href="http://www.example.com">Example &amp; Co.</a><br />
Language: <a href='http://www.ethnologue.org/language/abc' target='_blank'>Abece (Abecedarian)</a><br />
Dialect: North<br />Translation by:<br />
First Person<br />
Second Person<br />
</p><p>Contributor: Example Group<br /><br />
<p>Shared under <a>http://creativecommons.org/licenses/by-sa/4\u202a.0</a> only.</p>
<p><br/>2025-05-10</p><p><a href='https://eBible.org/find/details.php?id=abc-x'>Updates</a></p>
<div class="fine">HTML generated with <a href='https://haiola.org'>Haiola</a> 25 Dec 2026</div><div class="copyright">Footer</div></div></body></html>'''
DBL_METADATA = '''<?xml version="1.0" encoding="utf-8"?>
<DBLMetadata type="text" typeVersion="1.5" id="b17e" revision="0"><identification><name>Test Bible</name><abbreviation>TB</abbreviation>
<systemId type="paratext" name="abT" fullname="Test" csetid="ff">b17e99</systemId><systemId type="ptreg">uiE</systemId></identification>
<agencies><rightsHolder uid="54" abbr="Ex" url="http://www.example.com">Example, Inc.</rightsHolder><contributor uid="54" content="true" qa="false">Example, Inc.</contributor>
<contributor>Someone</contributor><creator /><rightsAdmin uid="54" url="http://www.example.com">Example, Inc.</rightsAdmin></agencies>
<copyright><statement contentType="xhtml"><p>© 2020 <em>Example</em> &amp; Co.</p></statement></copyright><language><iso>abc</iso><name>Abecedarian</name><scriptDirection>RTL</scriptDirection></language>
<contents><bookList id="1" default="true"><name>Test</name><books><book code="GEN" /></books></bookList></contents></DBLMetadata>'''
STYLES = '''<?xml version="1.0" encoding="utf-8"?>
<stylesheet><property name="direction">rtl</property><property name="font-size" unit="pt">10</property>
<style id="p" publishable="true" versetext="true"><name>p</name><property name="text-align">right</property><property name="text-indent" unit="in">.125</property></style></stylesheet>'''
LDML = '''<ldml><identity><version number="" /><language type="abc" /></identity><collations><defaultCollation>standard</defaultCollation><collation type="standard"><cr>&amp;a &lt; b</cr><s:simple xmlns:s="urn://www.sil.org/ldml/0.1">a
b</s:simple></collation></collations></ldml>'''
USX = '''<?xml version="1.0" encoding="utf-8"?>
<usx version="2.5"><book code="GEN" style="id">Test</book><chapter number="1" style="c" /><para style="p"><verse number="1" style="v" />One <verse number="2\u200f-3" style="v" />Two</para></usx>'''
USFX = '''<?xml version="1.0" encoding="utf-8"?>
<usfx xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="usfx.xsd"><languageCode>abc</languageCode>
<book id="GEN"><id id="GEN">Test</id><h>Genesis</h><c id="1" /><p><v id="1" />One<ve /></p></book></usfx>'''
UNBOUND = '#THE UNBOUND BIBLE (www.unboundbible.org)\n#name\tTest\n#copyright\t\n#columns\torig_book_index\torig_chapter\torig_verse\torig_subverse\torder_by\ttext\n01O\t1\t1\t\t10\tOne.\n01O\t1\t2\t\t20\tTwo.\n'
ZEFANIA = '''<?xml version="1.0" encoding="utf-8"?><XMLBIBLE biblename="Test"><INFORMATION><title>Test</title></INFORMATION>
<BIBLEBOOK bnumber="22" bname="Song of Songs" bsname="Song"><CHAPTER cnumber="1"><VERS vnumber="1">One</VERS></CHAPTER></BIBLEBOOK></XMLBIBLE>'''


class LoadedInformationTests( unittest.TestCase ):
    def setUp( self ) -> None:
        temporaryFolder = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryFolder.cleanup )
        self.folder = Path( temporaryFolder.name )
        self.addCleanup( setattr, BibleOrgSysGlobals, 'maxProcesses', BibleOrgSysGlobals.maxProcesses )
        self.addCleanup( BibleOrgSysGlobals.setMissionCriticalFlag, BibleOrgSysGlobals.missionCriticalFlag )
        logging.disable( logging.CRITICAL )
        self.addCleanup( logging.disable, logging.NOTSET )

    def load( self, bibleClass, files:dict[str,str] ):
        """ Load the files from a new folder """
        folder = Path( tempfile.mkdtemp( dir=self.folder ) )
        for filename,text in files.items(): folder.joinpath( filename ).write_text( text, encoding='utf-8' )
        with contextlib.redirect_stdout( io.StringIO() ):
            bible = bibleClass( folder, 'Test' )
            if hasattr( bible, 'preload' ) and bibleClass is not OSISXMLBible: bible.preload()
            bible.loadBooks()
        return bible

    def loadVerses( self, *verses:str, bibleClass=USFM2Bible ):
        bible = self.load( bibleClass, { '01-GEN.usfm':USFM.format( 'GEN', ''.join( f'\\v {j} {verse}\n' for j,verse in enumerate( verses, start=1 ) ) ) } )
        return bible.books['GEN']


    def test_OSIS_header_with_several_processes( self ) -> None:
        files = { f'{code}.xml':OSIS.format( code ) for code in ('Gen','Exod','Ruth','Jonah') }
        results = []
        for numProcesses in (1,3):
            BibleOrgSysGlobals.maxProcesses = numProcesses
            bible = self.load( OSISXMLBible, { **files, 'VerseMap.xml':'<x/>' } )
            self.assertEqual( list( bible.books ), ['GEN','EXO','RUT','JNA'] )
            self.assertEqual( bible.suppliedMetadata['OSIS']['Rights'], 'Free' )
            self.assertIn( 'Strong', bible.suppliedMetadata['OSISOtherWorks'] )
            self.assertEqual( [field['text'] for field in bible.suppliedMetadata['OSISHeader']['Fields'] if field['tag']=='contributor'],
                                ['EditorGen','EditorExod','EditorRuth','EditorJonah'] ) # But the title, etc. are only there once
            self.assertEqual( bible.getNotKeptCounts().get( 'unused files (‘VerseMap.xml’)' ), 1 )
            results.append( (bible.suppliedMetadata, bible.settingsDict, str( bible.getMetadata() )) )
        self.assertEqual( results[0], results[1] )


    def test_manifest_is_saved( self ) -> None:
        book = USFM.format( 'GEN', '\\v 1 Text\n' )
        bible = self.load( USFMBible, { '01-GEN.usfm':book, 'manifest.yaml':MANIFEST } )
        savedBible = pickle.loads( pickle.dumps( bible ) )
        savedBible.sourceFolder = None # The folder is often gone by then
        self.assertEqual( savedBible.suppliedMetadata['uW']['Manifest']['checking'], { 'checking_level':'3' } )
        self.assertEqual( str( savedBible.getMetadata() ), str( bible.getMetadata() ) )
        self.assertEqual( savedBible.getMetadata().abbreviation, 'ABC' )
        self.assertFalse( bible.getNotKeptCounts() )
        # Some other kind of manifest
        bible = self.load( USFMBible, { '01-GEN.usfm':book, 'manifest.yaml':'files: 3\n' } )
        self.assertFalse( bible.suppliedMetadata )
        self.assertEqual( bible.getNotKeptCounts(), { 'unused files (‘manifest.yaml’)':1 } )


    def test_unused_files( self ) -> None:
        files = { '01-GEN.usfm':USFM.format( 'GEN', '\\v 1 Text\n' ), 'copr.htm':'©', 'media.yaml':'a: 1', 'latin.css':'', 'old.BAK':'', '.hidden':'', 'x.txt~':'' }
        bible = self.load( USFMBible, files )
        self.assertEqual( bible.getNotKeptCounts(), { 'unused files (‘copr.htm’, ‘media.yaml’)':2 } )
        self.assertEqual( bible.getNotKeptSummary(), 'Not kept: 2 unused files (‘copr.htm’, ‘media.yaml’)' )
        with contextlib.redirect_stdout( io.StringIO() ): bible.countUnusedFiles( ['01-GEN.usfm'] )
        self.assertEqual( sum( bible.getNotKeptCounts().values() ), 2 ) # Not counted twice


    def test_single_angle_brackets( self ) -> None:
        verses = '<<Go, <now>,>> he said.\\f + \\ft Or, <quickly>\\f*', 'Particles of <dust/dirt>.'
        def results( *texts, **kwargs ):
            book = self.loadVerses( *texts, **kwargs )
            errors = [(priority,ref,message) for priority,message,ref in book.checkResultsDictionary['Priority Errors'] if 'angle' in message]
            return [entry.getCleanText() for entry in book._processedLines if entry.getMarker()=='v~'], errors

        texts, errors = results( *verses ) # They might be real characters, so they're only reported
        self.assertEqual( texts, ['“Go, <now>,” he said.','Particles of <dust/dirt>.'] )
        self.assertEqual( errors, [(17,('GEN','1','1'),'Single angle brackets (< or >) might be meant to be quote marks: 6 in 1:1, 1:2')] )
        self.assertEqual( results( '<<Go>>' ), (['“Go”'],[]) )
        self.assertEqual( results( verses[1], bibleClass=USFMBible ), ([verses[1]],[]) ) # Doesn't use this kind of quote marks

        BibleOrgSysGlobals.setMissionCriticalFlag()
        self.assertEqual( results( *verses ), (['“Go, ‘now’,” he said.','Particles of ‘dust/dirt’.'],[]) ) # The book uses << so they must be quote marks
        texts, errors = results( verses[1] )
        self.assertEqual( (texts,len(errors)), ([verses[1]],1) )


    def test_clean_notes_have_no_markers( self ) -> None:
        book = self.loadVerses( 'One\\f + \\fr 1:1 \\fq one \\ft or \\fqa first\\fqa*; see \\+xt Exo 1:2|EXO 1:2\\+xt*\\f* two\\x - \\xo 1:1 \\xt Gen 5\\x*' )
        notes = [extra.getCleanText() for entry in book._processedLines for extra in entry.getExtras() or []]
        self.assertEqual( notes, ['+ \\fr 1:1 one or first; see Exo 1:2','- \\xo 1:1 Gen 5'] )


    def test_nesting( self ) -> None:
        book = self.loadVerses( 'One\n\\li2 Deep\n\\li1 Shallow\n\\p', 'Two\n\\b\n\\b\n\\p more', 'Three' )
        markers = [f'{entry.getMarker()}{entry.getCleanText()}' if 'list' in entry.getMarker() else entry.getMarker() for entry in book._processedLines]
        self.assertEqual( [marker for marker in markers if 'li' in marker], ['list2','li2','¬li2','¬list2','list1','li1','¬li1','¬list1'] )
        self.assertEqual( (markers.count('v'),markers.count('¬v')), (3,3) )


    def test_copyright_page( self ) -> None:
        self.assertEqual( parseCopyrightPage( COPYRIGHT_PAGE ), { 'Title':'Test Bible, Revised', 'eBibleID':'abc-x', 'ISOLanguageCode':'abc', 'LanguageTag':'ab', 'Copyright':'Copyright © 2014 Example & Co.',
                'CopyrightURL':'http://www.example.com', 'LanguageName':'Abece', 'EnglishLanguageName':'Abecedarian', 'Dialect':'North', 'Translators':['First Person','Second Person'],
                'Contributors':['Example Group'], 'Licence':'http://creativecommons.org/licenses/by-sa/4.0', 'Date':'2025-05-10', 'Descriptions':['The Test Bible in Abecedarian'],
                'Text':['Shared under http://creativecommons.org/licenses/by-sa/4.0 only.'] } )
        self.assertEqual( parseCopyrightPage( '<html><title>x</title><p>Copyright © 2014 Someone else</p></html>' ), {} )
        self.assertEqual( parseCopyrightPage( '<html><title>x</title><p>The X Bible is in the Public Domain. You may copy it.</p>eBible.org</html>' )['Copyright'], 'The X Bible is in the Public Domain.' )
        for link,name in ( ('https://creativecommons.org/licenses/by/3.0/br/','CC BY 3.0 BR'), ('https://creativecommons.org/publicdomain/zero/1.0','CC0 1.0'), ('https://example.com',''), ):
            self.assertEqual( getCreativeCommonsName( link ), name )


    def test_copyright_page_only_fills_gaps( self ) -> None:
        bible = self.load( USFMBible, { '01-GEN.usfm':USFM.format( 'GEN', '\\v 1 Text\n' ), 'copr.htm':COPYRIGHT_PAGE } )
        self.assertFalse( bible.getNotKeptCounts() )
        bible = pickle.loads( pickle.dumps( bible ) )
        record = bible.getMetadata()
        self.assertEqual( (record.languageCode,record.languageName,record.name), ('abc','Abecedarian','Test Bible, Revised') )
        self.assertEqual( record.rightsStatement, 'Copyright © 2014 Example & Co. CC BY-SA 4.0 (http://creativecommons.org/licenses/by-sa/4.0)' )
        self.assertEqual( record.getContributors( 'translator' ), ['First Person','Second Person'] )

        metadataFilepath = self.folder.joinpath( 'x.metadata.txt' )
        metadataFilepath.write_text( 'FullName=My Bible\nLanguage=xyz\nCopyrightNotice=© Me\n', encoding='utf-8' )
        with contextlib.redirect_stdout( io.StringIO() ): bible.loadMetadataTextFile( metadataFilepath )
        record = bible.getMetadata()
        self.assertEqual( (record.languageCode,record.name,record.rightsStatement), ('xyz','My Bible','© Me') ) # No licence from the page
        self.assertNotIn( 'Test Bible, Revised', [str( name ) for name in record.names] )
        self.assertEqual( record.languageName, 'Abecedarian' ) # Still didn't know this


    def test_DBL_information( self ) -> None:
        folder = self.folder.joinpath( 'DBL' ); folder.joinpath( 'USX_1' ).mkdir( parents=True )
        for filename,text in { 'metadata.xml':DBL_METADATA, 'styles.xml':STYLES, 'abc.ldml':LDML, 'USX_1/GEN.usx':USX }.items(): folder.joinpath( filename ).write_text( text, encoding='utf-8' )
        metadataFilepath = self.folder.joinpath( 'x.metadata.txt' )
        metadataFilepath.write_text( 'FullName=My Bible\nVersification=eng\n', encoding='utf-8' )
        with contextlib.redirect_stdout( io.StringIO() ):
            bible = DBLBible( folder )
            bible.preload()
            bible.loadBooks()
            bible.loadMetadataTextFile( metadataFilepath ) # Used to fail
        self.assertEqual( (bible.name,bible.settingsDict['FullName'],bible.getMetadata().name), ('My Bible','My Bible','My Bible') )
        self.assertFalse( bible.getNotKeptCounts() )
        self.assertEqual( bible.getMetadata().rightsStatement, '© 2020 Example & Co.' )
        information = bible.suppliedMetadata['DBL']
        self.assertEqual( information['DBLMetadata']['id'], 'b17e' )
        self.assertEqual( [systemId['id'] for systemId in information['systemIds']], ['b17e99','uiE'] )
        self.assertEqual( information['agencies'], { 'RightsHolders':{ '54':{ 'uid':'54', 'abbr':'Ex', 'url':'http://www.example.com', 'name':'Example, Inc.' } },
                'Contributors':{ '54':{ 'uid':'54', 'content':'true', 'qa':'false', 'name':'Example, Inc.' } }, 'contributor':['Someone'],
                'rightsAdmin':{ 'uid':'54', 'url':'http://www.example.com', 'name':'Example, Inc.' } } )
        self.assertEqual( information['Styles']['properties'], { 'direction':('rtl',{}), 'font-size':('10',{'unit':'pt'}) } )
        self.assertEqual( information['Styles']['styles']['p'], { 'publishable':'true', 'versetext':'true', 'name':'p', 'properties':{ 'text-align':('right',{}), 'text-indent':('.125',{'unit':'in'}) } } )
        self.assertEqual( information['Languages']['abc']['collations'], { 'defaultCollation':'standard', 'collation':{ 'standard':{ 'cr':'&a < b', '{urn://www.sil.org/ldml/0.1}simple':'a\nb' } } } )
        # The direction mark in the verse number
        book = bible.books['GEN']
        self.assertEqual( [entry.getCleanText() for entry in book._processedLines if entry.getMarker()=='v'], ['1','2-3'] )
        with contextlib.redirect_stdout( io.StringIO() ): bible.check()
        self.assertNotIn( 'Missing verse', str( book.checkResultsDictionary ) )


    def test_DBL_book_order_and_details( self ) -> None:
        """ The canonical content is often in alphabetical order, but the structure has the books in the proper order """
        codes = ('GEN','1CH','PSA','MAT','1CO')
        metadata = DBL_METADATA[:DBL_METADATA.index( '<contents>' )].replace( '<copyright><statement contentType="xhtml"><p>© 2020 <em>Example</em> &amp; Co.</p></statement></copyright>',
                                        '<copyright><fullStatement><statementContent type="plain">© 2020 Example</statementContent></fullStatement></copyright>' ) \
                + '<type><medium>text</medium><projectType>Standard</projectType></type><format><versedParagraphs>true</versedParagraphs><usxVersion>3.0</usxVersion></format>' \
                + '<publications><publication id="p1" default="true"><name>Test</name><canonicalContent>' + ''.join( f'<book code="{code}" />' for code in sorted( codes ) ) + '</canonicalContent>' \
                + '<structure>' + ''.join( f'<content name="book-{code.lower()}" src="release/USX_1/{code}.usx" role="{code}" />' for code in codes[:-1] ) + '</structure></publication></publications></DBLMetadata>'
        folder = self.folder.joinpath( 'DBL' ); folder.joinpath( 'release', 'USX_1' ).mkdir( parents=True )
        folder.joinpath( 'metadata.xml' ).write_text( metadata, encoding='utf-8' )
        for code in codes: folder.joinpath( 'release', 'USX_1', f'{code}.usx' ).write_text( USX.replace( 'GEN', code ), encoding='utf-8' )
        with contextlib.redirect_stdout( io.StringIO() ):
            bible = DBLBible( folder )
            bible.preload()
            bible.loadBooks()
        self.assertEqual( list( bible.books ), ['GEN','CH1','PSA','MAT','CO1'] )
        information = bible.suppliedMetadata['DBL']
        self.assertEqual( (information['type']['projectType'],information['format']['usxVersion']), ('Standard','3.0') )
        self.assertEqual( information['copyright'], { 'fullStatement-plain':'© 2020 Example' } )
        self.assertEqual( bible.getMetadata().rightsStatement, '© 2020 Example' )


    def importOSISVerses( self, *verses:str ) -> list[tuple[str,str]]:
        """ Returns the lines that our Sword reader makes """
        class Book:
            def __init__( self ) -> None: self._rawLines = []
            def addLine( self, marker:str, text:str ) -> None: self._rawLines.append( (marker,text) )
        book = Book()
        importer = OSISVerseImporter( book )
        for V,verse in enumerate( verses, start=1 ): importer.addEntry( verse, '1', str( V ) )
        return book._rawLines

    def test_Sword_spacesAfterElements( self ) -> None:
        """ A space after a marker is only part of the marker, so a space at the start of the text must go before it (e.g., KJV Genesis 1:5 and 1 John 2:23). """
        self.addCleanup( takeNotKeptCounts )
        for source,expected in (
                ('One<note type="study"><catchWord>And…</catchWord>: Heb. <rdg type="x-literal">the morning was</rdg> etc.</note>',
                    'One\\f + \\ft \\fq And…\\ft : Heb. \\fqa the morning was \\ft etc.\\f*'),
                ('One<note type="study"><catchWord>And</catchWord>: or, <rdg type="alternate">this</rdg>, etc.</note>',
                    'One\\f + \\ft \\fq And\\ft : or, \\fqa this\\ft , etc.\\f*'),
                ('[<transChange type="added">but</transChange>]<transChange type="added"> he</transChange> that', '[\\add but\\add*] \\add he\\add* that'),
                ('the<transChange type="added"><w lemma="strong:G01"> man</w></transChange> went', 'the \\add \\+w man|strong="G1"\\+w*\\add* went'),
                ('<transChange type="added"> He</transChange> went', '\\add He\\add* went') ):
            with self.subTest( source ): self.assertEqual( self.importOSISVerses( source ), [('v',f'1 {expected}')] )

    def test_charactersEscapedTwice( self ) -> None:
        """ The LEB for MySword has &amp;amp; in a footnote in 1 Samuel 2:13. """
        for source,expected,numWarnings in (('1 &amp; 2', '1 & 2', 0), ('1 &amp;amp; 2', '1 & 2', 1), ('1 &amp;amp;lt; 2', '1 < 2', 1), ('R&amp;D; x', 'R&D; x', 0)):
            with self.subTest( source ):
                book = BibleBook( Bible(), 'SA2' )
                book.objectTypeString = 'theWord'
                with mock.patch.object( logging, 'warning' ) as warning: # Logging is disabled for these tests
                    handleRTFLine( 'TEST', 'SA2', 1, 2, source, book, {'hasTS1':False, 'haveParagraph':False} )
                self.assertEqual( book._rawLines[-1], ('v',f'2 {expected}') )
                self.assertEqual( len( [call for call in warning.call_args_list if 'escaped twice' in call.args[0]] ), numWarnings )

    def test_Sword_words( self ) -> None:
        self.addCleanup( takeNotKeptCounts )
        takeNotKeptCounts()
        self.assertEqual( self.importOSISVerses( '<w lemma="strong:G03588 lemma.TR:ο" morph="robinson:T-NSM" src="1">The</w> <w lemma="strong:H07225 strong:H0430" xlit="Latn:x" type="x-split-1">book</w> <w>of</w> <w lemma="b/7225">the</w>' ),
                [('v','1 \\w The|strong="G3588" lemma="ο" x-morph="robinson:T-NSM" x-src="1"\\w* \\w book|strong="H7225,H430" x-wType="x-split-1" x-xlit="Latn:x"\\w* of \\w the|lemma="b/7225"\\w*')] )
        self.assertFalse( takeNotKeptCounts() )
        # Untranslated words
        self.assertEqual( self.importOSISVerses( '<w lemma="strong:H0853"/><w lemma="strong:H01254">made</w> <w lemma="strong:G5627 strong:G" morph="robinson:X"></w>it <transChange type="added"><w lemma="strong:G01"/></transChange>' ),
                [('v','1 \\str H853\\str*\\w made|strong="H1254"\\w* \\str G5627\\str*it \\str G1\\str*')] )
        self.assertEqual( dict( takeNotKeptCounts() ), {'word details other than the Strong’s number (for words that aren’t translated)':1} )

    def test_Sword_heading_inside_a_verse( self ) -> None:
        """ This used to stop some modules from loading """
        lines = self.importOSISVerses( '<p>One. <title>Heading</title> More.', 'Two.', '<title>Next</title><l level="1">Three' )
        self.assertEqual( lines, [('p',''),('v','1 One.'),('s1','Heading'),('p','More.'),('v','2 Two.'),('s1','Next'),('q1',''),('v','3 Three')] )
        # and if there's no paragraph marker
        USFMLines = '\\v 1 One.\n\\s1 Heading\n\\v~ More.\n\\v 2 Two.\n'
        book = self.load( USFM2Bible, { '01-GEN.usfm':USFM.format( 'GEN', USFMLines ) } ).books['GEN']
        self.assertEqual( [entry.getCleanText() for entry in book._processedLines if entry.getMarker()=='v'], ['1','2'] )

    def test_Sword_module_details( self ) -> None:
        with contextlib.redirect_stdout( io.StringIO() ):
            self.load( USFMBible, { '01-GEN.usfm':USFM.format( 'GEN', '\\v 1 One.\n' ) } ).toSwordModule( self.folder.joinpath( 'out' ) )
            confFilepath = next( self.folder.joinpath( 'out', 'mods.d' ).glob( '*.conf' ) )
            confText = re.sub( r'\n(?:Lang|Direction|Abbreviation|Description|About|Version|Versification|DistributionLicense|TextSource|Copyright)=.*', '', confFilepath.read_text( encoding='utf-8' ) )
            confFilepath.write_text( f'[TeSt]{confText[confText.index("]")+1:]}' '\nLang=cy\nDescription=My  Test Bible\nDescription_fr=Ma Bible\nAbout=First.\\par Second.\nVersion=2.1\nVersification=KJV\n'
                                    'DistributionLicense=Public Domain\nTextSource=Somewhere\nDirection=RtoL\nCopyrightHolder=Someone\nSwordVersionDate=2020-01-02\nCipherKey=secret\n', encoding='utf-8' )
            bible = SwordBible( self.folder.joinpath( 'out' ), confFilepath.stem )
        self.assertEqual( (bible.name,bible.abbreviation,bible.getVersificationSystemName()), ('My Test Bible','TeSt','KJV') )
        self.assertNotIn( 'CipherKey', bible.suppliedMetadata['Sword'] )
        record = bible.getMetadata()
        self.assertEqual( [(name.value,name.language) for name in record.names], [('My Test Bible',''),('Ma Bible','fr')] )
        self.assertEqual( (record.description,record.languageCode,record.version,record.scriptDirection,record.rightsStatement), ('First. Second.','cy','2.1','RTL','Public Domain') )
        self.assertEqual( (record.getContributors( 'rights holder' ),record.sources[0].title,record.dates[0].value), (['Someone'],'Somewhere','2020-01-02') )


    def test_chunking_markers( self ) -> None:
        """ Bibles from unfoldingWord have thousands of these, so we only want one message for each book """
        logging.disable( logging.NOTSET )
        with self.assertLogs( level='INFO' ) as logs:
            logging.warning( 'Something' )
            book = self.load( USFM2Bible, { '01-GEN.usfm':USFM.format( 'GEN', '\\v 1 One.\n\\ts\\*\n\\v 2 Two.\n\\s5\n\\v 3 Three.\n' ) } ).books['GEN']
        self.assertFalse( [line for line in logs.output if 'chunking' in line and 'GEN 1:' in line] )
        self.assertIn( 'chunking marker', str( book.checkResultsDictionary['Load Errors'] ) )


    def test_obsolete_versification_code( self ) -> None:
        realLine = '2ES ' + ' '.join( f'{chapter}:40' for chapter in range( 1, 17 ) )
        logging.disable( logging.NOTSET )
        for function in (loadPTX7Versifications, loadPTX8Versifications):
            for line,isReported in ( ('3ES 1:1',False), ('3ES 1:40 2:48',True), ('ZZZ 1:1',True) ):
                with self.subTest( function=function.__name__, line=line ):
                    self.folder.joinpath( 'versification.vrs' ).write_text( f'# Test\n{realLine}\n{line}\n', encoding='utf-8' )
                    bible = SimpleNamespace( sourceFilepath=self.folder, sourceFolder=self.folder, filepathsNotYetLoaded=[os.path.join( self.folder, 'versification.vrs' )] )
                    with self.assertLogs( level='ERROR' ) if isReported else self.assertNoLogs( level='ERROR' ): results = function( bible )
                    self.assertEqual( {str( BBB ):len(counts) for BBB,counts in results['versification']['VerseCounts'].items()}, {'LES':16} )


    def test_USFX_companion_files( self ) -> None:
        files = { 'abc_usfx.xml':USFX, 'copr.htm':COPYRIGHT_PAGE, 'abcmetadata.xml':DBL_METADATA, 'BookNames.xml':'<BookNames><book code="GEN" abbr="Gn" short="Gen" long="Genesis " alt="" /></BookNames>',
                    'abc-VernacularParms.xml':'''<vernacularParms><scriptureBook ubsAbbreviation="GEN" parm="vernacularFullName">Genesis</scriptureBook><dcMeta><title xmlns="title">Test</title></dcMeta><textDir>rtl</textDir><iso /></vernacularParms>''',
                    'abc-VernacularAdditional.xml':'<vernacularParmsMiscellaneous><copyright>© Us</copyright></vernacularParmsMiscellaneous>', 'keys.asc':'x', 'other.xml':'<x/>', 'badmetadata.xml':'<x' }
        folder = self.folder.joinpath( 'USFX' ); folder.mkdir()
        for filename,text in files.items(): folder.joinpath( filename ).write_text( text, encoding='utf-8' )
        with contextlib.redirect_stdout( io.StringIO() ):
            bible = USFXXMLBible( folder, 'Test' )
            bible.load()
        self.assertEqual( list( bible.books ), ['GEN'] )
        self.assertEqual( bible.getNotKeptCounts(), { 'unused files (‘badmetadata.xml’, ‘other.xml’)':2 } )
        information = bible.suppliedMetadata['Haiola']
        self.assertEqual( information['BookNames'], { 'GEN':{ 'abbr':'Gn', 'short':'Gen', 'long':'Genesis' } } )
        self.assertEqual( information['Parameters'], { 'BookNames':{ 'GEN':{ 'vernacularFullName':'Genesis' } }, 'title':'Test', 'textDir':'rtl' } )
        self.assertEqual( information['Additional'], { 'copyright':'© Us' } )
        self.assertEqual( information['DBLMetadata']['identification']['name'], 'Test Bible' )
        record = bible.getMetadata()
        self.assertEqual( (record.scriptDirection,record.abbreviation,[str( rights ) for rights in record.rights]), ('RTL','TB',['Copyright © 2014 Example & Co.']) )


    def test_Unbound_extra_files( self ) -> None:
        folder = self.folder.joinpath( 'Unbound' ); folder.mkdir()
        for filename,text in { 'test_utf8.txt':UNBOUND, 'test_utf8_mapped_to_NRSVA.txt':'x', 'book_names.txt':'x', 'Readme.txt':'x', 'notes.txt':'x',
                                'test.html':'<html><body><b>Test</b><p />The Test Bible<br />\nTyped by Someone.<br />\nThis Bible is now Public Domain.</body></html>',
                                'test_mapping_to_NRSVA.txt':'#columns\tx\n01O\t1\t1\t01O\t1\t2\t\t0\n' }.items(): folder.joinpath( filename ).write_text( text, encoding='utf-8' )
        with contextlib.redirect_stdout( io.StringIO() ):
            bible = UnboundBible( folder, 'test' )
            bible.load()
        self.assertEqual( bible.getNotKeptCounts(), { 'unused files (‘notes.txt’)':1 } )
        self.assertEqual( bible.settingsDict['DetailedInfo'], 'The Test Bible. Typed by Someone. This Bible is now Public Domain.' )
        self.assertEqual( bible.getMetadata().rightsStatement, 'This Bible is now Public Domain.' )
        self.assertEqual( bible.suppliedMetadata['UnboundVersification']['Mappings'], [{ 'NRSVA':('GEN','1','1'), 'ThisBible':('GEN','1','2',''), 'Omitted':False }] )


    def test_book_names( self ) -> None:
        folder = self.folder.joinpath( 'Zefania' ); folder.mkdir()
        folder.joinpath( 'test.xml' ).write_text( ZEFANIA, encoding='utf-8' )
        with contextlib.redirect_stdout( io.StringIO() ):
            bible = ZefaniaXMLBible( folder, 'test.xml' )
            bible.load()
        self.assertEqual( (bible.getAssumedBookName( 'SNG' ),bible.getShortTOCName( 'SNG' ),bible.getBooknameAbbreviation( 'SNG' )), ('Song of Songs','Song of Songs','Song') )
        # Spaces at the ends of the lines
        bible = self.load( USFMBible, { '01-GEN.usfm':'\\id GEN\n\\h Beginnings \n\\toc1 The Beginnings \n\\toc2 Beginnings \n\\toc3 Beg \n\\mt1 Beginnings \n\\c 1\n\\p\n\\v 1 Text\n' } )
        self.assertEqual( (bible.getLongTOCName( 'GEN' ),bible.getShortTOCName( 'GEN' ),bible.getBooknameAbbreviation( 'GEN' ),bible.getAssumedBookName( 'GEN' )), ('The Beginnings','Beginnings','Beg','The Beginnings') )
        self.assertFalse( [name for name in bible.bookNameDict if name != name.strip()] )
# end of LoadedInformationTests class

if __name__ == '__main__':
    unittest.main()
