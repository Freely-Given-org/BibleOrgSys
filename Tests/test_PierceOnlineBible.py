#!/usr/bin/env -S uv run
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests for loading Online Bible modules in Formats/PierceOnlineBible.py.

Real modules can't be included here, so we make some tiny ones with the same binary structures.
"""
import struct
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.PierceOnlineBible import PierceOnlineBible, PierceOnlineBibleFileCheck, convertNote, convertText
from BibleOrgSys.UnknownBible import UnknownBible

NUM_VERSES = 31_102
MAT_1_1 = 23_145 # Index (from zero) of the first verse in the New Testament
COMMON_WORDS = ['The', 'And', 'That', 'Christ', '  ,', '  .', '  }', ' -{', ' -[', '  ]', '  +-']
KEEP_CAPITALS = {'Christ'}


def makeModule( folder:Path, verses:dict[int,list], wide:bool=False, nonBible:bool=False, strongsOffset:int=0, lowerCase:bool=False ) -> None:
    """
    Each verse is a list containing words and control codes (which are integers).
    """
    folder.mkdir( parents=True, exist_ok=True )
    version = bytearray( 0x590 )
    version[0] = 8
    for j,word in enumerate( COMMON_WORDS ):
        if wide: version += (bytes( [len(word)*2] ) + word.encode( 'utf-16-le' )).ljust( 19, b'\0' )
        else: version[0x0d+10*j:0x0d+10*j+1+len(word)] = bytes( [len(word)] ) + word.encode( 'cp1252' )
        version[0x4e4+j] = word in KEEP_CAPITALS
    version[0x576] = nonBible
    struct.pack_into( '<H', version, 0x579, strongsOffset )
    version[0x57d] = strongsOffset != 0
    struct.pack_into( '<H', version, 0x58a, NUM_VERSES )

    # Each dictionary word gives the number of characters that are the same as the previous word
    words = sorted( {item for verse in verses.values() for item in verse if isinstance( item, str )} - set( COMMON_WORDS ) )
    tokens, xref, previous = '', bytearray( 102 ), ''
    lengths = bytearray()
    for word in words:
        common = 0
        while common < min( 7, len(word), len(previous) ) and word[common]==previous[common]: common += 1
        lengths.append( (common << 5) + len(word) - common )
        tokens += word[common:]
        previous = word
    for j in range( 0, len(lengths), 32 ): xref += (b'\0\0\0' + lengths[j:j+32]).ljust( 102, b'\0' )

    text, ndx = bytearray(), bytearray( (0,51 if wide else 35) ).ljust( 51 if wide else 35, b'\0' )
    for start in range( 0, NUM_VERSES, 32 ):
        entry, verseLengths = len(text).to_bytes( 3, 'little' ), []
        for index in range( start, start+32 ):
            before = len(text)
            for item in verses.get( index, [] ):
                code = item if isinstance( item, int ) else COMMON_WORDS.index( item )+5 if item in COMMON_WORDS else words.index( item )+257
                text += bytes( [code] ) if code < 0x80 else bytes( [0x80 | (code & 0x7f), code >> 7] )
            verseLengths.append( len(text) - before )
        if wide:
            for j in range( 0, 32, 2 ): entry += (verseLengths[j] | verseLengths[j+1] << 12).to_bytes( 3, 'little' )
        else: entry += bytes( verseLengths )
        ndx += entry

    for filename,contents in ( ('Version.Dat',version), ('Tokens.Dat',tokens.encode( 'utf-16-le' if wide else 'cp1252' )),
                               ('XrefNdx.Dat',xref), ('TextNdx.Dat',ndx), ('Text.Dat',text),
                               ('Version.Ext',b'TST\r\n\r\nTest Bible\r\nPublic Domain\r\n') ):
        folder.joinpath( filename.lower() if lowerCase else filename ).write_bytes( contents )


def getLines( thisBible, BBB:str ) -> list[tuple[str,str]]:
    return [(entry.getMarker(),entry.getFullText()) for entry in thisBible.books[BBB]._processedLines if entry.getFullText()]


class PierceOnlineBibleTestCase(unittest.TestCase):

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_PierceOnlineBible', '0.1' )
        BibleOrgSysGlobals.verbosityLevel = 0
        BibleOrgSysGlobals.preloadCommonData()
        temporaryFolder = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryFolder.cleanup )
        self.folder = Path( temporaryFolder.name )

    def load( self, verses, **kwargs ):
        folder = self.folder / 'TST'
        makeModule( folder, verses, **kwargs )
        thisBible = PierceOnlineBible( folder )
        thisBible.load()
        return thisBible

    def test_detection(self) -> None:
        for wide in (False,True):
            for lowerCase in (False,True):
                with self.subTest( wide=wide, lowerCase=lowerCase ):
                    folder = self.folder / f'{wide}{lowerCase}'
                    makeModule( folder, {0:[1,'The','beginning','  .']}, wide=wide, lowerCase=lowerCase )
                    result = UnknownBible( str(folder) ).search( autoLoad=True, autoLoadAlways=True, autoLoadBooks=True )
                    self.assertIsInstance( result, PierceOnlineBible )
                    self.assertIn( ('v~','The beginning.'), getLines( result, 'GEN' ) )

    def test_dictionary_is_not_a_Bible(self) -> None:
        makeModule( self.folder / 'Dict', {0:['beginning']}, nonBible=True )
        self.assertFalse( PierceOnlineBibleFileCheck( self.folder / 'Dict' ) )
        self.assertFalse( PierceOnlineBibleFileCheck( self.folder ) )
        self.assertEqual( UnknownBible( str(self.folder / 'Dict') ).search(), 'None found' )
        makeModule( self.folder / 'Bible', {0:['beginning']} )
        self.assertEqual( PierceOnlineBibleFileCheck( self.folder ), 1 )

    def test_missing_verses_do_not_move_others(self) -> None:
        for wide in (False,True):
            with self.subTest( wide=wide ):
                thisBible = self.load( {MAT_1_1:['first'], MAT_1_1+2:['third']}, wide=wide )
                self.assertEqual( list( thisBible.books ), ['MAT'] )
                lines = getLines( thisBible, 'MAT' )
                self.assertEqual( lines[lines.index( ('v','1') )+1], ('v~','first') )
                self.assertEqual( lines[lines.index( ('v','3') )+1], ('v~','third') )

    def test_capitals_and_characters(self) -> None:
        thisBible = self.load( {0:[1,'And','Christ','  ,',2,'lord','  ,','café','That','  .']} )
        self.assertIn( ('v~','And Christ, \\nd Lord\\nd*, café that.'), getLines( thisBible, 'GEN' ) )

    def test_verse_contents(self) -> None:
        thisBible = self.load( {0:['light','  ,',' -[','was','  ]','light','  .',0,' -{','Or','lamp','  }',0], 1:['light',1000+7225]}, strongsOffset=1000 )
        lines = getLines( thisBible, 'GEN' )
        self.assertIn( ('v~','light, \\add was\\add* light.\\f + \\fr 1:1 \\ft Or lamp\\f*'), lines )
        self.assertIn( ('v~','light\\str 7225\\str*'), lines )
        self.assertEqual( lines[0], ('id','GEN TST') )

    def test_headings(self) -> None:
        thisBible = self.load( {0:[4,'Creation',' -{','(Jn 1:1)','  }',4,'light'], 1:['dark',4,'Foreigners',' -{','[Foreigners:]','people','  }',4,'more']} )
        lines = getLines( thisBible, 'GEN' )
        for line in ( ('s1','Creation'), ('r','(Jn 1:1)'), ('v~','light'), ('v~','dark'), ('v~','more'),
                      ('s1','Foreigners\\f + \\fr 1:2 \\fq Foreigners: \\ft people\\f*') ):
            self.assertIn( line, lines )
        self.assertLess( lines.index( ('s1','Creation') ), lines.index( ('v','1') ) )

    def test_psalm_titles_and_colophons(self) -> None:
        PSA_3_1 = 13_958
        thisBible = self.load( {PSA_3_1:['<<A','Psalm','of','David>>','LORD'], MAT_1_1:['Amen','<<Written','here>>']} )
        lines = getLines( thisBible, 'PSA' )
        self.assertLess( lines.index( ('d','A Psalm of David') ), lines.index( ('v~','LORD') ) )
        self.assertIn( ('c','3'), lines[:lines.index( ('d','A Psalm of David') )] )
        self.assertIn( ('v~','Written here'), getLines( thisBible, 'MAT' ) )
        self.assertIn( 'cls', [entry.getMarker() for entry in thisBible.books['MAT']._processedLines] )

    def test_convertNote(self) -> None:
        for note,expected in (
                ('\\\\#Ge 1:1; Ex 2:3\\\\', '\\x + \\xo 1:2 \\xt Ge 1:1; Ex 2:3\\x*'),
                ('[Adam:] See \\\\#/CEVUK Ge 3:20\\\\.', '\\f + \\fr 1:2 \\fq Adam: \\ft See Ge 3:20.\\f*'),
                ('Heb [Havvah], that is [Living]', '\\f + \\fr 1:2 \\ft Heb \\fqa Havvah\\ft , that is \\fqa Living\\f*'),
                ('three (#1Ch 11:11)', '\\f + \\fr 1:2 \\ft three (1Ch 11:11)\\f*'),
                ('add words, and\\str 2532\\str* the', '\\f + \\fr 1:2 \\ft add words, and the\\f*') ):
            with self.subTest( note=note ): self.assertEqual( convertNote( note, '1', '2' ), expected )

    def test_convertText(self) -> None:
        for text,expected in (
                ('Babel [that is, Confusion], because', 'Babel [that is, Confusion], because'),
                ('Babel [that is] Confusion', 'Babel \\add that is\\add* Confusion'),
                ('light {1} and dark {2} {1) Or lamp 2) Or night}',
                    'light\\f + \\fr 1:2 \\ft Or lamp\\f* and dark\\f + \\fr 1:2 \\ft Or night\\f*') ):
            with self.subTest( text=text ): self.assertEqual( convertText( text, '1', '2' ), expected )
# end of PierceOnlineBibleTestCase class


if __name__ == '__main__':
    unittest.main()
