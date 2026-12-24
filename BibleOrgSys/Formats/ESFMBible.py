#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# ESFMBible.py
#
# Module handling compilations of ESFM Bible books
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating complete or partial ESFM Bibles.

See https://GitHub.com/Freely-Given-org/ESFM for more info on ESFM.
        \\id 1JN - Matigsalug Translation v1.0.17
        \\usfm 3.0
        \\ide UTF-8
        \\rem ESFM v0.7 JN1
        \\rem WORKDATA Matigsalug.txt
        \\rem FILEDATA Matigsalug.JN1.txt
        \\rem WORDTABLE Matigsalug.words.tsv
        \\h 1 Huwan
        \\toc1 1 Huwan
        \\toc2 1 Huwan
        \\toc3 1Huw
        \\mt2 Ka an-anayan ne sulat ni
        \\mt1 Huwan

Creates a semantic dictionary with keys:
    'Tag errors': contains a list of 4-tuples (BBB,C,V,errorWord)
    'Missing': contains a dictionary
    'A' 'G' 'L' 'O' 'P' 'Q' entries each containing a dictionary
        where the key is the name (e.g., 'Jonah')
        and the entry is a list of 4-tuples (BBB,C,V,actualWord)

CHANGELOG:
    2023-04-20 Handle word numbers for proper nouns that include a \\sup, e.g., 'Aʸsaias/(Yəshaˊə\\sup yāh\\sup*)'
    2023-08-07 Handle numbers in word regex, e.g. 'feeding 5,000 men'
    2024-03-21 Add code to handle two word tables (OT and NT) from different source folders
    2026-04-12 Allow for an online folder to be used
    2026-05-12 Upgrade to Rust code and PTX7->PTX8
    2026-10-30 Allow for three word tables: OT, DC, and NT
"""
import os
from pathlib import Path
import logging
import multiprocessing
import re
import zipfile
import requests

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint, BOOKLIST_88
from BibleOrgSys.InputOutput.USFMFilenames import USFMFilenames
from BibleOrgSys.Formats.PTX8Bible import loadPTX8ProjectData
from BibleOrgSys.InputOutput.ESFMFile import ESFMFile
from BibleOrgSys.Formats.ESFMBibleBook import ESFMBibleBook, ESFM_SEMANTIC_TAGS
from bible_organisational_system import InternalBibleEntryList, InternalBibleEntry
from BibleOrgSys.Bible import Bible
from BibleOrgSys.Reference.BookCode import BookCode
from BibleOrgSys.BibleWriter import PROGRAM_VERSION as BW_PROGRAM_VERSION
from BibleOrgSys.Internals.InlineMarkup import getSourceMarker
from BibleOrgSys.Internals.InternalBibleBook import BOS_NESTING_MARKERS
import bos_books_codes_py
import usfm_markers_py


LAST_MODIFIED_DATE = '2026-12-25' # by Claude for RJH
SHORT_PROGRAM_NAME = "ESFMBible"
PROGRAM_NAME = "ESFM Bible handler"
PROGRAM_VERSION = '0.80'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False

logger = logging.getLogger( SHORT_PROGRAM_NAME )


FILENAME_ENDINGS_TO_ACCEPT = ('.ESFM',) # Must be UPPERCASE here
ESFM_WORD_NUMBER_REGEX = re.compile( '¦[1-9][0-9]{0,5}(?:\\+[1-9][0-9]{0,5})*' ) # 1..6 digits, optionally '+'-joined (e.g., 'Israelis¦25551+25552' where one word translates several source words) (not actually used in this module)



def ESFMBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | ESFMBible | int | None':
    """
    Given a folder, search for ESFM Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one ESFM Bible is found,
        returns the loaded ESFMBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"ESFMBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
        assert givenFolderName and isinstance( givenFolderName, (str,Path) )
        assert autoLoad in (True,False,) and autoLoadBooks in (True,False)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"ESFMBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"ESFMBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Check that there's a USFM Bible here first
    from BibleOrgSys.Formats.USFMBible import USFMBibleFileCheck
    if not USFMBibleFileCheck( givenFolderName, strictCheck, discountSSF=False ): # no autoloads
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" ESFMBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles = [], []
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS: continue # don't visit these directories
            foundFolders.append( something )
        #elif os.path.isfile( somepath ):
            #somethingUpper = something.upper()
            #somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
            ##ignore = False
            ##for ending in FILENAME_ENDINGS_TO_IGNORE:
                ##if somethingUpper.endswith( ending): ignore=True; break
            ##if ignore: continue
            ##if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
                ##foundFiles.append( something )
            #if somethingUpperExt not in filenameEndingsToAccept: continue
            #if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                #firstLine = BibleOrgSysGlobals.peekIntoFile( something, givenFolderName )
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'E1', repr(firstLine) )
                #if firstLine is None: continue # seems we couldn't decode the file
                #if firstLine and firstLine[0]==BibleOrgSysGlobals.BOM:
                    #logging.info( f"ESFMBibleFileCheck: Detected Unicode Byte Order Marker (BOM) in {something}" )
                    #firstLine = firstLine[1:] # Remove the Unicode Byte Order Marker (BOM)
                #if not firstLine: continue # don't allow a blank first line
                #if firstLine[0] != '\\': continue # Must start with a backslash
            #foundFiles.append( something )

    # See if there's an ESFMBible project here in this given folder
    numFound = 0
    UFns = USFMFilenames( givenFolderName ) # Assuming they have standard Paratext style filenames
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
        dPrint( 'Never', DEBUGGING_THIS_MODULE, UFns )
    filenameTuples = UFns.getMaximumPossibleFilenameTuples( strictCheck=strictCheck ) # Returns (BBB,filename) 2-tuples
    for BBB,fn in filenameTuples.copy(): # Only accept our specific file extensions
        acceptFlag = False
        for fna in FILENAME_ENDINGS_TO_ACCEPT:
            if fn.endswith( fna ): acceptFlag = True
        if not acceptFlag: filenameTuples.remove( (BBB,fn) )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "  Confirmed:", len(filenameTuples), filenameTuples )
    if BibleOrgSysGlobals.verbosityLevel > 1 and filenameTuples: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Found {len(filenameTuples)} ESFM file{'' if len(filenameTuples)==1 else 's'}." )
    if filenameTuples:
        SSFs = UFns.getSSFFilenames()
        if SSFs:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Got ESFM SSFs: ({len(SSFs)}) {SSFs}" )
            ssfFilepath = os.path.join( givenFolderName, SSFs[0] )
        numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "ESFMBibleFileCheck got", numFound, givenFolderName )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            eB = ESFMBible( givenFolderName )
            if autoLoadBooks: eB.load() # Load and process the file
            return eB
        return numFound

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"ESFMBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        #dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    ESFMBibleFileCheck: Looking for files in {tryFolderName}" )
        #foundSubfolders, foundSubfiles = [], []
        #for something in os.listdir( tryFolderName ):
            #somepath = os.path.join( givenFolderName, thisFolderName, something )
            #if os.path.isdir( somepath ): foundSubfolders.append( something )
            #elif os.path.isfile( somepath ):
                #somethingUpper = something.upper()
                #somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                ##ignore = False
                ##for ending in FILENAME_ENDINGS_TO_IGNORE:
                    ##if somethingUpper.endswith( ending): ignore=True; break
                ##if ignore: continue
                ##if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
                    ##foundSubfiles.append( something )
                #if somethingUpperExt not in filenameEndingsToAccept: continue
                #if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                    #firstLine = BibleOrgSysGlobals.peekIntoFile( something, tryFolderName )
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'E2', repr(firstLine) )
                    #if firstLine is None: continue # seems we couldn't decode the file
                    #if firstLine and firstLine[0]==BibleOrgSysGlobals.BOM:
                        #logging.info( f"ESFMBibleFileCheck: Detected Unicode Byte Order Marker (BOM) in {something}" )
                        #firstLine = firstLine[1:] # Remove the Unicode Byte Order Marker (BOM)
                    #if not firstLine: continue # don't allow a blank first line
                    #if firstLine[0] != '\\': continue # Must start with a backslash
                #foundSubfiles.append( something )

        # See if there's an ESFM Bible here in this folder
        UFns = USFMFilenames( tryFolderName ) # Assuming they have standard Paratext style filenames
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
            dPrint( 'Never', DEBUGGING_THIS_MODULE, UFns )
        filenameTuples = UFns.getMaximumPossibleFilenameTuples( strictCheck=strictCheck ) # Returns (BBB,filename) 2-tuples
        for BBB,fn in filenameTuples.copy(): # Only accept our specific file extensions
            acceptFlag = False
            for fna in FILENAME_ENDINGS_TO_ACCEPT:
                if fn.endswith( fna ): acceptFlag = True
            if not acceptFlag: filenameTuples.remove( (BBB,fn) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "  Confirmed:", len(filenameTuples), filenameTuples )
        if BibleOrgSysGlobals.verbosityLevel > 2 and filenameTuples: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Found {len(filenameTuples)} ESFM files: {filenameTuples}" )
        elif BibleOrgSysGlobals.verbosityLevel > 1 and filenameTuples: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Found {len(filenameTuples)} ESFM file{'' if len(filenameTuples)==1 else 's'}" )
        if filenameTuples:
            SSFs = UFns.getSSFFilenames( searchAbove=True )
            if SSFs:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Got ESFM SSFs: ({len(SSFs)}) {SSFs}" )
                ssfFilepath = os.path.join( thisFolderName, SSFs[0] )
            foundProjects.append( tryFolderName )
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "ESFMBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            uB = ESFMBible( foundProjects[0] )
            if autoLoadBooks: uB.load() # Load and process the file
            return uB
        return numFound
# end of ESFMBibleFileCheck



# Note that single words might include a \\sup \\sup* span as in 'Aʸsaias/(Yəshaˊə\sup yāh\sup*)¦21767' (but we handle that below by substitutions)
# Any further '+'-joined numbers (e.g., 'Israelis¦25551+25552' where one word translates several source words) are in group 3
linkedWordRegex = re.compile( "([-¬A-za-z0-9,'’ḨŌⱤḩⱪşţʦⱱĀĒāēéīōūəʸʼˊ/()]+)¦([1-9][0-9]{0,5})((?:\\+[1-9][0-9]{0,5})*)" )

class ESFMBible( Bible ):
    """
    Class to load and manipulate ESFM Bibles.

    """
    def __init__( self, sourceFolder, givenName=None, givenAbbreviation=None, *, versification=None ) -> None:
        """
        Create the internal ESFM Bible object.

        Note that there's no encoding parameter here
            because ESFM is defined to only be UTF-8.

        After creating the class,
            set loadAuxiliaryFiles to True if
                you want metadata and word files to be loaded along with each book.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"ESFMBible.__init__( {sourceFolder!r}, {givenName!r}, {givenAbbreviation!r} )" )

         # Setup and initialise the base class first
        Bible.__init__( self, versification=versification )
        self.objectNameString = 'ESFM Bible object'
        self.objectTypeString = 'ESFM'

        # Now we can set our object variables
        # NOTE: If some cases where OT and NT are in different folders,
        #   self.sourceFolder can be set to None, and we use self.OTsourceFolder and self.NTsourceFolder instead
        #       (This is mostly to handle separate word tables for OT and NT.)
        self.sourceFolder, self.givenName, self.abbreviation = sourceFolder, givenName, givenAbbreviation
        if isinstance( self.sourceFolder, str ) and self.sourceFolder.startswith( 'https://' ) and not sourceFolder.endswith( '/ '):
            self.sourceFolder = f'{self.sourceFolder}/' # Ensure that it ends with the forward slash

        self.dontLoadBook = []
        self.loadAuxiliaryFiles = False
        self.ESFMWorkData, self.ESFMFileData, self.ESFMWordTables, self.ESFMColumnNameList = {}, {}, {}, {}
        self.spellingDict, self.StrongsDict, self.hyphenationDict, self.semanticDict = {}, {}, {}, {}
    # end of ESFMBible.__init_


    def preload( self ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"ESFMBible.preload() from {self.sourceFolder}" )

        if isinstance( self.sourceFolder, str ) and self.sourceFolder.startswith( 'https://' ): # then it's an online source
            # # Attempt to load an SSF file
            # self.ssfFilepath = f'{self.sourceFolder}Settings.xml'
            # PTXSettingsDict = loadPTX8ProjectData( self, self.ssfFilepath )
            # if PTXSettingsDict:
            #     if 'PTX7' not in self.suppliedMetadata: self.suppliedMetadata['PTX7'] = {}
            #     self.suppliedMetadata['PTX7']['SSF'] = PTXSettingsDict
            #     self.applySuppliedMetadata( 'SSF' ) # Copy some to BibleObject.settingsDict
            # Attempt to load any books
            self.maximumPossibleFilenameTuples = []
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Checking for available ESFM files at {self.sourceFolder}…" )
            for BBB in ['FRT','INT'] + BOOKLIST_88 + ['BAK','OTH','XXA','XXB','XXC','XXD','XXE','XXF']:
                bookFilename = f'{self.abbreviation}_{BBB}.ESFM'
                bookUrl = f'{self.sourceFolder}{bookFilename}'
                try:
                    # Use head() to only get headers, not the file body
                    response = requests.head( bookUrl, allow_redirects=True, timeout=5 )

                    if response.status_code == 200:
                        # print( f"  {self.abbreviation} {BBB} file exists.")
                        self.maximumPossibleFilenameTuples.append( (BBB,bookFilename) )
                    elif response.status_code == 404:
                        # print( f"  {self.abbreviation} {BBB} file not found.")
                        pass
                    else:
                        logging.error( f"preload {self.abbreviation} {BBB} file {bookFilename} status unknown: {response.status_code}")
                except requests.exceptions.RequestException as e:
                    logging.critical( f"An error occurred in preload() looking for {self.abbreviation} {BBB}: {e}")

        else: # it must be on our local filesystem
            # Do a preliminary check on the contents of our folder
            foundFilenames, foundFoldernames = [], []
            for something in os.listdir( self.sourceFolder ):
                somepath = os.path.join( self.sourceFolder, something )
                if os.path.isdir( somepath ): foundFoldernames.append( something )
                elif os.path.isfile( somepath ): foundFilenames.append( something )
                else: logging.error( f"Not sure what {self.sourceFolder!r} is in {somepath}!" )
            if foundFoldernames:
                unexpectedFolders = []
                for folderName in foundFoldernames:
                    if folderName.startswith( 'Interlinear_'): continue
                    if folderName in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                        continue
                    unexpectedFolders.append( folderName )
                if unexpectedFolders:
                    logging.info( f"ESFMBible.load: Surprised to see subfolders in {unexpectedFolders!r}: {self.sourceFolder}" )
            if not foundFilenames:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ESFMBible: Couldn't find any files in {self.sourceFolder!r}" )
                return # No use continuing

            self.USFMFilenamesObject = USFMFilenames( self.sourceFolder )
            if BibleOrgSysGlobals.verbosityLevel > 3 or (BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE):
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.USFMFilenamesObject )

            if self.suppliedMetadata is None: self.suppliedMetadata = {}

            # Attempt to load an SSF file
            self.ssfFilepath = None
            ssfFilepathList = self.USFMFilenamesObject.getSSFFilenames( searchAbove=True, auto=True )
            if len(ssfFilepathList) == 1: # Seems we found the right one
                self.ssfFilepath = ssfFilepathList[0]
                PTXSettingsDict = loadPTX8ProjectData( self, self.ssfFilepath )
                if PTXSettingsDict:
                    if 'PTX7' not in self.suppliedMetadata: self.suppliedMetadata['PTX7'] = {}
                    self.suppliedMetadata['PTX7']['SSF'] = PTXSettingsDict
                    self.applySuppliedMetadata( 'SSF' ) # Copy some to BibleObject.settingsDict

            #self.name = self.givenName
            #if self.name is None:
                #for field in ('FullName','Name',):
                    #if field in self.settingsDict: self.name = self.settingsDict[field]; break
            #if not self.name: self.name = os.path.basename( self.sourceFolder )
            #if not self.name: self.name = os.path.basename( self.sourceFolder[:-1] ) # Remove the final slash
            #if not self.name: self.name = "ESFM Bible"

            # Find the filenames of all our books
            self.maximumPossibleFilenameTuples = self.USFMFilenamesObject.getMaximumPossibleFilenameTuples() # Returns (BBB,filename) 2-tuples

        # print( f"({len(self.maximumPossibleFilenameTuples)}) {self.maximumPossibleFilenameTuples=}" )
        self.possibleFilenameDict = {}
        for BBB, filename in self.maximumPossibleFilenameTuples:
            self.availableBBBs.add( BBB )
            self.possibleFilenameDict[BBB] = filename

        self.preloadDone = True
    # end of ESFMBible.preload


    #def loadMetadata( self, ssfFilepath ):
        #"""
        #Process the SSF metadata from the given filepath into self.suppliedMetadata.

        #Returns a dictionary.
        #"""
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading SSF data from {ssfFilepath!r}" )
        #lastLine, lineCount, status, self.suppliedMetadata = '', 0, 0, {}
        #self.suppliedMetadata['MetadataType'] = 'SSFMetadata'
        #with open( ssfFilepath, encoding='utf-8' ) as myFile: # Automatically closes the file when done
            #for line in myFile:
                #lineCount += 1
                #if lineCount==1 and line and line[0]==BibleOrgSysGlobals.BOM:
                    #logging.info( f"ESFMBible.loadMetadata: Detected Unicode Byte Order Marker (BOM) in {ssfFilepath}" )
                    #line = line[1:] # Remove the Byte Order Marker (BOM)
                #if line and line[-1]=='\n': line = line[:-1] # Remove trailing newline character
                #line = line.strip() # Remove leading and trailing whitespace
                #if not line: continue # Just discard blank lines
                #lastLine = line
                #processed = False
                #if status==0 and line=="<ScriptureText>":
                    #status = 1
                    #processed = True
                #elif status==1 and line=="</ScriptureText>":
                    #status = 2
                    #processed = True
                #elif status==1 and line[0]=='<' and line.endswith('/>'): # Handle a self-closing (empty) field
                    #fieldname = line[1:-3] if line.endswith(' />') else line[1:-2] # Handle it with or without a space
                    #if ' ' not in fieldname:
                        #self.suppliedMetadata[fieldname] = ''
                        #processed = True
                    #elif ' ' in fieldname: # Some fields (like "Naming") may contain attributes
                        #bits = fieldname.split( None, 1 )
                        #if BibleOrgSysGlobals.debugFlag: assert len(bits)==2
                        #fieldname = bits[0]
                        #attributes = bits[1]
                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"attributes = {attributes!r}" )
                        #self.suppliedMetadata[fieldname] = (contents, attributes)
                        #processed = True
                #elif status==1 and line[0]=='<' and line[-1]=='>':
                    #ix1 = line.find('>')
                    #ix2 = line.find('</')
                    #if ix1!=-1 and ix2!=-1 and ix2>ix1:
                        #fieldname = line[1:ix1]
                        #contents = line[ix1+1:ix2]
                        #if ' ' not in fieldname and line[ix2+2:-1]==fieldname:
                            #self.suppliedMetadata[fieldname] = contents
                            #processed = True
                        #elif ' ' in fieldname: # Some fields (like "Naming") may contain attributes
                            #bits = fieldname.split( None, 1 )
                            #if BibleOrgSysGlobals.debugFlag: assert len(bits)==2
                            #fieldname = bits[0]
                            #attributes = bits[1]
                            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"attributes = {attributes!r}" )
                            #if line[ix2+2:-1]==fieldname:
                                #self.suppliedMetadata[fieldname] = (contents, attributes)
                                #processed = True
                #if not processed: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ERROR: Unexpected {line!r} line in SSF file" )
        #if BibleOrgSysGlobals.verbosityLevel > 2:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  " + f"Got {len(self.suppliedMetadata)} SSF entries:" )
            #if BibleOrgSysGlobals.verbosityLevel > 3:
                #for key in sorted(self.suppliedMetadata):
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    {key}: {self.suppliedMetadata[key]}" )
        #self.applySuppliedMetadata() # Copy to self.settingsDict
    ## end of ESFMBible.loadMetadata


    def loadSemanticDictionary( self, BBB:BookCode, filename ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "    " + f"Loading possible semantic dictionary from {filename}…" )
        sourceFilepath = os.path.join( self.sourceFolder, filename )
        originalBook = ESFMFile()
        originalBook.read( sourceFilepath )

        count = 0
        for marker,original_text in originalBook.lines:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, marker, repr(original_text) )
            if marker == 'rem' and original_text.startswith('ESFM '):
                if ' SEM' not in original_text: return
            elif marker == 'gl':
                if original_text[0] in ESFM_SEMANTIC_TAGS \
                and original_text[1] == ' ' \
                and len(original_text)>2:
                    tagMarker = original_text[0]
                    tagContent = original_text[2:]
                    if tagMarker not in self.semanticDict: self.semanticDict[tagMarker] = {}
                    if tagContent not in self.semanticDict[tagMarker]: self.semanticDict[tagMarker][tagContent] = []
                    count += 1
        self.dontLoadBook.append( BBB )
        if BibleOrgSysGlobals.verbosityLevel > 1:
            if count: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{count} semantic entries added in {len(self.semanticDict)} categories" )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "No semantic entries found." )
    # end of ESFMBible.loadSemanticDictionary


    def loadStrongsDictionary( self, BBB:BookCode, filename ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "    " + f"Loading possible Strong's dictionary from {filename}…" )
        sourceFilepath = os.path.join( self.sourceFolder, filename )
        originalBook = ESFMFile()
        originalBook.read( sourceFilepath )

        count = 0
        for marker,original_text in originalBook.lines:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, marker, repr(original_text) )
            if marker == 'rem' and original_text.startswith('ESFM '):
                if ' STR' not in original_text: return
            elif marker == 'gl':
                if original_text[0] in 'HG':
                    tagMarker = original_text[0]
                    sNumber = original_text[1:]
            elif marker == 'html':
                dictEntry = original_text
                if tagMarker not in self.StrongsDict: self.StrongsDict[tagMarker] = {}
                if sNumber not in self.StrongsDict[tagMarker]: self.StrongsDict[tagMarker][sNumber] = dictEntry
                count += 1
        self.dontLoadBook.append( BBB )
        if BibleOrgSysGlobals.verbosityLevel > 1:
            if count: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{count} Strong's entries added in {len(self.StrongsDict)} categories" )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "No Strong's entries found." )
    # end of ESFMBible.loadStrongsDictionary


    def loadDictionaries( self ) -> None:
        """
        Attempts to load the spelling, hyphenation, and semantic dictionaries if they exist.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Checking for (and loading) any XXD and XXE dictionaries…" )
        for BBB,filename in self.maximumPossibleFilenameTuples:
            if BBB=='XXD': self.loadSemanticDictionary( BBB, filename )
            elif BBB=='XXE': self.loadStrongsDictionary( BBB, filename )
    # end of ESFMBible.loadDictionaries


    def loadBook( self, BBB:BookCode, filename=None ) -> None:
        """
        Load the requested book if it's not already loaded.

        NOTE: You should ensure that preload() has been called first.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"ESFMBible.loadBook( {BBB}, {filename} )" )
        if BBB in self.books: return # Already loaded
        if BBB in self.dontLoadBook: return # Must be a dictionary that's already loaded
        if BBB in self.triedLoadingBook:
            logging.warning( f"We had already tried loading ESFM {BBB} for {self.name}" )
            return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True

        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  ESFMBible: Loading {BBB} from {self.name} from {self.sourceFolder}…" )
        try:
            if filename is None and BBB in self.possibleFilenameDict:
                filename = self.possibleFilenameDict[BBB]
        except AttributeError as e:
            logging.critical( f"Was a preload() done on this {self.abbreviation} ESFMBible? Or is folder {self.sourceFolder} empty? (Can't find any possible filenames.)" )
            # raise ValueError( f"ESFMBible.loadBook: Unable to load {BBB}{' '+filename if filename else ''} for {self.abbreviation} ESFM Bible" )
        if filename is None:
            raise FileNotFoundError( f"ESFMBible.loadBook: Unable to find file for {BBB}" )

        EBB = ESFMBibleBook( self, BBB )
        EBB.load( filename, self.sourceFolder )
        if EBB._rawLines:
            EBB.validateMarkers() # Usually activates InternalBibleBook.processLines()
            self.stashBook( EBB )
        else: logging.info( "ESFM book {BBB} was completely blank" )
    # end of ESFMBible.loadBook


    def _loadBookMP( self, BBB_Filename ) -> ESFMBibleBook|None:
        """
        Multiprocessing version!
        Load the requested book if it's not already loaded (but doesn't save it as that is not safe for multiprocessing)

        Parameter is a 2-tuple containing BBB and the filename.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"ESFMBible.loadBookMP( {BBB_Filename} )" )
        BBB, filename = BBB_Filename
        assert BBB not in self.books
        if BBB in self.dontLoadBook: return None
        self.triedLoadingBook[BBB] = True
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  ESFMBible: Simultaneously loading {BBB} from {self.name} from {self.sourceFolder}…" )
        EBB = ESFMBibleBook( self, BBB )
        EBB.load( self.possibleFilenameDict[BBB], self.sourceFolder )
        EBB.validateMarkers() # Usually activates InternalBibleBook.processLines()
        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Finishing loading ESFM book {BBB}." )
        return EBB
    # end of ESFMBible.loadBookMP


    def loadBooks( self ) -> None:
        """
        Load all the books that we can find.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"ESFMBible.loadBooks() loading {self.name} from {self.sourceFolder}" )

        if not self.preloadDone: self.preload()

        if self.maximumPossibleFilenameTuples:
            # First try to load the dictionaries
            self.loadDictionaries()
            # Now load the books
            if BibleOrgSysGlobals.maxProcesses > 1 \
            and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
                # Load all the books as quickly as possible
                #parameters = [BBB for BBB,filename in self.maximumPossibleFilenameTuples] # Can only pass a single parameter to map
                if BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ESFMBible: Loading {len(self.maximumPossibleFilenameTuples)} ESFM books using {BibleOrgSysGlobals.maxProcesses} processes…" )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various books may be interspersed." )
                BibleOrgSysGlobals.alreadyMultiprocessing = True
                with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                    results = pool.map( self._loadBookMP, self.maximumPossibleFilenameTuples ) # have the pool do our loads
                    assert len(results) == len(self.maximumPossibleFilenameTuples)
                    for bBook in results:
                        if bBook is not None:
                            bBook.containerBibleObject = self # Because the pickling and unpickling messes this up
                            self.stashBook( bBook ) # Saves them in the correct order
                BibleOrgSysGlobals.alreadyMultiprocessing = False
            else: # Just single threaded
                # Load the books one by one -- assuming that they have regular Paratext style filenames
                for BBB,filename in self.maximumPossibleFilenameTuples:
                    #if BibleOrgSysGlobals.verbosityLevel>1 or BibleOrgSysGlobals.debugFlag:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  ESFMBible: Loading {BBB} from {self.name} from {self.sourceFolder}…" )
                    if BBB not in self.dontLoadBook:
                        loadedBook = self.loadBook( BBB, filename ) # also saves it
        else:
            logging.critical( f"ESFMBible: No books to load in folder '{self.sourceFolder}'!" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.getBookList() )
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag or DEBUGGING_THIS_MODULE:
            if 'Tag errors' in self.semanticDict:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nESFMBible.load tag errors:", self.semanticDict['Tag errors'] )
            if 'Missing' in self.semanticDict:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nESFMBible.load missing:", self.semanticDict['Missing'] )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSemantic dict: {self.semanticDict}" )
        if self.semanticDict:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n\nSemantic dict:" )
            for someKey,someEntry in self.semanticDict.items():
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{someKey}: {someEntry}" )
        if self.loadAuxiliaryFiles: self.lookForAuxiliaryFilenames()
        self.doPostLoadProcessing()
    # end of ESFMBible.loadBooks

    def load( self ) -> None:
        self.loadBooks()


    def lookForAuxiliaryFilenames( self ) -> None:
        """
        Looks into the loaded ESFM books for WORKDATA, FILEDATA, and/or WORDTABLE auxiliary filenames.
            \\id 1JN - Matigsalug Translation v1.0.17
            \\usfm 3.0
            \\ide UTF-8
            \\rem ESFM v0.7 JN1
            \\rem WORKDATA Matigsalug.txt
            \\rem FILEDATA Matigsalug.JN1.txt
            \\rem WORDTABLE Matigsalug.words.tsv
            \\h 1 Huwan

        If it finds some, and if that particular filename is not yet already listed,
            loads any unique filename into a dict with the value set to None.
        Also checks that the referred file does actually exist.

        By doing it at this Bible level,
            later we can cache any data files that are used by multiple Bible books.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "ESFMBible.lookForAuxiliaryFilenames()" )

        for BBB,bookObject in self.books.items():
            if bookObject.ESFMWorkDataFilename:
                assert bookObject.ESFMWorkDataFilename.endswith( '.txt' )
                if bookObject.ESFMWorkDataFilename not in self.ESFMWorkData:
                    self.ESFMWorkData[bookObject.ESFMWorkDataFilename] = None
                    filepath = os.path.join( self.sourceFolder, bookObject.ESFMWorkDataFilename )
                    if not os.path.isfile( filepath ):
                        logging.critical( f"ESFMBible.lookForAuxiliaryFilenames didn't find a WORK DATA file at {filepath}")
                if len(self.ESFMWorkData) > 1:
                    logging.critical( f"ESFMBible.lookForAuxiliaryFilenames didn't expect MULTIPLE WORK DATA files: ({len(self.ESFMWorkData)}) {[k for k in self.ESFMWorkData]}")
            if bookObject.ESFMFileDataFilename:
                assert bookObject.ESFMFileDataFilename.endswith( '.txt' )
                if bookObject.ESFMFileDataFilename in self.ESFMFileData:
                    logging.critical( f"ESFMBible.lookForAuxiliaryFilenames didn't expect REPEATED FILE DATA files: ({len(self.ESFMFileData)}) {[k for k in self.ESFMFileData]} now {BBB} {bookObject.ESFMFileDataFilename}")
                else:
                    self.ESFMFileData[bookObject.ESFMFileDataFilename] = None
                    filepath = os.path.join( self.sourceFolder, bookObject.ESFMFileDataFilename )
                    if not os.path.isfile( filepath ):
                        logging.critical( f"ESFMBible.lookForAuxiliaryFilenames didn't find a FILE DATA file at {filepath}")
            if bookObject.ESFMWordTableFilename:
                assert bookObject.ESFMWordTableFilename.endswith( '.tsv' )
                if bookObject.ESFMWordTableFilename not in self.ESFMWordTables:
                    self.ESFMWordTables[bookObject.ESFMWordTableFilename] = None
                    try: filepath = os.path.join( self.sourceFolder, bookObject.ESFMWordTableFilename )
                    except TypeError: filepath = None
                    if filepath is None or not os.path.isfile( filepath ):
                        logging.critical( f"ESFMBible.lookForAuxiliaryFilenames didn't find a WORD TABLE file at {filepath}")
                        if '_OT_' in bookObject.ESFMWordTableFilename:
                            try: filepath = os.path.join( self.OTsourceFolder, bookObject.ESFMWordTableFilename )
                            except AttributeError: filepath = bookObject.ESFMWordTableFilename
                            if not os.path.isfile( filepath ):
                                logging.critical( f"ESFMBible.lookForAuxiliaryFilenames didn't find an OT WORD TABLE file at {filepath}")
                        elif '_NT_' in bookObject.ESFMWordTableFilename:
                            try: filepath = os.path.join( self.NTsourceFolder, bookObject.ESFMWordTableFilename )
                            except AttributeError: filepath = bookObject.ESFMWordTableFilename
                            if not os.path.isfile( filepath ):
                                logging.critical( f"ESFMBible.lookForAuxiliaryFilenames didn't find a NT WORD TABLE file at {filepath}")

        if DEBUGGING_THIS_MODULE:
            print( f"lookForAuxiliaryFilenames {self.abbreviation} {self.ESFMWorkData=}" )
            print( f"lookForAuxiliaryFilenames {self.abbreviation} {self.ESFMFileData=}" )
            print( f"lookForAuxiliaryFilenames {self.abbreviation} {self.ESFMWordTables=}" )
        # Allow for OT, DC, and NT word tables
        assert len(self.ESFMWordTables) <= 3, f"Too many ESFM word tables: ({len(self.ESFMWordTables)}) {self.ESFMWordTables.keys()=}" # OT and NT
    # end of ESFMBible.lookForAuxiliaryFilenames


    def loadESFMWordFile( self, filename ) -> None:
        """
        Loads the given filename (in the same folder as the .ESFM files)
            as a list of line strings (Doesn't separate by tabs.)
            into self.ESFMWordTables[filename].

        However, it also loads the column names (separated into a list)
            into self.ESFMColumnNameList[filename].
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"loadESFMWordFile( {filename} )" )
        assert filename.endswith( '.tsv' )

        tableSourceFolder = self.sourceFolder if self.sourceFolder \
                else self.OTsourceFolder if '_OT_' in filename \
                else self.NTsourceFolder if '_NT_' in filename \
                else None
        with open( os.path.join( tableSourceFolder, filename ), 'rt', encoding='UTF-8' ) as wordFile:
            wordFileText = wordFile.read()
        if wordFileText.startswith( BibleOrgSysGlobals.BOM ):
            logging.info( f"loadESFMWordFile: Detected UTF-16 Byte Order Marker in {filename}" )
            wordFileText = wordFileText[1:] # Remove the Unicode Byte Order Marker (BOM)

        self.ESFMWordTables[filename] = wordFileText.rstrip( '\n' ).split( '\n' ) # Remove any blank line at the end then split
        # Uses less memory to keep the rows as single strings, rather than separating the columns at the tabs now
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"ESFMBible.loadESFMWordFile for {self.abbreviation} loaded {len(self.ESFMWordTables[filename]):,} total rows from {filename}" )
        self.ESFMColumnNameList[filename] = self.ESFMWordTables[filename][0].split( '\t' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
            dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"ESFMBible.loadESFMWordFile for {self.abbreviation} loaded column names were: ({len(self.ESFMColumnNameList[filename])}) {self.ESFMColumnNameList[filename]}" )
    # end of ESFMBible.loadESFMWordFile


    def livenESFMWordLinks( self, BBB:BookCode, verseList:InternalBibleEntryList, linkTemplate:str, titleTemplate:str|None=None ) -> tuple[InternalBibleEntryList,list[str]|None]:
        """
        The link template can be a filename like 'Word_{n}.htm' or an entire link like 'https://SomeSite/words/page_{n}.html'
            The '{n}' gets substituted with the actual word link string of digits.
            Also '{BBB}' gets the book code and '{W}' gets the actual word.

        If specified, the title template can also contain the same patterns
            as well as a table column name surrounded by « ».
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"livenESFMWordLinks( {BBB}, ({len(verseList)}) {verseList} )" )
        assert '{n}' in linkTemplate
        bookObject = self.books[BBB]
        wordFileName = bookObject.ESFMWordTableFilename
        if wordFileName:
            assert wordFileName.endswith( '.tsv' )
            # print( f"ESFMBible.livenESFMWordLinks found filename '{wordFileName}' for {self.abbreviation} {BBB}" )
            # print( f"ESFMBible.livenESFMWordLinks found loaded word links: {self.ESFMWordTables[wordFileName]}" )
            if self.ESFMWordTables[wordFileName] is None:
                self.loadESFMWordFile( wordFileName )

        updatedVerseList = InternalBibleEntryList()
        for entry in verseList:
            original_text = entry.getOriginalText()
            if original_text is None or '¦' not in original_text:
                updatedVerseList.append( entry )
                continue
            # If we get here, we have at least one ESFM wordlink row number in the text
            # print( f"{n}: '{original_text}'")
            searchStartIndex = 0
            count = 0
            # Note that single words might include a \\sup \\sup* span as in 'Aʸsaias/(Yəshaˊə\\sup yāh\\sup*)'
            original_text = original_text.replace( '\\sup ', 'SSsupP' ).replace( '\\sup*', 'ESsupP' ) # We have to temporarily make these into normal word-formation chars for the regex to include them
            while True:
                match = linkedWordRegex.search( original_text, searchStartIndex )
                if not match:
                    break
                # print( f"{BBB} word match 1='{match.group(1)}' 2='{match.group(2)}' all='{book_html[match.start():match.end()]}'" )
                word, digits = match.group(1), match.group(2)
                assert digits.isdigit()
                titleHTML = f'''title="{titleTemplate.replace('{W}',word).replace('{BBB}',BBB).replace('{n}', digits)}" ''' if titleTemplate else ''
                if titleHTML and wordFileName and '«' in titleTemplate:
                    row_number = int( digits )
                    rowColumns = self.ESFMWordTables[wordFileName][row_number].split( '\t' )
                    # print( f"{titleTemplate=} {self.ESFMColumnNameList[wordFileName]=}")
                    # print( f"  {row_number=} {rowColumns=} {titleHTML=}")
                    for cc,columnName in enumerate( self.ESFMColumnNameList[wordFileName] ):
                        titleHTML = titleHTML.replace( f'«{columnName}»', rowColumns[cc] )
                    # print( f"  {titleHTML=}")
                # assert '<br>' not in titleHTML, f"{titleTemplate=} {titleHTML=}"
                # assert '\n' not in titleHTML, f"{titleTemplate=} {titleHTML=}"
                original_text = f'''{original_text[:match.start()]}<a {titleHTML}href="{linkTemplate.replace('{W}',word).replace('{BBB}',BBB).replace('{n}', digits)}">{word}</a>{original_text[match.end():]}'''
                searchStartIndex = match.end() + len(linkTemplate) + len(titleHTML) + 4 # We've added at least that many characters
                count += 1
            original_text = original_text.replace( 'SSsupP', '\\sup ' ).replace( 'ESsupP', '\\sup*' ) # Restores our 'hidden' HTML markup
            if count > 0:
                # print( f"  Now '{original_text}'")
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                    vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  Made {count:,} {self.abbreviation} {BBB} ESFM words into live links." )
                # adjText, cleanText, extras = _processLineFix( self, C:str,V:str, originalMarker:str, text:str, fixErrors:list[str] )
                # newEntry = InternalBibleEntry( entry.getMarker(), entry.getOriginalMarker(), entry.getAdjustedText(), entry.getCleanText(), entry.getExtras(), original_text )
                # Since we messed up many of the fields, set them to blank/null entries so that the old/wrong/outdated values can't be accidentally used
                newEntry = InternalBibleEntry( entry.getMarker(), entry.getOriginalMarker(), original_text, '', None, '' )
                updatedVerseList.append( newEntry )
            else:
                logging.critical( f"ESFMBible.livenESFMWordLinks unable to find wordlink in '{original_text}'" )
                updatedVerseList.append( entry )

        return updatedVerseList, self.ESFMWordTables[wordFileName] if wordFileName else None
    # end of ESFMBible.livenESFMWordLinks
# end of class ESFMBible



def createESFMFiles( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Adjust the pseudo ESFM and write the ESFM files.

    Called by BibleWriter.toESFM (which does the set-up).
    """
    #if not controlDict: controlDict = {}; ControlFiles.readControlFile( 'ControlFiles', "To_XXX_controls.txt", controlDict )
    #assert controlDict and isinstance( controlDict, dict )

    ignoredMarkers = set()

    # Adjust the extracted outputs
    for BBB,bookObject in BibleObject.books.items():
        internalBibleBookData = bookObject._processedLines
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\ninternalBibleBookData", internalBibleBookData[:50] ); assert False, "We want to stop here"
        USFMAbbreviation = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB )
        USFMNumber = bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )

        filename = f"{USFMNumber}{USFMAbbreviation.upper()}BibleWriter.ESFM"
        #if not os.path.exists( ESFMOutputFolder ): os.makedirs( ESFMOutputFolder )
        filepath = os.path.join( outputFolderpath, BibleOrgSysGlobals.makeSafeFilename( filename ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f'  toESFM: Writing {filepath!r}…' )
        indentLevel, indentSize =  0, 2
        inField = None
        vBridgeStartInt = vBridgeEndInt = None # For printing missing (bridged) verse numbers
        initialMarkers = [processedBibleEntry.getMarker() for processedBibleEntry in internalBibleBookData[:4]]
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, initialMarkers )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Adjusting ESFM output…" )
        with open( filepath, 'wt', encoding='utf-8' ) as myFile:
            if BibleOrgSysGlobals.prependBOMFlag:
                myFile.write( BibleOrgSysGlobals.BOM )
            if 'id' not in initialMarkers:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Write ID" )
                myFile.write( f'\\id {USFMAbbreviation.upper()} — BibleOrgSys ESFM export v{BW_PROGRAM_VERSION}\n' )
            if 'ide' not in initialMarkers:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Write IDE" )
                myFile.write( '\\ide UTF-8\n' )
                if 'rem' not in initialMarkers:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Write REM" )
                    myFile.write( f'\\rem ESFM v0.5 {BBB}\n' )
            for j, processedBibleEntry in enumerate( internalBibleBookData ):
                pseudoMarker, value = processedBibleEntry.getMarker(), processedBibleEntry.getFullText()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                    dPrint( 'Never', DEBUGGING_THIS_MODULE, f"writeESFM {indentLevel=} now {BBB} {j} {pseudoMarker=} {value}" )
                if j==1 and pseudoMarker=='ide':
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Write IDE 1" )
                    myFile.write( '\\ide UTF-8\n' )
                    if 'rem' not in initialMarkers:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Write REM 2" )
                        myFile.write( f'\\rem ESFM v0.5 {BBB}\n' )
                    ESFMLine = ''
                elif j==2 and pseudoMarker=='rem':
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Write REM 3" )
                    if value != f'ESFM v0.5 {BBB}':
                        logger.info( f"Updating {BBB} ESFM rem line from {value!r} to v0.5" )
                    ESFMLine = f'\\rem ESFM v0.5 {BBB}'
                else:
                    if '¬' in pseudoMarker:
                        if indentLevel > 0:
                            indentLevel -= 1
                        else:
                            logger.error( f"toESFM: Indent level can't go negative at {BBB} {j} {pseudoMarker} {value!r}" )
                            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toESFM: Indent level can't go negative at {BBB} {j} {pseudoMarker} {value!r}" )
                                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    ESFMLine = ' ' * indentLevel * indentSize

                    if pseudoMarker in ('c#','vp#',):
                        ignoredMarkers.add( pseudoMarker )
                        continue

                    #value = cleanText # (temp)
                    #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"toESFM: pseudoMarker = {pseudoMarker!r} value = {value!r}" )
                    # if 0 and removeVerseBridges and pseudoMarker in ('v','c',):
                    #     if vBridgeStartInt and vBridgeEndInt:
                    #         for vNum in range( vBridgeStartInt+1, vBridgeEndInt+1 ): # Fill in missing verse numbers
                    #             ESFMLine += f'\n\\v {vNum}'
                    #     vBridgeStartInt = vBridgeEndInt = None

                    if pseudoMarker == 'vp#': continue
                    elif pseudoMarker in ('v','f','fr','x','xo',): # These fields should always end with a space but the processing will have removed them
                        #if BibleObject.doExtraChecking: assert value
                        # if pseudoMarker=='v' and 0 and removeVerseBridges:
                        #     vString = value
                        #     for bridgeChar in ('-', '–', '—'): # hyphen, endash, emdash
                        #         ix = vString.find( bridgeChar )
                        #         if ix != -1:
                        #             value = vString[:ix] # Remove verse bridges
                        #             vEnd = vString[ix+1:]
                        #             #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, repr(value), repr(vEnd) )
                        #             try: vBridgeStartInt, vBridgeEndInt = int( value ), int( vEnd )
                        #             except ValueError:
                                        # logger.warning( f"toESFM: bridge doesn't seem to be integers in {BBB} {vString!r}" )
                        #                 vBridgeStartInt = vBridgeEndInt = None # One of them isn't an integer
                        #             #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' ', BBB, repr(vBridgeStartInt), repr(vBridgeEndInt) )
                        #             break
                        if value and value[-1] != ' ': value += ' ' # Append a space since it didn't have one
                    elif pseudoMarker[-1]=='~' or usfm_markers_py.is_newline_marker(pseudoMarker): # Have a continuation field
                        if inField is not None:
                            ESFMLine += f'\\{inField}*' # Do a close marker for footnotes and cross-references
                            inField = None

                    if pseudoMarker[-1] == '~':
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"psMarker ends with squiggle: {pseudoMarker!r}={value!r}" )
                        if BibleObject.doExtraChecking: assert pseudoMarker[:-1] in ('v','p','c')
                        ESFMLine += (' ' if ESFMLine and ESFMLine[-1]!=' ' else '') + value
                    else: # not a continuation marker
                        adjValue = value
                        #if pseudoMarker in ('it','bk','ca','nd',): # Character markers to be closed — had to remove ft and xt from this list for complex footnotes with f fr fq ft fq ft f*
                        if pseudoMarker in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # Character markers to be closed
                            #if (ESFMLine[-2]=='\\' or ESFMLine[-3]=='\\') and ESFMLine[-1]!=' ':
                            if ESFMLine[-1] != ' ':
                                ESFMLine += ' ' # Separate markers by a space e.g., \p\bk Revelation
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                                    dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toESFM: Added space to {ESFMLine[-2]!r} before {pseudoMarker!r}" )
                            adjValue += f'\\{pseudoMarker}*' # Do a close marker
                        elif pseudoMarker in ('f','x',): inField = pseudoMarker # Remember these so we can close them later
                        elif pseudoMarker in ('fr','fq','ft','xo',): ESFMLine += ' ' # These go on the same line just separated by spaces and don't get closed
                        #elif ESFMLine: ESFMLine += '\n' # paragraph markers go on a new line
                        outputMarker = getSourceMarker( processedBibleEntry ) # e.g., ili3 that was processed as ili2
                        if not value: ESFMLine += f'\\{outputMarker}'
                        else: ESFMLine += f'\\{outputMarker} {adjValue}'

                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, pseudoMarker, repr(ESFMLine) )
                #if BBB=='GEN' and j > 20: assert False, "We want to stop here"
                if ESFMLine: myFile.write( f'{ESFMLine}\n' )
                if pseudoMarker in BOS_NESTING_MARKERS: # or pseudoMarker in ('ms','ms1','ms2','ms3'):
                    indentLevel += 1
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, pseudoMarker, indentLevel )
        if indentLevel !=  0:
            logger.error( f"toESFM: Ended with wrong indent level of {indentLevel} for {BBB}" )
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

    if ignoredMarkers:
        logger.info( f"toESFM: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  WARNING: Ignored toESFM markers were {ignoredMarkers}" )

    # Now create a zipped collection
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping ESFM files…" )
    zf = zipfile.ZipFile( os.path.join( outputFolderpath, 'AllESFMFiles.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
    for filename in os.listdir( outputFolderpath ):
        if not filename.endswith( '.zip' ):
            filepath = os.path.join( outputFolderpath, filename )
            zf.write( filepath, filename ) # Save in the archive without the path
    zf.close()

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toESFM finished successfully." )
    return True
# end of ESFMBible.createESFMFiles


def briefDemo() -> None:
    """
    Demonstrate reading and checking some Bible databases.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # Load and process some of our test versions
        count = 0
        for name, abbreviation, testFolder in ( # name, abbreviation, folder
            # Not actual ESFM
                #("All Markers Project2", "USFM2All", BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/')),
                #("All Markers Project3", "USFM3All", BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/')),
                ("USFM Error Project", "UEP", BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMErrorProject/')),
                ("BOS Exported Files", "Exported", "BOSOutputFiles/BOS_USFM2_Export/"),
                ("BOS Exported Files", "Exported", "BOSOutputFiles/BOS_USFM2_Reexport/"),
                ("BOS Exported Files", "Exported", "BOSOutputFiles/BOS_USFM3_Export/"),
                ("BOS Exported Files", "Exported", "BOSOutputFiles/BOS_USFM3_Reexport/"),
            # Actual ESFM Bibles
                ("Matigsalug", "MBTV", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'),),
                ("ESFM Test 1", "OET-LV", BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ESFMTest1/')),
                ("ESFM Test 2", "OET-RV", BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ESFMTest2/')),
                ("Open English Translation—Literal Version", 'OET-LV', Path( '/mnt/HDs/Matigsalug/Bible/OET-LV/'),),
                ("Open English Translation—Base Version", 'OET-BV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/OET-BV'),),
                ("Open English Translation—Literal Version", 'OET-LV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/OET-LV'),),
                ("Open English Translation—Readers' Version", 'OET-RV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/OET-RV'),),
                ("Open English Translation—Colloquial Version", 'OET-CV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/OET-CV'),),
                ("Open English Translation—Study Version", 'OET-SV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/OET-SV'),),
                ("Open English Translation—Extended Version", 'OET-EV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/OET-EV'),),
                ):
            count += 1
            if os.access( testFolder, os.R_OK ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nESFM A{count}/" )
                EsfmB = ESFMBible( testFolder, name, abbreviation )
                EsfmB.load()
                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen assumed book name:", repr( EsfmB.getAssumedBookName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen long TOC book name:", repr( EsfmB.getLongTOCName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen short TOC book name:", repr( EsfmB.getShortTOCName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen book abbreviation:", repr( EsfmB.getBooknameAbbreviation( 'GEN' ) ) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, EsfmB )
                if BibleOrgSysGlobals.strictCheckingFlag:
                    EsfmB.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, EsfmB.books['GEN']._processedLines[0:40] )
                    EsfmBErrors = EsfmB.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    ##EsfmB.toDrupalBible()
                    EsfmB.doAllExports( wantPhotoBible=False, wantODFs=True, wantPDFs=True )
                    newObj = BibleOrgSysGlobals.unpickleObject( BibleOrgSysGlobals.makeSafeFilename(abbreviation) + '.pickle', os.path.join( "BOSOutputFiles/", "BOS_Bible_Object_Pickle/" ) )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "newObj is", newObj )
                break
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testFolder}' is not readable on this computer." )


    if 0: # Test a whole folder full of folders of ESFM Bibles
        testBaseFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/' )

        def findInfo( somepath ):
            """ Find out info about the project from the included copyright.htm file """
            cFilepath = os.path.join( somepath, "copyright.htm" )
            if not os.path.exists( cFilepath ): return
            with open( cFilepath, encoding='utf-8' ) as myFile: # Automatically closes the file when done
                lastLine, lineCount = None, 0
                title, nameDict = None, {}
                for line in myFile:
                    lineCount += 1
                    if lineCount==1 and line and line[0]==BibleOrgSysGlobals.BOM:
                        logging.info( "ESFMBible: Detected Unicode Byte Order Marker (BOM) in copyright.htm file" )
                        line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
                    if line and line[-1]=='\n': line = line[:-1] # Removing trailing newline character
                    if not line: continue # Just discard blank lines
                    lastLine = line
                    if line.startswith("<title>"): title = line.replace("<title>","").replace("</title>","").strip()
                    if line.startswith('<option value="'):
                        adjLine = line.replace('<option value="','').replace('</option>','')
                        BBB, name = adjLine[:3], adjLine[11:]
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, ESFM_BBB, BBB, name )
                        nameDict[BBB] = name
            return title, nameDict
        # end of findInfo


        count = totalBooks = 0
        if os.access( testBaseFolder, os.R_OK ): # check that we can read the test data
            for something in sorted( os.listdir( testBaseFolder ) ):
                somepath = os.path.join( testBaseFolder, something )
                if os.path.isfile( somepath ): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Ignoring file {something!r} in {testBaseFolder!r}" )
                elif os.path.isdir( somepath ): # Let's assume that it's a folder containing a ESFM (partial) Bible
                    #if not something.startswith( 'ssx' ): continue # This line is used for debugging only specific modules
                    count += 1
                    title = None
                    findInfoResult = findInfo( somepath )
                    if findInfoResult: title, bookNameDict = findInfoResult
                    if title is None: title = something[:-5] if something.endswith("_usfm") else something
                    name, testFolder = title, somepath
                    if os.access( testFolder, os.R_OK ):
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nESFM B{count}/" )
                        EsfmB = ESFMBible( testFolder, name )
                        EsfmB.load()
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, EsfmB )
                        if BibleOrgSysGlobals.strictCheckingFlag:
                            EsfmB.check()
                            EsfmBErrors = EsfmB.getCheckResults()
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, EsfmBErrors )
                        if BibleOrgSysGlobals.commandLineArguments.export: EsfmB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                    else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testFolder}' is not readable on this computer." )
            if count: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{count} total ESFM (partial) Bibles processed." )
            if totalBooks: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{totalBooks} total books ({round(totalBooks/count)} average per folder)" )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testBaseFolder}' is not readable on this computer." )
#end of ESFMBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # Load and process some of our test versions
        count = 0
        for name, abbreviation, testFolder in ( # name, abbreviation, folder
            # Not actual ESFM
                #("All Markers Project2", "USFM2All", BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/')),
                #("All Markers Project3", "USFM3All", BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/')),
                ("USFM Error Project", "UEP", BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMErrorProject/')),
                ("BOS Exported Files", "Exported", "BOSOutputFiles/BOS_USFM2_Export/"),
                ("BOS Exported Files", "Exported", "BOSOutputFiles/BOS_USFM2_Reexport/"),
                ("BOS Exported Files", "Exported", "BOSOutputFiles/BOS_USFM3_Export/"),
                ("BOS Exported Files", "Exported", "BOSOutputFiles/BOS_USFM3_Reexport/"),
            # Actual ESFM Bibles
                ("Matigsalug", "MBTV", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'),),
                ("ESFM Test 1", "OET-LV", BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ESFMTest1/')),
                ("ESFM Test 2", "OET-RV", BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ESFMTest2/')),
                ("Open English Translation—Literal Version", 'OET-LV', Path( '/mnt/HDs/Matigsalug/Bible/OET-LV/'),),
                ("Open English Translation—Base Version", 'OET-BV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/OET-BV'),),
                ("Open English Translation—Literal Version", 'OET-LV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/OET-LV'),),
                ("Open English Translation—Readers' Version", 'OET-RV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/OET-RV'),),
                ("Open English Translation—Colloquial Version", 'OET-CV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/OET-CV'),),
                ("Open English Translation—Study Version", 'OET-SV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/OET-SV'),),
                ("Open English Translation—Extended Version", 'OET-EV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/OET-EV'),),
                ):
            count += 1
            if os.access( testFolder, os.R_OK ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nESFM A{count}/" )
                EsfmB = ESFMBible( testFolder, name, abbreviation )
                EsfmB.load()
                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen assumed book name:", repr( EsfmB.getAssumedBookName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen long TOC book name:", repr( EsfmB.getLongTOCName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen short TOC book name:", repr( EsfmB.getShortTOCName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen book abbreviation:", repr( EsfmB.getBooknameAbbreviation( 'GEN' ) ) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, EsfmB )
                if BibleOrgSysGlobals.strictCheckingFlag:
                    EsfmB.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, EsfmB.books['GEN']._processedLines[0:40] )
                    EsfmBErrors = EsfmB.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    ##EsfmB.toDrupalBible()
                    EsfmB.doAllExports( wantPhotoBible=False, wantODFs=True, wantPDFs=True )
                    newObj = BibleOrgSysGlobals.unpickleObject( BibleOrgSysGlobals.makeSafeFilename(abbreviation) + '.pickle', os.path.join( "BOSOutputFiles/", "BOS_Bible_Object_Pickle/" ) )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "newObj is", newObj )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testFolder}' is not readable on this computer." )


    if 0: # Test a whole folder full of folders of ESFM Bibles
        testBaseFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/' )

        def findInfo( somepath ):
            """ Find out info about the project from the included copyright.htm file """
            cFilepath = os.path.join( somepath, "copyright.htm" )
            if not os.path.exists( cFilepath ): return
            with open( cFilepath, encoding='utf-8' ) as myFile: # Automatically closes the file when done
                lastLine, lineCount = None, 0
                title, nameDict = None, {}
                for line in myFile:
                    lineCount += 1
                    if lineCount==1 and line and line[0]==BibleOrgSysGlobals.BOM:
                        logging.info( "ESFMBible: Detected Unicode Byte Order Marker (BOM) in copyright.htm file" )
                        line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
                    if line and line[-1]=='\n': line = line[:-1] # Removing trailing newline character
                    if not line: continue # Just discard blank lines
                    lastLine = line
                    if line.startswith("<title>"): title = line.replace("<title>","").replace("</title>","").strip()
                    if line.startswith('<option value="'):
                        adjLine = line.replace('<option value="','').replace('</option>','')
                        BBB, name = adjLine[:3], adjLine[11:]
                        nameDict[BBB] = name
            return title, nameDict
        # end of findInfo


        count = totalBooks = 0
        if os.access( testBaseFolder, os.R_OK ): # check that we can read the test data
            for something in sorted( os.listdir( testBaseFolder ) ):
                somepath = os.path.join( testBaseFolder, something )
                if os.path.isfile( somepath ): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Ignoring file {something!r} in {testBaseFolder!r}" )
                elif os.path.isdir( somepath ): # Let's assume that it's a folder containing a ESFM (partial) Bible
                    #if not something.startswith( 'ssx' ): continue # This line is used for debugging only specific modules
                    count += 1
                    title = None
                    findInfoResult = findInfo( somepath )
                    if findInfoResult: title, bookNameDict = findInfoResult
                    if title is None: title = something[:-5] if something.endswith("_usfm") else something
                    name, testFolder = title, somepath
                    if os.access( testFolder, os.R_OK ):
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nESFM B{count}/" )
                        EsfmB = ESFMBible( testFolder, name )
                        EsfmB.load()
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, EsfmB )
                        if BibleOrgSysGlobals.strictCheckingFlag:
                            EsfmB.check()
                            EsfmBErrors = EsfmB.getCheckResults()
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, EsfmBErrors )
                        if BibleOrgSysGlobals.commandLineArguments.export: EsfmB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                    else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testFolder}' is not readable on this computer." )
            if count: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{count} total ESFM (partial) Bibles processed." )
            if totalBooks: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{totalBooks} total books ({round(totalBooks/count)} average per folder)" )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testBaseFolder}' is not readable on this computer." )

    if 1: # Test online Bible
        folderURL = 'https://raw.githubusercontent.com/Freely-Given-org/OpenEnglishTranslation--OET/refs/heads/main/translatedTexts/ReadersVersion'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nESFM Z1/" )
        EsfmBib = ESFMBible( folderURL, 'Open English Translation Readers’ Version', 'OET-RV' )
        EsfmBib.load()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {EsfmBib}" )
        if 1: # Not for briefDemo()
            from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey
            from bible_organisational_system import InternalBibleEntry
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "Displaying ESFM text from some given references…" )
            for BBB,C,V in ( ('MAT','1','1'),('MAT','1','2'),('MAT','1','3'),('MAT','1','4'),('MAT','1','5'),('MAT','1','6'),('MAT','1','7'),('MAT','1','8') ):
                svk = SimpleVerseKey( BBB, C, V )
                shortText = svk.getShortText()
                verseDataList = EsfmBib.getVerseDataList( svk )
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
# end of ESFMBible.fullDemo

if __name__ == '__main__':
    multiprocessing.set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of ESFMBible.py
