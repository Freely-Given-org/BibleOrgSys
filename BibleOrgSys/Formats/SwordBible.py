#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# SwordBible.py
#
# Module handling Sword Bible files
#
# Copyright (C) 2015-2023 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module detecting and loading Crosswire Sword Bible binary files.

Files are usually:
    ot
    ot.vss
    nt
    nt.vss

It uses the SwordInterface in SwordResources,
    which will either use the Sword SWIG code, or our SwordModules.py

Note: The demo takes about 4 minutes with our Sword code,
        cf. 13 minutes using the Sword library! (Why?)
"""
import logging
import os
import re
from collections.abc import Iterable
from pathlib import Path
import multiprocessing


from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible #, BibleBook
from BibleOrgSys.Formats.SwordModules import SwordModuleConfiguration
from BibleOrgSys.Formats import SwordResources # import SwordType, SwordInterface -- the SwordType gets the old value if SwordType is rebound 
                      # Normally it wouldn't be a problem, but we adjust SwordType in DemoTests to test both modes
import bos_books_codes_py
from BibleOrgSys.BibleWriter import PROGRAM_VERSION as BW_PROGRAM_VERSION
from BibleOrgSys.Internals.InlineMarkup import VERSE_CHARACTER_MARKER_RE
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "SwordBible"
PROGRAM_NAME = "Sword Bible format handler"
PROGRAM_VERSION = '0.45'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False

logger = logging.getLogger( SHORT_PROGRAM_NAME )


# Must be lowercase
compulsoryTopFolders = ( 'mods.d', 'modules', ) # Both should be there -- the first one contains the .conf file(s)
#compulsoryBottomFolders = ( 'rawtext', 'ztext', ) # Either one
compulsoryFiles = ( 'ot','ot.vss', 'ot.bzs','ot.bzv','ot.bzz', 'nt','nt.vss', 'nt.bzs','nt.bzv','nt.bzz', ) # At least two


# Sword enums
#DIRECTION_LTR = 0; DIRECTION_RTL = 1; DIRECTION_BIDI = 2
#FMT_UNKNOWN = 0; FMT_PLAIN = 1; FMT_THML = 2; FMT_GBF = 3; FMT_HTML = 4; FMT_HTMLHREF = 5; FMT_RTF = 6; FMT_OSIS = 7; FMT_WEBIF = 8; FMT_TEI = 9; FMT_XHTML = 10
#FMT_DICT = { 1:'PLAIN', 2:'THML', 3:'GBF', 4:'HTML', 5:'HTMLHREF', 6:'RTF', 7:'OSIS', 8:'WEBIF', 9:'TEI', 10:'XHTML', 11:'LaTeX' }
#ENC_UNKNOWN = 0; ENC_LATIN1 = 1; ENC_UTF8 = 2; ENC_UTF16 = 3; ENC_RTF = 4; ENC_HTML = 5



def SwordBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | SwordBible | int | None':
    """
    Given a folder, search for Sword Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one Sword Bible is found,
        returns the loaded SwordBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"SwordBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"SwordBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"SwordBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    def confirmThisFolder( checkFolderpath ) -> int|list|None:
        """
        We are given the path to a folder that contains the two main top level folders.

        Now we need to find one or more .conf files and the associated Bible folders.

        Returns a list of Bible module names (without the .conf) -- they are the case of the folder name.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f" SwordBibleFileCheck.confirmThisFolder: Looking for files in given {checkFolderpath}" )

        # See if there's any .conf files in the mods.d folder
        confFolder = os.path.join( checkFolderpath, 'mods.d/' )
        foundConfFiles = []
        for something in os.listdir( confFolder ):
            somepath = os.path.join( confFolder, something )
            if os.path.isdir( somepath ):
                if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                    continue # don't visit these directories
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"SwordBibleFileCheck: Didn't expect a subfolder in conf folder: {something}" )
            elif os.path.isfile( somepath ):
                if something.endswith( '.conf' ):
                    foundConfFiles.append( something[:-5].upper() ) # Remove the .conf bit and make it UPPERCASE
                else:
                    logging.warning( f"SwordBibleFileCheck: Didn't expect this file in conf folder: {something}" )
        if not foundConfFiles: return 0
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "confirmThisFolder:foundConfFiles", foundConfFiles )

        # See if there's folders for the Sword module files matching the .conf files
        compressedFolder = os.path.join( checkFolderpath, 'modules/', 'texts/', 'ztext/' )
        foundTextFolders = []
        for folderType,subfolderType in ( ('texts','rawtext'), ('texts','ztext'), ('comments','zcom'), ('comments','rawcom'), ('comments','rawcom4'), ):
            mainTextFolder = os.path.join( checkFolderpath, 'modules/', folderType+'/', subfolderType+'/' )
            if os.access( mainTextFolder, os.R_OK ): # The subfolder is readable
                for something in os.listdir( mainTextFolder ):
                    somepath = os.path.join( mainTextFolder, something )
                    if os.path.isdir( somepath ):
                        if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                            continue # don't visit these directories
                        potentialName = something.upper()
                        if potentialName in foundConfFiles:
                            foundTextFiles = []
                            textFolder = os.path.join( mainTextFolder, something+'/' )
                            for something2 in os.listdir( textFolder ):
                                somepath2 = os.path.join( textFolder, something2 )
                                if os.path.isdir( somepath2 ):
                                    if something2 in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                                        continue # don't visit these directories
                                    if something2 != 'lucene':
                                        logging.warning( f"SwordBibleFileCheck1: Didn't expect a subfolder in {something} text folder: {something2}" )
                                elif os.path.isfile( somepath2 ):
                                    if subfolderType == 'rawtext' and something2 in ( 'ot','ot.vss', 'nt','nt.vss' ):
                                        foundTextFiles.append( something2 )
                                    elif subfolderType == 'ztext' and something2 in ( 'ot.bzs','ot.bzv','ot.bzz', 'nt.bzs','nt.bzv','nt.bzz' ):
                                        foundTextFiles.append( something2 )
                                    elif subfolderType == 'zcom' and something2 in ( 'ot.czs','ot.czv','ot.czz', 'nt.czs','nt.czv','nt.czz' ):
                                        foundTextFiles.append( something2 )
                                    elif subfolderType in ('rawcom','rawcom4',):
                                        logging.critical( f"Program not finished yet: confirmThisFolder( {checkFolderpath} ) for rawcom/rawcom4" )
                                    else:
                                        if something2 not in ( 'errata', 'appendix', ):
                                            logging.warning( f"SwordBibleFileCheck1: Didn't expect this file in {something} text folder: {something2}" )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, foundTextFiles )
                            if len(foundTextFiles) >= 2:
                                foundTextFolders.append( something )
                        else:
                            logging.warning( f"SwordBibleFileCheck2: Didn't expect a subfolder in {folderType} folder: {something}" )
                    elif os.path.isfile( somepath ):
                        logging.warning( f"SwordBibleFileCheck2: Didn't expect this file in {folderType} folder: {something}" )
        if not foundTextFolders:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual module folders or files found" )
            return None
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "confirmThisFolder: foundTextFolders", foundTextFolders )
        return foundTextFolders
    # end of confirmThisFolder

    # Main part of SwordBibleFileCheck
    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" SwordBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles = [], []
    numFound = foundFolderCount = foundFileCount = 0
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                continue # don't visit these directories
            foundFolders.append( something ) # Save folder name in case we have to go a level down
            if something in compulsoryTopFolders:
                foundFolderCount += 1
        elif os.path.isfile( somepath ):
            somethingUpper = something.upper()
            if somethingUpper in compulsoryFiles: foundFileCount += 1
    if foundFolderCount == len(compulsoryTopFolders):
        assert foundFileCount == 0
        foundConfNames = confirmThisFolder( givenFolderName )
        numFound = 0 if foundConfNames is None else len(foundConfNames)
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "SwordBibleFileCheck got", numFound, givenFolderName, foundConfNames )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            oB = SwordBible( givenFolderName )
            if autoLoadBooks: oB.loadBooks() # Load and process the file
            return oB
        return numFound
    elif foundFileCount and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    numFound = foundFolderCount = foundFileCount = 0
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"SwordBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    SwordBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ):
                    foundSubfolders.append( something )
                    if something in compulsoryTopFolders: foundFolderCount += 1
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    if somethingUpper in compulsoryFiles: foundFileCount += 1
        except PermissionError: pass # can't read folder, e.g., system folder
        if foundFolderCount == len(compulsoryTopFolders):
            assert foundFileCount == 0
            foundConfNames = confirmThisFolder( tryFolderName )
            if foundConfNames:
                for confName in foundConfNames:
                    foundProjects.append( (tryFolderName,confName) )
                    numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "SwordBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            oB = SwordBible( foundProjects[0][0], foundProjects[0][1] )
            if autoLoadBooks: oB.loadBooks() # Load and process the file
            return oB
        return numFound
# end of SwordBibleFileCheck



class SwordBible( Bible ):
    """
    Class for reading, validating, and converting SwordBible files.
    """
    def __init__( self, sourceFolder=None, moduleName=None, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Bible object.

        The sourceFolder should be the one containing mods.d and modules folders.
        The module name (if needed) should be the name of one of the .conf files in the mods.d folder
            (with or without the .conf on it).
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordBible.__init__( {sourceFolder} {moduleName} {encoding} ) for '{SwordResources.SwordType}'" )

        if not sourceFolder and not moduleName:
            logging.critical( "SwordBible must be passed either a folder path or a module name!" )
            return

         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'Sword Bible object'
        self.objectTypeString = 'CrosswireSword' if SwordResources.SwordType=='CrosswireLibrary' else 'Sword'

        # Now we can set our object variables
        self.sourceFolder, self.moduleName, self.encoding = sourceFolder, moduleName, encoding
        self.SwordInterface = None

        if self.sourceFolder:
            # Do a preliminary check on the readability of our folder
            if not os.access( self.sourceFolder, os.R_OK ):
                logging.critical( f"SwordBible: Folder {self.sourceFolder!r} is unreadable" )

            if not self.moduleName: # If we weren't passed the module name, we need to assume that there's only one
                confFolder = os.path.join( self.sourceFolder, 'mods.d/' )
                foundConfs = []
                for something in os.listdir( confFolder ):
                    somepath = os.path.join( confFolder, something )
                    if os.path.isfile( somepath ) and something.endswith( '.conf' ):
                        foundConfs.append( something[:-5] ) # Drop the .conf bit
                if foundConfs == 0:
                    logging.critical( f"No .conf files found in {confFolder}" )
                elif len(foundConfs) > 1:
                    logging.critical( f"Too many .conf files found in {confFolder}" )
                else:
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "SwordBible.__init__ got", foundConfs[0] )
                    self.moduleName = foundConfs[0]
        self.abbreviation = self.moduleName # First attempt

        # Load the Sword manager and find our module
        if self.SwordInterface is None and SwordResources.SwordType is not None:
            self.SwordInterface = SwordResources.SwordInterface() # Load the Sword library
        if self.SwordInterface is None: # still
            logging.critical( "SwordBible: no Sword interface available" )
            return
        #try: self.SWMgr = Sword.SWMgr()
        #except NameError:
            #logging.critical( f"Unable to initialise {self.moduleName!r} module -- no Sword manager available" )
            #return # our Sword import must have failed
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE and SwordResources.SwordType=='CrosswireLibrary':
            availableGlobalOptions = [str(option) for option in self.SwordInterface.library.getGlobalOptions()]
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "availableGlobalOptions", availableGlobalOptions )
        # Don't need to set options if we use getRawEntry() rather than stripText() or renderText()
        #for optionName in ( 'Headings', 'Footnotes', 'Cross-references', "Strong's Numbers", 'Morphological Tags', ):
            #self.SWMgr.setGlobalOption( optionName, 'On' )

        if self.sourceFolder:
            self.SwordInterface.library.augmentModules( str(self.sourceFolder), False ) # Add our folder to the SW Mgr

        availableModuleCodes = []
        for j,something in enumerate(self.SwordInterface.library.getModules()):
            # something can be a moduleBuffer (Crosswire) or just a string (BOS)
            if SwordResources.SwordType == 'CrosswireLibrary':
                if BibleOrgSysGlobals.strictCheckingFlag: assert not isinstance( something, str )
                moduleID = something.getRawData()
            else:
                if BibleOrgSysGlobals.strictCheckingFlag: assert isinstance( something, str )
                moduleID = something
            if BibleOrgSysGlobals.strictCheckingFlag: assert isinstance( moduleID, str )

            if moduleID.upper() == self.moduleName.upper(): self.moduleName = moduleID # Get the case correct
            #module = SWMgr.getModule( moduleID )
            #if 0:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{j} {module.getName()} ({module.getType()}) {module.getLanguage()} {module.getEncoding()!r}" )
                #try: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'    {module.getDescription()} {module.getMarkup()!r} {module.getDirection()} {""}' )
                #except UnicodeDecodeError: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "   Description is not Unicode!" )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "moduleID", repr(moduleID) )
            availableModuleCodes.append( moduleID )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Available module codes:", availableModuleCodes )

        if self.moduleName not in availableModuleCodes:
            logging.critical( f"Unable to find {self.moduleName!r} Sword module" )
            if BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.verbosityLevel > 2:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Available module codes:", availableModuleCodes )

        self.abbreviation = self.moduleName # Perhaps a better attempt
        self.__loadModuleDetails()
    # end of SwordBible.__init__


    def __loadModuleDetails( self ) -> None:
        """
        Save what the .conf file says about the module, e.g., its name, language, and licence.
        """
        moduleConfigurations = getattr( self.SwordInterface.library, 'confs', {} ) # The CrossWire library doesn't have this
        moduleConfiguration = moduleConfigurations.get( self.moduleName )
        if moduleConfiguration is None and self.sourceFolder:
            moduleConfiguration = SwordModuleConfiguration( self.moduleName, str(self.sourceFolder) )
            try: moduleConfiguration.loadConf()
            except OSError as err: logging.error( f"SwordBible: Unable to read the .conf file for {self.moduleName}: {err}" )
        if moduleConfiguration is None or not moduleConfiguration.confDict: return

        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['Sword'] = details = {}
        for fieldName,value in moduleConfiguration.confDict.items():
            if fieldName == 'CipherKey': continue # That's private
            if fieldName != 'History': # Each entry in the history also has a version number
                values = value if isinstance( value, list ) else [value]
                translations = [item for item in values if isinstance( item, tuple )] # e.g., Description_fr is ('fr',description)
                for language,text in translations: details[f'{fieldName}_{language}'] = text
                if translations: values = [item for item in values if not isinstance( item, tuple )] or [translations[0][1]]
                value = values if len(values)>1 else values[0]
            details[fieldName] = value
        # The module's own name for itself is better than the name of the .conf file (which is always lowercase)
        if moduleConfiguration.confDict.get( 'Name' ): self.abbreviation = moduleConfiguration.confDict['Name']
        self.applySuppliedMetadata( 'Sword' )
    # end of SwordBible.__loadModuleDetails


    def loadBooks( self ) -> None:
        """
        Load the compressed data file and import book elements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "SwordBible.loadBooks()" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nLoading {self.moduleName} module…" )

        self.SwordInterface.loadBooks( self, self.moduleName )

        #try: module = self.SwordInterface.library.getModule( self.moduleName )
        #except AttributeError: # probably no SWMgr
            #logging.critical( f"Unable to load {self.moduleName!r} module -- no Sword loader available" )
            #return
        #if module is None:
            #logging.critical( f"Unable to load {self.moduleName!r} module -- not known by Sword" )
            #return

        #if SwordResources.SwordType=='CrosswireLibrary': # need to load the module
            #markupCode = ord( module.getMarkup() )
            #encoding = ord( module.getEncoding() )
            #if encoding == ENC_LATIN1: self.encoding = 'latin-1'
            #elif encoding == ENC_UTF8: self.encoding = 'utf-8'
            #elif encoding == ENC_UTF16: self.encoding = 'utf-16'
            #elif BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

            #if BibleOrgSysGlobals.verbosityLevel > 3:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'Description: {module.getDescription()!r}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'Direction: {ord(module.getDirection())!r}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'Encoding: {encoding!r}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'Language: {module.getLanguage()!r}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'Markup: {markupCode!r}={FMT_DICT[markupCode]}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'Name: {module.getName()!r}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'RenderHeader: {module.getRenderHeader()!r}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'Type: {module.getType()!r}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'IsSkipConsecutiveLinks: {module.isSkipConsecutiveLinks()!r}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'IsUnicode: {module.isUnicode()!r}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'IsWritable: {module.isWritable()!r}' )
                ##return

            #bookCount = 0
            #currentBBB = None
            #for index in range( 999999 ):
                #module.setIndex( index )
                #if module.getIndex() != index: break # Gone too far

                ## Find where we're at
                #verseKey = module.getKey()
                #verseKeyText = verseKey.getShortText()
                ##if '2' in verseKeyText: assert False, "We want to stop here" # for debugging first verses
                ##if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'\nvkst={verseKeyText!r} vkix={verseKey.getIndex()}' )

                ##nativeVerseText = module.renderText().decode( self.encoding, 'replace' )
                ##nativeVerseText = str( module.renderText() ) if self.encoding=='utf-8' else str( module.renderText(), encoding=self.encoding )
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'getRenderHeader: {len(module.getRenderHeader())} {module.getRenderHeader()!r}' )
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'stripText: {len(module.stripText())} {module.stripText()!r}' )
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'renderText: {len(str(module.renderText()))} {str(module.renderText())!r}' )
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'getRawEntry: {len(module.getRawEntry())} {module.getRawEntry()!r}' )
                #try: nativeVerseText = module.getRawEntry()
                ##try: nativeVerseText = str( module.renderText() )
                #except UnicodeDecodeError: nativeVerseText = ''

                #if ':' not in verseKeyText:
                    #if BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.verbosityLevel > 2:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Unusual Sword verse key: {verseKeyText} (gave {nativeVerseText!r})" )
                    #if BibleOrgSysGlobals.debugFlag:
                        #assert verseKeyText in ( '[ Module Heading ]', '[ Testament 1 Heading ]', '[ Testament 2 Heading ]', )
                    #if BibleOrgSysGlobals.verbosityLevel > 3:
                        #if markupCode == FMT_OSIS:
                            #match = re.search( '<milestone ([^/>]*?)type="x-importer"([^/>]*?)/>', nativeVerseText )
                            #if match:
                                #attributes = match.group(1) + match.group(2)
                                #match2 = re.search( 'subType="(.+?)"', attributes )
                                #subType = match2.group(1) if match2 else None
                                #if subType and subType.startswith( 'x-' ): subType = subType[2:] # Remove the x- prefix
                                #match2 = re.search( 'n="(.+?)"', attributes )
                                #n = match2.group(1) if match2 else None
                                #if n: n = n.replace( '$', '' ).strip()
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Module created by {subType} {n}" )
                    #continue
                #vkBits = verseKeyText.split()
                #assert len(vkBits) == 2
                #osisBBB = vkBits[0]
                #BBB = bos_books_codes_py.osis_book_code_to_bos_book_code( osisBBB )
                #if isinstance( BBB, list ): BBB = BBB[0] # We sometimes get a list of options -- take the first = most likely one
                #vkBits = vkBits[1].split( ':' )
                #assert len(vkBits) == 2
                #C, V = vkBits
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'At {BBB} {C}:{V}' )

                ## Start a new book if necessary
                #if BBB != currentBBB:
                    #if currentBBB is not None and haveText: # Save the previous book
                        #dPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Saving", currentBBB, bookCount )
                        #self.stashBook( thisBook )
                    ## Create the new book
                    #if BibleOrgSysGlobals.verbosityLevel > 2:  vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'  Loading {self.moduleName} {BBB}…' )
                    #thisBook = BibleBook( self, BBB )
                    #thisBook.objectNameString = 'Sword Bible Book object'
                    #thisBook.objectTypeString = 'Sword Bible'
                    #currentBBB, currentC, haveText = BBB, '0', False
                    #bookCount += 1

                #if C != currentC:
                    #thisBook.addLine( 'c', C )
                    ##if C == '2': assert False, "We want to stop here"
                    #currentC = C

                #if nativeVerseText:
                    #haveText = True
                    #if markupCode == FMT_OSIS: importOSISVerseLine( nativeVerseText, thisBook, self.moduleName, BBB, C, V )
                    #elif markupCode == FMT_GBF: importGBFVerseLine( nativeVerseText, thisBook, self.moduleName, BBB, C, V )
                    #elif markupCode == FMT_THML: importTHMLVerseLine( nativeVerseText, thisBook, self.moduleName, BBB, C, V )
                    #else:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'markupCode', repr(markupCode) )
                        #if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        #return

            #if currentBBB is not None and haveText: # Save the very last book
                #dPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Saving", self.moduleName, currentBBB, bookCount )
                #self.stashBook( thisBook )


        #elif SwordResources.SwordType=='OurCode': # module is already loaded above
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "moduleConfig =", module.SwordModuleConfiguration )
            #self.books = module.books

        self.doPostLoadProcessing()
    # end of SwordBible.load
# end of SwordBible class



# Writing Sword modules
SWORD_MILESTONED_ELEMENTS = ('div','p','lg','l',) # OSIS containers that can span verses, so Sword needs them as sID/eID milestones (like osis2mod)
OSIS_TOKEN_RE = re.compile( r'<[^>]*>|[^<]+' )
OSIS_ATTRIBUTE_RE = re.compile( r'([\w:]+)="([^"]*)"' )
OSIS_VERSE_START_RE = re.compile( r'<verse\b[^<>]*>' ) # Milestoned or container verse starts (and ends, which have no osisID or sID)
SWORD_BOOK_REMAPS = { 'DanGr': { 13:('Sus',1), 14:('Bel',1) } } # Chapters that a versification without the whole book might have as separate books
SWORD_BOOK_SUBSTITUTIONS = { 'DanGr':'Dan', 'EsthGr':'Esth' } # A Greek book can go into the place of the usual book if the text doesn't have that
SWORD_DISCARD_KEY = (-1,-1) # For text that has no place in the versification (e.g., the rest of Greek Daniel)


def getSwordBookCode( BBB:str|None ) -> str|None:
    """ Returns the book code as used in Sword's versifications, e.g., DanGr for DNG. """
    if not BBB: return None
    return bos_books_codes_py.bos_to_sword_book_code( BBB ) or bos_books_codes_py.bos_to_osis_book_code( BBB )
# end of getSwordBookCode


class SwordVersificationLayout:
    """
    The verse index layout of a Sword versification (as compiled into the Sword library) in the ot and nt files:
        0 = (empty), 1 = testament heading, then for each book: book heading, then for each chapter: chapter heading, verses
    """
    def __init__( self, versificationName:str, textChapters:Iterable[tuple[str|None,int]]=() ) -> None:
        """
        If the (SwordBookCode,C) chapters of the text are given,
            then books that the versification doesn't have can use the places of books that the text doesn't have:
                Greek Daniel can go into Daniel, Greek Esther into Esther, and the Letter of Jeremiah into Baruch 6.
        """
        from BibleOrgSys.Formats.SwordVersifications import SWORD_VERSIFICATIONS
        self.name = versificationName
        self.books:dict[str,tuple[int,int,list[int],tuple[int,...]]] = {} # SwordBookCode: (testament, bookHeadingIndex, chapterHeadingIndexes, verseCounts)
        self.testamentSizes = [2, 2]
        for testament,testamentBooks in enumerate( SWORD_VERSIFICATIONS[versificationName] ):
            index = 2
            for swordBookCode,verseCounts in testamentBooks:
                bookIndex = index
                index += 1
                chapterIndexes = []
                for numVerses in verseCounts:
                    chapterIndexes.append( index )
                    index += 1 + numVerses
                self.books[swordBookCode] = (testament, bookIndex, chapterIndexes, verseCounts)
            self.testamentSizes[testament] = index

        textChapters = set( textChapters )
        textBooks = {swordBookCode for swordBookCode,_C in textChapters}
        self.substitutions:dict[str,str] = { swordBookCode:targetCode for swordBookCode,targetCode in SWORD_BOOK_SUBSTITUTIONS.items()
                                if swordBookCode in textBooks and swordBookCode not in self.books
                                and targetCode in self.books and targetCode not in textBooks }
        self.EpJerIsBar6 = 'EpJer' in textBooks and 'EpJer' not in self.books \
                                and 'Bar' in self.books and len(self.books['Bar'][2]) >= 6 and ('Bar',6) not in textChapters

    def getTextReference( self, swordBookCode:str, C:int ) -> list[tuple[str,int]]:
        """ Returns the (SwordBookCode,C) chapters of the text that would go into the given chapter of this versification. """
        if self.EpJerIsBar6 and (swordBookCode,C) == ('Bar',6): return [('EpJer',1), ('EpJer',6)]
        for textBookCode,targetCode in self.substitutions.items():
            if targetCode == swordBookCode: return [(textBookCode,C)]
        return [(swordBookCode,C)]

    def getBookStatus( self, swordBookCode:str|None ) -> str|None:
        """ Returns 'whole', 'partial' (some chapters as separate books), or None. """
        if swordBookCode in self.books or swordBookCode in self.substitutions: return 'whole'
        if swordBookCode == 'EpJer' and self.EpJerIsBar6: return 'whole'
        if any( targetCode in self.books for targetCode,_C in SWORD_BOOK_REMAPS.get( swordBookCode, {} ).values() ): return 'partial'
        return None

    def getKey( self, swordBookCode:str|None, C:int, V:int ) -> tuple[int,int]|None:
        """ Returns (testament, index) or None if the reference isn't in the versification. """
        if swordBookCode == 'EpJer' and self.EpJerIsBar6:
            if C not in (0,1,6): return None # The only chapter can be numbered as either 1 or 6
            swordBookCode, C = 'Bar', 6
        elif swordBookCode in self.substitutions:
            targetCode, targetC = SWORD_BOOK_REMAPS.get( swordBookCode, {} ).get( C, (None,C) )
            if targetCode in self.books: swordBookCode, C = targetCode, targetC # e.g., Greek Daniel 13 goes into Susanna if there is one
            else: swordBookCode = self.substitutions[swordBookCode]
        elif swordBookCode not in self.books: # See if this chapter is a separate book in this versification
            targetCode, C = SWORD_BOOK_REMAPS.get( swordBookCode, {} ).get( C, (None,C) )
            if targetCode not in self.books: return None
            swordBookCode = targetCode
        testament, bookIndex, chapterIndexes, verseCounts = self.books[swordBookCode]
        if C == 0: return (testament, bookIndex) if V == 0 else None
        if C > len(chapterIndexes): return None
        if V == 0: return (testament, chapterIndexes[C-1])
        if V > verseCounts[C-1]: return None
        return (testament, chapterIndexes[C-1] + V)
# end of class SwordVersificationLayout


def getOSISVerseReferences( OSISText:str ) -> list[tuple[str|None,int,int]]:
    """
    Returns a list of (SwordBookCode, C, V) for the verses in the OSIS text.

    Verse tags that can't be read (e.g., from broken OSIS) are ignored.
    """
    references = []
    for match in OSIS_VERSE_START_RE.finditer( OSISText ):
        attributes = dict( OSIS_ATTRIBUTE_RE.findall( match.group() ) )
        for osisID in (attributes.get( 'osisID' ) or attributes.get( 'sID' ) or '').split():
            bits = osisID.split( '.' )
            try: BBB = bos_books_codes_py.osis_book_code_to_bos_book_code( bits[0] )
            except Exception: BBB = None
            try: references.append( (getSwordBookCode( BBB ), int(bits[1]), int(bits[2])) )
            except (IndexError, ValueError): pass
    return references
# end of getOSISVerseReferences


SWORD_VERSIFICATION_DESCRIPTIONS = { # To help explain the choice to the user
    'KJV':' (KJV numbering, no deuterocanon)', 'KJVA':' (KJV numbering, with the KJV Apocrypha)',
    'NRSV':' (NRSV numbering, no deuterocanon)', 'NRSVA':' (NRSV numbering, with the deuterocanon)',
    'MT':' (Hebrew Old Testament numbering, no New Testament)', 'Leningrad':' (Hebrew Old Testament numbering and book order, no New Testament)',
    'German':' (Hebrew Old Testament numbering, with the New Testament)', 'Luther':' (Luther Bible, mostly Hebrew Old Testament numbering)',
    'Catholic':' (Catholic Bible numbering)', 'Catholic2':' (Catholic Bible numbering, with Esther 16 separate)',
    'Vulg':' (Latin Vulgate numbering)', 'LXX':' (Septuagint numbering)', 'Orthodox':' (Greek Orthodox numbering)',
    'Synodal':' (Russian Synodal numbering)', 'SynodalProt':' (Russian Synodal numbering, Protestant canon)',
    'Calvin':' (French Calvin Bible numbering)', 'DarbyFr':' (French Darby Bible numbering)', 'Segond':' (French Louis Segond numbering)',
    }

def chooseSwordVersification( OSISText:str ) -> str:
    """
    Returns the name of the Sword versification that fits the OSIS text best,
        e.g., KJV for most English Bibles, NRSVA for one with the deuterocanon,
        or German (Hebrew Old Testament numbering) for a Bible that follows the Hebrew numbering.

    The best fit is the one that drops the fewest verses (because they're in books that it doesn't have),
        then the one with the fewest verses that would be appended to a previous verse (because it doesn't have them)
        plus empty verse slots in the chapters that the text has (so that a versification that's merely bigger doesn't win).
    Ties go to the one with fewer appended verses, then to the first in SWORD_VERSIFICATION_NAMES (KJV first).

    (Sword front-ends only know the versifications that are compiled into them,
        so we can't make a superset one of our own.)
    """
    from BibleOrgSys.Formats.SwordVersifications import SWORD_VERSIFICATION_NAMES
    references = set( getOSISVerseReferences( OSISText ) )
    chapters = {(swordBookCode,C) for swordBookCode,C,_V in references}
    bestName, bestScore = SWORD_VERSIFICATION_NAMES[0], None
    results:dict[str,tuple[int,int,int]] = {} # versificationName: (numDropped, numAppended, numEmpty)
    for versificationName in SWORD_VERSIFICATION_NAMES: # In order of preference (so we only change for a better fit)
        layout = SwordVersificationLayout( versificationName, chapters )
        numDropped = numAppended = 0
        for swordBookCode,C,V in references:
            if layout.getKey( swordBookCode, C, V ) is None:
                if layout.getBookStatus( swordBookCode ) == 'whole': numAppended += 1
                else: numDropped += 1
        numEmpty = 0
        for swordBookCode,(_testament,_bookIndex,_chapterIndexes,verseCounts) in layout.books.items():
            for C,numVerses in enumerate( verseCounts, start=1 ):
                for textBookCode,textC in layout.getTextReference( swordBookCode, C ):
                    if (textBookCode,textC) in chapters:
                        numEmpty += sum( 1 for V in range( 1, numVerses+1 ) if (textBookCode,textC,V) not in references )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  chooseSwordVersification: {versificationName} would drop {numDropped:,} and append {numAppended:,} of {len(references):,} verses and leave {numEmpty:,} empty" )
        results[versificationName] = (numDropped, numAppended, numEmpty)
        score = (numDropped, numAppended+numEmpty, numAppended)
        if bestScore is None or score < bestScore:
            bestName, bestScore = versificationName, score

    # Explain the choice to the user
    def describe( versificationName:str ) -> str:
        numDropped, numAppended, numEmpty = results[versificationName]
        return f"{numDropped:,} dropped, {numAppended:,} appended to the previous verse, {numEmpty:,} empty slots"
    ranking = sorted( results, key=lambda name: ((lambda d,a,e: (d,a+e,a))(*results[name]), SWORD_VERSIFICATION_NAMES.index(name)) )
    message = f"Chose the Sword {bestName} versification{SWORD_VERSIFICATION_DESCRIPTIONS.get( bestName, '' )} because it fits these {len(references):,} verses best: {describe( bestName )}"
    comparisons = [f"next best {ranking[1]}: {describe( ranking[1] )}"] if len(ranking) > 1 else []
    if SWORD_VERSIFICATION_NAMES[0] not in (bestName, ranking[1]):
        comparisons.append( f"{SWORD_VERSIFICATION_NAMES[0]}: {describe( SWORD_VERSIFICATION_NAMES[0] )}" )
    if comparisons: message += f" ({'; '.join( comparisons )})"
    logging.info( f"chooseSwordVersification: {message}" )
    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  {message}" )
    return bestName
# end of chooseSwordVersification

def getSwordSubstitutions( OSISText:str, versificationName:str ) -> dict[str,str]:
    """ Returns the Sword books of the text which use the place of a different book in the versification, e.g., {'DanGr':'Dan'}. """
    layout = SwordVersificationLayout( versificationName, {(swordBookCode,C) for swordBookCode,C,_V in getOSISVerseReferences( OSISText )} )
    return layout.substitutions
# end of getSwordSubstitutions


def writeSwordRawTextModule( OSISText:str, dataFolderpath:Path, importerName:str, versificationName:str|None=None ) -> tuple[str,str,dict[str,int]]:
    """
    Split a (valid, milestoned verses and chapters) OSIS document into the entries of a Sword RawText module
        with the given Sword versification (or else the one that fits the text best, e.g., KJV, NRSVA, or German for Hebrew numbering),
        and write the ot, nt, ot.vss and nt.vss files.

    This follows the conventions of CrossWire's osis2mod:
        - containers that can span verses (div, p, lg, l) become sID/eID milestones (with p becoming div type="x-p"),
        - book introductions go into the book heading entry (e.g., Gen 0:0), and the chapter milestone into the chapter heading (e.g., Gen 1:0),
        - end tags following a verse stay with that verse, but headings and other material before a verse
            go into that verse wrapped in a x-preverse milestone,
        - verse ranges (multiple osisIDs) are linked to the same entry,
        - verses and chapters not in the versification are appended to the last valid entry,
        - books not in the versification are skipped,
        - but if the versification has some chapters as separate books (e.g., Greek Daniel 13 as Susanna),
            those chapters go there and the rest of the book is skipped,
        - but Greek Daniel and Greek Esther go into Daniel and Esther if the text doesn't have those,
            and the Letter of Jeremiah goes into Baruch 6 (if the versification doesn't have places for them).

    Returns the Sword module driver ('RawText', or 'RawText4' if an entry is too long for 16-bit sizes),
        the versification name (for the conf file), and a dictionary of counts (e.g., for verses that had to be appended).
    """
    import struct, unicodedata
    from BibleOrgSys.Formats.SwordVersifications import SWORD_VERSIFICATIONS
    if versificationName not in SWORD_VERSIFICATIONS:
        if versificationName: logging.error( f"writeSwordRawTextModule: We don't have the {versificationName!r} Sword versification so choosing one" )
        versificationName = chooseSwordVersification( OSISText )
    layout = SwordVersificationLayout( versificationName, {(swordBookCode,C) for swordBookCode,C,_V in getOSISVerseReferences( OSISText )} )
    for swordBookCode,targetCode in (*layout.substitutions.items(), *((('EpJer','Bar 6'),) if layout.EpJerIsBar6 else ())):
        logging.info( f"writeSwordRawTextModule: Putting {swordBookCode} into {targetCode} because it's not in the {versificationName} versification" )
    testamentSizes = layout.testamentSizes

    def getKey( swordBookCode:str|None, C:int, V:int ) -> tuple[int,int]|None:
        return layout.getKey( swordBookCode, C, V )

    entries:dict[tuple[int,int],list[str]] = {} # The text pieces for each entry
    links:dict[tuple[int,int],tuple[int,int]] = {} # Linked verses (for verse ranges)
    counts:dict[str,int] = {'appendedVerses':0, 'skippedBooks':0, 'skippedVerses':0, 'linkedVerses':0}
    milestoneStack:list[tuple[str,str]] = [] # (OSISTag, eIDMilestoneString)
    buffer:list[tuple[str,bool]] = [] # Material after a verse end or chapter start (string, isEndLike) not yet allocated
    buffering = False
    currentKey:tuple[int,int]|None = None
    currentBBB = skippingBookDepth = None
    currentBookIsPartial = False # True if only some chapters are in the versification (as separate books)
    lastC = 0
    milestoneNumber = preverseNumber = 0

    def addText( key:tuple[int,int], text:str ) -> None:
        entries.setdefault( key, [] ).append( text )

    def flushBuffer( nextKey:tuple[int,int]|None, preverse:bool=False ) -> None:
        """
        Allocate the buffered material: end tags (and whitespace) stay with the current entry,
            the rest goes to the start of the next entry (wrapped as preverse material if requested).
        """
        nonlocal preverseNumber, buffering
        ix = 0
        while ix < len(buffer) and buffer[ix][1]: ix += 1
        if currentKey is not None:
            for text,_isEndLike in buffer[:ix]: addText( currentKey, text )
        remainder = ''.join( text for text,_isEndLike in buffer[ix:] )
        buffer.clear()
        buffering = False
        if nextKey is None: nextKey = currentKey
        if remainder.strip() and nextKey is not None:
            if preverse and nextKey != currentKey:
                preverseNumber += 1
                remainder = f'<div type="x-milestone" subType="x-preverse" sID="pv{preverseNumber}"/>{remainder}<div type="x-milestone" subType="x-preverse" eID="pv{preverseNumber}"/>'
            addText( nextKey, remainder )

    startOfBooks = OSISText.find( '<div ' )
    for match in OSIS_TOKEN_RE.finditer( OSISText, startOfBooks if startOfBooks!=-1 else 0 ):
        token = match.group()
        if token[0] != '<': # Text (whitespace is normalised at the end)
            if skippingBookDepth is None and currentBBB:
                if buffering or currentKey is None: buffer.append( (token, token.isspace()) )
                else: addText( currentKey, token )
            continue
        if token.startswith( '<!--' ) or token.startswith( '<?' ): continue
        tagName = token[1:].split( None, 1 )[0].rstrip( '/>' ).lstrip( '/' )
        isEndTag, isEmptyTag = token[1] == '/', token.endswith( '/>' )

        if skippingBookDepth is not None: # Skip a book that's not in the versification
            if tagName == 'div' and not isEmptyTag:
                if isEndTag:
                    if len(milestoneStack) == skippingBookDepth: skippingBookDepth = currentBBB = None
                    else: milestoneStack.pop()
                else: milestoneStack.append( ('div', '') )
            continue

        if tagName == 'verse' and isEmptyTag:
            attributes = dict( OSIS_ATTRIBUTE_RE.findall( token ) )
            if 'sID' not in attributes: # Verse end -- just drop the milestone
                buffering = True
                continue
            keys = []
            for osisID in attributes.get( 'osisID', attributes['sID'] ).split():
                bits = osisID.split( '.' )
                try: keys.append( getKey( currentBBB, int(bits[1]), int(bits[2]) ) )
                except (IndexError, ValueError): keys.append( None )
            validKeys = [key for key in keys if key is not None]
            if validKeys:
                flushBuffer( validKeys[0], preverse=True )
                currentKey = validKeys[0]
                for key in validKeys[1:]: links[key] = currentKey; counts['linkedVerses'] += 1
            elif currentBookIsPartial: # It's in a part of the book that's not in the versification, so skip it
                counts['skippedVerses'] += 1
                flushBuffer( SWORD_DISCARD_KEY )
                currentKey = SWORD_DISCARD_KEY
            else: # Not in the versification, so append it to the last entry
                logging.info( f"writeSwordRawTextModule: {attributes['sID']} is not in the {versificationName} versification so appending it to the previous verse" )
                counts['appendedVerses'] += 1
                flushBuffer( currentKey )
            continue

        if tagName == 'chapter' and isEmptyTag and ' sID="' in token and currentBBB:
            attributes = dict( OSIS_ATTRIBUTE_RE.findall( token ) )
            try: lastC = int( attributes.get( 'osisID', attributes['sID'] ).split('.')[1] )
            except (IndexError, ValueError): lastC = 0
            chapterKey = getKey( currentBBB, lastC, 0 ) if lastC else None
            if chapterKey is None and currentBookIsPartial: chapterKey = SWORD_DISCARD_KEY
            flushBuffer( chapterKey )
            if chapterKey is not None: currentKey = chapterKey
            if currentKey is not None: addText( currentKey, token )
            buffering = True # Material until the first verse is buffered
            continue

        if tagName in SWORD_MILESTONED_ELEMENTS and not isEmptyTag:
            if isEndTag:
                if not milestoneStack: continue
                OSISTag, eIDString = milestoneStack.pop()
                if OSISTag == 'book': # The end of a book
                    buffer.append( (eIDString, True) )
                    flushBuffer( currentKey )
                    currentBBB = None
                    continue
                token = eIDString
            else:
                milestoneNumber += 1
                attributes = OSIS_ATTRIBUTE_RE.findall( token )
                attribDict = dict( attributes )
                if tagName == 'p':
                    milestoneTag = 'div'
                    attributes = [('type','x-p')] + ([('subType',attribDict['type'])] if 'type' in attribDict else []) \
                                    + [(name,value) for name,value in attributes if name not in ('type','subType')]
                else: milestoneTag = tagName
                attributeString = ''.join( f' {name}="{value}"' for name,value in attributes )
                eIDAttributes = ''.join( f' {name}="{value}"' for name,value in attributes if name in ('type','subType','level') )
                isBook = tagName == 'div' and attribDict.get( 'type' ) == 'book'
                milestoneStack.append( ('book' if isBook else tagName, f'<{milestoneTag} eID="gen{milestoneNumber}"{eIDAttributes}/>') )
                token = f'<{milestoneTag}{attributeString} sID="gen{milestoneNumber}"/>'
                if isBook:
                    try: BBB = bos_books_codes_py.osis_book_code_to_bos_book_code( attribDict.get('osisID','') )
                    except Exception: BBB = None
                    currentBBB = getSwordBookCode( BBB ) # NOTE: currentBBB is a Sword book code from here on
                    lastC = 0
                    bookStatus = layout.getBookStatus( currentBBB )
                    if bookStatus is None:
                        logging.warning( f"writeSwordRawTextModule: Skipping {attribDict.get('osisID')} book which isn't in the {versificationName} versification" )
                        counts['skippedBooks'] += 1
                        milestoneStack.pop()
                        skippingBookDepth = len( milestoneStack )
                        continue
                    currentBookIsPartial = bookStatus == 'partial'
                    if currentBookIsPartial:
                        logging.info( f"writeSwordRawTextModule: Only using some chapters of {attribDict.get('osisID')} (as separate books) in the {versificationName} versification" )
                    flushBuffer( None )
                    currentKey = SWORD_DISCARD_KEY if currentBookIsPartial else getKey( currentBBB, 0, 0 )
                    buffering = False
        if currentBBB is None: continue # Outside the books
        isEndLike = isEndTag or (isEmptyTag and ' eID="' in token)
        if buffering or currentKey is None: buffer.append( (token, isEndLike) )
        else: addText( currentKey, token )
    flushBuffer( currentKey )

    # Now write the module files
    entryTexts = { key: unicodedata.normalize( 'NFC', ' '.join( ''.join( pieces ).split() ) ) for key,pieces in entries.items() }
    for testament in (0,1): entryTexts[(testament,1)] = f'<milestone type="x-importer" subType="x-{importerName}"/>'
    encodedTexts = { key: text.encode( 'utf-8' ) for key,text in entryTexts.items() if text and key != SWORD_DISCARD_KEY }
    moduleDriver, indexFormat = ('RawText4','II') if any( len(data) > 0xFFFF for data in encodedTexts.values() ) else ('RawText','IH')
    os.makedirs( dataFolderpath, exist_ok=True )
    for testament,filename in ((0,'ot'),(1,'nt')):
        with open( os.path.join( dataFolderpath, filename ), 'wb' ) as textFile, \
             open( os.path.join( dataFolderpath, filename+'.vss' ), 'wb' ) as indexFile:
            offset, positions = 0, {}
            for index in range( testamentSizes[testament] ):
                key = (testament, index)
                if key in links: continue # Done below
                data = encodedTexts.get( key, b'' )
                positions[index] = (offset, len(data))
                textFile.write( data )
                offset += len(data)
            for (linkTestament,index),(_targetTestament,targetIndex) in links.items():
                if linkTestament == testament: positions[index] = positions[targetIndex]
            indexFile.write( b''.join( struct.pack( indexFormat, *positions[index] ) for index in range( testamentSizes[testament] ) ) )
    return moduleDriver, versificationName, counts
# end of writeSwordRawTextModule


def getSwordLocaleBookName( BibleObject, BBB:BookCode ) -> str|None:
    """
    Returns the short book name (from \\h or else \\toc2) for a Sword locale if there is one,
        because the assumed book name is usually the long \\toc1 name (e.g., "The Book of Genesis"),
        which gives the same abbreviations (like "THE") for many books.
    """
    try: shortName = BibleObject.books[BBB].getField( 'h' ) or BibleObject.getShortTOCName( BBB )
    except (KeyError, AttributeError): shortName = None
    if shortName: shortName = VERSE_CHARACTER_MARKER_RE.sub( '', shortName ) # e.g., OET-LV Yō\\sup ʼēl\\sup*
    return shortName.strip() if shortName and shortName.strip() else BibleObject.getAssumedBookName( BBB ) # from BibleOrgSys.Formats.USFMBible (which gets it from BibleOrgSys.Formats.USFMBibleBook)
# end of SwordBible.getSwordLocaleBookName


def writeSwordLocale( BibleObject, name, description, BibleOrganisationalSystem, getBookNameFunction, localeFilepath, substitutions:dict[str,str]|None=None ) -> None:
    """
    Writes a UTF-8 Sword locale file containing the book names and abbreviations.

    substitutions can be given if any books use the place of a different book, e.g., {'DanGr':'Dan'}
    """
    def getOurSwordBookCode( BBB:BookCode ) -> str:
        swordBookCode = bos_books_codes_py.bos_to_sword_book_code( BBB )
        return substitutions.get( swordBookCode, swordBookCode ) if substitutions else swordBookCode
    def getEnglishName( BBB:BookCode ) -> str: # which is the key for the book name
        swordBookCode = getOurSwordBookCode( BBB )
        if swordBookCode != bos_books_codes_py.bos_to_sword_book_code( BBB ): BBB = {'Dan':'DAN', 'Esth':'EST'}[swordBookCode]
        return bos_books_codes_py.get_english_name_nr( BBB )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Writing Sword locale file {localeFilepath}…" )

    # Books without a Sword book code (e.g., front matter or glossaries) can't be in the locale
    swordBookList = [BBB for BBB in BibleOrganisationalSystem.getBookList()
                        if BBB in BibleObject.books and bos_books_codes_py.bos_to_sword_book_code( BBB )]

    with open( localeFilepath, 'wt', encoding='utf-8' ) as SwLocFile:
        SwLocFile.write( f'[Meta]\nName={name}\n' )
        SwLocFile.write( f'Description={description}\n' )
        SwLocFile.write( 'Encoding=UTF-8\n\n[Text]\n' )

        # This first section contains EnglishBookName=VernacularBookName
        bookList = []
        for BBB in swordBookList:
            vernacularName = getBookNameFunction(BBB)
            SwLocFile.write( f'{getEnglishName(BBB)}={vernacularName}\n' ) # Write the first English book name and the language book name
            bookList.append( vernacularName )

        # This second section contains many VERNACULARABBREV=SwordBookAbbrev
        SwLocFile.write( '\n[Book Abbrevs]\n' )
        abbreviationList = []
        for BBB in swordBookList: # First pass writes the full vernacular book names (with and without spaces removed)
            swordAbbrev = getOurSwordBookCode( BBB )
            vernacularName = getBookNameFunction(BBB).upper()
            #assert vernacularName not in abbreviationList
            if vernacularName in abbreviationList:
                if BibleOrgSysGlobals.debugFlag:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter._writeSwordLocale: ToProgrammer — vernacular name IS in abbreviationList — what does this mean? Why? {abbreviationList!r} {vernacularName}" )
                logger.debug( f"BibleWriter._writeSwordLocale: ToProgrammer — vernacular name IS in abbreviationList — what does this mean? Why? {abbreviationList!r} {vernacularName}" )
            SwLocFile.write( f'{vernacularName}={swordAbbrev}\n' ) # Write the UPPER CASE language book name and the Sword abbreviation
            abbreviationList.append( vernacularName )
            if ' ' in vernacularName:
                vernacularAbbrev = vernacularName.replace( ' ', '' )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert vernacularAbbrev not in abbreviationList
                SwLocFile.write( f'{vernacularAbbrev}={swordAbbrev}\n' ) # Write the UPPER CASE language book name and the Sword abbreviation
                abbreviationList.append( vernacularAbbrev )
        for BBB in swordBookList: # Second pass writes the shorter vernacular book abbreviations
            swordAbbrev = getOurSwordBookCode( BBB )
            vernacularName = getBookNameFunction(BBB).replace( ' ', '' ).upper()
            vernacularAbbrev = vernacularName
            if len(vernacularName)>4  or (len(vernacularName)>3 and not vernacularName[0].isdigit):
                vernacularAbbrev = vernacularName[:4 if vernacularName[0].isdigit() else 3]
                if vernacularAbbrev in abbreviationList:
                    if swordAbbrev == 'Philem':
                        vernacularAbbrev = vernacularName[:5]
                        if vernacularAbbrev not in abbreviationList:
                            SwLocFile.write( f'{vernacularAbbrev}={swordAbbrev}\n' ) # Write the UPPER CASE language book name and the Sword abbreviation
                            abbreviationList.append( vernacularAbbrev )
                    else: logger.info( f"   Didn't write ambiguous {vernacularAbbrev} (could also be {swordAbbrev}) to Sword locale file" )
                else:
                    SwLocFile.write( f'{vernacularAbbrev}={swordAbbrev}\n' ) # Write the UPPER CASE language book name and the Sword abbreviation
                    abbreviationList.append( vernacularAbbrev )
            changed = False
            for somePunct in ".''̉΄": # Remove punctuation and glottals (all UPPER CASE here)
                if somePunct in vernacularAbbrev:
                    vernacularAbbrev = vernacularAbbrev.replace( somePunct, '' )
                    changed = True
            if changed:
                if vernacularAbbrev in abbreviationList:
                    logger.info( f"   Didn't write ambiguous {vernacularAbbrev} (could also be {swordAbbrev}) to Sword locale file" )
                else:
                    SwLocFile.write( f'{vernacularAbbrev}={swordAbbrev}\n' )
                    abbreviationList.append( vernacularAbbrev )
                changed = False
            for vowel in 'AΆÁÂÃÄÅEÈÉÊËIÌÍÎÏOÒÓÔÕÖUÙÚÛÜ': # Remove vowels (all UPPER CASE here)
                if vowel in vernacularAbbrev:
                    vernacularAbbrev = vernacularAbbrev.replace( vowel, '' )
                    changed = True
            if changed:
                if vernacularAbbrev in abbreviationList:
                    logger.info( f"   Didn't write ambiguous {vernacularAbbrev} (could also be {swordAbbrev}) to Sword locale file" )
                else:
                    SwLocFile.write( f'{vernacularAbbrev}={swordAbbrev}\n' )
                    abbreviationList.append( vernacularAbbrev )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Wrote {len(bookList)} book names and {len(abbreviationList)} abbreviations." )
# end of SwordBible.writeSwordLocale


def getSwordDistributionLicence( rightsStatement:str ) -> str:
    """
    Returns the DistributionLicense for a Sword conf file, e.g., 'Public Domain' or 'Creative Commons: BY-SA 4.0'.

    See https://wiki.crosswire.org/DevTools:conf_Files.
    """
    text = rightsStatement.lower()
    if re.search( r'\bcc[ -]?0\b|creative commons zero', text ): return 'Creative Commons: CC0'
    if 'creative commons' in text or re.search( r'\bcc[ -]by\b', text ):
        conditions = [abbreviation for abbreviation,pattern in ( ('BY',r'\bby\b|attribution'), ('NC',r'\bnc\b|non-?commercial'),
                                    ('ND',r'\bnd\b|no[ -]?deriv'), ('SA',r'\bsa\b|share[ -]?alike') ) if re.search( pattern, text )]
        version = re.search( r'\b([1-4]\.0)\b', text )
        if conditions[:1] == ['BY']: return f"Creative Commons: {'-'.join( conditions )}{f' {version.group(1)}' if version else ''}"
    if re.search( r'(?<!not )(?<!not in )(?<!not in the )public domain|domaine public|dominio público|gemeinfrei', text ): return 'Public Domain'
    return 'Copyrighted'
# end of SwordBible.getSwordDistributionLicence


SWORD_CONF_RIGHTS_FIELDS = ( 'Copyright', 'CopyrightHolder', 'CopyrightDate', 'CopyrightNotes', 'CopyrightContactEmail', 'ShortCopyright', 'DistributionLicense' )

def addMetadataToSwordConf( confText:str, BibleObject ) -> str:
    """
    Returns the contents of a Sword conf (settings) file with what we know about the Bible,
        i.e., its abbreviation, description, language, text direction, source, copyright, and licence.

    Any copyright information in the sample conf file is replaced, because it can't be right for every Bible.
    (Also used by the Bible Drop Box.)
    """
    metadata = BibleObject.getMetadata()
    rightsStatement, source = metadata.rightsStatement, metadata.getSetting( 'Source' )
    fields = { 'About':metadata.getSetting( 'Comments' ) or metadata.name or BibleObject.getAName(),
                'Direction':'RtoL' if metadata.scriptDirection=='RTL' else 'LtoR',
                'Copyright':rightsStatement, 'DistributionLicense':getSwordDistributionLicence( rightsStatement ) }
    if metadata.name: fields['Description'] = metadata.name
    if metadata.abbreviation: fields['Abbreviation'] = metadata.abbreviation
    if metadata.shortLanguageCode: fields['Lang'] = metadata.shortLanguageCode
    if source: fields['TextSource'] = source
    if re.fullmatch( r'\d+(?:\.\d+){0,3}', metadata.version ): fields['Version'] = metadata.version # Sword only allows numbers
    fields = { name:' '.join( str( value ).split() ) for name,value in fields.items() } # Each one must be on one line

    newLines, doneFields = [], set()
    for line in confText.rstrip( '\n' ).split( '\n' ):
        name = line.partition( '=' )[0]
        if name in SWORD_CONF_RIGHTS_FIELDS and name not in fields: continue
        if name in fields:
            if name not in doneFields and fields[name]: newLines.append( f'{name}={fields[name]}' )
            doneFields.add( name )
        else: newLines.append( line )
    newLines += [f'{name}={value}' for name,value in fields.items() if value and name not in doneFields]
    return '\n'.join( newLines ) + '\n'
# end of SwordBible.addMetadataToSwordConf


def createSwordModule( BibleObject, outputFolderpath:Path, controlDict:dict, defaultControlFolderpath:Path, validationSchema:str|None=None ) -> tuple|bool:
    """
    Using settings from the given control file,
        converts the Bible to a UTF-8 OSIS-XML-based (uncompressed) Sword module
        with the Sword versification that fits it best (e.g., KJV, NRSVA if it has the deuterocanon, or German for Hebrew Old Testament numbering)
        unless the sample conf file gives a Versification.

    The module text is made by toOSISXML (so it's the same OSIS as that export)
        and then split into Sword's verse entries like CrossWire's osis2mod program does.

    If a schema is given, the intermediate OSIS XML is validated (as in toOSISXML),
        and the validation results are returned.

    Called by BibleWriter.toSwordModule (which does the set-up).
    """
    import tempfile

    # Set-up our Bible reference system (for the book names in the Sword locale)
    if 'PublicationCode' not in controlDict or controlDict['PublicationCode'] == 'GENERIC':
        BOS = BibleObject.genericBOS
    else:
        BOS = BibleOrganisationalSystem( controlDict['PublicationCode'] )
    booksNamesSystemName = BOS.getOrganisationalSystemValue( 'booksNamesSystem' )
    if booksNamesSystemName and booksNamesSystemName!='None' and booksNamesSystemName!='Unknown': # default (if we know the book names system)
        getBookNameFunction = BOS.getBookName
    else: # else use our local function from our deduced book names
        getBookNameFunction = lambda BBB: getSwordLocaleBookName( BibleObject, BBB )

    # The module name is used for the conf file, the conf section, and the data folder (which must all match)
    moduleName = re.sub( r'[^A-Za-z0-9_]+', '_', BibleObject.projectName or '' ).strip( '_' ).lower() or 'bible'
    modsdFolder = os.path.join( outputFolderpath, 'mods.d' )
    os.makedirs( modsdFolder, exist_ok=True )
    dataFolder = os.path.join( outputFolderpath, 'modules', 'texts', 'rawtext', moduleName )

    # Make the OSIS text (using a temporary file)
    OSISControlDict = { **controlDict, 'osisFiles':'byBible', 'osisOutputFilename':'SwordModuleSource.osis.xml', 'osisZipFile':'No',
                        'osisFigures':'No' } # Sword programs would look for the picture files in the module
    with tempfile.TemporaryDirectory() as tempFolder:
        OSISResult = BibleObject.toOSISXML( outputFolderpath=Path(tempFolder), controlDict=OSISControlDict, validationSchema=validationSchema )
        with open( os.path.join( tempFolder, OSISControlDict['osisOutputFilename'] ), 'rt', encoding='utf-8' ) as OSISFile:
            OSISText = OSISFile.read()
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to Sword RawText module…" )
    # Read the sample conf (settings) file (in case it specifies the versification)
    try:
        with open( os.path.join( defaultControlFolderpath, 'SwordProject.conf' ), 'rt', encoding='utf-8' ) as confFile: confText = confFile.read()
    except FileNotFoundError:
        logger.warning( "toSwordModule: Unable to read sample conf file SwordProject.conf so using a minimal one" )
        confText = '[__ADJUSTED_PROJECT_NAME__]\nDataPath=./modules/texts/rawtext/__ADJUSTED_PROJECT_NAME__/\nDescription=__PROJECT_NAME__ Scriptures\n' \
                    'ModDrv=RawText\nBlockType=BOOK\nGlobalOptionFilter=OSISFootnotes\nDirection=LtoR\nSourceType=OSIS\nEncoding=UTF-8\n' \
                    'Abbreviation=__ABBREVIATION__\nVersion=__VERSION__\nCategory=Biblical Texts\nLang=__LANGUAGE__\nTextSource=Assembled by __NAME__\n'
    versificationMatch = re.search( r'^Versification=(\w+)', confText, flags=re.MULTILINE )

    moduleDriver, versificationName, counts = writeSwordRawTextModule( OSISText, Path(dataFolder), 'BibleWriter',
                                                versificationName=versificationMatch.group(1) if versificationMatch else None )

    # Let's write a Sword locale while we're at it (now that we know which books it has)
    metadata = BibleObject.getMetadata()
    xL = controlDict.get( 'xmlLanguage' ) or metadata.shortLanguageCode or 'und' # Undetermined
    lN = controlDict.get( 'LanguageName' ) or metadata.getSetting( 'LanguageName' ) or xL
    writeSwordLocale( BibleObject, xL, lN, BOS, getBookNameFunction, os.path.join( outputFolderpath, 'SwLocale-utf8.conf' ),
                        getSwordSubstitutions( OSISText, versificationName ) )

    if counts['appendedVerses']:
        logger.warning( f"toSwordModule: Appended {counts['appendedVerses']} verses which aren't in the {versificationName} versification to the previous verse" )
    if counts['skippedBooks']:
        logger.warning( f"toSwordModule: Skipped {counts['skippedBooks']} books which aren't in the {versificationName} versification" )
    if counts['skippedVerses']:
        logger.info( f"toSwordModule: Skipped {counts['skippedVerses']} verses in books only partly in the {versificationName} versification" )

    # Make the conf (settings) file
    confText = addMetadataToSwordConf( confText, BibleObject )
    confText = confText.replace( '__ADJUSTED_PROJECT_NAME__', moduleName ).replace( '__PROJECT_NAME__', BibleObject.projectName or moduleName ) \
                        .replace( '__EMAIL__', 'Unknown' ).replace( '__NAME__', 'Unknown' ).replace( '__VERSION__', BW_PROGRAM_VERSION ) \
                        .replace( '__ABBREVIATION__', BibleObject.getSetting( 'Name' ) or 'NONE' ) \
                        .replace( '__LANGUAGE__', BibleObject.getSetting( 'Language' ) or ('id' if 'INDONESIA' in (BibleObject.projectName or '').upper() else 'UNKNOWN') )
    confText = re.sub( r'^CompressType=.*\n', '', confText, flags=re.MULTILINE ) # We don't compress the module
    confText = re.sub( r'^ModDrv=.*$', f'ModDrv={moduleDriver}', confText, flags=re.MULTILINE )
    confText = re.sub( r'^Versification=.*$', f'Versification={versificationName}', confText, flags=re.MULTILINE ) # In case we didn't have the one asked for
    extraConfLines = [ f'Versification={versificationName}' ] if 'Versification=' not in confText else []
    for optionFilter,wanted in ( ('OSISHeadings',True), ('OSISScripref','type="crossReference"' in OSISText),
                                 ('OSISRedLetterWords','who="Jesus"' in OSISText), ('OSISStrongs','lemma="strong:' in OSISText),
                                 ('OSISLemma','lemma="lemma:' in OSISText), ('OSISGlosses',' gloss="' in OSISText), ):
        if wanted and f'GlobalOptionFilter={optionFilter}\n' not in confText: extraConfLines.append( f'GlobalOptionFilter={optionFilter}' )
    if extraConfLines: confText = confText.rstrip( '\n' ) + '\n' + '\n'.join( extraConfLines ) + '\n'
    with open( os.path.join( modsdFolder, f'{moduleName}.conf' ), 'wt', encoding='utf-8' ) as confFile:
        confFile.write( confText )

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toSwordModule finished successfully." )
    if validationSchema: return OSISResult
    return True
# end of SwordBible.createSwordModule


def testSwB( SwFolderpath, SwModuleName=None ) -> SwordBible:
    """
    Crudely demonstrate and test the Sword Bible class
    """
    from BibleOrgSys.Reference import VerseReferences

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Demonstrating the Sword Bible class…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder is {SwFolderpath!r} {SwModuleName!r}" )
    SwBible = SwordBible( SwFolderpath, SwModuleName )
    SwBible.loadBooks() # Load and process the file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, SwBible ) # Just print a summary
    if BibleOrgSysGlobals.strictCheckingFlag:
        SwBible.check()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
        SwBErrors = SwBible.getCheckResults()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, SwBErrors )
    if BibleOrgSysGlobals.commandLineArguments.export:
        ##SwBible.toDrupalBible()
        SwBible.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
    for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'),
                        ('OT','DAN','1','21'),
                        ('NT','MAT','1','1'), ('NT','MAT','3','5'), ('NT','MAT','3','8'),
                        ('NT','JDE','1','4'), ('NT','REV','22','21'),
                        ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
        (T, BBB, C, V) = reference
        if T=='OT' and len(SwBible)==27: continue # Don't bother with OT references if it's only a NT
        if T=='NT' and len(SwBible)==39: continue # Don't bother with NT references if it's only a OT
        if T=='DC' and len(SwBible)<=66: continue # Don't bother with DC references if it's too small
        svk = VerseReferences.SimpleVerseKey( BBB, C, V )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, SwBible.getVerseDataList( reference ) )
        shortText = svk.getShortText()
        try:
            verseText = SwBible.getVerseText( svk )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "verseText", verseText )
            fullVerseText = SwBible.getVerseText( svk, fullTextFlag=True )
        except KeyError:
            verseText = fullVerseText = "Verse not available!"
        if BibleOrgSysGlobals.verbosityLevel > 1:
            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, reference, shortText, verseText )
            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'  {fullVerseText}' )
    return SwBible
# end of testSwB


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = os.path.join( os.path.expanduser('~'), '.sword/')
    # Matigsalug_Test module
    MSTestFolder = Path( '/srv/Websites/Freely-Given.org/Software/BibleDropBox/Demos/MBTV.PTX8.Demo/Sword_(from OSIS_Crosswire_Python)/CompressedSwordModule' )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = SwordBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Sword TestA1", result1 )
        result2 = SwordBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Sword TestA2", result2 )
        result3 = SwordBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Sword TestA3", result3 )

    if 1: # specify testFolder containing a single module
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nSword B/ Trying single module in {MSTestFolder}" )
        testSwB( MSTestFolder )

    if 1: # specified single installed module
        singleModule = 'ASV'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nSword C/ Trying installed {singleModule} module" )
        SwBible = testSwB( None, singleModule )
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
            BBB = 'JN1'
            if BBB in SwBible:
                SwBible.books[BBB].debugPrint()
                for entryKey in SwBible.books[BBB]._CVIndex:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, SwBible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )

    if 1: # specified installed modules (Removed 'ESV2001','ESV2011', 'TS1998',)
        good = ('KJV','WEB','KJVA','YLT','ASV','LEB', 'ISV','NET','OEB',
                'AB','ABP','ACV','AKJV','BBE','BSV','BWE','CPDV','Common','DRC','Darby',
                'EMTV','Etheridge','Geneva1599','Godbey','GodsWord','JPS','KJVPCE','LITV','LO','Leeser',
                'MKJV','Montgomery','Murdock','NETfree','NETtext','NHEB','NHEBJE','NHEBME','Noyes',
                'OEBcth','OrthJBC','RKJNT','RNKJV','RWebster','RecVer','Rotherham',
                'SPE','Twenty','Tyndale','UKJV','WEBBE','WEBME','Webster','Weymouth','Worsley',)
        nonEnglish = (  )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nSword D{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            testSwB( testFolder, testFilename )


    if 0: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [(testFolder,folderName) for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( testSwB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nSword E{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testSwB( testFolder, someFolder )
# end of SwordBible.briefDemo


def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = os.path.join( os.path.expanduser('~'), '.sword/')
    # Matigsalug_Test module
    MSTestFolder = Path( '/srv/Websites/Freely-Given.org/Software/BibleDropBox/Demos/MBTV.PTX8.Demo/Sword_(from OSIS_Crosswire_Python)/CompressedSwordModule' )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = SwordBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Sword TestA1", result1 )
        result2 = SwordBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Sword TestA2", result2 )
        result3 = SwordBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Sword TestA3", result3 )

    if 1: # specify testFolder containing a single module
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nSword B/ Trying single module in {MSTestFolder}" )
        testSwB( MSTestFolder )

    if 1: # specified single installed module
        singleModule = 'ASV'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nSword C/ Trying installed {singleModule} module" )
        SwBible = testSwB( None, singleModule )
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
            BBB = 'JN1'
            if BBB in SwBible:
                SwBible.books[BBB].debugPrint()
                for entryKey in SwBible.books[BBB]._CVIndex:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, SwBible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )

    if 1: # specified installed modules (Removed 'ESV2001','ESV2011', 'TS1998',)
        good = ('KJV','WEB','KJVA','YLT','ASV','LEB', 'ISV','NET','OEB',
                'AB','ABP','ACV','AKJV','BBE','BSV','BWE','CPDV','Common','DRC','Darby',
                'EMTV','Etheridge','Geneva1599','Godbey','GodsWord','JPS','KJVPCE','LITV','LO','Leeser',
                'MKJV','Montgomery','Murdock','NETfree','NETtext','NHEB','NHEBJE','NHEBME','Noyes',
                'OEBcth','OrthJBC','RKJNT','RNKJV','RWebster','RecVer','Rotherham',
                'SPE','Twenty','Tyndale','UKJV','WEBBE','WEBME','Webster','Weymouth','Worsley',)
        nonEnglish = (  )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nSword D{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            testSwB( testFolder, testFilename )
            break


    if 0: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [(testFolder,folderName) for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( testSwB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nSword E{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testSwB( testFolder, someFolder )
# end of SwordBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of SwordBible.py
