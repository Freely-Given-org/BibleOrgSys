#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# PickledBible.py
#
# Module handling a set of pickled Bible books (intended for fast loading)
#
# Copyright (C) 2018-2024 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating complete or partial Bibles with a pickled object for each book.

NOTE: Unfortunately it seems that loading a very large pickled object
        including all the linked objects is 3-4 times slower
        than processing the original USFM files from scratch.
    Also, the pickled files seem 10x larger than the originals.
    Ah, but we don't need all those fields, so we added a dataLevel control!

    PickledBibleFileCheck( givenPathname, strictCheck=True, autoLoad=False, autoLoadBooks=False )
    createPickledBible( BibleObject, outputFolder=None, metadataDict=None, dataLevel=None, zipOnly=False )
    getZippedPickledBibleDetails( zipFilepath )
    getZippedPickledBiblesDetails( zipFolderpath, extended=False )
    class PickledBible( Bible )
        __init__( self, sourceFileOrFolder )
        __str__( self )
        preload( self )
            _loadBookEssentials( self, BBB )
        loadBook( self, BBB )
            _loadBookMP( self, BBB )
        loadBooks( self )
"""
from typing import Any
from pathlib import Path
import os
import logging
import pickle
import zipfile
import multiprocessing

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Internals.InternalBible import InternalBible
from BibleOrgSys.Internals.InternalBibleBook import InternalBibleBook, wordLinksFromJSON, wordLinksToJSON
from bible_organisational_system import InternalBibleEntryList
from bible_organisational_system import InternalBibleBookCVIndex, InternalBibleBookSectionIndex
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-10-06' # by RJH
SHORT_PROGRAM_NAME = "PickledBible"
PROGRAM_NAME = "Pickle Bible handler"
PROGRAM_VERSION = '0.19'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False



# The following are all case sensitive
ZIPPED_PICKLE_FILENAME_END = f'.BOSPickledBible.{BibleOrgSysGlobals.PICKLED_BIBLE_VERSION}.zip' # This is what the filename must END WITH
DBL_FILENAME_END = 'DBL.zip'
VERSION_FILENAME = 'BibleVersion.pickle' # Contains the object version number
INFO_FILENAME = 'BibleInfo.pickle' # Contains the Bible metadata
BOOK_FILENAME = '{}.pickle' # Each book is stored in a separate BBB.pickle file



def PickledBibleFileCheck( givenPathname:Path, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> int:
    """
    Given a folder, search for Pickle Bible files or folders in the folder and in the next level down.
    Or if given a zip filename, check that.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one Pickle Bible is found,
        returns the loaded PickledBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"PickledBibleFileCheck( {givenPathname}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag or DEBUGGING_THIS_MODULE:
        assert givenPathname and isinstance( givenPathname, (str,Path) )
        assert autoLoad in (True,False,) and autoLoadBooks in (True,False,)

    # Check that the given path is readable
    if not os.access( givenPathname, os.R_OK ):
        logging.critical( f"PickledBibleFileCheck: Given {givenPathname!r} path is unreadable" )
        return False

    if str(givenPathname).endswith( ZIPPED_PICKLE_FILENAME_END ): # it's a zipped pickled Bible
        if autoLoad or autoLoadBooks:
            pB = PickledBible( givenPathname )
            if autoLoad or autoLoadBooks: pB.preload() # Load the BibleInfo file
            if autoLoadBooks: pB.loadBooks() # Load and process the book files
            return pB
        return 1 # Number of Bibles found

    # Must have been given a folder
    givenFolderName = givenPathname
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"PickledBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" PickledBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles = [], []
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                continue # don't visit these directories
            foundFolders.append( something )
        elif os.path.isfile( somepath ):
            #somethingUpper = something.upper()
            if something in (ZIPPED_PICKLE_FILENAME_END, VERSION_FILENAME):
                foundFiles.append( something )

    # See if there's an PickledBible project here in this given folder
    numFound = len( foundFiles )
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"PickledBibleFileCheck got {numFound} in {givenFolderName}" )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            pB = PickledBible( givenFolderName )
            if autoLoad or autoLoadBooks: pB.preload() # Load the BibleInfo file
            if autoLoadBooks: pB.loadBooks() # Load and process the book files
            return pB
        return numFound

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        if thisFolderName.endswith('.BOSBible'):
            foundProjects.append( os.path.join( givenFolderName, thisFolderName ) )
            numFound += 1
            continue

        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"PickledBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    PickledBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    #somethingUpper = something.upper()
                    if something in (ZIPPED_PICKLE_FILENAME_END, VERSION_FILENAME):
                        foundSubfiles.append( something )
                        numFound += 1
        except PermissionError: pass # can't read folder, e.g., system folder

    # See if there's an Pickle Bible here in this folder
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"PickledBibleFileCheck foundProjects {numFound} {foundProjects}" )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            pB = PickledBible( foundProjects[0] )
            if autoLoad or autoLoadBooks: pB.preload() # Load the BibleInfo file
            if autoLoadBooks: pB.loadBooks() # Load and process the book files
            return pB
        return numFound
# end of PickledBibleFileCheck



def createPickledBible( BibleObject:Bible, outputFolder=None, metadataDict:dict[str,any]|None=None, dataLevel:int=1, zipOnly:bool=False ) -> bool:
    """
    Saves the Python book objects as pickle files
        then the Bible object (less books)
        and a version info file
        plus a zipped version of everything for downloading.

    dataLevel:  1 = absolute minimal data saved (default)
                2 = small amount saved
                3 = all saved except BOS object

    Note: This can add up to a couple of GB if discovery data and everything else is included!

    We don't include all fields -- these files are intended to be read-only only,
        i.e., not a full editable version.
    """
    from datetime import datetime

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"createPickledBible( {outputFolder}, {metadataDict}, {dataLevel}, {zipOnly} )" )
    #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running createPickledBible" )
    #if not outputFolder: outputFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PickledBible_Export/' )
    #if not os.access( outputFolder, os.F_OK ): os.makedirs( outputFolder ) # Make the empty folder if there wasn't already one there

    if metadataDict is None: metadataDict = {}

    if BibleOrgSysGlobals.DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.strictCheckingFlag or DEBUGGING_THIS_MODULE:
        assert BibleObject.abbreviation
        assert BibleObject.books
        assert dataLevel

    # First pickle the individual books
    createdFilenames = [] # Keep track so we know what to zip (and possibly to delete again later)
    for BBB,bookObject in BibleObject.books.items():
        filename = BOOK_FILENAME.format( BBB )
        createdFilenames.append( filename )
        filepath = os.path.join( outputFolder, filename )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
            dPrint( 'Never', DEBUGGING_THIS_MODULE, "Book size", BBB, BibleOrgSysGlobals.totalSize( bookObject ) )
        with open( filepath, 'wb' ) as pickleOutputFile:
            try:
                if 0: # dump whole book
                    pickle.dump( bookObject, pickleOutputFile, pickle.HIGHEST_PROTOCOL )
                else: # be selective about fields
                    for attributeName in dir( bookObject ):
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here1: attributeName =", repr(attributeName) )
                        attributeValue = bookObject.__getattribute__( attributeName )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here2", repr(attributeValue) )
                        attributeType = type( attributeValue )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here3: attributeType =", repr(attributeType) )
                        typeAsString = str(attributeType)
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here4: typeAsString =", repr(typeAsString) )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'attrib', attributeName, typeAsString )
                        if attributeName == '_annotations': continue # They can be made again
                        if attributeName == '_wordLinks': # Saved as a string, because then earlier versions can still load the file
                            if attributeValue:
                                pickle.dump( '_wordLinksJSON', pickleOutputFile, pickle.HIGHEST_PROTOCOL )
                                pickle.dump( wordLinksToJSON( attributeValue ), pickleOutputFile, pickle.HIGHEST_PROTOCOL )
                            continue
                        if '__' not in attributeName and 'method' not in typeAsString:
                            if (dataLevel==1 and attributeName in ('sourceFolder','sourceFilename','sourceFilepath',
                                                        '_processedFlag','_processedLines',
                                                        '_indexedFlag','_CVIndex')) \
                            or (dataLevel==2 and attributeName not in ('errorDictionary','containerBibleObject',
                                                        'checkUSFMSequencesFlag')) \
                            or dataLevel not in (1,2):
                                if DEBUGGING_THIS_MODULE:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Book attribute size", attributeName, BibleOrgSysGlobals.totalSize( attributeValue ) )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  pickling", typeAsString, attributeName, attributeValue if attributeName!='discoveryResults' else '…' )
                                pickle.dump( attributeName, pickleOutputFile, pickle.HIGHEST_PROTOCOL )
                                pickle.dump( attributeValue, pickleOutputFile, pickle.HIGHEST_PROTOCOL )
                            elif DEBUGGING_THIS_MODULE:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Skipped book attribute size", attributeName, BibleOrgSysGlobals.totalSize( attributeValue ) )
            except pickle.PicklingError as err:
                logging.error( f"BibleOrgSysGlobals: Unexpected error in pickleBook: {sys.exc_info()[0]} {err}" )
                logging.critical( f"BibleOrgSysGlobals.pickleObject: Unable to pickle book into {filename}" )
                return False

    # Now pickle the main Bible object attributes (less the books)
    filepath = os.path.join( outputFolder, INFO_FILENAME )
    createdFilenames.append( INFO_FILENAME )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
        vPrint( 'Never', DEBUGGING_THIS_MODULE, "Bible size", BibleOrgSysGlobals.totalSize( BibleObject ) )
    with open( filepath, 'wb' ) as pickleOutputFile:
        try:
            for attributeName in dir( BibleObject ):
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here1: attributeName =", repr(attributeName) )
                attributeValue = BibleObject.__getattribute__( attributeName )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here2", repr(attributeValue) )
                attributeType = type( attributeValue )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here3: attributeType =", repr(attributeType) )
                typeAsString = str(attributeType)
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here4: typeAsString =", repr(typeAsString) )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'attrib', attributeName, typeAsString )
                if '__' not in attributeName and 'method' not in typeAsString:
                    if attributeName == 'genericBOS': # Just save the name, not the BOS
                        attributeValue = BibleObject.genericBOS.getOrganisationalSystemName()
                    if (dataLevel==1 and attributeName in ( 'sourceFolder','sourceFilename','sourceFilepath',
                                                'abbreviation','givenName','shortName','name',
                                                'description','version',
                                                'genericBOS', '_versificationState')) \
                    or (dataLevel==2 and attributeName not in ('books','discoveryResults',
                                                'triedLoadingBook','bookNeedsReloading','preloadDone',
                                                'errorDictionary','genericBRL',
                                                'USFMFilenamesObject','ssfFilepath')) \
                    or dataLevel not in (1,2):
                        if DEBUGGING_THIS_MODULE:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Bible attribute size", attributeName, BibleOrgSysGlobals.totalSize( attributeValue ) )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  pickling", typeAsString, attributeName, attributeValue if attributeName!='discoveryResults' else '…' )
                        pickle.dump( attributeName, pickleOutputFile, pickle.HIGHEST_PROTOCOL )
                        pickle.dump( attributeValue, pickleOutputFile, pickle.HIGHEST_PROTOCOL )
                    elif DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Skipped Bible attribute size", attributeName, BibleOrgSysGlobals.totalSize( attributeValue ) )
        except pickle.PicklingError as err:
            logging.error( f"BibleOrgSysGlobals: Unexpected error in pickleBible: {sys.exc_info()[0]} {err}" )
            logging.critical( f"BibleOrgSysGlobals.pickleObject: Unable to pickle Bible into {filename}" )
            return False

    # Now pickle the version object
    from BibleOrgSys.Internals.InternalBible import LAST_MODIFIED_DATE as IBModifiedDate
    from BibleOrgSys.Internals.InternalBible import PROGRAM_NAME_VERSION as IBPROGRAM_NAME_VERSION
    from BibleOrgSys.Internals.InternalBibleBook import LAST_MODIFIED_DATE as IBBModifiedDate
    from BibleOrgSys.Internals.InternalBibleBook import PROGRAM_NAME_VERSION as IBBPROGRAM_NAME_VERSION
    filepath = os.path.join( outputFolder, VERSION_FILENAME )
    createdFilenames.append( VERSION_FILENAME )
    with open( filepath, 'wb' ) as pickleOutputFile:
        for something in ( BibleOrgSysGlobals.PICKLED_BIBLE_VERSION,
                        f'{PROGRAM_NAME_VERSION} {"last modified"} {LAST_MODIFIED_DATE}',
                        dataLevel,
                        datetime.now().isoformat(' '),
                        f'{IBPROGRAM_NAME_VERSION} {"last modified"} {IBModifiedDate}',
                        f'{IBBPROGRAM_NAME_VERSION} {"last modified"} {IBBModifiedDate}',
                        'bible_organisational_system native indexes', # Retain the reader's IBIProgVersion slot.
                        BibleObject.getAName(), BibleObject.getBookList(),
                        metadataDict ):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "String size", something, BibleOrgSysGlobals.totalSize( something ) )
            try:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Pickling", repr(something) )
                pickle.dump( something, pickleOutputFile, pickle.HIGHEST_PROTOCOL )
            except pickle.PicklingError as err:
                logging.error( f"BibleOrgSysGlobals: Unexpected error in pickleBible: {sys.exc_info()[0]} {err}" )
                logging.critical( f"BibleOrgSysGlobals.pickleObject: Unable to pickle Bible into {filename}" )
                return False

    # Now create a zipped version of the entire folder
    zipFilename = BibleObject.getAName( abbrevFirst=True )
    if BibleOrgSysGlobals.debugFlag: assert zipFilename
    zipFilename = BibleOrgSysGlobals.makeSafeFilename( zipFilename+ZIPPED_PICKLE_FILENAME_END )
    zipFilepath = os.path.join( outputFolder, zipFilename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {len(createdFilenames)} pickle files…" )
    zf = zipfile.ZipFile( zipFilepath, 'w', compression=zipfile.ZIP_DEFLATED )
    for filename in createdFilenames:
        filepath = os.path.join( outputFolder, filename )
        zf.write( filepath, filename )
        if zipOnly: os.remove( filepath )
    zf.close()

    if BibleOrgSysGlobals.verbosityLevel > 0 and BibleOrgSysGlobals.maxProcesses > 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  PickledBible.createPickledBible finished successfully." )
    return True
# end of PickledBible.createPickledBible



def _loadObjectAttributes( pickleFileObject, BibleObject ) -> int:
    """
    Load the saved attributes for the BibleObject.

    Returns the number of attributes loaded.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"_loadObjectAttributes( {pickleFileObject}, {BibleObject} )" )

    loadedCount = 0
    while True: # Load name/value pairs for Bible attributes
        try: attributeName = pickle.load( pickleFileObject )
        except EOFError: break
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"_loadObjectAttributes got attributeName: {attributeName!r}" )
        assert isinstance( attributeName, str ) # Leave these asserts enabled for security
        assert '__' not in attributeName # Leave these asserts enabled for security
        attributeValue = pickle.load( pickleFileObject )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Attribute {attributeName}='{attributeValue}' {type(attributeValue)}" )
        assert attributeValue is None \
            or isinstance( attributeValue, (str,bool,Path,InternalBibleBookCVIndex,InternalBibleBookSectionIndex,InternalBibleEntryList) ) # Leave these asserts enabled for security
        if attributeName == 'objectNameString': attributeName = 'originalObjectNameString'
        elif attributeName == 'objectTypeString': attributeName = 'originalObjectTypeString'
        # dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"attribute: {attributeName} = {attributeValue if attributeName!='discoveryResults' else '…'}" )
        if attributeName == '_versificationState':
            BibleObject._restoreVersificationState(attributeValue)
        elif attributeName == '_wordLinksJSON':
            BibleObject._wordLinks = wordLinksFromJSON( attributeValue )
        else:
            setattr( BibleObject, attributeName, attributeValue )
        loadedCount += 1
    return loadedCount
# end of PickledBible._loadObjectAttributes

def _getObjectAttributesDict( pickleFileObject, selected=None ) -> dict:
    """
    Load the saved attributes for the BibleObject into a dictionary.

    A list of attribute names to be selected can also be included.

    Returns the dictionary.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"_getObjectAttributesDict( {pickleFileObject}, {selected} )" )

    resultDict = {}
    while True: # Load name/value pairs for Bible attributes
        try: attributeName = pickle.load( pickleFileObject )
        except EOFError: break
        assert isinstance( attributeName, str ) # Leave these asserts enabled for security
        assert '__' not in attributeName # Leave these asserts enabled for security
        attributeValue = pickle.load( pickleFileObject )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Attribute {attributeName}={attributeValue}" )
        assert attributeValue is None \
            or isinstance( attributeValue, (str,bool,Path,InternalBibleBookCVIndex,InternalBibleBookSectionIndex,InternalBibleEntryList) ) # Leave these asserts enabled for security
        if attributeName == 'objectNameString': attributeName = 'originalObjectNameString'
        elif attributeName == 'objectTypeString': attributeName = 'originalObjectTypeString'
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"attribute: {attributeName} = {attributeValue if attributeName!='discoveryResults' else '…'}" )
        if not selected or (attributeName in selected):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                dPrint( 'Never', DEBUGGING_THIS_MODULE, f"Adding {attributeName}={attributeValue}" )
            resultDict[attributeName] = attributeValue
    return resultDict
# end of PickledBible._getObjectAttributesDict



def getZippedPickledBibleDetails( zipFilepath, extended:bool=False ) -> dict:
    """
    Given the filepath to a zipped pickled Bible module,
        return a dictionary containing some details about the pickled module.

    If extended, also includes the original BibleObject attributes that were saved.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"getZippedPickledBibleDetails( {zipFilepath}, {extended} )" )
    if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.strictCheckingFlag:
        assert zipFilepath.endswith( ZIPPED_PICKLE_FILENAME_END )

    pB = PickledBible( zipFilepath )
    if extended:
        with zipfile.ZipFile( zipFilepath ) as thisZip:
            with thisZip.open( INFO_FILENAME ) as pickleInputFile:
                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.strictCheckingFlag:
                    BibleAttributeDict = _getObjectAttributesDict( pickleInputFile )
                    for attributeName in BibleAttributeDict:
                        assert attributeName not in pB.pickleVersionData # This would get overwritten
                    pB.pickleVersionData.update( BibleAttributeDict )
                else:
                    pB.pickleVersionData.update( _getObjectAttributesDict( pickleInputFile ) )
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "getZippedPickledBibleDetails returning", pB.pickleVersionData ); assert False, "We want to stop here"
    return pB.pickleVersionData
# end of getZippedPickledBibleDetails

def getZippedPickledBiblesDetails( zipFolderpath, extended:bool=False ) -> list:
    """
    Given the filepath to a zipped pickled Bible module,
        return a dictionary containing some details about the pickled module.

    Guarantees a non-empty 'abbreviation' entry in each dictionary if the extended flag is set.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"getZippedPickledBiblesDetails( {zipFolderpath}, {extended} )" )
    if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.strictCheckingFlag:
        assert os.path.isdir( zipFolderpath )

    resultList = []
    for something in sorted( os.listdir( zipFolderpath ) ):
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "getZippedPickledBiblesDetails something", something )
        somepath = os.path.join( zipFolderpath, something )
        if os.path.isfile( somepath ):
            if something.endswith( ZIPPED_PICKLE_FILENAME_END ):
                detailDict = getZippedPickledBibleDetails( somepath, extended )
                assert 'zipFilename' not in detailDict
                detailDict['zipFilename'] = something
                assert 'zipFolderpath' not in detailDict
                detailDict['zipFolderpath'] = zipFolderpath
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, something, detailDict )
                if extended:
                    assert 'abbreviation' in detailDict
                    assert detailDict['abbreviation']
                resultList.append( detailDict )
            elif BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.strictCheckingFlag:
                logging.warning( f"Unexpected {something} file in {zipFolderpath}" )
        elif BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.strictCheckingFlag:
            logging.warning( f"Unexpected {something} folder in {zipFolderpath}" )
    return resultList
# end of getZippedPickledBiblesDetails



class PickledBible( Bible ):
    """
    Class to load and manipulate Pickle Bibles.

    """
    def __init__( self, sourceFileOrFolder, *, versification=None ) -> None:
        """
        Create the internal Pickle Bible object.

        NOTE: source can be a folder (containing several pickle files)
            or a something.pickle.zip filepath.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'Pickled Bible object'
        self.objectTypeString = 'PickledBible'

        # Now we can set our object variables
        self.pickleVersionData = {}

        def loadVersionStuff( pickleFileObject ) -> dict[str,Any]:
            """
            This function loads all the fields from the version file.

            NOTE: This refers to the pickle/software/object versions, not the Bible text version.
            """
            myDict = {}
            myDict['PickledBibleVersion'] = pickle.load( pickleFileObject )
            assert isinstance( myDict['PickledBibleVersion'], str ) # Security check
            if myDict['PickledBibleVersion'] != BibleOrgSysGlobals.PICKLED_BIBLE_VERSION:
                logging.critical( f"This software expects PickledBibleVersion of {BibleOrgSysGlobals.PICKLED_BIBLE_VERSION} but got {myDict['PickledBibleVersion']}" )
                logging.critical( f"  IT IS NOT GUARANTEED OR EXPECTED THAT THIS PICKLED BIBLE CAN BE SUCCESSFULLY LOADED!" )
            myDict['WriterVersionDate'] = pickle.load( pickleFileObject )
            assert isinstance( myDict['WriterVersionDate'], str ) # Security check
            myDict['DataLevel'] = pickle.load( pickleFileObject )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "myDict", myDict )
            assert isinstance( myDict['DataLevel'], int ) # Security check
            myDict['WrittenDateTime'] = pickle.load( pickleFileObject )
            assert isinstance( myDict['WrittenDateTime'], str ) # Security check
            myDict['IBProgVersion'] = pickle.load( pickleFileObject )
            assert isinstance( myDict['IBProgVersion'], str ) # Security check
            myDict['IBBProgVersion'] = pickle.load( pickleFileObject )
            assert isinstance( myDict['IBBProgVersion'], str ) # Security check
            myDict['IBIProgVersion'] = pickle.load( pickleFileObject )
            assert isinstance( myDict['IBIProgVersion'], str ) # Security check
            myDict['workName'] = pickle.load( pickleFileObject )
            assert isinstance( myDict['workName'], str ) # Security check
            myDict['bookList'] = pickle.load( pickleFileObject )
            assert isinstance( myDict['bookList'], list ) # Security check
            myDict.update( pickle.load( pickleFileObject ) ) # metadataDict
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, "myDict", myDict )
            return myDict
        # end of PickledBible.__init_ loadVersionStuff

        # Now we load the version info file
        if str(sourceFileOrFolder).endswith( '.BOSBible' ):
            self.pickleSourceFolder = sourceFileOrFolder
            self.pickleIsZipped = False
            self.isFastFormat = True
            # Load metadata using the new fast path
            fastObj = InternalBible.unpickleFast( self.pickleSourceFolder )
            if fastObj is not None: # A lazy Bible has no loaded books and is falsey.
                # Keep this instance's loader; fastObj.loadBook is bound to fastObj.
                self.__dict__.update( {k: v for k, v in fastObj.__dict__.items() if k != 'loadBook'} )
                self.pickleVersionData = {
                    'workName': self.name,
                    'bookList': sorted(list(self.availableBBBs)),
                    'WrittenDateTime': 'Fast Format',
                }
                self.preloadDone = True
            else: logging.critical( f"PickledBible: Unable to load .BOSBible at {self.pickleSourceFolder}" )
        elif str(sourceFileOrFolder).endswith( ZIPPED_PICKLE_FILENAME_END ):
            assert os.path.isfile( sourceFileOrFolder )
            self.pickleFilepath = sourceFileOrFolder
            self.pickleSourceFolder = os.path.dirname( sourceFileOrFolder )
            self.pickleIsZipped = True
            try:
                with zipfile.ZipFile( self.pickleFilepath ) as thisZip:
                    with thisZip.open( VERSION_FILENAME ) as pickleInputFile:
                        self.pickleVersionData = loadVersionStuff( pickleInputFile )
            except zipfile.BadZipFile:
                logging.critical( "PickledBible: "+f"Not a valid zipFile at {self.pickleFilepath}" )
        else: # assume it's a folder
            assert os.path.isdir( sourceFileOrFolder )
            self.pickleSourceFolder = sourceFileOrFolder
            self.pickleIsZipped = False
            filepath = os.path.join( self.pickleSourceFolder, VERSION_FILENAME )
            if os.path.exists( filepath ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading pickle version info from pickle file {filepath}…" )
                with open( filepath, 'rb') as pickleInputFile:
                    self.pickleVersionData = loadVersionStuff( pickleInputFile )
            else: logging.critical( "PickledBible: "+f"Unable to find {VERSION_FILENAME!r}" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
            dPrint( 'Never', DEBUGGING_THIS_MODULE, "pickleVersionData", self.pickleVersionData )
        if versification is not None:
            savedDeclaration = getattr(self, '_versificationState', None)
            self.setVersificationSystem(versification)
            if savedDeclaration is not None:
                self._restoreVersificationState(savedDeclaration)
    # end of PickledBible.__init_


    def __str__( self ) -> str:
        """
        This method returns the string representation of a Bible.

        This one overrides the default one in InternalBible.py
            to handle extra source folders and other specifics of Pickled Bibles.

        @return: the name of a Bible object formatted as a string
        @rtype: string
        """
        set1 = ( 'Title', 'Description', 'Version', 'Revision', ) # Ones to print at verbosityLevel > 1
        set2 = ( 'Status', 'Font', 'Copyright', 'Licence', ) # Ones to print at verbosityLevel > 2
        set3 = set1 + set2 + ( 'Name', 'Abbreviation' ) # Ones not to print at verbosityLevel > 3

        result = self.objectNameString
        indent = 2
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel>2: result += ' v' + PROGRAM_VERSION
        if self.name: result += ('\n' if result else '') + ' '*indent + f"Name: {self.name}"
        if self.abbreviation: result += ('\n' if result else '') + ' '*indent + f"Abbreviation: {self.abbreviation}"
        result += ('\n' if result else '') + ' '*indent + f"Packaged: {self.pickleVersionData['WrittenDateTime'].split( ' ', 1)[0]}"
        if BibleOrgSysGlobals.verbosityLevel > 2:
            for something,sometext in self.pickleVersionData.items():
                result += ('\n' if result else '') + ' '*indent + f"{something}: {sometext}"
        else:
            if 'aboutText' in self.pickleVersionData and self.pickleVersionData['aboutText']:
                result += ('\n' if result else '') + ' '*indent + f"About: {self.pickleVersionData['aboutText']}"
            if 'sourceURL' in self.pickleVersionData and self.pickleVersionData['sourceURL']:
                result += ('\n' if result else '') + ' '*indent + f"Source URL: {self.pickleVersionData['sourceURL']}"
            if 'licenceText' in self.pickleVersionData and self.pickleVersionData['licenceText']:
                result += ('\n' if result else '') + ' '*indent + f"Licence: {self.pickleVersionData['licenceText']}"
        if BibleOrgSysGlobals.verbosityLevel > 1:
            for fieldName in set1:
                fieldContents = self.getSetting( fieldName )
                if fieldContents:
                    result += ('\n' if result else '') + ' '*indent + f"{fieldName}: {fieldContents!r}"
        if BibleOrgSysGlobals.verbosityLevel > 2:
            if self.sourceFolder: result += ('\n' if result else '') + ' '*indent + f"Original source folder: {self.sourceFolder}"
            elif self.sourceFilepath: result += ('\n' if result else '') + ' '*indent + f"Original source: {self.sourceFilepath}"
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
        result += ('\n' if result else '') + ' '*indent + f"Number of{'' if self.loadedAllBooks else ' loaded'} books: {len(self.books)}{f' {self.getBookList()}' if 0<len(self.books)<5 else ''}"
        return result
    # end of PickledBible.__str__


    def preload( self ) -> None:
        """
        Loads the BibleInfo file if it can be found.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"preload() from {self.pickleSourceFolder}" )
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag:
            assert not self.preloadDone
            assert self.pickleIsZipped or self.pickleSourceFolder is not None
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "preload1", len(dir(self)), dir(self) )

        loadedCount = 0
        if self.pickleIsZipped:
            with zipfile.ZipFile( self.pickleFilepath ) as thisZip:
                with thisZip.open( INFO_FILENAME ) as pickleInputFile:
                    loadedCount = _loadObjectAttributes( pickleInputFile, self )
        else: # it's not zipped
            filepath = os.path.join( self.pickleSourceFolder, INFO_FILENAME )
            if os.path.exists( filepath ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading PickledBible info from pickle file {filepath}…" )
                with open( filepath, 'rb') as pickleInputFile:
                    loadedCount = _loadObjectAttributes( pickleInputFile, self )
            else: logging.critical( f"PickledBible: unable to find {INFO_FILENAME!r}" )

        if loadedCount:
            if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 2:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Loaded {loadedCount} PickledBible attributes" )

            for BBB in self.pickleVersionData['bookList']:
                if BBB in self.triedLoadingBook:
                    del self.triedLoadingBook[BBB] # So we can load them (again) from the pickle files

            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "preload2", len(dir(self)), dir(self) )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self )
            self.preloadDone = True
        else:
            logging.critical( "PickledBible.preload() failed!" )
    # end of PickledBible.preload


    def _loadBookEssentials( self, BBB:BookCode ) -> InternalBibleBook:
        """
        Load the requested book and return the new bookObject.

        This function is multiprocessing safe.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"PickledBible._loadBookEssentials( {BBB} )" )

        self.triedLoadingBook[BBB] = True

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
            dPrint( 'Info', DEBUGGING_THIS_MODULE, f"  PickledBible: Loading {BBB} from {self.name} from {self.pickleSourceFolder}…" )
        #if 0: # whole book object
            #if self.pickleIsZipped:
                #with zipfile.ZipFile( self.pickleFilepath ) as thisZip:
                    #with thisZip.open( BOOK_FILENAME.format( BBB ) ) as pickleInputFile:
                        #bookObject = pickle.load( pickleInputFile )
            #else: # not zipped
                #bookObject = BibleOrgSysGlobals.unpickleObject( BOOK_FILENAME.format( BBB ), self.pickleSourceFolder )
        #else: # with attribute names and values
        bookObject = InternalBibleBook( self, BBB )
        bookObject.objectNameString = 'Pickled Bible book object'
        bookObject.objectTypeString = 'PickledBibleBook'
        
        loadedCount = 0
        if getattr( self, 'isFastFormat', False ):
            bookFile = os.path.join( self.pickleSourceFolder, 'Books', f"{BBB}.bin" )
            if os.path.exists( bookFile ):
                bookObject.loadFast( bookFile )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {BBB} from fast binary blob" )
            else: logging.error( f"PickledBible: Fast binary blob for {BBB} not found at {bookFile}" )
        elif self.pickleIsZipped:
            with zipfile.ZipFile( self.pickleFilepath ) as thisZip:
                with thisZip.open( BOOK_FILENAME.format( BBB ) ) as pickleInputFile:
                    loadedCount = _loadObjectAttributes( pickleInputFile, bookObject )
        else: # not zipped
            with open( os.path.join( self.pickleSourceFolder, BOOK_FILENAME.format( BBB ) ), 'rb' ) as pickleInputFile:
                loadedCount = _loadObjectAttributes( pickleInputFile, bookObject )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {loadedCount} {BBB} PickledBible book attributes" )

        self.bookNeedsReloading[BBB] = False
        return bookObject
    # end of PickledBible._loadBookEssentials


    def loadBook( self, BBB:BookCode ) -> None:
        """
        Load the requested book into self.books if it's not already loaded.

        NOTE: You should ensure that preload() has been called first.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"PickledBible.loadBook( {BBB} )" )
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag:
            assert self.preloadDone

        if BBB not in self.bookNeedsReloading or not self.bookNeedsReloading[BBB]:
            if BBB in self.books:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                    dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} is already loaded -- returning" )
                return # Already loaded
            if BBB in self.triedLoadingBook:
                logging.warning( f"We had already tried loading Pickle {BBB} for {self.name}" )
                return # We've already attempted to load this book

        self.books[BBB] = self._loadBookEssentials( BBB )
    # end of PickledBible.loadBook


    def _loadBookMP( self, BBB:BookCode ) -> BibleBook|None:
        """
        Multiprocessing version!
        Load the requested book if it's not already loaded (but doesn't save it as that is not safe for multiprocessing)

        Returns the book info.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"loadBookMP( {BBB} )" )

        if BBB in self.books:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} is already loaded -- returning" )
            return self.books[BBB] # Already loaded
        #if BBB in self.triedLoadingBook:
            #logging.warning( f"We had already tried loading Pickle {BBB} for {self.name}" )
            #return # We've already attempted to load this book

        return self._loadBookEssentials( BBB )
    # end of PickledBible.loadBookMP


    def loadBooks( self ) -> None:
        """
        Load all the Bible books.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {self.getAName()} from {self.pickleSourceFolder}…" )

        if not self.preloadDone: self.preload()
        if not self.preloadDone: # still -- i.e., it failed
            logging.critical( "PickledBible.loadBooks() failed" )
            return

        if self.pickleVersionData['bookList']:
            if BibleOrgSysGlobals.maxProcesses > 1 and len( self.pickleVersionData['bookList'] ) > 2 \
            and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
                # Load all the books as quickly as possible
                #parameters = [BBB for BBB,filename in self.pickleVersionData['bookList']] # Can only pass a single parameter to map
                if BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Loading {len(self.pickleVersionData['bookList'])} {'Pickle'} books using {BibleOrgSysGlobals.maxProcesses} processes…" )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various books may be interspersed." )
                BibleOrgSysGlobals.alreadyMultiprocessing = True
                with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                    results = pool.map( self._loadBookMP, self.pickleVersionData['bookList'] ) # have the pool do our loads
                    assert len(results) == len(self.pickleVersionData['bookList'])
                    for bBook in results:
                        bBook.containerBibleObject = self # Because the pickling and unpickling messes this up
                        self.stashBook( bBook ) # Saves them in the correct order
                BibleOrgSysGlobals.alreadyMultiprocessing = False
            else: # Just single threaded
                # Load the books one by one -- assuming that they have regular Paratext style filenames
                for BBB in self.pickleVersionData['bookList']:
                    #if BibleOrgSysGlobals.verbosityLevel>1 or BibleOrgSysGlobals.debugFlag:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  PickledBible: Loading {BBB} from {self.name} from {self.sourceFolder}…" )
                    self.loadBook( BBB ) # also saves it
        else:
            logging.critical( "PickledBible: " + f"No books to load in folder '{self.sourceFolder}'!" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.getBookList() )
        self.doPostLoadProcessing()
    # end of PickledBible.loadBooks

    def load( self ) -> None:
        self.loadBooks()
# end of class PickledBible



def briefDemo() -> None:
    """
    Demonstrate reading and checking some Bible databases.
    """
    import random

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolders = (
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PickledBibleTest1/' ),
                    )
    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        for j,testFolder in enumerate( testFolders, start=1 ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nPickle Bible A{j} testfolder is: {testFolder}" )
            result1 = PickledBibleFileCheck( testFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Pickle Bible TestAa", result1 )
            result2 = PickledBibleFileCheck( testFolder, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Pickle Bible TestAb", result2 )
            result3 = PickledBibleFileCheck( testFolder, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Pickle Bible TestAc", result3 )
            if isinstance( result3, Bible ):
                if BibleOrgSysGlobals.strictCheckingFlag:
                    result3.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, result3.books['GEN']._processedLines[0:40] )
                    pBibleErrors = result3.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    result3.pickle()
                    ##result3.toDrupalBible()
                    result3.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )


    resourcesFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_DOWNLOADED_RESOURCES_FOLDERPATH
    if 1: # demo the file checking code with zip files
        for j,testAbbreviation in enumerate( ('ASV', 'RV', 'WEB' ) ):
            testFilepath = os.path.join( resourcesFolder, testAbbreviation+ZIPPED_PICKLE_FILENAME_END )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nPickle Bible B{j+1} testFilepath is: {testFilepath}" )
            result1 = PickledBibleFileCheck( testFilepath )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Pickle Bible TestBa", result1 )
            result2 = PickledBibleFileCheck( testFilepath, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Pickle Bible TestBb", result2 )
            result3 = PickledBibleFileCheck( testFilepath, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Pickle Bible TestBc", result3 )
            if isinstance( result3, Bible ):
                if BibleOrgSysGlobals.strictCheckingFlag:
                    result3.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, result3.books['GEN']._processedLines[0:40] )
                    pBibleErrors = result3.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    result3.pickle()
                    ##result3.toDrupalBible()
                    result3.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
            break

    if 1: # Load and process some of our test versions
        name, encoding, testFolder = random.choice( (
                        ("Test1", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PickledBibleTest1/') ),
                        ("Test2", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PickledBibleTest2/') ),
                        ("Test3", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PickledBibleTest3/') ),
                        ("Exported1", 'utf-8', BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PickledBible_Export/') ),
                        ("Exported2", 'utf-8', BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PickledBible_Reexport/') ),
                        ) )
        if os.access( testFolder, os.R_OK ) \
        and os.path.isfile( os.path.join( testFolder, 'BibleInfo.pickle' ) ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nPickle Bible C/" )
            pBible = PickledBible( testFolder )
            pBible.load()
            if BibleOrgSysGlobals.verbosityLevel > 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen assumed book name:", repr( pBible.getAssumedBookName( 'GEN' ) ) )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen long TOC book name:", repr( pBible.getLongTOCName( 'GEN' ) ) )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen short TOC book name:", repr( pBible.getShortTOCName( 'GEN' ) ) )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen book abbreviation:", repr( pBible.getBooknameAbbreviation( 'GEN' ) ) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, pBible )
            if BibleOrgSysGlobals.strictCheckingFlag:
                pBible.check()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, pBible.books['GEN']._processedLines[0:40] )
                pBibleErrors = pBible.getCheckResults()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
            if BibleOrgSysGlobals.commandLineArguments.export:
                pBible.pickle()
                ##pBible.toDrupalBible()
                pBible.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                newObj = BibleOrgSysGlobals.unpickleObject( BibleOrgSysGlobals.makeSafeFilename(name) + '.pickle', os.path.join( "BOSOutputFiles/", "BOS_Bible_Object_Pickle/" ) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "newObj is", newObj )
            if 1:
                from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey
                from bible_organisational_system import InternalBibleEntry
                for BBB,C,V in ( ('MAT','1','1'),('MAT','1','2'),('MAT','1','3'),('MAT','1','4'),('MAT','1','5'),('MAT','1','6'),('MAT','1','7'),('MAT','1','8') ):
                    svk = SimpleVerseKey( BBB, C, V )
                    shortText = svk.getShortText()
                    verseDataList = pBible.getVerseDataList( svk )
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
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n' + f"Sorry, test folder {testFolder!r} is not readable on this computer." )


    if 1: # Load a zipped version
        pFilepath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PickledBible_Export/', 'MBTV'+ZIPPED_PICKLE_FILENAME_END )
        if os.access( pFilepath, os.R_OK ):
            pBible = PickledBible( pFilepath )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "D1:", pBible )
            pBible.load()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "D2:", pBible )
            assert pBible.pickleIsZipped # That's what we were supposedly testing
        else:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n' + f"Sorry, test file {pFilepath!r} is not readable on this computer." )


    if 1: # demo the file checking code with zip files
        testResourcesFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Test_DistributableResources/' )
        j = 1
        for testFolder in ( resourcesFolder, testResourcesFolder ):
            if os.path.exists( testFolder ):
                for something in sorted( os.listdir( testFolder ) ):
                    somepath = os.path.join( testFolder, something )
                    if not something.endswith( ZIPPED_PICKLE_FILENAME_END ):
                        # Could be a DBL.zip file or something
                        (logging.warning if something.endswith(DBL_FILENAME_END) else logging.error)( "PickledBible: "+f"Skipping non-BOS-pickle file: {somepath}" )
                        continue
                    abbrev = something.split('.',1)[0]
                    pBible = PickledBible( somepath )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nE{j}a: {abbrev}", pBible )
                    pBible.load()
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"E{j}b: {abbrev}", pBible )
                    assert pBible.pickleIsZipped # That's what we were supposedly testing
                    j += 1
                    break
                break
            else:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n' + f"Sorry, test folder {testFolder!r} is not readable on this computer." )


    if 1: # demo the file checking code with zip files
        testResourcesFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Test_PrivateResources/' )
        j = 1
        for testFolder in ( resourcesFolder, testResourcesFolder ):
            if os.path.exists( testFolder ):
                for something in sorted( os.listdir( testFolder ) ):
                    somepath = os.path.join( testFolder, something )
                    if not something.endswith( ZIPPED_PICKLE_FILENAME_END ):
                        # Could be a DBL.zip file or something
                        (logging.warning if something.endswith(DBL_FILENAME_END) else logging.error)( "PickledBible: "+f"Skipping non-BOS-pickle file: {somepath}" )
                        continue
                    abbrev = something.split('.',1)[0]
                    pBible = PickledBible( somepath )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nF{j}a: {abbrev}", pBible )
                    pBible.load()
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"F{j}b: {abbrev}", pBible )
                    assert pBible.pickleIsZipped # That's what we were supposedly testing
                    j += 1
                    break
                break
            else:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n' + f"Sorry, test folder {testFolder!r} is not readable on this computer." )


    if 1: # Test other functions
        for j,testAbbreviation in enumerate( ('ASV', 'RV', 'WEB' ) ):
            testFilepath = os.path.join( resourcesFolder, testAbbreviation+ZIPPED_PICKLE_FILENAME_END )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nPickle Bible G{j+1} testFilepath is: {testFilepath}" )
            if os.path.isfile( testFilepath ):
                if BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  getZippedPickledBibleDetails()", getZippedPickledBibleDetails( testFilepath ) )
            else:
                logging.error( f"testFilepath '{testFilepath}' is not available on this computer!" )
                continue
            break
        pbdDictList = getZippedPickledBiblesDetails( resourcesFolder )
        if BibleOrgSysGlobals.verbosityLevel > 2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nH1: getZippedPickledBiblesDetails()", len(pbdDictList), pbdDictList )
        else:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nH2: getZippedPickledBiblesDetails()", len(pbdDictList) )
        if pbdDictList and BibleOrgSysGlobals.verbosityLevel > 0:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nH3: getZippedPickledBiblesDetails()", len(pbdDictList[0]), pbdDictList[0] )
        pbdExtendedDictList = getZippedPickledBiblesDetails( resourcesFolder, extended=True )
        if BibleOrgSysGlobals.verbosityLevel > 2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nI1: getZippedPickledBiblesDetails( extended )", len(pbdExtendedDictList), pbdExtendedDictList )
        else:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nI2: getZippedPickledBiblesDetails( extended )", len(pbdExtendedDictList) )
        if pbdExtendedDictList and BibleOrgSysGlobals.verbosityLevel > 0:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nI3: getZippedPickledBiblesDetails( extended )", len(pbdExtendedDictList[0]), pbdExtendedDictList[0] )
            #for a,v in pbdExtendedDictList[0].items(): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {a}={v}" )
#end of PickledBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolders = (
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PickledBibleTest1/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PickledBibleTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PickledBibleTest3/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX7Test/' ),
                    BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PickledBible_Export/' ),
                    BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PickledBible_Reexport/' ),
                    'MadeUpFakeFolder/',
                    )
    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        for j,testFolder in enumerate( testFolders, start=1 ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nPickle Bible A{j} testfolder is: {testFolder}" )
            result1 = PickledBibleFileCheck( testFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Pickle Bible TestAa", result1 )
            result2 = PickledBibleFileCheck( testFolder, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Pickle Bible TestAb", result2 )
            result3 = PickledBibleFileCheck( testFolder, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Pickle Bible TestAc", result3 )
            if isinstance( result3, Bible ):
                if BibleOrgSysGlobals.strictCheckingFlag:
                    result3.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, result3.books['GEN']._processedLines[0:40] )
                    pBibleErrors = result3.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    result3.pickle()
                    ##result3.toDrupalBible()
                    result3.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )


    resourcesFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_DOWNLOADED_RESOURCES_FOLDERPATH
    if 1: # demo the file checking code with zip files
        for j,testAbbreviation in enumerate( ('ASV', 'RV', 'WEB' ) ):
            testFilepath = os.path.join( resourcesFolder, testAbbreviation+ZIPPED_PICKLE_FILENAME_END )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nPickle Bible B{j+1} testFilepath is: {testFilepath}" )
            result1 = PickledBibleFileCheck( testFilepath )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Pickle Bible TestBa", result1 )
            result2 = PickledBibleFileCheck( testFilepath, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Pickle Bible TestBb", result2 )
            result3 = PickledBibleFileCheck( testFilepath, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Pickle Bible TestBc", result3 )
            if isinstance( result3, Bible ):
                if BibleOrgSysGlobals.strictCheckingFlag:
                    result3.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, result3.books['GEN']._processedLines[0:40] )
                    pBibleErrors = result3.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    result3.pickle()
                    ##result3.toDrupalBible()
                    result3.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )

    if 1: # Load and process some of our test versions
        for j,(name, encoding, testFolder) in enumerate( (
                        ("Test1", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PickledBibleTest1/') ),
                        ("Test2", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PickledBibleTest2/') ),
                        ("Test3", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PickledBibleTest3/') ),
                        ("Exported1", 'utf-8', BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PickledBible_Export/') ),
                        ("Exported2", 'utf-8', BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PickledBible_Reexport/') ),
                        ) ):
            if os.access( testFolder, os.R_OK ) \
            and os.path.isfile( os.path.join( testFolder, 'BibleInfo.pickle' ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nPickle Bible C{j+1}/" )
                pBible = PickledBible( testFolder )
                pBible.load()
                if BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen assumed book name:", repr( pBible.getAssumedBookName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen long TOC book name:", repr( pBible.getLongTOCName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen short TOC book name:", repr( pBible.getShortTOCName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen book abbreviation:", repr( pBible.getBooknameAbbreviation( 'GEN' ) ) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, pBible )
                if BibleOrgSysGlobals.strictCheckingFlag:
                    pBible.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, pBible.books['GEN']._processedLines[0:40] )
                    pBibleErrors = pBible.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    pBible.pickle( name )
                    ##pBible.toDrupalBible()
                    pBible.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                    # newObj = BibleOrgSysGlobals.unpickleObject( BibleOrgSysGlobals.makeSafeFilename(name) + '.pickle', os.path.join( "BOSOutputFiles/", "BOS_Bible_Object_Pickle/" ) )
                    newObj = BibleOrgSysGlobals.unpickleObject( BibleOrgSysGlobals.makeSafeFilename(name) + '.pickle', BibleOrgSysGlobals.DEFAULT_WRITEABLE_CACHE_FOLDERPATH )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "newObj is", newObj )
                if 1:
                    from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey
                    from bible_organisational_system import InternalBibleEntry
                    for BBB,C,V in ( ('MAT','1','1'),('MAT','1','2'),('MAT','1','3'),('MAT','1','4'),('MAT','1','5'),('MAT','1','6'),('MAT','1','7'),('MAT','1','8') ):
                        svk = SimpleVerseKey( BBB, C, V )
                        shortText = svk.getShortText()
                        verseDataList = pBible.getVerseDataList( svk )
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
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n' + f"Sorry, test folder {testFolder!r} is not readable on this computer." )


    if 1: # Load a zipped version
        pFilepath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PickledBible_Export/', 'MBTV'+ZIPPED_PICKLE_FILENAME_END )
        if os.access( pFilepath, os.R_OK ):
            pBible = PickledBible( pFilepath )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "D1:", pBible )
            pBible.load()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "D2:", pBible )
            assert pBible.pickleIsZipped # That's what we were supposedly testing
        else:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n' + f"Sorry, test file {pFilepath!r} is not readable on this computer." )


    if 1: # demo the file checking code with zip files
        testResourcesFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Test_DistributableResources/' )
        j = 1
        for testFolder in ( resourcesFolder, testResourcesFolder ):
            if os.path.exists( testFolder ):
                for something in sorted( os.listdir( testFolder ) ):
                    somepath = os.path.join( testFolder, something )
                    if not something.endswith( ZIPPED_PICKLE_FILENAME_END ):
                        # Could be a DBL.zip file or something
                        (logging.warning if something.endswith(DBL_FILENAME_END) else logging.error)( "PickledBible: "+f"Skipping non-BOS-pickle file: {somepath}" )
                        continue
                    abbrev = something.split('.',1)[0]
                    pBible = PickledBible( somepath )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nE{j}a: {abbrev}", pBible )
                    pBible.load()
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"E{j}b: {abbrev}", pBible )
                    assert pBible.pickleIsZipped # That's what we were supposedly testing
                    j += 1
            else:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n' + f"Sorry, test folder {testFolder!r} is not readable on this computer." )


    if 1: # demo the file checking code with zip files
        testResourcesFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Test_PrivateResources/' )
        j = 1
        for testFolder in ( resourcesFolder, testResourcesFolder ):
            if os.path.exists( testFolder ):
                for something in sorted( os.listdir( testFolder ) ):
                    somepath = os.path.join( testFolder, something )
                    if not something.endswith( ZIPPED_PICKLE_FILENAME_END ):
                        # Could be a DBL.zip file or something
                        (logging.warning if something.endswith(DBL_FILENAME_END) else logging.error)( "PickledBible: "+f"Skipping non-BOS-pickle file: {somepath}" )
                        continue
                    abbrev = something.split('.',1)[0]
                    pBible = PickledBible( somepath )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nF{j}a: {abbrev}", pBible )
                    pBible.load()
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"F{j}b: {abbrev}", pBible )
                    assert pBible.pickleIsZipped # That's what we were supposedly testing
                    j += 1
            else:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n' + f"Sorry, test folder {testFolder!r} is not readable on this computer." )


    if 1: # Test other functions
        for j,testAbbreviation in enumerate( ('ASV', 'RV', 'WEB' ) ):
            testFilepath = os.path.join( resourcesFolder, testAbbreviation+ZIPPED_PICKLE_FILENAME_END )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nPickle Bible G{j+1} testFilepath is: {testFilepath}" )
            if os.path.isfile( testFilepath ):
                if BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  getZippedPickledBibleDetails()", getZippedPickledBibleDetails( testFilepath ) )
            else:
                logging.error( f"testFilepath '{testFilepath}' is not available on this computer!" )
                continue
        pbdDictList = getZippedPickledBiblesDetails( resourcesFolder )
        if BibleOrgSysGlobals.verbosityLevel > 2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nH1: getZippedPickledBiblesDetails()", len(pbdDictList), pbdDictList )
        else:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nH2: getZippedPickledBiblesDetails()", len(pbdDictList) )
        if pbdDictList and BibleOrgSysGlobals.verbosityLevel > 0:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nH3: getZippedPickledBiblesDetails()", len(pbdDictList[0]), pbdDictList[0] )
        pbdExtendedDictList = getZippedPickledBiblesDetails( resourcesFolder, extended=True )
        if BibleOrgSysGlobals.verbosityLevel > 2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nI1: getZippedPickledBiblesDetails( extended )", len(pbdExtendedDictList), pbdExtendedDictList )
        else:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nI2: getZippedPickledBiblesDetails( extended )", len(pbdExtendedDictList) )
        if pbdExtendedDictList and BibleOrgSysGlobals.verbosityLevel > 0:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nI3: getZippedPickledBiblesDetails( extended )", len(pbdExtendedDictList[0]), pbdExtendedDictList[0] )
            #for a,v in pbdExtendedDictList[0].items(): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {a}={v}" )
# end of PickledBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( SHORT_PROGRAM_NAME, PROGRAM_VERSION )
# end of PickledBible.py
