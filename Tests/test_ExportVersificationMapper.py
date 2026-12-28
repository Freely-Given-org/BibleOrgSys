# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests for ExportVersificationMapper and its use by the fixed-versification (KJV) exporters.

Uses a small Malachi with original (Hebrew) numbering, i.e., three chapters with 14, 17 and 24 verses,
    where KJV has four chapters with 14, 17, 18 and 6 verses (Hebrew 3:19-24 is KJV 4:1-6).
"""
from pathlib import Path
import tempfile
import unittest

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Internals.ExportVersificationMapper import ExportVersificationMapper


HEBREW_MALACHI_VERSE_COUNTS = (14, 17, 24)


def makeHebrewMalachiFolder( folderpath:Path ) -> None:
    lines = ['\\id MAL Test Hebrew-numbered Malachi', '\\usfm 3.0', '\\h Malachi', '\\mt1 Malachi']
    for C, numVerses in enumerate( HEBREW_MALACHI_VERSE_COUNTS, start=1 ):
        lines += [f'\\c {C}', '\\p']
        lines += [f'\\v {V} Word{C}x{V}.' for V in range( 1, numVerses+1 )]
    folderpath.joinpath( '39MAL.usfm' ).write_text( '\n'.join(lines) + '\n', encoding='utf-8' )


def verseText( verseData ) -> str:
    return ' '.join( entry.getCleanText() or '' for entry in (verseData or []) if entry.getMarker() == 'v~' )


class ExportVersificationMapperTests( unittest.TestCase ):
    @classmethod
    def setUpClass( cls ) -> None:
        BibleOrgSysGlobals.verbosityLevel = 0
        cls.tempFolder = tempfile.TemporaryDirectory()
        cls.folderpath = Path( cls.tempFolder.name )
        makeHebrewMalachiFolder( cls.folderpath )
        cls.KJVVerseList = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' ).getNumVersesList( 'MAL' )
        assert cls.KJVVerseList == [14, 17, 18, 6]

    @classmethod
    def tearDownClass( cls ) -> None:
        cls.tempFolder.cleanup()

    def loadBible( self, versification=None ):
        bible = USFMBible( str(self.folderpath), 'Test', versification=versification ) if versification else USFMBible( str(self.folderpath), 'Test' )
        bible.loadBooks()
        return bible

    def test_declared_versification_is_mapped_to_KJV_slots( self ) -> None:
        mapper = ExportVersificationMapper( self.loadBible( 'org' ), 'KJV', 'test' )
        self.assertTrue( mapper.active )
        getVerseData = mapper.getBookVerseDataFunction( 'MAL', self.KJVVerseList )
        self.assertEqual( mapper.remappedBooks, ['MAL'] )
        self.assertEqual( verseText( getVerseData( 3, 18 ) ), 'Word3x18.' )
        self.assertEqual( verseText( getVerseData( 4, 1 ) ), 'Word3x19.' )
        self.assertEqual( verseText( getVerseData( 4, 6 ) ), 'Word3x24.' )
        self.assertIsNone( getVerseData( 3, 19 ) ) # Not a KJV verse
        # Every native verse must be used exactly once
        allText = [verseText( getVerseData( C, V ) ) for C, numVerses in enumerate( self.KJVVerseList, start=1 ) for V in range( 1, numVerses+1 )]
        self.assertEqual( sorted( allText ), sorted( f'Word{C}x{V}.' for C, numVerses in enumerate( HEBREW_MALACHI_VERSE_COUNTS, start=1 ) for V in range( 1, numVerses+1 ) ) )
        self.assertEqual( mapper.movedVerseCount, 6 )
        self.assertEqual( mapper.appendedVerseCount, 0 )

    def test_psalm_titles_are_kept_once( self ) -> None:
        """ Whether or not the versification has a verse zero for the title, and whether it's before or after the section heading """
        KJVVerseList = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' ).getNumVersesList( 'PSA' )
        for versification in ('OET-RV','org'):
            for titleFirst in (True,False):
                with self.subTest( versification=versification, titleFirst=titleFirst ), tempfile.TemporaryDirectory() as folder:
                    lines = ['\\id PSA Test', '\\h Psalms', '\\mt1 Psalms']
                    for C in range( 1, 151 ):
                        headings = [f'\\d Title{C}.', f'\\s1 Heading{C}']
                        lines += [f'\\c {C}'] + (headings if titleFirst else headings[::-1]) + ['\\q1', f'\\v 1 Word{C}x1.', '\\q1', f'\\v 2 Word{C}x2.']
                    Path( folder ).joinpath( '19PSA.usfm' ).write_text( '\n'.join(lines) + '\n', encoding='utf-8' )
                    bible = USFMBible( folder, 'Test', versification=versification )
                    bible.loadBooks()
                    mapper = ExportVersificationMapper( bible, 'KJV', 'test' )
                    getVerseData = mapper.getBookVerseDataFunction( 'PSA', KJVVerseList, includeChapterHeadings=True )
                    self.assertEqual( mapper.remappedBooks, ['PSA'] )
                    texts = [entry.getCleanText() for C,numVerses in enumerate( KJVVerseList, start=1 ) for V in range( 1, numVerses+1 )
                                for entry in getVerseData( C, V ) or [] if entry.getMarker() in ('d','v~')]
                    self.assertEqual( sorted( texts ), sorted( text for C in range( 1, 151 ) for text in (f'Title{C}.',f'Word{C}x1.',f'Word{C}x2.') ) )
                    for C in range( 1, 151 ): self.assertLess( texts.index( f'Title{C}.' ), texts.index( f'Word{C}x1.' ) )

    def test_undeclared_versification_uses_native_numbers( self ) -> None:
        mapper = ExportVersificationMapper( self.loadBible(), 'KJV', 'test' )
        self.assertFalse( mapper.active )
        getVerseData = mapper.getBookVerseDataFunction( 'MAL', self.KJVVerseList )
        self.assertEqual( verseText( getVerseData( 3, 18 ) ), 'Word3x18.' )
        self.assertIsNone( getVerseData( 4, 1 ) )

    def test_theWord_composer_puts_Hebrew_verses_into_KJV_slots( self ) -> None:
        from BibleOrgSys.Formats.theWordBible import composeTheWordBook
        BOS = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )
        for versification, expected41, expected318 in ( ('org', 'Word3x19.', 'Word3x18.'), (None, '', 'Word3x18.') ):
            bible = self.loadBible( versification )
            ourGlobals = {'unhandledMarkers':set(), 'bookNameMap':{}}
            bookLines = composeTheWordBook( bible, 'MAL', BOS, ourGlobals )
            self.assertEqual( len(bookLines), sum(self.KJVVerseList) )
            lines = {(C,V):line for C,V,line in bookLines}
            self.assertIn( expected318, lines[(3,18)] )
            if expected41:
                self.assertIn( expected41, lines[(4,1)] )
                self.assertIn( '(19)', lines[(4,1)] ) # The native verse number is shown
                self.assertNotIn( 'Word3x19.', lines[(3,18)] )
            else: # Undeclared: the extra Hebrew verses are appended to the end of chapter three as before
                self.assertEqual( lines[(4,1)], '' )
                self.assertIn( 'Word3x24.', lines[(3,18)] )

    def test_chapter_headings( self ) -> None:
        """ Major headings between a chapter number and the first verse are only included when asked for (and only once). """
        with tempfile.TemporaryDirectory() as folder:
            makeHebrewMalachiFolder( Path( folder ) )
            filepath = Path( folder ).joinpath( '39MAL.usfm' )
            filepath.write_text( filepath.read_text( encoding='utf-8' ).replace( '\\c 3\n', '\\c 3\n\\ms1 Part\n\\mr (3–4)\n\\s1 Section\n' ), encoding='utf-8' )
            for versification in ('org', None):
                bible = USFMBible( folder, 'Test', versification=versification ) if versification else USFMBible( folder, 'Test' )
                bible.loadBooks()
                for include in (True, False):
                    getVerseData = ExportVersificationMapper( bible, 'KJV', 'test' ).getBookVerseDataFunction( 'MAL', self.KJVVerseList, includeChapterHeadings=include )
                    found = [(C,V,entry.getMarker()) for C, numVerses in enumerate( self.KJVVerseList, start=1 ) for V in range( 1, numVerses+1 )
                                for entry in getVerseData( C, V ) or [] if entry.getMarker() in ('ms1','mr','s1')]
                    self.assertEqual( found, [(3,1,'ms1'), (3,1,'mr'), (3,1,'s1')] if include else [(3,1,'s1')] )

    def test_theWord_major_headings( self ) -> None:
        """ Major headings and table rows before verse one aren't lost, and major headings go with the following verse. """
        from BibleOrgSys.Formats.theWordBible import composeTheWordBook
        with tempfile.TemporaryDirectory() as folder:
            makeHebrewMalachiFolder( Path( folder ) )
            filepath = Path( folder ).joinpath( '39MAL.usfm' )
            filepath.write_text( filepath.read_text( encoding='utf-8' )
                    .replace( '\\c 2\n', '\\c 2\n\\tr \\tc1 Cell\n' )
                    .replace( '\\c 3\n', '\\c 3\n\\ms1 Part\n\\mr (3–4)\n\\s1 Section\n' )
                    .replace( '\\v 5 Word3x5.', '\\ms1 Next\n\\mr (5)\n\\s1 Another\n\\p\n\\v 5 Word3x5.' ), encoding='utf-8' )
            for versification in ('org', None):
                bible = USFMBible( folder, 'Test', versification=versification ) if versification else USFMBible( folder, 'Test' )
                bible.loadBooks()
                bookLines = composeTheWordBook( bible, 'MAL', BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' ), {'unhandledMarkers':set(), 'bookNameMap':{}} )
                lines = {(C,V):line for C,V,line in bookLines}
                self.assertEqual( len(bookLines), sum(self.KJVVerseList) )
                self.assertIn( 'Cell', lines[(2,1)] )
                self.assertTrue( lines[(3,1)].startswith( '<TS2>Part<Ts><TS3>(3–4)<Ts><TS1>Section<Ts>' ), lines[(3,1)] )
                self.assertNotIn( 'Next', lines[(3,4)] )
                self.assertTrue( lines[(3,5)].startswith( '<TS2>Next<Ts><TS3>(5)<Ts><TS1>Another<Ts>' ), lines[(3,5)] )


if __name__ == '__main__':
    unittest.main()
