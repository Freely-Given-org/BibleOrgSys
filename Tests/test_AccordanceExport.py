#!/usr/bin/env -S uv run
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests for the Accordance export (toAccordance in BibleWriter.py and Formats/AccordanceBible.py).
"""
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.AccordanceBible import convertToAccordanceText
from BibleOrgSys.Formats.USFMBible import USFMBible


class AccordanceExportTestCase(unittest.TestCase):

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_AccordanceExport', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.addCleanup( shutil.rmtree, self.tempFolder )
        self.outputFolder = self.tempFolder.joinpath( 'out' )

    def export(self, **books:str) -> list[str]:
        """ The keys are like PSA19, and the values are the USFM after the \\id line. """
        sourceFolder = self.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        for key,USFM in books.items():
            sourceFolder.joinpath( f'{key[3:]}{key[:3]}TEST.SFM' ).write_text( f'\\id {key[:3]}\n{USFM}', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        self.assertTrue( bible.toAccordance( self.outputFolder ) )
        return self.read( 'TEST.txt' )

    def read(self, filename:str) -> list[str]:
        text = self.outputFolder.joinpath( filename ).read_text( encoding='utf-8' )
        self.assertFalse( text.endswith( '\n' ) ) # Accordance doesn't want one after the last verse
        return text.split( '\n' )

    def test_paragraphsAndPoetry(self) -> None:
        self.assertEqual( self.export( RUT08='\\h Ruth\n\\mt1 Ruth\n\\ip Introduction.\n\\c 1\n\\s1 Heading\n\\p\n\\v 1 One\n\\v 2 Two,\n\\p more.\n'
                    '\\p\n\\v 3 Three\\f + \\ft Note.\\f* said:\n\\q1 line one,\n\\q2 line two,\n\\q1\n\\v 4 line three.\n\\b\n\\q1\n\\v 5 Five.\n\\c 2\n\\q1\n\\v 1 New.\n' ), [
            'Ruth 1:1 ¶ One',
            'Ruth 1:2 Two, ¶ more.',
            'Ruth 1:3 ¶ Three said:<br>line one,<br>line two,<br>',
            'Ruth 1:4 line three.',
            'Ruth 1:5 ¶ Five.',
            'Ruth 2:1 ¶ New.' ] )
        with zipfile.ZipFile( self.outputFolder.joinpath( 'TEST.txt.zip' ) ) as zf: self.assertEqual( zf.namelist(), ['TEST.txt'] )

    def test_firstVerseAlwaysHasParagraph(self) -> None:
        self.assertEqual( self.export( RUT08='\\c 1\n\\nb\n\\v 1 One.\n\\v 2 Two.\n' ), ['Ruth 1:1 ¶ One.', 'Ruth 1:2 Two.'] )

    def test_psalmTitles(self) -> None:
        lines = self.export( PSA19='\\c 2\n\\d Not in the KJV\n\\q1\n\\v 1 Why?\n\\c 3\n\\d A psalm of \\nd David\\nd*.\\f + \\ft N\\f*\n\\q1\n\\v 1 How many\n\\q2 \\qs Selah\\qs*\n' )
        self.assertEqual( lines, [
            'Psa. 1:1 ¶ ', # Accordance needs a blank verse for a missing chapter
            'Psa. 2:1 ¶ <i>Not in the KJV</i><br>Why?',
            'Psa. 3:0 ¶ <i>A psalm of <c>David</c>.</i>',
            'Psa. 3:1 ¶ How many<br><i>Selah</i>' ] )

    def test_versification(self) -> None:
        self.assertEqual( self.export(
                JOL29='\\c 1\n\\p\n\\v 1-2 Range.\n\\v 3a Part a\n\\v 3b part b.\n\\v 5 Five.\n\\v 4 Four.\n\\c 3\n\\p\n\\v 21 Last.\n\\c 4\n\\p\n\\v 1 Hebrew.\n',
                **{'3JN64':'\\c 1\n\\p\n\\v 14 Peace.\n\\v 15 Greet.\n'} ), [
            'Joel 1:1 ¶ (1-2) Range.',
            'Joel 1:3 (3a) Part a (3b) part b.',
            'Joel 1:4 Four.',
            'Joel 1:5 Five.',
            'Joel 2:1 ',
            'Joel 3:21 ¶ Last. ¶ (4:1) Hebrew.',
            '3John 1:14 ¶ Peace. (15) Greet.' ] )

    def test_tables(self) -> None:
        self.assertEqual( self.export( EZR15='\\c 2\n\\p\n\\v 1 There were:\n\\tr \\tc1 Parosh \\tcr2 2,172\n\\p\n\\v 2 After.\n' )[1:],
            ['Ezra 2:1 ¶ There were:<br>Parosh 2,172', 'Ezra 2:2 ¶ After.'] )

    def test_deuterocanonIsSeparate(self) -> None:
        self.assertEqual( self.export( GEN01='\\c 1\n\\p\n\\v 1 In.\n', TOB68='\\c 1\n\\p\n\\v 1 Tobit.\n' ), ['Gen. 1:1 ¶ In.'] )
        self.assertEqual( self.read( 'TEST-with-Apocrypha.txt' ), ['Gen. 1:1 ¶ In.', 'Tob. 1:1 ¶ Tobit.'] )

    def test_characterFormatting(self) -> None:
        for adjText, expected in (
                ('\\wj Go \\+add now\\+add*\\wj*, \\nd Lord\\nd*', '<color=red>Go <i>now</i></color>, <c>Lord</c>'),
                ('\\add a \\+it b\\+it* c\\add*', '<i>a b c</i>'), # No need to repeat formatting inside itself
                ('\\bdit both\\bdit* \\it unclosed', '<b><i>both</i></b> <i>unclosed</i>'),
                ('\\wj Go, \\wj* \\wj now\\wj*', '<color=red>Go, now</color>'),
                ('\\pn Paul\\pn* & \\w foes|strong="H1"\\w* // here < there\\it \\it*', 'Paul & foes here 〈 there'),
                ):
            with self.subTest( adjText ): self.assertEqual( convertToAccordanceText( adjText ), expected )

    def test_paragraphMarksInSource(self) -> None:
        self.assertEqual( self.export( RUT08='\\c 1\n\\p\n\\v 1 One.\n\\v 2 ¶ Two.\n' )[1], 'Ruth 1:2 ¶ Two.' )
# end of AccordanceExportTestCase


if __name__ == '__main__':
    unittest.main()
