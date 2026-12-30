#!/usr/bin/env -S uv run
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MPL-2.0
#
# BibleOrgSysGlobals.py
#
# Module handling Global variables for our Bible Organisational System
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module handling global variables
    and some useful general functions.

Contains functions:
    setupLoggingToFile( PROGRAM_NAME, PROGRAM_VERSION, loggingFolderpath=None )
    addConsoleLogging()
    addLogfile( projectName, folderName=None )
    removeLogfile( projectHandler )

    findHomeFolderpath()
    findUsername()

    getLatestPythonModificationDate()

    makeSafeFilename( someName )
    makeSafeXML( someString )
    makeSafeString( someString )
    removeAccents( someString )

    backupAnyExistingFile( filenameOrFilepath, numBackups=1 )
    peekIntoFile( filenameOrFilepath, folderName=None, numLines=1 )

    totalSize( obj, handlers={} )

    fileCompare( filename1, filename2, folder1=None, folder2=None, printFlag=True, exitCount=10 )
    fileCompareUSFM( filename1, filename2, folder1=None, folder2=None, printFlag=True, exitCount=10 )
    fileCompareXML( filename1, filename2, folder1=None, folder2=None, printFlag=True, exitCount=10, ignoreWhitespace=True )

    elementStr( element )
    checkXMLNoAttributes( element, locationString, idString=None )
    checkXMLNoText( element, locationString, idString=None )
    checkXMLNoTail( element, locationString, idString=None )
    checkXMLNoSubelements( element, locationString, idString=None )
    checkXMLNoSubelementsWithText( element, locationString, idString=None )
    getFlattenedXML( element, locationString, idString=None, level=0 )
    isBlank( elementText )

    applyStringAdjustments( original_text:str, adjustmentList )
    stripWordEndsPunctuation( wordToken:str )
    removeStringEndings( original_text:str, endingsList )
    rreplace( s:str, old:str, new:str, num:int ) -> str

    pickleObject( theObject, filename, folderName=None )
    unpickleObject( filename, folderName=None )

    setup( PROGRAM_NAME, PROGRAM_VERSION, loggingFolder=None )

    setVerbosity( verbosityLevelParameter )
    vPrint( level:str, debuggingThatModule:bool/int, *args, **kwargs )
    dPrint( level:str, debuggingThatModule:bool/int, *args, **kwargs )
    fnPrint( debuggingThatModule:bool/int, *args, **kwargs )
    introduceProgram( name:str, PROGRAM_NAME_VERSION:str, LAST_MODIFIED_DATE:str ) -> None:

    setDebugFlag( newValue=True )
    setStrictCheckingFlag( newValue=True )

    addStandardOptionsAndProcess( parserObject )
    printAllGlobals( indent=None )

    closedown( PROGRAM_NAME, PROGRAM_VERSION )

    fullDemo()

HOUSE STYLE for vPrint/dPrint/fnPrint call sites:
    Python evaluates call arguments eagerly, so dPrint( 'Info', DTM, f'{expensive!r}' )
        builds the f-string even when nothing will be printed. All call sites should
        therefore be wrapped in an exact-condition guard (see Misc/addPrintGuards.py):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag \
            or BibleOrgSysGlobals.verbosityLevel >= 3:
                dPrint( 'Info', DEBUGGING_THIS_MODULE, f'{expensive!r}' )
        dPrint guard: if (increaseArg) or debugFlag or verbosityLevel >= levelNum
        vPrint guard: if (increaseArg) or verbosityLevel >= levelNum
        fnPrint guard: if (increaseArg) or debugFlag
    Alternatively, vPrint/dPrint (but not fnPrint) resolve CALLABLE arguments lazily,
        i.e., dPrint( 'Info', DTM, lambda: f'{expensive!r}' ) only builds the f-string
        if the message is actually printed.

CHANGELOG:
    2023-09-28 Fixed preloadCommonData() to not create new variables
    2023-10-11 Raised XMLError on XML errors (rather than assert False, "We want to stop here")
    2024-06-14 Print more info for failed pickles
    2025-05-07 Remove loadedBibleBooksCodes (because we now use the Rust functions)
    2025-05-31 Add useful rreplace function
    2025-11-19 Add mission critical flag to global parameters
    2026-06-06 Changed CheckXML.. functions to return True/False so can be preceded by 'assert' (then completely ignored with -OO flag)
    2026-10-06 vPrint/dPrint resolve callable (lazy) arguments only when actually printing;
                added exact-condition guards around vPrint/dPrint/fnPrint call sites
                throughout the codebase (see Misc/addPrintGuards.py) so message f-strings
                are no longer built when the message cannot print
    2026-11-18 pickleObject writes via a temporary file, so a failed or interrupted pickle
                can't leave a truncated .pickle file behind (which would look newer than its sources)
    2026-12-29 The CheckXML.. functions also count what isn't kept when a file is loaded
    2026-12-30 Added getWorkerSettings() and setWorkerSettings() for multiprocessing workers
"""
import sys
import logging
import re
import os.path
from pathlib import Path
import pickle
from datetime import datetime
import unicodedata
from typing import Any
from argparse import ArgumentParser, Namespace
import configparser

# pwd:Optional[Any] # Should be Module
try: import pwd
except ImportError:
    pwd = None
    import getpass

from BibleOrgSys.Internals.NotKept import countNotKept, countNotKeptAttribute, countNotKeptElement, plainXMLName

# Rust implementations for better memory usage and speed (drop-in replacements with camelCase API)
from bible_organisational_system import set_rust_verbosity, set_rust_debug, set_rust_strict_checking, set_rust_mission_critical

# Other venvs can use this source (as an editable install) but still have older builds of the Rust modules,
#   so check the versions here rather than failing later with a puzzling AttributeError
def _checkRustModuleVersions() -> None:
    from importlib.metadata import version, PackageNotFoundError
    for packageName, folderName, minimumVersion in ( ('usfm_markers_py','usfm_markers_py',(0,4,0)),
                                                     ('bibleorgsys_rust','bible_organisational_system',(0,5,0)) ):
        try: installedVersion = version( packageName )
        except PackageNotFoundError: continue # Perhaps built in some other way
        if tuple( int(part) for part in re.findall( r'\d+', installedVersion )[:3] ) < minimumVersion:
            raise ImportError( f"BibleOrgSys needs {packageName} {'.'.join(str(n) for n in minimumVersion)} or later, but {installedVersion} is installed in {sys.prefix}: "
                               f"rebuild it with 'maturin develop --release' in BibleOrgSys/Rust/{folderName} (with this venv active)" )
_checkRustModuleVersions()

# OBD's own Rust extension keeps a separate copy of the strict-checking static,
# so it needs its own toggle too (only available where openbibledata_rust is installed).
try:
    import openbibledata_rust
except ImportError: # Not installed (e.g., using BibleOrgSys for non-OBD purposes)
    openbibledata_rust = None


BOOKLIST_OT39 = [ 'GEN', 'EXO', 'LEV', 'NUM', 'DEU', 'JOS', 'JDG', 'RUT', 'SA1', 'SA2', 'KI1', 'KI2', 'CH1', 'CH2', \
        'EZR', 'NEH', 'EST', 'JOB', 'PSA', 'PRO', 'ECC', 'SNG', 'ISA', 'JER', 'LAM', 'EZE', 'DAN', \
        'HOS', 'JOL', 'AMO', 'OBA', 'JNA', 'MIC', 'NAH', 'HAB', 'ZEP', 'HAG', 'ZEC', 'MAL' ]
assert len( BOOKLIST_OT39 ) == 39
BOOKLIST_NT27 = [ 'MAT', 'MRK', 'LUK', 'JHN', 'ACT', 'ROM', 'CO1', 'CO2', 'GAL', 'EPH', 'PHP', 'COL', \
        'TH1', 'TH2', 'TI1', 'TI2', 'TIT', 'PHM', 'HEB', 'JAM', 'PE1', 'PE2', 'JN1', 'JN2', 'JN3', 'JDE', 'REV' ]
assert len( BOOKLIST_NT27 ) == 27
BOOKLIST_66 = BOOKLIST_OT39 + BOOKLIST_NT27
assert len( BOOKLIST_66 ) == 66
BOOKLIST_DC15 = ['GES','LES', 'TOB', 'JDT', 'ESA', 'WIS', 'SIR', 'BAR', 'LJE', 'PAZ', 'SUS', 'BEL', 'MAN', 'MA1','MA2' ]
assert len( BOOKLIST_DC15 ) == 15
BOOKLIST_81 = BOOKLIST_OT39 + BOOKLIST_DC15 + BOOKLIST_NT27
assert len( BOOKLIST_81 ) == 81
BOOKLIST_DC22 = ['GES','LES', 'ESG', 'TOB', 'JDT', 'ESA', 'WIS', 'SIR', 'BAR', 'LJE', 'PAZ', 'SUS', 'BEL', 'MAN', 'MA1','MA2','MA3','MA4', 'DNG', 'PS2','PSS', 'LAO' ]
assert len( set( BOOKLIST_DC22 ) ) == len( BOOKLIST_DC22 ) # No duplicates
assert len( BOOKLIST_DC22 ) == 22
BOOKLIST_88 = BOOKLIST_OT39 + BOOKLIST_DC22 + BOOKLIST_NT27
assert len( BOOKLIST_88 ) == 88


LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "BibleOrgSysGlobals"
PROGRAM_NAME = "BibleOrgSys (BOS) Globals"
PROGRAM_VERSION = '1.01'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False
errorOnXMLWarning = False # Used for XML debugging


# Global variables
#=================

# Online settings
SUPPORT_SITE_NAME = 'Freely-Given.org'
SUPPORT_SITE_URL = f'https://{SUPPORT_SITE_NAME}/'
DISTRIBUTABLE_RESOURCES_URL = f'{SUPPORT_SITE_URL}Software/BibleOrganisationalSystem/DistributableResources/'

PICKLED_BIBLE_VERSION = '1' # Must be incremented if Bible internals get changed
SAVED_BIBLE_VERSION = 1 # For Bibles saved with InternalBible.pickle() and pickleFast() -- also must be incremented if Bible internals get changed
    # (Any files without a version number were saved before December 2026, and are the same as version 1)


programStartTime = datetime.now()
commandLineArguments = Namespace()

strictCheckingFlag = debugFlag = missionCriticalFlag = False
prependBOMFlag = True
maxProcesses = 1
alreadyMultiprocessing = False # Not used in this module, but set to prevent multiple levels of multiprocessing (illegal)
verbosityLevel = 2
verbosityString = 'Normal'


##########################################################################################################


COMMONLY_IGNORED_FOLDERS = '.hg', '.git','.gitignore','.github', '__MACOSX' # Used when searching for Bibles
if DEBUGGING_THIS_MODULE:
    LOGGING_NAME_DICT = {logging.DEBUG:'DEBUG', logging.INFO:'INFO', logging.WARNING:'WARNING', logging.ERROR:'ERROR', logging.CRITICAL:'CRITICAL'}


LARGE_DUMMY_VALUE = 999_999 # Some number bigger than the number of characters in a line
NL = '\n' # Can't use backslash inside f-strings
BOM = '\ufeff' # = chr(65279) -- Unicode Byte Order Marker


# Some language independent punctuation help
OPENING_SPEECH_CHARACTERS = """“«"‘‹¿¡""" # } The length and order of these
CLOSING_SPEECH_CHARACTERS = """”»"’›?!""" # }  two strings must match
assert len(OPENING_SPEECH_CHARACTERS) == len(CLOSING_SPEECH_CHARACTERS)
MATCHING_OPENING_CHARACTERS = {'(':')', '[':']', '{':'}', '<':'>', '<<':'>>', '“':'”', '‘':'’', '«':'»', '‹':'›', '¿':'?', '¡':'!', }
MATCHING_CLOSING_CHARACTERS = {')':'(', ']':'[', '}':'{', '>':'<', '>>':'<<', '”':'“', '’':'‘', '»':'«', '›':'‹', '?':'¿', '!':'¡', }
assert len(MATCHING_OPENING_CHARACTERS) == len(MATCHING_CLOSING_CHARACTERS)
MATCHING_CHARACTERS = {'(':')',')':'(', '[':']',']':'[', '{':'}','}':'{', '<':'>','>':'<', '<<':'>>','>>':'<<',
                      '“':'”','”':'“', '‘':'’','’':'‘', '«':'»','»':'«', '‹':'›','›':'‹', '¿':'?','?':'¿', '¡':'!','!':'¡', }
assert len(MATCHING_OPENING_CHARACTERS) + len(MATCHING_CLOSING_CHARACTERS) == len(MATCHING_CHARACTERS)

LEADING_WORD_PUNCT_CHARS = """“«„"‘¿¡‹'([{<"""
for o_char in OPENING_SPEECH_CHARACTERS: assert o_char in LEADING_WORD_PUNCT_CHARS
MEDIAL_WORD_PUNCT_CHARS = '-'
DASH_CHARS = '–—' # en-dash and em-dash
TRAILING_WORD_PUNCT_CHARS = """,.”»"’›'?)!;:]}>%…—।""" # Last one is from Hindi: DEVANAGARI DANDA / purna viram
for c_char in CLOSING_SPEECH_CHARACTERS: assert c_char in TRAILING_WORD_PUNCT_CHARS
TRAILING_WORD_END_CHARS = ' ' + TRAILING_WORD_PUNCT_CHARS
ALL_WORD_PUNCT_CHARS = LEADING_WORD_PUNCT_CHARS + MEDIAL_WORD_PUNCT_CHARS + DASH_CHARS + TRAILING_WORD_PUNCT_CHARS
MAX_NESTED_QUOTE_LEVELS = 5

##import unicodedata
#BibleOrgSysGlobals.printUnicodeInfo( LEADING_WORD_PUNCT_CHARS, "LEADING_WORD_PUNCT_CHARS" )
#BibleOrgSysGlobals.printUnicodeInfo( TRAILING_WORD_PUNCT_CHARS, "TRAILING_WORD_PUNCT_CHARS" )


ALLOWED_ORGANISATIONAL_TYPES = ( 'edition', 'revision', 'translation', 'original', ) # NOTE: The order is important here


##########################################################################################################
#
# Readable folder paths (Writeable ones are further down)
BOS_SOURCE_BASE_FOLDERPATH = Path( __file__ ).parent.resolve() # Folder containing this file
#dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BOS_SOURCE_BASE_FOLDERPATH = {BOS_SOURCE_BASE_FOLDERPATH}" )
BOS_DATAFILES_FOLDERPATH = BOS_SOURCE_BASE_FOLDERPATH.joinpath( 'DataFiles/' )
BOS_DERIVED_DATAFILES_FOLDERPATH = BOS_DATAFILES_FOLDERPATH.joinpath( 'DerivedFiles/' )
BOS_DISTRIBUTED_FILES_FOLDERPATH = BOS_SOURCE_BASE_FOLDERPATH.joinpath( 'DistributedFiles/' )

BOS_LIBRARY_BASE_FOLDERPATH = BOS_SOURCE_BASE_FOLDERPATH.parent # Folder above the one containing this file
#dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BOS_LIBRARY_BASE_FOLDERPATH = {BOS_LIBRARY_BASE_FOLDERPATH}" )
BOS_TESTS_FOLDERPATH = BOS_LIBRARY_BASE_FOLDERPATH.joinpath( 'Tests/' )
BOS_TEST_DATA_FOLDERPATH = BOS_TESTS_FOLDERPATH.joinpath( 'DataFilesForTests/' )

# Resources like original language lexicons should be based from this folder
# TODO: We have to fix this!!!
BADBAD_PARALLEL_RESOURCES_BASE_FOLDERPATH = BOS_LIBRARY_BASE_FOLDERPATH.parent # Two folders above the one containing this file


##########################################################################################################
#

LEVEL_NAME_DICT = { 'Quiet':1, 'Q':1,
                    'Normal':2, 'N':2,
                    'Informative':3, 'Info':3, 'I':3,
                    'Verbose':4, 'V':4,
                    'Never': 5, # Will only ever print if increaseLevel is set
                    }
def vPrint( requestedLevel:int|str, increaseLevel:bool|int, *args, **kwargs ) -> None:
    """
    verbose print -- intended for user notifications
                    (unlike the following two functions intended for programmers).

    Only print the given string, if the verbosity level is correct.

    Any argument may be a callable (e.g., lambda: f'...') in which case it is only
        called (to build the message) if the message is actually going to be printed.
        This allows expensive f-strings to be deferred in hot code paths.
    """
    # try:
    #     if 'FN:' not in args[0] and 'makeBookCVIndex' not in args[0]:
    #         print(f"vPrint( {requestedLevel=!r} {increaseLevel=!r} {args=} {kwargs=}")
    # except TypeError:
    #         print(f"vPrint( {requestedLevel=!r} {increaseLevel=!r} {args=} {kwargs=}")
    if isinstance( requestedLevel, str ):
        try: requestedLevel = LEVEL_NAME_DICT[requestedLevel]
        except KeyError: requestedLevel = 4 # default to verbose
    if debugFlag or strictCheckingFlag or DEBUGGING_THIS_MODULE: assert isinstance( requestedLevel, int )
    if increaseLevel is True: # (could also be an int)
        increaseLevel = 1 # Should always be an int now
    elif increaseLevel is False: # (could also be an int)
        increaseLevel = 0 # Should always be an int now
    if debugFlag or strictCheckingFlag or DEBUGGING_THIS_MODULE: assert isinstance( increaseLevel, int )
    # Make one or more levels more verbose if increaseLevel is set
    if increaseLevel: requestedLevel -= increaseLevel # Doesn't matter if it goes negative
    if verbosityLevel >= requestedLevel:
        # Resolve any lazy (callable) arguments only now that we know we're printing
        print( *( arg() if callable(arg) else arg for arg in args ), **kwargs )
# end of BibleOrgSysGlobals.vPrint function

def dPrint( requestedLevel:int|str, increaseLevel:bool|int, *args, **kwargs ) -> None:
    """
    debug print -- intended for debug display of internal variables.

    Only print the given string, if the verbosity level is correct.

    Automatically prints more if the global debug flag is set.

    Like vPrint, message arguments may be callables (e.g., lambda: f'...')
        which are only evaluated if the message is actually printed.
    """
    if increaseLevel is True: # (could also be an int)
        increaseLevel = 1 # Should always be an int now
    if debugFlag or strictCheckingFlag or DEBUGGING_THIS_MODULE: assert isinstance( increaseLevel, int )
    if debugFlag: increaseLevel += 1
    vPrint( requestedLevel, increaseLevel, *args, **kwargs )
# end of BibleOrgSysGlobals.dPrint function

def fnPrint( increaseLevel:bool|int, *args, **kwargs ) -> None:
    """
    function print -- intended only for function introduction notifications
                        for debugging of programme flow.

    Only print the given string, if the verbosity level is correct.

    NOTE: Callable arguments are resolved EAGERLY here (so the 'FN:' prefix
        and '…' decorations can be applied uniformly) --
        use an `if` guard at the call site for hot code paths.
        (Only vPrint and dPrint resolve callable arguments lazily.)
    """
    if isinstance( increaseLevel, str ):
        logging.warning( f"Bad call to fnPrint: {increaseLevel} {args=} {kwargs=}" )
        return
    if increaseLevel is True: # (could also be an int)
        increaseLevel = 1 # Should always be an int now
    if debugFlag or strictCheckingFlag or DEBUGGING_THIS_MODULE: assert isinstance( increaseLevel, int )
    if debugFlag: increaseLevel += 1
    #dPrint( 'Info', DEBUGGING_THIS_MODULE, "args1", len(args), repr(args) )
    # Resolve any callable arguments now (see docstring note)
    args = tuple( arg() if callable(arg) else arg for arg in args )
    args0 = f'FN: {args[0]}'
    if not kwargs and args \
    and isinstance( args[-1], str ) and not args[-1].endswith( '…' ):
        args = ( f'{args0}…', ) if len(args)==1 else ( args0, args[1:-1], f'{args[-1]}…', ) # Append an ellipsis
    #dPrint( 'Info', DEBUGGING_THIS_MODULE, "args2", len(args), repr(args) )
    #dPrint( 'Quiet', increaseLevel, *args, **kwargs ) # Only for debugging programme flow
    vPrint( 'Never', increaseLevel, *args, **kwargs )
# end of BibleOrgSysGlobals.fnPrint function


##########################################################################################################
#

def findHomeFolderpath() -> Path|None:
    """
    Attempt to find the path to the user's home folder and return it.
    """
    if (DEBUGGING_THIS_MODULE) or debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, "BibleOrgSysGlobals.findHomeFolderpath()" )
    possibleHomeFolders = ( os.path.expanduser('~'), os.getcwd(), os.curdir, os.pardir )
    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 3:
        dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Possible home folders = {possibleHomeFolders}" )
    for folder in possibleHomeFolders:
        thisPath = Path( folder )
        if thisPath.is_dir and os.access( folder, os.W_OK ):
            return thisPath
# end of BibleOrgSysGlobals.findHomeFolderpath


##########################################################################################################
#
# These writeable folder paths might need to be adjusted by user programs!

APP_NAME = 'BibleOrgSys'
SETTINGS_VERSION = '1.00'
BOS_HOME_FOLDERPATH = findHomeFolderpath().joinpath( f'{APP_NAME}Data/' )
if not BOS_HOME_FOLDERPATH.exists():
    os.mkdir( BOS_HOME_FOLDERPATH )

BOS_SETTINGS_FOLDERPATH = BOS_HOME_FOLDERPATH.joinpath( 'BOSSettings/' )
if not BOS_SETTINGS_FOLDERPATH.exists():
    os.mkdir( BOS_SETTINGS_FOLDERPATH )
BOS_SETTINGS_FILEPATH = BOS_SETTINGS_FOLDERPATH.joinpath( 'BibleOrgSys.ini' )
settingsData = configparser.ConfigParser()
settingsData.optionxform = lambda option: option # Force true case matches for options (default is all lower case)
settingsData['Default'] = { 'OutputBaseFolder':f'{BOS_HOME_FOLDERPATH}/' }
#dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "settingsData Default OutputFolder", settingsData['Default']['OutputFolder'] )
if BOS_SETTINGS_FILEPATH.is_file():
    settingsData.read( BOS_SETTINGS_FILEPATH )
else: # we don't seem to have a pre-existing settings file -- save our default one
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Writing default {APP_NAME} settings file v{SETTINGS_VERSION} to {BOS_SETTINGS_FILEPATH}")
    with open( BOS_SETTINGS_FILEPATH, 'wt', encoding='utf-8' ) as settingsFile: # It may or may not have previously existed
        # Put a (comment) heading in the file first
        settingsFile.write( f'# {APP_NAME} settings file v{SETTINGS_VERSION}\n' )
        settingsFile.write( f"# Originally saved {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} as {BOS_SETTINGS_FILEPATH}\n\n" )

        settingsData.write( settingsFile )
if debugFlag and DEBUGGING_THIS_MODULE:
    for section in settingsData:
        dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Settings.load: s.d main section = {section}" )

# BOS_DEFAULT_WRITEABLE_BASE_FOLDERPATH = BOS_LIBRARY_BASE_FOLDERPATH
BOS_DEFAULT_WRITEABLE_BASE_FOLDERPATH = Path( settingsData['Default']['OutputBaseFolder'] )
#dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BOS_DEFAULT_WRITEABLE_BASE_FOLDERPATH = {BOS_DEFAULT_WRITEABLE_BASE_FOLDERPATH}")

DEFAULT_WRITEABLE_LOG_FOLDERPATH = BOS_DEFAULT_WRITEABLE_BASE_FOLDERPATH.joinpath( 'BOSLogs/' )
DEFAULT_WRITEABLE_CACHE_FOLDERPATH = BOS_DEFAULT_WRITEABLE_BASE_FOLDERPATH.joinpath( 'BOSObjectCache/' )
DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH = BOS_DEFAULT_WRITEABLE_BASE_FOLDERPATH.joinpath( 'BOSOutputFiles/' )
DEFAULT_WRITEABLE_DATAFILES_FOLDERPATH = BOS_DEFAULT_WRITEABLE_BASE_FOLDERPATH.joinpath( 'BOSDataFiles/' )
DEFAULT_WRITEABLE_DERIVED_DATAFILES_FOLDERPATH = BOS_DEFAULT_WRITEABLE_BASE_FOLDERPATH.joinpath( 'BOSDerivedDataFiles/' )
DEFAULT_WRITEABLE_DOWNLOADED_RESOURCES_FOLDERPATH = BOS_DEFAULT_WRITEABLE_BASE_FOLDERPATH.joinpath( 'BOSDownloadedResources/' )


##########################################################################################################


def findUsername() -> str:
    """
    Attempt to find the current user name and return it.
    """
    if (DEBUGGING_THIS_MODULE) or debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, "BibleOrgSysGlobals.findUsername()" )
    if pwd:
        return pwd.getpwuid(os.geteuid()).pw_name
    else:
        return getpass.getuser()
# end of BibleOrgSysGlobals.findUsername


##########################################################################################################
#
# Handling logging
#

#def function_with_a_bug(params):
#    """Just sitting here to remind me how to do it"""
#    old_log_level = logging.getLogger().getEffectiveLevel()
#    logging.getLogger().setLevel( logging.DEBUG )
#    logging.debug( "Entering function_with_a_bug" )
#    logging.debug( "Params were {}", params )
#    for item in params:
#        logging.debug( "Processing {}", item )
#        result = do_something_with( item )
#        logging.debug( "Result was: {}", result )
#    logging.getLogger().setLevel( old_log_level )
## end of function_with_a_bug


loggingDateFormat = "%Y-%m-%d %H:%M"
loggingConsoleFormat = '%(levelname)s: %(message)s'
loggingShortFormat = '%(levelname)8s: %(message)s'
loggingLongFormat = '%(asctime)s %(levelname)8s: %(message)s'

def setupLoggingToFile( SHORT_PROGRAM_NAMEParameter:str, programVersionParameter:str, folderpath:Path|None=None ) -> None:
    """
    Sets up the main logfile for the program and returns the full pathname.

    Gets called from our demo() function when program starts up.
    """
    if (DEBUGGING_THIS_MODULE) or debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"BibleOrgSysGlobals.setupLoggingToFile( {SHORT_PROGRAM_NAMEParameter!r}, {programVersionParameter!r}, {folderpath!r} )" )

    filename = SHORT_PROGRAM_NAMEParameter.replace('/','-').replace(':','_').replace('\\','_') + '_log.txt'
    if folderpath is None: folderpath = DEFAULT_WRITEABLE_LOG_FOLDERPATH
    filepath = Path( folderpath, filename )

    # Create the folderpath if necessary
    if not os.access( folderpath, os.W_OK ):
        os.makedirs( folderpath ) # Works for an absolute or a relative pathname

    # Rename the existing file to a backup copy if it already exists
    backupAnyExistingFile( filepath, numBackups=4 )
    #if os.access( filepath, os.F_OK ):
        #if DEBUGGING_THIS_MODULE or __name__ == '__main__':
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"setupLoggingToFile: {filepath!r} already exists -- renaming it first!" )
        #if os.access( filepath+'.bak', os.F_OK ):
            #os.remove( filepath+'.bak' )
        #os.rename( filepath, filepath+'.bak' )

    # Now setup our new log file -- DOESN'T SEEM TO WORK IN WINDOWS!!!
    # In Windows, doesn't seem to create the log file, even if given a filename rather than a filepath
    setLevel = logging.DEBUG if debugFlag else logging.INFO
    if DEBUGGING_THIS_MODULE: # otherwise the list of strings isn't declared above
        dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"BibleOrgSysGlobals.setBasicConfig to( {filepath!r}, {setLevel}={LOGGING_NAME_DICT[setLevel]}, {loggingLongFormat!r}, {loggingDateFormat!r} )" )
    # NOTE: This call to basicConfig MUST occur BEFORE any modules make any logging calls
    #   i.e., be careful of putting executable calls at module level that might log at module load time
    logging.basicConfig( filename=filepath, level=setLevel, format=loggingLongFormat, datefmt=loggingDateFormat )

    #return filepath
# end of BibleOrgSysGlobals.setupLoggingToFile


def addConsoleLogging( consoleLoggingLevel:int|None=None ) -> None:
    """
    Adds or updates a handler to also send ERROR and higher to console (depending on verbosity).
    """
    # fnPrint( DEBUGGING_THIS_MODULE, f"BibleOrgSysGlobals.addConsoleLogging( {consoleLoggingLevel}={LOGGING_NAME_DICT[consoleLoggingLevel]} )" )

    if consoleLoggingLevel is None: # work it out for ourselves
        if verbosityLevel == 0: # Silent
            consoleLoggingLevel = logging.CRITICAL
        elif verbosityLevel == 4: # Verbose
            consoleLoggingLevel = logging.WARNING
        else: # Quiet or normal
            consoleLoggingLevel = logging.ERROR
    if DEBUGGING_THIS_MODULE: # otherwise the list of strings isn't declared above
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  addConsoleLogging setting it to {consoleLoggingLevel}={LOGGING_NAME_DICT[consoleLoggingLevel]}" )

    root = logging.getLogger()  # No param means get the root logger
    # Reuse an existing BOS console handler to avoid duplicate emissions of the same event.
    for handler in root.handlers:
        if getattr( handler, '_BOSConsoleHandler', False ):
            handler.setLevel( consoleLoggingLevel )
            handler.setFormatter( logging.Formatter( loggingConsoleFormat, None ) )
            return

    stderrHandler = logging.StreamHandler() # StreamHandler with no parameters defaults to sys.stderr
    stderrHandler.setFormatter( logging.Formatter( loggingConsoleFormat, None ) )
    stderrHandler.setLevel( consoleLoggingLevel )
    stderrHandler._BOSConsoleHandler = True
    root.addHandler(stderrHandler)
# end of BibleOrgSysGlobals.addConsoleLogging


def addLogfile( projectName:str, folderName:Path|None=None ) -> tuple[Path,logging.FileHandler]:
    """
    Adds an extra project specific log file to the logger.
    """
    if (DEBUGGING_THIS_MODULE) or debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"BibleOrgSysGlobals.addLogfile( {projectName}, {folderName} )" )

    filename = projectName + '_log.txt'
    if folderName is None: folderName = DEFAULT_WRITEABLE_LOG_FOLDERPATH
    filepath = Path( folderName, filename )

    # Create the folderName if necessary
    if not os.access( folderName, os.W_OK ):
        os.makedirs( folderName ) # Works for an absolute or a relative pathname

    # Reuse an existing handler for this file to avoid duplicate emissions of the same event.
    root = logging.getLogger()
    for handler in root.handlers:
        if isinstance( handler, logging.FileHandler ) and Path( handler.baseFilename ) == filepath:
            return filepath, handler

    # Rename the existing file to a backup copy if it already exists
    backupAnyExistingFile( filepath, numBackups=4 )

    projectHandler = logging.FileHandler( filepath )
    projectHandler.setFormatter( logging.Formatter( loggingShortFormat, loggingDateFormat ) )
    projectHandler.setLevel( logging.INFO )
    root.addHandler( projectHandler )
    return filepath, projectHandler
# end of BibleOrgSysGlobals.addLogfile


def removeLogfile( projectHandler ) -> None:
    """
    Removes the project specific logger.
    """
    if (DEBUGGING_THIS_MODULE) or debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"BibleOrgSysGlobals.removeLogfile( {projectHandler} )" )

    root = logging.getLogger()  # No param means get the root logger
    if projectHandler in root.handlers:
        root.removeHandler( projectHandler )
    try:
        projectHandler.close()
    except Exception:
        pass
# end of BibleOrgSysGlobals.removeLogfile


##########################################################################################################
#

def getLatestPythonModificationDate() -> str:
    """
    Goes through the .py files in the current folder
        and tries to find the latest modification date.
    """
    if (DEBUGGING_THIS_MODULE) or debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, "getLatestPythonModificationDate()" )

    #collectedFilepaths = []
    latestYYYY, latestMM, latestDD = 1999, 0, 0
    startFolderpath = Path( __file__ ).parent
    for folderpath in (startFolderpath,
                       startFolderpath.joinpath( 'Internals/'),
                       startFolderpath.joinpath( 'InputOutput/'),
                       startFolderpath.joinpath( 'Reference/'),
                       startFolderpath.joinpath( 'Formats/'),
                       startFolderpath.joinpath( 'OriginalLanguages/'),
                       startFolderpath.joinpath( 'Online/'),
                       startFolderpath.joinpath( 'Misc/'),
                       ):
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"folderpath = '{folderpath}'" )
        searchString = 'LAST_MODIFIED_DATE = '
        for filename in os.listdir( folderpath ):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"filename = '{filename}'" )
            filepath = folderpath.joinpath( filename )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"filepath = '{filepath}'" )
            if filepath.is_file() and filepath.name.endswith( '.py' ):
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Checking '{filepath}' …" )
                with open( filepath, 'rt', encoding='utf-8' ) as pythonFile:
                    for line in pythonFile:
                        if line.startswith( searchString ):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, filepath, line )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, filepath )
                            lineBit = line[len(searchString):]
                            if '#' in lineBit: lineBit = lineBit.split('#',1)[0]
                            if lineBit[-1]=='\n': lineBit = lineBit[:-1] # Removing trailing newline character
                            lineBit = lineBit.replace("'",'').replace('"','').strip()
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'  {lineBit!r}' )
                            lineBits = lineBit.split( '-' )
                            assert len(lineBits) == 3 # YYYY MM DD
                            YYYY, MM, DD = int(lineBits[0]), int(lineBits[1]), int(lineBits[2])
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '  ', YYYY, MM, DD )
                            if YYYY > latestYYYY:
                                latestYYYY, latestMM, latestDD = YYYY, MM, DD
                                #collectedFilepaths.append( (filepath,lineBit) )
                            elif YYYY==latestYYYY and MM>latestMM:
                                latestMM, latestDD = MM, DD
                                #collectedFilepaths.append( (filepath,lineBit) )
                            elif YYYY==latestYYYY and MM==latestMM and DD>latestDD:
                                latestDD = DD
                                #collectedFilepaths.append( (filepath,lineBit) )
                            break
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, latestYYYY, latestMM, latestDD ); assert False, "We want to stop here"
    return f'{latestYYYY}-{latestMM:02}-{latestDD:02}'
# end of BibleOrgSysGlobals.getLatestPythonModificationDate


##########################################################################################################
#

def printUnicodeInfo( text:str, description:str ) -> None:
    """
    """
    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
        dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{description}:" )
    for j,char in enumerate(text):
        if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{j:2} {ord(char):04x} {unicodedata.name(char)} {char!r}"
                f"   (cat={unicodedata.category(char)} bid={unicodedata.bidirectional(char)} comb={unicodedata.combining(char)} mirr={unicodedata.mirrored(char)})" )

##########################################################################################################
#
# Make a string safe if it's going to be used as a filename
#
#       We don't want a malicious user to be able to gain access to the filesystem
#               by putting a filepath into a filename string.

def makeSafeFilename( someName:str ) -> str:
    """
    Replaces potentially unsafe characters in a name to make it suitable for a filename.

    NOTE: This leaves spaces as they were.
    """
    return someName.replace('/','-') \
        .replace('\\','_BACKSLASH_').replace(':','_COLON_').replace(';','_SEMICOLON_') \
        .replace('#','_HASH_').replace('?','_QUESTIONMARK_').replace('*','_ASTERISK_') \
        .replace('<','_LT_').replace('>','_GT_')
# end of BibleOrgSysGlobals.makeSafeFilename


##########################################################################################################
#
# Make a string safe if it could be used in an XML document
#

def makeSafeXML( someString:str ) -> str:
    """
    Replaces special characters in a string to make it for XML.
    """
    return someString.replace('&','&amp;').replace('"','&quot;').replace('<','&lt;').replace('>','&gt;')
# end of BibleOrgSysGlobals.makeSafeXML


##########################################################################################################
#
# Make a string safe if it could be used in an HTML or other document
#
#       We don't want a malicious user to be able to gain access to the system
#               by putting system commands into a string that's then used in a webpage or something.

_MAKE_SAFE_STRING_CACHE = {}  # Memo results: the effective input set on a build is tiny (version names/abbreviations), and this is called millions of times per build.

def makeSafeString( someString:str ) -> str:
    """
    Replaces potentially unsafe characters in a string to make it safe for display.
    """
    #return someString.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
    try:
        return _MAKE_SAFE_STRING_CACHE[someString]
    except KeyError:
        result = someString.replace('<','_LT_').replace('>','_GT_')
        if len(_MAKE_SAFE_STRING_CACHE) < 10_000: # avoid unbounded growth on oddball inputs
            _MAKE_SAFE_STRING_CACHE[someString] = result
        return result
# end of BibleOrgSysGlobals.makeSafeString


##########################################################################################################
#
# Remove accents

ACCENT_DICT = { 'À':'A','Á':'A','Â':'A','Ã':'A','Ä':'A','Å':'A','Ă':'A','Ą':'A', 'Æ':'AE',
              'Ç':'C','Ć':'C','Ĉ':'C','Ċ':'C','Č':'C',
              'Ð':'D','Ď':'D','Đ':'D',
              'È':'E','É':'E','Ê':'E','Ë':'E','Ē':'E','Ĕ':'E','Ė':'E','Ę':'E','Ě':'E',
              'Ĝ':'G','Ğ':'G','Ġ':'G','Ģ':'G',
              'Ì':'I','Í':'I','Î':'I','Ï':'I',
              'Ñ':'N',
              'Ò':'O','Ó':'O','Ô':'O','Õ':'O','Ö':'O','Ø':'O',
              'Ù':'U','Ú':'U','Û':'U','Ü':'U',
              'Ý':'Y',
              'à':'a','á':'a','â':'a','ã':'a','ä':'a','å':'a','ā':'a','ă':'a','ą':'a', 'æ':'ae',
              'ç':'c','ć':'c','ĉ':'c','ċ':'c','č':'c',
              'ð':'d','ď':'d','đ':'d',
              'è':'e','é':'e','ê':'e','ë':'e','ē':'e','ĕ':'e','ė':'e','ę':'e','ě':'e',
              'ģ':'g','ğ':'g','ġ':'g',
              'ì':'i','í':'i','î':'i','ï':'i',
              'ñ':'n',
              'ò':'o','ó':'o','ô':'o','õ':'o','ö':'o','ø':'o',
              'ù':'u','ú':'u','û':'u','ü':'u',
              'ý':'y','ÿ':'y',
              }

_ACCENT_TRANS = str.maketrans( ACCENT_DICT )

def removeAccents( someString:str ) -> str:
    """
    Remove accents from the string and return it (used for fuzzy matching)

    Not that this doesn't remove Hebrew vowel pointing.
    """
    # Try 1
    #return unicodedata.normalize('NFKD', someString).encode('ASCII', 'ignore')

    # Try 2
    #resultString = ''
    #for someChar in someString:
        #desc = unicodedata.name( someChar )
        #cutoff = desc.find( ' WITH ' )
        ##if cutoff != -1:
            ##desc = desc[:cutoff]
        #resultString += someChar if cutoff==-1 else unicodedata.lookup( desc[:cutoff] )
    #return resultString

    # The next two use our ACCENT_DICT above
    # Try 3
    #resultString = ''
    #for someChar in someString:
        #resultString += ACCENT_DICT[someChar] if someChar in ACCENT_DICT else someChar
    #return resultString

    # Try 4
    return someString.translate( _ACCENT_TRANS )
# end of BibleOrgSysGlobals.removeAccents


##########################################################################################################
#
# Make a backup copy of a file that's about to be written by renaming it
#   Note that this effectively "deletes" the file.

def backupAnyExistingFile( filenameOrFilepath:Path|str, numBackups:int=1, extension:str='bak' ) -> None:
    """
    Make a backup copy/copies of a file if it exists.
    """
    if (DEBUGGING_THIS_MODULE) or debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"backupAnyExistingFile( {filenameOrFilepath!r}, {numBackups}, {extension!r} )" )
    if debugFlag and DEBUGGING_THIS_MODULE:
        assert not str(filenameOrFilepath).lower().endswith( '.bak' )

    if extension[0] != '.': extension = '.' + extension
    for n in range( numBackups, 0, -1 ): # e.g., 4,3,2,1
        source = str(filenameOrFilepath) + ('' if n==1 else (extension + ('' if n<3 else str(n-1))))
        destination = str(filenameOrFilepath) + extension + ('' if n==1 else str(n))
        if os.access( source, os.F_OK ):
            if n==1 and debugFlag:
                logging.info( f"backupAnyExistingFile: {source!r} already exists -- renaming it first!" )
            try: os.replace( source, destination )
            except FileNotFoundError: pass # Another copy of this program has just renamed it
# end of BibleOrgSysGlobals.backupAnyExistingFile


##########################################################################################################
#
# Peek at the first line(s) of a file
#
# If one line is requested, returns the line (string)
# Otherwise, returns a list of lines

def peekIntoFile( filenameOrFilepath, folderName=None, numLines:int=1, encoding:str|None=None ) -> str|list[str]|None:
    """
    Reads and returns the first line of a text file as a string
        unless more than one line is requested
        in which case a list of strings is returned (including empty strings for empty lines).
    """
    if debugFlag: assert 1 <= numLines < 5
    encodingList = ['utf-8', 'iso-8859-1', 'iso-8859-15',] if encoding is None else [encoding]
    filepath = Path( folderName, filenameOrFilepath ) if folderName else filenameOrFilepath
    for tryEncoding in encodingList:
        lines = []
        try:
            with open( filepath, 'rt', encoding=tryEncoding ) as possibleBibleFile: # Automatically closes the file when done
                lineNumber = 0
                for line in possibleBibleFile:
                    lineNumber += 1
                    if line[-1]=='\n': line = line[:-1] # Removing trailing newline character
                    #dPrint( 'Never', DEBUGGING_THIS_MODULE, filenameOrFilepath, lineNumber, line )
                    if numLines==1: return line # Always returns the first line (string)
                    lines.append( line )
                    if lineNumber >= numLines: return lines # Return a list of lines
        except UnicodeDecodeError: # Could be binary or a different encoding
            #if not filepath.lower().endswith( 'usfm-color.sty' ): # Seems this file isn't UTF-8, but we don't need it here anyway so ignore it
            (logging.warning if DEBUGGING_THIS_MODULE or debugFlag else logging.info)( f"{'BibleOrgSysGlobals.' if debugFlag else ''}peekIntoFile: Seems we couldn't decode '{tryEncoding}' in {filepath}" )
# end of BibleOrgSysGlobals.peekIntoFile


##########################################################################################################
#
# For debugging, etc.

def totalSize( obj, handlers={} ):
    """
    Returns the approximate memory footprint an object and all of its contents.

    Automatically finds the contents of the following builtin containers and
    their subclasses:  tuple, list, deque, dict, set and frozenset.
    To search other containers, add handlers to iterate over their contents:

        handlers = {SomeContainerClass: iter,
                    OtherContainerClass: OtherContainerClass.get_elements}

    """
    from itertools import chain

    dict_handler = lambda d: chain.from_iterable(d.items())
    all_handlers = {tuple: iter,
                    list: iter,
                    dict: dict_handler,
                    set: iter,
                    frozenset: iter,
                   }
    all_handlers.update(handlers)     # user handlers take precedence
    seen = set()                      # track which object id's have already been seen
    default_size = sys.getsizeof(0)       # estimate sizeof object without __sizeof__

    def sizeof(obj):
        if id(obj) in seen:       # do not double count the same object
            return 0
        seen.add(id(obj))
        s = sys.getsizeof(obj, default_size)

        if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 4:
            dPrint( 'Verbose', DEBUGGING_THIS_MODULE, s, type(obj), repr(obj) )

        for typ, handler in all_handlers.items():
            if isinstance(obj, typ):
                s += sum(map(sizeof, handler(obj)))
                break
        return s
    # end of BibleOrgSysGlobals.totalSize.sizeof function

    return sizeof(obj)
# end of BibleOrgSysGlobals.totalSize


##########################################################################################################
#
# File comparisons
#

def fileCompare( filename1, filename2, folder1=None, folder2=None, printFlag:bool=True, exitCount:int=10 ) -> bool|None:
    """
    Compare the two utf-8 files.
    """
    filepath1 = Path( folder1, filename1 ) if folder1 else filename1
    filepath2 = Path( folder2, filename2 ) if folder2 else filename2
    if verbosityLevel > 1:
        if filename1==filename2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Comparing {filename1!r} files in folders {folder1!r} and {folder2!r}…" )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Comparing files {filename1!r} and {filename2!r}…" )

    # Do a preliminary check on the readability of our files
    if not os.access( filepath1, os.R_OK ):
        logging.error( f"fileCompare: File1 {filepath1!r} is unreadable" )
        return None
    if not os.access( filepath2, os.R_OK ):
        logging.error( f"fileCompare: File2 {filepath2!r} is unreadable" )
        return None

    # Read the files into lists
    lineCount, lines1 = 0, []
    with open( filepath1, 'rt', encoding='utf-8' ) as file1:
        for line in file1:
            lineCount += 1
            if lineCount==1 and line[0]==BOM:
                if printFlag and verbosityLevel > 2:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "      fileCompare: Detected Unicode Byte Order Marker (BOM) in file1" )
                line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
            if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
            if not line: continue # Just discard blank lines
            lines1.append( line )
    lineCount, lines2 = 0, []
    with open( filepath2, 'rt', encoding='utf-8' ) as file2:
        for line in file2:
            lineCount += 1
            line = line.replace(' <verse eid','<verse eid') # TEMP .................................................................
            if lineCount==1 and line[0]==BOM:
                if printFlag and verbosityLevel > 2:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "      fileCompare: Detected Unicode Byte Order Marker (BOM) in file2" )
                line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
            if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
            if not line: continue # Just discard blank lines
            lines2.append( line )

    # Compare the length of the lists/files
    len1, len2 = len(lines1), len(lines2 )
    equalFlag = True
    if len1 != len2:
        if printFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Count of lines differ: file1={len1}, file2={len2}" )
        equalFlag = False

    # Now compare the actual lines
    diffCount = 0
    for k in range( min( len1, len2 ) ):
        if lines1[k] != lines2[k]:
            if printFlag:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {k+1}a:{lines1[k]!r} ({len(lines1[k])} chars)\n  {k+1}b:{lines2[k]!r} ({len(lines2[k])} chars)" )
            equalFlag = False
            diffCount += 1
            if diffCount > exitCount:
                if printFlag and verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"fileCompare: stopped comparing after {exitCount} mismatches" )
                break

    return equalFlag
# end of BibleOrgSysGlobals.fileCompare


def fileCompareUSFM( filename1, filename2, folder1=None, folder2=None, printFlag:bool=True, exitCount:int=10 ) -> bool|None:
    """
    Compare the two utf-8 USFM files,
        ignoring little things like \\s vs \\s1.
    """
    filepath1 = Path( folder1, filename1 ) if folder1 else filename1
    filepath2 = Path( folder2, filename2 ) if folder2 else filename2
    if verbosityLevel > 1:
        if filename1==filename2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Comparing USFM {filename1!r} files in folders {folder1!r} and {folder2!r}…" )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Comparing USFM files {filename1!r} and {filename2!r}…" )

    # Do a preliminary check on the readability of our files
    if not os.access( filepath1, os.R_OK ):
        logging.error( f"fileCompare: File1 {filepath1!r} is unreadable" )
        return None
    if not os.access( filepath2, os.R_OK ):
        logging.error( f"fileCompare: File2 {filepath2!r} is unreadable" )
        return None

    # Read the files into lists
    lineCount, lines1 = 0, []
    with open( filepath1, 'rt', encoding='utf-8' ) as file1:
        for line in file1:
            lineCount += 1
            if lineCount==1 and line[0]==BOM:
                if printFlag and verbosityLevel > 2:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "      fileCompare: Detected Unicode Byte Order Marker (BOM) in file1" )
                line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
            if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
            if not line: continue # Just discard blank lines
            lines1.append( line )
    lineCount, lines2 = 0, []
    with open( filepath2, 'rt', encoding='utf-8' ) as file2:
        for line in file2:
            lineCount += 1
            if lineCount==1 and line[0]==BOM:
                if printFlag and verbosityLevel > 2:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "      fileCompare: Detected Unicode Byte Order Marker (BOM) in file2" )
                line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
            if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
            if not line: continue # Just discard blank lines
            lines2.append( line )

    # Compare the length of the lists/files
    len1, len2 = len(lines1), len(lines2 )
    equalFlag = True
    if len1 != len2:
        if printFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Count of lines differ: file1={len1}, file2={len2}" )
        equalFlag = False

    # Now compare the actual lines
    diffCount = 0
    C, V = '-1', '-1' # So first/id line starts at -1:0
    for k in range( min( len1, len2 ) ):
        originalLine1, originalLine2 = lines1[k], lines2[k]
        adjustedLine1, adjustedLine2 = originalLine1, originalLine2
        while adjustedLine1 and adjustedLine1[-1]==' ': adjustedLine1 = adjustedLine1[:-1] # Remove the final space
        while adjustedLine2 and adjustedLine2[-1]==' ': adjustedLine2 = adjustedLine2[:-1] # Remove the final space
        if adjustedLine1.startswith( '\\c '): C = adjustedLine1[3:]
        if adjustedLine1.startswith( '\\v '): V = adjustedLine1[3:].split()[0]
        for unnumbered,numbered in ( ('mt','mt1'),('mte','mte1'), ('imt','imt1'),('imte','imte1'),
                                    ('is','is1'), ('iq','iq1'), ('io','io1'), ('ili','ili1'),
                                    ('ms','ms1'), ('s','s1'), ('li','li1'), ('q','q1'), ('pi','pi1'), ('ph','ph1'), ):
            if adjustedLine1 == '\\'+unnumbered: adjustedLine1 = '\\'+numbered
            else: adjustedLine1 = adjustedLine1.replace( '\\'+unnumbered+' ', '\\'+numbered+' ' )
            if adjustedLine2 == '\\'+unnumbered: adjustedLine2 = '\\'+numbered
            else: adjustedLine2 = adjustedLine2.replace( '\\'+unnumbered+' ', '\\'+numbered+' ' )
        if adjustedLine1 != adjustedLine2:
            if printFlag:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {C}:{V} {k+1}a:{originalLine1!r} ({len(originalLine1)} chars)\n  {C}:{V} {k+1}b:{originalLine2!r} ({len(originalLine1)} chars)" )
            equalFlag = False
            diffCount += 1
            if diffCount > exitCount:
                if printFlag and verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"fileCompare: stopped comparing after {exitCount} mismatches" )
                break

    return equalFlag
# end of BibleOrgSysGlobals.fileCompareUSFM


def fileCompareXML( filename1:str, filename2:str, folder1:str|None=None, folder2:str|None=None, printFlag:bool=True, exitCount:int=10, ignoreWhitespace:bool=True ) -> bool:
    """
    Compare the two files.
    """
    if (DEBUGGING_THIS_MODULE) or debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"BibleOrgSysGlobals.fileCompareXML( {filename1=} {filename2=} {folder1=}, {folder2=} {printFlag=} {exitCount=} {ignoreWhitespace=} )" )
    filepath1 = Path( folder1, filename1 ) if folder1 else filename1
    filepath2 = Path( folder2, filename2 ) if folder2 else filename2
    if verbosityLevel > 1:
        if filename1==filename2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Comparing XML '{filename1}' files in folders '{folder1}' and '{folder2}'…" )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Comparing XML files '{filename1}' and '{filename2}'…" )

    # Do a preliminary check on the readability of our files
    if not os.access( filepath1, os.R_OK ):
        logging.error( f"fileCompareXML: File1 {filepath1!r} is unreadable" )
        return None
    if not os.access( filepath2, os.R_OK ):
        logging.error( f"fileCompareXML: File2 {filepath2!r} is unreadable" )
        return None

    # Load the files
    from xml.etree.ElementTree import ElementTree, ParseError
    try: tree1 = ElementTree().parse( filepath1 )
    except ParseError as err:
        logging.critical( f"Unable to parse {filepath1}: {err}" )
        return None
    try: tree2 = ElementTree().parse( filepath2 )
    except ParseError as err:
        logging.critical( f"Unable to parse {filepath2}: {err}" )
        return None

    def compareElements( element1, element2 ) -> None:
        """
        """
        nonlocal diffCount, location
        if element1.tag != element2.tag:
            if printFlag:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Element tags differ ({element1.tag!r} and {element2.tag!r})" )
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "  at", location )
            diffCount += 1
            if diffCount > exitCount: return
            location.append( f"{element1.tag}/{element2.tag}" )
        else: location.append( element1.tag )
        attribs1, attribs2 = element1.items(), element2.items()
        if len(attribs1) != len(attribs2):
            if printFlag:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Number of {element1.tag} attributes differ ({len(attribs1)} and {len(attribs2)})" )
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "  at", location )
            diffCount += 1
            if diffCount > exitCount: return
        for avPair in attribs1:
            if avPair not in attribs2:
                if printFlag:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"File1 has {avPair} but not in file2 {attribs2}" )
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, "  at", location )
                diffCount += 1
                if diffCount > exitCount: return
        for avPair in attribs2:
            if avPair not in attribs1:
                if printFlag:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"File2 has {avPair} but not in file1 {attribs1}" )
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, "  at", location )
                diffCount += 1
                if diffCount > exitCount: return
        if element1.text != element2.text:
            if ignoreWhitespace:
                if element1.text is None and not element2.text.strip(): pass
                elif element2.text is None and not element1.text.strip(): pass
                elif element1.text and element2.text and element1.text.strip()==element2.text.strip(): pass
                else:
                    if printFlag:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Element text differs:\n {element1.text!r}\n {element2.text!r}" )
                        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  at", location )
                    diffCount += 1
                    if diffCount > exitCount: return
            else:
                if printFlag:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Element text differs:\n {element1.text!r}\n {element2.text!r}" )
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, "  at", location )
                diffCount += 1
                if diffCount > exitCount: return
        if element1.tail != element2.tail:
            if ignoreWhitespace:
                if element1.tail is None and not element2.tail.strip(): pass
                elif element2.tail is None and not element1.tail.strip(): pass
                elif element1.tail and element2.tail and element1.tail.strip()==element2.tail.strip(): pass
                else:
                    if printFlag:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Element tail differs:\n {element1.tail!r}\n {element2.tail!r}" )
                        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  at", location )
                    diffCount += 1
                    if diffCount > exitCount: return
            else:
                if printFlag:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Element tail differs:\n {element1.tail!r}\n {element2.tail!r}" )
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, "  at", location )
                diffCount += 1
                if diffCount > exitCount: return
        if len(element1) != len(element2):
            if printFlag:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Number of subelements differ ({len(element1)} and {len(element2)})" )
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "  at", location )
            diffCount += 1
            if diffCount > exitCount: return
        # Compare the subelements
        for j in range( min( len(element1), len(element2) ) ):
            compareElements( element1[j], element2[j] ) # Recursive call
            if diffCount > exitCount: return

    # Compare the files
    diffCount = 0
    location:list[str] = []
    compareElements( tree1, tree2 )
    if diffCount:
        if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"{diffCount if diffCount<=exitCount else 'Many'} differences discovered." )
    return diffCount==0
# end of BibleOrgSysGlobals.fileCompareXML


##########################################################################################################
#
# Validating XML fields (from element tree)
#

class XMLError( Exception ):
    pass

def elementStr( element, level:int=0 ) -> str:
    """
    Return a string representation of an element (from element tree).

    This is suitable for debugging
    """
    resultStr = f"{'Sub'*level}Element {element.tag!r}: "

    # Do attributes first
    printed = False
    for attrib,value in element.items():
        if printed: resultStr += ','
        else: resultStr += 'Attribs: '; printed = True
        resultStr += f"{attrib}={value!r}"

    if element.text is not None:
        if resultStr[-1] != ' ': resultStr += ' '
        resultStr += f"Text={element.text!r}"

    # Now do subelements
    printed = False
    for subelement in element:
        if printed: resultStr += ','
        else:
            if resultStr[-1] != ' ': resultStr += ' '
            resultStr += 'Children: '; printed = True
        resultStr += elementStr( subelement, level+1 ) # recursive call

    if element.tail is not None:
        if resultStr[-1] != ' ': resultStr += ' '
        resultStr += f"Tail={element.tail!r}"
    return resultStr
# end of BibleOrgSysGlobals.elementStr


def checkXMLNoAttributes( element, locationString, idString=None, loadErrorsDict=None ) -> bool:
    """
    Give a warning if the element contains any attributes.

    Also counts them as information that isn't kept.
    """
    for attrib in element.keys(): countNotKeptAttribute( element, attrib ) # All of them (but we only warn about the first one)
    for attrib,value in element.items():
        warningString = f"{(idString+' ') if idString else ''}Unexpected {attrib!r} XML attribute ({value}) in {locationString}"
        logging.warning( warningString )
        if loadErrorsDict is not None: loadErrorsDict.append( warningString )
        if strictCheckingFlag or debugFlag and errorOnXMLWarning:
            raise XMLError( f"Unexpected '{attrib}' attribute = '{value}' @ '{locationString}'{' id='+idString if idString else ''}" )
        return False
    return True
# end of BibleOrgSysGlobals.checkXMLNoAttributes


def checkXMLNoText( element, locationString, idString=None, loadErrorsDict=None ) -> bool:
    """
    Give an error if the element text contains anything other than whitespace.

    Also counts it as information that isn't kept.
    """
    if element.text and element.text.strip():
        countNotKept( f"pieces of text in ‘{plainXMLName( element.tag )}’ elements" )
        errorString = f"{(idString+' ') if idString else ''}Unexpected {element.text!r} XML element text in {locationString}"
        logging.error( errorString )
        if loadErrorsDict is not None: loadErrorsDict.append( errorString )
        if strictCheckingFlag or debugFlag and errorOnXMLWarning:
            raise XMLError( f"Unexpected text = '{element.text}' @ '{locationString}'{' id='+idString if idString else ''}" )
        return False
    return True
# end of BibleOrgSysGlobals.checkXMLNoText

def checkXMLNoTail( element, locationString, idString=None, loadErrorsDict=None ) -> bool:
    """
    Give a warning if the element tail contains anything other than whitespace.

    Also counts it as information that isn't kept.
    """
    if element.tail and element.tail.strip():
        countNotKept( f"pieces of text after ‘{plainXMLName( element.tag )}’ elements" )
        warningString = f"{(idString+' ') if idString else ''}Unexpected {element.tail!r} XML element tail in {locationString}"
        logging.warning( warningString )
        if loadErrorsDict is not None: loadErrorsDict.append( warningString )
        if strictCheckingFlag or debugFlag and errorOnXMLWarning:
            raise XMLError( f"Unexpected tail = '{element.tail}' @ '{locationString}'{' id='+idString if idString else ''}" )
        return False
    return True
# end of BibleOrgSysGlobals.checkXMLNoTail


def checkXMLNoSubelements( element, locationString, idString=None, loadErrorsDict=None ) -> bool:
    """
    Give an error if the element contains any sub-elements.

    Also counts them as information that isn't kept.
    """
    for subelement in element: countNotKeptElement( subelement ) # All of them (but we only report the first one)
    for subelement in element:
        errorString = f"{(idString+' ') if idString else ''}Unexpected {subelement.tag!r} XML sub-element ({subelement.text}) in {locationString}"
        (logging.critical if subelement.text else logging.error)( errorString )
        if loadErrorsDict is not None: loadErrorsDict.append( errorString )
        if strictCheckingFlag or debugFlag and errorOnXMLWarning:
            raise XMLError( f"Unexpected '{subelement.tag}' subelement @ '{locationString}'{' id='+idString if idString else ''}" )
        return False
    return True
# end of BibleOrgSysGlobals.checkXMLNoSubelements

def checkXMLNoSubelementsWithText( element, locationString, idString=None, loadErrorsDict=None ) -> bool:
    """
    Checks that the element doesn't have text AND subelements
    """
    if ( element.text and element.text.strip() ) \
    or ( element.tail and element.tail.strip() ):
        for subelement in element:
            warningString = f"{(idString+' ') if idString else ''}Unexpected {subelement.tag!r} XML sub-element ({subelement.text}) in {locationString} with text/tail {element.text.strip() if element.text else element.text}/{element.tail.strip() if element.tail else element.tail}"
            logging.warning( warningString )
            if loadErrorsDict is not None: loadErrorsDict.append( warningString )
            if strictCheckingFlag or debugFlag and errorOnXMLWarning:
                raise XMLError( f"Unexpected text '{element.text}' or tail '{element.tail}' with '{subelement.tag}' subelement @ '{locationString}'{' id='+idString if idString else ''}" )
            return False
    return True
# end of BibleOrgSysGlobals.checkXMLNoSubelementsWithText


def fixInvalidMarkerLevel( marker:str, location:str, loadErrors:list[str]|None=None ) -> str:
    """
    Some resources (e.g., the UBS Handbook Series) use numbered marker levels above what USFM3 allows,
        e.g., \\ili3, \\ili4, \\ms4, \\pi4.

    Returns the marker that the loader should store:
        - if strict checking, raises a ValueError
        - if mission critical, returns the highest valid level (e.g., ili2, ms3, pi3), i.e., the data is changed
        - otherwise, returns the marker unchanged
            (processLines() then processes it as the highest valid level, but keeps it as the original marker,
                so that it's still written by the USFM, ESFM and USX exports)
    In the last two cases, an entry is added to loadErrors (if given).

    Returns the marker unchanged if its level is already valid (or it's not a numbered marker).

    Use isNewlineMarker() to classify the returned marker.
    """
    validMarker = getValidNewlineMarkerLevel( marker )
    if validMarker is None: return marker
    if strictCheckingFlag: raise ValueError( f"{location} Invalid USFM3 marker level '\\{marker}' (highest valid level is '\\{validMarker}')" )
    if missionCriticalFlag:
        message = f"{location} Invalid USFM3 marker level '\\{marker}' changed to '\\{validMarker}'"
        logging.warning( message ) # processLines() won't see the invalid marker, so we log it here
        if loadErrors is not None: loadErrors.append( message )
        return validMarker
    # processLines() will log a warning
    if loadErrors is not None: loadErrors.append( f"{location} Invalid USFM3 marker level '\\{marker}' (highest valid level is '\\{validMarker}')" )
    return marker
# end of BibleOrgSysGlobals.fixInvalidMarkerLevel


MISSING_CV_SPACE_RE = re.compile( r'([cv])(\d[-\w]*)' )
def fixMissingChapterVerseSpace( marker:str, text:str, location:str, loadErrors:list[str]|None=None ) -> tuple[str,str]:
    """
    Fixes a chapter or verse marker with a missing space before its number, e.g., \\v24 or \\c3
        (which can't mean anything else, and otherwise the whole chapter or verse would be lost).

    This is done in all modes (unlike the guessing at other unknown markers which is only done if mission critical).

    Returns the (possibly changed) marker and text.
    """
    match = MISSING_CV_SPACE_RE.fullmatch( marker )
    if match is None: return marker, text
    newMarker, number = match.groups()
    message = f"{location} Changed '\\{marker}' to '\\{newMarker} {number}' (missing space)"
    logging.warning( message )
    if loadErrors is not None: loadErrors.append( message )
    return newMarker, f"{number} {text}" if text else number
# end of BibleOrgSysGlobals.fixMissingChapterVerseSpace


_sortedNewlineMarkers:list[str]|None = None
def checkUnknownNewlineMarker( marker:str, location:str ) -> None:
    """
    Checks an unknown newline marker (outside mission-critical mode, where it's kept unchanged)
        and raises a ValueError if it's clearly a genuine error rather than a custom marker,
        i.e., a valid marker followed by an uppercase letter, e.g., \\q1At (missing the space before 'At').

    (USFM markers are always lowercase, so custom markers like \\mt3n or \\qp in the UBS Translator's Notes are accepted.)
    """
    global _sortedNewlineMarkers
    if _sortedNewlineMarkers is None:
        import usfm_markers_py
        _sortedNewlineMarkers = sorted( usfm_markers_py.get_newline_markers_list('Combined'), key=len, reverse=True )
    for validMarker in _sortedNewlineMarkers: # Longest first
        if marker.startswith( validMarker ) and len(marker) > len(validMarker):
            if marker[len(validMarker)].isupper():
                raise ValueError( f"{location} Invalid USFM marker '\\{marker}' (probably a missing space after '\\{validMarker}')" )
            break
# end of BibleOrgSysGlobals.checkUnknownNewlineMarker


def getValidNewlineMarkerLevel( marker:str ) -> str|None:
    """
    If the marker is a newline (paragraph-level) marker with a numbered level above what USFM3 allows
        (e.g., ili3, ms4, q5), returns the highest valid level (e.g., ili2, ms3, q4), else None.

    Doesn't apply to internal markers like table cells (e.g., tc5 -- a fifth column is real data),
        or to the Door43 s5 chunk marker (which the loaders handle separately).
    """
    if marker == 's5': return None # Door43 chunk marker
    import usfm_markers_py
    validMarker = usfm_markers_py.get_valid_marker_level( marker )
    return validMarker if validMarker and usfm_markers_py.is_newline_marker( validMarker ) else None
# end of BibleOrgSysGlobals.getValidNewlineMarkerLevel


def isNewlineMarker( marker:str ) -> bool:
    """
    Returns True if the marker is a USFM newline (paragraph-level) marker,
        including numbered levels above what USFM3 allows (e.g., ili3), which fixInvalidMarkerLevel() can return.
    """
    import usfm_markers_py
    return usfm_markers_py.is_newline_marker( getValidNewlineMarkerLevel( marker ) or marker )
# end of BibleOrgSysGlobals.isNewlineMarker


def isAlternativeMarker( marker:str ) -> bool:
    """
    Returns True for ESFM alternative lines, e.g., \\zalts1 is a heading that another translation uses, or that's wanted at a different place.

    The part after zalt must be a newline marker. (USFM reserves \\z… for custom markers.)
    """
    import usfm_markers_py
    return marker.startswith( 'zalt' ) and usfm_markers_py.is_newline_marker( marker[4:] )
# end of BibleOrgSysGlobals.isAlternativeMarker


def getFlattenedXML( element, locationString, idString=None, level=0 ) -> str:
    """
    Return the XML nested inside the element as a text string.

    The last two parameters are used for handling recursion.

    Strips the tail (which often contains excess nl characters).
    """
    result = ''

    # Get attributes
    attributes = ''
    for attribName,attribValue in element.items():
        attributes = f'''{attributes+' ' if attributes else ''}{attribName}="{attribValue}"'''
    if level: # For lower levels (other than the called one) need to add the tags
        result = f"{result}<{element.tag}{f' {attributes}' if attributes else ''}>"
    elif attributes:
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "We are losing attributes here:", attributes ); assert False, "We want to stop here"
        result = f'{result}<{attributes}>'

    if element.text: result = f'{result}{element.text}'
    for subelement in element:
        result = f"{result}{getFlattenedXML( subelement, f'{subelement.tag} in {locationString}', idString, level+1 )}" # Recursive call
    if level:
        result = f'{result}</{element.tag}>'

    if element.tail:
        # Remove linefeeds and multiple spaces
        tail = element.tail.replace( '\n', '' ).replace( '    ', ' ' ).replace( '   ', ' ' ).replace( '  ', ' ' )
        while '  ' in tail: tail = tail.replace( '  ', ' ' )
        result = f'{result}{tail}'

    # dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"getFlattenedXML: Result is '{result}'" )
    return result
# end of BibleOrgSysGlobals.getFlattenedXML


def isBlank( elementText ):
    """
    Given some text from an XML element text or tail field (which might be None)
        return True if it contains nothing but spaces, newlines, or tabs, etc..

    If the text is None, returns None
    """
    # fnPrint( DEBUGGING_THIS_MODULE, f"isBlank( {elementText!r} )" )
    if elementText is None: return True
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "isspace()", elementText.isspace() )
    return elementText.isspace()
# end of BibleOrgSysGlobals.isBlank



##########################################################################################################
#
# Fixing strings
#

def applyStringAdjustments( original_text, adjustmentList ):
    """
    Applies the list of adjustments to the text and returns the new text.

    The adjustmentList is a list object containing 3-tuples with:
        1/ index where field should be found (in original_text)
        2/ findString (null for a pure insert)
        3/ replaceString (often a different length)

    For example, given "The quick brown fox jumped over the lazy brown dog."
                        012345678901234567890123456789012345678901234567890
                                  1         2         3         4         5
        applying adjustments = [(36,'lazy','fat'),(0,'The','A'),(20,'jumped','tripped'),(4,'','very '),(10,'brown','orange')]
            (note that all of the above indexes refer to the original string before any substitutions)
        gives "A very quick orange fox tripped over the fat dog."
    """
    text = original_text
    offset = 0
    for ix, findStr, replaceStr in sorted(adjustmentList): # sorted with lowest index first
        lenFS, lenRS = len(findStr), len(replaceStr)
        if debugFlag: assert text[ix+offset:ix+offset+lenFS] == findStr # Our find string must be there
        elif text[ix+offset:ix+offset+lenFS] != findStr:
            logging.error( f"applyStringAdjustments programming error -- given bad data for {original_text!r}: {adjustmentList}" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "before", repr(text) )
        text = text[:ix+offset] + replaceStr + text[ix+offset+lenFS:]
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " after", repr(text) )
        offset += lenRS - lenFS
    return text
# end of BibleOrgSysGlobals.applyStringAdjustments


def stripWordEndsPunctuation( wordToken:str ) -> str:
    """
    Remove leading and trailing punctuation from words (or strings of words).

    However, in cases like '“The people who are carrying … {the stones}'
        we don't want to remove that final brace.

    So
        “The people who are carrying … {the stones} -> The people who are carrying … {the stones}
        {the stones} -> the stones
        ‘Lord,’ -> Lord
        ‘my Lord,’ -> my Lord
        ‘You will & put & to the test.’” -> You will & put & to the test
    Returns the "clean" word.

    Note: Words like 'you(pl)' will be returned unchanged (because matching parenthesis is inside the word).
    """
    if debugFlag or strictCheckingFlag or DEBUGGING_THIS_MODULE:
        for badChar in ' \t\r\n': assert badChar not in wordToken

    # First remove matching end punctuation pairs
    for startChar,endChar in MATCHING_OPENING_CHARACTERS.items():
        #if wordToken and wordToken[0]==startChar and wordToken[-1]==endChar:
            #wordToken = wordToken[1:-1] # Remove front and back matching/opposite characters
        if wordToken.startswith(startChar) and wordToken.endswith(endChar) \
        and startChar not in wordToken[1:-1] and endChar not in wordToken[1:-1]:
            wordToken = wordToken[len(startChar):-len(endChar)] # Remove front and back matching/opposite characters
    # Now remove non-matching punctuation
    while wordToken and wordToken[0] in LEADING_WORD_PUNCT_CHARS:
        if wordToken[0] in MATCHING_CHARACTERS and MATCHING_CHARACTERS[wordToken[0]] in wordToken: break
        wordToken = wordToken[1:] # Remove leading punctuation
    while wordToken and wordToken[-1] in TRAILING_WORD_PUNCT_CHARS:
        if wordToken[-1] in MATCHING_CHARACTERS and MATCHING_CHARACTERS[wordToken[-1]] in wordToken: break
        wordToken = wordToken[:-1] # Remove trailing punctuation
    # Now remove any remaining matching end punctuation pairs
    for startChar,endChar in MATCHING_OPENING_CHARACTERS.items():
        if wordToken.startswith(startChar) and wordToken.endswith(endChar) \
        and startChar not in wordToken[1:-1] and endChar not in wordToken[1:-1]:
            wordToken = wordToken[len(startChar):-len(endChar)] # Remove front and back matching/opposite characters
    return wordToken
# end of BibleOrgSysGlobals.stripWordEndsPunctuation


def removeStringEndings( original_text:str, endingsList:list[str] ) -> str:
    """
    Go through the given list of endings (in order)
        and remove any endings from the end of the string.
    """
    newText = original_text
    for ending in endingsList:
        if newText.endswith( ending ):
            newText = newText[:-len(ending)]
    return newText
# end of BibleOrgSysGlobals.stripWordEndsPunctuation


def rreplace( s:str, old:str, new:str, num:int ) -> str:
    """
    reverse replace, i.e., replace num times starting from the end of the given string.

    Adapted from https://stackoverflow.com/questions/2556108/rreplace-how-to-replace-the-last-occurrence-of-an-expression-in-a-string
    """
    li = s.rsplit( old, num )
    return new.join( li )
# end of spellCheckEnglish.rreplace


##########################################################################################################
#
# Reloading a saved Python object from the cache
#

def pickleObject( theObject, filename, folderName=None, disassembleObjectFlag:bool=False ) -> bool:
    """
    Writes the object to a .pickle file that can be easily loaded into a Python3 program.
        If folderName is None (or missing), defaults to the default cache folderName specified above.
        Creates the folderName(s) if necessary.

    disassembleObjectFlag is used to find segfaults by pickling the object piece by piece.

    Returns True if successful.
    """
    assert theObject is not None
    assert filename
    if folderName is None: folderName = DEFAULT_WRITEABLE_CACHE_FOLDERPATH
    filepath = filename # default
    if folderName:
        if not os.access( folderName, os.R_OK ): # Make the folderName hierarchy if necessary
            os.makedirs( folderName )
        filepath = Path( folderName, filename )
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Saving object to {filepath}…" )

    if disassembleObjectFlag: # Pickles an object attribute by attribute (to help narrow down segfault)
        if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nobject', disassembleObjectFlag, dir(theObject) )
        for name in dir( theObject ):
            a = theObject.__getattribute__( name )
            t = type( a )
            ts = str( t )
            f = 'pickle' + name
            if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'attrib', name, ts )
            if '__' not in name and 'method' not in ts:
                if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
                    dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '  go' )
                if name=='books':
                    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
                        dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '  books' )
                    for bn in a:
                        if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
                            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '     ', bn )
                        b = a[bn]
                        if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
                            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, b.BBB )
                        pickleObject( b, f, folderName )
                else:
                    pickleObject( a, f, folderName, disassembleObjectFlag=True )
            else: dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '  skip' )

    # Write to a temporary file in the same folder, then rename it into place,
    #   so that a failed or interrupted pickle never leaves a truncated file at filepath
    #   (and any previous complete pickle stays untouched until the new one is complete)
    filepath = Path( filepath )
    temporaryFilepath = filepath.with_name( f'{filepath.name}.{os.getpid()}.tmp' )
    try:
        with open( temporaryFilepath, 'wb' ) as pickleOutputFile:
            try:
                pickle.dump( theObject, pickleOutputFile, pickle.HIGHEST_PROTOCOL )
            except pickle.PicklingError as err:
                logging.critical( f"BibleOrgSysGlobals: Unexpected error in pickleObject: {sys.exc_info()[0]} {err}" )
                logging.critical( f"BibleOrgSysGlobals.pickleObject: Unable to pickle into {filename}" )
                for k,v in theObject.__dict__.items(): # Adapted from https://stackoverflow.com/questions/30499341/establishing-why-an-object-cant-be-pickled
                    try: pickle.dumps(v)
                    except:
                        badAttribute = k
                        logging.critical( f"Can't pickle {badAttribute=} when pickling {type(v)} from {type(theObject)}" )
                        # break
                return False
        os.replace( temporaryFilepath, filepath ) # Atomic on the same filesystem
    finally:
        temporaryFilepath.unlink( missing_ok=True ) # Only still exists if something went wrong
    return True
# end of BibleOrgSysGlobals.pickleObject


def unpickleObject( filename, folderName=None ):
    """
    Reads the object from the file and returns it.

    NOTE: The class for the object must, of course, be loaded already (at the module level).
    """
    if (DEBUGGING_THIS_MODULE) or debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"BibleOrgSysGlobals.unpickleObject( {filename!r}, {folderName!r} )" )
    assert filename
    if folderName is None: folderName = DEFAULT_WRITEABLE_CACHE_FOLDERPATH

    filepath = Path( folderName, filename )
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading object from pickle file {filepath}…" )
    with open( filepath, 'rb') as pickleInputFile:
        return pickle.load( pickleInputFile ) # The protocol version used is detected automatically, so we do not have to specify it
# end of BibleOrgSysGlobals.unpickleObject


##########################################################################################################
#
# Default program setup routine

def setup( shortProgName:str, progVersion:str, lastModDate:str='', loggingFolderpath=None ) -> ArgumentParser:
    """
    Does the initial set-up for our scripts / programs.

    Sets up logging to a file in the default logging folderName.

    Returns the parser object
        so that custom command line parameters can be added
        then addStandardOptionsAndProcess must be called on it.
    """
    if (DEBUGGING_THIS_MODULE) or debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"BibleOrgSysGlobals.setup( {shortProgName!r}, {progVersion!r}, {lastModDate} {loggingFolderpath!r} )" )
    setupLoggingToFile( shortProgName, progVersion, folderpath=loggingFolderpath )
    logging.info( f"{shortProgName} v{progVersion} started at {programStartTime.strftime('%H:%M')}" )

    # Handle command line parameters
    parser = ArgumentParser( description=f'{shortProgName} v{progVersion} last modified {lastModDate}' )
    parser.add_argument( '--version', action='version', version=f'v{progVersion}' )
    return parser
# end of BibleOrgSysGlobals.setup


########################## ################################################################################

def setBOMFlag( prependBOMs:bool=True ) -> None:
    """
    Turn flag on or off for prepending the Unicode Byte Order Marker (BOM)
        to files being written.
    """
    global prependBOMFlag
    prependBOMFlag = prependBOMs
# end of BibleOrgSysGlobals.setBOMFlag


########################## ################################################################################
#
# Verbosity and debug settings
#

def setVerbosity( verbosityLevelParameter:str|int ) -> None:
    """
    Sets the VerbosityLevel global variable to an integer value depending on the Verbosity control.
    """
    global verbosityString, verbosityLevel

    if isinstance( verbosityLevelParameter, str ):
        if verbosityLevelParameter == 'Silent':
            verbosityString = verbosityLevelParameter
            verbosityLevel = 0
        elif verbosityLevelParameter == 'Quiet':
            verbosityString = verbosityLevelParameter
            verbosityLevel = 1
        elif verbosityLevelParameter == 'Normal':
            verbosityString = verbosityLevelParameter
            verbosityLevel = 2
        elif verbosityLevelParameter == 'Informative':
            verbosityString = verbosityLevelParameter
            verbosityLevel = 3
        elif verbosityLevelParameter == 'Verbose':
            verbosityString = verbosityLevelParameter
            verbosityLevel = 4
        else: logging.error( f"Invalid '{verbosityLevelParameter}' verbosity parameter" )

    else: # assume it's an integer
        if verbosityLevelParameter == 0:
            verbosityLevel = verbosityLevelParameter
            verbosityString = 'Silent'
        elif verbosityLevelParameter == 1:
            verbosityLevel = verbosityLevelParameter
            verbosityString = 'Quiet'
        elif verbosityLevelParameter == 2:
            verbosityLevel = verbosityLevelParameter
            verbosityString = 'Normal'
        elif verbosityLevelParameter == 3:
            verbosityLevel = verbosityLevelParameter
            verbosityString = 'Informative'
        elif verbosityLevelParameter == 4:
            verbosityLevel = verbosityLevelParameter
            verbosityString = 'Verbose'
        else: logging.error( f"Invalid '{verbosityLevelParameter}' verbosity parameter" )

    set_rust_verbosity( verbosityLevel ) # Set it for the Rust internals as well

    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 4:
        dPrint( 'Verbose', DEBUGGING_THIS_MODULE, '  Verbosity =', verbosityString )
    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 4:
        dPrint( 'Verbose', DEBUGGING_THIS_MODULE, '  VerbosityLevel =', verbosityLevel )
# end of BibleOrgSysGlobals.setVerbosity function


def introduceProgram( theirName:str, theirPROGRAM_NAME_VERSION:str, theirLastModifiedDate:str ) -> None:
    """
    Introduces the program name and version
        and maybe some modification dates if more verbose.
    """
    if verbosityLevel > 2:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'{theirPROGRAM_NAME_VERSION} last modified {theirLastModifiedDate}' )
        if theirName == '__main__':
            latestPythonModificationDate = getLatestPythonModificationDate()
            if verbosityLevel > 3 \
            or latestPythonModificationDate != theirLastModifiedDate:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  (Last BibleOrgSys code update was {latestPythonModificationDate})" )
    else:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, theirPROGRAM_NAME_VERSION )

    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, """  This program comes with ABSOLUTELY NO WARRANTY.
  It is free software, and you are welcome to redistribute it under certain conditions.
  See the Mozilla Public License 2.0 at https://mozilla.org/MPL/2.0/ for more details.
  """ )
# end of BibleOrgSysGlobals.introduceProgram function


def setDebugFlag( newValue:bool=True ) -> None:
    """
    Set the debug flag.
    """
    global debugFlag
    debugFlag = newValue
    set_rust_debug( debugFlag )
    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 4:
        dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f'  {debugFlag=}' )
# end of BibleOrgSysGlobals.setDebugFlag


def setStrictCheckingFlag( newValue:bool=True ) -> None:
    """
    See the strict checking flag.
    """
    global strictCheckingFlag
    strictCheckingFlag = newValue
    set_rust_strict_checking( strictCheckingFlag )
    if openbibledata_rust is not None: openbibledata_rust.setStrictCheckingFlag( strictCheckingFlag )
    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 4:
        dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f'  {strictCheckingFlag=}' )
# end of BibleOrgSysGlobals.setStrictCheckingFlag


def setMissionCriticalFlag( newValue:bool=True ) -> None:
    """
    Set the mission critical flag,
        i.e., try to keep going despite formatting or other errors,
            even if that means changing the data (e.g., an invalid \\ili3 becomes \\ili2).
    """
    global missionCriticalFlag
    missionCriticalFlag = newValue
    set_rust_mission_critical( missionCriticalFlag )
    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 4:
        dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f'  {missionCriticalFlag=}')
# end of BibleOrgSysGlobals.setMissionCriticalFlag


# Some global variables
USFMParagraphMarkers:list[str] = []
USFMCharacterMarkers:list[str] = []
USFMAllExpandedCharacterMarkers:list[str] = []
internal_SFMs_to_remove:list[str] = []

def preloadCommonData() -> None:
    """
    Preload common data structures (used by many modules)
        This includes BibleBooksCode and USFMMarkers
    """
    # Load Bible data sets that are globally useful
    global USFMParagraphMarkers, USFMCharacterMarkers, USFMAllExpandedCharacterMarkers, internal_SFMs_to_remove

    import usfm_markers_py
    USFMParagraphMarkers = usfm_markers_py.get_newline_markers_list( 'CanonicalText' )
    USFMParagraphMarkers.remove( 'qa' ) # This is actually a heading marker
    USFMParagraphMarkers.remove( 'qc' ) # Treat this like a heading marker also
    assert len(USFMParagraphMarkers) >= 32
    USFMCharacterMarkers = usfm_markers_py.get_character_markers_list()
    assert 'qac' in USFMCharacterMarkers
    assert len(USFMCharacterMarkers) >= 42
    USFMAllExpandedCharacterMarkers = usfm_markers_py.get_character_markers_list( expand_numberable_markers=True )
    assert len(USFMAllExpandedCharacterMarkers) >= 66
    internal_SFMs_to_remove = usfm_markers_py.get_character_markers_list( include_backslash=True, include_nested_markers=True, include_end_markers=True )
    assert len(internal_SFMs_to_remove) >= 160
    internal_SFMs_to_remove.sort( key=len, reverse=True ) # List longest first
# end of BibleOrgSysGlobals.preloadCommonData


def getWorkerSettings() -> dict[str,Any]:
    """
    Returns the current settings, ready to be given to setWorkerSettings() in a new process.
    """
    return { 'verbosityLevel':verbosityLevel, 'debugFlag':debugFlag, 'strictCheckingFlag':strictCheckingFlag,
             'missionCriticalFlag':missionCriticalFlag, 'maxProcesses':maxProcesses,
             'commandLineArguments':commandLineArguments, 'havePreloadedCommonData':bool(USFMParagraphMarkers) }
# end of BibleOrgSysGlobals.getWorkerSettings


def setWorkerSettings( workerSettings:dict[str,Any], isPoolWorker:bool=True ) -> None:
    """
    Use the settings from the main process (from getWorkerSettings()) in a new process.

    This is needed because the default since Python 3.14 (on Linux) is 'forkserver',
        so new processes start with the default settings, e.g., maxProcesses is 1.

    The workers in a multiprocessing pool aren't allowed to start their own processes
        so alreadyMultiprocessing is set for them (but they can still use threads and external programs).
    """
    global maxProcesses, alreadyMultiprocessing, commandLineArguments
    setVerbosity( workerSettings['verbosityLevel'] )
    setDebugFlag( workerSettings['debugFlag'] )
    setStrictCheckingFlag( workerSettings['strictCheckingFlag'] )
    setMissionCriticalFlag( workerSettings['missionCriticalFlag'] )
    maxProcesses = workerSettings['maxProcesses']
    alreadyMultiprocessing = isPoolWorker
    commandLineArguments = workerSettings['commandLineArguments']
    if workerSettings['havePreloadedCommonData'] and not USFMParagraphMarkers: preloadCommonData()
# end of BibleOrgSysGlobals.setWorkerSettings


def getProcessMemoryBytes() -> int|None:
    """
    Returns the memory (including any that's been swapped out) used by this process,
        or None if we can't tell (e.g., not on Linux).
    """
    try: statusText = Path( '/proc/self/status' ).read_text( encoding='utf-8' )
    except OSError: return None
    kilobytes = [int(value) for value in re.findall( r'^(?:VmRSS|VmSwap):\s+(\d+) kB', statusText, re.MULTILINE )]
    return sum(kilobytes) * 1024 if kilobytes else None
# end of BibleOrgSysGlobals.getProcessMemoryBytes


def getAvailableMemoryBytes() -> int|None:
    """
    Returns the memory that's still available to this process, allowing for any (cgroup v2) limits,
            e.g., from MemoryMax in a systemd service or from a container,
        or None if we can't tell (e.g., not on Linux).
    """
    try: availableMatch = re.search( r'^MemAvailable:\s+(\d+) kB', Path( '/proc/meminfo' ).read_text( encoding='utf-8' ), re.MULTILINE )
    except OSError: return None
    if not availableMatch: return None
    availableBytes = int( availableMatch.group(1) ) * 1024

    try: cgroupMatch = re.search( r'^0::/(.*)$', Path( '/proc/self/cgroup' ).read_text( encoding='utf-8' ), re.MULTILINE )
    except OSError: cgroupMatch = None
    if cgroupMatch:
        cgroupRootFolderpath = Path( '/sys/fs/cgroup' )
        cgroupFolderpath = cgroupRootFolderpath.joinpath( cgroupMatch.group(1) )
        while cgroupFolderpath != cgroupRootFolderpath and cgroupRootFolderpath in cgroupFolderpath.parents: # Any of the parents can have a limit
            try:
                limitText = cgroupFolderpath.joinpath( 'memory.max' ).read_text().strip()
                if limitText != 'max':
                    usedBytes = int( cgroupFolderpath.joinpath( 'memory.current' ).read_text() )
                    cacheMatch = re.search( r'^inactive_file (\d+)$', cgroupFolderpath.joinpath( 'memory.stat' ).read_text(), re.MULTILINE )
                    if cacheMatch: usedBytes -= int( cacheMatch.group(1) ) # The file cache gets freed when it's needed
                    availableBytes = min( availableBytes, max( 0, int(limitText)-usedBytes ) )
            except (OSError, ValueError): pass # This level doesn't have memory accounting
            cgroupFolderpath = cgroupFolderpath.parent
    return availableBytes
# end of BibleOrgSysGlobals.getAvailableMemoryBytes


def addStandardOptionsAndProcess( parserObject, exportAvailable:bool=False ) -> None:
    """
    Add our standardOptions to the command line parser.
    Determine multiprocessing strategy.

    Then preloads common data structures.
    """
    global commandLineArguments
    if (DEBUGGING_THIS_MODULE) or debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"BibleOrgSysGlobals.addStandardOptionsAndProcess( …, {exportAvailable} )" )

    verbosityGroup = parserObject.add_argument_group( 'Verbosity Group', 'Console verbosity controls' )
    mainVerbosityGroup = verbosityGroup.add_mutually_exclusive_group()
    mainVerbosityGroup.add_argument( '-s', '--silent', action='store_const', dest='verbose', const=0, help="output no information to the console" )
    mainVerbosityGroup.add_argument( '-q', '--quiet', action='store_const', dest='verbose', const=1, help="output less information to the console" )
    mainVerbosityGroup.add_argument( '-i', '--informative', action='store_const', dest='verbose', const=3, help="output more information to the console" )
    mainVerbosityGroup.add_argument( '-v', '--verbose', action='store_const', dest='verbose', const=4, help="output lots of information for the user" )
    EWgroup = verbosityGroup.add_mutually_exclusive_group()
    EWgroup.add_argument( '-e', '--errors', action='store_true', dest='errors', default=False, help="log errors to console" )
    EWgroup.add_argument( '-w', '--warnings', action='store_true', dest='warnings', default=False, help="log warnings and errors to console" )
    verbosityGroup.add_argument( '-d', '--debug', action='store_true', dest='debug', default=False, help="output even more information for the programmer/debugger" )
    multiprocessingGroup = parserObject.add_mutually_exclusive_group()
    multiprocessingGroup.add_argument( '-1', '--single', action='store_true', dest='single', default=False, help="don't use multiprocessing (that’s the digit one)" )
    for processLimit in range( 2, 10 ):
        multiprocessingGroup.add_argument( f'-{processLimit}', action='store_const', dest='maxProcesses', const=processLimit,
                help=f"use at most {processLimit} processes, limited by the normal calculated maximum" )
    continuationGroup = parserObject.add_argument_group( 'Continuation Group', 'Program continuation controls' )
    maincontinuationGroup = continuationGroup.add_mutually_exclusive_group()
    maincontinuationGroup.add_argument( '-c', '--strict', action='store_true', dest='strict', default=False, help="perform very strict checking of all input" )
    maincontinuationGroup.add_argument( '-m', '--mission-critical', action='store_true', dest='missionCritical', default=False, help="try to keep going despite any formatting or other errors" )
    if exportAvailable:
        parserObject.add_argument('-x', '--export', action='store_true', dest='export', default=False, help="export the data file(s)")
    commandLineArguments = parserObject.parse_args()
    #if commandLineArguments.errors and commandLineArguments.warnings:
        #parserObject.error( "options -e and -w are mutually exclusive" )

    setVerbosity( commandLineArguments.verbose if commandLineArguments.verbose is not None else 2)
    if commandLineArguments.debug: setDebugFlag()

    # Determine console logging levels
    if commandLineArguments.warnings: addConsoleLogging( logging.WARNING if not debugFlag else logging.DEBUG )
    elif commandLineArguments.errors: addConsoleLogging( logging.ERROR )
    else: addConsoleLogging( logging.CRITICAL ) # default
    if commandLineArguments.strict: setStrictCheckingFlag()
    if commandLineArguments.missionCritical: setMissionCriticalFlag()

    # Determine multiprocessing strategy
    global maxProcesses
    maxProcesses = os.cpu_count()
    if maxProcesses > 1:
        # Don't use 1-3 processes
        reservedProcesses = max( 1, maxProcesses*15//100 )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "reservedProcesses", reservedProcesses )
        maxProcesses = maxProcesses - reservedProcesses
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "maxProcesses", maxProcesses )
    if commandLineArguments.single: maxProcesses = 1
    elif commandLineArguments.maxProcesses is not None:
        maxProcesses = min( commandLineArguments.maxProcesses, maxProcesses )
    if debugFlag or DEBUGGING_THIS_MODULE:
        if maxProcesses > 1:
            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"DEBUG/SINGLE MODE: Reducing maxProcesses from {maxProcesses} down to 1" )
        maxProcesses = 1 # Limit to one process
        dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"commandLineArguments: {commandLineArguments}" )

    preloadCommonData()
# end of BibleOrgSysGlobals.addStandardOptionsAndProcess


def printAllGlobals( indent=None ) -> None:
    """
    Print all global variables (for debugging usually).
    """
    if indent is None: indent = 2
    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
        dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{' '*indent}commandLineArguments: {commandLineArguments}" )
    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
        dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{' '*indent}debugFlag: {debugFlag}" )
    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
        dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{' '*indent}maxProcesses: {maxProcesses}" )
    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
        dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{' '*indent}verbosityString: {verbosityString}" )
    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
        dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{' '*indent}verbosityLevel: {verbosityLevel}" )
    if (DEBUGGING_THIS_MODULE) or debugFlag or verbosityLevel >= 1:
        dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{' '*indent}strictCheckingFlag: {strictCheckingFlag}" )
# end of BibleOrgSysGlobals.printAllGlobals


def elapsedTime( startTime ) -> str:
    """
    Returns a formatted string containing the elapsed time since startTime.
    """
    timeElapsed = ( datetime.now() - startTime )
    seconds = timeElapsed.seconds # This is an integer
    if seconds == 0:
        return f'{timeElapsed.microseconds // 1_000} milliseconds'
    minutes = seconds / 60.0
    hours = minutes / 60.0
    if minutes > 90:
        return f'{hours:.2g} hours'.lstrip()
    if seconds > 90:
        return f'{minutes:.2g} minutes'.lstrip()
    secondsString = str(seconds)
    return secondsString + (' second' if secondsString=='1' else ' seconds')
# end of elapsedTime


def closedown( cProgName, cProgVersion ) -> None:
    """
    Does all the finishing off for the program.
    """
    msg = f"{cProgName} v{cProgVersion} finished at {datetime.now().strftime('%H:%M')} after {elapsedTime(programStartTime)}."
    logging.info( msg )
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, msg )
# end of BibleOrgSysGlobals.closedown


setVerbosity( verbosityString )
#if 0 and __name__ != '__main__':
    ## Load Bible data sets that are globally useful
    #from BibleOrgSys.Reference.BibleBooksCodes import BibleBooksCodes
    #BibleBooksCodes = BibleBooksCodes().loadData()
    #USFMParagraphMarkers = USFMMarkers.get_newline_markers_list( 'CanonicalText' )
    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, len(USFMParagraphMarkers), sorted(USFMParagraphMarkers) )
    ##for marker in ( ):
        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, marker )
        ##USFMParagraphMarkers.remove( marker )
    ## was 30 ['cls', 'li1', 'li2', 'li3', 'li4', 'm', 'mi', 'p', 'pc', 'ph1', 'ph2', 'ph3', 'ph4',
    ##    'pi1', 'pi2', 'pi3', 'pi4', 'pm', 'pmc', 'pmo', 'pmr', 'pr', 'q1', 'q2', 'q3', 'q4',
    ##    'qm1', 'qm2', 'qm3', 'qm4']
    ## now 34 ['cls', 'li1', 'li2', 'li3', 'li4', 'm', 'mi', 'nb', 'p', 'pc', 'ph1', 'ph2', 'ph3', 'ph4',
    ##    'pi1', 'pi2', 'pi3', 'pi4', 'pm', 'pmc', 'pmo', 'pmr', 'pr', 'q1', 'q2', 'q3', 'q4', 'qa', 'qc',
    ##    'qm1', 'qm2', 'qm3', 'qm4', 'qr']
    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, len(USFMParagraphMarkers), sorted(USFMParagraphMarkers) ); assert False, "We want to stop here"



def briefDemo() -> None:
    """
    Demo program to handle command line parameters
        and then demonstrate some basic functions.
    """
    introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )
    if verbosityLevel>2: printAllGlobals()

    # Demonstrate peekAtFirstLine function
    line1a = peekIntoFile( BOS_SOURCE_BASE_FOLDERPATH.joinpath( 'Bible.py' ), numLines=2 ) # Simple filename
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nBible.py starts with {line1a!r}" )
    line1b = peekIntoFile( 'README.rst', BOS_LIBRARY_BASE_FOLDERPATH, 3 ) # Filename and folderName
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"README.rst starts with {line1b!r}" )
    line1c = peekIntoFile( BOS_DATAFILES_FOLDERPATH.joinpath( 'BibleBooksCodes.xml' ) ) # Filepath
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleBooksCodes.xml starts with {line1c!r}" )

    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nFirst one made string safe: {makeSafeString( line1a[0] )!r}" )
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"First one made filename safe: {makeSafeFilename( line1a[0] )!r}" )
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Last one made string safe: {makeSafeString( line1c )!r}" )
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Last one made filename safe: {makeSafeFilename( line1c )!r}" )

    accentedString1 = 'naïve café'
    dan11 = "בִּשְׁנַ֣ת שָׁל֔וֹשׁ לְמַלְכ֖וּת יְהוֹיָקִ֣ים מֶֽלֶךְ־יְהוּדָ֑ה בָּ֣א נְבוּכַדְנֶאצַּ֧ר מֶֽלֶךְ־בָּבֶ֛ל יְרוּשָׁלִַ֖ם וַיָּ֥צַר עָלֶֽיהָ ׃"
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nRemoving accents…" )
    for accentedString in ( accentedString1, dan11, ):
        for thisAccentedString in ( accentedString, accentedString.lower(), accentedString.upper(), ):
            if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Given: {thisAccentedString}" )
            if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    removeAccents gave: {removeAccents( thisAccentedString )}" )
    for accentedChar in ACCENT_DICT:
        got = removeAccents(accentedChar)
        wanted = ACCENT_DICT[accentedChar]
        if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Given: {accentedChar!r} got {got!r}{'' if got==wanted else f' (hoped for {wanted!r})'}" )

    longText = "The quick brown fox jumped over the lazy brown dog."
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nGiven: {longText}" )
    adjustments = [(36,'lazy','fat'),(0,'The','A'),(20,'jumped','tripped'),(4,'','very '),(10,'brown','orange')]
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {longText!r}->adj->{applyStringAdjustments( longText, adjustments )!r}" )

    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nstripWordPunctuation() tests…' )
    for someText in ( '(hello', 'again', '(hello)', '"Hello"', 'there)', 'you(sg)', 'you(pl),', '(we(incl))!', '(in)front', '(in)front.', '(wow).', '(wow.)', 'it_work(s)', 'it_work(s)_now!', 'Is_','he','still','_alive?', ):
        if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {someText!r} -> {stripWordEndsPunctuation(someText)!r}" )

    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\ncpu_count", os.cpu_count() )
# end of BibleOrgSysGlobals.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )
    if verbosityLevel>2: printAllGlobals()

    # Demonstrate peekAtFirstLine function
    line1a = peekIntoFile( BOS_SOURCE_BASE_FOLDERPATH.joinpath( 'Bible.py' ), numLines=2 ) # Simple filename
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nBible.py starts with {line1a!r}" )
    line1b = peekIntoFile( 'README.rst', BOS_LIBRARY_BASE_FOLDERPATH, 3 ) # Filename and folderName
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"README.rst starts with {line1b!r}" )
    line1c = peekIntoFile( BOS_DATAFILES_FOLDERPATH.joinpath( 'BibleBooksCodes.xml' ) ) # Filepath
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleBooksCodes.xml starts with {line1c!r}" )

    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nFirst one made string safe: {makeSafeString( line1a[0] )!r}" )
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"First one made filename safe: {makeSafeFilename( line1a[0] )!r}" )
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Last one made string safe: {makeSafeString( line1c )!r}" )
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Last one made filename safe: {makeSafeFilename( line1c )!r}" )

    accentedString1 = 'naïve café'
    dan11 = "בִּשְׁנַ֣ת שָׁל֔וֹשׁ לְמַלְכ֖וּת יְהוֹיָקִ֣ים מֶֽלֶךְ־יְהוּדָ֑ה בָּ֣א נְבוּכַדְנֶאצַּ֧ר מֶֽלֶךְ־בָּבֶ֛ל יְרוּשָׁלִַ֖ם וַיָּ֥צַר עָלֶֽיהָ ׃"
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nRemoving accents…" )
    for accentedString in ( accentedString1, dan11, ):
        for thisAccentedString in ( accentedString, accentedString.lower(), accentedString.upper(), ):
            if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Given: {thisAccentedString}" )
            if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    removeAccents gave: {removeAccents( thisAccentedString )}" )
    for accentedChar in ACCENT_DICT:
        got = removeAccents(accentedChar)
        wanted = ACCENT_DICT[accentedChar]
        if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Given: {accentedChar!r} got {got!r}{'' if got==wanted else f' (hoped for {wanted!r})'}" )

    longText = "The quick brown fox jumped over the lazy brown dog."
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nGiven: {longText}" )
    adjustments = [(36,'lazy','fat'),(0,'The','A'),(20,'jumped','tripped'),(4,'','very '),(10,'brown','orange')]
    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {longText!r}->adj->{applyStringAdjustments( longText, adjustments )!r}" )

    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nstripWordPunctuation() tests…' )
    for someText in ( '(hello', 'again', '(hello)', '"Hello"', 'there)', 'you(sg)', 'you(pl),', '(we(incl))!', '(in)front', '(in)front.', '(wow).', '(wow.)', 'it_work(s)', 'it_work(s)_now!', 'Is_','he','still','_alive?', ):
        if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {someText!r} -> {stripWordEndsPunctuation(someText)!r}" )

    if (DEBUGGING_THIS_MODULE) or verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\ncpu_count", os.cpu_count() )
# end of BibleOrgSysGlobals.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION )
    addStandardOptionsAndProcess( parser )

    fullDemo()

    closedown( SHORT_PROGRAM_NAME, PROGRAM_VERSION )
# end of BibleOrgSysGlobals.py
