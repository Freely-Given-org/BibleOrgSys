#!/usr/bin/env -S uv run
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests for loading PalmBible+ PDB files in Formats/PalmDBBible.py.

The sample files are made here, because the real ones have copyrighted texts.
"""
import shutil
import struct
import tempfile
import unittest
from pathlib import Path

import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.AccordanceBible import ACCORDANCE_BOOK_NAMES, ACCORDANCE_DEUTEROCANON_NAMES
from BibleOrgSys.Formats.PalmDBBible import PALM_EXTRA_BOOK_CODES, PalmDBBibleFileCheck, assemblePalmDBText, getBBBFromPalmDBNumber, needsPalmDBSpace
from BibleOrgSys.Formats.YETBible import YET_EXTRA_BOOK_NUMBERS
from BibleOrgSys.UnknownBible import UnknownBible


SPECIAL_NUMBERS = { '<BOOK>':0xFFFF, '<CHAPTER>':0xFFFE, '<DESC>':0xFFFD, '<VERSE>':0xFFFC }

def makePDB( books, byteShifted:bool=False, rightToLeft:bool=False, encoding:str='utf-8', databaseType:bytes=b'bibl' ) -> bytes:
    """
    Make a PDB file from a list of (bookNumber,shortName,longName,chapters) where each chapter is a list of verse strings.

    The first pair of words in each verse is stored as a "compressed" word.
    """
    def getWords( verse ): return [word.replace( '~', '\x0e' ).replace( '¶', '\n' ) for word in verse.split( ' ' )]
    allWords = { word for _n,_s,_l,chapters in books for verses in chapters for verse in verses for word in getWords( verse ) if word not in SPECIAL_NUMBERS }
    simpleWords = sorted( (word.encode( encoding ) for word in allWords), key=lambda word: (len(word),word) )
    numbers = { word.decode( encoding ):n for n,word in enumerate( simpleWords, start=1 ) } | SPECIAL_NUMBERS
    pairs:list[tuple[int,int]] = []
    bookRecords = []
    for _n,_s,_l,chapters in books:
        verseTotals, chapterStarts, verseEnds, bookNumbers = [], [], [], []
        for verses in chapters:
            chapterStarts.append( len(bookNumbers) )
            for verse in verses:
                verseNumbers = [numbers[word] for word in getWords( verse )]
                if len(verseNumbers) > 1:
                    pair = tuple( verseNumbers[:2] )
                    if pair not in pairs: pairs.append( pair )
                    verseNumbers[:2] = [len(simpleWords) + pairs.index( pair ) + 1]
                bookNumbers += verseNumbers
                verseEnds.append( len(bookNumbers) - chapterStarts[-1] )
            verseTotals.append( len(verseEnds) )
        index = struct.pack( f'>H{len(chapters)}H{len(chapters)}I{len(verseEnds)}H', len(chapters), *verseTotals, *chapterStarts, *verseEnds )
        if byteShifted:
            bits = ''.join( f'{number & 0x3FFF:014b}' for number in bookNumbers )
            bits += '0' * (-len(bits) % 8)
            data = int( bits, 2 ).to_bytes( len(bits)//8, 'big' )
        else: data = struct.pack( f'>{len(bookNumbers)}H', *bookNumbers )
        bookRecords.append( [index] + [data[n:n+16] for n in range( 0, len(data), 16 )] ) # Lots of small records so that some words are split

    lengths = sorted( { len(word) for word in simpleWords } )
    wordIndex = struct.pack( '>H', len(lengths) + 1 ) \
                + b''.join( struct.pack( '>HHBB', length, sum( len(word)==length for word in simpleWords ), 0, 0 ) for length in lengths ) \
                + struct.pack( '>HHBB', 4, len(pairs), 1, 1 )
    wordData = b''.join( simpleWords ) + b''.join( struct.pack( '>HH', *pair ) for pair in pairs )
    wordRecords = [wordData[n:n+16] for n in range( 0, len(wordData), 16 )]

    info = b'TST'.ljust( 16, b'\0' ) + b'Test Version\n(Copyright us)'.ljust( 128, b'\0' ) \
            + struct.pack( '>cBHHH', b' ', (0 if byteShifted else 2) + (4 if rightToLeft else 0), 1, len(wordRecords), len(books) )
    records = [wordIndex] + wordRecords
    for (bookNumber,shortName,longName,_chapters),newRecords in zip( books, bookRecords ):
        info += struct.pack( '>HHH8s32s', bookNumber, len(records)+1, len(newRecords)-1, shortName.encode( encoding ), longName.encode( encoding ) )
        records += newRecords
    records = [info] + records

    header = b'test'.ljust( 60, b'\0' ) + databaseType + b'PPBL' + bytes( 8 ) + struct.pack( '>H', len(records) )
    offset = len(header) + 8*len(records) + 2
    recordList = b''
    for record in records:
        recordList += struct.pack( '>II', offset, 0 )
        offset += len(record)
    return header + recordList + bytes( 2 ) + b''.join( records )
# end of makePDB


SAMPLE_BOOKS = (
    ( 10, 'Gen', 'Genesis', [
        ['<BOOK> The Beginning <CHAPTER> Genesis 1 <DESC> The story ¶ ( Ps 8 : 3 - 5 ) <VERSE> In the beginning , God { Hebrew : ~i~ Elohim ~i~ . } made it .',
         '"It ~i~ was ~i~ good . " He said',
         'End of story . <DESC> The garden <VERSE> Then 12 , 000 men'],
        ['<CHAPTER> Second part <VERSE> ~r~ I ~i~ am ~i~ here ~r~ . <DESC> For later', 'Next ¶ line'] ] ),
    ( 230, 'Ps', 'Psalms', [ ['<VERSE> ~b~ A Psalm of David . ~b~ ~n~ ~b~ A Psalm of David . ~b~ ~n~ LORD , hear'] ] ),
    ( 145, '1Es', '1 Esdras', [ ['Josiah held'] ] ),
    ( 7777, 'Odd', 'Strange', [ ['Nothing here'] ] ),
    ( 730, 'Rev', 'Revelation', [ ["Christ ' s grace"] ] ),
    )


class PalmDBBibleTestCase(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_PalmDBBible', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.addCleanup( shutil.rmtree, self.tempFolder )

    def load(self, fileData:bytes, filename:str='sample.pdb'):
        self.tempFolder.joinpath( filename ).write_bytes( fileData )
        return PalmDBBibleFileCheck( self.tempFolder, autoLoadBooks=True )

    def getLines(self, bible, BBB:str) -> list[tuple[str,str]]:
        return [(entry.getMarker(),entry.getFullText()) for entry in bible.books[BBB]._processedLines
                    if not entry.getMarker().startswith( '¬' ) and entry.getMarker() not in ('id','h','toc2','toc3','headers','intro','chapters','v=','c#')]

    def test_load(self) -> None:
        for byteShifted in (False,True):
            with self.subTest( byteShifted=byteShifted ):
                bible = self.load( makePDB( SAMPLE_BOOKS, byteShifted ) )
                self.assertEqual( list( bible.books ), ['GEN','PSA','GES','REV'] )
                self.assertEqual( (bible.abbreviation,bible.name), ('TST','Test Version') )
                self.assertEqual( bible.checkResultsDictionary['Load Errors'], ["Unknown book number 7777 for 'Strange'"] )
                self.assertEqual( self.getLines( bible, 'GEN' ), [
                    ('mt1','The Beginning'),
                    ('c','1'), ('s1','The story'), ('r','(Ps 8:3-5)'), ('p',''),
                    ('v','1'), ('v~','In the beginning, God\\f + \\ft Hebrew: \\+add Elohim\\+add*.\\f* made it.'),
                    ('v','2'), ('v~','"It \\add was\\add* good." He said'),
                    ('v','3'), ('v~','End of story.'), ('s1','The garden'), ('p',''), ('v~','Then 12,000 men'),
                    ('c','2'), ('cl','Second part'), ('p',''),
                    ('v','1'), ('v~','\\wj I \\+add am\\+add* here\\wj*.'),
                    ('s1','For later'), ('p',''), ('v','2'), ('v~','Next'), ('m',''), ('v~','line') ] )
                self.assertEqual( self.getLines( bible, 'PSA' ), [
                    ('mt1','Psalms'), ('c','1'), ('d','A Psalm of David.'), ('p',''), ('v','1'), ('v~','LORD, hear') ] )
                self.assertEqual( self.getLines( bible, 'REV' )[-1], ('v~',"Christ's grace") )

    def test_encodings(self) -> None:
        bible = self.load( makePDB( [(10,'Gen','Génesis',[['Él dijo : “Sí ” — y']])], encoding='cp1252' ) )
        self.assertEqual( self.getLines( bible, 'GEN' )[0], ('mt1','Génesis') )
        self.assertEqual( self.getLines( bible, 'GEN' )[-1], ('v~','Él dijo: “Sí”— y') )

    def test_hebrew(self) -> None:
        """ The numbers in the notes are backwards. """
        bible = self.load( makePDB( [(10,'Gen','Genesis',[['{ 1 : 23 hC } בראשית { 52270 } ברא { 45210 }']])], rightToLeft=True, encoding='cp1255' ), 'q_test.PDB' )
        self.assertEqual( self.getLines( bible, 'GEN' )[-1], ('v~','\\f + \\ft Ch 32:1\\f*\\w בראשית|strong="H7225"\\w* \\w ברא|strong="H1254"\\w*') )

    def test_damaged(self) -> None:
        """ Shouldn't crash. """
        fileData = makePDB( SAMPLE_BOOKS )
        self.assertIn( "REV 1:1 is cut off", self.load( fileData[:-4] ).checkResultsDictionary['Load Errors'] )
        for length in (100, 300, 700):
            with self.subTest( length=length ): self.assertTrue( self.load( fileData[:length] ).checkResultsDictionary['Load Errors'] )

    def test_fileCheck(self) -> None:
        """ Other kinds of files are also named .pdb """
        subfolder = self.tempFolder.joinpath( 'sub' )
        subfolder.mkdir()
        self.tempFolder.joinpath( 'program.pdb' ).write_bytes( b'Microsoft C/C++ MSF 7.00' + bytes( 100 ) )
        subfolder.joinpath( 'other.PDB' ).write_bytes( makePDB( SAMPLE_BOOKS, databaseType=b'cnfg' ) )
        self.assertFalse( PalmDBBibleFileCheck( self.tempFolder ) )
        subfolder.joinpath( 'good.pdb' ).write_bytes( makePDB( SAMPLE_BOOKS ) )
        self.assertEqual( PalmDBBibleFileCheck( self.tempFolder ), 1 )
        self.assertEqual( len( PalmDBBibleFileCheck( self.tempFolder, autoLoadBooks=True ).books ), 4 )
        self.assertEqual( len( UnknownBible( subfolder ).search( autoLoadAlways=True, autoLoadBooks=True ).books ), 4 )

    def test_bookNumbers(self) -> None:
        expected = { 10:'GEN', 160:'NEH', 190:'EST', 220:'JOB', 260:'SNG', 290:'ISA', 310:'LAM', 330:'EZE', 460:'MAL', 470:'MAT', 730:'REV', 740:'GES', 5:None, 740+5:None, 0:None, 800:None }
        self.assertEqual( { number:getBBBFromPalmDBNumber( number ) for number in expected }, expected )

    def test_bookCodes(self) -> None:
        """ A bad code means that the book is lost. """
        for BBB in (*PALM_EXTRA_BOOK_CODES.values(), *YET_EXTRA_BOOK_NUMBERS, *ACCORDANCE_BOOK_NAMES, *ACCORDANCE_DEUTEROCANON_NAMES):
            with self.subTest( BBB=BBB ): self.assertTrue( bos_books_codes_py.is_valid_bos_book_code( BBB ) )

    def test_spaces(self) -> None:
        def join( text ): return ''.join( (' ' if needsPalmDBSpace( words[:n], word ) else '') + word for words in [text.split()] for n,word in enumerate( words ) )
        for text,expected in ( ('Luk 6 : 20 - 23 ; 7 : 1', 'Luk 6:20-23; 7:1'), ('12 , 000 or 1 . 5 and 1 , 2', '12,000 or 1.5 and 1, 2'),
                               ("the kings ' sons", "the kings' sons"), ('[ [ A ] ]', '[[A]]'), ('go ! " — they', 'go!"— they'), ('a — b', 'a — b') ):
            with self.subTest( text=text ): self.assertEqual( join( text ), expected )

    def test_badFormatting(self) -> None:
        problems = []
        self.assertEqual( assemblePalmDBText( ['a','\x0ei\x0e','b','{','c'], problems ), ['a \\add b {c\\add*'] )
        self.assertEqual( problems, ['unmatched {','unclosed formatting: add'] )


if __name__ == '__main__':
    unittest.main()
