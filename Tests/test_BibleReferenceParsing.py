#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MPL-2.0
"""
Regression tests for BibleReferenceList parsing problems found in the OET-RV BibleDropBox logs.
"""
import logging
import unittest

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BibleReferences import BibleReferenceList


class BibleReferenceParsingTests( unittest.TestCase ):
    """ Tests for book-less anchors, verse 0 and repeated error messages. """

    def setUp( self ) -> None:
        BibleOrgSysGlobals.preloadCommonData()
        self.BRL = BibleReferenceList( BibleOrganisationalSystem( 'RSV' ) )

    def test_anchor_without_book_uses_default_book( self ) -> None:
        self.assertEqual( self.BRL.getFirstReference( '2:31', 'test', defaultBBB='DAN' ), ('DAN','2','31','') )
        self.assertEqual( self.BRL.parseToOSIS( '3:4-6', 'test', defaultBBB='MAT' ), 'Matt.3.4-Matt.3.6' )

    def test_range_without_book_uses_default_book( self ) -> None:
        successFlag, _haveWarnings, refList = self.BRL.parseReferenceString( '1:1-6:28', 'test', defaultBBB='DAN' )
        self.assertTrue( successFlag )
        self.assertEqual( refList, [(('DAN','1','1',''), ('DAN','6','28',''))] )

    def test_chapter_range_logs_nothing( self ) -> None:
        with self.assertNoLogs( level=logging.ERROR ):
            self.assertEqual( self.BRL.parseToOSIS( 'Psa 1-41', 'test' ), 'Ps.1-Ps.41' )

    def test_anchor_with_book_ignores_default_book( self ) -> None:
        self.assertEqual( self.BRL.getFirstReference( 'Mat 7:3', 'test', defaultBBB='DAN' ), ('MAT','7','3','') )
        self.assertEqual( self.BRL.getFirstReference( '1 Cor 2:3', 'test', defaultBBB='DAN' ), ('CO1','2','3','') )

    def test_verse_zero_only_for_anchors( self ) -> None:
        with self.assertLogs( level=logging.ERROR ):
            successFlag, _haveWarnings, _refList = self.BRL.parseReferenceString( 'Psa 8:0', 'test' )
        self.assertFalse( successFlag )
        successFlag, _haveWarnings, refList = self.BRL.parseReferenceString( '8:0', 'test', defaultBBB='PSA' )
        self.assertTrue( successFlag )
        self.assertEqual( refList, [('PSA','8','0','')] )

    def test_unexpected_chapter_character_is_logged_once( self ) -> None:
        with self.assertLogs( level=logging.ERROR ) as logs:
            self.BRL.parseReferenceString( 'Psa 59 (header)', 'test' )
        self.assertEqual( sum( 'chapter number' in line for line in logs.output ), 1, logs.output )

    def test_psalm_titles_and_entire_chapters( self ) -> None:
        with self.assertNoLogs( level=logging.ERROR ):
            for referenceString,expectedList in (
                    ( 'Psa 60 header', [('PSA','60','','')] ),
                    ( 'Psa 60 शीर्षक.', [('PSA','60','','')] ), # In any language
                    ( 'Psa 57 header; Psa 142 header', [('PSA','57','',''), ('PSA','142','','')] ),
                    ( '1Sam 21:7; Psa 52 header', [('SA1','21','7',''), ('PSA','52','','')] ),
                    ( 'Psa 57; Psa 142', [('PSA','57','',''), ('PSA','142','','')] ),
                    ( 'Gen 5; 6', [('GEN','5','',''), ('GEN','6','','')] ),
                    ( 'Gen 5; 6:2; Exo 3', [('GEN','5','',''), ('GEN','6','2',''), ('EXO','3','','')] ),
                    ):
                successFlag, _haveWarnings, refList = self.BRL.parseReferenceString( referenceString, 'test' )
                self.assertTrue( successFlag, referenceString )
                self.assertEqual( refList, expectedList, referenceString )

    def test_contains_verse_range_logs_nothing( self ) -> None:
        self.BRL.parseReferenceString( 'Eze 42:16-19', 'test' )
        with self.assertNoLogs( level=logging.ERROR ):
            self.assertTrue( self.BRL.containsReference( 'EZE', '42', '16-19' ) )


if __name__ == '__main__':
    unittest.main()
