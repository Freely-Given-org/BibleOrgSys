#!/usr/bin/env -S uv run
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MPL-2.0
"""
Tests for custom USFM markers, e.g., the standalone \\z1 or the \\zuntr DOM\\zuntr* field,
    and for some other problems that were found in the exports of the BSB, OET-LV, and OET-RV.

Formats with a place for custom markers (USFM, USX, USFX, OSIS) keep them, but the others only have the text.
"""
import logging
import re
import sqlite3
import tempfile
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.ESFMBible import ESFMBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USXXMLBible import removeCustomUSXMarkers
from BibleOrgSys.BibleWriter import getDefaultSchemaFilepath
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BibleReferences import BibleReferenceList


HEADER = '\\id JOL - Test\n\\usfm 3.0\n\\ide UTF-8\n\\h Yō\\sup ʼēl\\sup*\n\\toc1 Yō\\sup ʼēl\\sup*/(Joel)\n\\toc2 Yō\\sup ʼēl\\sup*\n\\toc3 Yōʼēl\n\\mt1 Yō\\sup ʼēl\\sup*\n\\c 1\n'
TEXT = '''\\q1
\\v 1 \\z1 Listen to me,
\\q2 and \\z1hilite hear\\z1hilite* it\\f + \\ft Or, \\zuntr DOM\\zuntr* that\\f*.
\\p
\\v 2 He tossed \\zuntr DOM\\zuntr* the \\add \\z1hilite horses\\z1hilite*\\add* and \\add \\+z2hilite riders\\+z2hilite* too\\add* away.
'''
CUSTOM_MARKER_RE = re.compile( r'\\\+?z' )


class CustomMarkersTestCase( unittest.TestCase ):

    def setUp( self ) -> None:
        BibleOrgSysGlobals.setup( 'test_CustomMarkers', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        temporaryDirectory = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryDirectory.cleanup )
        self.folder = Path( temporaryDirectory.name )

    def load( self, text:str=TEXT ):
        source = self.folder.joinpath( 'source' )
        source.mkdir()
        source.joinpath( '29-JOL.usfm' ).write_text( HEADER + text, encoding='utf-8' )
        bible = USFMBible( source, givenName='Test', givenAbbreviation='TST' )
        bible.loadBooks()
        return bible

    def export( self, bible, functionName:str ) -> str:
        """ Returns all the text in the files, including any databases """
        folder = self.folder.joinpath( functionName )
        folder.mkdir()
        getattr( bible, functionName )( folder )
        texts:list[str] = []
        for filepath in sorted( folder.rglob( '*' ) ):
            if not filepath.is_file() or filepath.suffix in ('.zip','.gz','.bz2','.gzip','.css','.pdf','.sty'): continue
            if filepath.read_bytes().startswith( b'SQLite' ):
                connection = sqlite3.connect( filepath )
                for (table,) in connection.execute( "SELECT name FROM sqlite_master WHERE type='table'" ).fetchall():
                    texts += [value for row in connection.execute( f'SELECT * FROM "{table}"' ) for value in row if isinstance( value, str )]
                connection.close()
            else: texts.append( filepath.read_text( encoding='utf-8-sig', errors='replace' ) )
        self.assertTrue( texts, functionName )
        return '\n'.join( texts )


    def test_formats_for_people_only_have_the_text( self ) -> None:
        bible = self.load()
        for functionName in ('toText','toVPL','toMarkdown','toHTML5','toDrupalBible','toMyBible','toMySword','toESword','totheWord','toOpenSongXML',
                                'toZefaniaXML','toHaggaiXML','toSwordSearcher','toOnlineBible','toAccordance','toYET','toBebliaXML','toBibleQuote','toTeX'):
            with self.subTest( functionName=functionName ):
                with self.assertNoLogs( level=logging.ERROR ): text = self.export( bible, functionName )
                self.assertIsNone( CUSTOM_MARKER_RE.search( text ) )
                self.assertNotIn( 'hilite', text )
                self.assertNotRegex( text, r'\\sup\b' ) # In the book names (but \\super is an RTF code in e-Sword)
                self.assertIn( 'tossed DOM the', text )
                self.assertRegex( text, r'horses.{0,30} and ' )


    def test_formatting_in_title( self ) -> None:
        self.assertIn( '<h1 class="mainTitle1">Yō<span class="superscript">ʼēl</span></h1>', self.export( self.load(), 'toHTML5' ) )


    def test_other_formats_keep_them( self ) -> None:
        bible = self.load()
        self.assertIn( TEXT.splitlines()[-1], self.export( bible, 'toUSFM3' ) )
        with self.assertNoLogs( level=logging.ERROR ): USX = self.export( bible, 'toUSXXML' )
        self.assertIn( '<ms style="z1" />Listen to me,', USX )
        self.assertIn( '<char style="zuntr">DOM</char> the <char style="add"><char style="z1hilite">horses</char></char> and <char style="add"><char style="z2hilite">riders</char> too</char> away.', USX )
        with self.assertNoLogs( level=logging.ERROR ): USFX = self.export( bible, 'toUSFXXML' )
        self.assertIn( '<cs sfm="zuntr">DOM</cs> the <add><cs sfm="z1hilite">horses</cs></add> and <add><cs sfm="z2hilite">riders</cs> too</add> away.', USFX )
        OSIS = self.export( bible, 'toOSISXML' )
        self.assertIn( '<seg type="x-zuntr">DOM</seg>', OSIS )
        self.assertIsNone( CUSTOM_MARKER_RE.search( OSIS ) )
        for filepath in list( self.folder.rglob( '*.usx' ) ) + list( self.folder.rglob( '*.xml' ) ): ElementTree.parse( filepath )


    def test_USX_validation_ignores_them( self ) -> None:
        bible = self.load( TEXT + '\\v 3 \\add \\z2 Go\\add* and stay.\\z0\n' )
        with self.assertNoLogs( level=logging.ERROR ):
            results = bible.toUSXXML( self.folder.joinpath( 'validated' ), validationSchema=getDefaultSchemaFilepath( 'DerivedFiles/usx_3.1.rng' ) )
        self.assertEqual( results[0], 0, results )
        USX = next( self.folder.joinpath( 'validated' ).rglob( '*JOL.usx' ) ).read_text( encoding='utf-8' )
        self.assertIn( '<char style="add"><ms style="z2" />Go</char> and stay.<ms style="z0" />', USX )
        self.assertEqual( removeCustomUSXMarkers( 'a <char style="z1"><char style="add">b</char> c</char> <char style="add">d <char style="z2">e</char></char>' ),
                                                    'a <char style="add">b</char> c <char style="add">d e</char>' )

    def test_USX_validation_still_finds_other_problems( self ) -> None:
        bible = self.load( TEXT + '\\qa \\bd \u05D0\\bd* (\\z1hilite Alef\\z1hilite*)\n' )
        results = bible.toUSXXML( self.folder.joinpath( 'validated' ), validationSchema=getDefaultSchemaFilepath( 'DerivedFiles/usx_3.1.rng' ) )
        self.assertNotEqual( results[0], 0 )
        self.assertRegex( results[2], r'JOL\.usx:\d+: ' ) # Not just "-" for the standard input


    def test_they_can_be_closed_or_not( self ) -> None:
        bible = self.load( TEXT + '\\v 3 \\wj \\z2 Go\\wj* and \\add stay.\n' )
        bible.check()
        problems = str( bible.getCheckResults() if hasattr( bible, 'getCheckResults' ) else bible.books['JOL'].checkResultsDictionary )
        self.assertNotIn( 'cannot be closed', problems )
        self.assertNotIn( 'overlap', problems )
        self.assertIn( 'These markers appear not to be closed', problems ) # The \\add


    def test_underlines( self ) -> None:
        """ The space after a marker isn't in the text """
        source = self.folder.joinpath( 'source' )
        source.mkdir()
        for text,isGood in (('talantons\\add _of_silver\\add* to_one',True), ('one\\add _of\\add* _silver',False)):
            source.joinpath( 'X_JOL.ESFM' ).write_text( HEADER.replace( '\\h ', '\\rem ESFM v0.7 JOL\n\\h ' ) + f'\\p\n\\v 1 {text}\n', encoding='utf-8' )
            bible = ESFMBible( source, givenName='Test', givenAbbreviation='TST' )
            with self.assertLogs( level=logging.WARNING ) as logs:
                logging.warning( 'There must be at least one' )
                bible.loadBooks()
            self.assertEqual( any( "Too many ' _'" in line for line in logs.output ), not isGood, text )


    def test_book_name_with_several_words( self ) -> None:
        BRL = BibleReferenceList( BibleOrganisationalSystem( 'RSV' ) )
        with self.assertNoLogs( level=logging.ERROR ):
            for text in ('Song of Solomon 1:1–17','Song 1:1–17'):
                successFlag, _haveWarnings, refList = BRL.parseReferenceString( text, 'test' )
                self.assertTrue( successFlag, text )
                self.assertEqual( refList, [(('SNG','1','1',''), ('SNG','1','17',''))] )


if __name__ == '__main__': unittest.main()
