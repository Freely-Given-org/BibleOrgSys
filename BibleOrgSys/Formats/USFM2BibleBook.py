#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# USFM2BibleBook.py
#
# Module handling the importation of USFM2 Bible books
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating USFM2 Bible books.

USFM3 is (mostly) a superset of USFM2, so the loading is done by USFMBibleBook.
    This subclass marks the book as USFM2
    and warns about any USFM3-only markers found in the file.

Restored in Dec 2026 after the original module was removed (May 2026)
    because there are still many USFM2 Bibles around.
"""
import os
import logging

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible
from BibleOrgSys.Formats.USFMBibleBook import USFMBibleBook
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-12-14' # by RJH
SHORT_PROGRAM_NAME = "USFM2BibleBook"
PROGRAM_NAME = "USFM2 Bible book handler"
PROGRAM_VERSION = '0.60'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


# Markers that were added in USFM3 (so shouldn't be in a USFM2 file)
USFM3_NEW_PARAGRAPH_MARKERS = ( 'usfm', 'toca', 'po', 'lh', 'lf', 'lim', 'lik', 'liv', 'litl',
                                'qd', 'sd', 'jmp', 'ts', )
USFM3_NEW_CHARACTER_MARKERS = ( 'wa', 'png', 'xta', 'xop', 'rb',
                                'qt-s','qt-e', 'qt1-s','qt1-e', 'qt2-s','qt2-e', 'fw', 'sup', )
USFM3_ALL_NEW_MARKERS = USFM3_NEW_PARAGRAPH_MARKERS + USFM3_NEW_CHARACTER_MARKERS



class USFM2BibleBook( USFMBibleBook ):
    """
    Class to load and manipulate a single USFM2 file / book.
    """

    def __init__( self, containerBibleObject:Bible, BBB:BookCode ) -> None:
        """
        Create the USFM2 Bible book object.
        """
        super().__init__( containerBibleObject, BBB ) # Initialise the base class
        self.objectNameString = 'USFM2 Bible Book object'
        self.objectTypeString = 'USFM2'
    # end of USFM2BibleBook.__init__


    def load( self, filename:str, folder:str|None=None, encoding:str|None=None ) -> None:
        """
        Load the USFM2 Bible book from a file.

        Checks for USFM3-only markers first,
            then uses USFMBibleBook to do the actual loading.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USFM2BibleBook.load( {filename}, {folder}, {encoding} )" )

        filepath = os.path.join( folder, filename ) if folder else filename
        try:
            with open( filepath, 'rt', encoding=encoding or 'utf-8' ) as bookFile:
                completeText = bookFile.read()
        except (OSError, UnicodeDecodeError): completeText = '' # Let the base class report the problem

        USFM3Errors = []
        for marker in USFM3_ALL_NEW_MARKERS:
            count = completeText.count( f'\\{marker} ' ) + completeText.count( f'\\{marker}\n' ) + completeText.count( f'\\{marker}*' )
            if count:
                USFM3Errors.append( f"Found {count} USFM3 '\\{marker}' marker{'' if count==1 else 's'} in USFM2 file: {filename}" )
                logging.error( f"Found {count} USFM3 '\\{marker}' marker{'' if count==1 else 's'} in USFM2 file: {filepath}" )
                self.addPriorityError( 88, 0, 0, f"Found {count:,} USFM3 '\\{marker}' marker{'' if count==1 else 's'} in USFM2 file" )
        del completeText # Not required any more

        super().load( filename, folder, encoding )

        if USFM3Errors:
            if 'Load Errors' not in self.checkResultsDictionary: self.checkResultsDictionary['Load Errors'] = []
            self.checkResultsDictionary['Load Errors'] = USFM3Errors + self.checkResultsDictionary['Load Errors']
    # end of USFM2BibleBook.load
# end of class USFM2BibleBook



def briefDemo() -> None:
    """
    Demonstrate reading and checking some Bible books.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    from BibleOrgSys.InputOutput.USFMFilenames import USFMFilenames
    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/' )
    for BBB,filename in USFMFilenames( testFolder ).getConfirmedFilenameTuples():
        UBB = USFM2BibleBook( 'Test', BBB )
        UBB.load( filename, testFolder )
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  {UBB}" )
        UBB.validateMarkers()
        break # Just do one book
# end of USFM2BibleBook.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    briefDemo()
# end of USFM2BibleBook.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of USFM2BibleBook.py
