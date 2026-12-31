#!/usr/bin/env -S uv run
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MPL-2.0
"""
Tests for some problems that were found in the exports of the FLS, KCV, KJV-CW, NET, OPCB, OUCV, Bishops, and TAHOT demos,
    e.g., nested fields in notes, list headers, unusual paragraph markers, and // inside attributes.
"""
import logging
import re
import sqlite3
import tempfile
import unittest
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleWriter import getDefaultSchemaFilepath
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Internals.InlineMarkup import replaceOptionalLineBreaks
from BibleOrgSys.Reference.BibleReferences import quietReferenceMessages


HEADER = '\\id GEN - Test\n\\usfm 3.0\n\\ide UTF-8\n\\h Genesis\n\\toc1 Genesis\n\\toc2 Genesis\n\\toc3 Gen\n\\mt1 Genesis\n\\c 1\n'
READING_EXPORTS = ('toText','toVPL','toMarkdown','toHTML5','toDrupalBible','toMyBible','toMySword','toESword','totheWord','toOpenSongXML',
                    'toZefaniaXML','toHaggaiXML','toSwordSearcher','toOnlineBible','toAccordance','toYET','toBebliaXML','toBibleQuote','toTeX','toBibleDoor')


class ExportNestedNotesAndListsTestCase( unittest.TestCase ):

    def setUp( self ) -> None:
        BibleOrgSysGlobals.setup( 'test_ExportNestedNotesAndLists', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        temporaryDirectory = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryDirectory.cleanup )
        self.folder = Path( temporaryDirectory.name )

    def load( self, text:str ) -> USFMBible:
        source = self.folder.joinpath( 'source' )
        source.mkdir()
        source.joinpath( '01-GEN.usfm' ).write_text( HEADER + text, encoding='utf-8' )
        bible = USFMBible( source, givenName='Test', givenAbbreviation='TST' )
        bible.loadBooks()
        return bible

    def export( self, bible, functionName:str, **parameters ) -> str:
        """ Returns all the text in the files, including any databases """
        folder = self.folder.joinpath( functionName )
        folder.mkdir()
        result = getattr( bible, functionName )( folder, **parameters )
        if isinstance( result, tuple ): self.assertEqual( result[0], 0, result )
        texts:list[str] = []
        for filepath in sorted( folder.rglob( '*' ) ):
            if not filepath.is_file() or filepath.suffix in ('.zip','.gz','.bz2','.gzip','.css','.pdf','.sty'): continue
            if filepath.read_bytes().startswith( b'SQLite' ):
                connection = sqlite3.connect( filepath )
                for (table,) in connection.execute( "SELECT name FROM sqlite_master WHERE type='table'" ).fetchall():
                    texts += [value for row in connection.execute( f'SELECT * FROM "{table}"' ) for value in row if isinstance( value, str )]
                connection.close()
            else:
                texts.append( filepath.read_text( encoding='utf-8-sig', errors='replace' ) )
                if filepath.suffix in ('.usx','.xml'): ElementTree.parse( filepath ) # Fails if it's not well-formed
        self.assertTrue( texts, functionName )
        return '\n'.join( texts )

    def exportUSX( self, bible ) -> str:
        return re.sub( r'\s*\n\s*', '', self.export( bible, 'toUSXXML', validationSchema=getDefaultSchemaFilepath( 'DerivedFiles/usx_3.1.rng' ) ) )


    def test_list_headers_in_reading_exports( self ) -> None:
        bible = self.load( '\\lh\n\\v 1 Headerwords start\n\\li1 Itemwords\n\\lim1 Embeddedwords\n\\lf Footerwords\n\\p\n\\v 2 Next words\n' )
        for functionName in READING_EXPORTS:
            with self.subTest( functionName=functionName ):
                text = self.export( bible, functionName )
                for word in ('Headerwords','Itemwords','Embeddedwords','Footerwords'): self.assertIn( word, text )


    def test_words_are_not_joined_at_paragraphs( self ) -> None:
        markers = ('pmo','pc','po','pm','pmc','pr','mi2','ph1','lit','cls','m','nb')
        text = '\\p\n\\v 1 Start\n' + ''.join( f'\\{marker} Next{marker} end\n' for marker in markers )
        bible = self.load( text )
        for functionName in ('toMyBible','toVPL','toMySword','totheWord','toHTML5'):
            with self.subTest( functionName=functionName ): self.assertNotRegex( self.export( bible, functionName ), r'(Start|end)Next' )


    def test_VPL_keeps_table_rows( self ) -> None:
        self.assertRegex( self.export( self.load( '\\p\n\\v 1 Start\n\\tr \\tc1 Rowone \\tc2 Celltwo\n\\p\n\\v 2 End\n' ), 'toVPL' ), 'Start .*Rowone.*Celltwo' )


    def test_USX_notes_keep_all_their_text( self ) -> None:
        notes = (
            (r'\f + \fr 1:1 \fl Note \ft \+it Heb\+it* “hand” (so \fl KJV\ft , \+fl NASB\ft , \+fl NIV\ft ); \+fl NLT\ft  “No one.”\f*', '1:1 Note Heb “hand” (so KJV, NASB, NIV); NLT “No one.”'),
            (r'\f + \fr 1:1 \fl Note \ft Or “kin.” See the note at \xo Is 41:14.\f*', '1:1 Note Or “kin.” See the note at Is 41:14.'),
            (r'\f + \ft \+fr 7:16 \ft Persian.\f*', '7:16 Persian.'),
            (r'\f + \fr 1:1 \ft See \xt Mark 1:2\xt* more text.\f*', '1:1 See Mark 1:2 more text.'),
            (r'\x - \xo 1:1 \xt Mark 1:2\xt* and more\x*', '1:1 Mark 1:2 and more'),
            )
        USX = self.exportUSX( self.load( '\\p\n' + ''.join( f'\\v {v} Text{note} end.\n' for v,(note,_expected) in enumerate( notes, start=1 ) ) ) )
        noteTexts = [' '.join( ''.join( ElementTree.fromstring( match.group(0) ).itertext() ).split() ) for match in re.finditer( r'<note .*?</note>', USX )]
        self.assertEqual( noteTexts, [expected for _note,expected in notes] )


    def test_double_slashes_in_attributes( self ) -> None:
        text = r'\w word|x-gloss="to // from"\w* and // more'
        self.assertEqual( replaceOptionalLineBreaks( text, '<optbreak/>' ), r'\w word|x-gloss="to // from"\w* and <optbreak/> more' )
        self.assertEqual( replaceOptionalLineBreaks( '<char style="w" x="a // b">c</char> // d', '<optbreak/>' ), '<char style="w" x="a // b">c</char> <optbreak/> d' )
        bible = self.load( f'\\p\n\\v 1 The {text}.\n' )
        self.assertIn( 'x-gloss="to // from"', self.exportUSX( bible ) )
        self.assertIn( '<optionalLineBreak', self.export( bible, 'toUSFXXML' ) )


    def test_OSIS_is_valid( self ) -> None:
        bible = self.load( r'''\lh
\v 1 List of \w the \+nd Lord\+nd*|strong="H3068"\w* words
\li1 item
\p
\v 2 Then \add there \+add were\+add*\add* threescore and ten.\add* So.
\v 3 End\f + \fr 1:3 \ft Text \it Second Isaiah\it*, 127, and R. W, \it \+xo Is 40-66\it* (NCBC), 91.\f* here.
''' )
        OSIS = self.export( bible, 'toOSISXML', validationSchema=getDefaultSchemaFilepath( 'osisCore.2.1.1.xsd' ) )
        self.assertIn( '<divineName>Lord</divineName>', OSIS )
        self.assertIn( '40-66', OSIS )


    def test_BibleDoor_section_headings( self ) -> None:
        text = self.export( self.load( '\\ms1 Majorone\n\\ms2 Majortwo\n\\ms3 Majorthree\n\\p\n\\v 1 Text\n' ), 'toBibleDoor' )
        for word in ('Majorone','Majortwo','Majorthree'): self.assertIn( word, text )


    def test_exporters_do_not_complain_about_references( self ) -> None:
        bible = self.load( '\\p\n\\v 1 Text\\f + \\fr 1:1 \\ft See \\xt voir le chapitre 99:1000; Xyz 3:4\\xt*\\f* here.\\x - \\xo 1:1 \\xt Quelque 1:2; et 3\\x*\n' )
        for functionName in ('toOSISXML','toZefaniaXML','toHTML5'):
            with self.subTest( functionName=functionName ), self.assertNoLogs( level=logging.WARNING ): self.export( bible, functionName )
        with self.assertLogs( level=logging.WARNING ) as logs:
            with quietReferenceMessages(): logging.error( 'Hidden' )
            logging.error( 'Shown' )
        self.assertEqual( logs.output, ['ERROR:root:Shown'] )


if __name__ == '__main__':
    unittest.main()
