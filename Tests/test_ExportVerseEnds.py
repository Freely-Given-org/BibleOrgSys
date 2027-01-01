# SPDX-FileCopyrightText: © 2027 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests that tables, and list headers and footers, at the end of a verse are exported as part of that verse,
    and that our USX export doesn't put extra spaces inside words.
"""
from __future__ import annotations
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys.Formats.USFMBible import USFMBible


GENESIS = r'''\id GEN
\h Genesis
\c 1
\p
\v 1 One:
\b
\tr \tc1 gold \tcr2 30
\tr \tc1 silver \tcr2 1,000
\tr \tc1
\v 2 cups \tcr2 20
\b
\li1
\v 3 Three
\lf Footer three.
\b
\p
\v 4 Four.
\b
\lh Header four:
\b
\li1
\v 5 Five:
\li2 more
\c 2
\p
\v 1 Six
\tr
\tc1
\tcr2 Total six
\c 3
\p
\v 1 Seven.
\b
\tr \th1 Day \th2 Tribe
\tr \tcr1 1st \tc2
\v 2 Eight
\tr \tcr1 2nd \tc2 more
\c 4
\p
\v 1 Nine.
\v 2 \add \+w Any|strong="G1"\+w*\add*_\w who|strong="G2"\w* ten.
'''
VERSE_TEXTS = { '1:1':'One: gold 30 silver 1,000', '1:2':'cups 20', '1:3':'Three Footer three.', '1:4':'Four. Header four:', '1:5':'Five: more',
                '2:1':'Six Total six', '3:1':'Seven.', '3:2':'Eight 2nd more', '4:1':'Nine.', '4:2':'Any_who ten.' }


class VerseEndTests( unittest.TestCase ):
    def setUp( self ) -> None:
        temporaryFolder = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryFolder.cleanup )
        self.folder = Path( temporaryFolder.name )
        sourceFolder = self.folder.joinpath( 'Source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '01-GEN.usfm' ).write_text( GENESIS, encoding='utf-8' )
        self.Bible = USFMBible( sourceFolder, 'Test', 'TST' )
        self.Bible.loadBooks()

    def export( self, methodName:str, globPattern:str ) -> Path:
        outputFolder = self.folder.joinpath( methodName )
        outputFolder.mkdir()
        self.assertTrue( getattr( self.Bible, methodName )( outputFolder ) )
        return next( outputFolder.glob( globPattern ) )

    def checkVersesInXML( self, xml:str, startRE:str, endRE:str ) -> None:
        """ Check everything between the verse start and end milestones """
        found = {}
        for match in re.finditer( startRE + r'(.*?)' + endRE, xml, re.DOTALL ):
            text = re.sub( r'</(?:para|cell|p|item)>', ' ', match[3] )
            found[f'{match[1]}:{match[2]}'] = ' '.join( re.sub( '<[^>]*>', '', text ).split() )
        self.assertEqual( found, VERSE_TEXTS )

    def test_USX( self ) -> None:
        xml = self.export( 'toUSXXML', '**/*.usx' ).read_text( encoding='utf-8-sig' )
        self.checkVersesInXML( xml, r'<verse number="[^"]*" style="v" sid="GEN (\d+):(\d+)" ?/>', r'<verse eid="GEN \1:\2" ?/>' )
        self.assertNotRegex( xml, r'<char [^>]*>\s' )

    def test_OSIS( self ) -> None:
        xml = self.export( 'toOSISXML', '**/*.xml' ).read_text( encoding='utf-8-sig' )
        self.checkVersesInXML( xml, r'<verse sID="Gen\.(\d+)\.(\d+)"[^>]*>', r'<verse eID="Gen\.\1\.\2" ?/>' )
        self.assertNotRegex( xml, r'<(?:table|/row)>\s*<verse' ) # Not allowed there

    def test_MySword( self ) -> None:
        connection = sqlite3.connect( self.export( 'toMySword', '*.mybible' ) )
        self.addCleanup( connection.close )
        found = { f'{C}:{V}':' '.join( re.sub( '<[^>]*>', ' ', text ).replace( '•', ' ' ).split() )
                    for C,V,text in connection.execute( 'SELECT Chapter,Verse,Scripture FROM Bible WHERE Chapter=1 AND Verse<6' ) }
        self.assertEqual( found, { reference:text for reference,text in VERSE_TEXTS.items() if reference[0] == '1' } )


if __name__ == '__main__': unittest.main()
