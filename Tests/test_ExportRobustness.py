#!/usr/bin/env -S uv run
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Regression tests for export problems found in the December 2026 demo builds:
    USX word attributes, tables (also in SwordSearcher, MyBible, and DrupalBible), optional line breaks, blank lines inside verses, and mismatched character fields;
    unclosed character fields (repaired only if mission critical);
    BCV books with only one entry; \\qs* on its own line; limiting the number of export workers; and malformed XML files.
"""
import re
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleWriter import findMalformedXMLFiles, getNumExportWorkers
from BibleOrgSys.Formats.ODFBible import addODFColumnSection
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USFMBibleBook import checkCharacterFields
from BibleOrgSys.Formats.USXXMLBible import USXXMLBible
from BibleOrgSys.Internals.InlineMarkup import removeOptionalLineBreaks, replaceTableCellMarkers


class ExportRobustnessTestCase(unittest.TestCase):

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_ExportRobustness', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.addCleanup( shutil.rmtree, self.tempFolder )

    def load(self, USFM:str, filename:str='15EZRTEST.SFM') -> USFMBible:
        sourceFolder = self.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( filename ).write_text( USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        return bible

    def getUSX(self, USFM:str) -> tuple[str,ElementTree.Element]:
        outputFolder = self.tempFolder.joinpath( 'usx' )
        self.load( USFM ).toUSXXML( outputFolder )
        xml = next( outputFolder.glob( '**/*.usx' ) ).read_text( encoding='utf-8-sig' )
        return xml, ElementTree.fromstring( xml )

    def test_USXWordAttributes(self) -> None:
        _xml, root = self.getUSX( '\\id EZR\n\\c 1\n\\p\n\\v 1 \\w Now|x-occurrence="1" x-occurrences="2"\\w*, \\w he|strong="H1"\\w*'
                    ' & \\add \\+w she|lemma="a&b" strong="H2"\\+w*\\add*\\f + \\fr 1:1 \\ft Note.\\f* \\w end|x-occurrence="1" x-occurrences="1"\\w*.\n' )
        self.assertEqual( [(char.text,dict(char.attrib)) for char in root.iter( 'char' ) if char.get( 'style' )=='w'],
            [('Now', {'style':'w', 'x-occurrence':'1', 'x-occurrences':'2'}), ('he', {'style':'w', 'strong':'H0001'}),
             ('she', {'style':'w', 'lemma':'a&b', 'strong':'H0002'}), ('end', {'style':'w', 'x-occurrence':'1', 'x-occurrences':'1'})] )
        for note in root.iter( 'note' ):
            tail = note.tail; note.clear(); note.tail = tail
        self.assertIn( 'Now, he & she end.', re.sub( r'\s+', ' ', ''.join( root.itertext() ) ) )

    def test_USXTables(self) -> None:
        _xml, root = self.getUSX( '\\id EZR\n\\c 2\n\\p\n\\v 1 There were:\n\\tr \\th1 Family \\thr2 Total\n\\tr \\tc1\n\\v 2 Parosh \\tcr2 2,172\n'
                    '\\tr \\tc1-2 \\it Both\\it* columns\n\\p\n\\v 3 After.\n' )
        self.assertEqual( len( root.findall( 'table' ) ), 1 )
        rows = root.findall( 'table/row' )
        self.assertEqual( [[(cell.get('style'),cell.get('align'),cell.get('colspan'),''.join(cell.itertext()).strip()) for cell in row] for row in rows],
            [[('th1','start',None,'Family'), ('thr2','end',None,'Total')],
             [('tc1','start',None,'Parosh'), ('tcr2','end',None,'2,172')],
             [('tc1','start','2','Both columns')]] )
        self.assertEqual( [verse.get('sid') or verse.get('eid') for verse in rows[0].iter( 'verse' )], ['EZR 2:1'] ) # The end of verse 1
        self.assertEqual( rows[1].find( 'cell/verse' ).get( 'sid' ), 'EZR 2:2' )

    def test_USXTablesCanBeReloaded(self) -> None:
        self.getUSX( '\\id EZR\n\\c 2\n\\p\n\\v 1 There were:\n\\tr \\tc1-2 Both \\tcr3 973\n' )
        reloaded = USXXMLBible( self.tempFolder.joinpath( 'usx/USX3Files' ), 'TEST' )
        reloaded.load()
        rowTexts = [entry.getAdjustedText() for entry in reloaded.books['EZR']._processedLines if entry.getMarker()=='tr']
        self.assertEqual( len(rowTexts), 1 )
        self.assertRegex( rowTexts[0], r'\\tc1-2 Both ?\\tcr3 973' )

    def test_USXBlankLinesInsideVerse(self) -> None:
        _xml, root = self.getUSX( '\\id EZR\n\\c 1\n\\p\n\\v 1 The words:\n\\b\n\\b\n\\p In the month\n\\v 2 Then.\n' )
        self.assertEqual( [verse.get('sid') or verse.get('eid')+' end' for verse in root.iter( 'verse' )],
                            ['EZR 1:1', 'EZR 1:1 end', 'EZR 1:2', 'EZR 1:2 end'] )
        self.assertEqual( [para.get('style') for para in root.iter( 'para' ) if para.find( 'verse' ) is not None], ['p','p'] )

    def test_USXMismatchedCharacterFields(self) -> None:
        with self.assertLogs( level='ERROR' ) as logs:
            _xml, root = self.getUSX( '\\id EZR\n\\c 1\n\\p\n\\v 1 One \\add two three\n\\p\n\\v 2 Four\\nd* five.\n' )
        self.assertTrue( any( 'mismatched character fields' in line for line in logs.output ) )
        self.assertEqual( ''.join( ''.join( root.itertext() ).split() ), 'Onetwothree' + 'Fourfive.' )

    def test_SelahEndMarkerOnOwnLine(self) -> None:
        bible = self.load( '\\id PSA\n\\c 3\n\\q1\n\\v 2 \\zaln-s |x-strong="H1" x-lemma="a" x-morph="b" x-occurrence="1" x-occurrences="1" x-content="c"\\*\\w God|x-occurrence="1" x-occurrences="1"\\w*\\zaln-e\\*.\n'
                    '\\qs\n\\zaln-s |x-strong="H5542" x-lemma="a" x-morph="b" x-occurrence="1" x-occurrences="1" x-content="d"\\*\\w Selah|x-occurrence="1" x-occurrences="1"\\w*\\zaln-e\\*\n\\qs*\n\\q1\n\\v 3 But.\n', '19PSATEST.SFM' )
        texts = [entry.getAdjustedText() for entry in bible.books['PSA']._processedLines if entry.getMarker()=='v~']
        self.assertEqual( texts[0], 'God. \\qs Selah\\qs*' )

    def test_characterFieldRepairs(self) -> None:
        for description, text, expected in (
                ('damaged closing marker', '1 One \\it two *. Three', '1 One \\it two \\it*. Three'),
                ('extra asterisk', '1 One \\it two \\it* *. Three', '1 One \\it two \\it*. Three'),
                ('missing closing marker', '1 One \\it two \\+nd three. ', '1 One \\it two \\+nd three.\\+nd*\\it* '),
                ('repeated opening marker', '1 One \\it two \\it three\\it*.', '1 One \\it two \\it*\\it three\\it*.'),
                ('missing opening marker', '1 One two\\it* three.', '1 One two three.'),
                ):
            with self.subTest( description ):
                lines = [('p',''), ('v',text), ('p',''), ('v','2 Next.')]
                unrepairedLines = list( lines )
                self.assertTrue( checkCharacterFields( unrepairedLines, repair=False ) )
                self.assertEqual( unrepairedLines, lines )
                self.assertTrue( checkCharacterFields( lines, repair=True ) )
                self.assertEqual( lines[1], ('v',expected) )
                self.assertEqual( checkCharacterFields( lines, repair=True ), [] )

    def test_goodCharacterFieldsUnchanged(self) -> None:
        lines = [('p',''), ('v','1 \\wj One * two\\f * \\fr 1:1 \\ft \\it Note *.\\f*'), ('v','2 three\\wj* and * four.'),
                    ('w','five|x-occurrence="1"\\w* \\zaln-e\\*'), ('q1','\\qs Selah'), ('qs*','')]
        lines[1] = ('v', lines[1][1].replace( 'One * two', 'One two' ))
        original = list( lines )
        self.assertEqual( checkCharacterFields( lines, repair=True ), [] )
        self.assertEqual( lines, original )

    def test_characterMarkerBeforeAlignment(self) -> None:
        bible = self.load( '\\id EZR\n\\c 1\n\\p\n\\v 1 One \\it\\zaln-s |x-strong="H1" x-lemma="a" x-morph="b" x-occurrence="1" x-occurrences="1" x-content="c"\\*'
                            '\\w two|x-occurrence="1" x-occurrences="1"\\w*\\zaln-e\\*\\it* three.\n' )
        self.assertIn( 'One \\it two\\it* three.', [entry.getAdjustedText() for entry in bible.books['EZR']._processedLines] )

    def test_BCVFiles(self) -> None:
        bible = self.load( '\\id EZR\n\\h Ezra\n\\c 1\n\\s1 Heading\n\\p\n\\v 1 First.\n\\v 2 Second.\n' )
        bible.books['EZR'].writeBOSBCVFiles( self.tempFolder )
        self.assertEqual( self.tempFolder.joinpath( 'EZR_C1V0.txt' ).read_text( encoding='utf-8-sig' ).strip(), '\\c=1' )
        verse1Text = self.tempFolder.joinpath( 'EZR_C1V1.txt' ).read_text( encoding='utf-8-sig' )
        self.assertNotIn( '\\c=1', verse1Text )
        self.assertIn( 'First.', verse1Text )
        self.assertIn( 'Second.', self.tempFolder.joinpath( 'EZR_C1V2.txt' ).read_text( encoding='utf-8-sig' ) )

    def test_BCVFilesWithSingleEntry(self) -> None:
        bible = self.load( '\\id BAK\n\\h Back\n\\c 1\n\\p Only text.\n', '95BAKTEST.SFM' )
        bible.books['BAK'].writeBOSBCVFiles( self.tempFolder )
        self.assertIn( 'Only text.', self.tempFolder.joinpath( 'BAK_C1V0.txt' ).read_text( encoding='utf-8-sig' ) )

    TABLE_USFM = ( '\\id EZR\n\\ip Intro\n\\tr \\tc1 Intro \\tc2 table\n\\c 1\n\\p\n\\v 1 Start.\n\\c 2\n\\tr \\th1 Family\\f + \\fr 2:1 \\ft Note.\\f* \\thr2 Total\n'
                    '\\tr \\tc1\n\\v 1 Parosh \\tcr2 2,172\n\\tr \\tc1-2 \\it Both\\it* columns\n\\p\n\\v 2 After.\n' )

    def test_SwordSearcherTables(self) -> None:
        outputFolder = self.tempFolder.joinpath( 'ss' )
        self.assertTrue( self.load( self.TABLE_USFM ).toSwordSearcher( outputFolder ) )
        lines = outputFolder.joinpath( 'Bible.txt' ).read_text( encoding='utf-8-sig' ).splitlines()
        self.assertEqual( [line for line in lines if not line.startswith( ';' )],
            ['$$ Ezr 1:1', 'Start.', '$$ Ezr 2:1', 'Family Total Parosh 2,172 Both columns', '$$ Ezr 2:2', 'After.'] )

    def test_MyBibleTables(self) -> None:
        outputFolder = self.tempFolder.joinpath( 'mb' )
        self.assertTrue( self.load( self.TABLE_USFM ).toMyBible( outputFolder ) )
        database = next( path for path in outputFolder.rglob( '*' ) if path.name.endswith( '.SQLite3' ) )
        connection = sqlite3.connect( database )
        self.addCleanup( connection.close )
        text, = connection.execute( 'SELECT text FROM verses WHERE chapter=2 AND verse=1' ).fetchone()
        self.assertIn( 'Parosh 2,172<br/><i>Both</i> columns', text )
        allText = ''.join( row[0] for row in connection.execute( 'SELECT text FROM verses ORDER BY chapter,verse' ) )
        self.assertIn( 'Family<n>Note.</n> Total', allText )

    def test_DrupalBibleTables(self) -> None:
        outputFolder = self.tempFolder.joinpath( 'dr' )
        self.assertTrue( self.load( self.TABLE_USFM + '\\v 3 Yosefu, //wanawe.\n' ).toDrupalBible( outputFolder ) )
        text = outputFolder.joinpath( 'Bible.txt' ).read_text( encoding='utf-8' )
        self.assertNotIn( '\\', text )
        self.assertIn( 'EZR|2|1||Parosh 2,172 <Both> columns\n', text.replace( 'Family Total ', '' ) )
        self.assertIn( 'EZR|2|3||Yosefu, wanawe.\n', text )

    def test_DrupalBibleVerticalBars(self) -> None:
        """ LSV has || between poetry lines, but | separates the fields in this format. """
        outputFolder = self.tempFolder.joinpath( 'drBars' )
        self.assertTrue( self.load( '\\id EZR\n\\c 1\n\\p\n\\v 1 First line, || second line.\n\\v 2 \\f + \\fr 1:2 \\ft Note.\\f* After note.\n' ).toDrupalBible( outputFolder ) )
        text = outputFolder.joinpath( 'Bible.txt' ).read_text( encoding='utf-8' )
        self.assertIn( 'EZR|1|1||First line, ¦¦ second line.\n', text )
        self.assertIn( 'EZR|1|2||After note.\n', text )

    def test_MyBiblePublishedVerseNumbers(self) -> None:
        """ LXX2012 has \\vp fields in the middle of verses. """
        outputFolder = self.tempFolder.joinpath( 'mbVP' )
        self.assertTrue( self.load( '\\id EZR\n\\c 1\n\\p\n\\v 1 First.\n\\p \\vp 36) \\vp* And the king. \\vp 37\\vp* And it \\add was\\add*.\n' ).toMyBible( outputFolder ) )
        database = next( path for path in outputFolder.rglob( '*' ) if path.name.endswith( '.SQLite3' ) )
        connection = sqlite3.connect( database )
        self.addCleanup( connection.close )
        text, = connection.execute( 'SELECT text FROM verses WHERE chapter=1 AND verse=1' ).fetchone()
        self.assertNotIn( '\\', text )
        self.assertIn( '36) And the king. 37 And it <i>was</i>.', text )

    def test_removeOptionalLineBreaks(self) -> None:
        for text, expected in ( ('Yosefu, //wanawe // na // jamaa//', 'Yosefu, wanawe na jamaa'), ('// Start', 'Start'),
                    ('drought//sword/knife', 'drought//sword/knife'), ('See https://a.b/c', 'See https://a.b/c'), ('None', 'None') ):
            with self.subTest( text=text ): self.assertEqual( removeOptionalLineBreaks( text ), expected )

    def test_optionalLineBreaksInExports(self) -> None:
        bible = self.load( '\\id EZR\n\\c 1\n\\p\n\\v 1 Yosefu, //wanawe na drought//sword.\n' )
        for methodName, pattern in ( ('toVPL','*_vpl.txt'), ('totheWord','*.ot'), ('toMySword','*.mybible'), ('toESword','*.bbl*') ):
            with self.subTest( methodName=methodName ):
                outputFolder = self.tempFolder.joinpath( methodName )
                self.assertTrue( getattr( bible, methodName )( outputFolder ) )
                contents = [path.read_bytes() for path in outputFolder.rglob( pattern ) if path.suffix not in ('.zip','.gz')]
                self.assertTrue( any( b'Yosefu, wanawe na drought//sword.' in content for content in contents ), [str(path) for path in outputFolder.rglob( '*' )] )

    def test_replaceTableCellMarkers(self) -> None:
        note = ('fn', 11, '+ \\ft Note.', 'Note.') # Straight after Family
        self.assertEqual( replaceTableCellMarkers( '\\th1 Family \\thr2 Total', [note], '\t' ), ('Family\tTotal', [('fn',6)+note[2:]]) )
        self.assertEqual( replaceTableCellMarkers( '\\tc1 \\tc2 B', None, '\t' ), ('\tB', []) )
        text, extras = replaceTableCellMarkers( 'Parosh \\tcr2-3 2,172', [('fn',20,'','')], ' \t', startsRow=False )
        self.assertEqual( (text, extras[0][1]), ('Parosh \t2,172', len(text)) )
        self.assertEqual( replaceTableCellMarkers( '\\tl word\\tl* \\ta x\\ta*' )[0], '\\tl word\\tl* \\ta x\\ta*' )

    def test_numExportWorkers(self) -> None:
        GB = 1_000_000_000
        for available, ours, expected in ( (24*GB,2*GB,12), (100*GB,GB,28), (GB,2*GB,1), (0,GB,1), (None,GB,28), (5*GB,GB//10,10) ):
            with self.subTest( available=available, ours=ours ), mock.patch.object( BibleOrgSysGlobals, 'maxProcesses', 28 ), \
                    mock.patch.object( BibleOrgSysGlobals, 'getAvailableMemoryBytes', return_value=available ), \
                    mock.patch.object( BibleOrgSysGlobals, 'getProcessMemoryBytes', return_value=ours ):
                self.assertEqual( getNumExportWorkers( 34 ), expected )

    def test_findMalformedXMLFiles(self) -> None:
        self.tempFolder.joinpath( 'good.xml' ).write_text( '<a><b/></a>' )
        self.tempFolder.joinpath( 'bad.usx' ).write_text( '<a><b></a>' )
        self.tempFolder.joinpath( 'ignored.txt' ).write_text( '<a><b></a>' )
        malformed = findMalformedXMLFiles( self.tempFolder )
        self.assertEqual( [filepath.name for filepath,_error in malformed], ['bad.usx'] )
        self.assertIn( 'mismatched tag', malformed[0][1] )

    def test_addODFColumnSection(self) -> None:
        """ The columns are added after LibreOffice has saved the file (because it can crash if we ask it to do it) """
        filepath = self.tempFolder.joinpath( 'book.odt' )
        def writeODT( body:str ) -> None:
            with zipfile.ZipFile( filepath, 'w', zipfile.ZIP_DEFLATED ) as zf:
                zf.writestr( 'mimetype', 'application/vnd.oasis.opendocument.text', zipfile.ZIP_STORED )
                zf.writestr( 'content.xml', '<d xmlns:office="o" xmlns:style="s" xmlns:fo="f" xmlns:text="t"><office:automatic-styles/>' \
                                            f'<office:text>{body}</office:text></d>' )
                zf.writestr( 'styles.xml', '<b/>' )

        writeODT( '<text:p>Title</text:p><text:p text:style-name="P"><text:bookmark text:name="BOSBibleText"/>Yō</text:p><text:p>End</text:p>' )
        self.assertTrue( addODFColumnSection( filepath ) )
        with zipfile.ZipFile( filepath ) as zf:
            self.assertEqual( zf.namelist(), ['mimetype','content.xml','styles.xml'] )
            self.assertEqual( zf.infolist()[0].compress_type, zipfile.ZIP_STORED )
            content = zf.read( 'content.xml' ).decode( 'utf-8' )
        ElementTree.fromstring( content )
        self.assertIn( '<text:p>Title</text:p><text:section text:style-name="BOSBibleText" text:name="BOSBibleText">'
                       '<text:p text:style-name="P">Yō</text:p><text:p>End</text:p></text:section></office:text>', content )
        self.assertIn( '<style:columns fo:column-count="2"', content )
        self.assertIn( 'text:dont-balance-text-columns="true"', content )
        self.assertEqual( content.count( '<style:column ' ), 2 )

        writeODT( '<text:p>Introduction only</text:p>' )
        self.assertFalse( addODFColumnSection( filepath ) ) # Nothing to change
        self.assertEqual( [path.name for path in self.tempFolder.glob( 'book*' )], ['book.odt'] ) # No temporary file left


if __name__ == '__main__':
    unittest.main()
