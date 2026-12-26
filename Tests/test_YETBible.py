#!/usr/bin/env -S uv run
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests for loading YET (Quick Bible) files, and for the YET export (toYET in BibleWriter.py), both in Formats/YETBible.py.
"""
import shutil
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.YETBible import YETBibleFileCheck, createYETNote, decodeYETTarget, decodeYETText, findYETTargets
from BibleOrgSys.Formats.theWordBible import makeTheWordBookNameMap
from BibleOrgSys.UnknownBible import UnknownBible


SAMPLE_YET = '''info	shortName	TST
info	longName	Test Version
info	description	Copyright us
info	locale	in
# A comment
book_name	19	Psalms
book_name	40	Matthew	Mt
book_name	69	Tobit
verse	19	1	1	@@@1Blessed is he, @2who walks.@8
verse	19	1	2	@@@1But his delight
verse	40	1	1	@@@^The book@<f1@>@/ of @9the@7 history.@<x1@>@/ @^@6Go @9now@7@5, he said.
verse	40	1	2	
verse	40	1	3	@@a@<f1@>@/b@<f2@>@/c@<f3@>@/d@<f4@>@/e@<f5@>@/f@<f6@>@/g@<f7@>@/h@<f8@>@/i@<f9@>@/j@<f10@>@/
verse	69	1	1	Tobit
pericope	19	1	1	@9A psalm@7
pericope	40	1	1	Main heading
pericope	40	1	1	The family line
parallel	@o:Luke.3.23-Luke.3.38 Luk. 3:23-38
parallel	Rut 4:18
footnote	40	1	1	1	1:1 @9book @7Or, scroll. See @<to:Gen.2.4@>Gen. 2:4@/.
xref	40	1	1	1	@<ta:1443598@>Yes. 7:14@/; @<ta:0x126d08-0x126d09@>Ps. 109:8-9@/
''' + ''.join( f'footnote\t40\t1\t3\t{n}\tNote {n}.\n' for n in range( 1, 11 ) )


class YETBibleTestCase(unittest.TestCase):

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_YETBible', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.addCleanup( shutil.rmtree, self.tempFolder )

    def loadSample(self):
        self.tempFolder.joinpath( 'sample.yet' ).write_text( SAMPLE_YET, encoding='utf-8' )
        return YETBibleFileCheck( self.tempFolder, autoLoadBooks=True )

    def export(self, bible, filename:str='TEST.yet') -> list[str]:
        outputFolder = self.tempFolder.joinpath( 'out' )
        self.assertTrue( bible.toYET( outputFolder ) )
        text = outputFolder.joinpath( filename ).read_text( encoding='utf-8' )
        self.assertTrue( text.startswith( 'info\t' ) ) # So no BOM
        return text.rstrip( '\n' ).split( '\n' )

    def exportUSFM(self, filename:str, USFM:str) -> list[str]:
        sourceFolder = self.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( filename ).write_text( USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        return [line for line in self.export( bible ) if not line.startswith( 'info\t' )]

    def test_load(self) -> None:
        bible = self.loadSample()
        self.assertEqual( list( bible.books ), ['PSA','MAT','TOB'] )
        self.assertEqual( (bible.abbreviation,bible.name,bible.settingsDict['Language']), ('TST','Test Version','id') )
        self.assertNotIn( 'Load Errors', bible.checkResultsDictionary )
        def getLines( BBB ): return [(entry.getMarker(),entry.getFullText()) for entry in bible.books[BBB]._processedLines
                                        if '¬' not in entry.getMarker() and entry.getMarker() not in ('v=','c#','headers','chapters')]
        matthew = getLines( 'MAT' )
        self.assertEqual( matthew[matthew.index( ('c','1') ):][:11], [ ('c','1'), ('s1','Main heading'), ('s1','The family line'),
            ('r','(Luk. 3:23-38; Rut 4:18)'), ('p',''), ('v','1'),
            ('v~','The book\\f + \\fr 1:1 \\fq book \\ft Or, scroll. See \\+xt Gen. 2:4|GEN 2:4\\+xt*.\\f* of \\add the\\add* history.'
                    '\\x - \\xt \\+xt Yes. 7:14|ISA 7:14\\+xt*; \\+xt Ps. 109:8-9|PSA 109:8-9\\+xt*\\x*'),
            ('p',''), ('v~','\\wj Go \\+add now\\+add*\\wj*, he said.'), ('v','2'), ('v','3') ] )
        self.assertIn( 'Note 10.', matthew[-1][1] )
        self.assertEqual( [line for line in getLines( 'PSA' ) if line[0] in ('d','q1','q2','b')], [('d','A psalm'), ('q1',''), ('q2',''), ('b',''), ('q1','')] )

    def test_unknownBibleDetection(self) -> None:
        self.tempFolder.joinpath( 'sub' ).mkdir()
        self.tempFolder.joinpath( 'sub/sample.yet' ).write_text( SAMPLE_YET, encoding='utf-8' ) # One level down
        unknownBible = UnknownBible( self.tempFolder )
        bible = unknownBible.search( strictCheck=True, autoLoadBooks=True )
        self.assertEqual( unknownBible.foundType, 'YET Bible' )
        self.assertEqual( list( bible.books ), ['PSA','MAT','TOB'] )

    def test_loadProblems(self) -> None:
        problems = []
        self.assertEqual( decodeYETText( '@@One @6two@<f1@>@/', 'add', {}, problems ), [('','One \\wj two\\wj*')] )
        self.assertEqual( problems, ['Missing note for f1'] )

    def test_roundTrip(self) -> None:
        lines = self.export( self.loadSample(), 'TST.yet' )
        self.assertEqual( set( SAMPLE_YET.rstrip( '\n' ).split( '\n' ) ) - set( lines ), { '# A comment',
            'verse\t19\t1\t1\t@@@1Blessed is he, @2who walks.@8', 'verse\t40\t1\t1\t@@@^The book@<f1@>@/ of @9the@7 history.@<x1@>@/ @^@6Go @9now@7@5, he said.', # Only spaces are different
            'parallel\t@o:Luke.3.23-Luke.3.38 Luk. 3:23-38', 'parallel\tRut 4:18',
            'footnote\t40\t1\t1\t1\t1:1 @9book @7Or, scroll. See @<to:Gen.2.4@>Gen. 2:4@/.',
            'xref\t40\t1\t1\t1\t@<ta:1443598@>Yes. 7:14@/; @<ta:0x126d08-0x126d09@>Ps. 109:8-9@/' } )
        for line in ( 'verse\t19\t1\t1\t@@@1Blessed is he,@2who walks.@8', 'verse\t40\t1\t1\t@@@^The book@<f1@>@/ of @9the@7 history.@<x1@>@/@^@6Go @9now@7@5, he said.',
                    'parallel\t@a:2687767-2687782 Luk. 3:23-38', 'parallel\t@a:459794 Rut 4:18',
                    'footnote\t40\t1\t1\t1\t@@@9book@7 Or, scroll. See @<ta:516@>Gen. 2:4@/.',
                    'xref\t40\t1\t1\t1\t@<ta:1443598@>Yes. 7:14@/; @<ta:1207560-1207561@>Ps. 109:8-9@/' ):
            self.assertIn( line, lines )

    def test_exportVersesAreConsecutive(self) -> None:
        self.assertEqual( self.exportUSFM( '08RUTTEST.SFM', '\\id RUT\n\\h Ruth\n\\toc3 Rut\n\\mt1 Ruth\n\\ip Introduction.\n\\c 1\n\\p\n\\v 1-2 Range @ home.\n\\v 4a Part a\n\\s1 Middle\n\\p\n\\v 4b part b.\n\\c 3\n\\p\n\\v 2 End.\n' ), [
            'book_name\t8\tRuth\tRut',
            'verse\t8\t1\t1\t@@@^@9(1-2)@7 Range ﹫ home.', 'verse\t8\t1\t2\t', 'verse\t8\t1\t3\t', 'verse\t8\t1\t4\t@@@9(4a)@7 Part a@^@9(4b)@7 part b.',
            'verse\t8\t2\t1\t', 'verse\t8\t3\t1\t', 'verse\t8\t3\t2\t@@@^End.',
            'pericope\t8\t1\t4\tMiddle' ] )

    def test_exportPsalm(self) -> None:
        self.assertEqual( self.exportUSFM( '19PSATEST.SFM', '\\id PSA\n\\h Psalms\n\\c 1\n\\ms1 Book One\n\\s1 Safe\n\\d A psalm of \\add King\\add* David.\n\\q1\n\\v 1 One\\f + \\fr 1:1 \\ft Note.\\f* \\qs Selah\\qs*\n'
                    '\\q2 more // text\n\\b\n\\q1\n\\v 2 Two.\n\\tr \\tc1 A \\tc2 B\n' )[1:], [
            'verse\t19\t1\t1\t@@@1One@<f1@>@/ @9Selah@7@2more text@8', 'verse\t19\t1\t2\t@@@1Two.@0A B',
            'pericope\t19\t1\t1\tBook One', 'pericope\t19\t1\t1\tSafe', 'pericope\t19\t1\t1\t@9A psalm of King David.@7',
            'footnote\t19\t1\t1\t1\tNote.' ] )

    def test_exportVersesWithOnlyANote(self) -> None:
        self.assertEqual( self.exportUSFM( '44ACTTEST.SFM', '\\id ACT\n\\h Acts\n\\c 8\n\\p\n\\v 1 One.\n\\v 2 \\f + \\fr 8:2 \\ft Some have verse 2.\\f*\n'
                    '\\v 3 \\x - \\xo 8:3 \\xt Gen 1:1\\xt*\\x*\n\\v 4 \\f + \\fr 8:4 \\f*\n\\p\n\\v 5 Five.\n' )[8:], [
            'verse\t44\t8\t1\t@@@^One.', 'verse\t44\t8\t2\t@@@<f1@>@/', 'verse\t44\t8\t3\t@@@<x1@>@/', 'verse\t44\t8\t4\t', 'verse\t44\t8\t5\t@@@^Five.',
            'footnote\t44\t8\t2\t1\tSome have verse 2.', 'xref\t44\t8\t3\t1\t@<ta:257@>Gen 1:1@/' ] )

    def test_exportNoteOnItsOwnLine(self) -> None: # e.g., ULT EZE 19:7
        self.assertEqual( self.exportUSFM( '26EZETEST.SFM', '\\id EZK\n\\h Ezekiel\n\\c 1\n\\q1\n\\v 1 One\n\\q1 \\f + \\ft Note.\\f*\n\\v 2 Two\n' )[1:], [
            'verse\t26\t1\t1\t@@@1One@<f1@>@/', 'verse\t26\t1\t2\t@@@1Two', 'footnote\t26\t1\t1\t1\tNote.' ] )

    def test_exportSingleChapterDeuterocanon(self) -> None: # Otherwise there'd need to be 150 blank chapters
        self.assertEqual( self.exportUSFM( '71PS2TEST.SFM', '\\id PS2\n\\h Psalm 151\n\\c 151\n\\p\n\\v 1 I was small.\n' ),
            ['book_name\t87\tPsalm 151', 'verse\t87\t1\t1\t@@@^I was small.'] )

    def test_references(self) -> None:
        bookNameMap = makeTheWordBookNameMap()
        def ari( b, c, v ): return ((b-1) << 16) + (c << 8) + v
        self.assertEqual( [target for _text,target in findYETTargets( 'Ps 90:2; Isa 40:21-22, 25; 41:3 (LXX).; Mat 5:1–7:29; Jude 5; Ps 23; Nonsense 3:4; 5:6', 'GEN', bookNameMap ) if _text.strip() not in (';',',')],
            [str(ari(19,90,2)), f'{ari(23,40,21)}-{ari(23,40,22)}', str(ari(23,40,25)), str(ari(23,41,3)), f'{ari(40,5,1)}-{ari(40,7,29)}', str(ari(65,1,5)), None, None, None] )
        self.assertEqual( decodeYETTarget( f'ta:{ari(40,5,1)}-{ari(40,7,29)}' ), 'MAT 5:1-7:29' )
        self.assertEqual( decodeYETTarget( 'to:Ps.91.11-Ps.91.12' ), 'PSA 91:11-12' )
        self.assertIsNone( decodeYETTarget( 'tlid:15764' ) )
        self.assertEqual( createYETNote( '+ \\fr 1:3 \\fq light \\ft Or, \\+it lamp\\+it*; see \\xt Gen 1:1\\xt*.', 'GEN', bookNameMap ), '@9light@7 Or, @9lamp@7; see @<ta:257@>Gen 1:1@/.' )
# end of YETBibleTestCase


if __name__ == '__main__':
    unittest.main()
