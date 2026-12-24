"""
Tests for the Obsidian option of the Markdown export (toMarkdown in BibleWriter.py and Formats/MarkdownBible.py).
"""
import re
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible


SOURCE_USFM = '\\id PSA\n\\h Psalms\n\\toc1 The Book of Psalms\n\\toc2 Psalms\n\\mt1 The Book of Psalms\n\\is1 About\n\\ip Some introduction.\n' \
    '\\c 3\n\\s1 A \\nd Lord\\nd* heading\n\\d By David.\n\\q1\n\\v 1 First line,\n\\q2 second \\add extra\\add* line.\\f + \\fr 3:1 \\ft Or <the> *line*\\f*\n' \
    '\\p\n\\v 2 Costs $5 & #tag_name *star* \\nd Lord\\nd*.\\x - \\xo 3:2 \\xt Mat 3:1\\x*\n\\p New paragraph.\n' \
    '\\c 4\n\\p\n\\v 1-2 A range.\\f + \\ft Note\\f*\n\\tr \\th1 Day \\thr2 Count\n\\tr \\tc1 First \\tcr2 1\n\\p\n\\v 3 After.\n' \
    '\\c 5\n\\p\n\\v 1 [[Last]].\n'


class ObsidianExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_ObsidianExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        cls.addClassCleanup( shutil.rmtree, cls.tempFolder )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        cls.outputFolder = cls.tempFolder.joinpath( 'out' )
        with cls().assertNoLogs( 'MarkdownBible', level='ERROR' ):
            assert bible.toMarkdown( cls.outputFolder, forObsidian=True )

    def read(self, name:str) -> str:
        return self.outputFolder.joinpath( name ).read_text( encoding='utf-8' )

    def test_files(self) -> None:
        names = ['01 Psalms/Psalms 3.md','01 Psalms/Psalms 4.md','01 Psalms/Psalms 5.md','01 Psalms/Psalms.md','TEST.md']
        self.assertEqual( sorted( str( filepath.relative_to( self.outputFolder ) ) for filepath in self.outputFolder.rglob( '*.md' ) ), names )
        with zipfile.ZipFile( self.outputFolder.joinpath( 'AllMarkdownFiles.zip' ) ) as zf: self.assertEqual( sorted( zf.namelist() ), names )

    def test_bookNote(self) -> None:
        self.assertEqual( self.read( '01 Psalms/Psalms.md' ),
            '# Psalms\n\n[[Psalms 3|3]] [[Psalms 4|4]] [[Psalms 5|5]]\n\n### About\n\nSome introduction.\n' )

    def test_chapterNotes(self) -> None:
        self.assertEqual( self.read( '01 Psalms/Psalms 3.md' ),
            '# Psalms 3\n\n[[Psalms]] [[Psalms 4|→]]\n\n### A Lord heading\n\n*By David.*\n\n'
            '###### 1\nFirst line,\nsecond _extra_ line.[^fn1]\n\n'
            # Special characters are escaped so that they're not taken for formatting or for a tag
            '###### 2\nCosts &#36;5 & &#35;tag&#95;name &#42;star&#42; Lord.[^xr1]\n\nNew paragraph.\n\n'
            '[^fn1]: **3:1** Or &#60;the&#62; &#42;line&#42;\n[^xr1]: **3:2** Mat 3:1\n' )
        self.assertEqual( self.read( '01 Psalms/Psalms 4.md' ),
            '# Psalms 4\n\n[[Psalms 3|←]] [[Psalms]] [[Psalms 5|→]]\n\n'
            '###### 1-2\nA range.[^fn1]\n\n| Day | Count |\n| --- | ---: |\n| First | 1 |\n\n###### 3\nAfter.\n\n[^fn1]: Note\n' )

    def test_doubleBrackets(self) -> None:
        self.assertIn( '\n&#91;&#91;Last&#93;&#93;.\n', self.read( '01 Psalms/Psalms 5.md' ) )

    def test_links(self) -> None:
        noteNames = { filepath.stem for filepath in self.outputFolder.rglob( '*.md' ) }
        for filepath in self.outputFolder.rglob( '*.md' ):
            for target in re.findall( r'\[\[([^\]|]+)', filepath.read_text( encoding='utf-8' ) ):
                with self.subTest( note=filepath.stem, target=target ): self.assertIn( target, noteNames )


if __name__ == '__main__':
    unittest.main()
