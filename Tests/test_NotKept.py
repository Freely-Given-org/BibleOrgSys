#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later
#
# test_NotKept.py
#
# Test the counts of what importers can't keep, and the version numbers in saved Bibles

import sys
import unittest
from unittest import mock
import contextlib
import io
import logging
import os
from pathlib import Path
import pickle
import shutil
import tempfile
from xml.etree.ElementTree import fromstring

sys.path.append( os.path.abspath( os.path.join( os.path.dirname(__file__), '../' ) ) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible
from BibleOrgSys.Formats.SwordBible import SwordBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USFXXMLBible import USFXXMLBible
from BibleOrgSys.Formats.USXXMLBible import USXXMLBible
from BibleOrgSys.Formats.YETBible import YETBible
from BibleOrgSys.Formats.ZefaniaXMLBible import ZefaniaXMLBible
from BibleOrgSys.Internals import NotKept
from BibleOrgSys.Internals.InternalBible import EXPORTS_NOT_KEPT_KEY, NOT_KEPT_KEY


OSIS = '''<?xml version="1.0" encoding="utf-8"?>
<osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace"><osisText osisRefWork="Bible" xml:lang="he" osisIDWork="TEST"><header><work osisWork="TEST"><title>Test Bible</title></work></header>
<div type="book" osisID="Ruth"><chapter osisID="Ruth.1"><verse osisID="Ruth.1.1"><w lemma="3045" id="08Zu8" POS="N">One</w> <w lemma="3046" id="08Zu9" POS="A">two</w></verse></chapter></div>
<div type="book" osisID="Jonah"><chapter osisID="Jonah.1"><verse osisID="Jonah.1.1"><w lemma="3045" id="08Zua" POS="A">Three</w></verse></chapter></div>
</osisText></osis>'''
ZEFANIA = '''<?xml version="1.0" encoding="utf-8"?>
<XMLBIBLE xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" biblename="Test" type="x-bible"><INFORMATION><title>Test</title></INFORMATION>
<BIBLEBOOK bnumber="40" bname="Matthew" colour="red"><CHAPTER cnumber="1"><VERS vnumber="1" size="9">Book</VERS><VERS vnumber="2" size="8">Two</VERS></CHAPTER></BIBLEBOOK></XMLBIBLE>'''
USFM = '\\id {0}\n\\usfm 3.0\n\\h {1}\n\\toc1 {1}\n\\mt1 {1}\n\\c 1\n\\p\n\\v 1 In \\w grace|lemma="χάρις" strong="G5485" x-morph="N"\\w* we.\n{2}\\p\n\\v 2 Two\\f + \\fr 1:2 \\ft Note\\f*.\n'


def quietly( function, *args, **kwargs ):
    logging.disable( logging.CRITICAL )
    try:
        with contextlib.redirect_stdout( io.StringIO() ): return function( *args, **kwargs )
    finally: logging.disable( logging.NOTSET )


class NotKeptFunctionTests( unittest.TestCase ):
    def setUp( self ) -> None: NotKept.takeNotKeptCounts()

    def test_counting( self ) -> None:
        element = fromstring( '<w xmlns:xml="http://www.w3.org/XML/1998/namespace" xml:lang="he" empty="" n="1"/>' )
        NotKept.countNotKept( 'word IDs' )
        NotKept.countNotKept( 'word IDs', 2 )
        NotKept.countNotKept( 'nothing', 0 )
        for name in element.keys(): NotKept.countNotKeptAttribute( element, name )
        NotKept.countNotKeptElement( element )
        self.assertEqual( NotKept.removeAndCount( '<l=.+?>', 'a<l=1>b<l=2>', 'lemmas' ), 'ab' )
        self.assertEqual( NotKept.removeAndCountTags( '<x1>a</x1> <>b' ), 'a <>b' )
        self.assertEqual( dict( NotKept.takeNotKeptCounts() ), {'word IDs':3, '‘lang’ attributes of ‘w’ elements':1, '‘n’ attributes of ‘w’ elements':1,
                                                               '‘w’ elements':1, 'lemmas':2, '‘x’ tags':1} )
        self.assertFalse( NotKept.takeNotKeptCounts() )

    def test_descriptions( self ) -> None:
        """ They can have values from the user's file, and are shown on web pages """
        self.assertEqual( NotKept.tidyDescription( 'types <script>\n &amp; ' ), 'types script amp;' )
        self.assertEqual( len( NotKept.tidyDescription( 'x'*500 ) ), NotKept.MAX_DESCRIPTION_LENGTH )

    def test_summary( self ) -> None:
        counts = {'variant readings':1260, 'word IDs':306785, 'colours':2, 'fonts':2}
        self.assertEqual( NotKept.notKeptSummary( {} ), '' )
        self.assertEqual( NotKept.notKeptSummary( counts ), 'Not kept: 306,785 word IDs, 1,260 variant readings, 2 colours, 2 fonts' )
        self.assertEqual( NotKept.notKeptSummary( counts, 3 ), 'Not kept: 306,785 word IDs, 1,260 variant readings, 2 colours, and 1 other kind of information' )


class ImporterTests( unittest.TestCase ):
    @classmethod
    def setUpClass( cls ) -> None: BibleOrgSysGlobals.preloadCommonData()
    def setUp( self ) -> None:
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.addCleanup( shutil.rmtree, self.tempFolder )

    def makeFolder( self, **files ) -> Path:
        folder = Path( tempfile.mkdtemp( dir=self.tempFolder ) )
        for name,text in files.items(): folder.joinpath( name.replace( '_', '.' ) ).write_text( text, encoding='utf-8' )
        return folder

    def load( self, bible ):
        def doLoad() -> None:
            if hasattr( bible, 'preload' ): bible.preload()
            if hasattr( bible, 'loadBooks' ): bible.loadBooks()
            else: bible.load()
        quietly( doLoad )
        return bible

    def loadUSFM( self, *books ):
        """ Give it BBB, name, and any extra lines for each book """
        return self.load( USFMBible( self.makeFolder( **{ f'{BBB}_usfm':USFM.format( BBB, name, extra ) for BBB,name,extra in books } ), givenName='Test' ) )


    def test_OSIS( self ) -> None:
        bible = self.load( OSISXMLBible( self.makeFolder( test_xml=OSIS ).joinpath( 'test.xml' ), givenName='Test' ) )
        self.assertEqual( list( bible.books ), ['RUT','JNA'] )
        self.assertEqual( bible.books['RUT'].notKeptCounts, {'‘POS’ attributes of ‘w’ elements':2} )
        self.assertEqual( bible.books['JNA'].notKeptCounts, {'‘POS’ attributes of ‘w’ elements':1} )
        self.assertEqual( bible.getNotKeptCounts(), {'‘POS’ attributes of ‘w’ elements':3} )
        self.assertEqual( bible.getNotKeptSummary( 1 ), 'Not kept: 3 ‘POS’ attributes of ‘w’ elements' )

    def test_Zefania( self ) -> None:
        bible = self.load( ZefaniaXMLBible( self.makeFolder( test_xml=ZEFANIA ), 'test.xml' ) )
        self.assertEqual( bible.getNotKeptCounts(), {'‘size’ attributes of ‘VERS’ elements':2, '‘colour’ attributes of ‘BIBLEBOOK’ elements':1} )

    def test_USFM( self ) -> None:
        self.assertEqual( self.loadUSFM( ('MRK','Mark','') ).getNotKeptSummary(), '' )
        self.assertEqual( self.loadUSFM( ('MRK','Mark','\\ts\\*\n') ).getNotKeptCounts(), {'translation section markers':1} )

    def test_USX_and_USFX( self ) -> None:
        """ Our own exports can be reloaded without losing anything """
        bible = self.loadUSFM( ('MRK','Mark','') )
        for methodName,BibleClass in ( ('toUSXXML',USXXMLBible), ('toUSFXXML',USFXXMLBible) ):
            with self.subTest( methodName=methodName ):
                outputFolder = self.makeFolder()
                quietly( getattr( bible, methodName ), outputFolder )
                folder = next( outputFolder.rglob( '*.usx' ), outputFolder.joinpath( 'x' ) ).parent
                self.assertEqual( self.load( BibleClass( folder, givenName='Test' ) ).getNotKeptSummary(), '' )

    def test_Sword( self ) -> None:
        """ Each book has its own counts (even though Sword modules don't load their books in the same way as the others) """
        outputFolder = self.makeFolder()
        quietly( self.loadUSFM( ('MRK','Mark','\\v 3 \\pn Mary\\pn* and \\pn Joseph\\pn*\n'), ('LUK','Luke','') ).toSwordModule, outputFolder )
        moduleName = next( outputFolder.joinpath( 'mods.d' ).glob( '*.conf' ) ).stem
        bible = self.load( SwordBible( outputFolder, moduleName ) )
        self.assertEqual( {BBB:book.notKeptCounts for BBB,book in bible.books.items()}, {'MRK':{'proper names (except for their text)':2}, 'LUK':{}} )
        self.assertEqual( bible.getNotKeptCounts(), {'proper names (except for their text)':2} )

    def test_YET( self ) -> None:
        text = 'info\tversion\t3\ninfo\tshortName\tTST\nbook_name\t41\tMark\nverse\t41\t1\t1\tOne\nverse\t41\t1\t1\tAgain\nnonsense\t1\n'
        bible = self.load( YETBible( self.makeFolder( test_yet=text ), 'test' ) )
        self.assertEqual( bible.getNotKeptCounts(), {'lines that BibleOrgSys doesn’t recognise':1, 'verses with a duplicate number':1} )

    def test_multiprocessing( self ) -> None:
        """ The counts from other processes get back to us, and nothing is left over for the next Bible """
        NotKept.countNotKept( 'leftovers' )
        with mock.patch.object( BibleOrgSysGlobals, 'maxProcesses', 2 ):
            bible = self.loadUSFM( *((BBB,BBB,'\\ts\\*\n') for BBB in ('MAT','MRK','LUK','JHN')) )
        self.assertEqual( {BBB:book.notKeptCounts for BBB,book in bible.books.items()}, dict.fromkeys( bible.books, {'translation section markers':1} ) )
        self.assertEqual( bible.getNotKeptCounts(), {'translation section markers':4} )

    def test_check_results( self ) -> None:
        """ The counts are shown for each book, and for the whole Bible """
        bible = self.loadUSFM( ('MRK','Mark','\\ts\\*\n'), ('LUK','Luke','\\ts\\*\n') )
        bible.countNotKept( 'header fields' )
        quietly( bible.check )
        results = quietly( bible.getCheckResults )['ByBook']
        self.assertEqual( results['All Books']['Loading'], {NOT_KEPT_KEY:{'translation section markers':2, 'header fields':1}} )
        self.assertEqual( results['MRK']['Loading'], {NOT_KEPT_KEY:{'translation section markers':1}} )
        self.assertNotIn( 'Exporting', results['MRK'] )
        lines = results['All Books']['Exporting'][EXPORTS_NOT_KEPT_KEY]
        self.assertIn( "e-Sword '2 Strong’s numbers, 2 lemmas, 2 morphology codes'", lines )
        self.assertFalse( [line for line in lines if line.startswith( 'USFM' )] )
        self.assertEqual( bible.getExportNotKeptSummary( 'toYET' ), 'Not kept: 2 Strong’s numbers, 2 lemmas, 2 morphology codes' )
        self.assertRaises( ValueError, bible.getExportNotKeptCounts, 'toNowhere' )

        outputFolder = self.makeFolder()
        quietly( bible.makeErrorHTML, outputFolder )
        pages = '\n'.join( page.read_text( encoding='utf-8' ) for page in outputFolder.rglob( '*.html' ) )
        self.assertIn( 'Not kept: 2 translation section markers, 1 header fields', pages )
        self.assertIn( '<tr><td>e-Sword</td><td>2 Strong’s numbers, 2 lemmas, 2 morphology codes</td></tr>', pages )

    def test_check_results_for_one_book( self ) -> None:
        """ 'All Books' doesn't get displayed if there's less than two books with something to report """
        for books in ( [('MRK','Mark','')], [('MRK','Mark',''), ('LUK','Luke','')] ): # The second one has two books but nothing to report about either of them
            with self.subTest( books=books ):
                bible = self.loadUSFM( *books )
                bible.countNotKept( 'header fields' )
                results = quietly( bible.getCheckResults )['ByBook']
                self.assertEqual( list( results ), ['All Books', next( iter( bible.books ) )] )
                for bookResults in results.values():
                    self.assertEqual( list( bookResults ), ['Loading','Exporting'] )
                    self.assertEqual( bookResults['Loading'], {NOT_KEPT_KEY:{'header fields':1}} )


    def test_saved_version( self ) -> None:
        """ Old files don't have a version number, and we mustn't try to load anything from the future """
        bible = self.loadUSFM( ('MRK','Mark','\\ts\\*\n') )
        saved = pickle.dumps( bible )
        reloaded = pickle.loads( saved )
        self.assertEqual( reloaded.getNotKeptCounts(), {'translation section markers':1} )
        self.assertEqual( [entry.getOriginalText() for entry in reloaded.books['MRK']._processedLines], [entry.getOriginalText() for entry in bible.books['MRK']._processedLines] )
        state = bible.__getstate__()
        self.assertEqual( state.pop( '_savedBibleVersion' ), BibleOrgSysGlobals.SAVED_BIBLE_VERSION )
        USFMBible.__new__( USFMBible ).__setstate__( state ) # From before there were version numbers
        with self.assertRaisesRegex( ValueError, 'later version of BibleOrgSys' ):
            USFMBible.__new__( USFMBible ).__setstate__( {**state, '_savedBibleVersion':BibleOrgSysGlobals.SAVED_BIBLE_VERSION+1} )

    def test_saved_native_version( self ) -> None:
        """ The part of the saved Bible that's stored by our Rust code """
        magic = b'\xffBOS\xffpkl' + (9).to_bytes( 4, 'little' ) + bytes( 4 )
        book = self.loadUSFM( ('MRK','Mark','') ).books['MRK']
        index = book._CVIndex
        state = index.__getstate__()
        self.assertFalse( state.startswith( magic[:8] ) )
        index.__setstate__( state )
        with self.assertRaisesRegex( ValueError, 'native format 9' ): index.__setstate__( magic + state )


if __name__ == '__main__':
    unittest.main()
