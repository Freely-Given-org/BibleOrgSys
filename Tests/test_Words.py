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

    def load( self, verses:str ):
        with tempfile.TemporaryDirectory() as folder:
            Path( folder ).joinpath( '08-RUT.usfm' ).write_text( f'\\id RUT\n\\h Ruth\n\\mt1 Ruth\n\\c 1\n\\p\n{verses}\n', encoding='utf-8' )
            bible = USFMBible( folder, 'Test', 'TST' )
            bible.loadBooks()
        return bible.books['RUT']

    def test_numbers_without_marked_words( self ) -> None:
        """ e.g., from MyBible -- a number belongs to the word before it, and there might not be one """
        book = self.load( '\\v 1 In the beginning,\\str 7225\\str* God\\str 430\\str* created\\str 1254\\str* \\str 853\\str* heaven' )
        self.assertEqual( [(word.text,[str(number) for number in word.strongsNumbers]) for word in book.getWords()],
                            [('beginning',['H7225']), ('God',['H430']), ('created',['H1254']), ('',['H853'])] )
        for word in book.getWords():
            self.assertEqual( book._processedLines[word.entryIndex].getCleanText()[word.span[0]:word.span[1]], word.text )

    def test_Hebrew_readings( self ) -> None:
        """ The word in the text and the one in the note are marked by OSIS files, but for the UHB we have to use the start of the note """
        def getReadings( verse:str ) -> list: return [(word.text,word.reading,word.noteIndex is not None) for word in self.load( f'\\v 1 {verse}' ).getWords()]
        self.assertEqual( getReadings( '\\w אִישׁ|strong="H376"\\w* \\w מידע|strong="H3045"\\w* \\f + \\ft Q \\+w מוֹדַ֣ע|strong="H4129"\\+w*\\f* \\w לְאִישָׁ֗הּ|strong="H376"\\w*' ),
                            [('אִישׁ','',False), ('מידע','ketiv',False), ('לְאִישָׁ֗הּ','',False), ('מוֹדַ֣ע','qere',True)] ) # Words in notes come last
        self.assertEqual( getReadings( '\\w לגאול|strong="H1350a"\\w*־\\w לִ֔י|strong="l"\\w* \\f + \\ft Q \\+w לִגְאָל|strong="H1350a"\\+w*\\f*' ),
                            [('לגאול','ketiv',False), ('לִ֔י','',False), ('לִגְאָל','qere',True)] ) # The note comes after the whole phrase
        self.assertEqual( getReadings( '\\w מידע|x-wType="x-ketiv"\\w*\\f + \\fqa \\+w מוֹדַ֣ע|x-wType="x-qere"\\+w*\\fqa*\\f*' ),
                            [('מידע','ketiv',False), ('מוֹדַ֣ע','qere',True)] )

    def test_Hebrew_sections( self ) -> None:
        book = self.load( '\\v 1 \\w אִישׁ|strong="H376"\\w*׃פ\n\\v 2 \\w אִישׁ|strong="H376"\\w*׃ס' )
        self.assertEqual( [(span.V,span.kind,span.subtype,span.text) for span in book.getSpans()], [('1','section','open','פ'), ('2','section','closed','ס')] )

    def test_morphemes( self ) -> None:
        first, second = self.load( '\\v 1 \\w הַ/כֹּֽהֲנִים֙|strong="d/3548" x-morph="OSHM:HTd/Ncmpa"\\w* \\w אִישׁ|strong="376"\\w*' ).getWords()
        self.assertEqual( [(part.text,part.rawStrongs,part.morphology) for part in first.morphemes], [('הַ','d','Td'), ('כֹּֽהֲנִים֙','3548','Ncmpa')] )
        self.assertEqual( second.morphemes, [] )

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
