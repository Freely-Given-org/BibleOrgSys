#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Test the words (with their attributes) that are kept beside the text of a book,
    and comparing Strong's numbers that are spelt differently.
"""
from pathlib import Path
import pickle
import sys
import tempfile
import unittest

sys.path.append( str( Path( __file__ ).resolve().parent.parent ) )
from bible_organisational_system import parseStrongsNumbers
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.OSISXMLBible import convertUSFMCharacterMarkersToOSIS
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.theWordBible import convertUSFMWordFields
from BibleOrgSys.Internals.InlineMarkup import getStrongsLanguage, getStrongsNumbers


RUTH = '''\\id RUT
\\usfm 3.0
\\h Ruth
\\mt1 Ruth
\\c 1
\\p
\\v 1 \\w וַיְהִי|strong="c/1961" x-morph="OSHM:HC/Vqw3ms" x-id="08xeN"\\w* \\add \\+w בִּימֵי|lemma="יוֹם" strong="b:H3117" x-morph="He,R:Ncmpc"\\+w*\\add*\\f + \\ft K \\+w שׂוֹשׂ|strong="H7797 a"\\+w*\\f*
\\q1 \\w שְׁפֹט|strong="H8199" gloss="to_judge"\\w*. \\f + \\ft Note\\f*
\\v 2-3 No words, but \\w two|x-other="1"\\w*.
\\c 2
\\p
\\v 1 \\w Last|strong="9999999"\\w*
'''


class WordsTestCase( unittest.TestCase ):
    @classmethod
    def setUpClass( cls ) -> None:
        with tempfile.TemporaryDirectory() as folder:
            Path( folder ).joinpath( '08-RUT.usfm' ).write_text( RUTH, encoding='utf-8' )
            cls.bible = USFMBible( folder, 'Test', 'TST' )
            cls.bible.loadBooks()
        cls.book = cls.bible.books['RUT']

    def test_words( self ) -> None:
        words = self.book.getWords()
        self.assertEqual( [(word.C,word.V,word.text,[str(number) for number in word.strongsNumbers]) for word in words],
                    [('1','1','וַיְהִי',['H1961']), ('1','1','בִּימֵי',['H3117']), ('1','1','שׂוֹשׂ',['H7797a']), ('1','1','שְׁפֹט',['H8199']), ('1','2-3','two',[]), ('2','1','Last',[])] )
        self.assertEqual( [word.index for word in words], list( range( 6 ) ) )
        first, second, _inNote, fourth, fifth, _last = words
        self.assertEqual( (first.sourceID,first.rawStrongs,first.prefixes,first.morphologyScheme,first.morphology,first.lemma), ('08xeN','c/1961',['c'],'OSHM','HC/Vqw3ms',None) )
        self.assertEqual( first.attributes, {'strong':'c/1961','x-morph':'OSHM:HC/Vqw3ms'} )
        self.assertEqual( (second.sourceID,second.lemma,second.morphologyScheme,second.morphology), (None,'יוֹם','uW','He,R:Ncmpc') )
        self.assertEqual( [word.noteIndex is None for word in words], [True,True,False,True,True,True] )
        self.assertEqual( fourth.gloss, 'to_judge' )
        self.assertEqual( (fifth.rawStrongs,fifth.morphology,fifth.attributes), (None,None,{'x-other':'1'}) )
        for word in words: # Check that they're where they say they are
            source = self.book._processedLines[word.entryIndex]
            if word.noteIndex is not None: source = source.getExtras()[word.noteIndex]
            start, end = word.span
            self.assertEqual( source.getCleanText()[start:end], word.text )

    def test_selecting( self ) -> None:
        for reference,expected in ( ((1,1),4), (('1','2'),1), ((1,3),1), ((1,4),0), ((1,),5), ((2,),1), ((3,),0) ):
            with self.subTest( reference ): self.assertEqual( len( self.book.getWords( *reference ) ), expected )

    def test_pickling( self ) -> None:
        self.book.getWords()
        book = pickle.loads( pickle.dumps( self.book ) )
        self.assertNotIn( '_annotations', book.__dict__ )
        self.assertEqual( [word.text for word in book.getWords()], [word.text for word in self.book.getWords()] )

    def test_comparing_Strongs_numbers( self ) -> None:
        spellings = [parseStrongsNumbers( value, 'H' )[0] for value in ('c/1254 a','H1254a','c:H1254a','c,1254 a','H9002/H1254A')]
        self.assertEqual( len( set( spellings ) ), 1 )
        self.assertEqual( (str(spellings[0]),spellings[0].language,spellings[0].number,spellings[0].letter), ('H1254a','H',1254,'a') )
        other = parseStrongsNumbers( 'H1254' )[0]
        self.assertNotEqual( other, spellings[0] )
        self.assertTrue( other.isSameNumber( spellings[0] ) )
        self.assertFalse( other.isSameNumber( parseStrongsNumbers( 'G1254' )[0] ) )
        self.assertEqual( parseStrongsNumbers( '1254' )[0].language, '' )
        with self.assertRaises( ValueError ): parseStrongsNumbers( '1254', 'Hebrew' )

    def test_exporting_numbers_without_a_language( self ) -> None:
        self.assertEqual( [getStrongsLanguage( BBB ) for BBB in ('RUT','MRK','TOB')], ['H','G',''] )
        self.assertEqual( getStrongsNumbers( 'strong="c/1254 a"', 'H' ), [('H',1254)] )
        self.assertEqual( convertUSFMWordFields( '\\w x|strong="c/1254 a"\\w*', 'theWord', 'H' ), ('x<WH1254>',True) )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\w x|strong="c/1254 a"\\w*', defaultLanguage='H' ), '<w lemma="strong:H1254">x</w>' )
# end of WordsTestCase class


if __name__ == '__main__':
    BibleOrgSysGlobals.verbosityLevel = 0
    unittest.main()
