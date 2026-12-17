#!/usr/bin/env -S uv run
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MPL-2.0
#
# USFMFilenames.py
#
# Module handling USFM Bible filenames
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for creating and manipulating USFM filenames.

Now powered by Rust for high-performance project discovery.
"""
from pathlib import Path
import os
import logging

from bible_organisational_system import discoverFilenames, DiscoveryOptions
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
import bos_books_codes_py


LAST_MODIFIED_DATE = '2026-12-18' # by RJH (Rust conversion)
SHORT_PROGRAM_NAME = "USFMFilenames"
PROGRAM_NAME = "USFM Bible filenames handler"
PROGRAM_VERSION = '0.81'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False



class USFMFilenames:
    """
    Class for creating and manipulating USFM filenames.

    Always returns lists of USFM filenames in the default rough sequence order from the BibleBooksCodes module.
    """

    def __init__( self, givenFolderName ) -> None:
        """
        Create the object by inspecting files in the given folder.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USFMFilenames.__init__( {givenFolderName} )" )
        self.givenFolderName = givenFolderName
        self.pattern, self.fileExtension = '', ''
        self.fileList = []
        self._matchedFiles, self._internallyMatchedFiles = [], []
        self.lastTupleList = None # The result of the last search

        if not os.access( self.givenFolderName, os.R_OK ):
            logging.critical( f"USFMFilenames: Given {self.givenFolderName!r} folder is unreadable" )
            return

        options = DiscoveryOptions( strict_check=BibleOrgSysGlobals.strictCheckingFlag )
        try:
            results = discoverFilenames( str(givenFolderName), is_usx=False, options=options )
            self.pattern = results.pattern
            self.fileExtension = results.fileExtension
            self._matchedFiles = self.lastTupleList = results.matchedFiles
            self._internallyMatchedFiles = results.internallyMatchedFiles
            # For backward compatibility, fileList contains all recognized files
            self.fileList = [f for _, f in results.matchedFiles] + results.unusedFilenames
        except Exception as err:
            logging.error( f"USFMFilenames: Error in Rust discovery: {err}" )
    # end of USFMFilenames.__init__


    def __str__( self ) -> str:
        """
        This method returns the string representation of an object.

        @return: the name of a Bible object formatted as a string
        @rtype: string
        """
        result = "USFM Filenames object:"
        indent = 2
        if self.givenFolderName: result += ('\n' if result else '') + ' '*indent + f"Folder: {self.givenFolderName}"
        if self.pattern: result += ('\n' if result else '') + ' '*indent + f"Filename pattern: {self.pattern}"
        if self.fileExtension: result += ('\n' if result else '') + ' '*indent + f"File extension: {self.fileExtension}"
        if self.fileList and BibleOrgSysGlobals.verbosityLevel > 2: result += ('\n' if result else '') + ' '*indent + f"File list: ({len(self.fileList)}) {self.fileList}"
        return result
    # end of USFMFilenames.__str___


    def __len__( self ) -> int:
        """
        This method returns the number of files found by the last search.
            (The first search is done when the object is created.)

        @return: the last number of USFM files found (0 if the folder couldn't be searched)
        @rtype: int
        """
        if self.lastTupleList is None: return 0
        return len( self.lastTupleList )
    # end of USFMFilenames.__len___


    def getFilenameTemplate( self ) -> str:
        """
        Returns a pattern/template for USFM filenames where
                dd = digits of the book number
                bbb = book code (lower or mixed case) or BBB = book code (UPPER CASE)
                lll = language code (lower or mixed case) or LLL = language code (UPPER CASE)
                * = any other character
            e.g., LLLddBBB for XYZ01GEN.SFM

        Returns an empty string if no template could be deduced.
        """
        return self.pattern
    # end of USFMFilenames.getFilenameTemplate


    def getAllFilenames( self ) -> list:
        """
        Return a list of all filenames in our folder.
            This excludes names of subfolders and backup files.
        """
        return self.fileList
    # end of USFMFilenames.getAllFilenames


    def getDerivedFilenameTuples( self ) -> list:
        """
        Return a theoretical list of valid USFM filenames that match our filename template.
        """
        # For now, we return the same as confirmed because Rust discovery is already highly effective
        self.lastTupleList = self._matchedFiles
        return self.lastTupleList
    # end of USFMFilenames.getDerivedFilenameTuples


    def getConfirmedFilenameTuples( self, strictCheck:bool=False ) -> list:
        """
        Return a list of tuples of UPPER CASE book codes with actual (present and readable) USFM filenames.
        """
        if strictCheck and not BibleOrgSysGlobals.strictCheckingFlag:
             options = DiscoveryOptions( strict_check=True )
             try:
                 results = discoverFilenames( str(self.givenFolderName), is_usx=False, options=options )
                 self._matchedFiles = results.matchedFiles
                 self._internallyMatchedFiles = results.internallyMatchedFiles
             except Exception as err:
                 logging.error( f"USFMFilenames.getConfirmedFilenameTuples: Error in Rust discovery: {err}" )
        self.lastTupleList = self._matchedFiles
        return self.lastTupleList
    # end of USFMFilenames.getConfirmedFilenameTuples


    def getPossibleFilenameTuplesExt( self ) -> list:
        """
        Return a list of filename tuples just derived from the list of files in the folder.
        """
        # Same as confirmed, because Rust discovery has already matched these
        self.lastTupleList = self._matchedFiles
        return self.lastTupleList
    # end of USFMFilenames.getPossibleFilenameTuplesExt


    def getPossibleFilenameTuplesInt( self ) -> list:
        """
        Return a list of filename tuples which contain book codes internally on the \\id line.
            (So this omits files which could only be matched by their filename.)
        """
        self.lastTupleList = self._internallyMatchedFiles
        return self.lastTupleList
    # end of USFMFilenames.getPossibleFilenameTuplesInt


    def getMaximumPossibleFilenameTuples( self, strictCheck:bool=False ):
        """
        Find the method that finds the maximum number of USFM Bible files.
        """
        confirmed = self.getConfirmedFilenameTuples( strictCheck=strictCheck )
        possibleExt = self.getPossibleFilenameTuplesExt()
        possibleInt = self.getPossibleFilenameTuplesInt()
        # print( f"({len(confirmed)}) {confirmed=}")
        # print( f"({len(possibleExt)}) {possibleExt=}")
        # print( f"({len(possibleInt)}) {possibleInt=}")

        if len(possibleExt) >= len(confirmed) and len(possibleExt) >= len(possibleInt):
            self.lastTupleList = possibleExt
        elif len(possibleInt) >= len(confirmed):
            self.lastTupleList = possibleInt
        else: self.lastTupleList = confirmed
        return self.lastTupleList
    # end of USFMFilenames.getMaximumPossibleFilenameTuples


    def getUnusedFilenames( self ) -> list:
        """
        Return a list of filenames which didn't seem to be USFM files.
            NOTE: This list depends on which of the above searches was done last.
        """
        if self.lastTupleList is None or not os.access( self.givenFolderName, os.R_OK ): return []
        folderFilenames = os.listdir( self.givenFolderName )
        matched = [f for _, f in self.lastTupleList]
        return [f for f in folderFilenames if f not in matched and os.path.isfile(os.path.join(self.givenFolderName, f))]
    # end of USFMFilenames.getUnusedFilenames


    def getSSFFilenames( self, searchAbove:bool=False, auto:bool=True ):
        """
        Return a list of full pathnames of .ssf files in the folder.
        """
        def getSSFFilenamesHelper( folder ) -> list:
            resultPathlist = []
            try:
                files = os.listdir( folder )
                for foundFilename in files:
                    if not foundFilename.endswith('~'): # Ignore backup files
                        foundFileBit, foundExtBit = os.path.splitext( foundFilename )
                        if foundExtBit.lower()=='.ssf':
                            resultPathlist.append( os.path.join( folder, foundFilename ) )
            except FileNotFoundError: pass
            return resultPathlist
        # end of getSSFFilenamesHelper

        filelist = getSSFFilenamesHelper( self.givenFolderName )
        if not filelist and searchAbove: # try the next level up
            filelist = getSSFFilenamesHelper( os.path.join( self.givenFolderName, '../' ) )
            if auto and len(filelist)>1: # See if we can help them by automatically choosing the right one
                count, index = 0, -1
                for j, filepath in enumerate(filelist): # Check if we can find a single matching ssf file
                    foundPathBit, foundExtBit = os.path.splitext( filepath )
                    foundPathBit, foundFileBit = os.path.split( foundPathBit )
                    if foundFileBit in str(self.givenFolderName):
                        index = j; count += 1 # Take a guess that this might be the right one
                if count==1 and index!=-1: filelist = [ filelist[index] ] # Found exactly one so reduce the list down to this one filepath
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"getSSFFilenames: returning filelist ({len(filelist)})={filelist}" )
        return filelist
    # end of USFMFilenames.getSSFFilenames
# end of class USFMFilenames


def briefDemo() -> None:
    """ Demonstrate finding files in some USFM Bible folders. """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    # These are relative paths -- you can replace these with your test folder(s)
    testFolders = (BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest2/' ),
                   BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USXTest1/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USXTest2/' ),
                   BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM-WEB/' ), BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM-OEB/' ),
                   BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMErrorProject/' ),
                   Path( '/srv/AutoProcesses/Processed/' ),
                   Path( '/srv/AutoProcesses/Processed/Test/' ),
                   )
    for j, testFolder in enumerate( testFolders ):
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'\n{j+1}' )
        if os.access( testFolder, os.R_OK ):
            UFns = USFMFilenames( testFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, UFns )
            result = UFns.getAllFilenames(); vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nAll: {len(result)} files found" )
            result = UFns.getMaximumPossibleFilenameTuples(); vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nMaxPoss: {len(result)} books found" )
            if result: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  First book: {result[0]}, Last book: {result[-1]}" )
            result = UFns.getUnusedFilenames(); vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Unused: {len(result)} files" )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' doesn't exist on this computer." )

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

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of USFMFilenames.py
