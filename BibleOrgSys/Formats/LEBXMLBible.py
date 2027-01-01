#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# LEBXMLBible.py
#
# Module handling LEB XML Bibles
#
# Copyright (C) 2023-2027 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module handling the reading and import of LEB XML Bibles.

CHANGELOG:
    2024-11-13 Fix missing spaces between words, and improve C:V handling esp. for footnotes
    2025-03-04 Fixed bug where idiom text wasn't being included and some li tails
    2025-05-14 Put floor characters around idioms
    2025-05-23 Fix space before Selah inside list items in Psalms, fix bug inserting tails that were None
    2026-06-21 Handle XML Block
    2026-07-03 Fixed some lost verse text in single-chapter books like OBA
"""
import logging
import os
import sys
from pathlib import Path
from xml.etree.ElementTree import ElementTree, ParseError
import multiprocessing

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKeptAttribute, countNotKeptElement
from BibleOrgSys.Reference.ISO_639_3_Languages import ISO_639_3_Languages
from BibleOrgSys.Bible import Bible, BibleBook
import bos_books_codes_py


LAST_MODIFIED_DATE = '2026-12-29' # by Claude for RJH
SHORT_PROGRAM_NAME = "LEBXMLBible"
PROGRAM_NAME = "LEB XML Bible format handler"
PROGRAM_VERSION = '0.32'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA') # Must be UPPERCASE
EXTENSIONS_TO_IGNORE = ( 'ASC', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'BBLX', 'BC', 'CCT', 'CSS', 'DOC', 'DTS', 'HTM','HTML',
                    'JAR', 'LDS', 'LOG', 'MYBIBLE', 'NT','NTX', 'ODT', 'ONT','ONTX', 'OT','OTX', 'PDB',
                    'SAV', 'SAVE', 'STY', 'SSF', 'TXT', 'USFM', 'USX', 'VRS', 'YET', 'ZIP', ) # Must be UPPERCASE and NOT begin with a dot


# Get the data tables that we need for proper checking
ISOLanguages = ISO_639_3_Languages().loadData()



def LEBXMLBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | LEBXMLBible | int | None':
    """
    Given a folder, search for LEB XML Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number found.

    if autoLoad is true and exactly one LEB Bible is found,
        returns the loaded LEBXMLBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"LEBXMLBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"LEBXMLBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"LEBXMLBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    # LEB is tricky coz a whole Bible can be in one file (normally), or in lots of separate (book) files
    #   and we don't want to think that 66 book files are 66 different LEB Bibles
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" LEBXMLBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles, foundBookFiles = [], [], []
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                continue # don't visit these directories
            foundFolders.append( something )
        elif os.path.isfile( somepath ):
            somethingUpper = something.upper()
            somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
            ignore = False
            for ending in FILENAME_ENDINGS_TO_IGNORE:
                if somethingUpper.endswith( ending): ignore=True; break
            if ignore: continue
            if not somethingUpperExt[1:] in EXTENSIONS_TO_IGNORE: # Compare without the first dot
                foundFiles.append( something )
                for osisBkCode in bos_books_codes_py.get_all_osis_book_codes():
                    # osisBkCodes are mixed case, e.g., 1Chr
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'obc', osisBkCode, upperFilename )
                    if osisBkCode.upper() in somethingUpper:
                        foundBookFiles.append( something ); break
    #dPrint( 'Never', DEBUGGING_THIS_MODULE, 'LEB ff', foundFiles, foundBookFiles )

    # See if there's an LEB project here in this folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
            firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, givenFolderName, numLines=3 )
            if not firstLines or len(firstLines)<2: continue
            if not ( firstLines[0].startswith( '<?xml version="1.0"' ) or firstLines[0].startswith( "<?xml version='1.0'" ) ) \
            and not ( firstLines[0].startswith( '\ufeff<?xml version="1.0"' ) or firstLines[0].startswith( "\ufeff<?xml version='1.0'" ) ): # same but with BOM
                #dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"OSISa (unexpected) first line was {firstLines} in {thisFilename}" )
                continue
            if '<leb>' not in firstLines[1] and '<leb>' not in firstLines[2]:
                continue
        lastFilenameFound = thisFilename
        numFound += 1
    if numFound>1 and numFound==len(foundBookFiles): # Assume they are all book files
        lastFilenameFound = None
        numFound = 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "LEBXMLBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            ub = LEBXMLBible( givenFolderName, lastFilenameFound ) # lastFilenameFound can be None
            if autoLoadBooks: ub.loadBooks() # Load and process the file(s)
            return ub
        return numFound
    elif looksHopeful and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    LEBXMLBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles, foundSubBookFiles = [], [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                    ignore = False
                    for ending in FILENAME_ENDINGS_TO_IGNORE:
                        if somethingUpper.endswith( ending): ignore=True; break
                    if ignore: continue
                    if not somethingUpperExt[1:] in EXTENSIONS_TO_IGNORE: # Compare without the first dot
                        foundSubfiles.append( something )
                        for osisBkCode in bos_books_codes_py.get_all_osis_book_codes():
                            # osisBkCodes are mixed case, e.g., 1Chr
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'obc', osisBkCode, upperFilename )
                            if osisBkCode.upper() in somethingUpper:
                                foundSubBookFiles.append( something ); break
        except PermissionError: pass # can't read folder, e.g., system folder
        #dPrint( 'Never', DEBUGGING_THIS_MODULE, 'LEB fsf', foundSubfiles, foundSubBookFiles )

        # See if there's an LEB project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, tryFolderName, numLines=3 )
                if not firstLines or len(firstLines)<2: continue
                if not ( firstLines[0].startswith( '<?xml version="1.0"' ) or firstLines[0].startswith( "<?xml version='1.0'" ) ) \
                and not ( firstLines[0].startswith( '\ufeff<?xml version="1.0"' ) or firstLines[0].startswith( "\ufeff<?xml version='1.0'" ) ): # same but with BOM
                    #dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"OSISb (unexpected) first line was {firstLines} in {thisFilename}" )
                    continue
                if '<leb>' not in firstLines[1] and '<leb>' not in firstLines[2]:
                    continue
            foundProjects.append( (tryFolderName, thisFilename) )
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound>1 and numFound==len(foundSubBookFiles): # Assume they are all book files
        lastFilenameFound = None
        numFound = 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "LEBXMLBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            ub = LEBXMLBible( foundProjects[0][0], foundProjects[0][1] ) # Folder and filename
            if autoLoadBooks: ub.loadBooks() # Load and process the file(s)
            return ub
        return numFound
# end of LEBXMLBibleFileCheck



def clean( elementText, loadErrors=None, location=None, verseMilestone=None ):
    """
    Given some text from an XML element text or tail field (which might be None)
        return a stripped value and with internal CRLF characters replaced by spaces.

    If the text is None, returns None
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"LEBXMLBible.clean( '{elementText}', '{location}', {verseMilestone} )" )
    if loadErrors: assert isinstance( loadErrors, list )
    if location: assert isinstance( location, str )
    if verseMilestone: assert isinstance( verseMilestone, str )

    if elementText is None: return None
    assert isinstance( elementText, str )
    # else it's not None

    info = ''
    if location: info += ' at ' + location
    if verseMilestone: info += ' at ' + verseMilestone

    result = elementText
    while result.endswith('\n') or result.endswith('\r'): result = result[:-1] # Drop off trailing newlines (assumed to be irrelevant)
    if '  ' in result:
        errorMsg = f"clean: found multiple spaces in {info!r}{result}"
        if DEBUGGING_THIS_MODULE: logging.warning( errorMsg )
        if loadErrors is not None: loadErrors.append( errorMsg )
    if '\t' in result:
        errorMsg = f"clean: found tab in {info!r}{result}"
        if DEBUGGING_THIS_MODULE: logging.warning( errorMsg )
        if loadErrors is not None: loadErrors.append( errorMsg )
        result = result.replace( '\t', ' ' )
    if '\n' in result or '\r' in result:
        errorMsg = f"clean: found CR or LF characters in {info!r}{result}"
        if DEBUGGING_THIS_MODULE: logging.error( errorMsg )
        if loadErrors is not None: loadErrors.append( errorMsg )
        result = result.replace( '\r\n', ' ' ).replace( '\n', ' ' ).replace( '\r', ' ' )
    while '  ' in result: result = result.replace( '  ', ' ' )
    return result
# end of clean



class LEBXMLBible( Bible ):
    """
    Class for reading, validating, and converting LEBXMLBible XML.
    """
    filenameBase = 'LEBXMLBible'
    # It does not matter if the NameSpace declarations are no longer valid online links
    XMLNameSpace = '{http://www.w3.org/XML/1998/namespace}'
    treeTag = 'leb'


    def __init__( self, sourceFileOrFolder, givenName=None, givenAbbreviation=None, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the LEB Bible object.

        sourceFilepath can be a folder (esp. if each book is in a separate file)
            or the path of a specific file (probably containing the whole Bible -- most common)
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"LEBXMLBible.__init__( {sourceFileOrFolder}, '{givenName}', '{givenAbbreviation}', {encoding} )" )

         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'LEB XML Bible object'
        self.objectTypeString = 'LEB'

        # Now we can set our object variables
        self.sourceFileOrFolder, self.givenName, self.givenAbbreviation, self.encoding  = Path( sourceFileOrFolder ), givenName, givenAbbreviation, encoding
        if self.sourceFileOrFolder.is_dir():
            self.sourceFolder = self.sourceFileOrFolder
        elif self.sourceFileOrFolder.is_file():
            self.sourceFilepath = Path( sourceFileOrFolder )
            self.sourceFolder = self.sourceFilepath.parent
            self.sourceFilename = self.sourceFilepath.name
        else: neither


        self.title = self.version = self.date = self.source = None
        self.XMLTree = self.header = self.frontMatter = self.divs = self.divTypesString = None
        #self.bkData, self.USFMBooks = {}, {}
        self.lang = self.language = None


        # # Do a preliminary check on the readability of our file(s)
        # self.possibleFilenames = []
        # self.possibleFilenameDict = {}
        # if os.path.isdir( self.sourceFileOrFolder ): # We've been given a folder -- see if we can find the files
        #     assert False, "We want to stop here"
        #     self.sourceFolder = self.sourceFilepath
        #     # There's no standard for LEB XML file naming
        #     fileList = os.listdir( self.sourceFilepath )
        #     # First try looking for LEB book names
        #     BBBList = []
        #     for filename in fileList:
        #         if 'VerseMap' in filename: continue # For WLC
        #         if filename.lower().endswith('.xml'):
        #             self.sourceFilepath = os.path.join( self.sourceFolder, filename )
        #             if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
        #                 vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Trying {self.sourceFilepath}…" )
        #             if os.access( self.sourceFilepath, os.R_OK ): # we can read that file
        #                 self.possibleFilenames.append( filename )
        #                 foundBBB = None
        #                 upperFilename = filename.upper()
        #                 for osisBkCode in bos_books_codes_py.get_all_osis_book_codes():
        #                     # osisBkCodes are all UPPERCASE
        #                     #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'obc', osisBkCode, upperFilename )
        #                     if osisBkCode in upperFilename:
        #                         #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"LEBXMLBible.__init__ found {osisBkCode!r} in {upperFilename!r}" )
        #                         if 'JONAH' in upperFilename and osisBkCode=='NAH': continue # Handle bad choice
        #                         if 'ZEPH' in upperFilename and osisBkCode=='EPH': continue # Handle bad choice
        #                         assert not foundBBB # Don't expect duplicates
        #                         foundBBB = bos_books_codes_py.osis_book_code_to_bos_book_code( osisBkCode, strict=True )
        #                         # dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  FoundBBB1 = {foundBBB!r}" )
        #                 if not foundBBB: # Could try a USFM/Paratext book code -- what writer creates these???
        #                     for bkCode in bos_books_codes_py.getAllUSFMBooksCodes( toUpper=True ):
        #                         # returned bkCodes are all UPPERCASE
        #                         #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'bc', bkCode, upperFilename )
        #                         if bkCode in upperFilename:
        #                             #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'LEBXMLBible.__init__ ' + f"found {bkCode!r} in {upperFilename!r}" )
        #                             if foundBBB: # already -- don't expect doubles
        #                                 logging.warning( 'LEBXMLBible.__init__: ' + f"Found a second possible book abbreviation for {foundBBB} in {filename}" )
        #                             foundBBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( bkCode, strict=True )
        #                             #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  FoundBBB2 = {foundBBB!r}" )
        #                 if foundBBB:
        #                     if isinstance( foundBBB, list ): foundBBB = foundBBB[0] # Take the first option
        #                     assert isinstance( foundBBB, str )
        #                     BBBList.append( foundBBB )
        #                     self.availableBBBs.add( foundBBB )
        #                     self.possibleFilenameDict[foundBBB] = filename
        #     # Now try to sort the booknames in self.possibleFilenames to a better order
        #     #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Was", len(self.possibleFilenames), self.possibleFilenames )
        #     #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  have", len(BBBList), BBBList )
        #     assert (len(BBBList)==0 and len(self.possibleFilenames)==1) \
        #             or len(BBBList) == len(self.possibleFilenames) # Might be no book files (if all in one file)
        #     newCorrectlyOrderedList = []
        #     for BBB in bos_books_codes_py.get_all_bos_book_codes(): # ordered by reference number
        #         #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB )
        #         if BBB in BBBList:
        #             ix = BBBList.index( BBB )
        #             newCorrectlyOrderedList.append( self.possibleFilenames[ix] )
        #     self.possibleFilenames = newCorrectlyOrderedList
        #     #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Now", self.possibleFilenames ); assert False, "We want to stop here"
        # else: # it's presumably a file name
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( 'LEBXMLBible: ' + f"File {self.sourceFilepath!r} is unreadable" )
            return # No use continuing
        # vPrint( 'Never', DEBUGGING_THIS_MODULE, f"LEBXMLBible possibleFilenames: {self.possibleFilenames}" )

        self.name, self.abbreviation = self.givenName, self.givenAbbreviation
        self.workNames, self.workPrefixes = [], {}
        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['LEB'] = {}

        self.state = {'C':'?', 'V':'?'}
    # end of LEBXMLBible.__init__


    def loadBooks( self ) -> None:
        """
        Loads the LEB XML file or files.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "LEBXMLBible.loadBooks()" )

        loadErrors:list[str] = []
        # if self.possibleFilenames and len(self.possibleFilenames) > 1: # then we possibly have multiple files, probably one for each book
        #     # if BibleOrgSysGlobals.maxProcesses > 1 \
        #     # and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
        #     #     # Load all the books as quickly as possible
        #     #     vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {len(self.possibleFilenames)} LEB books using {BibleOrgSysGlobals.maxProcesses} processes…" )
        #     #     vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various books may be interspersed." )
        #     #     BibleOrgSysGlobals.alreadyMultiprocessing = True
        #     #     with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
        #     #         results = pool.map( self._loadBookFileMP, self.possibleFilenames ) # have the pool do our loads
        #     #         assert len(results) == len(self.possibleFilenames)
        #     #         for bBook,bookLoadErrors in results:
        #     #             self.stashBook( bBook ) # Saves them in the correct order
        #     #             loadErrors += bookLoadErrors
        #     #     BibleOrgSysGlobals.alreadyMultiprocessing = False
        #     # else: # Just single threaded
        #         for filename in self.possibleFilenames:
        #             pathname = os.path.join( self.sourceFolder, filename )
        #             loadedBooks = self.__loadFile( pathname )
        #             for loadedBook,bookLoadErrors in loadedBooks:
        #                 self.stashBook( loadedBook )
        #                 loadErrors += bookLoadErrors
        if os.path.isfile( self.sourceFilepath ): # most often we have all the Bible books in one file
            loadedBooks = self.__loadFile( self.sourceFilepath )
            for loadedBook,bookLoadErrors in loadedBooks:
                self.stashBook( loadedBook )
                loadErrors += bookLoadErrors
        else:
            logging.critical( f"LEBXMLBible: Didn't find anything to load at {self.sourceFilepath}" )
            loadErrors.append( f"LEBXMLBible: Didn't find anything to load at {self.sourceFilepath}" )
        if loadErrors:
            self.checkResultsDictionary['Load Errors'] = loadErrors
            #if BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "loadErrors", len(loadErrors), loadErrors ); assert False, "We want to stop here"
        # TEMP: commented out
        # self.applySuppliedMetadata( 'LEB' ) # Copy some to self.settingsDict
        self.doPostLoadProcessing()
    # end of LEBXMLBible.loadBooks()

    def load( self ) -> None:
        self.loadBooks()


    def __loadFile( self, XMLFilepath ) -> list[BibleBook]:
        """
        Load a single source XML file and remove the header from the tree.
        Also, extracts some useful elements from the header element.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  LEBXMLBible loading {XMLFilepath}…" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "Resetting bookList and loadErrors")
        bookList:list[tuple[BibleBook,list[str]]] = []
        loadErrors:list[str] = []

        try: self.XMLTree = ElementTree().parse( XMLFilepath )
        except ParseError as err:
            logging.critical( f"Loader parse error in xml file {XMLFilepath}: {sys.exc_info()[0]} {err}" )
            loadErrors.append( f"Loader parse error in xml file {XMLFilepath}: {sys.exc_info()[0]} {err}" )
            return
        if BibleOrgSysGlobals.debugFlag: assert self.XMLTree # Fail here if we didn't load anything at all

        # Find the main container
        if self.XMLTree.tag == LEBXMLBible.treeTag:
            location = 'LEB file'
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, location, 'fhg1', loadErrors )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, location, '4f6h', loadErrors )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, location, '1wk8', loadErrors )

            # Process the (70) main containers
            for element in self.XMLTree:
                BibleOrgSysGlobals.checkXMLNoText( element, location, '3f54', loadErrors )
                if element.tag != 'book':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'ks52', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'ka10', loadErrors )
                if element.tag == 'title': self.processTitle( element, loadErrors )
                elif element.tag == 'license': self.processLicense( element, loadErrors )
                elif element.tag == 'trademark': self.processTrademark( element, loadErrors )
                elif element.tag == 'preface': self.processPreface( element, loadErrors )
                elif element.tag == 'book': self.processBook( element, bookList, loadErrors )
                else:
                    logging.error( f"v4g7 Unprocessed {location!r} element ({element.tag}) in {element.text}" )
                    countNotKeptElement( element )
                    loadErrors.append( f"Unprocessed {location!r} element ({element.tag}) in {element.text}(v4g7)" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

        if len( bookList ) == 1:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    _loadFile({XMLFilepath}) is returning {bookList[0][0].BBB} with {len(bookList[0][1])} loadErrors" )
        else: # More than one book in this LEB file
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    _loadFile({XMLFilepath}) is returning {len(bookList)} books" )
        return bookList
    # end of LEBXMLBible._loadFile function


    def addLEBLine( self, marker, rest, alObject ) -> None:
        """
        Extra shim function to help debugging.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"addLEBLine( {marker=}, {rest=}, ... )" )
        assert isinstance( marker, str ) and marker
        assert isinstance( rest, str ) and rest != 'None', f"{marker=}, {rest=}"
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
            dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"===> Adding LEB line {marker} = '{rest}'")
        assert 'title' not in rest, f"addLEBLine( {marker=}, {rest=}, ... )"
        alObject.addLine( marker, rest )
    # end of addLine

    def appendToLastLEBLine( self, appendage, alObject ) -> None:
        """
        Extra shim function to help debugging.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"appendToLastLEBLine( {appendage=}, ... )" )
        assert isinstance( appendage, str ) and appendage
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
            dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"===> Appending LEB line '{appendage}'")
        # assert 'title' not in appendage, f"appendToLastLEBLine( {appendage=}, ... )"
        alObject.appendToLastLine( appendage )
    # end of appendToLastLine


    def processTitle( self, element, loadErrors ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"processTitle( {element}, {len(loadErrors)} )" )
    # end of processTitle


    def processLicense( self, element, loadErrors ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"processLicense( {element}, {len(loadErrors)} )" )
    # end of processLicense


    def processTrademark( self, element, loadErrors ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"processTrademark( {element}, {len(loadErrors)} )" )
    # end of processTrademark


    def processPreface( self, element, loadErrors ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"processPreface( {element}, {len(loadErrors)} )" )
    # end of processPreface


    def processBook( self, bookElement, bookList, loadErrors ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"processBook( {bookElement}, {len(bookList)}, {len(loadErrors)} )" )

        location = 'processBook'
        BibleOrgSysGlobals.checkXMLNoText( bookElement, location, 'js23', loadErrors )
        BibleOrgSysGlobals.checkXMLNoTail( bookElement, location, 'kad1', loadErrors )

        # Process the attributes first
        bookID = None
        for attrib,value in bookElement.items():
            if attrib=='id':
                bookID = value
            else:
                logging.warning( f"mf82 Unprocessed {attrib} attribute ({value}) in {location}" )
                countNotKeptAttribute( bookElement, attrib )
                loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {location} (mf82)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        # The book IDs seem to be OSIS (or SBL) style
        try: BBB = bos_books_codes_py.osis_book_code_to_bos_book_code( bookID )
        except:
            try: BBB = bos_books_codes_py.sbl_abbrev_to_bos_book_code( bookID )
            except:
                try: BBB = bos_books_codes_py.net_bible_abbrev_to_bos_book_code( bookID )
                except:
                    try: BBB = bos_books_codes_py.short_abbrev_to_bos_book_code( bookID )
                    except:
                        logging.critical( f"LEBXMLBible: Unable to determine book code for {bookID!r}" )
                        BBB = None
        # TODO: The above logic is a fallback similar to the original getBBBFromShortAbbreviation
        USFMAbbreviation = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB )
        USFMNumber = bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  It seems we have {BBB}" )
        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'LEB XML Bible Book object'
        thisBook.objectTypeString = 'LEB'
        thisBook.addLine( 'id', bos_books_codes_py.bos_book_code_to_usfm_abbrev(BBB) )
        thisBook.addLine( 'usfm', '3.0' )
        thisBook.addLine( 'ide', 'UTF-8' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Appending {thisBook.BBB} and {len(loadErrors)} load errors to bookList" )
        for bkLE in bookList:
            assert len(bkLE) == 2 # bookObject and loadErrors
            assert bkLE[0].BBB != BBB # Don't allow duplicate books
        bookList.append( (thisBook,loadErrors.copy()) )
        loadErrors.clear()
        self.haveBook = True
        doneChapter = False
        for subelement in bookElement:
            BibleOrgSysGlobals.checkXMLNoTail( subelement, location, 'kf93', loadErrors )
            if subelement.tag == 'chapter':
                BibleOrgSysGlobals.checkXMLNoText( subelement, location, 'jf21', loadErrors )
                self.processChapter( subelement, thisBook, loadErrors )
                doneChapter = True
                # if BBB=='PRO' and self.state['C']=='2': assert False, "We want to stop here"
            elif subelement.tag == 'pericope': # Some single-chapter books (not OBA but PHM, JDE)
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'jf21', loadErrors )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'jf21', loadErrors )
                if not doneChapter:
                    self.addLEBLine( 'c', '1', thisBook )
                    doneChapter = True
                self.addLEBLine( 's1', subelement.text, thisBook )
            elif subelement.tag == 'p': # Some single-chapter books (not OBA but PHM, JDE)
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'jf21', loadErrors )
                if not doneChapter:
                    self.addLEBLine( 'c', '1', thisBook )
                    doneChapter = True
                self.processParagraph( subelement, thisBook, loadErrors )
            else:
                logging.error( f"kg63 Unprocessed {location!r} subelement ({subelement.tag}) in {subelement.text}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {location!r} subelement ({subelement.tag}) in {subelement.text}(kg63)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                assert False, "We want to stop here"
    # end of processBook


    def processChapter( self, chapterElement, thisBook, loadErrors ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"processChapter( {chapterElement}, ..., {len(loadErrors)} ) for {thisBook.BBB}" )
        assert isinstance( thisBook, BibleBook )

        location = 'processChapter'
        BibleOrgSysGlobals.checkXMLNoText( chapterElement, location, 'jck2', loadErrors )
        BibleOrgSysGlobals.checkXMLNoTail( chapterElement, location, 'cvf6', loadErrors )

        # Process the attribute(s) first
        chapterID = None
        for attrib,value in chapterElement.items():
            if attrib=='id':
                chapterID = value
            else:
                logging.warning( f"sw34 Unprocessed {attrib} attribute ({value}) in {location}" )
                countNotKeptAttribute( chapterElement, attrib )
                loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {location} (sw34)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        bits = chapterID.split( ' ' )
        assert len(bits) == 3 if chapterID[1]==' ' else 2 # e.g., '2 Sa 1'
        self.state['C'] = bits[-1]
        self.addLEBLine( 'c', self.state['C'], thisBook )

        self.state['V'] = '?'
        for subelement in chapterElement:
            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'hb67', loadErrors )
            BibleOrgSysGlobals.checkXMLNoTail( subelement, location, 'ms24', loadErrors )
            if subelement.tag == 'pericope':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'ld10', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, location, 'ld01', loadErrors )
                haveOutstandingSpace = False
                self.addLEBLine( 's1', subelement.text, thisBook )
                for sub2element in subelement:
                    if sub2element.tag == 'note':
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, location, 'gdf3', loadErrors )
                        self.processNote( sub2element, thisBook, loadErrors )
                    else:
                        logging.error( f"jk42 Unprocessed {location!r} sub2element ({sub2element.tag}) in {sub2element.text}" )
                        countNotKeptElement( sub2element )
                        loadErrors.append( f"Unprocessed {location!r} sub2element ({sub2element.tag}) in {sub2element.text}(jk42)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            elif subelement.tag == 'p':
                self.processParagraph( subelement, thisBook, loadErrors )
            elif subelement.tag == 'ul':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'aj48', loadErrors )
                BibleOrgSysGlobals.checkXMLNoText( subelement, location, 'jh82', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, location, 'c7mn', loadErrors )
                self.processList( subelement, thisBook, loadErrors )
                # if thisBook.BBB=='PSA' and self.state['C']=='7':
                #     # print( f"{thisBook._rawLines=}=" )
                #     for n,(m,t) in enumerate( thisBook._rawLines ):
                #         print( f"  {n}: {m} = '{t}'")
                #     # halt
            elif subelement.tag == 'block': # e.g., Acts 23:@6
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'aj48', loadErrors )
                BibleOrgSysGlobals.checkXMLNoText( subelement, location, 'jh82', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, location, 'c7mn', loadErrors )
                self.processBlock( subelement, thisBook, loadErrors )
            else:
                logging.error( f"mas9 Unprocessed {location!r} subelement ({subelement.tag}) in {subelement.text}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {location!r} subelement ({subelement.tag}) in {subelement.text}(mas9)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, f"We want to stop here with unprocessed XML {BBB} {self.state['C']}:{self.state['V']} {subelement.tag=}"
                assert False, f"We want to stop here with unprocessed XML {BBB} {self.state['C']}:{self.state['V']} {subelement.tag=}"
    # end of processChapter


    def processBlock( self, blockElement, thisBook, loadErrors ) -> None:
        """
        Processes a block of indented paragraphs
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"processBlock( {blockElement}, ..., {len(loadErrors)} ) for {thisBook.BBB}" )
        assert isinstance( thisBook, BibleBook )

        location = 'processBlock'
        BibleOrgSysGlobals.checkXMLNoAttributes( blockElement, location, 'aj48', loadErrors )
        BibleOrgSysGlobals.checkXMLNoText( blockElement, location, 'jck2', loadErrors )
        BibleOrgSysGlobals.checkXMLNoTail( blockElement, location, 'cvf6', loadErrors )

        for subelement in blockElement:
            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'hb67', loadErrors )
            BibleOrgSysGlobals.checkXMLNoTail( subelement, location, 'ms24', loadErrors )
            if subelement.tag == 'p':
                self.processParagraph( subelement, thisBook, loadErrors, indentedBlock=True )
            else:
                logging.error( f"mas9 Unprocessed {location!r} subelement ({subelement.tag}) in {subelement.text}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {location!r} subelement ({subelement.tag}) in {subelement.text}(mas9)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, f"We want to stop here with unprocessed XML {self.state['C']}:{self.state['V']} {subelement.tag=}"
                assert False, f"We want to stop here with unprocessed XML {self.state['C']}:{self.state['V']} {subelement.tag=}"
    # end of processBlock


    def processParagraph( self, element, thisBook, loadErrors, indentedBlock:bool=False ) -> None:
        """
        Note: We also get blank paragraphs like "<p />" (which we change to /b's).
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"processParagraph( {element}, ..., {len(loadErrors)} ) for {thisBook.BBB}" )
        assert isinstance( thisBook, BibleBook )

        location = 'processParagraph'
        # print( f"{location=} {element.text=} {len(element)=} {element.tail=}")
        BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'jkh9', loadErrors )
        BibleOrgSysGlobals.checkXMLNoTail( element, location, 'adq3', loadErrors )


        # Check for an empty paragraph (which we implement as USFM /b)
        if not element.text and len(element) == 0: # No text and no subelements
            self.addLEBLine( 'b', '', thisBook )
            if element.tail:
                tail = clean( element.tail, loadErrors, location )
                if tail.strip(): print( f"{tail=}"); assert False, "We want to stop here"
            return

        haveOutstandingSpace = False
        text = element.text
        if text and text[-1] == ' ':
            text = text[:-1]
            haveOutstandingSpace = True
        self.addLEBLine( 'pi' if indentedBlock else 'p', '' if text is None else text, thisBook )

        C = V = '?'
        for subelement in element:
            if subelement.tag == 'verse-number':
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'gdh0', loadErrors )
                # Process the attribute(s) first
                verseID = None
                for attrib,value in subelement.items():
                    if attrib=='id':
                        verseID = value
                    else:
                        logging.warning( f"kq73 Unprocessed {attrib} attribute ({value}) in {location}" )
                        countNotKeptAttribute( subelement, attrib )
                        loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {location} (kq73)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                bits = verseID.split( ' ' )
                assert len(bits) == 3 if verseID[1]==' ' else 2 # e.g., '2 Sa 1:1'
                try: C,V = bits[-1].split( ':' )
                except ValueError: # if there's no colon
                    # I think this is a random LEB encoding fault like '<p><verse-number id="Ge 2">2</verse-number><verse-number id="Ge 2:1">1</verse-number> And heaven...'
                    # OR a verse in a single chapter book
                    if bos_books_codes_py.is_single_chapter_book(thisBook.BBB):
                        assert bits[-1].isdigit()
                        C, V = "1", bits[-1]
                    else:
                        logging.critical( f"LEB {thisBook.BBB} Skipping {verseID=}" )
                        continue
                assert subelement.text.strip() == subelement.text
                self.state['V'] = subelement.text
                if subelement.text == 'title':
                    assert thisBook.BBB == 'PSA'
                    self.addLEBLine( 'd', '', thisBook )
                else:
                    assert subelement.text.isdigit()
                    self.addLEBLine( 'v', f'{self.state['V']} ', thisBook )
                # assert haveOutstandingSpace == False # Why not???
                haveOutstandingSpace = False
                if subelement.tail:
                    tail = clean( subelement.tail, loadErrors, location )
                    if tail[-1] == ' ':
                        tail = tail[:-1]
                        haveOutstandingSpace = True
                    if tail: # still
                        self.appendToLastLEBLine( tail, thisBook )
            elif subelement.tag == 'supplied':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'mns3', loadErrors )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'gd63', loadErrors )
                self.appendToLastLEBLine( f"{' ' if haveOutstandingSpace else ''}\\add {subelement.text}\\add*", thisBook )
                haveOutstandingSpace = False
                if subelement.tail:
                    tail = clean( subelement.tail, loadErrors, location )
                    hadOutstandingSpace = haveOutstandingSpace # Remember it
                    if tail[-1] == ' ':
                        tail = tail[:-1]
                        haveOutstandingSpace = True
                    if tail: # still
                        self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
            elif subelement.tag == 'note':
                self.processNote( subelement, thisBook, loadErrors )
            elif subelement.tag == 'tab':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'k6g7', loadErrors )
                BibleOrgSysGlobals.checkXMLNoText( subelement, location, 'dx43', loadErrors )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'jd52', loadErrors )
                self.appendToLastLEBLine( f"  {subelement.tail if subelement.tail else ''}", thisBook ) # Double em-space
            elif subelement.tag == 'br':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'k6g7', loadErrors )
                BibleOrgSysGlobals.checkXMLNoText( subelement, location, 'dx43', loadErrors )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'jd52', loadErrors )
                assert not haveOutstandingSpace
                self.appendToLastLEBLine( '//', thisBook ) # This is the USFM code for an optional line break
                # TODO: See if this is the correct way to handle the two <br /> in LEB
                if subelement.tail:
                    tail = clean( subelement.tail, loadErrors, location )
                    hadOutstandingSpace = haveOutstandingSpace # Remember it
                    if tail[-1] == ' ':
                        tail = tail[:-1]
                        haveOutstandingSpace = True
                    if tail: # still
                        self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
            elif subelement.tag == 'span':
                self.processSpan( subelement, thisBook, loadErrors )
            elif subelement.tag == 'i':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'k6g7', loadErrors )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'jd52', loadErrors )
                assert subelement.text
                self.appendToLastLEBLine( f"{' ' if haveOutstandingSpace else ''}\\it {subelement.text}\\it*{subelement.tail if subelement.tail else ''}", thisBook )
                haveOutstandingSpace = False
            elif subelement.tag in ('idiom-start','idiom-end'): # should be self-closing
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'sd31', loadErrors )
                BibleOrgSysGlobals.checkXMLNoText( subelement, location, 'bnd4', loadErrors )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'jhw4', loadErrors )

                if subelement.tag == 'idiom-start':
                    self.appendToLastLEBLine( f"{' ' if haveOutstandingSpace else ''}⌊", thisBook ) #⌊
                    haveOutstandingSpace = False
                elif subelement.tag == 'idiom-end':
                    self.appendToLastLEBLine( '⌋', thisBook ) # '⌋'

                if subelement.tail:
                    assert subelement.tail is not None
                    tail = clean( subelement.tail, loadErrors, location )
                    assert tail is not None
                    hadOutstandingSpace = haveOutstandingSpace # Remember
                    if tail[-1] == ' ':
                        tail = tail[:-1]
                        haveOutstandingSpace = True
                    else: haveOutstandingSpace = False
                    if tail: # still
                        self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
            else:
                logging.error( f"bvd3 Unprocessed {location!r} subelement ({subelement.tag}) in {subelement.text}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {location!r} subelement ({subelement.tag}) in {subelement.text}(bvd3)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                assert False, "We want to stop here"
    # end of processParagraph


    def processList( self, listElement, thisBook, loadErrors ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"processList( {listElement}, ..., {len(loadErrors)} ) for {thisBook.BBB}" )
        assert isinstance( thisBook, BibleBook )

        location = 'processList'
        BibleOrgSysGlobals.checkXMLNoAttributes( listElement, location, 'f6hj', loadErrors )
        BibleOrgSysGlobals.checkXMLNoText( listElement, location, 'kas9', loadErrors )
        BibleOrgSysGlobals.checkXMLNoTail( listElement, location, 'mn34', loadErrors )

        C = V = '?'
        haveOutstandingSpace = False
        for subelement in listElement:
            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'hb67', loadErrors )
            BibleOrgSysGlobals.checkXMLNoTail( subelement, location, 'ms24', loadErrors )
            if subelement.tag in ('li1','li2','li3'):
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'ld10', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, location, 'ms25', loadErrors )
                self.addLEBLine( subelement.tag, '', thisBook )
                text = subelement.text
                hadOutstandingSpace = haveOutstandingSpace # remember it
                if text and text[-1] == ' ':
                    text = text[:-1]
                    haveOutstandingSpace = True
                if text: # still
                    self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{text}", thisBook )
                for sub2element in subelement:
                    if sub2element.tag == 'verse-number':
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, location, 'gdh0', loadErrors )
                        # Process the attribute(s) first
                        verseID = None
                        for attrib,value in sub2element.items():
                            if attrib=='id':
                                verseID = value
                            else:
                                logging.warning( f"kq73 Unprocessed {attrib} attribute ({value}) in {location}" )
                                countNotKeptAttribute( sub2element, attrib )
                                loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {location} (kq73)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        bits = verseID.split( ' ' )
                        assert len(bits) == 3 if verseID[1]==' ' else 2 # e.g., '2 Sa 1:1'
                        try: C,V = bits[-1].split( ':' )
                        except ValueError: # if there's no colon
                            # I think this is a random LEB encoding fault like '<p><verse-number id="Ge 2">2</verse-number><verse-number id="Ge 2:1">1</verse-number> And heaven...'
                            continue
                        assert sub2element.text.strip() == sub2element.text
                        # self.addLEBLine( 'v', f'{sub2element.text} ', thisBook )
                        if sub2element.text == 'title':
                            assert thisBook.BBB == 'PSA'
                            self.addLEBLine( 'd', '', thisBook )
                        else:
                            assert sub2element.text.isdigit()
                            self.addLEBLine( 'v', f'{sub2element.text} ', thisBook )
                    elif sub2element.tag == 'supplied':
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, location, 'mns3', loadErrors )
                        # BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, location, 'gd63', loadErrors )
                        self.appendToLastLEBLine( f"{' ' if haveOutstandingSpace else ''}\\add {sub2element.text}\\add*", thisBook )
                        haveOutstandingSpace = False
                        # if tail := clean( sub2element.tail, loadErrors, location ):
                        #     hadOutstandingSpace = haveOutstandingSpace # Remember it
                        #     if tail[-1] == ' ':
                        #         tail = tail[:-1]
                        #         haveOutstandingSpace = True
                        #     if tail: # still
                        #         self.appendToLastLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
                    elif sub2element.tag == 'note':
                        # tag BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, location, 'gdf3', loadErrors )
                        self.processNote( sub2element, thisBook, loadErrors )
                        # self.appendToLastLine( f"{' ' if haveOutstandingSpace else ''}\\f + \\fr {C}:{V} \\ft {sub2element.text}", thisBook )
                        # for sub3element in sub2element:
                        #     print( sub3element.tag )
                        #     if sub3element.tag == 'supplied':
                        #         BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, location, 'kcf8', loadErrors )
                        #         BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, location, 'fjg4', loadErrors )
                        #         text = sub3element.text
                        #         assert text
                        #         hadOutstandingSpace = haveOutstandingSpace # Remember
                        #         if text[-1] == ' ':
                        #             text = text[:-1]
                        #             haveOutstandingSpace = True
                        #         self.appendToLastLine( f"{' ' if hadOutstandingSpace else ''}{text}", thisBook )
                        #         if tail := clean( sub3element.tail, loadErrors, location ):
                        #             hadOutstandingSpace = haveOutstandingSpace # Remember
                        #             if tail[-1] == ' ':
                        #                 tail = tail[:-1]
                        #                 haveOutstandingSpace = True
                        #             else: haveOutstandingSpace = False
                        #             if tail: # still
                        #                 self.appendToLastLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
                        #     elif sub3element.tag == 'cite':
                        #         # title BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, location, 'kcf8', loadErrors )
                        #         # BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, location, 'fjg4', loadErrors )
                        #         text = sub3element.text
                        #         if text:
                        #             hadOutstandingSpace = haveOutstandingSpace # Remember
                        #             if text[-1] == ' ':
                        #                 text = text[:-1]
                        #                 haveOutstandingSpace = True
                        #             self.appendToLastLine( f"{' ' if hadOutstandingSpace else ''}{text}", thisBook )
                        #         if tail := clean( sub3element.tail, loadErrors, location ):
                        #             hadOutstandingSpace = haveOutstandingSpace # Remember
                        #             if tail[-1] == ' ':
                        #                 tail = tail[:-1]
                        #                 haveOutstandingSpace = True
                        #             else: haveOutstandingSpace = False
                        #             if tail: # still
                        #                 self.appendToLastLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
                        #     elif sub3element.tag == 'i':
                        #         BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, location, 'kcf8', loadErrors )
                        #         BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, location, 'fjg4', loadErrors )
                        #         text = sub3element.text
                        #         assert text
                        #         hadOutstandingSpace = haveOutstandingSpace # Remember
                        #         if text[-1] == ' ':
                        #             text = text[:-1]
                        #             haveOutstandingSpace = True
                        #         self.appendToLastLine( f"{' ' if hadOutstandingSpace else ''}{text}", thisBook )
                        #         if tail := clean( sub3element.tail, loadErrors, location ):
                        #             hadOutstandingSpace = haveOutstandingSpace # Remember
                        #             if tail[-1] == ' ':
                        #                 tail = tail[:-1]
                        #                 haveOutstandingSpace = True
                        #             else: haveOutstandingSpace = False
                        #             if tail: # still
                        #                 self.appendToLastLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
                        #     elif sub3element.tag == 'sc':
                        #         BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, location, 'kcf8', loadErrors )
                        #         # BibleOrgSysGlobals.checkXMLNoText( sub3element, location, 'kcf8', loadErrors )
                        #         BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, location, 'fjg4', loadErrors )
                        #         # BibleOrgSysGlobals.checkXMLNoTail( sub3element, location, 'kcf8', loadErrors )
                        #         print( "'sc' ain't done yet xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxXXXXXXXXXXXXXXXXXXXXXXX")
                        #     elif sub3element.tag == 'span':
                        #         # style BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, location, 'kcf8', loadErrors )
                        #         # BibleOrgSysGlobals.checkXMLNoText( sub3element, location, 'kcf8', loadErrors )
                        #         BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, location, 'fjg4', loadErrors )
                        #         BibleOrgSysGlobals.checkXMLNoTail( sub3element, location, 'kcf8', loadErrors )
                        #         print( "'span' ain't done yet xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxXXXXXXXXXXXXXXXXXXXXXXX")
                        #     else:
                        #         logging.error( f"d3fg Unprocessed {location!r} sub3element ({sub3element.tag}) in {sub3element.text}" )
                        #         loadErrors.append( f"Unprocessed {location!r} sub3element ({sub3element.tag}) in {sub3element.text}(d3fg)" )
                        #         if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        # # Why fails ??? assert not haveOutstandingSpace
                        # self.appendToLastLine( '\\f*', thisBook )
                        # if tail := clean( sub2element.tail, loadErrors, location ):
                        #     if tail[-1] == ' ':
                        #         tail = tail[:-1]
                        #         haveOutstandingSpace = True
                        #     if tail: # still
                        #         self.appendToLastLine( tail, thisBook )
                    elif sub2element.tag == 'tab':
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, location, 'gdf3', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, location, 'gdf3', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, location, 'gdf3', loadErrors )
                        self.appendToLastLEBLine( f"  {sub2element.tail if sub2element.tail else ''}", thisBook ) # Double em-space
                    elif sub2element.tag == 'i':
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, location, 'gdf3', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, location, 'gdf3', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, location, 'gdf3', loadErrors )
                        assert sub2element.text
                        self.appendToLastLEBLine( f"{' ' if haveOutstandingSpace else ''}\\qs {sub2element.text}\\qs*" if sub2element.text=='Selah' else f"{' ' if haveOutstandingSpace else ''}\\it {sub2element.text}\\it*", thisBook )
                        haveOutstandingSpace = False
                    elif sub2element.tag == 'span':
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, location, 'gdf3', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, location, 'gdf3', loadErrors )
                        self.processSpan( sub2element, thisBook, loadErrors )
                    elif sub2element.tag in ('idiom-start','idiom-end'): # should be self-closing
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, location, 'df13', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, location, 'dsfg', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, location, 'jf56', loadErrors )

                        if subelement.tag == 'idiom-start':
                            self.appendToLastLEBLine( f"{' ' if haveOutstandingSpace else ''}⌊", thisBook ) #⌊
                            haveOutstandingSpace = False
                        elif subelement.tag == 'idiom-end':
                            self.appendToLastLEBLine( '⌋', thisBook ) # '⌋'

                        if subelement.tail:
                            tail = clean( subelement.tail, loadErrors, location )
                            hadOutstandingSpace = haveOutstandingSpace # Remember
                            if tail[-1] == ' ':
                                tail = tail[:-1]
                                haveOutstandingSpace = True
                            else: haveOutstandingSpace = False
                            if tail: # still
                                self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
                    else:
                        logging.error( f"hsg3 Unprocessed {location!r} sub2element ({sub2element.tag}) in {sub2element.text}" )
                        countNotKeptElement( sub2element )
                        loadErrors.append( f"Unprocessed {location!r} sub2element ({sub2element.tag}) in {sub2element.text}(hsg3)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        assert False, "We want to stop here"
                    if sub2element.tail and sub2element.tag != 'note': # coz processNote handles tails
                        if sub2element.tail:
                            tail = clean( sub2element.tail, loadErrors, location )
                            hadOutstandingSpace = haveOutstandingSpace # Remember it
                            if tail[-1] == ' ':
                                tail = tail[:-1]
                                haveOutstandingSpace = True
                            if tail: # still
                                self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
            else:
                logging.error( f"lfg3 Unprocessed {location!r} subelement ({subelement.tag}) in {subelement.text}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {location!r} subelement ({subelement.tag}) in {subelement.text}(lfg3)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                assert False, "We want to stop here"
    # end of processList

    def processNote( self, noteElement, thisBook, loadErrors ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"processNote( {noteElement}, ..., {len(loadErrors)} ) for {thisBook.BBB}" )
        assert isinstance( thisBook, BibleBook )
        assert noteElement.tag == 'note'

        DEBUGGING_THIS_FUNCTION = noteElement.tail and 'ten cubits' in noteElement.tail

        location = 'processNote'
        haveOutstandingSpace = False
        self.appendToLastLEBLine( f"{' ' if haveOutstandingSpace else ''}\\f + \\fr {self.state['C']}:{self.state['V']} \\ft {noteElement.text if noteElement.text else ''}", thisBook )
        for subelement in noteElement:
            if subelement.tag == 'supplied':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'm56d', loadErrors )
                text = subelement.text
                if text:
                    hadOutstandingSpace = haveOutstandingSpace # Remember
                    if text[-1] == ' ':
                        text = text[:-1]
                        haveOutstandingSpace = True
                if text: # still
                    # self.appendToLastLine( f"{' ' if hadOutstandingSpace else ''}{text}", thisBook )
                    self.appendToLastLEBLine( f"{' ' if haveOutstandingSpace else ''}\\add {text}\\add*", thisBook )
                for sub2element in subelement:
                    if sub2element.tag == 'i':
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, location, 'kj4d', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, location, 'x4vs', loadErrors )
                        assert sub2element.text
                        text = sub2element.text
                        if text:
                            hadOutstandingSpace = haveOutstandingSpace # Remember
                            if text[-1] == ' ':
                                text = text[:-1]
                                haveOutstandingSpace = True
                        if text: # still
                            self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}\\it {text}\\it*", thisBook )
                        if sub2element.tail:
                            tail = clean( sub2element.tail, loadErrors, location )
                            hadOutstandingSpace = haveOutstandingSpace # Remember
                            if tail[-1] == ' ':
                                tail = tail[:-1]
                                haveOutstandingSpace = True
                            else: haveOutstandingSpace = False
                            if tail: # still
                                self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
                    else:
                        logging.error( f"nfg4 Unprocessed {location!r} sub3element ({sub2element.tag}) in {sub2element.text}" )
                        countNotKeptElement( sub2element )
                        loadErrors.append( f"Unprocessed {location!r} sub3element ({sub2element.tag}) in {sub2element.text}(nfg4)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        assert False, "We want to stop here"
                if subelement.tail:
                    tail = clean( subelement.tail, loadErrors, location )
                    hadOutstandingSpace = haveOutstandingSpace # Remember
                    if tail[-1] == ' ':
                        tail = tail[:-1]
                        haveOutstandingSpace = True
                    else: haveOutstandingSpace = False
                    if tail: # still
                        self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
            elif subelement.tag == 'cite':
                # Process the attribute(s) first
                title = None
                for attrib,value in subelement.items():
                    if attrib=='title': # seems to be a reference
                        reference = value
                    else:
                        logging.warning( f"h6k8 Unprocessed {attrib} attribute ({value}) in {location}" )
                        countNotKeptAttribute( subelement, attrib )
                        loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {location} (h6k8)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                logging.warning( f"Not using cite {reference=}" ) # Because it's just a different format of the actual cite text field
                text = subelement.text # also a reference, but possibly only the verse number
                # assert text[-2:] == reference[-2:] or reference.endswith(text), f"CITE {text=} {reference=}"
                if text:
                    hadOutstandingSpace = haveOutstandingSpace # Remember
                    if text[-1] == ' ':
                        text = text[:-1]
                        haveOutstandingSpace = True
                if text: # still
                    self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{text}", thisBook )
                for sub2element in subelement:
                    if sub2element.tag == 'i':
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, location, 'kj4d', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, location, 'x4vs', loadErrors )
                        assert sub2element.text
                        text = sub2element.text
                        if text:
                            hadOutstandingSpace = haveOutstandingSpace # Remember
                            if text[-1] == ' ':
                                text = text[:-1]
                                haveOutstandingSpace = True
                        if text: # still
                            self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}\\it {text}\\it*", thisBook )
                        if sub2element.tail:
                            tail = clean( sub2element.tail, loadErrors, location )
                            hadOutstandingSpace = haveOutstandingSpace # Remember
                            if tail[-1] == ' ':
                                tail = tail[:-1]
                                haveOutstandingSpace = True
                            else: haveOutstandingSpace = False
                            if tail: # still
                                self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
                    elif sub2element.tag == 'data':
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, location, 'kj4d', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, location, 'x4vs', loadErrors )
                        # Process the attribute(s) first
                        ref = title = None
                        for attrib,value in subelement.items():
                            if attrib=='ref':
                                ref = value
                            elif attrib=='title':
                                superfluousTitle = value
                            else:
                                logging.warning( f"b4s6 Unprocessed {attrib} attribute ({value}) in {location}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {location} (b4s6)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                assert False, "We want to stop here"
                        # print( f"{ref=} {title=} {sub2element.text=}")
                        #assert title == sub2element.text # ref=None title='1 Ch 2:9' sub2element.text='1 Chr 2:9'
                        self.appendToLastLEBLine( f'\\+jmp {sub2element.text}|link-href="{ref}"\\+jmp*', thisBook )
                    else:
                        logging.error( f"nfg4 Unprocessed {location!r} sub3element ({sub2element.tag}) in {sub2element.text}" )
                        countNotKeptElement( sub2element )
                        loadErrors.append( f"Unprocessed {location!r} sub3element ({sub2element.tag}) in {sub2element.text}(nfg4)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        assert False, "We want to stop here"
                if subelement.tail:
                    tail = clean( subelement.tail, loadErrors, location )
                    hadOutstandingSpace = haveOutstandingSpace # Remember
                    if tail[-1] == ' ':
                        tail = tail[:-1]
                        haveOutstandingSpace = True
                    else: haveOutstandingSpace = False
                    if tail: # still
                        self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
            elif subelement.tag == 'i':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'b45g', loadErrors )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'k8j7', loadErrors )
                assert subelement.text
                self.appendToLastLEBLine( f"\\+it {subelement.text}\\+it*{subelement.tail if subelement.tail else ''}", thisBook )
            elif subelement.tag == 'b':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'bdf3', loadErrors )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'j45d', loadErrors )
                self.appendToLastLEBLine( f"\\+bd {subelement.text}\\+bd*{subelement.tail if subelement.tail else ''}", thisBook )
            elif subelement.tag == 'he':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'sfs2', loadErrors )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'jfd5', loadErrors )
                assert subelement.text
                self.appendToLastLEBLine( f"\\+wh {subelement.text}\\+wh*{subelement.tail if subelement.tail else ''}", thisBook )
            elif subelement.tag == 'sc':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'bdf3', loadErrors )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'j45d', loadErrors )
                assert subelement.text
                self.appendToLastLEBLine( f"\\+sc {subelement.text}\\+sc*{subelement.tail if subelement.tail else ''}", thisBook )
            elif subelement.tag == 'span':
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'ngrt', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, location, 'csf2', loadErrors )
                self.processSpan( subelement, thisBook, loadErrors )
            elif subelement.tag == 'tab':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'bdf3', loadErrors )
                BibleOrgSysGlobals.checkXMLNoText( subelement, location, 'd43h', loadErrors )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'j45d', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, location, 'b2c9', loadErrors )
                self.appendToLastLEBLine( '  ', thisBook ) # Double em-space
            else:
                logging.error( f"fvc3 Unprocessed {location!r} sub2element ({subelement.tag}) in {subelement.text}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {location!r} sub2element ({subelement.tag}) in {subelement.text}(fvc3)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                assert False, "We want to stop here"
        # Why fails ??? assert not haveOutstandingSpace
        self.appendToLastLEBLine( '\\f*', thisBook )
        if noteElement.tail:
            tail = clean( noteElement.tail, loadErrors, location )
            hadOutstandingSpace = haveOutstandingSpace # Remember it
            # if tail[-1] == ' ':
            #     tail = tail[:-1]
            #     haveOutstandingSpace = True # Gets lost
            if tail: # still
                self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )

        # if DEBUGGING_THIS_FUNCTION: assert False, "We want to stop here"
    # end of processNote

    def processSpan( self, spanElement, thisBook, loadErrors ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"processSpan( {spanElement}, ..., {len(loadErrors)} ) for {thisBook.BBB}" )
        assert isinstance( thisBook, BibleBook )
        assert spanElement.tag == 'span'

        location = f'processSpan {spanElement.text}'
        haveOutstandingSpace = False

        # Process the attributes first
        spanStyle = None
        for attrib,value in spanElement.items():
            if attrib=='style':
                spanStyle = value
            else:
                logging.warning( f"c45g Unprocessed {attrib} attribute ({value}) in {location}" )
                countNotKeptAttribute( spanElement, attrib )
                loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {location} (c45g)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        assert spanStyle
        spanMarker = 'it' # TODO: Could maybe adjust this according to the style ???
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
            dPrint( 'Info', DEBUGGING_THIS_MODULE, f"processSpan {spanElement.text=} {spanStyle=} {spanMarker=}" )
        self.appendToLastLEBLine( f"{' ' if haveOutstandingSpace else ''}\\{spanMarker} {spanElement.text if spanElement.text else ''}", thisBook )
        for subelement in spanElement:
            if subelement.tag == 'note':
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, location, 'kf93', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, location, 'kf93', loadErrors )
                self.processNote( subelement, thisBook, loadErrors )
            else:
                logging.error( f"kj21 Unprocessed {location!r} subelement ({subelement.tag}) in {subelement.text}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {location!r} subelement ({subelement.tag}) in {subelement.text}(kj21)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                assert False, "We want to stop here"
        self.appendToLastLEBLine( f'\\{spanMarker}*', thisBook )
        if spanElement.tail:
            tail = clean( spanElement.tail, loadErrors, location )
            hadOutstandingSpace = haveOutstandingSpace # Remember it
            if tail[-1] == ' ':
                tail = tail[:-1]
                haveOutstandingSpace = True
            if tail: # still
                self.appendToLastLEBLine( f"{' ' if hadOutstandingSpace else ''}{tail}", thisBook )
    # end of processSpan

# end of LEBXMLBible class


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        for standardTestFolder in (
                        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'LEBTest1/' ),
                        ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nStandard testfolder is: {standardTestFolder}" )
            result1 = LEBXMLBibleFileCheck( standardTestFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "LEB TestA1", result1 )
            result2 = LEBXMLBibleFileCheck( standardTestFolder, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "LEB TestA2", result2 )
            result3 = LEBXMLBibleFileCheck( standardTestFolder, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "LEB TestA3", result3 )


    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # Test LEBXMLBible object
        testFilepaths = (
            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'LEBTest1/' ), # Matigsalug test sample
            )
        justOne = ( testFilepaths[0], )

        # Demonstrate the LEB Bible class
        #for j, testFilepath in enumerate( justOne ): # Choose testFilepaths or justOne
        for j, testFilepath in enumerate( testFilepaths, start=1 ): # Choose testFilepaths or justOne
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nB/ LEB {j}/ Demonstrating the LEB Bible class…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test filepath is {testFilepath!r}" )
            oB = LEBXMLBible( testFilepath ) # Load and process the XML
            oB.load()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, oB ) # Just print a summary

            if 1: # Test verse lookup
                from BibleOrgSys.Reference import VerseReferences
                for referenceTuple in (
                                    ('OT','GEN','1','1'), ('OT','GEN','1','3'),
                                    ('OT','RUT','1','1'), ('OT','RUT','3','3'),
                                    ('OT','SA1','1','1'),
                                    ('OT','PSA','3','0'), ('OT','PSA','3','1'),
                                    ('OT','DAN','1','21'),
                                    ('NT','MAT','3','5'), ('NT','JAM','1','6'),
                                    ('NT','JDE','1','4'), ('NT','REV','22','21'),
                                    ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1'),
                                    ):
                    (t, b, c, v) = referenceTuple
                    if t=='OT' and len(oB)==27: continue # Don't bother with OT references if it's only a NT
                    if t=='NT' and len(oB)==39: continue # Don't bother with NT references if it's only a OT
                    if t=='DC' and len(oB)<=66: continue # Don't bother with DC references if it's too small
                    if BibleOrgSysGlobals.verbosityLevel > 0:
                        try:
                            svk = VerseReferences.SimpleVerseKey( b, c, v )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, oB.getVerseDataList( svk ) )
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "LEBXMLBible.demo:", svk, oB.getVerseText( svk ) )
                        except KeyError:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"LEBXMLBible.demo: {b} {c}:{v} can't be found!" )

            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag:
                oB.check()
            if BibleOrgSysGlobals.commandLineArguments.export:
                #oB.toODF(); assert False, "We want to stop here"
                oB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
            break
# end of LEBXMLBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 0:
        standardTestFolder = Path( '../OpenBibleData/copiedBibles/English/LogosBibleSoftware/LEB/' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nStandard testfolder is: {standardTestFolder}" )
        result1 = LEBXMLBibleFileCheck( standardTestFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "LEB TestA1", result1 )
        result2 = LEBXMLBibleFileCheck( standardTestFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "LEB TestA2", result2 )
        result3 = LEBXMLBibleFileCheck( standardTestFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "LEB TestA3", result3 )


    # Path is done like this so it still works when called from different levels
    standardTestFile = Path( __file__ ).parent.parent.parent.joinpath( '../OpenBibleData/copiedBibles/English/LogosBibleSoftware/LEB/LEB.xml' )
    oB = LEBXMLBible( standardTestFile )
    oB.loadBooks()

    from BibleOrgSys.Reference import VerseReferences
    for referenceTuple in (
                        ('OT','GEN','1','1'), ('OT','GEN','1','3'),
                        ('OT','RUT','1','1'), ('OT','RUT','3','3'),
                        ('OT','SA1','1','1'),
                        ('OT','PSA','3','0'), ('OT','PSA','3','1'),
                            ('OT','PSA','105','16'),('OT','PSA','105','19'),
                        ('OT','DAN','1','21'),
                        ('NT','MAT','3','5'), ('NT','JAM','1','6'),
                        ('NT','JDE','1','4'), ('NT','REV','22','21'),
                        ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1'),
                        ):
        (t, b, c, v) = referenceTuple
        if t=='OT' and len(oB)==27: continue # Don't bother with OT references if it's only a NT
        if t=='NT' and len(oB)==39: continue # Don't bother with NT references if it's only a OT
        if t=='DC' and len(oB)<=66: continue # Don't bother with DC references if it's too small
        if BibleOrgSysGlobals.verbosityLevel > 0:
            try:
                svk = VerseReferences.SimpleVerseKey( b, c, v )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, oB.getVerseDataList( svk ) )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "LEBXMLBible.demo:", svk, oB.getVerseText( svk ) )
            except KeyError:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"LEBXMLBible.demo: {b} {c}:{v} can't be found!" )

    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag:
        oB.check()
    if BibleOrgSysGlobals.commandLineArguments.export:
        #oB.toODF(); assert False, "We want to stop here"
        oB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
# end of LEBXMLBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of LEBXMLBible.py
