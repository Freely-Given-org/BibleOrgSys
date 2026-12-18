#!/usr/bin/env python3
"""
Tests for InlineMarkup.convertUSFMCharacterMarkersToXML (used by the USX and USFX writers).
"""
import unittest
import xml.etree.ElementTree as ET

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Internals.InlineMarkup import convertUSFMCharacterMarkersToXML


def setUpModule() -> None:
    BibleOrgSysGlobals.setup( 'test_USFMCharacterMarkersToXML', '0.1' )
    BibleOrgSysGlobals.preloadCommonData()


class ConvertUSFMCharacterMarkersToXMLTests( unittest.TestCase ):

    def check( self, text:str, expected:str, expectedProblems:list|None=None ) -> None:
        result, problems = convertUSFMCharacterMarkersToXML( text )
        self.assertEqual( result, expected )
        self.assertEqual( problems, expectedProblems or [] )
        if '\\' not in result: ET.fromstring( f'<x>{result}</x>' ) # Must be well-formed

    def test_plain_text( self ) -> None:
        self.check( 'In the beginning', 'In the beginning' )

    def test_simple_marker( self ) -> None:
        self.check( r'said \nd Yahweh\nd* to', 'said <char style="nd">Yahweh</char> to' )

    def test_nested_markers( self ) -> None:
        self.check( r'\bd Shim’on \+add (Simeon)\+add* and Levi\bd* are',
                    '<char style="bd">Shim’on <char style="add">(Simeon)</char> and Levi</char> are' )

    def test_nested_marker_at_start( self ) -> None:
        self.check( r'“\wj \+add Just\+add* allow it,\wj*”',
                    '“<char style="wj"><char style="add">Just</char> allow it,</char>”' )

    def test_unclosed_marker_is_closed_by_the_next_one( self ) -> None:
        self.check( r'\add one \bd two\bd* three',
                    '<char style="add" closed="false">one </char><char style="bd">two</char> three' )

    def test_unclosed_marker_at_end( self ) -> None:
        self.check( r'and \add open', 'and <char style="add" closed="false">open</char>' )

    def test_unmatched_closing_marker( self ) -> None:
        self.check( r'x\add* y', 'x y', [r'Ignored unmatched \add* closing marker'] )

    def test_note_markers_are_left( self ) -> None:
        # Note markers are left for the note tokeniser, but they close any open character styles
        self.check( r'\ft see \bk Gen\ft more', '\\ft see <char style="bk" closed="false">Gen</char>\\ft more' )

    def test_custom_markers( self ) -> None:
        self.check( r'\zhi custom\zhi* text', '<char style="zhi">custom</char> text' )

    def test_ampersands( self ) -> None:
        self.check( 'H&G &amp; &#94; &nbsp;', 'H&amp;G &amp; &#94; &amp;nbsp;' )


if __name__ == '__main__':
    unittest.main()
