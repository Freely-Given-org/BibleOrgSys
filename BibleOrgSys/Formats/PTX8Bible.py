#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# PTX8Bible.py
#
# Module handling UBS/SIL Paratext (PTX 8) collections of USFM Bible books
#                                   along with XML and other metadata
#
# Copyright (C) 2015-2027 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating complete or partial Paratext 8 Bibles
    along with any enclosed metadata.

On typical Windows installations, Paratext 8 projects are in folders inside
    'C:\\My Paratext 8 Projects' and contain the project settings information
    in a Settings.xml file inside that project folder.

The Paratext 8 Bible (PTX8Bible) object contains USFM 2/3 or enhanced USX BibleBooks.

The raw material for this module is produced by the UBS/SIL Paratext program
    if the File / Backup Project / To File… menu is used.

TODO: Check if PTX8Bible object should be based on USFMBible.

CHANGELOG:
    2026-10-25 Discover and load enhanced USX resources
"""
import sys
import os
from pathlib import Path
import logging
import multiprocessing
from xml.etree.ElementTree import ElementTree
import json
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKeptAttribute, countNotKeptElement
from BibleOrgSys.Bible import Bible
from BibleOrgSys.InputOutput.USFMFilenames import USFMFilenames
from BibleOrgSys.InputOutput.USXFilenames import USXFilenames
from BibleOrgSys.Formats.USFMBibleBook import USFMBibleBook
from BibleOrgSys.Formats.USXXMLBibleBook import USXXMLBibleBook
from BibleOrgSys.Reference.LDML import LDMLFile
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-12-31' # by Claude for RJH
SHORT_PROGRAM_NAME = "Paratext8Bible"
PROGRAM_NAME = "Paratext-8 Bible handler"
PROGRAM_VERSION = '0.28'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


# NOTE: File names and extensions must all be UPPER-CASE
MARKER_FILENAMES = ( 'BOOKNAMES.XML', 'CHECKINGSTATUS.XML', 'COMMENTTAGS.XML',
                    'DERIVEDTRANSLATIONSTATUS.XML', 'LICENSE.JSON', 'PARALLELPASSAGESTATUS.XML',
                    'PROJECTPROGRESS.CSV', 'PROJECTPROGRESS.XML', 'PROJECTUSERACCESS.XML',
                    'SETTINGS.XML', 'TERMRENDERINGS.XML', 'UNIQUE.ID', 'WORDANALYSES.XML', )
EXCLUDE_FILENAMES = ( 'PROJECTUSERS.XML', 'PROJECTUSERFIELDS.XML', )
MARKER_FILE_EXTENSIONS = ( '.LDML', '.VRS', ) # Shouldn't be included in the above filenames lists
EXCLUDE_FILE_EXTENSIONS = ( '.SSF', '.LDS' ) # Shouldn't be included in the above filenames lists
MARKER_THRESHOLD = 6 # How many of the above must be found (after EXCLUDEs are subtracted)
# NOTE: Folder names must be exact case -- used to give warnings if additional folders are found
EXPECTED_FOLDER_NAMES = ( 'Figures', 'PrintDraft', 'Interlinear_en', 'shared', # PTX8 folders
                         '.hg', 'cache', 'store', 'data', 'gather', '_interlinear___english', '_interlinear__en', '_print_draft', # Mercurial sub-folders
                         ) # but these aren't compulsory



def PTX8BibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | PTX8Bible | int | None':
    """
    Given a folder, search for Paratext Bible bundles in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of bundles found.

    if autoLoad is true and exactly one Paratext Bible bundle is found,
        returns the loaded PTX8Bible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"PTX8BibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
        assert givenFolderName and isinstance( givenFolderName, (str,Path) )
        assert strictCheck in (True,False,)
        assert autoLoad in (True,False,)
        assert autoLoadBooks in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"PTX8BibleFileCheck: Given '{givenFolderName}' folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"PTX8BibleFileCheck: Given '{givenFolderName}' path is not a folder" )
        return False

    # Check that there's a USFM Bible here first
    # The current USFM reader accepts both versions. Do not import the removed
    # USFM2Bible module or require a USFM 3 header on an older Paratext project.
    enhancedResource = (Path(givenFolderName, 'Settings.xml').is_file()
                        and bool(USXFilenames(givenFolderName).getConfirmedFilenameTuples()))
    if not enhancedResource and not USFMFilenames(givenFolderName).getMaximumPossibleFilenameTuples():
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "PTX8BibleFileCheck: No USFMBible found (preliminary check)")
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" PTX8BibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles = [], []
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                continue # don't visit these directories
            foundFolders.append( something )
        elif os.path.isfile( somepath ): foundFiles.append( something )

    # See if the compulsory files are here in this given folder
    numFound = numFilesFound = numFoldersFound = 0
    for filename in foundFiles:
        filenameUpper = filename.upper()
        if filenameUpper in MARKER_FILENAMES: numFilesFound += 1
        elif filenameUpper in EXCLUDE_FILENAMES: numFilesFound -= 2
        for extension in MARKER_FILE_EXTENSIONS:
            if filenameUpper.endswith( extension ): numFilesFound += 1; break
        for extension in EXCLUDE_FILE_EXTENSIONS:
            if filenameUpper.endswith( extension ): numFilesFound -= 2; break
    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "PTX8 numFilesFound1 is", numFilesFound, "Threshold is >=", MARKER_THRESHOLD )
    #for folderName in foundFolders:
        #if folderName.upper().startswith('USX_'): numFoldersFound += 1
    if enhancedResource or numFilesFound >= MARKER_THRESHOLD: numFound += 1

    ## See if there's an USXBible project here in this given folder
    #numFound = 0
    #UFns = USXFilenames( givenFolderName ) # Assuming they have standard Paratext style filenames
    #dPrint( 'Info', DEBUGGING_THIS_MODULE, UFns )
    #filenameTuples = UFns.getConfirmedFilenames()
    #dPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Confirmed:", len(filenameTuples), filenameTuples )
    #if BibleOrgSysGlobals.verbosityLevel > 1 and filenameTuples: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Found {len(filenameTuples)} USX files." )
    #if filenameTuples:
        #numFound += 1

    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "PTX8BibleFileCheck got", numFound, givenFolderName )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            dB = PTX8Bible( givenFolderName )
            if autoLoad or autoLoadBooks:
                dB.preload() # Load and process the metadata files
                if autoLoadBooks: dB.loadBooks() # Load and process the book files
            return dB
        return numFound

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"PTX8BibleFileCheck: '{tryFolderName}' subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    PTX8BibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ): foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder

        # See if the compulsory files are here in this given folder
        numFilesFound = numFoldersFound = 0
        for filename in foundSubfiles:
            filenameUpper = filename.upper()
            if filenameUpper in MARKER_FILENAMES: numFilesFound += 1
            elif filenameUpper in EXCLUDE_FILENAMES: numFilesFound -= 2
            for extension in MARKER_FILE_EXTENSIONS:
                if filenameUpper.endswith( extension ): numFilesFound += 1; break
            for extension in EXCLUDE_FILE_EXTENSIONS:
                if filenameUpper.endswith( extension ): numFilesFound -= 2; break
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "PTX8 numFilesFound2 is", numFilesFound, "Threshold is >=", MARKER_THRESHOLD )
        #for folderName in foundSubfolders:
            #if folderName.upper().startswith('USX_'): numFoldersFound += 1
        if numFilesFound >= MARKER_THRESHOLD:
            foundProjects.append( tryFolderName )
            numFound += 1

        ## See if there's an USX Bible here in this folder
        #UFns = USXFilenames( tryFolderName ) # Assuming they have standard Paratext style filenames
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, UFns )
        #filenameTuples = UFns.getConfirmedFilenames()
        #dPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Confirmed:", len(filenameTuples), filenameTuples )
        #if BibleOrgSysGlobals.verbosityLevel > 2 and filenameTuples: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Found {len(filenameTuples)} USX files: {filenameTuples}" )
        #elif BibleOrgSysGlobals.verbosityLevel > 1 and filenameTuples: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Found {len(filenameTuples)} USX files" )
        #if filenameTuples:
            #foundProjects.append( tryFolderName )
            #numFound += 1

    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "PTX8BibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            dB = PTX8Bible( foundProjects[0] )
            if autoLoad or autoLoadBooks:
                dB.preload() # Load and process the metadata files
                if autoLoadBooks: dB.loadBooks() # Load and process the book files
            return dB
        return numFound
# end of PTX8BibleFileCheck



def getFlagFromAttribute( attributeName, attributeValue ):
    """
    Get a 'true' or 'false' string and convert to True/False.
    """
    if attributeValue == 'true': return True
    if attributeValue == 'false': return False
    logging.error( f"Unexpected {attributeName} attribute value of {attributeValue}" )
    return attributeValue
# end of getFlagFromAttribute

def getFlagFromText( subelement ):
    """
    Get a 'true' or 'false' string and convert to True/False.
    """
    if subelement.text == 'true': return True
    if subelement.text == 'false': return False
    logging.error( f"Unexpected {subelement.tag} text value of {subelement.text}" )
    return subelement.text
# end of getFlagFromText



# The following loadPTX8…() functions are placed here because
#   they are also used by the DBL and/or other Bible importers
def loadPTX8ProjectData( BibleObject, sourceFolder, encoding:str='utf-8' ) -> dict:
    """
    Process the Paratext 8 project settings data file (XML) from the given filepath into PTXSettingsDict.

    Returns a dictionary.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"Loading Paratext project settings data from {sourceFolder!r} ({encoding})" )

    #if encoding is None: encoding = 'utf-8'
    BibleObject.sourceFolder = BibleObject.sourceFilepath = sourceFolder
    settingsFilepath = os.path.join( BibleObject.sourceFolder, 'Settings.xml' )
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "settingsFilepath", settingsFilepath )
    BibleObject.settingsFilepath = settingsFilepath

    PTXSettingsDict = {}

    settingsTree = ElementTree().parse( settingsFilepath )
    assert len( settingsTree ) # Fail here if we didn't load anything at all

    # Find the main container
    if settingsTree.tag=='ScriptureText':
        treeLocation = "PTX8 settings file"
        BibleOrgSysGlobals.checkXMLNoAttributes( settingsTree, treeLocation )
        BibleOrgSysGlobals.checkXMLNoText( settingsTree, treeLocation )
        BibleOrgSysGlobals.checkXMLNoTail( settingsTree, treeLocation )

        # Now process the actual entries
        for element in settingsTree:
            elementLocation = element.tag + ' in ' + treeLocation
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing settings {elementLocation}…" )
            BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )
            BibleOrgSysGlobals.checkXMLNoSubelements( element, elementLocation )
            if element.tag == 'Naming':
                BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                prePart = postPart = bookNameForm = None
                for attrib,value in element.items():
                    if attrib=='PrePart': prePart = value
                    elif attrib=='PostPart': postPart = value
                    elif attrib=='BookNameForm': bookNameForm = value
                    else:
                        logging.error( f"Unprocessed {elementLocation!r} attribute ({attrib}) in {value}" )
                        countNotKeptAttribute( element, attrib )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                PTXSettingsDict[element.tag] = { 'PrePart':prePart, 'PostPart':postPart, 'BookNameForm':bookNameForm }
            else:
                BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                PTXSettingsDict[element.tag] = element.text

    try: BibleObject.filepathsNotYetLoaded.remove( settingsFilepath )
    except ValueError: logging.critical( f"PTX8 settings file seemed unexpected: {settingsFilepath}" )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"Got {len(PTXSettingsDict)} PTX8 settings entries:" )
    if BibleOrgSysGlobals.verbosityLevel > 3:
        for key in sorted(PTXSettingsDict):
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    {key}: {PTXSettingsDict[key]}" )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
        vPrint( 'Never', DEBUGGING_THIS_MODULE, '\nPTX8SettingsDict', len(PTXSettingsDict), PTXSettingsDict )
    return PTXSettingsDict
# end of loadPTX8ProjectData



def loadPTX8Languages( BibleObject, folderpath=None ) -> dict|None:
    """
    Load the something.ldml files (which are LDML XML files) and parse them into the dictionary PTXLanguages.

    LDML = Locale Data Markup Language (see http://unicode.org/reports/tr35/tr35-4.html)

    The files are in the main folder of the Bible unless a different folderpath is given.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8Languages()" )

    if folderpath is None: folderpath = BibleObject.sourceFilepath
    languageFilenames = []
    for something in os.listdir( folderpath ):
        somepath = os.path.join( folderpath, something )
        if os.path.isfile(somepath) and something.upper().endswith('.LDML'): languageFilenames.append( something )
    #if len(languageFilenames) > 1:
        #logging.error( f"Got more than one language file: {languageFilenames}" )
    if not languageFilenames: return

    PTXLanguages = {}

    for languageFilename in languageFilenames:
        assert languageFilename.endswith( '.ldml' )
        languageName = languageFilename[:-5] # Remove the .ldml
        assert languageName not in PTXLanguages

        languageFilepath = os.path.join( folderpath, languageFilename )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading language from {languageFilepath}…" )

        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
            thisLDMLFile = LDMLFile( folderpath, languageFilename )
            PTXLanguages[languageName] = thisLDMLFile.load()
        else:
            try:
                thisLDMLFile = LDMLFile( folderpath, languageFilename )
                PTXLanguages[languageName] = thisLDMLFile.load()
            except Exception as err:
                logging.error( f'LDMLFile load of {languageFilename} failed with {sys.exc_info()[0]} {err}' )

        try: BibleObject.filepathsNotYetLoaded.remove( languageFilepath )
        except ValueError: logging.critical( f"PTX8 language file seemed unexpected: {languageFilepath}" )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(PTXLanguages)} languages." )
    if BibleOrgSysGlobals.verbosityLevel > 3:
        for lgKey in PTXLanguages:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    {lgKey}:" )
            for key in PTXLanguages[lgKey]:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"      {key}: ({len(PTXLanguages[lgKey][key])}) {PTXLanguages[lgKey][key]}" )
    else: vPrint( 'Never', DEBUGGING_THIS_MODULE, '\nPTX8Languages', len(PTXLanguages), PTXLanguages )
    return PTXLanguages
# end of PTX8Bible.loadPTX8Languages



def loadPTX8Versifications( BibleObject, folderpath=None ) -> dict|None:
    """
    Load the versification files (which is a text file)
        and parse it into the dictionary PTXVersifications.

    The files are in the main folder of the Bible unless a different folderpath is given.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8Versifications()" )

    #versificationFilename = 'versification.vrs'
    #versificationFilepath = os.path.join( BibleObject.sourceFilepath, versificationFilename )
    #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading versification from {versificationFilepath}…" )

    #PTXVersifications = { 'VerseCounts':{}, 'Mappings':{}, 'Omitted':[] }

    if folderpath is None: folderpath = BibleObject.sourceFilepath
    versificationFilenames = []
    for something in os.listdir( folderpath ):
        somepath = os.path.join( folderpath, something )
        if os.path.isfile(somepath) and something.upper().endswith('.VRS'): versificationFilenames.append( something )
    #if len(versificationFilenames) > 1:
        #logging.error( f"Got more than one versification file: {versificationFilenames}" )
    if not versificationFilenames: return

    PTXVersifications = {}

    for versificationFilename in versificationFilenames:
        versificationName = versificationFilename[:-4] # Remove the .vrs

        versificationFilepath = os.path.join( folderpath, versificationFilename )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading versification from {versificationFilepath}…" )

        assert versificationName not in PTXVersifications
        PTXVersifications[versificationName] = {}

        lineCount = 0
        with open( versificationFilepath, 'rt', encoding='utf-8' ) as vFile: # Automatically closes the file when done
            for line in vFile:
                lineCount += 1
                if lineCount==1 and line[0]==BibleOrgSysGlobals.BOM:
                    logging.info( f"loadPTX8Versifications: Detected Unicode Byte Order Marker (BOM) in {versificationFilename}" )
                    line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
                if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
                if not line: continue # Just discard blank lines
                lastLine = line
                if line[0]=='#' and not line.startswith('#!'): continue # Just discard comment lines
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, versificationName, "versification line", repr(line) )

                if len(line)<7:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                        vPrint( 'Never', DEBUGGING_THIS_MODULE, f"Why was line #{lineCount} so short? {line!r}" )
                    continue

                if line.startswith( '#! -' ): # It's an excluded verse (or passage???)
                    assert line[7] == ' '
                    USFMBookCode = line[4:7]
                    BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode )
                    C,V = line[8:].split( ':', 1 )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "CV", repr(C), repr(V) )
                    if BibleOrgSysGlobals.debugFlag: assert C.isdigit() and V.isdigit()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Omitted {BBB} {C}:{V}" )
                    if 'Omitted' not in PTXVersifications[versificationName]:
                        PTXVersifications[versificationName]['Omitted'] = []
                    PTXVersifications[versificationName]['Omitted'].append( (BBB,C,V) )
                elif line[0] == '#': # It's a comment line
                    pass # Just ignore it
                elif line[0] == '-': # It's an excluded verse line -- similar to above
                    assert line[4] == ' '
                    USFMBookCode = line[1:4]
                    BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode )
                    C,V = line[5:].split( ':', 1 )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "CV", repr(C), repr(V) )
                    if BibleOrgSysGlobals.debugFlag: assert C.isdigit() and V.isdigit()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Omitted {BBB} {C}:{V}" )
                    if 'Omitted' not in PTXVersifications[versificationName]:
                        PTXVersifications[versificationName]['Omitted'] = []
                    PTXVersifications[versificationName]['Omitted'].append( (BBB,C,V) )
                elif '=' in line: # it's a verse mapping, e.g.,
                    left, right = line.split( ' = ', 1 )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "left", repr(left), 'right', repr(right) )
                    USFMBookCode1, USFMBookCode2 = left[:3], right[:3]
                    BBB1 = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode1 )
                    BBB2 = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode2 )
                    if 'Mappings' not in PTXVersifications[versificationName]:
                        PTXVersifications[versificationName]['Mappings'] = {}
                    PTXVersifications[versificationName]['Mappings'][BBB1+left[3:]] = BBB2+right[3:]
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTXVersifications[versificationName]['Mappings'] )
                else: # It's a verse count line, e.g., LAM 1:22 2:22 3:66 4:22 5:22
                    assert line[3] == ' '
                    USFMBookCode = line[:3]
                    #if USFMBookCode == 'ODA': USFMBookCode = 'ODE'
                    try:
                        BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode )
                        if 'VerseCounts' not in PTXVersifications[versificationName]:
                            PTXVersifications[versificationName]['VerseCounts'] = {}
                        PTXVersifications[versificationName]['VerseCounts'][BBB] = {}
                        for CVBit in line[4:].split():
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "CVBit", repr(CVBit) )
                            assert ':' in CVBit
                            C,V = CVBit.split( ':', 1 )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "CV", repr(C), repr(V) )
                            if BibleOrgSysGlobals.debugFlag: assert C.isdigit() and V.isdigit()
                            PTXVersifications[versificationName]['VerseCounts'][BBB][C] = V
                    except KeyError:
                        if line.split() != ['3ES','1:1']: # Paratext's obsolete code for 2ES (which has its own line) -- most files still have this dummy entry
                            logging.error( f"Unknown {versificationFilepath!r} USFM book code in loadPTX8Versifications from {USFMBookCode}" )

        try: BibleObject.filepathsNotYetLoaded.remove( versificationFilepath )
        except ValueError: logging.critical( f"PTX8 versification file seemed unexpected: {versificationFilepath}" )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(PTXVersifications)} versifications." )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
        vPrint( 'Never', DEBUGGING_THIS_MODULE, '\nPTXVersifications', len(PTXVersifications), PTXVersifications )
    return PTXVersifications
# end of PTX8Bible.loadPTX8Versifications



class PTX8Bible( Bible ):
    """
    Class to load and manipulate Paratext Bible bundles.

    The PTX8Bible object contains USFM 2/3 or enhanced USX BibleBooks.
        (i.e., there's not PTX8BibleBook object types.)
    """
    def __init__( self, givenFolderName, givenName=None, givenAbbreviation=None, encoding:str='utf-8', *, versification=None ) -> None:
        """
        Create the internal Paratext Bible object.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"PTX8Bible.__init__( {givenFolderName!r}, {givenName!r}, {givenAbbreviation!r}, {encoding!r} )" )

         # Setup and initialise the base class first
        Bible.__init__( self, versification=versification )
        self.objectNameString = 'Paratext-8 Bible object'
        self.objectTypeString = 'PTX8'

        self.sourceFolder, self.givenName, self.abbreviation, self.encoding = givenFolderName, givenName, givenAbbreviation, encoding # Remember our parameters

        # Now we can set our object variables
        self.name = self.givenName

        # Do a preliminary check on the readability of our folder
        if givenName:
            if not os.access( self.sourceFolder, os.R_OK ):
                logging.error( f"PTX8Bible: Folder '{self.sourceFolder}' is unreadable" )
            self.sourceFilepath = os.path.join( self.sourceFolder, self.givenName )
        else: self.sourceFilepath = self.sourceFolder
        if self.sourceFilepath and not os.access( self.sourceFilepath, os.R_OK ):
            logging.error( f"PTX8Bible: Folder '{self.sourceFilepath}' is unreadable" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "self.sourceFolder", self.sourceFolder )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "self.sourceFilepath", self.sourceFilepath )

        self.settingsFilepath = None
        self.filepathsNotYetLoaded = []
        self.conflicts = []

        # Create empty containers for loading the XML metadata files
        #projectUsersDict = self.PTXStyles = self.PTXVersification = self.PTXLanguage = None
    # end of PTX8Bible.__init__


    def preload( self ) -> None:
        """
        Loads the settings file if it can be found.
        Loads other metadata files that are provided.
        Tries to determine USFM filename pattern.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"preload() from {self.sourceFolder}" )
        if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.verbosityLevel > 2:
            assert self.sourceFolder

        #if self.suppliedMetadata is None: self.suppliedMetadata = {}

        def recurseFolder( folderpath, level=1 ) -> None:
            """
            """
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                fnPrint( DEBUGGING_THIS_MODULE, ('  '*level) + f"recurseFolder( {folderpath}, {level} )" )
            for something in os.listdir( folderpath ):
                somethingUPPER = something.upper()
                somepath = os.path.join( folderpath, something )
                if os.path.isfile( somepath ):
                    foundFiles.append( something ) # Adds even .BAK files, but result is not used much anyway!
                    if not somethingUPPER.endswith( '.BAK' ):
                        self.filepathsNotYetLoaded.append( somepath )
                elif os.path.isdir( somepath ):
                    foundFolders.append( something )
                    recurseFolder( somepath, level+1 ) # recursive call
                else: logging.error( f"preload: Not sure what {self.sourceFolder!r} is in {somepath}!" )
        # end of preload recurseFolder

        # Main code for preload
        # Do a preliminary check on the contents of our folder
        foundFiles, foundFolders = [], []
        recurseFolder( self.sourceFolder )
        if foundFolders:
            unexpectedFolders = []
            for folderName in foundFolders:
                #if folderName.startswith( 'Interlinear_'): continue
                #if folderName in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS: continue
                if folderName not in EXPECTED_FOLDER_NAMES:
                    unexpectedFolders.append( folderName )
            if unexpectedFolders:
                logging.warning( f"PTX8 preload: Surprised to see subfolders in {unexpectedFolders!r}: {self.sourceFolder}" )
        if not foundFiles:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"preload: Couldn't find any files in {self.sourceFolder!r}" )
            raise FileNotFoundError # No use continuing

        self.USFMFilenamesObject = USFMFilenames( self.sourceFolder )
        if BibleOrgSysGlobals.verbosityLevel > 3 or (BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE):
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USFMFilenamesObject", self.USFMFilenamesObject )

        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['PTX8'] = {}

        if self.settingsFilepath is None: # it might have been loaded first
            # Attempt to load the settings file
            #self.suppliedMetadata, self.settingsDict = {}, {}
            PTXSettingsDict = loadPTX8ProjectData( self, self.sourceFolder )
            if PTXSettingsDict:
                self.suppliedMetadata['PTX8']['Settings'] = PTXSettingsDict
                self.applySuppliedMetadata( 'PTX8' ) # Copy some to self.settingsDict

        #self.name = self.givenName
        #if self.name is None:
            #for field in ('FullName','Name',):
                #if field in self.settingsDict: self.name = self.settingsDict[field]; break
        #if not self.name: self.name = os.path.basename( self.sourceFolder )
        #if not self.name: self.name = os.path.basename( self.sourceFolder[:-1] ) # Remove the final slash
        #if not self.name: self.name = "USFM Bible"

        # Find the filenames of all our books
        self.maximumPossibleFilenameTuples = self.USFMFilenamesObject.getMaximumPossibleFilenameTuples() # Returns (BBB,filename) 2-tuples
        if not self.maximumPossibleFilenameTuples:
            self.USXFilenamesObject = USXFilenames(self.sourceFolder)
            self.maximumPossibleFilenameTuples = self.USXFilenamesObject.getConfirmedFilenameTuples()
        self.possibleFilenameDict = {}
        for BBB, filename in self.maximumPossibleFilenameTuples:
            self.availableBBBs.add( BBB )
            self.possibleFilenameDict[BBB] = filename

        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
            # Load the paratext metadata (and stop if any of them fail)
            self.loadPTX8Autocorrects() # from text file (if it exists)
            self.loadPTX8BooksNames() # from XML (if it exists)
            self.loadPTX8Canons() # from XML (if it exists)
            self.loadPTX8CheckingStatus() # from XML (if it exists)
            self.loadPTX8CommentTags() # from XML (if they exist)
            self.loadPTX8DerivedTranslationStatus() # from XML (if it exists)
            result = loadPTX8Languages( self ) # from LDML file(s)
            if result: self.suppliedMetadata['PTX8']['Languages'] = result
            self.loadPTX8Lexicon() # from XML (if it exists)
            self.loadPTX8Licence() # from JSON file (if it exists)
            self.loadPTX8Notes() # from XML (if they exist)
            self.loadPTX8TermRenderings() # from XML (if they exist)
            self.loadPTX8ParallelPassageStatus() # from XML (if it exists)
            self.loadPTX8ProjectBiblicalTerms() # from XML (if it exists)
            self.loadPTX8ProjectProgress() # from XML (if it exists)
            self.loadPTX8ProjectProgressCSV() # from text file (if it exists)
            self.loadPTX8ProjectUserAccess() # from XML (if it exists)
            self.loadPTX8PrintConfig()  # from XML (if it exists)
            self.loadPTX8SpellingStatus() # from XML (if it exists)
            self.loadPTX8Styles() # from text files (if they exist)
            self.loadPTX8PrintDraftChanges() # from text file (if it exists)
            self.loadUniqueId() # Text file
            result = loadPTX8Versifications( self ) # from text file (if it exists)
            if result: self.suppliedMetadata['PTX8']['Versifications'] = result
            self.loadPTX8WordAnalyses() # from XML (if it exists)
        else: # normal operation
            # Put all of these in try blocks so they don't crash us if they fail
            try: self.loadUniqueId() # Text file
            except Exception as err: logging.error( f'loadUniqueId failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8BooksNames() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8BooksNames failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8ProjectUserAccess() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8ProjectUserAccess failed with {sys.exc_info()[0]} {err}' )
            try:
                result = loadPTX8Languages( self ) # from LDML file(s)
                if result: self.suppliedMetadata['PTX8']['Languages'] = result
            except Exception as err: logging.error( f'loadPTX8Languages failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8Lexicon() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8Lexicon failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8SpellingStatus() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8SpellingStatus failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8WordAnalyses() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8WordAnalyses failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8Canons() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8Canons failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8CheckingStatus() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8CheckingStatus failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8CommentTags() # from XML (if they exist)
            except Exception as err: logging.error( f'loadPTX8CommentTags failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8DerivedTranslationStatus() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8DerivedTranslationStatus failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8Notes() # from XML (if they exist) but we don't do the CommentTags.xml file yet
            except Exception as err: logging.error( f'loadPTX8Notes failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8TermRenderings() # from XML (if they exist)
            except Exception as err: logging.error( f'loadPTX8TermRenderings failed with {sys.exc_info()[0]} {err}' )
            try:self.loadPTX8ParallelPassageStatus() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8ParallelPassageStatus failed with {sys.exc_info()[0]} {err}' )
            try:self.loadPTX8ProjectBiblicalTerms() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8ProjectBiblicalTerms failed with {sys.exc_info()[0]} {err}' )
            try:self.loadPTX8ProjectProgress() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8ProjectProgress failed with {sys.exc_info()[0]} {err}' )
            try:self.loadPTX8ProjectProgressCSV() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8ProjectProgressCSV failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8PrintConfig() # from XML (if it exists)
            except Exception as err: logging.error( f'loadPTX8PrintConfig failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8Autocorrects() # from text file (if it exists)
            except Exception as err: logging.error( f'loadPTX8Autocorrects failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8Styles() # from text files (if they exist)
            except Exception as err: logging.error( f'loadPTX8Styles failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8PrintDraftChanges() # from text files (if they exist)
            except Exception as err: logging.error( f'loadPTX8PrintDraftChanges failed with {sys.exc_info()[0]} {err}' )
            try:
                result = loadPTX8Versifications( self ) # from text file (if it exists)
                if result: self.suppliedMetadata['PTX8']['Versifications'] = result
            except Exception as err: logging.error( f'loadPTX8Versifications failed with {sys.exc_info()[0]} {err}' )
            try: self.loadPTX8Licence() # from JSON file (if it exists)
            except Exception as err: logging.error( f'loadPTX8Licence failed with {sys.exc_info()[0]} {err}' )

        self.preloadDone = True
    # end of PTX8Bible.preload


    def loadPTX8Autocorrects( self ) -> None:
        """
        Load the AutoCorrect.txt file (which is a text file)
            and parse it into the ordered dictionary PTXAutocorrects.

        These lines use --> as the main operator.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8Autocorrects()" )

        autocorrectFilename = 'AutoCorrect.txt'
        autocorrectFilepath = os.path.join( self.sourceFilepath, autocorrectFilename )
        if not os.path.exists( autocorrectFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading autocorrect from {autocorrectFilepath}…" )
        PTXAutocorrects = {}

        lineCount = 0
        with open( autocorrectFilepath, 'rt', encoding='utf-8' ) as vFile: # Automatically closes the file when done
            for line in vFile:
                lineCount += 1
                if lineCount==1 and line[0]==BibleOrgSysGlobals.BOM:
                    logging.info( f"loadPTX8Autocorrects: Detected Unicode Byte Order Marker (BOM) in {autocorrectFilename}" )
                    line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
                if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
                if not line: continue # Just discard blank lines
                lastLine = line
                if line[0]=='#': continue # Just discard comment lines
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Autocorrect line", repr(line) )

                if BibleOrgSysGlobals.verbosityLevel > 0:
                    if len(line)<4:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Why was PTX8 autocorrect line #{lineCount} so short? {line!r}" )
                        continue
                    if len(line)>6:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Why was PTX8 autocorrect line #{lineCount} so long? {line!r}" )

                if '-->' in line:
                    bits = line.split( '-->', 1 )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'bits', bits )
                    PTXAutocorrects[bits[0]] = bits[1]
                else: logging.error( f"Invalid {line!r} autocorrect line in PTX8Bible.loading autocorrect" )

        try: self.filepathsNotYetLoaded.remove( autocorrectFilepath )
        except ValueError: logging.critical( f"PTX8 autocorrect file seemed unexpected: {autocorrectFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(PTXAutocorrects)} autocorrect elements." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, '\nPTXAutocorrects', len(PTXAutocorrects), PTXAutocorrects )
        if PTXAutocorrects: self.suppliedMetadata['PTX8']['Autocorrects'] = PTXAutocorrects
    # end of PTX8Bible.loadPTX8Autocorrects


    def loadPTX8BooksNames( self ) -> None:
        """
        Load the BookNames.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8BooksNames()" )

        bookNamesFilepath = os.path.join( self.sourceFilepath, 'BookNames.xml' )
        if not os.path.exists( bookNamesFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading books names data from {bookNamesFilepath}…" )
        self.XMLTree = ElementTree().parse( bookNamesFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        booksNamesDict = {}
        #loadErrors:list[str] = []

        # Find the main container
        if self.XMLTree.tag=='BookNames':
            treeLocation = f"PTX8 {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Now process the actual book data
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                if element.tag == 'book':
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )

                    bnCode = bnAbbr = bnShort = bnLong = None
                    for attrib,value in element.items():
                        if attrib=='code': bnCode = value
                        elif attrib=='abbr': bnAbbr = value
                        elif attrib=='short': bnShort = value
                        elif attrib=='long': bnLong = value
                        else:
                            logging.error( f"Unprocessed {treeLocation!r} attribute ({attrib}) in {value}" )
                            countNotKeptAttribute( element, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bnCode, booksNamesDict[bnCode] )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert len(bnCode)==3
                    try: BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( bnCode )
                    except:
                        logging.warning( f"loadPTX8BooksNames can't find BOS code for PTX8 {bnCode!r} book" )
                        BBB = bnCode # temporarily use their code
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert BBB not in booksNamesDict
                    booksNamesDict[BBB] = (bnCode,bnAbbr,bnShort,bnLong,)
                else:
                    logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        else:
            logging.critical( f"Unrecognised PTX8 bookname settings tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( bookNamesFilepath )
        except ValueError: logging.critical( f"PTX8 books names file seemed unexpected: {bookNamesFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(booksNamesDict)} book names." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "\nbooksNamesDict", len(booksNamesDict), booksNamesDict )
        if booksNamesDict: self.suppliedMetadata['PTX8']['BooksNames'] = booksNamesDict
    # end of PTX8Bible.loadPTX8BooksNames


    def loadPTX8Lexicon( self ) -> None:
        """
        Load the Lexicon.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8Lexicon()" )

        lexiconFilepath = os.path.join( self.sourceFilepath, 'Lexicon.xml' )
        if not os.path.exists( lexiconFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading project lexicon data from {lexiconFilepath}…" )
        self.XMLTree = ElementTree().parse( lexiconFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        lexiconDict = { 'Entries':{} }
        #loadErrors:list[str] = []

        def processLexiconItem( element, treeLocation ) -> None:
            """
            """
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                fnPrint( DEBUGGING_THIS_MODULE, "processLexiconItem()" )

            # Now process the actual items
            for subelement in element:
                elementLocation = subelement.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )

                # Now process the subelements
                if subelement.tag == 'Lexeme':
                    BibleOrgSysGlobals.checkXMLNoText( subelement, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, elementLocation )
                    # Process the attributes
                    lexemeType = lexemeForm = lexemeHomograph = None
                    for attrib,value in subelement.items():
                        if attrib=='Type': lexemeType = value
                        elif attrib=='Form': lexemeForm = value
                        elif attrib=='Homograph': lexemeHomograph = value
                        else:
                            logging.error( f"Unprocessed {elementLocation!r} attribute ({attrib}) in {value}" )
                            countNotKeptAttribute( subelement, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Lexeme {lexemeType} form={lexemeHomograph!r} homograph={lexemeForm}" )
                    assert lexemeType in ( 'Word', 'Phrase', 'Stem', 'Prefix' )
                    if lexemeType not in lexiconDict['Entries']: lexiconDict['Entries'][lexemeType] = {}
                    assert lexemeForm not in lexiconDict['Entries'][lexemeType]
                    lexiconDict['Entries'][lexemeType][lexemeForm] = { 'Homograph':lexemeHomograph, 'senseIDs':{} }
                elif subelement.tag == 'Entry': # Can't see any reason to save this level
                    BibleOrgSysGlobals.checkXMLNoText( subelement, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, elementLocation )
                    for sub2element in subelement:
                        sublocation = sub2element.tag + ' in ' + elementLocation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                        if sub2element.tag == 'Sense':
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sublocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sublocation )
                            # Process the attributes first
                            senseID = None
                            for attrib,value in sub2element.items():
                                if attrib=='Id': senseID = value
                                else:
                                    logging.error( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                    countNotKeptAttribute( sub2element, attrib )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'senseID={senseID!r}' )
                            assert senseID and senseID not in lexiconDict['Entries'][lexemeType][lexemeForm]['senseIDs']
                            for sub3element in sub2element:
                                sub2location = sub3element.tag + ' in ' + sublocation
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Processing {sub2location}…" )
                                if sub3element.tag == 'Gloss':
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub2location )
                                    BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub2location )
                                    # Process the attributes first
                                    glossLanguage = None
                                    for attrib,value in sub3element.items():
                                        if attrib=='Language': glossLanguage = value
                                        else:
                                            logging.error( f"Unprocessed {sub2location!r} attribute ({attrib}) in {value}" )
                                            countNotKeptAttribute( sub3element, attrib )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag} sub3element '{sub3element.text}' in {sub2location}" )
                                    countNotKeptElement( sub3element )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                assert senseID not in lexiconDict['Entries'][lexemeType][lexemeForm]['senseIDs']
                                lexiconDict['Entries'][lexemeType][lexemeForm]['senseIDs'][senseID] = (sub3element.text, glossLanguage)
                        else:
                            logging.error( f"Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sublocation}" )
                            countNotKeptElement( sub2element )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                else:
                    logging.error( f"Unprocessed {subelement.tag} subelement in {elementLocation}" )
                    countNotKeptElement( subelement )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  returning", lexiconDict['Entries'][lexemeType][lexemeForm] )
        # end of processLexiconItem


        # Find the main container
        if self.XMLTree.tag == 'Lexicon':
            treeLocation = f"PTX8 {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Now process the actual entries
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )

                # Now process the subelements
                if element.tag in ( 'Language', 'FontName', 'FontSize', ):
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )
                    lexiconDict[element.tag] = element.text
                elif element.tag == 'Analyses':
                    BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )
                elif element.tag == 'Entries':
                    BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )
                    for subelement in element:
                        sublocation = subelement.tag + ' in ' + elementLocation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                        if subelement.tag == 'item':
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation )
                            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )
                            processLexiconItem( subelement, sublocation )
                        else:
                            logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                else:
                    logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        else:
            logging.critical( f"Unrecognised PTX8 lexicon tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( lexiconFilepath )
        except ValueError: logging.critical( f"PTX8 lexicon file seemed unexpected: {lexiconFilepath}" )

        if BibleOrgSysGlobals.verbosityLevel > 2:
            totalEntries = 0
            for lType in lexiconDict['Entries']: totalEntries += len( lexiconDict['Entries'][lType] )
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Loaded {len(lexiconDict['Entries'])} lexicon types ({totalEntries:,} total entries)." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "\nlexiconDict", len(lexiconDict), lexiconDict )
        if lexiconDict: self.suppliedMetadata['PTX8']['Lexicon'] = lexiconDict
    # end of PTX8Bible.loadPTX8Lexicon


    def loadPTX8ProjectUserAccess( self ) -> None:
        """
        Load the ProjectUsers.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8ProjectUserAccess()" )

        projectUsersFilepath = os.path.join( self.sourceFilepath, 'ProjectUserAccess.xml' )
        if not os.path.exists( projectUsersFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading project user data from {projectUsersFilepath}…" )
        self.XMLTree = ElementTree().parse( projectUsersFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        projectUsersDict = {}
        #loadErrors:list[str] = []

        # Find the main container
        if self.XMLTree.tag=='ProjectUserAccess':
            treeLocation = f"PTX8 {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Process the attributes first
            peerSharingFlag = None
            for attrib,value in self.XMLTree.items():
                if attrib=='PeerSharing': peerSharingFlag = getFlagFromAttribute( attrib, value )
                else:
                    logging.error( f"Unprocessed {treeLocation!r} attribute ({attrib}) in {value}" )
                    countNotKeptAttribute( self.XMLTree, attrib )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            projectUsersDict['PeerSharingFlag'] = peerSharingFlag

            # Now process the actual entries
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )

                # Now process the subelements
                if element.tag == 'User':
                    # Process the user attributes first
                    userName = firstUserFlag = unregisteredUserFlag = None
                    for attrib,value in element.items():
                        if attrib=='UserName': userName = value
                        elif attrib=='FirstUser': firstUserFlag = getFlagFromAttribute( attrib, value )
                        elif attrib=='UnregisteredUser': unregisteredUserFlag = getFlagFromAttribute( attrib, value )
                        else:
                            logging.error( f"Unprocessed {treeLocation!r} attribute ({attrib}) in {value}" )
                            countNotKeptAttribute( element, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if 'Users' not in projectUsersDict: projectUsersDict['Users'] = {}
                    assert userName not in projectUsersDict['Users'] # no duplicates allowed presumably
                    projectUsersDict['Users'][userName] = {}
                    projectUsersDict['Users'][userName]['FirstUserFlag'] = firstUserFlag
                    projectUsersDict['Users'][userName]['UnregisteredUserFlag'] = unregisteredUserFlag

                    for subelement in element:
                        sublocation = subelement.tag + ' in ' + elementLocation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )

                        if subelement.tag in ('Role', 'AllBooks', ):
                            BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                            if BibleOrgSysGlobals.debugFlag: assert subelement.text # These can be blank!
                            assert subelement.tag not in projectUsersDict['Users'][userName]
                            projectUsersDict['Users'][userName][subelement.tag] = subelement.text
                        elif subelement.tag in ('Books','AutomaticBooks',):
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation )
                            if subelement.tag not in projectUsersDict['Users'][userName]:
                                projectUsersDict['Users'][userName][subelement.tag] = []
                            for sub2element in subelement:
                                sub2location = sub2element.tag + ' in ' + sublocation
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub2location}…" )
                                BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2location )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location )
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location )
                                if sub2element.tag == 'Book':
                                    bookID = None
                                    for attrib,value in sub2element.items():
                                        if attrib=='Id': bookID = value
                                        else:
                                            logging.error( f"Unprocessed {sub2location!r} attribute ({attrib}) in {value}" )
                                            countNotKeptAttribute( sub2element, attrib )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    projectUsersDict['Users'][userName][subelement.tag].append( bookID )
                                else:
                                    logging.error( f"Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub2location}" )
                                    countNotKeptElement( sub2element )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        elif subelement.tag in ('Permissions','AutomaticPermissions',):
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation )
                            if subelement.tag not in projectUsersDict['Users'][userName]:
                                projectUsersDict['Users'][userName][subelement.tag] = {}
                            for sub2element in subelement:
                                sub2location = sub2element.tag + ' in ' + sublocation
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub2location}…" )
                                BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2location )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location )
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location )
                                if sub2element.tag == 'Permission':
                                    permissionType = grantedFlag = None
                                    for attrib,value in sub2element.items():
                                        if attrib=='Type':
                                            permissionType = value
                                            if DEBUGGING_THIS_MODULE:
                                                assert permissionType in ('TermsList','Renderings','Spellings','Passages','Progress',)
                                        elif attrib=='Granted': grantedFlag = getFlagFromAttribute( attrib, value )
                                        else:
                                            logging.error( f"Unprocessed {sub2location!r} attribute ({attrib}) in {value}" )
                                            countNotKeptAttribute( sub2element, attrib )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    projectUsersDict['Users'][userName][subelement.tag][permissionType] = grantedFlag
                                else:
                                    logging.error( f"Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub2location}" )
                                    countNotKeptElement( sub2element )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        else:
                            logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                else:
                    logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        else:
            logging.critical( f"Unrecognised PTX8 project users settings tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( projectUsersFilepath )
        except ValueError: logging.critical( f"PTX8 project users file seemed unexpected: {projectUsersFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(projectUsersDict['Users'])} project users." )
        if DEBUGGING_THIS_MODULE:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nprojectUsersDict", len(projectUsersDict), projectUsersDict )
            for somekey in projectUsersDict:
                if somekey == 'Users':
                    for userKey in projectUsersDict['Users']: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n   User', userKey, projectUsersDict['Users'][userKey] )
                else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n  ', somekey, projectUsersDict[somekey] )
        if projectUsersDict: self.suppliedMetadata['PTX8']['ProjectUsers'] = projectUsersDict
    # end of PTX8Bible.loadPTX8ProjectUserAccess


    def loadPTX8Canons( self ) -> None:
        """
        Load the Canons.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8Canons()" )

        canonsFilepath = os.path.join( self.sourceFilepath, 'Canons.xml' )
        if not os.path.exists( canonsFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading canons data from {canonsFilepath}…" )
        self.XMLTree = ElementTree().parse( canonsFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        canonsDict = {}
        #loadErrors:list[str] = []

        # Find the main container
        if self.XMLTree.tag == 'Canons':
            treeLocation = f"PTX8 {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation, 'CA01' )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation, 'CA02' )

            # Process the attributes first
            nextId = None
            for attrib,value in self.XMLTree.items():
                if attrib=='NextId': nextId = value
                else:
                    logging.error( f"Unprocessed {treeLocation!r} attribute ({attrib}) in {value}" )
                    countNotKeptAttribute( self.XMLTree, attrib )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

            # Now process the actual entries
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )

                # Now process the subelements
                if element.tag == 'Canon':
                    BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )

                    tempDict = {}

                    # Process the canon attributes
                    Id = defaultFlag = Psa151inPsaFlag = LjeInBarFlag = DagPartialFlag = None
                    for attrib,value in element.items():
                        if attrib=='Id': Id = value
                        elif attrib=='Default': defaultFlag = getFlagFromAttribute( attrib, value )
                        elif attrib=='Psa151inPsa': Psa151inPsaFlag = getFlagFromAttribute( attrib, value )
                        elif attrib=='LjeInBar': LjeInBarFlag = getFlagFromAttribute( attrib, value )
                        elif attrib=='DagPartial': DagPartialFlag = getFlagFromAttribute( attrib, value )
                        else:
                            logging.error( f"Unprocessed {treeLocation!r} attribute ({attrib}) in {value}" )
                            countNotKeptAttribute( element, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    tempDict['DefaultFlag'] = defaultFlag
                    tempDict['Psa151inPsaFlag'] = Psa151inPsaFlag
                    tempDict['LjeInBarFlag'] = LjeInBarFlag
                    tempDict['DagPartialFlag'] = DagPartialFlag

                    bookList = []
                    for subelement in element:
                        sublocation = subelement.tag + ' in ' + elementLocation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )

                        if subelement.tag in ( 'Name', 'NameLocal', 'Abbreviation', 'AbbreviationLocal', 'Description', 'DescriptionLocal', ):
                            if BibleOrgSysGlobals.debugFlag: assert subelement.text # These can be blank!
                            assert subelement.tag not in tempDict
                            tempDict[subelement.tag] = subelement.text
                        elif subelement.tag == 'Book':
                            BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( subelement.text )
                            bookList.append( BBB )
                        else:
                            logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if bookList:
                        assert 'BookList' not in tempDict
                        tempDict['BookList'] = bookList
                else:
                    logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                assert Id not in canonsDict
                canonsDict[Id] = tempDict
        else:
            logging.critical( f"Unrecognised PTX8 checking tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( canonsFilepath )
        except ValueError: logging.critical( f"PTX8 checking status file seemed unexpected: {canonsFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(canonsDict):,} canons." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "\ncanonsDict", len(canonsDict), canonsDict )
        #for something in canonsDict:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n  {something} = {canonsDict[something]}" )
        if canonsDict: self.suppliedMetadata['PTX8']['Canons'] = canonsDict
    # end of PTX8Bible.loadPTX8Canons


    def loadPTX8CheckingStatus( self ) -> None:
        """
        Load the CheckingStatus.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8CheckingStatus()" )

        checkingStatusFilepath = os.path.join( self.sourceFilepath, 'CheckingStatus.xml' )
        if not os.path.exists( checkingStatusFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading checking status data from {checkingStatusFilepath}…" )
        self.XMLTree = ElementTree().parse( checkingStatusFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        checkingStatusByBookDict, checkingStatusByCheckDict = {}, {}
        #loadErrors:list[str] = []

        # Find the main container
        if self.XMLTree.tag == 'CheckingStatuses':
            treeLocation = f"PTX8 {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Now process the actual entries
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )

                # Now process the subelements
                if element.tag == 'CheckingStatus':
                    tempDict = {}
                    for subelement in element:
                        sublocation = subelement.tag + ' ' + elementLocation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )
                        if subelement.tag in ( 'BookName', 'Check', 'MD5', 'Date', 'Errors', 'DeniedErrors', ):
                            if BibleOrgSysGlobals.debugFlag: assert subelement.text # These can be blank!
                            assert subelement.tag not in tempDict
                            tempDict[subelement.tag] = subelement.text
                        else:
                            logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert tempDict and 'BookName' in tempDict and 'Check' in tempDict
                    bn, chk = tempDict['BookName'], tempDict['Check']
                    del tempDict['BookName'], tempDict['Check']
                    if bn not in checkingStatusByBookDict: checkingStatusByBookDict[bn] = {}
                    if chk not in checkingStatusByCheckDict: checkingStatusByCheckDict[chk] = {}
                    assert chk not in checkingStatusByBookDict[bn] # Duplicates not expected
                    checkingStatusByBookDict[bn][chk] = tempDict
                    assert bn not in checkingStatusByCheckDict[chk] # Duplicates not expected
                    checkingStatusByCheckDict[chk][bn] = tempDict # Saved both ways
                else:
                    logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        else:
            logging.critical( f"Unrecognised PTX8 checking tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( checkingStatusFilepath )
        except ValueError: logging.critical( f"PTX8 checking status file seemed unexpected: {checkingStatusFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(checkingStatusByBookDict):,} checking status books." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(checkingStatusByCheckDict):,} checking status checks." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
            dPrint( 'Never', DEBUGGING_THIS_MODULE, "\ncheckingStatusByBookDict", len(checkingStatusByBookDict), checkingStatusByBookDict )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
            dPrint( 'Never', DEBUGGING_THIS_MODULE, "\ncheckingStatusByCheckDict", len(checkingStatusByCheckDict), checkingStatusByCheckDict )
        #for something in checkingStatusDict:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n  {something} = {checkingStatusDict[something]}" )
        if checkingStatusByBookDict: self.suppliedMetadata['PTX8']['CheckingStatusByBook'] = checkingStatusByBookDict
        if checkingStatusByCheckDict: self.suppliedMetadata['PTX8']['CheckingStatusByCheck'] = checkingStatusByCheckDict
    # end of PTX8Bible.loadPTX8CheckingStatus


    def loadPTX8CommentTags( self ) -> None:
        """
        Load the CommentTags_*.xml files (if they exist) and parse them into the dictionary self.suppliedMetadata['PTX8'].
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8CommentTags()" )

        commentTagFilepath = os.path.join( self.sourceFilepath, 'CommentTags.xml' )
        if not os.path.exists( commentTagFilepath ): return

        commentTagDict = {}
        #loadErrors:list[str] = []

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading comment tags from {commentTagFilepath}…" )

        self.XMLTree = ElementTree().parse( commentTagFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        # Find the main container
        if self.XMLTree.tag == 'TagList':
            treeLocation = f"PTX8 {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Now process the actual entries
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, elementLocation )

                # Now process the subelements
                if element.tag == 'Tag':
                    BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                    # Process the tag attributes
                    Id = name = icon = creatorResolveFlag = None
                    for attrib,value in element.items():
                        if attrib=='Id': Id = value
                        elif attrib=='Name': name = value
                        elif attrib=='Icon': icon = value
                        elif attrib=='CreatorResolve': creatorResolveFlag = getFlagFromAttribute( attrib, value )
                        else:
                            logging.error( f"Unprocessed {treeLocation!r} attribute ({attrib}) in {value}" )
                            countNotKeptAttribute( element, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    commentTagDict[element.tag] = { 'Id':Id, 'Name':name, 'Icon':icon, 'CreatorResolve':creatorResolveFlag }
                elif element.tag == 'LastUsedID':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                    commentTagDict[element.tag] = element.text
                else:
                    logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        else:
            logging.critical( f"Unrecognised PTX8 comment tag list tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( commentTagFilepath )
        except ValueError: logging.critical( f"PTX8 comment tag file seemed unexpected: {commentTagFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(commentTagDict)} comment tags." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "\ncommentTagDict", len(commentTagDict), commentTagDict )
        if commentTagDict: self.suppliedMetadata['PTX8']['CommentTags'] = commentTagDict
    # end of PTX8Bible.loadPTX8CommentTags


    def loadPTX8DerivedTranslationStatus( self ) -> None:
        """
        Load the DerivedTranslationStatus.xml file (if it exists)
            and parse it into the dictionary self.suppliedMetadata.

        This is usually used for a project like a back translation or daughter translation.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8DerivedTranslationStatus()" )

        derivedTranslationStatusFilepath = os.path.join( self.sourceFilepath, 'DerivedTranslationStatus.xml' )
        if not os.path.exists( derivedTranslationStatusFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading derived translation status data from {derivedTranslationStatusFilepath}…" )
        self.XMLTree = ElementTree().parse( derivedTranslationStatusFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        derivedTranslationStatusByBookDict = {}
        #loadErrors:list[str] = []

        # Find the main container
        if self.XMLTree.tag == 'DerivedTranslationVerseList':
            treeLocation = f"PTX8 {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Now process the actual entries
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, elementLocation )

                # Now process the subelements
                if element.tag == 'Verse':

                    # Process the entry attributes first
                    referenceString = derivedCode = None
                    for attrib,value in element.items():
                        if attrib=='ref': referenceString = value
                        elif attrib=='derived': derivedCode = value
                        else:
                            logging.error( f"Unprocessed {treeLocation!r} attribute ({attrib}) in {value}" )
                            countNotKeptAttribute( element, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert referenceString.count( ' ' ) == 1
                    assert referenceString.count( ':' ) == 1
                    assert len(derivedCode) == 8
                    ptBookCode, CV = referenceString.split( ' ', 1 )
                    C, V = CV.split( ':', 1 )

                    BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( ptBookCode )
                    if BBB not in derivedTranslationStatusByBookDict:
                        derivedTranslationStatusByBookDict[BBB] = {}

                    derivedFrom = element.text
                    derivedTranslationStatusByBookDict[BBB][(C,V)] = (derivedCode,derivedFrom)
                else:
                    logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        else:
            logging.critical( f"Unrecognised PTX8 derived translation tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictDerivedTranslationFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( derivedTranslationStatusFilepath )
        except ValueError: logging.critical( f"PTX8 derived translation status file seemed unexpected: {derivedTranslationStatusFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(derivedTranslationStatusByBookDict):,} derived translation status books." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
            dPrint( 'Never', DEBUGGING_THIS_MODULE, "\nderivedTranslationStatusByBookDict", len(derivedTranslationStatusByBookDict), derivedTranslationStatusByBookDict )
        #for something in derivedTranslationStatusByBookDict:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n  {something} = {derivedTranslationStatusByBookDict[something]}" )
        if derivedTranslationStatusByBookDict:
            self.suppliedMetadata['PTX8']['DerivedTranslationStatusByBook'] = derivedTranslationStatusByBookDict
    # end of PTX8Bible.loadPTX8DerivedTranslationStatus


    def loadPTX8Licence( self ) -> None:
        """
        Load the license.json file and parse it into the dictionary.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8Licence()" )

        licenceFilename = 'license.json'
        licenceFilepath = os.path.join( self.sourceFilepath, licenceFilename )
        if not os.path.exists( licenceFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading PTX8 license from {licenceFilepath}…" )

        with open( licenceFilepath, 'rt', encoding='utf-8' ) as lFile: # Automatically closes the file when done
            licenceString = lFile.read()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "licenceString", licenceString )
        if licenceString[0]==BibleOrgSysGlobals.BOM:
            logging.info( f"loadPTX8Licence: Detected Unicode Byte Order Marker (BOM) in {licenceFilename}" )
            licenceString = licenceString[1:] # Remove the Unicode Byte Order Marker (BOM)
        jsonData = json.loads( licenceString )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "jsonData", jsonData )
        if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE: assert isinstance( jsonData, dict )

        try: self.filepathsNotYetLoaded.remove( licenceFilepath )
        except ValueError: logging.critical( f"PTX8 license file seemed unexpected: {licenceFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(jsonData)} license elements." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, '\nPTX8Licence', len(jsonData), jsonData )
        if jsonData: self.suppliedMetadata['PTX8']['Licence'] = jsonData
    # end of PTX8Bible.loadPTX8Licence


    def loadPTX8Notes( self ) -> None:
        """
        Load the Notes_*.xml files (if they exist) and parse them into the dictionary self.suppliedMetadata['PTX8'].
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8Notes()" )

        noteFilenames = []
        for something in os.listdir( self.sourceFilepath ):
            somethingUPPER = something.upper()
            somepath = os.path.join( self.sourceFilepath, something )
            if os.path.isfile(somepath) and somethingUPPER.startswith('NOTES_') and somethingUPPER.endswith('.XML'):
                noteFilenames.append( something )
        #if len(noteFilenames) > 1:
            #logging.error( f"Got more than one note file: {noteFilenames}" )
        if not noteFilenames: return

        notesDictByName, notesDictByThread = {}, {}
        #loadErrors:list[str] = []

        for noteFilename in noteFilenames:
            noterName = noteFilename[6:-4] # Remove the Notes_ and the .xml
            assert noterName not in notesDictByName
            notesDictByName[noterName] = []

            noteFilepath = os.path.join( self.sourceFilepath, noteFilename )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading notes from {noteFilepath}…" )

            self.XMLTree = ElementTree().parse( noteFilepath )
            if not len( self.XMLTree ):
                logging.info( f"Notes for {noterName} seems empty." )

            # Find the main container
            if self.XMLTree.tag == 'CommentList':
                treeLocation = f"PTX8 notes file ({self.XMLTree.tag}) for {noterName}"
                BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
                BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
                BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

                # Now process the actual entries
                for element in self.XMLTree:
                    elementLocation = element.tag + ' in ' + treeLocation
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )
                    BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )

                    # Now process the subelements
                    if element.tag == 'Comment':
                        # Process the user attributes first
                        thread = user = verseRef = language = date = None
                        for attrib,value in element.items():
                            if attrib=='Thread': thread = value
                            elif attrib=='User': user = value
                            elif attrib=='VerseRef': verseRef = value
                            elif attrib=='Language': language = value
                            elif attrib=='Date': date = value
                            else:
                                logging.error( f"Unprocessed {treeLocation!r} attribute ({attrib}) in {value}" )
                                countNotKeptAttribute( element, attrib )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        commentDict = { 'Noter':noterName, 'Thread':thread, 'User':user,
                                        'VerseRef':verseRef, 'Language':language, 'Date':date }

                        for subelement in element:
                            sublocation = subelement.tag + ' in ' + elementLocation
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, 'CM01' )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'CM02' )
                            assert subelement.tag not in commentDict # No duplicates please
                            if subelement.tag in ( 'AcceptedChangeXml', 'AssignedUser', 'BiblicalTermId',
                                            'ContextBefore', 'ContextAfter',
                                            'ConflictResolutionAction', 'ConflictType',
                                            'ExtraHeadingInfo', 'HideInTextWindow',
                                            'ReplyToUser', 'SelectedText', 'Status', 'StartPosition',
                                            'TagAdded', 'Type', 'Verse', ):
                                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                                commentDict[subelement.tag] = subelement.text # can be None
                            elif subelement.tag == 'Contents':
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "QQQ", BibleOrgSysGlobals.getFlattenedXML( subelement, sublocation ) )
                                #contentsText = ''
                                #if subelement.text: contentsText += subelement.text.lstrip()
                                #for sub2element in subelement:
                                    #sub2location = sub2element.tag + ' ' + sublocation
                                    #BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location )
                                    #BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location )
                                    #BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location )
                                    #if sub2element.text:
                                        #contentsText += f'<{sub2element.tag}>{sub2element.text}</{sub2element.tag}>'
                                    #else: contentsText += f'<{sub2element.tag}/>'
                                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'contentsText', repr(contentsText) )
                                commentDict[subelement.tag] = BibleOrgSysGlobals.getFlattenedXML( subelement, sublocation )
                            else:
                                logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                                countNotKeptElement( subelement )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #elif element.tag == 'ConflictType':assert False, "We want to stop here"
                    else:
                        logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                        countNotKeptElement( element )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "commentDict", commentDict )
                    if commentDict['ConflictType'] == 'verseText':
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{len(self.conflicts)+1}/ Noter: {noterName} @ {commentDict['VerseRef']} @ {commentDict['Date'].split('T',1)[0]}" )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Type: {commentDict['Type']}" )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  ConflictType: {commentDict['ConflictType']}" )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Status: {commentDict['Status']}" )
                        #try: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  ConflictResolutionAction: {commentDict['ConflictResolutionAction']}" )
                        #except KeyError: pass
                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  AcceptedChangeXml: {commentDict['AcceptedChangeXml']}" )
                        self.conflicts.append( commentDict )
                    notesDictByName[noterName].append( commentDict )
                    assert thread
                    if thread not in notesDictByThread: notesDictByThread[thread] = []
                    notesDictByThread[thread].append( commentDict )
            else:
                logging.critical( f"Unrecognised PTX8 {noterName} note/comment list tag: {self.XMLTree.tag}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nNotes for {noterName}: ({len(notesDictByName[noterName])}) {notesDictByName[noterName]}" )

            try: self.filepathsNotYetLoaded.remove( noteFilepath )
            except ValueError: logging.critical( f"PTX8 notes file seemed unexpected: {noteFilepath}" )

        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Checking {len(self.conflicts)} possible conflicts…" )
        for commentDict1 in self.conflicts.copy(): # Work on a copy since we modify it
            noterName = commentDict1['Noter']
            threadNumber = commentDict1['Thread']
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Have possible conflict thread {threadNumber} by {noterName}" )
            threadNotes = notesDictByThread[threadNumber]
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {threadNotes}" )
            for threadNoteDict in threadNotes:
                assert threadNoteDict['Thread'] == threadNumber
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {threadNoteDict['Noter']} status is {threadNoteDict['Status']}" )
                if threadNoteDict['Status'] == 'deleted': # Remove from conflicts
                    self.conflicts.remove( commentDict1 )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  removed!" )
                    break
        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Now have {len(self.conflicts)} remaining conflicts" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(notesDictByName)} noters." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "\nnotesDictByName", len(notesDictByName), notesDictByName )
        # Call this 'PTXNotes' rather than just 'Notes' which might just be a note on the particular version
        if notesDictByName: self.suppliedMetadata['PTX8']['PTXNotesByName'] = notesDictByName
        if notesDictByThread: self.suppliedMetadata['PTX8']['PTXNotesByThread'] = notesDictByThread
    # end of PTX8Bible.loadPTX8Notes


    def loadPTX8ParallelPassageStatus( self ) -> None:
        """
        Load the ParallelPassageStatus.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8ParallelPassageStatus()" )

        parallelPassageStatusFilepath = os.path.join( self.sourceFilepath, 'ParallelPassageStatus.xml' )
        if not os.path.exists( parallelPassageStatusFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading parallel passage status data from {parallelPassageStatusFilepath}…" )
        self.XMLTree = ElementTree().parse( parallelPassageStatusFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        parallelPassageStatusDict = {}
        #loadErrors:list[str] = []

        # Find the main container
        if self.XMLTree.tag == 'PassageStatus':
            treeLocation = f"PTX8 {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Now process the actual entries
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )

                # Now process the subelements
                if element.tag == 'Status':
                    BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )

                    # Process the status attributes first
                    passageKey = passageStatus = None
                    for attrib,value in element.items():
                        if attrib=='passageKey':
                            passageKey = value # A semicolon separated string of Bible references like "1CH 29:27;1KI 2:11;1CH 29:27"
                        elif attrib=='status':
                            passageStatus = value
                        else:
                            logging.error( f"Unprocessed {treeLocation!r} attribute ({attrib}) in {value}" )
                            countNotKeptAttribute( element, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert passageKey
                    assert passageKey not in parallelPassageStatusDict # no duplicates allowed presumably
                    parallelPassageStatusDict[passageKey] = {}
                    assert passageStatus in 'UF' # unfixed? fixed? uncertain? finished?
                    parallelPassageStatusDict[passageKey]['Status'] = passageStatus

                    for subelement in element:
                        sublocation = subelement.tag + ' ' + elementLocation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )
                        if subelement.tag == 'Content':
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BibleOrgSysGlobals.elementStr( subelement ) )
                            if passageStatus == 'U':
                                BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation )
                            else:
                                assert passageStatus == 'F'
                                assert subelement.text
                                assert subelement.tag not in parallelPassageStatusDict[passageKey]
                                parallelPassageStatusDict[passageKey][subelement.tag] = subelement.text
                        elif subelement.tag == 'History':
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BibleOrgSysGlobals.elementStr( subelement ) )
                            if passageStatus == 'U':
                                BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation )
                            else:
                                assert passageStatus == 'F'
                                if subelement.text:
                                    assert subelement.tag not in parallelPassageStatusDict[passageKey]
                                    parallelPassageStatusDict[passageKey][subelement.tag] = subelement.text
                        else:
                            logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                else:
                    logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        else:
            logging.critical( f"Unrecognised PTX8 parallel passage status tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( parallelPassageStatusFilepath )
        except ValueError: logging.critical( f"PTX8 parallel passage status file seemed unexpected: {parallelPassageStatusFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(parallelPassageStatusDict):,} parallel passage status entries." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "\nparallelPassageStatusDict", len(parallelPassageStatusDict), parallelPassageStatusDict )
        if parallelPassageStatusDict: self.suppliedMetadata['PTX8']['ParallelPassageStatus'] = parallelPassageStatusDict
    # end of PTX8Bible.loadPTX8ParallelPassageStatus


    def loadPTX8ProjectBiblicalTerms( self ) -> None:
        """
        Load the BiblicalTerms*.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata['PTX8'].
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8ProjectBiblicalTerms()" )

        projectBiblicalTermsFilepath = os.path.join( self.sourceFilepath, 'ProjectBiblicalTerms.xml' )
        if not os.path.exists( projectBiblicalTermsFilepath ): return

        projectBiblicalTermsDict = {}
        #loadErrors:list[str] = []

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading Biblical terms from {projectBiblicalTermsFilepath}…" )

        self.XMLTree = ElementTree().parse( projectBiblicalTermsFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        # Find the main container
        if self.XMLTree.tag=='BiblicalTermsList':
            treeLocation = f"PTX8 {self.XMLTree.tag} in project Biblical terms"
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Now process the actual entries
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )

                # Now process the elements
                if element.tag == 'Term':
                    termRenderingEntryDict = {}
                    BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )

                    termId =  None
                    for attrib,value in element.items():
                        if attrib=='Id': termId = value
                        else:
                            logging.error( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                            countNotKeptAttribute( element, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

                    for subelement in element:
                        sublocation = subelement.tag + ' ' + elementLocation
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )
                        assert element.tag not in termRenderingEntryDict # No duplicates please
                        if subelement.tag in ( 'Transliteration', 'Domain', 'Language', 'Category', 'Gloss', ):
                            BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                            termRenderingEntryDict[subelement.tag] = subelement.text
                        elif subelement.tag == 'References':
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation )
                            referenceList = []
                            for sub2element in subelement:
                                sub2location = sub2element.tag + ' in ' + sublocation
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub2location}…" )

                                if sub2element.tag == 'Verse':
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location )
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location )
                                    BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location )
                                    verseCode = sub2element.text
                                    assert len(verseCode) == 11
                                    assert verseCode.isdigit()
                                    referenceList.append( verseCode )
                                else:
                                    logging.error( f"Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub2location}" )
                                    countNotKeptElement( sub2element )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            if referenceList: termRenderingEntryDict['referenceList'] = referenceList
                        else:
                            logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert termId not in projectBiblicalTermsDict
                    projectBiblicalTermsDict[termId] = termRenderingEntryDict
                elif element.tag == 'Versification':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, elementLocation )
                    projectBiblicalTermsDict[element.tag] = element.text
                else:
                    logging.error( f"Unprocessed {element.tag} element '{element.text}' in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        else:
            logging.critical( f"Unrecognised PTX8 {versionName} project Biblical terms tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( projectBiblicalTermsFilepath )
        except ValueError: logging.critical( f"PTX8 project Biblical terms file seemed unexpected: {projectBiblicalTermsFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(projectBiblicalTermsDict)} project Biblical terms entries." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "\nprojectBiblicalTermsDict", len(projectBiblicalTermsDict), projectBiblicalTermsDict )
        #for someKey, someValue in projectBiblicalTermsDict.items():
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n  {someKey} = {someValue}" )
        if projectBiblicalTermsDict: self.suppliedMetadata['PTX8']['ProjectBiblicalTerms'] = projectBiblicalTermsDict
    # end of PTX8Bible.loadPTX8ProjectBiblicalTerms


    def loadPTX8ProjectProgress( self ) -> None:
        """
        Load the Progress*.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata['PTX8'].
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8ProjectProgress()" )

        projectProgressFilepath = os.path.join( self.sourceFilepath, 'ProjectProgress.xml' )
        if not os.path.exists( projectProgressFilepath ): return

        projectProgressDict = {}
        #loadErrors:list[str] = []

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading Progress from {projectProgressFilepath}…" )

        self.XMLTree = ElementTree().parse( projectProgressFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        # Find the main container
        if self.XMLTree.tag=='ProgressInfo':
            treeLocation = f"PTX8 {self.XMLTree.tag} in Project Progress"
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Now process the actual entries
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )
                assert element.tag not in projectProgressDict
                projectProgressDict[element.tag] = {}

                # Now process the subelements
                if element.tag == 'Stages':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                    stages = {}
                    for subelement in element:
                        sublocation = subelement.tag + ' in ' + elementLocation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                        BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )

                        if subelement.tag == 'Stage':
                            StageId = None
                            for attrib,value in subelement.items():
                                if attrib=='id': StageId = value
                                else:
                                    logging.error( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                    countNotKeptAttribute( subelement, attrib )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            stage = {}

                            for sub2element in subelement:
                                sub2location = sub2element.tag + ' in ' + sublocation
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub2location}…" )
                                BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2location )
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location )
                                assert sub2element.tag not in stage
                                stage[sub2element.tag] = {}

                                if sub2element.tag == 'BookStatus':
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location )
                                    for sub3element in sub2element:
                                        sub3location = sub3element.tag + ' in ' + sub2location
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub3location}…" )
                                        BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location )
                                        if sub3element.tag not in stage['BookStatus']:
                                            stage['BookStatus'][sub3element.tag] = {}

                                        if sub3element.tag == 'HiddenChapters':
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location )
                                            for sub4element in sub3element:
                                                sub4location = sub4element.tag + ' in ' + sub3location
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub4location}…" )
                                                BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4location )
                                                BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4location )
                                                BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4location )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4location )
                                                stage['BookStatus']['HiddenChapters'] = 'XXX'
                                        elif sub3element.tag == 'CompletedChapters':
                                            bookNum = None
                                            for attrib,value in sub3element.items():
                                                if attrib=='BookNum': bookNum = value
                                                else:
                                                    logging.error( f"Unprocessed sub3 {sub3location!r} attribute ({attrib}) in {value}" )
                                                    countNotKeptAttribute( sub3element, attrib )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

                                            for j,sub4element in enumerate( sub3element ):
                                                sub4location = sub4element.tag + ' in ' + sub3location
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub4location}…" )
                                                BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4location )
                                                BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4location )
                                                BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4location )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4location )

                                                if sub4element.tag == 'ChapRevId':
                                                    stage['BookStatus']['CompletedChapters'][bookNum] = ('ChapRevId',j+1,'XXX')
                                                else:
                                                    logging.error( f"Unprocessed {sub4element.tag} sub4element '{sub4element.text}' in {sub4location}" )
                                                    countNotKeptElement( sub4element )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub3element.tag} sub3element '{sub3element.text}' in {sub3location}" )
                                            countNotKeptElement( sub3element )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                elif sub2element.tag == 'TargetCompletionDateMap':
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location, 'TCDM11' )
                                    if stage['TargetCompletionDateMap']:
                                        logging.critical( f"Got extra TargetCompletionDateMap (ignored): {BibleOrgSysGlobals.elementStr(sub2element)}" )
                                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Had", stage['TargetCompletionDateMap'] )
                                        assert False, "We want to stop here"

                                    for sub3element in sub2element:
                                        sub3location = sub3element.tag + ' in ' + sub2location
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub3location}…" )
                                        BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location, 'TCDM21' )
                                        BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location, 'TCDM22' )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location, 'TCDM24' )
                                        if sub3element.tag == 'item':
                                            for sub4element in sub3element:
                                                sub4location = sub4element.tag + ' in ' + sub3location
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Processing {sub4location}…" )
                                                BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4location, 'INT11' )
                                                BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4location, 'INT12' )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4location, 'INT14' )
                                                if sub4element.tag in ('int','string'):
                                                    assert sub4element.tag not in stage['TargetCompletionDateMap']
                                                    stage['TargetCompletionDateMap'][sub4element.tag] = sub4element.text
                                                else:
                                                    logging.error( f"Unprocessed {sub4element.tag} sub4element '{sub4element.text}' in {sub4location}" )
                                                    countNotKeptElement( sub4element )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub3element.tag} sub3element '{sub3element.text}' in {sub3location}" )
                                            countNotKeptElement( sub3element )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                elif sub2element.tag == 'Task':
                                    taskId = None
                                    for attrib,value in sub2element.items():
                                        if attrib=='id': taskId = value
                                        else:
                                            logging.error( f"Unprocessed sub2 {sub2location!r} attribute ({attrib}) in {value}" )
                                            countNotKeptAttribute( sub2element, attrib )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

                                    taskDict = {}
                                    for sub3element in sub2element:
                                        sub3location = sub3element.tag + ' in ' + sub2location
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub3location}…" )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location )
                                        if sub3element.tag == 'Assignments':
                                            BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location )
                                            bookAbbrev = None
                                            for attrib,value in sub3element.items():
                                                if attrib=='book': bookAbbrev = value
                                                else:
                                                    logging.error( f"Unprocessed sub3 {sub3location!r} attribute ({attrib}) in {value}" )
                                                    countNotKeptAttribute( sub3element, attrib )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        elif sub3element.tag in ( 'Type', 'EasiestBooksVPD', 'EasyBooksVPD', 'ModerateBooksVPD', 'DifficultBooksVPD', 'Availability', ):
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location )
                                            taskDict[sub3element.tag] = sub3element.text
                                        elif sub3element.tag == 'AutoGrantEditRights':
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location )
                                            taskDict[sub3element.tag] = getFlagFromText( sub3element )
                                        elif sub3element.tag == 'Names':
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location )
                                            for sub4element in sub3element:
                                                sub4location = sub4element.tag + ' in ' + sub3location
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub4location}…" )
                                                BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4location )
                                                BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4location )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4location )
                                                if sub4element.tag == 'item':
                                                    for sub5element in sub4element:
                                                        sub5location = sub5element.tag + ' in ' + sub4location
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub5location}…" )
                                                        BibleOrgSysGlobals.checkXMLNoAttributes( sub5element, sub5location )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub5element, sub5location )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5location )
                                                        if sub5element.tag == 'string':
                                                            pass
                                                        else:
                                                            logging.error( f"Unprocessed {sub5element.tag} sub5element '{sub5element.text}' in {sub5location}" )
                                                            countNotKeptElement( sub5element )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub4element.tag} sub4element '{sub4element.text}' in {sub4location}" )
                                                    countNotKeptElement( sub4element )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        elif sub3element.tag == 'Descriptions':
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location )
                                        else:
                                            logging.error( f"Unprocessed {sub3element.tag} sub3element '{sub3element.text}' in {sub3location}" )
                                            countNotKeptElement( sub3element )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    if sub2element.tag not in stage:
                                        stage[sub2element.tag] = {}
                                    stage['Task'][taskId] = taskDict
                                elif sub2element.tag == 'Check':
                                    checkId = None
                                    for attrib,value in sub2element.items():
                                        if attrib=='id': checkId = value
                                        else:
                                            logging.error( f"Unprocessed sub2 {sub2location!r} attribute ({attrib}) in {value}" )
                                            countNotKeptAttribute( sub2element, attrib )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

                                    checkDict = {}
                                    for sub3element in sub2element:
                                        sub3location = sub3element.tag + ' in ' + sub2location
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub3location}…" )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location )
                                        if sub3element.tag == 'Assignments':
                                            BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location )
                                            bookAbbrev = None
                                            for attrib,value in sub3element.items():
                                                if attrib=='book': bookAbbrev = value
                                                else:
                                                    logging.error( f"Unprocessed sub3 {sub3location!r} attribute ({attrib}) in {value}" )
                                                    countNotKeptAttribute( sub3element, attrib )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            if sub3element.tag not in checkDict: checkDict[sub3element.tag] = []
                                            checkDict[sub3element.tag].append( bookAbbrev )
                                        elif sub3element.tag in ( 'Type', ):
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location )
                                            checkDict[sub3element.tag] = sub3element.text
                                        elif sub3element.tag == 'AutoGrantEditRights':
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location )
                                            checkDict[sub3element.tag] = getFlagFromText( sub3element )
                                        elif sub3element.tag in ( 'BasicCheckType', 'PostponedBooks', ):
                                            BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location )
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location )
                                            pass
                                        else:
                                            logging.error( f"Unprocessed {sub3element.tag} sub3element '{sub3element.text}' in {sub3location}" )
                                            countNotKeptElement( sub3element )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    if sub2element.tag not in stage:
                                        stage[sub2element.tag] = {}
                                    stage['Check'][checkId] = checkDict
                                elif sub2element.tag == 'Names':
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location )
                                    namesDict = []
                                    for sub3element in sub2element:
                                        sub3location = sub3element.tag + ' in ' + sub2location
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub3location}…" )
                                        BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location )
                                        BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location )
                                        if sub3element.tag == 'item':
                                            for sub4element in sub3element:
                                                sub4location = sub4element.tag + ' in ' + sub3location
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub4location}…" )
                                                BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4location )
                                                BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4location )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4location )
                                                if sub4element.tag == 'string':
                                                    pass
                                                else:
                                                    logging.error( f"Unprocessed {sub4element.tag} sub4element '{sub4element.text}' in {sub4location}" )
                                                    countNotKeptElement( sub4element )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub3element.tag} sub3element '{sub3element.text}' in {sub3location}" )
                                            countNotKeptElement( sub3element )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    #if sub2element.tag not in stage:
                                        #stage[sub2element.tag] = {}
                                    stage['Names']= namesDict
                                elif sub2element.tag == 'Descriptions':
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location )
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location )
                                    pass
                                else:
                                    logging.error( f"Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub2location}" )
                                    countNotKeptElement( sub2element )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            if stage:
                                assert StageId not in stages
                                stages[StageId] = stage
                        else:
                            logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if stages:
                        assert not projectProgressDict['Stages']
                        projectProgressDict['Stages'] = stages
                elif element.tag in ('PlannedBooks', 'EasiestBooks', 'EasyBooks', 'ModerateBooks', 'DifficultBooks', ):
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                    #assert element.tag not in projectProgressDict # Detect duplicates
                    #projectProgressDict[element.tag] = {}
                    for subelement in element:
                        sublocation = subelement.tag + ' ' + elementLocation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                        if subelement.tag == 'Books':
                            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation )
                            BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )
                            assert subelement.tag not in projectProgressDict[element.tag] # Detect duplicates
                            projectProgressDict[element.tag][subelement.tag] = subelement.text
                        else:
                            logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif element.tag == 'BasePlanType':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, elementLocation )
                    projectProgressDict[element.tag] = element.text
                else:
                    logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bookStatusDict", bookStatusDict )
                #projectProgressDict.append( bookStatusDict )
        else:
            logging.critical( f"Unrecognised PTX8 {versionName} project progress tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( projectProgressFilepath )
        except ValueError: logging.critical( f"PTX8 project progress file seemed unexpected: {projectProgressFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(projectProgressDict)} project progress entries." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "\nprojectProgressDict", len(projectProgressDict), projectProgressDict )
        #for someKey, someValue in projectProgressDict.items():
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n  {someKey} = {someValue}" )
        if projectProgressDict: self.suppliedMetadata['PTX8']['ProjectProgress'] = projectProgressDict
    # end of PTX8Bible.loadPTX8ProjectProgress


    def loadPTX8ProjectProgressCSV( self ) -> None:
        """
        Load the Progress*.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata['PTX8'].
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8ProjectProgressCSV()" )

        projectProgressCSVFilename = 'ProjectProgress.csv'
        projectProgressCSVFilepath = os.path.join( self.sourceFilepath, projectProgressCSVFilename )
        if not os.path.exists( projectProgressCSVFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading project progress CSV from {projectProgressCSVFilepath}…" )
        lineCount = 0
        lines = []
        with open( projectProgressCSVFilepath, 'rt', encoding='utf-8' ) as projectProgressCSVFile:
            for line in projectProgressCSVFile:
                lineCount += 1
                if lineCount==1 and line[0]==BibleOrgSysGlobals.BOM:
                    logging.info( f"loadPTX8ProjectProgressCSV: Detected Unicode Byte Order Marker (BOM) in {projectProgressCSVFilename}" )
                    line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
                if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
                lastLine = line
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  loadPTX8ProjectProgressCSV: ({lineCount}) {line!r}" )
                # Each line is in the format: '2PE,61,0,10,0,30'
                if line: assert line.count( ',' ) == 5 # five commas between six values
                lines.append( line )
        assert len( lines ) == 66
        self.suppliedMetadata['PTX8']['ProjectProgressCSV'] = lines

        try: self.filepathsNotYetLoaded.remove( projectProgressCSVFilepath )
        except ValueError: logging.critical( f"PTX8 project progress CSV file seemed unexpected: {projectProgressCSVFilepath}" )
    # end of PTX8Bible.loadPTX8ProjectProgressCSV


    def loadPTX8PrintConfig( self ) -> None:
        """
        Load the PrintConfig*.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata['PTX8'].
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8PrintConfig()" )

# XXXXXXXXXXXXXXX IS THERE REALLY MORE THAN ONE OF THESE???
        printConfigFilenames = []
        for something in os.listdir( self.sourceFilepath ):
            somethingUPPER = something.upper()
            somepath = os.path.join( self.sourceFilepath, something )
            if os.path.isfile(somepath) and somethingUPPER.startswith('PRINT') and somethingUPPER.endswith('.XML'):
                printConfigFilenames.append( something )
        if len(printConfigFilenames) > 1:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Got more than one printConfig file: {printConfigFilenames}" )
        if not printConfigFilenames: return

        printConfigDict = {}
        #loadErrors:list[str] = []

        for printConfigFilename in printConfigFilenames:
            printConfigType = printConfigFilename[5:-4] # Remove the .xml
            assert printConfigType not in printConfigDict
            printConfigDict[printConfigType] = {}

            printConfigFilepath = os.path.join( self.sourceFilepath, printConfigFilename )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading PrintConfig from {printConfigFilepath}…" )

            self.XMLTree = ElementTree().parse( printConfigFilepath )
            assert self.XMLTree is not None # Fail here if we didn't load anything at all

            # Find the main container
            if self.XMLTree.tag == 'PrintDraftConfiguration':
                treeLocation = f"PTX8 {self.XMLTree.tag} file for {printConfigType}"
                BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
                BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
                BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

                # Now process the actual entries
                for element in self.XMLTree:
                    elementLocation = element.tag + ' in ' + treeLocation
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )

                    # Now process the subelements
                    if element.tag in ( 'Stylesheet', 'PaperWidth', 'PaperHeight', 'MarginUnit', 'TopMarginFactor',
                                    'BottomMarginFactor', 'SideMarginFactor', 'TitleColumns', 'IntroColumns',
                                    'BodyColumns', 'LineSpacing', 'LineSpacingFactor', 'FontSize', 'FontSizeUnit',
                                    'FontRegular', 'FontRegularFace', 'FontBold', 'FontBoldFace', 'FontItalic',
                                    'FontItalicFace', 'FontBoldItalic', 'FontBoldItalicFace', 'ScriptName',
                                    'LangID', 'CombineBooks', 'JustifyParagraphs', 'Hyphenate', 'Remark',
                                    'HeaderPosition', 'FooterPosition', 'HeaderInside', 'HeaderCenter',
                                    'HeaderOutside', 'HeaderMirrorLayout', 'HeaderIncludeVerseRefs', 'IncludeFigures',
                                    'FigurePath', 'DigitStyle', 'ChooseBooks', 'OneBook', 'PrintedBooks', 'TextBooks',
                                    'FirstChapterSelectedIndex', 'LastChapterSelectedIndex', 'LastChapterCount',
                                    'FirstChapterText', 'LastChapterText', 'HyphenPenalty', 'XetexFontStylefontRegular',
                                    'XetexFontStylefontBold', 'XetexFontStylefontItalic', 'XetexFontBoldItalic' ):
                        BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                        BibleOrgSysGlobals.checkXMLNoSubelements( element, elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )
                        assert element.tag not in printConfigDict[printConfigType] # Detect duplicates
                        printConfigDict[printConfigType][element.tag] = element.text
                    elif element.tag == 'SelectedBooks':
                        BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                        BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )
                        for subelement in element:
                            sublocation = subelement.tag + ' ' + elementLocation
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                            if subelement.tag == 'Books':
                                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation )
                                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                                BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )
                                assert element.tag not in printConfigDict[printConfigType] # Detect duplicates
                                printConfigDict[printConfigType][element.tag] = subelement.text
                            else:
                                logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                                countNotKeptElement( subelement )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    else:
                        logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                        countNotKeptElement( element )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bookStatusDict", bookStatusDict )
                    #printConfigDict[printConfigType].append( bookStatusDict )
            else:
                logging.critical( f"Unrecognised PTX8 {printConfigType} print configuration tag: {self.XMLTree.tag}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

            try: self.filepathsNotYetLoaded.remove( printConfigFilepath )
            except ValueError: logging.critical( f"PTX8 print config file seemed unexpected: {progressFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(printConfigDict)} printConfig." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "\nprintConfigDict", len(printConfigDict), printConfigDict )
        if printConfigDict: self.suppliedMetadata['PTX8']['PrintConfig'] = printConfigDict
    # end of PTX8Bible.loadPTX8PrintConfig


    def loadPTX8PrintDraftChanges( self ) -> None:
        """
        Load the AutoCorrect.txt file (which is a text file)
            and parse it into the ordered dictionary PTXPrintDraftChanges.

        These lines use the CC (Consistent Changes) format and so use > as the main operator.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8PrintDraftChanges()" )

        autocorrectFilename = 'PrintDraftChanges.txt'
        autocorrectFilepath = os.path.join( self.sourceFilepath, autocorrectFilename )
        if not os.path.exists( autocorrectFilepath ): return


        def processUnicode( changesString ):
            """
            """
            #if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 2:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"processUnicode( {len(changesString)} {changesString!r}={changesString} )" )

            import re
            while True:
                match = re.search( '\\\\u[a-fA-F0-9]{4,4}', changesString )
                if match:
                    newOrd = int( match.group(0)[2:], 16 )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "NO", newOrd )
                    newChar = chr(newOrd)
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "NC", len(newChar), newChar )
                    assert len(newChar) == 1
                    changesString = changesString[:match.start()] + newChar + changesString[match.end():]
                else:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Return {len(changesString)} {changesString!r}={changesString}" )
                    break

            return changesString
        # end of processUnicode


        def processPrintDraftChangesLine( line, lineNumber ) -> None:
            """
            Uses a state machine to process the line from the PrintDraftChanges files.

            Updates PTXPrintDraftChanges dictionary.

            States:
                0: looking for left side
                1: inside quotes for left side
                2: processing left side
                3: searching for >
                4: looking for right side
                5: inside quotes for right side
                6: processing right side
                7: processing after right side
                8: processing comment
            """
            #if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 2:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"processPrintDraftChangesLine( {lineNumber}, {line!r} )" )

            pdState = ix = 0
            quoteStart = leftSide = rightSide = comment = ''
            lenLine = len( line )
            while ix < lenLine:
                char = line[ix]
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"processPrintDraftChangesLine {lineNumber}: {ix!r} at state {char} position {pdState}" )

                if pdState == 0:
                    if char.isspace(): pass
                    elif char in ( '"', "'" ):
                        quoteStart = char
                        pdState = 1
                    elif char == '#':
                        pdState = 8
                    else:
                        logging.error( f"Unexpected print-draft changes {char!r} char at state {pdState} position {ix+1} in line {lineNumber}: {line!r}" )
                elif pdState == 1:
                    if char == quoteStart:
                        pdState = 3
                    else: leftSide += char

                elif pdState == 3:
                    if char.isspace(): pass
                    elif char == '>':
                        pdState = 4
                    else:
                        logging.error( f"Unexpected print-draft changes {char!r} char at state {pdState} position {ix+1} in line {lineNumber}: {line!r}" )
                elif pdState == 4:
                    if char.isspace(): pass
                    elif char in ( '"', "'" ):
                        quoteStart = char
                        pdState = 5
                    elif char == '#':
                        pdState = 8
                    else:
                        logging.error( f"Unexpected print-draft changes {char!r} char at state {pdState} position {ix+1} in line {lineNumber}: {line!r}" )

                elif pdState == 5:
                    if char == quoteStart:
                        pdState = 7
                    else: rightSide += char

                elif pdState == 7:
                    if char.isspace(): pass
                    elif char == '#':
                        pdState = 8
                    else:
                        logging.error( f"Unexpected print-draft changes {char!r} char at state {pdState} position {ix+1} in line {lineNumber}: {line!r}" )

                elif pdState == 8: # accept anything in a comment
                    comment += char

                else:
                    logging.error( f"Unexpected print-draft changes {pdState} state at position {ix+1} in line {lineNumber}: {line!r}" )
                ix += 1

            if pdState < 7:
                logging.error( f"Unexpected print-draft changes {pdState} end state at end of line {lineNumber}: {line!r}" )
            else:
                assert leftSide or comment
                if leftSide:
                    assert rightSide
                    assert leftSide not in PTXPrintDraftChanges
                    PTXPrintDraftChanges[processUnicode(leftSide)] = (processUnicode(rightSide),comment.strip())
        # end of processPrintDraftChangesLine


        # Main code for loadPTX8PrintDraftChanges
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading print draft changes from {autocorrectFilepath}…" )
        PTXPrintDraftChanges = {}

        # NOTE: These lines are actually regex's on the left side
        lineCount = 0
        with open( autocorrectFilepath, 'rt', encoding='utf-8' ) as vFile: # Automatically closes the file when done
            for line in vFile:
                lineCount += 1
                if lineCount==1 and line[0]==BibleOrgSysGlobals.BOM:
                    logging.info( f"loadPTX8PrintDraftChanges: Detected Unicode Byte Order Marker (BOM) in {autocorrectFilename}" )
                    line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
                if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
                if not line: continue # Just discard blank lines
                lastLine = line
                if line[0]=='#': continue # Just discard comment lines
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Print draft changes line", repr(line) )

                if len(line)<4:
                    logging.error( f"Why was print draft changes line #{lineCount} so short? {line!r}" )
                    continue
                if len(line)>100:
                    logging.warning( f"Why was print draft changes line #{lineCount} so long? {line!r}" )
                if line and '>' not in line and '#' not in line:
                    logging.error( f"What is this print draft changes line #{lineCount}? {line!r}" )
                else: processPrintDraftChangesLine( line, lineCount )

        try: self.filepathsNotYetLoaded.remove( autocorrectFilepath )
        except ValueError: logging.critical( f"PTX8 print draft changes file seemed unexpected: {autocorrectFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(PTXPrintDraftChanges)} print draft changes elements." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, '\nPTXPrintDraftChanges', len(PTXPrintDraftChanges), PTXPrintDraftChanges )
        if PTXPrintDraftChanges: self.suppliedMetadata['PTX8']['PrintDraftChanges'] = PTXPrintDraftChanges
    # end of PTX8Bible.loadPTX8PrintDraftChanges


    def loadPTX8SpellingStatus( self ) -> None:
        """
        Load the SpellingStatus.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8SpellingStatus()" )

        spellingStatusFilepath = os.path.join( self.sourceFilepath, 'SpellingStatus.xml' )
        if not os.path.exists( spellingStatusFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading spelling status data from {spellingStatusFilepath}…" )
        self.XMLTree = ElementTree().parse( spellingStatusFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        spellingStatusDict = {}
        #loadErrors:list[str] = []

        # Find the main container
        if self.XMLTree.tag == 'SpellingStatus':
            treeLocation = f"PTX8 {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Now process the actual entries
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )

                # Now process the subelements
                if element.tag == 'Status':
                    # Process the status attributes first
                    word = state = None
                    for attrib,value in element.items():
                        if attrib=='Word': word = value
                        elif attrib=='State': state = value; assert state in 'RW' # right/wrong
                        else:
                            logging.error( f"Unprocessed {treeLocation!r} attribute ({attrib}) in {value}" )
                            countNotKeptAttribute( element, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert word not in spellingStatusDict # no duplicates allowed presumably
                    spellingStatusDict[word] = {}
                    spellingStatusDict[word]['State'] = state

                    for subelement in element:
                        sublocation = subelement.tag + ' ' + elementLocation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )
                        if subelement.tag in ( 'SpecificCase', 'Correction', ):
                            #if BibleOrgSysGlobals.debugFlag: assert subelement.text # These can be blank!
                            assert subelement.tag not in spellingStatusDict[word]
                            spellingStatusDict[word][subelement.tag] = subelement.text
                        else:
                            logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                else:
                    logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        else:
            logging.critical( f"Unrecognised PTX8 spelling status tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( spellingStatusFilepath )
        except ValueError: logging.critical( f"PTX8 spelling status file seemed unexpected: {spellingStatusFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(spellingStatusDict):,} spelling status entries." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "\nspellingStatusDict", len(spellingStatusDict), spellingStatusDict )
        if spellingStatusDict: self.suppliedMetadata['PTX8']['SpellingStatus'] = spellingStatusDict
    # end of PTX8Bible.loadPTX8SpellingStatus


    def loadPTX8Styles( self ) -> None:
        """
        Load the something.sty file (which is a SFM file) and parse it into the dictionary PTXStyles.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8Styles()" )

        styleFilenames = []
        for something in os.listdir( self.sourceFilepath ):
            somepath = os.path.join( self.sourceFilepath, something )
            if os.path.isfile(somepath) and something.upper().endswith('.STY'): styleFilenames.append( something )
        #if len(styleFilenames) > 1:
            #logging.error( f"Got more than one style file: {styleFilenames}" )
        if not styleFilenames: return

        PTXStyles = {}

        for styleFilename in styleFilenames:
            styleName = styleFilename[:-4] # Remove the .sty

            styleFilepath = os.path.join( self.sourceFilepath, styleFilename )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading style from {styleFilepath}…" )

            assert styleName not in PTXStyles
            PTXStyles[styleName] = {}

            lineCount = 0
            encodings = ['utf-8', 'ISO-8859-1', 'ISO-8859-2', 'ISO-8859-15']
            currentStyle = {}
            for encoding in encodings: # Start by trying the given encoding
                try:
                    with open( styleFilepath, 'rt', encoding=encoding ) as vFile: # Automatically closes the file when done
                        for line in vFile:
                            lineCount += 1
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, lineCount, "line1", repr(line) )
                            if lineCount==1 and line[0]==BibleOrgSysGlobals.BOM:
                                logging.info( f"loadPTX8Styles: Detected Unicode Byte Order Marker (BOM) in {styleFilename}" )
                                line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, lineCount, "line2", repr(line) )
                            if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
                            if not line: continue # Just discard blank lines
                            lastLine = line
                            if line[0]=='#': continue # Just discard comment lines
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, lineCount, "line3", repr(line) )

                            if len(line)<5: # '\Bold' is the shortest valid line
                                logging.warning( f"Why was PTX8 style line #{lineCount} so short? {line!r}" )
                                continue

                            if line[0] == '\\':
                                bits = line[1:].split( ' ', 1 )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "style bits", bits )
                                name, value = bits[0], bits[1] if len(bits)==2 else None
                                if name == 'Marker':
                                    if currentStyle:
                                        assert styleMarker not in PTXStyles
                                        PTXStyles[styleName][styleMarker] = currentStyle
                                        currentStyle = {}
                                    styleMarker = value
                                elif name in ( 'Name', 'Description', 'OccursUnder', 'Rank', 'StyleType', 'Endmarker',
                                                'SpaceBefore', 'SpaceAfter', 'LeftMargin', 'RightMargin',
                                                'FirstLineIndent', 'TextType', 'TextProperties',
                                                'Justification', 'FontSize', 'Fontsize',
                                                'Bold', 'Italic', 'Smallcaps', 'Superscript', 'Underline',
                                                'Color', 'color', ):
                                    if name == 'color': name = 'Color' # fix inconsistency
                                    elif name == 'Fontsize': name = 'FontSize' # fix inconsistency
                                    if name in currentStyle: # already
                                        logging.error( f"loadPTX8Styles found duplicate {styleMarker!r}={lineCount!r} in {name} {value} at line #{styleName}" )
                                    currentStyle[name] = value
                                else:
                                    logging.error( f"What's this style marker? {line!r}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                            else:
                                logging.error( f"What's this style line? {line!r}" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    break; # Get out of decoding loop because we were successful
                except UnicodeDecodeError:
                    logging.error( f"loadPTX8Styles fails with encoding: {encoding} on {styleFilepath}{'' if encoding==encodings[-1] else ' -- trying again'}" )

            try: self.filepathsNotYetLoaded.remove( styleFilepath )
            except ValueError: logging.critical( f"PTX8 style file seemed unexpected: {styleFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(PTXStyles)} style files." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, '\nPTXStyles', len(PTXStyles), PTXStyles )
        if PTXStyles: self.suppliedMetadata['PTX8']['Styles'] = PTXStyles
    # end of PTX8Bible.loadPTX8Styles


    def loadPTX8TermRenderings( self ) -> None:
        """
        Load the TermRenderings*.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata['PTX8'].
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8TermRenderings()" )

        renderingTermsFilepath = os.path.join( self.sourceFilepath, 'TermRenderings.xml' )
        if not os.path.exists( renderingTermsFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading TermRenderings from {renderingTermsFilepath}…" )

        TermRenderingsDict = {}

        self.XMLTree = ElementTree().parse( renderingTermsFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        # Find the main container
        if self.XMLTree.tag == 'TermRenderingsList':
            treeLocation = f"PTX8 {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Now process the actual entries
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )

                # Now process the elements
                termRenderingEntryDict = {}
                if element.tag == 'TermRendering':
                    Id =  guessFlag = None
                    for attrib,value in element.items():
                        if attrib=='Id': Id = value
                        elif attrib=='Guess': guessFlag = getFlagFromAttribute( attrib, value )
                        else:
                            logging.error( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                            countNotKeptAttribute( element, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    termRenderingEntryDict['guessFlag'] = guessFlag

                    for subelement in element:
                        sublocation = subelement.tag + ' ' + elementLocation
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )
                        assert element.tag not in termRenderingEntryDict # No duplicates please
                        if subelement.tag in ( 'Tag', 'Notes', 'Changes', 'Glossary', ):
                            BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                            termRenderingEntryDict[subelement.tag] = subelement.text # can be None
                        elif subelement.tag == 'Renderings':
                            # This seems to be a string containing a comma separated list!
                            BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                            termRenderingEntryDict[subelement.tag] = subelement.text.split( ', ' ) if subelement.text else None
                        #elif subelement.tag == 'Notes':
                            #termRenderingEntryDict[subelement.tag] = []
                            #for sub2element in subelement:
                                #sub2location = sub2element.tag + ' ' + sublocation
                                #BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location )
                                #BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location )
                                #BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location )
                                #termRenderingEntryDict[subelement.tag].append( sub2element.text )
                        elif subelement.tag == 'Denials':
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation )
                            termRenderingEntryDict[subelement.tag] = None
                            for sub2element in subelement:
                                sub2location = sub2element.tag + ' ' + sublocation
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location )
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location )
                                if termRenderingEntryDict[subelement.tag] is None:
                                    termRenderingEntryDict[subelement.tag] = []
                                #if sub2element.tag == 'VerseRef':
                                    ## Process the VerseRef attributes first
                                    #versification = None
                                    #for attrib,value in sub2element.items():
                                        #if attrib=='Versification': versification = value
                                        #else: logging.error( f"Unprocessed {sub2location!r} attribute ({attrib}) in {value}" )
                                    #termRenderingEntryDict[subelement.tag].append( (sub2element.text,versification) )
                                if sub2element.tag == 'Denial':
                                    termRenderingEntryDict[subelement.tag].append ( (sub2element.tag,sub2element.text) )
                                else:
                                    logging.error( f"Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub2location}" )
                                    countNotKeptElement( sub2element )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "termRenderingEntryDict", termRenderingEntryDict ); assert False, "We want to stop here"
                        else:
                            logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                else:
                    logging.error( f"Unprocessed {element.tag} element '{element.text}' in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "termRenderingEntryDict", termRenderingEntryDict )
                assert Id not in TermRenderingsDict # No duplicate ids allowed
                TermRenderingsDict[Id] = termRenderingEntryDict
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "termRenderingEntryDict", termRenderingEntryDict ); assert False, "We want to stop here"
        else:
            logging.critical( f"Unrecognised PTX8 {versionName} term renderings tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( renderingTermsFilepath )
        except ValueError: logging.critical( f"PTX8 rendering terms file seemed unexpected: {renderingTermsFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(TermRenderingsDict):,} term renderings." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "\nTermRenderingsDict", len(TermRenderingsDict), TermRenderingsDict )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, TermRenderingsDict['חָנוּן'] )
        if TermRenderingsDict: self.suppliedMetadata['PTX8']['TermRenderings'] = TermRenderingsDict
    # end of PTX8Bible.loadPTX8TermRenderings


    def loadUniqueId( self ) -> None:
        """
        Load the unique.id file (if it exists) and parse it into the dictionary self.suppliedMetadata.

        unique.id is just a file that Paratext uses to forcibly add a revision to the project history.
            Paratext writes a random string in there to force the file to change in Mercurial
            so that a commit can be created even if nothing else in the project has changed
            (e.g. when using Project > Mark Point in Project History).
            It has no other use.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadUniqueId()" )

        uniqueIdFilename = 'unique.id'
        uniqueIdFilepath = os.path.join( self.sourceFilepath, uniqueIdFilename )
        if not os.path.exists( uniqueIdFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading unique id from {uniqueIdFilepath}…" )
        with open( uniqueIdFilepath, 'rt', encoding='utf-8' ) as uniqueIdFile:
            uniqueId = uniqueIdFile.read() # This is a Windows GUID

        if uniqueId[0] == BibleOrgSysGlobals.BOM:
            logging.info( f"loadUniqueId: Detected Unicode Byte Order Marker (BOM) in {uniqueIdFilename}" )
            uniqueId = uniqueId[1:] # Delete the BOM

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"uniqueId: ({len(uniqueId)}) {uniqueId}")
        assert len( uniqueId ) == 36 # 12-4-4-4-8 lowercase hex chars (128-bits)
        assert uniqueId.count( '-' ) == 4
        for char in uniqueId: assert char in '0123456789abcdef-'
        self.suppliedMetadata['PTX8']['UniqueId'] = uniqueId

        try: self.filepathsNotYetLoaded.remove( uniqueIdFilepath )
        except ValueError: logging.critical( f"PTX8 unique id file seemed unexpected: {uniqueIdFilepath}" )
    # end of PTX8Bible.loadUniqueId


    def loadPTX8WordAnalyses( self ) -> None:
        """
        Load the WordAnalyses.xml file (if it exists) and parse it into the dictionary self.suppliedMetadata.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadPTX8WordAnalyses()" )

        wordAnalysesFilepath = os.path.join( self.sourceFilepath, 'WordAnalyses.xml' )
        if not os.path.exists( wordAnalysesFilepath ): return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"PTX8Bible.loading word analysis data from {wordAnalysesFilepath}…" )
        self.XMLTree = ElementTree().parse( wordAnalysesFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        wordAnalysesDict = {}
        #loadErrors:list[str] = []


        def processWordAnalysis( word, element, treeLocation ) -> dict:
            """
            """
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"processWordAnalysis( {word} )" )

            analysisDict = {}

            # Now process the actual items
            for subelement in element:
                elementLocation = subelement.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, elementLocation )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, elementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, elementLocation )

                # Now process the subelements
                if subelement.tag == 'Lexeme':
                    #assert subelement.tag not in analysisDict # TODO: XXXXXXXXXXXXXXXXXXXXX DISABLED!!!
                    analysisDict[subelement.tag] = subelement.text
                else:
                    logging.error( f"Unprocessed {subelement.tag} subelement in {elementLocation}" )
                    countNotKeptElement( subelement )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  returning", lexiconDict['Entries'][lexemeType][lexemeForm] )
            return analysisDict
        # end of processWordAnalysis


        # Find the main container
        if self.XMLTree.tag == 'WordAnalyses':
            treeLocation = f"PTX8 {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Now process the actual entries
            for element in self.XMLTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {elementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )

                # Now process the subelements
                if element.tag == 'Entry':
                    # Process the entry attributes first
                    word = None
                    for attrib,value in element.items():
                        if attrib=='Word': word = value
                        else:
                            logging.error( f"Unprocessed {treeLocation!r} attribute ({attrib}) in {value}" )
                            countNotKeptAttribute( element, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert word not in wordAnalysesDict # no duplicates allowed presumably
                    #wordAnalysesDict[word] = {}

                    for subelement in element:
                        sublocation = subelement.tag + ' ' + elementLocation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )
                        if subelement.tag == 'Analysis':
                            #assert subelement.tag not in wordAnalysesDict[word]
                            assert word not in wordAnalysesDict
                            wordAnalysesDict[word] = processWordAnalysis( word, subelement, sublocation )
                        else:
                            logging.error( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                else:
                    logging.error( f"Unprocessed {element.tag} element in {elementLocation}" )
                    countNotKeptElement( element )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        else:
            logging.critical( f"Unrecognised PTX8 word analysis tag: {self.XMLTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        try: self.filepathsNotYetLoaded.remove( wordAnalysesFilepath )
        except ValueError: logging.critical( f"PTX8 word analyses file seemed unexpected: {wordAnalysesFilepath}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(wordAnalysesDict):,} word analysis entries." )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "\nwordAnalysesDict", len(wordAnalysesDict), wordAnalysesDict )
        if wordAnalysesDict: self.suppliedMetadata['PTX8']['WordAnalyses'] = wordAnalysesDict
    # end of PTX8Bible.loadPTX8WordAnalyses



    def loadBook( self, BBB:BookCode, filename=None ) -> None:
        """
        Load the requested book into self.books if it's not already loaded.

        NOTE: You should ensure that preload() has been called first.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"PTX8Bible.loadBook( {BBB}, {filename} )" )

        if BBB not in self.bookNeedsReloading or not self.bookNeedsReloading[BBB]:
            if BBB in self.books:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                    dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} is already loaded -- returning" )
                return # Already loaded
            if BBB in self.triedLoadingBook:
                logging.warning( f"We had already tried loading PTX8 USFM {BBB} for {self.name}" )
                return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True
        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  PTX8Bible: Loading {BBB} from {self.name} from {self.sourceFolder}…" )
        if filename is None and BBB in self.possibleFilenameDict: filename = self.possibleFilenameDict[BBB]
        if filename is None: raise FileNotFoundError( f"PTX8Bible.loadBook: Unable to find file for {BBB}" )
        UBB = (USXXMLBibleBook if filename.lower().endswith('.usx') else USFMBibleBook)(self, BBB)
        UBB.load( filename, self.sourceFolder, self.encoding )
        if UBB._rawLines:
            UBB.validateMarkers() # Usually activates InternalBibleBook.processLines()
            self.stashBook( UBB )
        else: logging.info( f"PTX8 USFM book {BBB} was completely blank" )
        bookfilepath = os.path.join( self.sourceFolder, filename )
        try: self.filepathsNotYetLoaded.remove( bookfilepath )
        except ValueError: logging.critical( f"PTX8 {BBB} book file seemed unexpected: {bookfilepath}" )
        self.bookNeedsReloading[BBB] = False
    # end of PTX8Bible.loadBook


    def _loadBookMP( self, BBB_Filename_Tuple ) -> USXXMLBibleBook|USFMBibleBook|None:
        """
        Multiprocessing version!
        Load the requested book if it's not already loaded (but doesn't save it as that is not safe for multiprocessing)

        Parameter is a 2-tuple containing BBB and the filename.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"_loadBookMP( {BBB_Filename_Tuple} )" )

        BBB, filename = BBB_Filename_Tuple
        if BBB not in self.bookNeedsReloading or not self.bookNeedsReloading[BBB]:
            if BBB in self.books:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                    dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} is already loaded -- returning" )
                return # Already loaded
            if BBB in self.triedLoadingBook:
                logging.warning( f"We had already tried loading PTX8 USFM {BBB} for {self.name}" )
                return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True
        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '  ' + f"Loading {BBB} from {self.name} from {self.sourceFolder}…" )
        if filename is None and BBB in self.possibleFilenameDict: filename = self.possibleFilenameDict[BBB]
        if filename is None: raise FileNotFoundError( f"PTX8Bible._loadBookMP: Unable to find file for {BBB}" )
        UBB = (USXXMLBibleBook if filename.lower().endswith('.usx') else USFMBibleBook)(self, BBB)
        UBB.load( self.possibleFilenameDict[BBB], self.sourceFolder, self.encoding )
        if UBB._rawLines:
            UBB.validateMarkers() # Usually activates InternalBibleBook.processLines()
        else: logging.info( f"PTX8 USFM book {BBB} was completely blank" )
        self.bookNeedsReloading[BBB] = False
        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Finishing loading USFM book {BBB}." )
        return UBB
    # end of PTX8Bible._loadBookMP


    def loadBooks( self ) -> None:
        """
        Load all the books.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {self.name} from {self.sourceFolder}…" )

        if not self.preloadDone: self.preload()

        if self.maximumPossibleFilenameTuples:
            if BibleOrgSysGlobals.maxProcesses > 1 \
            and not BibleOrgSysGlobals.alreadyMultiprocessing: # Load all the books as quickly as possible
                #parameters = [BBB for BBB,filename in self.maximumPossibleFilenameTuples] # Can only pass a single parameter to map
                if BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Loading {len(self.maximumPossibleFilenameTuples)} PTX8 books using {BibleOrgSysGlobals.maxProcesses} processes…" )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various books may be interspersed." )
                BibleOrgSysGlobals.alreadyMultiprocessing = True
                with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                    results = pool.map( self._loadBookMP, self.maximumPossibleFilenameTuples ) # have the pool do our loads
                    assert len(results) == len(self.maximumPossibleFilenameTuples)
                    for bBook in results:
                        bBook.containerBibleObject = self # Because the pickling and unpickling messes this up
                        self.stashBook( bBook ) # Saves them in the correct order
                        try: self.filepathsNotYetLoaded.remove( bBook.sourceFilepath ) # Can't do this in _loadBookMP() because it's not atomic
                        except ValueError: logging.critical( f"PTX8 {bBook.BBB} book file seemed unexpected: {bBook.sourceFilepath}" )
                BibleOrgSysGlobals.alreadyMultiprocessing = False
            else: # Just single threaded
                # Load the books one by one -- assuming that they have regular Paratext style filenames
                for BBB,filename in self.maximumPossibleFilenameTuples:
                    #if BibleOrgSysGlobals.verbosityLevel>1 or BibleOrgSysGlobals.debugFlag:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  PTX8Bible: Loading {BBB} from {self.name} from {self.sourceFolder}…" )
                    #if BBB not in self.books:
                    self.loadBook( BBB, filename ) # also saves it
        else:
            logging.critical( "PTX8Bible: " + f"No books to load in folder '{self.sourceFolder}'!" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.getBookList() )
        self.doPostLoadProcessing()
    # end of PTX8Bible.loadBooks

    def load( self ) -> None:
        self.loadBooks()


    def discoverPTX8( self ) -> None:
        """
        Discover statistics from BibleOrgSys.Formats.PTX8 metadata files
            and put the results into self.discoveryResults list (which must already exist)
            and will already be populated with dictionaries for each book.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "discoverPTX8()" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Discovering PTX8 stats for {self.name}…" )

        for BBB in self.books: # Do individual book prechecks
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, '  ' + f"PTX8 discovery for {BBB}…" )
            assert BBB in self.discoveryResults
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.discoveryResults[BBB].keys() )

            if 'DerivedTranslationStatusByBook' in self.suppliedMetadata['PTX8']:
                if BBB in self.suppliedMetadata['PTX8']['DerivedTranslationStatusByBook']:
                    derivedVersesCompleted = len(self.suppliedMetadata['PTX8']['DerivedTranslationStatusByBook'][BBB])
                else: derivedVersesCompleted = 0
                self.discoveryResults[BBB]['derivedVersesCompletedCount'] = derivedVersesCompleted
                if 'verseCount' in self.discoveryResults[BBB] and isinstance( self.discoveryResults[BBB]['verseCount'], int ):
                    self.discoveryResults[BBB]['percentageDerivedVersesCompleted'] = \
                        round( derivedVersesCompleted * 100 / self.discoveryResults[BBB]['verseCount'] )
    # end of PTX8Bible.discoverPTX8
# end of class PTX8Bible



def __processPTX8Bible( parametersTuple ) -> None: # for demo
    """
    Special shim function used below for multiprocessing.
    """
    codeLetter, mainFolderName, subFolderName = parametersTuple
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPTX8 {codeLetter} Trying {subFolderName}" )
    PTX8_Bible = PTX8Bible( mainFolderName, subFolderName )
    PTX8_Bible.load()
    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
        BBB = 'JN1'
        if BBB in PTX8_Bible:
            PTX8_Bible.books[BBB].debugPrint()
            for entryKey in PTX8_Bible.books[BBB]._CVIndex:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, PTX8_Bible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )
# end of __processPTX8Bible


def briefDemo() -> None:
    """
    Demonstrate reading and checking some Bible databases.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        for standardTestFolder in (
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX8Test1/' ),
                            ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nStandard testfolder is: {standardTestFolder}" )
            result1 = PTX8BibleFileCheck( standardTestFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PTX8 TestA1", result1 )
            result2 = PTX8BibleFileCheck( standardTestFolder, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PTX8 TestA2", result2 )
            result3 = PTX8BibleFileCheck( standardTestFolder, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PTX8 TestA3", result3 )

    specificTestFolder = Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/MBTV/' )
    if 0: # specify specificTestFolder containing a single module
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPTX8 B/ Trying single module in {specificTestFolder}" )
        PTX8_Bible = PTX8Bible( specificTestFolder )
        PTX8_Bible.load()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible )

    if 00: # specified single installed module
        singleModule = 'eng-asv_dbl_06125adad2d5898a-rev1-2014-08-30'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPTX8 C/ Trying installed {singleModule} module" )
        PTX8_Bible = PTX8Bible( specificTestFolder, singleModule )
        PTX8_Bible.load()
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
            BBB = 'JN1'
            if BBB in PTX8_Bible:
                PTX8_Bible.books[BBB].debugPrint()
                for entryKey in PTX8_Bible.books[BBB]._CVIndex:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, PTX8_Bible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )

    if 00: # specified installed modules
        good = ( '',)
        nonEnglish = ( '', )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPTX8 D{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( specificTestFolder, testFilename+'/' )
            #testFilepath = os.path.join( specificTestFolder, testFilename+'/', testFilename+'_utf8.txt' )
            PTX8_Bible = PTX8Bible( specificTestFolder, testFilename )
            PTX8_Bible.load()

    if 1: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( specificTestFolder ):
            somepath = os.path.join( specificTestFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something ); break
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1 \
        and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [('E',specificTestFolder,folderName) for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( __processPTX8Bible, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPTX8 E{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( specificTestFolder, someFolder+'/' )
                PTX8Bible( specificTestFolder, someFolder )

    if 0 and DEBUGGING_THIS_MODULE: # Test statistics discovery and creation of BDB stats page
        testFolders = (
                    ( 'Test2', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX8Test2/') ),
                    ) # You can put your PTX8 test folder here

        for testName,testFolder in testFolders:
            if os.access( testFolder, os.R_OK ):
                PTX8_Bible = PTX8Bible( testFolder )
                PTX8_Bible.load()
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible )
                if BibleOrgSysGlobals.strictCheckingFlag: PTX8_Bible.check()

                #DBErrors = PTX8_Bible.getCheckResults()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, DBErrors )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible.getVersification() )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible.getAddedUnits() )
                #for ref in ('GEN','Genesis','GeNeSiS','Gen','MrK','mt','Prv','Xyz',):
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Looking for", ref )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Tried finding '{ref}' in '{name}': got '{UB.getXRefBBB( ref )}'" )

                # Print unloaded metadata filepaths
                if PTX8_Bible.filepathsNotYetLoaded and BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nFollowing {len(PTX8_Bible.filepathsNotYetLoaded)} file paths have not been processed in folder {testFolder}:" )
                    for filepath in PTX8_Bible.filepathsNotYetLoaded:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Failed to load PTX8 file: {filepath}" )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )

                # Test discovery code
                try:
                    if PTX8_Bible.discoveryResults is None: # (Can be already done above in strict-checking mode)
                        PTX8_Bible.discover() # Quite time-consuming
                except AttributeError: # no discoveryResults variable yet
                    PTX8_Bible.discover() # Quite time-consuming

                # if 0: # Test BDB code for display PTX8 metadata files
                #     if BibleOrgSysGlobals.verbosityLevel > 0:
                #         vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Creating test settings page for {testName}…" )
                #     import sys; sys.path.insert( 0, BibleOrgSysGlobals.BADBAD_PARALLEL_RESOURCES_BASE_FOLDERPATH.joinpath( '../../../../home/autoprocesses/Scripts/' ) )
                #     from ProcessTemplates import webPageTemplate, doGlobalTemplateFixes
                #     readyWebPageTemplate = doGlobalTemplateFixes( 'Test', testName, "Test", webPageTemplate )
                #     from ProcessLoadedBible import makeSettingsPage
                #     outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BDBSettingsPages/' )
                #     if not os.path.exists( outputFolderpath ):
                #             os.makedirs( outputFolderpath, 0o755 )
                #     makeSettingsPage( 'Matigsalug', PTX8_Bible, readyWebPageTemplate, outputFolderpath )
                break
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )

    if 1:
        # Look at various projects inside various copies of the Paratext 8 folder made over time
        searchFolderName = Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/' )
        searchFolderHead = 'My Paratext 8 Projects' # often followed by a date
        possibleProjectFolders = (
                    'engWEB14',
                    )

        for something in sorted( os.listdir( searchFolderName ) ):
            somepath = os.path.join( searchFolderName, something )
            if os.path.isdir( somepath ):
                if something.startswith( searchFolderHead ):
                    if BibleOrgSysGlobals.verbosityLevel > 0:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n\nG Looking for projects in folder: {somepath}" )

                    for something2 in sorted( os.listdir( somepath ) ):
                        somepath2 = os.path.join( somepath, something2 )
                        if os.path.isdir( somepath2 ):
                            if something2 in possibleProjectFolders:
                                if BibleOrgSysGlobals.verbosityLevel > 0:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Found {somepath2}" )

                                if os.access( somepath2, os.R_OK ):
                                    PTX8_Bible = PTX8Bible( somepath2 )
                                    PTX8_Bible.loadBooks()
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible )
                                    if BibleOrgSysGlobals.strictCheckingFlag: PTX8_Bible.check()
                                    #DBErrors = PTX8_Bible.getCheckResults()
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, DBErrors )
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible.getVersification() )
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible.getAddedUnits() )
                                    #for ref in ('GEN','Genesis','GeNeSiS','Gen','MrK','mt','Prv','Xyz',):
                                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Looking for", ref )
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Tried finding '{ref}' in '{name}': got '{UB.getXRefBBB( ref )}'" )
                                    break
                                else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{somepath2}' is not readable on this computer." )
                    break

    #if BibleOrgSysGlobals.commandLineArguments.export:
    #    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"NOTE: This is {PROGRAM_NAME} V{PROGRAM_VERSION} -- i.e., not even alpha quality software!" )
    #       pass
# end of PTX8Bible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        for standardTestFolder in (
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest2/' ),
                            # BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest3/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMErrorProject/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX7Test/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX8Test1/' ),
                            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX8Test2/' ),
                            Path( '/mnt/HDs/Matigsalug/Bible/MBTV/' ),
                            BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Export/' ),
                            BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Reexport/' ),
                            BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM3_Export/' ),
                            BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM3_Reexport/' ),
                            'MadeUpFolder/',
                            ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nStandard testfolder is: {standardTestFolder}" )
            result1 = PTX8BibleFileCheck( standardTestFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PTX8 TestA1", result1 )
            result2 = PTX8BibleFileCheck( standardTestFolder, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PTX8 TestA2", result2 )
            result3 = PTX8BibleFileCheck( standardTestFolder, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PTX8 TestA3", result3 )

    specificTestFolder = Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/MBTV/' )
    if 0: # specify specificTestFolder containing a single module
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPTX8 B/ Trying single module in {specificTestFolder}" )
        PTX8_Bible = PTX8Bible( specificTestFolder )
        PTX8_Bible.load()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible )

    if 00: # specified single installed module
        singleModule = 'eng-asv_dbl_06125adad2d5898a-rev1-2014-08-30'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPTX8 C/ Trying installed {singleModule} module" )
        PTX8_Bible = PTX8Bible( specificTestFolder, singleModule )
        PTX8_Bible.load()
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
            BBB = 'JN1'
            if BBB in PTX8_Bible:
                PTX8_Bible.books[BBB].debugPrint()
                for entryKey in PTX8_Bible.books[BBB]._CVIndex:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, PTX8_Bible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )

    if 00: # specified installed modules
        good = ( '',)
        nonEnglish = ( '', )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPTX8 D{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( specificTestFolder, testFilename+'/' )
            #testFilepath = os.path.join( specificTestFolder, testFilename+'/', testFilename+'_utf8.txt' )
            PTX8_Bible = PTX8Bible( specificTestFolder, testFilename )
            PTX8_Bible.load()

    if 1: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( specificTestFolder ):
            somepath = os.path.join( specificTestFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1 \
        and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [('E',specificTestFolder,folderName) for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( __processPTX8Bible, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPTX8 E{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( specificTestFolder, someFolder+'/' )
                PTX8Bible( specificTestFolder, someFolder )

    if 0 and DEBUGGING_THIS_MODULE: # Test statistics discovery and creation of BDB stats page
        testFolders = (
                    ( 'Test1', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX8Test1/') ),
                    ( 'Test2', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX8Test2/') ),
                    # ( 'MBTV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects/MBTV' ) ),
                    # ( 'MBTBT', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects/MBTBT' ) ),
                    # ( 'MBTBC', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects/MBTBC' ) ),
                    ) # You can put your PTX8 test folder here

        for testName,testFolder in testFolders:
            if os.access( testFolder, os.R_OK ):
                PTX8_Bible = PTX8Bible( testFolder )
                PTX8_Bible.load()
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible )
                if BibleOrgSysGlobals.strictCheckingFlag: PTX8_Bible.check()

                #DBErrors = PTX8_Bible.getCheckResults()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, DBErrors )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible.getVersification() )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible.getAddedUnits() )
                #for ref in ('GEN','Genesis','GeNeSiS','Gen','MrK','mt','Prv','Xyz',):
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Looking for", ref )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Tried finding '{ref}' in '{name}': got '{UB.getXRefBBB( ref )}'" )

                # Print unloaded metadata filepaths
                if PTX8_Bible.filepathsNotYetLoaded and BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nFollowing {len(PTX8_Bible.filepathsNotYetLoaded)} file paths have not been processed in folder {testFolder}:" )
                    for filepath in PTX8_Bible.filepathsNotYetLoaded:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Failed to load PTX8 file: {filepath}" )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )

                # Test discovery code
                try:
                    if PTX8_Bible.discoveryResults is None: # (Can be already done above in strict-checking mode)
                        PTX8_Bible.discover() # Quite time-consuming
                except AttributeError: # no discoveryResults variable yet
                    PTX8_Bible.discover() # Quite time-consuming

                # if 0: # Test BDB code for display PTX8 metadata files
                #     if BibleOrgSysGlobals.verbosityLevel > 0:
                #         vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Creating test settings page for {testName}…" )
                #     import sys; sys.path.insert( 0, BibleOrgSysGlobals.BADBAD_PARALLEL_RESOURCES_BASE_FOLDERPATH.joinpath( '../../../../home/autoprocesses/Scripts/' ) )
                #     from ProcessTemplates import webPageTemplate, doGlobalTemplateFixes
                #     readyWebPageTemplate = doGlobalTemplateFixes( 'Test', testName, "Test", webPageTemplate )
                #     from ProcessLoadedBible import makeSettingsPage
                #     outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BDBSettingsPages/' )
                #     if not os.path.exists( outputFolderpath ):
                #             os.makedirs( outputFolderpath, 0o755 )
                #     makeSettingsPage( 'Matigsalug', PTX8_Bible, readyWebPageTemplate, outputFolderpath )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )

    if 0:
        # Look at various projects inside various copies of the Paratext 8 folder made over time
        searchFolderName = Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/' )
        searchFolderHead = 'My Paratext 8 Projects' # often followed by a date
        possibleProjectFolders = (
                    'engWEB14',
                    'MBTV', 'MBTBT', 'MBTBC',
                    'OET-BV', 'OET-LV', 'OET-RV', 'OET-CV', 'OET-SV', 'OET-EV'
                    )

        for something in sorted( os.listdir( searchFolderName ) ):
            somepath = os.path.join( searchFolderName, something )
            if os.path.isdir( somepath ):
                if something.startswith( searchFolderHead ):
                    if BibleOrgSysGlobals.verbosityLevel > 0:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n\nG Looking for projects in folder: {somepath}" )

                    for something2 in sorted( os.listdir( somepath ) ):
                        somepath2 = os.path.join( somepath, something2 )
                        if os.path.isdir( somepath2 ):
                            if something2 in possibleProjectFolders:
                                if BibleOrgSysGlobals.verbosityLevel > 0:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Found {somepath2}" )

                                if os.access( somepath2, os.R_OK ):
                                    PTX8_Bible = PTX8Bible( somepath2 )
                                    PTX8_Bible.loadBooks()
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible )
                                    if BibleOrgSysGlobals.strictCheckingFlag: PTX8_Bible.check()
                                    #DBErrors = PTX8_Bible.getCheckResults()
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, DBErrors )
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible.getVersification() )
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, PTX8_Bible.getAddedUnits() )
                                    #for ref in ('GEN','Genesis','GeNeSiS','Gen','MrK','mt','Prv','Xyz',):
                                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Looking for", ref )
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Tried finding '{ref}' in '{name}': got '{UB.getXRefBBB( ref )}'" )
                                else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{somepath2}' is not readable on this computer." )

    #if BibleOrgSysGlobals.commandLineArguments.export:
    #    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"NOTE: This is {PROGRAM_NAME} V{PROGRAM_VERSION} -- i.e., not even alpha quality software!" )
    #       pass
# end of PTX8Bible.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of PTX8Bible.py
