#!/usr/bin/env -S uv run
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MPL-2.0
"""
Tests for exporting books without verses (e.g., a preface or glossary) to plain text,
    and for making links from references that start with words like See.
"""
import re
import tempfile
import unittest
from pathlib import Path

import bible_organisational_system
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleWriter import getDefaultSchemaFilepath
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Internals.ExportNotKept import getExportNotKeptCounts
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BibleReferences import BibleReferenceList


HEADER = '\\id {0} - Test\n\\h {1}\n\\toc1 {1}\n\\toc2 {1}\n\\mt1 {1}\n'
MARK = HEADER.format( 'MRK', 'Mark' ) + '\\ip Mark introduction.\n\\c 1\n\\s1 A heading\n\\p\n\\v 1 First verse{0}.\n\\p\n\\v 2 Second verse.\n'
GLOSSARY = HEADER.format( 'GLO', 'Glossary' ) + '\\ip These words are  unusual.\n\\ili \\k Abba\\k* A word for father.\n\\ili \\k Amen\\k* So be it.\n'
PREFACE = HEADER.format( 'FRT', 'Preface' ) + '\\is1 About us\n\\ip First paragraph.\n\\ib\n\\p\nSecond paragraph.\n\\s1 About you\n\\m Third paragraph.\n\\li1 An item.\n'


class VerselessBooksAndSeeReferencesTestCase( unittest.TestCase ):

    def setUp( self ) -> None:
        BibleOrgSysGlobals.setup( 'test_VerselessBooksAndSeeReferences', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        temporaryDirectory = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryDirectory.cleanup )
        self.folder = Path( temporaryDirectory.name )

    def load( self, **books:str ) -> USFMBible:
        source = self.folder.joinpath( 'source' )
        source.mkdir()
        for j,(code,text) in enumerate( books.items(), start=10 ): source.joinpath( f'{j}-{code}.usfm' ).write_text( text, encoding='utf-8' )
        bible = USFMBible( source, givenName='Test', givenAbbreviation='TST' )
        bible.loadBooks()
        return bible

    def exportText( self, bible, folderName:str ) -> dict[str,str]:
        folder = self.folder.joinpath( folderName )
        folder.mkdir()
        self.assertTrue( bible.toText( folder ) )
        return { filepath.stem[-3:]:filepath.read_text( encoding='utf-8' ) for filepath in folder.joinpath( 'Without_ByteOrderMarker' ).glob( '*.txt' ) }

    def exportXML( self, bible, methodName:str, schema:str ) -> str:
        folder = self.folder.joinpath( methodName )
        folder.mkdir()
        result = getattr( bible, methodName )( folder, validationSchema=getDefaultSchemaFilepath( schema ) )
        self.assertEqual( result[0], 0, result )
        return '\n'.join( filepath.read_text( encoding='utf-8-sig' ) for filepath in folder.rglob( '*' ) if filepath.suffix in ('.usx','.xml') )


    def test_plain_text( self ) -> None:
        bible = self.load( FRT=PREFACE, MRK=MARK.format( '' ), GLO=GLOSSARY )
        rustTexts = self.exportText( bible, 'rust' )
        exportToText = bible_organisational_system.exportToText
        del bible_organisational_system.exportToText
        try: pythonTexts = self.exportText( bible, 'python' )
        finally: bible_organisational_system.exportToText = exportToText
        self.assertEqual( rustTexts, pythonTexts )

        self.assertEqual( [line.strip() for line in rustTexts['GLS'].splitlines() if line], ['Glossary', 'These words are unusual.', 'Abba A word for father.', 'Amen So be it.'] )
        self.assertEqual( re.sub( ' {2,}', '', rustTexts['FRT'] ), '\nPreface\n\n\nAbout us\nFirst paragraph.\nSecond paragraph.\n\nAbout you\nThird paragraph.\nAn item.\n' )
        self.assertNotIn( 'introduction', rustTexts['MRK'] ) # Still left out of ordinary books
        self.assertNotIn( 'heading', rustTexts['MRK'] )

    def test_plain_text_lists( self ) -> None: # The level numbers of our internal list markers aren't part of the text
        text = self.exportText( self.load( MRK=MARK.format( '' ) + '\\li1 An item\n\\li2 Another item\n' ), 'lists' )['MRK']
        self.assertTrue( text.endswith( '\n2 Second verse. An item Another item\n' ), text[-60:] )

    def test_plain_text_not_kept( self ) -> None:
        bible = self.load( FRT=PREFACE, MRK=MARK.format( '' ), GLO=GLOSSARY )
        counts = getExportNotKeptCounts( bible, 'toText' )
        self.assertEqual( (counts['introduction lines'],counts['section headings'],counts['paragraph breaks']), (1,1,2) )
        self.assertEqual( getExportNotKeptCounts( bible, 'toVPL' )['introduction lines'], 6 )


    def test_parse_references( self ) -> None:
        BRL = BibleReferenceList( BibleOrganisationalSystem( 'RSV' ) )
        for referenceString,expectedList in (
                ( 'See Job 9:8', [('JOB','9','8','')] ),
                ( 'See also 1 Corinthians 2:3', [('CO1','2','3','')] ),
                ( 'cf. Job 9:8', [('JOB','9','8','')] ),
                ( 'Voir Job 9:8', [('JOB','9','8','')] ),
                ( 'See 9:8', [('MRK','9','8','')] ),
                ( 'Isaiah 9:7; Daniel 2:44; See Isaiah 53:8', [('ISA','9','7',''),('DAN','2','44',''),('ISA','53','8','')] ),
                ):
            with self.subTest( referenceString=referenceString ), self.assertNoLogs( level='ERROR' ):
                successFlag, _haveWarnings, refList = BRL.parseReferenceString( referenceString, 'test', defaultBBB='MRK' )
                self.assertTrue( successFlag )
                self.assertEqual( refList, expectedList )
        self.assertFalse( BRL.parseReferenceString( 'See the note', 'test', defaultBBB='MRK' )[0] )

    def test_exported_links( self ) -> None:
        bible = self.load( MRK=MARK.format( '\\x + \\xo 1:1 \\xt See Job 9:8\\x* and\\x + \\xo 1:1 \\xt Isaiah 9:7; See Isaiah 53:8\\x* more' ) )
        USX = self.exportXML( bible, 'toUSXXML', 'DerivedFiles/usx_3.1.rng' )
        self.assertIn( '>See <ref loc="JOB 9:8">Job 9:8</ref>', USX )
        self.assertIn( '<ref loc="ISA 9:7">Isaiah 9:7</ref>; See <ref loc="ISA 53:8">Isaiah 53:8</ref>', USX )
        OSIS = self.exportXML( bible, 'toOSISXML', 'osisCore.2.1.1.xsd' )
        self.assertIn( 'See <reference osisRef="Job.9.8">Job 9:8</reference>', OSIS )
        self.assertRegex( OSIS, r'<reference osisRef="[^"]*Isa\.53\.8[^"]*">Isaiah 9:7; See Isaiah 53:8</reference>' )
        self.assertIn( 'See Job 9:8', re.sub( '<[^>]*>', '', OSIS ) )


if __name__ == '__main__': unittest.main()
