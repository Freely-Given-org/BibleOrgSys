#!/usr/bin/env -S uv run
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests for the Online Bible export (toOnlineBible in BibleWriter.py and createOnlineBible in Formats/PierceOnlineBible.py).
"""
import re
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.PierceOnlineBible import getStrongsNumbers
from BibleOrgSys.Formats.USFMBible import USFMBible


class OnlineBibleExportTestCase(unittest.TestCase):

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_OnlineBibleExport', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.addCleanup( shutil.rmtree, self.tempFolder )
        self.outputFolder = self.tempFolder.joinpath( 'out' )

    def export(self, **books:str) -> dict[str,str]:
        """ The keys are like PSA19, and the values are the USFM after the \\id line. """
        sourceFolder = self.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        for key,USFM in books.items():
            sourceFolder.joinpath( f'{key[3:]}{key[:3]}TEST.SFM' ).write_text( f'\\id {key[:3]}\n{USFM}', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        self.assertTrue( bible.toOnlineBible( self.outputFolder ) )
        return self.read( '_TEST.exp' )

    def read(self, filename:str) -> dict[str,str]:
        """ Returns the text for each reference. """
        text = self.outputFolder.joinpath( filename ).read_bytes().decode( 'utf-8' )
        self.assertTrue( text.startswith( '\ufeff$$$ ' ) )
        self.assertEqual( text.count( '\n' ), text.count( '\r\n' ) ) # It's a Windows program
        pieces = re.split( r'^\$\$\$ (.+)\n', text[1:].replace( '\r', '' ), flags=re.MULTILINE )[1:]
        return { reference:verse.rstrip( '\n' ) for reference,verse in zip( pieces[0::2], pieces[1::2] ) }

    def test_textAndFiles(self) -> None:
        self.assertEqual( self.export( RUT08='\\toc2 Ruth\n\\mt1 Ruth\n\\ip Introduction.\n\\c 1\n\\p\n\\v 1 One \\add two\\add* {three}.\n'
                    '\\p\n\\v 2 ¶ \\nd Lord\\nd*, \\it hi\\it*\n\\q1 \\bd line\\bd* 7\n\\q1\n\\v 3 a | b.\n' ), {
            'Ru 1:1': 'One [two] [three].',
            'Ru 1:2': 'LORD, \\@hi\\@\n\\&\\\\line\\\\ 7',
            'Ru 1:3': 'a !!¦ b.' } )
        self.assertEqual( self.outputFolder.joinpath( 'NewBkNms.Lst' ).read_bytes(), b'Ruth Ru\r\n' )
        with zipfile.ZipFile( self.outputFolder.joinpath( '_TEST.exp.zip' ) ) as zf: self.assertEqual( zf.namelist(), ['_TEST.exp', 'NewBkNms.Lst'] )
        self.assertFalse( self.outputFolder.joinpath( '_TEST_Strongs.exp' ).exists() )

    def test_notes(self) -> None:
        verses = self.export( PSA19='\\c 3\n\\p\n\\v 1 The light\\f + \\fr 3:1 \\fq light, \\ft Or, \\fqa lamp\\ft ; see \\xt Joh 3:16\\xt*.\\f*, shone.\n'
                    '\\v 2 Two\\x - \\xo 3:2 \\xt Gen 1:1; 2:3,4; Tob 2:3; Exo 4:5-6:7.\\x* more.\n\\v 3 \\f + \\ft Some have verse 3.\\f*\n' )
        self.assertEqual( verses, {
            'Ps 3:1': 'The light, {[light:] Or, [lamp]; see \\\\#Joh 3:16\\\\.} shone.',
            'Ps 3:2': 'Two {\\\\#Ge 1:1; 2:3,4\\\\; Tob 2:3; \\\\#Ex 4:5-6:7.\\\\} more.',
            'Ps 3:3': '{Some have verse 3.}' } )

    def test_headingsAndPsalmTitles(self) -> None:
        verses = self.export( PSA19='\\c 3\n\\s1 A \\nd Lord\\nd* heading\n\\r (Ps 90:2; Isa 41:3 (LXX))\n\\d A psalm.\\f + \\ft N\\f*\n\\q1\n\\v 1 One\n'
                    '\\s1 Middle\n\\p\n\\v 2 Two\n' )
        self.assertEqual( verses, {
            'Ps 3:1': '{\\$A LORD heading\\$} {\\\\#Ps 90:2; Isa 41:3\\\\ (LXX)} \\!«A psalm. {N}»\\! One',
            'Ps 3:2': '{\\$Middle\\$} Two' } )

    def test_versification(self) -> None:
        with self.assertLogs( level='WARNING' ) as logs:
            verses = self.export( JOL29='\\c 1\n\\p\n\\v 1-2 Range.\n\\v 3a Part a\n\\v 3b part b.\n\\c 3\n\\p\n\\v 21 Last.\n\\c 4\n\\p\n\\v 1 Hebrew.\n\\v 2 More.\n',
                    TOB68='\\c 1\n\\p\n\\v 1 Tobit.\n', **{'3JN64':'\\c 1\n\\p\n\\v 14 Peace.\n\\v 15 Greet.\n'} )
        self.assertEqual( verses, {
            'Joe 1:1': '\\!(1:1-2)\\! Range.',
            'Joe 1:3': '\\!(1:3a)\\! Part a \\!(1:3b)\\! part b.',
            'Joe 3:21': 'Last.\n\\&\\!(4:1)\\! Hebrew. \\!(4:2)\\! More.',
            '3Jo 1:14': 'Peace. \\!(1:15)\\! Greet.' } )
        self.assertTrue( any( "Unhandled books were ['TOB']" in message for message in logs.output ) )

    def test_StrongsNumbers(self) -> None:
        verses = self.export( GEN01='\\c 1\n\\p\n\\v 1 \\w In|strong="H7225"\\w* 7 of 2,172 \\w days|strong="H3117"\\w*’ \\add \\+w work|strong="H4399"\\+w*\\add*.'
                    '\\f + \\ft Verse 3 \\xt Gen 1:3\\xt*\\f*\n', MAT41='\\c 1\n\\p\n\\v 1 \\w word|strong="G30560"\\w*.\n' )
        self.assertEqual( verses, { 'Ge 1:1': 'In 7 of 2,172 days’ [work]. {Verse 3 \\\\#Ge 1:3\\\\}', 'Mt 1:1': 'word.' } )
        self.assertEqual( self.read( '_TEST_Strongs.exp' ), {
            'Ge 1:1': 'In 7225 #7 of 2,172 days’ 3117 [work] 4399. {Verse #3 \\\\#Ge 1:3\\\\}',
            'Mt 1:1': '0 word 3056.' } ) # The zero tells the program that there's Strong's numbers
        for value,isNT,expected in ( ('H1254a',False,[1254]), ('b:H7225',False,[7225]), ('H0430,H9001',False,[430]), ('G2316 G3588',True,[2316,3588]),
                                        ('H430',True,[]), ('8804',False,[8804]), ('',False,[]) ):
            with self.subTest( value ): self.assertEqual( getStrongsNumbers( value, isNT ), expected )

    def test_orphanPunctuation(self) -> None:
        self.assertEqual( self.export( RUT08='\\c 1\n\\p\n\\v 1 Oui ! « Non » and -\n' ), { 'Ru 1:1': 'Oui !!! !!« Non !!» and !!-' } )

    def test_exportFailsWithoutAnyBooks(self) -> None:
        sourceFolder = self.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '68TOBTEST.SFM' ).write_text( '\\id TOB\n\\c 1\n\\p\n\\v 1 Tobit.\n', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        with self.assertLogs( level='ERROR' ): self.assertFalse( bible.toOnlineBible( self.outputFolder ) )
        self.assertEqual( list( self.outputFolder.iterdir() ), [] )
# end of OnlineBibleExportTestCase


if __name__ == '__main__':
    unittest.main()
