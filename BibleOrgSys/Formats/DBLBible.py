#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# DBLBible.py
#
# Module handling Digital Bible Library (DBL) compilations of USX XML Bible books
#                                               along with XML and other metadata
#
# Copyright (C) 2013-2022 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating complete or partial DBL Bible bundles
    saved in folders on the local filesystem.
    (See a separate module for online access of the DBL.)

See http://digitalbiblelibrary.org and http://digitalbiblelibrary.org/info/inside
as well as http://www.everytribeeverynation.org/library.

There seems to be some incomplete documentation at http://digitalbiblelibrary.org/static/docs/index.html
    and specifically the text bundle at http://digitalbiblelibrary.org/static/docs/entryref/text/index.html.
"""

import os
import logging
import multiprocessing
from pathlib import Path
from xml.etree.ElementTree import ElementTree
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKeptAttribute, countNotKeptElement
from BibleOrgSys.Bible import Bible
from BibleOrgSys.Formats.USXXMLBibleBook import USXXMLBibleBook
# from BibleOrgSys.Formats.PTX7Bible import loadPTX7Languages, loadPTXVersifications
from BibleOrgSys.Formats.PTX8Bible import getFlagFromAttribute, loadPTX8Languages, loadPTX8Versifications


LAST_MODIFIED_DATE = '2026-12-29' # by Claude for RJH
SHORT_PROGRAM_NAME = "DigitalBibleLibrary"
PROGRAM_NAME = "Digital Bible Library (DBL) XML Bible handler"
PROGRAM_VERSION = '0.31'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


COMPULSORY_FILENAME = 'METADATA.XML' # Must be UPPER-CASE. (license.xml is optional, and styles.xml is inside the release folder in newer bundles)
RELEASE_FOLDERNAME = 'RELEASE' # Contains the USX_1, etc. folder in newer bundles (from DBL metadata version 2.1). Must be UPPER-CASE


def findUSXFolderNames( bundleFolder:Path|str ) -> list[str]:
    """
    Return the folders that contain the USX books in a DBL bundle,
        relative to the main folder of the bundle, e.g., ['USX_1'] or ['release/USX_1'].
    """
    foundNames = []
    for something in sorted( os.listdir( bundleFolder ) ):
        if not os.path.isdir( os.path.join( bundleFolder, something ) ): continue
        somethingUpper = something.upper()
        if somethingUpper == 'USX' or somethingUpper.startswith( 'USX_' ): foundNames.append( something )
        elif somethingUpper == RELEASE_FOLDERNAME:
            foundNames += [f'{something}/{name}' for name in sorted( os.listdir( os.path.join( bundleFolder, something ) ) )
                            if (name.upper() == 'USX' or name.upper().startswith( 'USX_' ))
                            and os.path.isdir( os.path.join( bundleFolder, something, name ) )]
    return foundNames
# end of findUSXFolderNames


def DBLBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | DBLBible | int | None':
    """
    Given a folder, search for DBL Bible bundles in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of bundles found.

    if autoLoad is true and exactly one DBL Bible bundle is found,
        returns the loaded DBLBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"DBLBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"DBLBibleFileCheck: Given '{givenFolderName}' folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"DBLBibleFileCheck: Given '{givenFolderName}' path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" DBLBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles = [], []
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                continue # don't visit these directories
            foundFolders.append( something )
        elif os.path.isfile( somepath ): foundFiles.append( something )

    # See if the compulsory files and folder are here in this given folder
    numFound = 0
    if any( filename.upper()==COMPULSORY_FILENAME for filename in foundFiles ) and findUSXFolderNames( givenFolderName ): numFound += 1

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
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "DBLBibleFileCheck got", numFound, givenFolderName )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            dB = DBLBible( givenFolderName )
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
            logging.warning( f"DBLBibleFileCheck: '{tryFolderName}' subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    DBLBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ): foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder

        # See if the compulsory files and folder are here in this given folder
        if any( filename.upper()==COMPULSORY_FILENAME for filename in foundSubfiles ) and findUSXFolderNames( tryFolderName ):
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
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "DBLBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            dB = DBLBible( foundProjects[0] )
            if autoLoad or autoLoadBooks:
                dB.preload() # Load and process the metadata files
                if autoLoadBooks: dB.loadBooks() # Load and process the book files
            return dB
        return numFound
# end of DBLBibleFileCheck



#def clean( elementText, loadErrors=None, location=None ):
    #"""
    #Given some text from an XML element text or tail field (which might be None)
        #return a stripped value and with internal CRLF characters replaced by spaces.

    #If the text is None, returns None
    #"""
    #if elementText is None: return None
    ## else it's not None

    #info = ''
    #if location: info += ' at ' + location

    #result = elementText
    #while result.endswith('\n') or result.endswith('\r'): result = result[:-1] # Drop off trailing newlines (assumed to be irrelevant)
    #if '  ' in result:
        #errorMsg = f"clean: found multiple spaces in {info!r}{result}"
        #logging.warning( errorMsg )
        #if loadErrors is not None: loadErrors.append( errorMsg )
    #if '\t' in result:
        #errorMsg = f"clean: found tab in {info!r}{result}"
        #logging.warning( errorMsg )
        #if loadErrors is not None: loadErrors.append( errorMsg )
        #result = result.replace( '\t', ' ' )
    #if '\n' in result or '\r' in result:
        #errorMsg = f"clean: found CR or LF characters in {info!r}{result}"
        #logging.error( errorMsg )
        #if loadErrors is not None: loadErrors.append( errorMsg )
        #result = result.replace( '\r\n', ' ' ).replace( '\n', ' ' ).replace( '\r', ' ' )
    #while '  ' in result: result = result.replace( '  ', ' ' )
    #return result
## end of clean



class DBLBible( Bible ):
    """
    Class to load and manipulate DBL Bible bundles.
    """
    def __init__( self, givenFolderName, givenName=None, encoding:str='utf-8' ) -> None:
        """
        Create the internal DBL Bible object.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"DBLBible.__init__( {givenFolderName}, {givenName}, {encoding} )" )
        if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
            assert isinstance( givenFolderName, (str,Path) )
            if givenName: assert isinstance( givenName, str )
            assert isinstance( encoding, str )

         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'DBL XML Bible object'
        self.objectTypeString = 'DBL'

        self.sourceFolder, self.givenName, self.encoding = givenFolderName, givenName, encoding # Remember our parameters

        # Now we can set our object variables
        self.sourceFilepath = self.sourceFolder
        self.name = self.givenName

        # Do a preliminary check on the readability of our folder
        #if givenName:
            #if not os.access( self.sourceFolder, os.R_OK ):
                #logging.error( f"DBLBible: Folder '{self.sourceFolder}' is unreadable" )
            #self.sourceFilepath = os.path.join( self.sourceFolder, self.givenName )
        #else: self.sourceFilepath = self.sourceFolder
        if not os.access( self.sourceFolder, os.R_OK ):
            logging.error( f"DBLBible: Folder '{self.sourceFolder}' is unreadable" )

        # Create empty containers for loading the XML metadata files
        #DBLLicense = DBLStyles = DBLVersification = DBLLanguage = None
    # end of DBLBible.__init__


    def preload( self ) -> None:
        """
        Load the XML metadata files.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"preload() from {self.sourceFolder}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"DBLBible: Loading {self.name} from {self.sourceFilepath}…" )

        # Do a preliminary check on the contents of our folder
        foundFiles, foundFolders = [], []
        for something in os.listdir( self.sourceFilepath ):
            somepath = os.path.join( self.sourceFilepath, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ERROR: Not sure what '{somepath}' is in {self.sourceFilepath}!" )
        if not foundFiles:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"DBLBible.preload: Couldn't find any files in '{self.sourceFilepath}'" )
            return # No use continuing

        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['DBL'] = {}

        # Newer bundles have the styles, versification, and language files (as well as the USX folder) inside the release folder
        self.releaseFilepath = self.sourceFilepath
        for folderName in foundFolders:
            if folderName.upper() == RELEASE_FOLDERNAME: self.releaseFilepath = os.path.join( self.sourceFilepath, folderName )
        self.filepathsNotYetLoaded = [os.path.join( self.releaseFilepath, something ) for something in os.listdir( self.releaseFilepath )] # Used by the PTX8 functions

        self.loadDBLMetadata() # into self.suppliedMetadata['DBL'] (still in DBL format)
        self.loadDBLLicense() # After the metadata (which starts a new dictionary)
        self.applySuppliedMetadata( 'DBL' ) # copy into self.settingsDict (standardised)
        self.loadDBLStyles()
        result = loadPTX8Versifications( self, self.releaseFilepath )
        if result: self.suppliedMetadata['DBL']['Versifications'] = result
        result = loadPTX8Languages( self, self.releaseFilepath )
        if result: self.suppliedMetadata['DBL']['Languages'] = result
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'DBLLicense', len(DBLLicense), DBLLicense )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'DBLMetadata', len(self.suppliedMetadata), self.suppliedMetadata )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'DBLStyles', len(DBLStyles), DBLStyles )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'DBLVersification', len(DBLVersification), DBLVersification )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'DBLLanguage', len(DBLLanguage), DBLLanguage )

        self.preloadDone = True
    # end of DBLBible.preload


    def loadDBLLicense( self ) -> None:
        """
        Load the license.xml file (if there is one) and parse it into the dictionary self.suppliedMetadata.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadDBLLicense()" )

        licenseFilepath = os.path.join( self.sourceFilepath, 'license.xml' )
        if not os.path.isfile( licenseFilepath ):
            logging.warning( f"DBLBible: No license file in {self.sourceFilepath}" )
            return
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"DBLBible.loading license data from {licenseFilepath}…" )
        self.XMLTree = ElementTree().parse( licenseFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        DBLLicense = {}
        #loadErrors:list[str] = []

        # Find the main container
        if self.XMLTree.tag=='license':
            location = f"DBL {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, location )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, location )

            # Process the metadata attributes first
            licenseID = None
            for attrib,value in self.XMLTree.items():
                if attrib=='id': licenseID = value
                else:
                    logging.warning( f"Unprocessed {attrib} attribute ({value}) in {location}" )
                    countNotKeptAttribute( self.XMLTree, attrib )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            DBLLicense['Id'] = licenseID # This is a long hex number (16 chars)

            # Now process the actual metadata
            for element in self.XMLTree:
                sublocation = element.tag + ' ' + location
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nProcessing {sublocation}…" )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                if element.tag in ( 'dateLicense', 'dateLicenseExpiry' ):
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation )
                    DBLLicense[element.tag] = element.text
                elif element.tag == 'publicationRights':
                    assert element.tag not in DBLLicense
                    DBLLicense[element.tag] = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub2location}…" )
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag in ('allowOffline', 'allowIntroductions', 'allowFootnotes', 'allowCrossReferences', 'allowExtendedNotes' ):
                            #if BibleOrgSysGlobals.debugFlag: assert subelement.text # These can be blank!
                            assert subelement.tag not in DBLLicense[element.tag]
                            DBLLicense[element.tag][subelement.tag] = subelement.text
                        else:
                            logging.warning( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                else:
                    logging.warning( f"Unprocessed {element.tag} element in {sublocation}" )
                    countNotKeptElement( element )
                    #self.addPriorityError( 1, c, v, f"Unprocessed {element.tag} element" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(DBLLicense)} license elements." )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'DBLLicense', DBLLicense )
        if DBLLicense: self.suppliedMetadata['DBL']['License'] = DBLLicense
    # end of DBLBible.loadDBLLicense


    def loadDBLMetadata( self ) -> None:
        """
        Load the metadata.xml file and parse it into the ordered dictionary self.suppliedMetadata.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadDBLMetadata()" )

        mdFilepath = os.path.join( self.sourceFilepath, 'metadata.xml' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"DBLBible.loading supplied DBL metadata from {mdFilepath}…" )
        self.XMLTree = ElementTree().parse( mdFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        def getContents( element, location ) -> None:
            """
            Load the contents information (which is more nested/complex).
            """
            assert element.tag == 'contents'
            if element.tag not in self.suppliedMetadata['DBL']:
                self.suppliedMetadata['DBL'][element.tag] = {}
            ourDict = self.suppliedMetadata['DBL']['contents']
            BibleOrgSysGlobals.checkXMLNoAttributes( element, location )
            BibleOrgSysGlobals.checkXMLNoText( element, location )
            BibleOrgSysGlobals.checkXMLNoTail( element, location )
            for subelement in element:
                sublocation = subelement.tag + ' ' + location
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )
                assert subelement.tag == 'bookList'
                bookListID = bookListIsDefault = None
                for attrib,value in subelement.items():
                    if attrib=='id': bookListID = value
                    elif attrib=='default': bookListIsDefault = value
                    else:
                        logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sublocation}" )
                        countNotKeptAttribute( subelement, attrib )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"bookListID={bookListIsDefault!r} bookListIsDefault={bookListID}" )
                bookListTag = f"{subelement.tag}-{bookListID}{' (default)' if bookListIsDefault=='true' else ''}"
                assert bookListTag not in ourDict
                ourDict[bookListTag] = {}
                ourDict[bookListTag]['divisions'] = {}
                for sub2element in subelement:
                    sub2location = sub2element.tag + ' ' + sublocation
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Processing {sub2location}…" )
                    BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location )
                    if sub2element.tag in ('name','nameLocal','abbreviation','abbreviationLocal','description','descriptionLocal','range','tradition'):
                        if BibleOrgSysGlobals.debugFlag: assert sub2element.text
                        ourDict[bookListTag][sub2element.tag] = sub2element.text
                    elif sub2element.tag == 'division':
                        items = sub2element.items()
                        assert len(items)==1 and items[0][0]=='id'
                        divisionID = items[0][1]
                        #divisionTag = sub2element.tag + '-' + divisionID
                        ourDict[bookListTag]['divisions'][divisionID] = []
                    elif sub2element.tag == 'books':
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location )
                        ourDict[bookListTag]['books'] = []
                        for sub3element in sub2element:
                            sub3location = sub3element.tag + ' ' + sub2location
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"        Processing {sub3location}…" )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location )
                            BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location )
                            BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location )
                            assert sub3element.tag == 'book'
                            items = sub3element.items()
                            assert len(items)==1 and items[0][0]=='code'
                            bookCode = items[0][1]
                            ourDict[bookListTag]['books'].append( bookCode )
                    else:
                        logging.warning( f"Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub2location}" )
                        countNotKeptElement( sub2element )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #if 0:
                        #items = sub2element.items()
                        #for sub3element in sub2element:
                            #sub3location = sub3element.tag + ' ' + sub2location
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"      Processing {sub3location}…" )
                            #BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location )
                            #BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location )
                            #BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location )
                            #assert sub3element.tag == 'books' # Don't bother saving this extra level
                            #for sub4element in sub3element:
                                #sub4location = sub4element.tag + ' ' + sub3location
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"        Processing {sub4location}…" )
                                #BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4location )
                                #BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4location )
                                #BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4location )
                                #assert sub4element.tag == 'book'
                                #items = sub4element.items()
                                #assert len(items)==1 and items[0][0]=='code'
                                #bookCode = items[0][1]
                                #ourDict[bookListTag]['divisions'][divisionID].append( bookCode )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Contents:", self.suppliedMetadata['DBL']['contents'] )
        # end of getContents

        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['DBL'] = {}
        #loadErrors:list[str] = []

        # Find the main container
        self.DBLMetadataVersion = None
        if self.XMLTree.tag=='DBLMetadata':
            location = f"DBL Metadata ({self.XMLTree.tag}) file"
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, location )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, location )

            # Process the metadata attributes first
            mdType = mdTypeVersion = mdVersion = mdID = mdRevision = None
            for attrib,value in self.XMLTree.items():
                if attrib=='type': mdType = value
                elif attrib=='typeVersion': mdTypeVersion = value
                elif attrib=='version': mdVersion = value
                elif attrib=='id': mdID = value
                elif attrib=='revision': mdRevision = value
                else:
                    logging.warning( f"Unprocessed {attrib} attribute ({value}) in {location}" )
                    countNotKeptAttribute( self.XMLTree, attrib )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            if BibleOrgSysGlobals.debugFlag:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"mdType={mdType!r} mdTypeVersion={mdTypeVersion!r} mdVersion={mdVersion!r} mdID={mdID!r} mdRevision={mdRevision!r}" )
                assert mdType is None or mdType == 'text'
                assert mdTypeVersion is None or mdTypeVersion in ( '1.2','1.3','1.5', )
                assert mdRevision is None or mdRevision.isdigit()
            if mdVersion not in ( None, '2.0','2.1','2.2','2.2.1', ): # This is all we know about
                logging.warning( f"Not sure if we can handle DBL metadata version {mdVersion}" )
            self.DBLMetadataVersion = mdVersion

            # Now process the actual metadata
            for element in self.XMLTree:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nMetadata Top", self.suppliedMetadata['DBL'].keys() )
                sublocation = element.tag + ' ' + location
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nProcessing {sublocation}…" )
                #self.suppliedMetadata['DBL'][element.tag] = {}
                if element.tag == 'identification':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    assert 'identification' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['identification'] = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sub2location}…" )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag in ('name','nameLocal','abbreviation','abbreviationLocal','scope','description','descriptionLocal','dateCompleted','systemId','bundleProducer'):
                            thisTag = subelement.tag
                            if subelement.tag == 'systemId': # Can have multiples of these
                                systemId = {}
                                #systemIdType = systemId = csetid = fullname = name = None
                                for attrib,value in subelement.items():
                                    if attrib=='type': systemId['Type'] = value
                                    #elif attrib=='id': systemId[ = value
                                    elif attrib=='csetid': systemId['csetid'] = value
                                    elif attrib=='fullname': systemId['Fullname'] = value
                                    elif attrib=='name': systemId['Name'] = value
                                    else:
                                        logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub2location}" )
                                        countNotKeptAttribute( subelement, attrib )
                                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                for sub2element in subelement:
                                    sub3location = sub2element.tag + ' ' + sub2location
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub3location )
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub3location )
                                    BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                    systemId[sub2element.tag] = sub2element.text
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "systemId", systemId )
                                self.suppliedMetadata['DBL'].setdefault( 'systemIds', [] ).append( systemId )
                                #thisTag = thisTag + '-' + items[0][1]
                            else: BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                            #assert subelement.text # Seems we can have a blank descriptionLocal
                            self.suppliedMetadata['DBL']['identification'][thisTag] = subelement.text
                        else:
                            logging.warning( f"KW42 Unprocessed {subelement.tag} subelement {sub2location!r} in {subelement.text}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif element.tag == 'confidential':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    self.suppliedMetadata['DBL']['confidential'] = element.text
                elif element.tag == 'agencies':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    agencies = {}
                    rightsHolders = {}
                    contributors = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        url = None
                        for attrib,value in subelement.items():
                            if attrib=='url': url = value
                            else:
                                logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub2location}" )
                                countNotKeptAttribute( subelement, attrib )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        pass # url isn't saved XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXx
                        if subelement.tag == 'rightsHolder':
                            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                            rightsHolder = {}
                            for sub2element in subelement:
                                sub3location = sub2element.tag + ' ' + sub2location
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "sub3location", sub3location )
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub3location )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub3location )
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                rightsHolder[sub2element.tag] = sub2element.text
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "rightsHolder", rightsHolder )
                            if 'uid' in rightsHolder:
                                assert rightsHolder['uid'] not in rightsHolders
                                rightsHolders[rightsHolder['uid']] = rightsHolder
                            else:
                                assert not rightsHolder # empty XML field
                        elif subelement.tag == 'rightsAdmin':
                            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                            rightsAdmin = {}
                            for sub2element in subelement:
                                sub3location = sub2element.tag + ' ' + sub2location
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub3location )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub3location )
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                rightsAdmin[sub2element.tag] = sub2element.text
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "rightsAdmin", rightsAdmin )
                            assert 'rightsAdmin' not in agencies
                            agencies['rightsAdmin'] = rightsAdmin
                        elif subelement.tag == 'contributor' and BibleOrgSysGlobals.isBlank( subelement.text ):
                            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                            contributor = {}
                            for sub2element in subelement:
                                sub3location = sub2element.tag + ' ' + sub2location
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub3location )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub3location )
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                contributor[sub2element.tag] = sub2element.text
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "contributor", contributor )
                            if 'uid' in contributor:
                                assert contributor['uid'] not in contributors
                                contributors[contributor['uid']] = contributor
                            else:
                                assert not contributor # empty XML field
                        elif subelement.tag in ('etenPartner','creator','publisher','contributor'):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "AgenciesStuff", sub2location, repr(subelement.text) )
                            BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sub2location )
                            #if BibleOrgSysGlobals.debugFlag: assert subelement.text # These can be blank!
                            if subelement.tag in agencies: agencies[subelement.tag].append( subelement.text )
                            else: agencies[subelement.tag] = [ subelement.text ]
                        else:
                            logging.warning( f"KJ76 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if rightsHolders: agencies['RightsHolders'] = rightsHolders
                    if contributors: agencies['Contributors'] = contributors
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "agencies", agencies )
                    assert 'agencies' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['agencies']  = agencies
                elif element.tag == 'language':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    assert 'language' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['language'] = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag in ('iso','name','nameLocal','ldml','rod','script','scriptCode','scriptDirection','numerals'):
                            #if BibleOrgSysGlobals.debugFlag: assert subelement.text # These can be blank!
                            self.suppliedMetadata['DBL']['language'][subelement.tag] = subelement.text
                        else:
                            logging.warning( f"NH34 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif element.tag == 'country':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if element.tag not in self.suppliedMetadata['DBL']:
                            self.suppliedMetadata['DBL'][element.tag] = {}
                        if subelement.tag in ('iso','name'):
                            if BibleOrgSysGlobals.debugFlag: assert subelement.text
                            self.suppliedMetadata['DBL'][element.tag][subelement.tag] = subelement.text
                        else:
                            logging.warning( f"QT45 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif element.tag == 'countries':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    countries = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag == 'country':
                            #BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                            #BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                            #BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                            country = {}
                            for sub2element in subelement:
                                sub3location = sub2element.tag + ' ' + sub2location
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub3location )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub3location )
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                country[sub2element.tag] = sub2element.text
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "country", country )
                            countries[country['iso']] = country
                        else:
                            logging.warning( f"KJ79 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "countries", countries )
                    assert 'countries' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['countries']  = countries
                elif element.tag == 'type':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    assert 'type' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['type'] = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag in ('translationType','audience','medium','isConfidential','hasCharacters','isTranslation','isExpression',):
                            #if BibleOrgSysGlobals.debugFlag: assert subelement.text # These can be blank!
                            self.suppliedMetadata['DBL'][element.tag][subelement.tag] = subelement.text
                        else:
                            logging.warning( f"TR45 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif element.tag == 'relationships':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                elif element.tag == 'bookNames':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        assert subelement.tag == 'book'
                        items = subelement.items()
                        assert len(items)==1 and items[0][0]=='code'
                        bookCode = items[0][1]
                        assert len(bookCode) == 3
                        if element.tag not in self.suppliedMetadata['DBL']:
                            self.suppliedMetadata['DBL'][element.tag] = {}
                        self.suppliedMetadata['DBL'][element.tag][bookCode] = {}
                        for sub2element in subelement:
                            sub3location = sub2element.tag + ' ' + bookCode + ' ' + sub2location
                            BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub3location )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub3location )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                            if sub2element.tag in ('long','short','abbr'):
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag:
                                    if sub2element.tag != 'abbr':
                                        assert sub2element.text # Seems abbreviations can be missing
                                self.suppliedMetadata['DBL'][element.tag][bookCode][sub2element.tag] = sub2element.text
                            else:
                                logging.warning( f"Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub3location}" )
                                countNotKeptElement( sub2element )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif element.tag == 'contents':
                    getContents( element, sublocation )
                elif element.tag == 'progress':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    self.suppliedMetadata['DBL'][element.tag] = {} # Don't need this ordered
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        assert subelement.tag == 'book'
                        bookCode = stage = None
                        for attrib,value in subelement.items():
                            if attrib=='code': bookCode = value
                            elif attrib=='stage': stage = value
                            else:
                                logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub2location}" )
                                countNotKeptAttribute( subelement, attrib )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bookCode, stage )
                        assert len(bookCode) == 3
                        if 'bookNames' in self.suppliedMetadata['DBL']:
                            if bookCode not in self.suppliedMetadata['DBL']['bookNames']:
                                logging.warning( f"Bookcode {bookCode} mentioned in progress but not found in bookNames" )
                                if BibleOrgSysGlobals.strictCheckingFlag and BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        elif 'names' in self.suppliedMetadata['DBL']:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                                vPrint( 'Never', DEBUGGING_THIS_MODULE, "Why don't we have a bookNames entry???" )
                            if bookCode not in self.suppliedMetadata['DBL']['names']:
                                logging.warning( f"Bookcode {bookCode} mentioned in progress but not found in names" )
                                if BibleOrgSysGlobals.strictCheckingFlag and BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        assert stage in ('1','2','3','4')
                        self.suppliedMetadata['DBL'][element.tag][bookCode] = stage
                elif element.tag == 'contact':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    self.suppliedMetadata['DBL'][element.tag] = {} # Don't need this ordered
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag in ('rightsHolder','rightsHolderLocal','rightsHolderAbbreviation','rightsHolderURL','rightsHolderFacebook'):
                            #if BibleOrgSysGlobals.debugFlag: assert subelement.text # These can be blank!
                            self.suppliedMetadata['DBL'][element.tag][subelement.tag] = subelement.text
                        else:
                            logging.warning( f"KP96 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif element.tag == 'copyright':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    copyright = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag == 'statement':
                            items = subelement.items()
                            assert len(items)==1 and items[0][0]=='contentType'
                            contentType = items[0][1]
                            if contentType not in ('xhtml','plain','text'): logging.warning( f"Unexpected {contentType!r} copyright statement type in metadata" )
                            if not len(subelement) and subelement.text:
                                copyright[subelement.tag+'-'+contentType] = subelement.text
                            else:
                                copyright[subelement.tag+'-'+contentType] = BibleOrgSysGlobals.getFlattenedXML( subelement, sub2location )
                        elif subelement.tag == 'fullStatement':
                            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                            for sub2element in subelement:
                                sub3location = sub2element.tag + ' ' + sub2location
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                if sub2element.tag == 'statementContent':
                                    items = sub2element.items()
                                    assert len(items)==1 and items[0][0]=='type'
                                    contentType = items[0][1]
                                    if contentType not in ('xhtml','plain','text'): logging.warning( f"Unexpected {contentType!r} copyright statement type in metadata" )
                                    if not len(subelement) and subelement.text:
                                        copyright[subelement.tag+'-'+contentType] = sub2element.text
                                    else:
                                        copyright[subelement.tag+'-'+contentType] = BibleOrgSysGlobals.getFlattenedXML( sub2element, sub3location )
                                else:
                                    logging.warning( f"Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub3location}" )
                                    countNotKeptElement( sub2element )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        else:
                            logging.warning( f"ZX23 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "copyright", copyright )
                    assert 'copyright' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['copyright']  = copyright
                elif element.tag == 'promotion':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    assert 'promotion' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['promotion'] = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag in ('promoVersionInfo','promoEmail'):
                            items = subelement.items()
                            assert len(items)==1 and items[0][0]=='contentType'
                            contentType = items[0][1]
                            if contentType not in ('xhtml','plain','text'): logging.warning( f"Unexpected {contentType!r} copyright statement type in metadata" )
                            if not len(subelement) and subelement.text:
                                self.suppliedMetadata['DBL'][element.tag][subelement.tag+'-'+contentType] = subelement.text
                            else:
                                self.suppliedMetadata['DBL'][element.tag][subelement.tag+'-'+contentType] = BibleOrgSysGlobals.getFlattenedXML( subelement, sub2location )
                        else:
                            logging.warning( f"KY88 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif element.tag == 'archiveStatus':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    assert 'archiveStatus' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['archiveStatus'] = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag in ('archivistName','dateArchived','dateUpdated','comments'):
                            if BibleOrgSysGlobals.debugFlag: assert subelement.text
                            self.suppliedMetadata['DBL'][element.tag][subelement.tag] = subelement.text
                        else:
                            logging.warning( f"Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif element.tag == 'format' and BibleOrgSysGlobals.isBlank( element.text ):
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    formatDict = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sub2location )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag in ('versedParagraphs',):
                            if BibleOrgSysGlobals.debugFlag: assert subelement.text
                            formatDict[subelement.tag] = subelement.text
                        else:
                            logging.warning( f"WS23 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "formatDict", formatDict )
                    assert 'format' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['format']  = formatDict
                elif element.tag == 'format':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    assert element.text
                    assert element.tag not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL'][element.tag]  = element.text
                elif element.tag == 'manifest':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    manifest = {}
                    containers = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag == 'container':
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                            container1 = {}
                            uri1 = None
                            for attrib,value in subelement.items():
                                if attrib=='uri': uri1 = value
                                else:
                                    logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub2location}" )
                                    countNotKeptAttribute( subelement, attrib )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            for sub2element in subelement:
                                sub3location = sub2element.tag + ' ' + sub2location
                                BibleOrgSysGlobals.checkXMLNoText( sub2element, sub3location )
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                if sub2element.tag == 'container':
                                    container2 = {}
                                    uri2 = None
                                    for attrib,value in sub2element.items():
                                        if attrib=='uri': uri2 = value
                                        else:
                                            logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub3location}" )
                                            countNotKeptAttribute( sub2element, attrib )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    #if uri2.startswith( 'USX_' ):
                                        #if 'USXFolderName' in self.suppliedMetadata['DBL']:
                                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Seem to have multiple USX folders: had {self.suppliedMetadata['DBL']['USXFolderName']} now {uri2}" )
                                        #self.suppliedMetadata['DBL']['USXFolderName'] = uri2
                                    for sub3element in sub2element:
                                        sub4location = sub3element.tag + ' ' + sub3location
                                        BibleOrgSysGlobals.checkXMLNoText( sub3element, sub4location )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub4location )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub4location )
                                        assert sub3element.tag == 'resource'
                                        resource = {}
                                        checksum = mimeType = size = uri = None
                                        for attrib,value in sub3element.items():
                                            resource[attrib] = value
                                            #if attrib=='checksum': checksum = value
                                            #elif attrib=='mimeType': mimeType = value
                                            #elif attrib=='size': size = value
                                            #elif attrib=='uri': uri = value
                                            #else: logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub4location}" )
                                        container2[resource['uri']] = resource
                                    container1[uri2] = container2
                                elif sub2element.tag == 'resource':
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub3location )
                                    resource = {}
                                    checksum = mimeType = size = uri = None
                                    for attrib,value in sub2element.items():
                                        resource[attrib] = value
                                        #if attrib=='checksum': checksum = value
                                        #elif attrib=='mimeType': mimeType = value
                                        #elif attrib=='size': size = value
                                        #elif attrib=='uri': uri = value
                                        #else: logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub3location}" )
                                    container1[resource['uri']] = resource
                                else:
                                    logging.warning( f"Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub3location}" )
                                    countNotKeptElement( sub2element )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            containers[uri1] = container1
                        elif subelement.tag == 'resource':
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                            checksum = mimeType = size = uri = None
                            for attrib,value in subelement.items():
                                if attrib=='checksum': checksum = value
                                elif attrib=='mimeType': mimeType = value
                                elif attrib=='size': size = value
                                elif attrib=='uri': uri = value
                                else:
                                    logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub2location}" )
                                    countNotKeptAttribute( subelement, attrib )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            if 'Resources' not in manifest: manifest['Resources'] = {}
                            manifest['Resources'][uri] = (checksum,mimeType,size,uri)
                        else:
                            logging.warning( f"YT76 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    manifest['containers'] = containers
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "manifest", manifest )
                    assert 'manifest' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['manifest']  = manifest
                elif element.tag == 'names':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    names = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag == 'name':
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                            container1 = {}
                            nameID = None
                            for attrib,value in subelement.items():
                                if attrib=='id': nameID = value
                                else:
                                    logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub2location}" )
                                    countNotKeptAttribute( subelement, attrib )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            assert nameID not in names
                            names[nameID] = {}
                            for sub2element in subelement:
                                sub3location = sub2element.tag + ' ' + sub2location
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub3location )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub3location )
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                if sub2element.tag in ('short','abbr','long'):
                                    names[nameID][sub2element.tag] = sub2element.text
                                else:
                                    logging.warning( f"Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub3location}" )
                                    countNotKeptElement( sub2element )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        else:
                            logging.warning( f"CD32 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    # TODO: Need to pivot these as well ???
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "names", names )
                    assert 'names' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['names']  = names
                elif element.tag == 'source':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    source = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        canonicalContent, structure = {}, {}
                        if subelement.tag == 'canonicalContent':
                            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                            bookList = []
                            for sub2element in subelement:
                                sub3location = sub2element.tag + ' ' + sub2location
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                if sub2element.tag == 'book':
                                    BibleOrgSysGlobals.checkXMLNoText( sub2element, sub3location )
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub3location )
                                    BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                    bookCode = None
                                    for attrib,value in sub2element.items():
                                        if attrib=='code': bookCode = value
                                        else:
                                            logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub3location}" )
                                            countNotKeptAttribute( sub2element, attrib )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    if bookCode: bookList.append( bookCode )
                                else:
                                    logging.warning( f"JD46 Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub3location}" )
                                    countNotKeptElement( sub2element )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            assert bookList
                            assert 'books' not in canonicalContent
                            canonicalContent['books'] = bookList
                        elif subelement.tag == 'structure':
                            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                            content = {}
                            for sub2element in subelement:
                                sub3location = sub2element.tag + ' ' + sub2location
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                if sub2element.tag == 'content':
                                    BibleOrgSysGlobals.checkXMLNoText( sub2element, sub3location )
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub3location )
                                    BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                    src = role = None
                                    for attrib,value in sub2element.items():
                                        if attrib=='src': assert 'src' not in content; content['src'] = value
                                        elif attrib=='role': assert 'role' not in content; content['role'] = value
                                        else:
                                            logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub3location}" )
                                            countNotKeptAttribute( sub2element, attrib )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                else:
                                    logging.warning( f"BD42 Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub3location}" )
                                    countNotKeptElement( sub2element )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            assert content
                            assert 'content' not in structure
                            structure['content'] = content
                        else:
                            logging.warning( f"BS53 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if canonicalContent:
                            assert 'canonicalContent' not in source
                            source['canonicalContent'] = canonicalContent
                        if structure:
                            assert 'structure' not in source
                            source['structure'] = structure
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "source", source )
                    assert 'source' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['source']  = source
                elif element.tag == 'publications':
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    publications = {}
                    for subelement in element:
                        sub2location = subelement.tag + ' ' + sublocation
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                        if subelement.tag == 'publication':
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sub2location )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sub2location )
                            publication = {}
                            publicationID = defaultFlag = None
                            for attrib,value in subelement.items():
                                if attrib=='id': publicationID = value
                                elif attrib=='default': defaultFlag = getFlagFromAttribute( attrib, value )
                                else:
                                    logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub2location}" )
                                    countNotKeptAttribute( subelement, attrib )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            publication['ID'] = publicationID
                            publication['DefaultFlag'] = defaultFlag
                            for sub2element in subelement:
                                sub3location = sub2element.tag + ' ' + sub2location
                                BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub3location )
                                if sub2element.tag in ('name','nameLocal','abbreviation','abbreviationLocal','description','descriptionLocal'):
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub3location )
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub3location )
                                    publication[sub2element.tag] = sub2element.text
                                elif sub2element.tag == 'canonicalContent':
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub3location )
                                    BibleOrgSysGlobals.checkXMLNoText( sub2element, sub3location )
                                    canonicalContent = []
                                    for sub3element in sub2element:
                                        sub4location = sub3element.tag + ' ' + sub3location
                                        BibleOrgSysGlobals.checkXMLNoText( sub3element, sub4location )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub4location )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub4location )
                                        assert sub3element.tag == 'book'
                                        bookCode = None
                                        for attrib,value in sub3element.items():
                                            if attrib=='code': bookCode = value
                                            else:
                                                logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub4location}" )
                                                countNotKeptAttribute( sub3element, attrib )
                                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        assert bookCode not in canonicalContent
                                        canonicalContent.append( bookCode )
                                    publication['CanonicalContent'] = canonicalContent
                                elif sub2element.tag == 'structure':
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub3location )
                                    BibleOrgSysGlobals.checkXMLNoText( sub2element, sub3location )
                                    structure = {}
                                    for sub3element in sub2element:
                                        sub4location = sub3element.tag + ' ' + sub3location
                                        BibleOrgSysGlobals.checkXMLNoText( sub3element, sub4location )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub4location )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub4location )
                                        assert sub3element.tag == 'content'
                                        name = role = source = None
                                        for attrib,value in sub3element.items():
                                            if attrib=='name': name = value
                                            elif attrib=='role': role = value
                                            elif attrib=='src': source = value
                                            else:
                                                logging.warning( f"Unprocessed {attrib} attribute ({value}) in {sub4location}" )
                                                countNotKeptAttribute( sub3element, attrib )
                                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        if name is None: name = role or source # Newer bundles don't have a name attribute here
                                        assert name not in structure
                                        structure[name] = (name,role,source)
                                        #if 'USXFolderName' not in self.suppliedMetadata['DBL'] \
                                        #and source.startswith( 'USX_' ):
                                            #self.suppliedMetadata['DBL']['USXFolderName'] = source.split( '/' )[0]
                                    publication['Structure'] = structure
                                else:
                                    logging.warning( f"VF56 Unprocessed {sub2element.tag} sub2element '{sub2element.text}' in {sub3location}" )
                                    countNotKeptElement( sub2element )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #assert publicationID not in publications # Fails on Kwere NT
                            if publicationID in publications: # already
                                publicationID += 'a'
                            assert publicationID not in publications
                            publications[publicationID] = publication
                        else:
                            logging.warning( f"PZ95 Unprocessed {subelement.tag} subelement '{subelement.text}' in {sub2location}" )
                            countNotKeptElement( subelement )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "publications", publications )
                    assert 'publications' not in self.suppliedMetadata['DBL']
                    self.suppliedMetadata['DBL']['publications']  = publications
                else:
                    logging.warning( f"QT26 Unprocessed {element.tag} element in {sublocation}" )
                    countNotKeptElement( element )
                    #self.addPriorityError( 1, c, v, f"Unprocessed {element.tag} element" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n', self.suppliedMetadata['DBL'] )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(self.suppliedMetadata['DBL'])} supplied metadata elements." )

        # Find available books
        possibilities = []
        bookList = []
        haveDefault = False
        if 'contents' in self.suppliedMetadata['DBL']:
            for someKey in self.suppliedMetadata['DBL']['contents']:
                if someKey.startswith( 'bookList' ): possibilities.append( someKey )
                if '(default)' in someKey: haveDefault = someKey
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "possibilities", possibilities )
            bookListKey = haveDefault if haveDefault else possibilities[0]
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BL", self.suppliedMetadata['DBL']['contents'][bookListKey] )
            if 'books' in self.suppliedMetadata['DBL']['contents'][bookListKey]:
                for USFMBookCode in self.suppliedMetadata['DBL']['contents'][bookListKey]['books']:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USFMBookCode", USFMBookCode )
                    BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode )
                    bookList.append( BBB )
                    self.availableBBBs.add( BBB )
            else: logging.error( f"loadDBLMetadata: No books in contents (maybe has divisions?) {self.sourceFilepath}" ) # need to add code if so
        elif 'publications' in self.suppliedMetadata['DBL']:
            for someKey,pubDict in sorted( self.suppliedMetadata['DBL']['publications'].items(), key=lambda item: not item[1]['DefaultFlag'] ): # Use the default one if possible
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, someKey, pubDict )
                if 'CanonicalContent' in pubDict:
                    for USFMBookCode in pubDict['CanonicalContent']:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USFMBookCode", USFMBookCode )
                        BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode )
                        bookList.append( BBB )
                        self.availableBBBs.add( BBB )
                    if 'Structure' in pubDict:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'Structure', pubDict['Structure'] )
                        for bookSomething,bookInfo in pubDict['Structure'].items():
                            if not bookInfo[2] or not bookInfo[2].lower().endswith( '.usx' ): continue
                            self.suppliedMetadata['DBL']['USXFolderName'] = os.path.dirname( bookInfo[2] )
                            logging.info( f"USX folder is {self.suppliedMetadata['DBL']['USXFolderName']}" )
                            break
                    break
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "No book list" ); assert False, "We want to stop here"
        self.suppliedMetadata['DBL']['OurBookList']  = bookList
    # end of DBLBible.loadDBLMetadata


    def applySuppliedMetadata( self, applyMetadataType ) -> None: # Overrides the default one in InternalBible.py
        """
        Using the dictionary at self.suppliedMetadata,
            load the fields into self.settingsDict
            and try to standardise it at the same time.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel>2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"applySuppliedMetadata( {applyMetadataType} )" )
        assert applyMetadataType in ( 'DBL', 'Project', )

        if applyMetadataType == 'Project': # This is different stuff
            Bible.applySuppliedMetadata( self, applyMetadataType )
            return

        # (else) Apply our specialized DBL metadata
        self.name = self.suppliedMetadata['DBL']['identification']['name']
        self.abbreviation = self.suppliedMetadata['DBL']['identification']['abbreviation']

        # Now we'll flatten the supplied metadata and remove empty values
        flattenedMetadata = {}
        for mainKey,value in self.suppliedMetadata['DBL'].items():
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Got {mainKey} = {value}" )
            if not value: pass # ignore empty ones
            elif isinstance( value, str ): flattenedMetadata[mainKey] = value # Straight copy
            elif isinstance( value, list ): flattenedMetadata[mainKey] = value # Straight copy
            elif isinstance( value, dict ): # flatten this
                for subKey,subValue in value.items():
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Got2 {mainKey}--{subKey} = {subValue}" )
                    if not subValue: pass # ignore empty ones
                    elif isinstance( subValue, str ):
                        flattenedMetadata[mainKey+'--'+subKey] = subValue # Straight copy
                    elif isinstance( subValue, dict ): # flatten this
                        for sub2Key,sub2Value in subValue.items():
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Got3 {mainKey}--{subKey}--{sub2Key} = {sub2Value}" )
                            if not sub2Value:  pass # ignore empty ones
                            elif isinstance( sub2Value, str ):
                                flattenedMetadata[mainKey+'--'+subKey+'--'+sub2Key] = sub2Value # Straight copy
                            elif isinstance( sub2Value, bool ):
                                flattenedMetadata[mainKey+'--'+subKey+'--'+sub2Key] = sub2Value # Straight copy
                            elif isinstance( sub2Value, list ):
                                assert sub2Key in ('books','CanonicalContent',)
                                flattenedMetadata[mainKey+'--'+subKey+'--'+sub2Key] = sub2Value # Straight copy
                            elif isinstance( sub2Value, dict ):
                                if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "How do we handle a dict here???" )
                            elif isinstance( sub2Value, tuple ):
                                if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "How do we handle a tuple here???" )
                            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Programming error3 in applySuppliedMetadata", mainKey, subKey, sub2Key, repr(sub2Value) ); assert False, "We want to stop here"
                    elif isinstance( subValue, list ): # flatten this
                        flattenedMetadata[mainKey+'--'+subKey] = '--'.join( subValue )
                    else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Programming error2 in applySuppliedMetadata", mainKey, subKey, repr(subValue) ); assert False, "We want to stop here"
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Programming error in applySuppliedMetadata", mainKey, repr(value) ); assert False, "We want to stop here"
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nflattenedMetadata", flattenedMetadata )

        nameChangeDict = {'License':'Licence'}
        for oldKey,value in flattenedMetadata.items():
            newKey = nameChangeDict[oldKey] if oldKey in nameChangeDict else oldKey
            if newKey in self.settingsDict: # We have a duplicate
                logging.warning(f"About to replace {newKey!r}={self.settingsDict[newKey]!r} from metadata file" )
            else: # Also check for "duplicates" with a different case
                ucNewKey = newKey.upper()
                for key in self.settingsDict:
                    ucKey = key.upper()
                    if ucKey == ucNewKey:
                        logging.warning(f"About to copy {newKey!r} from metadata file even though already have {key!r}" )
                        break
            self.settingsDict[newKey] = value
    # end of InternalBible.applySuppliedMetadata


    def loadDBLStyles( self ) -> None:
        """
        Load the styles.xml file and parse it into the ordered dictionary self.suppliedMetadata['DBL'].
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadDBLStyles()" )

        styleFilepath = os.path.join( self.releaseFilepath, 'styles.xml' )
        if not os.path.isfile( styleFilepath ): styleFilepath = os.path.join( self.sourceFilepath, 'styles.xml' )
        if not os.path.isfile( styleFilepath ):
            logging.warning( f"DBLBible: No styles file in {self.sourceFilepath}" )
            return
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"DBLBible.loading styles from {styleFilepath}…" )
        self.XMLTree = ElementTree().parse( styleFilepath )
        assert self.XMLTree is not None # Fail here if we didn't load anything at all

        def getStyle( element, location ) -> None:
            """
            Load the contents information (which is more nested/complex).
            """
            assert element.tag == 'style'
            ourDict = DBLStyles['styles']
            BibleOrgSysGlobals.checkXMLNoText( element, location )
            BibleOrgSysGlobals.checkXMLNoTail( element, location )

            # Process style attributes first
            styleID = publishable = versetext = None
            for attrib,value in element.items():
                if attrib=='id': styleID = value
                elif attrib=='publishable': publishable = value
                elif attrib=='versetext': versetext = value
                else:
                    logging.warning( f"Unprocessed style {attrib} attribute ({value}) in {location}" )
                    countNotKeptAttribute( element, attrib )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "StyleID", styleID )
            assert styleID not in ourDict
            ourDict[styleID] = {}

            # Now process the style properties
            for subelement in element:
                sublocation = subelement.tag + ' ' + location
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing {sublocation}…" )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )
                if subelement.tag in ( 'name', 'description' ):
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation )
                    assert subelement.tag not in ourDict[styleID]
                    ourDict[styleID][subelement.tag] = subelement.text
                elif subelement.tag == 'property':
                    if 'properties' not in ourDict[styleID]: ourDict[styleID]['properties'] = {}
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation )
                    # Collect the property attributes first
                    name = None
                    attribDict = {}
                    for attrib,value in element.items():
                        if attrib=='name': name = value
                        else: attribDict[attrib] = value
                    if name in ( 'font-family', 'font-size' ):
                        ourDict[styleID]['properties'][name] = ( element.text, attribDict )
                else:
                    logging.warning( f"Unprocessed style {subelement.tag} subelement '{subelement.text}' in {sublocation}" )
                    countNotKeptElement( subelement )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Styles:", DBLStyles['styles'] )
        # end of getStyle

        DBLStyles = {}
        #loadErrors:list[str] = []

        # Find the main container
        if self.XMLTree.tag=='stylesheet':
            location = f"DBL {self.XMLTree.tag} file"
            BibleOrgSysGlobals.checkXMLNoAttributes( self.XMLTree, location )
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, location )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, location )

            # Now process the actual properties and styles
            for element in self.XMLTree:
                sublocation = element.tag + ' ' + location
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nProcessing {sublocation}…" )
                if element.tag == 'property':
                    if 'properties' not in DBLStyles: DBLStyles['properties'] = {}
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation )
                    # Collect the property attributes first
                    name = None
                    attribDict = {}
                    for attrib,value in element.items():
                        if attrib=='name': name = value
                        else: attribDict[attrib] = value
                    if name in ( 'font-family', 'font-size' ):
                        DBLStyles['properties'][name] = ( element.text, attribDict )
                elif element.tag == 'style':
                    if 'styles' not in DBLStyles: DBLStyles['styles'] = {}
                    getStyle( element, sublocation )
                else:
                    logging.warning( f"Unprocessed {element.tag} element in {sublocation}" )
                    countNotKeptElement( element )
                    #self.addPriorityError( 1, c, v, f"Unprocessed {element.tag} element" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n', self.suppliedMetadata['DBL'] )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(DBLStyles['styles'])} style elements." )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'DBLStyles', DBLStyles )
        if DBLStyles: self.suppliedMetadata['DBL']['Styles'] = DBLStyles
    # end of DBLBible.loadDBLStyles


    #def loadDBLVersification( self ):
        #"""
        #Load the versification.vrs file (which is a text file)
            #and parse it into the ordered dictionary DBLVersification.
        #"""
        #if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 2:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "loadDBLVersification()" )

        #versificationFilename = 'versification.vrs'
        #versificationFilepath = os.path.join( self.sourceFilepath, versificationFilename )
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"DBLBible.loading versification from {versificationFilepath}…" )

        #DBLVersification = { 'VerseCounts':{}, 'Mappings':{}, 'Omitted':[] }

        #lineCount = 0
        #with open( versificationFilepath, 'rt', encoding='utf-8' ) as vFile: # Automatically closes the file when done
            #for line in vFile:
                #lineCount += 1
                #if lineCount==1 and line[0]==BibleOrgSysGlobals.BOM:
                    #logging.info( f"SFMLines: Detected Unicode Byte Order Marker (BOM) in {versificationFilename}" )
                    #line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
                #if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
                #if not line: continue # Just discard blank lines
                #lastLine = line
                #if line[0]=='#' and not line.startswith('#!'): continue # Just discard comment lines
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Versification line", repr(line) )

                #if len(line)<7:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Why was line #{lineCount} so short? {line!r}" )
                    #continue

                #if line.startswith( '#! -' ): # It's an excluded verse (or passage???)
                    #assert line[7] == ' '
                    #USFMBookCode = line[4:7]
                    #BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode )
                    #C,V = line[8:].split( ':', 1 )
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "CV", repr(C), repr(V) )
                    #if BibleOrgSysGlobals.debugFlag: assert C.isdigit() and V.isdigit()
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Omitted {BBB} {C}:{V}" )
                    #DBLVersification['Omitted'].append( (BBB,C,V) )
                #elif line[0] == '#': # It's a comment line
                    #pass # Just ignore it
                #elif '=' in line: # it's a verse mapping, e.g.,
                    #left, right = line.split( ' = ', 1 )
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "left", repr(left), 'right', repr(right) )
                    #USFMBookCode1, USFMBookCode2 = left[:3], right[:3]
                    #BBB1 = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode1 )
                    #BBB2 = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode2 )
                    #DBLVersification['Mappings'][BBB1+left[3:]] = BBB2+right[3:]
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, DBLVersification['Mappings'] )
                #else: # It's a verse count line, e.g., LAM 1:22 2:22 3:66 4:22 5:22
                    #assert line[3] == ' '
                    #USFMBookCode = line[:3]
                    ##if USFMBookCode == 'ODA': USFMBookCode = 'ODE'
                    #try:
                        #BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USFMBookCode )
                        #DBLVersification['VerseCounts'][BBB] = {}
                        #for CVBit in line[4:].split():
                            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "CVBit", repr(CVBit) )
                            #assert ':' in CVBit
                            #C,V = CVBit.split( ':', 1 )
                            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "CV", repr(C), repr(V) )
                            #if BibleOrgSysGlobals.debugFlag: assert C.isdigit() and V.isdigit()
                            #DBLVersification['VerseCounts'][BBB][C] = V
                    #except KeyError:
                        #logging.error( f"Unknown {versificationFilepath!r} USX book code in DBLBible.loading versification from {USFMBookCode}" )

        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n', self.suppliedMetadata['DBL'] )
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(DBLVersification)} versification elements." )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'DBLVersification', DBLVersification ); assert False, "We want to stop here"
    ## end of DBLBible.loadDBLVersification


    #def loadDBLLanguage( self ):
        #"""
        #Load the something.lds file (which is an INI file) and parse it into the ordered dictionary DBLLanguage.
        #"""
        #if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 2:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "loadDBLLanguage()" )

        #languageFilenames = []
        #for something in os.listdir( self.sourceFilepath ):
            #somepath = os.path.join( self.sourceFilepath, something )
            #if os.path.isfile(somepath) and something.endswith('.lds'): languageFilenames.append( something )
        #if len(languageFilenames) > 1:
            #logging.error( f"Got more than one language file: {languageFilenames}" )
        #languageFilename = languageFilenames[0]
        #languageName = languageFilename[:-4] # Remove the .lds

        #languageFilepath = os.path.join( self.sourceFilepath, languageFilename )
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"DBLBible.loading language from {languageFilepath}…" )

        #DBLLanguage = { 'Filename':languageName }

        #lineCount = 0
        #sectionName = None
        #with open( languageFilepath, 'rt', encoding='utf-8' ) as vFile: # Automatically closes the file when done
            #for line in vFile:
                #lineCount += 1
                #if lineCount==1 and line[0]==BibleOrgSysGlobals.BOM:
                    #logging.info( f"SFMLines: Detected Unicode Byte Order Marker (BOM) in {languageFilename}" )
                    #line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
                #if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
                #if not line: continue # Just discard blank lines
                #lastLine = line
                #if line[0]=='#': continue # Just discard comment lines
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "line", repr(line) )

                #if len(line)<5:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Why was line #{lineCount} so short? {line!r}" )
                    #continue

                #if line[0]=='[' and line[-1]==']': # it's a new section name
                    #sectionName = line[1:-1]
                    #assert sectionName not in DBLLanguage
                    #DBLLanguage[sectionName] = {}
                #elif '=' in line: # it's a mapping, e.g., UpperCaseLetters=ABCDEFGHIJKLMNOPQRSTUVWXYZ
                    #left, right = line.split( '=', 1 )
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "left", repr(left), 'right', repr(right) )
                    #DBLLanguage[sectionName][left] = right
                #else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"What's this language line? {line!r}" )

        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n', DBLLanguage )
        #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {len(DBLLanguage)} language sections." )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'DBLLanguage', DBLLanguage ); assert False, "We want to stop here"
    ## end of DBLBible.loadDBLLanguage


    def loadBooks( self ) -> None:
        """
        Load the USX XML Bible text files.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "loadBooks()" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"DBLBible: Loading {self.name} books from {self.sourceFilepath}…" )

        if not self.preloadDone: self.preload()
        if not self.preloadDone: return # coz it must have failed

        # Do a preliminary check on the contents of our folder
        foundFiles, foundFolders = [], []
        for something in os.listdir( self.sourceFilepath ):
            somepath = os.path.join( self.sourceFilepath, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ERROR: Not sure what '{somepath}' is in {self.sourceFilepath}!" )
        if not foundFolders: # We need a USX folder
            logging.critical( f"DBLBible.loadBooks: Couldn't find any folders in '{self.sourceFilepath}'" )
            return # No use continuing

        # Determine which is the USX subfolder
        foundUSXFolderNames = findUSXFolderNames( self.sourceFilepath )
        if 'USXFolderName' in self.suppliedMetadata['DBL']:
            USXFolderName = self.suppliedMetadata['DBL']['USXFolderName']
        else:
            possibilities = []
            haveDefault = False
            for someKey in self.suppliedMetadata['DBL'].get( 'contents', {} ):
                if someKey.startswith( 'bookList' ): possibilities.append( someKey )
                if '(default)' in someKey: haveDefault = someKey
            bookListKey = haveDefault if haveDefault else possibilities[0] if possibilities else ''
            USXFolderName = 'USX_' + ( bookListKey[9:10] or '1' )
        if not os.path.isdir( os.path.join( self.sourceFilepath, USXFolderName ) ): # The metadata doesn't match the actual folders
            if not foundUSXFolderNames:
                logging.critical( f"DBLBible.loadBooks: Couldn't find any USX folders in '{self.sourceFilepath}'" )
                return # No use continuing
            logging.error( f"DBLBible.loadBooks: Using {foundUSXFolderNames[0]} because there's no {USXFolderName} folder in '{self.sourceFilepath}'" )
            USXFolderName = foundUSXFolderNames[0]
        self.USXFolderpath = os.path.join( self.sourceFilepath, USXFolderName + '/' )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USXFolderpath", self.USXFolderpath )

        ## Work out our filenames
        #self.USXFilenamesObject = USXFilenames( self.USXFolderpath )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "fo", self.USXFilenamesObject )

        # Load the books one by one -- assuming that they have regular Paratext style filenames
        loadErrors:list[str] = []
        for BBB in self.suppliedMetadata['DBL']['OurBookList']: # Always set by loadDBLMetadata
            filename = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper() + '.usx'
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, f"About to load {BBB} from {filename} …" )
            UBB = USXXMLBibleBook( self, BBB )
            try:
                UBB.load( filename, self.USXFolderpath, self.encoding )
                UBB.validateMarkers()
            except Exception as err: # Don't lose the whole Bible because of one bad (or missing) book
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: raise
                errorMsg = f"Left out {BBB} because {filename} couldn't be loaded: {str(err) or type(err).__name__}"
                logging.critical( f"DBLBible: {errorMsg}" )
                loadErrors.append( errorMsg )
                continue
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBB )
            self.stashBook( UBB )
            # Make up our book name dictionaries while we're at it
            assumedBookNames = UBB.getAssumedBookNames()
            for assumedBookName in assumedBookNames:
                self.BBBToNameDict[BBB] = assumedBookName
                assumedBookNameLower = assumedBookName.lower()
                self.bookNameDict[assumedBookNameLower] = BBB # Store the deduced book name (just lower case)
                self.combinedBookNameDict[assumedBookNameLower] = BBB # Store the deduced book name (just lower case)
                if ' ' in assumedBookNameLower: self.combinedBookNameDict[assumedBookNameLower.replace(' ','')] = BBB # Store the deduced book name (lower case without spaces)
        if loadErrors: self.checkResultsDictionary['Load Errors'] = loadErrors

        if not self.books: # Didn't successfully load any regularly named books -- maybe the files have weird names??? -- try to be intelligent here
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"DBLBible.loadBooks: Didn't find any regularly named USX files in '{self.USXFolderpath}'" )

        self.doPostLoadProcessing()
    # end of DBLBible.loadBooks

    def load( self ) -> None:
        self.loadBooks()
# end of class DBLBible



def __processDBLBible( parametersTuple ) -> None: # for demo
    """
    Special shim function used below for multiprocessing.
    """
    codeLetter, mainFolderName, subFolderName = parametersTuple
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL {codeLetter} Trying {subFolderName}" )
    DBL_Bible = DBLBible( mainFolderName, subFolderName )
    DBL_Bible.load()
    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
        BBB = 'JN1'
        if BBB in DBL_Bible:
            DBL_Bible.books[BBB].debugPrint()
            for entryKey in DBL_Bible.books[BBB]._CVIndex:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, DBL_Bible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )
# end of __processDBLBible


def briefDemo() -> None:
    """
    Demonstrate reading and checking some Bible databases.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DBLTest/' )


    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = DBLBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DBL TestA1", result1 )
        result2 = DBLBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DBL TestA2", result2 )
        result3 = DBLBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DBL TestA3", result3 )

    if 00: # demo the file checking code with temp folder
        resultB = DBLBibleFileCheck( BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'TempFiles/' ), autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DBL TestB", resultB )

    if 00: # specify testFolder containing a single module
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL C/ Trying single module in {testFolder}" )
        XXXtestDBL_B( testFolder )

    if 00: # specified single installed module
        singleModule = 'eng-asv_dbl_06125adad2d5898a-rev1-2014-08-30'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL D/ Trying installed {singleModule} module" )
        DBL_Bible = DBLBible( testFolder, singleModule )
        DBL_Bible.load()
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
            BBB = 'JN1'
            if BBB in DBL_Bible:
                DBL_Bible.books[BBB].debugPrint()
                for entryKey in DBL_Bible.books[BBB]._CVIndex:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, DBL_Bible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )

    if 00: # specified installed modules
        good = ('eng-asv_dbl_06125adad2d5898a-rev1-2014-08-30',
                'eng-rv_dbl_40072c4a5aba4022-rev1-2014-09-24',
                'eng-webbe_dbl_7142879509583d59-rev2-2014-09-24',
                'engwmb_dbl_f72b840c855f362c-rev1-2014-09-24',
                'engwmbb_dbl_04da588535d2f823-rev1-2014-09-24',
                'ton_dbl_25210406001d9aae-rev2-2014-09-24',)
        nonEnglish = ( 'ton_dbl_25210406001d9aae-rev2-2014-09-24', )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL E{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            DBL_Bible = DBLBible( testFolder, testFilename )
            DBL_Bible.load()
            break


    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # Open access Bibles from DBL
        sampleFolder = BiblesFolderpath.joinpath( 'DBL Bibles/DBL Open Access Bibles/' )
        foundFolders, foundFiles = [], []
        for something in os.listdir( sampleFolder ):
            somepath = os.path.join( sampleFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something ); break
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {len(foundFolders)} DBL modules using {BibleOrgSysGlobals.maxProcesses} processes…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various modules may be interspersed." )
            parameters = [('F'+str(j+1),os.path.join(sampleFolder, folderName+'/'),folderName) \
                                                for j,folderName in enumerate(sorted(foundFolders))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( __processDBLBible, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, folderName in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL F{j+1}/ Trying {folderName}" )
                myTestFolder = os.path.join( sampleFolder, folderName+'/' )
                DBL_Bible = DBLBible( myTestFolder, folderName )
                DBL_Bible.load()
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
                    BBB = 'JN1'
                    if BBB in DBL_Bible:
                        DBL_Bible.books[BBB].debugPrint()
                        for entryKey in DBL_Bible.books[BBB]._CVIndex:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, DBL_Bible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )


    if 1: # Older versions of bundles from Haiola
        sampleFolder = BiblesFolderpath.joinpath( 'DBL Bibles/Haiola DBL test versions/' )
        foundFolders, foundFiles = [], []
        for something in os.listdir( sampleFolder ):
            somepath = os.path.join( sampleFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something ); break
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {len(foundFolders)} DBL modules using {BibleOrgSysGlobals.maxProcesses} processes…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various modules may be interspersed." )
            parameters = [('G'+str(j+1),os.path.join(sampleFolder, folderName+'/'),folderName) \
                                                for j,folderName in enumerate(sorted(foundFolders))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( __processDBLBible, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, folderName in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL G{j+1}/ Trying {folderName}" )
                myTestFolder = os.path.join( sampleFolder, folderName+'/' )
                DBL_Bible = DBLBible( myTestFolder, folderName )
                DBL_Bible.load()
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
                    BBB = 'JN1'
                    if BBB in DBL_Bible:
                        DBL_Bible.books[BBB].debugPrint()
                        for entryKey in DBL_Bible.books[BBB]._CVIndex:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, DBL_Bible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )


    if 1: # all discovered modules in the test folder
        if os.path.isdir(testFolder) and os.access(testFolder, os.R_OK):
            foundFolders, foundFiles = [], []
            for something in os.listdir( testFolder ):
                somepath = os.path.join( testFolder, something )
                if os.path.isdir( somepath ): foundFolders.append( something ); break
                elif os.path.isfile( somepath ): foundFiles.append( something )

            if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
                #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {len(foundFolders)} DBL modules using {BibleOrgSysGlobals.maxProcesses} processes…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various modules may be interspersed." )
                parameters = [('H'+str(j+1),os.path.join(testFolder, folderName+'/'),folderName) \
                                                    for j,folderName in enumerate(sorted(foundFolders))]
                BibleOrgSysGlobals.alreadyMultiprocessing = True
                with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                    results = pool.map( __processDBLBible, parameters ) # have the pool do our loads
                    assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
                BibleOrgSysGlobals.alreadyMultiprocessing = False
            else: # Just single threaded
                for j, folderName in enumerate( sorted( foundFolders ) ):
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL H{j+1}/ Trying {folderName}" )
                    myTestFolder = os.path.join( testFolder, folderName+'/' )
                    DBL_Bible = DBLBible( myTestFolder, folderName )
                    DBL_Bible.load()
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
                        BBB = 'JN1'
                        if BBB in DBL_Bible:
                            DBL_Bible.books[BBB].debugPrint()
                            for entryKey in DBL_Bible.books[BBB]._CVIndex:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, DBL_Bible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )
        else: vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"DBL H Skipped unreadable testFolder: {testFolder}")

    if 00:
        testFolders = (
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DBLTest/'),
                    ) # You can put your DBL test folder here

        for testFolder in testFolders:
            if os.access( testFolder, os.R_OK ):
                DB = DBLBible( testFolder )
                DB.loadDBLMetadata()
                DB.preload()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, DB )
                if BibleOrgSysGlobals.strictCheckingFlag: DB.check()
                DB.loadBooks()
                #DBErrors = DB.getCheckResults()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, DBErrors )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, DB.getVersification() )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, DB.getAddedUnits() )
                #for ref in ('GEN','Genesis','GeNeSiS','Gen','MrK','mt','Prv','Xyz',):
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Looking for", ref )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Tried finding '{ref}' in '{name}': got '{UB.getXRefBBB( ref )}'" )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )

    #if BibleOrgSysGlobals.commandLineArguments.export:
    #    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"NOTE: This is {PROGRAM_NAME} V{PROGRAM_VERSION} -- i.e., not even alpha quality software!" )
    #       pass
# end of DBLBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DBLTest/' )


    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = DBLBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DBL TestA1", result1 )
        result2 = DBLBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DBL TestA2", result2 )
        result3 = DBLBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DBL TestA3", result3 )

    if 00: # demo the file checking code with temp folder
        resultB = DBLBibleFileCheck( BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'TempFiles/' ), autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DBL TestB", resultB )

    if 00: # specify testFolder containing a single module
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL C/ Trying single module in {testFolder}" )
        XXXtestDBL_B( testFolder )

    if 00: # specified single installed module
        singleModule = 'eng-asv_dbl_06125adad2d5898a-rev1-2014-08-30'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL D/ Trying installed {singleModule} module" )
        DBL_Bible = DBLBible( testFolder, singleModule )
        DBL_Bible.load()
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
            BBB = 'JN1'
            if BBB in DBL_Bible:
                DBL_Bible.books[BBB].debugPrint()
                for entryKey in DBL_Bible.books[BBB]._CVIndex:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, DBL_Bible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )

    if 00: # specified installed modules
        good = ('eng-asv_dbl_06125adad2d5898a-rev1-2014-08-30',
                'eng-rv_dbl_40072c4a5aba4022-rev1-2014-09-24',
                'eng-webbe_dbl_7142879509583d59-rev2-2014-09-24',
                'engwmb_dbl_f72b840c855f362c-rev1-2014-09-24',
                'engwmbb_dbl_04da588535d2f823-rev1-2014-09-24',
                'ton_dbl_25210406001d9aae-rev2-2014-09-24',)
        nonEnglish = ( 'ton_dbl_25210406001d9aae-rev2-2014-09-24', )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL E{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            DBL_Bible = DBLBible( testFolder, testFilename )
            DBL_Bible.load()


    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # Open access Bibles from DBL
        sampleFolder = BiblesFolderpath.joinpath( 'DBL Bibles/DBL Open Access Bibles/' )
        foundFolders, foundFiles = [], []
        for something in os.listdir( sampleFolder ):
            somepath = os.path.join( sampleFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {len(foundFolders)} DBL modules using {BibleOrgSysGlobals.maxProcesses} processes…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various modules may be interspersed." )
            parameters = [('F'+str(j+1),os.path.join(sampleFolder, folderName+'/'),folderName) \
                                                for j,folderName in enumerate(sorted(foundFolders))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( __processDBLBible, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, folderName in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL F{j+1}/ Trying {folderName}" )
                myTestFolder = os.path.join( sampleFolder, folderName+'/' )
                DBL_Bible = DBLBible( myTestFolder, folderName )
                DBL_Bible.load()
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
                    BBB = 'JN1'
                    if BBB in DBL_Bible:
                        DBL_Bible.books[BBB].debugPrint()
                        for entryKey in DBL_Bible.books[BBB]._CVIndex:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, DBL_Bible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )


    if 1: # Older versions of bundles from Haiola
        sampleFolder = BiblesFolderpath.joinpath( 'DBL Bibles/Haiola DBL test versions/' )
        foundFolders, foundFiles = [], []
        for something in os.listdir( sampleFolder ):
            somepath = os.path.join( sampleFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {len(foundFolders)} DBL modules using {BibleOrgSysGlobals.maxProcesses} processes…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various modules may be interspersed." )
            parameters = [('G'+str(j+1),os.path.join(sampleFolder, folderName+'/'),folderName) \
                                                for j,folderName in enumerate(sorted(foundFolders))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( __processDBLBible, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, folderName in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL G{j+1}/ Trying {folderName}" )
                myTestFolder = os.path.join( sampleFolder, folderName+'/' )
                DBL_Bible = DBLBible( myTestFolder, folderName )
                DBL_Bible.load()
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
                    BBB = 'JN1'
                    if BBB in DBL_Bible:
                        DBL_Bible.books[BBB].debugPrint()
                        for entryKey in DBL_Bible.books[BBB]._CVIndex:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, DBL_Bible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )


    if 1: # all discovered modules in the test folder
        if os.path.isdir(testFolder) and os.access(testFolder, os.R_OK):
            foundFolders, foundFiles = [], []
            for something in os.listdir( testFolder ):
                somepath = os.path.join( testFolder, something )
                if os.path.isdir( somepath ): foundFolders.append( something )
                elif os.path.isfile( somepath ): foundFiles.append( something )

            if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
                #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {len(foundFolders)} DBL modules using {BibleOrgSysGlobals.maxProcesses} processes…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various modules may be interspersed." )
                parameters = [('H'+str(j+1),os.path.join(testFolder, folderName+'/'),folderName) \
                                                    for j,folderName in enumerate(sorted(foundFolders))]
                BibleOrgSysGlobals.alreadyMultiprocessing = True
                with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                    results = pool.map( __processDBLBible, parameters ) # have the pool do our loads
                    assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
                BibleOrgSysGlobals.alreadyMultiprocessing = False
            else: # Just single threaded
                for j, folderName in enumerate( sorted( foundFolders ) ):
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDBL H{j+1}/ Trying {folderName}" )
                    myTestFolder = os.path.join( testFolder, folderName+'/' )
                    DBL_Bible = DBLBible( myTestFolder, folderName )
                    DBL_Bible.load()
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: # Print the index of a small book
                        BBB = 'JN1'
                        if BBB in DBL_Bible:
                            DBL_Bible.books[BBB].debugPrint()
                            for entryKey in DBL_Bible.books[BBB]._CVIndex:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, entryKey, DBL_Bible.books[BBB]._CVIndex.getVerseEntries( entryKey ) )
        else: vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"DBL H Skipped unreadable testFolder: {testFolder}")

    if 00:
        testFolders = (
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DBLTest/'),
                    ) # You can put your DBL test folder here

        for testFolder in testFolders:
            if os.access( testFolder, os.R_OK ):
                DB = DBLBible( testFolder )
                DB.loadDBLMetadata()
                DB.preload()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, DB )
                if BibleOrgSysGlobals.strictCheckingFlag: DB.check()
                DB.loadBooks()
                #DBErrors = DB.getCheckResults()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, DBErrors )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, DB.getVersification() )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, DB.getAddedUnits() )
                #for ref in ('GEN','Genesis','GeNeSiS','Gen','MrK','mt','Prv','Xyz',):
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Looking for", ref )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Tried finding '{ref}' in '{name}': got '{UB.getXRefBBB( ref )}'" )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )

    #if BibleOrgSysGlobals.commandLineArguments.export:
    #    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"NOTE: This is {PROGRAM_NAME} V{PROGRAM_VERSION} -- i.e., not even alpha quality software!" )
    #       pass
# end of DBLBible.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of DBLBible.py
