#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-FileCopyrightText: © 2010 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
#
# InternalBible.py
#
# Module handling the internal representation of the overall Bible
#       and which in turn holds the Bible book objects
#       (and acts as an intermediary to them).
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating Bibles in our internal USFM-based 'lines' format.

InternalBible is the base class containing self.books which contains the Bible text.
    The BibleWriter class builds on this by adding export routines.
    The Bible class builds on that by adding metadata
        and understanding of divisions (e.g., Old Testament) and things like that.

The calling class needs to call this base class __init__ routine and also set:
    self.objectTypeString (e.g., 'USFM2' or 'USX')
    self.objectNameString (with a description of the type of Bible object, e.g., 'USFM Bible object')

It also needs to provide a "load" routine that sets any of the relevant fields:
    self.sourceFolder, self.sourceFilename, self.sourceFilepath, self.fileExtension
    self.name, self.givenName, self.shortName, self.abbreviation
    self.status, self.revision, self.version

If you have access to any metadata, that goes in self.suppliedMetadata dictionary
    and then call or supply applySuppliedMetadata
    to standardise and copy it to self.settingsDict.
self.suppliedMetadata is a dictionary containing the following possible entries (all dictionaries):
    'Project' for metadata supplied for the project
    'File' for metadata submitted in a separate text file (this is given priority)
    'SSF','PTX7','PTX8' for USFM/Paratext Bibles
    'OSIS', 'DBL', 'BCV' for other Bibles

The calling class then fills
    self.books by calling stashBook() which updates:
        self.BBBToNameDict, self.bookNameDict, self.combinedBookNameDict

Note that this software does write some files to
    BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH
        which is usually ~/BibleOrgSysData/BOSOutputFiles/

CHANGELOG:
    2024-01-24 add getContextVerseDataRange() function
    2025-02-13 Changed special characters in getVerseText() function and add includeNonCanonical parameter
    2026-05-09 Upgraded to bos_books_codes_py
    2026-10-12 Add complete native and mapped passage retrieval APIs.
    2026-12-29 Count the information that isn't kept when a Bible is loaded, and put a version number in saved Bibles
    2026-12-29 Show what our exports can't keep in the check results
    2026-12-29 Add getMetadata() which has the same record for every format
    2026-10-22 Add explicit partial-passage retrieval for reviewed absent counterparts.
    2026-12-28 Rename the ntFinished, etc. parameters of doExtensiveChecks() to ntFilled, etc. and add originalOrLiteral
"""
from __future__ import annotations # So we can use typing -> ClassName (before Python 3.10)
import os
import sys
import logging
from pathlib import Path
from collections import defaultdict
import re
import multiprocessing
import copy
import usfm_markers_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint, BOOKLIST_OT39, BOOKLIST_NT27
from bible_organisational_system import InternalBibleEntryList, InternalBibleEntry, WordTable
from BibleOrgSys.Internals.InternalBibleBook import BCV_VERSION, BOS_EXTRA_TYPES, BOS_EXTRA_MARKERS
from BibleOrgSys.Internals.CompanionFiles import loadHaiolaFiles
from BibleOrgSys.Internals.ExportNotKept import getExportsNotKeptLines
from BibleOrgSys.Internals.NotKept import takeNotKeptCounts, tidyDescription, sortNotKeptCounts, notKeptSummary
from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey
from BibleOrgSys.Reference.BibleVersification import BibleVersificationMixin
import bos_books_codes_py
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "InternalBible"
PROGRAM_NAME = "Internal Bible handler"
PROGRAM_VERSION = '1.03'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


JSON_INDENT = 0 # None gives smallest file (no newlines), then 0, 1, 2, ....


InternalBibleProperties = {} # Used for diagnostic reasons

# Files that don't have any information about the Bible itself (or that are read separately, i.e., the Paratext settings)
UNINFORMATIVE_FILE_EXTENSIONS = ('.css','.asc','.ttf','.otf','.woff','.woff2','.bak','.tmp','.log','.ext','.ssf')

NOT_KEPT_KEY = 'Information Not Kept Counts' # In the 'Loading' part of the check results
EXPORTS_NOT_KEPT_KEY = 'Information Not Kept Lines' # Under 'Exporting' in the check results


def checkSavedBibleVersion( version:int|None ) -> None:
    """
    Raises a ValueError if a saved Bible is from a later version of BOS that stores it differently.

    The first files that were saved don't have a version number.
    """
    if version is not None and version > BibleOrgSysGlobals.SAVED_BIBLE_VERSION:
        raise ValueError( f"This Bible was saved by a later version of BibleOrgSys (in format {version}, but this version can only load up to format {BibleOrgSysGlobals.SAVED_BIBLE_VERSION})" )
# end of InternalBible.checkSavedBibleVersion


_wordTables:dict[tuple[str,int,int],WordTable] = {} # They can be used by several Bibles, e.g., the OET Literal and Readers' Versions

class InternalBible(BibleVersificationMixin):
    """
    Class to define and manipulate InternalBibles.

    The BibleWriter class is based on this class.

    This class contains no load function -- that is expected to be supplied by the superclass.

    The superclass MUST also set:
        self.objectNameString = 'XYZ Bible object'
        self.objectTypeString = 'XYZ'
    """
    def __init__( self ) -> None:
        """
        Create the InternalBible object with empty variables.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "InternalBible.__init__()" )

        # Set up empty variables for the object
        #       some of which will be filled in later depending on what is known from the Bible type
        self.name = self.givenName = self.shortName = self.projectName = self.abbreviation = None
        self.sourceFolder = self.sourceFilename = self.sourceFilepath = self.fileExtension = None
        self.status = self.revision = self.version = self.encoding = None

        # Set up empty containers for the object
        self.books = {}
        self.availableBBBs = set() # Will eventually contain a set of the books codes which we know are in this particular Bible (even if the book is not loaded yet)
        self.givenBookList = [] # Only if we're given this (cf. deduced)
        self.suppliedMetadata = None
        self.settingsDict = {} # This is often filled from self.suppliedMetadata in applySuppliedMetadata()
        self.BBBToNameDict, self.bookNameDict, self.combinedBookNameDict, self.bookAbbrevDict = {}, {}, {}, {} # Used to store book name and abbreviations (pointing to the BBB codes)
        self.reverseDict, self.guesses = {}, '' # A program history
        self.preloadDone = self.loadedAllBooks = False
        self.triedLoadingBook, self.bookNeedsReloading = {}, {} # Dictionaries with BBB as key
        self.divisions = {}
        self.checkResultsDictionary = {}
        self.checkResultsDictionary['Priority Errors'] = [] # Put this one first in the ordered dictionary
        self.notKeptCounts = {} # Information in the source files that we couldn't store (but not from inside the books -- see getNotKeptCounts below)
        takeNotKeptCounts() # Throw away anything left over from some other file
    # end of InternalBible.__init__


    def __getstate__( self ) -> dict:
        """
        Includes a version number with any saved (pickled) Bible.
        """
        return { **self.__dict__, '_savedBibleVersion':BibleOrgSysGlobals.SAVED_BIBLE_VERSION }
    # end of InternalBible.__getstate__


    def __setstate__( self, state:dict ) -> None:
        """
        Raises a ValueError if the saved (pickled) Bible is from a later version of BOS that stores it differently.
        """
        checkSavedBibleVersion( state.get( '_savedBibleVersion' ) )
        self.__dict__.update( state )
        self.__dict__.pop( '_savedBibleVersion', None )
        self.__dict__.setdefault( 'notKeptCounts', {} ) # This is new since the first files were saved
    # end of InternalBible.__setstate__


    def __str__( self ) -> str:
        """
        This method returns the string representation of a Bible.

        @return: the name of a Bible object formatted as a string
        @rtype: string
        """
        # fnPrint( DEBUGGING_THIS_MODULE, "InternalBible.__str__()" )

        set1 = ( 'Title', 'Description', 'Version', 'Revision', ) # Ones to print at verbosityLevel > 1
        set2 = ( 'Status', 'Font', 'Copyright', 'Licence', ) # Ones to print at verbosityLevel > 2
        set3 = set1 + set2 + ( 'Name', 'Abbreviation' ) # Ones not to print at verbosityLevel > 3

        result = self.objectNameString
        indent = 2
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel>2: result += ' v' + PROGRAM_VERSION
        if self.name: result += ('\n' if result else '') + ' '*indent + f"Name: {self.name}"
        if self.abbreviation: result += ('\n' if result else '') + ' '*indent + f"Abbreviation: {self.abbreviation}"
        if self.sourceFolder: result += ('\n' if result else '') + ' '*indent + f"Source folder: {self.sourceFolder}"
        elif self.sourceFilepath: result += ('\n' if result else '') + ' '*indent + f"Source: {self.sourceFilepath}"
        if BibleOrgSysGlobals.verbosityLevel > 1:
            for fieldName in set1:
                fieldContents = self.getSetting( fieldName )
                if fieldContents:
                    result += ('\n' if result else '') + ' '*indent + f"{fieldName}: {fieldContents!r}"
            if 'uWencoded' in self.__dict__ and self.uWencoded:
                result += ('\n' if result else '') + ' '*indent + "Contains translation alignments: True"
        if BibleOrgSysGlobals.verbosityLevel > 2:
            for fieldName in ( 'Status', 'Font', 'Copyright', 'Licence', ):
                fieldContents = self.getSetting( fieldName )
                if fieldContents:
                    result += ('\n' if result else '') + ' '*indent + f"{fieldName}: {fieldContents!r}"
        if (BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE) and BibleOrgSysGlobals.verbosityLevel > 3 \
        and self.suppliedMetadata and self.objectTypeString not in ('PTX7','PTX8'): # There's too much potential Paratext metadata
            for metadataType in self.suppliedMetadata:
                for fieldName in self.suppliedMetadata[metadataType]:
                    if fieldName not in set3:
                        fieldContents = self.suppliedMetadata[metadataType][fieldName]
                        if fieldContents:
                            result += ('\n' if result else '') + '  '*indent + f"{fieldName}: {fieldContents!r}"
        #if self.revision: result += ('\n' if result else '') + ' '*indent + f"Revision: {self.revision}"
        #if self.version: result += ('\n' if result else '') + ' '*indent + f"Version: {self.version}"
        result += ('\n' if result else '') + ' '*indent + f"Number of{'' if self.loadedAllBooks else ' loaded'} books: {len(self.books)}{f' {self.getBookList()}' if 0<len(self.books)<7 else ''}"
        return result
    # end of InternalBible.__str__


    def __len__( self ) -> int:
        """
        This method returns the number of loaded books in the Bible.
        """
        if BibleOrgSysGlobals.debugFlag and not self.loadedAllBooks:
            logging.critical( "__len__ result is unreliable because all books not loaded!" )
        return len( self.books )
    # end of InternalBible.__len__


    def __contains__( self, BBB:BookCode ) -> bool:
        """
        This method checks whether the Bible (as loaded so far) contains the BBB book.

        Note that we also have a member self.availableBBBs which contains a set of all
            books which we know to be in this Bible even if not yet loaded.

        Returns True or False.
        """
        if BibleOrgSysGlobals.debugFlag: assert isinstance(BBB,str) and len(BBB)==3
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE and not self.loadedAllBooks:
            logging.critical( "__contains__ result is unreliable because all books not loaded!" )

        return BBB in self.books
    # end of InternalBible.__contains__


    def __getitem__( self, keyIndex ):
        """
        Given an index integer, return the book object (or raise an IndexError)
            Note that it returns the book object, not just the BBB.

        This function also accepts a BBB so you can use it to get a book from the Bible by BBB.

        If it's just the BBBs that you want, use self.books.keys() directly.
        """
        # fnPrint( DEBUGGING_THIS_MODULE, f"InternalBible.__getitem__( {keyIndex} )" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, list(self.books.items()) )
        if isinstance( keyIndex, int ):
            return list(self.books.items())[keyIndex][1] # element 0 is BBB, element 1 is the book object
        if isinstance( keyIndex, str ) and len(keyIndex)==3: # assume it's a BBB
            return self.books[keyIndex]
    # end of InternalBible.__getitem__


    def __iter__( self ):
        """
        Yields the next book object.

        NOTE: Most other functions return the BBB -- this returns the actual book object!

        If it's just the BBBs that you want, use self.books.keys() directly.
        """
        if BibleOrgSysGlobals.debugFlag and not self.loadedAllBooks:
            logging.critical( "__iter__ result is unreliable because all books not loaded!" )

        for BBB in self.books:
            yield self.books[BBB]
    # end of InternalBible.__iter__


    def discoverProperties( self ) -> None:
        """
        This is a diagnostic function which lists the properties of various types of internal Bibles.

        We need this to standardise all the different Bible types.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"InternalBible.discoverProperties() for {self.objectTypeString}" )
        InternalBibleProperties[self.objectTypeString] = {}

        for myPropertyName in self.__dict__:
            if myPropertyName in ( '__class__','__contains__','__delattr__','__dict__','__dir__','__doc__','__eq__',
                              '__format__','__ge__','__getattribute__','__getitem__','__gt__','__hash__','__init__',
                              '__iter__','__le__','__len__','__lt__','__module__','__ne__','__new__','__reduce__',
                              '__reduce_ex__','__repr__','__setattr__','__sizeof__','__str__','__subclasshook__',
                              '__weakref__' ):
                continue # ignore Python built-ins
            if myPropertyName in ( 'containsAnyOT39Books', 'containsAnyNT27Books', '_InternalBible__getNames',
                              'loadBookIfNecessary', 'reloadBook', 'doPostLoadProcessing', 'xxxunloadBooks',
                              'loadMetadataTextFile', 'getBookList', 'pickle', 'getAssumedBookName', 'getLongTOCName',
                              'getShortTOCName', 'getBooknameAbbreviation', 'stashBook', 'guessXRefBBB',
                              'getVersification', 'getAddedUnits', 'discover', '__aggregateDiscoveryResults',
                              'check', 'getCheckResults', 'makeErrorHTML', 'getNumVerses', 'getNumChapters', 'getContextVerseData',
                              'getVerseDataList', 'getVerseText', 'writeBOSBCVFiles' ):
                continue # ignore my own functions
            if myPropertyName in ( 'toAccordance', 'toBOSBCV', 'toBibleDoor', 'toDoor43', 'toDrupalBible', 'toESFM', 'toESword',
                              'toHTML5', 'toHaggaiXML', 'toMarkdown', 'toMySword', 'toODF', 'toOSISXML',
                              'toOnlineBible', 'toOpenSongXML', 'toPhotoBible', 'toPickleObject', 'toPseudoUSFM', 'toSwordModule',
                              'toSwordSearcher', 'toTeX', 'toText', 'toUSFM', 'toUSFXXML', 'toUSJ', 'toUSXXML', 'toYET',
                              'toZefaniaXML', 'totheWord', 'doAllExports', 'doExportHelper',
                              '_BibleWriter__adjustControlDict', '_BibleWriter__setupWriter',
                              'doneSetupGeneric', ):
                continue # ignore BibleWriter functions

            myProperty = getattr( self, myPropertyName )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, type(myProperty), type(myProperty).__name__, myProperty.__class__ )
            if myProperty is None or isinstance( myProperty, str ) or isinstance( myProperty, int ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, myPropertyName, '=', myProperty )
                InternalBibleProperties[self.objectTypeString][myPropertyName] = myProperty
            else: # not any of the above simple types
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, myPropertyName, 'is', type(myProperty).__name__ )
                InternalBibleProperties[self.objectTypeString][myPropertyName] = type(myProperty).__name__

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, InternalBibleProperties )
    #end of InternalBible.discoverProperties


    def containsAnyOT39Books( self ) -> bool:
        """
        Returns True if any of the 39 common OT books are present.
        """
        if BibleOrgSysGlobals.debugFlag and not self.loadedAllBooks:
            logging.critical( "containsAnyOT39Books result is unreliable because all books not loaded!" )
        for BBB in BOOKLIST_OT39:
            if BBB in self: return True
        return False
    #end of InternalBible.containsAnyOT39Books


    def containsAnyNT27Books( self ) -> bool:
        """
        Returns True if any of the 27 common NT books are present.
        """
        if BibleOrgSysGlobals.debugFlag and not self.loadedAllBooks:
            logging.critical( "containsAnyNT27Books result is unreliable because all books not loaded!" )
        for BBB in BOOKLIST_NT27:
            if BBB in self: return True
        return False
    #end of InternalBible.containsAnyNT27Books


    def __getNames( self ) -> None:
        """
        Try to improve our names from supplied metadata in self.settingsDict.

        This method should be called once all books are loaded.
        May be called again if external metadata is also loaded.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "InternalBible.__getNames()" )
        if not self.abbreviation and 'WorkAbbreviation' in self.settingsDict: self.abbreviation = self.settingsDict['WorkAbbreviation']
        if not self.name and self.givenName: self.name = self.givenName
        if not self.name and 'FullName' in self.settingsDict: self.name = self.settingsDict['FullName']
        if not self.shortName and 'ShortName' in self.settingsDict: self.shortName = self.settingsDict['ShortName']
        if not self.shortName and 'Name' in self.settingsDict: self.shortName = self.settingsDict['Name']
        self.projectName = self.name if self.name else 'Unknown'

        if self.settingsDict: # we have metadata loaded
            for BBB in self.books:
                for fieldName in self.settingsDict:
                    if fieldName.startswith( BBB ):
                        self.books[BBB].getAssumedBookNames() # don't need the returned result
                        break
    # end of InternalBible.__getNames


    def getWordTable( self, filename:str ) -> WordTable|None:
        """
        Returns the word table that ESFM word numbers refer to, or None if there's no such file in the source folder(s).

        The table isn't loaded until something is needed from it, and then it stays in memory
            (even if this Bible doesn't, because the next Bible might use the same one).
        """
        if os.path.basename( filename ) != filename: return None # We only look in the source folders
        for folder in ( self.sourceFolder, getattr( self, 'OTsourceFolder', None ), getattr( self, 'NTsourceFolder', None ) ):
            if not folder or str(folder).startswith( 'https://' ): continue
            filepath = os.path.join( folder, filename )
            try: status = os.stat( filepath )
            except OSError: continue
            key = (os.path.abspath( filepath ), status.st_mtime_ns, status.st_size)
            if key not in _wordTables:
                for oldKey in [oldKey for oldKey in _wordTables if oldKey[0] == key[0]]: del _wordTables[oldKey] # The file has changed
                _wordTables[key] = WordTable( filepath )
            return _wordTables[key]
        return None
    # end of InternalBible.getWordTable


    def getAName( self, abbrevFirst:bool=False ) -> str:
        """
        Try to find a name to identify this internal Bible.

        Returns a string or None.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"InternalBible.getAName( abbrevFirst={abbrevFirst} )" )

        if abbrevFirst and self.abbreviation: return self.abbreviation

        if self.name: return self.name
        if self.givenName: return self.givenName
        if self.shortName: return self.shortName
        if self.projectName and self.projectName != 'Unknown': return self.projectName
        if self.abbreviation: return self.abbreviation
        if self.sourceFilename: return self.sourceFilename
        if self.sourceFolder:
            return os.path.basename( str(self.sourceFolder)[:-1] if str(self.sourceFolder)[-1] in ('\\','/')
                                                                                else str(self.sourceFolder) )
        return self.objectTypeString
    # end of InternalBible.getAName


    def loadBookIfNecessary( self, BBB:BookCode ) -> None:
        """
        Checks to see if a requested book has already been loaded
            or already failed at loading.
        If not, tries to load the book.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"InternalBible.loadBookIfNecessary( {BBB} )" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"b {self.books} tlb {self.triedLoadingBook}" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"bnr {self.bookNeedsReloading}" )

        if (BBB not in self.books and BBB not in self.triedLoadingBook) \
        or (BBB in self.bookNeedsReloading and self.bookNeedsReloading[BBB]):
            try: self.loadBook( BBB ) # Some types of Bibles have this function (so an entire Bible doesn't have to be loaded at startup)
            except AttributeError: # Could be that our Bible doesn't have the ability to load individual books
                errorClass, exceptionInstance, traceback = sys.exc_info()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'{errorClass!r}  {exceptionInstance!r}  {traceback!r}' )
                if "object has no attribute 'loadBook'" in str(exceptionInstance):
                    logging.info( f"No 'loadBook()' function to load individual {BBB} Bible book for {self.getAName( abbrevFirst=True )}" ) # Ignore errors
                else: # it's some other attribute error in the loadBook function
                    raise
            except KeyError:
                errorClass, exceptionInstance, traceback = sys.exc_info()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'loadBookIfNecessary {errorClass!r}  {exceptionInstance!r}  {traceback!r}' )
                # TODO: Fix the text in the following line
                if "object has no attribute 'loadBook'" in str(exceptionInstance):
                    logging.critical( f"No individual {BBB} Bible book available for {self.getAName( abbrevFirst=True )}" ) # Ignore errors
                else: # it's some other key error in the loadBook function
                    raise
            except FileNotFoundError: logging.critical( f"Unable to find and load individual {BBB} Bible book for {self.getAName( abbrevFirst=True )}" ) # Ignore errors
            self.triedLoadingBook[BBB] = True
            self.bookNeedsReloading[BBB] = False
        else: # didn't try loading the book
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"loadBookIfNecessary NOLOAD: {BBB} in_self.books={BBB in self.books} triedLoadingBook={BBB in self.triedLoadingBook} bookNeedsReloading={BBB in self.bookNeedsReloading} {self.bookNeedsReloading[BBB] if BBB in self.bookNeedsReloading else 'NONE'}" )
    # end of InternalBible.loadBookIfNecessary


    def reloadBook( self, BBB:BookCode ) -> None:
        """
        Tries to load or reload a book (perhaps because we changed it on disk).
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"InternalBible.reloadBook( {BBB} )" )

        #if BBB not in self.books and BBB not in self.triedLoadingBook:
        try: self.loadBook( BBB ) # Some types of Bibles have this function (so an entire Bible doesn't have to be loaded at startup)
        except AttributeError: logging.info( f"No function to load individual Bible book: {BBB}" ) # Ignore errors
        except FileNotFoundError: logging.info( f"Unable to find and load individual Bible book: {BBB}" ) # Ignore errors
        self.triedLoadingBook[BBB] = True
        self.bookNeedsReloading[BBB] = False

        self.reProcessBook( BBB )
    # end of InternalBible.reloadBook


    def reProcessBook( self, BBB:BookCode ) -> None:
        """
        Tries to re-index a loaded book.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"InternalBible.reProcessBook( {BBB} )" )
        if BibleOrgSysGlobals.debugFlag:
            assert BBB in self.books

        #try: del self.discoveryResults # These are now out-of-date
        #except KeyError:
            #if BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "reloadBook has no discoveryResults to delete" )

        if 'discoveryResults' in self.__dict__: # need to update them
            # Need to double-check that this doesn't cause any double-ups …XXXXXXXXXXXXXXXXXXXXXX
            self.discoveryResults[BBB] = self.books[BBB]._discover()
            self.__aggregateDiscoveryResults()
    # end of InternalBible.reProcessBook


    def doPostLoadProcessing( self ) -> None:
        """
        This method should be called once all books are loaded to do critical book-keeping.

        Doesn't do a "discover" yet, in case it's not really required yet,
            coz discover() is quite time-consuming.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "InternalBible.doPostLoadProcessing()" )

        self.loadedAllBooks = True

        self.collectNotKeptCounts() # Whatever was counted after the last book finished
        if (summary := self.getNotKeptSummary( maxDescriptions=20 )):
            logging.info( f"{self.getAName( abbrevFirst=True )}: {summary}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  {summary}" )

        # Try to improve our names (may also be called from loadMetadataTextFile)
        self.__getNames()

        # Discover what we've got loaded so we don't have to worry about doing it later
        #self.discover() # Removed from here coz it's quite time consuming if we don't really need it yet

        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
            self.discoverProperties()
    # end of InternalBible.doPostLoadProcessing


    #def xxxunloadBooks( self ):
        #"""
        #Called to unload books, usually coz one or more of them has been edited.
        #"""
        #if BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "unloadBooks()…" )
        #self.books = {}
        #self.BBBToNameDict, self.bookNameDict, self.combinedBookNameDict, self.bookAbbrevDict = {}, {}, {}, {} # Used to store book name and abbreviations (pointing to the BBB codes)
        #self.reverseDict, self.guesses = {}, '' # A program history
        #self.loadedAllBooks, self.triedLoadingBook = False, {}
        #self.divisions = {}
        #self.checkResultsDictionary = {}
        #self.checkResultsDictionary['Priority Errors'] = [] # Put this one first in the ordered dictionary

        #try: del self.discoveryResults # These are now irrelevant
        #except KeyError:
            #if BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "unloadBooks has no discoveryResults to delete" )
    ## end of InternalBible.unloadBooks


    def loadMetadataTextFile( self, mdFilepath ) -> None:
        """
        Load the fields from the given metadata text file into self.suppliedMetadata['File']
            and then copy them into self.settingsDict.

        See https://Freely-Given.org/Software/BibleDropBox/Metadata.html for
            a description of the format and the typical, allowed fields.
        """
        def saveMetadataField( fieldName, contents ) -> None:
            """
            Save an entry in the settings dictionary
                but check for duplicates first.
            """
            if fieldName in self.suppliedMetadata['File']: # We have a duplicate
                logging.warning(f"About to replace {fieldName!r}={self.suppliedMetadata['File'][fieldName]!r} from supplied metadata file with {contents!r}" )
            else: # Also check for "duplicates" with a different case
                ucFieldName = fieldName.upper()
                for key in self.suppliedMetadata['File']:
                    ucKey = key.upper()
                    if ucKey == ucFieldName:
                        logging.warning(f"About to add {fieldName!r} from supplied metadata file even though already have {key!r}" )
                        break
            self.suppliedMetadata['File'][fieldName] = BibleOrgSysGlobals.makeSafeString( contents )
        # end of loadMetadataTextFile.saveMetadataField

        # Main code for loadMetadataTextFile()
        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        elif 'File' in self.suppliedMetadata:
            logging.critical( "loadMetadataTextFile: Already have 'File' metadata loaded—will be overridden!" )

        # Loads the metadata into self.suppliedMetadata
        logging.info( "Loading supplied project metadata…" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Loading supplied project metadata…" )
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, "Old metadata settings", len(self.suppliedMetadata), self.suppliedMetadata )
        self.suppliedMetadata['File'] = {}
        lineCount, continuedFlag = 0, False
        with open( mdFilepath, 'rt', encoding='utf-8' ) as mdFile:
            for line in mdFile:
                while line and line[-1] in '\n\r': line=line[:-1] # Remove trailing newline characters (Linux or Windows)
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"MD line: {line!r}" )
                if not line: continue # Just discard additional blank lines
                lineCount += 1
                if line[0] == '#': continue # Just discard comment lines
                if not continuedFlag:
                    if '=' not in line:
                        logging.warning( f"loadMetadataTextFile: Missing equals sign from metadata line (ignored): {line!r}" )
                    else: # Seems like a field=something type line
                        if line.count( '=' ) > 1 and '://' not in line: # Links often have equal signs in them
                            logging.warning( f"loadMetadataTextFile: Surprised to find multiple equal signs in line: {line!r}" )
                        bits = line.split( '=', 1 )
                        assert len(bits) == 2
                        fieldName = bits[0]
                        fieldContents = bits[1]
                        if fieldContents.endswith( '\\' ):
                            continuedFlag = True
                            fieldContents = fieldContents[:-1] # Remove the continuation character
                        else:
                            if not fieldContents:
                                logging.warning( f"Metadata line has a blank entry for {fieldName!r}" )
                            saveMetadataField( fieldName, fieldContents )
                else: # continuedFlag
                    if line.endswith( '\\' ): line = line[:-1] # Remove the continuation character
                    else: continuedFlag = False
                    fieldContents += line
                    if not continuedFlag:
                        if not fieldContents: logging.warning( f"loadMetadataTextFile: Metadata lines result in a blank entry for {fieldName!r}" )
                        saveMetadataField( fieldName, fieldContents )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  {lineCount} non-blank lines read from uploaded metadata file" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "New metadata settings", len(self.suppliedMetadata), self.suppliedMetadata )

        # Now move the information into our settingsDict
        self.applySuppliedMetadata( 'File' )

        # Try to improve our names (also called earlier from doPostLoadProcessing)
        self.__getNames()
    # end of InternalBible.loadMetadataTextFile


    def applySuppliedMetadata( self, applyMetadataType ) -> None:
        """
        Using the dictionary at self.suppliedMetadata[applyMetadataType],
            load the fields into self.settingsDict
            and try to standardise it at the same time.

        Note that this function also takes 'SSF' as a special case
            since it's a commonly used subset of self.suppliedMetadata['PTXn'].

        Note that some importers might prefer to supply their own function instead.
            (DBL Bible does this.)

        Standard settings values include:
            Abbreviation
            FullName, Workname, Name, ProjectName
            ShortName
            Language, ISOLanguageCode
            Copyright, Rights
            Creator, Publisher
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"applySuppliedMetadata( {applyMetadataType} )" )
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel>2:
            assert applyMetadataType in ( 'Project','File', 'SSF', 'PTX7','PTX8', 'OSIS', 'uW',
                                         'e-Sword-Bible','e-Sword-Commentary', 'MySword','MyBible','Sword',
                                         'BCV','Online','theWord','Unbound','VerseView','Forge4SS','VPL','EasyWorship' )

        if not self.suppliedMetadata: # How/Why can this happen?
            logging.warning( f"No {applyMetadataType} metadata supplied to applySuppliedMetadata() function" )
            if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag:
                assert False, "We want to stop here" # No self.suppliedMetadata supplied to applySuppliedMetadata()
            return

        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE and BibleOrgSysGlobals.verbosityLevel > 2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Supplied {applyMetadataType} metadata ({len(self.suppliedMetadata[applyMetadataType])}):" )
            for key,value in sorted( self.suppliedMetadata[applyMetadataType].items() ):
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {key} = {value!r}" )

        if applyMetadataType in ( 'File', 'BCV','Online','theWord','Unbound','VerseView','Forge4SS','VPL','EasyWorship' ):
            # These types copy ALL the data across, but through a name-changing dictionary if necessary
            # The dictionary entries map from the left-hand type to the right-hand type
            nameChangeDict = {}
            nameChangeDict['File'] = {} # This is metadata submitted by the user in a separate text file
            nameChangeDict['BCV'] = {}
            nameChangeDict['EasyWorship'] = {} # Language, Version, WorkName
            nameChangeDict['Online'] = { 'LongName':'FullName' }
            nameChangeDict['theWord'] = { 'description':'FullName', 'short.title':'ShortName' }
            nameChangeDict['Unbound'] = { 'name':'FullName', 'filetype':'Filetype', 'copyright':'Copyright', 'abbreviation':'Abbreviation', 'language':'Language', 'note':'Note', 'columns':'Columns' }
            nameChangeDict['VerseView'] = { 'Title':'FullName' }
            nameChangeDict['Forge4SS'] = { 'TITLE':'FullName', 'ABBREVIATION':'Abbreviation', 'AUTHORDETAIL':'AuthorDetailHTML' }
            nameChangeDict['VPL'] = { 'TITLE':'FullName', 'ABBREVIATION':'Abbreviation', } # Not sure if these two are needed here???
            if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel>3:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"applySuppliedMetadata is processing {len(self.suppliedMetadata[applyMetadataType])} {applyMetadataType!r} metadata items" )
            for oldKey,value in self.suppliedMetadata[applyMetadataType].items():
                if not value: # We don't expect blank metadata values
                    logging.warning( f"Why did we get a blank {applyMetadataType} {oldKey!r} metadata key?" )
                newKey = nameChangeDict[applyMetadataType][oldKey] if oldKey in nameChangeDict[applyMetadataType] else oldKey
                if newKey in self.settingsDict: # We have a duplicate
                    logging.warning(f"About to replace {newKey}={self.settingsDict[newKey]!r} from {applyMetadataType} metadata file with {value!r}" )
                else: # Also check for "duplicates" with a different case
                    ucNewKey = newKey.upper()
                    for key in self.settingsDict:
                        ucKey = key.upper()
                        if ucKey == ucNewKey:
                            logging.warning(f"About to copy {applyMetadataType!r} from {newKey} metadata file even though already have {key!r}" )
                            break
                self.settingsDict[newKey] = value

        elif applyMetadataType == 'Project':
            # This is user-submitted project metadata -- available fields include:
            #   ContactName, EmailAddress, Goals, Permission, ProjectCode, ProjectName,
            #   SubmittedBibleFileInfo, SubmittedMetadataFileInfo,
            #   WantODFs, WantPDFs, WantPhotoBible
            wantedDict = { 'ProjectName':'ProjectName', }
            if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel>3:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"applySuppliedMetadata is processing {len(self.suppliedMetadata[applyMetadataType])} {applyMetadataType!r} metadata items" )
            for oldKey,value in self.suppliedMetadata[applyMetadataType].items():
                if oldKey in wantedDict: #  Only copy wanted entries
                    if not value: # We don't expect blank metadata values
                        logging.warning( f"Why did we get a blank {applyMetadataType} {oldKey!r} metadata key?" )
                    newKey = wantedDict[oldKey]
                    if newKey in self.settingsDict: # We have a duplicate
                        logging.warning(f"About to replace {newKey}={self.settingsDict[newKey]!r} from {applyMetadataType} metadata file with {value!r}" )
                    else: # Also check for "duplicates" with a different case
                        ucNewKey = newKey.upper()
                        for key in self.settingsDict:
                            ucKey = key.upper()
                            if ucKey == ucNewKey:
                                logging.warning(f"About to copy {newKey}={value!r} from {applyMetadataType} metadata file even though already have {key!r} (different case)={self.settingsDict[key]!r}" )
                                break
                    self.settingsDict[newKey] = value

# NOTE: Some of these could be spread out into individual modules, e.g., the DBL and SB examples ???
#           Either that, or bring the DBL and SB ones into here
        elif applyMetadataType == 'SSF':
            # This is a special case (coz it's inside the PTX7 metadata)
            wantedDict = { 'Copyright':'Copyright', 'FullName':'WorkName', 'LanguageIsoCode':'ISOLanguageCode' }
            if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel>3:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"applySuppliedMetadata is processing {len(self.suppliedMetadata['PTX7']['SSF'])} {applyMetadataType!r} metadata items" )
            for oldKey,value in self.suppliedMetadata['PTX7']['SSF'].items():
                if value and oldKey in wantedDict: # Only copy wanted, non-blank entries
                    newKey = wantedDict[oldKey]
                    if newKey in self.settingsDict: # We have a duplicate
                        logging.warning(f"About to replace {newKey}={self.settingsDict[newKey]!r} from {applyMetadataType} metadata file with {value!r}" )
                    else: # Also check for "duplicates" with a different case
                        ucNewKey = newKey.upper()
                        for key in self.settingsDict:
                            ucKey = key.upper()
                            if ucKey == ucNewKey:
                                logging.warning(f"About to copy {newKey}={value!r} from {applyMetadataType} metadata file even though already have {key!r} (different case)={self.settingsDict[key]!r}" )
                                break
                    self.settingsDict[newKey] = value
            # Determine our encoding while we're at it
            if 'Encoding' in self.suppliedMetadata['PTX7']['SSF']: # See if the SSF file gives some help to us
                ssfEncoding = self.suppliedMetadata['PTX7']['SSF']['Encoding']
                if ssfEncoding == '65001': adjSSFencoding = 'utf-8'
                else:
                    if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"__init__: File encoding in SSF is set to {ssfEncoding!r}" )
                    if ssfEncoding.isdigit():
                        adjSSFencoding = 'cp' + ssfEncoding
                        if BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.verbosityLevel > 2:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"__init__: Adjusted to {adjSSFencoding!r} file encoding" )
                    else:
                        logging.critical( f"__init__: Unsure how to handle {ssfEncoding!r} file encoding" )
                        adjSSFencoding = ssfEncoding
                if self.encoding is None:
                    self.encoding = adjSSFencoding
                    if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 2:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"__init__: Switched to {self.encoding!r} file encoding" )
                elif self.encoding == adjSSFencoding:
                    if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 2:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"__init__: Confirmed {self.encoding!r} file encoding" )
                else: # we have a conflict of encodings for some reason !
                    logging.critical( f"__init__: We were already set to  {self.encoding!r} file encoding" )
                    self.encoding = adjSSFencoding
                    logging.critical( f"__init__: Switched now to  {self.encoding!r} file encoding" )

        elif applyMetadataType == 'PTX8':
            # This is a special case (coz it's inside 'Settings' inside the PTX8 metadata)
            wantedDict = { 'Copyright':'Copyright', 'FullName':'WorkName', 'LanguageIsoCode':'ISOLanguageCode', }
            if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel>3:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"applySuppliedMetadata is processing {len(self.suppliedMetadata['PTX8']['Settings'])} {applyMetadataType!r} metadata items" )
            for oldKey,value in self.suppliedMetadata['PTX8']['Settings'].items():
                if value and oldKey in wantedDict: # Only copy wanted, non-blank entries
                    newKey = wantedDict[oldKey]
                    if newKey in self.settingsDict: # We have a duplicate
                        logging.warning(f"About to replace {newKey}={self.settingsDict[newKey]!r} from {applyMetadataType} metadata file with {value!r}" )
                    else: # Also check for "duplicates" with a different case
                        ucNewKey = newKey.upper()
                        for key in self.settingsDict:
                            ucKey = key.upper()
                            if ucKey == ucNewKey:
                                logging.warning(f"About to copy {newKey}={value!r} from {applyMetadataType} metadata file even though already have {key!r} (different case)={self.settingsDict[key]!r}" )
                                break
                    self.settingsDict[newKey] = value
            # Determine our encoding while we're at it
            if 'Encoding' in self.suppliedMetadata['PTX8']['Settings']: # See if the settings file gives some help to us
                settingsEncoding = self.suppliedMetadata['PTX8']['Settings']['Encoding']
                if settingsEncoding == '65001': adjSettingsEncoding = 'utf-8'
                else:
                    if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"__init__: File encoding in settings is set to {settingsEncoding!r}" )
                    if settingsEncoding.isdigit():
                        adjSettingsEncoding = 'cp' + settingsEncoding
                        if BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.verbosityLevel > 2:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"__init__: Adjusted to {adjSettingsEncoding!r} file encoding" )
                    else:
                        logging.critical( f"__init__: Unsure how to handle {settingsEncoding!r} file encoding" )
                        adjSettingsEncoding = settingsEncoding
                if self.encoding is None:
                    self.encoding = adjSettingsEncoding
                    if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 2:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"__init__: Switched to {self.encoding!r} file encoding" )
                elif self.encoding == adjSettingsEncoding:
                    if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 2:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"__init__: Confirmed {self.encoding!r} file encoding" )
                else: # we have a conflict of encodings for some reason !
                    logging.critical( f"__init__: We were already set to  {self.encoding!r} file encoding" )
                    self.encoding = adjSettingsEncoding
                    logging.critical( f"__init__: Switched now to  {self.encoding!r} file encoding" )

        elif applyMetadataType == 'uW':
            # This is a special case (coz it's inside 'Manifest' inside the uW metadata)
            if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel>3:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"applySuppliedMetadata is processing {len(self.suppliedMetadata['uW']['Manifest'])} {applyMetadataType!r} metadata items" )
                assert len(self.suppliedMetadata['uW']['Manifest']) >= 3
                assert 'dublin_core' in self.suppliedMetadata['uW']['Manifest']
                assert 'checking' in self.suppliedMetadata['uW']['Manifest']
                assert 'projects' in self.suppliedMetadata['uW']['Manifest']
                assert isinstance( self.suppliedMetadata['uW']['Manifest']['dublin_core'], dict )
                assert isinstance( self.suppliedMetadata['uW']['Manifest']['checking'], dict )
                assert isinstance( self.suppliedMetadata['uW']['Manifest']['projects'], list )
            manifestDict = self.suppliedMetadata['uW']['Manifest']
            dublinCoreDict = manifestDict['dublin_core']
            projectsList = manifestDict['projects']
            # Where exactly should we be putting this stuff ???
            self.settingsDict['FullName'] = self.Workname = self.Name= self.ProjectName = dublinCoreDict['title']
            self.settingsDict['Abbreviation'] = dublinCoreDict['identifier'].upper()
            self.settingsDict['Creator'] = dublinCoreDict['creator']
            self.settingsDict['Rights'] = dublinCoreDict['rights']
            self.settingsDict['Language'] = dublinCoreDict['language']['title']
            self.settingsDict['ISOLanguageCode'] = dublinCoreDict['language']['identifier']
            self.settingsDict['Publisher'] = dublinCoreDict['publisher']
            self.encoding = 'utf-8'
            self.possibleFilenameDict = {}
            #dPrint( 'Info', DEBUGGING_THIS_MODULE, "projectsList", len(projectsList), projectsList )
            for bookDict in projectsList:
                #dPrint( 'Info', DEBUGGING_THIS_MODULE, "bookDict", len(bookDict), bookDict )
                USFMBookCode = bookDict['identifier']
                if USFMBookCode == 'obs':
                    BBB = 'OBS' # Special case
                    contentPath = bookDict['path']
                    assert contentPath == './content' # No need to save this here
                else:
                    try: BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode )
                    except KeyError:
                        print( f"applySuppliedMetadata for 'uW' {self.Workname} failed with {USFMBookCode=}")
                        BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode.title() )
                    filename = bookDict['path']
                    if filename.startswith( './' ): filename = filename[2:]
                    self.possibleFilenameDict[BBB] = filename
                self.givenBookList.append( BBB )
                self.availableBBBs.add( BBB )

        elif applyMetadataType == 'OSIS':
            # Available fields include: Version, Creator, Contributor, Subject, Format, Type, Identifier, Source,
            #                           Publisher, Scope, Coverage, RefSystem, Language, Rights
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here3450", self.suppliedMetadata )
            wantedDict = { 'Rights':'Rights', }
            if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel>3:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"applySuppliedMetadata is processing {len(self.suppliedMetadata[applyMetadataType])} {applyMetadataType!r} metadata items" )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here3452", self.suppliedMetadata[applyMetadataType] )
            for oldKey,value in self.suppliedMetadata[applyMetadataType].items():
                if oldKey in wantedDict: #  Only copy wanted entries
                    if BibleOrgSysGlobals.debugFlag: assert value
                    newKey = wantedDict[oldKey]
                    if newKey in self.settingsDict: # We have a duplicate
                        logging.warning(f"About to replace {newKey}={self.settingsDict[newKey]!r} from {applyMetadataType} metadata file with {value!r}" )
                    else: # Also check for "duplicates" with a different case
                        ucNewKey = newKey.upper()
                        for key in self.settingsDict:
                            ucKey = key.upper()
                            if ucKey == ucNewKey:
                                logging.warning(f"About to copy {newKey}={value!r} from {applyMetadataType} metadata file even though already have {key!r} (different case)={self.settingsDict[key]!r}" )
                                break
                    self.settingsDict[newKey] = value

        elif applyMetadataType == 'MyBible':
            # Available fields include: Version, Creator, Contributor, Subject, Format, Type, Identifier, Source,
            #                           Publisher, Scope, Coverage, RefSystem, Language, Rights
            wantedDict = { 'language':'Language', 'description':'FullName', 'detailed_info':'Description' }
            if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel>3:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"applySuppliedMetadata is processing {len(self.suppliedMetadata[applyMetadataType])} {applyMetadataType!r} metadata items" )
            for oldKey,value in self.suppliedMetadata[applyMetadataType].items():
                if oldKey in wantedDict: #  Only copy wanted entries
                    if BibleOrgSysGlobals.debugFlag: assert value
                    newKey = wantedDict[oldKey]
                    if newKey in self.settingsDict: # We have a duplicate
                        logging.warning(f"About to replace {newKey}={self.settingsDict[newKey]!r} from {applyMetadataType} metadata file with {value!r}" )
                    else: # Also check for "duplicates" with a different case
                        ucNewKey = newKey.upper()
                        for key in self.settingsDict:
                            ucKey = key.upper()
                            if ucKey == ucNewKey:
                                logging.warning(f"About to copy {newKey}={value!r} from {applyMetadataType} metadata file even though already have {key!r} (different case)={self.settingsDict[key]!r}" )
                                break
                    self.settingsDict[newKey] = value
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.settingsDict ); assert False, "We want to stop here"

        elif applyMetadataType in ( 'e-Sword-Bible', 'e-Sword-Commentary', 'MySword' ):
            # Available fields include: Abbreviation, Apocrypha, Comments, Description, Font, NT, OT,
            #                           RightToLeft, Strong, Version
            wantedDict = { 'Abbreviation':'Abbreviation', 'Description':'Description', }
            if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel>3:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"applySuppliedMetadata is processing {len(self.suppliedMetadata[applyMetadataType])} {applyMetadataType!r} metadata items" )
            for oldKey,value in self.suppliedMetadata[applyMetadataType].items():
                if oldKey in wantedDict: #  Only copy wanted entries
                    if not value: # We don't expect blank metadata values
                        logging.warning( f"Why did we get a blank {applyMetadataType} {oldKey!r} metadata key?" )
                    newKey = wantedDict[oldKey]
                    if newKey in self.settingsDict: # We have a duplicate
                        logging.warning(f"About to replace {newKey}={self.settingsDict[newKey]!r} from {applyMetadataType} metadata file with {value!r}" )
                    else: # Also check for "duplicates" with a different case
                        ucNewKey = newKey.upper()
                        for key in self.settingsDict:
                            ucKey = key.upper()
                            if ucKey == ucNewKey:
                                logging.warning(f"About to copy {newKey}={value!r} from {applyMetadataType} metadata file even though already have {key!r} (different case)={self.settingsDict[key]!r}" )
                                break
                    self.settingsDict[newKey] = value

        elif applyMetadataType == 'Sword': # These come from the .conf file (which has lots of other fields as well)
            for oldKey,newKey in ( ('Description','FullName'), ('Name','Abbreviation'), ('Lang','ISOLanguageCode'), ('Version','Version') ):
                value = self.suppliedMetadata['Sword'].get( oldKey )
                if isinstance( value, str ) and value.strip(): self.settingsDict[newKey] = ' '.join( value.split() )

        else:
            logging.critical( f"Unknown {applyMetadataType!r} metadata type given to applySuppliedMetadata" )
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

        self._applyVersificationMetadata(applyMetadataType)

        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE and BibleOrgSysGlobals.verbosityLevel>3:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Updated settings dict ({len(self.settingsDict)}):" )
            for key,value in sorted( self.settingsDict.items() ):
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {key} = {value!r}" )

        # Ensure that self.name and self.abbreviation are set
        for fieldName in ('FullName','WorkName','Name','ProjectName',):
            if fieldName in self.settingsDict: self.name = self.settingsDict[fieldName]; break
        if not self.name: self.name = self.givenName
        if self.sourceFilename and not self.name: self.name = os.path.basename( self.sourceFilename )
        if self.sourceFolder and not self.name: self.name = os.path.basename( str(self.sourceFolder)[:-1] ) # Remove the final slash
        if not self.name: self.name = self.objectTypeString + ' Bible'

        if not self.abbreviation: self.abbreviation = self.getSetting( 'Abbreviation' )
    # end of InternalBible.applySuppliedMetadata


    def getSetting( self, settingName:str ):
        """
        Given a setting name, tries to find a value for that setting.

        First it looks in self.settingsDict
            then in self.suppliedMetadata['File']
            then in self.suppliedMetadata[…].

        Returns None if nothing found.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"getSetting( {settingName} )" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSettingsDict:", self.settingsDict )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSupplied Metadata:", self.suppliedMetadata )

        if self.settingsDict:
            try: return self.settingsDict[settingName]
            except KeyError: pass
        if self.suppliedMetadata:
            try: return self.suppliedMetadata['File'][settingName]
            except KeyError: pass
            for metadataType in self.suppliedMetadata:
                if metadataType == 'OSISOtherWorks': continue # These are dictionaries about other works, e.g., 'Strong' for a lexicon
                if settingName in self.suppliedMetadata[metadataType]:
                    return self.suppliedMetadata[metadataType][settingName]
    # end of InternalBible.getSetting


    def getMetadata( self ) -> BibleMetadata:
        """
        Returns a record of what we know about this Bible, e.g., names, languages, rights, contributors, and dates.

        It's the same for every format, and each value has an origin that says where it came from, e.g.,
            bible.getMetadata().name
            bible.getMetadata().getContributors( 'publisher' )
        See Internals/BibleMetadata.py for the details.

        It's made each time from self.suppliedMetadata, etc. (which aren't changed).
        """
        from BibleOrgSys.Internals.BibleMetadata import makeBibleMetadata
        return makeBibleMetadata( self )
    # end of InternalBible.getMetadata


    def getExportSetting( self, settingName:str ) -> str:
        """
        Returns the value of a setting for an exporter (or an empty string), e.g., 'Language', 'RightToLeft', or 'Copyright'.

        Uses the setting with exactly that name if there is one,
            else finds it in our standard metadata record,
                e.g., a CopyrightNotice and/or a Licence for 'Copyright', and the letters in the text for 'RightToLeft'.
        """
        value = self.getSetting( settingName )
        if value is not None and str( value ).strip(): return str( value ).strip()
        return self.getMetadata().getSetting( settingName )
    # end of InternalBible.getExportSetting


    def getAssumedBookName( self, BBB:BookCode ):
        """
        Gets the assumed book name for the given book reference code.

        The assumedBookName defaults to the long book name from \toc1 field.
        """
        if BibleOrgSysGlobals.debugFlag: assert bos_books_codes_py.is_valid_bos_book_code( BBB )
        #if BBB in self.BBBToNameDict: return self.BBBToNameDict[BBB] # What was this ???
        try: return self.books[BBB].assumedBookName
        except (KeyError, AttributeError): return None
    # end of InternalBible.getAssumedBookName


    def getLongTOCName( self, BBB:BookCode ):
        """
        Gets the long table of contents book name for the given book reference code.
        """
        if BibleOrgSysGlobals.debugFlag: assert bos_books_codes_py.is_valid_bos_book_code( BBB )
        try: return self.books[BBB].longTOCName
        except (KeyError, AttributeError): return None
    # end of InternalBible.getLongTOCName


    def getShortTOCName( self, BBB:BookCode ):
        """Gets the short table of contents book name for the given book reference code."""
        if BibleOrgSysGlobals.debugFlag: assert bos_books_codes_py.is_valid_bos_book_code( BBB )
        try: return self.books[BBB].shortTOCName
        except (KeyError, AttributeError): return None
    # end of InternalBible.getShortTOCName


    def getBooknameAbbreviation( self, BBB:BookCode ):
        """Gets the book abbreviation for the given book reference code."""
        if BibleOrgSysGlobals.debugFlag: assert bos_books_codes_py.is_valid_bos_book_code( BBB )
        try: return self.books[BBB].booknameAbbreviation
        except (KeyError, AttributeError): return None
    # end of InternalBible.getBooknameAbbreviation


    def getBookList( self ) -> list:
        """
        Returns a list of loaded book codes.
        """
        if BibleOrgSysGlobals.debugFlag and not self.loadedAllBooks:
            logging.critical( "getBookList result is unreliable because all books not loaded!" )
        return [BBB for BBB in self.books]


    def countNotKept( self, description:str, count:int=1 ) -> None:
        """
        Count some information that we couldn't store and that wasn't inside a book, e.g., metadata.

        The description is shown to users, so should be plural and in words that they'd recognise, e.g., 'creation dates'.
        """
        if count:
            description = tidyDescription( description )
            self.notKeptCounts[description] = self.notKeptCounts.get( description, 0 ) + count
    # end of InternalBible.countNotKept


    def countUnusedFiles( self, usedFilenames ) -> None:
        """
        Count any files in our source folder that the importer didn't use, e.g., ‘media.yaml’,
            because they might have information that the user expected us to load.

        Files that only affect the display (or are backups, etc.) aren't counted.

        Before that, any information files from eBible.org (or Haiola) are loaded into self.suppliedMetadata['Haiola'].
        """
        usedFilenames = { os.path.basename( filename ) for filename in usedFilenames if filename }
        usedFilenames.update( [f'{filename}.zip' for filename in usedFilenames] ) # Just compressed copies, e.g., with our own exports
        haiolaInformation, haiolaFilenames = loadHaiolaFiles( self.sourceFolder )
        if haiolaInformation:
            if self.suppliedMetadata is None: self.suppliedMetadata = {}
            self.suppliedMetadata['Haiola'] = haiolaInformation
            usedFilenames.update( haiolaFilenames )
        unusedFilenames = sorted( path.name for path in Path( self.sourceFolder ).iterdir()
                                    if path.name not in usedFilenames and path.is_file() and path.name.lower() != 'settings.xml'
                                    and not path.name.startswith( '.' ) and not path.name.endswith( '~' )
                                    and path.suffix.lower() not in UNINFORMATIVE_FILE_EXTENSIONS )
        if unusedFilenames:
            description = tidyDescription( f"unused files ({', '.join( f'‘{filename}’' for filename in unusedFilenames )})" )
            self.notKeptCounts[description] = len(unusedFilenames) # Not added to it, in case the books get loaded again
    # end of InternalBible.countUnusedFiles


    def collectNotKeptCounts( self ) -> None:
        """
        Add in anything that was counted by the functions in NotKept.py (and that doesn't belong to a book).
        """
        for description,count in takeNotKeptCounts().items():
            self.countNotKept( description, count )
    # end of InternalBible.collectNotKeptCounts


    def getNotKeptCounts( self ) -> dict[str,int]:
        """
        Returns the numbers of things in the source files that we couldn't store, e.g., {'word IDs':306785},
            for the Bible and all of its loaded books, with the highest counts first.
        """
        counts = dict( getattr( self, 'notKeptCounts', {} ) )
        for bookObject in self.books.values():
            for description,count in getattr( bookObject, 'notKeptCounts', {} ).items():
                counts[description] = counts.get( description, 0 ) + count
        return sortNotKeptCounts( counts )
    # end of InternalBible.getNotKeptCounts


    def getNotKeptSummary( self, maxDescriptions:int|None=None ) -> str:
        """
        Returns something like 'Not kept: 306,785 word IDs, 1,260 types of readings'
            or an empty string if everything was kept.
        """
        return notKeptSummary( self.getNotKeptCounts(), maxDescriptions )
    # end of InternalBible.getNotKeptSummary


    def stashBook( self, bookData ) -> None:
        """
        Save the Bible book into our Bible object
            and update our indexes.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"stashBook( {len(bookData)} lines ) for {bookData.BBB}" )

        BBB = bookData.BBB
        bookData.collectNotKeptCounts()
        if BBB in self.books: # already
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "stashBook: Already have", self.getBookList() )
            import __main__
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "main file", __main__.__file__ )
            suppressErrorFlag = False
            try:
                if 'Biblelator' in __main__.__file__: # This is normal behaviour for a Bible editor
                    suppressErrorFlag = True
            except AttributeError: pass
            if not suppressErrorFlag:
                logging.critical( f"stashBook: stashing already stashed {BBB} book!" )
        self.books[BBB] = bookData
        self.availableBBBs.add( BBB )

        # Make up our book name dictionaries while we're at it
        assumedBookNames = bookData.getAssumedBookNames()
        for assumedBookName in assumedBookNames:
            self.BBBToNameDict[BBB] = assumedBookName
            assumedBookNameLower = assumedBookName.lower()
            self.bookNameDict[assumedBookNameLower] = BBB # Store the deduced book name (just lower case)
            self.combinedBookNameDict[assumedBookNameLower] = BBB # Store the deduced book name (just lower case)
            if ' ' in assumedBookNameLower: self.combinedBookNameDict[assumedBookNameLower.replace(' ','')] = BBB # Store the deduced book name (lower case without spaces)
    # end of InternalBible.stashBook


    def pickle( self, filename:str|None=None, folderpath=None ) -> bool:
        """
        Writes the object to a .pickle file that can be easily loaded into a Python3 program.
            If folderpath is None (or missing), defaults to the default cache folder specified in BibleOrgSysGlobals.
            Created the folder(s) if necessary.

        Returns a True/False flag for success.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"pickle( {filename!r}, {folderpath!r} )" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(self.objectNameString), repr(self.objectTypeString) )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, (self.abbreviation), repr(self.name) )
        if filename is None:
            filename = self.getAName( abbrevFirst=True )
        if filename is None:
            filename = self.objectTypeString

        if filename.endswith('.BOSBible'):
            return self.pickleFast( folderpath )

        if BibleOrgSysGlobals.debugFlag:
            assert filename
            # assert not filename.endswith( '.pickle' )
        if not filename.endswith( '.pickle' ):
            filename = f'{BibleOrgSysGlobals.makeSafeFilename( filename )}.pickle'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"pickle: Saving {self.objectNameString} to {filename if folderpath is None else os.path.join( folderpath, filename )}…" )

        try: del self.XMLTree # No need to hold onto this XML source code
        except AttributeError: pass
        try: del self.genericBOS # This is unpicklable for some reason
        except AttributeError: pass
            # CRITICAL: BibleOrgSysGlobals: Unexpected error in pickleObject: <class '_pickle.PicklingError'> Can't pickle <class 'BibleOrgSys.Reference.BibleBooksNames.BibleBooksNamesSystems'>: it's not the same object as BibleOrgSys.Reference.BibleBooksNames.BibleBooksNamesSystems
            # CRITICAL: Can't pickle badAttribute='books' when pickling <class 'dict'> from <class 'BibleOrgSys.Formats.ZefaniaXMLBible.ZefaniaXMLBible'>
            # CRITICAL: Can't pickle badAttribute='genericBOS' when pickling <class 'BibleOrgSys.Reference.BibleOrganisationalSystems.BibleOrganisationalSystem'> from <class 'BibleOrgSys.Formats.ZefaniaXMLBible.ZefaniaXMLBible'>

        try: pResult = BibleOrgSysGlobals.pickleObject( self, filename, folderpath )
        except TypeError: # Could be a yet undebugged SWIG error
            pResult = False
            errorClass, exceptionInstance, traceback = sys.exc_info()
            logging.critical( f"{errorClass=}  {exceptionInstance=}  {traceback=}" )
            if 'SwigPyObject' in str(exceptionInstance):
                logging.critical( f"SWIG binding error when pickling {self.getAName( abbrevFirst=True )} Bible" )
                # Ignore errors
            else: # it's some other attribute error in the loadBook function
                raise

        return pResult
    # end of InternalBible.pickle


    def pickleFast( self, folderpath=None ) -> bool:
        """
        Writes the object to a fast .BOSBible hybrid container using Rust and lightweight pickle.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"pickleFast( {folderpath!r} )" )

        if folderpath is None:
             folderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_CACHE_FOLDERPATH

        container_name = f"{BibleOrgSysGlobals.makeSafeFilename(self.getAName(abbrevFirst=True))}.BOSBible"
        container_path = Path(folderpath, container_name)

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint('Info', DEBUGGING_THIS_MODULE, f"pickleFast: Saving {self.objectNameString} to {container_path}…")

        if not container_path.exists():
            container_path.mkdir(parents=True)

        # 1. Save books separately using fast Rust path
        books_folder = container_path / "Books"
        if not books_folder.exists():
            books_folder.mkdir()

        for bbb, book in self.books.items():
            book_file = books_folder / f"{bbb}.bin"
            book.saveFast(str(book_file))

        # 2. Save the "shell" (metadata and class attributes)
        metadata_file = container_path / "BibleInfo.pickle"

        # Create a light copy of __dict__, excluding books and large objects
        metadata = self.__dict__.copy()
        if 'books' in metadata: del metadata['books']
        if 'XMLTree' in metadata: del metadata['XMLTree']
        if 'genericBOS' in metadata: del metadata['genericBOS']
        # Remove any _rawLines or _processedLines that might be in the main object (unlikely but safe)
        for k in list(metadata.keys()):
            if k.startswith('_') and k != '_versificationState': del metadata[k]
        metadata['notKeptCounts'] = self.getNotKeptCounts() # Including the ones from the books, because the book files don't have them

        import pickle
        try:
            with open(metadata_file, 'wb') as f:
                # We save the class so we can reconstruct the correct subclass (e.g. ESFMBible)
                pickle.dump({'version': BibleOrgSysGlobals.SAVED_BIBLE_VERSION, 'class': self.__class__, 'dict': metadata}, f, pickle.HIGHEST_PROTOCOL)
            return True
        except Exception as err:
            logging.critical(f"InternalBible.pickleFast: Failed to save metadata: {err}")
            return False
    # end of InternalBible.pickleFast


    @staticmethod
    def unpickleFast( container_path ) -> InternalBible:
        """
        Reconstructs a Bible object from a .BOSBible hybrid container.
        """
        container_path = Path(container_path)
        metadata_file = container_path / "BibleInfo.pickle"

        if not metadata_file.exists():
            logging.error(f"InternalBible.unpickleFast: Metadata file not found at {metadata_file}")
            return None

        import pickle
        try:
            with open(metadata_file, 'rb') as f:
                data = pickle.load(f)
            checkSavedBibleVersion(data.get('version'))
        except Exception as err:
            logging.error(f"InternalBible.unpickleFast: Failed to load metadata: {err}")
            return None

        klass = data['class']
        # Create a new instance without calling __init__
        obj = klass.__new__(klass)
        obj.__dict__.update(data['dict'])
        obj.books = {}
        obj.triedLoadingBook = {}
        obj.bookNeedsReloading = {}
        obj.availableBBBs = set()

        # Identify available books
        books_folder = container_path / "Books"
        if books_folder.exists():
            for f in books_folder.glob("*.bin"):
                bbb = f.stem
                obj.availableBBBs.add(bbb)
                obj.bookNeedsReloading[bbb] = True

        # Override loadBook to use the fast container
        def fastLoadBook( self_obj, BBB:BookCode, filename=None ) -> None:
             if BBB in self_obj.books: return
             from BibleOrgSys.Internals.InternalBibleBook import InternalBibleBook
             bookObject = InternalBibleBook( 'NoneYet—StillUnpickling', BBB )
             bookObject.containerBibleObject = self_obj
             bookObject.objectNameString = 'Fast Loaded Bible Book object'
             bookObject.objectTypeString = 'FastBook'
             bookFile = container_path / "Books" / f"{BBB}.bin"
             if bookFile.exists():
                 bookObject.loadFast(str(bookFile))
                 self_obj.books[BBB] = bookObject
                 self_obj.triedLoadingBook[BBB] = True
                 self_obj.bookNeedsReloading[BBB] = False
             else:
                 logging.error(f"Fast loader: book file not found at {bookFile}")

        import types
        obj.loadBook = types.MethodType(fastLoadBook, obj)

        # Store source info
        obj.sourceFilepath = container_path
        obj.sourceFolder = container_path.parent
        obj.isFastFormat = True

        return obj
    # end of InternalBible.unpickleFast


    def guessXRefBBB( self, referenceString:str ) -> BookCode:
        """
        Attempt to return a book reference code given a book reference code (e.g., 'PRO'),
                a book name (e.g., Proverbs) or abbreviation (e.g., Prv).
            Uses self.combinedBookNameDict and makes and uses self.bookAbbrevDict.
            Return None if unsuccessful.
        """
        if BibleOrgSysGlobals.debugFlag: assert referenceString and isinstance( referenceString, str )
        result = bos_books_codes_py.english_name_to_bos_book_code( referenceString )
        if result is not None: return result # It's already a valid BBB

        adjRefString = referenceString.lower()
        if adjRefString in self.combinedBookNameDict:
            BBB = self.combinedBookNameDict[adjRefString]
            #assert BBB not in self.reverseDict
            self.reverseDict[BBB] = referenceString
            return BBB # Found a whole name match
        if adjRefString in self.bookAbbrevDict:
            BBB = self.bookAbbrevDict[adjRefString]
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, referenceString, adjRefString, BBB, self.reverseDict )
            #assert BBB not in self.reverseDict
            self.reverseDict[BBB] = referenceString
            return BBB # Found a whole abbreviation match

        # Do a program check
        for BBB in self.reverseDict: assert self.reverseDict[BBB] != referenceString

        # See if a book name starts with this string
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "  getXRefBBB using startswith1…" )
        count = 0
        for bookName in self.bookNameDict:
            if bookName.startswith( adjRefString ):
                BBB = self.bookNameDict[bookName]
                count += 1
        if count == 1: # Found exactly one
            self.bookAbbrevDict[adjRefString] = BBB # Save to make it faster next time
            self.guesses += ('\n' if self.guesses else '') + f"Guessed {BBB!r} to be {referenceString} (startswith1)"
            self.reverseDict[BBB] = referenceString
            return BBB
        elif count == 2: # Found exactly two but one of them might have a different abbreviation that we already know
            secondCount = 0
            for bookName in self.bookNameDict: # Gotta go through them all again now :(
                if bookName.startswith( adjRefString ):
                    BBBx = self.bookNameDict[bookName]
                    if BBBx not in self.reverseDict: BBB = BBBx; secondCount += 1
            if secondCount == 1: # Found exactly one
                self.bookAbbrevDict[adjRefString] = BBB # Save to make it faster next time
                self.guesses += ('\n' if self.guesses else '') + f"Guessed {BBB!r} to be {referenceString} (startswith1SECOND)"
                self.reverseDict[BBB] = referenceString
                return BBB
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE and count > 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  guessXRefBBB has multiple startswith matches for {self.combinedBookNameDict!r} in {adjRefString}" )
        if count == 0:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, "  getXRefBBB using startswith2…" )
            for bookName in self.combinedBookNameDict:
                if bookName.startswith( adjRefString ):
                    BBB = self.combinedBookNameDict[bookName]
                    count += 1
            if count == 1: # Found exactly one now
                self.bookAbbrevDict[adjRefString] = BBB # Save to make it faster next time
                self.guesses += ('\n' if self.guesses else '') + f"Guessed {BBB!r} to be {referenceString} (startswith2)"
                self.reverseDict[BBB] = referenceString
                return BBB
        elif count == 2: # Found exactly two but one of them might have a different abbreviation that we already know
            secondCount = 0
            for bookName in self.bookNameDict: # Gotta go through them all again now :(
                if bookName.startswith( adjRefString ):
                    BBBx = self.bookNameDict[bookName]
                    if BBBx not in self.reverseDict: BBB = BBBx; secondCount += 1
            if secondCount == 1: # Found exactly one now
                self.bookAbbrevDict[adjRefString] = BBB # Save to make it faster next time
                self.guesses += ('\n' if self.guesses else '') + f"Guessed {BBB!r} to be {referenceString} (startswith2SECOND)"
                self.reverseDict[BBB] = referenceString
                return BBB

        # See if a book name contains a word that starts with this string
        if count == 0:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, "  getXRefBBB using word startswith…" )
            for bookName in self.bookNameDict:
                if ' ' in bookName:
                    for bit in bookName.split():
                        if bit.startswith( adjRefString ):
                            BBB = self.bookNameDict[bookName]
                            count += 1
            if count == 1: # Found exactly one
                self.bookAbbrevDict[adjRefString] = BBB # Save to make it faster next time
                self.guesses += ('\n' if self.guesses else '') + f"Guessed {BBB!r} to be {referenceString} (word startswith)"
                self.reverseDict[BBB] = referenceString
                return BBB
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE and count > 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  guessXRefBBB has multiple startswith matches for {self.bookNameDict!r} in {adjRefString}" )

        # See if a book name starts with the same letter plus contains the letters in this string (slow)
        if count == 0:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, "  guessXRefBBB using first plus other characters…" )
            for bookName in self.bookNameDict:
                if not bookName: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.bookNameDict ); assert False, "We want to stop here" # temp……
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"aRS={adjRefString!r}, bN={bookName!r}" )
                if adjRefString[0] != bookName[0]: continue # The first letters don't match
                found = True
                for char in adjRefString[1:]:
                    if char not in bookName[1:]: # We could also check that they're in the correct order…might give less ambiguities???
                        found = False
                        break
                if not found: continue
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  getXRefBBB: p…", bookName )
                BBB = self.bookNameDict[bookName]
                count += 1
            if count == 1: # Found exactly one
                self.bookAbbrevDict[adjRefString] = BBB # Save to make it faster next time
                self.guesses += ('\n' if self.guesses else '') + f"Guessed {BBB!r} to be {referenceString} (firstletter+)"
                return BBB
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE and count > 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  guessXRefBBB has first and other character multiple matches for {self.bookNameDict!r} in {adjRefString}" )

        if 0: # Too error prone!!!
            # See if a book name contains the letters in this string (slow)
            if count == 0:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                    vPrint( 'Never', DEBUGGING_THIS_MODULE, "  getXRefBBB using characters…" )
                for bookName in self.bookNameDict:
                    found = True
                    for char in adjRefString:
                        if char not in bookName: # We could also check that they're in the correct order…might give less ambiguities???
                            found = False
                            break
                    if not found: continue
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  getXRefBBB: q…", bookName )
                    BBB = self.bookNameDict[bookName]
                    count += 1
                if count == 1: # Found exactly one
                    self.bookAbbrevDict[adjRefString] = BBB # Save to make it faster next time
                    self.guesses += ('\n' if self.guesses else '') + f"Guessed {BBB!r} to be {referenceString} (letters)"
                    return BBB
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE and count > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  guessXRefBBB has character multiple matches for {self.bookNameDict!r} in {adjRefString}" )

        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.verbosityLevel>2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  guessXRefBBB failed for {self.bookAbbrevDict!r} with {referenceString} and {self.bookNameDict}" )
        string = f"Couldn't guess {referenceString[:5]!r}"
        if string not in self.guesses: self.guesses += ('\n' if self.guesses else '') + string
    # end of InternalBible.guessXRefBBB


    def getVersification( self ):
        """
        Get the versification of the Bible into four ordered dictionaries with the referenceAbbreviation as key.
            Entries in both are lists of tuples, being (c, v).
            The first list contains an entry for each chapter in the book showing the number of verses.
            The second list contains an entry for each missing verse in the book (not including verses that are missing at the END of a chapter).
            The third list contains an entry for combined verses in the book.
            The fourth list contains an entry for reordered verses in the book.
        """
        if BibleOrgSysGlobals.debugFlag: assert self.books
        totalVersification, totalOmittedVerses, totalCombinedVerses, totalReorderedVerses = {}, {}, {}, {}
        for BBB in self.books.keys():
            versification, omittedVerses, combinedVerses, reorderedVerses = self.books[BBB].getVersification()
            totalVersification[BBB] = versification
            if omittedVerses: totalOmittedVerses[BBB] = omittedVerses # Only add an entry if there are some
            if combinedVerses: totalCombinedVerses[BBB] = combinedVerses
            if reorderedVerses: totalReorderedVerses[BBB] = reorderedVerses
        return totalVersification, totalOmittedVerses, totalCombinedVerses, totalReorderedVerses
    # end of InternalBible.getVersification


    def getAddedUnits( self ):
        """
        Get the added units in the Bible text, such as section headings, paragraph breaks, and section references.
        """
        if BibleOrgSysGlobals.debugFlag: assert self.books
        haveParagraphs = haveQParagraphs = haveSectionHeadings = haveSectionReferences = haveWordsOfJesus = False
        AllParagraphs, AllQParagraphs, AllSectionHeadings, AllSectionReferences, AllWordsOfJesus = {}, {}, {}, {}, {}
        for BBB in self.books:
            paragraphReferences, qReferences, sectionHeadings, sectionReferences, wordsOfJesus = self.books[BBB].getAddedUnits()
            if paragraphReferences: haveParagraphs = True
            AllParagraphs[BBB] = paragraphReferences # Add an entry for each given book, even if the entry is blank
            if qReferences: haveQParagraphs = True
            AllQParagraphs[BBB] = qReferences
            if sectionHeadings: haveSectionHeadings = True
            AllSectionHeadings[BBB] = sectionHeadings
            if sectionReferences: haveSectionReferences = True
            AllSectionReferences[BBB] = sectionReferences
            if wordsOfJesus: haveWordsOfJesus = True
            AllWordsOfJesus[BBB] = wordsOfJesus
        # If a version lacks a feature completely, return None (rather than an empty dictionary)
        return AllParagraphs if haveParagraphs else None, AllQParagraphs if haveQParagraphs else None, AllSectionHeadings if haveSectionHeadings else None, AllSectionReferences if haveSectionReferences else None, AllWordsOfJesus if haveWordsOfJesus else None
    # end of InternalBible.getAddedUnits


    """ The following is disabled until we solve this:
 File "/srv/FreelyGiven/OpenBibleData/createPages/../../BibleOrgSys/BibleOrgSys/Internals/InternalBible.py", line 1239, in discover
    results = pool.map( self._discoverBookMP, [BBB for BBB in self.books] ) # have the pool do our loads
              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/multiprocessing/pool.py", line 367, in map
    return self._map_async(func, iterable, mapstar, chunksize).get()
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/multiprocessing/pool.py", line 774, in get
    raise self._value
  File "/usr/local/lib/python3.12/multiprocessing/pool.py", line 540, in _handle_tasks
    put(task)
  File "/usr/local/lib/python3.12/multiprocessing/connection.py", line 205, in send
    self._send_bytes(_ForkingPickler.dumps(obj))
                     ^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/usr/local/lib/python3.12/multiprocessing/reduction.py", line 51, in dumps
    cls(buf, protocol).dump(obj)
_pickle.PicklingError: Can't pickle <class 'BibleOrgSys.Reference.BibleBooksNames.BibleBooksNamesSystems'>: it's not the same object as BibleOrgSys.Reference.BibleBooksNames.BibleBooksNamesSystems
    """
    # def _discoverBookMP( self, BBB:str ):
    #     """
    #     """
    #     # TODO: Make this a lambda function
    #     return self.books[BBB]._discover()
    # # end of _discoverBookMP

    def discover( self ) -> None:
        """
        Runs a series of checks and count on each book of the Bible
            in order to try to determine what are the normal standards.
            Uses multiple cores via Rust implementation.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "InternalBible:discover() using Rust" )
        if 'discoveryResults' in self.__dict__:
            logging.warning( "discover: We had done this already!" )
            if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

        from bible_organisational_system import discoverBible

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Running multi-core discover on {self.name}…" )

        # Collect entries for all books
        booksEntries = {}
        for BBB in self.books:
            if not self.books[BBB]._processedFlag:
                self.books[BBB].processLines()
            booksEntries[BBB] = self.books[BBB]._processedLines

        # Call Rust implementation
        rustResults = discoverBible(booksEntries)

        # Convert Rust results to Python format
        self.discoveryResults = {}
        for bbb, bkResults in rustResults.books.items():
            self.discoveryResults[bbb] = bkResults # This is now a dict from Rust getter

        self.discoveryResults['ALL'] = rustResults.all.to_dict()

        if self.objectTypeString == 'PTX8':
            self.discoverPTX8()

        # No need to aggregate manually as Rust already did it
        # self.__aggregateDiscoveryResults()
    # end of InternalBible.discover


    def __aggregateDiscoveryResults( self ) -> None:
        """
        Assuming that the individual discoveryResults have been collected for each book,
            puts them all together.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "InternalBible:__aggregateDiscoveryResults()" )
        aggregateResults = {}
        if BibleOrgSysGlobals.debugFlag: assert 'ALL' not in self.discoveryResults
        for BBB in self.discoveryResults:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "discoveryResults for", BBB, len(self.discoveryResults[BBB]), self.discoveryResults[BBB] )
            isOT = isNT = isDC = False
            if isOT:
                isOT = True
                if 'OTBookCount' not in aggregateResults: aggregateResults['OTBookCount'], aggregateResults['OTBookCodes'] = 1, [BBB]
                else: aggregateResults['OTBookCount'] += 1; aggregateResults['OTBookCodes'].append( BBB )
            elif isNT:
                isNT = True
                if 'NTBookCount' not in aggregateResults: aggregateResults['NTBookCount'], aggregateResults['NTBookCodes'] = 1, [BBB]
                else: aggregateResults['NTBookCount'] += 1; aggregateResults['NTBookCodes'].append( BBB )
            elif isDC:
                isDC = True
                if 'DCBookCount' not in aggregateResults: aggregateResults['DCBookCount'], aggregateResults['DCBookCodes'] = 1, [BBB]
                else: aggregateResults['DCBookCount'] += 1; aggregateResults['DCBookCodes'].append( BBB )
            else: # not conventional OT or NT or DC
                if 'OtherBookCount' not in aggregateResults: aggregateResults['OtherBookCount'], aggregateResults['OtherBookCodes'] = 1, [BBB]
                else: aggregateResults['OtherBookCount'] += 1; aggregateResults['OtherBookCodes'].append( BBB )

            for key,value in self.discoveryResults[BBB].items():
                # Create some lists of books
                #if key == 'wordCount': vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, key, value )
                if key=='notStarted' and value:
                    if 'NotStartedBookCodes' not in aggregateResults: aggregateResults['NotStartedBookCodes'] = [BBB]
                    else: aggregateResults['NotStartedBookCodes'].append( BBB )
                    if isOT:
                        if 'OTNotStartedBookCodes' not in aggregateResults: aggregateResults['OTNotStartedBookCodes'] = [BBB]
                        else: aggregateResults['OTNotStartedBookCodes'].append( BBB )
                    elif isNT:
                        if 'NTNotStartedBookCodes' not in aggregateResults: aggregateResults['NTNotStartedBookCodes'] = [BBB]
                        else: aggregateResults['NTNotStartedBookCodes'].append( BBB )
                    elif isDC:
                        if 'DCNotStartedBookCodes' not in aggregateResults: aggregateResults['DCNotStartedBookCodes'] = [BBB]
                        else: aggregateResults['DCNotStartedBookCodes'].append( BBB )
                elif key=='seemsFinished' and value:
                    if 'SeemsFinishedBookCodes' not in aggregateResults: aggregateResults['SeemsFinishedBookCodes'] = [BBB]
                    else: aggregateResults['SeemsFinishedBookCodes'].append( BBB )
                    if isOT:
                        if 'OTSeemsFinishedBookCodes' not in aggregateResults: aggregateResults['OTSeemsFinishedBookCodes'] = [BBB]
                        else: aggregateResults['OTSeemsFinishedBookCodes'].append( BBB )
                    elif isNT:
                        if 'NTSeemsFinishedBookCodes' not in aggregateResults: aggregateResults['NTSeemsFinishedBookCodes'] = [BBB]
                        else: aggregateResults['NTSeemsFinishedBookCodes'].append( BBB )
                    elif isDC:
                        if 'DCSeemsFinishedBookCodes' not in aggregateResults: aggregateResults['DCSeemsFinishedBookCodes'] = [BBB]
                        else: aggregateResults['DCSeemsFinishedBookCodes'].append( BBB )
                elif key=='partlyDone' and value:
                    if 'PartlyDoneBookCodes' not in aggregateResults: aggregateResults['PartlyDoneBookCodes'] = [BBB]
                    else: aggregateResults['PartlyDoneBookCodes'].append( BBB )
                    if isOT:
                        if 'OTPartlyDoneBookCodes' not in aggregateResults: aggregateResults['OTPartlyDoneBookCodes'] = [BBB]
                        else: aggregateResults['OTPartlyDoneBookCodes'].append( BBB )
                    elif isNT:
                        if 'NTPartlyDoneBookCodes' not in aggregateResults: aggregateResults['NTPartlyDoneBookCodes'] = [BBB]
                        else: aggregateResults['NTPartlyDoneBookCodes'].append( BBB )
                    elif isDC:
                        if 'DCPartlyDoneBookCodes' not in aggregateResults: aggregateResults['DCPartlyDoneBookCodes'] = [BBB]
                        else: aggregateResults['DCPartlyDoneBookCodes'].append( BBB )

                # Aggregate book statistics into a whole
                if key == 'percentageProgress':
                    if 'percentageProgressByBook' not in aggregateResults: aggregateResults['percentageProgressByBook'] = value
                    else: aggregateResults['percentageProgressByBook'] += value
                    if isOT:
                        if 'OTpercentageProgressByBook' not in aggregateResults: aggregateResults['OTpercentageProgressByBook'] = value
                        else: aggregateResults['OTpercentageProgressByBook'] += value
                    elif isNT:
                        if 'NTpercentageProgressByBook' not in aggregateResults: aggregateResults['NTpercentageProgressByBook'] = value
                        else: aggregateResults['NTpercentageProgressByBook'] += value
                    elif isDC:
                        if 'DCpercentageProgressByBook' not in aggregateResults: aggregateResults['DCpercentageProgressByBook'] = value
                        else: aggregateResults['DCpercentageProgressByBook'] += value
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'xxx', value, aggregateResults['percentageProgressByBook'] )
                elif key == 'uniqueWordCount': pass # Makes no sense to aggregate this
                elif key.endswith( 'WordCounts' ): # We need to combine these word count dictionaries
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "wcGot", BBB, key )
                    if key not in aggregateResults: aggregateResults[key] = {}
                    assert isinstance( value, dict )
                    for word in value:
                        assert isinstance( word, str )
                        assert isinstance( value[word], int )
                        if word not in aggregateResults[key]: aggregateResults[key][word] = 0
                        aggregateResults[key][word] += value[word]
                elif isinstance( value, float ): # e.g., crossReferencesPeriodRatio
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "fgot", BBB, key, value )
                    if 0.0 <= value <= 1.0:
                        if key not in aggregateResults: aggregateResults[key] = [value]
                        else: aggregateResults[key].append( value )
                    elif value != -1.0: logging.warning( f"discover: invalid ratio (float) {BBB} {key} {value!r}" )
                elif isinstance( value, int ): # e.g., completedVerseCount and also booleans such as havePopulatedCVmarkers
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "igot", BBB, key, value )
                    if key not in aggregateResults: aggregateResults[key] = value
                    else: aggregateResults[key] += value
                    if isOT:
                        if 'OT'+key not in aggregateResults: aggregateResults['OT'+key] = value
                        else: aggregateResults['OT'+key] += value
                    elif isNT:
                        if 'NT'+key not in aggregateResults: aggregateResults['NT'+key] = value
                        else: aggregateResults['NT'+key] += value
                    elif isDC:
                        if 'DC'+key not in aggregateResults: aggregateResults['DC'+key] = value
                        else: aggregateResults['DC'+key] += value
                    else: # front-back matter
                        if 'OTHER'+key not in aggregateResults: aggregateResults['OTHER'+key] = value
                        else: aggregateResults['OTHER'+key] += value
                #elif value==True: # This test must come below the isinstance tests
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "tgot", BBB, key, value ); assert False, "We want to stop here"
                    #if key not in aggregateResults: aggregateResults[key] = 1
                    #else: aggregateResults[key] += 1
                    #if isOT:
                        #if 'OT'+key not in aggregateResults: aggregateResults['OT'+key] = 1
                        #else: aggregateResults['OT'+key] += 1
                    #elif isNT:
                        #if 'NT'+key not in aggregateResults: aggregateResults['NT'+key] = 1
                        #else: aggregateResults['NT'+key] += 1
                    #elif isDC:
                        #if 'DC'+key not in aggregateResults: aggregateResults['DC'+key] = 1
                        #else: aggregateResults['DC'+key] += 1
                #elif value==False:
                    #assert False, "We want to stop here"
                    #pass # No action needed here
                else:
                    logging.warning( f"discover: unactioned discovery result {BBB} {key} {value!r}" )

        for arKey in list(aggregateResults.keys()): # Make a list first so we can delete entries later
            # Create summaries of lists with entries for various books
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "check", arKey, aggregateResults[arKey] )
            if isinstance( aggregateResults[arKey], list ) and isinstance( aggregateResults[arKey][0], float ):
                if BibleOrgSysGlobals.debugFlag: assert arKey.endswith( 'Ratio' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "this", arKey, aggregateResults[arKey] )
                aggregateRatio = round( sum( aggregateResults[arKey] ) / len( aggregateResults[arKey] ), 2 )
                aggregateFlag = None
                if aggregateRatio > 0.6: aggregateFlag = True
                if aggregateRatio < 0.4: aggregateFlag = False
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "now", arKey, aggregateResults[arKey] )
                del aggregateResults[arKey] # Get rid of the ratio
                aggregateResults[arKey[:-5]+'Flag'] = aggregateFlag

        # Now calculate our overall statistics
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "pre-aggregateResults", len(self), len(aggregateResults), aggregateResults )
        if 'percentageProgressByBook' in aggregateResults:
            aggregateResults['percentageProgressByBook'] = str( round( aggregateResults['percentageProgressByBook'] / len(self) ) ) + '%'
        if 'OTpercentageProgressByBook' in aggregateResults:
            aggregateResults['OTpercentageProgressByBook'] = str( round( aggregateResults['OTpercentageProgressByBook'] / 39 ) ) + '%'
        if 'NTpercentageProgressByBook' in aggregateResults:
            aggregateResults['NTpercentageProgressByBook'] = str( round( aggregateResults['NTpercentageProgressByBook'] / 27 ) ) + '%'
        if 'DCpercentageProgressByBook' in aggregateResults:
            aggregateResults['DCpercentageProgressByBook'] = str( round( aggregateResults['DCpercentageProgressByBook'] / 15 ) ) + '%'
        if 'completedVerseCount' in aggregateResults and 'verseCount' in aggregateResults:
            aggregateResults['percentageProgressByVerse'] = str( round( aggregateResults['completedVerseCount'] * 100 / aggregateResults['verseCount'] ) ) + '%'
        if 'OTcompletedVerseCount' in aggregateResults and 'OTverseCount' in aggregateResults:
            aggregateResults['OTpercentageProgressByVerse'] = str( round( aggregateResults['OTcompletedVerseCount'] * 100 / aggregateResults['OTverseCount'] ) ) + '%'
        if 'NTcompletedVerseCount' in aggregateResults and 'NTverseCount' in aggregateResults:
            aggregateResults['NTpercentageProgressByVerse'] = str( round( aggregateResults['NTcompletedVerseCount'] * 100 / aggregateResults['NTverseCount'] ) ) + '%'
        if 'DCcompletedVerseCount' in aggregateResults and 'DCverseCount' in aggregateResults:
            aggregateResults['DCpercentageProgressByVerse'] = str( round( aggregateResults['DCcompletedVerseCount'] * 100 / aggregateResults['DCverseCount'] ) ) + '%'

        # Save the results
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "ALL discoveryResults", aggregateResults ); assert False, "We want to stop here"
        #for key,value in aggregateResults.items():
            #if key.endswith( 'ordCount' ): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, key, value )
        self.discoveryResults['ALL'] = aggregateResults

        if BibleOrgSysGlobals.verbosityLevel > 2: # or self.name=="Matigsalug": # Display some of these results
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Discovered Bible parameters:" )
            if BibleOrgSysGlobals.verbosityLevel > 2: # or self.name=="Matigsalug": # Print completion level for each book
                for BBB in self.discoveryResults:
                    if BBB != 'ALL':
                        if 'seemsFinished' in self.discoveryResults[BBB] and self.discoveryResults[BBB]['seemsFinished']:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "   ", BBB, 'seems finished' ) #, str(self.discoveryResults[BBB]['percentageProgress'])+'%' )
                        elif not self.discoveryResults[BBB]['haveVerseText']:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "   ", BBB, 'not started' ) #, str(self.discoveryResults[BBB]['percentageProgress'])+'%' )
                        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "   ", BBB, 'in progress', (str(self.discoveryResults[BBB]['percentageProgress'])+'%') if 'percentageProgress' in self.discoveryResults[BBB] else '' )
            for key,value in sorted(self.discoveryResults['ALL'].items()):
                if 'percentage' in key or key.endswith('Count') or key.endswith('Flag') or key.endswith('Codes'):
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", key, "is", value )
                elif key.endswith( 'WordCounts' ): pass # ignore these
                else:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "key", repr(key), "value", repr(value) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", key, "in", value if value<len(self) else "all", "books" )
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"  __aggregateDiscoveryResults() finished." )
    # end of InternalBible.__aggregateDiscoveryResults


    # def _makeBookSectionIndexMP( self, BBB:str ):
    #     """
    #     """
    #     # TODO: Make this a lambda function
    #     return self.books[BBB]._makeBookSectionIndex()
    # # end of _makeBookSectionIndexMP

    def makeSectionIndex( self ) -> None:
        """
        Runs self.discover() first if necessary.

        Creates an index for each book of the Bible.

        Most of the time it's straightforward, but we also consolidate some of the headings.
        """
        # Get our recommendations for added units -- only load this once per Bible
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"makeSectionIndex() for {self.name} Bible" )
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, "makeSectionIndex1", id(self) )
        assert self.books
        # assert len(self.books) == 68
        assert 'discoveryResults' in self.__dict__

        self.sectionIndex = {}

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Running makeSectionIndex on {self.name}…" )
        # NOTE: We can't pickle sqlite3.Cursor objects so can not use multiprocessing here for e-Sword Bibles or commentaries
        # NOTE: Multiprocessing index build is considerably slower, hence disabled
        if 0 and BibleOrgSysGlobals.maxProcesses > 1 \
        and not BibleOrgSysGlobals.alreadyMultiprocessing:
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Making section index for {len(self.books)} books using {BibleOrgSysGlobals.maxProcesses} processes…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from scanning various books may be interspersed." )
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( self._makeBookSectionIndexMP, [BBB for BBB in self.books] ) # have the pool do our loads
                assert len(results) == len(self.books)
                for j,BBB in enumerate( self.books ):
                    self.sectionIndex[BBB] = results[j] # Saves them in the correct order
                assert len(self.sectionIndex) == len(self.books)
            # assert len(self.books) == 68
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            from BibleOrgSys.Bible import Bible
            #dPrint( 'Info', DEBUGGING_THIS_MODULE, "makeSectionIndex2", id(self) )
            for BBB,bookObject in self.books.items(): # Make individual book section indexes
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                    vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "  " + f"Making section index for {BBB}…" )
                assert isinstance( bookObject.containerBibleObject, Bible )
                #dPrint( 'Info', DEBUGGING_THIS_MODULE, "makeSectionIndex", BBB, id(bookObject.containerBibleObject) )
                assert bookObject.containerBibleObject.books
                # assert len(bookObject.containerBibleObject.books) == 68
                self.sectionIndex[BBB] = bookObject._makeBookSectionIndex()
            assert len(self.sectionIndex) == len(self.books)
        # assert len(self.books) == 68
    # end of InternalBible.makeSectionIndex()


    def check( self, givenBookList=None, checkTextFlag:bool=False ) -> None:
        """
        Runs self.discover() first if necessary.

        By default, runs a series of individual checks (and counts) on each book of the Bible
            and then a number of overall checks on the entire Bible.

        If a book list is given, only checks those books.

        These regular checks are for things that might affect the loading of the Bible.
        Set checkTextFlag to also check the actual text, e.g., speech marks and repeated words.

        getCheckResults() must be called to request the results.
        """
        # Get our recommendations for added units -- only load this once per Bible
        if BibleOrgSysGlobals.verbosityLevel > 1:
            if givenBookList is None: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Checking {self.name} Bible…" )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Checking {self.name} Bible books {givenBookList}…" )
        if 'discoveryResults' not in self.__dict__: self.discover()

        typicalAddedUnitData = None
        if any( getattr( bookObject, 'checkAddedUnitsFlag', False ) for bookObject in self.books.values() ):
            # The (optional) added units check is enabled, so load the typical added units data
            import pickle
            pickleFolder = os.path.join( os.path.dirname(__file__), 'DataFiles/', 'ScrapedFiles/' ) # Relative to module, not cwd
            pickleFilepath = os.path.join( pickleFolder, "AddedUnitData.pickle" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Importing from {pickleFilepath}…" )
            try:
                with open( pickleFilepath, 'rb' ) as pickleFile:
                    typicalAddedUnitData = pickle.load( pickleFile ) # The protocol version used is detected automatically, so we do not have to specify it
            except FileNotFoundError:
                logging.error( f"InternalBible.check: Unable to find file for typical added units checks: {pickleFilepath}" )

        if BibleOrgSysGlobals.debugFlag: assert self.discoveryResults
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Running checks on {self.name}…" )
        if givenBookList is None:
            givenBookList = self.books.keys()
        for BBB in givenBookList: # Do individual book checks
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"Checking {BBB}…" )
            self.books[BBB].checkBook( self.discoveryResults['ALL'], typicalAddedUnitData, checkTextFlag )

        # Do overall Bible checks here
        # xxxxxxxxxxxxxxxxx …
    # end of InternalBible.check


    def doExtensiveChecks( self, givenOutputFolderName=None, ntFilled=None, otFilled=None, dcFilled=None, allFilled=None, originalOrLiteral=None ) -> dict[str,str]|bool:
        """
        Runs the slower, more thorough checks on the entire Bible (see ExtensiveChecks.py),
            and writes the results to Extensive_Checks/index.html in the output folder.

        If the output folder is specified, it is expected that it's already created.
        Otherwise a new subfolder is created in the current folder.

        The optional flags (None means 'unknown') say if all the planned verses should already be filled/drafted/completed.
            If the NT or OT is filled, then all of its books should be here with all of their verses having some text.
            Otherwise, we don't complain about missing books or verses, because it's probably a translation that's in progress.
            allFilled is only about the books that are here, i.e., other books might still be missing.

        originalOrLiteral says if the text is in the original languages or is a literal translation.
            If so, names shouldn't have been replaced by pronouns, so we also list any names that are missing.

        Returns a dictionary with the relative path of the web page,
            or False if the checks couldn't be done.
        """
        from BibleOrgSys.Internals.ExtensiveChecks import runExtensiveChecks, FilledOptions, OUTPUT_FOLDER_NAME

        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"InternalBible-V{PROGRAM_VERSION}.doExtensiveChecks: " + f"Doing extensive checks on {self.name} ({self.objectTypeString})" )

        if givenOutputFolderName is None:
            givenOutputFolderName = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'CheckResultFiles/' )
            if not os.access( givenOutputFolderName, os.F_OK ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "InternalBible.doExtensiveChecks: " + f"creating {givenOutputFolderName!r} output folder" )
                os.makedirs( givenOutputFolderName ) # Make the empty folder if there wasn't already one there
        if BibleOrgSysGlobals.debugFlag:
            assert givenOutputFolderName and isinstance( givenOutputFolderName, (str,Path) )
        if not os.access( givenOutputFolderName, os.W_OK ): # Then our output folder is not writeable!
            logging.critical( "InternalBible.doExtensiveChecks: " + f"Given {givenOutputFolderName!r} folder is unwritable" )
            return False

        for bookObject in self.books.values():
            if not bookObject._processedFlag: bookObject.processLines()
        try: runExtensiveChecks( self, givenOutputFolderName, FilledOptions( nt=ntFilled, ot=otFilled, dc=dcFilled, all=allFilled, originalOrLiteral=originalOrLiteral ) )
        except Exception as err: # These checks aren't essential, so they shouldn't stop anything else
            if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag: raise
            logging.critical( f"InternalBible.doExtensiveChecks failed for {self.name}: {err!r}", exc_info=True )
            return False
        return { 'extensiveChecks':f'{OUTPUT_FOLDER_NAME}/index.html' }
    #end of InternalBible.doExtensiveChecks


    def getCheckResults( self, givenBookList=None ) -> dict[str,dict]:
        """
        Returns the error dictionary.
            All keys ending in 'Errors' give lists of strings.
            All keys ending in 'Counts' give dicts with [value]:count entries
            All other keys give subkeys
            The structure is:
                errors: dict
                    ['ByBook']: dict
                        ['All Books']: dict
                        [BBB] in order: dict
                            ['Priority Errors']: list
                            ['Load Errors']: list
                            ['Fix Text Errors']: list
                            ['Versification Errors']: list
                            ['Loading']: dict
                                [NOT_KEPT_KEY]: dict
                            ['SFMs']: dict
                                ['Newline Marker Errors']: list
                                ['Internal Marker Errors']: list
                                ['All Newline Marker Counts']: dict
                            ['Characters']: dict
                                ['All Character Counts']: dict
                                ['Letter Counts']: dict
                                ['Punctuation Counts']: dict
                            ['Words']: dict
                                ['All Word Counts']: dict
                                ['Case Insensitive Word Counts']: dict
                            ['Headings']: dict
                    ['ByCategory']: dict
        """
        if givenBookList is None: givenBookList = self.books.keys() # this is a dict

        def appendList( BBB:BookCode, errorDict, firstKey, secondKey=None ) -> None:
            """Appends a list to the ALL BOOKS errors."""
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  appendList", BBB, firstKey, secondKey )
            if secondKey is None:
                if BibleOrgSysGlobals.debugFlag: assert isinstance (errorDict[BBB][firstKey], list )
                if firstKey not in errorDict['All Books']: errorDict['All Books'][firstKey] = []
                errorDict['All Books'][firstKey].extend( errorDict[BBB][firstKey] )
            else: # We have an extra level
                if BibleOrgSysGlobals.debugFlag: assert isinstance (errorDict[BBB][firstKey], dict )
                if BibleOrgSysGlobals.debugFlag: assert isinstance (errorDict[BBB][firstKey][secondKey], list )
                if firstKey not in errorDict['All Books']: errorDict['All Books'][firstKey] = {}
                if secondKey not in errorDict['All Books'][firstKey]: errorDict['All Books'][firstKey][secondKey] = []
                errorDict['All Books'][firstKey][secondKey].extend( errorDict[BBB][firstKey][secondKey] )
        # end of getCheckResults.appendList

        def mergeCount( BBB:BookCode, errorDict, firstKey:str, secondKey:str|None=None ) -> None:
            """Merges the counts together."""
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  mergeCount", BBB, firstKey, secondKey )
            if secondKey is None:
                if BibleOrgSysGlobals.debugFlag: assert isinstance (errorDict[BBB][firstKey], dict )
                if firstKey not in errorDict['All Books']: errorDict['All Books'][firstKey] = {}
                for something in errorDict[BBB][firstKey]:
                    errorDict['All Books'][firstKey][something] = 1 if something not in errorDict['All Books'][firstKey] else errorDict[BBB][firstKey][something] + 1
            else:
                if BibleOrgSysGlobals.debugFlag: assert isinstance (errorDict[BBB][firstKey], dict )
                if BibleOrgSysGlobals.debugFlag: assert isinstance (errorDict[BBB][firstKey][secondKey], dict )
                if firstKey not in errorDict['All Books']: errorDict['All Books'][firstKey] = {}
                if secondKey not in errorDict['All Books'][firstKey]: errorDict['All Books'][firstKey][secondKey] = {}
                for something in errorDict[BBB][firstKey][secondKey]:
                    errorDict['All Books'][firstKey][secondKey][something] = errorDict[BBB][firstKey][secondKey][something] if something not in errorDict['All Books'][firstKey][secondKey] \
                                                                                else errorDict['All Books'][firstKey][secondKey][something] + errorDict[BBB][firstKey][secondKey][something]
        # end of getCheckResults.mergeCount

        def getCapsList( lcWord, lcTotal, wordDict ) -> list:
            """ Given that a lower case word has a lowercase count of lcTotal,
                search wordDict to find all the ways that it occurs
                and return this as a list sorted with the most frequent first."""
            tempResult = []

            lcCount = wordDict[lcWord] if lcWord in wordDict else 0
            if lcCount: tempResult.append( (lcCount,lcWord,) )
            total = lcCount

            if total < lcTotal:
                tcWord = lcWord.title() # NOTE: This can make in-enew into In-Enew
                if BibleOrgSysGlobals.debugFlag: assert tcWord != lcWord
                tcCount = wordDict[tcWord] if tcWord in wordDict else 0
                if tcCount: tempResult.append( (tcCount,tcWord,) ); total += tcCount
            if total < lcTotal:
                TcWord = lcWord[0].upper() + lcWord[1:] # NOTE: This can make in-enew into In-enew
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, lcWord, tcWord, TcWord )
                #assert TcWord != lcWord
                if TcWord!=lcWord and TcWord!=tcWord: # The first two can be equal if the first char is non-alphabetic
                    TcCount = wordDict[TcWord] if TcWord in wordDict else 0
                    if TcCount: tempResult.append( (TcCount,TcWord,) ); total += TcCount
            if total < lcTotal:
                tCWord = tcWord[0].lower() + tcWord[1:] # NOTE: This can make Matig-Kurintu into matig-Kurintu (but won't change 1Cor)
                if tCWord!=lcWord and tCWord!=tcWord and tCWord!=TcWord:
                    tCCount = wordDict[tCWord] if tCWord in wordDict else 0
                    if tCCount: tempResult.append( (tCCount,tCWord,) ); total += tCCount
            if total < lcTotal:
                UCWord = lcWord.upper()
                if BibleOrgSysGlobals.debugFlag: assert UCWord!=lcWord
                if UCWord != TcWord:
                    UCCount = wordDict[UCWord] if UCWord in wordDict else 0
                    if UCCount: tempResult.append( (UCCount,UCWord,) ); total += UCCount
            if total < lcTotal: # There's only one (slow) way left -- look at every word
                for word in wordDict:
                    if word.lower()==lcWord and word not in ( lcWord, tcWord, TcWord, tCWord, UCWord ):
                        tempResult.append( (wordDict[word],word,) ); total += wordDict[word]
                        # Seems we don't know the BCV reference here unfortunately
                        if 'Possible Word Errors' not in errors['ByBook']['All Books']['Words']: errors['ByBook']['All Books']['Words']['Possible Word Errors'] = []
                        errors['ByBook']['All Books']['Words']['Possible Word Errors'].append( f"Word {word!r} appears to have unusual capitalization" )
                        if total == lcTotal: break # no more to find

            if total < lcTotal:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Couldn't get word total with", lcWord, lcTotal, total, tempResult )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, lcWord, tcWord, TcWord, tCWord, UCWord )

            result = [w for c,w in sorted(tempResult)]
            #if len(tempResult)>2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, lcWord, lcTotal, total, tempResult, result )
            return result
        # end of getCheckResults.getCapsList

        # Set up
        errors = {}; errors['ByBook'] = {}; errors['ByCategory'] = {}
        for category in ('Priority Errors','Load Errors','Fix Text Errors','USFM Version Errors','Validation Errors','Versification Errors',):
            errors['ByCategory'][category] = [] # get these in a logical order (remember: they might not all occur for each book)
        for category in ('SFMs','Characters','Words','Headings','Introduction','Notes','Controls',): # get these in a logical order
            errors['ByCategory'][category] = {}
        errors['ByBook']['All Books'] = {}

        # Make sure that the error lists come first in the All Books ordered dictionaries (even if there's no errors for the first book)
        for BBB in self.books.keys():
            if BBB in givenBookList:
                errors['ByBook'][BBB] = self.books[BBB].getCheckResults()
                if (notKeptCounts := getattr( self.books[BBB], 'notKeptCounts', None )): # Make a new dictionary because the current one belongs to the book object
                    errors['ByBook'][BBB] = { **errors['ByBook'][BBB], 'Loading':{ NOT_KEPT_KEY:sortNotKeptCounts( notKeptCounts ) } }
                for thisKey in errors['ByBook'][BBB]:
                    if thisKey.endswith('Errors'):
                        errors['ByBook']['All Books'][thisKey] = []
                        errors['ByCategory'][thisKey] = []
                    elif not thisKey.endswith('List') and not thisKey.endswith('Lines'):
                        for anotherKey in errors['ByBook'][BBB][thisKey]:
                            if anotherKey.endswith('Errors'):
                                if thisKey not in errors['ByBook']['All Books']: errors['ByBook']['All Books'][thisKey] = {}
                                errors['ByBook']['All Books'][thisKey][anotherKey] = []
                                if thisKey not in errors['ByCategory']: errors['ByCategory'][thisKey] = {}
                                errors['ByCategory'][thisKey][anotherKey] = []

        # Combine book errors into Bible totals plus into categories
        for BBB in self.books.keys():
            if BBB in givenBookList:
                #errors['ByBook'][BBB] = self.books[BBB].getCheckResults()

                # Correlate some of the totals (i.e., combine book totals into Bible totals)
                # Also, create a dictionary of errors by category (as well as the main one by book reference code BBB)
                for thisKey in errors['ByBook'][BBB]:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "thisKey", BBB, thisKey )
                    if thisKey.endswith('Errors') or thisKey.endswith('List') or thisKey.endswith('Lines'):
                        if BibleOrgSysGlobals.debugFlag: assert isinstance( errors['ByBook'][BBB][thisKey], list )
                        appendList( BBB, errors['ByBook'], thisKey )
                        errors['ByCategory'][thisKey].extend( errors['ByBook'][BBB][thisKey] )
                    elif thisKey.endswith('Counts'):
                        NEVER_HAPPENS # does this happen?
                        mergeCount( BBB, errors['ByBook'], thisKey )
                    else: # it's things like SFMs, Characters, Words, Headings, Notes
                        for anotherKey in errors['ByBook'][BBB][thisKey]:
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " anotherKey", BBB, anotherKey )
                            if anotherKey.endswith('Errors') or anotherKey.endswith('List') or anotherKey.endswith('Lines'):
                                if BibleOrgSysGlobals.debugFlag: assert isinstance( errors['ByBook'][BBB][thisKey][anotherKey], list )
                                appendList( BBB, errors['ByBook'], thisKey, anotherKey )
                                if thisKey not in errors['ByCategory']: errors['ByCategory'][thisKey] = {} #; vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Added", thisKey )
                                if anotherKey not in errors['ByCategory'][thisKey]: errors['ByCategory'][thisKey][anotherKey] = []
                                errors['ByCategory'][thisKey][anotherKey].extend( errors['ByBook'][BBB][thisKey][anotherKey] )
                            elif anotherKey.endswith('Counts'):
                                mergeCount( BBB, errors['ByBook'], thisKey, anotherKey )
                                # Haven't put counts into category array yet
                            else:
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, anotherKey, "not done yet" )
                                #assert False, "We want to stop here" # Not done yet

        # Taking those word lists, find uncommon words
        threshold = 4 # i.e., find words used less often that this many times as possible candidates for spelling errors
        uncommonWordCounts = {}
        if 'Words' in errors['ByBook']['All Books']:
            for word, lcCount in errors['ByBook']['All Books']['Words']['Case Insensitive Word Counts'].items():
                adjWord = word
                if word not in errors['ByBook']['All Books']['Words']['All Word Counts'] \
                or errors['ByBook']['All Books']['Words']['All Word Counts'][word] < lcCount: # then it sometimes occurs capitalized in some way
                    # Look for uncommon capitalizations
                    results = getCapsList( word, lcCount, errors['ByBook']['All Books']['Words']['All Word Counts'] )
                    if len(results) > 2:
                        if 'Possible Word Errors' not in errors['ByBook']['All Books']['Words']: errors['ByBook']['All Books']['Words']['Possible Word Errors'] = []
                        errors['ByBook']['All Books']['Words']['Possible Word Errors'].append( f"Lots of ways of capitalizing {results}" )
                if lcCount < threshold: # look for uncommon words
                    if word not in errors['ByBook']['All Books']['Words']['All Word Counts']: # then it ONLY occurs capitalized in some way
                        adjWord = getCapsList( word, lcCount, errors['ByBook']['All Books']['Words']['All Word Counts'] )[0]
                    uncommonWordCounts[adjWord] = lcCount
            if uncommonWordCounts: errors['ByBook']['All Books']['Words']['Uncommon Word Counts'] = uncommonWordCounts

        # Remove any books (and categories within books) that have nothing to report
        #   (making new dictionaries because the current ones belong to the book objects)
        for BBB,bookResults in list( errors['ByBook'].items() ):
            bookResults = { thisKey:{ anotherKey:something for anotherKey,something in results.items() if something } if isinstance( results, dict ) else results
                                for thisKey,results in bookResults.items() }
            bookResults = { thisKey:results for thisKey,results in bookResults.items() if results }
            if bookResults or BBB == 'All Books': errors['ByBook'][BBB] = bookResults
            else: del errors['ByBook'][BBB]

        # Add in anything that belongs to the whole Bible
        wholeBibleKeys = ['All Books']
        if len(errors['ByBook']) < 3: # Then 'All Books' doesn't get displayed, so it also has to go with the only book
            wholeBibleKeys += [BBB for BBB in errors['ByBook'] if BBB!='All Books'] or [BBB for BBB in self.books if BBB in givenBookList][:1]
        notKeptCounts, exportLines = getattr( self, 'notKeptCounts', None ), getExportsNotKeptLines( self, givenBookList )
        for BBB in wholeBibleKeys:
            bookResults = errors['ByBook'].get( BBB, {} )
            if notKeptCounts: # These ones were outside the books, e.g., in the file header
                combinedCounts = dict( bookResults.get( 'Loading', {} ).get( NOT_KEPT_KEY, {} ) )
                for description,count in notKeptCounts.items(): combinedCounts[description] = combinedCounts.get( description, 0 ) + count
                bookResults = { **bookResults, 'Loading':{ NOT_KEPT_KEY:sortNotKeptCounts( combinedCounts ) } }
            if exportLines: bookResults = { **bookResults, 'Exporting':{ EXPORTS_NOT_KEPT_KEY:exportLines } }
            if bookResults: errors['ByBook'][BBB] = bookResults

        # Put what wasn't kept after the lists of errors (but before all the long lists and counts)
        for BBB,bookResults in errors['ByBook'].items():
            firstResults = { thisKey:results for thisKey,results in bookResults.items() if thisKey.endswith( 'Errors' ) }
            firstResults.update( { thisKey:bookResults[thisKey] for thisKey in ('Loading','Exporting') if thisKey in bookResults } )
            errors['ByBook'][BBB] = { **firstResults, **bookResults }

    	# Remove any unnecessary empty categories
        for category in list( errors['ByCategory'].keys() ):
            if not errors['ByCategory'][category]:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "InternalBible.getCheckResults: Removing empty category", category, "from errors['ByCategory']" )
                del errors['ByCategory'][category]
        return errors
    # end of InternalBible.getCheckResults


    def makeErrorHTML( self, givenOutputFolder, givenBookList=None, titlePrefix=None, webPageTemplate=None ):
        """
        Gets the error dictionaries that were the result of the check
            and produce linked HTML pages in the given output folder.

        All pages are built with relative links.

        Returns the path to the index.html file
            or None if there was a problem.

        TODO: This needs a BIG clean-up and remove all BibleDropBox references.
                It seems that it's only called from Biblelator BibleNotesWindow.py and BibleResourceWindows.py
        """
        from datetime import datetime
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"makeErrorHTML( {givenOutputFolder!r}, {titlePrefix!r}, {webPageTemplate!r} )" )
        #logging.info( "Doing Bible checks…" )
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, "Doing Bible checks…" )

        errorDictionary = self.getCheckResults( givenBookList )
        if givenBookList is None: givenBookList = self.books.keys() # this is a dict

        # Note that this requires a CSS file called Overall.css
        if webPageTemplate is None:
            webPageTemplate = """<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-strict.dtd">
<html xmlns="http://www.w3.org/1999/xhtml">
<head>
<meta http-equiv="content-type" content="text/html;charset=UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<link rel="stylesheet" href="__TOP_PATH__Overall.css" type="text/css"/>
    <title>__TITLE__</title>
</head>

<body class="HTMLBody">
<div id="TopBar"><a href="__TOP_PATH__"><img class="Banner" height="120" src="__TOP_PATH__Logo/FG-Banner.jpg" alt="Top logo banner graphic"/></a>
    <h1 class="PageHeading">__HEADING__</h1></div>
<div id="MainContent">
    <div id="MainSection">
    __MAIN_PART__
    </div>
</div>

<div id="Footer">
    <p class="GeneratedNotice">This page automatically generated __DATE__ from a template created 2016-08-29</p>
    </p></div>
</body></html>
"""
        webPageTemplate = webPageTemplate.replace( '__DATE__', datetime.now().strftime('%Y-%m-%d') )

        defaultTopPath = ""

        # Make our own output folder
        outputFolder = os.path.join( givenOutputFolder, 'BOS_Check_Results/' )
        try: os.mkdir( outputFolder, 0o755 )
        except FileExistsError: pass # Must be redoing it
        pagesFolder = os.path.join( outputFolder, 'Pages/' )
        try: os.mkdir( pagesFolder, 0o755 )
        except FileExistsError: pass # Must be redoing it

        ourTitle = "Bible Checks"
        if titlePrefix is None: titlePrefix = self.abbreviation
        if titlePrefix: ourTitle = titlePrefix + ' ' + ourTitle

        if not errorDictionary: indexPart = "<p>No Bible errors found.</p>"
        else:
            BBBIndexPart, categoryIndexPart = "", ""
            BBBIndexPart += '<table>'
            if len(errorDictionary['ByBook']) < 3: # Assume there's only one BBB book, plus 'All Books'
                del errorDictionary['ByBook']['All Books']
            for BBB in errorDictionary['ByBook']: # Create an error page for each book (and for all books if there's more than one book)
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Have errors for", BBB )
                BBBPart = ""
                for thisKey in errorDictionary['ByBook'][BBB]:
                    if BibleOrgSysGlobals.debugFlag: assert isinstance( thisKey, str )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'ByBook', BBB, thisKey )
                    if errorDictionary['ByBook'][BBB][thisKey]:
                        BBBPart += f"<h1>{thisKey}</h1>"
                        if thisKey == 'Priority Errors': # it should be a list
                            if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByBook'][BBB][thisKey], list )
                            count, lastError, lastBk, lastCh, lastVs = 0, '', '', '', ''
                            #for priority,errorText,ref in sorted( errorDictionary['ByBook'][BBB][thisKey], reverse=True ): # Sorts by the first tuple value which is priority
                            for priority,errorText,ref in sorted( errorDictionary['ByBook'][BBB][thisKey], key=lambda theTuple: theTuple[0], reverse=True ): # Sorts by the first tuple value which is priority
                            #for priority,errorText,ref in errorDictionary['ByBook'][BBB][thisKey]: # Sorts by the first tuple value which is priority
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'BBB', priority,errorText,ref )
                                if BibleOrgSysGlobals.debugFlag: assert isinstance( priority, int ) and 0 <= priority <= 100
                                if BibleOrgSysGlobals.debugFlag: assert isinstance( errorText, str ) and errorText
                                if BibleOrgSysGlobals.debugFlag: assert isinstance( ref, tuple ) and len(ref)==3
                                bk, ch, vs = ref
                                if errorText != lastError:
                                    if count: BBBPart += '</p>'
                                    BBBPart += f"<p>{errorText} in {bk} {ch}:{vs}"
                                    count += 1
                                elif bk and bk!=lastBk: BBBPart += f"; {bk} {ch}:{vs}"
                                elif ch and ch!=lastCh: BBBPart += f"; {ch}:{vs}"
                                elif vs and vs!=lastVs: BBBPart += f",{vs}"
                                if count>=20 or priority<30:
                                    BBBPart += f"</p><p><small>Showing {count} out of {len(errorDictionary['ByBook'][BBB][thisKey])} priority errors</small></p>"
                                    break
                                if bk: lastBk = bk
                                if ch: lastCh = ch
                                if vs: lastVs = vs
                                lastError = errorText
                        elif thisKey.endswith('Errors'): # it should be a list
                            if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByBook'][BBB][thisKey], list )
                            for error in errorDictionary['ByBook'][BBB][thisKey]:
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "nice1", 'ByBook', BBB, thisKey, error )
                                if BibleOrgSysGlobals.debugFlag: assert isinstance( error, str )
                                BBBPart += f"<p>{error}</p>"
                        elif thisKey.endswith('List'): # it should be a list
                            NEVER_HAPPENS
                            if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByBook'][BBB][thisKey], list )
                            BBBPart += f"<h1>{thisKey}</h1>"
                            for error in errorDictionary['ByBook'][BBB][thisKey]:
                                if BibleOrgSysGlobals.debugFlag: assert isinstance( error, str )
                                BBBPart += f"<p>{error}</p>"
                        elif thisKey.endswith('Lines'): # it should be a list
                            NEVER_HAPPENS
                            if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByBook'][BBB][thisKey], list )
                        elif thisKey.endswith('Counts'): # it should be an ordered dict
                            NEVER_HAPPENS
                            if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByBook'][BBB][thisKey], dict )
                            for subCategory in errorDictionary['ByBook'][BBB][thisKey]:
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "subCategory1", subCategory )
                                if subCategory.endswith('Errors'):
                                    BBBPart += f"<h2>{subCategory}</h2>"
                                    for error in errorDictionary['ByBook'][BBB][thisKey][subCategory]:
                                        BBBPart += f"<p>{error}</p>"
                                elif subCategory.endswith('Counts'):
                                    BBBPart += f"<h2>{subCategory}</h2>" + "<p>"
                                    for something in sorted(errorDictionary['ByBook'][BBB][thisKey][subCategory]):
                                        BBBPart += f"&nbsp;<b>{something}</b>:&nbsp;{errorDictionary['ByBook'][BBB][thisKey][subCategory][something]}&nbsp;&nbsp; "
                                    BBBPart += "</p>"
                                else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "A weird 1" ); assert False, "We want to stop here"
                        else: # Have a category with subcategories
                            for secondKey in errorDictionary['ByBook'][BBB][thisKey]:
                                if errorDictionary['ByBook'][BBB][thisKey][secondKey]:
                                    if secondKey.endswith('Errors'): # it should be a list
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BBB Have ..Errors", BBB, thisKey, secondKey )
                                        if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByBook'][BBB][thisKey][secondKey], list )
                                        BBBPart += f"<h2>{secondKey}</h2>"
                                        for error in errorDictionary['ByBook'][BBB][thisKey][secondKey]:
                                            if BibleOrgSysGlobals.debugFlag: assert isinstance( error, str )
                                            BBBPart += f"<p>{error}</p>"
                                    elif secondKey.endswith('List'): # it should be a list
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BBB Have ..List", BBB, thisKey, secondKey, len(errorDictionary['ByBook'][BBB][thisKey][secondKey]), len(errorDictionary['ByBook'][BBB][thisKey][secondKey][0]) )
                                        if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByBook'][BBB][thisKey][secondKey], list )
                                        if secondKey == "Modified Marker List" and len(errorDictionary['ByBook'][BBB][thisKey][secondKey])>60: # Put onto a separate page
                                            ListPart = '<p>'
                                            for jj,entry in enumerate( errorDictionary['ByBook'][BBB][thisKey][secondKey] ):
                                                if BibleOrgSysGlobals.debugFlag: assert isinstance( entry, str )
                                                if thisKey=='USFMs' and secondKey=='Modified Marker List' and entry[0]=='[' and entry[-1]==']':
                                                    if BBB!='All Books': continue # Don't display the BBB book reference code
                                                    if BBB=='All Books' and jj: ListPart += "</p>\n<p>" # Start each new book on a new line
                                                ListPart += f"{entry} "
                                            ListPart += '</p>'
                                            webPage = webPageTemplate.replace( "__TITLE__", ourTitle+f" USFM {secondKey}" ).replace( "__HEADING__", ourTitle+f" USFM Bible {secondKey}" ) \
                                                        .replace( "__MAIN_PART__", ListPart ).replace( "__EXTRAS__", '' ) \
                                                        .replace( "__TOP_PATH__", defaultTopPath ).replace( '__SUB_PATH__', "/Software/" ).replace( '__SUB_SUB_PATH__', '/Software/BibleDropBox/' )
                                                        #.replace( "__TOP_PATH__", '../'*6 ).replace( '__SUB_PATH__', '../'*5 ).replace( '__SUB_SUB_PATH__', '../'*4 )
                                            webPageFilename = f"{BBB}_{secondKey.replace(' ','')}.html"
                                            with open( os.path.join(pagesFolder, webPageFilename), 'wt', encoding='utf-8' ) as myFile: # Automatically closes the file when done
                                                myFile.write( webPage )
                                            BBBPart += f'<p><a href="{webPageFilename}">{secondKey}</a></p>'
                                        else: # Just show it inline
                                            BBBPart += f"<h2>{secondKey}</h2><p>"
                                            for jj,entry in enumerate( errorDictionary['ByBook'][BBB][thisKey][secondKey] ):
                                                if BibleOrgSysGlobals.debugFlag: assert isinstance( entry, str )
                                                if thisKey=='USFMs' and secondKey=='Modified Marker List' and entry[0]=='[' and entry[-1]==']':
                                                    if BBB!='All Books': continue # Don't display the BBB book reference code
                                                    if BBB=='All Books' and jj: BBBPart += "</p>\n<p>" # Start each new book on a new line
                                                BBBPart += f"{entry} "
                                            BBBPart += '</p>'
                                    elif secondKey.endswith('Lines'): # it should be a list
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BBB Have ..Lines", BBB, thisKey, secondKey )
                                        if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByBook'][BBB][thisKey][secondKey], list )
                                        BBBPart += f"<h2>{secondKey}</h2><table>"
                                        for line in errorDictionary['ByBook'][BBB][thisKey][secondKey]: # Line them up nicely in a table
                                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"line {len(line)} {line!r}" )
                                            if BibleOrgSysGlobals.debugFlag: assert isinstance( line, str ) and line[-1]=="'"
                                            #if line[-1] != "'": vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, thisKey, secondKey, line )
                                            bits = line[:-1].split( " '", 1 ); assert len(bits) == 2 # Remove the final quote and split at the first quote
                                            if "Main Title 1" in bits[0]: bits[1] = "<b>" + bits[1] + "</b>"
                                            BBBPart += f"<tr><td>{bits[0]}</td><td>{bits[1]}</td></tr>" # Put in a table row
                                        BBBPart += '</table>'
                                    elif secondKey.endswith('Counts'): # it should be an ordered dict
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BBB Have ..Counts", BBB, thisKey, secondKey )
                                        if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByBook'][BBB][thisKey][secondKey], dict )
                                        if len(errorDictionary['ByBook'][BBB][thisKey][secondKey]) < 50: # Small list -- just include it in this page
                                            BBBPart += f"<h2>{secondKey}</h2>" + "<p>"
                                            for something, count in sorted( errorDictionary['ByBook'][BBB][thisKey][secondKey].items(), key=lambda theTuple: theTuple[0].lower() ): # Sort by lower-case values
                                                BBBPart += f"&nbsp;<b>{something}</b>:&nbsp;{count}&nbsp;&nbsp; "
                                            BBBPart += "</p>"
                                            BBBPart += f"<h2>{secondKey} (sorted by count)</h2>" + "<p>"
                                            for something, count in sorted( errorDictionary['ByBook'][BBB][thisKey][secondKey].items(), key=lambda theTuple: theTuple[1] ): # Sort by count
                                                BBBPart += f"&nbsp;<b>{something}</b>:&nbsp;{count}&nbsp;&nbsp; "
                                            BBBPart += "</p>"
                                        else: # Large list of counts -- put it on a separate page
                                            CountPart = ''
                                            for something,count in sorted( errorDictionary['ByBook'][BBB][thisKey][secondKey].items(), key=lambda theTuple: theTuple[0].lower() ): # Sort by lower-case values
                                                CountPart += f"&nbsp;<b>{something}</b>:&nbsp;{count}&nbsp;&nbsp; "
                                            webPage = webPageTemplate.replace( "__TITLE__", ourTitle+f" USFM {secondKey}" ).replace( "__HEADING__", ourTitle+f" USFM Bible {secondKey}" ) \
                                                        .replace( "__MAIN_PART__", CountPart ).replace( "__EXTRAS__", '' ) \
                                                        .replace( "__TOP_PATH__", defaultTopPath ).replace( '__SUB_PATH__', "/Software/" ).replace( '__SUB_SUB_PATH__', '/Software/BibleDropBox/' )
                                                        #.replace( "__TOP_PATH__", '../'*6 ).replace( '__SUB_PATH__', '../'*5 ).replace( '__SUB_SUB_PATH__', '../'*4 )
                                            webPageFilename = f"{BBB}_{secondKey.replace(' ','')}.html"
                                            with open( os.path.join(pagesFolder, webPageFilename), 'wt', encoding='utf-8' ) as myFile: # Automatically closes the file when done
                                                myFile.write( webPage )
                                            BBBPart += f'<p><a href="{webPageFilename}">{secondKey}</a></p>'
                                            CountPart = ''
                                            for something,count in sorted( errorDictionary['ByBook'][BBB][thisKey][secondKey].items(), key=lambda theTuple: theTuple[1] ): # Sort by count
                                                CountPart += f"&nbsp;<b>{something}</b>:&nbsp;{count}&nbsp;&nbsp; "
                                            webPage = webPageTemplate.replace( "__TITLE__", ourTitle+f" USFM {secondKey}" ).replace( "__HEADING__", ourTitle+f" USFM Bible {secondKey}" ) \
                                                        .replace( "__MAIN_PART__", CountPart ).replace( "__EXTRAS__", '' ) \
                                                        .replace( "__TOP_PATH__", defaultTopPath ).replace( '__SUB_PATH__', "/Software/" ).replace( '__SUB_SUB_PATH__', '/Software/BibleDropBox/' )
                                                        #.replace( "__TOP_PATH__", '../'*6 ).replace( '__SUB_PATH__', '../'*5 ).replace( '__SUB_SUB_PATH__', '../'*4 )
                                            webPageFilename = f"{BBB}_{secondKey.replace(' ','')}_byCount.html"
                                            with open( os.path.join(pagesFolder, webPageFilename), 'wt', encoding='utf-8' ) as myFile: # Automatically closes the file when done
                                                myFile.write( webPage )
                                            BBBPart += f'<p><a href="{webPageFilename}">{secondKey} (sorted by count)</a></p>'
                                    else: raise KeyError
                if BBBPart: # Create the error page for this book
                    webPage = webPageTemplate.replace( "__TITLE__", ourTitle ).replace( "__HEADING__", ourTitle+f" USFM Bible {BBB} Checks" ) \
                                .replace( "__MAIN_PART__", BBBPart ).replace( "__EXTRAS__", '' ) \
                                .replace( "__TOP_PATH__", defaultTopPath ).replace( '__SUB_PATH__', "/Software/" ).replace( '__SUB_SUB_PATH__', '/Software/BibleDropBox/' )
                                #.replace( "__TOP_PATH__", '../'*6 ).replace( '__SUB_PATH__', '../'*5 ).replace( '__SUB_SUB_PATH__', '../'*4 )
                    webPageFilename = f"{BBB}.html"
                    with open( os.path.join(pagesFolder, webPageFilename), 'wt', encoding='utf-8' ) as myFile: # Automatically closes the file when done
                        myFile.write( webPage )
                    #BBBIndexPart += f'<p>Errors for book <a href="{webPageFilename}">{BBB}</a></p>'
                    if BBB == 'All Books': BBBIndexPart += f'<tr><td><a href="{webPageFilename}">ALL</a></td><td>All Books</td></tr>'
                    else: BBBIndexPart += f'<tr><td><a href="{webPageFilename}">{BBB}</a></td><td>{self.getAssumedBookName(BBB)}</td></tr>'
            BBBIndexPart += '</table>'
            categoryIndexPart += '<table>'
            for category in errorDictionary['ByCategory']: # Create an error page for each book (and for all books)
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "ProcessUSFMUploads.makeErrorHTML: Processing category", category, "…" )
                categoryPart = ""
                categoryPart += f"<h1>{category}</h1>"
                if category == 'Priority Errors': # it should be a list
                    if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByCategory'][category], list )
                    count, lastError, lastBk, lastCh, lastVs = 0, '', '', '', ''
                    #for priority,errorText,ref in sorted( errorDictionary['ByCategory'][category], reverse=True ): # Sorts by the first tuple value which is priority
                    for priority,errorText,ref in sorted( errorDictionary['ByCategory'][category], key=lambda theTuple: theTuple[0], reverse=True ): # Sorts by the first tuple value which is priority
                    #for priority,errorText,ref in errorDictionary['ByCategory'][category]: # Sorts by the first tuple value which is priority
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'cat', priority,errorText,ref )
                        if BibleOrgSysGlobals.debugFlag: assert isinstance( priority, int ) and 0 <= priority <= 100
                        if BibleOrgSysGlobals.debugFlag: assert isinstance( errorText, str ) and errorText
                        if BibleOrgSysGlobals.debugFlag: assert isinstance( ref, tuple ) and len(ref)==3
                        bk, ch, vs = ref
                        if errorText != lastError:
                            if count: categoryPart += '</p>'
                            categoryPart += f"<p>{errorText} in {bk} {ch}:{vs}"
                            count += 1
                        elif bk and bk!=lastBk: categoryPart += f"; {bk} {ch}:{vs}"
                        elif ch and ch!=lastCh: categoryPart += f"; {ch}:{vs}"
                        elif vs and vs!=lastVs: categoryPart += f",{vs}"
                        if count>=50:
                            categoryPart += f"</p><p><small>Showing {count} out of {len(errorDictionary['ByCategory'][category])} priority errors</small></p>"
                            break
                        if bk: lastBk = bk
                        if ch: lastCh = ch
                        if vs: lastVs = vs
                        lastError = errorText
                elif category.endswith('Errors'): # it should be a list
                    if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByCategory'][category], list )
                    for error in errorDictionary['ByCategory'][category]:
                        if BibleOrgSysGlobals.debugFlag: assert isinstance( error, str )
                        categoryPart += f"<p>{error}</p>"
                elif category.endswith('Counts'): # it should be an ordered dict
                    NEVER_HAPPENS
                    for thisKey in errorDictionary['ByCategory'][category]:
                        if thisKey.endswith('Errors'): # it should be a list
                            if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByCategory'][category][thisKey], list )
                            categoryPart += f"<h1>{thisKey}</h1>"
                            for error in errorDictionary['ByCategory'][category][thisKey]:
                                if BibleOrgSysGlobals.debugFlag: assert isinstance( error, str )
                                categoryPart += f"<p>{error}</p>"
                        elif thisKey.endswith('Counts'): # it should be a list
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Counts key", thisKey )
                            categoryPart += f"<h1>{thisKey}</h1>"
                            if isinstance( errorDictionary['ByCategory'][category][thisKey], list ): # always true
                            #    for error in errorDictionary['ByCategory'][category][thisKey]:
                            #        if BibleOrgSysGlobals.debugFlag: assert isinstance( error, str )
                            #        categoryPart += f"<p>{error}</p>"
                            #elif isinstance( errorDictionary['ByCategory'][category][thisKey], dict ):
                                for subCategory in errorDictionary['ByCategory'][category][thisKey]:
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, subCategory )
                                    if subCategory.endswith('Errors'):
                                        categoryPart += f"<h2>{subCategory}</h2>"
                                        for error in errorDictionary['ByCategory'][category][BBB][subCategory]:
                                            categoryPart += f"<p>{error}</p>"
                                    elif subCategory.endswith('Counts'):
                                        categoryPart += f"<h2>{subCategory}</h2>" + "<p>"
                                        for something in sorted(errorDictionary['ByCategory'][category][BBB][subCategory]):
                                            categoryPart += f"{something}:{errorDictionary['ByCategory'][category][BBB][subCategory][something]} "
                                        categoryPart += "</p>"
                                    else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "A weird 2" ); assert False, "We want to stop here"
                        else:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Have left-over thisKey", thisKey )
                            continue # ignore for now temp …
                            raise KeyError# it wasn't a list or a dictionary
                else: # it's a subcategory
                    for thisKey in errorDictionary['ByCategory'][category]:
                        if thisKey.endswith('Errors'): # it should be a list
                            if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByCategory'][category][thisKey], list )
                            categoryPart += f"<h1>{thisKey}</h1>"
                            for error in errorDictionary['ByCategory'][category][thisKey]:
                                if BibleOrgSysGlobals.debugFlag: assert isinstance( error, str )
                                categoryPart += f"<p>{error}</p>"
                        elif thisKey.endswith('List'): # it should be a list
                            if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByCategory'][category][thisKey], list )
                            categoryPart += f"<h2>{thisKey}</h2><p>"
                            for jj,entry in enumerate( errorDictionary['ByCategory'][category][thisKey] ):
                                if BibleOrgSysGlobals.debugFlag: assert isinstance( entry, str )
                                if thisKey=='Modified Marker List' and entry[0]=='[' and entry[-1]==']' and jj:
                                    categoryPart += "</p>\n<p>" # Start each new book on a new line
                                categoryPart += f"{entry} "
                            categoryPart += '</p>'
                        elif thisKey.endswith('Lines'): # it should be a list
                            if BibleOrgSysGlobals.debugFlag: assert isinstance( errorDictionary['ByCategory'][category][thisKey], list )
                            categoryPart += f"<h2>{thisKey}</h2><table>"
                            for line in errorDictionary['ByCategory'][category][thisKey]: # Line them up nicely in a table
                                if BibleOrgSysGlobals.debugFlag: assert isinstance( line, str ) and line[-1]=="'"
                                bits = line[:-1].split( " '", 1 ); assert len(bits) == 2 # Remove the final quote and split at the first quote
                                if "Main Title 1" in bits[0]: bits[1] = "<b>" + bits[1] + "</b>"
                                categoryPart += f"<tr><td>{bits[0]}</td><td>{bits[1]}</td></tr>" # Put in a table row
                            categoryPart += '</table>'
                        elif thisKey.endswith('Counts'): # it should be a list
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Counts key", thisKey )
                            categoryPart += f"<h1>{thisKey}</h1>"
                            if isinstance( errorDictionary['ByCategory'][category][thisKey], list ): # always true
                            #    for error in errorDictionary['ByCategory'][category][thisKey]:
                            #        if BibleOrgSysGlobals.debugFlag: assert isinstance( error, str )
                            #        categoryPart += f"<p>{error}</p>"
                            #elif isinstance( errorDictionary['ByCategory'][category][thisKey], dict ):
                                for subCategory in errorDictionary['ByCategory'][category][thisKey]:
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, subCategory )
                                    if subCategory.endswith('Errors'):
                                        categoryPart += f"<h2>{subCategory}</h2>"
                                        for error in errorDictionary['ByCategory'][category][BBB][subCategory]:
                                            categoryPart += f"<p>{error}</p>"
                                    elif subCategory.endswith('Counts'):
                                        categoryPart += f"<h2>{subCategory}</h2>" + "<p>"
                                        for something in sorted(errorDictionary['ByCategory'][category][BBB][subCategory]):
                                            categoryPart += f"{something}:{errorDictionary['ByCategory'][category][BBB][subCategory][something]} "
                                        categoryPart += "</p>"
                                    else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "A weird 2" ); assert False, "We want to stop here"
                        else:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Have left-over thisKey", thisKey )
                            continue # ignore for now temp …
                            raise KeyError# it wasn't a list or a dictionary
                if categoryPart: # Create the error page for this catebory
                    webPage = webPageTemplate.replace( "__TITLE__", ourTitle ).replace( "__HEADING__", ourTitle+f" USFM Bible {BBB} Checks" ) \
                                .replace( "__MAIN_PART__", categoryPart ).replace( "__EXTRAS__", '' ) \
                                .replace( "__TOP_PATH__", defaultTopPath ).replace( '__SUB_PATH__', "/Software/" ).replace( '__SUB_SUB_PATH__', '/Software/BibleDropBox/' )
                                #.replace( "__TOP_PATH__", '../'*6 ).replace( '__SUB_PATH__', '../'*5 ).replace( '__SUB_SUB_PATH__', '../'*4 )
                    webPageFilename = f"{category}.html"
                    with open( os.path.join(pagesFolder, webPageFilename), 'wt', encoding='utf-8' ) as myFile: # Automatically closes the file when done
                        myFile.write( webPage )
                    categoryCommentDict = { 'Priority Errors': 'Errors that the program thinks are most important',
                                            'Load Errors': 'Errors discovered when loading the USFM files',
                                            'Fix Text Errors': 'Errors found in the actual text',
                                            'USFM Version Errors': 'Markers that were added to USFM after the version that the file uses',
                                            'Versification Errors': 'Errors with the chapter and verse numbers',
                                            'USFMs': 'Errors to do with the Unified Standard Format Markers',
                                            'Validation Errors': 'Errors found on detailed checking of the USFMs',
                                            'Words': 'Possible spelling and other word errors and counts',
                                            'Characters': 'Possible punctuation and other character errors and counts',
                                            'Notes': 'Footnote and cross-reference errors and counts',
                                            'Headings': 'Titles, section headers and section cross-references',
                                            'Introduction': 'Errors in the introductory section',
                                            'Added Formatting': 'Placement of section headings and paragraph breaks, etc.',
                                            'Speech Marks': 'Possible errors to do with placement of quote marks',
                                        }
                    categoryIndexPart += '<tr><td><a href="{}">{}</a></td><td>{}</td></tr>'.format( webPageFilename, category, categoryCommentDict[category] if category in categoryCommentDict else '' )
            categoryIndexPart += '</table>'
        indexPart = ""
        help1Part = '<p>Note that the checking program does make some changes to some USFM markers internally, e.g., <b>\\s</b> will be converted internally to <b>\\s1</b>, and <b>\\q</b> to <b>\\q1</b>. ' + \
                        'You may need to be aware of this when comparing these messages with the actual codes present in your files.</p>'
        help2Part = '<p><b>Errors</b> entries give lists of possible errors and warnings. <b>Priority Errors</b> is our attempt for the program to pick out the more serious errors in your work—the same information is also available in the other lists of Errors.</p>' + \
                    '<p><b>Lines</b> entries list all lines in certain categories (such as titles or headings) so that you can visually check through the lists in order to see how consistent you have been throughout your work.</p>' + \
                    '<p><b>List</b> entries also list similar items for you to scan through. The <b>Modified Marker List</b> gives you a quick way to scan through all of the main USFM markers used in your file—if a marker occurs several times in a row, it only lists it once.</p>' + \
                    '<p><b>Counts</b> entries list counts of characters and words, etc. and are usually provided sorted in different ways. It’s often helpful to look at items that only occur one or two times in your work as they might indicate possible mistakes.</p>' + \
                    '<p><b>Information Not Kept Counts</b> entries show what was in your files that this software isn’t able to store, so it won’t be in anything that’s produced from them. They’re not errors in your files.</p>' + \
                    '<p>We are still working on improving error detection, removing false alarms, and better prioritising the errors and warnings. If you have any suggestions, feel free to let us know. Thanks.</p>'
        if BBBIndexPart: # Create the by book index page
            BBBIndexPart += f'<small>{help1Part}</small>'
            webPage = webPageTemplate.replace( "__TITLE__", ourTitle ).replace( "__HEADING__", ourTitle + " by Book" ) \
                        .replace( "__MAIN_PART__", BBBIndexPart ).replace( "__EXTRAS__", '' ) \
                        .replace( "__TOP_PATH__", defaultTopPath ).replace( '__SUB_PATH__', "/Software/" ).replace( '__SUB_SUB_PATH__', '/Software/BibleDropBox/' )
                        #.replace( "__TOP_PATH__", '../'*6 ).replace( '__SUB_PATH__', '../'*5 ).replace( '__SUB_SUB_PATH__', '../'*4 )
            webPageFilename = "BBBIndex.html"
            with open( os.path.join(pagesFolder, webPageFilename), 'wt', encoding='utf-8' ) as myFile: # Automatically closes the file when done
                myFile.write( webPage )
            if len(givenBookList) == 1:
                #indexPart += f'<p><a href="{"All Books.html"}">All books</a></p>'
                pass
            else:
                indexPart += f'<p><a href="{"All Books.html"}">All books</a></p>'
                indexPart += f'<p><a href="{webPageFilename}">By Bible book</a></p>'
        if categoryIndexPart: # Create the by category index page
            webPage = webPageTemplate.replace( "__TITLE__", ourTitle ).replace( "__HEADING__", ourTitle + " by Category" ) \
                        .replace( "__MAIN_PART__", categoryIndexPart ).replace( "__EXTRAS__", '' ) \
                        .replace( "__TOP_PATH__", defaultTopPath ).replace( '__SUB_PATH__', "/Software/" ).replace( '__SUB_SUB_PATH__', '/Software/BibleDropBox/' )
                        #.replace( "__TOP_PATH__", '../'*6 ).replace( '__SUB_PATH__', '../'*5 ).replace( '__SUB_SUB_PATH__', '../'*4 )
            webPageFilename = "categoryIndex.html"
            with open( os.path.join(pagesFolder, webPageFilename), 'wt', encoding='utf-8' ) as myFile: # Automatically closes the file when done
                myFile.write( webPage )
            indexPart += f'<p><a href="{webPageFilename}">By error category</a></p>'
        if indexPart:
            # Create the main index page
            if BBBIndexPart.count('<tr>') + categoryIndexPart.count('<tr>') < 10: # Let's just combine them (ignoring the two files already written above)
                indexPart = "<h1>By Bible book</h1>" + BBBIndexPart + "<h1>By error category</h1>" + categoryIndexPart
            if (summary := self.getNotKeptSummary( maxDescriptions=10 )):
                indexPart += f'<p>{summary}</p><p><small>These were in the files that were loaded, but this software isn’t able to store them (so they won’t be in any exports).</small></p>'
            indexPart += f'<small>{help2Part}</small>'
            webPage = webPageTemplate.replace( "__TITLE__", ourTitle ).replace( "__HEADING__", ourTitle ) \
                        .replace( "__MAIN_PART__", indexPart ).replace( "__EXTRAS__", '' ) \
                        .replace( "__TOP_PATH__", defaultTopPath ).replace( '__SUB_PATH__', "/Software/" ).replace( '__SUB_SUB_PATH__', '/Software/BibleDropBox/' )
                        #.replace( "__TOP_PATH__", '../'*6 ).replace( '__SUB_PATH__', '../'*5 ).replace( '__SUB_SUB_PATH__', '../'*4 )
            webPageFilename = "index.html"
            webPagePath = os.path.join( pagesFolder, webPageFilename )
            if BibleOrgSysGlobals.verbosityLevel>3: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Writing error checks web index page at {webPagePath}" )
            with open( webPagePath, 'wt', encoding='utf-8' ) as myFile: # Automatically closes the file when done
                myFile.write( webPage )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Test web page at {webPageURL}" )

        return webPagePath if len(indexPart) > 0 else None
    # end of InternalBible.makeErrorHTML


    def getNumChapters( self, BBB:BookCode ) -> int:
        """
        Returns the number of chapters (int) in the given book.
        Returns None if we don't have that book.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"getNumChapters( {BBB} )" )
        assert len(BBB) == 3

        #if 'KJV' not in self.sourceFolder and BBB in self.triedLoadingBook: assert False, "We want to stop here"
        if not bos_books_codes_py.is_valid_bos_book_code( BBB ): raise KeyError
        self.loadBookIfNecessary( BBB )
        if BBB in self:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "getNumChapters", self, self.books[BBB].getNumChapters() )
            return self.books[BBB].getNumChapters()
        # else return None
    # end of InternalBible.getNumChapters


    def getNumVerses( self, BBB:BookCode, C:str|int ) -> int:
        """
        Returns the number of verses (int) in the given book and chapter.
        Returns None if we don't have that book.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"getNumVerses( {BBB}, {C=} )" )
        assert len(BBB) == 3

        if not bos_books_codes_py.is_valid_bos_book_code( BBB ): raise KeyError
        self.loadBookIfNecessary( BBB )
        if BBB in self:
            # NOTE: The next call will handle type conversion for the C parameter -- no need to do it here as well
            # if isinstance( C, int ): # Just double-check the parameter
            #     logging.debug( f"InternalBible.getNumVerses() was passed an integer chapter instead of a string with {BBB} {C}" )
            #     C = str( C )
            return self.books[BBB].getNumVerses( C )
    # end of InternalBible.getNumVerses


    def getContextVerseData( self, BCVReference:SimpleVerseKey|tuple[str,str,str,str], strict:bool|None=False, complete:bool|None=False ) -> tuple[InternalBibleEntryList,list[str]]|None:
        """
        Search for a Bible reference
            and return a 2-tuple containing
                the Bible text (in a InternalBibleEntryList)
                along with the context.

        Expects a SimpleVerseKey for the parameter
            but also copes with a (B,C,V,S) tuple.
        If the tuple is only (B,C), then it fetches the data for the entire chapter.

        Returns None if there is no information for this book.
        Raises a KeyError if there is no such CV reference.

        If the strict flag is not set, we try to remove any letter suffix
            and/or to search verse ranges for a match.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"InternalBible.getContextVerseData( {BCVReference} ) for {self.name}" )

        if isinstance( BCVReference, tuple ): BBB = BCVReference[0]
        elif isinstance( BCVReference, SimpleVerseKey ): BBB = BCVReference.getBBB()
        else: BBB = BCVReference.split('_',1)[0] # Assume it's a string
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", BBB in self.books )
        self.loadBookIfNecessary( BBB )
        if BBB in self.books:
            return self.books[BBB].getContextVerseData( BCVReference, strict, complete )
        else:
            logging.warning( f"InternalBible.getContextVerseData( {BCVReference} ): {self.name} doesn't have {BBB}" )
        # return self.books[BBB].getContextVerseData( BCVReference, strict, complete )
    # end of InternalBible.getContextVerseData


    def getPassageData(self, references, *, chapterCache=None, combineAdjacent:bool=False):
        """Retrieve an ordered group of native (BBB,C,V[,S]) references.

        V can be a native label such as '21-22', '4b', '4a-4b', or '3,1'.
        Ranges expand within one chapter; lists retain only their stated order.
        Use a separate S only with a numeric V. Numeric ranges are bounded to
        10000 addresses. Invalid labels raise ValueError before loading text.

        Returns a tuple of PassagePortion(reference, entries, context), fetching
        the entire group before returning. Numeric bridges are returned once;
        whole verses include all stored suffixes and explicit suffixes must
        exist. Disjoint portions retain request order. combineAdjacent joins only
        consecutive native addresses within a chapter. Entries/context are copies.

        No versification declaration is needed for native access. Use the legacy
        getContextVerseData for editorial introductions or whole books/chapters.
        MissingPassageBookError/MissingPassageVerseError derive from KeyError.
        An optional caller-owned chapterCache may be reused while Bible text is
        unchanged; clear it after reload/edit and do not persist it in a pickle.
        """
        from BibleOrgSys.Internals.InternalBiblePassages import get_passage_data
        return get_passage_data(self, references,
            chapter_cache=chapterCache, combine_adjacent=combineAdjacent)


    def getMappedPassage(self, sourceSystem, references, *, chapterCache=None, combineAdjacent:bool=False, expandGroups:bool=False, allowAbsent:bool=False):
        """Map a complete external passage into this Bible and retrieve its text.

        sourceSystem is a name, BibleVersificationSystem, or another Bible.
        Returns MappedBiblePassage with .mapping (including provenance) and
        .portions (see getPassageData). Non-exact conversions raise a specific
        VersificationMappingError before loading text. Missing text raises
        KeyError; an incomplete passage is never returned as a successful result.

        expandGroups=True retrieves complete indivisible mapping/stored groups.
        mapping.requested_references retains the original selection, while
        mapping.source_references describes the complete source coverage. Use
        mapping.is_expanded to label combined text; native_references describes
        the actual stored verse labels. Native entries/word identifiers are kept.

        allowAbsent=True (2026-10-22) permits only reviewed source addresses
        explicitly declared NO_REFERENCE_COUNTERPART to be omitted. The result
        then has PARTIAL status, preserved diagnostics, and a nonempty
        absent_source_references tuple. Callers must label that absence. All
        other non-exact mappings and missing text still raise; default is strict.

        References use the profiles' BOS book identities. Edition-specific
        storage aliases are not inferred; adapt references explicitly and use
        getPassageData when an import uses different physical book identities.
        """
        from BibleOrgSys.Internals.InternalBiblePassages import get_mapped_passage
        return get_mapped_passage(self, sourceSystem, references,
            chapter_cache=chapterCache, combine_adjacent=combineAdjacent, expand_groups=expandGroups, allow_absent=allowAbsent)


    def getContextVerseDataRange( self, startBCVReference:SimpleVerseKey|tuple[str,str,str,str], endBCVReference:SimpleVerseKey|tuple[str,str,str,str], strict:bool=True ) -> tuple[InternalBibleEntryList,list[str]]|None:
        """
        Search for a Bible reference
            and return a 2-tuple containing
                the Bible text (in a InternalBibleEntryList)
                along with the context.

        Expects a SimpleVerseKey for the parameter
            but also copes with a (B,C,V,S) tuple.
        If the tuple is only (B,C), then it fetches the data for the entire chapter.

        Returns None if there is no information for this book.
        Raises a KeyError if there is no such CV reference.

        If the strict flag is not set, we try to remove any letter suffix
            and/or to search verse ranges for a match.

        Capable of handling ranges across books, e.g., '1Sam 16:1–1Ki 2:11'
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"InternalBible.getContextVerseDataRange( {startBCVReference}, {endBCVReference}, {strict=} ) for {self.name}" )

        if isinstance( startBCVReference, tuple ): startBBB = startBCVReference[0]
        else: startBBB = startBCVReference.getBBB() # Assume it's a SimpleVerseKey object
        if isinstance( endBCVReference, tuple ): endBBB = endBCVReference[0]
        else: endBBB = endBCVReference.getBBB() # Assume it's a SimpleVerseKey object
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", BBB in self.books )
        self.loadBookIfNecessary( startBBB )
        if endBBB != startBBB:
            self.loadBookIfNecessary( endBBB )

        if startBBB in self.books and endBBB in self.books:
            if endBBB == startBBB: # most common case
                return self.books[startBBB].getContextVerseDataRange( startBCVReference, endBCVReference, strict=strict )
            else: # sometimes they can be different books
                verseEntryList1, contextList1 = self.books[startBBB].getContextVerseDataRange( startBCVReference, (startBBB,'999','999'), strict=strict )
                verseEntryList2, _contextList2 = self.books[startBBB].getContextVerseDataRange( (endBBB,'1','1'), endBCVReference, strict=strict )
                return verseEntryList1+verseEntryList2, contextList1
        else:
            logging.warning( f"InternalBible.getContextVerseDataRange( {startBCVReference}, {endBCVReference}, {strict=} ): {self.name} doesn't have {startBBB}{'' if endBBB==startBBB else f' or {endBBB}'}" )
    # end of InternalBible.getContextVerseDataRange


    def getVerseDataList( self, BCVReference:SimpleVerseKey|tuple[str,str,str,str] ) -> InternalBibleEntryList|None:
        """
        Return (USFM-like) verseData (InternalBibleEntryList -- a specialised list).

        Returns None if there is no information for this book.
        Raises a KeyError if there is no CV reference.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"InternalBible.getVerseDataList( {BCVReference} )" )
        result = self.getContextVerseData( BCVReference )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  gVD", self.name, BCVReference, verseData )
        if result is None:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                dPrint( 'Info', DEBUGGING_THIS_MODULE, f"InternalBible.getVerseDataList: no VerseData for {self.name} {BCVReference} got {result}" )
            #if BibleOrgSysGlobals.debugFlag: assert BCVReference.getChapterNumStr()=='0' or BCVReference.getVerseNumStr()=='0' # Why did we get nothing???
        else:
            verseData, _context = result
            assert isinstance( verseData, InternalBibleEntryList )
            if BibleOrgSysGlobals.debugFlag:
                assert isinstance( _context, list )
                # The following numbers include end markers, i.e., \q1 xyz becomes q1,p~ xyz,¬q1
                if len(verseData)<1 or len(verseData)>30: dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "IB:vdLen", len(verseData), self.abbreviation, BCVReference )
                if len(verseData)>35: dPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseData )
                if self.abbreviation not in ('mhl','sua',): # This version has Matt 1:1-11 combined! 57 entries
                    assert 1 <= len(verseData) <= 35 # Smallest is just a chapter number line
            return verseData
    # end of InternalBible.getVerseDataList


    def getVerseText( self, BCVReference, fullTextFlag:bool=False, includeNonCanonical:bool=True ) -> str:
        """
        First miserable attempt at converting (USFM-like) verseData into a string.

        Gets cleanText (no notes) unless fullTextFlag is specified.

        Uses uncommon Unicode symbols to represent various formatted styles

        Raises a KeyError if the BCVReference isn't found/valid.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"InternalBible.getVerseText( {BCVReference}, {fullTextFlag=}, {includeNonCanonical=} )" )

        result = self.getContextVerseData( BCVReference )
        if result is not None:
            verseData, _context = result
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "gVT", self.name, BCVReference, verseData )
            assert isinstance( verseData, InternalBibleEntryList )
            #if BibleOrgSysGlobals.debugFlag: assert 1 <= len(verseData) <= 5
            verseText, firstWord = '', False
            for entry in verseData:
                marker, cleanText = entry.getMarker(), entry.getOriginalText() if fullTextFlag else entry.getCleanText()
                if marker[0] == '¬': pass # Ignore end markers
                elif marker == 'id': verseText += 'ID: ' + cleanText
                elif marker == 'c': pass # Ignore
                elif marker == 'c~': pass # Ignore text after chapter marker
                elif marker == 'c#': pass # Ignore print chapter number
                elif marker == 'cl': pass # Ignore cl markers AFTER the '\c 1' marker (the text for the individual chapter/psalm heading)
                elif marker == 'v=': pass # Ignore the verse number (not to be printed) that the next field(s) (usually a section heading) logically belong together with
                # TODO: Why do these few paragraph markers have closing characters after them ???
                elif marker == 'd': verseText += '⌂' + cleanText + '⌂'
                elif marker == 's1':
                    if includeNonCanonical: verseText += '¹' + cleanText + '¹' # Superscripts
                elif marker == 's2':
                    if includeNonCanonical: verseText += '²' + cleanText + '²'
                elif marker == 's3':
                    if includeNonCanonical: verseText += '³' + cleanText + '³'
                elif marker == 's4':
                    if includeNonCanonical: verseText += '⁴' + cleanText + '⁴'
                elif marker == 'p': verseText += '¶' + cleanText
                elif marker == 'q1': verseText += '₁' + cleanText # Subscripts
                elif marker == 'q2': verseText += '₂' + cleanText
                elif marker == 'q3': verseText += '₃' + cleanText
                elif marker == 'q4': verseText += '₄' + cleanText
                elif marker == 'm': verseText += '§' + cleanText
                elif marker == 'mi1': verseText += '◊' + cleanText
                elif marker == 'li1': verseText += '•' + cleanText
                elif marker == 'li2': verseText += '◦' + cleanText
                elif marker == 'v': firstWord = True # Ignore
                elif marker == 'v~': verseText += cleanText
                # elif marker == 'XXXp~': verseText += cleanText
                elif marker == 'vw': # What's this ???
                    verseText = f"{verseText}{'' if firstWord else ' '}{cleanText}"
                    firstWord = False
                else: logging.warning( f"InternalBible.getVerseText Unknown marker '{marker}'='{cleanText}'" )
            return verseText
    # end of InternalBible.getVerseText function


    def findText( self, optionsDict ):
        """
        Search the internal Bible for the given text which is contained in a dictionary of options.
            Search string must be in optionsDict['findText'].
            (We add default options for any missing ones as well as updating the 'findHistoryList'.)

        Assumes that all Bible books are already loaded.

        Always returns three values:.
            1/ The updated dictionary of all parameters, i.e., updated optionsDict
            2/ The result summary dict, containing the following entries:
                searchedBookList, foundBookList
            3/ A list with (zero or more) search results
                being 4-tuples or 5-tuples for caseless searches.

        For the normal search, the 4-tuples are:
            SimpleVerseKey, marker (none if v~), contextBefore, contextAfter
        If the search is caseless, the 5-tuples are:
            SimpleVerseKey, marker (none if v~), contextBefore, foundWordForm, contextAfter

        NOTE: ignoreDiacriticsFlag uses BibleOrgSysGlobals.removeAccents() which might not be general enough for all languages.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"findText( {optionsDict} )" )
        if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
            assert 'findText' in optionsDict

        optionsList = ( 'parentWindow', 'parentBox', 'givenBible', 'workName',
                'findText', 'findHistoryList', 'wordMode', 'caselessFlag', 'ignoreDiacriticsFlag',
                'includeIntroFlag', 'includeMainTextFlag', 'includeMarkerTextFlag', 'includeExtrasFlag',
                'contextLength', 'bookList', 'chapterList', 'markerList', 'regexFlag',
                'currentBCV', )
        for someKey in optionsDict:
            if someKey not in optionsList:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"findText warning: unexpected {someKey!r} option = {optionsDict[someKey]!r}" )
                if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

        # Go through all the given options
        if 'workName' not in optionsDict: optionsDict['workName'] = self.getAName( abbrevFirst=True )
        if 'findHistoryList' not in optionsDict: optionsDict['findHistoryList'] = [] # Oldest first
        if 'wordMode' not in optionsDict: optionsDict['wordMode'] = 'Any' # or 'Whole' or 'EndsWord' or 'Begins' or 'EndsLine'
        if 'caselessFlag' not in optionsDict: optionsDict['caselessFlag'] = True
        if 'ignoreDiacriticsFlag' not in optionsDict: optionsDict['ignoreDiacriticsFlag'] = False
        if 'includeIntroFlag' not in optionsDict: optionsDict['includeIntroFlag'] = True
        if 'includeMainTextFlag' not in optionsDict: optionsDict['includeMainTextFlag'] = True
        if 'includeMarkerTextFlag' not in optionsDict: optionsDict['includeMarkerTextFlag'] = False
        if 'includeExtrasFlag' not in optionsDict: optionsDict['includeExtrasFlag'] = False
        if 'contextLength' not in optionsDict: optionsDict['contextLength'] = 30 # each side
        if 'bookList' not in optionsDict: optionsDict['bookList'] = 'ALL' # or BBB or a list
        if 'chapterList' not in optionsDict: optionsDict['chapterList'] = None
        if 'markerList' not in optionsDict: optionsDict['markerList'] = None
        optionsDict['regexFlag'] = False

        if BibleOrgSysGlobals.debugFlag:
            if optionsDict['chapterList']: assert optionsDict['bookList'] is None or len(optionsDict['bookList']) == 1 \
                                or optionsDict['chapterList'] == [0] # Only combinations that make sense
            assert '\r' not in optionsDict['findText'] and '\n' not in optionsDict['findText']
            assert optionsDict['wordMode'] in ( 'Any', 'Whole', 'Begins', 'EndsWord', 'EndsLine', )
            if optionsDict['wordMode'] != 'Any': assert ' ' not in optionsDict['findText']
            if optionsDict['markerList']:
                assert isinstance( optionsDict['markerList'], list )
                assert not optionsDict['includeIntroFlag']
                assert not optionsDict['includeMainTextFlag']
                assert not optionsDict['includeMarkerTextFlag']
                assert not optionsDict['includeExtrasFlag']

        ourMarkerList = []
        if optionsDict['markerList']:
            for marker in optionsDict['markerList']:
                ourMarkerList.append( usfm_markers_py.to_standard_marker( marker ) )

        ourFindText = optionsDict['findText']
        # Save the search history (with the 'regex:' text still prefixed if applicable)
        try: optionsDict['findHistoryList'].remove( ourFindText )
        except ValueError: pass
        optionsDict['findHistoryList'].append( ourFindText ) # Make sure it goes on the end

        if ourFindText.lower().startswith( 'regex:' ):
            optionsDict['regexFlag'] = True
            ourFindText = ourFindText[6:]
            compiledFindText = re.compile( ourFindText )
        if optionsDict['ignoreDiacriticsFlag']: ourFindText = BibleOrgSysGlobals.removeAccents( ourFindText )
        if optionsDict['caselessFlag']: ourFindText = ourFindText.lower()
        searchLen = len( ourFindText )
        if BibleOrgSysGlobals.debugFlag: assert searchLen
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Searching for {ourFindText!r} in {len(self)} loaded books" )

        # Now do the actual search
        resultSummaryDict = { 'searchedBookList':[], 'foundBookList':[], }
        resultList = [] # Contains 4-tuples or 5-tuples -- first entry is the SimpleVerseKey
        for BBB,bookObject in self.books.items():
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  findText: got book {BBB}" )
            if optionsDict['bookList'] is None or optionsDict['bookList']=='ALL' or BBB in optionsDict['bookList']:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  findText: will search book {BBB}" )
                #self.loadBookIfNecessary( BBB )
                resultSummaryDict['searchedBookList'].append( BBB )
                C, V = '-1', '-1' # So first/id line starts at -1:0
                marker = None
                for lineEntry in bookObject:
                    if marker in BibleOrgSysGlobals.USFMParagraphMarkers:
                        lastParagraphMarker = marker

                    marker, cleanText = lineEntry.getMarker(), lineEntry.getCleanText()
                    if marker[0] == '¬': continue # we'll always ignore these added lines
                    if marker in ('headers','intro','chapters'): continue # we'll always ignore these added lines
                    if marker == 'c': C, V = cleanText, '0'
                    elif marker == 'v': V = cleanText
                    elif C == '-1' and marker not in ('headers','intro'): V = str( int(V) + 1 )
                    if ourMarkerList:
                        if marker not in ourMarkerList and not (marker in ('v~','XXXp~') and lastParagraphMarker in ourMarkerList):
                            continue
                    elif C=='-1' and not optionsDict['includeIntroFlag']: continue
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Searching in {BBB} {C}:{V} {marker} = {cleanText}" )

                    if optionsDict['chapterList'] is None \
                    or C in optionsDict['chapterList'] \
                    or int(C) in optionsDict['chapterList']:
                        #if optionsDict['chapterList'] and V=='0':
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  findText: will search {BBB} chapter {C}" )

                        # Get our text to search
                        origTextToBeSearched = lineEntry.getFullText() if optionsDict['includeExtrasFlag'] else cleanText
                        if C != '0' and not optionsDict['includeMainTextFlag']:
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Got {origTextToBeSearched!r} but  don't include main text" )
                            if marker in ('v~','XXXp~') or marker in BibleOrgSysGlobals.USFMParagraphMarkers:
                                origTextToBeSearched = ''
                                if origTextToBeSearched != cleanText: # we must have extras -- we need to remove the main text
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Got extras" )
                                    assert optionsDict['includeExtrasFlag']
                                    origTextToBeSearched = ''
                                    for extra in lineEntry.getExtras():
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "extra", extra )
                                        extraStart = ''
                                        if optionsDict['includeMarkerTextFlag']:
                                            eTypeIndex = BOS_EXTRA_TYPES.index( extra.getType() )
                                            extraStart = f'\\{BOS_EXTRA_MARKERS[eTypeIndex]} '
                                        origTextToBeSearched += ' ' if origTextToBeSearched else '' + extraStart + extra.getText()
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Now", repr(origTextToBeSearched) )
                        if optionsDict['includeMarkerTextFlag']:
                            origTextToBeSearched = f'\\{marker} {origTextToBeSearched}'
                        if not origTextToBeSearched: continue
                        textToBeSearched = origTextToBeSearched
                        if optionsDict['ignoreDiacriticsFlag']: textToBeSearched = BibleOrgSysGlobals.removeAccents( textToBeSearched )
                        if optionsDict['caselessFlag']: textToBeSearched = textToBeSearched.lower()
                        textLen = len( textToBeSearched )

                        if optionsDict['regexFlag']: # ignores wordMode flag
                            for match in compiledFindText.finditer( textToBeSearched ):
                                ix, ixAfter = match.span()

                                if optionsDict['contextLength']: # Find the context in the original (fully-cased) string
                                    contextBefore = origTextToBeSearched[max(0,ix-optionsDict['contextLength']):ix]
                                    contextAfter = origTextToBeSearched[ixAfter:ixAfter+optionsDict['contextLength']]
                                else: contextBefore = contextAfter = None

                                ixHyphen = V.find( '-' )
                                if ixHyphen != -1: V = V[:ixHyphen] # Remove verse bridges
                                resultTuple = (SimpleVerseKey(BBB, C, V, ix), lineEntry.getOriginalMarker(), contextBefore,
                                                                    origTextToBeSearched[ix:ixAfter], contextAfter, ) \
                                            if optionsDict['caselessFlag'] else \
                                                (SimpleVerseKey(BBB, C, V, ix), lineEntry.getOriginalMarker(), contextBefore, contextAfter, )
                                resultList.append( resultTuple )
                                if BBB not in resultSummaryDict['foundBookList']: resultSummaryDict['foundBookList'].append( BBB )
                        else: # not regExp
                            ix = -1
                            while True:
                                ix = textToBeSearched.find( ourFindText, ix+1 )
                                if ix == -1: break
                                ixAfter = ix + searchLen
                                if optionsDict['wordMode'] == 'Whole':
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BF", repr(textToBeSearched[ix-1]) )
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "AF", repr(textToBeSearched[ixAfter]) )
                                    if ix>0 and textToBeSearched[ix-1].isalpha(): continue
                                    if ixAfter<textLen and textToBeSearched[ixAfter].isalpha(): continue
                                elif optionsDict['wordMode'] == 'Begins':
                                    if ix>0 and textToBeSearched[ix-1].isalpha(): continue
                                elif optionsDict['wordMode'] == 'EndsWord':
                                    if ixAfter<textLen and textToBeSearched[ixAfter].isalpha(): continue
                                elif optionsDict['wordMode'] == 'EndsLine':
                                    if ixAfter<textLen: continue

                                if optionsDict['contextLength']: # Find the context in the original (fully-cased) string
                                    contextBefore = origTextToBeSearched[max(0,ix-optionsDict['contextLength']):ix]
                                    contextAfter = origTextToBeSearched[ixAfter:ixAfter+optionsDict['contextLength']]
                                else: contextBefore = contextAfter = None

                                ixHyphen = V.find( '-' )
                                if ixHyphen != -1: V = V[:ixHyphen] # Remove verse bridges
                                #adjMarker = None if marker=='v~' else marker # most markers are v~ -- ignore them (for space)
                                resultTuple = (SimpleVerseKey(BBB, C, V, ix), lineEntry.getOriginalMarker(), contextBefore,
                                                                    origTextToBeSearched[ix:ixAfter], contextAfter, ) \
                                            if optionsDict['caselessFlag'] else \
                                                (SimpleVerseKey(BBB, C, V, ix), lineEntry.getOriginalMarker(), contextBefore, contextAfter, )
                                resultList.append( resultTuple )
                                if BBB not in resultSummaryDict['foundBookList']: resultSummaryDict['foundBookList'].append( BBB )

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"findText: returning {resultList}" )
        return optionsDict, resultSummaryDict, resultList
    # end of InternalBible.findText


    def writeBOSBCVFiles( self, outputFolderpath ) -> None:
        """
        Write the internal pseudoUSFM out directly with one file per verse.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5: fnPrint( DEBUGGING_THIS_MODULE, f"writeBOSBCVFiles( {outputFolderpath} )" )

        BBBList = []
        for BBB,bookObject in self.books.items():
            BBBList.append( BBB )
            bookFolderpath = os.path.join( outputFolderpath, BBB + '/' )
            os.mkdir( bookFolderpath )
            bookObject.writeBOSBCVFiles( bookFolderpath )

        # Write the Bible metadata
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + "Writing BCV metadata…" )
        metadataLines = f'BCVVersion = {BCV_VERSION}\n'
        if self.projectName: metadataLines += f'ProjectName = {self.projectName}\n'
        if self.name: metadataLines += f'Name = {self.name}\n'
        if self.abbreviation: metadataLines += f'Abbreviation = {self.abbreviation}\n'
        metadataLines += f'BookList = {BBBList}\n'
        with open( os.path.join( outputFolderpath, 'Metadata.txt' ), 'wt', encoding='utf-8' ) as metadataFile:
            if BibleOrgSysGlobals.prependBOMFlag:
                metadataFile.write( BibleOrgSysGlobals.BOM )
            metadataFile.write( metadataLines )
    # end of InternalBible.writeBOSBCVFiles


    def _getBibleWithoutWFields( self ) -> InternalBible:
        """
        Create a new InternalBible object (so we don't mess-up the current one)
        Replace \\w …\\w* fields with the actual word they contain (losing the attributes)
        Return the new adjusted object.
        """
        copiedSelf = copy.deepcopy( self )
        for BBB,bookObject in copiedSelf.books.items():
            internalBibleBookData = copy.copy( bookObject._processedLines )
            bookObject._wordLinks = bookObject._annotations = None # These need the \\w fields
            bookObject._processedLines = InternalBibleEntryList() # Contains more-processed tuples which contain the actual Bible text -- see below
            for processedBibleEntry in internalBibleBookData:
                fullText = processedBibleEntry[2] # toUSFM3() only uses marker and fullText
                if fullText:
                    while True: # replace \\w …\\w* fields with the actual word they contain (losing the attributes)
                        match = re.search( '\\\\w (.+?)\\|.+?\\\\w\\*', fullText )
                        if not match: break
                        fullText = f'{fullText[:match.start()]}{match.group(1)}{fullText[match.end():]}'
                bookObject._processedLines.append( InternalBibleEntry( processedBibleEntry[0], processedBibleEntry[1], fullText,
                                                    processedBibleEntry[3], processedBibleEntry[4], processedBibleEntry[5] ) )
        return copiedSelf
    # end of InternalBible._getBibleWithoutWFields


    def analyseAndExportUWoriginal( self ) -> None:
        """
        Aggregates all the information from each original language (UHB/UGNT) book,
            produces some other interesting dicts and lists,
            and saves them as json files for analysis by other programs
            XXXand also saves some as text files for direct viewing.

        TODO: Save plain USFM files (without and word info)
                And what about some pickles also?
        """
        debuggingThisFunction = DEBUGGING_THIS_MODULE or False
        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag:
            fnPrint( debuggingThisFunction, f"analyseAndExportUWoriginal() for {self.abbreviation}" )

        if BibleOrgSysGlobals.debugFlag or debuggingThisFunction or BibleOrgSysGlobals.verbosityLevel > 2:
            assert self.uWencoded
        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', debuggingThisFunction, f"Analysing unfoldingWord {self.abbreviation} words…" )

        # Firstly, aggregate the word data from all of the separate books
        analysedBookCount = 0
        analysedOTBookList:list[str] = []
        analysedDCBookList:list[str] = []
        analysedNTBookList:list[str] = []
        # perVerseWordDict:list[tuple[str,str,str,list,str,list]] = []
        # aggregatedAlignmentsOTList:list[tuple[str,str,str,list,str,list]] = []
        # aggregatedAlignmentsDCList:list[tuple[str,str,str,list,str,list]] = []
        # aggregatedAlignmentsNTList:list[tuple[str,str,str,list,str,list]] = []
        perVerseWordDict:dict[tuple[str,str,str],list[tuple[list,str,list]]] = defaultdict( list )
        OTLemmaDictSet:dict[str,set[str]] = defaultdict( set )
        NTLemmaDictSet:dict[str,set[str]] = defaultdict( set )
        OTStrongsDictSet:dict[str,set[str]] = defaultdict( set )
        NTStrongsDictSet:dict[str,set[str]] = defaultdict( set )
        for BBB,bookObject in self.books.items():
            assert not bookObject._wordLinks # This is an original -- not an aligned translation
            ref = BBB, '1', '1'
            origVerseText = self.getVerseText( ref )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                dPrint( 'Info', DEBUGGING_THIS_MODULE, '  InternalBible.analyseAndExportUWoriginal', ref, origVerseText )
            if len(origVerseText) < 11: assert False, "We want to stop here" # Should be at least eleven characters (Jesus wept.)

            if bos_books_codes_py.is_old_testament_nr( BBB ):
                analysedOTBookList.append( BBB )
                lemmaDictSet, StrongsDictSet = OTLemmaDictSet, OTStrongsDictSet
            elif bos_books_codes_py.is_new_testament_nr( BBB ):
                analysedNTBookList.append( BBB )
                lemmaDictSet, StrongsDictSet = NTLemmaDictSet, NTStrongsDictSet
            elif bos_books_codes_py.is_deuterocanon_nr( BBB ):
                analysedDCBookList.append( BBB )
                lemmaDictSet, StrongsDictSet = None, None
            analysedBookCount += 1

            """
            Typical entries look like:
                p(p)=''
                v(v)='15'
                v~(v)='εἰρήνη σοι. ἀσπάζονταί σε οἱ φίλοι. ἀσπάζου τοὺς φίλους κατ’ ὄνομα.'
                adjText=\\w εἰρήνη\\w* \\w σοι\\w*. \\w ἀσπάζονταί\\w* \\w σε\\w* \\w οἱ\\w* \\w φίλοι\\w*. \\w ἀσπάζου\\w* \\w τοὺς\\w* \\w φίλους\\w* \\w κατ’\\w* \\w ὄνομα\\w*.
                extras=InternalBibleExtraList object:
                1 ww @ 12 = 'εἰρήνη|lemma="εἰρήνη" strong="G15150" x-morph="Gr,N,,,,,NFS," x-tw="rc://*/tw/dict/bible/other/peace"'
                2 ww @ 22 = 'σοι|lemma="σύ" strong="G47710" x-morph="Gr,RP,,,2D,S,"'
                3 ww @ 40 = 'ἀσπάζονταί|lemma="ἀσπάζομαι" strong="G07820" x-morph="Gr,V,IPM3,,P,"'
                4 ww @ 49 = 'σε|lemma="σύ" strong="G47710" x-morph="Gr,RP,,,2A,S,"'
                5 ww @ 58 = 'οἱ|lemma="ὁ" strong="G35880" x-morph="Gr,EA,,,,NMP,"'
                6 ww @ 70 = 'φίλοι|lemma="φίλος" strong="G53840" x-morph="Gr,NS,,,,NMP,"'
                7 ww @ 85 = 'ἀσπάζου|lemma="ἀσπάζομαι" strong="G07820" x-morph="Gr,V,MPM2,,S,"'
                8 ww @ 96 = 'τοὺς|lemma="ὁ" strong="G35880" x-morph="Gr,EA,,,,AMP,"'
                9 ww @ 109 = 'φίλους|lemma="φίλος" strong="G53840" x-morph="Gr,NS,,,,AMP,"'
                10 ww @ 120 = 'κατ’|lemma="κατά" strong="G25960" x-morph="Gr,P,,,,,A,,,"'
                11 ww @ 132 = 'ὄνομα|lemma="ὄνομα" strong="G36860" x-morph="Gr,N,,,,,ANS," x-tw="rc://*/tw/dict/bible/kt/name"'
                original_text=\\w εἰρήνη|lemma="εἰρήνη" strong="G15150" x-morph="Gr,N,,,,,NFS," x-tw="rc://*/tw/dict/bible/other/peace"\\w* \\w σοι|lemma="σύ" strong="G47710" x-morph="Gr,RP,,,2D,S,"\\w*. \\w ἀσπάζονταί|lemma="ἀσπάζομαι" strong="G07820" x-morph="Gr,V,IPM3,,P,"\\w* \\w σε|lemma="σύ" strong="G47710" x-morph="Gr,RP,,,2A,S,"\\w* \\w οἱ|lemma="ὁ" strong="G35880" x-morph="Gr,EA,,,,NMP,"\\w* \\w φίλοι|lemma="φίλος" strong="G53840" x-morph="Gr,NS,,,,NMP,"\\w*. \\w ἀσπάζου|lemma="ἀσπάζομαι" strong="G07820" x-morph="Gr,V,MPM2,,S,"\\w* \\w τοὺς|lemma="ὁ" strong="G35880" x-morph="Gr,EA,,,,AMP,"\\w* \\w φίλους|lemma="φίλος" strong="G53840" x-morph="Gr,NS,,,,AMP,"\\w* \\w κατ’|lemma="κατά" strong="G25960" x-morph="Gr,P,,,,,A,,,"\\w* \\w ὄνομα|lemma="ὄνομα" strong="G36860" x-morph="Gr,N,,,,,ANS," x-tw="rc://*/tw/dict/bible/kt/name"\\w*.
            """
            lines:dict[tuple[str,str,list[str|tuple[str,str,str,str]]]] = defaultdict( list )
            C, V = -1, 0
            for entry in bookObject._processedLines:
                pseudoMarker, adjText, cleanText, extras = entry.getMarker(), entry.getAdjustedText(), entry.getCleanText(), entry.getExtras()
                originalMarker = entry.getOriginalMarker()
                original_text = entry.getOriginalText()

                # See where we are
                if pseudoMarker=='c': C, V = cleanText, '0'
                elif pseudoMarker == 'v': V = cleanText

                if pseudoMarker[0] != '¬':
                    if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 5:
                        vPrint( 'Never', debuggingThisFunction, f"{pseudoMarker}({originalMarker})='{cleanText}'")
                    # if adjText != cleanText: vPrint( 'Quiet', debuggingThisFunction, f"   adjText={adjText}")
                    # if extras: vPrint( 'Quiet', debuggingThisFunction, f"   extras={extras}")
                    if original_text != cleanText: vPrint( 'Never', debuggingThisFunction, f"   original_text={original_text}" )

                    if original_text:
                        if '\\w ' in original_text:
                            ix = 0
                            line:list[str|tuple[str,str,str,str]] = []
                            while ix < len(original_text):
                                if original_text[ix:].startswith( '\\w '):
                                    ixEnd = ix + 4 + original_text[ix+4:].index( '\\w*' )
                                    wField = original_text[ix+3:ixEnd]
                                    if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                                        dPrint( 'Never', debuggingThisFunction, f"Got w field='{wField}'" )
                                    ixBar = ix + 4 + original_text[ix+4:].index( '|' )
                                    word = original_text[ix+3:ixBar]
                                    if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                                        dPrint( 'Verbose', debuggingThisFunction, f"Got word='{word}'")
                                    assert original_text[ixBar+1:].startswith('lemma="')
                                    ixQuote1 = ixBar + 8 + original_text[ixBar+8:].index( '"' )
                                    lemma = original_text[ixBar+8:ixQuote1]
                                    if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                                        dPrint( 'Verbose', debuggingThisFunction, f"Got lemma='{lemma}'" )
                                    assert original_text[ixQuote1+1:].startswith(' strong="')
                                    ixQuote2 = ixQuote1 + 10 + original_text[ixQuote1+10:].index( '"' )
                                    strongs = original_text[ixQuote1+10:ixQuote2]
                                    # assert strongs[0] in 'GH' # Fails on 'b:H7800' etc.
                                    if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                                        dPrint( 'Verbose', debuggingThisFunction, f"Got strongs='{strongs}'")
                                    if original_text[ixQuote2+1:].startswith(' x-morph="'):
                                        ixQuote3 = ixQuote2 + 11 + original_text[ixQuote2+11:].index( '"' )
                                        morph = original_text[ixQuote2+11:ixQuote3]
                                        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                                            dPrint( 'Verbose', debuggingThisFunction, f"Got morph='{morph}'" )
                                        if morph.startswith( 'He,' ):
                                            assert morph.count( ',' ) == 1
                                        elif morph.startswith( 'Ar,' ):
                                            assert morph.count( ',' ) == 1
                                        elif morph.startswith( 'Gr,' ):
                                            assert 4 <= morph.count( ',' ) <= 10
                                            # POS = morph.split(',')[1]
                                            # if POS in ( 'V', ): assert 4 <= morph.count( ',' ) <= 7
                                            # elif POS in ( 'NS','RP', ): assert 5 <= morph.count( ',' ) <= 6
                                            # elif POS in ( 'AA', 'EA','ED','EF','EP','EQ', 'NP', 'RD','RI','RR','RT', ):
                                            #     assert morph.count( ',' ) == 6
                                            # elif POS in ('N',): assert morph.count( ',' ) == 7
                                            # elif POS in ( 'CC','CO','CS', 'DO', 'IE', 'P', ):
                                            #     assert morph.count( ',' ) == 9
                                            # elif POS in ( 'D', ): assert morph.count( ',' ) == 10
                                            # else: print( POS, morph, morph.count(',') ); assert False, "We want to stop here" # Unrecognised morph POS
                                        else:
                                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                                                dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Unrecognised language code in '{morph}' from {BBB} {C}:{V} '{wField}'" )
                                            # assert False, "We want to stop here" # Unrecognised morph language code
                                        morph = morph[3:] # No need for that language code
                                    else: # only one is UHB NEH 1:6
                                        morph = ''
                                        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                                            dPrint( 'Quiet', debuggingThisFunction, f"No morph for {BBB} {C}:{V} {wField}" )
                                    line.append( (word,lemma,strongs,morph) )
                                    lemmaDictSet[lemma].add( strongs )
                                    StrongsDictSet[strongs].add( lemma )
                                    ix = ixEnd + 3
                                else: # next part of line is NOT a \\w entry
                                    char, charName = original_text[ix], 'unknown'
                                    if char == ' ': charName = 'space'
                                    elif char in '1234567890': charName = 'digit'
                                    elif char in BibleOrgSysGlobals.ALL_WORD_PUNCT_CHARS: charName = 'punctuation'
                                    elif char in '׀־׃': charName = 'Hebrew punctuation'
                                    else: dPrint( 'Verbose', debuggingThisFunction, f"Got {BBB} {C}:{V} {pseudoMarker} {charName} '{char}'" )
                                    if line and isinstance( line[-1], str ):
                                        line[-1] += char # Append consecutive chars into a single string
                                    else: line.append( char )
                                    ix += 1
                        else: # no word entries in line, e.g., for intro lines, section headings, etc.
                            line = [original_text]
                        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                            dPrint( 'Verbose', debuggingThisFunction, f"Got {BBB} {C}:{V} line={line}" )
                        if len(line) > 1: # not just a single string
                            # assert (C,V) not in lines # Fails for 1 Tim 6:2 with \p in middle of verse
                            lines[f'{C}:{V}'] += line # For Python we would just do (C,V) but JSON doesn't allow a tuple as the dict key

            if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                dPrint( 'Never', debuggingThisFunction, f"Got {BBB} lines({len(lines)})={lines}" )
            perVerseWordDict[BBB] = lines

        # The following lists help to track potential errors in the UHB and UGNT
        #   where normally the same lemma should always have the same Strongs' number
        OTLemmaList:list[str,list[str]] = []
        NTLemmaList:list[str,list[str]] = []
        OTStrongsList:list[str,list[str]] = []
        NTStrongsList:list[str,list[str]] = []
        for dictSet,listList in ( (OTLemmaDictSet,OTLemmaList),(NTLemmaDictSet,NTLemmaList),(OTStrongsDictSet,OTStrongsList),(NTStrongsDictSet,NTStrongsList) ):
            # for key,theSet in dictSet.items():
            #     listList.append( (key, list( theSet )) ) # Convert set to list coz JSON can't encode lists
            # Presumably this list comprehension is faster ???
            listList.extend( [(key, list(theSet)) for key,theSet in dictSet.items()] ) # Convert set to list coz JSON can't encode lists
        OTLemmaList.sort( key=lambda x: len(x[1]), reverse=True ) # Put the lemmas with the most Strongs' entries first
        NTLemmaList.sort( key=lambda x: len(x[1]), reverse=True )
        OTStrongsList.sort( key=lambda x: len(x[1]), reverse=True ) # Put the Strongs' entries with the most lemmas first
        NTStrongsList.sort( key=lambda x: len(x[1]), reverse=True )

        # Save the original list and all the derived dictionaries for any further analysis/processing
        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', debuggingThisFunction, f"  InternalBible.analyseAndExportUWoriginal writing {self.abbreviation} analysis JSON files…" )
        import json
        originalsAnalysisOutputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( f'unfoldingWordOriginalTexts/{self.abbreviation}_Analysis/' )
        try: os.makedirs( originalsAnalysisOutputFolderpath )
        except FileExistsError: pass
        for dataObject, objectName in (
                    (analysedOTBookList, 'analysedOTBookList'),
                    (analysedDCBookList, 'analysedDCBookList'),
                    (analysedNTBookList, 'analysedNTBookList'),
                (perVerseWordDict, 'perVerseWordDict'),
                    (OTLemmaList, 'OTLemmaList'),
                    (NTLemmaList, 'NTLemmaList'),
                    (OTStrongsList, 'OTStrongsList'),
                    (NTStrongsList, 'NTStrongsList'),
                ):
            assert isinstance( dataObject, (dict,list) )
            if dataObject: # Don't write blank files
                with open( originalsAnalysisOutputFolderpath.joinpath( f'{self.abbreviation}_{objectName}.json' ), 'wt', encoding='utf-8' ) as exportFile:
                    json.dump( dataObject, exportFile, ensure_ascii=False, indent=JSON_INDENT )

        # Save the original text without \w fields for easier reading
        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', debuggingThisFunction, f"  InternalBible.analyseAndExportUWoriginal writing {self.abbreviation} text-only USFM files…" )
        self._getBibleWithoutWFields().toUSFM3( BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( f'unfoldingWordOriginalTexts/{self.abbreviation}_TextOnly_USFM/' ) )
        # Check that we didn't mess up the original object -- it should still have the \\w fields with attributes
        # Actually, we'll leave this in, coz these files have each verse on a separate line,
        #   not each WORD on a separate line like the unfoldingWord originals
        self.toUSFM3( BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( f'unfoldingWordOriginalTexts/{self.abbreviation}_Normalised_USFM/' ) )

        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', debuggingThisFunction, f"  InternalBible.analyseAndExportUWoriginal: Done for {self.abbreviation}" )
    # end of InternalBible.analyseAndExportUWoriginal


    def analyseAndExportUWalignments( self ) -> None:
        """
        Aggregates all the alignments with UHB/UGNT from each translated book.

        The cleaned alignments are
            list[tuple[str,str,list[tuple[str,str,str,str,str,str]],str,list[tuple[str,str,str]]]]
            i.e., list entries of 5-tuples of C,V,originalWordsList,translatedWordsString,translatedWordsList.
                    where originalWordsList contains 6-tuples: (origWord, lemma, strongs, morph, occurrence,occurrences)
                    and translatedWordsList contains 3-tuples: (transWord, occurrence,occurrences).

        Also produces some other interesting dicts and lists
            and saves them as json files for analysis by other programs
            and also saves some as text files for direct viewing.

        TODO: Save plain USFM files (without alignment and word info)
                And what about some pickles also?
        """
        from BibleOrgSys.OriginalLanguages.Hebrew import Hebrew
        import json

        debuggingThisFunction = DEBUGGING_THIS_MODULE or False
        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag:
            fnPrint( debuggingThisFunction, f"analyseAndExportUWalignments() for {self.abbreviation}" )
        # if BibleOrgSysGlobals.debugFlag or debuggingThisFunction or BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.verbosityLevel > 2:
        #     assert self.uWencoded
        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', debuggingThisFunction, f"Analysing unfoldingWord {self.abbreviation} alignments…" )

        # Firstly, aggregate the alignment data from all of the separate books
        alignedBookCount = 0
        alignedBookList:list[str] = []
        alignedOTBookList:list[str] = []
        alignedDCBookList:list[str] = []
        alignedNTBookList:list[str] = []
        aggregatedAlignmentsList:list[tuple[str,str,str,list,str,list]] = []
        aggregatedAlignmentsOTList:list[tuple[str,str,str,list,str,list]] = []
        aggregatedAlignmentsDCList:list[tuple[str,str,str,list,str,list]] = []
        aggregatedAlignmentsNTList:list[tuple[str,str,str,list,str,list]] = []
        largeAlignmentsList:list[tuple[str,str,str,list,str,list]] = []
        alignmentDict:dict[tuple[str,str,str],list[tuple[list,str,list]]] = defaultdict( list )
        alignmentOTDict:dict[tuple[str,str,str],list[tuple[list,str,list]]] = defaultdict( list )
        alignmentDCDict:dict[tuple[str,str,str],list[tuple[list,str,list]]] = defaultdict( list )
        alignmentNTDict:dict[tuple[str,str,str],list[tuple[list,str,list]]] = defaultdict( list )

        alignmentsOutputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( f'unfoldingWordAlignedTexts/{self.abbreviation}_Alignments_ByBook/' )
        try: os.makedirs( alignmentsOutputFolderpath )
        except FileExistsError: pass

        for BBB,bookObject in self.books.items():
            if BBB == 'FRT': continue # nothing to do here

            ref = BBB, '1', '1'
            origVerseText = self.getVerseText( ref )
            if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                dPrint( 'Info', debuggingThisFunction, '  InternalBible.analyseAndExportUWalignments', ref, origVerseText )
            if len(origVerseText) < 11: SOMETHING_WRONG # Should be at least eleven characters (Jesus wept.)

            isOT = bos_books_codes_py.is_old_testament_nr( BBB )
            isNT = bos_books_codes_py.is_new_testament_nr( BBB )
            isDC = bos_books_codes_py.is_deuterocanon_nr( BBB )

            if bookObject._wordLinks:
                if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 5:
                    vPrint( 'Never', debuggingThisFunction, f"Cleaning alignments for {BBB} and aggregating…" )
                alignedBookList.append( BBB )
                if isOT: alignedOTBookList.append( BBB )
                elif isNT: alignedNTBookList.append( BBB )
                elif isDC: alignedDCBookList.append( BBB )
                alignedBookCount += 1

                bookAlignmentsDict = defaultdict( list )
                for C,V,originalWordsList,translatedWordsString,translatedWordsList in bookObject.getUWalignments():
                    aggregatedAlignmentsList.append( (BBB,C,V,originalWordsList,translatedWordsString,translatedWordsList) )
                    # Best to leave these decisions to the analysis software!
                    # if len(originalWordsList) > OK_ORIGINAL_WORDS_COUNT \
                    # or len(translatedWordsList) > OK_TRANSLATED_WORDS_COUNT:
                    #     largeAlignmentsList.append( (BBB,C,V,originalWordsList,translatedWordsString,translatedWordsList) )

                    CVref = f'{C}:{V}' # Must be a str for json (can't be a tuple)
                    BCVref = f'{BBB}_{CVref}' # Must be a str for json (can't be a tuple)

                    bookAlignmentsDict[CVref].append( (originalWordsList,translatedWordsString,translatedWordsList) )
                    alignmentDict[BCVref].append( (originalWordsList,translatedWordsString,translatedWordsList) )

                    if isOT: thisList, thisDict = aggregatedAlignmentsOTList, alignmentOTDict
                    elif isNT: thisList, thisDict = aggregatedAlignmentsNTList, alignmentNTDict
                    elif isDC: thisList, thisDict = aggregatedAlignmentsDCList, alignmentDCDict
                    thisList.append( (BBB,C,V,originalWordsList,translatedWordsString,translatedWordsList) )
                    thisDict[BCVref].append( (originalWordsList,translatedWordsString,translatedWordsList) )

                # Write out the alignment data for each book (in JSON)
                with open( alignmentsOutputFolderpath.joinpath( f'{BBB}_alignments.json' ), 'wt', encoding='utf-8' ) as exportFile:
                    json.dump( bookAlignmentsDict, exportFile, ensure_ascii=False, indent=JSON_INDENT )



        # Preliminary pass to go through the alignment data for the whole Bible
        #   and make a set of all single translated words.
        # Used later to determine which words don't need to be capitalised (sort of works for English at least).
        maxOriginalWords = maxTranslatedWords = 0
        singleTranslatedWordsSet = set()
        for BBB,C,V,originalWordsList,translatedWordsString,translatedWordsList in aggregatedAlignmentsList:
            #dPrint( 'Quiet', debuggingThisFunction, f"{BBB} {C}:{V} oWL={len(originalWordsList)} tWS={len(translatedWordsString)} tWL={len(translatedWordsList)}")
            # if len(originalWordsList) == 0: vPrint( 'Quiet', debuggingThisFunction, f"tWS='{translatedWordsString}'")
            assert isinstance( BBB, str ) and len(BBB)==3
            assert isinstance( C, str ) and C
            assert isinstance( V, str ) and V
            assert isinstance( originalWordsList, list )
            if not originalWordsList:
                logging.critical( f"{self.abbreviation} {BBB} {C}:{V} is missing original words around '{translatedWordsString}'" )
            assert isinstance( translatedWordsString, str ) and translatedWordsString
            assert isinstance( translatedWordsList, list ) and translatedWordsList

            maxOriginalWords = max( len(originalWordsList), maxOriginalWords )
            maxTranslatedWords = max( len(translatedWordsList), maxTranslatedWords )

            if len(translatedWordsList) == 1:
                singleTranslatedWordsSet.add( translatedWordsString )
        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', debuggingThisFunction, f"Have {len(singleTranslatedWordsSet):,} unique single translated words")


        # Second pass to go through the alignment data for the whole Bible
        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', debuggingThisFunction, f"Analysing {len(aggregatedAlignmentsList):,} alignment results for {alignedBookCount} {self.abbreviation} books…" )
        originalFormToTransOccurrencesDict:dict[str,dict] = {}
        originalFormToTransOccurrencesOTDict:dict[str,dict] = {}
        originalFormToTransOccurrencesDCDict:dict[str,dict] = {}
        originalFormToTransOccurrencesNTDict:dict[str,dict] = {}
        originalLemmaToTransOccurrencesDict:dict[str,dict] = {}
        originalLemmaToTransOccurrencesOTDict:dict[str,dict] = {}
        originalLemmaToTransOccurrencesDCDict:dict[str,dict] = {}
        originalLemmaToTransOccurrencesNTDict:dict[str,dict] = {}
        originalFormToTransAlignmentsDict:dict[str,list] = defaultdict( list )
        originalFormToTransAlignmentsOTDict:dict[str,list] = defaultdict( list )
        originalFormToTransAlignmentsDCDict:dict[str,list] = defaultdict( list )
        originalFormToTransAlignmentsNTDict:dict[str,list] = defaultdict( list )
        originalLemmaToTransAlignmentsDict:dict[str,list] = defaultdict( list )
        originalLemmaToTransAlignmentsOTDict:dict[str,list] = defaultdict( list )
        originalLemmaToTransAlignmentsDCDict:dict[str,list] = defaultdict( list )
        originalLemmaToTransAlignmentsNTDict:dict[str,list] = defaultdict( list )
        origStrongsToTransAlignmentsDict:dict[str,list] = defaultdict( list )
        origStrongsToTransAlignmentsOTDict:dict[str,list] = defaultdict( list )
        origStrongsToTransAlignmentsDCDict:dict[str,list] = defaultdict( list )
        origStrongsToTransAlignmentsNTDict:dict[str,list] = defaultdict( list )
        oneToOneTransToOriginalAlignmentsDict:dict[str,list] = defaultdict( list )
        oneToOneTransToOriginalAlignmentsOTDict:dict[str,list] = defaultdict( list )
        oneToOneTransToOriginalAlignmentsDCDict:dict[str,list] = defaultdict( list )
        oneToOneTransToOriginalAlignmentsNTDict:dict[str,list] = defaultdict( list )
        manyToOneTransToOriginalAlignmentsDict:dict[str,list] = defaultdict( list )
        manyToOneTransToOriginalAlignmentsOTDict:dict[str,list] = defaultdict( list )
        manyToOneTransToOriginalAlignmentsDCDict:dict[str,list] = defaultdict( list )
        manyToOneTransToOriginalAlignmentsNTDict:dict[str,list] = defaultdict( list )
        anyToOneTransToOriginalAlignmentsDict:dict[str,list] = defaultdict( list )
        anyToOneTransToOriginalAlignmentsOTDict:dict[str,list] = defaultdict( list )
        anyToOneTransToOriginalAlignmentsDCDict:dict[str,list] = defaultdict( list )
        anyToOneTransToOriginalAlignmentsNTDict:dict[str,list] = defaultdict( list )
        HebrewOTWordDict:dict[str,dict[str,list[str,str,str,int,int,str]]] = defaultdict( lambda: defaultdict( list) )
        HebrewOTLemmaDict:dict[str,dict[str,list[str,str,str,int,int,str]]] = defaultdict( lambda: defaultdict( list) )
        GreekNTWordDict:dict[str,dict[str,list[str,str,str,int,int,str]]] = defaultdict( lambda: defaultdict( list) )
        GreekNTLemmaDict:dict[str,dict[str,list[str,str,str,int,int,str]]] = defaultdict( lambda: defaultdict( list) )

        for BBB,C,V,originalWordsList,translatedWordsString,translatedWordsList in aggregatedAlignmentsList:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C}:{V} oWL={len(originalWordsList)} tWS={len(translatedWordsString)} tWL={len(translatedWordsList)}")
            # if len(originalWordsList) == 0: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"tWS='{translatedWordsString}'")
            # assert isinstance( BBB, str ) and len(BBB)==3
            # assert isinstance( C, str ) and C
            # assert isinstance( V, str ) and V
            # assert isinstance( originalWordsList, list )
            # if not originalWordsList:
            #     logging.critical( f"{self.abbreviation} {BBB} {C}:{V} is missing original words around '{translatedWordsString}'" )
            # assert isinstance( translatedWordsString, str ) and translatedWordsString
            # assert isinstance( translatedWordsList, list ) and translatedWordsList

            # maxOriginalWords = max( len(originalWordsList), maxOriginalWords )
            # maxTranslatedWords = max( len(translatedWordsList), maxTranslatedWords )

            isOT = bos_books_codes_py.is_old_testament_nr( BBB )
            isNT = bos_books_codes_py.is_new_testament_nr( BBB )
            isDC = bos_books_codes_py.is_deuterocanon_nr( BBB )

            # For counting occurrences (not alignments), remove ampersand (non-contiguous words joiner)
            cleanedTranslatedWordsString = translatedWordsString.replace( ' & ', ' ' )

            if len(originalWordsList) == 1:
                thisOrigEntry = originalWordsList[0]
                # TODO: Properly use thisOrigVRef (from uW x-ref field)
                # When a translation has a verse bridge, it tells which verse the particular source word is from
                thisOriginalWord, thisOriginalLemma, thisOrigStrongs, thisOrigMorph, thisOrigOccurrence, thisOrigOccurrences, thisOrigVRef = thisOrigEntry
                if thisOrigVRef:
                    logging.warning( f"{self.abbreviation} {BBB} {C}:{V} thisOrigVRef (x-ref) of '{thisOrigVRef}' is not yet being used" )
                if isOT:
                    hWord = Hebrew( thisOriginalWord )
                    if thisOriginalWord != hWord.removeCantillationMarks():
                        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                            dPrint( 'Verbose', debuggingThisFunction, f"Hebrew '{thisOriginalWord}' without cantillation marks will be '{hWord.removeCantillationMarks()}'" )
                        thisOriginalWord = hWord.removeCantillationMarks()

                # thisOriginalWordPlusLemma = f'{thisOriginalWord}~~{thisOriginalLemma}'

                # was thisOriginalWordPlusLemma but that was real messy
                if thisOriginalWord not in originalFormToTransOccurrencesDict:
                    originalFormToTransOccurrencesDict[thisOriginalWord] = {cleanedTranslatedWordsString:1}
                elif cleanedTranslatedWordsString in originalFormToTransOccurrencesDict[thisOriginalWord]:
                    originalFormToTransOccurrencesDict[thisOriginalWord][cleanedTranslatedWordsString] += 1
                else:
                    originalFormToTransOccurrencesDict[thisOriginalWord][cleanedTranslatedWordsString] = 1
                assert isinstance( originalFormToTransOccurrencesDict[thisOriginalWord], dict )
                if isOT:
                    thisDict = originalFormToTransOccurrencesOTDict
                    thisWordDict, thisLemmaDict = HebrewOTWordDict, HebrewOTLemmaDict
                elif isNT:
                    thisDict = originalFormToTransOccurrencesNTDict
                    thisWordDict, thisLemmaDict = GreekNTWordDict, GreekNTLemmaDict
                elif isDC:
                    thisDict = originalFormToTransOccurrencesDCDict
                    thisWordDict = thisLemmaDict = None
                if thisOriginalWord not in thisDict:
                    thisDict[thisOriginalWord] = {cleanedTranslatedWordsString:1}
                elif cleanedTranslatedWordsString in thisDict[thisOriginalWord]:
                    thisDict[thisOriginalWord][cleanedTranslatedWordsString] += 1
                else:
                    thisDict[thisOriginalWord][cleanedTranslatedWordsString] = 1

                if thisOriginalLemma not in originalLemmaToTransOccurrencesDict:
                    originalLemmaToTransOccurrencesDict[thisOriginalLemma] = {cleanedTranslatedWordsString:1}
                elif cleanedTranslatedWordsString in originalLemmaToTransOccurrencesDict[thisOriginalLemma]:
                    originalLemmaToTransOccurrencesDict[thisOriginalLemma][cleanedTranslatedWordsString] += 1
                else:
                    originalLemmaToTransOccurrencesDict[thisOriginalLemma][cleanedTranslatedWordsString] = 1
                assert isinstance( originalLemmaToTransOccurrencesDict[thisOriginalLemma], dict )
                if isOT: thisDict = originalLemmaToTransOccurrencesOTDict
                elif isNT: thisDict = originalLemmaToTransOccurrencesNTDict
                elif isDC: thisDict = originalLemmaToTransOccurrencesDCDict
                if thisOriginalLemma not in thisDict:
                    thisDict[thisOriginalLemma] = {cleanedTranslatedWordsString:1}
                elif cleanedTranslatedWordsString in thisDict[thisOriginalLemma]:
                    thisDict[thisOriginalLemma][cleanedTranslatedWordsString] += 1
                else:
                    thisDict[thisOriginalLemma][cleanedTranslatedWordsString] = 1

                # was thisOriginalWordPlusLemma
                originalFormToTransAlignmentsDict[thisOriginalWord].append( (BBB,C,V,thisOriginalLemma,translatedWordsString) )
                if isOT: thisDict = originalFormToTransAlignmentsOTDict
                elif isNT: thisDict = originalFormToTransAlignmentsNTDict
                elif isDC: thisDict = originalFormToTransAlignmentsDCDict
                thisDict[thisOriginalWord].append( (BBB,C,V,thisOriginalLemma,translatedWordsString) )

                originalLemmaToTransAlignmentsDict[thisOriginalLemma].append( (BBB,C,V,translatedWordsString) )
                if isOT: thisDict = originalLemmaToTransAlignmentsOTDict
                elif isNT: thisDict = originalLemmaToTransAlignmentsNTDict
                elif isDC: thisDict = originalLemmaToTransAlignmentsDCDict
                thisDict[thisOriginalLemma].append( (BBB,C,V,translatedWordsString) )

                origStrongsToTransAlignmentsDict[thisOrigStrongs].append( (BBB,C,V,translatedWordsString) )
                if isOT: thisDict = origStrongsToTransAlignmentsOTDict
                elif isNT: thisDict = origStrongsToTransAlignmentsNTDict
                elif isDC: thisDict = origStrongsToTransAlignmentsDCDict
                thisDict[thisOrigStrongs].append( (BBB,C,V,translatedWordsString) )

                # Note: I tried doing this with tuples but JSON can't handle tuples as dict keys
                dictEntry = (BBB,C,V, thisOrigOccurrence,thisOrigOccurrences, translatedWordsString)
                if thisWordDict is not None:
                    assert '//' not in thisOriginalLemma and '//' not in thisOrigStrongs and '//' not in thisOrigMorph
                    thisWordDict[thisOriginalWord][f'{thisOriginalLemma}//{thisOrigStrongs}//{thisOrigMorph}'].append( dictEntry )
                if thisLemmaDict is not None:
                    assert '//' not in thisOriginalWord and '//' not in thisOrigStrongs and '//' not in thisOrigMorph
                    thisLemmaDict[thisOriginalLemma][f'{thisOriginalWord}//{thisOrigStrongs}//{thisOrigMorph}'].append( dictEntry )

            else: # len(originalWordsList) > 1:
                # TODO: Find/count multi-word forms!!!
                pass

            if len(translatedWordsList) == 1:
                thistranslatedWordEntry = translatedWordsList[0]
                thistranslatedWord = thistranslatedWordEntry[0]
                thistranslatedWordLower = thistranslatedWord.lower()
                if thistranslatedWordLower!=thistranslatedWord:
                    # Lowercase form of word differs from the present case
                    #   -- it could be a proper name or it might have just started a sentence
                    if thistranslatedWordLower in singleTranslatedWordsSet \
                    or thistranslatedWord in ( # words that didn't appear in uncapitalised form in the text
                                'Accompanying','Alas','Amen',
                                'Beyond','Chase','Dismiss'): # special cases -- Grrrh!!!
                        # TODO: Maybe could use an English dictionary here ???
                        # Then maybe this word was only capitalised because it started a sentence???
                        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 4:
                            vPrint( 'Verbose', debuggingThisFunction, f"  Investigating '{thistranslatedWord}' from {originalWordsList}…")
                        combinedMorphString = ' + '.join( (x[2] for x in originalWordsList) )
                        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 4:
                            vPrint( 'Verbose', debuggingThisFunction, f"    combinedMorphString='{combinedMorphString}'")
                        if not combinedMorphString.endswith(',Np') and not combinedMorphString.endswith(':Np') \
                        and thistranslatedWord not in ('I','God','Lord','Father','Son','Spirit'): # special words which might intentionally occur in both cases
                            # Not a Hebrew proper noun -- don't have anything similar for Greek unfortunately
                            if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                                dPrint( 'Verbose', debuggingThisFunction, f"    analyseAndExportUWalignments: Converting '{thistranslatedWord}' to '{thistranslatedWordLower}'")
                            thistranslatedWord = thistranslatedWordLower
                        else:
                            if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 4:
                                vPrint( 'Verbose', debuggingThisFunction, f"    Not converting exception '{thistranslatedWord}'")
                    else:
                        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 4:
                            vPrint( 'Verbose', debuggingThisFunction, f"    Not converting '{thistranslatedWord}'")

                if len(originalWordsList) == 1:
                    oneToOneTransToOriginalAlignmentsDict[thistranslatedWord].append( (BBB,C,V,originalWordsList[0]) )
                    if isOT: thisDict = oneToOneTransToOriginalAlignmentsOTDict
                    elif isNT: thisDict = oneToOneTransToOriginalAlignmentsNTDict
                    elif isDC: thisDict = oneToOneTransToOriginalAlignmentsDCDict
                    thisDict[thistranslatedWord].append( (BBB,C,V,originalWordsList[0]) )
                else: # len(originalWordsList) > 1
                    manyToOneTransToOriginalAlignmentsDict[thistranslatedWord].append( (BBB,C,V,originalWordsList) )
                    if isOT: thisDict = manyToOneTransToOriginalAlignmentsOTDict
                    elif isNT: thisDict = manyToOneTransToOriginalAlignmentsNTDict
                    elif isDC: thisDict = manyToOneTransToOriginalAlignmentsDCDict
                    thisDict[thistranslatedWord].append( (BBB,C,V,originalWordsList) )

                anyToOneTransToOriginalAlignmentsDict[thistranslatedWord].append( (BBB,C,V,originalWordsList) )
                if isOT: thisDict = anyToOneTransToOriginalAlignmentsOTDict
                elif isNT: thisDict = anyToOneTransToOriginalAlignmentsNTDict
                elif isDC: thisDict = anyToOneTransToOriginalAlignmentsDCDict
                thisDict[thistranslatedWord].append( (BBB,C,V,originalWordsList) )

            else: # len(translatedWordsList) > 1:
                # TODO: Find/count multi-word forms!!!
                pass

        if debuggingThisFunction and BibleOrgSysGlobals.debugFlag:
            max_each = 6
            vPrint( 'Quiet', debuggingThisFunction, f"\nHave {len(originalFormToTransOccurrencesDict):,} form occurrences" )
            for j, (key,value) in enumerate( originalFormToTransOccurrencesDict.items(), start=1 ):
                vPrint( 'Quiet', debuggingThisFunction, f"{j} {key} = {value if len(value)<200 else len(value)}" )
                assert isinstance( key, str )
                assert isinstance( value, dict )
                if j > max_each: break
            vPrint( 'Quiet', debuggingThisFunction, f"\nHave {len(originalLemmaToTransOccurrencesDict):,} lemma occurrences" )
            for j, (key,value) in enumerate( originalLemmaToTransOccurrencesDict.items(), start=1 ):
                vPrint( 'Quiet', debuggingThisFunction, f"{j} {key} = {value if len(value)<200 else len(value)}" )
                assert isinstance( key, str )
                assert isinstance( value, dict )
                if j > max_each: break
            vPrint( 'Quiet', debuggingThisFunction, f"\nHave {len(originalFormToTransAlignmentsDict):,} form alignments" )
            for j, (key,value) in enumerate( originalFormToTransAlignmentsDict.items(), start=1 ):
                vPrint( 'Quiet', debuggingThisFunction, f"{j} {key} = {value if len(value)<200 else len(value)}" )
                assert isinstance( key, str )
                assert isinstance( value, list )
                if j > max_each: break
            vPrint( 'Quiet', debuggingThisFunction, f"\nHave {len(originalLemmaToTransAlignmentsDict):,} lemma alignments" )
            for j, (key,value) in enumerate( originalLemmaToTransAlignmentsDict.items(), start=1 ):
                vPrint( 'Quiet', debuggingThisFunction, f"{j} {key} = {value if len(value)<200 else len(value)}" )
                assert isinstance( key, str )
                assert isinstance( value, list )
                if j > max_each: break
            vPrint( 'Quiet', debuggingThisFunction, f"\nHave {len(origStrongsToTransAlignmentsDict):,} Strongs alignments" )
            for j, (key,value) in enumerate( origStrongsToTransAlignmentsDict.items(), start=1 ):
                vPrint( 'Quiet', debuggingThisFunction, f"{j} {key} = {value if len(value)<200 else len(value)}" )
                assert isinstance( key, str )
                assert isinstance( value, list )
                if j > max_each: break
            vPrint( 'Quiet', debuggingThisFunction, f"\nHave {len(oneToOneTransToOriginalAlignmentsDict):,} word reverse alignments" )
            for j, (key,value) in enumerate( oneToOneTransToOriginalAlignmentsDict.items(), start=1 ):
                vPrint( 'Quiet', debuggingThisFunction, f"{j} {key} = {value if len(value)<200 else len(value)}" )
                assert isinstance( key, str )
                assert isinstance( value, list )
                if j > max_each: break

        self.uWalignments:dict[str,dict[str,list]] = {}
        self.uWalignments['originalFormToTransOccurrencesDict'] = originalFormToTransOccurrencesDict
        self.uWalignments['originalFormToTransAlignmentsDict'] = originalFormToTransAlignmentsDict
        self.uWalignments['originalLemmaToTransAlignmentsDict'] = originalLemmaToTransAlignmentsDict
        self.uWalignments['origStrongsToTransAlignmentsDict'] = origStrongsToTransAlignmentsDict
        self.uWalignments['oneToOneTransToOriginalAlignmentsDict'] = oneToOneTransToOriginalAlignmentsDict

        # Save the original list and all the derived dictionaries for any further analysis/processing
        alignedAnalysisOutputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( f'unfoldingWordAlignedTexts/{self.abbreviation}_Analysis/' )
        try: os.makedirs( alignedAnalysisOutputFolderpath )
        except FileExistsError: pass
        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', debuggingThisFunction, f"  InternalBible.analyseAndExportUWalignments writing {self.abbreviation} alignment JSON files…" )
        for dataObject, objectName in (
                (alignedBookList, 'alignedBookList'),
                    (alignedOTBookList, 'alignedOTBookList'),
                    (alignedDCBookList, 'alignedDCBookList'),
                    (alignedNTBookList, 'alignedNTBookList'),
                (aggregatedAlignmentsList, 'aggregatedAlignmentsList'),
                    (aggregatedAlignmentsOTList, 'aggregatedAlignmentsOTList'),
                    (aggregatedAlignmentsDCList, 'aggregatedAlignmentsDCList'),
                    (aggregatedAlignmentsNTList, 'aggregatedAlignmentsNTList'),
                (alignmentDict, 'alignmentDict'),
                    (alignmentOTDict, 'alignmentOTDict'),
                    (alignmentDCDict, 'alignmentDCDict'),
                    (alignmentNTDict, 'alignmentNTDict'),
                (originalFormToTransOccurrencesDict, 'originalFormToTransOccurrencesDict'),
                    (originalFormToTransOccurrencesOTDict, 'originalFormToTransOccurrencesOTDict'),
                    (originalFormToTransOccurrencesDCDict, 'originalFormToTransOccurrencesDCDict'),
                    (originalFormToTransOccurrencesNTDict, 'originalFormToTransOccurrencesNTDict'),
                (originalLemmaToTransOccurrencesDict, 'originalLemmaToTransOccurrencesDict'),
                    (originalLemmaToTransOccurrencesOTDict, 'originalLemmaToTransOccurrencesOTDict'),
                    (originalLemmaToTransOccurrencesDCDict, 'originalLemmaToTransOccurrencesDCDict'),
                    (originalLemmaToTransOccurrencesNTDict, 'originalLemmaToTransOccurrencesNTDict'),
                (originalFormToTransAlignmentsDict, 'originalFormToTransAlignmentsDict'),
                    (originalFormToTransAlignmentsOTDict, 'originalFormToTransAlignmentsOTDict'),
                    (originalFormToTransAlignmentsDCDict, 'originalFormToTransAlignmentsDCDict'),
                    (originalFormToTransAlignmentsNTDict, 'originalFormToTransAlignmentsNTDict'),
                (originalLemmaToTransAlignmentsDict, 'originalLemmaToTransAlignmentsDict'),
                    (originalLemmaToTransAlignmentsOTDict, 'originalLemmaToTransAlignmentsOTDict'),
                    (originalLemmaToTransAlignmentsDCDict, 'originalLemmaToTransAlignmentsDCDict'),
                    (originalLemmaToTransAlignmentsNTDict, 'originalLemmaToTransAlignmentsNTDict'),
                (origStrongsToTransAlignmentsDict, 'originalStrongsToTransAlignmentsDict'),
                    (origStrongsToTransAlignmentsOTDict, 'originalStrongsToTransAlignmentsOTDict'),
                    (origStrongsToTransAlignmentsDCDict, 'originalStrongsToTransAlignmentsDCDict'),
                    (origStrongsToTransAlignmentsNTDict, 'originalStrongsToTransAlignmentsNTDict'),
                (oneToOneTransToOriginalAlignmentsDict, 'oneToOneTransToOriginalAlignmentsDict'),
                    (oneToOneTransToOriginalAlignmentsOTDict, 'oneToOneTransToOriginalAlignmentsOTDict'),
                    (oneToOneTransToOriginalAlignmentsDCDict, 'oneToOneTransToOriginalAlignmentsDCDict'),
                    (oneToOneTransToOriginalAlignmentsNTDict, 'oneToOneTransToOriginalAlignmentsNTDict'),
                (manyToOneTransToOriginalAlignmentsDict, 'manyToOneTransToOriginalAlignmentsDict'),
                    (manyToOneTransToOriginalAlignmentsOTDict, 'manyToOneTransToOriginalAlignmentsOTDict'),
                    (manyToOneTransToOriginalAlignmentsDCDict, 'manyToOneTransToOriginalAlignmentsDCDict'),
                    (manyToOneTransToOriginalAlignmentsNTDict, 'manyToOneTransToOriginalAlignmentsNTDict'),
                (anyToOneTransToOriginalAlignmentsDict, 'anyToOneTransToOriginalAlignmentsDict'),
                    (anyToOneTransToOriginalAlignmentsOTDict, 'anyToOneTransToOriginalAlignmentsOTDict'),
                    (anyToOneTransToOriginalAlignmentsDCDict, 'anyToOneTransToOriginalAlignmentsDCDict'),
                    (anyToOneTransToOriginalAlignmentsNTDict, 'anyToOneTransToOriginalAlignmentsNTDict'),
                (HebrewOTWordDict, 'HebrewOTWordDict'),
                    (HebrewOTLemmaDict, 'HebrewOTLemmaDict'),
                (GreekNTWordDict, 'GreekNTWordDict'),
                    (GreekNTLemmaDict, 'GreekNTLemmaDict'),
                ):
            assert isinstance( dataObject, (dict,list) )
            if dataObject: # Don't write blank files
                with open( alignedAnalysisOutputFolderpath.joinpath( f'{self.abbreviation}_{objectName}.json' ), 'wt', encoding='utf-8' ) as exportFile:
                    json.dump( dataObject, exportFile, ensure_ascii=False, indent=JSON_INDENT )

        # Save some text files for manually looking through
        with open( alignedAnalysisOutputFolderpath.joinpath( f'{self.abbreviation}_TransOccurrences.byForm.txt' ), 'wt', encoding='utf-8' ) as exportFile:
            for originalWord in sorted(originalFormToTransOccurrencesDict, key=lambda theWord: theWord.lower()):
                assert isinstance( originalWord, str )
                assert originalWord
                translations = originalFormToTransOccurrencesDict[originalWord]
                #dPrint( 'Quiet', debuggingThisFunction, "translations", translations ) # dict of word: numOccurrences
                assert isinstance( translations, dict )
                for translation,tCount in translations.items():
                    assert isinstance( translation, str )
                    assert isinstance( tCount, int )
                    #dPrint( 'Quiet', debuggingThisFunction, "translation", translation, "tCount", tCount )
                    #dPrint( 'Quiet', debuggingThisFunction, f"For '{originalWord}', have {translation}: {tCount}" )
                    if tCount == 1: # Let's find the reference
                        refList = originalFormToTransAlignmentsDict[originalWord] # List of 5-tuples B,C,V,lemma,translation
                        #dPrint( 'Quiet', debuggingThisFunction, "refList1", refList )
                        assert isinstance( refList, list )
                        for ref in refList:
                            #dPrint( 'Quiet', debuggingThisFunction, "ref", ref )
                            assert isinstance( ref, tuple ) and len(ref) == 5 # B,C,V,lemma,translation
                            if ref[4] == translation:
                                translations[translation] = f'{ref[0]}_{ref[1]}:{ref[2]}'
                                #dPrint( 'Quiet', debuggingThisFunction, f"Now '{originalWord}', have {translations}" )
                                break
                exportFile.write( f"'{originalWord}' translated as {str(translations).replace(': ',':')}\n" )
        #dPrint( 'Quiet', debuggingThisFunction, "keys", originalLemmaToTransOccurrencesDict.keys() )
        #dPrint( 'Quiet', debuggingThisFunction, "\n", sorted(originalLemmaToTransOccurrencesDict, key=lambda theLemma: theLemma.lower()) )
        #dPrint( 'Quiet', debuggingThisFunction, "blank", originalLemmaToTransOccurrencesDict[''] )
        with open( alignedAnalysisOutputFolderpath.joinpath( f'{self.abbreviation}_TransOccurrences.byLemma.txt' ), 'wt', encoding='utf-8' ) as exportFile:
            for originalLemma in sorted(originalLemmaToTransOccurrencesDict, key=lambda theLemma: theLemma.lower()):
                assert isinstance( originalLemma, str )
                #assert originalLemma # NO, THESE CAN BE BLANK
                translations = originalLemmaToTransOccurrencesDict[originalLemma]
                #dPrint( 'Quiet', debuggingThisFunction, "translations", translations ) # dict of word: numOccurrences
                assert isinstance( translations, dict )
                for translation,tCount in translations.items():
                    assert isinstance( translation, str )
                    assert isinstance( tCount, int )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "translation", translation, "tCount", tCount )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"For '{originalLemma}', have {translation}: {tCount}" )
                    if tCount == 1: # Let's find the reference
                        refList = originalLemmaToTransAlignmentsDict[originalLemma] # List of 4-tuples B,C,V,translation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "refList2", refList )
                        assert isinstance( refList, list )
                        for ref in refList:
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "ref", ref )
                            assert isinstance( ref, tuple )
                            assert len(ref) == 4
                            if ref[3] == translation:
                                translations[translation] = f'{ref[0]}_{ref[1]}:{ref[2]}'
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Now '{originalLemma}', have {translations}" )
                                break
                exportFile.write( f"'{originalLemma}' translated as {str(translations).replace(': ',':')}\n" )

        # Best to make these decisions in the analysis -- not here
        # if self.abbreviation == 'ULT':
        #     with open( alignedAnalysisOutputFolderpath.joinpath( f'{self.abbreviation}_LargeAggregates.byBCV.txt' ), 'wt', encoding='utf-8' ) as exportFile:
        #         fromList, toList = [], []
        #         for BBB,C,V,originalWordsList,translatedWordsString,translatedWordsList in aggregatedAlignmentsList:
        #             if len(originalWordsList) == 1:
        #                 originalWordsCountStr = ''
        #                 originalWordsStr = originalWordsList[0]
        #             else:
        #                 originalWordsCountStr = f' ({len(originalWordsList)} words)'
        #                 originalWordsStr = f"'{' '.join( (entry[5] for entry in originalWordsList) )}'"
        #             outputString = f"{BBB} {C}:{V} '{translatedWordsString}'" \
        #                             f" ({len(translatedWordsList)} word{'' if len(translatedWordsList)==1 else 's'})" \
        #                             f" from{originalWordsCountStr} {originalWordsStr}\n"
        #             if len(originalWordsList) > OK_ORIGINAL_WORDS_COUNT:
        #                 fromList.append( (len(originalWordsList),outputString) )
        #             if len(translatedWordsList) > OK_TRANSLATED_WORDS_COUNT:
        #                 toList.append( (len(translatedWordsList),outputString) )
        #             if len(originalWordsList) > OK_ORIGINAL_WORDS_COUNT \
        #             or len(translatedWordsList) > OK_TRANSLATED_WORDS_COUNT:
        #                 exportFile.write( outputString )
        #     with open( alignedAnalysisOutputFolderpath.joinpath( f'{self.abbreviation}_LargeAggregates.byOriginalCount.txt' ), 'wt', encoding='utf-8' ) as exportFile:
        #         for count,outputString in sorted( fromList, reverse=True ):
        #             exportFile.write( outputString )
        #     with open( alignedAnalysisOutputFolderpath.joinpath( f'{self.abbreviation}_LargeAggregates.byTranslatedCount.txt' ), 'wt', encoding='utf-8' ) as exportFile:
        #         for count,outputString in sorted( toList, reverse=True ):
        #             exportFile.write( outputString )

        # Save the original text without \w fields for easier reading
        #   (Both outputs below have the alignment information already removed)
        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', debuggingThisFunction, f"  InternalBible.analyseAndExportUWalignments writing {self.abbreviation} text-only USFM files…" )
        self._getBibleWithoutWFields().toUSFM3( BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( f'unfoldingWordAlignedTexts/{self.abbreviation}_TextOnly_USFM/' ) )
        # Check that we didn't mess up the original object -- it should still have the \\w fields with attributes
        # Actually, we'll leave this in, coz these files have each verse on a separate line,
        #   not each WORD on a separate line like the unfoldingWord originals
        self.toUSFM3( BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( f'unfoldingWordAlignedTexts/{self.abbreviation}_Normalised_USFM/' ) )

        if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', debuggingThisFunction,
f'''  InternalBible.analyseAndExportUWalignments: Have {len(aggregatedAlignmentsList):,} alignment entries for {self.abbreviation}
    Maximum of {maxOriginalWords} original language words in one {self.abbreviation} entry
    Maximum of {maxTranslatedWords} translated words in one {self.abbreviation} entry''' )
        #assert False, "We want to stop here"
    # end of InternalBible.analyseAndExportUWalignments
# end of class InternalBible



def briefDemo() -> None:
    """
    A very basic test/demo of the InternalBible class.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    # Since this is only designed to be a base class, it can't actually do much at all
    IB = InternalBible()
    IB.objectNameString = 'Dummy test Internal Bible object'
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, IB )

    # But we'll load a USFM Bible so we can test some other functions
    from BibleOrgSys.UnknownBible import UnknownBible
    from BibleOrgSys.Bible import Bible
    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX8Test2/' )
    uB = UnknownBible( testFolder )
    result = uB.search( autoLoadAlways=True, autoLoadBooks=True )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "IB Test", result )
    if isinstance( result, Bible ):
        iB = result
        if BibleOrgSysGlobals.strictCheckingFlag:
            iB.check()
            IBErrors = iB.getCheckResults()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, IBErrors )
        iB.doExtensiveChecks()

        if 0:
            searchOptions = {}
            searchOptions['bookList'] = None #['JNA','PE1']
            searchOptions['chapterList'] = None #[0]
            for searchString in ( "keen", "Keen", "junk", ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{searchString}:" )
                searchOptions['findText'] = searchString
                searchOptions['wordMode'] = 'Any'
                searchOptions['caselessFlag'] = False
                optionsDict, resultSummaryDict, sResult = iB.findText( searchOptions )
                adjResult = f"({len(sResult)}) {sResult if len(sResult)<20 else str(sResult[:20])+' …'}"
                if BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n  sResult for {adjResult!r} is {searchString}  {resultSummaryDict}" )
                searchOptions['wordMode'] = 'Whole'
                optionsDict, resultSummaryDict, sResult = iB.findText( searchOptions )
                adjResult = f"({len(sResult)}) {sResult if len(sResult)<20 else str(sResult[:20])+' …'}"
                if BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n  sResult for whole word {adjResult!r} is {searchString}  {resultSummaryDict}" )
                searchOptions['wordMode'] = 'Any'
                searchOptions['caselessFlag'] = True
                optionsDict, resultSummaryDict, sResult = iB.findText( searchOptions )
                adjResult = f"({len(sResult)}) {sResult if len(sResult)<20 else str(sResult[:20])+' …'}"
                if BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n  sResult for caseless {adjResult!r} is {searchString}  {resultSummaryDict}" )
# end of InternalBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    # Since this is only designed to be a base class, it can't actually do much at all
    IB = InternalBible()
    IB.objectNameString = 'Dummy test Internal Bible object'
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, IB )

    # But we'll load a USFM Bible so we can test some other functions
    from BibleOrgSys.UnknownBible import UnknownBible
    from BibleOrgSys.Bible import Bible
    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX8Test2/' )
    uB = UnknownBible( testFolder )
    result = uB.search( autoLoadAlways=True, autoLoadBooks=True )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "IB Test", result )
    if isinstance( result, Bible ):
        iB = result
        if BibleOrgSysGlobals.strictCheckingFlag:
            iB.check()
            IBErrors = iB.getCheckResults()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, IBErrors )
        iB.doExtensiveChecks()

        if 0:
            searchOptions = {}
            searchOptions['bookList'] = None #['JNA','PE1']
            searchOptions['chapterList'] = None #[0]
            for searchString in ( "keen", "Keen", "junk", ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{searchString}:" )
                searchOptions['findText'] = searchString
                searchOptions['wordMode'] = 'Any'
                searchOptions['caselessFlag'] = False
                optionsDict, resultSummaryDict, sResult = iB.findText( searchOptions )
                adjResult = f"({len(sResult)}) {sResult if len(sResult)<20 else str(sResult[:20])+' …'}"
                if BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n  sResult for {adjResult!r} is {searchString}  {resultSummaryDict}" )
                searchOptions['wordMode'] = 'Whole'
                optionsDict, resultSummaryDict, sResult = iB.findText( searchOptions )
                adjResult = f"({len(sResult)}) {sResult if len(sResult)<20 else str(sResult[:20])+' …'}"
                if BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n  sResult for whole word {adjResult!r} is {searchString}  {resultSummaryDict}" )
                searchOptions['wordMode'] = 'Any'
                searchOptions['caselessFlag'] = True
                optionsDict, resultSummaryDict, sResult = iB.findText( searchOptions )
                adjResult = f"({len(sResult)}) {sResult if len(sResult)<20 else str(sResult[:20])+' …'}"
                if BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n  sResult for caseless {adjResult!r} is {searchString}  {resultSummaryDict}" )
# end of InternalBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of InternalBible.py
