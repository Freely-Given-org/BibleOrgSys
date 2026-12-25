#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Check that the markers in the source files (e.g., s rather than s1) are kept as the original markers and exported again,
    even though they're processed as the standard markers.
"""
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.append( str( Path( __file__ ).resolve().parent.parent ) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.UnknownBible import UnknownBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.ESFMBibleBook import ESFMBibleBook


GENESIS = '''\\id GEN Test
\\usfm 3.0
\\ide UTF-8
\\h Genesis
\\mt Genesis
\\is Introduction
\\io One
\\io2 Two
\\c 1
\\ms Major
\\s The beginning
\\p
\\v 1 In the beginning,
\\q God created
\\q2 the heavens
\\s1 Numbered
\\mi
\\v 2 and the earth.
\\q1
\\v 3 Light
\\pi
\\v 4 and dark.
\\li Item
\\mi1 Last.
'''


def getMarkers( text:str ) -> list[str]:
    return re.findall( r'^\\([a-z0-9]+)', text, flags=re.M )


class SourceMarkerTests( unittest.TestCase ):
    """ Loads one small book and exports it again. """

    @classmethod
    def setUpClass( cls ) -> None:
        BibleOrgSysGlobals.verbosityLevel = 0
        cls.temporaryFolder = tempfile.TemporaryDirectory()
        cls.folder = Path( cls.temporaryFolder.name )
        sourceFolder = cls.folder.joinpath( 'Source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '01GENTest.usfm' ).write_text( GENESIS, encoding='utf-8' )
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TST' )
        cls.bible.preload()
        cls.bible.loadBooks()

    @classmethod
    def tearDownClass( cls ) -> None: cls.temporaryFolder.cleanup()

    def export( self, name:str, pattern:str ) -> tuple[Path,str]:
        folder = self.folder.joinpath( name )
        getattr( self.bible, name )( folder )
        filepath = next( folder.rglob( pattern ) )
        return filepath.parent, filepath.read_text( encoding='utf-8' )

    def testGetMarkers( self ) -> None:
        self.assertEqual( len( getMarkers( GENESIS ) ), GENESIS.count( '\\' ) ) # Otherwise the other tests are meaningless

    def testMarkers( self ) -> None:
        pairs = { (entry.getMarker(),entry.getOriginalMarker()) for entry in self.bible.books['GEN']._processedLines }
        for pair in (('mt1','mt'),('is1','is'),('io1','io'),('io2','io2'),('ms1','ms'),('s1','s'),('s1','s1'),('q1','q'),('q1','q1'),('mi1','mi'),('mi1','mi1'),('pi1','pi'),('li1','li')):
            self.assertIn( pair, pairs )

    def testUSFM3RoundTrip( self ) -> None:
        self.assertEqual( getMarkers( self.export( 'toUSFM3', '*GEN*' )[1] ), getMarkers( GENESIS ) )

    def testUSFM2( self ) -> None:
        """ mi wasn't numberable in USFM2 """
        self.assertEqual( [marker for marker in getMarkers( self.export( 'toUSFM2', '*GEN*' )[1] ) if marker!='usfm'],
                          [marker for marker in getMarkers( GENESIS.replace( '\\mi1', '\\mi' ) ) if marker!='usfm'] )

    def testESFM( self ) -> None:
        """ ESFM doesn't allow unnumbered markers """
        markers = getMarkers( self.export( 'toESFM', '*GEN*' )[1] )
        self.assertTrue( {'mt1','s1','q1','mi1','li1'} <= set(markers) )
        self.assertFalse( {'mt','s','q','mi','li','ms','pi','is','io'} & set(markers) )

    def testReloadXML( self ) -> None:
        """ The unnumbered markers should survive going out to XML and back """
        expected = [marker for marker in getMarkers( GENESIS ) if marker not in ('usfm','ide')]
        for name,pattern in (('toUSXXML','*GEN.usx'),('toUSFXXML','*.xml')):
            with self.subTest( name=name ):
                folder, _text = self.export( name, pattern )
                bible = UnknownBible( folder ).search( autoLoadAlways=True, autoLoadBooks=True )
                markers = [entry.getOriginalMarker() for entry in bible.books['GEN']._processedLines
                            if '¬' not in entry.getMarker() and entry.getMarker()[-1] not in '~#=' and entry.getMarker() not in ('usfm','ide')
                            and entry.getMarker() not in ('intro','iot','headers','chapters','list','ilist','s¤')]
                self.assertEqual( markers, expected )

    def testESFMSource( self ) -> None:
        """ An unnumbered marker in an ESFM file is reported, but still kept as the original marker """
        self.folder.joinpath( 'GEN.ESFM' ).write_text( GENESIS, encoding='utf-8' )
        book = ESFMBibleBook( 'TST', 'GEN' )
        book.load( 'GEN.ESFM', self.folder )
        self.assertIn( ('s','The beginning'), book._rawLines )
        book.processLines()
        self.assertIn( ('s1','s'), [(entry.getMarker(),entry.getOriginalMarker()) for entry in book._processedLines] )


if __name__ == '__main__': unittest.main()
