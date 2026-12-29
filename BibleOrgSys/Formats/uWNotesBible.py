#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# uWNotesBible.py
#
# Module handling unfoldingWord Bible Notes stored in TSV tables.
#
# Copyright (C) 2020-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating complete or partial uW Notes Bibles.

Note that we squeeze the TSV format into pseudo-USFM.
We only save non-blank fields.
    SupportReference    m
    OrigQuote           q1
    Occurrence (digit)  pi (if non-zero and not '1')
    GLQuote             q2
    OccurrenceNote      p (Saved as markdown containing <br> fields for newLines)
There might be some intro versions of the above fields before chapter 1.
There might be some verse 0 fields for chapter introductions.
There might be several notes for one verse.
Some verses might have no notes.

CHANGELOG:
    2023-05-04 Handle comma-separated lists in ref column
    2025-01-06 Try to handle some common editing errors present in uW TN files
    2025-01-13 Try to handle some more editing errors and inconsistencies present in uW TN files
    2026-05-20 Better handling of escaped square brackets
    2026-08-26 Proper handling of escaped Unicode \\uxxxx characters in UTN note fields in the TSV
"""
from typing import Any
import os
from pathlib import Path
import logging
import multiprocessing
import re

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-12-29' # by Claude for RJH
SHORT_PROGRAM_NAME = "uWNotesBible"
PROGRAM_NAME = "unfoldingWord Bible Notes handler"
PROGRAM_VERSION = '0.21'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA',) # Must be UPPERCASE
EXTENSION_TO_IGNORE = ( 'ASC', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'BBLX', 'BC', 'CCT', 'CSS', 'DOC', 'DTS', 'ESFM', 'HTM','HTML',
                    'JAR', 'LDS', 'LOG', 'MYBIBLE', 'NT','NTX', 'ODT', 'ONT','ONTX', 'OSIS', 'OT','OTX', 'PDB',
                    'SAV', 'SAVE', 'STY', 'SSF', 'USFX', 'USX', 'VRS', 'YET', 'XML', 'ZIP', ) # Must be UPPERCASE and NOT begin with a dot

METADATA_FILENAME = 'manifest.yaml'

TAB = '\t'



def loadYAML( YAMLFilepath ) -> dict[str,Any]:
    """
    Load the given YAML file
        and return the settings dict.

    Oh dear, what absolutely miserable, low-quality code!!!
    """
    debuggingThisFunction = DEBUGGING_THIS_MODULE or False
    if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag:
        fnPrint( debuggingThisFunction, f"uWNotesBible.loadYAML( {YAMLFilepath} )" )

    import yaml
    with open( YAMLFilepath, 'r' ) as yamlFile:
        yamlDict = yaml.safe_load( yamlFile )
    # dPrint( 'Info', DEBUGGING_THIS_MODULE, f"yaml.load got ({len(yamlDict)}) {yamlDict=}"); assert False, "We want to stop here"
    return yamlDict


    dataDict = {}
    key1 = key2 = None
    if YAMLFilepath and os.path.isfile( YAMLFilepath ) and os.access( YAMLFilepath, os.R_OK ):
        with open( YAMLFilepath, 'rt', encoding='utf-8' ) as yamlFile:
            state = None
            indent = 2 # TODO: Really should deduce this number from the file
            for j, line in enumerate( yamlFile, start=1 ):
                line = line.rstrip( '\n\r ' )
                if not line: continue
                if line.startswith( '#' ): continue # comment line
                if line == '---': # start of table
                    if debuggingThisFunction: print( f"T 0: table start so returned to 0 from {state}")
                    state = 0
                    continue
                numLeadingSpaces = len(line) - len( line.lstrip( ' ' ) )
                if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                    dPrint( 'Verbose', debuggingThisFunction, f"\nResult dict = ({len(dataDict)}) {dataDict.keys()} {indent=}")
                if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                    dPrint( 'Verbose', debuggingThisFunction, f'Line {j}  State={state}  k1={key1!r} k2={key2!r}  numLS={numLeadingSpaces}: {line!r}' )

                # Check if we need to go back a level
                if numLeadingSpaces==0:
                    if debuggingThisFunction and state and state>0: print( f"S-0: No leading spaces so returned to 0 from {state}" )
                    key1 = key2 = None
                    state = 0
                if numLeadingSpaces==indent and line[indent] != '-':
                    if debuggingThisFunction and state>1: print( f"S-1: Returned to 1 from {state}" )
                    key2= None
                    state = 1

                if state == 0:
                    match = re.match( r'''([^ :]+?): ?['"](.+?)['"]$''', line )
                    if match:
                        if debuggingThisFunction: print( f"0-0: 1={match.group(1)}' 2='{match.group(2)}'" )
                        dataDict[match.group(1)] = match.group(2); continue
                    match = re.match( r"([^ :]+?): ?(\d+?)$", line )
                    if match:
                        if debuggingThisFunction: print( f"0-1: 1={match.group(1)}' 2='{match.group(2)}'" )
                        dataDict[match.group(1)] = int(match.group(2)); continue
                    match = re.match( r"([^ :]+?):$", line )
                    if match:
                        if debuggingThisFunction: print( f"0-2: 1={match.group(1)!r} => 1" )
                        key1 = match.group(1)
                        state = 1; continue

                elif state == 1: # have one key, e.g., dublin_core or projects
                    assert key1
                    if line == f"{' '*indent}-":
                        if debuggingThisFunction: print( f"1-0: {line!r} with k1={key1!r} => 3" )
                        if key1 not in dataDict: dataDict[key1] = [{}]
                        else:
                            assert isinstance( dataDict[key1], list )
                            assert isinstance( dataDict[key1][-1], dict )
                            dataDict[key1].append( {} )
                        state = 3; continue
                    # Digits after colon
                    match = re.match( rf"{' '*indent}([^ :]+?): ?(\d+?)$", line )
                    if match:
                        if debuggingThisFunction: print( f"1-1: 1={match.group(1)}' 2='{match.group(2)}'" )
                        if key1 not in dataDict: dataDict[key1] = {}
                        else: assert isinstance( dataDict[key1], dict )
                        dataDict[key1][match.group(1)] = int(match.group(2)); continue
                    # String in quotes after colon
                    match = re.match( rf'''{' '*indent}([^ :]+?): ?['"](.+?)['"]$''', line )
                    if match:
                        if debuggingThisFunction: print( f"1-2: 1={match.group(1)}' 2='{match.group(2)}'" )
                        if key1 not in dataDict: dataDict[key1] = {}
                        else: assert isinstance( dataDict[key1], dict )
                        dataDict[key1][match.group(1)] = match.group(2); continue
                    # String (without quotes) after colon
                    match = re.match( rf'''{' '*indent}([^ :]+?): ?(.+?)$''', line )
                    if match:
                        if debuggingThisFunction: print( f"1-3: 1={match.group(1)}' 2='{match.group(2)}'" )
                        if key1 not in dataDict: dataDict[key1] = {}
                        else: assert isinstance( dataDict[key1], dict )
                        dataDict[key1][match.group(1)] = match.group(2); continue
                    # Nothing after colon -- must be the second key (before the colon)
                    match = re.match( rf"{' '*indent}([^ :]+?):$", line )
                    if match:
                        if debuggingThisFunction: print( f"1-4: 1={match.group(1)}'" )
                        if key1 not in dataDict: dataDict[key1] = {}
                        key2 = match.group(1); state = 2; continue
                    # String in quotes after colon after hyphen
                    match = re.match( rf'''{' '*indent}- ([^ :]+?): ?['"](.+?)['"]$''', line )
                    if match:
                        if debuggingThisFunction: print( f"1-5: k1={key1!r} k2={key2!r} mg1={match.group(1)!r} mg2={match.group(2)!r} => 3" )
                        if key2:
                            if key2 not in dataDict[key1]:
                                dataDict[key1][key2] = []
                            dataDict[key1][key2].append( {} )
                            dataDict[key1][key2][-1][match.group(1)] = match.group(2)
                            state = 3; continue
                        else:
                            if key1 not in dataDict: dataDict[key1] = []
                            else: assert isinstance( dataDict[key1], list )
                            dataDict[key1].append( {} )
                            dataDict[key1][-1][match.group(1)] = match.group(2)
                            state = 3; continue
                    # String (without quotes) after colon after hyphen
                    match = re.match( rf'''{' '*indent}- ([^ :]+?): ?(.+?)$''', line )
                    if match:
                        if debuggingThisFunction: print( f"1-5: k1={key1!r} k2={key2!r} mg1={match.group(1)!r} mg2={match.group(2)!r} => 3" )
                        if key2:
                            if key2 not in dataDict[key1]:
                                dataDict[key1][key2] = []
                            dataDict[key1][key2].append( {} )
                            dataDict[key1][key2][-1][match.group(1)] = match.group(2)
                            state = 3; continue
                        else: # no key2
                            if key1 not in dataDict: dataDict[key1] = []
                            else: assert isinstance( dataDict[key1], list )
                            dataDict[key1].append( {} )
                            dataDict[key1][-1][match.group(1)] = match.group(2)
                            state = 3; continue

                elif state == 2: # have 2 nested keys, e.g., dublin_core / creator
                    assert key1
                    assert key2
                    # Hyphen only
                    if line == f"{' '*2*indent}-":
                        if debuggingThisFunction: print( f"2-0: '{line}' with k1={key1!r} k2={key2!r}" )
                        if key2 not in dataDict[key1]:
                            dataDict[key1][key2] = [{}]
                        else:
                            assert isinstance( dataDict[key1][key2], list )
                            assert isinstance( dataDict[key1][key2][-1], dict )
                            dataDict[key1][key2].append( {} )
                        state = 4; continue
                    # Digits after hyphen
                    match = re.match( rf"{' '*2*indent}([^ :]+?): ?(\d+?)$", line )
                    if match:
                        if debuggingThisFunction: print( f"2-1: 1={match.group(1)}' 2='{match.group(2)}'" )
                        if key2 not in dataDict[key1]: dataDict[key1][key2] = {}
                        else: assert isinstance( dataDict[key1][key2], dict )
                        dataDict[key1][key2][match.group(1)] = int(match.group(2)); continue
                    # String in quotes after hyphen
                    match = re.match( rf'''{' '*indent}- ['"]([^:'"]+?)['"]$''', line )
                    if match:
                        if debuggingThisFunction: print( f"2-2: k1={key1!r} k2={key2!r} 1={match.group(1)}'" )
                        if key2 not in dataDict[key1]: dataDict[key1][key2] = []
                        else: assert isinstance( dataDict[key1][key2], list )
                        dataDict[key1][key2].append( match.group(1) ); continue
                    # String in quotes after colon
                    match = re.match( rf'''{' '*2*indent}([^ :]+?): ?['"](.+?)['"]$''', line )
                    if match:
                        if debuggingThisFunction: print( f"2-3: 1={match.group(1)}' 2='{match.group(2)}'" )
                        if key2 not in dataDict[key1]: dataDict[key1][key2] = {}
                        else: assert isinstance( dataDict[key1][key2], dict )
                        dataDict[key1][key2][match.group(1)] = match.group(2); continue
                    # String (without quotes) after colon
                    match = re.match( rf'''{' '*2*indent}([^ :]+?): ?(.+?)$''', line )
                    if match:
                        if debuggingThisFunction: print( f"2-4: 1={match.group(1)}' 2='{match.group(2)}'" )
                        if key2 not in dataDict[key1]: dataDict[key1][key2] = {}
                        else: assert isinstance( dataDict[key1][key2], dict )
                        dataDict[key1][key2][match.group(1)] = match.group(2); continue
                    # String in quotes after hyphen
                    match = re.match( rf'''{' '*2*indent}- ['"](.+?)['"]$''', line )
                    if match:
                        if debuggingThisFunction: print( f"2-5: 1={match.group(1)}'" )
                        if key2 not in dataDict[key1]: dataDict[key1][key2] = []
                        else: assert isinstance( dataDict[key1][key2], list )
                        dataDict[key1][key2].append( match.group(1) ); continue
                    # String (without quotes) after hyphen
                    match = re.match( rf'''{' '*2*indent}- (.+?)$''', line )
                    if match:
                        if debuggingThisFunction: print( f"2-6: 1={match.group(1)}'" )
                        if key2 not in dataDict[key1]: dataDict[key1][key2] = []
                        else: assert isinstance( dataDict[key1][key2], list )
                        dataDict[key1][key2].append( match.group(1) ); continue

                elif state == 3: # Have one key and a dictionary in that
                    assert key1
                    # Hyphen only
                    if line == f"{' '*indent}-":
                        if debuggingThisFunction: print( f"3-0: '{line}' with k1={key1!r}" )
                        assert isinstance( dataDict[key1], list )
                        assert isinstance( dataDict[key1][-1], dict )
                        dataDict[key1].append( {} )
                        continue
                    # String in quotes after colon after hyphen
                    match = re.match( rf'''{' '*indent}- ([^ :]+?): ?['"](.+?)['"]$''', line )
                    if match:
                        if debuggingThisFunction: print( f"1-5: k1={key1!r} k2={key2!r} mg1={match.group(1)!r} mg2={match.group(2)!r} => 3" )
                        if key2:
                            if key2 not in dataDict[key1]:
                                dataDict[key1][key2] = []
                            dataDict[key1][key2].append( {} )
                            dataDict[key1][key2][-1][match.group(1)] = match.group(2); continue
                        else:
                            if key1 not in dataDict: dataDict[key1] = []
                            else: assert isinstance( dataDict[key1], list )
                            dataDict[key1].append( {} )
                            dataDict[key1][-1][match.group(1)] = match.group(2); continue
                    # String (without quotes) after colon after hyphen
                    match = re.match( rf'''{' '*indent}- ([^ :]+?): ?(.+?)$''', line )
                    if match:
                        if debuggingThisFunction: print( f"3-1: k1={key1!r} k2={key2!r} mg1={match.group(1)!r} mg2={match.group(2)!r} => 3" )
                        if key2:
                            if key2 not in dataDict[key1]:
                                dataDict[key1][key2] = []
                            dataDict[key1][key2].append( {} )
                            dataDict[key1][key2][-1][match.group(1)] = match.group(2); continue
                        else: # no key2
                            if key1 not in dataDict: dataDict[key1] = []
                            else: assert isinstance( dataDict[key1], list )
                            dataDict[key1].append( {} )
                            dataDict[key1][-1][match.group(1)] = match.group(2); continue
                    # String in quotes after a colon
                    match = re.match( rf'''{' '*2*indent}([^ :]+?): ?['"](.+?)['"]$''', line )
                    if match:
                        if debuggingThisFunction: print( f"3-2: k1={key1!r} k2={key2!r} mg1={match.group(1)}' mg2='{match.group(2)}'" )
                        if key1 not in dataDict: dataDict[key1] = [{}]
                        else: assert isinstance( dataDict[key1], list )
                        dataDict[key1][-1][match.group(1)] = match.group(2); continue
                    # String (without quotes) after a colon
                    match = re.match( rf'''{' '*2*indent}([^ :]+?): ?(.+?)$''', line )
                    if match:
                        if debuggingThisFunction: print( f"3-3: 1={match.group(1)}' 2='{match.group(2)}'" )
                        if key1 not in dataDict: dataDict[key1] = [{}]
                        else: assert isinstance( dataDict[key1], list )
                        dataDict[key1][-1][match.group(1)] = match.group(2); continue

                elif state == 4:
                    assert key1
                    assert key2
                    if line == f"{' '*2*indent}-":
                        if debuggingThisFunction: print( f"4-0: '{line}' with k1={key1!r} k2={key2!r}" )
                        assert isinstance( dataDict[key1][key2], list )
                        assert isinstance( dataDict[key1][key2][-1], dict )
                        dataDict[key1][key2].append( {} )
                        continue
                    match = re.match( rf'''{' '*3*indent}([^ :]+?): ?['"](.+?)['"]$''', line )
                    if match:
                        if debuggingThisFunction: print( f"4-1: 1={match.group(1)}' 2='{match.group(2)}'" )
                        if key2 not in dataDict[key1]: dataDict[key1][key2] = [{}]
                        else: assert isinstance( dataDict[key1][key2], list )
                        dataDict[key1][key2][-1][match.group(1)] = match.group(2); continue
    else:
        logging.critical( f"loadYAML: Unable to load and YAML from {YAMLFilepath}" )
        return None

    #dPrint( 'Info', DEBUGGING_THIS_MODULE, "\nSettings", len(dataDict), dataDict.keys() )
    if debuggingThisFunction or BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
        for j, (section,value) in enumerate( dataDict.items(), start=1 ):
            if section == 'dublin_core':
                for k, (subsection,subvalue) in enumerate( value.items(), start=1 ):
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  {j}/{k}: {section}: {subsection} = {subvalue!r}" )
            else: # no dublin_core
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  loadYAML.load {j}: {section} = {value!r}" )

    return dataDict
# end of loadYAML function



def uWNotesBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | uWNotesBible | int | None':
    """
    Given a folder, search for uW Notes Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one uW Notes Bible is found,
        returns the loaded uWNotesBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"uWNotesBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,) and autoLoadBooks in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"uWNotesBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"uWNotesBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" uWNotesBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles = [], []
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something not in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                foundFolders.append( something )
        elif os.path.isfile( somepath ):
            somethingUpper = something.upper()
            somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
            ignore = False
            for ending in FILENAME_ENDINGS_TO_IGNORE:
                if somethingUpper.endswith( ending): ignore=True; break
            if ignore: continue
            if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
                foundFiles.append( something )

    # See if there's an uWNotesBible project here in this given folder
    numFound = 0
    if METADATA_FILENAME in foundFiles:
        numFound += 1
        if strictCheck:
            for folderName in foundFolders:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "uWNotesBibleFileCheck: Surprised to find folder:", folderName )
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"uWNotesBibleFileCheck got {numFound} in {givenFolderName}" )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            uWnB = uWNotesBible( givenFolderName )
            if autoLoad: uWnB.preload()
            if autoLoadBooks: uWnB.loadBooks() # Load and process the file
            return uWnB
        return numFound

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"uWNotesBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    uWNotesBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ):
                    if something not in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                        foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                    ignore = False
                    for ending in FILENAME_ENDINGS_TO_IGNORE:
                        if somethingUpper.endswith( ending): ignore=True; break
                    if ignore: continue
                    if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
                        foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder

        # See if there's an uW Notes Bible here in this folder
        if METADATA_FILENAME in foundSubfiles:
            numFound += 1
            if strictCheck:
                for folderName in foundSubfolders:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "uWNotesBibleFileCheckSurprised to find folder:", folderName )
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"uWNotesBibleFileCheck foundProjects {numFound} {foundProjects}" )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            uWnB = uWNotesBible( foundProjects[0] )
            if autoLoad: uWnB.preload()
            if autoLoadBooks: uWnB.loadBooks() # Load and process the file
            return uWnB
        return numFound
# end of uWNotesBibleFileCheck



class uWNotesBible( Bible ):
    """
    Class to load and manipulate uW Notes Bibles.

    """
    def __init__( self, sourceFolder, givenName:str|None=None, givenAbbreviation:str|None=None, encoding:str|None=None ) -> None:
        """
        Create the internal uW Notes Bible object.

        Note that sourceFolder can be None if we don't know that yet.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'uW Notes Bible object'
        self.objectTypeString = 'uW Notes'

        # Now we can set our object variables
        self.sourceFolder, self.givenName, self.abbreviation, self.encoding = sourceFolder, givenName, givenAbbreviation, encoding
        assert os.path.isdir( self.sourceFolder )
    # end of uWNotesBible.__init_


    def preload( self ) -> None:
        """
        Loads the Metadata file if it can be found.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"preload() from {self.sourceFolder}" )

        # Do a preliminary check on the contents of our folder
        foundFiles, foundFolders = [], []
        for something in os.listdir( self.sourceFolder ):
            somepath = os.path.join( self.sourceFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )
            else: logging.error( f"uWNotesBible.preload: Not sure what {self.sourceFolder!r} is in {somepath}!" )
        if foundFolders:
            unexpectedFolders = []
            for folderName in foundFolders:
                if folderName in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                    continue
                unexpectedFolders.append( folderName )
            if unexpectedFolders:
                logging.info( f"uWNotesBible.preload: Surprised to see subfolders in {unexpectedFolders!r}: {self.sourceFolder}" )
        if not foundFiles:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"uWNotesBible.preload: Couldn't find any files in {self.sourceFolder!r}" )
            raise FileNotFoundError # No use continuing

        #if self.metadataFilepath is None: # it might have been loaded first
        # Attempt to load the metadata file
        self.loadMetadata( os.path.join( self.sourceFolder, METADATA_FILENAME ) )
        if isinstance( self.givenBookList, list ):
            self.availableBBBs.update( self.givenBookList )

        #self.name = self.givenName
        #if self.name is None:
            #for field in ('FullName','Name',):
                #if field in self.settingsDict: self.name = self.settingsDict[field]; break
        #if not self.name: self.name = os.path.basename( self.sourceFolder )
        #if not self.name: self.name = os.path.basename( self.sourceFolder[:-1] ) # Remove the final slash
        #if not self.name: self.name = "uW Notes Bible"

        self.preloadDone = True
    # end of uWNotesBible.preload


    def loadMetadata( self, metadataFilepath ) -> None:
        """
        Process the metadata from the given filepath.

        Sets some class variables and puts a dictionary into self.settingsDict.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"Loading metadata from {metadataFilepath!r}" )
        self.metadataFilepath = metadataFilepath
        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        if 'uW' not in self.suppliedMetadata: self.suppliedMetadata['uW'] = {}
        self.suppliedMetadata['uW']['Manifest'] = loadYAML( metadataFilepath )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
            dPrint( 'Never', DEBUGGING_THIS_MODULE, f"\ns.sM: {self.suppliedMetadata}" )

        if self.suppliedMetadata['uW']['Manifest']:
            self.applySuppliedMetadata( 'uW' ) # Copy some to self.settingsDict
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, f"\ns.sD: {self.settingsDict}" )
    # end of uWNotesBible.loadMetadata


    def loadBook( self, BBB:BookCode ) -> None:
        """
        Load the requested book into self.books if it's not already loaded.

        NOTE: You should ensure that preload() has been called first.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"uWNotesBible.loadBook( {BBB} )" )
        if BBB in self.books: return # Already loaded
        if BBB in self.triedLoadingBook:
            logging.warning( f"We had already tried loading uW Notes {BBB} for {self.name}" )
            return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True
        if BBB in self.givenBookList:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  uWNotesBible: Loading {BBB} from {self.name} from {self.sourceFolder}…" )
            bcvBB = uWNotesBibleBook( self, BBB )
            bcvBB.load( self.possibleFilenameDict[BBB] )
            if bcvBB._rawLines:
                self.stashBook( bcvBB )
                bcvBB.validateMarkers()
            else: logging.info( f"uW Notes book {BBB} was completely blank" )
            self.availableBBBs.add( BBB )
        else: logging.info( f"uW Notes book {BBB} is not listed as being available" )
    # end of uWNotesBible.loadBook


    def _loadBookMP( self, BBB:BookCode ) -> BibleBook|None:
        """
        Multiprocessing version!
        Load the requested book if it's not already loaded (but doesn't save it as that is not safe for multiprocessing)

        Parameter is a 2-tuple containing BBB and the filename.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"loadBookMP( {BBB} )" )
        assert BBB not in self.books
        self.triedLoadingBook[BBB] = True
        if BBB in self.givenBookList:
            if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '  ' + f"Loading {BBB} from {self.name} from {self.sourceFolder}…" )
            bcvBB = uWNotesBibleBook( self, BBB )
            bcvBB.load( self.possibleFilenameDict[BBB] )
            bcvBB.validateMarkers()
            if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Finishing loading uW Notes book {BBB}." )
            return bcvBB
        else: logging.info( f"uW Notes book {BBB} is not listed as being available" )
    # end of uWNotesBible.loadBookMP


    def loadBooks( self ) -> None:
        """
        Load all the books.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading '{self.name}' from {self.sourceFolder}…" )

        if not self.preloadDone: self.preload()

        if self.givenBookList:
            if BibleOrgSysGlobals.maxProcesses > 1: # Load all the books as quickly as possible
                if BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Loading {len(self.givenBookList)} uW Notes books using {BibleOrgSysGlobals.maxProcesses} processes…" )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various books may be interspersed." )
                BibleOrgSysGlobals.alreadyMultiprocessing = True
                with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                    results = pool.map( self._loadBookMP, self.givenBookList ) # have the pool do our loads
                    assert len(results) == len(self.givenBookList)
                    for bBook in results:
                        bBook.containerBibleObject = self # Because the pickling and unpickling messes this up
                        self.stashBook( bBook ) # Saves them in the correct order
                BibleOrgSysGlobals.alreadyMultiprocessing = False
            else: # Just single threaded
                # Load the books one by one -- assuming that they have regular Paratext style filenames
                for BBB in self.givenBookList:
                    #if BibleOrgSysGlobals.verbosityLevel>1 or BibleOrgSysGlobals.debugFlag:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  uWNotesBible: Loading {BBB} from {self.name} from {self.sourceFolder}…" )
                    self.loadBook( BBB ) # also saves it
        else:
            logging.critical( "uWNotesBible: " + f"No books to load in folder '{self.sourceFolder}'!" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.getBookList() )
        self.doPostLoadProcessing()
    # end of uWNotesBible.load
# end of class uWNotesBible



class uWNotesBibleBook( BibleBook ):
    """
    Class to load and manipulate a single uW Notes file / book.
    """

    def __init__( self, containerBibleObject:Bible, BBB:BookCode ) -> None:
        """
        Create the uW Notes Bible book object.
        """
        BibleBook.__init__( self, containerBibleObject, BBB ) # Initialise the base class
        self.objectNameString = 'uW Notes Bible Book object'
        self.objectTypeString = 'uW Notes'
    # end of uWNotesBibleBook.__init__


    def load( self, filename:str ) -> None:
        """
        Load the uW Notes Bible book from a file.

        Tries to standardise by combining physical lines into logical lines,
            i.e., so that all lines begin with a uW Notes paragraph marker.

        Uses the addLine function of the base class to save the lines.

        Note: the base class later on will try to break apart lines with a paragraph marker in the middle --
                we don't need to worry about that here.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"Loading {self.BBB} from {filename}…" )
        self.sourceFolder = self.containerBibleObject.sourceFolder
        self.filename = filename
        self.filepath = os.path.join( self.sourceFolder, filename )


        def doAddLine( originalMarker:str, original_text:str ) -> None:
            """
            Check for newLine markers within the line (if so, break the line) and save the information in our database.

            Also adjust escaped square brackets.

            Also convert ~ to a proper non-break space.
            """
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                fnPrint( DEBUGGING_THIS_MODULE, f"doAddLine( {originalMarker=}, {original_text=} )" )

            adjusted_text = original_text.replace( '\\\\*', '*' ) \
                                .replace( '\\\\[', '[' ).replace( '\\\\]', ']' ) \
                                .replace( '\\[', '[' ).replace( '\\]', ']' ) # Handle bad encoding as well (uW files have MANY inconsistencies)

            # marker, text = originalMarker, original_text.replace( '~', ' ' )
            # if '\\' in text: # Check markers inside the lines
            #     markerList = BibleOrgSysGlobals.BCVMarkers.get_marker_list_from_text( text )
            #     ix = 0
            #     for insideMarker, iMIndex, nextSignificantChar, fullMarker, characterContext, endIndex, markerField in markerList: # check paragraph markers
            #         if insideMarker == '\\': # it's a free-standing backspace
            #             loadErrors.append( f"{self.BBB} {C}:{V} Improper free-standing backspace character within line in \\{marker}: {text!r}" )
            #             logging.error( f"Improper free-standing backspace character within line after {self.BBB} {C}:{V} in \\{marker}: {text!r}" ) # Only log the first error in the line
            #             self.addPriorityError( 100, C, V, "Improper free-standing backspace character inside a line" )
            #         elif BibleOrgSysGlobals.BCVMarkers.is_newline_marker(insideMarker): # Need to split the line for everything else to work properly
            #             if ix==0:
            #                 loadErrors.append( f"{self.BBB} {C}:{V} NewLine marker {marker!r} shouldn't appear within line in \\{insideMarker}: {text!r}" )
            #                 logging.error( f"NewLine marker {marker!r} shouldn't appear within line after {insideMarker} {self.BBB}:{C} in \\{V}: {text!r}" ) # Only log the first error in the line
            #                 self.addPriorityError( 96, C, V, f"NewLine marker \\{insideMarker} shouldn't be inside a line" )
            #             thisText = text[ix:iMIndex].rstrip()
            #             self.addLine( marker, thisText )
            #             ix = iMIndex + 1 + len(insideMarker) + len(nextSignificantChar) # Get the start of the next text -- the 1 is for the backslash
            #             #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Did a split from {originalMarker}:{original_text!r} to {marker}:{thisText!r} leaving {insideMarker}:{text[ix:]!r}" )
            #             marker = insideMarker # setup for the next line
            #     if ix != 0: # We must have separated multiple lines
            #         text = text[ix:] # Get the final bit of the line
            # self.addLine( marker, text ) # Call the function in the base class to save the line (or the remainder of the line if we split it above)
            assert '\\u' not in adjusted_text, f"{originalMarker} {adjusted_text=}"

            self.addLine( originalMarker, adjusted_text ) # Call the function in the base class to save the line (or the remainder of the line if we split it above)
        # end of doAddLine


        fixErrors:list[str] = []
        lineCount = 0
        lastC, lastV = '-1', '0'
        # with open( self.filepath, 'rt', encoding='unicode_escape' ) as myFile: # Automatically closes the file when done XXX messes up '\t's
        with open( self.filepath, 'rt', encoding='utf-8' ) as myFile: # Automatically closes the file when done
            for line in myFile:
                line = line.rstrip( '\n\r' )
                lineCount += 1
                if lineCount==1 and line and line[0]==BibleOrgSysGlobals.BOM:
                    logging.info( f"loaduWNotesBibleBook: Detected Unicode Byte Order Marker (BOM) in {self.filepath}" )
                    line = line[1:] # Remove the Byte Order Marker (BOM)
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, CV, "line", line )
                assert line.count( '\t' )  == 6, f"Expected 6 tabs not {line.count(TAB)} in {filename} {line=}" # 7 fields
                assert '\\t' not in line and '\\r not in line', f"{filename} {line=}" # TSV escaped characters, but ones we don't expect
                if lineCount == 1: # Heading line
                    if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag:
                        assert line == 'Reference\tID\tTags\tSupportReference\tQuote\tOccurrence\tNote'
                    continue

                # No, we have to leave the TSV escaped characters in there until later
                # line = line.replace( '\\n', '\n' ).replace( '\\\\', '\\' ) # TSV escaped characters that could be in there
                fields = line.split( '\t' )
                assert len(fields) == 7
                ref, fieldID, tags, supportReference, quote, occurrence, note = fields
                # dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{self.BBB} {ref=} {fieldID} {tags=} {supportReference} {quote} {occurrence} {note}" )
                if not ref:
                    logging.critical( f"Missing uW TN field {self.BBB} {ref=} {fieldID} {tags=} {supportReference} {quote} {occurrence} {note}" )
                    self.countNotKept( 'notes without a reference' )
                    continue # ignore this (invalid) note
                if '\\u' in note: # e.g. \\u2013 = en-dash
                    note = note.encode('utf-8').decode('unicode_escape')
                    assert '\\u' not in note
                # Handle some common uW errors
                if '–' in ref or '—' in ref: # endash or emdash
                    logging.critical( f"Bad uW TN ref field {self.BBB} {ref=} {fieldID} {tags=} {supportReference} {quote} {occurrence} {note}" )
                    ref = ref.replace( '–', '-' ).replace( '—', '-' )
                if fieldID: self.countNotKept( 'note IDs' )
                if tags: self.countNotKept( 'note tags' )
                # Note: The ref field can contain a comma separated list
                for individualRef in ref.split( ',' ):
                    # assert individualRef.count(':') == 1, f"Invalid uW TN ref {individualRef=} from {self.BBB} {ref=} {fieldID} {tags=} {supportReference} {quote} {occurrence} {note}"
                    if individualRef.count( ':' ) == 0: # Might be something like 42:3,10, so we just have a verse number
                        # C should already be set
                        V = individualRef
                    else:
                        try: C, V = individualRef.split( ':' )
                        except ValueError: raise ValueError( f"uW TN Too many colons in {individualRef=} from {self.BBB} {lineCount} {line=}" )
                    if C=='front': C = '-1'
                    if V=='front': V = '0'
                    if C != lastC: doAddLine( 'c', C )
                    try: intC = int(C)
                    except ValueError: intC = -999
                    if (V != lastV or C != lastC) and intC > 0:
                        doAddLine( 'v', '0' if V in ('headers','intro') else V )
                    # NOTE: We don't save the ID field (nor the BBB field, of course)
                    if supportReference: doAddLine( 'm' if intC>0 else 'im', supportReference )
                    if occurrence and occurrence!='1' : # not in ('0','1')
                        if occurrence!='-1' and not occurrence.isdigit():
                            logging.critical( f"Unexpected uW TN occurrence field {self.BBB} {individualRef=} {ref=} {fieldID} {tags=} {supportReference} '{quote}' {occurrence=} (should be an integer)" )
                        doAddLine( 'pi' if intC>0 else 'ipi', occurrence )
                    if quote: doAddLine( 'q1' if intC>0 else 'iq1', quote )
                    if note: doAddLine( 'p' if intC>0 else 'ip', note )

                lastC, lastV = C, V
            #if loadErrors: self.checkResultsDictionary['Load Errors'] = loadErrors
            #if debugging: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, self._rawLines ); assert False, "We want to stop here"
        if fixErrors: self.checkResultsDictionary['Fix Text Errors'] = fixErrors
    # end of load
# end of class uWNotesBibleBook



def briefDemo() -> None:
    """
    Demonstrate reading and checking some Bible databases.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolderpath = Path( '/srv/Bibles/unfoldingWordHelps/en_tn/' )


    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nuW Notes TestA1" )
        result1 = uWNotesBibleFileCheck( testFolderpath )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "uW Notes TestA1", result1 )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nuW Notes TestA2" )
        result2 = uWNotesBibleFileCheck( testFolderpath, autoLoad=True ) # But doesn't preload books
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "uW Notes TestA2", result2 )
        #result2.loadMetadataFile( os.path.join( testFolderpath, "BooknamesMetadata.txt" ) )
        if BibleOrgSysGlobals.strictCheckingFlag:
            result2.check()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
            bibleErrors = result2.getCheckResults()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bibleErrors )
        #if BibleOrgSysGlobals.commandLineArguments.export:
            ###result2.toDrupalBible()
            #result2.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nuW Notes TestA3" )
        result3 = uWNotesBibleFileCheck( testFolderpath, autoLoad=True, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "uW Notes TestA3", result3 )
        #result3.loadMetadataFile( os.path.join( testFolderpath, "BooknamesMetadata.txt" ) )
        if BibleOrgSysGlobals.strictCheckingFlag:
            result3.check()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
            bibleErrors = result3.getCheckResults()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bibleErrors )
        if BibleOrgSysGlobals.commandLineArguments.export:
            ##result3.toDrupalBible()
            result3.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )


    if 0: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolderpath ):
            somepath = os.path.join( testFolderpath, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [folderName for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( testBCV, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nuW Notes D{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolderpath, someFolder+'/' )
                testBCV( someFolder )


    if 0: # Load and process some of our test versions
        count = 0
        for name, encoding, testFolder in (
                                        ("Matigsalug", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'BCVTest1/')),
                                        ("Matigsalug", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'BCVTest2/')),
                                        ("Exported", 'utf-8', "Tests/BOS_BCV_Export/"),
                                        ):
            count += 1
            if os.access( testFolder, os.R_OK ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nuW Notes A{count}/" )
                uWnB = uWNotesBible( testFolder, name, encoding=encoding )
                uWnB.load()
                if BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen assumed book name:", repr( uWnB.getAssumedBookName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen long TOC book name:", repr( uWnB.getLongTOCName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen short TOC book name:", repr( uWnB.getShortTOCName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen book abbreviation:", repr( uWnB.getBooknameAbbreviation( 'GEN' ) ) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, uWnB )
                if BibleOrgSysGlobals.strictCheckingFlag:
                    uWnB.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
                    bcbibleErrors = uWnB.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bcbibleErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    ##uWnB.toDrupalBible()
                    uWnB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                    newObj = BibleOrgSysGlobals.unpickleObject( BibleOrgSysGlobals.makeSafeFilename(name) + '.pickle', os.path.join( "BOSOutputFiles/", "BOS_Bible_Object_Pickle/" ) )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "newObj is", newObj )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testFolder}' is not readable on this computer." )
#end of uWNotesBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolderpath = Path( '/srv/Bibles/unfoldingWordHelps/en_tn/' )

    # Demo our YAML loading
    for j, testFilepath in enumerate( (
                        '/srv/Bibles/Original languages/UHB/manifest.yaml',
                        '/srv/Bibles/Original languages/UGNT/manifest.yaml',
                        '/srv/Bibles/unfoldingWordHelps/en_ta/manifest.yaml',
                        '/srv/Bibles/unfoldingWordHelps/en_ta/intro/toc.yaml',
                        '/srv/Bibles/unfoldingWordHelps/en_ta/intro/config.yaml',
                        '/srv/Bibles/unfoldingWordHelps/en_tn/manifest.yaml',
                        '/srv/Bibles/unfoldingWordHelps/en_tw/manifest.yaml',
                        '/srv/Bibles/English translations/unfoldingWordVersions/en_ult/manifest.yaml',
                        '/srv/Bibles/English translations/unfoldingWordVersions/en_ult/media.yaml',
                        '/srv/Bibles/English translations/unfoldingWordVersions/en_ust/manifest.yaml',
                        '/srv/Bibles/English translations/unfoldingWordVersions/en_ust/media.yaml',
                        '/srv/Bibles/unfoldingWordLexicons/en_ugl/manifest.yaml',
                        '/srv/Bibles/unfoldingWordLexicons/en_uhal/manifest.yaml',
                        ), start=1 ):
        yamlResult = loadYAML( testFilepath )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Y{j}/ {testFilepath} gave ({len(yamlResult)}) {yamlResult.keys()}")


    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nuW Notes TestA1" )
        result1 = uWNotesBibleFileCheck( testFolderpath )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "uW Notes TestA1", result1 )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nuW Notes TestA2" )
        result2 = uWNotesBibleFileCheck( testFolderpath, autoLoad=True ) # But doesn't preload books
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "uW Notes TestA2", result2 )
        #result2.loadMetadataFile( os.path.join( testFolderpath, "BooknamesMetadata.txt" ) )
        if BibleOrgSysGlobals.strictCheckingFlag:
            result2.check()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
            bibleErrors = result2.getCheckResults()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bibleErrors )
        #if BibleOrgSysGlobals.commandLineArguments.export:
            ###result2.toDrupalBible()
            #result2.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nuW Notes TestA3" )
        result3 = uWNotesBibleFileCheck( testFolderpath, autoLoad=True, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "uW Notes TestA3", result3 )
        #result3.loadMetadataFile( os.path.join( testFolderpath, "BooknamesMetadata.txt" ) )
        for BBB in ('GEN','RUT','JN3'):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} 1:1 gCVD", result3.getContextVerseData( (BBB,'1','1','') ) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} 1:1 gVDL", result3.getVerseDataList( (BBB,'1','1','') ) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} 1:1 gVT", result3.getVerseText( (BBB,'1','1','') ) )
        if BibleOrgSysGlobals.strictCheckingFlag:
            result3.check()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
            bibleErrors = result3.getCheckResults()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bibleErrors )
        if BibleOrgSysGlobals.commandLineArguments.export:
            ##result3.toDrupalBible()
            result3.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )


    if 0: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolderpath ):
            somepath = os.path.join( testFolderpath, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [folderName for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( testBCV, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nuW Notes D{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolderpath, someFolder+'/' )
                testBCV( someFolder )


    if 0: # Load and process some of our test versions
        count = 0
        for name, encoding, testFolder in (
                                        ("Matigsalug", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'BCVTest1/')),
                                        ("Matigsalug", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'BCVTest2/')),
                                        ("Exported", 'utf-8', "Tests/BOS_BCV_Export/"),
                                        ):
            count += 1
            if os.access( testFolder, os.R_OK ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nuW Notes A{count}/" )
                uWnB = uWNotesBible( testFolder, name, encoding=encoding )
                uWnB.load()
                if BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen assumed book name:", repr( uWnB.getAssumedBookName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen long TOC book name:", repr( uWnB.getLongTOCName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen short TOC book name:", repr( uWnB.getShortTOCName( 'GEN' ) ) )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Gen book abbreviation:", repr( uWnB.getBooknameAbbreviation( 'GEN' ) ) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, uWnB )
                if BibleOrgSysGlobals.strictCheckingFlag:
                    uWnB.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
                    bcbibleErrors = uWnB.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bcbibleErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    ##uWnB.toDrupalBible()
                    uWnB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                    newObj = BibleOrgSysGlobals.unpickleObject( BibleOrgSysGlobals.makeSafeFilename(name) + '.pickle', os.path.join( "BOSOutputFiles/", "BOS_Bible_Object_Pickle/" ) )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "newObj is", newObj )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nSorry, test folder '{testFolder}' is not readable on this computer." )
# end of uWNotesBible.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of uWNotesBible.py
