#!/usr/bin/env -S uv run
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MPL-2.0
"""
Tests for the USX and USJ exports of extra books (e.g., glossaries and back matter) with introduction paragraphs or titles amongst their main contents,
    and for transliterations in OSIS files.
"""
import json
import re
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleWriter import getDefaultSchemaFilepath
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USXXMLBible import adjustExtraBook


GENESIS = '\\id GEN - Test\n\\usfm 3.0\n\\ide UTF-8\n\\h Genesis\n\\toc1 Genesis\n\\toc2 Genesis\n\\toc3 Gen\n\\mt1 Genesis\n' \
            '\\is1 Introductory\n\\ip Some words.\n\\ili1 An item.\n\\mt1 Genesis again\n\\c 1\n\\p\n\\v 1 In the beginning.\n'


class ExtraBookStylesTestCase( unittest.TestCase ):

    def setUp( self ) -> None:
        BibleOrgSysGlobals.setup( 'test_ExtraBookStyles', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        temporaryDirectory = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryDirectory.cleanup )
        self.folder = Path( temporaryDirectory.name )

    def load( self, genesis:str=GENESIS, **books:str ) -> USFMBible:
        source = self.folder.joinpath( 'source' )
        source.mkdir()
        source.joinpath( '01-GEN.usfm' ).write_text( genesis, encoding='utf-8' )
        for j,(code,text) in enumerate( books.items(), start=90 ):
            source.joinpath( f'{j}-{code}.usfm' ).write_text( f'\\id {code} - Test\n{text}', encoding='utf-8' )
        bible = USFMBible( source, givenName='Test', givenAbbreviation='TST' )
        bible.loadBooks()
        return bible

    def exportUSX( self, bible ) -> dict[str,str]:
        """ Returns the text of each book after checking that they're all valid """
        folder = self.folder.joinpath( 'USX' )
        folder.mkdir()
        result = bible.toUSXXML( folder, validationSchema=getDefaultSchemaFilepath( 'DerivedFiles/usx_3.1.rng' ) )
        self.assertEqual( result[0], 0, result )
        return { filepath.stem[-3:]:filepath.read_text( encoding='utf-8-sig' ) for filepath in folder.rglob( '*.usx' ) }

    def exportStyles( self, code:str, text:str ) -> list[str]:
        """ Returns the paragraph styles after the header lines """
        USX = self.exportUSX( self.load( **{code:text} ) )[code]
        return [style for style in re.findall( r'<para style="([^"]*)"', USX ) if style not in ('ide','h','toc1','toc2','toc3')]


    def test_glossary_with_only_introduction_paragraphs( self ) -> None: # e.g., WEB
        self.assertEqual( self.exportStyles( 'GLO', '\\h Glossary\n\\mt1 Glossary\n\\ip Some words.\n\\ili Abba: father\n\\ili Amen: so be it\n' ),
                            ['mt1','ip','li','li'] )

    def test_glossary_with_a_later_introduction_heading( self ) -> None: # e.g., MBTV
        self.assertEqual( self.exportStyles( 'GLO', '\\mt1 Glossary\n\\is1 About\n\\ip Words.\n\\li2 One\n\\is1 More\n\\li1 Two\n' ),
                            ['mt1','is1','ip','li2','s1','li1'] )

    def test_introduction_paragraphs_after_a_chapter( self ) -> None: # e.g., Brenton
        self.assertEqual( self.exportStyles( 'BAK', '\\mt1 Appendix\n\\c 1\n\\ip Words.\n\\ib\n\\is1 Heading\n\\is2 Lower\n\\ip More.\n' ),
                            ['mt1','ip','b','s1','s2','ip'] )

    def test_title_after_a_chapter( self ) -> None: # e.g., PEV
        self.assertEqual( self.exportStyles( 'XXF', '\\mt1 Title\n\\pc Centred\n\\c 1\n\\mt1 Part\n\\ip Words.\n\\ipr Right\n\\p Text\n\\ili Item\n' ),
                            ['mt1','pc','ms1','ip','pr','p','li'] )

    def test_each_peripheral_division_starts_again( self ) -> None: # e.g., PEV
        self.assertEqual( self.exportStyles( 'FRT', '\\periph Title Page|id="title"\n\\mt1 Title\n\\b\n\\mt3 Lower\n\\periph Preface|id="preface"\n\\mt1 Preface\n\\ip Words.\n\\p Text\n' ),
                            ['mt1','b','ms3','mt1','ip','p'] )

    def test_introduction_character_styles( self ) -> None:
        USX = self.exportUSX( self.load( BAK='\\mt1 Appendix\n\\p Text\n\\io1 Outline \\ior 1:1-5\\ior* here\n\\ip Quote \\iqt words\\iqt* here.\n\\im More \\iqt words\\iqt* here.\n' ) )['BAK']
        self.assertRegex( USX, r'<para style="li1">\s*Outline <ref loc="BAK 1:1-5">1:1-5</ref> here' )
        self.assertRegex( USX, r'<para style="ip">\s*Quote <char style="qt">words</char> here' )
        self.assertRegex( USX, r'<para style="m">\s*More <char style="qt">words</char> here' )

    def test_glossary_with_only_an_id_line( self ) -> None: # e.g., T4T
        with self.assertLogs( level='WARNING' ) as logs: books = self.exportUSX( self.load( GLO='' ) )
        self.assertEqual( list( books ), ['GEN'] )
        self.assertTrue( any( 'only has an \\id line' in line for line in logs.output ), logs.output )

    def test_ordinary_books_are_unchanged( self ) -> None:
        USX = self.exportUSX( self.load() )['GEN']
        self.assertEqual( re.findall( r'<para style="([^"]*)"', USX )[-6:], ['mt1','is1','ip','ili1','mt1','p'] )
        text = '<para style="p">Words</para><para style="is1">Heading</para>'
        self.assertEqual( adjustExtraBook( text, 'GEN' ), (text,[]) )
        self.assertEqual( adjustExtraBook( text, 'BAK' ), (text.replace( 'is1', 's1' ),['is1→s1']) )

    def test_USJ_has_the_same_styles( self ) -> None:
        bible = self.load( GLO='\\mt1 Glossary\n\\ip Some words.\n\\ili Abba: father\n' )
        folder = self.folder.joinpath( 'USJ' )
        folder.mkdir()
        bible.toUSJ( folder )
        (filepath,) = folder.rglob( '*GLO.usj' )
        self.assertEqual( [entry['marker'] for entry in json.loads( filepath.read_text( encoding='utf-8' ) )['content']], ['id','mt1','ip','li'] )


    def test_OSIS_transliterations( self ) -> None:
        words = r'\w Ἀρχὴ|lemma="ἀρχή" strong="G746" x-xlit="Archē"\w* \w τοῦ|x-xlit="tou & to"\w*'
        bible = self.load( GENESIS.replace( 'In the beginning', words ) )
        folder = self.folder.joinpath( 'OSIS' )
        folder.mkdir()
        result = bible.toOSISXML( folder, validationSchema=getDefaultSchemaFilepath( 'osisCore.2.1.1.xsd' ) )
        self.assertEqual( result[0], 0, result )
        (filepath,) = folder.rglob( '*.xml' )
        OSIS = filepath.read_text( encoding='utf-8' )
        self.assertIn( 'xlit="Archē">Ἀρχὴ</w>', OSIS )
        self.assertIn( '<w xlit="tou &amp; to">τοῦ</w>', OSIS )



if __name__ == '__main__': unittest.main()
