#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# BibleVersificationSystems.py
#
# Module handling BibleVersificationSystems
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module to load, use, determine, and compare various Bible versification systems.
    Note that this doesn't just find the maximum verse number in each chapter --
        it also checks for combined, omitted, and reordered verses.

Reference mapping uses the bundled Copenhagen data through BOSReference.
    Coverage is partial: unsupported and ambiguous results are explicit.
    See Documentation/VersificationMappingAPI.md for the conversion contract.

BibleVersificationSystems class:
    __init__( self ) # We can't give this parameters because of the singleton
    loadData( self, XMLFolder=None )
    __str__( self )
    __len__( self )
    __contains__( self, systemName )
    getAvailableVersificationSystemNames( self )
    isValidVersificationSystemName( self, systemName )
    getVersificationSystem( self, systemName )
    compareVersificationSystems( self, system1Name, system2Name=None )
    checkVersificationSystem( self, thisSystemName, versificationSchemeToCheck, extraVerseInfoToCheck=None )

BibleVersificationSystem class:
    __init__( self, systemName )
    __str__( self )
    __len__( self )
    __contains__( self, BBB ) -> bool
    __iter__( self, BBB ) -> str
    numAvailableBooks( self )
    getVersificationSystemName( self )
    getNumChapters( self, BBB )
    isSingleChapterBook( self, BBB )
    getNumVerses( self, BBB:str, C )
    getNumVersesList( self, BBB )
    getTotalNumVerses( self, BBB )
    getOmittedVerseList( self, BBB:str, fullRefs=False )
    isOmittedVerse( self, referenceTuple )
    getAuxiliaryVerseList( self, listName )
    isValidBCVRef( self, referenceTuple, referenceString=None, extended=False )
    expandCVRange( self, startRef, endRef, referenceString=None, bookOrderSystem=None )
    convertToReferenceVersification( self, BBB:str, C, V, S=None )
    convertFromReferenceVersification( self, refBBB, refC, refV, refS=None )
    convertToVersification( self, targetSystem, BBB, C, V, S=None, *, detailed=False )
    convertReferencesToVersification( self, targetSystem, references )
    convertRangeToVersification( self, targetSystem, startRef, endRef )
    getMappingCapabilities( self )


CHANGELOG:
    2024-09-20 Made BibleVersificationSystem iterable
    2025-08-29 Major change to use Copenhagen JSON versification files
    2026-10-12 Added reference mappings and explicit conversion results
"""
import os
import logging
import json

#from BibleOrgSys.Misc.singleton import singleton
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
import bos_books_codes_py
from BibleOrgSys.Reference.BibleVersificationMappings import (
    get_default_mapping_engine, UnknownVersificationSystemError,
)
from BibleOrgSys.Reference.BookCode import BookCode, internBookCodes
from typing import Self


LAST_MODIFIED_DATE = '2026-12-18' # by Claude
SHORT_PROGRAM_NAME = "BibleVersificationSystems"
PROGRAM_NAME = "Bible Versification Systems handler"
PROGRAM_VERSION = '0.72'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False



#@singleton # Can only ever have one instance (but doesn't work for multiprocessing)
class BibleVersificationSystems:
    """
    Class for handling BibleVersificationSystems.

    This class doesn't deal at all with XML, only with Python dictionaries, etc.

    Note: BBB is used in this class to represent the three-character referenceAbbreviation.
    """

    def __init__( self ) -> None: # We can't give this parameters because of the singleton
        """
        Constructor:
        """
        self.__DataDict = None # We'll import into this in loadData
    # end of BibleVersificationSystems.__init__


    def loadData( self, XMLFolder=None ) -> Self:
        """
        Loads the XML data file and imports it to dictionary format (if not done already).
        """
        if not self.__DataDict: # Don't do this unnecessarily
            if XMLFolder is None:
                if 0: # New system
                    # Load our JSON versification files
                    for someFilepath in BibleOrgSysGlobals.BOS_DATAFILES_FOLDERPATH.joinpath( 'VersificationSystems/' ).iterdir():
                        if someFilepath.suffix == '.json':
                            filenameBits  = someFilepath.stem.split( '_' )
                            if filenameBits[0] == 'BibleVersificationSystem':
                                versificationName = filenameBits[1]
                                print( f"Loading {versificationName=}…")
                                with open( someFilepath, 'rt', encoding='utf-8' ) as JsonFile:
                                    versificationData = json.load( JsonFile )
                                    # print( f"{versificationName} {versificationData=}" )
                                if self.__DataDict is None: self.__DataDict = {}
                                self.__DataDict[versificationName] = versificationData

                if not self.__DataDict:
                    # See if we can load from the pickle file (faster than loading from the XML)
                    standardXMLFileOrFilepath = BibleOrgSysGlobals.BOS_DATAFILES_FOLDERPATH.joinpath( 'BibleVersificationSystems.xml' )
                    standardPickleFilepath = BibleOrgSysGlobals.BOS_DERIVED_DATAFILES_FOLDERPATH.joinpath( 'BibleVersificationSystems_Tables.pickle' )
                    try:
                        pickleIsNewer = os.stat(standardPickleFilepath).st_mtime > os.stat(standardXMLFileOrFilepath).st_mtime \
                                    and os.stat(standardPickleFilepath).st_ctime > os.stat(standardXMLFileOrFilepath).st_ctime
                    except FileNotFoundError as e:
                        pickleIsNewer = 'xml' in str(e) # Couldn't find xml file -- these aren't included in PyPI package
                    # if os.access( standardPickleFilepath, os.R_OK ) \
                    # and os.stat(standardPickleFilepath).st_mtime > os.stat(standardXMLFileOrFilepath).st_mtime \
                    # and os.stat(standardPickleFilepath).st_ctime > os.stat(standardXMLFileOrFilepath).st_ctime: # There's a newer pickle file
                    if pickleIsNewer:
                        import pickle
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading pickle file {standardPickleFilepath}…" )
                        with open( standardPickleFilepath, 'rb') as pickleFile:
                            self.__DataDict = internBookCodes( pickle.load( pickleFile ) ) # The protocol version used is detected automatically, so we do not have to specify it
                        self.__addMappingSystems()
                        return self # So this command can be chained after the object creation
                    elif DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BibleVersificationSystems pickle file can't be loaded!" )
                    standardJsonFilepath = BibleOrgSysGlobals.BOS_DERIVED_DATAFILES_FOLDERPATH.joinpath( 'BibleVersificationSystems_Tables.json' )
                    if os.access( standardJsonFilepath, os.R_OK ) \
                    and (not standardXMLFileOrFilepath.exists() or (
                        os.stat(standardJsonFilepath).st_mtime > os.stat(standardXMLFileOrFilepath).st_mtime
                        and os.stat(standardJsonFilepath).st_ctime > os.stat(standardXMLFileOrFilepath).st_ctime)):
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading json file {standardJsonFilepath}…" )
                        with open( standardJsonFilepath, 'rb') as JsonFile:
                            self.__DataDict = internBookCodes( json.load( JsonFile ) )
                        self.__addMappingSystems()
                        # # NOTE: We have to convert str referenceNumber keys back to ints
                        # self.__DataDict['referenceNumberDict'] = { int(key):value \
                        #             for key,value in self.__DataDict['referenceNumberDict'].items() }
                        return self # So this command can be chained after the object creation
                    elif DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BibleVersificationSystems JSON file can't be loaded!" )

                if not self.__DataDict: # We have to load the XML (much slower)
                    from BibleOrgSys.Reference.Converters.BibleVersificationSystemsConverter import BibleVersificationSystemsConverter
                    if XMLFolder is not None:
                        logging.warning( f"Bible versification systems are already loaded -- your given filepath of {XMLFolder!r} was ignored" )
                    bvsc = BibleVersificationSystemsConverter()
                    bvsc.loadSystems( XMLFolder )
                    # Copy it, because the converter is a singleton and we add the mapping systems to our copy below
                    self.__DataDict = dict( bvsc.importDataToPython() ) # Get the various dictionaries organised for quick lookup
            else:
                from BibleOrgSys.Reference.Converters.BibleVersificationSystemsConverter import BibleVersificationSystemsConverter
                self.__DataDict = dict( BibleVersificationSystemsConverter().loadSystems(XMLFolder).importDataToPython() ) # Copy it (see above)
            self.__addMappingSystems()
        return self # So this command can be chained after the object creation
        #     # See if we can load from the pickle file (faster than loading from the XML)
        #     picklesGood = False
        #     standardPickleFilepath = BibleOrgSysGlobals.BOS_DERIVED_DATAFILES_FOLDERPATH.joinpath( "BibleVersificationSystems_Tables.pickle" )
        #     if XMLFolder is None and os.access( standardPickleFilepath, os.R_OK ):
        #         standardXMLFolder = BibleOrgSysGlobals.BOS_DATAFILES_FOLDERPATH.joinpath( 'BookOrders/' )
        #         pickle8, pickle9 = os.stat(standardPickleFilepath)[8:10]
        #         picklesGood = True
        #         for filename in os.listdir( standardXMLFolder ):
        #             filepart, extension = os.path.splitext( filename )
        #             XMLFileOrFilepath = os.path.join( standardXMLFolder, filename )
        #             if extension.upper() == '.XML' and filepart.upper().startswith("BIBLEVERSIFICATIONSYSTEM_"):
        #                 if pickle8 <= os.stat( XMLFileOrFilepath ).st_mtime \
        #                 or pickle9 <= os.stat( XMLFileOrFilepath ).st_ctime: # The pickle file is older
        #                     picklesGood = False; break
        #     if picklesGood:
        #         import pickle
        #         vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading pickle file {standardPickleFilepath}…" )
        #         with open( standardPickleFilepath, 'rb') as pickleFile:
        #             self.__DataDict = pickle.load( pickleFile ) # The protocol version used is detected automatically, so we do not have to specify it
        #     else: # We have to load the XML (much slower)
        #         from BibleOrgSys.Reference.Converters.BibleVersificationSystemsConverter import BibleVersificationSystemsConverter
        #         if XMLFolder is not None: logging.warning( f"Bible versification systems are already loaded -- your given folder of {XMLFolder!r} was ignored" )
        #         bvsc = BibleVersificationSystemsConverter()
        #         bvsc.loadSystems( XMLFolder ) # Load the XML (if not done already)
        #         self.__DataDict = bvsc.importDataToPython() # Get the various dictionaries organised for quick lookup
        # return self
    # end of BibleVersificationSystems.loadData


    def __str__( self ) -> str:
        """
        This method returns the string representation of the Bible versification systems object.
        Will return more information if the verbosity setting is higher.

        @return: the name of a Bible object formatted as a string
        @rtype: string
        """
        result = "BibleVersificationSystems object"
        result += ('\n' if result else '') + "  " + f"Number of systems = {len(self.__DataDict):,}"
        if BibleOrgSysGlobals.verbosityLevel > 2:
            for systemName in self.__DataDict:
                CVData, OVData, CombVData, ReordVData = self.__DataDict[systemName]['CV'], self.__DataDict[systemName]['omitted'], self.__DataDict[systemName]['combined'], self.__DataDict[systemName]['reordered']
                # No longer true: assert len(CVData) == len(OVData) == len(CombVData) == len(ReordVData)
                if BibleOrgSysGlobals.verbosityLevel > 3:
                    numChapters = 0
                    for BBB,bookData in CVData.items():
                        numChapters += int( bookData['numChapters'] )
                    result += ('\n' if result else '') + "    " + f"{systemName} (data for {len(CVData)} books): chapter/verse data for {numChapters} total chapters"
                    numOV = 0
                    for BBB,bookData in OVData.items():
                        numOV += len(bookData)
                    if numOV: result += ('\n' if result else '') + "      " + f"{numOV} omitted verse data segments"
                    numCmV = 0
                    for BBB,bookData in CombVData.items():
                        numCmV += len(bookData)
                    if numCmV: result += ('\n' if result else '') + "      " + f"{numCmV} combined verse data segments"
                    numRV = 0
                    for BBB,bookData in ReordVData.items():
                        numRV += len(bookData)
                    if numRV: result += ('\n' if result else '') + "      " + f"{numRV} reordered verse data segments"
                else: # not that verbose
                    result += ('\n' if result else '') + "    " + f"{systemName} (data for {len(CVData)} books)"
        return result
    # end of BibleVersificationSystems.__str__


    def __len__( self ) -> int:
        """ Returns the number of systems loaded. """
        return len( self.__DataDict )
    # end of BibleVersificationSystems.__len__


    def __contains__( self, systemName ) -> bool:
        """ Returns True/False if the systemName is in this system. """
        return systemName in self.__DataDict
    # end of BibleVersificationSystems.__contains__


    def getAvailableVersificationSystemNames( self ) -> list:
        """ Returns a list of available system name strings. """
        return [systemName for systemName in self.__DataDict]
    # end of BibleVersificationSystems.getAvailableVersificationSystemNames


    def isValidVersificationSystemName( self, systemName ) -> bool:
        """ Returns True or False. """
        return systemName in self.__DataDict
    # end of BibleVersificationSystems.isValidVersificationSystemName


    def getVersificationSystem( self, systemName ):
        """ Returns the dictionary for the requested system. """
        if systemName in self.__DataDict:
            return self.__DataDict[systemName]
        # else
        logging.error( f"No {systemName!r} system in Bible Versification Systems" )
        if BibleOrgSysGlobals.verbosityLevel > 2: logging.error( f"Available systems are {self.getAvailableVersificationSystemNames()}" )
    # end of BibleVersificationSystems.getVersificationSystem


    def __addMappingSystems(self) -> None:
        """Keep historical count systems and exact upstream names independently available."""
        engine = get_default_mapping_engine()
        for name in engine.get_system_names():
            self.__DataDict[name] = engine.get_legacy_tables(name)


    def compareVersificationSystems( self, system1Name, system2Name=None ) -> None:
        """ Compares a given versification system against one, some, or all versification systems.
            system2Name can be a string or a list of strings.
        Prints the output of the comparison(s).
        """
        assert system1Name in self.__DataDict
        if system2Name is None: compareList = self.getAvailableVersificationSystemNames()
        elif isinstance( system2Name, list ):
            for name in system2Name:
                assert name != system1Name
                assert name in self.__DataDict
            compareList = system2Name
        elif isinstance( system2Name, str ):
            assert system2Name != system1Name
            assert system2Name in self.__DataDict
            compareList = [system2Name]
        else: raise Exception( "compareVersificationSystems parameter error" )

        displayCount = 3
        if BibleOrgSysGlobals.verbosityLevel > 2: displayCount = 10
        if BibleOrgSysGlobals.verbosityLevel > 3: displayCount = 0 # infinite

        numComparesDone, numExactMatches, numCloseMatches, result = 0, 0, 0, ''
        for compareSystemName in compareList:
            if compareSystemName == system1Name: continue # Don't check against yourself
            if BibleOrgSysGlobals.verbosityLevel > 2 or len(compareList)>1:
                result += ('\n' if result else '') + "  " + f"Comparing {system1Name} against {compareSystemName}…"
            CVData1, OVData1, CoVData1, RVData1 = self.__DataDict[system1Name]['CV'], self.__DataDict[system1Name]['omitted'], self.__DataDict[system1Name]['combined'], self.__DataDict[system1Name]['reordered']
            CVData2, OVData2, CoVData2, RVData2 = self.__DataDict[compareSystemName]['CV'], self.__DataDict[compareSystemName]['omitted'], self.__DataDict[compareSystemName]['combined'], self.__DataDict[compareSystemName]['reordered']
            haveMajorDifferences, haveMinorDifferences, uncheckedBooks = False, False, []
            CVErrorCount, booksWithMajorDifferences, booksWithOnlyMinorDifferences, booksMatchExactly = 0, 0, 0, 0
            numBooks1 = len( CVData1 ); numBooks2 = len( CVData2 )
            if numBooks1 != numBooks2: result += ('\n' if result else '') + "    " + f"{system1Name} has information for {numBooks1} books; {compareSystemName} has information for {numBooks2} books"
            elif BibleOrgSysGlobals.verbosityLevel>1: result += ('\n' if result else '') + "    " + f"Both systems have information for {numBooks1} books"
            if OVData1 and not OVData2: result += ('\n' if result else '') + "      " + f"Only {system1Name} has omitted verse information"
            if not OVData1 and OVData2: result += ('\n' if result else '') + "      " + f"{system1Name} has no omitted verse information (but {compareSystemName} does)"
            if CoVData1 and not CoVData2: result += ('\n' if result else '') + "      " + f"Only {system1Name} has combined verse information"
            if not CoVData1 and CoVData2: result += ('\n' if result else '') + "      " + f"{system1Name} has no combined verse information (but {compareSystemName} does)"
            if RVData1 and not RVData2: result += ('\n' if result else '') + "      " + f"Only {system1Name} has reordered verse information"
            if not RVData1 and RVData2: result += ('\n' if result else '') + "      " + f"{system1Name} has no reordered verse information (but {compareSystemName} does)"
            for BBB,thisCVData1 in CVData1.items():
                if BBB in CVData2:
                    bookHasMajorDifferences, bookHasMinorDifferences = False, False
                    # Compare main CV info
                    thisCVData2 = CVData2[BBB]
                    numChapters1 = thisCVData1['numChapters']; numChapters2 = thisCVData2['numChapters']
                    if numChapters1 != numChapters2:
                        result += ('\n' if result else '') + "      " + f"{system1Name} {BBB} has information for {numChapters1} chapters; {compareSystemName} {BBB} has information for {numChapters2} chapters"
                        haveMajorDifferences, bookHasMajorDifferences = True, True
                    else:
                        for C in thisCVData1:
                            if C in thisCVData2 and C!='numChapters':
                                V1 = thisCVData1[C]; V2 = thisCVData2[C]
                                if V1 != V2:
                                    if CVErrorCount<displayCount or displayCount==0:
                                        result += ('\n' if result else '') + "        " + f"{system1Name} {BBB} {C} has {V1} verses; {compareSystemName} {BBB} {C} has {V2} verses"
                                    elif CVErrorCount==displayCount:
                                        result += '\n' + "          " + "…" + '  ' + "(Increase verbosity to see more differences)"
                                    haveMajorDifferences, bookHasMajorDifferences = True, True
                                    CVErrorCount += 1
                    if OVData1 and OVData2: # Compare omitted verses
                        if BBB in OVData1 and BBB in OVData2:
                            thisOVData1 = OVData1[BBB]; thisOVData2 = OVData2[BBB]
                            for C,V in thisOVData1:
                                if (C,V) not in thisOVData2:
                                    result += ('\n' if result else '') + "        " + f"{system1Name}:{BBB} is omitted in {C} {V} but not in {compareSystemName} {BBB}"
                                    haveMinorDifferences, bookHasMinorDifferences = True, True
                            for C,V in thisOVData2:
                                if (C,V) not in thisOVData1:
                                    result += ('\n' if result else '') + "        " + f"{system1Name}:{BBB} is not omitted in {C} {V} but is in {compareSystemName} {BBB}"
                                    haveMinorDifferences, bookHasMinorDifferences = True, True
                        elif BBB in OVData1 and not BBB in OVData2:
                            result += ('\n' if result else '') + "      " + f"{system1Name} {BBB} has omitted verse information but there is none for {compareSystemName} {BBB}"
                            haveMinorDifferences, bookHasMinorDifferences = True, True
                        elif BBB not in OVData1 and BBB in OVData2:
                            result += ('\n' if result else '') + "      " + f"{system1Name} {BBB} has no omitted verse information but {compareSystemName} {BBB} does"
                            haveMinorDifferences, bookHasMinorDifferences = True, True
                        else: raise Exception( "OV programming error" )
                    if CoVData1 and CoVData2: # Compare combined verses
                        if BBB in CoVData1 and BBB in CoVData2:
                            thisCoVData1 = CoVData1[BBB]; thisCoVData2 = CoVData2[BBB]
                            for C,V in thisCoVData1:
                                if (C,V) not in thisCoVData2:
                                    result += ('\n' if result else '') + "        " + f"{system1Name}:{BBB} is combined in {C} {V} but not in {compareSystemName} {BBB}"
                                    haveMinorDifferences, bookHasMinorDifferences = True, True
                            for C,V in thisCoVData2:
                                if (C,V) not in thisCoVData1:
                                    result += ('\n' if result else '') + "        " + f"{system1Name}:{BBB} is not combined in {C} {V} but is in {compareSystemName} {BBB}"
                                    haveMinorDifferences, bookHasMinorDifferences = True, True
                        elif BBB in CoVData1 and not BBB in CoVData2:
                            result += ('\n' if result else '') + "      " + f"{system1Name} {BBB} has combined verse information but there is none for {compareSystemName} {BBB}"
                            haveMinorDifferences, bookHasMinorDifferences = True, True
                        elif BBB not in CoVData1 and BBB in CoVData2:
                            result += ('\n' if result else '') + "      " + f"{system1Name} {BBB} has no combined verse information but {compareSystemName} {BBB} does"
                            haveMinorDifferences, bookHasMinorDifferences = True, True
                        else: raise Exception( "OV programming error" )
                    if RVData1 and RVData2: # Compare reordered verses
                        if BBB in RVData1 and BBB in RVData2:
                            thisRVData1 = RVData1[BBB]; thisRVData2 = RVData2[BBB]
                            for C,V in thisRVData1:
                                if (C,V) not in thisRVData2:
                                    result += ('\n' if result else '') + "        " + f"{system1Name}:{BBB} is reordered in {C} {V} but not in {compareSystemName} {BBB}"
                                    haveMinorDifferences, bookHasMinorDifferences = True, True
                            for C,V in thisRVData2:
                                if (C,V) not in thisRVData1:
                                    result += ('\n' if result else '') + "        " + f"{system1Name}:{BBB} is not reordered in {C} {V} but is in {compareSystemName} {BBB}"
                                    haveMinorDifferences, bookHasMinorDifferences = True, True
                        elif BBB in RVData1 and not BBB in RVData2:
                            result += ('\n' if result else '') + "      " + f"{system1Name} {BBB} has reordered verse information but there is none for {compareSystemName} {BBB}"
                            haveMinorDifferences, bookHasMinorDifferences = True, True
                        elif BBB not in RVData1 and BBB in RVData2:
                            result += ('\n' if result else '') + "      " + f"{system1Name} {BBB} has no reordered verse information but {compareSystemName} {BBB} does"
                            haveMinorDifferences, bookHasMinorDifferences = True, True
                        else: raise Exception( "OV programming error" )
                    if bookHasMajorDifferences: booksWithMajorDifferences += 1
                    elif bookHasMinorDifferences: booksWithOnlyMinorDifferences += 1
                    else: booksMatchExactly += 1
                else: # this book isn't in the other versification scheme
                    uncheckedBooks.append( BBB )
                    haveMajorDifferences = True
            if uncheckedBooks: result += ('\n' if result else '') + "    " + f"The following books from {system1Name} were unable to be checked against {compareSystemName}: {uncheckedBooks}"
            if not haveMajorDifferences:
                numCloseMatches += 1
                if not haveMinorDifferences: numExactMatches += 1
            numComparesDone += 1
        if BibleOrgSysGlobals.verbosityLevel>1 or numExactMatches!=numComparesDone:
            if numComparesDone==1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n' + f"Compared {system1Name} against {system2Name} (with {numExactMatches} exact system matches, {numCloseMatches} close matches)" )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n' + f"Compared {system1Name} against {numComparesDone} other systems (with {numExactMatches} exact system matches, {numCloseMatches} close matches)" )
            if BibleOrgSysGlobals.verbosityLevel > 1 and (booksMatchExactly or booksWithOnlyMinorDifferences):
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"There were {booksMatchExactly} books that matched exactly, and another {booksWithOnlyMinorDifferences} with only minor differences. ({booksWithMajorDifferences} books checked that had major differences.)" )
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, result )
    # end of BibleVersificationSystems.compareVersificationSystems


    def checkVersificationSystem( self, thisSystemName, versificationSchemeToCheck, extraVerseInfoToCheck=None ) -> int:
        """
        Check the given versification scheme against all the loaded systems.
        Create a new versification file if it doesn't match any.
        Returns the number of matched systems (which can also be used as a True/False "matched" flag).
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"checkVersificationSystem( {thisSystemName}, … )")
        assert self.__DataDict
        assert versificationSchemeToCheck
        omittedVersesToCheck, combinedVersesToCheck, reorderedVersesToCheck = {}, {}, {}
        if extraVerseInfoToCheck is not None:
            if "omitted" in extraVerseInfoToCheck: omittedVersesToCheck = extraVerseInfoToCheck["omitted"]
            if "combined" in extraVerseInfoToCheck: combinedVersesToCheck = extraVerseInfoToCheck["combined"]
            if "reordered" in extraVerseInfoToCheck: reorderedVersesToCheck = extraVerseInfoToCheck["reordered"]
            if not omittedVersesToCheck and not combinedVersesToCheck and not reorderedVersesToCheck: # Then what was there???
                logging.error( f"No useful information found in extraVerseInfoToCheck parameter: {extraVerseInfoToCheck}" )

        matchedVersificationSystemCodes, badOVList, badCVList, badRVList = [], [], [], []
        systemMatchCount, systemMismatchCount, allErrors, errorSummary = 0, 0, '', ''
        for versificationSystemCode in self.__DataDict: # Step through the various reference schemes
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, system )
            bookMismatchCount = chapterMismatchCount = verseMismatchCount = omittedVerseMismatchCount = combinedVerseMismatchCount = reorderedVerseMismatchCount = 0
            theseErrors = ''
            CVData, OVData, CombVData, ReordVData = self.__DataDict[versificationSystemCode]['CV'], self.__DataDict[versificationSystemCode]['omitted'], self.__DataDict[versificationSystemCode]['combined'], self.__DataDict[versificationSystemCode]['reordered']

            # Check verses per chapter
            for BBB in versificationSchemeToCheck.keys():
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB )
                if BBB in CVData:
                    myContainer = versificationSchemeToCheck[BBB] if isinstance(versificationSchemeToCheck[BBB],list) else versificationSchemeToCheck[BBB].items() # Handles both lists and dictionaries
                    for chapterToCheck,numVersesToCheck in myContainer:
                        if not isinstance(chapterToCheck,str): raise Exception( "Chapter programming error" )
                        if not isinstance(numVersesToCheck,str): raise Exception( "Verse programming error" )
                        if chapterToCheck in CVData[BBB]: # That chapter number is in our scheme
                            if CVData[BBB][chapterToCheck] != numVersesToCheck:
                                theseErrors += ("\n" if theseErrors else "") + "    " + f"Doesn't match {versificationSystemCode!r} system at {BBB} chapter {chapterToCheck} ({numVersesToCheck} verses vs {CVData[BBB][chapterToCheck]})"
                                if bookMismatchCount==0 and chapterMismatchCount==0 and verseMismatchCount==0:
                                    rememberedBBB, rememberedChapter, rememberedVerses1, rememberedVerses2 = BBB, chapterToCheck, CVData[BBB][chapterToCheck], numVersesToCheck
                                verseMismatchCount += 1
                        else: # Our scheme doesn't have that chapter number
                            theseErrors += ("\n" if theseErrors else "") + "    " + f"Doesn't match {versificationSystemCode!r} system: no {BBB} chapter {chapterToCheck} ({numVersesToCheck} verses)"
                            chapterMismatchCount += 1
                else:
                    theseErrors += ("\n" if theseErrors else "") + "    " + f"Can't find {BBB} bookcode in {versificationSystemCode}"
                    bookMismatchCount += 1

            # Check omitted verses
            if OVData and not omittedVersesToCheck:
                badOVList.append( versificationSystemCode )
            else: # We either have omittedVersesToCheck or else neither
                for BBB in omittedVersesToCheck.keys():
                    if BBB in OVData:
                        if OVData[BBB] == omittedVersesToCheck[BBB]: continue # Perfect match for this book
                        for cv in omittedVersesToCheck[BBB]:
                            if cv not in OVData[BBB]:
                                theseErrors += ("\n" if theseErrors else "") + "   " + f"{cv[0]}:{cv[1]} not omitted in {versificationSystemCode} reference versification for {BBB}"
                                if omittedVerseMismatchCount == 0: # only do this the first time
                                    rememberedOmission = BBB, cv[0], cv[1], thisSystemName, versificationSystemCode
                                omittedVerseMismatchCount += 1
                        for cv in OVData[BBB]:
                            if cv not in omittedVersesToCheck[BBB]:
                                theseErrors += ("\n" if theseErrors else "") + "   " + f"{cv[0]}:{cv[1]} is omitted in {versificationSystemCode} reference versification for {BBB}"
                                if omittedVerseMismatchCount == 0: # only do this the first time
                                    rememberedOmission = BBB, cv[0], cv[1], versificationSystemCode, thisSystemName
                                omittedVerseMismatchCount += 1
                    else: # We don't match
                        theseErrors += ("\n" if theseErrors else "") + "    " + f"No omitted verses for {BBB} in {versificationSystemCode}"
                        if omittedVerseMismatchCount == 0: # only do this the first time
                            rememberedOmission = BBB, '*', '*', versificationSystemCode, thisSystemName
                        omittedVerseMismatchCount += len( omittedVersesToCheck[BBB] )

            # Check combined verses
            if CombVData and not combinedVersesToCheck:
                badCVList.append( versificationSystemCode )
            else:
                for BBB in combinedVersesToCheck.keys():
                    if BBB in CombVData:
                        if CombVData[BBB] == combinedVersesToCheck[BBB]: continue # Perfect match for this book
                        for cv in combinedVersesToCheck[BBB]:
                            if cv not in CombVData[BBB]:
                                theseErrors += ("\n" if theseErrors else "") + "   " + f"{cv[0]}:{cv[1]} not combined in {versificationSystemCode} reference versification for {BBB}"
                                if combinedVerseMismatchCount==0:
                                    rememberedCombination = BBB, cv[0], cv[1], thisSystemName, versificationSystemCode
                                combinedVerseMismatchCount += 1
                        for cv in CombVData[BBB]:
                            if cv not in combinedVersesToCheck[BBB]:
                                theseErrors += ("\n" if theseErrors else "") + "   " + f"{cv[0]}:{cv[1]} is combined in {versificationSystemCode} reference versification for {BBB}"
                                if combinedVerseMismatchCount==0:
                                    rememberedCombination = BBB, cv[0], cv[1], versificationSystemCode, thisSystemName
                                combinedVerseMismatchCount += 1
                    else: # We don't match
                        theseErrors += ("\n" if theseErrors else "") + "    " + f"No combined verses for {BBB} in {versificationSystemCode}"
                        combinedVerseMismatchCount += len( combinedVersesToCheck[BBB] )

            # Check reordered verses
            if ReordVData and not reorderedVersesToCheck:
                badRVList.append( versificationSystemCode )
            else:
                for BBB in reorderedVersesToCheck.keys():
                    if BBB in ReordVData:
                        if ReordVData[BBB] == reorderedVersesToCheck[BBB]: continue # Perfect match for this book
                        for cv in reorderedVersesToCheck[BBB]:
                            if cv not in ReordVData[BBB]:
                                theseErrors += ("\n" if theseErrors else "") + "   " + f"{cv[0]}:{cv[1]} not reordered in {versificationSystemCode} reference versification for {BBB}"
                                if reorderedVerseMismatchCount == 0:
                                    rememberedReordering = BBB, cv[0], cv[1], thisSystemName, versificationSystemCode
                                reorderedVerseMismatchCount += 1
                        for cv in ReordVData[BBB]:
                            if cv not in reorderedVersesToCheck[BBB]:
                                theseErrors += ("\n" if theseErrors else "") + "   " + f"{cv[0]}:{cv[1]} is reordered in {versificationSystemCode} reference versification for {BBB}"
                                if reorderedVerseMismatchCount == 0:
                                    rememberedReordering = BBB, cv[0], cv[1], versificationSystemCode, thisSystemName
                                reorderedVerseMismatchCount += 1
                    else: # We don't match
                        theseErrors += ("\n" if theseErrors else "") + "    " + f"No reordered verses for {BBB} in {versificationSystemCode}"
                        reorderedVerseMismatchCount += len( reorderedVersesToCheck[BBB] )

            if bookMismatchCount or chapterMismatchCount or verseMismatchCount or omittedVerseMismatchCount or combinedVerseMismatchCount or reorderedVerseMismatchCount:
                if omittedVersesToCheck:
                    thisError = "    " + f"Doesn't match {versificationSystemCode!r} system ({bookMismatchCount} book mismatches, {chapterMismatchCount} chapter mismatches, {verseMismatchCount} verse mismatches, {omittedVerseMismatchCount} omitted-verse mismatches)"
                    if omittedVerseMismatchCount == 1:
                        thisError += "\n      " + f"Omitted verse mismatch was {rememberedOmission[0]} {rememberedOmission[1]}:{rememberedOmission[2]} omitted in {rememberedOmission[3]} but present in {rememberedOmission[4]}"
                    elif BibleOrgSysGlobals.verbosityLevel>2 and bookMismatchCount==0 and chapterMismatchCount==0 and omittedVerseMismatchCount>0:
                        thisError += "\n      " + f"First omitted verse mismatch was {rememberedOmission[0]} {rememberedOmission[1]}:{rememberedOmission[2]} omitted in {rememberedOmission[3]} but present in {rememberedOmission[4]}"
                elif combinedVersesToCheck: # only display one of these systems
                    thisError = "    " + f"Doesn't match {versificationSystemCode!r} system ({bookMismatchCount} book mismatches, {chapterMismatchCount} chapter mismatches, {verseMismatchCount} verse mismatches, {combinedVerseMismatchCount} combined-verse mismatches)"
                    if combinedVerseMismatchCount == 1:
                        thisError += "\n      " + f"Combined verse mismatch was {rememberedCombination[0]} {rememberedCombination[1]}:{rememberedCombination[2]} between {rememberedCombination[3]} and {rememberedCombination[4]}"
                    elif BibleOrgSysGlobals.verbosityLevel>2 and bookMismatchCount==0 and chapterMismatchCount==0 and combinedVerseMismatchCount>0:
                        thisError += "\n      " + f"First combined verse mismatch was {rememberedCombination[0]} {rememberedCombination[1]}:{rememberedCombination[2]} between {rememberedCombination[3]} and {rememberedCombination[4]}"
                elif reorderedVersesToCheck:
                    thisError = "    " + f"Doesn't match {versificationSystemCode!r} system ({bookMismatchCount} book mismatches, {chapterMismatchCount} chapter mismatches, {verseMismatchCount} verse mismatches, {reorderedVerseMismatchCount} reordered-verse mismatches)"
                    if reorderedVerseMismatchCount == 1:
                        thisError += "\n      " + f"Reordered verse mismatch was {rememberedReordering[0]} {rememberedReordering[1]}:{rememberedReordering[2]} between {rememberedReordering[3]} and {rememberedReordering[4]}"
                    elif BibleOrgSysGlobals.verbosityLevel>2 and bookMismatchCount==0 and chapterMismatchCount==0 and reorderedVerseMismatchCount>0: thisError += "\n      " + f"First reordered verse mismatch was {rememberedReordering[0]} {rememberedReordering[1]}:{rememberedReordering[2]} between {rememberedReordering[3]} and {rememberedReordering[4]}"
                else:
                    thisError = "    " + f"Doesn't match {versificationSystemCode!r} system ({bookMismatchCount} book mismatches, {chapterMismatchCount} chapter mismatches, {verseMismatchCount} verse mismatches)"
                if bookMismatchCount==0 and chapterMismatchCount==0 and verseMismatchCount==1:
                    thisError += "\n      " + f"{thisSystemName} {rememberedBBB} chapter {rememberedChapter} had {rememberedVerses2} verses but {versificationSystemCode} had {rememberedVerses1}"
                theseErrors += ("\n" if theseErrors else "") + thisError
                if bookMismatchCount==0 or BibleOrgSysGlobals.verbosityLevel>2:
                    errorSummary += ("\n" if errorSummary else "") + thisError
                systemMismatchCount += 1
            else:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Matches {versificationSystemCode!r} system" )
                systemMatchCount += 1
                matchedVersificationSystemCodes.append( versificationSystemCode )
            if BibleOrgSysGlobals.debugFlag and chapterMismatchCount==0 and 0<verseMismatchCount<8 and omittedVerseMismatchCount<10: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, theseErrors )
            allErrors += ("\n" if allErrors else "") + theseErrors

        if badOVList:
            logging.warning( f"No omitted verse list provided to check against {badOVList}" )
        elif badCVList: # only display one of these warnings
            logging.warning( f"No combined verse list provided to check against {badCVList}" )
        elif badRVList:
            logging.warning( f"No reordered verse list provided to check against {badRVList}" )

        if systemMatchCount == 1: # What we hope for
            if badOVList: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  " + f"{thisSystemName} roughly matched {matchedVersificationSystemCodes[0]} versification (with these {len(versificationSchemeToCheck)} books)" )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  " + f"{thisSystemName} matched {matchedVersificationSystemCodes[0]} versification (with these {len(versificationSchemeToCheck)} books)" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, errorSummary )
        elif systemMatchCount == 0: # No matches
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  " + f"{thisSystemName} mismatched {systemMismatchCount} versification systems (with these {len(versificationSchemeToCheck)} books)" )
            toPrint = allErrors if BibleOrgSysGlobals.debugFlag else errorSummary
            if toPrint: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, toPrint )
        else: # Multiple matches
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  " + f"{thisSystemName} matched {systemMatchCount} versification system(s): {matchedVersificationSystemCodes} (with these {len(versificationSchemeToCheck)} books)" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, errorSummary )

        if getattr( BibleOrgSysGlobals.commandLineArguments, 'export', False ) and not systemMatchCount: # Write a new file
            outputFilepath = BibleOrgSysGlobals.BOS_DATAFILES_FOLDERPATH.joinpath( 'ScrapedFiles/', "BibleVersificationSystem_"+thisSystemName + '.xml' )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Writing {len(versificationSchemeToCheck)} books to {outputFilepath}…" )
            if omittedVersesToCheck:
                totalOmittedVerses = 0
                for BBB in omittedVersesToCheck.keys():
                    totalOmittedVerses += len( omittedVersesToCheck[BBB] )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Have {totalOmittedVerses} omitted verses for {len(omittedVersesToCheck)} books" )
            with open( outputFilepath, 'wt', encoding='utf-8' ) as myFile:
                for BBB in versificationSchemeToCheck:
                    myFile.write( "  <BibleBookVersification>\n" )
                    myFile.write( f"    <nameEnglish>{bos_books_codes_py.get_english_name_nr(BBB)}</nameEnglish>\n" ) # the English book name from the BibleBooksCodes.xml file
                    myFile.write( f"    <referenceAbbreviation>{BBB}</referenceAbbreviation>\n" )
                    myFile.write( f"    <numChapters>{len(versificationSchemeToCheck[BBB])}</numChapters>\n" )
                    for c,numV in versificationSchemeToCheck[BBB]:
                        omittedVerseString = ''
                        if BBB in omittedVersesToCheck:
                            for oc,ov in omittedVersesToCheck[BBB]:
                                if oc == c: # It's this chapter
                                    omittedVerseString += (',' if omittedVerseString else '') + str(ov)
                        if omittedVerseString:
                            if BibleOrgSysGlobals.verbosityLevel > 3 or BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '   ', BBB, c+':'+omittedVerseString )
                            myFile.write( f'    <numVerses chapter="{c}" omittedVerses="{omittedVerseString}">{numV}</numVerses>\n' )
                        else:
                            myFile.write( f'    <numVerses chapter="{c}">{numV}</numVerses>\n' )
                    myFile.write( "  </BibleBookVersification>\n" )
                myFile.write( "\n</BibleVersificationSystem>" )

        return systemMatchCount
    # end of BibleVersificationSystems.checkVersificationSystem
# end of BibleVersificationSystems class



class BibleVersificationSystem:
    """
    Class for handling a particular Bible versification system.

    This class doesn't deal at all with XML, only with Python dictionaries, etc.
    """

    def __init__( self, systemName ) -> None:
        """
        Constructor:
        """
        self._systemName = systemName
        self._bvss = BibleVersificationSystems().loadData() # Doesn't reload the XML unnecessarily :)
        result = self._bvss.getVersificationSystem( self._systemName )
        if result is None:
            raise UnknownVersificationSystemError(f'Unknown versification system: {systemName!r}')
        else:
            self.__chapterDataDict, self.__omittedVersesDict, self.__combinedVersesDict, self.__reorderedVersesDict = result['CV'], result['omitted'], result['combined'], result['reordered']
            # no longer true: assert len(self.__chapterDataDict) == len(self.__omittedVersesDict) == len(self.__combinedVersesDict) == len(self.__reorderedVersesDict)
    # end of BibleVersificationSystem.__init__


    def __str__( self ) -> str:
        """
        This method returns the string representation of a Bible versification system.
        Will return more information if the verbosity setting is higher.

        @return: the name of a Bible object formatted as a string
        @rtype: string
        """
        result = "BibleVersificationSystem object"
        if BibleOrgSysGlobals.verbosityLevel > 2:
            numChapters = 0
            for BBB,bookData in self.__chapterDataDict.items():
                numChapters += int( bookData['numChapters'] )
            if BibleOrgSysGlobals.verbosityLevel > 3:
                result += ('\n' if result else '') + "  " + f"{self._systemName} Bible versification system (data for {len(self.__chapterDataDict)} books):"
                result += ('\n' if result else '') + "    " + f"Chapter/verse data for {numChapters} total chapters"
                numOV = 0
                for BBB,bookData in self.__omittedVersesDict.items():
                    numOV += len(bookData)
                if numOV: result += ('\n' if result else '') + "    " + f"{numOV} omitted verse data segments"
                else: result += ('\n' if result else '') + "    " + "No omitted verse data segments"
                numCmV = 0
                for BBB,bookData in self.__combinedVersesDict.items():
                    numCmV += len(bookData)
                if numCmV: result += ('\n' if result else '') + "    " + f"{numCmV} combined verse data segments"
                else: result += ('\n' if result else '') + "    " + "No combined verse data segments"
                numRV = 0
                for BBB,bookData in self.__reorderedVersesDict.items():
                    numRV += len(bookData)
                if numRV: result += ('\n' if result else '') + "    " + f"{numRV} reordered verse data segments"
                else: result += ('\n' if result else '') + "    " + "No reordered verse data segments"
            else: # not that verbose
                result += ('\n' if result else '') + "  " + f"{self._systemName} Bible versification system (data for {len(self.__chapterDataDict)} books)"
        else: #not very verbose
            result += ('\n' if result else '') + " " + f"{self._systemName} Bible versification system"
        return result
    # end of BibleVersificationSystem.__str__


    def __len__( self ) -> int:
        """
        Returns the number of books defined in this versification system.

        NOTE: This value is not useful for finding the number of books in a particular Bible.
        """
        return len( self.__chapterDataDict  )
    # end of BibleVersificationSystem.__len__


    def __contains__( self, BBB:BookCode ) -> bool:
        """
        Returns True/False if the book is in this system.
        """
        return BBB in self.__chapterDataDict
    # end of BibleVersificationSystem.__contains__


    def __iter__( self ) -> str:
        """
        Yields the next BBB.

        This gives the BBBs in order.
        """
        for BBB in self.__chapterDataDict:
            yield BBB
    # end of BibleVersificationSystem.__iter__


    def numAvailableBooks( self ) -> int:
        """
        Returns the number of available books in the versification system.

        NOTE: This value is not useful for finding the number of books in a particular Bible.
        """
        return len( self.__chapterDataDict )
    # end of BibleVersificationSystem.numAvailableBooks


    def getVersificationSystemName( self ):
        """
        Return the versification system name.
        """
        return self._systemName
    # end of BibleVersificationSystem.getVersificationSystemName


    def getNumChapters( self, BBB:BookCode ) -> int|None:
        """
        Returns the number of chapters (int) in the given book.
        Returns None if we don't have any chapter information for this book.
        """
        assert len(BBB) == 3
        if not bos_books_codes_py.is_valid_bos_book_code( BBB ): raise KeyError
        if BBB in self.__chapterDataDict:
            return int( self.__chapterDataDict[BBB]['numChapters'] )
        # else return None
    # end of BibleVersificationSystem.getNumChapters


    def isSingleChapterBook( self, BBB:BookCode ):
        """
        Returns True/False to indicate if this book only contains a single chapter.
        Returns None if we don't have any chapter information for this book.
        """
        assert len(BBB) == 3
        if not bos_books_codes_py.is_valid_bos_book_code( BBB ): raise KeyError
        if BBB in self.__chapterDataDict:
            return self.__chapterDataDict[BBB]['numChapters'] == '1'
        # else return None
    # end of BibleVersificationSystem.isSingleChapterBook


    def getNumVerses( self, BBB:BookCode, C:str ) -> int:
        """
        C is normally a string.

        Returns the number of verses (int) in the given book and chapter.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"BibleVersificationSystem.getNumVerses( {BBB}, {repr(C)!r} )" )
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag:
            assert len(BBB) == 3

        if not bos_books_codes_py.is_valid_bos_book_code( BBB ): raise KeyError
        if isinstance( C, int ): # Just double-check the parameter
            logging.debug( f"BibleVersificationSystem.getNumVerses was passed an integer chapter instead of a string with {BBB} {C}" )
            C = str( C )
        try: return int( self.__chapterDataDict[BBB][C] )
        except KeyError: return 0
    # end of BibleVersificationSystem.getNumVerses


    def getNumVersesList( self, BBB:BookCode ) -> list[int]:
        """
        Returns a list containing an integer for each chapter indicating the number of verses.

        The length of the list is the number of chapters in the book.
        """
        assert len(BBB) == 3
        myList = []
        for x in self.__chapterDataDict[BBB].keys():
            if x!='numChapters': myList.append( int( self.__chapterDataDict[BBB][x] ) )
        return myList
    # end of BibleVersificationSystem.getNumVersesList


    def getTotalNumVerses( self, BBB:BookCode ) -> int:
        """
        Returns an integer indicating the total number of verses in the book.
        """
        assert len(BBB) == 3
        verseCount = 0
        for x in self.__chapterDataDict[BBB].keys():
            if x!='numChapters': verseCount += int( self.__chapterDataDict[BBB][x] )
        return verseCount
    # end of BibleVersificationSystem.getTotalNumVerses


    def getOmittedVerseList( self, BBB:BookCode, fullRefs:bool=False ):
        """ Returns a list of (C,V) tuples noting omitted verses in the given book.

        If fullRefs are requested, the list consists of (BBB,C,V) tuples instead. """
        if fullRefs:
            return [(BBB,C,V) for (C,V) in self.__omittedVersesDict[BBB]]
        # else
        try: return self.__omittedVersesDict[BBB]
        except KeyError: return None
    # end of BibleVersificationSystem.getOmittedVerseList


    def isOmittedVerse( self, referenceTuple ) -> bool:
        """ Returns True/False indicating if the given reference is omitted in this system. """
        BBB, C, V, S = referenceTuple
        if isinstance(C, int): # Just double-check the parameter
            logging.debug( f"BibleVersificationSystem.isOmittedVerse was passed an integer chapter instead of a string with {BBB} {C}" )
            C = str( C )
        if isinstance(V, int): # Just double-check the parameter
            logging.debug( f"BibleVersificationSystem.isOmittedVerse was passed an integer verse instead of a string with {BBB} {C}:{V}" )
            V = str( V )
        if BBB not in self.__omittedVersesDict: return False
        return (C,V) in self.__omittedVersesDict[BBB]
    # end of BibleVersificationSystem.isOmittedVerse


    def getAuxiliaryVerseList( self, listName ):
        """
        Gets a list of auxiliary verse information for "omitted", "combined", or "reordered" verses.
        """
        assert listName in ["omitted", "combined", "reordered"]
        if listName=="omitted": return self.__omittedVersesDict
        if listName=="combined": return self.__combinedVersesDict
        if listName=="reordered": return self.__reorderedVersesDict
    # end of BibleVersificationSystem.getAuxiliaryVerseList


    def isValidBCVRef( self, referenceTuple, referenceString=None, extended:bool=False ) -> bool:
        """
        Returns True/False indicating if the given reference is valid in this system.
        Extended flag allows chapter and verse numbers of zero
            but it allows almost any number of verses in chapter zero (up to 199).
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"BibleVersificationSystem.isValidBCVRef( {referenceTuple}, {referenceString}, {extended} )" )

        BBB, C, V, S = referenceTuple
        assert len(BBB) == 3
        if C and not C.isdigit() and C!='-1': # Should be no suffix on C (although it can be blank if the reference is for a whole book)
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleVersificationSystem.isValidBCVRef( {referenceTuple}, {referenceString}, {extended} ) expected C to be digits" )
        assert not V or V.isdigit() # Should be no suffix on V (although it can be blank if the reference is for a whole chapter)
        assert not S or len(S)==1 and S.isalpha() # Suffix should be only one lower-case letter if anything
        myReferenceString = f" (from {referenceString!r})" if referenceString is not None else ''

        if BBB in self.__chapterDataDict:
            if extended and C=='-1': return 0 <= int(V) <= 199 # Don't check the verse number range accurately
            if C in self.__chapterDataDict[BBB]:
                if not V: return True # NOTE: This allows blank verse numbers (as a reference can refer to an entire chapter)
                if extended and V=='0': return True
                if 0 < int(V) <= int(self.__chapterDataDict[BBB][C]):
                    if not self.isOmittedVerse( referenceTuple ):
                        return True
                    logging.error( f"{BBB} {C}:{V} is omitted in {self.getVersificationSystemName()} versification system{myReferenceString}" )
                else: logging.error( f"{BBB} {C}:{V} is invalid verse in {self.getVersificationSystemName()} versification system{myReferenceString}" )
            else: logging.error( f"{BBB} {C}:{V} is invalid chapter in {self.getVersificationSystemName()} versification system{myReferenceString}" )
        else: logging.error( f"{BBB} {C}:{V} is invalid book in {self.getVersificationSystemName()} versification system{myReferenceString}" )
        return False
    # end of BibleVersificationSystem.isValidBCVRef


    def expandCVRange( self, startRef, endRef, referenceString=None, bookOrderSystem=None ) -> list[tuple]|None:
        """ Returns a list containing all valid references (inclusive) between the given values. """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "BibleVersificationSystem.expandCVRange:", startRef, endRef, referenceString, bookOrderSystem )
        assert startRef and len(startRef)==4
        assert endRef and len(endRef)==4

        haveErrors, haveWarnings = False, False
        myReferenceString = f" (from {referenceString!r})" if referenceString is not None else ''
        if not self.isValidBCVRef( startRef, referenceString ):
            haveErrors = True
        if not self.isValidBCVRef( endRef, referenceString ):
            haveErrors = True
        if haveErrors: return None

        (BBB1, C1, V1, S1), (BBB2, C2, V2, S2) = startRef, endRef

        # Check book details
        if BBB1!=BBB2:
            if bookOrderSystem is None:
                logging.error( f"Book order system not specified (range covers {BBB1} to {BBB2}){myReferenceString}" )
                haveErrors = True
                return None
            if not bookOrderSystem.correctlyOrdered( BBB1, BBB2 ):
                logging.error( f"Book range out of order ({BBB1} before {BBB2}){myReferenceString}" )
                haveErrors = True
            if haveErrors: return None

        # Check chapter details
        C1int, C2int = int(C1), int(C2)
        if BBB1==BBB2 and C1int > C2int:
            logging.error( f"Chapter range out of order ({C1} before {C2}) in {BBB1}{myReferenceString}" )
            haveErrors = True
        if haveErrors: return None

        # Check verse details
        if V1: V1int = int(V1)
        else: V1int = 1 # Start with verse one if no verse specified (e.g., for a chapter range)
        if V2: V2int = int(V2)
        else: V2int = self.getNumVerses( BBB2, C2 ) # End with the last verse if no verse specified (e.g., for a chapter range)
        if BBB1==BBB2 and C1int==C2int and V1int>=V2int:
            logging.error( f"Verse range out of order ({V1} before {V2}) in {BBB1} {C1}{myReferenceString}" )
            haveErrors = True
        if haveErrors: return None

        resultList = []
        if BBB1 == BBB2: # It's a chapter or verse range within the same book
            for Cint in range( C1int, C2int+1 ):
                if Cint==C1int and Cint==C2int: # We're on the only chapter
                    startVint = V1int
                    endVint = V2int
                elif Cint==C1int: # We're on the first chapter
                    startVint = V1int
                    endVint = self.getNumVerses( BBB1, str(Cint) )
                elif Cint==C2int: # We're on the final chapter
                    startVint = 1
                    endVint = V2int
                else: # Must be an inbetween chapter
                    startVint = 1
                    endVint = self.getNumVerses( BBB1, str(Cint) )
                for Vint in range( startVint, endVint+1 ):
                    if Cint==C1int and Vint==V1int: S = S1
                    elif Cint==C2int and Vint==V2int: S = S2
                    else: S = ''
                    resultList.append( (BBB1, str(Cint), str(Vint), S,) )
        else: # it's a range that spans multiple books
            BBB, Cfirst, Vfirst = BBB1, C1int, V1int
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  here1 in expandCVRange:", BBB, Cfirst, Vfirst )
            while BBB != BBB2: # Go to the end of this book
                Clast = self.getNumChapters( BBB )
                if Clast is None: # This book didn't have any chapter info in the versification scheme  :(
                    logging.critical( f"Book {BBB} didn't have chapter information for expanding range {startRef} to {endRef}" )
                    break
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    here2 in expandCVRange:", BBB, Cfirst, Clast )
                for Cint in range( Cfirst, Clast+1 ):
                    Vlast = self.getNumVerses( BBB, str(Cint) )
                    if Cint==Cfirst: # We're on the first chapter
                        startVint = V1int
                        endVint = Vlast
                    else: # It's not the first chapter
                        startVint = 1
                        endVint = Vlast
                    for Vint in range( startVint, endVint+1 ):
                        if Cint==C1int and Vint==V1int: S = S1
                        else: S = ''
                        resultList.append( (BBB, str(Cint), str(Vint), S,) )
                BBB, Cfirst, Vfirst = bookOrderSystem.getNextBookCode( BBB ), 1, 1
            for Cint in range( 1, C2int+1 ): # Now finish the last book
                if Cint==C2int: # We're on the final chapter
                    startVint = 1
                    endVint = V2int
                else: # Must be an inbetween chapter
                    startVint = 1
                    endVint = self.getNumVerses( BBB2, str(Cint) )
                for Vint in range( startVint, endVint+1 ):
                    if Cint==C2int and Vint==V2int: S = S2
                    else: S = ''
                    resultList.append( (BBB2, str(Cint), str(Vint), S,) )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, startRef, endRef, resultList, haveErrors, haveWarnings )
        return resultList #, haveErrors, haveWarnings
    # end of BibleVersificationSystem.expandCVRange


    def convertToReferenceVersification( self, BBB:BookCode, C:str, V:str, S=None, *, detailed:bool=False ):
        """
        Convert the given reference (in this versification system)
            to the reference versification.

        Return an exact (BBB, C, V, S) tuple, or a MappingResult with detailed=True.
        Non-exact and multiple-reference results raise typed exceptions by default.
        """
        engine = get_default_mapping_engine()
        result = engine.convert(self._systemName, engine.reference_name, [(BBB, C, V, S)])
        return result if detailed else result.require_single()
    # end of BibleVersificationSystem.convertToReferenceVersification


    def convertFromReferenceVersification( self, refBBB:BookCode, refC, refV, refS=None, *, detailed:bool=False ):
        """
        Convert the given reference in the reference versification system
            to this versification.

        Return an exact tuple, or a MappingResult with detailed=True.
        Reverse mappings preserve all candidate relationships, including identities.
        """
        engine = get_default_mapping_engine()
        result = engine.convert(engine.reference_name, self._systemName, [(refBBB, refC, refV, refS)])
        return result if detailed else result.require_single()
    # end of BibleVersificationSystem.convertfromReferenceVersification


    def convertToVersification(self, targetSystem, BBB:BookCode, C, V, S=None, *, detailed:bool=False):
        """Convert via BOSReference; targetSystem is a system name or system object."""
        result = self.convertReferencesToVersification(targetSystem, [(BBB, C, V, S)])
        return result if detailed else result.require_single()


    def convertReferencesToVersification(self, targetSystem, references):
        """Return a MappingResult for a complete ordered passage, possibly discontinuous.

        Always returns the structured result. Intentional groups must be mapped
        together rather than splitting a merge into independent single-verse calls.
        """
        if isinstance(targetSystem, BibleVersificationSystem):
            targetSystem = targetSystem.getVersificationSystemName()
        if not isinstance(targetSystem, str):
            raise TypeError('targetSystem must be a name or BibleVersificationSystem')
        return get_default_mapping_engine().convert(self._systemName, targetSystem, references)


    def getMappingCapabilities(self):
        """Describe profile availability; per-reference results remain authoritative."""
        return get_default_mapping_engine().capabilities(self._systemName)


    def convertRangeToVersification(self, targetSystem, startRef, endRef):
        """Return a MappingResult for an inclusive same-book range, possibly crossing chapters."""
        if isinstance(targetSystem, BibleVersificationSystem):
            targetSystem = targetSystem.getVersificationSystemName()
        if not isinstance(targetSystem, str):
            raise TypeError('targetSystem must be a name or BibleVersificationSystem')
        return get_default_mapping_engine().convert_range(self._systemName, targetSystem, startRef, endRef)
# end of BibleVersificationSystem class



def briefDemo() -> None:
    """
    Brief demo to check class is working -- must be fast
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    # Demo the BibleVersificationSystems object
    bvss = BibleVersificationSystems().loadData() # Doesn't reload the XML unnecessarily :)
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, bvss ) # Just print a summary
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Available system names are: {bvss.getAvailableVersificationSystemNames()}" )
    if 0:
        for systemName in ('RSV52','NLT96','KJV'): # Test the system against itself
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nTesting {systemName} against the system…" )
            testSystem = bvss.getVersificationSystem( systemName )
            bvss.checkVersificationSystem( "testSystem-"+systemName+'-a', testSystem['CV'] ) # Just compare the number of verses per chapter
            bvss.checkVersificationSystem( "testSystem-"+systemName+'-b', testSystem['CV'], testSystem ) # include omitted/combined/reordered verses checks this time
    #bvss.compareVersificationSystems( "Septuagint", "SeptuagintBE" )
    #bvss.compareVersificationSystems( "SeptuagintBE", "Septuagint" )
    #bvss.compareVersificationSystems( "NRSV", "NRS89" )
    #bvss.compareVersificationSystems( "NRS89", "NRSV" )
    bvss.compareVersificationSystems( "Vulgate", ["Vulgate1","Vulgate2"] )
    #bvss.compareVersificationSystems( "Vulgate1", ["Vulgate","Vulgate2"] )
    #bvss.compareVersificationSystems( "Vulgate2", ["Vulgate","Vulgate1"] )
    #bvss.compareVersificationSystems( "NRSV" )

    # Demo a BibleVersificationSystem object -- this is the one most likely to be wanted by a user
    bvs = BibleVersificationSystem( 'KJV' )
    if bvs is not None:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, bvs ) # Just print a summary
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Number of available books for {bvs.getVersificationSystemName()} is {bvs.numAvailableBooks()}" )
        BBB = 'PRO'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} has {bvs.getNumChapters(BBB)} chapters in {bvs.getVersificationSystemName()}" )
        BBB = 'MAT'; C='1'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C} has {bvs.getNumVerses(BBB,C)} verses" )
        BBB = 'DAN'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Verse list for the {bvs.getNumChapters(BBB)} chapters in {BBB} is: {bvs.getNumVersesList(BBB)}" )
        BBB = 'MAT'; C='17'; V='21'; S=''; refTuple = (BBB,C,V,S,)
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C} {V} {S} is omitted: {bvs.isOmittedVerse(refTuple)}" )
        BBB = 'MAT'; C='17'; V='22'; S=''; refTuple = (BBB,C,V,S,)
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C} {V} {S} is omitted: {bvs.isOmittedVerse(refTuple)}" )
        BBB = 'MRK'; C='7'; V='16'; S=''; refTuple = (BBB,C,V,S,)
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C} {V} {S} is omitted: {bvs.isOmittedVerse(refTuple)}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Omitted verses in {BBB} are: {bvs.getOmittedVerseList(BBB)}" )
        for myRange in ((('MAT','2','1',''),('MAT','2','5','')), (('MAT','3','2','b'),('MAT','3','6','a')), (('MAT','3','15',''),('MAT','4','2','')), (('MAT','3','16','b'),('MAT','4','3','a')), (('MAT','3','2',''),('MAT','2','6',''))):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Expanding {myRange} gives {bvs.expandCVRange( myRange[0],myRange[1])}" )
# end of BibleVersificationSystem.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    # Demo the BibleVersificationSystems object
    bvss = BibleVersificationSystems().loadData() # Doesn't reload the XML unnecessarily :)
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, bvss ) # Just print a summary
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Available system names are: {bvss.getAvailableVersificationSystemNames()}" )
    if 0:
        for systemName in ('RSV52','NLT96','KJV'): # Test the system against itself
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nTesting {systemName} against the system…" )
            testSystem = bvss.getVersificationSystem( systemName )
            bvss.checkVersificationSystem( "testSystem-"+systemName+'-a', testSystem['CV'] ) # Just compare the number of verses per chapter
            bvss.checkVersificationSystem( "testSystem-"+systemName+'-b', testSystem['CV'], testSystem ) # include omitted/combined/reordered verses checks this time
        #bvss.compareVersificationSystems( "Septuagint", "SeptuagintBE" )
        #bvss.compareVersificationSystems( "SeptuagintBE", "Septuagint" )
        #bvss.compareVersificationSystems( "NRSV", "NRS89" )
        #bvss.compareVersificationSystems( "NRS89", "NRSV" )
        bvss.compareVersificationSystems( "Vulgate", ["Vulgate1","Vulgate2"] )
        #bvss.compareVersificationSystems( "Vulgate1", ["Vulgate","Vulgate2"] )
        #bvss.compareVersificationSystems( "Vulgate2", ["Vulgate","Vulgate1"] )
        #bvss.compareVersificationSystems( "NRSV" )

    # Demo a BibleVersificationSystem object -- this is the one most likely to be wanted by a user
    bvs = BibleVersificationSystem( 'KJV' )
    if bvs is not None:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, bvs ) # Just print a summary
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Number of available books for {bvs.getVersificationSystemName()} is {bvs.numAvailableBooks()}" )
        BBB = 'PRO'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} has {bvs.getNumChapters(BBB)} chapters in {bvs.getVersificationSystemName()}" )
        BBB = 'MAT'; C='1'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C} has {bvs.getNumVerses(BBB,C)} verses" )
        BBB = 'DAN'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Verse list for the {bvs.getNumChapters(BBB)} chapters in {BBB} is: {bvs.getNumVersesList(BBB)}" )
        BBB = 'MAT'; C='17'; V='21'; S=''; refTuple = (BBB,C,V,S,)
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C} {V} {S} is omitted: {bvs.isOmittedVerse(refTuple)}" )
        BBB = 'MAT'; C='17'; V='22'; S=''; refTuple = (BBB,C,V,S,)
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C} {V} {S} is omitted: {bvs.isOmittedVerse(refTuple)}" )
        BBB = 'MRK'; C='7'; V='16'; S=''; refTuple = (BBB,C,V,S,)
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C} {V} {S} is omitted: {bvs.isOmittedVerse(refTuple)}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Omitted verses in {BBB} are: {bvs.getOmittedVerseList(BBB)}" )
        for myRange in ((('MAT','2','1',''),('MAT','2','5','')), (('MAT','3','2','b'),('MAT','3','6','a')), (('MAT','3','15',''),('MAT','4','2','')), (('MAT','3','16','b'),('MAT','4','3','a')), (('MAT','3','2',''),('MAT','2','6',''))):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Expanding {myRange} gives {bvs.expandCVRange( myRange[0],myRange[1])}" )
# end of BibleVersificationSystem.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of BibleVersificationSystems.py
