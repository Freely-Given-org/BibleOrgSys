#!/usr/bin/env -S uv run
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MPL-2.0
"""
Tests for importing and exporting Unified Scripture JSON (USJ) files.
"""
import json
import logging
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USJBible import USJBible, USJBibleFileCheck, checkUSJ, convertUSJToUSX, convertUSXToUSJ, isUSJFile
from BibleOrgSys.UnknownBible import UnknownBible


USFM = r'''\id RUT - Test
\usfm 3.1
\ide UTF-8
\h Ruth
\toc1 The Book of Ruth
\mt1 Ruth
\is1 About
\ip Some \it introduction\it*.
\c 1
\s1 A heading
\p
\v 1 In the \w days|strong="H3117"\w* \w when|strong="H1961"\w* the \nd Lord\nd*\f + \fr 1:1 \ft Or \fq God\ft , as in \wj this\wj* one.\f* was
\v 2-3 good,\x - \xo 1:2 \xt \ref Gen 1:2|GEN 1:2\ref*\x* he \qt-s |who="Boaz"\*said\qt-e\*
\q1 a poem
\q2 and more
\b
\p
\v 4 with
\tr \th1 Day \th2 Tribe
\tr \tc1 1st \tc2 Judah
\li1 “An item”
\c 2
\p
\v 1 The end.
'''


class USJTestCase( unittest.TestCase ):

    def setUp( self ) -> None:
        BibleOrgSysGlobals.setup( 'test_USJBible', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        temporaryDirectory = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryDirectory.cleanup )
        self.folder = Path( temporaryDirectory.name )

    def loadUSFM( self, text:str=USFM ) -> USFMBible:
        source = self.folder.joinpath( 'source' )
        source.mkdir()
        source.joinpath( '08-RUT.usfm' ).write_text( text, encoding='utf-8' )
        bible = USFMBible( source, givenName='Test', givenAbbreviation='TST' )
        bible.loadBooks()
        return bible

    def loadUSJ( self, *contents:list, filename:str='book{}.usj', **others ) -> USJBible:
        source = self.folder.joinpath( 'USJ' )
        source.mkdir()
        for j,content in enumerate( contents, start=1 ):
            source.joinpath( filename.format( j ) ).write_text( json.dumps( { 'type':'USJ', 'version':'3.1', 'content':content, **others } ), encoding='utf-8' )
        bible = USJBible( source, 'Test' )
        bible.loadBooks()
        return bible

    @staticmethod
    def getLines( bible, BBB:str='RUT' ) -> list[tuple[str,str]]:
        return [(entry.getMarker(),entry.getOriginalText() or '') for entry in bible.books[BBB]._processedLines]


    def test_round_trip( self ) -> None:
        bible = self.loadUSFM()
        with self.assertNoLogs( level=logging.ERROR ): result = bible.toUSJ( self.folder.joinpath( 'export' ) )
        self.assertEqual( result, (0, '', '') )
        filepath = self.folder.joinpath( 'export/USJFiles/008RUT.usj' )
        document = json.loads( filepath.read_text( encoding='utf-8' ) )
        self.assertEqual( (document['type'],document['version']), ('USJ','3.1') )
        self.assertEqual( checkUSJ( document ), [] )
        self.assertEqual( document['content'][0], { 'type':'book', 'marker':'id', 'code':'RUT', 'content':['- Test'] } )
        with zipfile.ZipFile( self.folder.joinpath( 'export/AllUSJFiles.zip' ) ) as zf: self.assertEqual( zf.namelist(), ['008RUT.usj'] )

        with self.assertNoLogs( level=logging.ERROR ): imported = USJBibleFileCheck( filepath.parent, autoLoadBooks=True )
        self.assertIsInstance( imported, USJBible )
        def tidy( lines:list[tuple[str,str]] ) -> list[tuple[str,str]]: return [(marker,text.rstrip()) for marker,text in lines]
        self.assertEqual( tidy( self.getLines( imported ) ), tidy( self.getLines( bible ) ) )


    def test_exported_paragraphs( self ) -> None:
        self.loadUSFM().toUSJ( self.folder.joinpath( 'export' ) )
        content = json.loads( self.folder.joinpath( 'export/USJFiles/008RUT.usj' ).read_text( encoding='utf-8' ) )['content']
        paragraphs = [node for node in content if node['type'] == 'para' and node['marker'] in ('p','q1','b')]
        first = paragraphs[0]['content']
        self.assertEqual( first[0], { 'type':'verse', 'marker':'v', 'number':'1', 'sid':'RUT 1:1' } )
        self.assertEqual( first[1:4], ['In the ', { 'type':'char', 'marker':'w', 'strong':'H3117', 'content':['days'] }, ' '] ) # The single space is kept
        verseIndex = next( j for j,item in enumerate( first ) if isinstance( item, dict ) and item.get( 'number' ) == '2-3' )
        self.assertEqual( first[verseIndex-1], ' was ' ) # There's a space before the next verse
        self.assertNotIn( 'vid', paragraphs[1] )
        self.assertEqual( paragraphs[2], { 'type':'para', 'marker':'b' } )
        table = next( node for node in content if node['type'] == 'table' )
        self.assertEqual( [row['type'] for row in table['content']], ['table:row','table:row'] )
        self.assertEqual( table['content'][1]['content'][1], { 'type':'table:cell', 'marker':'tc2', 'align':'start', 'content':['Judah'] } )
        self.assertEqual( content[-2], { 'type':'chapter', 'marker':'c', 'number':'2', 'sid':'RUT 2' } )


    def test_doAllExports_knows_about_it( self ) -> None:
        from BibleOrgSys.Internals.ExportNotKept import EXPORT_NAMES
        self.assertEqual( EXPORT_NAMES['toUSJ'], 'USJ' )


    def test_detection( self ) -> None:
        self.loadUSFM().toUSJ( self.folder.joinpath( 'export' ) )
        for folder in (self.folder.joinpath( 'export' ), self.folder.joinpath( 'export/USJFiles' )):
            with self.subTest( folder=folder.name ):
                self.assertEqual( USJBibleFileCheck( folder ), 1 )
                self.assertEqual( UnknownBible( folder ).search(), 'USJ Bible' )
                self.assertIsInstance( UnknownBible( folder ).search( autoLoadBooks=True ), USJBible )
        other = self.folder.joinpath( 'other' )
        other.mkdir()
        other.joinpath( 'settings.json' ).write_text( '{"type": "something", "code": "RUT"}', encoding='utf-8' )
        self.assertFalse( isUSJFile( other.joinpath( 'settings.json' ) ) )
        self.assertIsNone( USJBibleFileCheck( other ) )
        # The type can be after the content
        other.joinpath( 'late.json' ).write_text( json.dumps( { 'content':['x'*9000], 'type':'USJ', 'version':'3.1' } ), encoding='utf-8' )
        self.assertTrue( isUSJFile( other.joinpath( 'late.json' ) ) )


    def test_books_are_found_by_their_contents( self ) -> None:
        def book( code:str, text:str ) -> list:
            return [{ 'type':'book', 'marker':'id', 'code':code, 'content':[] }, { 'type':'chapter', 'marker':'c', 'number':'1' },
                    { 'type':'para', 'marker':'p', 'content':[{ 'type':'verse', 'marker':'v', 'number':'1' }, text] }]
        bible = self.loadUSJ( book( 'MAT', 'Third' ), book( 'GEN', 'First' ) + book( 'EXO', 'Second' ) ) # The second file has two books
        self.assertEqual( list( bible.books ), ['GEN','EXO','MAT'] )
        for BBB,text,others in ( ('GEN','First','Second'), ('EXO','Second','First'), ('MAT','Third','First') ):
            allText = str( self.getLines( bible, BBB ) )
            self.assertIn( text, allText )
            self.assertNotIn( others, allText )


    def test_bad_file_does_not_stop_the_others( self ) -> None:
        good = [{ 'type':'book', 'marker':'id', 'code':'RUT', 'content':[] }, { 'type':'chapter', 'marker':'c', 'number':'1' }]
        bad = [{ 'type':'book', 'marker':'id', 'code':'GEN', 'content':[] }, { 'type':'mystery', 'content':['Words'] }]
        with self.assertLogs( level=logging.CRITICAL ): bible = self.loadUSJ( good, bad )
        self.assertEqual( list( bible.books ), ['RUT'] )
        self.assertIn( "Unsupported USJ node type 'mystery'", bible.checkResultsDictionary['Load Errors'][0] )


    def test_early_versions( self ) -> None:
        USX = convertUSJToUSX( { 'type':'USJ', 'version':'0.2.1', 'content':[ { 'type':'book:id', 'code':'RUT', 'content':['Test'] },
                                { 'type':'para:p', 'extra':None, 'content':[{ 'type':'verse:v', 'number':'1' }, 'Text'] } ] } )
        self.assertEqual( ET.tostring( USX, encoding='unicode' ),
            '<usx version="3.1"><book style="id" code="RUT">Test</book><para style="p"><verse style="v" number="1" />Text</para></usx>' )


    def test_missing_spaces_between_words( self ) -> None:
        r""" The reference converter leaves out any text that's only a space """
        def convert( *content, code:str='RUT' ) -> str:
            root = convertUSJToUSX( { 'type':'USJ', 'version':'3.1', 'content':[{ 'type':'book', 'marker':'id', 'code':code }, { 'type':'para', 'marker':'p', 'content':list( content ) }] } )
            return ''.join( root.itertext() )
        def word( text:str, marker:str='w' ) -> dict: return { 'type':'char', 'marker':marker, 'content':[text] }
        with self.assertLogs( level=logging.WARNING ) as logs:
            self.assertEqual( convert( word('In'), word('the'), { 'type':'ms', 'marker':'zaln-e' }, word('beginning'), ', ', word('God','nd') ), 'In the beginning, God' )
        self.assertIn( 'Added 2 spaces', logs.output[0] )
        with self.assertNoLogs( level=logging.WARNING ):
            self.assertEqual( convert( word('up'), word('on'), ' ', word('it') ), 'upon it' ) # This file has its spaces
            self.assertEqual( convert( word('起'), word('初') ), '起初' ) # Not used in this language
            self.assertEqual( convert( word('L','bd'), word('ord','sc') ), 'Lord' ) # Not separate words


    def test_checker( self ) -> None:
        document = { 'type':'USJ', 'version':3.1, 'content':[{ 'type':'book', 'code':'Ruth' }, 5, { 'marker':'p', 'content':'Text' }, { 'type':'row' }] }
        self.assertEqual( checkUSJ( document ), ['USJ: version should be a string', "content[0]: invalid book code 'Ruth'", 'content[1]: should be a string or an object',
                            'content[2]: type should be a string', 'content[2]: content should be an array', "content[3]: unknown type 'row'"] )
        self.assertEqual( checkUSJ( { 'type':'USJ' } ), ['USJ: missing version','USJ: missing content'] )
        self.assertEqual( checkUSJ( [] ), ['USJ: should be an object'] )


    def test_USX_to_USJ_whitespace( self ) -> None:
        root = ET.fromstring( '''<usx version="3.1">
  <para style="p" vid="RUT 1:1">
    <verse number="1" style="v" sid="RUT 1:1" />
    One<verse eid="RUT 1:1" />
    <verse number="2" style="v" sid="RUT 1:2" />Two <char style="add">
      <char style="nd">three</char>
    </char> <char style="it">four</char><verse eid="RUT 1:2" />
  </para>
</usx>''' )
        self.assertEqual( convertUSXToUSJ( root )['content'], [{ 'type':'para', 'marker':'p', 'content':[
            { 'type':'verse', 'marker':'v', 'number':'1', 'sid':'RUT 1:1' }, 'One ',
            { 'type':'verse', 'marker':'v', 'number':'2', 'sid':'RUT 1:2' }, 'Two ',
            { 'type':'char', 'marker':'add', 'content':[{ 'type':'char', 'marker':'nd', 'content':['three'] }] }, ' ',
            { 'type':'char', 'marker':'it', 'content':['four'] }] }] )


    def test_USX_keeps_spaces_after_milestones( self ) -> None:
        """ e.g., in aligned Bibles """
        source = self.folder.joinpath( 'USX' )
        source.mkdir()
        source.joinpath( '008RUT.usx' ).write_text( '<usx version="3.1"><book code="RUT" style="id" /><chapter number="1" style="c" sid="RUT 1" /><para style="p"><verse number="1" style="v" sid="RUT 1:1" />'
            '<ms style="zaln-s" /><char style="w">For</char><ms style="zaln-e" /> <ms style="zaln-s" /><char style="w">it</char><ms style="zaln-e" /> is<verse eid="RUT 1:1" /></para><chapter eid="RUT 1" /></usx>', encoding='utf-8' )
        from BibleOrgSys.Formats.USXXMLBible import USXXMLBible
        bible = USXXMLBible( source, 'Test' )
        bible.preload(); bible.loadBooks()
        self.assertIn( 'For it is', [entry.getCleanText() for entry in bible.books['RUT']._processedLines] )


if __name__ == '__main__':
    unittest.main()
