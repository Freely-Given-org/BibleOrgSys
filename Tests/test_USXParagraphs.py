#!/usr/bin/env -S uv run
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests that the text of every kind of paragraph goes inside its <para> element in USX exports.
"""
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible

MARKERS = ('p','m','po','pr','pc','pmo','pm','pmc','pmr','cls','lit','nb','q1','qr','qc','qd','qm1','li1','lh','lf')


class USXParagraphsTestCase(unittest.TestCase):

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_USXParagraphs', '0.1' )
        BibleOrgSysGlobals.verbosityLevel = 0
        BibleOrgSysGlobals.preloadCommonData()

    def test_text_is_inside_paragraphs(self) -> None:
        for marker in MARKERS:
            with tempfile.TemporaryDirectory() as temporaryFolder:
                folder = Path( temporaryFolder )
                sourceFolder = folder / 'USFM'
                sourceFolder.mkdir()
                sourceFolder.joinpath( '45-ROM.usfm' ).write_text( '\\id ROM\n\\usfm 3.0\n\\h Romans\n\\mt1 Romans\n\\c 1\n\\p\n\\v 1 Amen.\n'
                        f'\\{marker} Written \\add by\\add* Phebe.\n\\c 2\n\\{marker}\n\\v 1 Two.\n', encoding='utf-8' )
                thisBible = USFMBible( sourceFolder )
                thisBible.loadBooks()
                for exportName in ('toUSXXML','toUSX2XML'):
                    with self.subTest( marker=marker, export=exportName ):
                        result = getattr( thisBible, exportName )( folder / exportName )
                        if exportName == 'toUSXXML' and isinstance( result, tuple ) and marker != 'lit': # (The USX grammar doesn't allow verses inside a lit)
                            self.assertEqual( result[0], 0, result )
                        filepath, = (folder / exportName).rglob( '*ROM.usx' )
                        root = ElementTree.parse( filepath ).getroot()
                        self.assertEqual( [child.tail for child in root if child.tail and child.tail.strip()], [] )
                        paragraphs = [' '.join( ''.join( para.itertext() ).split() ) for para in root.findall( f"para[@style='{marker}']" )]
                        self.assertEqual( paragraphs[-2:], ['Written by Phebe.','Two.'] )
# end of USXParagraphsTestCase class


if __name__ == '__main__':
    unittest.main()
