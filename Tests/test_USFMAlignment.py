"""
Tests for loading unfoldingWord USFM with (sometimes faulty) \\zaln alignment markers.
"""
import re
import unittest
import tempfile
from pathlib import Path
from unittest import mock

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USFMBibleBook import USFMBibleBook, checkAlignmentMarkers


END = '\\zaln-e\\*'


def start( word:str ) -> str:
    return f'\\zaln-s |x-strong="H{word}" x-content="{word}"\\*'


def w( word:str ) -> str:
    return f'\\w {word}|x-occurrence="1" x-occurrences="1"\\w*'


class AlignmentTestCase(unittest.TestCase):

    def tearDown( self ) -> None:
        BibleOrgSysGlobals.setMissionCriticalFlag( False )
        BibleOrgSysGlobals.setStrictCheckingFlag( False )

    def load( self, verses:str, missionCritical:bool=False ) -> tuple[str,list,list[str]]:
        """ Returns the text, the alignments as (V, original words, translated words), and the load errors. """
        BibleOrgSysGlobals.setup( 'test_USFMAlignment', '0.2' )
        BibleOrgSysGlobals.preloadCommonData()
        BibleOrgSysGlobals.setMissionCriticalFlag( missionCritical )
        with tempfile.TemporaryDirectory() as folder:
            Path( folder ).joinpath( '16-NEH.usfm' ).write_text( f'\\id NEH\n\\c 2\n\\p\n{verses}\n', encoding='utf-8' )
            book = USFMBibleBook( USFMBible( folder, givenAbbreviation='ULT' ), 'NEH' )
            book.load( '16-NEH.usfm', folder )
        text = ' '.join( f'\\{marker} {text}' for marker,text in book._rawLines )
        self.assertNotIn( 'zaln', text )
        loadErrors = [error for error in book.checkResultsDictionary.get( 'Load Errors', [] ) if 'Expected v1' not in error]
        alignments = [(V, [originalWord[0] for originalWord in originalWords], [translatedWord[0] for translatedWord in translatedWords])
                        for _C,V,originalWords,_translatedString,translatedWords in book.getUWalignments()]
        return text, alignments, loadErrors

    def checkBoth( self, verses:str, words:str, normalAlignments:list, repairedAlignments:list, numErrors:int=1 ) -> None:
        """ The words must all be there (once) in both modes, but the alignments should only be deduced if it's mission critical. """
        texts = []
        for missionCritical,expectedAlignments in ((False,normalAlignments), (True,repairedAlignments)):
            with self.subTest( missionCritical=missionCritical ):
                text, alignments, errors = self.load( verses, missionCritical )
                self.assertEqual( re.findall( r'\\w (\w+)\|', text ), words.split() )
                self.assertEqual( alignments, expectedAlignments )
                self.assertEqual( len(errors), numErrors, errors )
                self.assertEqual( any( 'Repaired' in error for error in errors ), missionCritical and normalAlignments!=repairedAlignments )
                texts.append( ' '.join( text.split() ) )
        self.assertEqual( *texts )

    def test_balanced(self) -> None:
        """ Good text mustn't be changed. """
        for repair in (False, True):
            lines = [('c','2'), ('v',f'1 {start("a")}{start("b")}{w("One")}'), ('w',f'two|x="1"\\w*{END}{END},'), ('zaln-s',f'{start("c")[8:]}{w("three")}{END}.')]
            original = list( lines )
            self.assertEqual( checkAlignmentMarkers( lines, repair ), [] )
            self.assertEqual( lines, original )
        alignments = [('1',['a','b'],['One','two']), ('1',['c'],['three'])]
        self.checkBoth( f'\\v 1 {start("a")}{start("b")}{w("One")}\n{w("two")}{END}{END},\n{start("c")}{w("three")}{END}.', 'One two three', alignments, alignments, 0 )

    def test_unexpectedEnd(self) -> None:
        """ As in ULT NEH 2:13 """
        alignments = [('13',['a'],['they']), ('13',['b'],['and'])]
        self.checkBoth( f'\\v 13 {start("a")}{w("they")}{END}\n{w("were")}\n{w("down")}{END},\n{start("b")}{w("and")}{END}', 'they were down and', alignments, alignments )

    def test_earlyAndExtraEnds(self) -> None:
        """ As in ULT 2SA 23:8 """
        self.checkBoth( f'\\v 8 {start("z")}{w("Three")}{END}.\n{start("a")}{start("b")}{start("c")}{w("He")}{END}\n{w("was")}\n{w("lifting")}{END}\n{w("his")}\n{w("spear")}{END}{END}{END}\n{start("d")}{w("against")}{END}',
            'Three He was lifting his spear against',
            [('8',['z'],['Three']), ('8',['d'],['against'])],
            [('8',['z'],['Three']), ('8',['a','b','c'],['He','was','lifting','his','spear']), ('8',['d'],['against'])] )

    def test_missingEnd(self) -> None:
        """ The rest of the book should still load correctly. """
        self.checkBoth( f'\\v 1 {start("a")}{w("One")}\n{w("two")}.\n\\v 2 {start("b")}{w("three")}{END}', 'One two three',
            [('2',['b'],['three'])],
            [('1',['a'],['One','two']), ('2',['b'],['three'])] )

    def test_noWords(self) -> None:
        for verse in ( f'\\v 1 {w("One")}\n{w("two")}\n{start("a")}', f'\\v 1 {w("One")}\n{start("a")}{END}{w("two")}' ):
            with self.subTest( verse ):
                self.checkBoth( f'{verse}\n\\v 2 {start("b")}{w("three")}{END}', 'One two three', [('2',['b'],['three'])], [('2',['b'],['three'])] )

    def test_badlyFormed(self) -> None:
        self.checkBoth( f'\\v 1 \\zaln-s |x-strong="a"{w("One")}{END} {w("two")}\\zaln-e\n\\v 2 {start("b")}{w("three")}{END}', 'One two three',
            [('2',['b'],['three'])], [('2',['b'],['three'])], 3 )

    def test_multilineTitles(self) -> None:
        """ e.g., ULT Psa 3 and UST SNG -- all the words belong to the title or speaker """
        for marker in ('d','sp'):
            with self.subTest( marker ):
                text, alignments, _errors = self.load( f'\\v 1 {start("a")}{w("One")}{END}\n\\{marker} {start("b")}{w("Two")}\n{w("three")}{END}\n{start("c")}{w("four")}{END},\n{start("d")}{w("five")}\n{w("six")}{END}\n\\q1 \\v 2 {start("e")}{w("seven")}{END}' )
                self.assertEqual( re.findall( r'\\w (\w+)\|', text ), 'One Two three four five six seven'.split() )
                title = text[text.index( f'\\{marker} ' ):text.index( '\\q1' )]
                self.assertEqual( re.findall( r'\\w (\w+)\|', title ), 'Two three four five six'.split() )
                self.assertNotIn( '\\p', title )

    def test_textAfterChunkMarker(self) -> None:
        """ e.g., the stray full stop after ULT 2CH 6:13 -- mustn't lose it or leave the chunking marker there """
        for chunkMarker in ('\\ts\\*','\\s5'):
            for verses,expected in ( (f'\\v 1 {w("One")}\n{chunkMarker}\n.\n\\v 2 {w("two")}', r'One\|[^\\]*\\w\*\. \\v 2 '),
                                     (f'\\v 1 {w("One")}\n{chunkMarker} more\n\\v 2 {w("two")}', r'One\|[^\\]*\\w\* more \\v 2 '),
                                     (f'\\v 1 {w("One")}\n\\c 3\n{chunkMarker} Text\n\\v 1 {w("two")}', r'\\c 3 \\p Text \\v 1 '),
                                     (f'\\v 1 {w("One")}\n{chunkMarker} \\q1\n\\v 2 {w("two")}', r'\\w\* \\q1 +\\v 2 ') ):
                with self.subTest( verses ):
                    text, _alignments, errors = self.load( verses )
                    self.assertRegex( text, expected )
                    self.assertNotIn( chunkMarker[1:], text )
                    self.assertTrue( any( 'WITH text' in error for error in errors ), errors )

    def test_loadWithoutPreload(self) -> None:
        """ With each word on its own line (like the UHB and UGNT), nearly all the words got lost if preloadCommonData() hadn't been called first. """
        expected = ['H7225','H1254','H0430']
        lines = '\n'.join( f'\\w word{n}|lemma="x" strong="{number}"\\w*' for n,number in enumerate( expected ) )
        with tempfile.TemporaryDirectory() as folder, \
          mock.patch.multiple( BibleOrgSysGlobals, USFMParagraphMarkers=[], USFMCharacterMarkers=[], USFMAllExpandedCharacterMarkers=[], internal_SFMs_to_remove=[] ):
            Path( folder ).joinpath( '01-GEN.usfm' ).write_text( f'\\id GEN\n\\c 1\n\\p\n\\v 1\n{lines}\n', encoding='utf-8' )
            book = USFMBibleBook( USFMBible( folder, givenAbbreviation='UHB' ), 'GEN' )
            book.load( '01-GEN.usfm', folder )
        text = ' '.join( text for _marker,text in book._rawLines )
        self.assertEqual( re.findall( r'\\w (\w+)\|', text ), ['word0','word1','word2'] )
        self.assertEqual( re.findall( r'strong="(\w+)"', text ), expected )

    def test_strict(self) -> None:
        """ Strict mode should stop and say where the problem is. """
        BibleOrgSysGlobals.setStrictCheckingFlag( True )
        with self.assertRaisesRegex( ValueError, 'NEH 2:1 .*unexpected' ): self.load( f'\\v 1 {start("a")}{w("One")}{END}\n{w("two")}{END}' )


if __name__ == '__main__':
    unittest.main()
