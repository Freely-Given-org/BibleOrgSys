#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# USFMBible.py
#
# Module handling compilations of USFM Bible books
#
# Copyright (C) 2010-2023 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating complete or partial USFM Bibles.

NOTE: If it has a .SSF file, then it should be considered a PTX7Bible.
    Or if it has a Settings.XML file, then it should be considered a PTX8Bible.
"""
from pathlib import Path
import os
import logging
import re
import multiprocessing
import tarfile
import zipfile
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.InputOutput.USFMFilenames import USFMFilenames
from BibleOrgSys.Formats.USFMBibleBook import USFMBibleBook
from BibleOrgSys.Bible import Bible
from BibleOrgSys.Reference.BookCode import BookCode
from BibleOrgSys.BibleWriter import PROGRAM_VERSION as BW_PROGRAM_VERSION
from BibleOrgSys.Internals.BibleMetadata import MANIFEST_FILENAME, loadManifest
from BibleOrgSys.Internals.ExportHelpers import getAlignedTexts
from BibleOrgSys.Internals.InlineMarkup import getSourceMarker
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Misc.NoisyReplaceFunctions import noisyRegExDeleteAll
import usfm_markers_py



LAST_MODIFIED_DATE = '2026-12-31' # by Claude for RJH
SHORT_PROGRAM_NAME = "USFMBible"
PROGRAM_NAME = "USFM Bible handler"
PROGRAM_VERSION = '0.83'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA',) # Must be UPPERCASE
EXTENSION_TO_IGNORE = ( 'ASC', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'BBLX', 'BC', 'CCT', 'CSS', 'DOC', 'DTS', 'ESFM', 'HTM','HTML',
                    'JAR', 'LDS', 'LOG', 'MYBIBLE', 'NT','NTX', 'ODT', 'ONT','ONTX', 'OSIS', 'OT','OTX', 'PDB',
                    'SAV', 'SAVE', 'STY', 'SSF', 'USFX', 'USX', 'VRS', 'YET', 'XML', 'ZIP', ) # Must be UPPERCASE and NOT begin with a dot



def isUSFM3File( filename, folder ) -> bool:
    """
    Returns True if the file declares itself as USFM 3 (\\usfm 3) in its first few lines.
    """
    try:
        for line in BibleOrgSysGlobals.peekIntoFile( filename, folder, numLines=4 ):
            if line.lower().startswith('\\usfm 3') or line.lower().startswith('\\usfm3'):
                return True
    except TypeError: pass # If file is empty peekIntoFile returns None
    return False
# end of isUSFM3File


def checkUSFMFolders( checkName:str, BibleClass, wantUSFM3:bool,
                    givenFolderName, strictCheck:bool, autoLoad:bool, autoLoadBooks:bool, discountSSF:bool ):
    """
    Shared by USFMBibleFileCheck (wantUSFM3=True) and USFM2BibleFileCheck (wantUSFM3=False).

    Given a folder, search for USFM Bible files in the folder and in the next level down.
    A folder counts as USFM3 if any book file declares \\usfm 3 near the top,
        otherwise as USFM2.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one Bible is found,
        returns the loaded BibleClass object.

    if discountSSF is set, finding a Paratext 7 project (SSF file plus other PTX7 files)
        prevents a True result (because it should be opened as a PTX7 Bible).
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"{checkName}( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks}, {discountSSF} )" )
    if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
        assert givenFolderName and isinstance( givenFolderName, (str,Path) )
        assert autoLoad in (True,False,) and autoLoadBooks in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"{checkName}: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"{checkName}: Given {givenFolderName!r} path is not a folder" )
        return False

    def folderMatches( folder, searchAbove:bool ) -> bool:
        """ See if there's a Bible of the wanted USFM version in this folder. """
        UFns = USFMFilenames( folder ) # Assuming they have standard Paratext style filenames
        filenameTuples = UFns.getMaximumPossibleFilenameTuples( strictCheck=strictCheck ) # Returns (BBB,filename) 2-tuples
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  {checkName} maximum in {folder}:", len(filenameTuples), filenameTuples )
        if not filenameTuples: return False
        isUSFM3 = any( isUSFM3File( filename, folder ) for _BBB,filename in filenameTuples )
        if isUSFM3 != wantUSFM3: return False
        if discountSSF and UFns.getSSFFilenames( searchAbove=searchAbove ):
            from BibleOrgSys.Formats.PTX7Bible import isPTX7ProjectFolder # Here to avoid circular imports
            if isPTX7ProjectFolder( folder ): # (A lone SSF file isn't enough)
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"{checkName}: Ignoring {folder} because it's a PTX7 project" )
                return False
        return True
    # end of folderMatches

    def loadOrCount( foundProjects:list ):
        """ Return the loaded Bible if exactly one was found and requested, else the count. """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"{checkName} found {len(foundProjects)}: {foundProjects}" )
        if len(foundProjects) == 1 and (autoLoad or autoLoadBooks):
            uB = BibleClass( foundProjects[0] )
            uB.preload()
            if autoLoadBooks: uB.loadBooks() # Load and process the book files
            return uB
        return len(foundProjects)
    # end of loadOrCount

    # See if there's a Bible project here in this given folder
    if folderMatches( givenFolderName, searchAbove=False ):
        return loadOrCount( [givenFolderName] )

    # Look one level down
    foundProjects = []
    for something in sorted( os.listdir( givenFolderName ) ):
        tryFolderName = os.path.join( givenFolderName, something+'/' )
        if not os.path.isdir( tryFolderName ) or something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
            continue
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"{checkName}: {tryFolderName!r} subfolder is unreadable" )
            continue
        if folderMatches( tryFolderName, searchAbove=True ):
            foundProjects.append( tryFolderName )
    if foundProjects:
        return loadOrCount( foundProjects )
    return None
# end of checkUSFMFolders


def USFMBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False, discountSSF:bool=True ) -> 'bool | USFMBible | int | None':
    """
    Given a folder, search for USFM3 Bible files or folders in the folder and in the next level down.
    (Folders without a \\usfm 3 declaration are handled by USFM2BibleFileCheck.)

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one USFM Bible is found,
        returns the loaded USFMBible object.

    if discountSSF is set, finding a SSF file prevents a True result.
    """
    return checkUSFMFolders( 'USFMBibleFileCheck', USFMBible, True,
                    givenFolderName, strictCheck, autoLoad, autoLoadBooks, discountSSF )
# end of USFMBibleFileCheck



def findReplaceText( self, optionsDict, confirmCallback ):
    """
    Search the Bible book files for the given text which is contained in a dictionary of options.
        Find string must be in optionsDict['findText'].
        (We add default options for any missing ones as well as updating the 'findHistoryList'.)
    Then go through and replace.

    "self" in this case is either a USFMBible or a PTX 7 or 8 Bible object.

    The confirmCallback function must be a function that takes
        6 parameters: ref, contextBefore, ourFindText, contextAfter, willBeText, haveUndosFlag
    and returns a single UPPERCASE character
        'N' (no), 'Y' (yes), 'A' (all), or 'S' (stop).

    Note that this function works on actual text files.
        If the text files are loaded into a Bible object,
            after replacing, the Bible object will need to be reloaded.
    If it's called from an edit window, it's essential that all editing changes
        are saved to the file first.

    NOTE: We currently handle undo, by caching all files which need to be saved to disk.
        We might need to make this more efficient, e.g., save under a temp filename.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"findReplaceText( {self}, {optionsDict}, … )" )
    if BibleOrgSysGlobals.debugFlag:
        if DEBUGGING_THIS_MODULE:
            assert 'findText' in optionsDict
            assert 'replaceText' in optionsDict

    optionsList = ( 'parentWindow', 'parentBox', 'givenBible', 'workName',
            'findText', 'replaceText', 'findHistoryList', 'replaceHistoryList', 'wordMode',
            #'caselessFlag', 'ignoreDiacriticsFlag', 'includeIntroFlag', 'includeMainTextFlag',
            #'includeMarkerTextFlag', 'includeExtrasFlag', 'markerList', 'chapterList',
            'contextLength', 'bookList', 'regexFlag', 'currentBCV', 'doBackups', )
    for someKey in optionsDict:
        if someKey not in optionsList:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"findReplaceText warning: unexpected {someKey!r} option = {optionsDict[someKey]!r}" )
            if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

    # Go through all the given options
    if 'workName' not in optionsDict: optionsDict['workName'] = self.abbreviation if self.abbreviation else self.name
    if 'findHistoryList' not in optionsDict: optionsDict['findHistoryList'] = [] # Oldest first
    if 'wordMode' not in optionsDict: optionsDict['wordMode'] = 'Any' # or 'Whole' or 'EndsWord' or 'Begins' or 'EndsLine'
    #if 'caselessFlag' not in optionsDict: optionsDict['caselessFlag'] = True
    #if 'ignoreDiacriticsFlag' not in optionsDict: optionsDict['ignoreDiacriticsFlag'] = False
    #if 'includeIntroFlag' not in optionsDict: optionsDict['includeIntroFlag'] = True
    #if 'includeMainTextFlag' not in optionsDict: optionsDict['includeMainTextFlag'] = True
    #if 'includeMarkerTextFlag' not in optionsDict: optionsDict['includeMarkerTextFlag'] = False
    #if 'includeExtrasFlag' not in optionsDict: optionsDict['includeExtrasFlag'] = False
    if 'contextLength' not in optionsDict: optionsDict['contextLength'] = 60 # each side
    if 'bookList' not in optionsDict: optionsDict['bookList'] = 'ALL' # or BBB or a list
    #if 'chapterList' not in optionsDict: optionsDict['chapterList'] = None
    #if 'markerList' not in optionsDict: optionsDict['markerList'] = None
    if 'doBackups' not in optionsDict: optionsDict['doBackups'] = True
    optionsDict['regexFlag'] = False

    if BibleOrgSysGlobals.debugFlag:
        if optionsDict['chapterList']: assert optionsDict['bookList'] is None or len(optionsDict['bookList']) == 1 \
                            or optionsDict['chapterList'] == [0] # Only combinations that make sense
        assert '\r' not in optionsDict['findText'] and '\n' not in optionsDict['findText']
        assert optionsDict['wordMode'] in ( 'Any', 'Whole', 'Begins', 'EndsWord', 'EndsLine', )
        if optionsDict['wordMode'] != 'Any': assert ' ' not in optionsDict['findText']
        #if optionsDict['markerList']:
            #assert isinstance( markerList, list )
            #assert not optionsDict['includeIntroFlag']
            #assert not optionsDict['includeMainTextFlag']
            #assert not optionsDict['includeMarkerTextFlag']
            #assert not optionsDict['includeExtrasFlag']

    #ourMarkerList = []
    #if optionsDict['markerList']:
        #for marker in optionsDict['markerList']:
            #ourMarkerList.append( usfm_markers_py.to_standard_marker( marker ) )

    resultDict = { 'numFinds':0, 'numReplaces':0, 'searchedBookList':[], 'foundBookList':[], 'replacedBookList':[], 'aborted':False, }

    ourFindText = optionsDict['findText']
    # Save the search history (with the 'regex:' text still prefixed if applicable)
    try: optionsDict['findHistoryList'].remove( ourFindText )
    except ValueError: pass
    optionsDict['findHistoryList'].append( ourFindText ) # Make sure it goes on the end

    ourReplaceText = optionsDict['replaceText']
    try: optionsDict['replaceHistoryList'].remove( ourReplaceText )
    except ValueError: pass
    optionsDict['replaceHistoryList'].append( ourReplaceText ) # Make sure it goes on the end

    if ourFindText.lower().startswith( 'regex:' ):
        resultDict['hadRegexError'] = False
        optionsDict['regexFlag'] = True
        ourFindText = ourFindText[6:]
        compiledFindText = re.compile( ourFindText )
    else:
        replaceLen = len( ourReplaceText )
        #diffLen = replaceLen - searchLen
    #if optionsDict['ignoreDiacriticsFlag']: ourFindText = BibleOrgSysGlobals.removeAccents( ourFindText )
    #if optionsDict['caselessFlag']: ourFindText = ourFindText.lower()
    searchLen = len( ourFindText )
    if BibleOrgSysGlobals.debugFlag: assert searchLen
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Searching for {ourFindText!r} in {len(self)} loaded books" )

    if not self.preloadDone: self.preload()

    # The first entry in the result list is a dictionary containing the parameters
    #   Following entries are SimpleVerseKey objects
    encoding = self.encoding
    if encoding is None: encoding = 'utf-8'

    replaceAllFlag = stopFlag = undoFlag = False
    filesToSave = {}
    if self.maximumPossibleFilenameTuples:
        for BBB,filename in self.maximumPossibleFilenameTuples:
            if optionsDict['bookList'] is None or optionsDict['bookList']=='ALL' or BBB in optionsDict['bookList']:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"findReplaceText: will search book {BBB}" )
                bookFilepath = os.path.join( self.sourceFolder, filename )
                with open( bookFilepath, 'rt', encoding=encoding ) as bookFile:
                    bookText = bookFile.read()
                resultDict['searchedBookList'].append( BBB )

                #C, V = '-1', '0'
                if optionsDict['regexFlag']: # ignores wordMode flag
                    ix = 0
                    while True:
                        match = compiledFindText.search( bookText, ix )
                        if not match: break # none / no more found
                        ix, ixAfter = match.span()
                        regexFoundText = bookText[ix:ixAfter]
                        try: regexReplacementText = compiledFindText.sub( ourReplaceText, regexFoundText, count=1 )
                        except re.error as err:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Search/Replace regex error: {err}" )
                            resultDict['hadRegexError'] = True
                            stopFlag = True; break
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Found regex {ourFindText!r} at {ix:,} in {BBB}" )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Found text was {regexFoundText!r}, replacement will be {regexReplacementText!r}" )
                        resultDict['numFinds'] += 1
                        if BBB not in resultDict['foundBookList']: resultDict['foundBookList'].append( BBB )

                        if optionsDict['contextLength']: # Find the context in the original (fully-cased) string
                            contextBefore = bookText[max(0,ix-optionsDict['contextLength']):ix]
                            contextAfter = bookText[ixAfter:ixAfter+optionsDict['contextLength']]
                        else: contextBefore = contextAfter = None
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  After  {contextBefore!r}" )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Before {contextAfter!r}" )

                        result = None
                        if not replaceAllFlag:
                            ref = BBB
                            willBeText = contextBefore + regexReplacementText + contextAfter
                            result = confirmCallback( ref, contextBefore, regexFoundText, contextAfter, willBeText, resultDict['numReplaces']>0 )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "findReplaceText got", result )
                            assert result in 'YNASU'
                            if result == 'A': replaceAllFlag = True
                            elif result == 'S': stopFlag = True; break
                            elif result == 'U': undoFlag = True; break
                        if replaceAllFlag or result == 'Y':
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  ix={ix:,}, ixAfter={ixAfter:,}, diffLen={diffLen}" )
                            bookText = bookText[:ix] + regexReplacementText + bookText[ixAfter:]
                            ix += len( regexReplacementText ) # Start searching after the replacement
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  ix={ix:,}, ixAfter={ixAfter:,}, now={bookText!r}" )
                            resultDict['numReplaces'] += 1
                            if BBB not in resultDict['replacedBookList']: resultDict['replacedBookList'].append( BBB )
                            filesToSave[BBB] = (bookFilepath,bookText)
                        else: ix += 1 # So don't keep repeating the same find
                else: # not regExp
                    ix = 0
                    while True:
                        ix = bookText.find( ourFindText, ix )
                        if ix == -1: break # none / no more found
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Found {ourFindText!r} at {ix:,} in {BBB}" )
                        resultDict['numFinds'] += 1
                        if BBB not in resultDict['foundBookList']: resultDict['foundBookList'].append( BBB )

                        ixAfter = ix + searchLen
                        if optionsDict['wordMode'] == 'Whole':
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BF", repr(bookText[ix-1]) )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "AF", repr(bookText[ixAfter]) )
                            if ix>0 and bookText[ix-1].isalpha(): ix+=1; continue
                            if ixAfter<len(bookText) and bookText[ixAfter].isalpha(): ix+=1; continue
                        elif optionsDict['wordMode'] == 'Begins':
                            if ix>0 and bookText[ix-1].isalpha(): ix+=1; continue
                        elif optionsDict['wordMode'] == 'EndsWord':
                            if ixAfter<len(bookText) and bookText[ixAfter].isalpha(): ix+=1; continue
                        elif optionsDict['wordMode'] == 'EndsLine':
                            if ixAfter<len(bookText): ix+=1; continue

                        if optionsDict['contextLength']: # Find the context in the original (fully-cased) string
                            contextBefore = bookText[max(0,ix-optionsDict['contextLength']):ix]
                            contextAfter = bookText[ixAfter:ixAfter+optionsDict['contextLength']]
                        else: contextBefore = contextAfter = None
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  After  {contextBefore!r}" )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Before {contextAfter!r}" )

                        result = None
                        if not replaceAllFlag:
                            ref = BBB
                            willBeText = contextBefore + ourReplaceText + contextAfter
                            result = confirmCallback( ref, contextBefore, ourFindText, contextAfter, willBeText, resultDict['numReplaces']>0 )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "findReplaceText got", result )
                            assert result in 'YNASU'
                            if result == 'A': replaceAllFlag = True
                            elif result == 'S': stopFlag = True; break
                            elif result == 'U': undoFlag = True; break
                        if replaceAllFlag or result == 'Y':
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  ix={ix:,}, ixAfter={ixAfter:,}, diffLen={diffLen}" )
                            bookText = bookText[:ix] + ourReplaceText + bookText[ixAfter:]
                            ix += replaceLen # Start searching after the replacement
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  ix={ix:,}, ixAfter={ixAfter:,}, now={bookText!r}" )
                            resultDict['numReplaces'] += 1
                            if BBB not in resultDict['replacedBookList']: resultDict['replacedBookList'].append( BBB )
                            filesToSave[BBB] = (bookFilepath,bookText)
                        else: ix += 1 # So don't keep repeating the same find

            if stopFlag:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Search/Replace was aborted in {BBB} after {resultDict['numReplaces']} replaces." )
                resultDict['aborted'] = True
                break
            if undoFlag:
                if resultDict['numReplaces']>0:
                      if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                          vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Search/Replace was aborted in {BBB} for undo in {len(resultDict['replacedBookList'])} books." )
                elif BibleOrgSysGlobals.verbosityLevel > 2:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Search/Replace was aborted (by undo) in {BBB}." )
                filesToSave = {}
                resultDict['replacedBookList'] = []
                resultDict['numReplaces'] = 0
                resultDict['aborted'] = True
                break

    else:
        logging.critical( f"No book files to search/replace in {self.sourceFolder}!" )

    for BBB,(filepath,fileText) in filesToSave.items():
        if optionsDict['doBackups']:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Making backup copy of {BBB} file: {filepath}…" )
            BibleOrgSysGlobals.backupAnyExistingFile( filepath, numBackups=5 )
        if BibleOrgSysGlobals.verbosityLevel > 2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Writing {len(fileText):,} bytes for {BBB} to {filepath}…" )
        elif BibleOrgSysGlobals.verbosityLevel > 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Saving {filepath} with {encoding} encoding" )
        with open( filepath, 'wt', encoding=encoding, newline='\r\n' ) as bookFile:
            bookFile.write( fileText )
        self.bookNeedsReloading[BBB] = True

    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"findReplaceText: returning {resultDict['numReplaces']}/{resultDict['numFinds']}  {len(resultDict['replacedBookList'])}/{len(resultDict['foundBookList'])}/{len(resultDict['searchedBookList'])} books  {optionsDict}" )
    return optionsDict, resultDict
# end of findReplaceText



class USFMBible( Bible ):
    """
    Class to load and manipulate USFM Bibles.

    Subclasses (e.g., USFM2Bible) can override bookClass.
    """
    bookClass = USFMBibleBook # The class used to load each book

    def __init__( self, sourceFolder, givenName:str|None=None, givenAbbreviation:str|None=None, encoding:str|None=None, *, versification=None ) -> None:
        """
        Create the internal USFM Bible object.

        Note that sourceFolder can be None if we don't know that yet.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USFMBible.__init__( '{sourceFolder}', gN='{givenName}', gA='{givenAbbreviation}', e='{encoding}' )" )
        self.doExtraChecking = DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag
        assert givenName != 'utf-8'
        assert givenAbbreviation != 'utf-8'

         # Setup and initialise the base class first
        super().__init__(versification=versification)
        self.objectNameString = 'USFM Bible object'
        self.objectTypeString = 'USFM'

        # Now we can set our object variables
        self.sourceFolder, self.givenName, self.abbreviation, self.encoding = sourceFolder, givenName, givenAbbreviation, encoding
        if self.givenName and not self.name:
            self.name = self.givenName
    # end of USFMBible.__init_


    def preload( self ) -> None:
        """
        Tries to determine USFM filename pattern.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"preload() from {self.sourceFolder}" )
        if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
            assert not self.preloadDone
            assert self.sourceFolder is not None

        # Do a preliminary check on the contents of our folder
        foundFiles, foundFolders = [], []
        for something in os.listdir( self.sourceFolder ):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(something) )
            somepath = os.path.join( self.sourceFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )
            else: logging.error( f"preload: Not sure what {self.sourceFolder!r} is in {somepath}!" )
        if foundFolders:
            unexpectedFolders = []
            for folderName in foundFolders:
                if folderName.startswith( 'Interlinear_'): continue
                if folderName in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                    continue
                unexpectedFolders.append( folderName )
            if unexpectedFolders:
                logging.info( f"USFM preload: Surprised to see subfolders in {unexpectedFolders!r}: {self.sourceFolder}" )
        if not foundFiles:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"preload: Couldn't find any files in {self.sourceFolder!r}" )
            raise FileNotFoundError # No use continuing

        self.USFMFilenamesObject = USFMFilenames( self.sourceFolder )
        self._loadVersificationProjectMetadata()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "USFMFilenamesObject", self.USFMFilenamesObject )

        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        # Save all the information from Door43 so that it's still there after the Bible is saved
        #   (but we don't use applySuppliedMetadata() because that would change the names)
        if (manifest := loadManifest( self.sourceFolder )): self.suppliedMetadata['uW'] = { 'Manifest':manifest }
        #if self.ssfFilepath is None: # it might have been loaded first
            ## Attempt to load the SSF file
            ##self.suppliedMetadata, self.settingsDict = {}, {}
            #ssfFilepathList = self.USFMFilenamesObject.getSSFFilenames( searchAbove=True, auto=True )
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "ssfFilepathList", ssfFilepathList )
            #if len(ssfFilepathList) > 1:
                #logging.error( f"preload: Found multiple possible SSF files -- using first one: {ssfFilepathList}" )
            #if len(ssfFilepathList) >= 1: # Seems we found the right one
                #from BibleOrgSys.Formats.PTX7Bible import loadPTX7ProjectData
                #PTXSettingsDict = loadPTX7ProjectData( self, ssfFilepathList[0] )
                #if PTXSettingsDict:
                    #if self.suppliedMetadata is None: self.suppliedMetadata = {}
                    #if 'PTX7' not in self.suppliedMetadata: self.suppliedMetadata['PTX7'] = {}
                    #self.suppliedMetadata['PTX7']['SSF'] = PTXSettingsDict
                    #self.applySuppliedMetadata( 'SSF' ) # Copy some to BibleObject.settingsDict

        # Find the filenames of all our books
        self.maximumPossibleFilenameTuples = self.USFMFilenamesObject.getMaximumPossibleFilenameTuples() # Returns (BBB,filename) 2-tuples
        self.possibleFilenameDict = {}
        for BBB, filename in self.maximumPossibleFilenameTuples:
            self.availableBBBs.add( BBB )
            self.possibleFilenameDict[BBB] = filename
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"possibleFilenameDict ({len(self.possibleFilenameDict)}): {self.possibleFilenameDict}" )

        self.preloadDone = True
    # end of USFMBible.preload


    def loadBook( self, BBB:BookCode, filename=None ) -> None:
        """
        Load the requested book into self.books if it's not already loaded.

        NOTE: You should ensure that preload() has been called first.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USFMBible.loadBook( {BBB}, {filename} )" )
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, DEBUGGING_THIS_MODULE, f"USFMBible.loadBook( {BBB}, {filename} )", id(self) )
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 2:
            assert self.preloadDone

        if BBB not in self.bookNeedsReloading or not self.bookNeedsReloading[BBB]:
            if BBB in self.books:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                    dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} is already loaded -- returning" )
                return # Already loaded
            if BBB in self.triedLoadingBook:
                logging.warning( f"We had already tried loading USFM {BBB} for {self.name}" )
                return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True

        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  USFMBible: Loading {BBB} from {self.name} from {self.sourceFolder}…" )
        try:
            if filename is None and BBB in self.possibleFilenameDict:
                filename = self.possibleFilenameDict[BBB]
        except AttributeError as e:
            logging.critical( "Was a preload() done on this USFMBible?" )
            raise e
        if filename is None: raise FileNotFoundError( f"USFMBible.loadBook: Unable to find file for {BBB}" )

        UBB = self.bookClass( self, BBB )
        UBB.load( filename, self.sourceFolder, self.encoding )
        if UBB._rawLines:
            UBB.validateMarkers() # Usually activates InternalBibleBook.processLines()
            self.stashBook( UBB )
        else: logging.info( f"USFM book {BBB} was completely blank" )
        self.bookNeedsReloading[BBB] = False
    # end of USFMBible.loadBook


    def _loadBookMP( self, BBB_Filename_duple ) -> USFMBibleBook|None:
        """
        Multiprocessing version!
        Load the requested book if it's not already loaded (but doesn't save it as that is not safe for multiprocessing)

        Parameter is a 2-tuple containing BBB and the filename.
        Note that self here might not be the original USFMBibleBook class instance!

        Returns the book info.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USFMBible._loadBookMP( {BBB_Filename_duple} )" )
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"USFMBible._loadBookMP( {BBB_Filename_duple} )", id(self) )

        BBB, filename = BBB_Filename_duple
        if BBB in self.books:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} is already loaded -- returning" )
            return self.books[BBB] # Already loaded
        #if BBB in self.triedLoadingBook:
            #logging.warning( f"We had already tried loading USFM {BBB} for {self.name}" )
            #return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True
        self.bookNeedsReloading[BBB] = False
        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '  ' + f"Loading {BBB} from {self.name} from {self.sourceFolder}…" )
        UBB = self.bookClass( self, BBB ) # Ensure that we point back to the original instance
        UBB.load( self.possibleFilenameDict[BBB], self.sourceFolder, self.encoding )
        if not UBB._rawLines: # Same as loadBook() -- don't try to process an empty book
            logging.info( f"USFM book {BBB} was completely blank" )
            return None
        UBB.validateMarkers() # Usually activates InternalBibleBook.processLines()
        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Finishing loading USFM book {BBB}." )
        return UBB
    # end of USFMBible._loadBookMP


    def loadBooks( self ) -> None:
        """
        Load all the Bible books.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"Loading {self.getAName()} from {self.sourceFolder}" )

        if not self.preloadDone: self.preload()

        if self.maximumPossibleFilenameTuples:
            if BibleOrgSysGlobals.maxProcesses > 1 \
            and len(self.maximumPossibleFilenameTuples) > 1 \
            and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
                # Load all the books as quickly as possible
                numProcesses = min( len(self.maximumPossibleFilenameTuples), BibleOrgSysGlobals.maxProcesses )
                #parameters = [BBB for BBB,filename in self.maximumPossibleFilenameTuples] # Can only pass a single parameter to map
                if BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Loading {len(self.maximumPossibleFilenameTuples)} USFM books using {numProcesses} processes…" )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various books may be interspersed." )
                BibleOrgSysGlobals.alreadyMultiprocessing = True
                with multiprocessing.Pool( processes=numProcesses ) as pool: # start worker processes
                    results = pool.map( self._loadBookMP, self.maximumPossibleFilenameTuples ) # have the pool do our loads
                    assert len(results) == len(self.maximumPossibleFilenameTuples)
                    for bBook in results:
                        if bBook is None: continue # Book was completely blank
                        #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Stashing {bBook.BBB} {id(bBook)} with {id(bBook.containerBibleObject)}" )
                        bBook.containerBibleObject = self # Because the pickling and unpickling messes this up
                        self.stashBook( bBook ) # Saves them in the correct order
                BibleOrgSysGlobals.alreadyMultiprocessing = False
            else: # Just single threaded
                # Load the books one by one -- assuming that they have regular Paratext style filenames
                for BBB,filename in self.maximumPossibleFilenameTuples:
                    #if BibleOrgSysGlobals.verbosityLevel>1 or BibleOrgSysGlobals.debugFlag:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  USFMBible: Loading {BBB} from {self.name} from {self.sourceFolder}…" )
                    #loadedBook = self.loadBook( BBB, filename ) # also saves it
                    self.loadBook( BBB, filename ) # also saves it
        else:
            logging.critical( "USFMBible: " + f"No books to load in folder '{self.sourceFolder}'!" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.getBookList() )
        usedFilenames = [filename for _BBB,filename in self.maximumPossibleFilenameTuples]
        if self.suppliedMetadata and 'uW' in self.suppliedMetadata: usedFilenames.append( MANIFEST_FILENAME )
        self.countUnusedFiles( usedFilenames )
        self.doPostLoadProcessing()
    # end of USFMBible.loadBooks

    def load( self ) -> None:
        self.loadBooks()
# end of class USFMBible



def createUSFM3Files( BibleObject, outputFolderpath:Path, removeVerseBridges:bool=False ) -> bool:
    """
    Adjust the pseudo USFM and write the USFM3 files.

    NOTE: We use utf-8 encoding and Windows \r\n line endings for writing USFM files.

    Called by BibleWriter.toUSFM3 (which does the set-up).
    """
    includeEmptyVersesFlag = True

    #if not controlDict: controlDict = {}; ControlFiles.readControlFile( 'ControlFiles', "To_XXX_controls.txt", controlDict )
    #assert controlDict and isinstance( controlDict, dict )

    # ignoredMarkers = set()
    addedUSFMversionField = False

    # Adjust the extracted outputs
    for BBB,bookObject in BibleObject.books.items():
        internalBibleBookData = bookObject._processedLines
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\ninternalBibleBookData", internalBibleBookData[:50] ); assert False, "We want to stop here"
        USFMAbbreviation = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB )
        USFMNumber = bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )

        if includeEmptyVersesFlag:
            try:
                verseList = BibleObject.genericBOS.getNumVersesList( BBB )
                numC, numV = len(verseList), verseList[0]
            except KeyError:
                if BibleObject.doExtraChecking:
                    assert BBB in ('FRT','BAK','GLS','XXA','XXB','XXC','XXD','XXE','XXF')
                numC = numV = 0

        bookUSFM = ''
        # Prepend any important missing (header/title) fields
        if internalBibleBookData.contains( 'id', 1 ) is None:
            bookUSFM += f'\\id {USFMAbbreviation.upper()} — BibleOrgSys USFM3 export v{BW_PROGRAM_VERSION}'
            bookUSFM += '\n\\usfm 3.0'
            addedUSFMversionField = True
            if internalBibleBookData.contains( 'h', 8 ) is None:
                try:
                    h = BibleObject.suppliedMetadata['File'][BBB+'ShortName']
                    if h: bookUSFM += f'\n\\h {h}'
                except (KeyError,TypeError): pass # ok, we've got nothing to add
            if internalBibleBookData.contains( 'mt1', 12 ) is None:
                try:
                    mt = BibleObject.suppliedMetadata['File'][BBB+'LongName']
                    if mt: bookUSFM += f'\n\\mt1 {mt}'
                except (KeyError,TypeError): pass # ok, we've got nothing to add
        inField = None
        vBridgeStartInt = vBridgeEndInt = None # For printing missing (bridged) verse numbers
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Adjusting USFM3 output…" )
        alignedTexts = getAlignedTexts( bookObject, 'toUSFM3' )
        for lineIndex,processedBibleEntry in enumerate( internalBibleBookData ):
            pseudoMarker, fullText = processedBibleEntry.getMarker(), alignedTexts.get( lineIndex ) or processedBibleEntry.getFullText()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, pseudoMarker, repr(fullText) )
            #if (not bookUSFM) and pseudoMarker!='id': # We need to create an initial id line
                #bookUSFM += f'\\id {USFMAbbreviation.upper()} — BibleOrgSys USFM3 export v{BW_PROGRAM_VERSION}'
            if '¬' in pseudoMarker or pseudoMarker in BOS_CUSTOM_NESTING_MARKERS or pseudoMarker=='v=' \
            or (pseudoMarker=='iot' and processedBibleEntry.isAdded()):
                continue # Just ignore added markers — not needed here
            if pseudoMarker in ('c#','vp#',):
                # ignoredMarkers.add( pseudoMarker )
                continue
            if pseudoMarker == 'usfm': # It was already in the file
                addedUSFMversionField = True # Well, actually it will be added further down!
            if pseudoMarker not in ('id','usfm') and not addedUSFMversionField:
                bookUSFM += '\n\\usfm 3.0'
                addedUSFMversionField = True

            #fullText = cleanText # (temp)
            #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"toUSFM: pseudoMarker = {pseudoMarker!r} fullText = {fullText!r}" )
            if removeVerseBridges and pseudoMarker in ('v','c',):
                if vBridgeStartInt and vBridgeEndInt:
                    for vNum in range( vBridgeStartInt+1, vBridgeEndInt+1 ): # Fill in missing verse numbers
                        bookUSFM += f'\n\\v {vNum}'
                vBridgeStartInt = vBridgeEndInt = None

            if pseudoMarker in ('v','f','fr','x','xo',): # These fields should always end with a space but the processing will have removed them
                #if BibleObject.doExtraChecking: assert fullText
                if pseudoMarker=='v' and removeVerseBridges:
                    vString = fullText
                    for bridgeChar in ('-', '–', '—'): # hyphen, endash, emdash
                        ix = vString.find( bridgeChar )
                        if ix != -1:
                            fullText = vString[:ix] # Remove verse bridges
                            vEnd = vString[ix+1:]
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, repr(fullText), repr(vEnd) )
                            try: vBridgeStartInt, vBridgeEndInt = int( fullText ), int( vEnd )
                            except ValueError:
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSFM3: bridge doesn't seem to be integers in {BBB} {vString!r}" )
                                vBridgeStartInt = vBridgeEndInt = None # One of them isn't an integer
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' ', BBB, repr(vBridgeStartInt), repr(vBridgeEndInt) )
                            break
                if fullText and fullText[-1]!=' ': fullText += ' ' # Append a space since it didn't have one
            elif pseudoMarker[-1]=='~' or usfm_markers_py.is_newline_marker(pseudoMarker): # Have a continuation field
                if inField is not None:
                    bookUSFM += f'\\{inField}*' # Do a close marker for footnotes and cross-references
                    inField = None

            if pseudoMarker[-1] == '~':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"psMarker ends with squiggle: {pseudoMarker!r}={fullText!r}" )
                if BibleObject.doExtraChecking: assert pseudoMarker[:-1] in ('v','p','c')
                bookUSFM += (' ' if bookUSFM and bookUSFM[-1]!=' ' else '') + fullText
            else: # not a continuation marker
                adjValue = fullText
                #if pseudoMarker in ('it','bk','ca','nd',): # Character markers to be closed — had to remove ft and xt from this list for complex footnotes with f fr fq ft fq ft f*
                if pseudoMarker in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # Character markers to be closed
                    #if (bookUSFM[-2]=='\\' or bookUSFM[-3]=='\\') and bookUSFM[-1]!=' ':
                    if bookUSFM[-1] != ' ':
                        bookUSFM += ' ' # Separate markers by a space e.g., \p\bk Revelation
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSFM3: Added space to {bookUSFM[-2]!r} before {pseudoMarker!r}" )
                    adjValue += f'\\{pseudoMarker}*' # Do a close marker
                elif pseudoMarker in ('f','x',): inField = pseudoMarker # Remember these so we can close them later
                elif pseudoMarker in ('fr','fq','ft','xo',): bookUSFM += ' ' # These go on the same line just separated by spaces and don't get closed
                elif bookUSFM: bookUSFM += '\n' # paragraph markers go on a new line
                outputMarker = getSourceMarker( processedBibleEntry ) # e.g., s that was processed as s1
                if not fullText: bookUSFM += f'\\{outputMarker}'
                else: bookUSFM += f'\\{outputMarker} {adjValue}'
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, pseudoMarker, bookUSFM[-200:] )

        # Adjust the bookUSFM output
        bookUSFM = noisyRegExDeleteAll( bookUSFM, '\\\\str .+?\\\\str\\*' )
        if BibleObject.doExtraChecking:
            assert '\\str' not in bookUSFM
            assert '&quot;' not in bookUSFM
            assert '&amp;' not in bookUSFM
            assert '&lt;' not in bookUSFM and '&gt;' not in bookUSFM

        # Write the bookUSFM output
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nUSFM", bookUSFM[:3000] )
        filename = f"{USFMNumber or ''}{USFMAbbreviation.upper()}BibleWriter.usfm" # This seems to be the undocumented standard filename format even though it's so ugly with digits running into each other, e.g., 102SA…
        #if not os.path.exists( USFMOutputFolder ): os.makedirs( USFMOutputFolder )
        filepath = os.path.join( outputFolderpath, BibleOrgSysGlobals.makeSafeFilename( filename ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f'  toUSFM3: Writing {filepath!r}…' )
        with open( filepath, 'wt', newline='\r\n', encoding='utf-8' ) as myFile: # Use Windows newline endings for bookUSFM
            myFile.write( bookUSFM )

    # if ignoredMarkers:
    #     logger.info( f"toUSFM: Ignored markers were {ignoredMarkers}" )
    #     vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored toUSFM3 markers were {ignoredMarkers}" )

    # Now create a zipped collection
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping USFM3 files…" )
    zf = zipfile.ZipFile( os.path.join( outputFolderpath, 'AllUSFM3Files.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
    for filename in os.listdir( outputFolderpath ):
        if filename.endswith( '.usfm' ):
            filepath = os.path.join( outputFolderpath, filename )
            zf.write( filepath, filename ) # Save in the archive without the path
    zf.close()
    # Now create the gzipped file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  GZipping USFM3 files…" )
    tar = tarfile.open( os.path.join( outputFolderpath, 'AllUSFM3Files.gzip' ), 'w:gz' )
    for filename in os.listdir( outputFolderpath ):
        if filename.endswith( '.usfm' ):
            filepath = os.path.join( outputFolderpath, filename )
            tar.add( filepath, arcname=filename, recursive=False )
    tar.close()
    # Now create the bz2 file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  BZipping USFM3 files…" )
    tar = tarfile.open( os.path.join( outputFolderpath, 'AllUSFM3Files.bz2' ), 'w:bz2' )
    for filename in os.listdir( outputFolderpath ):
        if filename.endswith( '.usfm' ):
            filepath = os.path.join( outputFolderpath, filename )
            tar.add( filepath, arcname=filename, recursive=False )
    tar.close()

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toUSFM3 finished successfully." )
    return True
# end of USFMBible.createUSFM3Files


def briefDemo() -> None:
    """
    Demonstrate reading and checking some Bible databases.
    """
    import random

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 0: # demo the file checking code -- first with the whole folder and then with only one folder
        for j,testFolder in enumerate( (
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest2/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest3/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMErrorProject/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX7Test/' ),
                            BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Export/' ),
                            BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Reexport/' ),
                            BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM3_Export/' ),
                            BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM3_Reexport/' ),
                            'MadeUpFolder/',
                            ) ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nUSFM A{j+1} testfolder is: {testFolder}" )
            result1 = USFMBibleFileCheck( testFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "USFM TestAa", result1 )
            result2 = USFMBibleFileCheck( testFolder, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "USFM TestAb", result2 )
            result3 = USFMBibleFileCheck( testFolder, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "USFM TestAc", result3 )
            if isinstance( result3, Bible ):
                if BibleOrgSysGlobals.strictCheckingFlag:
                    result3.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, result3.books['GEN']._processedLines[0:40] )
                    UsfmBErrors = result3.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    result3.pickle()
                    ##result3.toDrupalBible()
                    result3.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )

    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # Load and process some of our test versions
        name, encoding, testFolder = random.choice( (
                        ('ULT', 'utf-8', BiblesFolderpath.joinpath( 'English translations/unfoldingWordVersions/en_ult/' ) ),
                        # ('UST', 'utf-8', BiblesFolderpath.joinpath( 'English translations/unfoldingWordVersions/en_ust/' ) ),
                        #('ULT', 'utf-8', BibleOrgSysGlobals.DEFAULT_WRITEABLE_DOWNLOADED_RESOURCES_FOLDERPATH.joinpath( 'Door43ContentServiceOnline/unfoldingWord--en_ult/en_ult/' ) ),
                        #('UST', 'utf-8', BibleOrgSysGlobals.DEFAULT_WRITEABLE_DOWNLOADED_RESOURCES_FOLDERPATH.joinpath( 'Door43ContentServiceOnline/unfoldingWord--en_ust/en_ust/' ) ),
                        #("Matigsalug", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/') ),
                        #("Matigsalug", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest2/') ),
                        #("Matigsalug", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest3/') ),
                        #("USFM2", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/') ),
                        #("USFM3", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/') ),
                        #("UEP", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMErrorProject/') ),
                        #("Exported2", 'utf-8', BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Export/') ),
                        #("Exported3", 'utf-8', BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM3_Export/') ),
                        ) )
        if os.access( testFolder, os.R_OK ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nUSFM B/" )
            UsfmB = USFMBible( testFolder, name, encoding=encoding )
            UsfmB.abbreviation = name
            if name in ('UHB','UGNT','ULT','UST'): UsfmB.uWencoded = True
            UsfmB.load()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen assumed book name:", repr( UsfmB.getAssumedBookName( 'GEN' ) ) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen long TOC book name:", repr( UsfmB.getLongTOCName( 'GEN' ) ) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen short TOC book name:", repr( UsfmB.getShortTOCName( 'GEN' ) ) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen book abbreviation:", repr( UsfmB.getBooknameAbbreviation( 'GEN' ) ) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB )
            if BibleOrgSysGlobals.strictCheckingFlag:
                UsfmB.check()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
                UsfmBErrors = UsfmB.getCheckResults()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
            if BibleOrgSysGlobals.commandLineArguments.export:
                UsfmB.pickle()
                ##UsfmB.toDrupalBible()
                UsfmB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                newObj = BibleOrgSysGlobals.unpickleObject( BibleOrgSysGlobals.makeSafeFilename(name) + '.pickle', os.path.join( "BOSOutputFiles/", "BOS_Bible_Object_Pickle/" ) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "newObj is", newObj )
            if 0: # Not for briefDemo()
                from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey
                from bible_organisational_system import InternalBibleEntry
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, "Displaying text from some given references…" )
                for BBB,C,V in ( ('MAT','1','1'),('MAT','1','2'),('MAT','1','3'),('MAT','1','4'),('MAT','1','5'),('MAT','1','6'),('MAT','1','7'),('MAT','1','8') ):
                    svk = SimpleVerseKey( BBB, C, V )
                    shortText = svk.getShortText()
                    verseDataList = UsfmB.getVerseDataList( svk )
                    if BibleOrgSysGlobals.verbosityLevel > 0:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{shortText}\n{verseDataList}" )
                    if verseDataList is None: continue
                    for verseDataEntry in verseDataList:
                        # This loop is used for several types of data
                        assert isinstance( verseDataEntry, InternalBibleEntry )
                        marker, cleanText, extras = verseDataEntry.getMarker(), verseDataEntry.getCleanText(), verseDataEntry.getExtras()
                        adjustedText, original_text = verseDataEntry.getAdjustedText(), verseDataEntry.getOriginalText()
                        fullText = verseDataEntry.getFullText()
                        if BibleOrgSysGlobals.verbosityLevel > 0:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"marker={marker} cleanText={cleanText!r}{f' extras={extras}' if extras else ''}" )
                            if adjustedText and adjustedText!=cleanText:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' '*(len(marker)+4), f"adjustedText={adjustedText!r}" )
                            if fullText and fullText!=cleanText:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' '*(len(marker)+4), f"fullText={fullText!r}" )
                            if original_text and original_text!=cleanText:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' '*(len(marker)+4), f"original_text={original_text!r}" )
        else:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testFolder}' is not readable on this computer." )


    if 0: # Test a whole folder full of folders of USFM Bibles
        testBaseFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/' )

        def findInfo( somepath ):
            """ Find out info about the project from the included copyright.htm file """
            cFilepath = os.path.join( somepath, "copyright.htm" )
            if not os.path.exists( cFilepath ): return
            with open( cFilepath ) as myFile: # Automatically closes the file when done
                lastLine, lineCount = None, 0
                title, nameDict = None, {}
                for line in myFile:
                    lineCount += 1
                    if lineCount==1:
                        if line[0]==BibleOrgSysGlobals.BOM:
                            logging.info( f'USFMBible.findInfo1: Detected Unicode Byte Order Marker (BOM) in {"copyright.htm"}' )
                            line = line[1:] # Remove the UTF-16 Unicode Byte Order Marker (BOM)
                        elif line[:3] == 'ï»¿': # 0xEF,0xBB,0xBF
                            logging.info( f'USFMBible.findInfo2: Detected Unicode Byte Order Marker (BOM) in {"copyright.htm"}' )
                            line = line[3:] # Remove the UTF-8 Unicode Byte Order Marker (BOM)
                    if line and line[-1]=='\n': line = line[:-1] # Removing trailing newline character
                    if not line: continue # Just discard blank lines
                    lastLine = line
                    if line.startswith("<title>"): title = line.replace("<title>","").replace("</title>","").strip()
                    if line.startswith('<option value="'):
                        adjLine = line.replace('<option value="','').replace('</option>','')
                        USFM_BBB, name = adjLine[:3], adjLine[11:]
                        BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFM_BBB )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, USFM_BBB, BBB, name )
                        nameDict[BBB] = name
            return title, nameDict
        # end of findInfo


        count = totalBooks = 0
        if os.access( testBaseFolder, os.R_OK ): # check that we can read the test data
            for something in sorted( os.listdir( testBaseFolder ) ):
                somepath = os.path.join( testBaseFolder, something )
                if os.path.isfile( somepath ): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Ignoring file {something!r} in {testBaseFolder!r}" )
                elif os.path.isdir( somepath ): # Let's assume that it's a folder containing a USFM (partial) Bible
                    #if not something.startswith( 'ssx' ): continue # This line is used for debugging only specific modules
                    count += 1
                    title = None
                    findInfoResult = findInfo( somepath )
                    if findInfoResult: title, bookNameDict = findInfoResult
                    if title is None: title = something[:-5] if something.endswith("_usfm") else something
                    name, encoding, testFolder = title, 'utf-8', somepath
                    if os.access( testFolder, os.R_OK ):
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nUSFM C{count}/" )
                        UsfmB = USFMBible( testFolder, name, encoding=encoding )
                        UsfmB.load()
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB )
                        if BibleOrgSysGlobals.strictCheckingFlag:
                            UsfmB.check()
                            UsfmBErrors = UsfmB.getCheckResults()
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmBErrors )
                        if BibleOrgSysGlobals.commandLineArguments.export:
                            UsfmB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                    else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testFolder}' is not readable on this computer." )
            if count: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{count} total USFM (partial) Bibles processed." )
            if totalBooks: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{totalBooks} total books ({round(totalBooks/count)} average per folder)" )
        else:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testBaseFolder}' is not readable on this computer." )
#end of USFMBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 0: # demo the file checking code -- first with the whole folder and then with only one folder
        for j,testFolder in enumerate( (
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest2/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest3/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMErrorProject/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX7Test/' ),
                            BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Export/' ),
                            BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Reexport/' ),
                            BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM3_Export/' ),
                            BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM3_Reexport/' ),
                            'MadeUpFolder/',
                            ) ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nUSFM A{j+1} testfolder is: {testFolder}" )
            result1 = USFMBibleFileCheck( testFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "USFM TestAa", result1 )
            result2 = USFMBibleFileCheck( testFolder, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "USFM TestAb", result2 )
            result3 = USFMBibleFileCheck( testFolder, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "USFM TestAc", result3 )
            if isinstance( result3, Bible ):
                if BibleOrgSysGlobals.strictCheckingFlag:
                    result3.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, result3.books['GEN']._processedLines[0:40] )
                    UsfmBErrors = result3.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    result3.pickle()
                    ##result3.toDrupalBible()
                    result3.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )

    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # Load and process some of our test versions
        for j,(name, encoding, testFolder) in enumerate( (
                        ('ULT', 'utf-8', BiblesFolderpath.joinpath( 'English translations/unfoldingWordVersions/en_ult/' ) ),
                        ('UST', 'utf-8', BiblesFolderpath.joinpath( 'English translations/unfoldingWordVersions/en_ust/' ) ),
                        #('ULT', 'utf-8', BibleOrgSysGlobals.DEFAULT_WRITEABLE_DOWNLOADED_RESOURCES_FOLDERPATH.joinpath( 'Door43ContentServiceOnline/unfoldingWord--en_ult/en_ult/' ) ),
                        #('UST', 'utf-8', BibleOrgSysGlobals.DEFAULT_WRITEABLE_DOWNLOADED_RESOURCES_FOLDERPATH.joinpath( 'Door43ContentServiceOnline/unfoldingWord--en_ust/en_ust/' ) ),
                        #("Matigsalug", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/') ),
                        #("Matigsalug", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest2/') ),
                        #("Matigsalug", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest3/') ),
                        #("USFM2", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/') ),
                        #("USFM3", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/') ),
                        #("UEP", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMErrorProject/') ),
                        #("Exported2", 'utf-8', BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Export/') ),
                        #("Exported3", 'utf-8', BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM3_Export/') ),
                        ) ):
            if os.access( testFolder, os.R_OK ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nUSFM B{j+1}/" )
                UsfmB = USFMBible( testFolder, name, encoding=encoding )
                UsfmB.abbreviation = name
                if name in ('ULT','UST'): UsfmB.uWencoded = True
                UsfmB.load()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen assumed book name:", repr( UsfmB.getAssumedBookName( 'GEN' ) ) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen long TOC book name:", repr( UsfmB.getLongTOCName( 'GEN' ) ) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen short TOC book name:", repr( UsfmB.getShortTOCName( 'GEN' ) ) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen book abbreviation:", repr( UsfmB.getBooknameAbbreviation( 'GEN' ) ) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB )
                if BibleOrgSysGlobals.strictCheckingFlag:
                    UsfmB.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
                    UsfmBErrors = UsfmB.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    UsfmB.pickle()
                    ##UsfmB.toDrupalBible()
                    UsfmB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                    newObj = BibleOrgSysGlobals.unpickleObject( BibleOrgSysGlobals.makeSafeFilename(name) + '.pickle', os.path.join( "BOSOutputFiles/", "BOS_Bible_Object_Pickle/" ) )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "newObj is", newObj )
                if 1:
                    from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey
                    from bible_organisational_system import InternalBibleEntry
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                        vPrint( 'Info', DEBUGGING_THIS_MODULE, "Displaying text from some given references…" )
                    for BBB,C,V in ( ('MAT','1','1'),('MAT','1','2'),('MAT','1','3'),('MAT','1','4'),('MAT','1','5'),('MAT','1','6'),('MAT','1','7'),('MAT','1','8') ):
                        svk = SimpleVerseKey( BBB, C, V )
                        shortText = svk.getShortText()
                        verseDataList = UsfmB.getVerseDataList( svk )
                        if BibleOrgSysGlobals.verbosityLevel > 0:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{shortText}\n{verseDataList}" )
                        if verseDataList is None: continue
                        for verseDataEntry in verseDataList:
                            # This loop is used for several types of data
                            assert isinstance( verseDataEntry, InternalBibleEntry )
                            marker, cleanText, extras = verseDataEntry.getMarker(), verseDataEntry.getCleanText(), verseDataEntry.getExtras()
                            adjustedText, original_text = verseDataEntry.getAdjustedText(), verseDataEntry.getOriginalText()
                            fullText = verseDataEntry.getFullText()
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"marker={marker} cleanText={cleanText!r}{f' extras={extras}' if extras else ''}" )
                            if adjustedText and adjustedText!=cleanText:
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' '*(len(marker)+4), f"adjustedText=({len(adjustedText)}) {adjustedText}" )
                            if fullText and fullText!=cleanText:
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' '*(len(marker)+4), f"fullText=({len(fullText)}) {fullText}" )
                            if original_text and original_text!=cleanText:
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' '*(len(marker)+4), f"original_text=({len(original_text)}) {original_text}" )
            else:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testFolder}' is not readable on this computer." )


    if 0: # Test a whole folder full of folders of USFM Bibles
        testBaseFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/' )

        def findInfo( somepath ):
            """ Find out info about the project from the included copyright.htm file """
            cFilepath = os.path.join( somepath, "copyright.htm" )
            if not os.path.exists( cFilepath ): return
            with open( cFilepath ) as myFile: # Automatically closes the file when done
                lastLine, lineCount = None, 0
                title, nameDict = None, {}
                for line in myFile:
                    lineCount += 1
                    if lineCount==1:
                        if line[0]==BibleOrgSysGlobals.BOM:
                            logging.info( f'USFMBible.findInfo1: Detected Unicode Byte Order Marker (BOM) in {"copyright.htm"}' )
                            line = line[1:] # Remove the UTF-16 Unicode Byte Order Marker (BOM)
                        elif line[:3] == 'ï»¿': # 0xEF,0xBB,0xBF
                            logging.info( f'USFMBible.findInfo2: Detected Unicode Byte Order Marker (BOM) in {"copyright.htm"}' )
                            line = line[3:] # Remove the UTF-8 Unicode Byte Order Marker (BOM)
                    if line and line[-1]=='\n': line = line[:-1] # Removing trailing newline character
                    if not line: continue # Just discard blank lines
                    lastLine = line
                    if line.startswith("<title>"): title = line.replace("<title>","").replace("</title>","").strip()
                    if line.startswith('<option value="'):
                        adjLine = line.replace('<option value="','').replace('</option>','')
                        USFM_BBB, name = adjLine[:3], adjLine[11:]
                        BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFM_BBB )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, USFM_BBB, BBB, name )
                        nameDict[BBB] = name
            return title, nameDict
        # end of findInfo


        count = totalBooks = 0
        if os.access( testBaseFolder, os.R_OK ): # check that we can read the test data
            for something in sorted( os.listdir( testBaseFolder ) ):
                somepath = os.path.join( testBaseFolder, something )
                if os.path.isfile( somepath ): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Ignoring file {something!r} in {testBaseFolder!r}" )
                elif os.path.isdir( somepath ): # Let's assume that it's a folder containing a USFM (partial) Bible
                    #if not something.startswith( 'ssx' ): continue # This line is used for debugging only specific modules
                    count += 1
                    title = None
                    findInfoResult = findInfo( somepath )
                    if findInfoResult: title, bookNameDict = findInfoResult
                    if title is None: title = something[:-5] if something.endswith("_usfm") else something
                    name, encoding, testFolder = title, 'utf-8', somepath
                    if os.access( testFolder, os.R_OK ):
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nUSFM C{count}/" )
                        UsfmB = USFMBible( testFolder, name, encoding=encoding )
                        UsfmB.load()
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB )
                        if BibleOrgSysGlobals.strictCheckingFlag:
                            UsfmB.check()
                            UsfmBErrors = UsfmB.getCheckResults()
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmBErrors )
                        if BibleOrgSysGlobals.commandLineArguments.export:
                            UsfmB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                    else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testFolder}' is not readable on this computer." )
            if count: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{count} total USFM (partial) Bibles processed." )
            if totalBooks: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{totalBooks} total books ({round(totalBooks/count)} average per folder)" )
        else:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testBaseFolder}' is not readable on this computer." )
# end of USFMBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( SHORT_PROGRAM_NAME, PROGRAM_VERSION )
# end of USFMBible.py
