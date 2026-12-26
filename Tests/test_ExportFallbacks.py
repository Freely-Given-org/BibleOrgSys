#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests for exporting things that some formats have no direct place for:
    Greek Daniel and Esther and the Letter of Jeremiah, lettered verses (e.g., 50a),
    titles between verses, double spaces where notes were removed, and Greek and Hebrew words in TeX,
    chapters that aren't in the KJV, words that are only tagged, and note references with other punctuation.
"""
import logging
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys.Formats.SwordBible import SwordVersificationLayout, chooseSwordVersification, writeSwordRawTextModule
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Internals.ExportHelpers import getBibleWithHebrewCanonBooks, joinLetteredVerses

HEADER = '\\id {0} - Test\n\\h {1}\n\\toc1 {1}\n\\toc2 {1}\n\\toc3 {0}\n\\mt1 {1}\n'
GENESIS = HEADER.format( 'GEN', 'Genesis' ) + '''\\is1 The \\sc Kings\\sc* section
\\ip An introduction.
\\c 1
\\p
\\v 1 First verse \\f + \\ft Greek ἐν ἀρχῇ and Hebrew בְּרֵאשִׁית בָּרָא and α.\\f* continues.
\\v 2 Second verse.
\\p
\\v 2a Extra letter a.
\\v 2b Extra letter b.
\\v 3 Third verse.
'''
PSALMS = HEADER.format( 'PSA', 'Psalms' ) + '''\\c 1
\\d A title.
\\q1
\\v 1 One.
\\d BETH
\\q1
\\v 2 Two.
\\d The end.
'''
DANIEL_GREEK = HEADER.format( 'DAG', 'Daniel (Greek)' ) + '\\c 1\n\\p\n\\v 1 In the third year.\n\\v 2 The Lord gave.\n'
ESTHER_GREEK = HEADER.format( 'ESG', 'Esther (Greek)' ) + '\\c 1\n\\p\n\\v 1 In the second year.\n'
OTHER = HEADER.format( 'OTH', 'Other' ) + '\\ip Other things.\n'

JOEL_GERMAN = HEADER.format( 'JOL', 'Joel' ) + '''\\c 1
\\p
\\v 1 Eins\\f + \\fr 1,1 \\ft Notiz\\f*.
\\v 2 Zwei\\f + \\fr 1:2. \\ft Notiz\\f*.
\\c 3
\\p
\\v 1 Und danach.
\\v 5 Ende von drei.
\\c 4
\\s1 Gericht
\\p
\\v 1-2 Denn siehe.
\\v 3 Und das Los.
\\v 21 Und der HERR wohnt in Zion.
'''
ALIGNED = HEADER.format( 'RUT', 'Ruth' ) + '''\\c 1
\\p
\\v 1 \\w Now|x-occurrence="1" x-occurrences="1"\\w* a \\w gnat\\w* and \\w judge|judges\\w* and \\w famine|strong="H7458"\\w*.
'''


class ExportFallbackTests( unittest.TestCase ):
    def setUp( self ) -> None:
        self.temporaryFolder = tempfile.TemporaryDirectory()
        self.addCleanup( self.temporaryFolder.cleanup )
        self.folder = Path( self.temporaryFolder.name )

    def getBible( self, **books:str ) -> USFMBible:
        sourceFolder = self.folder.joinpath( 'Source' )
        sourceFolder.mkdir()
        for n,(name,USFM) in enumerate( books.items() ): sourceFolder.joinpath( f'{n+10}-{name}.usfm' ).write_text( USFM, encoding='utf-8' )
        thisBible = USFMBible( sourceFolder, 'Test', 'TST' )
        thisBible.loadBooks()
        self.assertEqual( len(thisBible.books), len(books) )
        return thisBible

    def export( self, thisBible, methodName:str, globPattern:str ) -> str:
        outputFolder = self.folder.joinpath( methodName )
        outputFolder.mkdir()
        self.assertTrue( getattr( thisBible, methodName )( outputFolder ) )
        return next( outputFolder.glob( globPattern ) ).read_text( encoding='utf-8-sig' )


    def test_getBibleWithHebrewCanonBooks( self ) -> None:
        thisBible = self.getBible( GEN=GENESIS, DAG=DANIEL_GREEK, ESG=ESTHER_GREEK )
        newBible = getBibleWithHebrewCanonBooks( thisBible, 'test' )
        self.assertEqual( list(newBible.books), ['GEN','DAN','EST'] )
        self.assertEqual( [bookObject.BBB for bookObject in newBible.books.values()], ['GEN','DAN','EST'] )
        self.assertEqual( list(thisBible.books), ['GEN','DNG','ESG'] ) # Not changed
        self.assertEqual( thisBible.books['DNG'].BBB, 'DNG' )
        self.assertEqual( list(getBibleWithHebrewCanonBooks( thisBible, 'test', ('DNG',) ).books), ['GEN','DAN','ESG'] )

    def test_getBibleWithHebrewCanonBooksHavingDaniel( self ) -> None:
        thisBible = self.getBible( DAN=DANIEL_GREEK.replace( 'DAG', 'DAN' ), DAG=DANIEL_GREEK )
        self.assertIs( getBibleWithHebrewCanonBooks( thisBible, 'test' ), thisBible )

    def test_greekBooksInLimitedFormats( self ) -> None:
        thisBible = self.getBible( GEN=GENESIS, DAG=DANIEL_GREEK, ESG=ESTHER_GREEK )
        self.assertIn( '\t27\t1\t1\tIn the third year.'.replace( '\t27', '27' ), self.export( thisBible, 'toSPB', '*.spb' ) )
        self.assertIn( '$$ Da 1:1\nIn the third year.', self.export( thisBible, 'toSwordSearcher', 'Bible.txt' ) )
        self.assertIn( 'EST|1|1||In the second year.', self.export( thisBible, 'toDrupalBible', 'Bible.txt' ) )
        self.assertIn( 'In the third year.', self.export( thisBible, 'totheWord', '*.ot' ) )
        self.assertIn( 'Dan. 1:1 ', self.export( thisBible, 'toAccordance', '*.txt' ) )
        YETText = self.export( thisBible, 'toYET', '*.yet' )
        self.assertIn( 'verse\t27\t1\t1\tIn the third year.', YETText.replace( '@@', '' ).replace( '@^', '' ) )
        self.assertIn( 'verse\t86\t1\t1\t', YETText ) # YET has its own number for Greek Esther
        outputFolder = self.folder.joinpath( 'e-Sword' ); outputFolder.mkdir()
        self.assertTrue( thisBible.toESword( outputFolder ) )
        with sqlite3.connect( next( outputFolder.glob( '*.bblx' ) ) ) as connection:
            self.assertEqual( connection.execute( 'SELECT Book FROM Bible WHERE Scripture LIKE "%In the third year.%"' ).fetchall(), [(27,)] )
        connection.close()

    def test_joinLetteredVerses( self ) -> None:
        thisBible = self.getBible( GEN=GENESIS )
        entries = list( joinLetteredVerses( thisBible.books['GEN']._processedLines ) )
        self.assertEqual( [entry.getCleanText() for entry in entries if entry.getMarker()=='v'], ['1','2','3'] )
        self.assertEqual( [entry.getCleanText() for entry in entries if entry.getMarker()=='v~'],
                            ['First verse  continues.','Second verse.','(2a)','Extra letter a.','(2b)','Extra letter b.','Third verse.'] )

    def test_letteredVersesInExports( self ) -> None:
        thisBible = self.getBible( GEN=GENESIS )
        expected = 'Second verse. (2a) Extra letter a. (2b) Extra letter b.'
        self.assertIn( f'GEN 1:2 {expected}\n', self.export( thisBible, 'toVPL', '*.txt' ) )
        self.assertIn( f'\t1\t2\t{expected}\n', self.export( thisBible, 'toSPB', '*.spb' ) )
        self.assertIn( f'GEN|1|2||{expected}\n', self.export( thisBible, 'toDrupalBible', 'Bible.txt' ) )
        self.assertIn( f'<verse number="2">{expected}</verse>\n', self.export( thisBible, 'toBebliaXML', '*.xml' ) )
        self.assertIn( f'$$ Ge 1:2\n{expected}\n$$ Ge 1:3\n', self.export( thisBible, 'toSwordSearcher', 'Bible.txt' ) )

    def test_noDoubleSpaces( self ) -> None:
        thisBible = self.getBible( GEN=GENESIS )
        for methodName,globPattern in ( ('toSwordSearcher','Bible.txt'), ('toOpenSongXML','*[!p]'), ('toText','*GEN.txt') ):
            with self.subTest( methodName=methodName ):
                self.assertIn( 'First verse continues.', self.export( thisBible, methodName, globPattern ) )

    def test_titlesBetweenVerses( self ) -> None:
        thisBible = self.getBible( PSA=PSALMS )
        AccordanceText = self.export( thisBible, 'toAccordance', '*.txt' )
        self.assertRegex( AccordanceText, r'Psa\. 1:1 [^\n]*One\.(<br>)?\nPsa\. 1:2 <i>BETH</i><br>Two\.<br><i>The end\.</i>' )
        MarkdownText = self.export( thisBible, 'toMarkdown', '*PSA.md' )
        self.assertIn( 'Chapter 1\n\nA title.\n1 One.\n\nBETH\n\n2 Two. The end.\n', MarkdownText )

    def test_introductionHeadings( self ) -> None:
        thisBible = self.getBible( GEN=GENESIS )
        self.assertIn( 'The Kings section\n', self.export( thisBible, 'toMarkdown', '*GEN.md' ) )
        HTMLText = self.export( thisBible, 'toHTML5', 'Website/*GEN*.html' )
        self.assertIn( 'introductionSectionHeading1', HTMLText )
        self.assertNotIn( '\\sc', HTMLText )

    def test_filenamesWithoutBookNumbers( self ) -> None:
        thisBible = self.getBible( GEN=GENESIS, OTH=OTHER )
        for methodName in ( 'toUSFM2', 'toUSFM3', 'toESFM' ):
            with self.subTest( methodName=methodName ):
                self.export( thisBible, methodName, '*GEN*' )
                filenames = [filepath.name for filepath in self.folder.joinpath( methodName ).iterdir()]
                self.assertTrue( any( filename.startswith( 'OTHBibleWriter' ) for filename in filenames ), filenames )

    def test_TeXGreekAndHebrew( self ) -> None:
        from BibleOrgSys.Formats import TeXBible
        from unittest.mock import patch
        thisBible = self.getBible( GEN=GENESIS )
        with patch.object( TeXBible.subprocess, 'Popen' ) as mockPopen: # We only want the .tex files
            mockPopen.return_value.communicate.return_value = (b'', b'')
            self.assertTrue( thisBible.toTeX( self.folder ) )
        TeXText = next( self.folder.glob( '*GEN*.tex' ) ).read_text( encoding='utf-8' )
        self.assertIn( '\\BibleGreekText{ἐν} \\BibleGreekText{ἀρχῇ}', TeXText )
        self.assertIn( '\\BibleHebrewText{בְּרֵאשִׁית בָּרָא} and α.', TeXText )

    def test_chapters_not_in_the_KJV( self ) -> None:
        thisBible = self.getBible( JOL=JOEL_GERMAN )
        lines = [line for line in self.export( thisBible, 'totheWord', '*.ot' ).split( '\n' ) if 'Zion' in line]
        self.assertEqual( len(lines), 1 )
        positions = [lines[0].index( text ) for text in ('Gericht', '(4:1-2)', 'Denn siehe.', '(4:3)', 'Und das Los.', '(4:21)', 'Und der HERR')]
        self.assertEqual( positions, sorted( positions ) )
        self.assertNotIn( 'Ende von drei', lines[0] ) # Because it's in verse 5
        for methodName,globPattern in (('toMySword','*.mybible'), ('toESword','*.bbl*')):
            outputFolder = self.folder.joinpath( methodName )
            outputFolder.mkdir()
            self.assertTrue( getattr( thisBible, methodName )( outputFolder ) )
            filepath = next( path for path in outputFolder.glob( globPattern ) if path.suffix != '.zip' )
            connection = sqlite3.connect( filepath )
            rows = connection.execute( "select Chapter,Verse from Bible where Book=29 and Scripture like '%Denn siehe.%Und der HERR%'" ).fetchall()
            connection.close()
            with self.subTest( methodName ): self.assertEqual( rows, [(3,21)] )

    def test_only_glossary_words_are_bold( self ) -> None:
        text = self.export( self.getBible( RUT=ALIGNED ), 'totheWord', '*.ot' )
        self.assertIn( 'Now a <b>gnat</b> and <b>judge</b> and famine<WH7458>.', text )

    def test_note_references_with_other_punctuation( self ) -> None:
        xml = self.export( self.getBible( JOL=JOEL_GERMAN ), 'toOSISXML', '*.xml' )
        self.assertIn( '<reference type="source" osisRef="Joel.1.1">1,1 </reference>', xml )
        self.assertIn( '<reference type="source" osisRef="Joel.1.2">1:2. </reference>', xml )


class SwordFallbackTests( unittest.TestCase ):
    @staticmethod
    def makeOSIS( *books ) -> str:
        return '<osis><osisText>' + ''.join( f'<div type="book" osisID="{osisBook}">'
                    + ''.join( f'<chapter osisID="{osisBook}.{C}" sID="{osisBook}.{C}"/>'
                        + ''.join( f'<verse osisID="{osisBook}.{C}.{V}" sID="{osisBook}.{C}.{V}"/>{osisBook} {C}:{V} text<verse eID="{osisBook}.{C}.{V}"/>' for V in (1,2) )
                        + f'<chapter eID="{osisBook}.{C}"/>' for C in chapters ) + '</div>'
                    for osisBook,chapters in books ) + '</osisText></osis>'

    def test_layoutSubstitutions( self ) -> None:
        textChapters = {('DanGr',1), ('DanGr',13), ('EpJer',1), ('Bar',1)}
        layout = SwordVersificationLayout( 'NRSVA', textChapters )
        self.assertEqual( layout.substitutions, {'DanGr':'Dan'} )
        self.assertEqual( layout.getBookStatus( 'DanGr' ), 'whole' )
        self.assertEqual( layout.getKey( 'DanGr', 1, 2 ), layout.getKey( 'Dan', 1, 2 ) )
        self.assertEqual( layout.getKey( 'DanGr', 13, 2 ), layout.getKey( 'Sus', 1, 2 ) )
        if 'EpJer' not in layout.books:
            self.assertEqual( layout.getKey( 'EpJer', 1, 2 ), layout.getKey( 'Bar', 6, 2 ) )
            self.assertEqual( layout.getKey( 'EpJer', 6, 2 ), layout.getKey( 'Bar', 6, 2 ) )
        # Not if the text has the usual book as well
        layout = SwordVersificationLayout( 'NRSVA', textChapters | {('Dan',1), ('Bar',6)} )
        self.assertEqual( layout.substitutions, {} )
        self.assertEqual( layout.getBookStatus( 'DanGr' ), 'partial' )
        self.assertFalse( layout.EpJerIsBar6 )

    def test_writeModule( self ) -> None:
        OSISText = self.makeOSIS( ('Gen',(1,)), ('EsthGr',(1,)), ('AddDan',(1,)), ('Bar',(1,)), ('EpJer',(1,)) )
        self.assertIn( chooseSwordVersification( OSISText ), ('NRSVA','KJVA','Catholic','Catholic2','LXX','Orthodox','Vulg','Synodal','Luther') )
        with tempfile.TemporaryDirectory() as folder:
            _driver, _name, counts = writeSwordRawTextModule( OSISText, Path(folder), 'test', 'NRSVA' )
            moduleText = Path(folder).joinpath( 'ot' ).read_text( encoding='utf-8' ) + Path(folder).joinpath( 'nt' ).read_text( encoding='utf-8' )
        self.assertEqual( counts['skippedBooks'], 0 )
        for text in ('EsthGr 1:2 text','AddDan 1:1 text','EpJer 1:2 text'): self.assertIn( text, moduleText )


class CheckResultsTests( unittest.TestCase ):
    def test_noBlankBooks( self ) -> None:
        with tempfile.TemporaryDirectory() as folder:
            Path(folder).joinpath( '10-GEN.usfm' ).write_text( GENESIS, encoding='utf-8' )
            Path(folder).joinpath( '11-PSA.usfm' ).write_text( PSALMS, encoding='utf-8' )
            thisBible = USFMBible( folder, 'Test', 'TST' )
            thisBible.loadBooks()
            thisBible.check()
            for _attempt in range( 2 ): # It mustn't change the results that belong to the books
                results = thisBible.getCheckResults()
                self.assertIn( 'All Books', results['ByBook'] )
                for BBB,bookResults in results['ByBook'].items():
                    if BBB != 'All Books': self.assertTrue( bookResults )
                    for something in bookResults.values(): self.assertTrue( something )

    def test_genericSystemIsQuiet( self ) -> None:
        from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
        with self.assertNoLogs( level=logging.WARNING ): BibleOrganisationalSystem( 'GENERIC' )


if __name__ == '__main__':
    unittest.main()
