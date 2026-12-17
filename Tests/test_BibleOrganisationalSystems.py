#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# BibleOrganisationalSystemsTests.py
#   Last modified: 2026-12-17 (also update PROGRAM_VERSION below)
#
# Module testing BibleOrganisationalSystems.py
#
# Copyright (C) 2013-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module testing BibleOrganisationalSystemsConverter.py and BibleOrganisationalSystems.py.
"""
import os.path
import unittest
import sys

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Reference.Converters import BibleOrganisationalSystemsConverter
from BibleOrgSys.Reference import BibleOrganisationalSystems


LAST_MODIFIED_DATE = '2026-12-17' # by RJH
PROGRAM_NAME = "Bible Organizational Systems tests"
PROGRAM_VERSION = '0.50'
PROGRAM_NAME_VERSION = f'{PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


class BibleOrganisationalSystemsConverterTests(unittest.TestCase):
    """ Unit tests for the BibleOrganisationalSystemsConverter object. """

    def setUp( self ) -> None:
        parser = BibleOrgSysGlobals.setup( PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
        # BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )
        BibleOrgSysGlobals.preloadCommonData()
        # Create the BibleOrganisationalSystemsConverter object
        self.bossc = BibleOrganisationalSystemsConverter.BibleOrganisationalSystemsConverter().loadAndValidate() # Doesn't reload the XML unnecessarily :)

    def test_1010_str( self ) -> None:
        """ Test the __str__ function. """
        result = str( self.bossc )
        self.assertTrue( isinstance( result, str ) )
        self.assertTrue( len(result) > 20 )
    # end of test_1010_str

    def test_1020_len( self ) -> None:
        """ Test the __len__ function. """
        self.assertTrue( 150 < len(self.bossc) < 250 ) # The number of loaded items
    # end of test_1020_len

    def test_1030_importDataToPython( self ) -> None:
        """ Test the importDataToPython function. """
        result = self.bossc.importDataToPython()
        self.assertTrue( isinstance( result, tuple ) )
        self.assertEqual( len(result), 3 )
    # end of test_1030_importDataToPython

    def test_1040_pickle( self ) -> None:
        """ Test the pickle function. """
        self.assertEqual( self.bossc.pickle(), None ) # Basically just make sure that it runs
    # end of test_1040_pickle

    def test_1050_exportDataToPython( self ) -> None:
        """ Test the exportDataToPython function. """
        self.assertEqual( self.bossc.exportDataToPython(), None ) # Basically just make sure that it runs
    # end of test_1050_exportDataToPython

    def test_1060_exportDataToJSON( self ) -> None:
        """ Test the exportDataToJSON function. """
        self.assertEqual( self.bossc.exportDataToJSON(), None ) # Basically just make sure that it runs
    # end of test_1060_exportDataToJSON

    def test_1070_exportDataToC( self ) -> None:
        """ Test the exportDataToC function. """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Sorry, no C export yet :(" )
        #self.assertEqual( self.bossc.exportDataToC(), None ) # Basically just make sure that it runs
    # end of test_1070_exportDataToC
# end of BibleOrganisationalSystemsConverterTests class


class BibleOrganisationalSystemsTests(unittest.TestCase):
    """ Unit tests for the BibleOrganisationalSystems object. """

    def setUp( self ) -> None:
        parser = BibleOrgSysGlobals.setup( PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
        # BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )
        BibleOrgSysGlobals.preloadCommonData()
        # Create the BibleOrganisationalSystems object
        self.boss = BibleOrganisationalSystems.BibleOrganisationalSystems().loadData() # Doesn't reload the XML unnecessarily :)

    def test_2010_str( self ) -> None:
        """ Test the __str__ function. """
        result = str( self.boss )
        self.assertTrue( isinstance( result, str ) )
        self.assertTrue( len(result) > 20 )
    # end of test_2010_str

    def test_2020_len( self ) -> None:
        """ Test the __len__ function. """
        self.assertTrue( 150 < len(self.boss) < 250 ) # The number of loaded systems
    # end of test_2020_len

    def test_2030_getAvailableOrganisationalSystemNames( self ) -> None:
        """ Test the getAvailableOrganisationalSystemNames function. """
        results = self.boss.getAvailableOrganisationalSystemNames()
        self.assertTrue( isinstance( results, list ) )
        self.assertTrue( 140 < len(results) < 250 ) # The number of loaded systems
        self.assertTrue( len(results) <= len(self.boss) ) # Can be less coz this is the index and some items are combined
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for name in ("KJB-1611","GENERIC-KJB-66-ENG","GNT","NRSV","NIV-2011","LUT",): self.assertTrue( name in results )
    # end of test_2030_getAvailableOrganisationalSystemNames

    #def test_2040_isValidOrganisationalSystemName( self ):
    #    """ Test the isValidOrganisationalSystemName function. """
    #    for goodName in ("KJV","GNT92","NRSV","NIV84","Luther",): self.assertTrue( self.boss.isValidOrganisationalSystemName(goodName) )
    #    for badName in ("KJV2011","Gnt92","NewRSV",): self.assertFalse( self.boss.isValidOrganisationalSystemName(badName) )
    ## end of test_2040_getAvailableOrganisationalSystemNames

    def test_2050_getOrganisationalSystem( self ) -> None:
        """ Test the getOrganisationalSystem function. """
        for goodName in ('HEB','NTG','KJB-1611',"GNT","NRSV","NIV-2011","LUT",):
            results = self.boss.getOrganisationalSystem( goodName )
            self.assertTrue( isinstance( results, dict ) )
            self.assertTrue( 6 <= len(results) <= 20 ) # The fields
            self.assertTrue( isinstance( results['name'], list ) )
            self.assertTrue( isinstance( results['referenceAbbreviation'], str ) )
            self.assertTrue( isinstance( results['type'], str ) )
            self.assertTrue( isinstance( results['languageCode'], str ) )
            if 'includesBooks' in results: self.assertTrue( isinstance( results['includesBooks'], list ) )
            if 'booksNamesSystem' in results: self.assertTrue( isinstance( results['booksNamesSystem'], str ) )
            if 'bookOrdersystem' in results: self.assertTrue( isinstance( results['bookOrderSystem'], str ) )
            if 'versificationSystem' in results: self.assertTrue( isinstance( results['versificationSystem'], str ) )
            if 'punctuationSystem' in results: self.assertTrue( isinstance( results['punctuationSystem'], str ) )
            if 'derivedFrom' in results: self.assertTrue( isinstance( results['derivedFrom'], list ) )
            if 'publicationDate' in results: self.assertTrue( isinstance( results['publicationDate'], str ) )
            self.assertFalse( None in results )
            self.assertFalse( '' in results )
        for badName in ("KJV-2011","GNT92","NRVS","NIV-2015","Luther",):
            self.assertEqual( self.boss.getOrganisationalSystem(badName), None )
    # end of test_2050_getOrganisationalSystem

    def test_2055_alternativeAbbreviations( self ) -> None:
        """ Test that systems can also be found by their alternative abbreviations. """
        for alternativeName,name in (('KJV','KJB'), ('KJV-1611','KJB-1611'), ('KJV-1611_translation','KJB-1611'), ('NKJV','NKJB'),
                                        ('GENERIC-KJV-66-ENG','GENERIC-KJB-66-ENG'), ('GENERIC-KJV-80-ENG','GENERIC-KJB-80-ENG'), ('GENERIC-KJV-ENG','GENERIC-KJB-ENG'),):
            result = self.boss.getOrganisationalSystem( alternativeName )
            self.assertEqual( result['referenceAbbreviation'], name )
            self.assertEqual( result['versificationSystem'], 'KJV' ) # This is still what we call that versification system
        self.assertEqual( self.boss.getOrganisationalSystem( 'AKJB' )['referenceAbbreviation'], 'AKJB' ) # A real name has priority
        self.assertEqual( self.boss.getOrganisationalSystem( 'KJV-1611_original', suppressErrors=True ), None )
    # end of test_2055_alternativeAbbreviations

    #def test_2060_checkOrganisationalSystem( self ):
    #    """ Test the getBookList function. """
    #    for systemName in ('RSV52','NLT96','KJV','Vulgate','Septuagint'): # Test these systems against themselves
    #        testSystem = self.boss.getOrganisationalSystem( systemName )
    #        self.boss.checkOrganisationalSystem( "testSystem-"+systemName+'-a', testSystem['CV'] ) # Just compare the number of verses per chapter
    #        self.boss.checkOrganisationalSystem( "testSystem-"+systemName+'-b', testSystem['CV'], testSystem ) # include omitted/combined/reordered verses checks this time
    ## end of test_2060_checkOrganisationalSystem
# end of BibleOrganisationalSystemsTests class


class BibleOrganisationalSystemTests(unittest.TestCase):
    """ Unit tests for the BibleOrganisationalSystem object. """

    def setUp( self ) -> None:
        parser = BibleOrgSysGlobals.setup( PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
        # BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )
        BibleOrgSysGlobals.preloadCommonData()
        # Create a BibleOrganisationalSystem object
        self.systemName = 'KJB-1638'
        self.bos = BibleOrganisationalSystems.BibleOrganisationalSystem( self.systemName ) # Doesn't reload the XML unnecessarily :)

    def test_3010_str( self ) -> None:
        """ Test the __str__ function. """
        result = str( self.bos )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'str result', result )
        self.assertTrue( isinstance( result, str ) )
        self.assertTrue( len(result) > 20 )
    # end of test_3010_str

    def test_3020_getOrganisationalSystemName( self ) -> None:
        """ Test the getOrganisationalSystemName function. """
        self.assertEqual( self.bos.getOrganisationalSystemName(), self.systemName )
    # end of test_3020_getOrganisationalSystemName

    def test_3030_getOrganisationalSystemType( self ) -> None:
        """ Test the getOrganisationalSystemType function. """
        result = self.bos.getOrganisationalSystemType()
        self.assertTrue( isinstance( result, str ) )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 3030, result )
        self.assertTrue( result in ('edition','revision',) )
    # end of test_3030_getOrganisationalSystemType

    def test_3040_getMoreBasicTypes( self ) -> None:
        """ Test the getMoreBasicTypes function. """
        results = self.bos.getMoreBasicTypes()
        self.assertTrue( isinstance( results, tuple ) )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
            self.assertTrue( result in ('revision','translation','original',) )
    # end of test_3040_getMoreBasicTypes

    def test_3050_getOrganisationalSystemValue( self ) -> None:
        """ Test the getOrganisationalSystemValue function. """
        results = self.bos.getOrganisationalSystemValue( 'derivedFrom' )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n\n3050 results', results )
        self.assertTrue( isinstance( results, tuple ) or isinstance( results, list ) )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
    # end of test_3050_getOrganisationalSystemValue

    def test_3060_containsBook( self ) -> None:
        """ Test the containsBook function. """
        for goodBBB in ('GEN','MAL','MAT','REV'):
            result = self.bos.containsBook( goodBBB )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n\n3060 result', goodBBB, result )
            self.assertTrue( result in (True,False,) )
            self.assertTrue( result )
        for badBBB in ('SIR','WIS','MA1','PS2'):
            result = self.bos.containsBook( badBBB )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n\n3060 result', result )
            self.assertTrue( result in (True,False,) )
            self.assertFalse( result )
    # end of test_3060_containsBook

    def test_3070_getBookList( self ) -> None:
        """ Test the getBookList function. """
        results = self.bos.getBookList()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n\n3070 results', results )
        self.assertTrue( isinstance( results, tuple ) or isinstance( results, list ) )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
    # end of test_3070_getBookList

    def test_3080_isValidBCVRef( self ) -> None:
        """ Test the isValidBCVRef function. """
        result = self.bos.isValidBCVRef( ('GEN','1','1',''), "Test-3080" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n\n3080 result', result )
        self.assertTrue( result in (True,False,) )
        self.assertTrue( result )
    # end of test_3080_isValidBCVRef


    # Tests of the BibleVersificationSystem subclass
    def test_3200_getNumChapters( self ) -> None:
        """ Test the getNumChapters function. """
        for BBB,value in (('GEN',50),('MAT',28), ):
            self.assertEqual( self.bos.getNumChapters(BBB), value )
        for badBBB in ('XYZ','Gen', ):
            self.assertRaises( KeyError, self.bos.getNumChapters, badBBB )
    # end of test_3200_getNumChapters

    def test_3210_getNumVerses( self ) -> None:
        """ Test the getNumVerses function. """
        for BBB,C,value in (('GEN','1',31),('GEN','50',26),('MAT','28',20), ):
            self.assertEqual( self.bos.getNumVerses(BBB,C), value )
        for badBBB,C in (('XYZ','1'),('Gen','1'), ):
            self.assertRaises( KeyError, self.bos.getNumVerses, badBBB, C )
        for BBB,badC in (('GEN','0'),('GEN','51'), ):
            self.assertEqual( self.bos.getNumVerses(BBB,badC), 0 ) # Missing chapters have no verses
    # end of test_3210_getNumVerses

    def test_3220_isSingleChapterBook( self ) -> None:
        """ Test the isSingleChapterBook function. """
        for BBB in ('PHM','JDE', ):
            self.assertTrue( self.bos.isSingleChapterBook(BBB) )
        for BBB in ('GEN','MAT','REV','MA1', ):
            self.assertFalse( self.bos.isSingleChapterBook(BBB) )
        for badBBB in ('XYZ','Gen','MA6', ):
            self.assertRaises( KeyError, self.bos.isSingleChapterBook, badBBB )
    # end of test_3220_isSingleChapterBook

    def test_3230_getNumVersesList( self ) -> None:
        """ Test the getNumVersesList function. """
        for BBB in ('GEN','MAT','JDE',):
            result = self.bos.getNumVersesList( BBB )
            self.assertTrue( isinstance( result, list ) )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, len(result), result )
            self.assertTrue( 1 <= len(result) <= 151 )
            self.assertEqual( len(result), self.bos.getNumChapters(BBB) )
            for value in result:
                self.assertTrue( isinstance( value, int ) )
        for badBBB in ('XYZ','Gen','MA6', ):
            self.assertRaises( KeyError, self.bos.getNumVersesList, badBBB )
    # end of test_3230_getNumVersesList
# end of BibleOrganisationalSystemTests class


def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    briefDemo()
# end of fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, PROGRAM_NAME_VERSION )

    unittest.main() # Automatically runs all of the above tests
# end of BibleOrganisationalSystemsTests.py
