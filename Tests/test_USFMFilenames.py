#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# USFMFilenamesTests.py
#   Last modified: 2014-12-15 by RJH (also update PROGRAM_VERSION below)
#
# Module testing USFMFilenames.py
#
# Copyright (C) 2011-2014 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module testing USFMFilenames.py.
"""
import os
import unittest
import sys

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.InputOutput import USFMFilenames


LAST_MODIFIED_DATE = '2026-12-18' # by RJH
PROGRAM_NAME = "USFM Filenames tests"
PROGRAM_VERSION = '0.57'
PROGRAM_NAME_VERSION = f'{PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


class USFMFilenamesTests1( unittest.TestCase ):
    """ Unit tests for the USFMFilenames object. """

    def setUp( self ) -> None:
        parser = BibleOrgSysGlobals.setup( PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
        # BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )
        BibleOrgSysGlobals.preloadCommonData()
        testFolder = 'Tests/DataFilesForTests/USFMTest1/' # This is a RELATIVE path
        if os.access( testFolder, os.R_OK ): # Create the USFMFilenames object
            self.UFns = USFMFilenames.USFMFilenames( testFolder )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' doesn't exist on this computer." )

    def test_010_str( self ) -> None:
        """ Test the __str__ function. """
        result = str( self.UFns )
        self.assertTrue( isinstance( result, str ) )
        self.assertGreater( len(result), 20 )
    # end of test_010_str

    def test_020_len( self ) -> None:
        """ Test the __len__ function. """
        self.assertGreater( len( self.UFns ), 2 ) # The folder is searched when the object is created
        junkResults = self.UFns.getConfirmedFilenameTuples()
        result = len( self.UFns )
        self.assertTrue( isinstance( result, int ) )
        self.assertGreater( result, 2 )
    # end of test_020_len

    def test_030_getFilenameTemplate( self ) -> None:
        """ Test the getFilenameTemplate function. """
        result = self.UFns.getFilenameTemplate()
        self.assertTrue( isinstance( result, str ) )
        self.assertEqual( len(result), 8 )
        self.assertFalse( ' ' in result )
        self.assertFalse( '.' in result )
        self.assertTrue( 'dd' in result )
        self.assertTrue( 'lll' in result or 'LLL' in result )
        self.assertTrue( 'bbb' in result or 'BBB' in result )
        self.assertEqual( result, 'LLLddBBB' )
    # end of test_030_getFilenameTemplate

    def test_040_getDerivedFilenameTuples( self ) -> None:
        """ Test the getDerivedFilenameTuples function. """
        results = self.UFns.getDerivedFilenameTuples()
        self.assertTrue( isinstance( results, list ) )
        self.assertGreater( len(results), 3 )
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, tuple ) )
            self.assertEqual( len(result), 2 )
            self.assertEqual( len(result[0]), 3 ) # BBB
            self.assertGreater( len(result[1]), 10 ) # Filename, e.g., lll08RUT.SCP
    # end of test_040_getDerivedFilenameTuples

    def test_050_getConfirmedFilenameTuples( self ) -> None:
        """ Test the getConfirmedFilenameTuples function. """
        results = self.UFns.getConfirmedFilenameTuples()
        self.assertTrue( isinstance( results, list ) )
        self.assertGreater( len(results), 2 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, tuple ) )
            self.assertEqual( len(result), 2 )
            self.assertEqual( len(result[0]), 3 ) # BBB
            self.assertGreater( len(result[1]), 10 ) # Filename, e.g., lll08RUT.SCP
    # end of test_050_getConfirmedFilenames

    def test_052_getUnusedFilenames( self ) -> None:
        """ Test the getUnusedFilenames function. """
        junkResults = self.UFns.getConfirmedFilenameTuples()
        results = self.UFns.getUnusedFilenames()
        self.assertTrue( isinstance( results, list ) )
        self.assertEqual( len(results), 4 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
    # end of test_052_getUnusedFilenames

    def test_060_getPossibleFilenameTuplesExt( self ) -> None:
        """ Test the getPossibleFilenameTuplesExt function. """
        results = self.UFns.getPossibleFilenameTuplesExt()
        self.assertTrue( isinstance( results, list ) )
        self.assertGreater( len(results), 2 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, tuple ) )
            self.assertEqual( len(result), 2 )
            self.assertEqual( len(result[0]), 3 ) # BBB
            self.assertGreater( len(result[1]), 10 ) # Filename, e.g., lll08RUT.SCP
    # end of test_060_getPossibleFilenameTuplesExt

    def test_062_getUnusedFilenames( self ) -> None:
        """ Test the getUnusedFilenames function. """
        junkResults = self.UFns.getPossibleFilenameTuplesExt()
        results = self.UFns.getUnusedFilenames()
        self.assertTrue( isinstance( results, list ) )
        self.assertEqual( len(results), 4 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
    # end of test_062_getUnusedFilenames

    def test_070_getPossibleFilenameTuplesInt( self ) -> None:
        """ Test the getPossibleFilenameTuplesInt function. """
        results = self.UFns.getPossibleFilenameTuplesInt()
        self.assertTrue( isinstance( results, list ) )
        self.assertEqual( len(results), 3 ) # Number of actual files found (not four coz one test file is empty and one id is wrong)
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, tuple ) )
            self.assertEqual( len(result), 2 )
            self.assertEqual( len(result[0]), 3 ) # BBB
            self.assertGreater( len(result[1]), 10 ) # Filename, e.g., lll08RUT.SCP
    # end of test_070_getPossibleFilenameTuplesInt

    def test_072_getUnusedFilenames( self ) -> None:
        """ Test the getUnusedFilenames function. """
        junkResults = self.UFns.getPossibleFilenameTuplesInt()
        results = self.UFns.getUnusedFilenames()
        self.assertTrue( isinstance( results, list ) )
        self.assertEqual( len(results), 5 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
    # end of test_072_getUnusedFilenames

    def test_080_getMaximumPossibleFilenameTuples( self ) -> None:
        """ Test the getMaximumPossibleFilenameTuples function. """
        results = self.UFns.getMaximumPossibleFilenameTuples()
        self.assertTrue( isinstance( results, list ) )
        self.assertGreater( len(results), 2 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, tuple ) )
            self.assertEqual( len(result), 2 )
            self.assertEqual( len(result[0]), 3 ) # BBB
            self.assertGreater( len(result[1]), 10 ) # Filename, e.g., lll08RUT.SCP
    # end of test_080_getMaximumPossibleFilenameTuples

    def test_082_getUnusedFilenames( self ) -> None:
        """ Test the getUnusedFilenames function. """
        junkResults = self.UFns.getMaximumPossibleFilenameTuples()
        results = self.UFns.getUnusedFilenames()
        self.assertTrue( isinstance( results, list ) )
        self.assertEqual( len(results), 4 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
    # end of test_082_getUnusedFilenames

    def test_090_getSSFFilenames( self ) -> None:
        """ Test the getSSFFilenames function. """
        results = self.UFns.getSSFFilenames()
        self.assertTrue( isinstance( results, list ) )
        self.assertEqual( results, [] ) # Should be no SSF files in a standard USFM project folder

        results = self.UFns.getSSFFilenames( False ) # Should give exactly the same result as above
        self.assertTrue( isinstance( results, list ) )
        self.assertEqual( results, [] ) # Should be no SSF files in a standard USFM project folder

        results = self.UFns.getSSFFilenames( True )
        self.assertTrue( isinstance( results, list ) )
        self.assertGreater( len(results), 0 ) # Should be at least one SSF file in a standard USFM project folder
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
    # end of test_090_getSSFFilenames
# end of USFMFilenamesTests1 class


class USFMFilenamesTests2( unittest.TestCase ):
    """ Unit tests for the USFMFilenames object. """

    def setUp( self ) -> None:
        parser = BibleOrgSysGlobals.setup( PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
        # BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )
        BibleOrgSysGlobals.preloadCommonData()
        testFolder = 'Tests/DataFilesForTests/USFMTest2/' # This is a RELATIVE path
        if os.access( testFolder, os.R_OK ): # Create the USFMFilenames object
            self.UFns = USFMFilenames.USFMFilenames( testFolder )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' doesn't exist on this computer." )

    def test_010_str( self ) -> None:
        """ Test the __str__ function. """
        result = str( self.UFns )
        self.assertTrue( isinstance( result, str ) )
        self.assertGreater( len(result), 20 )
    # end of test_010_str

    def test_020_len( self ) -> None:
        """ Test the __len__ function. """
        self.assertGreater( len( self.UFns ), 2 ) # The folder is searched when the object is created
        junkResults = self.UFns.getConfirmedFilenameTuples()
        result = len( self.UFns )
        self.assertTrue( isinstance( result, int ) )
        self.assertGreater( result, 2 )
    # end of test_020_len

    def test_030_getFilenameTemplate( self ) -> None:
        """ Test the getFilenameTemplate function. """
        result = self.UFns.getFilenameTemplate()
        self.assertTrue( isinstance( result, str ) )
        self.assertEqual( len(result), 8 )
        self.assertFalse( ' ' in result )
        self.assertFalse( '.' in result )
        self.assertTrue( 'dd' in result )
        self.assertTrue( 'lll' in result or 'LLL' in result )
        self.assertTrue( 'bbb' in result or 'BBB' in result )
        self.assertEqual( result, 'LLLddBBB' )
    # end of test_030_getFilenameTemplate

    def test_040_getDerivedFilenameTuples( self ) -> None:
        """ Test the getDerivedFilenameTuples function. """
        results = self.UFns.getDerivedFilenameTuples()
        self.assertTrue( isinstance( results, list ) )
        self.assertGreater( len(results), 3 )
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, tuple ) )
            self.assertEqual( len(result), 2 )
            self.assertEqual( len(result[0]), 3 ) # BBB
            self.assertGreater( len(result[1]), 10 ) # Filename, e.g., lll08RUT.SCP
    # end of test_040_getDerivedFilenameTuples

    def test_050_getConfirmedFilenameTuples( self ) -> None:
        """ Test the getConfirmedFilenameTuples function. """
        results = self.UFns.getConfirmedFilenameTuples()
        self.assertTrue( isinstance( results, list ) )
        self.assertGreater( len(results), 2 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, tuple ) )
            self.assertEqual( len(result), 2 )
            self.assertEqual( len(result[0]), 3 ) # BBB
            self.assertGreater( len(result[1]), 10 ) # Filename, e.g., lll08RUT.SCP
    # end of test_050_getConfirmedFilenames

    def test_052_getUnusedFilenames( self ) -> None:
        """ Test the getUnusedFilenames function. """
        junkResults = self.UFns.getConfirmedFilenameTuples()
        results = self.UFns.getUnusedFilenames()
        self.assertTrue( isinstance( results, list ) )
        self.assertEqual( len(results), 3 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
    # end of test_052_getUnusedFilenames

    def test_060_getPossibleFilenameTuplesExt( self ) -> None:
        """ Test the getPossibleFilenameTuplesExt function. """
        results = self.UFns.getPossibleFilenameTuplesExt()
        self.assertTrue( isinstance( results, list ) )
        self.assertGreater( len(results), 2 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, tuple ) )
            self.assertEqual( len(result), 2 )
            self.assertEqual( len(result[0]), 3 ) # BBB
            self.assertGreater( len(result[1]), 10 ) # Filename, e.g., lll08RUT.SCP
    # end of test_060_getPossibleFilenameTuplesExt

    def test_062_getUnusedFilenames( self ) -> None:
        """ Test the getUnusedFilenames function. """
        junkResults = self.UFns.getPossibleFilenameTuplesExt()
        results = self.UFns.getUnusedFilenames()
        self.assertTrue( isinstance( results, list ) )
        self.assertEqual( len(results), 3 ) # Number of actual files found (all 26 books are matched)
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
    # end of test_062_getUnusedFilenames

    def test_070_getPossibleFilenameTuplesInt( self ) -> None:
        """ Test the getPossibleFilenameTuplesInt function. """
        results = self.UFns.getPossibleFilenameTuplesInt()
        self.assertTrue( isinstance( results, list ) )
        self.assertEqual( len(results), 26 ) # Number of actual files found (not four coz one test file is empty and one id is wrong)
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, tuple ) )
            self.assertEqual( len(result), 2 )
            self.assertEqual( len(result[0]), 3 ) # BBB
            self.assertGreater( len(result[1]), 10 ) # Filename, e.g., lll08RUT.SCP
    # end of test_070_getPossibleFilenameTuplesInt

    def test_072_getUnusedFilenames( self ) -> None:
        """ Test the getUnusedFilenames function. """
        junkResults = self.UFns.getPossibleFilenameTuplesInt()
        results = self.UFns.getUnusedFilenames()
        self.assertTrue( isinstance( results, list ) )
        self.assertEqual( len(results), 3 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
    # end of test_072_getUnusedFilenames

    def test_080_getMaximumPossibleFilenameTuples( self ) -> None:
        """ Test the getMaximumPossibleFilenameTuples function. """
        results = self.UFns.getMaximumPossibleFilenameTuples()
        self.assertTrue( isinstance( results, list ) )
        self.assertGreater( len(results), 2 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, tuple ) )
            self.assertEqual( len(result), 2 )
            self.assertEqual( len(result[0]), 3 ) # BBB
            self.assertGreater( len(result[1]), 10 ) # Filename, e.g., lll08RUT.SCP
    # end of test_080_getMaximumPossibleFilenameTuples

    def test_082_getUnusedFilenames( self ) -> None:
        """ Test the getUnusedFilenames function. """
        junkResults = self.UFns.getMaximumPossibleFilenameTuples()
        results = self.UFns.getUnusedFilenames()
        self.assertTrue( isinstance( results, list ) )
        self.assertEqual( len(results), 3 ) # Number of actual files found
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
    # end of test_082_getUnusedFilenames

    def test_090_getSSFFilenames( self ) -> None:
        """ Test the getSSFFilenames function. """
        results = self.UFns.getSSFFilenames()
        self.assertTrue( isinstance( results, list ) )
        #self.assertEqual( results, [] ) # Should be no SSF files in a standard USFM project folder

        results = self.UFns.getSSFFilenames( False ) # Should give exactly the same result as above
        self.assertTrue( isinstance( results, list ) )
        #self.assertEqual( results, [] ) # Should be no SSF files in a standard USFM project folder

        results = self.UFns.getSSFFilenames( True )
        self.assertTrue( isinstance( results, list ) )
        self.assertGreater( len(results), 0 ) # Should be at least one SSF file in a standard USFM project folder
        self.assertFalse( None in results )
        self.assertFalse( '' in results )
        for result in results:
            self.assertTrue( isinstance( result, str ) )
    # end of test_090_getSSFFilenames
# end of USFMFilenamesTests2 class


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
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, PROGRAM_NAME_VERSION )

    # Make sure you set the testFolder in setUp above
    unittest.main() # Automatically runs all of the above tests
# end of USFMFilenamesTests.py
