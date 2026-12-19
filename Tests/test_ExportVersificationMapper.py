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


if __name__ == '__main__':
    unittest.main()
