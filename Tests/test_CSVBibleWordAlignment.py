#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MPL-2.0
"""
Tests for matching Berean (BSB/MSB) table words to our word tables in CSVBible.

CHANGELOG:
    2026-11-30 Created for alignVerseWordsToWordTable() and insertWordNumber()
    2026-11-30 Check that words inside [square brackets] (added words) or {curly braces} never get word numbers
"""
import unittest

from BibleOrgSys.Formats.CSVBible import alignVerseWordsToWordTable, insertWordNumber


def tableWords( words:str, firstIndex:int=1000 ) -> list[tuple[int,int,str]]:
    """ Make (wordTableIndex, wordNumberInTable, word) entries from a space-separated string """
    return [(firstIndex+n, n, word) for n, word in enumerate( words.split(), start=1 )]

def verseWords( pairs:str ) -> list[tuple[int,str]]:
    """ Make (wordNumberInVerse, word) entries from a string like '2:δε 1:πολλοι' """
    return [(int(number), word) for number, word in (pair.split(':') for pair in pairs.split())]


class AlignVerseWordsTestCase(unittest.TestCase):

    def test_same_positions(self) -> None:
        self.assertEqual( alignVerseWordsToWordTable( verseWords('1:a 2:b 3:c'), tableWords('a b c') ),
                          {1:1001, 2:1002, 3:1003} )

    def test_mark_11_8_extra_first_word(self) -> None:
        # SR/OET-LV has καί πολλοί δέ ... but the Majority Text has πολλοὶ δὲ ... (MSB rows are in English order)
        table = tableWords( 'και πολλοι δε τα ἱματια αυτων εστρωσαν' )
        verse = verseWords( '2:δε 1:πολλοι 6:εστρωσαν 5:αυτων 3:τα 4:ἱματια' )
        self.assertEqual( alignVerseWordsToWordTable( verse, table ),
                          {1:1002, 2:1003, 3:1004, 4:1005, 5:1006, 6:1007} )

    def test_omitted_word_doesnt_shift_following_words(self) -> None:
        table = tableWords( 'a b c d e' )
        self.assertEqual( alignVerseWordsToWordTable( verseWords('1:a 2:b 3:d 4:e'), table ),
                          {1:1001, 2:1002, 3:1004, 4:1005} )

    def test_variant_words_in_table_follow_sequence(self) -> None:
        # Matthew 4:23: the table has a variant reading 'ο κυριος ἰησους' earlier in the verse
        table = tableWords( 'και περιηγεν ο κυριος ἰησους εν ολην την γαλιλαιαν ο ἰησους διδασκων' )
        verse = verseWords( '1:και 2:περιηγεν 3:ολην 4:την 5:γαλιλαιαν 6:ο 7:ἰησους 8:διδασκων' )
        result = alignVerseWordsToWordTable( verse, table )
        self.assertEqual( result[7], 1011 ) # The second ἰησους (after γαλιλαιαν), not the variant one
        self.assertEqual( result[8], 1012 )

    def test_reordered_unique_word(self) -> None:
        table = tableWords( 'a b c d' )
        result = alignVerseWordsToWordTable( verseWords('1:d 2:a 3:b 4:c'), table )
        self.assertEqual( result, {1:1004, 2:1001, 3:1002, 4:1003} )

    def test_unmatched_word_is_left_out(self) -> None:
        self.assertEqual( alignVerseWordsToWordTable( verseWords('1:a 2:x 3:b'), tableWords('a b') ),
                          {1:1001, 3:1002} )

    def test_each_table_word_used_once(self) -> None:
        result = alignVerseWordsToWordTable( verseWords('1:a 2:a'), tableWords('a') )
        self.assertEqual( list(result.values()), [1001] )

    def test_duplicate_verse_word_numbers(self) -> None:
        # A source word can be split across several English rows
        self.assertEqual( alignVerseWordsToWordTable( verseWords('1:a 2:b 2:b'), tableWords('a b') ),
                          {1:1001, 2:1002} )


class InsertWordNumberTestCase(unittest.TestCase):

    def test_insertWordNumber(self) -> None:
        self.assertEqual( insertWordNumber( ' Many [ in the crowd ]', 7 ), ' Many¦7 [ in the crowd ]' )
        self.assertEqual( insertWordNumber( ' spread [them]', 12 ), ' spread¦12 [them]' )
        self.assertEqual( insertWordNumber( ' of God’s', 5 ), ' of¦5 God¦5’s¦5' )
        self.assertEqual( insertWordNumber( ' road.', 9 ), ' road¦9.' )

    def test_insertWordNumber_final_punctuation(self) -> None:
        # These only started reaching insertWordNumber when alignment matched more words
        self.assertEqual( insertWordNumber( ' )', 3 ), ' )' )
        self.assertEqual( insertWordNumber( ' (', 3 ), ' (' )
        self.assertEqual( insertWordNumber( ' tetrarch )', 3 ), ' tetrarch¦3 )' )
        self.assertEqual( insertWordNumber( ' [the Sea] of Tiberias )', 3 ), ' [the Sea] of¦3 Tiberias¦3 )' )
        self.assertEqual( insertWordNumber( ' “Sent”', 3 ), ' “Sent¦3”' )
        self.assertEqual( insertWordNumber( ' sins…', 3 ), ' sins¦3…' )
        self.assertEqual( insertWordNumber( " Jesus'", 3 ), " Jesus¦3'" )

    def test_insertWordNumber_square_brackets(self) -> None:
        # Words inside square brackets are added words, so never get word numbers
        self.assertEqual( insertWordNumber( ' [it was] good ', 4 ), ' [it was] good¦4 ' )
        self.assertEqual( insertWordNumber( ' [ is the] smallest ', 4 ), ' [ is the] smallest¦4 ' )
        self.assertEqual( insertWordNumber( ' dividing [ the bird ] completely ', 4 ), ' dividing¦4 [ the bird ] completely¦4 ' )
        self.assertEqual( insertWordNumber( ' [ They had 736 horses, 245 mules, ] ', 4 ), ' [ They had 736 horses, 245 mules, ] ' )
        self.assertEqual( insertWordNumber( ' [the] weeds [come] from ', 4 ), ' [the] weeds¦4 [come] from¦4 ' )
        # Deu 32:43 has a bracket split by a paragraph break
        self.assertEqual( insertWordNumber( ' Rejoice, [O heavens, with Him,', 4 ), ' Rejoice¦4, [O heavens, with Him,' )
        self.assertEqual( insertWordNumber( 'and let all God’s angels worship Him.]', 4 ), 'and let all God’s angels worship Him.]' )

    def test_insertWordNumber_curly_braces(self) -> None:
        # Words inside curly braces never get word numbers either
        self.assertEqual( insertWordNumber( ' {will} you go', 4 ), ' {will} you¦4 go¦4' )
        self.assertEqual( insertWordNumber( ' the stars {as well} ', 4 ), ' the¦4 stars¦4 {as well} ' )
        self.assertEqual( insertWordNumber( ' { will give } Pharaoh', 4 ), ' { will give } Pharaoh¦4' )
        self.assertEqual( insertWordNumber( ' [the] weeds {come from}', 4 ), ' [the] weeds¦4 {come from}' )


if __name__ == '__main__':
    unittest.main()
