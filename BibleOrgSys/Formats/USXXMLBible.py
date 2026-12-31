#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# USXXMLBible.py
#
# Module handling compilations of USX Bible books
#
# Copyright (C) 2012-2025 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating complete or partial USX Bibles.

CHANGELOG:
    2023-09-28 Add test for USFMAllExpandedCharacterMarkers in main()
    2025-06-01 Handle missing book file
    2026-12-17 Export milestones as <ms> elements, and USFM attributes as XML attributes
    2026-12-20 Drop character formatting (e.g., \\sup) from book header paragraphs (e.g., \\h, \\toc1), which USX only allows to contain text
    2026-12-29 Export figures, reference targets, peripheral divisions, optional line breaks, study notes (with their categories),
                    and alternate and published numbers as proper USX3 elements and attributes
    2026-12-30 Export standalone custom markers (e.g., \\z1) as <ms> elements, and ignore custom markers when validating
                    Always write a <book> element, even if the source has no \\id line,
                        and start a paragraph for any verses that aren't in one
    2026-12-31 Nest any reference or verse number fields in footnotes inside the footnote text (because that's what USX3 requires)
                    Don't use character styles for alternate numbers in the middle of the text (because USX 3.1 doesn't allow them),
                        and escape angle brackets in USX2
"""
import os
from pathlib import Path
import logging
import multiprocessing
import re
import usfm_markers_py
import tarfile
import traceback
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.InputOutput.USXFilenames import USXFilenames
from BibleOrgSys.InputOutput.MLWriter import getXMLSyntaxError, MLWriter
from BibleOrgSys.Formats.USXXMLBibleBook import USXXMLBibleBook
from BibleOrgSys.Bible import Bible
from BibleOrgSys.Internals.ExportHelpers import getAlignmentMilestones, getPublishedChapterNumber, getVerseEndIndexes
from BibleOrgSys.Internals.InlineMarkup import USFM_MILESTONE_RE, USFM_OPTIONAL_LINE_BREAK_RE, USFM_TABLE_CELL_RE, parseAttributes, convertUSFMCharacterMarkersToXML, \
                            removeMilestonesAndAttributes, advancePrechapterV, \
                            FOOTNOTE_CONTENT_MARKER_OPENERS as USX2_FOOTNOTE_CONTENT_MARKER_OPENERS, FOOTNOTE_CONTENT_MARKER_CLOSERS as USX2_FOOTNOTE_CONTENT_MARKER_CLOSERS # Includes \xt
import bos_books_codes_py
from BibleOrgSys.Reference.BookCode import BookCode
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from bible_organisational_system import InternalBibleExtraList
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BibleReferences import BibleReferenceList
from usfm_markers_py import USFM_BIBLE_PARAGRAPH_MARKERS, USFM_PRECHAPTER_MARKERS


LAST_MODIFIED_DATE = '2026-12-31' # by Claude for RJH
SHORT_PROGRAM_NAME = "USXXMLBibleHandler"
PROGRAM_NAME = "USX XML Bible handler"
PROGRAM_VERSION = '0.63'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False

# Footnote content markers (USFM 3) that become <char style="..."> (\\xt in a footnote runs until the next marker, like \\ft)
FOOTNOTE_CONTENT_MARKERS = ('ft','fq','fqa','fk','fl','fw','fp','fv','fdc','fm')
FOOTNOTE_CONTENT_MARKER_OPENERS = tuple( f'{marker} ' for marker in FOOTNOTE_CONTENT_MARKERS )
FOOTNOTE_CONTENT_MARKER_CLOSERS = tuple( f'{marker}*' for marker in FOOTNOTE_CONTENT_MARKERS )

# A note caller is normally one character, e.g., + or - or a (but a longer word is likely to be the start of the note text)
NOTE_CALLER_RE = re.compile( r'((?:&[a-z]+;|[^\s<&]){1,2})(?:\s+|(?=<))' )

CHAR_OR_CUSTOM_MILESTONE_TAG_RE = re.compile( r'<char\b[^>]*>|</char>|<ms style="z[^>]*/>' )

logger = logging.getLogger( SHORT_PROGRAM_NAME )


def removeCustomUSXMarkers( USXText:str ) -> str:
    """
    Remove the tags of custom character fields and milestones, e.g., <char style="zuntr">DOM</char> becomes DOM
        so that the rest can be validated.

    The USFM/USX documentation says that user extensions (which start with z) aren't part of the standard,
        and that they can be ignored, but the official schema doesn't allow for them.
    """
    openFields:list[bool] = [] # True for custom ones

    def adjustTag( match ) -> str:
        tag = match.group(0)
        if tag.startswith( '<ms' ): return ''
        if tag == '</char>': return '' if openFields and openFields.pop() else tag
        isCustom = 'style="z' in tag
        if not tag.endswith( '/>' ): openFields.append( isCustom )
        return '' if isCustom else tag

    return CHAR_OR_CUSTOM_MILESTONE_TAG_RE.sub( adjustTag, USXText )
# end of removeCustomUSXMarkers


def splitNoteCaller( noteText:str ) -> tuple[str,str]:
    """
    Split the beginning of a footnote or cross-reference (up to its first note marker) into the caller and any text,
        e.g., '+ ' gives ('+','') but '+ <char style="nd">Lord</char> or' gives ('+','<char style="nd">Lord</char> or').

    Some imported Bibles have the text of the note without any caller, so then the caller defaults to +.

    The caller is returned ready to go inside an XML attribute.
    """
    noteText = noteText.strip()
    if '<' not in noteText and ' ' not in noteText: caller, text = noteText, '' # The usual case
    else:
        match = NOTE_CALLER_RE.match( noteText )
        caller, text = (match.group(1), noteText[match.end():]) if match else ('+', noteText)
    return caller.replace( '"', '&quot;' ), text
# end of splitNoteCaller


def USXXMLBibleFileCheck( givenFolderName:Path|str, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | USXXMLBible | int | None':
    """
    Given a folder, search for USX Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one USX Bible is found,
        returns the loaded USXXMLBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"USXXMLBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"USXXMLBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"USXXMLBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" USXXMLBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles = [], []
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                continue # don't visit these directories
            foundFolders.append( something )
        elif os.path.isfile( somepath ): foundFiles.append( something )

    # See if there's an USXBible project here in this given folder
    numFound = 0
    UFns = USXFilenames( givenFolderName ) # Assuming they have standard Paratext style filenames
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
        dPrint( 'Never', DEBUGGING_THIS_MODULE, UFns )
    #filenameTuples = UFns.getPossibleFilenameTuples( strictCheck=True )
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'P', len(filenameTuples) )
    filenameTuples = UFns.getConfirmedFilenameTuples( strictCheck=True )
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'C', len(filenameTuples) )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Confirmed:", len(filenameTuples), filenameTuples )
    if BibleOrgSysGlobals.verbosityLevel > 2 and filenameTuples: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Found {len(filenameTuples)} USX file{'' if len(filenameTuples)==1 else 's'}." )
    if filenameTuples:
        numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "USXXMLBibleFileCheck got", numFound, givenFolderName )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            uB = USXXMLBible( givenFolderName )
            if autoLoad or autoLoadBooks: uB.preload() # Determine the filenames
            if autoLoadBooks: uB.loadBooks() # Load and process the book files
            return uB
        return numFound

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, f'{thisFolderName}/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"USXXMLBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    USXXMLBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ): foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder

        # See if there's an USX Bible with standard Paratext style filenames here in this folder
        UFns = USXFilenames( tryFolderName ) # Assuming they have standard Paratext style filenames
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
            dPrint( 'Never', DEBUGGING_THIS_MODULE, UFns )
        #filenameTuples = UFns.getPossibleFilenameTuples()
        filenameTuples = UFns.getConfirmedFilenameTuples( strictCheck=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Confirmed:", len(filenameTuples), filenameTuples )
        if BibleOrgSysGlobals.verbosityLevel > 2 and filenameTuples: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Found {len(filenameTuples)} USX files: {filenameTuples}" )
        elif BibleOrgSysGlobals.verbosityLevel > 1 and filenameTuples and DEBUGGING_THIS_MODULE:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Found {len(filenameTuples)} USX file{'' if len(filenameTuples)==1 else 's'}" )
        if filenameTuples:
            foundProjects.append( tryFolderName )
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "USXXMLBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            uB = USXXMLBible( foundProjects[0] )
            if autoLoad or autoLoadBooks: uB.preload() # Determine the filenames
            if autoLoadBooks: uB.loadBooks() # Load and process the book files
            return uB
        return numFound
# end of USXXMLBibleFileCheck



class USXXMLBible( Bible ):
    """
    Class to load and manipulate USX Bibles.

    """
    def __init__( self, givenFolderName, givenName=None, givenAbbreviation=None, encoding:str='utf-8', *, versification=None ) -> None:
        """
        Create the internal USX Bible object.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USXXMLBible.__init__( {givenFolderName}, {givenName}, {givenAbbreviation}, {encoding} )" )
        self.doExtraChecking = DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag

         # Setup and initialise the base class first
        Bible.__init__( self, versification=versification )
        self.objectNameString = 'USX XML Bible object'
        self.objectTypeString = 'USX'

        self.givenFolderName, self.givenName, self.abbreviation, self.encoding = givenFolderName, givenName, givenAbbreviation, encoding # Remember our parameters
        self.sourceFolder = self.givenFolderName

        # Now we can set our object variables
        self.name = self.givenName
        if not self.name: self.name = os.path.basename( self.givenFolderName )
        if not self.name: self.name = os.path.basename( self.givenFolderName[:-1] ) # Remove the final slash
        if not self.name: self.name = 'USX Bible'
    # end of USXXMLBible.__init_


    def preload( self ) -> None:
        """
        Tries to determine USX filename pattern.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USXXMLBible.preload() from {self.sourceFolder}" )

        # Do a preliminary check on the readability of our folder
        if not os.access( self.givenFolderName, os.R_OK ):
            logging.error( f"USXXMLBible: File {self.givenFolderName!r} is unreadable" )

        # Find the filenames of all our books
        self.USXFilenamesObject = USXFilenames( self.givenFolderName )
        self._loadVersificationProjectMetadata()
        self.possibleFilenameDict = {}
        filenameTuples = self.USXFilenamesObject.getConfirmedFilenameTuples()
        if not filenameTuples: # Try again
            filenameTuples = self.USXFilenamesObject.getPossibleFilenameTuples()
        for BBB,filename in filenameTuples:
            self.availableBBBs.add( BBB )
            self.possibleFilenameDict[BBB] = filename

        self.preloadDone = True
    # end of USXXMLBible.preload


    def loadBook( self, BBB:BookCode, filename=None ) -> None:
        """
        NOTE: You should ensure that preload() has been called first.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USXXMLBible.loadBook( {BBB}, {filename} )" )
        if self.doExtraChecking:
            assert self.preloadDone

        if BBB not in self.bookNeedsReloading or not self.bookNeedsReloading[BBB]:
            if BBB in self.books:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} is already loaded -- returning" )
                return # Already loaded
            if BBB in self.triedLoadingBook:
                logging.warning( f"We had already tried loading USX {BBB} for {self.name}" )
                return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True

        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  USXXMLBible: Loading {BBB} from {self.name} from {self.sourceFolder}…" )
        if filename is None:
            try: filename = self.possibleFilenameDict[BBB]
            except KeyError:
                logging.critical( f"USX XML Bible was unable to discover a filename for {self.name} {BBB} -- skipping" )
                self.bookNeedsReloading[BBB] = False
                return

        UBB = USXXMLBibleBook( self, BBB )
        UBB.load( filename, self.givenFolderName, self.encoding )
        UBB.validateMarkers()
        #for j, something in enumerate( UBB._processedLines ):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, something )
            #if j > 100: break
        #for j, something in enumerate( sorted(UBB._CVIndex) ):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, something )
            #if j > 50: break
        self.stashBook( UBB )
        self.bookNeedsReloading[BBB] = False
    # end of USXXMLBible.loadBook


    def _loadBookMP( self, BBB:BookCode, filename=None ) -> USXXMLBibleBook|str|None:
        """
        Used for multiprocessing.

        If the book can't be loaded, returns a string with the error.

        NOTE: You should ensure that preload() has been called first.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USXXMLBible._loadBookMP( {BBB}, {filename} )" )
        if self.doExtraChecking:
            assert self.preloadDone

        if BBB in self.books: return # Already loaded
        if BBB in self.triedLoadingBook:
            logging.warning( f"We had already tried loading USX {BBB} for {self.name}" )
            return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True

        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  USXXMLBible: Loading {BBB} from {self.name} from {self.sourceFolder}…" )
        if filename is None: filename = self.possibleFilenameDict[BBB]
        UBB = USXXMLBibleBook( self, BBB )
        try:
            UBB.load( filename, self.givenFolderName, self.encoding )
            UBB.validateMarkers()
        except Exception as err: # Don't lose the whole Bible because of one bad book
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: raise
            return self._describeBookLoadError( BBB, filename, err )
        #for j, something in enumerate( UBB._processedLines ):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, something )
            #if j > 100: break
        #for j, something in enumerate( sorted(UBB._CVIndex) ):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, something )
            #if j > 50: break
        return UBB
    # end of USXXMLBible._loadBookMP


    def _describeBookLoadError( self, BBB:BookCode, filename, err:Exception ) -> str:
        """
        Log a book that couldn't be loaded, and return a description of the error (to be saved in the load errors).
        """
        if not isinstance( err, ValueError ): # It's not a problem that we expected
            logging.error( ''.join( traceback.format_exception( err ) ) )
        errorMsg = f"Left out {BBB} because {filename} couldn't be loaded: {str(err) or type(err).__name__}"
        logging.critical( f"USXXMLBible: {errorMsg}" )
        return errorMsg
    # end of USXXMLBible._describeBookLoadError


    def loadBooks( self ) -> None:
        """
        Load the books.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"USXXMLBible: Loading {self.name} books from {self.givenFolderName}…" )

        if not self.preloadDone: self.preload()
        loadErrors:list[str] = []

        # Do a preliminary check on the contents of our folder
        foundFiles, foundFolders = [], []
        for something in os.listdir( self.givenFolderName ):
            somepath = os.path.join( self.givenFolderName, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )
            else: logging.error( f"Not sure what {self.givenFolderName!r} is in {somepath}!" )
        if foundFolders: logging.info( f"USXXMLBible.loadBooks: Surprised to see subfolders in {foundFolders!r}: {self.givenFolderName}" )
        if not foundFiles:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USXXMLBible.loadBooks: Couldn't find any files in {self.givenFolderName!r}" )
            return # No use continuing

        # Load the books one by one -- assuming that they have regular Paratext style filenames
        if BibleOrgSysGlobals.maxProcesses > 1 \
        and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
            # Load all the books as quickly as possible
            parameters = []
            for BBB,filename in self.USXFilenamesObject.getConfirmedFilenameTuples():
                parameters.append( BBB )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "parameters", parameters )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {len(parameters)} {'USX'} books using {BibleOrgSysGlobals.maxProcesses} processes…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various books may be interspersed." )
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( self._loadBookMP, parameters ) # have the pool do our loads
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "results", results )
                #assert len(results) == len(parameters)
                for j, UBB in enumerate( results ):
                    BBB = parameters[j]
                    if UBB is None: continue # Already loaded
                    if isinstance( UBB, str ): loadErrors.append( UBB ); continue # It couldn't be loaded
                    #self.books[BBB] = UBB
                    UBB.containerBibleObject = self # Because the pickling and unpickling messes this up
                    self.stashBook( UBB )
                    # Make up our book name dictionaries while we're at it
                    assumedBookNames = UBB.getAssumedBookNames()
                    for assumedBookName in assumedBookNames:
                        self.BBBToNameDict[BBB] = assumedBookName
                        assumedBookNameLower = assumedBookName.lower()
                        self.bookNameDict[assumedBookNameLower] = BBB # Store the deduced book name (just lower case)
                        self.combinedBookNameDict[assumedBookNameLower] = BBB # Store the deduced book name (just lower case)
                        if ' ' in assumedBookNameLower: self.combinedBookNameDict[assumedBookNameLower.replace(' ','')] = BBB # Store the deduced book name (lower case without spaces)
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for BBB,filename in self.possibleFilenameDict.items():
                try: self.loadBook( BBB, filename ) # also saves it
                except Exception as err: # Don't lose the whole Bible because of one bad book
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: raise
                    loadErrors.append( self._describeBookLoadError( BBB, filename, err ) )
        if loadErrors: self.checkResultsDictionary['Load Errors'] = loadErrors

        if not self.books: # Didn't successfully load any regularly named books -- maybe the files have weird names??? -- try to be intelligent here
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"USXXMLBible.loadBooks: Didn't find any regularly named USX files in {self.givenFolderName!r}" )
            #for thisFilename in foundFiles:
                ## Look for BBB in the ID line (which should be the first line in a USX file)
                #isUSX = False
                #thisPath = os.path.join( self.givenFolderName, thisFilename )
                #try:
                    #with open( thisPath ) as possibleUSXFile: # Automatically closes the file when done
                        #for line in possibleUSXFile:
                            #if line.startswith( '\\id ' ):
                                #USXId = line[4:].strip()[:3] # Take the first three non-blank characters after the space after id
                                #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Have possible USX ID {USXId!r}" )
                                #BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USXId )
                                #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"BBB is {BBB!r}" )
                                #isUSX = True
                            #break # We only look at the first line
                #except UnicodeDecodeError: isUSX = False
                #if isUSX:
                    #UBB = USXXMLBibleBook( self, BBB )
                    #UBB.load( self.givenFolderName, thisFilename, self.encoding )
                    #UBB.validateMarkers()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBB )
                    #self.books[BBB] = UBB
                    ## Make up our book name dictionaries while we're at it
                    #assumedBookNames = UBB.getAssumedBookNames()
                    #for assumedBookName in assumedBookNames:
                        #self.BBBToNameDict[BBB] = assumedBookName
                        #assumedBookNameLower = assumedBookName.lower()
                        #self.bookNameDict[assumedBookNameLower] = BBB # Store the deduced book name (just lower case)
                        #self.combinedBookNameDict[assumedBookNameLower] = BBB # Store the deduced book name (just lower case)
                        #if ' ' in assumedBookNameLower: self.combinedBookNameDict[assumedBookNameLower.replace(' ','')] = BBB # Store the deduced book name (lower case without spaces)
            #if self.books: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USXXMLBible.loadBooks: Found {len(self.books)} irregularly named USX files" )

        self.countUnusedFiles( self.possibleFilenameDict.values() )
        self.doPostLoadProcessing()
    # end of USXXMLBible.loadBooks

    def load( self ) -> None:
        self.loadBooks()
# end of class USXXMLBible



IOR_RE = re.compile( r'<char style="ior">(.+?)</char>' )
NOTE_FIELD_RE = re.compile( r'\\(\+?)(?:(?!(?:f[a-z]*|x[a-z]+) )|(?<=\\\+)(?=f[vm] ))([a-y][a-z]*[1-5]?) ([^\\|]*)(?:\|([^\\]*))?\\\1\2\*' ) # A character field inside a note (excludes \\ft, \\xt, etc., except for nested \\+fv and \\+fm)
USX_CHAR_TAG_RE = re.compile( r'<char style="([^"]+)"[^>]*>|</char>' )
# The text of these comes in the following v~ or p~ line(s), even for ones like cls, lit, pmo, and qr that must always have some text
USX_OPEN_PARA_MARKERS = frozenset( USFM_BIBLE_PARAGRAPH_MARKERS ) | {'lh','lf','nb'}
# USX book header paragraphs (e.g., \h, \toc1, \rem) can only contain text, so character formatting (e.g., \sup) is dropped from them
USX_TEXT_ONLY_PARA_STYLES = ('ide','h','h1','h2','h3','toc1','toc2','toc3','toca1','toca2','toca3','rem','usfm')
USX_TABLE_CELL_RE = re.compile( r'\\(t[hc])([rc]?)(?:(\d+)(?:-(\d+))?)?(?: +|$|(?=[\\<]))' ) # e.g., \\th1, \\tcr2, \\tc1-2 (spans two columns)
USX_CELL_ALIGNMENTS = { '':'start', 'c':'center', 'r':'end' }
USX_WORD_FIELD_RE = re.compile( r'<char style="w"[^>]*>([^<]*)</char>' )
USX_ANY_CHAR_TAG_RE = re.compile( r'</?char\b[^>]*>' )
USX_NESTING_TAG_RE = re.compile( r'<(/?)(para|cell|note|char)\b[^>]*?(/?)>|<verse [^>]*\bsid="([^"]+)"' )
USX_XT_FIELD_RE = re.compile( r'\\(\+?)xt ([^|\\]*?)(?:\|[^\\]*)?\\\1xt\*' ) # e.g., \\xt Mark 1:2\\xt*
USX_REFERENCE_FIELD_RE = re.compile( r'\\(\+?)ref ([^|]*?)(?:\|([^\\]*))?\\\1ref\*' ) # e.g., \\ref 6:8|MIC 6:8\\ref*
USX_ALTERNATE_NUMBER_RE = re.compile( r'\s*\\(?:va|ca) (\d+\w*(?:[-,:]\d+\w*)*)\s*\\(?:va|ca)\*\s*' ) # At the start of the text, e.g., \\va 2\\va*
USX_EMBEDDED_NUMBER_RE = re.compile( r'\\(\+?)(va|ca) ([^\\]*)\\\1\2\*' ) # Anywhere in the text
USX_NOTE_CATEGORY_RE = re.compile( r'\\cat ([^\\]*)\\cat\*\s*' )
USFM_NOTE_OPENER_RE = re.compile( r'\\(f|fe|x|ef|efe|ex) ' )
USX_FIGURE_ATTRIBUTE_NAMES = { 'src':'file', 'desc':'alt' } # USFM3 to USX3 (the others are the same)
USFM2_FIGURE_FIELD_NAMES = ('alt','file','size','loc','copy','','ref') # \\fig DESC|FILE|SIZE|LOC|COPY|CAP|REF\\fig*
USX_ATTRIBUTES_RE = re.compile( r'\|([^<>|]*)(?=</char>)' ) # e.g., the |lang="ro" in <char style="wl">jeg|lang="ro"</char>

def getUSFMBookCode( BBB:BookCode|None ) -> str:
    """
    Returns the uppercase USFM book code, e.g., 2CO for CO2,
        or an empty string if it can't be found.
    """
    if not BBB: return ''
    try: return bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()
    except KeyError: return ''
# end of getUSFMBookCode


REF_BIT_RE = re.compile( r'(\s*)((?:[1-4]\s?)?[A-Z][A-Za-z]+\.?\s)?(\d.*?)(\s+(?:\([^)]*\)|header))?(\s*\.?)$' ) # leading space, book name, list of items, note, e.g., (LXX), final period
REF_ITEM_RE = re.compile( r'(\d{1,3})(?::(\d{1,3}))?([a-e]?)(?:([-–])(\d{1,3})(?::(\d{1,3}))?([a-e]?))?$' ) # e.g., 3, 3:4, 3:4b, 3-5, 3:4-6, 3:4–5:6
REF_SEPARATOR_RE = re.compile( r'(,\s?)' )
# USX3 only allows these <char> styles directly inside notes, with all others (e.g., xt or fv in a footnote) having to be nested inside one of these
USX3_FOOTNOTE_CHAR_STYLES = ('fr','ft','fk','fqa','fq','fl','fw','fdc','fp')
USX3_XREF_CHAR_STYLES = ('xop','xo','xta','xt','xk','xq','xot','xnt','xdc')
USX_CHAR_TAG_RE = re.compile( r'<char style="([^"]+)"([^>]*)>|</char>' )

def nestUSX3NoteChars( noteXML:str ) -> str:
    """
    Given the XML of a footnote, nest any character styles that aren't allowed directly inside a <note>, e.g.,
            <char style="ft" closed="false">See </char><char style="xt">3:4</char><char style="ft" closed="false">.</char>
        becomes
            <char style="ft" closed="false">See <char style="xt">3:4</char>.</char>

    Custom styles (starting with z) and styles that belong to the other kind of note are left as they are.
    """
    def needsNesting( style:str ) -> bool:
        return style not in USX3_FOOTNOTE_CHAR_STYLES and style not in USX3_XREF_CHAR_STYLES[:3] + USX3_XREF_CHAR_STYLES[4:] and style[0] != 'z'

    # Divide the note into [style, attributes, contents] for each outside <char>, with style being None for anything between them
    parts:list[list] = []
    depth = pos = 0
    for match in USX_CHAR_TAG_RE.finditer( noteXML ):
        if match.group( 1 ): # It's an opening tag
            if depth == 0:
                if match.start() > pos: parts.append( [None, '', noteXML[pos:match.start()]] )
                parts.append( [match.group( 1 ), match.group( 2 ), ''] )
                pos = match.end()
            depth += 1
        else:
            depth -= 1
            if depth < 0: return noteXML # Something's wrong, so don't make it worse
            if depth == 0:
                parts[-1][2] = noteXML[pos:match.start()]
                pos = match.end()
    if depth or not any( style and needsNesting( style ) for style,_attributes,_contents in parts ): return noteXML # This is the usual case
    parts.append( [None, '', noteXML[pos:]] )

    newParts:list[list] = []
    isNested = False # True if the last one of our new parts ends with something that we nested
    for style,attributes,contents in parts:
        previousStyle = newParts[-1][0] if newParts else None
        if style and needsNesting( style ):
            nestedXML = f'<char style="{style}"{attributes.replace( ' closed="false"', '' )}>{contents}</char>'
            if previousStyle in USX3_FOOTNOTE_CHAR_STYLES and previousStyle != 'fr' and (style != 'xt' or previousStyle in ('ft','fp')):
                newParts[-1][2] += nestedXML
            else: newParts.append( ['ft', ' closed="false"', nestedXML] )
            isNested = True
        elif isNested and style == 'ft' and previousStyle in ('ft','fp'): # It's just the continuation of the text
            newParts[-1][2] += contents
            isNested = False
        else:
            newParts.append( [style, attributes, contents] )
            isNested = False
    return ''.join( f'<char style="{style}"{attributes}>{contents}</char>' if style else contents for style,attributes,contents in newParts )
# end of nestUSX3NoteChars


def makeRefs( BBB:BookCode, C:str, V:str, BRL, text:str ) -> str:
    """
    Used for ior and xt fields to make computer-readable ref fields,
        e.g., 'Lev 23:33-36,39-43 (LXX).' gives
            '<ref loc="LEV 23:33-36">Lev 23:33-36</ref>,<ref loc="LEV 23:39-43">39-43</ref> (LXX).'

    A reference without a book name (e.g., 3:4) is to the last book mentioned, else to the given BBB.
    A number without a chapter (e.g., Jdg 7–8 or 1–41) is a chapter, except in single-chapter books (e.g., Oba 1-14).
    Text that can't be parsed is kept but not made into a <ref>.
    Text that already has <ref> fields (because the source told us the targets) is left unchanged.
    """
    if '<ref ' in text: return text
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f'makeRefs( {text} )…' )
    currentBBB = BBB
    bitResults = []
    for bit in text.split( ';' ):
        bitResult = bit
        bitMatch = REF_BIT_RE.match( bit )
        if bitMatch:
            leadingSpace, bookText, itemsText, noteText, finalText = bitMatch.groups()
            refBBB = currentBBB
            if bookText:
                refBBB = BRL.getBBBFromText( bookText.strip().rstrip( '.' ) )
            USFMBookCode = getUSFMBookCode( refBBB )
            if USFMBookCode:
                singleChapterBook = bos_books_codes_py.is_single_chapter_book( refBBB )
                refParts, refC = [], None # refC is the chapter for following verse numbers in a list, e.g., 3:4,7
                for j,piece in enumerate( REF_SEPARATOR_RE.split( itemsText ) ):
                    if j % 2: refParts.append( piece ); continue # It's a separator
                    itemMatch = REF_ITEM_RE.match( piece )
                    if not itemMatch: refParts = None; break
                    n1, n2, _s1, bridge, n3, n4, _s2 = itemMatch.groups() # (verse suffixes aren't used in loc)
                    if n2: # It starts with chapter:verse
                        refC = n1
                        loc = f'{n1}:{n2}'
                        if bridge: loc += f'-{n3}:{n4}' if n4 else f'-{n3}'
                    elif n4: refParts = None; break # e.g., 3-4:5 is unexpected
                    elif refC: # It's a verse (or verse range) in the chapter given earlier
                        loc = f'{refC}:{n1}-{n3}' if bridge else f'{refC}:{n1}'
                    elif singleChapterBook: # It's a verse (or verse range)
                        loc = f'1:{n1}-{n3}' if bridge else f'1:{n1}'
                    else: # It's a chapter (or chapter range)
                        loc = f'{n1}-{n3}' if bridge else n1
                    refText = f'{bookText}{piece}' if j==0 and bookText else piece
                    refParts.append( f'<ref loc="{USFMBookCode} {loc}">{refText}</ref>' )
                if refParts is not None:
                    bitResult = f"{leadingSpace}{''.join(refParts)}{noteText or ''}{finalText}"
                    currentBBB = refBBB
        if bitResult == bit and bit.strip():
            logging.warning( f"toUSX makeRefs couldn't parse {bit!r} at {BBB} {C}:{V} so didn't make a <ref> (but kept the text)" )
        bitResults.append( bitResult )
    refString = ';'.join( bitResults )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
        vPrint( 'Never', DEBUGGING_THIS_MODULE, f"  makeRefs returning {refString}" )
    return refString
# end of makeRefs for USX3


def balanceUSXTags( USXFilepath:Path|str ) -> list[str]:
    """
    Encoding errors in the source files (e.g., a missing \\qs* or an extra \\tl*) can give <char> tags that don't match up.

    Fixes the file by closing any unclosed <char> fields at the end of their paragraph (or table cell or note),
        and by removing any unmatched </char> tags. No Bible text is changed.

    Returns a list of descriptions of what was changed.
    """
    with open( USXFilepath, 'rt', encoding='utf-8', newline='' ) as USXFile: USXText = USXFile.read() # Keep any BOM and line endings
    pieces, changes, openTags = [], [], []
    lastIndex, verseReference = 0, 'introduction'
    for match in USX_NESTING_TAG_RE.finditer( USXText ):
        closeSlash, tag, selfcloseSlash, startReference = match.groups()
        if startReference: verseReference = startReference; continue
        if selfcloseSlash: continue
        if not closeSlash: openTags.append( tag ); continue
        if tag == 'char':
            if openTags and openTags[-1] == 'char': openTags.pop()
            else: # There's nothing to close
                pieces.append( USXText[lastIndex:match.start()] )
                lastIndex = match.end()
                changes.append( f"removed unmatched </char> after {verseReference}" )
        elif tag in openTags:
            while openTags[-1] != tag: # Close any unclosed fields first
                pieces.append( f'{USXText[lastIndex:match.start()]}</{openTags[-1]}>' )
                lastIndex = match.start()
                changes.append( f"closed unclosed <{openTags.pop()}> after {verseReference}" )
            openTags.pop()
    if changes:
        pieces.append( USXText[lastIndex:] )
        with open( USXFilepath, 'wt', encoding='utf-8', newline='' ) as USXFile: USXFile.write( ''.join( pieces ) )
    return changes
# end of balanceUSXTags


USX_STRONGS_RE = re.compile( r'([HGhg])(\d{1,5}):?([A-Za-z]?)' )
def getUSXStrongsNumbers( strongsString:str ) -> str:
    """
    USX3 requires at least four digits, and a colon before any letter,
        e.g., H430 becomes H0430, and H1254a,H853 becomes H1254:a,H0853

    Anything that we don't recognise is returned unchanged (e.g., b:H7225).
    """
    matches = [USX_STRONGS_RE.fullmatch( bit ) for bit in re.split( r'[,\s]+', strongsString.strip() )]
    if not all( matches ): return strongsString
    return ','.join( f"{match.group(1).upper()}{match.group(2).zfill( 4 )}{':' if match.group(3) else ''}{match.group(3).lower()}" for match in matches )
# end of USXXMLBible.getUSXStrongsNumbers


def createUSXXMLBible( self, outputFolderpath:Path|str, controlDict, validationSchema ) -> bool:
    """
    Or toUSX3XML

    self is a BibleWriter object.

    Using settings from the given control file,
        converts the USFM information to UTF-8 USX 3.0 XML files.

    See https://ubsicap.github.io/usx/ for more information.

    If a schema is given (either a path or URL), the XML output files are validated.
    """
    import zipfile
    import tarfile

    from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
    from usfm_markers_py import USFM_PRECHAPTER_MARKERS
    from BibleOrgSys.InputOutput.MLWriter import MLWriter
    from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
    from BibleOrgSys.Reference.BibleReferences import BibleReferenceList

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Running createUSXXMLBible( {outputFolderpath} )…" )
    if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert self.books

    filesFolder = os.path.join( outputFolderpath, 'USX3Files/' )
    if not os.access( filesFolder, os.F_OK ): os.makedirs( filesFolder ) # Make the empty folder if there wasn't already one there

    ignoredMarkers, unhandledMarkers, unhandledBooks = set(), set(), []


    def writeUSXBook( BBB:BookCode, bkData ) -> tuple|None:
        """
        Writes a book to the filesFolder.
        """
        def _getAttributeString( USFMmarker:str, USFMattributes:str|None ) -> str:
            """
            Convert USFM attributes to XML ones, e.g., |MRK 4:26 from \\vid to ref="MRK 4:26"
            """
            attributeDict:dict[str,str] = {}
            for name,value in parseAttributes( USFMmarker, USFMattributes ):
                if name == 'strong': value = getUSXStrongsNumbers( value )
                if name not in attributeDict: attributeDict[name] = value
                elif value != attributeDict[name]: # XML can't have the same attribute twice (but it's harmless if it's just repeated, e.g., x-tw in the UHB)
                    logger.error( f"toUSXXML: Ignored second {name} attribute {value!r} (after {attributeDict[name]!r}) for \\{USFMmarker} in {BBB} {C}:{V}" )
            return ''.join( f''' {name}="{value.replace('"','&quot;')}"''' for name,value in attributeDict.items() )

        def _convertMilestone( match ) -> str:
            """ Convert a USFM milestone, e.g., \\qt-s |who="Pilate"\\* to <ms style="qt-s" who="Pilate" /> """
            return f'<ms style="{match.group(1)}"{_getAttributeString( match.group(1), match.group(2) )} />'

        def _convertReferenceField( match ) -> str:
            """ Convert a USFM reference, e.g., \\ref 6:8|MIC 6:8\\ref* to <ref loc="MIC 6:8">6:8</ref> """
            _nested, refText, attributes = match.groups()
            loc = dict( parseAttributes( 'ref', attributes ) ).get( 'loc', '' ) or ( attributes or '' ).strip()
            if loc and '=' not in loc:
                loc = loc.replace( '"', '&quot;' )
                # USX only allows one range in each loc, so split up others, e.g., Luke 3.21,22 with loc="LUK 3:21,22"
                locBits, textBits = loc.split( ',' ), refText.split( ',' )
                if len(locBits) > 1 and len(locBits) == len(textBits):
                    chapterStart, colon, _verses = locBits[0].partition( ':' ) # e.g., LUK 3
                    book = chapterStart.partition( ' ' )[0]
                    locs = [locBits[0]]
                    for locBit in locBits[1:]:
                        locBit = locBit.strip()
                        if ':' in locBit: chapterStart = f"{book} {locBit.partition( ':' )[0]}"
                        locs.append( f'{chapterStart}:{locBit}' if colon and ':' not in locBit else f'{book} {locBit}' )
                    return ','.join( f'<ref loc="{newLoc}">{textBit}</ref>' for newLoc,textBit in zip( locs, textBits ) )
                return f'<ref loc="{loc}">{refText}</ref>'
            return makeRefs( BBB, C,V, self.genericBRL, refText )

        def _convertFigure( figureText:str ) -> str:
            """
            Convert a USFM3 (or USFM2) figure to a USX one, e.g., Caption|src="a.jpg" size="col"
                to <figure style="fig" file="a.jpg" size="col">Caption</figure>
            """
            caption, _bar, attributeString = figureText.partition( '|' )
            attributes = { USX_FIGURE_ATTRIBUTE_NAMES.get(name,name):value for name,value in parseAttributes( 'fig', attributeString ) }
            if figureText.count( '|' ) >= 5: # It's a USFM2 one
                fields = [field.strip() for field in figureText.split( '|' )]
                attributes = { name:value for name,value in zip( USFM2_FIGURE_FIELD_NAMES, fields ) if name and value }
                caption = fields[5]
            attributes = { 'file':attributes.pop( 'file', '' ), **attributes } # The filename is compulsory
            attributeString = ''.join( f''' {name}="{value.replace('"','&quot;')}"''' for name,value in attributes.items() )
            return f'<figure style="fig"{attributeString}>{caption.strip()}</figure>'

        def _moveAttributes( adjText:str ) -> str:
            """
            Move the attributes of character fields into the opening tags,
                e.g., <char style="wl">jeg|lang="ro"</char> becomes <char style="wl" lang="ro">jeg</char>
            """
            for match in reversed( list( USX_ATTRIBUTES_RE.finditer( adjText ) ) ): # backwards, so that the earlier indexes stay correct
                openTags = [] # Find the innermost field that's still open
                for tagMatch in USX_CHAR_TAG_RE.finditer( adjText, 0, match.start() ):
                    if tagMatch.group(1): openTags.append( tagMatch )
                    elif openTags: openTags.pop()
                if not openTags: continue
                openTag = openTags[-1]
                adjText = f"{adjText[:openTag.end()-1]}{_getAttributeString( openTag.group(1), match.group(1) )}>" \
                            f"{adjText[openTag.end():match.start()]}{adjText[match.end():]}"
            return adjText

        def _convertNoteFields( noteText:str ) -> str:
            """
            Convert milestones and closed character fields inside a note, e.g., \\wl jeg|lang="ro"\\wl* to <char style="wl" lang="ro">jeg</char>
                so that they stay inside the \\ft, \\fq, \\xt, etc. field that they're in.
            """
            def convertField( match ) -> str:
                return f'<char style="{match.group(2)}"{_getAttributeString( match.group(2), match.group(4) )}>{match.group(3)}</char>' \
                        if match.group(2) in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers \
                        or (match.group(1) and match.group(2) in ('fv','fm')) else match.group(0)

            noteText = USFM_MILESTONE_RE.sub( _convertMilestone, noteText )
            if 'ref ' in noteText: noteText = USX_REFERENCE_FIELD_RE.sub( _convertReferenceField, noteText )
            while (newText := NOTE_FIELD_RE.sub( convertField, noteText )) != noteText: # The innermost fields get done first
                noteText = newText
            return noteText

        def _handleInternalTextMarkersForUSX( original_text:str ) -> str:
            """
            Handles character formatting markers within the original_text.
            Tries to find pairs of markers and replaces them with html char segments.

            Note: Has to do extra work for /w USFM markers with attributes
            """
            if not original_text: return ''
            if '//' in original_text and marker not in USX_TEXT_ONLY_PARA_STYLES and marker != 'id':
                original_text = USFM_OPTIONAL_LINE_BREAK_RE.sub( lambda match: match.group(0).replace( '//', '<optbreak/>' ), original_text )
            if '\\' not in original_text: return original_text
            # dPrint( 'Never', DEBUGGING_THIS_MODULE, "toUSXXML:hITM4USX:", BBB, C,V, marker, "'"+original_text+"'" )
            markerList = sorted( usfm_markers_py.get_marker_list_from_text( original_text ),
                                        key=lambda s: -len(s[4])) # Sort by longest characterContext first (maximum nesting)
            # for insideMarker, iMIndex, nextSignificantChar, fullMarker, characterContext, endIndex, markerField in markerList: # check for internal markers
            #     pass

            adjText = USFM_MILESTONE_RE.sub( _convertMilestone, original_text )
            if 'ref ' in adjText: adjText = USX_REFERENCE_FIELD_RE.sub( _convertReferenceField, adjText )
            # haveOpenChar = False
            for charMarker in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "_handleInternalTextMarkersForUSX", charMarker )
                # First do standard USFM character markers handling
                fullCharMarker = f'\\{charMarker} '
                if fullCharMarker in adjText:
                    # if haveOpenChar:
                    #     adjText = adjText.replace( 'CLOSED_BIT', ' closed="false"' ) # Fix up closed bit since it wasn't closed
                    #     logger.info( f"toUSXXML: USX export had to close automatically in {BBB} {C}:{V} {marker}:{original_text!r} now {adjText!r}" ) # The last marker presumably only had optional closing (or else we just messed up nesting markers)
                    # adjText = adjText.replace( fullCharMarker, f'{"</char>" if haveOpenChar else ""}<char style="{charMarker}"CLOSED_BIT>' )
                    adjText = adjText.replace( fullCharMarker, f'<char style="{charMarker}">' )
                    # haveOpenChar = True
                endCharMarker = f'\\{charMarker}*'
                if endCharMarker in adjText:
                    # if not haveOpenChar: # Then we must have a missing open marker (or extra closing marker)
                    #     logger.error( f"toUSXXML: Ignored extra {marker!r} closing marker in {charMarker} {BBB}:{C} {V}:{original_text!r} now {adjText!r}" )
                    #     adjText = adjText.replace( endCharMarker, '' ) # Remove the unused marker
                    # else: # looks good
                        # adjText = adjText.replace( 'CLOSED_BIT', '' ) # Fix up closed bit since it was specifically closed
                    adjText = adjText.replace( endCharMarker, '</char>' )
                        # haveOpenChar = False
                fullCharMarker = f'\\+{charMarker} '
                if fullCharMarker in adjText:
                    adjText = adjText.replace( fullCharMarker, f'<char style="{charMarker}">' )
                endCharMarker = f'\\+{charMarker}*'
                if endCharMarker in adjText:
                    adjText = adjText.replace( endCharMarker, '</char>' )
            if 'xt ' in adjText: adjText = USX_XT_FIELD_RE.sub( r'\2', adjText ) # USX only has xt inside notes, so just keep the reference(s)
            if '|' in adjText: # Put any USFM attributes into the opening tags
                adjText = _moveAttributes( adjText )
            if '\\z' in adjText or '\\+z' in adjText:
                # Handle custom (character) markers
                while True:
                    matchOpen = re.search( r'\\(\+?)z([\w\d]+)(?: |$)', adjText )
                    if not matchOpen: break
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Matched custom marker open '{matchOpen.group(0)}'" )
                    # adjText = adjText[:matchOpen.start(0)] + f'<char style="z{matchOpen.group(1)}"CLOSED_BIT>' + adjText[matchOpen.end(0):]
                    # haveOpenChar = True
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "adjText", adjText )
                    adjText, textAfter = adjText[:matchOpen.start(0)], adjText[matchOpen.end(0):]
                    matchClose = re.search( rf'\\{re.escape( matchOpen.group(1) )}z{matchOpen.group(2)}\*', textAfter )
                    if not matchClose: # Standalone ones, e.g., \\z1, only mark a place
                        adjText = f'{adjText}<ms style="z{matchOpen.group(2)}" />{textAfter}'
                    else:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Matched custom marker close '{matchClose.group(0)}'" )
                        adjText = f'{adjText}<char style="z{matchOpen.group(2)}">{textAfter[:matchClose.start(0)]}</char>{textAfter[matchClose.end(0):]}'
                        # if haveOpenChar:
                        #     adjText = adjText.replace( 'CLOSED_BIT', '' ) # Fix up closed bit since it was specifically closed
                        #     haveOpenChar = False
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "adjText", adjText )
            # if haveOpenChar:
            #     adjText = adjText.replace( 'CLOSED_BIT', ' closed="false"' ) # Fix up closed bit since it wasn't closed
            #     adjText += f"{'' if adjText[-1]==' ' else ' '}</char>"
            #     logger.info( f"toUSXXML: Had to close automatically in {BBB} {C}:{V} {marker}:{original_text!r} now {adjText!r}" )
            if '\\' in adjText: # still
                logger.critical( f"toUSXXML: Didn't handle a backslash in {BBB} {C}:{V} {marker}:{original_text!r} now {adjText!r}" )
                if self.doExtraChecking: need_to_fix_this_critical_error
            if 'CLOSED_BIT' in adjText:
                logger.critical( f"toUSXXML: Didn't handle a character style correctly in {BBB} {C}:{V} {marker}:{original_text!r} now {adjText!r}" )
            if '"ior"' in adjText: # Usually in \\iot lines
                # Make these into live references
                match = IOR_RE.search( adjText, 0 )
                while match:
                    adjText = f'{adjText[:match.start()]}<char style="ior">{makeRefs( BBB, C,V, self.genericBRL, match.group(1) )}</char>{adjText[match.end():]}'
                    match = IOR_RE.search( adjText, match.end() )

            # The following (unnecessary) code is simply to try to match the unexpected behaviour of Paratext 9.0 USX export
            if '<char style="add">' in adjText and BBB=='PSA' and C=='4':
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                    dPrint( 'Info', DEBUGGING_THIS_MODULE, f"{BBB} {C}:{V} '{adjText}'" )
            if adjText.startswith('<char style="add"><char style="w"'): # Paratext seems to put a newline here for some odd reason
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                    dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Adding newLine and indent after 'add' field opener and closer at {BBB} {C}:{V} to match Paratext" )
                adjText = f"{adjText[:18]}{BibleOrgSysGlobals.NL}{' '*6}{adjText[18:]}"
                adjText = adjText.replace( '</char></char>', f"</char>{BibleOrgSysGlobals.NL}{' '*4}</char>", 1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                    dPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Now '{adjText}'" )
            # if BBB=='PSA' and int(C)>4:
            #     assert False, "We want to stop here"
            return adjText
        # end of toUSXXML._handleInternalTextMarkersForUSX


        def _handleNotesAndExtras( text:str, extras, noteMarkers:list[str], alignmentMilestones:dict[int,tuple[str,str]] ) -> str:
            """
            Integrate notes into the text again.

            noteMarkers is a list of the original markers of the notes, e.g., ['f','ef'],
                because study notes are stored with the ordinary ones.

            alignmentMilestones has the USFM milestones to go before and after some of the words (by the number of the word in the line).
            """

            def _processXRef( USXxref:str ) -> str:
                """
                Return the USX XML for the processed cross-reference (xref).

                NOTE: The parameter here already has the /x and /x* removed.

                \\x - \\xo 2:2: \\xt Lib 19:9-10; Diy 24:19.\\xt*\\x* (Backslashes are shown doubled here)
                    gives
                <note style="x" caller="-"><char style="xo" closed="false">1:3: </char><char style="xt">2Kur 4:6.</char></note>
                """
                USXxrefXML = '<note '
                xoOpen = xtOpen = False
                for j,token in enumerate(USXxref.split('\\')):
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "toUSXXML:_processXRef", j, "'"+token+"'", "from", '"'+USXxref+'"', xoOpen, xtOpen )
                    lcToken = token.lower()
                    if j==0: # The first token (but the x has already been removed)
                        caller, leadingText = splitNoteCaller( token )
                        USXxrefXML += f'caller="{caller}" style="x">'
                        if leadingText: USXxrefXML += f'<char style="xt" closed="false">{leadingText}</char>'
                    elif lcToken.startswith('xo '): # xref reference follows
                        if xoOpen: # We have multiple xo fields one after the other (probably an encoding error)
                            if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not xtOpen
                            USXxrefXML += f' closed="false">{adjToken}</char>'
                            xoOpen = False
                        if xtOpen: # if we have multiple cross-references one after the other
                            USXxrefXML += f' closed="false">{adjToken}</char>'
                            xtOpen = False
                        adjToken = token[3:]
                        USXxrefXML += '<char style="xo"'
                        xoOpen = True
                    elif lcToken.startswith('xo*'):
                        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert xoOpen and not xtOpen
                        USXxrefXML += f'>{adjToken}</char>'
                        xoOpen = False
                    elif lcToken.startswith('xt '): # xref text follows
                        if xtOpen: # Multiple xt's in a row
                            if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not xoOpen
                            USXxrefXML += f' closed="false">{makeRefs( BBB, C,V, self.genericBRL, adjToken )}</char>'
                        if xoOpen:
                            USXxrefXML += f' closed="false">{adjToken}</char>'
                            xoOpen = False
                        adjToken = token[3:]
                        USXxrefXML += '<char style="xt"'
                        xtOpen = True
                    elif lcToken.startswith('xt*'):
                        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert xtOpen and not xoOpen
                        USXxrefXML += f'>{makeRefs( BBB, C,V, self.genericBRL, adjToken )}</char>'
                        xtOpen = False
                    #elif lcToken in ('xo*','xt*','x*',):
                    #    pass # We're being lazy here and not checking closing markers properly
                    else:
                        logger.critical( f"toUSXXML: Unprocessed {V!r} token in {token} {BBB}:{C} xref {USXxref!r}" )
                if xoOpen:
                    if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not xtOpen
                    USXxrefXML += f' closed="false">{adjToken}</char>'
                    xoOpen = False
                if xtOpen:
                    USXxrefXML += f' closed="false">{makeRefs( BBB, C,V, self.genericBRL, adjToken )}</char>'
                USXxrefXML += '</note>'
                return USXxrefXML
            # end of toUSXXML._processXRef

            def _processFootnote( USXfootnote:str ) -> str:
                """
                Return the USX XML for the processed footnote.

                NOTE: The parameter here already has the /f and /f* removed.

                \\f + \\fr 1:20 \\ft Su ka kaluwasan te Nawumi ‘keupianan,’ piru ka kaluwasan te Mara ‘masakit se geyinawa.’\\f* (Backslashes are shown doubled here)
                    gives
                <note style="f" caller="+"><char style="fr" closed="false">2:23 </char><char style="ft">Te Hibruwanen: bayew egpekegsahid ka ngaran te “malitan” wey “lukes.”</char></note>
                """
                USXfootnoteXML = '<note '
                frOpen = fTextOpen = fCharOpen = xtOpen = False
                # Convert any character formatting (including nested markers like \\+em) first, so only the note markers are left to split on
                USXfootnote, problems = convertUSFMCharacterMarkersToXML( USXfootnote )
                for problem in problems:
                    logger.error( f"toUSXXML: {problem} in {BBB} {C}:{V} footnote {USXfootnote!r}" )

                def closeOpenFields() -> None:
                    """ Close any open footnote fields (because a new one is starting) """
                    nonlocal USXfootnoteXML, frOpen, fTextOpen, fCharOpen, xtOpen
                    if frOpen or fTextOpen or fCharOpen:
                        USXfootnoteXML += f' closed="false">{adjToken}</char>'
                        frOpen = fTextOpen = fCharOpen = False
                    if xtOpen:
                        USXfootnoteXML += f' closed="false">{makeRefs( BBB, C,V, self.genericBRL, adjToken )}</char>'
                        xtOpen = False

                for j,token in enumerate(USXfootnote.split('\\')):
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USX _processFootnote {j}: '{token}'  {frOpen} {fTextOpen} {fCharOpen}  '{USXfootnote}'" )
                    lcToken = token.lower()
                    if j==0:
                        caller, leadingText = splitNoteCaller( token )
                        USXfootnoteXML += f'caller="{caller}" style="f">'
                        if leadingText: USXfootnoteXML += f'<char style="ft" closed="false">{leadingText}</char>'
                    elif lcToken.startswith('fr '): # footnote reference follows
                        if frOpen:
                            if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not fTextOpen
                            logger.error( f"toUSXXML: Two consecutive fr fields in {token} {BBB}:{C} footnote {V!r}" )
                            USXfootnoteXML += f' closed="false">{adjToken}</char>'
                            frOpen = False
                        if fTextOpen:
                            if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not frOpen
                            USXfootnoteXML += f' closed="false">{adjToken}</char>'
                            fTextOpen = False
                        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not fCharOpen
                        adjToken = token[3:]
                        USXfootnoteXML += '<char style="fr"'
                        frOpen = True
                    elif lcToken.startswith('fr* '):
                        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert frOpen and not fTextOpen and not fCharOpen
                        USXfootnoteXML += f'>{adjToken}</char>'
                        frOpen = False
                    elif lcToken.startswith( FOOTNOTE_CONTENT_MARKER_OPENERS ):
                        if xtOpen: closeOpenFields() # e.g., \\ft see \\xt 1:46\\ft .
                        if fCharOpen:
                            if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not frOpen
                            USXfootnoteXML += f'>{adjToken}</char>'
                            fCharOpen = False
                        if frOpen:
                            if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not fTextOpen
                            USXfootnoteXML += f' closed="false">{adjToken}</char>'
                            frOpen = False
                        if fTextOpen:
                            USXfootnoteXML += f' closed="false">{adjToken}</char>'
                            fTextOpen = False
                        fMarker = lcToken.split()[0] # Get the bit before the space
                        USXfootnoteXML += f'<char style="{fMarker}"'
                        adjToken = token[len(fMarker)+1:] # Get the bit after the space
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{fMarker!r} {adjToken!r}" )
                        fTextOpen = True
                    elif lcToken.startswith( FOOTNOTE_CONTENT_MARKER_CLOSERS ):
                        #if BibleOrgSysGlobals.debugFlag:
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSXXML._processFootnote: Problem with {fTextOpen} {frOpen} {fCharOpen} in {BBB} {C}:{V} footnote {USXfootnote!r} part {lcToken!r}" )
                            #assert fTextOpen and not frOpen and not fCharOpen
                        if frOpen or fCharOpen or not fTextOpen:
                            logger.error( f"toUSXXML._processFootnote: Closing problem at {BBB} {C}:{V} in footnote {USXfootnote!r}" )
                        USXfootnoteXML += f'>{adjToken}</char>'
                        fTextOpen = False
                    elif lcToken.startswith('xt '): # xref text follows (it runs until the next marker, like \\ft)
                        closeOpenFields()
                        adjToken = token[3:]
                        USXfootnoteXML += '<char style="xt"'
                        xtOpen = True
                    elif lcToken.startswith('xt*'):
                        # if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert xtOpen and not xoOpen
                        USXfootnoteXML += f'>{makeRefs( BBB, C,V, self.genericBRL, adjToken )}</char>'
                        xtOpen = False
                    elif lcToken.startswith('z'):
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USX _processFootnote {j} custom: '{token}'  {frOpen} {fTextOpen} {fCharOpen}  '{USXfootnote}'" )
                        ixSpace = lcToken.find( ' ' )
                        if ixSpace == -1: ixSpace = 9999
                        ixAsterisk = lcToken.find( '*' )
                        if ixAsterisk == -1: ixAsterisk = 9999
                        if ixSpace < ixAsterisk: # Must be an opening marker
                            if fCharOpen:
                                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not frOpen
                                USXfootnoteXML += f'>{adjToken}</char>'
                                fCharOpen = False
                            if frOpen:
                                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not fTextOpen
                                USXfootnoteXML += f' closed="false">{adjToken}</char>'
                                frOpen = False
                            if fTextOpen:
                                USXfootnoteXML += f' closed="false">{adjToken}</char>'
                                fTextOpen = False
                            marker = lcToken[:ixSpace]
                            USXfootnoteXML += f'<char style="{marker}"'
                            adjToken = token[len(marker)+1:] # Get the bit after the space
                            fCharOpen = marker
                        elif ixAsterisk < ixSpace: # Must be an closing marker
                            if not fCharOpen:
                                logger.error( f"toUSXXML._processFootnote: Closing problem at {BBB} {C}:{V} in custom footnote {USXfootnote!r}" )
                            USXfootnoteXML += f'>{adjToken}</char>'
                            fCharOpen = False
                        else:
                            logger.error( f"toUSXXML._processFootnote: Marker roblem at {BBB} {C}:{V} in custom footnote {USXfootnote!r}" )
                    else: # Could be character formatting (or closing of character formatting)
                        subTokens = lcToken.split()
                        firstToken = subTokens[0]
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "ft", firstToken )
                        if firstToken in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # Yes, confirmed
                            if fCharOpen: # assume that the last one is closed by this one
                                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not frOpen
                                USXfootnoteXML += f'>{adjToken}</char>'
                                fCharOpen = False
                            if frOpen:
                                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not fCharOpen
                                USXfootnoteXML += f' closed="false">{adjToken}</char>'
                                frOpen = False
                            USXfootnoteXML += f'<char style="{firstToken}"'
                            adjToken = token[len(firstToken)+1:] # Get the bit after the space
                            fCharOpen = firstToken
                        else: # The problem is that a closing marker doesn't have to be followed by a space
                            if firstToken[-1]=='*' and firstToken[:-1] in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # it's a closing tag (that was followed by a space)
                                if fCharOpen:
                                    if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not frOpen
                                    if not firstToken.startswith( f'{fCharOpen}*' ): # It's not a matching tag
                                        logger.warning( f"toUSXXML: {C!r} closing tag doesn't match {V!r} in {firstToken} {fCharOpen}:{BBB} footnote {USXfootnote!r}" )
                                    USXfootnoteXML += f'>{adjToken}</char>'
                                    fCharOpen = False
                                logger.warning( f"toUSXXML: {V!r} closing tag doesn't match in {firstToken} {BBB}:{C} footnote {USXfootnote!r}" )
                            else:
                                ixAS = firstToken.find( '*' )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, firstToken, ixAS, firstToken[:ixAS] if ixAS!=-1 else '' )
                                if ixAS!=-1 and ixAS<4 and firstToken[:ixAS] in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # it's a closing tag
                                    if fCharOpen:
                                        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag:
                                            assert not frOpen
                                        if not firstToken.startswith( f'{fCharOpen}*' ): # It's not a matching tag
                                            logger.warning( f"toUSXXML: {C!r} closing tag doesn't match {V!r} in {firstToken} {fCharOpen}:{BBB} footnote {USXfootnote!r}" )
                                        USXfootnoteXML += f'>{adjToken}</char>'
                                        fCharOpen = False
                                    logger.warning( f"toUSXXML: {V!r} closing tag doesn't match in {firstToken} {BBB}:{C} footnote {USXfootnote!r}" )
                                else:
                                    logger.critical( f"toUSXXML: Unprocessed {V!r} token in {firstToken} {BBB}:{C} footnote {USXfootnote!r}" )
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                        dPrint( 'Info', DEBUGGING_THIS_MODULE, "toUSXXML USFMAllExpandedCharacterMarkers", BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers )
                                    if self.doExtraChecking: _processFootnote_failed
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  ", frOpen, fCharOpen, fTextOpen )
                if frOpen:
                    logger.warning( f"toUSXXML: Unclosed 'fr' token in {BBB} {C}:{V} footnote {USXfootnote!r}" )
                    if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert not fCharOpen and not fTextOpen
                    USXfootnoteXML += f' closed="false">{adjToken}</char>'
                if fCharOpen:
                    logger.info( f"toUSXXML: Unclosed {V!r} token in {fCharOpen} {BBB}:{C} footnote {USXfootnote!r}" )
                if fTextOpen or fCharOpen:
                    USXfootnoteXML += f' closed="false">{adjToken}</char>'
                if xtOpen:
                    USXfootnoteXML += f' closed="false">{makeRefs( BBB, C,V, self.genericBRL, adjToken )}</char>'
                USXfootnoteXML += '</note>'
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '', USXfootnote, USXfootnoteXML )
                return nestUSX3NoteChars( USXfootnoteXML )
            # end of toUSXXML._processFootnote


            # Main code for _handleNotesAndExtras
            adjText = text
            if extras:
                offset = noteCount = wordCount = 0
                for extra in extras: # do any footnotes and cross-references
                    extraType, extraIndex, extraText, cleanExtraText = extra
                    adjIndex = extraIndex - offset
                    # dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{BBB} {C}:{V} {text=}\n  {adjText=}\n  {extraType=} {extraIndex=} {adjIndex=} {extraText=}" )
                    lenT = len( adjText )
                    if adjIndex > lenT: # This can happen if we have verse/space/notes at end (and the space was deleted after the note was separated off)
                        logger.warning( f"toUSXXML: Space before note at end of verse in {BBB} {C}:{V} has been lost" )
                        # No need to adjust adjIndex because the code below still works
                    elif adjIndex<0 or adjIndex>lenT: # The extras don't appear to fit correctly inside the text
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSXXML: Extras don't fit inside verse at {BBB} {C}:{V}: eI={extraIndex} o={offset} len={len(text)} aI={adjIndex}" )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Verse={text!r}" )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Extras={extras!r}" )
                    #assert 0 <= adjIndex <= len(verse)
                    #adjText = checkText( extraText, checkLeftovers=False ) # do any general character formatting
                    #if adjText!=extraText: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"_processXRefsAndFootnotes: {extraType}@{extraIndex}-{offset}={adjIndex} {extraText!r} now {adjText!r}" )
                    if extraType in ('fn','en','xr'):
                        noteStyle = noteMarkers[noteCount] if noteCount < len(noteMarkers) else {'fn':'f','en':'fe','xr':'x'}[extraType]
                        noteCount += 1
                        if categoryMatch := USX_NOTE_CATEGORY_RE.search( extraText ):
                            extraText = f'{extraText[:categoryMatch.start()]}{extraText[categoryMatch.end():]}'
                            noteStyle += f'''" category="{MLWriter.escape_characters( categoryMatch.group(1).strip() ).replace('"','&quot;')}'''
                    if extraType in ('fn','en'):
                        extra = _processFootnote( _convertNoteFields( MLWriter.escape_characters( extraText ) ) )
                        extra = extra.replace( ' style="f">', f' style="{noteStyle}">', 1 )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "fn got", extra )
                    elif extraType == 'xr':
                        extra = _processXRef( _convertNoteFields( MLWriter.escape_characters( extraText ) ) )
                        extra = extra.replace( ' style="x">', f' style="{noteStyle}">', 1 )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "xr got", extra )
                    elif extraType == 'fig':
                        extra = _convertFigure( MLWriter.escape_characters( extraText ) )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "fig got", extra )
                    elif extraType == 'str':
                        extra = '' # temp
                    elif extraType == 'sem':
                        extra = '' # temp
                    elif extraType == 'vp':
                        extra = f"\\vp {extraText}\\vp*" # Will be handled later
                    elif extraType == 'ww':
                        # The \\w (or \\+w) field was removed when the book was loaded (whatever its attributes), leaving only the word in the text,
                        #   so we need to recreate the field here, e.g., 'And|strong="H1121"' gives <char style="w" strong="H1121">And</char>
                        # NOTE: The index points to the end of the word (which is already in the text, and has already been escaped)
                        word, _bar, attributes = extraText.partition( '|' )
                        startMilestones, endMilestones = alignmentMilestones.get( wordCount, ('','') )
                        wordCount += 1
                        word = MLWriter.escape_characters( word )
                        wordStart = adjIndex - len(word)
                        if word and wordStart >= 0 and adjText[wordStart:adjIndex] == word:
                            extra = f'<char style="w"{_getAttributeString( "w", MLWriter.escape_characters( attributes ) )}>{word}</char>'
                            if startMilestones: extra = f'{USFM_MILESTONE_RE.sub( _convertMilestone, MLWriter.escape_characters( startMilestones ) )}{extra}'
                            if endMilestones: extra = f'{extra}{USFM_MILESTONE_RE.sub( _convertMilestone, endMilestones )}'
                            adjText = f'{adjText[:wordStart]}{extra}{adjText[adjIndex:]}'
                            offset -= len(extra) - len(word)
                        else: # Better to lose the attributes than to put them into the Bible text
                            logger.warning( f"toUSXXML: Lost word attributes at {BBB} {C}:{V} because {extraText!r} doesn't match the text" )
                        extra = None # to subvert normal processing at bottom of this loop
                    else:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSXXML._handleNotesAndExtras: Unexpected {extraType=}" )
                        extra = f"--UNKNOWN {extraType} EXTRA--"
                    if extra is not None: # all except ww
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "was", verse )
                        adjText = f"{adjText[:adjIndex]}{extra}{adjText[adjIndex:]}"
                        offset -= len( extra )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "now", verse )
            # dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n  toUSXXML._handleNotesAndExtras returning {adjText=}")
            return adjText
        # end of toUSXXML._handleNotesAndExtras


        # Main code for writeUSXBook
        USXAbbrev = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()
        USXNumber = bos_books_codes_py.get_usx_num_str( BBB )
        if not USXAbbrev:
            logger.error( f"toUSXXML: Can't write {BBB} USX book because no USFM code available" )
            unhandledBooks.append( BBB )
            return
        if not USXNumber:
            logger.error( f"toUSXXML: Can't write {BBB} USX book because no USX number available" )
            unhandledBooks.append( BBB )
            return

        # The version number from any \usfm line goes in the usx element (and mustn't be in a paragraph of its own)
        USFMVersion = next( (( entry.getAdjustedText() or '' ).strip() for entry in bkData._processedLines if entry.getMarker()=='usfm'), '' )
        USXVersion = USFMVersion if re.fullmatch( r'3\.\d+(?:\.\d+)?', USFMVersion ) else '3.0'
        hasPeripheralDivisions = any( entry.getMarker()=='periph' for entry in bkData._processedLines ) # e.g., FRT and INT
        C, V = '-1', '-1' # So first/id line starts at -1:0
        xw = MLWriter( BibleOrgSysGlobals.makeSafeFilename( f'{USXNumber}{USXAbbrev}.usx' ), filesFolder )
        xw.setHumanReadable()
        xw.spaceBeforeSelfcloseTag = True
        xw.start( lineEndings='w', writeBOM=True ) # Try to imitate Paratext output as closely as possible
        xw.writeLineOpen( 'usx', ('version',USXVersion) )
        if not any( entry.getMarker()=='id' for entry in bkData._processedLines ): # e.g., from a source format without id lines
            xw.writeLineOpenSelfclose( 'book', [('code',USXAbbrev),('style','id')] ) # The book element is compulsory
        haveOpenPara = paraJustOpened = haveWrittenCP = False
        haveOpenVerse = haveOpenTable = haveOpenRow = haveOpenCell = haveOpenPeriph = False
        gotVP = None

        def _takeNumbers( text:str|None, extras ) -> tuple[str|None,str|None,str|None,InternalBibleExtraList|None]:
            """
            Look for alternate and published numbers at the start of the text (of a c~ or v~ line).

            Returns the alternate number, the published number, and the text and extras without them.
            """
            altNumber, pubNumber, removedLength = None, None, 0
            if text and (match := USX_ALTERNATE_NUMBER_RE.match( text )): altNumber, removedLength = match.group(1), match.end()
            newExtras = InternalBibleExtraList()
            for extra in extras or ():
                if pubNumber is None and extra.getType() == 'vp' and extra.getIndex() <= removedLength: pubNumber = extra.getText().strip()
                else: newExtras.append( extra.withIndex( max( 0, extra.getIndex() - removedLength ) ) )
            if altNumber is None and pubNumber is None: return None, None, text, extras
            return altNumber, pubNumber, text[removedLength:], newExtras

        pendingAlternateChapter = '' # From a \\ca that's not straight after a chapter number, e.g., 32 (which goes with the next alternate verse number)
        def _addAlternateChapter( altNumber:str ) -> str:
            """ Add any alternate chapter number that came before the verse, e.g., 2 becomes 32:2 (unless it's already there) """
            nonlocal pendingAlternateChapter
            if pendingAlternateChapter and ':' not in altNumber: altNumber = f'{pendingAlternateChapter}:{altNumber}'
            pendingAlternateChapter = ''
            return altNumber

        def _convertEmbeddedNumber( match ) -> str:
            """
            Convert an alternate number that's not straight after a chapter or verse number, e.g., \\va 2\\va* in the middle of a verse.

            USX 3.1 only has those as attributes of chapters and verses, so display them the same way as our other exports do, e.g., (2).
            """
            nonlocal pendingAlternateChapter
            _nested, numberMarker, number = match.groups()
            number = number.strip()
            if not number: return ''
            if numberMarker == 'va': number = _addAlternateChapter( number )
            else: # See if there's an alternate verse number after it that it can go with
                if '\\va ' in match.string[match.end():].replace( '\\+va ', '\\va ' ): pendingAlternateChapter = number; return ''
                for laterEntry in bkData._processedLines[lineIndex+1:]:
                    if laterEntry.getMarker() == 'c': break
                    if '\\va ' in ( laterEntry.getAdjustedText() or '' ): pendingAlternateChapter = number; return ''
            return f'<char style="vp">({number})</char>'

        def _closePeriph() -> None:
            nonlocal haveOpenPeriph
            if haveOpenPeriph:
                xw.writeLineClose( 'periph' )
                haveOpenPeriph = False

        def _closeVerse() -> None:
            """ Write the verse end milestone. """
            nonlocal haveOpenVerse
            xw.removeFinalNewline( suppressFollowingIndent=True )
            xw.writeLineOpenSelfclose( 'verse', [('eid',f'{USXAbbrev} {C}:{V}')] )
            haveOpenVerse = False # So we don't do it again

        def _closeFinishedVerse() -> None:
            """
            If a paragraph is about to be closed for a heading (or blank line) but there's no more verse text before the verse ends,
                write the verse end milestone now, because it isn't allowed between paragraphs.
            """
            if not haveOpenVerse or not haveOpenPara: return
            for laterIndex in range( lineIndex+1, len(bkData._processedLines) ):
                laterMarker = bkData._processedLines[laterIndex].getMarker()
                if laterMarker in ('v~','XXXp~','c~','tr'): return # There's still more to come
                if laterIndex in lastVerseEndIndexes: _closeVerse(); return
                if laterMarker in ('v','c'): return
        # end of toUSXXML._closeFinishedVerse

        def _closeCell() -> None:
            nonlocal haveOpenCell
            if haveOpenCell:
                xw.removeFinalNewline( suppressFollowingIndent=True )
                xw.writeLineClose( 'cell' )
                haveOpenCell = False

        def _closeRow() -> None:
            nonlocal haveOpenRow
            _closeCell()
            if haveOpenRow:
                xw.writeLineClose( 'row' )
                haveOpenRow = False

        def _closeParagraph() -> None:
            """ Close any open paragraph or table (USFM tables don't have end markers). """
            nonlocal haveOpenPara, haveOpenTable
            if haveOpenPara:
                xw.removeFinalNewline( suppressFollowingIndent=True )
                xw.writeLineClose( 'para' )
                haveOpenPara = False
            _closeRow()
            if haveOpenTable:
                xw.writeLineClose( 'table' )
                haveOpenTable = False

        def _openMissingParagraph() -> None:
            """ Verses and their text must be inside a paragraph or table, but some sources (e.g., Zefania XML) don't have paragraphs. """
            nonlocal haveOpenPara, paraJustOpened
            if haveOpenPara or haveOpenTable: return
            xw.writeLineOpen( 'para', [('style','p'),('vid',f'{USXAbbrev} {C}:{V}')] if haveOpenVerse else ('style','p') )
            haveOpenPara = paraJustOpened = True

        def _openRow() -> None:
            """ Start a new table row (and a new table if necessary). """
            nonlocal haveOpenTable, haveOpenRow, paraJustOpened
            if haveOpenTable: _closeRow()
            else:
                _closeParagraph()
                xw.writeLineOpen( 'table' )
                haveOpenTable = True
            xw.writeLineOpen( 'row', ('style','tr') )
            haveOpenRow, paraJustOpened = True, False

        def _writeCell( cellType:str, alignment:str, startColumn:str|None, endColumn:str|None, cellText:str ) -> None:
            """ Start a new table cell -- it's left open in case there's more text on the next line(s), e.g., after a verse number. """
            nonlocal haveOpenCell
            _closeCell()
            attributes = [('style',f"{cellType}{alignment}{startColumn or '1'}"), ('align',USX_CELL_ALIGNMENTS[alignment])]
            if startColumn and endColumn and int(endColumn) > int(startColumn): attributes.append( ('colspan',int(endColumn)-int(startColumn)+1) )
            xw.writeLineOpenText( 'cell', _handleInternalTextMarkersForUSX(cellText), attributes, noTextCheck=True )
            haveOpenCell = True

        def _writeText( textToWrite:str ) -> None:
            """ Write text into the open paragraph or table cell (starting new table cells as necessary). """
            cellMatches = list( USX_TABLE_CELL_RE.finditer( textToWrite ) )
            if cellMatches and not haveOpenRow:
                logger.warning( f"toUSXXML: Had to start a table for table cells outside of a table row at {BBB} {C}:{V}" )
            firstText = textToWrite[:cellMatches[0].start()].rstrip() if cellMatches else textToWrite
            if firstText:
                if haveOpenRow and not haveOpenCell: _writeCell( 'tc', '', '1', None, firstText )
                else: xw.writeLineText( _handleInternalTextMarkersForUSX(firstText), noTextCheck=True ) # no checks coz might already have embedded XML
            if cellMatches and not haveOpenRow: _openRow()
            for j,cellMatch in enumerate( cellMatches ):
                cellEnd = cellMatches[j+1].start() if j+1 < len(cellMatches) else len(textToWrite)
                _writeCell( *cellMatch.groups(), textToWrite[cellMatch.end():cellEnd].strip() )

        # Blank lines and headings inside a verse can give extra end markers for the same verse, so find the real ends
        lastVerseEndIndexes = getVerseEndIndexes( bkData._processedLines )
        alignmentMilestones = getAlignmentMilestones( bkData, 'toUSXXML' )

        for lineIndex,processedBibleEntry in enumerate( bkData._processedLines ): # Process internal Bible data lines
            # lastMarker = marker
            marker, originalMarker, text, extras = processedBibleEntry.getMarker(), processedBibleEntry.getOriginalMarker(), processedBibleEntry.getAdjustedText(), processedBibleEntry.getExtras()
            if marker == '¬v':
                if haveOpenVerse and lineIndex in lastVerseEndIndexes: _closeVerse()
                continue
            elif marker == '¬c':
                # if not haveOpenPara:
                #     print( f"toUSXXML: {BBB} {C}:{V} has a end verse marker: but {haveOpenPara=} {paraJustOpened=} {haveOpenVerse=} {needToCloseVerse=}" )
                _closeParagraph()
                xw.writeLineOpenSelfclose( 'chapter', [('eid',f'{USXAbbrev} {C}')] )
                continue
            elif '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker == 'v=' \
            or (marker=='iot' and processedBibleEntry.isAdded()):
                continue # Just ignore added markers — not needed here
            if marker == 'cl¤': marker = originalMarker = 'cl' # Our marker for a chapter label (for the whole book) before chapter 1
            if marker == 'usfm': continue # Already in the usx element
            if marker == 'ide' and hasPeripheralDivisions: continue # Not allowed before a periph (and the encoding is already in the XML declaration)
            if marker == 'rem' and hasPeripheralDivisions and not haveOpenPeriph: # Not allowed before a periph either
                logger.info( f"toUSXXML: Dropped \\rem line before the first \\periph in {BBB}: {text!r}" )
                continue
            if marker in USFM_PRECHAPTER_MARKERS:
                if self.doExtraChecking:
                    assert C=='-1' or marker=='rem' or marker.startswith('mte')
                if V.isdigit() and not haveOpenVerse: V = str( int(V) + 1 ) # Not after a verse range like 12-13 (e.g., an \iex there), or in the middle of a verse
            markerContentType = usfm_markers_py.get_marker_content_type( marker )
            # if BBB=='RUT': vPrint( 'Quiet', DEBUGGING_THIS_MODULE,
            #     f"{BBB} {C}:{V} {marker}({originalMarker})='{text}'{'+extras' if extras else ''} mCT={getMarkerContentType} hOP={haveOpenPara} pJO={paraJustOpened} hOV={haveOpenVerse} nCV={needToCloseVerse}" )

            if marker in ('c~','v~') and bkData._processedLines[lineIndex-1].getMarker() == marker[0]: # Any alternate and published numbers at the start have already gone into the chapter or verse attributes
                altNumber, pubNumber, text, extras = _takeNumbers( text, extras )
                if (altNumber or pubNumber) and not text.strip() and not extras: continue

            # assert text is not None, f"{marker=} {originalMarker=} {text=} {extras=} @ {USXAbbrev} {C}:{V}"
            escapedText, adjustedExtras = (text, extras) if text is None and extras is None \
                                        else MLWriter.escape_characters_with_extras( text, extras, checkFirst=self.doExtraChecking)
            noteMarkers = USFM_NOTE_OPENER_RE.findall( processedBibleEntry.getOriginalText() or '' ) if extras else []
            adjText = _handleNotesAndExtras( escapedText, adjustedExtras, noteMarkers, alignmentMilestones.get( lineIndex, {} ) )
            if adjText and '\\' in adjText and marker not in ('c','v'): adjText = USX_EMBEDDED_NUMBER_RE.sub( _convertEmbeddedNumber, adjText )
            nextEntry = bkData._processedLines[lineIndex+1] if marker in ('c','v') and lineIndex+1 < len(bkData._processedLines) else None
            numberAttributes = [] # for c and v
            if nextEntry is not None and nextEntry.getMarker() == f'{marker}~':
                altNumber, pubNumber, _text, _extras = _takeNumbers( nextEntry.getAdjustedText(), nextEntry.getExtras() )
                if altNumber: numberAttributes.append( ('altnumber',_addAlternateChapter( altNumber ) if marker=='v' else altNumber) )
                if pubNumber: numberAttributes.append( ('pubnumber',MLWriter.escape_characters( pubNumber ).replace( '"', '&quot;' )) )
            if marker == 'c' and (pubNumber := getPublishedChapterNumber( bkData._processedLines, lineIndex )):
                numberAttributes.append( ('pubnumber',MLWriter.escape_characters( pubNumber ).replace( '"', '&quot;' )) )
                haveWrittenCP = True
            elif marker == 'cp' and haveWrittenCP: haveWrittenCP = False; continue
            if marker == 'id':
                if haveOpenPara: # This should never happen coz the ID line should have been the first line in the file
                    logger.critical( "toUSXXML: Book {}{} has a id line inside an open paragraph: {!r}".format( BBB, f" ({USXAbbrev})" if USXAbbrev!=BBB else '', adjText ) )
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                    xw.writeLineClose( 'para' )
                    haveOpenPara = False
                adjTxLen = len( adjText )
                if adjTxLen<3 or (adjTxLen>3 and adjText[3]!=' '): # Doesn't seem to have a standard BBB at the beginning of the ID line
                    logger.warning( "toUSXXML: Book {}{} has a non-standard id line: {!r}".format( BBB, f" ({USXAbbrev})" if USXAbbrev!=BBB else '', adjText ) )
                if adjText[0:3] != USXAbbrev:
                    logger.error( "toUSXXML: Book {}{} might have incorrect code on id line — we got: {!r}".format( BBB, f" ({USXAbbrev})" if USXAbbrev!=BBB else '', adjText[0:3] ) )
                adjText = adjText[4:] # Remove the book code from the ID line because it's put in as an attribute
                if adjText: xw.writeLineOpenClose( 'book', _handleInternalTextMarkersForUSX(adjText), [('code',USXAbbrev),('style',marker)] )
                else: xw.writeLineOpenSelfclose( 'book', [('code',USXAbbrev),('style',marker)] )
                #elif not text: logger.error( f"toUSXXML: {BBB} {C}:{V} has a blank id line that was ignored" )

            elif marker == 'c':
                if haveOpenVerse: # Shouldn't happen
                    logger.error( f"toUSXXML: {BBB} {C}:{V} wasn't closed before the next chapter" )
                    _closeVerse()
                _closeParagraph()
                # else:
                    # print( f"toUSXXML: {BBB} {C}:{V} {marker=} {adjText=} {haveOpenVerse=} {haveOpenPara=} {needToCloseVerse=}" )
                    # assert not needToCloseVerse
                # if C != '-1':
                #     xw.writeLineOpenSelfclose( 'chapter', [('eid',f'{USXAbbrev} {C}')] )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, 'C', repr(text), repr(adjText) )
                _closePeriph()
                C, V = text, '0' # not adjText!
                xw.writeLineOpenSelfclose( 'chapter', [('number',C),('style','c'),*numberAttributes,('sid',f'{USXAbbrev} {C}')] )
                if adjText != text:
                    logger.warning( f"toUSXXML: Lost additional note text on c for {BBB} {C!r}" )
            elif marker == 'c~': # Don't really know what this stuff is!!!
                if not adjText: logger.warning( f"toUSXXML: Missing text for c~ in {BBB} {C}:{V}" ); continue
                # TODO: We haven't stripped out character fields from within the text — not sure how USX handles them yet
                _openMissingParagraph()
                xw.removeFinalNewline( suppressFollowingIndent=True )
                _writeText( adjText )
            elif marker == 'c#': # Chapter number added for printing
                pass # Just drop this completely for USX
            elif marker == 'vp#': # This precedes a v field and has the verse number to be printed
                gotVP = adjText # Just remember it for now
            elif marker == 'v':
                if haveOpenVerse: # Shouldn't happen
                    logger.error( f"toUSXXML: {BBB} {C}:{V} wasn't closed before the next verse" )
                    _closeVerse()
                _openMissingParagraph()
                V = adjText
                haveOpenVerse = True
                if gotVP: # this is the verse number to be published
                    adjText = gotVP
                    gotVP = None
                if not paraJustOpened:
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                if adjText:
                    xw.writeLineOpenSelfclose( 'verse', [('number',adjText.replace('<','').replace('>','').replace('"','')),
                                                            ('style','v'),*numberAttributes,('sid',f'{USXAbbrev} {C}:{V}')] )
                if not paraJustOpened:
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                paraJustOpened = False
            elif marker in ('v~','XXXp~',):
                if not adjText: logger.info( f"toUSXXML: No text for {BBB} {C}:{V}" ); continue # e.g., verses that aren't in modern Greek texts
                # if not paraJustOpened: # copying Paratext style
                #     xw.removeFinalNewline( suppressFollowingIndent=True )
                _openMissingParagraph()
                _writeText( adjText )
                paraJustOpened = False
                if haveOpenVerse and lineIndex in lastVerseEndIndexes: _closeVerse() # This text came after a heading in the middle of the verse
            elif marker == 'periph': # e.g., Cover|id="cover" (but the attributes are only in the original text)
                _closeParagraph()
                _closePeriph()
                attributes = parseAttributes( 'periph', ( processedBibleEntry.getOriginalText() or '' ).partition( '|' )[2] )
                xw.writeLineOpen( 'periph', [('alt',( adjText or '' ).strip().replace( '"', '&quot;' ))]
                                    + [(name,MLWriter.escape_characters( value )) for name,value in attributes if name != 'alt'] )
                haveOpenPeriph = True
            elif marker == 'tr': # Table row, e.g., \\th1 Day \\th2 Tribe \\thr3 Number
                if haveOpenVerse and lineIndex+1 in lastVerseEndIndexes and not USX_TABLE_CELL_RE.sub( '', adjText or '' ).strip():
                    _closeVerse() # The next verse starts in this new row, so the last one finished before it
                _openRow()
                if adjText and adjText.strip(): _writeText( adjText.strip() )
            # elif markerContentType == 'S': # S = sometimes, e.g., p,pi,q,q1,q2,q3,q4,m
            elif (markerContentType == 'S' # S = sometimes, e.g., p,pi,q,q1,q2,q3,q4,m
            or marker in USX_OPEN_PARA_MARKERS): # Their text comes in the following line(s)
                _closeParagraph()
                # if BBB=='RUT': print( f"S Have {C}:{V} oM={originalMarker} adjTxt={adjText}")
                styles = [('style',originalMarker),('vid',f'{USXAbbrev} {C}:{V}')] \
                                if haveOpenVerse else ('style',originalMarker)
                if adjText:
                    xw.writeLineOpenText( 'para', _handleInternalTextMarkersForUSX(adjText),
                                styles, noTextCheck=True ) # no checks coz might already have embedded XML
                else:
                    xw.writeLineOpen( 'para', styles )
                    paraJustOpened = True
                haveOpenPara = True
            # elif markerContentType == 'N': # N = never, e.g., b, nb
            elif marker in ('b','ib'):
                # print( f"toUSXXML: {BBB} {C}:{V} has a {originalMarker} line containing '{adjText}': {haveOpenPara=} {needToCloseVerse=}" )
                _closeFinishedVerse()
                _closeParagraph()
                milestones = ''.join( _convertMilestone( match ) for match in USFM_MILESTONE_RE.finditer( adjText ) ) if adjText else ''
                if adjText and USFM_MILESTONE_RE.sub( '', adjText ).strip():
                    logger.error( f"toUSXXML: {BBB} {C}:{V} has a {originalMarker} line containing text ({adjText!r}) that was ignored" )
                styles = [('style',originalMarker),('vid',f'{USXAbbrev} {C}:{V}')] \
                                if haveOpenVerse else ('style',originalMarker)
                xw.writeLineOpenSelfclose( 'para', styles )
                if milestones: xw.writeLineText( milestones, noTextCheck=True ) # These go between the paragraphs
                # print( f"toUSXXML: {BBB} {C}:{V} after {originalMarker} line containing '{adjText}': {haveOpenPara=} {needToCloseVerse=}" )
            else:
                #assert getMarkerContentType == 'A' # A = always, e.g.,  ide, mt, h, s, ip, etc.
                if markerContentType != 'A':
                    logger.critical( f"BibleWriter.toUSXXML: ToProgrammer — markerContentType should be 'A': {marker!r} is {markerContentType!r} Why?" )
                _closeFinishedVerse()
                _closeParagraph()
                paraStyle = originalMarker if originalMarker else marker
                paraText = _handleInternalTextMarkersForUSX(adjText)
                if paraStyle == 'qa' and '<char' in paraText: # USX doesn't allow word fields there, e.g., ULT \qa \w א|x-occurrence="1"\w*
                    paraText = USX_WORD_FIELD_RE.sub( r'\1', paraText )
                elif paraStyle in USX_TEXT_ONLY_PARA_STYLES and '<char' in paraText:
                    paraText = USX_ANY_CHAR_TAG_RE.sub( '', paraText ) # e.g., OET-LV \h Yō\sup ʼēl\sup*/(Joel)
                xw.writeLineOpenClose( 'para', paraText, ('style',paraStyle), noTextCheck=True ) # no checks coz might already have embedded XML
        # assert not haveOpenPara, f"toUSXXML.writeUSXBook ended with haveOpenPara at end of {BBB}"
        _closeParagraph() # e.g., a glossary book with no chapters ends with an open paragraph
        _closePeriph()
        xw.writeLineClose( 'usx' )
        xw.removeFinalNewline()
        xw.close( writeFinalNL=False ) # Try to imitate Paratext output as closely as possible
        USXFilepath = os.path.join( filesFolder, BibleOrgSysGlobals.makeSafeFilename( f'{USXNumber}{USXAbbrev}.usx' ) )
        if getXMLSyntaxError( USXFilepath ): # Probably caused by a USFM encoding error
            for change in balanceUSXTags( USXFilepath ):
                logger.error( f"toUSXXML: {BBB} had mismatched character fields so {change}" )
            if syntaxError := getXMLSyntaxError( USXFilepath ):
                logger.critical( f"toUSXXML: {BBB} USX file is not well-formed XML: {syntaxError}" )
        if validationSchema: return xw.validate( validationSchema, removeCustomUSXMarkers ) # Returns a 3-tuple: intCode, logString, errorLogString
    # end of toUSXXML.writeUSXBook

    # Set-up our Bible reference system
    if 'PublicationCode' not in controlDict or controlDict['PublicationCode'] == 'GENERIC':
        BOS = self.genericBOS
        BRL = self.genericBRL
    else:
        BOS = BibleOrganisationalSystem( controlDict['PublicationCode'] )
        BRL = BibleReferenceList( BOS, BibleObject=None )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to USX format…" )
    #USXOutputFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( "USX output/' )
    #if not os.access( USXOutputFolder, os.F_OK ): os.mkdir( USXOutputFolder ) # Make the empty folder if there wasn't already one there

    validationResults = ( 0, '', '', ) # xmllint result code, program output, error output
    for BBB,bookData in self.books.items():
        bookResults = writeUSXBook( BBB, bookData )
        if validationSchema and bookResults: # No results if the book couldn't be written
            if bookResults[0] > validationResults[0]: validationResults = ( bookResults[0], validationResults[1], validationResults[2], )
            if bookResults[1]: validationResults = ( validationResults[0], f'{validationResults[1]}{bookResults[1]}', validationResults[2], )
            if bookResults[2]: validationResults = ( validationResults[0], validationResults[1], f'{validationResults[2]}{bookResults[2]}', )
    if validationSchema:
        if validationResults[0] > 0:
            with open( os.path.join( outputFolderpath, 'ValidationErrors.txt' ), 'wt', encoding='utf-8' ) as veFile:
                if validationResults[1]: veFile.write( f'{validationResults[1]}\n\n\n' ) # Normally empty
                if validationResults[2]: veFile.write( validationResults[2] )

    if ignoredMarkers:
        logger.info( f"toUSXXML: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"ERROR: Ignored toUSXXML markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logger.error( f"toUSXXML: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"ERROR: Unhandled toUSXXML markers were {unhandledMarkers}" )
    if unhandledBooks:
        logger.warning( f"toUSXXML: Unhandled books were {unhandledBooks}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toUSXXML books were {unhandledBooks}" )

    # Now create a zipped collection
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping USX3 files…" )
    zf = zipfile.ZipFile( os.path.join( outputFolderpath, 'AllUSX3Files.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
    for filename in os.listdir( filesFolder ):
        #if not filename.endswith( '.zip' ):
        filepath = os.path.join( filesFolder, filename )
        zf.write( filepath, filename ) # Save in the archive without the path
    zf.close()
    # Now create the gzipped file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  GZipping USX3 files…" )
    tar = tarfile.open( os.path.join( outputFolderpath, 'AllUSX3Files.gzip' ), 'w:gz' )
    for filename in os.listdir( filesFolder ):
        if filename.endswith( '.usx' ):
            filepath = os.path.join( filesFolder, filename )
            tar.add( filepath, arcname=filename, recursive=False )
    tar.close()
    # Now create the bz2 file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  BZipping USX3 files…" )
    tar = tarfile.open( os.path.join( outputFolderpath, 'AllUSX3Files.bz2' ), 'w:bz2' )
    for filename in os.listdir( filesFolder ):
        if filename.endswith( '.usx' ):
            filepath = os.path.join( filesFolder, filename )
            tar.add( filepath, arcname=filename, recursive=False )
    tar.close()

    if BibleOrgSysGlobals.verbosityLevel > 0 and BibleOrgSysGlobals.maxProcesses > 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toUSXXML finished successfully." )
    if validationSchema: return validationResults
    return True
# end of USXXMLBible.createUSXXMLBible function



def createUSX2XMLFiles( BibleObject, outputFolderpath:Path, controlDict:dict, validationSchema:str|None=None ) -> tuple|bool:
    """
    DEPRECATED

    Using settings from the given control file,
        converts the USFM information to UTF-8 USX XML files.

    If a schema is given (either a path or URL), the XML output files are validated.

    Called by BibleWriter.toUSX2XML (which does the set-up).
    """
    filesFolder = os.path.join( outputFolderpath, 'USX2Files/' )

    ignoredMarkers, unhandledMarkers, unhandledBooks = set(), set(), []

    def writeUSXBook( BBB:BookCode, bkData ) -> tuple|None:
        """ Writes a book to the filesFolder. """

        def handleInternalTextMarkersForUSX2( original_text ):
            """
            Handles character formatting markers within the original_text.
            Tries to find pairs of markers and replaces them with html char segments.
            """
            if not original_text: return ''
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, "toUSX2XML:hITM4USX:", BBB, C, V, marker, "'"+original_text+"'" )
            if '//' in original_text and marker not in USX_TEXT_ONLY_PARA_STYLES and marker != 'id':
                original_text = USFM_OPTIONAL_LINE_BREAK_RE.sub( lambda match: match.group(0).replace( '//', '<optbreak/>' ), original_text )
            if marker != 'tr' and '\\t' in original_text: original_text = USFM_TABLE_CELL_RE.sub( ' ', original_text ) # After a verse number that's in the middle of a table row
            adjText, problems = convertUSFMCharacterMarkersToXML( original_text )
            for problem in problems:
                logger.error( f"toUSX2XML: {problem} in {BBB} {C}:{V} {marker}:{original_text!r}" )
            if '\\' in adjText:
                logger.critical( f"toUSX2XML: Didn't handle a backslash in {BBB} {C}:{V} {marker}:{original_text!r} now {adjText!r}" )
            return adjText
        # end of createUSX2XMLFiles.handleInternalTextMarkersForUSX2

        def handleNotes( text, extras ):
            """ Integrate notes into the text again. """

            def processXRef( USXxref ):
                """
                Return the USX XML for the processed cross-reference (xref).

                NOTE: The parameter here already has the /x and /x* removed.

                \\x - \\xo 2:2: \\xt Lib 19:9-10; Diy 24:19.\\xt*\\x* (Backslashes are shown doubled here)
                    gives
                <note style="x" caller="-"><char style="xo" closed="false">1:3: </char><char style="xt">2Kur 4:6.</char></note>
                """
                USXxrefXML = '<note ' if version>=2 else '<note style="x" '
                xoOpen = xtOpen = False
                for j,token in enumerate(USXxref.split('\\')):
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "toUSX2XML:processXRef", j, "'"+token+"'", "from", '"'+USXxref+'"', xoOpen, xtOpen )
                    lcToken = token.lower()
                    if j==0: # The first token (but the x has already been removed)
                        caller, leadingText = splitNoteCaller( token )
                        USXxrefXML += f'caller="{caller}" style="x">' if version>=2 else f'caller="{caller}">'
                        if leadingText: USXxrefXML += f'<char style="xt" closed="false">{leadingText}</char>'
                    elif lcToken.startswith('xo '): # xref reference follows
                        if xoOpen: # We have multiple xo fields one after the other (probably an encoding error)
                            if BibleObject.doExtraChecking: assert not xtOpen
                            USXxrefXML += ' closed="false">' + adjToken + '</char>'
                            xoOpen = False
                        if xtOpen: # if we have multiple cross-references one after the other
                            USXxrefXML += ' closed="false">' + adjToken + '</char>'
                            xtOpen = False
                        adjToken = token[3:]
                        USXxrefXML += '<char style="xo"'
                        xoOpen = True
                    elif lcToken.startswith('xo*'):
                        if BibleObject.doExtraChecking: assert xoOpen and not xtOpen
                        USXxrefXML += '>' + adjToken + '</char>'
                        xoOpen = False
                    elif lcToken.startswith('xt '): # xref text follows
                        if xtOpen: # Multiple xt's in a row
                            if BibleObject.doExtraChecking: assert not xoOpen
                            USXxrefXML += ' closed="false">' + adjToken + '</char>'
                        if xoOpen:
                            USXxrefXML += ' closed="false">' + adjToken + '</char>'
                            xoOpen = False
                        adjToken = token[3:]
                        USXxrefXML += '<char style="xt"'
                        xtOpen = True
                    elif lcToken.startswith('xt*'):
                        if BibleObject.doExtraChecking: assert xtOpen and not xoOpen
                        USXxrefXML += '>' + adjToken + '</char>'
                        xtOpen = False
                    #elif lcToken in ('xo*','xt*','x*',):
                    #    pass # We're being lazy here and not checking closing markers properly
                    else:
                        logger.critical( f"toUSX2XML: Unprocessed {V!r} token in {token} {BBB}:{C} xref {USXxref!r}" )
                if xoOpen:
                    if BibleObject.doExtraChecking: assert not xtOpen
                    USXxrefXML += ' closed="false">' + adjToken + '</char>'
                    xoOpen = False
                if xtOpen:
                    USXxrefXML += ' closed="false">' + adjToken + '</char>'
                USXxrefXML += '</note>'
                return USXxrefXML
            # end of createUSX2XMLFiles.processXRef

            def processFootnote( USXfootnote ) -> str:
                """
                Return the USX XML for the processed footnote.

                NOTE: The parameter here already has the /f and /f* removed.

                \\f + \\fr 1:20 \\ft Su ka kaluwasan te Nawumi ‘keupianan,’ piru ka kaluwasan te Mara ‘masakit se geyinawa.’\\f* (Backslashes are shown doubled here)
                    gives
                <note style="f" caller="+"><char style="fr" closed="false">2:23 </char><char style="ft">Te Hibruwanen: bayew egpekegsahid ka ngaran te “malitan” wey “lukes.”</char></note>
                """
                USXfootnoteXML = '<note style="f" '
                frOpen = fTextOpen = fCharOpen = False
                # Convert any character formatting (including nested markers like \\+em) first, so only the note markers are left to split on
                USXfootnote, problems = convertUSFMCharacterMarkersToXML( USXfootnote )
                for problem in problems:
                    logger.error( f"toUSX2XML: {problem} in {BBB} {C}:{V} footnote {USXfootnote!r}" )
                for j,token in enumerate(USXfootnote.split('\\')):
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USX processFootnote {j}: '{token}'  {frOpen} {fTextOpen} {fCharOpen}  '{USXfootnote}'" )
                    lcToken = token.lower()
                    if j==0:
                        caller, leadingText = splitNoteCaller( token )
                        USXfootnoteXML += f'caller="{caller}">'
                        if leadingText: USXfootnoteXML += f'<char style="ft" closed="false">{leadingText}</char>'
                    elif lcToken.startswith('fr '): # footnote reference follows
                        if frOpen:
                            if BibleObject.doExtraChecking: assert not fTextOpen
                            logger.error( f"toUSX2XML: Two consecutive fr fields in {token} {BBB}:{C} footnote {V!r}" )
                            USXfootnoteXML += f' closed="false">{adjToken}</char>'
                            frOpen = False
                        if fTextOpen:
                            if BibleObject.doExtraChecking: assert not frOpen
                            USXfootnoteXML += f' closed="false">{adjToken}</char>'
                            fTextOpen = False
                        if BibleObject.doExtraChecking: assert not fCharOpen
                        adjToken = token[3:]
                        USXfootnoteXML += '<char style="fr"'
                        frOpen = True
                    elif lcToken.startswith('fr* '):
                        if BibleObject.doExtraChecking: assert frOpen and not fTextOpen and not fCharOpen
                        USXfootnoteXML += f'>{adjToken}</char>'
                        frOpen = False
                    elif lcToken.startswith( USX2_FOOTNOTE_CONTENT_MARKER_OPENERS ):
                        if fCharOpen:
                            if BibleObject.doExtraChecking: assert not frOpen
                            USXfootnoteXML += f'>{adjToken}</char>'
                            fCharOpen = False
                        if frOpen:
                            if BibleObject.doExtraChecking: assert not fTextOpen
                            USXfootnoteXML += f' closed="false">{adjToken}</char>'
                            frOpen = False
                        if fTextOpen:
                            USXfootnoteXML += f' closed="false">{adjToken}</char>'
                            fTextOpen = False
                        fMarker = lcToken.split()[0] # Get the bit before the space
                        USXfootnoteXML += f'<char style="{fMarker}"'
                        adjToken = token[len(fMarker)+1:] # Get the bit after the space
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{fMarker!r} {adjToken!r}" )
                        fTextOpen = True
                    elif lcToken.startswith( USX2_FOOTNOTE_CONTENT_MARKER_CLOSERS ):
                        #if BibleOrgSysGlobals.debugFlag:
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSX2XML.processFootnote: Problem with {fTextOpen} {frOpen} {fCharOpen} in {BBB} {C}:{V} footnote {USXfootnote!r} part {lcToken!r}" )
                            #assert fTextOpen and not frOpen and not fCharOpen
                        if frOpen or fCharOpen or not fTextOpen:
                            logger.error( f"toUSX2XML.processFootnote: Closing problem at {BBB} {C}:{V} in footnote {USXfootnote!r}" )
                        USXfootnoteXML += f'>{adjToken}</char>'
                        fTextOpen = False
                    elif lcToken.startswith('z'):
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USX processFootnote {j} custom: '{token}'  {frOpen} {fTextOpen} {fCharOpen}  '{USXfootnote}'" )
                        ixSpace = lcToken.find( ' ' )
                        if ixSpace == -1: ixSpace = 9999
                        ixAsterisk = lcToken.find( '*' )
                        if ixAsterisk == -1: ixAsterisk = 9999
                        if ixSpace < ixAsterisk: # Must be an opening marker
                            if fCharOpen:
                                if BibleObject.doExtraChecking: assert not frOpen
                                USXfootnoteXML += f'>{adjToken}</char>'
                                fCharOpen = False
                            if frOpen:
                                if BibleObject.doExtraChecking: assert not fTextOpen
                                USXfootnoteXML += f' closed="false">{adjToken}</char>'
                                frOpen = False
                            if fTextOpen:
                                USXfootnoteXML += f' closed="false">{adjToken}</char>'
                                fTextOpen = False
                            marker = lcToken[:ixSpace]
                            USXfootnoteXML += f'<char style="{marker}"'
                            adjToken = token[len(marker)+1:] # Get the bit after the space
                            fCharOpen = marker
                        elif ixAsterisk < ixSpace: # Must be an closing marker
                            if not fCharOpen:
                                logger.error( f"toUSX2XML.processFootnote: Closing problem at {BBB} {C}:{V} in custom footnote {USXfootnote!r}" )
                            USXfootnoteXML += f'>{adjToken}</char>'
                            fCharOpen = False
                        else:
                            logger.error( f"toUSX2XML.processFootnote: Marker roblem at {BBB} {C}:{V} in custom footnote {USXfootnote!r}" )
                    else: # Could be character formatting (or closing of character formatting)
                        subTokens = lcToken.split()
                        firstToken = subTokens[0]
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "ft", firstToken )
                        if firstToken in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # Yes, confirmed
                            if fCharOpen: # assume that the last one is closed by this one
                                if BibleObject.doExtraChecking: assert not frOpen
                                USXfootnoteXML += f'>{adjToken}</char>'
                                fCharOpen = False
                            if frOpen:
                                if BibleObject.doExtraChecking: assert not fCharOpen
                                USXfootnoteXML += f' closed="false">{adjToken}</char>'
                                frOpen = False
                            USXfootnoteXML += f'<char style="{firstToken}"'
                            adjToken = token[len(firstToken)+1:] # Get the bit after the space
                            fCharOpen = firstToken
                        else: # The problem is that a closing marker doesn't have to be followed by a space
                            if firstToken[-1]=='*' and firstToken[:-1] in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # it's a closing tag (that was followed by a space)
                                if fCharOpen:
                                    if BibleObject.doExtraChecking: assert not frOpen
                                    if not firstToken.startswith( fCharOpen+'*' ): # It's not a matching tag
                                        logger.warning( f"toUSX2XML: {C!r} closing tag doesn't match {V!r} in {firstToken} {fCharOpen}:{BBB} footnote {USXfootnote!r}" )
                                    USXfootnoteXML += f'>{adjToken}</char>'
                                    fCharOpen = False
                                logger.warning( f"toUSX2XML: {V!r} closing tag doesn't match in {firstToken} {BBB}:{C} footnote {USXfootnote!r}" )
                            else:
                                ixAS = firstToken.find( '*' )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, firstToken, ixAS, firstToken[:ixAS] if ixAS!=-1 else '' )
                                if ixAS!=-1 and ixAS<4 and firstToken[:ixAS] in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # it's a closing tag
                                    if fCharOpen:
                                        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag:
                                            assert not frOpen
                                        if not firstToken.startswith( fCharOpen+'*' ): # It's not a matching tag
                                            logger.warning( f"toUSX2XML: {C!r} closing tag doesn't match {V!r} in {firstToken} {fCharOpen}:{BBB} footnote {USXfootnote!r}" )
                                        USXfootnoteXML += f'>{adjToken}</char>'
                                        fCharOpen = False
                                    logger.warning( f"toUSX2XML: {V!r} closing tag doesn't match in {firstToken} {BBB}:{C} footnote {USXfootnote!r}" )
                                else:
                                    logger.critical( f"toUSX2XML: Unprocessed {firstToken!r} token in {BBB} {C}:{V} footnote {USXfootnote!r}" )
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                                        dPrint( 'Never', DEBUGGING_THIS_MODULE, "toUSX2XML USFMAllExpandedCharacterMarkers", BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers )
                                    if BibleObject.doExtraChecking: assert False, "We want to stop here"
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  ", frOpen, fCharOpen, fTextOpen )
                if frOpen:
                    logger.warning( f"toUSX2XML: Unclosed 'fr' token in {BBB} {C}:{V} footnote {USXfootnote!r}" )
                    if BibleObject.doExtraChecking: assert not fCharOpen and not fTextOpen
                    USXfootnoteXML += f' closed="false">{adjToken}</char>'
                if fCharOpen:
                    logger.info( f"toUSX2XML: Unclosed {V!r} token in {fCharOpen} {BBB}:{C} footnote {USXfootnote!r}" )
                if fTextOpen or fCharOpen:
                    USXfootnoteXML += f' closed="false">{adjToken}</char>'
                USXfootnoteXML += '</note>'
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '', USXfootnote, USXfootnoteXML )
                return USXfootnoteXML
            # end of createUSX2XMLFiles.processFootnote


            adjText = text
            if extras:
                offset = 0
                for extra in extras: # do any footnotes and cross-references
                    extraType, extraIndex, extraText, cleanExtraText = extra
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C}:{V} Text={extraIndex!r} eT={text}, eI={extraType}, eText={extraText!r}" )
                    adjIndex = extraIndex - offset
                    lenT = len( adjText )
                    if adjIndex > lenT: # This can happen if we have verse/space/notes at end (and the space was deleted after the note was separated off)
                        logger.warning( f"toUSX2XML: Space before note at end of verse in {BBB} {C}:{V} has been lost" )
                        # No need to adjust adjIndex because the code below still works
                    elif adjIndex<0 or adjIndex>lenT: # The extras don't appear to fit correctly inside the text
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSX2XML: Extras don't fit inside verse at {BBB} {C}:{V}: eI={extraIndex} o={offset} len={len(text)} aI={adjIndex}" )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Verse={text!r}" )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Extras={extras!r}" )
                    #assert 0 <= adjIndex <= len(verse)
                    #adjText = checkText( extraText, checkLeftovers=False ) # do any general character formatting
                    #if adjText!=extraText: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"processXRefsAndFootnotes: {extraType}@{extraIndex}-{offset}={adjIndex} {extraText!r} now {adjText!r}" )
                    if extraType in ('fn','en'):
                        extra = processFootnote( MLWriter.escape_characters( extraText ) )
                        if extraType == 'en': extra = extra.replace( '<note style="f" ', '<note style="fe" ', 1 ) # Endnote
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "fn got", extra )
                    elif extraType == 'xr':
                        extra = processXRef( MLWriter.escape_characters( extraText ) )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "xr got", extra )
                    elif extraType == 'fig':
                        logger.critical( "USXXML figure not handled yet" )
                        extra = '' # temp
                        #extra = processFigure( extraText )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "fig got", extra )
                    elif extraType == 'str':
                        extra = '' # temp
                    elif extraType == 'sem':
                        extra = '' # temp
                    elif extraType == 'vp':
                        extra = f"\\vp {extraText}\\vp*" # Will be handled later
                    elif extraType == 'ww':
                        extra = '' # temp
                    else:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSX2XML.handleNotes: Unexpected {extraType=}" )
                        extra = f"--UNKNOWN {extraType} EXTRA--"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "was", verse )
                    adjText = adjText[:adjIndex] + str(extra) + adjText[adjIndex:]
                    offset -= len( extra )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "now", verse )
            return adjText
        # end of createUSX2XMLFiles.handleNotes

        USXAbbrev = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()
        USXNumber = bos_books_codes_py.get_usx_num_str( BBB )
        if not USXAbbrev:
            logger.error( f"toUSX2XML: Can't write {BBB} USX book because no USFM code available" )
            unhandledBooks.append( BBB )
            return
        if not USXNumber:
            logger.error( f"toUSX2XML: Can't write {BBB} USX book because no USX number available" )
            unhandledBooks.append( BBB )
            return

        version = 2.6
        xtra = ' ' if version<2 else ''
        C, V = '-1', '-1' # So first/id line starts at -1:0
        xw = MLWriter( BibleOrgSysGlobals.makeSafeFilename( USXNumber+USXAbbrev+'.usx' ), filesFolder )
        xw.setHumanReadable()
        xw.spaceBeforeSelfcloseTag = True
        xw.start( lineEndings='w', writeBOM=True ) # Try to imitate Paratext output as closely as possible
        xw.writeLineOpen( 'usx', (('version','2.6') if version>=2 else None ) )
        if not any( entry.getMarker()=='id' for entry in bkData._processedLines ): # e.g., from a source format without id lines
            xw.writeLineOpenSelfclose( 'book', [('code',USXAbbrev),('style','id')] ) # The book element is compulsory
        haveOpenPara = paraJustOpened = False
        gotVP = None

        def openMissingParagraph() -> None:
            """ Verses and their text must be inside a paragraph, but some sources (e.g., Zefania XML) don't have paragraphs. """
            nonlocal haveOpenPara, paraJustOpened
            if haveOpenPara: return
            xw.writeLineOpen( 'para', ('style','p') )
            haveOpenPara = paraJustOpened = True

        for processedBibleEntry in bkData._processedLines: # Process internal Bible data lines
            marker, originalMarker, text, extras = processedBibleEntry.getMarker(), processedBibleEntry.getOriginalMarker(), processedBibleEntry.getAdjustedText(), processedBibleEntry.getExtras()
            text, extras = removeMilestonesAndAttributes( text, extras, keepCustomMarkers=True ) # This format doesn't have them
            if text: text, extras = MLWriter.escape_characters_with_extras( text, extras )
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker == 'v=' \
            or (marker=='iot' and processedBibleEntry.isAdded()):
                continue # Just ignore added markers — not needed here
            if marker == 'cl¤': marker = originalMarker = 'cl' # Our marker for a chapter label (for the whole book) before chapter 1
            if marker == 'usfm': continue # USX 2 has no paragraph style for the USFM version (and USX 3 puts it in the usx element)
            if marker in USFM_PRECHAPTER_MARKERS:
                if BibleObject.doExtraChecking:
                    assert C=='-1' or marker=='rem' or marker.startswith('mte')
                V = advancePrechapterV( V )
            getMarkerContentType = usfm_markers_py.get_marker_content_type( marker )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, marker, getMarkerContentType, haveOpenPara, paraJustOpened )

            adjText = handleNotes( text, extras )
            if marker == 'id':
                if haveOpenPara: # This should never happen coz the ID line should have been the first line in the file
                    logger.error( f"toUSX2XML: Book {BBB}{f' ({USXAbbrev})' if USXAbbrev!=BBB else ''} has a id line inside an open paragraph: {adjText!r}" )
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                    xw.writeLineClose( 'para' )
                    haveOpenPara = False
                adjTxLen = len( adjText )
                if adjTxLen<3 or (adjTxLen>3 and adjText[3]!=' '): # Doesn't seem to have a standard BBB at the beginning of the ID line
                    logger.warning( f"toUSX2XML: Book {BBB}{f' ({USXAbbrev})' if USXAbbrev!=BBB else ''} has a non-standard id line: {adjText!r}" )
                    #assert False, "We want to stop here"
                if adjText[0:3] != USXAbbrev:
                    logger.error( f"toUSX2XML: Book {BBB}{f' ({USXAbbrev})' if USXAbbrev!=BBB else ''} might have incorrect code on id line — we got: {adjText[0:3]!r}" )
                    #assert False, "We want to stop here"
                adjText = adjText[4:] # Remove the book code from the ID line because it's put in as an attribute
                if adjText: xw.writeLineOpenClose( 'book', handleInternalTextMarkersForUSX2(adjText)+xtra, [('code',USXAbbrev),('style',marker)] )
                else: xw.writeLineOpenSelfclose( 'book', [('code',USXAbbrev),('style',marker)] )
                #elif not text: logger.error( f"toUSX2XML: {BBB} {C}:{V} has a blank id line that was ignored" )

            elif marker == 'c':
                if haveOpenPara:
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                    xw.writeLineClose( 'para' )
                    haveOpenPara = False
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, 'C', repr(text), repr(adjText) )
                C, V = text, '0' # not adjText!
                xw.writeLineOpenSelfclose( 'chapter', [('number',C),('style','c')] )
                if adjText != text:
                    logger.warning( f"toUSX2XML: Lost additional note text on c for {BBB} {C!r}" )
            elif marker == 'c~': # Don't really know what this stuff is!!!
                if not adjText: logger.warning( f"toUSX2XML: Missing text for c~ in {BBB} {C}:{V}" ); continue
                # TODO: We haven't stripped out character fields from within the text — not sure how USX handles them yet
                openMissingParagraph()
                xw.removeFinalNewline( suppressFollowingIndent=True )
                xw.writeLineText( handleInternalTextMarkersForUSX2(adjText)+xtra, noTextCheck=True ) # no checks coz might already have embedded XML
            elif marker == 'c#': # Chapter number added for printing
                ignoredMarkers.add( marker ) # Just ignore it completely
            elif marker == 'vp#': # This precedes a v field and has the verse number to be printed
                gotVP = adjText # Just remember it for now
            elif marker == 'v':
                openMissingParagraph()
                V = adjText
                if gotVP: # this is the verse number to be published
                    adjText = gotVP
                    gotVP = None
                if paraJustOpened: paraJustOpened = False
                else:
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                    if version>=2: xw.writeRaw( ' ' ) # Space between verses
                 # Remove anything that'll cause a big XML problem later
                if adjText:
                    xw.writeLineOpenSelfclose( 'verse', [('number',adjText.replace('<','').replace('>','').replace('"','')),('style','v')] )

            elif marker in ('v~','XXXp~',):
                if not adjText: logger.warning( f"toUSX2XML: Missing text for {marker} in {BBB} {C}:{V}" ); continue
                openMissingParagraph()
                xw.removeFinalNewline( suppressFollowingIndent=True )
                xw.writeLineText( handleInternalTextMarkersForUSX2(adjText)+xtra, noTextCheck=True ) # no checks coz might already have embedded XML
            elif getMarkerContentType == 'N' and marker not in USX_OPEN_PARA_MARKERS: # N = never, e.g., b
                if haveOpenPara:
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                    xw.writeLineClose( 'para' )
                    haveOpenPara = False
                if adjText:
                    logger.error( f"toUSX2XML: {BBB} {C}:{V} has a {originalMarker} line containing text ({adjText!r}) that was ignored" )
                xw.writeLineOpenSelfclose( 'para', ('style',marker) )
            elif getMarkerContentType == 'S' or marker in USX_OPEN_PARA_MARKERS: # S = sometimes, e.g., p,pi,q,q1,q2,q3,q4,m
                if haveOpenPara:
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                    xw.writeLineClose( 'para' )
                    haveOpenPara = False
                if not adjText: xw.writeLineOpen( 'para', ('style',originalMarker) )
                else:
                    xw.writeLineOpenText( 'para', handleInternalTextMarkersForUSX2(adjText)+xtra, ('style',originalMarker), noTextCheck=True ) # no checks coz might already have embedded XML
                haveOpenPara = paraJustOpened = True
            else:
                #assert getMarkerContentType == 'A' # A = always, e.g.,  ide, mt, h, s, ip, etc.
                if getMarkerContentType != 'A':
                    logger.error( f"BibleWriter.toUSX2XML: ToProgrammer — markerContentType should be 'A': {marker!r} is {getMarkerContentType!r} Why?" )
                if haveOpenPara:
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                    xw.writeLineClose( 'para' )
                    haveOpenPara = False
                paraStyle = originalMarker if originalMarker else marker
                paraText = handleInternalTextMarkersForUSX2(adjText)+xtra
                if paraStyle in USX_TEXT_ONLY_PARA_STYLES and '<char' in paraText:
                    paraText = USX_ANY_CHAR_TAG_RE.sub( '', paraText ) # USX header paragraphs can only contain text
                xw.writeLineOpenClose( 'para', paraText, ('style',paraStyle), noTextCheck=True ) # no checks coz might already have embedded XML
        if haveOpenPara:
            xw.removeFinalNewline( suppressFollowingIndent=True )
            xw.writeLineClose( 'para' )
        xw.writeLineClose( 'usx' )
        xw.close( writeFinalNL=True ) # Try to imitate Paratext output as closely as possible
        if validationSchema: return xw.validate( validationSchema ) # Returns a 3-tuple: intCode, logString, errorLogString
    # end of createUSX2XMLFiles.writeUSXBook

    # Set-up our Bible reference system
    if 'PublicationCode' not in controlDict or controlDict['PublicationCode'] == 'GENERIC':
        BOS = BibleObject.genericBOS
        BRL = BibleObject.genericBRL
    else:
        BOS = BibleOrganisationalSystem( controlDict['PublicationCode'] )
        BRL = BibleReferenceList( BOS, BibleObject=None )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to USX format…" )
    #USXOutputFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( "USX output/' )
    #if not os.access( USXOutputFolder, os.F_OK ): os.mkdir( USXOutputFolder ) # Make the empty folder if there wasn't already one there

    validationResults = ( 0, '', '', ) # xmllint result code, program output, error output
    for BBB,bookData in BibleObject.books.items():
        bookResults = writeUSXBook( BBB, bookData )
        if validationSchema and bookResults: # No results if the book couldn't be written
            if bookResults[0] > validationResults[0]: validationResults = ( bookResults[0], validationResults[1], validationResults[2], )
            if bookResults[1]: validationResults = ( validationResults[0], validationResults[1] + bookResults[1], validationResults[2], )
            if bookResults[2]: validationResults = ( validationResults[0], validationResults[1], validationResults[2] + bookResults[2], )
    if validationSchema:
        if validationResults[0] > 0:
            with open( os.path.join( outputFolderpath, 'ValidationErrors.txt' ), 'wt', encoding='utf-8' ) as veFile:
                if validationResults[1]: veFile.write( validationResults[1] + '\n\n\n' ) # Normally empty
                if validationResults[2]: veFile.write( validationResults[2] )

    if ignoredMarkers:
        logger.info( f"toUSX2XML: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"ERROR: Ignored toUSX2XML markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logger.error( f"toUSX2XML: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"ERROR: Unhandled toUSX2XML markers were {unhandledMarkers}" )
    if unhandledBooks:
        logger.warning( f"toUSX2XML: Unhandled books were {unhandledBooks}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toUSX2XML books were {unhandledBooks}" )

    # Now create a zipped collection
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping USX2 files…" )
    zf = zipfile.ZipFile( os.path.join( outputFolderpath, 'AllUSX2Files.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
    for filename in os.listdir( filesFolder ):
        #if not filename.endswith( '.zip' ):
        filepath = os.path.join( filesFolder, filename )
        zf.write( filepath, filename ) # Save in the archive without the path
    zf.close()
    # Now create the gzipped file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  GZipping USX2 files…" )
    tar = tarfile.open( os.path.join( outputFolderpath, 'AllUSX2Files.gzip' ), 'w:gz' )
    for filename in os.listdir( filesFolder ):
        if filename.endswith( '.usx' ):
            filepath = os.path.join( filesFolder, filename )
            tar.add( filepath, arcname=filename, recursive=False )
    tar.close()
    # Now create the bz2 file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  BZipping USX2 files…" )
    tar = tarfile.open( os.path.join( outputFolderpath, 'AllUSX2Files.bz2' ), 'w:bz2' )
    for filename in os.listdir( filesFolder ):
        if filename.endswith( '.usx' ):
            filepath = os.path.join( filesFolder, filename )
            tar.add( filepath, arcname=filename, recursive=False )
    tar.close()

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toUSX2XML finished successfully." )
    if validationSchema: return validationResults
    return True
# end of USXXMLBible.createUSX2XMLFiles


def testMakeRefs() -> None:
    """
    USX3 includes livened references, e.g., for \\ior1 and \\xt fields
    """
    from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
    from BibleOrgSys.Reference.BibleReferences import BibleReferenceList

    genericBOS = BibleOrganisationalSystem( 'GENERIC-KJB-80-ENG' )
    genericBRL = BibleReferenceList( genericBOS, None )
    BBB, C, V = 'GEN', '1', '2'

    for j, (string1,string2) in enumerate( (
            ('xyz', 'xyz'),
            ('EXO 3:4', '<ref loc="EXO 3:4">EXO 3:4</ref>'),
            ('EXO 3:4-5', '<ref loc="EXO 3:4-5">EXO 3:4-5</ref>'),
            ('EXO 3:4,6', '<ref loc="EXO 3:4">EXO 3:4</ref>,<ref loc="EXO 3:6">6</ref>'),
            ('EXO 3:4, 7', '<ref loc="EXO 3:4">EXO 3:4</ref>, <ref loc="EXO 3:7">7</ref>'),
            ('EXO 3:4–5:6', '<ref loc="EXO 3:4-5:6">EXO 3:4–5:6</ref>'), # en-dash
            ('EXO 3:4-5:6', '<ref loc="EXO 3:4-5:6">EXO 3:4-5:6</ref>'), # hyphen
            ('EXO 3:4-5,7', '<ref loc="EXO 3:4-5">EXO 3:4-5</ref>,<ref loc="EXO 3:7">7</ref>'),
            ('PSA 118:1–119:123', '<ref loc="PSA 118:1-119:123">PSA 118:1–119:123</ref>'), # en-dash

            ('3JN 4',   '<ref loc="3JN 1:4">3JN 4</ref>'), # Single chapter book
            ('3JN 4-5', '<ref loc="3JN 1:4-5">3JN 4-5</ref>'),
            ('3JN 4,6', '<ref loc="3JN 1:4">3JN 4</ref>,<ref loc="3JN 1:6">6</ref>'),
            ('Jdg 7–8.', '<ref loc="JDG 7-8">Jdg 7–8</ref>.'), # Chapter range
            ('Psa 59 header.', '<ref loc="PSA 59">Psa 59</ref> header.'),
            ('Isa 42:1-4 (LXX).', '<ref loc="ISA 42:1-4">Isa 42:1-4</ref> (LXX).'),
            ('Lev 23:33-36,39-43', '<ref loc="LEV 23:33-36">Lev 23:33-36</ref>,<ref loc="LEV 23:39-43">39-43</ref>'),
            ('1 Chr. 23:19', '<ref loc="1CH 23:19">1 Chr. 23:19</ref>'),
            ('Genesis 9:1.', '<ref loc="GEN 9:1">Genesis 9:1</ref>.'),
            ('Mat 23:35; 14:2,5', '<ref loc="MAT 23:35">Mat 23:35</ref>; <ref loc="MAT 14:2">14:2</ref>,<ref loc="MAT 14:5">5</ref>'),

            ('3:4', f'<ref loc="{BBB} 3:4">3:4</ref>'),
            ('3:4-5', f'<ref loc="{BBB} 3:4-5">3:4-5</ref>'),
            ('3:4,6', f'<ref loc="{BBB} 3:4">3:4</ref>,<ref loc="{BBB} 3:6">6</ref>'),
            ('3:4, 7', f'<ref loc="{BBB} 3:4">3:4</ref>, <ref loc="{BBB} 3:7">7</ref>'),
            ('3:4–5:6', f'<ref loc="{BBB} 3:4-5:6">3:4–5:6</ref>'), # en-dash
            ('3:4-5:6', f'<ref loc="{BBB} 3:4-5:6">3:4-5:6</ref>'), # hyphen
            ('3:4-5,7', f'<ref loc="{BBB} 3:4-5">3:4-5</ref>,<ref loc="{BBB} 3:7">7</ref>'),
            ('28:15b.', f'<ref loc="{BBB} 28:15">28:15b</ref>.'), # Verse suffix
            ('1–41', f'<ref loc="{BBB} 1-41">1–41</ref>'), # Chapter range
            ), start=1 ):
        result = makeRefs( BBB, C,V, genericBRL, string1 )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  {j}/ Got '{result}' from '{string1}'" )
        if result != string2:
            logging.critical( f"{j}/ Got bad  '{result}' from makeRefs()" )
            logging.critical( f"{j}/ Expected '{string2}' from '{string1}'" )
            if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag: testMakeRefs_failed
# end of testMakeRefs()


def briefDemo() -> None:
    """
    Demonstrate reading and checking some Bible databases.
    """
    import random

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testMakeRefs()

    testData = (
            ('Test1',BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USXTest1'),),
            ('Test2',BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USXTest2'),),
            ('MatigsalugUSFM',Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'),), # USFM not USX !
            ("Matigsalug3", Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/PT7.3 Exports/USXExports/Projects/MBTV/'),),
            ("Matigsalug4", Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/PT7.4 Exports/USX Exports/MBTV/'),),
            ("Matigsalug5", Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/PT7.5 Exports/USX/MBTV/'),),
            ) # You can put your USX test folder here

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        name, testFolder = random.choice( testData )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nA: Testfolder is: {testFolder}" )
        result1 = USXXMLBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "USX TestAa", result1 )
        result2 = USXXMLBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "USX TestAb (autoLoad)", result2 )
        result3 = USXXMLBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "USX TestAc (autoLoadBooks)", result3 )

    if 1:
        name, testFolder = random.choice( testData )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nB: Testfolder is: {testFolder} ({name})" )
        if os.access( testFolder, os.R_OK ):
            UB = USXXMLBible( testFolder, name )
            UB.load()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, UB )
            if BibleOrgSysGlobals.strictCheckingFlag: UB.check()
            if BibleOrgSysGlobals.commandLineArguments.export: UB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
            #UBErrors = UB.getCheckResults()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UB.getVersification() )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UB.getAddedUnits() )
            #for ref in ('GEN','Genesis','GeNeSiS','Gen','MrK','mt','Prv','Xyz',):
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Looking for", ref )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Tried finding {ref!r} in {name!r}: got {UB.getXRefBBB( ref )!r}" )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"B: Sorry, test folder {testFolder!r} is not readable on this computer." )

        #if BibleOrgSysGlobals.commandLineArguments.export:
        #    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"NOTE: This is {PROGRAM_NAME} V{PROGRAM_VERSION} -- i.e., not even alpha quality software!" )
        #       pass

    if 1:
        USXSourceFolder = Path( '/srv/Documents/USXResources/' ) # You can put your own folder here
        for j, something in enumerate( sorted( os.listdir( USXSourceFolder ) ) ):
            if something == '.git': assert j==0; continue
            #if something != 'TND': continue # Test this one only!!!
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "something", something )
            somepath = os.path.join( USXSourceFolder, something )
            if os.path.isfile( somepath ):
                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"C{j}/ Unexpected {something} file in {USXSourceFolder}" )
            elif os.path.isdir( somepath ):
                abbreviation = something
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nC{j}/ Loading USX {abbreviation}…" )
                loadedBible = USXXMLBible( somepath, givenName=f'{abbreviation} Bible' )
                loadedBible.loadBooks() # Load and process the USX XML books
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, loadedBible ) # Just print a summary
                break
# end of USXXMLBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testMakeRefs()

    testData = (
            ('MS1', Path('/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/Exports/USX/MBTV')),
            ('Test1',BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USXTest1'),),
            ('Test2',BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USXTest2'),),
            ('MatigsalugUSFM', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'),), # USFM not USX !
            ("Matigsalug3", Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/PT7.3 Exports/USXExports/Projects/MBTV/'),),
            ("Matigsalug4", Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/PT7.4 Exports/USX Exports/MBTV/'),),
            ("Matigsalug5", Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/PT7.5 Exports/USX/MBTV/'),),
            ) # You can put your USX test folder here

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        for j, (name, testFolder) in enumerate( testData ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nA{j+1}: Testfolder is: {testFolder}" )
            result1 = USXXMLBibleFileCheck( testFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"USX TestA{j+1}a", result1 )
            result2 = USXXMLBibleFileCheck( testFolder, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"USX TestA{j+1}b (autoLoad)", result2 )
            result3 = USXXMLBibleFileCheck( testFolder, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"USX TestA{j+1}c (autoLoadBooks)", result3 )

    if 1:
        for j, (name, testFolder) in enumerate( testData ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nB{j+1}: Testfolder is: {testFolder} ({name})" )
            if os.access( testFolder, os.R_OK ):
                UB = USXXMLBible( testFolder, name )
                UB.load()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, UB )
                if BibleOrgSysGlobals.strictCheckingFlag: UB.check()
                if BibleOrgSysGlobals.commandLineArguments.export: UB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                #UBErrors = UB.getCheckResults()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UB.getVersification() )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UB.getAddedUnits() )
                #for ref in ('GEN','Genesis','GeNeSiS','Gen','MrK','mt','Prv','Xyz',):
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Looking for", ref )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Tried finding {ref!r} in {name!r}: got {UB.getXRefBBB( ref )!r}" )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"B{j+1}: Sorry, test folder {testFolder!r} is not readable on this computer." )

        #if BibleOrgSysGlobals.commandLineArguments.export:
        #    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"NOTE: This is {PROGRAM_NAME} V{PROGRAM_VERSION} -- i.e., not even alpha quality software!" )
        #       pass

    if 1:
        USXSourceFolder = Path( '/srv/Documents/USXResources/' ) # You can put your own folder here
        for j, something in enumerate( sorted( os.listdir( USXSourceFolder ) ) ):
            if something == '.git': assert j==0; continue
            #if something != 'TND': continue # Test this one only!!!
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "something", something )
            somepath = os.path.join( USXSourceFolder, something )
            if os.path.isfile( somepath ):
                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"C{j}/ Unexpected {something} file in {USXSourceFolder}" )
            elif os.path.isdir( somepath ):
                abbreviation = something
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nC{j}/ Loading USX {abbreviation}…" )
                loadedBible = USXXMLBible( somepath, givenName=f'{abbreviation} Bible' )
                loadedBible.loadBooks() # Load and process the USX XML books
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, loadedBible ) # Just print a summary
# end of USXXMLBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )
    assert BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers # List should have been filled by the above function

    fullDemo()

    BibleOrgSysGlobals.closedown( SHORT_PROGRAM_NAME, PROGRAM_VERSION )
# end of USXXMLBible.py
