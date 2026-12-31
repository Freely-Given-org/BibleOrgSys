#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later
#
# test_ExportNotKept.py
#
# Test the report of what each export can't keep

"""
The table in Internals/ExportNotKept.py says which kinds of information each export loses.

Here we export pairs of tiny Bibles which only differ in one kind of information.
If an export gives identical files for both of them, then it doesn't keep that information.

So if an exporter gets improved (or broken), test_table fails and shows how the table needs to be changed.
"""
import sys
import unittest
from unittest import mock
import contextlib
import io
import logging
import multiprocessing
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
import zipfile

sys.path.append( os.path.abspath( os.path.join( os.path.dirname(__file__), '../' ) ) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats import TeXBible
from BibleOrgSys.Formats.ESFMBible import ESFMBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Internals.ExportNotKept import EXPORT_NAMES, NOT_KEPT_BY_EXPORT, countInformation, getExportNotKeptCounts, getExportsNotKeptLines


HEADER = '\\id MRK\n\\usfm 3.0\n\\h Mark\n\\toc1 Mark\n\\mt1 Mark\n'
def makeText( verse2:str='two words', *, header:str=HEADER, intro:str='', chapter:str='', middle:str='' ) -> str:
    return f'{header}{intro}\\c 1\n{chapter}\\p\n\\v 1 One verse.\n\\v 2 Here {verse2} end.\n{middle}\\v 3 Three.\n\\c 2\n\\p\n\\v 1 Last.\n'

def values( template:str, first:str='Alpha', second:str='Beta' ) -> tuple[str,str]: # Is the information itself still there?
    return makeText( template.replace( '@', first ) ), makeText( template.replace( '@', second ) )
def lines( marker:str, first:str='Alpha', second:str='Beta', place:str='middle' ) -> tuple[str,str]:
    ending = '\\p\n' if place=='middle' else ''
    return tuple( makeText( **{place:f'\\{marker} {text}\n{ending}'} ) for text in (first,second) )
def styled( marker:str ) -> tuple[str,str]: # Is the formatting still there?
    return makeText( f'\\{marker} words\\{marker}* here' ), makeText( 'words here' )
def newlines( first:str, second:str='\\p\n' ) -> tuple[str,str]:
    return makeText( middle=first ), makeText( middle=second )
def headers( marker:str, first:str, second:str ) -> tuple[str,str]:
    return tuple( makeText( header=HEADER.replace( '\\mt1', f'\\{marker} {text}\n\\mt1' ) ) for text in (first,second) )
def aligned( lemma:str ) -> str: # The Strong's numbers are kept by more exports than the rest of the alignment
    return makeText( f'\\zaln-s |x-strong="G11" x-lemma="{lemma}" x-morph="Gr,N" x-occurrence="1" x-occurrences="1" x-content="λόγος"\\*\\w word|x-occurrence="1" x-occurrences="1"\\w*\\zaln-e\\*' )

SAMPLES = {
    'Strong’s numbers': values( '\\w grace|strong="@"\\w*', 'G11', 'G22' ),
    'lemmas': values( '\\w grace|lemma="@"\\w*' ),
    'morphology codes': values( '\\w grace|x-morph="@"\\w*' ),
    'other information about words': values( '\\w grace|x-other="@"\\w*' ),
    'links to Enhanced Resources': values( '\\w grace|x-target-links="@"\\w*', '00800100100008', '00800100100014' ),
    'word alignments': (aligned( 'λόγος' ), aligned( 'θεός' )),
    'glosses': values( '\\rb BB|gloss="@"\\rb*' ),
    'links': values( '\\jmp here|link-href="@"\\jmp*' ),
    'reference links': values( '\\ref Gen 2.1|GEN @:1\\ref*', '2', '3' ),
    'speakers of quotations': values( '\\qt-s |sid="q1" who="@"\\*word\\qt-e |eid="q1"\\*' ),
    'footnotes': values( 'word\\f + \\fr 1:2 \\ft @\\f*' ),
    'endnotes': values( 'word\\fe + \\fr 1:2 \\ft @\\fe*' ),
    'study notes': values( 'word\\ef + \\fr 1:2 \\ft @\\ef*' ),
    'cross-references': values( 'word\\x + \\xo 1:2 \\xt Gen @:1\\x*', '2', '3' ),
    'categories of notes': values( 'word\\ef + \\cat @\\cat*\\fr 1:2 \\ft note\\ef*' ),
    'pictures': values( 'word \\fig cap|src="@.jpg" size="col" ref="1:2"\\fig*' ),
    'published verse numbers': values( '\\vp @\\vp* word', '5b', '6b' ),
    'alternate verse numbers': values( '\\va @\\va* word', '5', '6' ),
    'published chapter numbers': lines( 'cp', 'A', 'B', place='chapter' ),
    'alternate chapter numbers': lines( 'ca', '5\\ca*', '6\\ca*', place='chapter' ),
    'chapter labels': lines( 'cl', place='chapter' ),
    'chapter descriptions': lines( 'cd', place='chapter' ),
    'section headings': lines( 's1' ),
    'references under headings': lines( 'r', '(Mat 1:1)', '(Mat 2:1)' ),
    'ranges under headings': lines( 'mr', '(1:1)', '(2:1)' ),
    'psalm titles': lines( 'd' ),
    'speaker headings': lines( 'sp' ),
    'acrostic headings': lines( 'qa', 'A', 'B' ),
    'remarks': lines( 'rem' ),
    'introduction lines': lines( 'ip', place='intro' ),
    'secondary titles': lines( 'mt2', place='intro' ),
    'short book names': headers( 'toc2', 'Alpha', 'Beta' ),
    'book abbreviations': headers( 'toc3', 'Alp', 'Bet' ),
    'paragraph breaks': newlines( '\\p\n', '' ),
    'indented paragraphs': newlines( '\\pi1\n' ),
    'blank lines': newlines( '\\b\n\\p\n' ),
    'poetry lines': newlines( '\\q1\n' ),
    'indented poetry lines': newlines( '\\q2\n', '\\q1\n' ),
    'list items': newlines( '\\li1\n' ),
    'table rows': newlines( '\\tr \\tc1 aa \\tc2 bb\n\\p\n', '\\p aa bb\n\\p\n' ),
    'sidebars': newlines( '\\esb\n\\p Alpha\n\\esbe\n\\p\n', '\\p Alpha\n\\p\n' ),
    'words of Jesus': styled( 'wj' ),
    'names of God': styled( 'nd' ),
    'added words': styled( 'add' ),
    'Old Testament quotations': styled( 'qt' ),
    'titles of books': styled( 'bk' ),
    'transliterated words': styled( 'tl' ),
    'selahs': styled( 'qs' ),
    'proper names': styled( 'pn' ),
    'geographic names': styled( 'png' ),
    'keywords': styled( 'k' ),
    'word list entries': styled( 'wg' ),
    'secondary language sources': styled( 'sls' ),
    'inline quotation references': styled( 'rq' ),
    'bold words': styled( 'bd' ),
    'italic words': styled( 'it' ),
    'emphasised words': styled( 'em' ),
    'small capitals': styled( 'sc' ),
    'superscripts': styled( 'sup' ),
    'custom markers': (makeText( '\\zone word\\zone*' ), makeText( '\\ztwo word\\ztwo*' )),
    }

ESFM_HEADER = HEADER.replace( '\\h ', '\\ide UTF-8\n\\rem ESFM v0.7 MRK\n\\rem WORDTABLE words.tsv\n\\h ' )
SAMPLES['ESFM word numbers'] = tuple( makeText( f'word¦{number}', header=ESFM_HEADER ) for number in (12,34) )
SAMPLES['kinds of added words'] = tuple( makeText( f'\\add {character}word\\add*', header=ESFM_HEADER ) for character in '≈#' )
SAMPLES['kinds of parallel lines'] = tuple( makeText( middle=f'\\q1 {character}Alpha\n\\p\n', header=ESFM_HEADER ) for character in '≈^' )
SAMPLES['alternative headings'] = tuple( makeText( middle=f'\\zalts1 {word}\n\\p\n', header=ESFM_HEADER ) for word in ('Alpha','Beta') )

VARIABLE_TEXT_REGEX = re.compile( r'\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d)?(?:\.\d+)?)?|\d\d:\d\d(?::\d\d(?:\.\d+)?)?|\d{1,2}-[A-Z][a-z]{2}-\d{4}|[0-9a-f]{8}-[0-9a-f-]{27}|\b[0-9a-f]{32,}\b' ) # Dates, times, IDs, and checksums


def loadBible( folder:Path, text:str ):
    if folder.exists(): shutil.rmtree( folder )
    folder.mkdir( parents=True )
    BibleClass, extension = (ESFMBible,'ESFM') if 'WORDTABLE' in text else (USFMBible,'usfm')
    folder.joinpath( f'42MRK.{extension}' ).write_text( text, encoding='utf-8' )
    bible = BibleClass( folder, givenName='Test' )
    bible.preload()
    bible.loadBooks()
    bible.abbreviation = 'TST'
    return bible

def getContents( folder:Path ) -> dict[str,str]:
    """ Returns the contents of the exported files (without the dates, etc.) """
    contents = {}
    def add( name:str, data:bytes ) -> None:
        if data.startswith( b'SQLite format 3\0' ):
            with contextlib.closing( sqlite3.connect( ':memory:' ) ) as database:
                database.deserialize( data )
                for (table,) in database.execute( "SELECT name FROM sqlite_master WHERE type='table'" ).fetchall():
                    contents[f'{name} {table}'] = repr( database.execute( f'SELECT * FROM "{table}"' ).fetchall() )
        else: contents[name] = data.decode( 'latin-1' )
    for filepath in sorted( folder.rglob( '*' ) ):
        if filepath.suffix == '.epub':
            with zipfile.ZipFile( filepath ) as epub:
                for name in epub.namelist(): add( name, epub.read( name ) )
        elif filepath.is_file() and filepath.suffix not in ('.zip','.bz2','.gzip','.gz'): # These are only copies of the other files
            add( str( filepath.relative_to( folder ) ), filepath.read_bytes() )
    return { name:VARIABLE_TEXT_REGEX.sub( '', text ) for name,text in contents.items() }

def doExports( text:str ) -> dict[str,dict[str,str]]:
    """ Do every export of the sample """
    folder = Path( tempfile.gettempdir() ).joinpath( f'BOSExportNotKept{os.getpid()}' ) # Always the same folder because its name goes into some of the exports
    noPDFs = mock.MagicMock( **{'Popen.return_value.communicate.return_value':(b'',b'')} )
    results = {}
    try:
        with contextlib.redirect_stdout( io.StringIO() ), mock.patch.object( TeXBible, 'subprocess', noPDFs ):
            bible = loadBible( folder.joinpath( 'source' ), text )
            for methodName in EXPORT_NAMES:
                outputFolder = folder.joinpath( methodName )
                outputFolder.mkdir()
                getattr( bible, methodName )( outputFolder )
                results[methodName] = getContents( outputFolder )
                if not results[methodName]: raise RuntimeError( f"{methodName} didn't make any files" )
    finally: shutil.rmtree( folder, ignore_errors=True )
    return results

def measure( description:str ) -> tuple[str,set[str]]:
    """ Returns the exports that don't keep this kind of information """
    logging.disable( logging.CRITICAL )
    BibleOrgSysGlobals.preloadCommonData()
    first, second = map( doExports, SAMPLES[description] )
    return description, {methodName for methodName in EXPORT_NAMES if first[methodName]==second[methodName]}


class ExportNotKeptTestCase( unittest.TestCase ):
    @classmethod
    def setUpClass( cls ) -> None:
        BibleOrgSysGlobals.preloadCommonData()
        cls.tempFolder = Path( tempfile.mkdtemp() )
    @classmethod
    def tearDownClass( cls ) -> None: shutil.rmtree( cls.tempFolder )

    def load( self, text:str ):
        logging.disable( logging.CRITICAL )
        try: return loadBible( self.tempFolder.joinpath( 'source' ), text )
        finally: logging.disable( logging.NOTSET )


    def test_table( self ) -> None:
        self.assertEqual( set( SAMPLES ), set( NOT_KEPT_BY_EXPORT ) )
        self.maxDiff = None
        with multiprocessing.get_context( 'spawn' ).Pool( min( 8, os.cpu_count() or 1 ) ) as pool:
            for description, methodNames in pool.imap( measure, SAMPLES ):
                with self.subTest( description=description ):
                    self.assertEqual( methodNames, set( NOT_KEPT_BY_EXPORT[description] ) )

    def test_counts( self ) -> None:
        """ Each sample has the kind of information that it's supposed to have """
        for description, (text,_otherText) in SAMPLES.items():
            with self.subTest( description=description ):
                book = self.load( text ).books['MRK']
                expectedCount = 3 if description=='paragraph breaks' else 1 # Each of the two chapters also starts with a paragraph
                self.assertEqual( countInformation( book )[description], expectedCount )
        plainCounts = countInformation( self.load( makeText() ).books['MRK'] )
        self.assertEqual( dict( plainCounts ), {'paragraph breaks':2} )

    def test_omitted_exports( self ) -> None:
        bible = self.load( SAMPLES['Strong’s numbers'][0] )
        names = [line.split( " '" )[0] for line in getExportsNotKeptLines( bible )]
        self.assertIn( 'USX2', names )
        self.assertEqual( [line.split( " '" )[0] for line in getExportsNotKeptLines( bible, omittedExports=('toUSX2XML',) )], [name for name in names if name != 'USX2'] )


if __name__ == '__main__':
    BibleOrgSysGlobals.verbosityLevel = 0
    unittest.main()
