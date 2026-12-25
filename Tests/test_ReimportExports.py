#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Check that our own exports are detected and can be loaded again without losing any verses.
"""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.append( str( Path( __file__ ).resolve().parent.parent ) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.UnknownBible import UnknownBible
from BibleOrgSys.Formats.DrupalBible import DrupalBible
from BibleOrgSys.Formats.SwordModules import OSISVerseImporter
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.VPLBible import guessBookCode


GENESIS = '''\\id GEN Test
\\h Genesis
\\mt1 Genesis
\\c 1
\\s1 The beginning
\\p
\\v 1 In the beginning,\\f + \\fr 1:1 \\ft A note.\\f* God created
\\v 2-3 the \\nd heavens\\nd* & the earth.
\\q1
\\v 4 Light
\\q2 and dark.
\\c 2
\\p
\\v 1 It was finished.
'''
MATTHEW = '''\\id MAT Test
\\h Matthew
\\mt1 Matthew
\\c 1
\\p
\\v 1 The book of the genealogy.
\\v 2 He said, \\wj “Follow me.”\\wj*
'''
EXPECTED = { ('GEN','1','1'):'In the beginning, God created', ('GEN','1','2'):'the heavens & the earth.', ('GEN','1','4'):'Light and dark.',
             ('GEN','2','1'):'It was finished.', ('MAT','1','1'):'The book of the genealogy.', ('MAT','1','2'):'He said, “Follow me.”' }


def getVerses( bible ) -> dict[tuple[str,str,str],str]:
    """ Returns the text of each verse (using the first verse number for a verse range). """
    verses:dict[tuple[str,str,str],str] = {}
    for BBB,bookObject in bible.books.items():
        C = V = '0'
        for entry in bookObject._processedLines:
            marker = entry.getMarker()
            if marker == 'c': C, V = entry.getCleanText(), '0'
            elif marker == 'v': V = entry.getCleanText().split( '-' )[0]
            elif marker in ('v~','p~') and V != '0':
                verses[(BBB,C,V)] = f"{verses.get( (BBB,C,V), '' )} {entry.getCleanText()}".strip()
    return { key:' '.join( text.split() ) for key,text in verses.items() if text and text!='- - -' }


class ReimportExportsTestCase( unittest.TestCase ):
    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.preloadCommonData()
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '01GENTEST.SFM' ).write_text( GENESIS, encoding='utf-8' )
        sourceFolder.joinpath( '41MATTEST.SFM' ).write_text( MATTHEW, encoding='utf-8' )
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def reload( self, exportName:str, expectedType:str ):
        outputFolder = self.tempFolder.joinpath( exportName )
        getattr( self.bible, exportName )( outputFolder )
        unknownBible = UnknownBible( outputFolder )
        reloaded = unknownBible.search( autoLoad=True, autoLoadAlways=True, autoLoadBooks=True )
        self.assertEqual( unknownBible.foundType, expectedType )
        if not reloaded.books: reloaded.loadBooks()
        return reloaded

    def test_reload( self ) -> None:
        for exportName,expectedType in (
                ('toUSXXML','USX XML Bible'), ('toUSFXXML','USFX XML Bible'), ('toVPL','VPL Bible'), ('toSwordModule','Sword Bible'),
                ('toHaggaiXML','Haggai XML Bible'), ('toZefaniaXML','Zefania XML Bible'), ('toOpenSongXML','OpenSong XML Bible'),
                ('toMyBible','MyBible Bible'), ('toDrupalBible','Drupal Bible'), ('toSwordSearcher','Forge Bible'), ('toESFM','ESFM Bible'),
                ('toEPUB','EPUB Bible'), ('toBibleQuote','BibleQuote Bible') ):
            with self.subTest( exportName ):
                if not hasattr( self.bible, exportName ): self.fail( f"No {exportName} export" )
                self.assertEqual( getVerses( self.reload( exportName, expectedType ) ), EXPECTED )

    def test_reload_EasyWorship( self ) -> None:
        verses = getVerses( self.reload( 'toEasyWorshipBible', 'EasyWorship Bible' ) ) # The export has all 66 books
        self.assertEqual( verses[('GEN','1','1')], EXPECTED[('GEN','1','1')] )
        self.assertEqual( verses[('MAT','1','2')], 'He said, "Follow me."' ) # The export changes curly quotes to straight ones

    def test_reload_OSIS( self ) -> None:
        """ Chapters inside poetry, words of Jesus, selah, tables, speakers and acrostic headings used to be lost. """
        from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible
        sourceFolder = self.tempFolder.joinpath( 'osisSource' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( '\\id PSA\n\\h Psalms\n\\mt1 Psalms\n\\c 1\n\\q1\n\\v 1 Blessed\n\\q2 is he. \\qs Selah.\\qs*\n'
                '\\c 2\n\\qa ALEPH\n\\q1\n\\v 1 Why?\n\\v 2 The kings\n', encoding='utf-8' )
        sourceFolder.joinpath( '41MATTEST.SFM' ).write_text( MATTHEW + '\\tr \\tc1 Reuben \\tc2 Simeon\n\\p\n\\v 3 After.\n', encoding='utf-8' )
        source = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        source.load()
        outputFolder = self.tempFolder.joinpath( 'osisOutput' )
        source.toOSISXML( outputFolder )
        filepath = next( outputFolder.rglob( '*.xml' ) )
        reloaded = OSISXMLBible( filepath.parent, givenName='TEST' )
        reloaded.loadBooks()
        self.assertEqual( set(reloaded.books), {'PSA','MAT'} )
        words = { BBB:' '.join( entry.getFullText() or '' for entry in bookObject._processedLines ) for BBB,bookObject in reloaded.books.items() }
        self.assertIn( '\\wj “Follow me.”\\wj*', words['MAT'] )
        for text in ('Reuben','Simeon','After.'): self.assertIn( text, words['MAT'] )
        for text in ('Selah.','ALEPH','Why?','The kings'): self.assertIn( text, words['PSA'] )

    def test_USFX_formatting( self ) -> None:
        reloaded = self.reload( 'toUSFXXML', 'USFX XML Bible' )
        for BBB in ('GEN','MAT'):
            self.assertEqual( *([(entry.getMarker(),entry.getFullText()) for entry in bible.books[BBB]._processedLines] for bible in (self.bible,reloaded)) )

    def test_BibleQuote_has_no_USFM( self ) -> None:
        outputFolder = self.tempFolder.joinpath( 'BibleQuote' )
        self.bible.toBibleQuote( outputFolder )
        for filepath in outputFolder.rglob( '*.htm' ):
            self.assertNotIn( '\\', filepath.read_text( encoding='utf-8' ) )

    def test_Drupal_upper_case_codes( self ) -> None:
        folder = self.tempFolder.joinpath( 'drupal' )
        folder.mkdir()
        folder.joinpath( 'test.bc' ).write_text( '*Bible\n#shortname fullname language\nTEST|Test|en\n\n*Chapter\n#book fullname shortname chap-count\nGEN|Genesis|Gen|50\n1SM|1 Samuel|1Sa|31\n\n'
                '*Context\n#Book Chapter Verse LineMark Context\nGEN|1|1||In the beginning\n1SM|2|3||Talk no more\n', encoding='utf-8' )
        bible = DrupalBible( str(folder), 'test' )
        bible.load()
        self.assertEqual( getVerses( bible ), { ('GEN','1','1'):'In the beginning', ('SA1','2','3'):'Talk no more' } )

    def test_guessBookCode( self ) -> None:
        self.assertEqual( [guessBookCode( text ) for text in ('GEN','FRT','Ge','Mt','1Co')], ['GEN','FRT','GEN','MAT','CO1'] )


class OSISVerseImporterTestCase( unittest.TestCase ):
    """ The entries in Sword modules. """
    class Book:
        def __init__( self ) -> None: self._rawLines = []
        def addLine( self, marker:str, text:str ) -> None: self._rawLines.append( (marker,text) )

    def convert( self, *entries ) -> list[tuple[str,str]]:
        book = self.Book()
        importer = OSISVerseImporter( book )
        for C,V,text in entries: importer.addEntry( text, C, V )
        return book._rawLines

    def test_words_and_titles( self ) -> None:
        self.assertEqual( self.convert( ('1','0','<title type="chapter">CHAPTER 1.</title>'),
                ('1','1','<w lemma="strong:H07225">In the beginning</w> <w lemma="strong:H0430"><divineName>God</divineName></w> &amp; <transChange type="added">was</transChange>') ),
            [('cl','CHAPTER 1.'), ('v','1 \\w In the beginning|strong="H7225"\\w* \\w \\+nd God\\+nd*|strong="H430"\\w* & \\add was\\add*')] )

    def test_preverse_and_poetry( self ) -> None:
        self.assertEqual( self.convert( ('1','1','<div type="x-milestone" subType="x-preverse" sID="pv1"/><title type="psalm" canonical="true">Of David.</title>'
                '<l level="1" sID="1"/><div type="x-milestone" subType="x-preverse" eID="pv1"/>Blessed<note><reference type="source">1:1 </reference>Or, happy</note><l level="1" eID="1"/><l level="2" sID="2"/>is he<l eID="2"/>') ),
            [('d','Of David.'), ('q1',''), ('v','1 Blessed\\f + \\fr 1:1 \\ft Or, happy\\f*'), ('q2','is he')] )

    def test_red_letter_across_verses( self ) -> None:
        self.assertEqual( self.convert( ('1','1','He said, <q who="Jesus" sID="q1" marker="“"/>Go'), ('1','2','now<q who="Jesus" eID="q1" marker="”"/> to them') ),
            [('v','1 He said, “\\wj Go\\wj*'), ('v','2 \\wj now\\wj*” to them')] )


if __name__ == '__main__':
    unittest.main()
