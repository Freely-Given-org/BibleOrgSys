#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# BibleWriter.py
#
# Module writing out InternalBibles in various formats.
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
EARLY PROTOTYPE ONLY AT THIS STAGE! (Developmental code not very well structured yet.)

TODO: Check handling of chapter -1 == introduction
TODO: Rewrite some of the loops to take advantage of 'v=' entries.
TODO: Go through all unhandled fields and find out how they should be handled.

Module for exporting Bibles in various formats listed below.

A class which extends InternalBible to add Bible export functions.

Contains functions:
    toPickleObject( outputFolderpath:Path|None=None )
    toPickledBible( outputFolderpath:Path|None=None )
    toBOSJSONBible( outputFolderpath:Path|None=None )
    makeLists( outputFolderpath:Path|None=None )
    toBOSBCV( self, outputFolderpath:Path|None=None ) — one file per verse using our internal Bible format
    toPseudoUSFM( outputFolderpath:Path|None=None ) — this is our internal Bible format — exportable for debugging purposes
            For more details see InternalBible.py, InternalBibleBook.py
    toUSFM2( outputFolderpath:Path|None=None. removeVerseBridges=False )
    toUSFM3( outputFolderpath:Path|None=None. removeVerseBridges=False )
    toScriptureBurrito( outputFolderpath:Path|None=None, metadataDict=None, **kwargs )
    toESFM( outputFolderpath:Path|None=None )
    toText( outputFolderpath:Path|None=None )
    toVPL( outputFolderpath:Path|None=None )
    toSPB( outputFolderpath:Path|None=None )
    toMarkdown( outputFolderpath:Path|None=None, forObsidian:bool=False )
    #toDoor43( outputFolderpath:Path|None=None, controlDict=None, validationSchema=None )
    toHTML5( outputFolderpath:Path|None=None, controlDict=None, validationSchema=None, humanReadable=True )
    toBibleDoor( outputFolderpath:Path|None=None, removeVerseBridges=False )
    toUSX2XML( outputFolderpath:Path|None=None, controlDict=None, validationSchema=None )
    toUSXXML( outputFolderpath:Path|None=None, controlDict=None, validationSchema=None )
    toUSJ( outputFolderpath:Path|None=None, controlDict=None ) — Unified Scripture JSON
    toUSFXXML( outputFolderpath:Path|None=None, controlDict=None, validationSchema=None )
    toOSISXML( outputFolderpath:Path|None=None, controlDict=None, validationSchema=None )
    toZefaniaXML( outputFolderpath:Path|None=None, controlDict=None, validationSchema=None )
    toHaggaiXML( outputFolderpath:Path|None=None, controlDict=None, validationSchema=None )
    toOpenSongXML( outputFolderpath:Path|None=None, controlDict=None, validationSchema=None )
    toSwordModule( outputFolderpath:Path|None=None, controlDict=None, validationSchema=None )
    totheWord( outputFolderpath:Path|None=None )
    toMySword( outputFolderpath:Path|None=None )
    toESword( outputFolderpath:Path|None=None )
    toMyBible( outputFolderpath:Path|None=None )
    toSwordSearcher( outputFolderpath:Path|None=None )
    toDrupalBible( outputFolderpath:Path|None=None )
    toAccordance( outputFolderpath:Path|None=None )
    toYET( outputFolderpath:Path|None=None ) for the Quick Bible app
    toOnlineBible( outputFolderpath:Path|None=None ) for importing into Larry Pierce's Online Bible
    toPhotoBible( outputFolderpath:Path|None=None )
    toODF( outputFolderpath:Path|None=None ) for LibreOffice/OpenOffice exports
    toTeX( outputFolderpath:Path|None=None ) and thence to PDF
    doAllExports( givenOutputFolderName=None, wantPhotoBible=False, wantODFs=False, wantPDFs=False )
        (doAllExports supports multiprocessing — it shares the exports out amongst available processes)

Note that not all exports export all books.
    Some formats only handle subsets of books (or markers/fields),
        e.g. may not handle front or back matter, glossaries, or deuterocanonical books.

Most of the export code is in the matching module in the Formats folder (e.g., Formats/HTML5Bible.py),
    and the functions here just do the set-up (e.g., the default output folder and any control file) and then call it.


CHANGELOG:
    2022-06-05 Prevent unnecessary warning display for Zefania character styles
    2022-07-29 Added BOMs to some file writes
    2026-12-15 Moved the OSIS, Sword RawText and (rewritten) Zefania export code into their Formats modules
    2026-12-17 Remove USFM3 milestones and attributes from the exports which can't use them, and handle \\pl, \\ta, \\wl
    2026-12-18 Handle nested character markers in USFX and USX2, \\qa headings, \\jmp links in ODF, and formatting inside notes
    2026-12-19 Use mi1 as the internal form of \\mi (but still write \\mi in USFM and ESFM exports)
    2026-12-19 HTML5 section cross-references: prepend the book name (not the BBB code) to follow-on references, and use the current book for references without one
    2026-12-19 BibleDoor: put a chapter number after a heading into the next paragraph, keep major headings with their section, and log less noise
    2026-12-19 toSwordModule: use the Sword versification (KJV, KJVA, or NRSVA) that fits the Bible best
    2026-12-20 toSwordModule: choose from all of Sword's versifications (e.g., German for Hebrew OT numbering)
    2026-12-20 BibleDoor: format character markers (e.g., \\sup) in titles and headings; toODF: base the timeout on the amount of text too
    2026-12-20 toUSX2XML: leave out \\usfm and character formatting in book headers (not allowed in USX 2); toODF: format \\sup and \\ord as superscript, and allow longer for big books
    2026-12-21 Added SoftProjector .spb export
    2026-12-24 Keep the text of table rows in toODF and toSwordSearcher, and remove table cell markers and // from toDrupalBible
    2026-12-25 Moved most of the remaining export code into the Formats modules
    2026-12-25 Added Accordance and YET (Quick Bible) exports
    2026-12-26 Added Online Bible export
    2026-12-29 Export Strong's numbers from word tables, alignments, and numbers by themselves
    2026-12-30 doAllExports: give our settings to the worker processes, and run toODF at the same time as the other exports
    2027-01-01 Added Unified Scripture JSON (USJ) export
"""
from typing import Any
import os
import sys
import logging
from pathlib import Path
from datetime import datetime
# import pickle
import zipfile
import multiprocessing
import traceback

# BibleOrgSys imports
import bos_books_codes_py
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint
from BibleOrgSys.InputOutput import ControlFiles
from BibleOrgSys.InputOutput.MLWriter import getXMLSyntaxError
from BibleOrgSys.Internals.ExportHelpers import getBibleForReading, getBibleWithoutTableLinks, getBibleWithHebrewCanonBooks
from BibleOrgSys.Internals.ExportStrongs import getBibleWithStrongsNumbers
from BibleOrgSys.Internals.ExportNotKept import getExportNotKeptCounts, getExportsNotKeptLines
from BibleOrgSys.Internals.InternalBible import InternalBible
from BibleOrgSys.Internals.NotKept import notKeptSummary, sortNotKeptCounts
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BibleReferences import BibleReferenceList


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "BibleWriter"
PROGRAM_NAME = "Bible writer"
PROGRAM_VERSION = '1.2.0'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False



logger = logging.getLogger( SHORT_PROGRAM_NAME )



defaultControlFolderpath = Path( 'ControlFiles/' ) # Relative to the current working directory



def setDefaultControlFolderpath( newFolderName:Path ) -> None:
    """
    Set the global default folder for control files.
    """
    global defaultControlFolderpath
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"defaultControlFolderpath changed from {defaultControlFolderpath} to {newFolderName}" )

    defaultControlFolderpath = newFolderName
# end of BibleWriter.setDefaultControlFolderpath



MINIMUM_EXPORT_WORKER_BYTES = 500_000_000
MINIMUM_WORKERS_FOR_PARALLEL_ODF = 4 # With less than this, toODF runs after the other exports have finished
def getDefaultSchemaFilepath( relativeFilepath:str ) -> str|None:
    """
    Returns the filepath of our copy of the schema (whatever the current folder is),
        or None if we don't have it, e.g., if only the Python package was installed.
    """
    schemaFilepath = BibleOrgSysGlobals.BOS_LIBRARY_BASE_FOLDERPATH.joinpath( 'ExternalSchemas/', relativeFilepath )
    if schemaFilepath.is_file(): return str( schemaFilepath )
    logger.warning( f"BibleWriter: won't validate because there's no {schemaFilepath}" )
    return None
# end of BibleWriter.getDefaultSchemaFilepath


def getNumExportWorkers( numExports:int ) -> int:
    """
    Returns the number of processes to use for doAllExports.

    Each worker process has its own copy of the Bible object, so running too many at once
        can use up all of the memory (and then the kernel kills the program, e.g., for the ULT and UST with 28 workers and a 24GB limit).
    From the kernel logs, idle workers use about 40-65% of the memory of this process, and the largest exports use about 100%.
    """
    numWorkers = max( 1, min( BibleOrgSysGlobals.maxProcesses, numExports ) )
    availableBytes, ourBytes = BibleOrgSysGlobals.getAvailableMemoryBytes(), BibleOrgSysGlobals.getProcessMemoryBytes()
    if availableBytes is None or ourBytes is None: return numWorkers # We can't tell
    bytesPerWorker = max( MINIMUM_EXPORT_WORKER_BYTES, ourBytes )
    numAffordableWorkers = max( 1, availableBytes // bytesPerWorker )
    if numAffordableWorkers < numWorkers:
        logger.info( f"doAllExports: Limited to {numAffordableWorkers} workers (not {numWorkers}) because there's {availableBytes/1e9:.1f}GB of memory available and each one might need {bytesPerWorker/1e9:.1f}GB" )
        numWorkers = numAffordableWorkers
    return numWorkers
# end of getNumExportWorkers


def _setUpExportProcess( workerSettings:dict[str,Any], controlFolderpath:Path, isPoolWorker:bool=True ) -> None:
    """
    Only used in doAllExports for multiprocessing.

    Runs first in each new process, to use the same settings as the main process.
    """
    global defaultControlFolderpath
    BibleOrgSysGlobals.setWorkerSettings( workerSettings, isPoolWorker )
    defaultControlFolderpath = controlFolderpath
# end of _setUpExportProcess


def _runODFExportProcess( BibleObject, outputFolderpath:Path|str, workerSettings:dict[str,Any], controlFolderpath:Path ) -> None:
    """
    Only used in doAllExports for multiprocessing.

    Runs toODF in its own process (not in the pool, because toODF has its own timeout for each book).

    The exit code is 0 if it succeeded.
    """
    _setUpExportProcess( workerSettings, controlFolderpath, isPoolWorker=False )
    sys.exit( 0 if BibleObject._tryODFExport( outputFolderpath ) else 1 )
# end of _runODFExportProcess


def findMalformedXMLFiles( folderpath:Path|str ) -> list[tuple[Path,str]]:
    """
    Returns a list of (filepath, error description) for any XML files in the folder (and subfolders) that aren't well-formed.
    """
    return [(filepath,syntaxError) for filepath in sorted( Path( folderpath ).rglob( '*' ) )
                if filepath.suffix.lower() in ('.xml','.usx','.osis') and filepath.is_file()
                    and (syntaxError := getXMLSyntaxError( filepath ))]
# end of findMalformedXMLFiles



class BibleWriter( InternalBible ):
    """
    Class to export Bibles.

    The Bible class is based on this class.
    """
    def __init__( self ) -> None:
        """
        Create the object.
        """
        self.doExtraChecking = DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag
        InternalBible.__init__( self  ) # Initialise the base class
        self.doneSetupGeneric = False
    # end of BibleWriter.__init_


    def toPickleObject( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Saves this Python object as a pickle file (plus a zipped version for downloading).
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"toPickleObject( {self.abbreviation}, {outputFolderpath} )" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toPickleObject…" )
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Bible_Object_Pickle/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        result = self.pickle( folderpath=outputFolderpath )

        if result: # now create a zipped version
            filename = self.getAName( abbrevFirst=True )
            if self.doExtraChecking: assert filename
            filename = BibleOrgSysGlobals.makeSafeFilename( f'{filename}.pickle' ) # Same as in InternalBible.pickle()
            filepath = Path( outputFolderpath ).joinpath( filename )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} pickle file…" )
            zf = zipfile.ZipFile( f'{filepath}.zip', 'w', compression=zipfile.ZIP_DEFLATED )
            zf.write( filepath, filename )
            zf.close()

            if BibleOrgSysGlobals.maxProcesses > 1:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toPickleObject finished successfully." )
            return True
        else:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toPickleObject failed." )
            return False
    # end of BibleWriter.toPickleObject



    def toPickledBible( self, outputFolderpath:Path|None=None,
                            metadataDict:dict[str,Any]|None=None, dataLevel:int=1, zipOnly:bool=False ) -> bool:
        """
        Saves the Python book objects as pickle files
            then the Bible object (less books)
            and a version info file
            plus a zipped version of everything for downloading.

        dataLevel:  1 = absolute minimal data saved (default)
                    2 = small amount saved
                    3 = all saved except BOS object

        Note: This can add up to a couple of GB if discovery data and everything else is included!

        We don't include all fields — these files are intended to be read-only only,
            i.e., not a full editable version.
        """
        from BibleOrgSys.Formats.PickledBible import createPickledBible

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"toPickledBible( {outputFolderpath}, {metadataDict}, {dataLevel}, {zipOnly} )" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toPickledBible" )

        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PickledBible_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createPickledBible( self, outputFolderpath, metadataDict, dataLevel, zipOnly )
    # end of BibleWriter.toPickledBible



    def toBOSJSONBible( self, outputFolderpath:Path|None=None, sourceURL:str|None=None,
                                                                licenceString:str|None=None ) -> bool:
        """
        Saves each book's processed lines and chapter/verse index as a BBB.json file
            then the Bible metadata
            and a version info file
            plus a zipped version of everything for downloading.

        See Formats/JSONBible.py for the file layout.
        """
        from BibleOrgSys.Formats.JSONBible import createBOSJSONBible
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"toBOSJSONBible( {outputFolderpath}, {sourceURL}, {licenceString} )" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toBOSJSONBible" )
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_JSONBible_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createBOSJSONBible( self, outputFolderpath, sourceURL, licenceString )
    # end of BibleWriter.toBOSJSONBible



    def __setupWriter( self ) -> None:
        """
        Do some generic system setting up.

        Unfortunately, I don't know how to do this in the _init__ function
            coz it uses self (which isn't actualised yet in init).
        """
        if self.doExtraChecking: assert not self.doneSetupGeneric
        #if 'discoveryResults' not in self.__dict__: self.discover()
        if not self.doneSetupGeneric:
            self.genericBOS = BibleOrganisationalSystem( 'GENERIC' )
            self.genericBRL = BibleReferenceList( self.genericBOS, BibleObject=self ) # this prevents pickling!
                # because unfortunately it causes a recursive linking of objects
            self.doneSetupGeneric = True
    # end of BibleWriter.__setupWriter


    def __adjustControlDict( self, existingControlDict:dict ) -> None:
        """
        Do some global name replacements in the given control dictionary,
            including using what we know about this Bible, e.g., its language and copyright.
        """
        if self.doExtraChecking: assert isinstance( existingControlDict, dict )
        if not existingControlDict: logger.warning( "adjustControlDict: The control dictionary is empty!" )
        replacements:dict[str,str] = {}
        if any( '__' in value for value in existingControlDict.values() ):
            metadata = self.getMetadata()
            replacements = { '__LANGUAGE_CODE__':metadata.shortLanguageCode or 'und', # Undetermined
                            '__LANGUAGE_NAME__':metadata.languageName or self.projectName,
                            '__PUBLISHER__':metadata.getSetting( 'Publisher' ), '__RIGHTS__':metadata.rightsStatement,
                            '__SOURCE__':metadata.getSetting( 'Source' ), '__DESCRIPTION__':metadata.description, }
        for entry in existingControlDict:
            if existingControlDict[entry] in replacements: existingControlDict[entry] = replacements[existingControlDict[entry]]
            else: existingControlDict[entry] = existingControlDict[entry] \
                .replace( '__PROJECT_NAME__', self.projectName ) \
                .replace( '__PROJECT_ABBREVIATION__', self.getAName( abbrevFirst=True ) )
                #.replace( '__PROJECT_NAME__', BibleOrgSysGlobals.makeSafeFilename( self.projectName.replace( ' ', '_' ) ) )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, entry, repr(existingControlDict[entry]) )
    # end of BibleWriter.__adjustControlDict



    def makeLists( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write lists (as TXT, CSV, XML, and HTML files) of:
            the main headings (book titles) and section headings (with any section references),
            the footnotes (and endnotes) and cross-references,
            the character counts (all text, and main text only), sorted by character and by count,
            the word counts (from the discovery results) (all text, and main text only, and both case-insensitive),
                sorted by word and by count.
        Returns False if the discovery results have no word counts.

        See createListFiles in Formats/BibleLists.py for the details.
        """
        # from BibleOrgSys.Internals import InternalBibleBook
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:makeLists…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if 'discoveryResults' not in self.__dict__: self.discover()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Lists/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        from BibleOrgSys.Formats.BibleLists import createListFiles
        return createListFiles( self, outputFolderpath )
    # end of BibleWriter.makeLists


    def toBOSBCV( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the internal pseudoUSFM out directly with one file per verse.

        See createBCVFiles in Formats/BCVBible.py for the details.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toBOSBCV…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_BCV_Export/' )

        from BibleOrgSys.Formats.BCVBible import createBCVFiles
        return createBCVFiles( self, outputFolderpath )
    # end of BibleWriter.toBOSBCV



    def getExportNotKeptCounts( self, exportName:str ) -> dict[str,int]:
        """
        Returns the information in this Bible that the given export (e.g., 'toUSFM2') can't keep, e.g., {'glosses':12, 'links':3}.

        (The check results have this for every export -- see getExportsNotKeptLines in Internals/ExportNotKept.py.)
        """
        return sortNotKeptCounts( getExportNotKeptCounts( self, exportName ) )
    # end of BibleWriter.getExportNotKeptCounts


    def getExportNotKeptSummary( self, exportName:str, maxDescriptions:int|None=None ) -> str:
        """
        Returns something like 'Not kept: 12 glosses, 3 links'
            or an empty string if the export keeps everything.
        """
        return notKeptSummary( self.getExportNotKeptCounts( exportName ), maxDescriptions )
    # end of BibleWriter.getExportNotKeptSummary


    def toPseudoUSFM( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the pseudo USFM out directly (for debugging, etc.).
            May write the rawLines 2-tuples to .rSFM files (if _rawLines still exists)
            Always writes the processed 5-tuples to .pSFM files (from _processedLines).

        See createPseudoUSFMFiles in Formats/PseudoUSFMBible.py for the details.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toPseudoUSFM…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PseudoUSFM_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        from BibleOrgSys.Formats.PseudoUSFMBible import createPseudoUSFMFiles
        return createPseudoUSFMFiles( self, outputFolderpath )
    # end of BibleWriter.toPseudoUSFM



    def toUSFM2( self, outputFolderpath:Path|None=None, removeVerseBridges:bool=False ) -> bool:
        """
        Adjust the pseudo USFM and write the USFM2 files.

        NOTE: We use utf-8 encoding and Windows \r\n line endings for writing USFM files.

        See createUSFM2Files in Formats/USFM2Bible.py for the details.
        """
        from BibleOrgSys.Formats.USFM2Bible import createUSFM2Files

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toUSFM2…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath:
            outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_' + ('Reexport/' if self.objectTypeString in ('USFM2','PTX7')
                                                else 'Export/') )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createUSFM2Files( getBibleWithoutTableLinks( self ), outputFolderpath, removeVerseBridges=removeVerseBridges )
    # end of BibleWriter.toUSFM2



    def toScriptureBurrito( self, outputFolderpath:Path|None=None, metadataDict=None, **kwargs ) -> Path:
        """Export a Scripture Burrito ZIP using explicit publication metadata.

        Returns the archive path. See createScriptureBurritoBible and
        Documentation/ScriptureBurrito.md for metadata and OET build examples.
        This is deliberately opt-in: doAllExports cannot invent publication
        rights, project identifiers, revisions or confidentiality decisions.
        """
        from BibleOrgSys.Formats.ScriptureBurritoBible import createScriptureBurritoBible
        return createScriptureBurritoBible(self, outputFolderpath, metadataDict, **kwargs)


    def toUSFM3( self, outputFolderpath:Path|None=None, removeVerseBridges:bool=False ) -> bool:
        """
        Adjust the pseudo USFM and write the USFM3 files.

        NOTE: We use utf-8 encoding and Windows \r\n line endings for writing USFM files.

        See createUSFM3Files in Formats/USFMBible.py for the details.
        """
        from BibleOrgSys.Formats.USFMBible import createUSFM3Files

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toUSFM3…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM3_' + ('Reexport/' if self.objectTypeString=='USFM3' else 'Export/') )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createUSFM3Files( getBibleWithoutTableLinks( getBibleWithStrongsNumbers( self, fromAlignments=False ) ), outputFolderpath, removeVerseBridges=removeVerseBridges )
    # end of BibleWriter.toUSFM3



    def toESFM( self, outputFolderpath:Path|None=None ) -> bool: #, removeVerseBridges=False ):
        """
        Adjust the pseudo ESFM and write the ESFM files.

        See createESFMFiles in Formats/ESFMBible.py for the details.
        """
        from BibleOrgSys.Formats.ESFMBible import createESFMFiles

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toESFM…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_ESFM_' + ('Reexport/' if self.objectTypeString=="ESFM" else 'Export/') )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createESFMFiles( getBibleWithStrongsNumbers( self, fromLinks=False, fromAlignments=False ), outputFolderpath )
    # end of BibleWriter.toESFM



    def toText( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the pseudo USFM out into a simple plain-text format.
            The format varies, depending on whether or not there are paragraph markers in the text.
            Introductions and several other fields are ignored (but not in books that have no verses, e.g., a preface or glossary).

        See createPlainTextFiles in Formats/PlainTextBible.py for the details.
        """
        from BibleOrgSys.Formats.PlainTextBible import createPlainTextFiles

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toText…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PlainText_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createPlainTextFiles( getBibleForReading( self ), outputFolderpath )
    # end of BibleWriter.toText



    def toVPL( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the pseudo USFM out into a simple verse-per-line (VPL) text file
            (as read by VPLBible as vplType 1, similar to the eBible.org VPL files), e.g.,
                GEN 1:1 ¶ In the beginning, God created the heavens and the earth.
                PSA 3:1 «A Psalm by David.» Yahweh, how my adversaries have increased!
                MAT 3:15 But Jesus, answering, said to him, <Allow it now, for this is the fitting way.> Then he allowed him.
            with USFM book codes,
                ¶ at the start of a verse which starts a new paragraph,
                [square brackets] around added words (\\add),
                <angle brackets> around the words of Jesus (\\wj),
                and «chevrons» around Psalm titles (\\d) at the start of verse one (before any ¶).
        Headings, introductions, and notes aren't included.
        The text of a verse range (e.g., 3-4) is put in the first verse, and empty verses are omitted.
        Note: The format has no way to escape any square or angle brackets already in the text
            so VPLBible will read them back as \\add or \\wj markers.

        Note: The Forge for SwordSearcher format is written by toSwordSearcher.

        See createVPLFile in Formats/VPLBible.py for the details.
        """
        from BibleOrgSys.Formats.VPLBible import createVPLFile

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toVPL…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_VersePerLine_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createVPLFile( getBibleForReading( self ), outputFolderpath )
    # end of BibleWriter.toVPL



    def toSPB( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the Bible in SoftProjector .spb format (format version 1).

        The export contains metadata, a book table, and one tab-separated
        verse record per verse. Headings, introductions, notes, and other
        non-verse markers aren't included.

        See createSoftProjectorBible in Formats/SoftProjectorBible.py for the details.
        """
        from BibleOrgSys.Formats.SoftProjectorBible import createSoftProjectorBible

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toSPB…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_SoftProjector_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath )

        return createSoftProjectorBible( getBibleWithHebrewCanonBooks( getBibleForReading( self ), 'toSPB' ), outputFolderpath )
    # end of BibleWriter.toSPB



    def toMarkdown( self, outputFolderpath:Path|None=None, forObsidian:bool=False ) -> bool:
        """
        Write the Bible data out into GFM markdown format.
            The format varies, depending on whether or not there are paragraph markers in the text.

        If forObsidian is set, writes a folder of linked notes for Obsidian instead, with one note for each chapter.

        See createMarkdownFiles in Formats/MarkdownBible.py for the details.
        """
        from BibleOrgSys.Formats.MarkdownBible import createMarkdownFiles

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toMarkdown…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Obsidian_Export/' if forObsidian else 'BOS_Markdown_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createMarkdownFiles( getBibleForReading( self ), outputFolderpath, forObsidian )
    # end of BibleWriter.toMarkdown



    def toHTML5( self, outputFolderpath:Path|None=None, controlDict=None, validationSchema=None, humanReadable:bool=True ) -> tuple|bool:
        """
        Using settings from the given control file,
            converts the USFM information to UTF-8 HTML files.

        See createHTML5Files in Formats/HTML5Bible.py for the details.
        """
        from BibleOrgSys.Formats.HTML5Bible import createHTML5Files

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toHTML5…" )
        if BibleOrgSysGlobals.debugFlag:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self )
            assert self.books
            #assert self.name

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_HTML5_Export/' )
        WEBoutputFolder = os.path.join( outputFolderpath, 'Website/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( WEBoutputFolder ) # Make the empty folder if there wasn't already one there

        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_HTML5_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                logger.warning( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        self.__adjustControlDict( controlDict )

        return createHTML5Files( getBibleForReading( self ), outputFolderpath, controlDict, defaultControlFolderpath, validationSchema, humanReadable=humanReadable )
    # end of BibleWriter.toHTML5



    def toEPUB( self, outputFolderpath:Path|None=None, controlDict=None ) -> bool:
        """
        Using settings from the given control file,
            converts the USFM information to an EPUB 3 file for e-readers.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toEPUB…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_EPUB_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_EPUB_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                logger.warning( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        self.__adjustControlDict( controlDict )

        from BibleOrgSys.Formats.EpubBible import createEpubBible
        return createEpubBible( getBibleForReading( self ), outputFolderpath, controlDict )
    # end of BibleWriter.toEPUB


    def toBibleDoor( self, outputFolderpath:Path|None=None, removeVerseBridges:bool=False ) -> bool:
        """
        Adjust the pseudo USFM and write the customized USFM files for the BibleDoor (Android) app.

        See createBibleDoorBible in Formats/BibleDoorBible.py for the details.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toBibleDoor…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if 'discoveryResults' not in self.__dict__: self.discover()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_BibleDoor_' + ('Reexport/' if self.objectTypeString=='BibleDoor' else 'Export/') )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        #if not controlDict: controlDict = {}; ControlFiles.readControlFile( 'ControlFiles', 'To_XXX_controls.txt', controlDict )
        #assert controlDict and isinstance( controlDict, dict )

        from BibleOrgSys.Formats.BibleDoorBible import createBibleDoorBible
        return createBibleDoorBible( getBibleForReading( self ), outputFolderpath )
    # end of BibleWriter.toBibleDoor



    def toEasyWorshipBible( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the pseudo USFM out into the compressed EasyWorship format.

        Since we don't have a specification for the format,
            and since we don't know the meaning of all the binary pieces of the file,
            we can't be certain yet that this output will actually work. :-(
        """
        from BibleOrgSys.Formats.EasyWorshipBible import createEasyWorshipBible

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toEasyWorshipBible…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_EasyWorshipBible_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createEasyWorshipBible( getBibleWithHebrewCanonBooks( getBibleForReading( self ), 'toEasyWorshipBible' ), outputFolderpath )
    # end of BibleWriter.toEasyWorshipBible



    def toUSX2XML( self, outputFolderpath:Path|None=None, controlDict=None, validationSchema=None ) -> tuple|bool:
        """
        DEPRECATED

        Using settings from the given control file,
            converts the USFM information to UTF-8 USX XML files.

        If a schema is given (either a path or URL), the XML output files are validated.

        See createUSX2XMLFiles in Formats/USXXMLBible.py for the details.
        """
        from BibleOrgSys.Formats.USXXMLBible import createUSX2XMLFiles

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toUSX2XML…" )
        logging.critical( "toUSX2XML is DEPRECATED and will soon be removed!!!" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USX2_Export/' )
        #if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        filesFolder = os.path.join( outputFolderpath, 'USX2Files/' )
        if not os.access( filesFolder, os.F_OK ): os.makedirs( filesFolder ) # Make the empty folder if there wasn't already one there
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_USX_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                logger.warning( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        self.__adjustControlDict( controlDict )
        if not validationSchema: # We'll use our copy
            validationSchema = getDefaultSchemaFilepath( 'DerivedFiles/usx_2.6.rng' )

        return createUSX2XMLFiles( getBibleWithoutTableLinks( self ), outputFolderpath, controlDict, validationSchema )
    # end of BibleWriter.toUSX2XML



    def toUSXXML( self, outputFolderpath:Path|None=None, controlDict=None, validationSchema=None ) -> bool:
        """
        Or toUSX3XML

        Using settings from the given control file,
            converts the USFM information to UTF-8 USX 3.0 XML files.

        See https://ubsicap.github.io/usx/ for more information.

        If a schema is given (either a path or URL), the XML output files are validated.
            If the validationSchema parameter is set to False, the output files are not validated.
            If the validationSchema parameter is set to None or '', the default schema is used for validation.
        """
        from BibleOrgSys.Formats.USXXMLBible import createUSXXMLBible

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toUSXXML…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USX3_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_USX_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                logger.warning( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        self.__adjustControlDict( controlDict )
        if validationSchema != False and not validationSchema: # We'll use our copy
            validationSchema = getDefaultSchemaFilepath( 'DerivedFiles/usx_3.1.rng' )

        return createUSXXMLBible( getBibleWithoutTableLinks( getBibleWithStrongsNumbers( self, fromAlignments=False ) ), outputFolderpath, controlDict, validationSchema )
    # end of BibleWriter.toUSXXML



    def toUSJ( self, outputFolderpath:Path|None=None, controlDict=None ) -> tuple[int,str,str]:
        """
        Converts the USFM information to Unified Scripture JSON (USJ) 3.1 files.

        See https://docs.usfm.bible/ for more information,
            and createUSJBible in Formats/USJBible.py for the details.
        """
        from BibleOrgSys.Formats.USJBible import createUSJBible

        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toUSJ…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USJ_Export/' )
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_USX_controls.txt" # Because we convert the USX files
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                logger.warning( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        self.__adjustControlDict( controlDict )

        return createUSJBible( getBibleWithoutTableLinks( getBibleWithStrongsNumbers( self, fromAlignments=False ) ), outputFolderpath, controlDict )
    # end of BibleWriter.toUSJ



    def toUSFXXML( self, outputFolderpath:Path|None=None, controlDict=None, validationSchema=None ) -> tuple|bool:
        """
        Using settings from the given control file,
            converts the USFM information to UTF-8 USFX XML files.

        If a schema is given (either a path or URL), the XML output files are validated.

        See createUSFXXMLFile in Formats/USFXXMLBible.py for the details.
        """
        from BibleOrgSys.Formats.USFXXMLBible import createUSFXXMLFile

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toUSFXXML…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFX_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_USFX_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                logger.warning( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        self.__adjustControlDict( controlDict )
        if not validationSchema: # We'll use our copy
            validationSchema = getDefaultSchemaFilepath( 'usfx.xsd' )

        return createUSFXXMLFile( getBibleWithoutTableLinks( getBibleWithStrongsNumbers( self ) ), outputFolderpath, controlDict, validationSchema )
    # end of BibleWriter.toUSFXXML



    def toOSISXML( self, outputFolderpath:Path|None=None, controlDict=None, validationSchema=None ) -> tuple|bool:
        """
        Using settings from the given control file,
            converts the USFM information to one or more UTF-8 OSIS XML files.

        If a schema is given (either a path or URL), the XML output file(s) is validated.

        See createOSISXMLFile in Formats/OSISXMLBible.py for the details.

        TODO: We're not consistent about handling errors: sometimes we use assert, sometime raise (both of which abort the program), and sometimes log errors or warnings.
        """
        from BibleOrgSys.Formats.OSISXMLBible import createOSISXMLFile

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toOSISXML…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_OSIS_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_OSIS_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                logger.warning( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        self.__adjustControlDict( controlDict )
        if not validationSchema: # We'll use our copy
            validationSchema = getDefaultSchemaFilepath( 'osisCore.2.1.1.xsd' )

        return createOSISXMLFile( getBibleWithoutTableLinks( getBibleWithStrongsNumbers( self ) ), outputFolderpath, controlDict, validationSchema )
    # end of BibleWriter.toOSISXML



    def toZefaniaXML( self, outputFolderpath:Path|None=None, controlDict=None, validationSchema=None ) -> tuple|bool:
        """
        Using settings from the given control file,
            converts the USFM information to a UTF-8 Zefania XML (2005) file.

        See createZefaniaXMLFile in Formats/ZefaniaXMLBible.py for the details.

        Returns the validation result 3-tuple (intCode, logString, errorLogString) if there's a validationSchema, else True.
        """
        from BibleOrgSys.Formats.ZefaniaXMLBible import createZefaniaXMLFile

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toZefaniaXML…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Zefania_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_Zefania_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                logger.warning( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        self.__adjustControlDict( controlDict )
        if not validationSchema: # We'll use our copy
            validationSchema = getDefaultSchemaFilepath( 'zef2005.xsd' )

        return createZefaniaXMLFile( getBibleForReading( getBibleWithStrongsNumbers( self ) ), outputFolderpath, controlDict, validationSchema )
    # end of BibleWriter.toZefaniaXML



    def toHaggaiXML( self, outputFolderpath:Path|None=None, controlDict=None, validationSchema=None ) -> tuple|bool:
        """
        Using settings from the given control file,
            converts the USFM information to a UTF-8 Haggai XML file.

        This format is roughly documented at http://de.wikipedia.org/wiki/Haggai_XML
            but more fields can be discovered by looking at downloaded files.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toHaggaiXML…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Haggai_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_Haggai_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                logger.warning( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        self.__adjustControlDict( controlDict )
        if not validationSchema: # We'll use our copy
            validationSchema = getDefaultSchemaFilepath( 'haggai_20130620.xsd' )

        from BibleOrgSys.Formats.HaggaiXMLBible import createHaggaiXMLFile
        return createHaggaiXMLFile( getBibleForReading( getBibleWithStrongsNumbers( self ) ), outputFolderpath, controlDict, validationSchema )
    # end of BibleWriter.toHaggaiXML



    def toOpenSongXML( self, outputFolderpath:Path|None=None, controlDict=None, validationSchema=None ):
        """
        Using settings from the given control file,
            converts the USFM information to a UTF-8 OpenSong XML file.

        This format is documented at http://www.opensong.org/home/file-formats
            (and the export is done by createOpenSongXML in Formats/OpenSongXMLBible.py).
        """
        from BibleOrgSys.Formats.OpenSongXMLBible import createOpenSongXML

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toOpenSongXML…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_OpenSong_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_OpenSong_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                logger.warning( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        self.__adjustControlDict( controlDict )

        return createOpenSongXML( getBibleForReading( self ), outputFolderpath, controlDict, validationSchema )
    # end of BibleWriter.toOpenSongXML



    def toRoundtripXML( self, outputFolderpath:Path|None=None, controlDict=None, validationSchema=None ) -> tuple|bool:
        """
        Using settings from the given control file,
            converts the Bible to BibleMultiConverter RoundtripXML format
            and writes it to the given folder.

        Returns True/False for success.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toRoundtripXML…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        from BibleOrgSys.Formats.RoundtripXMLBible import createRoundtripXMLFile
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_RoundtripXML_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        # ControlDict is not used (yet)
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_RoundtripXML_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError: pass
        if controlDict: self.__adjustControlDict( controlDict )

        return createRoundtripXMLFile( getBibleWithoutTableLinks( self ), outputFolderpath, controlDict, validationSchema )
    # end of BibleWriter.toRoundtripXML



    def toBebliaXML( self, outputFolderpath:Path|None=None, controlDict=None, validationSchema=None ) -> tuple|bool:
        """
        Using settings from the given control file,
            converts the Bible to Beblia XML format
            and writes it to the given folder.

        Returns True/False for success.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toBebliaXML…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        from BibleOrgSys.Formats.BebliaXMLBible import createBebliaXMLFile
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Beblia_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        # ControlDict is not used (yet)
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_BebliaXML_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError: pass
        if controlDict: self.__adjustControlDict( controlDict )

        return createBebliaXMLFile( getBibleForReading( self ), outputFolderpath, controlDict, validationSchema )
    # end of BibleWriter.toBebliaXML



    def toBibleQuote( self, outputFolderpath:Path|None=None, controlDict=None, validationSchema=None ) -> tuple|bool:
        """
        Using settings from the given control file,
            converts the Bible to a BibleQuote module (bibleqt.ini + per-book HTM files)
            and writes it to the given folder.

        Returns True/False for success.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toBibleQuote…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        from BibleOrgSys.Formats.BibleQuoteBible import createBibleQuoteModule
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_BibleQuote_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        # ControlDict is not used (yet)
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_BibleQuote_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError: pass
        if controlDict: self.__adjustControlDict( controlDict )

        return createBibleQuoteModule( getBibleForReading( self ), outputFolderpath, controlDict )
    # end of BibleWriter.toBibleQuote



    def toSwordModule( self, outputFolderpath:Path|None=None, controlDict=None, validationSchema=None ) -> tuple|bool:
        """
        Using settings from the given control file,
            converts the Bible to a UTF-8 OSIS-XML-based (uncompressed) Sword module
            with the Sword versification that fits it best (e.g., KJV, NRSVA if it has the deuterocanon, or German for Hebrew Old Testament numbering)
            unless the sample conf file gives a Versification.

        The module text is made by toOSISXML (so it's the same OSIS as that export)
            and then split into Sword's verse entries like CrossWire's osis2mod program does.

        If a schema is given, the intermediate OSIS XML is validated (as in toOSISXML),
            and the validation results are returned.

        See createSwordModule in Formats/SwordBible.py for the details.
        """
        from BibleOrgSys.Formats.SwordBible import createSwordModule

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toSwordModule…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Sword_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_OSIS_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                logger.warning( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        self.__adjustControlDict( controlDict )

        return createSwordModule( getBibleForReading( getBibleWithStrongsNumbers( self ) ), outputFolderpath, controlDict, defaultControlFolderpath, validationSchema )
    # end of BibleWriter.toSwordModule



    def totheWord( self, outputFolderpath:Path|None=None, controlDict=None ) -> bool:
        """
        Using settings from the given control file,
            converts the USFM information to a UTF-8 theWord file.

        This format is roughly documented at http://www.theword.net/index.php?article.tools&l=english
        """
        from BibleOrgSys.Formats.theWordBible import createTheWordModule

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:totheWord…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_theWord_' + ('Reexport/' if self.objectTypeString=="theWord" else 'Export/') )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        # ControlDict is not used (yet)
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_theWord_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                pass
                #logger.critical( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        #self.__adjustControlDict( controlDict )

        return createTheWordModule( getBibleWithHebrewCanonBooks( getBibleForReading( getBibleWithStrongsNumbers( self ) ), 'totheWord' ), outputFolderpath, controlDict )
    # end of BibleWriter.totheWord



    def toMySword( self, outputFolderpath:Path|None=None, controlDict=None ) -> bool:
        """
        Using settings from the given control file,
            converts the USFM information to a UTF-8 MySword file.

        This format is documented at https://mysword.info/modules-format
        """
        from BibleOrgSys.Formats.MySwordBible import createMySwordModule

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toMySword…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_MySword_' + ('Reexport/' if self.objectTypeString=="MySword" else 'Export/') )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        # ControlDict is not used (yet)
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_MySword_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                pass
                #logger.critical( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        #self.__adjustControlDict( controlDict )

        return createMySwordModule( getBibleWithHebrewCanonBooks( getBibleForReading( getBibleWithStrongsNumbers( self ) ), 'toMySword' ), outputFolderpath, controlDict )
    # end of BibleWriter.toMySword



    def toESword( self, outputFolderpath:Path|None=None, controlDict=None ) -> bool:
        """
        Using settings from the given control file,
            converts the USFM information to a UTF-8 e-Sword Bible module (.bblx),
            plus a commentary module (.cmtx) with any book introductions, footnotes and cross-references.

        The format is described in Formats/ESwordBible.py (there is no published specification).
        """
        from BibleOrgSys.Formats.ESwordBible import createESwordBibleModule

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toESword…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_e-Sword_' + ('Reexport/' if self.objectTypeString=="e-Sword" else 'Export/') )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        # ControlDict is not used (yet)
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_e-Sword_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                pass
                #logger.critical( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        #self.__adjustControlDict( controlDict )

        result = createESwordBibleModule( getBibleWithHebrewCanonBooks( getBibleForReading( self ), 'toESword' ), outputFolderpath, controlDict )
        # e-Sword Bible modules can't contain book introductions, footnotes or cross-references, so put them in a companion commentary module
        from BibleOrgSys.Formats.ESwordCommentary import createESwordCommentaryModule
        return createESwordCommentaryModule( getBibleWithHebrewCanonBooks( getBibleForReading( self ), 'toESword' ), outputFolderpath, controlDict ) and result
    # end of BibleWriter.toESword



    def toMyBible( self, outputFolderpath:Path|None=None, controlDict=None ) -> bool:
        """
        Using settings from the given control file,
            converts the internal Bible information to a UTF-8 MyBible SQLite3 database file
            for the MyBible Android app.

        This format is roughly documented at http://mybible.zone/creat-eng.php
        """
        from BibleOrgSys.Formats.MyBibleBible import createMyBibleModule

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toMyBible…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_MyBible_' + ('Reexport/' if self.objectTypeString=="MyBible" else 'Export/') )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there
        # ControlDict is not used (yet)
        if not controlDict:
            controlDict, defaultControlFilename = {}, "To_MyBible_controls.txt"
            try: ControlFiles.readControlFile( defaultControlFolderpath, defaultControlFilename, controlDict )
            except FileNotFoundError:
                pass
                #logger.critical( f"Unable to read control dict {defaultControlFilename} from {defaultControlFolderpath}" )
        #self.__adjustControlDict( controlDict )

        return createMyBibleModule( getBibleForReading( getBibleWithStrongsNumbers( self ) ), outputFolderpath, controlDict )
    # end of BibleWriter.toMyBible



    def toSwordSearcher( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the pseudo USFM out into the SwordSearcher pre-Forge format.

        See createSwordSearcherFile in Formats/ForgeForSwordSearcherBible.py for the details.
        """
        from BibleOrgSys.Formats.ForgeForSwordSearcherBible import createSwordSearcherFile

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toSwordSearcher…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_SwordSearcher_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createSwordSearcherFile( getBibleWithHebrewCanonBooks( getBibleForReading( self ), 'toSwordSearcher' ), outputFolderpath )
    # end of BibleWriter.toSwordSearcher



    def toDrupalBible( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the pseudo USFM out into the DrupalBible format.

        See createDrupalBible in Formats/DrupalBible.py for the details.
        """
        from BibleOrgSys.Formats.DrupalBible import createDrupalBible

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toDrupalBible…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_DrupalBible_' + ('Reexport/' if self.objectTypeString=="DrupalBible" else 'Export/') )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createDrupalBible( getBibleWithHebrewCanonBooks( getBibleForReading( self ), 'toDrupalBible' ), outputFolderpath )
    # end of BibleWriter.toDrupalBible



    def toAccordance( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the Bible as a text file that can be imported into Accordance.

        See createAccordanceBible in Formats/AccordanceBible.py for the details.
        """
        from BibleOrgSys.Formats.AccordanceBible import createAccordanceBible

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toAccordance…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Accordance_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createAccordanceBible( getBibleWithHebrewCanonBooks( getBibleForReading( self ), 'toAccordance' ), outputFolderpath )
    # end of BibleWriter.toAccordance



    def toYET( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the Bible as a YET text file for the Quick Bible Android app.

        See createYETBible in Formats/YETBible.py for the details.
        """
        from BibleOrgSys.Formats.YETBible import createYETBible

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toYET…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_YET_' + ('Reexport/' if self.objectTypeString=='YET' else 'Export/') )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createYETBible( getBibleWithHebrewCanonBooks( getBibleForReading( self ), 'toYET', ('DNG',) ), outputFolderpath )
    # end of BibleWriter.toYET



    def toOnlineBible( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the Bible as a text file that can be imported into Larry Pierce's Online Bible.

        See createOnlineBible in Formats/PierceOnlineBible.py for the details.
        """
        from BibleOrgSys.Formats.PierceOnlineBible import createOnlineBible

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running BibleWriter:toOnlineBible…" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_OnlineBible_' + ('Reexport/' if self.objectTypeString=='OLB' else 'Export/') )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createOnlineBible( getBibleWithHebrewCanonBooks( getBibleForReading( getBibleWithStrongsNumbers( self ) ), 'toOnlineBible' ), outputFolderpath )
    # end of BibleWriter.toOnlineBible



    def toPhotoBible( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the internal Bible format out into small JPEG (photo) files
            that can be downloaded into a cheap (non-Java) camera phone.
        The folders have to be numbered to also sort in a sensible order and be easily navigable.

        The current format is 320x240 pixels.
            I need to see a page showing 26-32 characters per line and 13-14 lines per page

        Although this code could be made to handle different fonts,
            ImageMagick convert is unable to handle complex scripts.  :(

        See createPhotoBible in Formats/PhotoBible.py for the details.
        """
        from BibleOrgSys.Formats.PhotoBible import createPhotoBible

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Running BibleWriter:toPhotoBible… {datetime.now().strftime('%H:%M')}" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_PhotoBible_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createPhotoBible( getBibleForReading( self ), outputFolderpath, defaultControlFolderpath )
    # end of BibleWriter.toPhotoBible


    def toODF( self, outputFolderpath:Path|None=None ) -> bool:
        """
        Write the internal Bible format out into Open Document Format (ODF)
            suitable for opening in LibreOffice or OpenOffice.

        This function hasn't been tested in Windows
            and probably won't work.

        See createODFFiles in Formats/ODFBible.py for the details.
        """
        from BibleOrgSys.Formats.ODFBible import createODFFiles

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Running BibleWriter:toODF… {datetime.now().strftime('%H:%M')}" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_ODF_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createODFFiles( getBibleForReading( self ), outputFolderpath, defaultControlFolderpath )
    # end of BibleWriter.toODF



    def toTeX( self, outputFolderpath:str|None=None ) -> bool:
        """
        Write the pseudo USFM out into a TeX (typeset) format.
            The format varies, depending on whether or not there are paragraph markers in the text.

        See createTeXFiles in Formats/TeXBible.py for the details.
        """
        from BibleOrgSys.Formats.TeXBible import createTeXFiles

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Running BibleWriter:toTeX… {datetime.now().strftime('%H:%M')}" )
        if self.doExtraChecking: assert self.books

        if not self.doneSetupGeneric: self.__setupWriter()
        if not outputFolderpath: outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_TeX_Export/' )
        if not os.access( outputFolderpath, os.F_OK ): os.makedirs( outputFolderpath ) # Make the empty folder if there wasn't already one there

        return createTeXFiles( getBibleForReading( self, keepListMarkers=True ), outputFolderpath, defaultControlFolderpath )
    # end of BibleWriter.toTeX



    def doExportHelper( self, ff ):
        """
        Only used in doAllExports for multiprocessing.

        Parameter ff is a 2-tuple containing the function to run, and the folder parameter to pass

        TODO: Could be a function rather than a method (self is not used).
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"BibleWriter.doExportHelper( {ff} )…" )
        function, folder = ff
        if function is None: return None # Some exports are not always requested

        try: result = function( folder )
        except Exception as err: # Got to catch and report the exceptions here
            # import linecache
            # exc_type, exc_obj, exc_traceback = sys.exc_info()
            # print( f"{exc_type=}\n  {exc_obj=}\n  {traceback=}" )
                # exc_type=<class 'NameError'>
                # exc_obj=NameError("name 'assert False, "We want to stop here"' is not defined")
                # exc_traceback=<traceback object at 0x7effe4ce4840>
            # frame, lineno = exc_traceback.tb_frame, exc_traceback.tb_lineno
            # filename = frame.f_code.co_filename
            # linecache.checkcache( filename )
            # line = linecache.getline( filename, lineno, frame.f_globals ) # Not really helpful -- it's only the toplevel line -- not where the error often is
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE,
                    f'BibleWriter.doExportHelper: Unexpected {err} in {function} using folder {folder}: {traceback.format_exc()})' )
            # print( f"{traceback.format_exc()=}" ) # This is the helpful one
            # print( f"{traceback.print_tb(err.__traceback__)=}" ) # None
            # print( f"{traceback.print_stack()=}" ) # None
            result = False
        return result
    # end of BibleWriter.doExportHelper


    def _tryODFExport( self, outputFolderpath:Path|str ) -> bool:
        """
        Only used in doAllExports for multiprocessing.

        Runs toODF, but catches and reports any exceptions.
        """
        # Timeout is now done per book inside the toODF function
        try: return self.toODF( outputFolderpath )
        except Exception as err:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.toODF: Unexpected {err}: {traceback.format_exc()})' )
            logger.error( f"toODF: Oops, failed with {err}!" )
            return False
    # end of BibleWriter._tryODFExport


    def doAllExports( self, givenOutputFolderName=None, wantPhotoBible=None, wantODFs=None, wantPDFs=None,
                            wantUSFM2:bool=False, wantUSX2:bool=False ) -> dict[str,bool]:
        """
        If the output folder is specified, it is expected that it's already created.
        Otherwise a new subfolder is created in the current folder.

        The three very processor intensive exports require explicit inclusion.
        The legacy USFM2 and USX2 exports also require explicit inclusion.

        Returns a dictionary of result flags.
        """
        allWord = "all" if wantPhotoBible and wantODFs and wantPDFs else "most"
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"BibleWriterV{PROGRAM_VERSION}.doAllExports: " + f"Exporting {self.name} ({self.objectTypeString}) to {allWord} formats… {datetime.now().strftime('%H:%M')}" )

        if not self.projectName: self.projectName = self.getAName() # Seems no post-processing was done???

        if givenOutputFolderName is None:
            givenOutputFolderName = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH
            if not os.access( givenOutputFolderName, os.F_OK ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, "BibleWriter.doAllExports: " + f"creating {givenOutputFolderName!r} output folder" )
                os.makedirs( givenOutputFolderName ) # Make the empty folder if there wasn't already one there
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag:
            assert givenOutputFolderName and isinstance( givenOutputFolderName, (str,Path) )
        if not os.access( givenOutputFolderName, os.W_OK ): # Then our output folder is not writeable!
            logger.critical( "BibleWriter.doAllExports: " + f"Given {givenOutputFolderName!r} folder is unwritable" )
            return False

        # Define our various output folders
        pickleOutputFolder = os.path.join( givenOutputFolderName, 'BOS_Bible_Object_Pickle/' )
        pickledBibleOutputFolder = os.path.join( givenOutputFolderName, 'BOS_PickledBible_Export/' )
        listOutputFolder = os.path.join( givenOutputFolderName, 'BOS_Lists/' )
        BCVOutputFolder = os.path.join( givenOutputFolderName, 'BOS_BCV_Export/' )
        pseudoUSFMOutputFolder = os.path.join( givenOutputFolderName, 'BOS_PseudoUSFM_Export/' )
        USFM2OutputFolder = os.path.join( givenOutputFolderName, 'BOS_USFM2_' + ('Reexport/' if self.objectTypeString in ('USFM2','PTX7') else 'Export/' ) )
        USFM3OutputFolder = os.path.join( givenOutputFolderName, 'BOS_USFM3_' + ('Reexport/' if self.objectTypeString=='USFM3' else 'Export/' ) )
        ESFMOutputFolder = os.path.join( givenOutputFolderName, 'BOS_ESFM_' + ('Reexport/' if self.objectTypeString=='ESFM' else 'Export/' ) )
        textOutputFolder = os.path.join( givenOutputFolderName, 'BOS_PlainText_' + ('Reexport/' if self.objectTypeString=='Text' else 'Export/' ) )
        VPLOutputFolder = os.path.join( givenOutputFolderName, 'BOS_VersePerLine_' + ('Reexport/' if self.objectTypeString=='VPL' else 'Export/' ) )
        SPBOutputFolder = os.path.join( givenOutputFolderName, 'BOS_SoftProjector_Export/' )
        markdownOutputFolder = os.path.join( givenOutputFolderName, 'BOS_Markdown_Export/' )
        #D43OutputFolder = os.path.join( givenOutputFolderName, 'BOS_Door43_' + ('Reexport/' if self.objectTypeString=='Door43' else 'Export/' ) )
        htmlOutputFolder = os.path.join( givenOutputFolderName, 'BOS_HTML5_Export/' )
        EPUBOutputFolder = os.path.join( givenOutputFolderName, 'BOS_EPUB_' + ('Reexport/' if self.objectTypeString=='ePub' else 'Export/' ) )
        BDOutputFolder = os.path.join( givenOutputFolderName, 'BOS_BibleDoor_' + 'Export/' )
        EWBOutputFolder = os.path.join( givenOutputFolderName, 'BOS_EasyWorshipBible_' + 'Export/' )
        USX2OutputFolder = os.path.join( givenOutputFolderName, 'BOS_USX2_' + ('Reexport/' if self.objectTypeString=='USX' else 'Export/' ) )
        USX3OutputFolder = os.path.join( givenOutputFolderName, 'BOS_USX3_' + ('Reexport/' if self.objectTypeString=='USX3' else 'Export/' ) )
        USJOutputFolder = os.path.join( givenOutputFolderName, 'BOS_USJ_' + ('Reexport/' if self.objectTypeString=='USJ' else 'Export/' ) )
        USFXOutputFolder = os.path.join( givenOutputFolderName, 'BOS_USFX_' + ('Reexport/' if self.objectTypeString=='USFX' else 'Export/' ) )
        OSISOutputFolder = os.path.join( givenOutputFolderName, 'BOS_OSIS_' + ('Reexport/' if self.objectTypeString=='OSIS' else 'Export/' ) )
        zefOutputFolder = os.path.join( givenOutputFolderName, 'BOS_Zefania_' + ('Reexport/' if self.objectTypeString=='Zefania' else 'Export/' ) )
        hagOutputFolder = os.path.join( givenOutputFolderName, 'BOS_Haggai_' + ('Reexport/' if self.objectTypeString=='Haggai' else 'Export/' ) )
        OSOutputFolder = os.path.join( givenOutputFolderName, 'BOS_OpenSong_' + ('Reexport/' if self.objectTypeString=='OpenSong' else 'Export/' ) )
        roundtripOutputFolder = os.path.join( givenOutputFolderName, 'BOS_RoundtripXML_' + ('Reexport/' if self.objectTypeString=='RoundtripXML' else 'Export/' ) )
        bebliaOutputFolder = os.path.join( givenOutputFolderName, 'BOS_Beblia_' + ('Reexport/' if self.objectTypeString=='Beblia' else 'Export/' ) )
        bibleQuoteOutputFolder = os.path.join( givenOutputFolderName, 'BOS_BibleQuote_' + ('Reexport/' if self.objectTypeString=='BibleQuote' else 'Export/' ) )
        swOutputFolder = os.path.join( givenOutputFolderName, 'BOS_Sword_' + ('Reexport/' if self.objectTypeString in ('Sword','CrosswireSword') else 'Export/' ) )
        tWOutputFolder = os.path.join( givenOutputFolderName, 'BOS_theWord_' + ('Reexport/' if self.objectTypeString=='theWord' else 'Export/' ) )
        MySwOutputFolder = os.path.join( givenOutputFolderName, 'BOS_MySword_' + ('Reexport/' if self.objectTypeString=='MySword' else 'Export/' ) )
        ESwOutputFolder = os.path.join( givenOutputFolderName, 'BOS_e-Sword_' + ('Reexport/' if self.objectTypeString=='e-Sword-Bible' else 'Export/' ) )
        MyBOutputFolder = os.path.join( givenOutputFolderName, 'BOS_MyBible_' + ('Reexport/' if self.objectTypeString=='MyBible' else 'Export/' ) )
        SwSOutputFolder = os.path.join( givenOutputFolderName, 'BOS_SwordSearcher_Export/' )
        DrOutputFolder = os.path.join( givenOutputFolderName, 'BOS_DrupalBible_' + ('Reexport/' if self.objectTypeString=='DrupalBible' else 'Export/' ) )
        accordanceOutputFolder = os.path.join( givenOutputFolderName, 'BOS_Accordance_Export/' )
        YETOutputFolder = os.path.join( givenOutputFolderName, 'BOS_YET_' + ('Reexport/' if self.objectTypeString=='YET' else 'Export/' ) )
        onlineBibleOutputFolder = os.path.join( givenOutputFolderName, 'BOS_OnlineBible_' + ('Reexport/' if self.objectTypeString=='OLB' else 'Export/' ) )
        photoOutputFolder = os.path.join( givenOutputFolderName, 'BOS_PhotoBible_Export/' )
        ODFOutputFolder = os.path.join( givenOutputFolderName, 'BOS_ODF_Export/' )
        TeXOutputFolder = os.path.join( givenOutputFolderName, 'BOS_TeX_Export/' )

        if not wantPhotoBible:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "BibleWriter.doAllExports: " + "Skipping PhotoBible export" )
            PhotoBibleExportResult = None
        if not wantODFs:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "BibleWriter.doAllExports: " + "Skipping ODF export" )
            ODFExportResult = None
        if not wantPDFs:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "BibleWriter.doAllExports: " + "Skipping TeX/PDF export" )
            TeXExportResult = None
        if not wantUSFM2:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "BibleWriter.doAllExports: " + "Skipping USFM2 export" )
            USFM2ExportResult = None
        if not wantUSX2:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "BibleWriter.doAllExports: " + "Skipping USX2 export" )
            USX2ExportResult = None

        # Pickle this Bible object
        # NOTE: This must be done before self.__setupWriter is called
        #       because the BRL object has a recursive pointer to self and the pickle fails
        if BibleOrgSysGlobals.debugFlag: pickleResult = self.toPickleObject( pickleOutputFolder ) # halts if fails
        else:
            try: pickleResult = self.toPickleObject( pickleOutputFolder )
            except (IOError,TypeError):
                pickleResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter.doAllExports: pickle( {pickleOutputFolder} ) failed." )
        if not self.doneSetupGeneric: self.__setupWriter()
        if 'discoveryResults' not in self.__dict__: self.discover()
        omittedExports = tuple( name for name,wanted in (('toPhotoBible',wantPhotoBible),('toODF',wantODFs),('toTeX',wantPDFs),('toUSFM2',wantUSFM2),('toUSX2XML',wantUSX2)) if not wanted )
        for line in getExportsNotKeptLines( self, omittedExports=omittedExports ): logger.info( f"doAllExports: Not kept in {line}" )

        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag:
            # no try/except calls so it halts on errors rather than continuing
            pickledBibleOutputResult = self.toPickledBible( pickledBibleOutputFolder )
            listOutputResult = self.makeLists( listOutputFolder )
            BCVExportResult = self.toBOSBCV( BCVOutputFolder )
            pseudoUSFMExportResult = self.toPseudoUSFM( pseudoUSFMOutputFolder )
            if wantUSFM2: USFM2ExportResult = self.toUSFM2( USFM2OutputFolder )
            USFM3ExportResult = self.toUSFM3( USFM3OutputFolder )
            ESFMExportResult = self.toESFM( ESFMOutputFolder )
            textExportResult = self.toText( textOutputFolder )
            VPLExportResult = self.toVPL( VPLOutputFolder )
            SPBExportResult = self.toSPB( SPBOutputFolder )
            markdownExportResult = self.toMarkdown( markdownOutputFolder )
            #D43ExportResult = self.toDoor43( D43OutputFolder )
            htmlExportResult = self.toHTML5( htmlOutputFolder )
            EPUBExportResult = self.toEPUB( EPUBOutputFolder )
            BDExportResult = self.toBibleDoor( BDOutputFolder )
            EWBExportResult = self.toEasyWorshipBible( EWBOutputFolder )
            if wantUSX2: USX2ExportResult = self.toUSX2XML( USX2OutputFolder )
            USX3ExportResult = self.toUSXXML( USX3OutputFolder )
            USJExportResult = self.toUSJ( USJOutputFolder )
            USFXExportResult = self.toUSFXXML( USFXOutputFolder )
            OSISExportResult = self.toOSISXML( OSISOutputFolder )
            ZefExportResult = self.toZefaniaXML( zefOutputFolder )
            HagExportResult = self.toHaggaiXML( hagOutputFolder )
            OSExportResult = self.toOpenSongXML( OSOutputFolder )
            RoundtripXMLExportResult = self.toRoundtripXML( roundtripOutputFolder )
            BebliaExportResult = self.toBebliaXML( bebliaOutputFolder )
            BibleQuoteExportResult = self.toBibleQuote( bibleQuoteOutputFolder )
            swExportResult = self.toSwordModule( swOutputFolder )
            tWExportResult = self.totheWord( tWOutputFolder )
            MySwExportResult = self.toMySword( MySwOutputFolder )
            ESwExportResult = self.toESword( ESwOutputFolder )
            MyBExportResult = self.toMyBible( MyBOutputFolder )
            SwSExportResult = self.toSwordSearcher( SwSOutputFolder )
            DrExportResult = self.toDrupalBible( DrOutputFolder )
            AccordanceExportResult = self.toAccordance( accordanceOutputFolder )
            YETExportResult = self.toYET( YETOutputFolder )
            OnlineBibleExportResult = self.toOnlineBible( onlineBibleOutputFolder )
            if wantPhotoBible: PhotoBibleExportResult = self.toPhotoBible( photoOutputFolder )
            if wantODFs: ODFExportResult = self.toODF( ODFOutputFolder )
            if wantPDFs: TeXExportResult = self.toTeX( TeXOutputFolder ) # Put this last since it's slowest

        # NOTE: We can't pickle sqlite3.Cursor objects so can not use multiprocessing here for e-Sword Bibles or commentaries
        elif self.objectTypeString not in ('CrosswireSword','e-Sword-Bible','e-Sword-Commentary','MyBible') \
        and BibleOrgSysGlobals.maxProcesses > 1 \
        and not BibleOrgSysGlobals.alreadyMultiprocessing: # Process all the exports with different threads
            # We move the three longest processes to the top here,
            #   so they start first to help us get finished quicker on multiCPU systems.
            self.__outputProcesses = [self.toPhotoBible if wantPhotoBible else None,
                                    #self.toODF if wantODFs else None,
                                    self.toTeX if wantPDFs else None,
                                    self.toPickledBible, self.makeLists,
                                    self.toBOSBCV, self.toPseudoUSFM,
                                    self.toUSFM2 if wantUSFM2 else None, self.toUSFM3, self.toESFM, self.toText, self.toVPL, self.toSPB,
                                    self.toMarkdown, #self.toDoor43,
                                    self.toHTML5, self.toEPUB,
                                    self.toBibleDoor, self.toEasyWorshipBible,
                                    self.toUSX2XML if wantUSX2 else None, self.toUSXXML, self.toUSJ, self.toUSFXXML, self.toOSISXML,
                                    self.toZefaniaXML, self.toHaggaiXML, self.toOpenSongXML,
                                    self.toRoundtripXML, self.toBebliaXML, self.toBibleQuote,
                                    self.toSwordModule, self.totheWord, self.toMySword, self.toESword, self.toMyBible,
                                    self.toSwordSearcher, self.toDrupalBible, self.toAccordance, self.toYET, self.toOnlineBible, ]
            self.__outputFolders = [photoOutputFolder, #ODFOutputFolder,
                                    TeXOutputFolder,
                                    pickledBibleOutputFolder, listOutputFolder,
                                    BCVOutputFolder, pseudoUSFMOutputFolder,
                                    USFM2OutputFolder, USFM3OutputFolder, ESFMOutputFolder,
                                    textOutputFolder, VPLOutputFolder, SPBOutputFolder,
                                    markdownOutputFolder, #D43OutputFolder,
                                    htmlOutputFolder, EPUBOutputFolder, BDOutputFolder, EWBOutputFolder,
                                    USX2OutputFolder, USX3OutputFolder, USJOutputFolder, USFXOutputFolder, OSISOutputFolder,
                                    zefOutputFolder, hagOutputFolder, OSOutputFolder,
                                    roundtripOutputFolder, bebliaOutputFolder, bibleQuoteOutputFolder,
                                    swOutputFolder, tWOutputFolder, MySwOutputFolder, ESwOutputFolder, MyBOutputFolder,
                                    SwSOutputFolder, DrOutputFolder, accordanceOutputFolder, YETOutputFolder, onlineBibleOutputFolder, ]
            assert len(self.__outputFolders) == len(self.__outputProcesses)
            numWorkers = getNumExportWorkers( len(self.__outputProcesses) )
            runODFAlongside = wantODFs and numWorkers >= MINIMUM_WORKERS_FOR_PARALLEL_ODF
            if runODFAlongside: numWorkers -= 1 # Because the ODF process has its own copy of the Bible object as well
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter.doAllExports: Running {len(self.__outputProcesses)} exports on {numWorkers} CPUs" )
            if BibleOrgSysGlobals.verbosityLevel > 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from various exports may be interspersed." )
            workerSettings = BibleOrgSysGlobals.getWorkerSettings()
            if runODFAlongside: # Do this one separately (coz it often locks up, so it has its own timeouts)
                ODFProcess = multiprocessing.Process( target=_runODFExportProcess, args=(self, ODFOutputFolder, workerSettings, defaultControlFolderpath) )
                ODFProcess.start()
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            # With no timeout safeguard
            #with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                #results = pool.map( self.doExportHelper, zip(self.__outputProcesses,self.__outputFolders) ) # have the pool do our loads
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter.doAllExports: Got {len(results)} results" )
                #assert len(results) == len(self.__outputFolders)
                #PhotoBibleExportResult, ODFExportResult, TeXExportResult, \
                    #listOutputResult, BCVExportResult, pseudoUSFMExportResult, \
                    #USFM2ExportResult, ESFMExportResult, textExportResult, \
                    #markdownExportResult, D43ExportResult, htmlExportResult, BDExportResult, EWBExportResult, \
                    #USX2ExportResult, USX3ExportResult, USFXExportResult, OSISExportResult, ZefExportResult, HagExportResult, OSExportResult, \
                    #swExportResult, tWExportResult, MySwExportResult, ESwExportResult, MyBExportResult, SwSExportResult, DrExportResult, \
                        #= results
            # With safety timeout — more complex
            # timeoutFactors are average seconds per book
            timeoutFactor = 6 # Quicker exports — 2 minutes for 68 books — factor of 5 would allow almost 6 minutes
            if wantPhotoBible: timeoutFactor +=  40 # 30 minutes for 68 books (Feb2018) = 27
            #if wantODFs: timeoutFactor = max( timeoutFactor, 100 ) # Over a minute for longer books with LO v5.4 on my system
            if wantPDFs: timeoutFactor += 12 # seems about 2 minutes for 68 books
            processorFactor = 1.0 # Make bigger for a slower CPU, or can make smaller for a fast one
            timeoutSeconds = max( 60, int(timeoutFactor*len(self.books)*processorFactor) ) # (was 1200s=20m but failed for projects with > 66 books)
            # Use a new process for each export so that memory from the previous export is always released
            pool = multiprocessing.Pool( processes=numWorkers, maxtasksperchild=1,
                                            initializer=_setUpExportProcess, initargs=(workerSettings, defaultControlFolderpath) )
            asyncResultObject = pool.map_async( self.doExportHelper, zip(self.__outputProcesses,self.__outputFolders), chunksize=1 ) # have the pool do our loads
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "async results1 are", asyncResultObject )
            pool.close() # Can't add more workers to the pool now
            asyncResultObject.wait( timeoutSeconds ) # Wait for every worker to finish
            # Once the timeout has finished we can try to get the results
            if asyncResultObject.ready():
                results = asyncResultObject.get()
            else:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter.doAllExports: Got a timeout after {timeoutSeconds} seconds" )
                pool.terminate() # No results available now
                #pool.join()
                #results = asyncResultObject.get() # Should work now
                # Just have to assume everything requested worked (timeoutSeconds will count as True yet be different)
                results = [None if process is None else timeoutSeconds for process in self.__outputProcesses]
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "async results2 are", results )
            BibleOrgSysGlobals.alreadyMultiprocessing = False
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"BibleWriter.doAllExports: Multiprocessing got {len(results)} results" )
            assert len(results) == len(self.__outputFolders)
            ( PhotoBibleExportResult, #ODFExportResult,
                TeXExportResult,
                pickledBibleOutputResult, listOutputResult, BCVExportResult, pseudoUSFMExportResult,
                USFM2ExportResult, USFM3ExportResult, ESFMExportResult, textExportResult, VPLExportResult, SPBExportResult,
                markdownExportResult, #D43ExportResult,
                htmlExportResult, EPUBExportResult, BDExportResult, EWBExportResult,
                USX2ExportResult, USX3ExportResult, USJExportResult, USFXExportResult, OSISExportResult, ZefExportResult, HagExportResult, OSExportResult,
                RoundtripXMLExportResult, BebliaExportResult, BibleQuoteExportResult,
                swExportResult, tWExportResult, MySwExportResult, ESwExportResult, MyBExportResult, SwSExportResult,
                DrExportResult, AccordanceExportResult, YETExportResult, OnlineBibleExportResult ) = results
            if runODFAlongside:
                ODFProcess.join()
                if ODFProcess.exitcode not in (0,1): logger.critical( f"BibleWriter.doAllExports: toODF process died with exit code {ODFProcess.exitcode}" )
                ODFExportResult = ODFProcess.exitcode == 0
            elif wantODFs: ODFExportResult = self._tryODFExport( ODFOutputFolder )

        else: # Just single threaded and not debugging
            try: pickledBibleOutputResult = self.toPickledBible( pickledBibleOutputFolder )
            except Exception as err:
                pickledBibleOutputResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toPickledBible: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toPickledBible: Oops, failed with {err}!" )
            try: listOutputResult = self.makeLists( listOutputFolder )
            except Exception as err:
                listOutputResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.makeLists: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.makeLists: Oops, failed with {err}!" )
            try: BCVExportResult = self.toBOSBCV( BCVOutputFolder )
            except Exception as err:
                BCVExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toBOSBCV: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toBOSBCV: Oops, failed with {err}!" )
            try: pseudoUSFMExportResult = self.toPseudoUSFM( pseudoUSFMOutputFolder )
            except Exception as err:
                pseudoUSFMExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toPseudoUSFM: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toPseudoUSFM: Oops, failed with {err}!" )
            if wantUSFM2:
                try: USFM2ExportResult = self.toUSFM2( USFM2OutputFolder )
                except Exception as err:
                    USFM2ExportResult = False
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toUSFM2: Unexpected {err}: {traceback.format_exc()})' )
                    logger.error( f"BibleWriter.doAllExports.toUSFM2: Oops, failed with {err}!" )
            try: USFM3ExportResult = self.toUSFM3( USFM3OutputFolder )
            except Exception as err:
                USFM3ExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toUSFM3: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toUSFM3: Oops, failed with {err}!" )
            try: ESFMExportResult = self.toESFM( ESFMOutputFolder )
            except Exception as err:
                ESFMExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toESFM: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toESFM: Oops, failed with {err}!" )
            try: textExportResult = self.toText( textOutputFolder )
            except Exception as err:
                textExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toText: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toText: Oops, failed with {err}!" )
            try: VPLExportResult = self.toVPL( VPLOutputFolder )
            except Exception as err:
                VPLExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toVPL: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toVPL: Oops, failed with {err}!" )
            try: SPBExportResult = self.toSPB( SPBOutputFolder )
            except Exception as err:
                SPBExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toSPB: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toSPB: Oops, failed with {err}!" )
            try: markdownExportResult = self.toMarkdown( markdownOutputFolder )
            except Exception as err:
                markdownExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toMarkdown: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toMarkdown: Oops, failed with {err}!" )
            #try: D43ExportResult = self.toDoor43( D43OutputFolder )
            #except Exception as err:
                #D43ExportResult = False
                # vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toDoor43: Unexpected {err}: {traceback.format_exc()})' )
                # logger.error( f"BibleWriter.doAllExports.toDoor43: Oops, failed with {err}!" )
            try: htmlExportResult = self.toHTML5( htmlOutputFolder )
            except Exception as err:
                htmlExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toHTML5: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toHTML5: Oops, failed with {err}!" )
            try: EPUBExportResult = self.toEPUB( EPUBOutputFolder )
            except Exception as err:
                EPUBExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toEPUB: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toEPUB: Oops, failed with {err}!" )
            try: BDExportResult = self.toBibleDoor( BDOutputFolder )
            except Exception as err:
                BDExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toBibleDoor: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toBibleDoor: Oops, failed with {err}!" )
            try: EWBExportResult = self.toEasyWorshipBible( EWBOutputFolder )
            except Exception as err:
                EWBExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toEasyWorshipBible: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toEasyWorshipBible: Oops, failed with {err}!" )
            if wantUSX2:
                try: USX2ExportResult = self.toUSX2XML( USX2OutputFolder )
                except Exception as err:
                    USX2ExportResult = False
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toUSX2XML: Unexpected {err}: {traceback.format_exc()})' )
                    logger.error( f"BibleWriter.doAllExports.toUSX2XML: Oops, failed with {err}!" )
            try: USX3ExportResult = self.toUSXXML( USX3OutputFolder )
            except Exception as err:
                USX3ExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toUSXXML: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toUSXXML: Oops, failed with {err}!" )
            try: USJExportResult = self.toUSJ( USJOutputFolder )
            except Exception as err:
                USJExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toUSJ: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toUSJ: Oops, failed with {err}!" )
            try: USFXExportResult = self.toUSFXXML( USFXOutputFolder )
            except Exception as err:
                USFXExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toUSFXXML: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toUSFXXML: Oops, failed with {err}!" )
            try: OSISExportResult = self.toOSISXML( OSISOutputFolder )
            except Exception as err:
                OSISExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toOSISXML: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toOSISXML: Oops, failed with {err}!" )
            try: ZefExportResult = self.toZefaniaXML( zefOutputFolder )
            except Exception as err:
                ZefExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toZefaniaXML: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toZefaniaXML: Oops, failed with {err}!" )
            try: HagExportResult = self.toHaggaiXML( hagOutputFolder )
            except Exception as err:
                HagExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toHaggaiXML: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toHaggaiXML: Oops, failed with {err}!" )
            try: OSExportResult = self.toOpenSongXML( OSOutputFolder )
            except Exception as err:
                OSExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toOpenSongXML: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toOpenSongXML: Oops, failed with {err}!" )

            try: RoundtripXMLExportResult = self.toRoundtripXML( roundtripOutputFolder )
            except Exception as err:
                RoundtripXMLExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toRoundtripXML: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toRoundtripXML: Oops, failed with {err}!" )
            try: BebliaExportResult = self.toBebliaXML( bebliaOutputFolder )
            except Exception as err:
                BebliaExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toBebliaXML: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toBebliaXML: Oops, failed with {err}!" )

            try: BibleQuoteExportResult = self.toBibleQuote( bibleQuoteOutputFolder )
            except Exception as err:
                BibleQuoteExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toBibleQuote: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toBibleQuote: Oops, failed with {err}!" )
            try: swExportResult = self.toSwordModule( swOutputFolder )
            except Exception as err:
                swExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toSwordModule: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toSwordModule: Oops, failed with {err}!" )
            try: tWExportResult = self.totheWord( tWOutputFolder )
            except Exception as err:
                tWExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.totheWord: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.totheWord: Oops, failed with {err}!" )
            try: MySwExportResult = self.toMySword( MySwOutputFolder )
            except Exception as err:
                MySwExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toMySword: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toMySword: Oops, failed with {err}!" )
            try: ESwExportResult = self.toESword( ESwOutputFolder )
            except Exception as err:
                ESwExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toESword: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toESword: Oops, failed with {err}!" )
            try: MyBExportResult = self.toMyBible( MyBOutputFolder )
            except Exception as err:
                MyBExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toMyBible: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toMyBible: Oops, failed with {err}!" )
            try: SwSExportResult = self.toSwordSearcher( SwSOutputFolder )
            except Exception as err:
                SwSExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toSwordSearcher: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toSwordSearcher: Oops, failed with {err}!" )
            try: DrExportResult = self.toDrupalBible( DrOutputFolder )
            except Exception as err:
                DrExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toDrupalBible: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toDrupalBible: Oops, failed with {err}!" )
            try: AccordanceExportResult = self.toAccordance( accordanceOutputFolder )
            except Exception as err:
                AccordanceExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toAccordance: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toAccordance: Oops, failed with {err}!" )
            try: YETExportResult = self.toYET( YETOutputFolder )
            except Exception as err:
                YETExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toYET: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toYET: Oops, failed with {err}!" )
            try: OnlineBibleExportResult = self.toOnlineBible( onlineBibleOutputFolder )
            except Exception as err:
                OnlineBibleExportResult = False
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toOnlineBible: Unexpected {err}: {traceback.format_exc()})' )
                logger.error( f"BibleWriter.doAllExports.toOnlineBible: Oops, failed with {err}!" )
            if wantPhotoBible:
                try: PhotoBibleExportResult = self.toPhotoBible( photoOutputFolder )
                except Exception as err:
                    PhotoBibleExportResult = False
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toPhotoBible: Unexpected {err}: {traceback.format_exc()})' )
                    logger.error( f"BibleWriter.doAllExports.toPhotoBible: Oops, failed with {err}!" )
            if wantODFs:
                try: ODFExportResult = self.toODF( ODFOutputFolder )
                except Exception as err:
                    ODFExportResult = False
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toODF: Unexpected {err}: {traceback.format_exc()})' )
                    logger.error( f"BibleWriter.doAllExports.toODF: Oops, failed with {err}!" )
            if wantPDFs: # Do TeX export last because it's slowest
                try: TeXExportResult = self.toTeX( TeXOutputFolder )
                except Exception as err:
                    TeXExportResult = False
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.doAllExports.toTeX: Unexpected {err}: {traceback.format_exc()})' )
                    logger.error( f"BibleWriter.doAllExports.toTeX: Oops, failed with {err}!" )

        results = { 'Pickle':pickleResult, 'pickledBibleOutput':pickledBibleOutputResult, 'listOutput':listOutputResult, 'BCVOutput':BCVExportResult,
                'pseudoUSFMExport':pseudoUSFMExportResult, 'USFM2Export':USFM2ExportResult, 'USFM3Export':USFM3ExportResult, 'ESFMExport':ESFMExportResult,
                'textExport':textExportResult, 'VPLExport':VPLExportResult, 'SPBExport':SPBExportResult,
                'markdownExport':markdownExportResult, #'D43Export':D43ExportResult,
                'htmlExport':htmlExportResult, 'EPUBExport':EPUBExportResult,
                'BibleDoorExport':BDExportResult, 'EasyWorshipBibleExport':EWBExportResult,
                'USX2Export':USX2ExportResult, 'USX3Export':USX3ExportResult, 'USJExport':USJExportResult, 'USFXExport':USFXExportResult, 'OSISExport':OSISExportResult,
                'ZefExport':ZefExportResult, 'HagExport':HagExportResult, 'OSExport':OSExportResult,
                'RoundtripXMLExport':RoundtripXMLExportResult, 'BebliaExport':BebliaExportResult, 'BibleQuoteExport':BibleQuoteExportResult,
                'swExport':swExportResult,
                'tWExport':tWExportResult, 'MySwExport':MySwExportResult, 'ESwExport':ESwExportResult, 'MyBExport':MyBExportResult,
                'SwSExport':SwSExportResult, 'DrExport':DrExportResult, 'AccordanceExport':AccordanceExportResult, 'YETExport':YETExportResult,
                'OnlineBibleExport':OnlineBibleExportResult,
                'PhotoBibleExport':PhotoBibleExportResult, 'ODFExport':ODFExportResult, 'TeXExport':TeXExportResult, }

        # Don't report success for XML files that can't even be parsed
        for exportName,exportFolder in ( ('USX2Export',USX2OutputFolder), ('USX3Export',USX3OutputFolder), ('USFXExport',USFXOutputFolder),
                                        ('OSISExport',OSISOutputFolder), ('ZefExport',zefOutputFolder), ('HagExport',hagOutputFolder),
                                        ('OSExport',OSOutputFolder), ('RoundtripXMLExport',roundtripOutputFolder), ('BebliaExport',bebliaOutputFolder) ):
            if results[exportName]: # Not if it wasn't requested or has already failed
                for malformedFilepath,syntaxError in findMalformedXMLFiles( exportFolder ):
                    logger.critical( f"BibleWriter.doAllExports: {exportName} failed because {malformedFilepath.name} is not well-formed XML: {syntaxError}" )
                    results[exportName] = False

        # XML files that don't match their schema are often still usable, so report them but don't count the export as failed
        #   (Only the exports that validate their files return a tuple.)
        invalid = [name for name,result in results.items() if isinstance( result, tuple ) and result[0]]
        for exportName in invalid:
            validationErrors = [line for line in str( results[exportName][2] ).splitlines() if ' error : ' in line] or str( results[exportName][2] ).splitlines()
            logger.error( f"BibleWriter.doAllExports: {exportName} didn't validate against its schema: {len(validationErrors):,} error{'' if len(validationErrors)==1 else 's'}{f', e.g., {validationErrors[0][:300]}' if validationErrors else ''}" )

        if BibleOrgSysGlobals.verbosityLevel > 1:
            skipped = [name for name,result in results.items() if result is None]
            failed = [name for name,result in results.items() if result is not None and not result]
            succeeded = [name for name,result in results.items() if result]
            if failed:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter.doAllExports finished: {len(succeeded)} succeeded, {len(failed)} FAILED ({', '.join(failed)}), {len(skipped)} not requested" )
            else:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter.doAllExports finished all {len(succeeded)} requested exports successfully ({len(skipped)} not requested)" )
            if invalid: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  but {', '.join(invalid)} didn't validate against {'its schema' if len(invalid)==1 else 'their schemas'}" )
        return results
    # end of BibleWriter.doAllExports
# end of class BibleWriter



def briefDemo() -> None:
    """
    Demonstrate reading and processing some Bible databases.
    """
    from BibleOrgSys.Formats.USFMBible import USFMBible
    from BibleOrgSys.InputOutput.USFMFilenames import USFMFilenames

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    BiblesFolderpath = Path( '/srv/Bibles/' )

    # Since this is only designed to be a virtual base class, it can't actually do much at all
    BW = BibleWriter()
    BW.objectNameString = 'Dummy test Bible Writer object'
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BW )


    if 0: # Test reading and writing a (shortish) USFM Bible (with ALL exports so it's SLOW)
        testData = ( # name, abbreviation, folder for USFM files
                ("USFM2-AllMarkers", 'USFM2-All', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/') ),
                ("USFM3-AllMarkers", 'USFM3-All', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/') ),
                ("UEP", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMErrorProject/') ),
                ("OEB", 'OEB', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM-OEB/') ),
                ("OSISTest1", 'OSIS1', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest1/') ),
                ) # You can put your USFM test folder here

        for j, (name, abbrev, testFolder) in enumerate( testData ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nBibleWriter A{j+1}/…" )
            if os.access( testFolder, os.R_OK ):
                UB = USFMBible( testFolder, name, abbrev )
                UB.load()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' ', UB )
                if BibleOrgSysGlobals.strictCheckingFlag: UB.check()
                if UB.books:
                    #result = UB.toBibleDoor(); vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{result[0]} {result[1]!r}\n{result[2]}" ); assert False, "We want to stop here"
                    doaResults = UB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                    if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the exported USFM files
                        outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Reexport/' )
                        fN = USFMFilenames( testFolder )
                        folderContents1 = os.listdir( testFolder ) # Originals
                        folderContents2 = os.listdir( outputFolderpath ) # Derived
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported USFM files…" )
                        for jj, (BBB,filename1) in enumerate( fN.getMaximumPossibleFilenameTuples() ):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, jj, BBB, filename1 )
                            UUU, nn = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper(), bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, jj, BBB, filename1, UUU )
                            filename2 = None
                            for fn in folderContents2:
                                if nn in fn and UUU in fn: filename2 = fn; break
                            if filename1 in folderContents1 and filename2 in folderContents2:
                                if BibleOrgSysGlobals.verbosityLevel > 2:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nAbout to compare {jj+1}: {BBB} {filename1} with {filename2}…" )
                                result = BibleOrgSysGlobals.fileCompareUSFM( filename1, filename2, testFolder, outputFolderpath )
                                if result and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Matched." )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  result", result )
                                #if BibleOrgSysGlobals.debugFlag:
                                    #if not result: assert False, "We want to stop here"
                            else:
                                if filename1 not in folderContents1: logger.warning( f"  1/ Couldn't find {filename1} ({BBB}) in {folderContents1}" )
                                if filename2 not in folderContents2: logger.warning( f"  2/ Couldn't find {filename2} ({UUU}) in {folderContents2}" )
                    break
                else: logger.error( f"Sorry, test folder {testFolder!r} has no loadable books." )
            else: logger.error( f"Sorry, test folder '{testFolder}' is not readable on this computer." )


    if 1: # Test reading and writing a USFM Bible (with MOST exports — unless debugging)
        testData = ( # name, abbreviation, folder for USFM files
                ("USFMTest1", 'USFM1', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/') ),
                #("USFMTest2", 'MBTV', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest2/') ),
                ) # You can put your USFM test folder here

        for j, (name, abbrev, testFolder) in enumerate( testData, start=1 ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nBibleWriter B{j}/ {abbrev} from {testFolder}…" )
            if os.access( testFolder, os.R_OK ):
                UB = USFMBible( testFolder, name, abbrev )
                UB.load()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f" {UB}" )
                if BibleOrgSysGlobals.strictCheckingFlag: UB.check()
                if UB.books:
                    if DEBUGGING_THIS_MODULE:
                        result = UB.toBibleDoor(); vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"result={result}" ); assert False, "We want to stop here"
                    myFlag = DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.verbosityLevel > 3
                    doaResults = UB.doAllExports( wantPhotoBible=myFlag, wantODFs=myFlag, wantPDFs=myFlag )
                    if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the exported USFM files
                        outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Reexport/' )
                        fN = USFMFilenames( testFolder )
                        folderContents1 = os.listdir( testFolder ) # Originals
                        folderContents2 = os.listdir( outputFolderpath ) # Derived
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported USFM files…" )
                        for jj, (BBB,filename1) in enumerate( fN.getMaximumPossibleFilenameTuples() ):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, jj, BBB, filename1 )
                            UUU, nn = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper(), bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, jj, BBB, filename1, UUU )
                            filename2 = None
                            for fn in folderContents2:
                                if nn in fn and UUU in fn: filename2 = fn; break
                            if filename1 in folderContents1 and filename2 in folderContents2:
                                if BibleOrgSysGlobals.verbosityLevel > 2:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nAbout to compare {jj+1}: {BBB} {filename1} with {filename2}…" )
                                result = BibleOrgSysGlobals.fileCompareUSFM( filename1, filename2, testFolder, outputFolderpath )
                                if result and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Matched." )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  result", result )
                                #if BibleOrgSysGlobals.debugFlag:
                                    #if not result: assert False, "We want to stop here"
                            else:
                                if filename1 not in folderContents1: logger.warning( f"  1/Couldn't find {filename1} ({BBB}) in {folderContents1}" )
                                if filename2 not in folderContents2: logger.warning( f"  2/Couldn't find {filename2} ({UUU}) in {folderContents2}" )
                        break
                else: logger.error( f"Sorry, test folder {testFolder!r} has no loadable books." )
            else: logger.error( f"Sorry, test folder '{testFolder}' is not readable on this computer." )


    if 0: # Test reading and writing any Bible
        from BibleOrgSys.UnknownBible import UnknownBible
        from BibleOrgSys.Bible import Bible
        testData = ( # name, abbreviation, folder for USFM files
                ('USFMTest1', 'USFM1', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/') ),
                ) # You can put your test folder here

        for j, (name, abbrev, testFolder) in enumerate( testData ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nBibleWriter C'+str(j+1)+'/…' )
            if os.access( testFolder, os.R_OK ):
                UnkB = UnknownBible( testFolder )
                result = UnkB.search( autoLoadAlways=True, autoLoadBooks=True )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Bible loaded", result )
                if isinstance( result, Bible ):
                    thisBible = result
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' ', thisBible )
                    if BibleOrgSysGlobals.strictCheckingFlag: thisBible.check()
                    thisBible.toBibleDoor(); assert False, "We want to stop here"
                    myFlag = DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.verbosityLevel > 3
                    doaResults = thisBible.doAllExports( wantPhotoBible=myFlag, wantODFs=myFlag, wantPDFs=myFlag )
                    if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the exported USFM files
                        outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Reexport/' )
                        fN = USFMFilenames( testFolder )
                        folderContents1 = os.listdir( testFolder ) # Originals
                        folderContents2 = os.listdir( outputFolderpath ) # Derived
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported USFM files…" )
                        for jj, (BBB,filename1) in enumerate( fN.getMaximumPossibleFilenameTuples() ):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, jj, BBB, filename1 )
                            UUU, nn = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper(), bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, jj, BBB, filename1, UUU )
                            filename2 = None
                            for fn in folderContents2:
                                if nn in fn and UUU in fn: filename2 = fn; break
                            if filename1 in folderContents1 and filename2 in folderContents2:
                                if BibleOrgSysGlobals.verbosityLevel > 2:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nAbout to compare {jj+1}: {BBB} {filename1} with {filename2}…" )
                                result = BibleOrgSysGlobals.fileCompareUSFM( filename1, filename2, testFolder, outputFolderpath )
                                if result and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Matched." )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  result", result )
                                #if BibleOrgSysGlobals.debugFlag:
                                    #if not result: assert False, "We want to stop here"
                            else:
                                if filename1 not in folderContents1: logger.warning( f"  1/ Couldn't find {filename1} ({BBB}) in {folderContents1}" )
                                if filename2 not in folderContents2: logger.warning( f"  2/ Couldn't find {filename2} ({UUU}) in {folderContents2}" )
                    break
                else:
                    logger.critical( f"Unable to load {abbrev} Bible from {testFolder!r}—aborting" )
            else: logger.error( f"Sorry, test folder '{testFolder}' is not readable on this computer." )


    if 0: # Test reading and writing a USX Bible
        from BibleOrgSys.Formats.USXXMLBible import USXXMLBible
        from BibleOrgSys.InputOutput.USXFilenames import USXFilenames
        testData = (
                #('Matigsalug', BibleOrgSysGlobals.BADBAD_PARALLEL_RESOURCES_BASE_FOLDERPATH.joinpath( '../../../../Data/Work/VirtualBox_Shared_Folder/PT7.3 Exports/USXExports/Projects/MBTV/') ),
                ('MatigsalugUSX', BibleOrgSysGlobals.BADBAD_PARALLEL_RESOURCES_BASE_FOLDERPATH.joinpath( '../../../../Data/Work/VirtualBox_Shared_Folder/PT7.4 Exports/USX Exports/MBTV/') ),
                ) # You can put your USX test folder here

        for j, (name, testFolder) in enumerate( testData ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nBibleWriter D'+str(j+1)+'/…' )
            if os.access( testFolder, os.R_OK ):
                UB = USXXMLBible( testFolder, name )
                UB.load()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' ', UB )
                if BibleOrgSysGlobals.strictCheckingFlag: UB.check()
                doaResults = UB.doAllExports( wantPhotoBible=True, wantODFs=False, wantPDFs=False )
                if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the derived USX XML files
                    outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USX_Reexport/' )
                    fN = USXFilenames( testFolder )
                    folderContents1 = os.listdir( testFolder ) # Originals
                    folderContents2 = os.listdir( outputFolderpath ) # Derived
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported USX files…" )
                    for jj, (BBB,filename) in enumerate( fN.getPossibleFilenameTuples() ):
                        if filename in folderContents1 and filename in folderContents2:
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{jj+1}: {BBB} {filename}" )
                            result = BibleOrgSysGlobals.fileCompareXML( filename, filename, testFolder, outputFolderpath )
                            if BibleOrgSysGlobals.debugFlag:
                                if not result: assert False, "We want to stop here"
                break
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )


    if 0: # Test reading USFM Bibles and exporting to theWord and MySword
        from BibleOrgSys.Formats.USFMBible import USFMBible
        from BibleOrgSys.Formats.theWordBible import theWordFileCompare
        mainFolderpath = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/' )
        testData = (
                ('aai', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/aai 2013-05-13/') ),
                ) # You can put your USFM test folder here

        for j, (name, testFolder) in enumerate( testData ):
            if os.access( testFolder, os.R_OK ):
                UB = USFMBible( testFolder, name )
                UB.load()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nBibleWriter E'+str(j+1)+'/', UB )
                #if BibleOrgSysGlobals.strictCheckingFlag: UB.check()
                #result = UB.totheWord()
                doaResults = UB.doAllExports( wantPhotoBible=True, wantODFs=True, wantPDFs=True )
                if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the supplied and the exported theWord modules
                    outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_theWord_Export/' )
                    if os.path.exists( mainFolderpath.joinpath( name + '.nt' ) ): ext = '.nt'
                    elif os.path.exists( mainFolderpath.joinpath( name + '.ont' ) ): ext = '.ont'
                    elif os.path.exists( mainFolderpath.joinpath( name + '.ot' ) ): ext = '.ot'
                    else: assert False, "We want to stop here"
                    fn1 = name + ext # Supplied
                    fn2 = name + ext # Created
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing supplied and exported theWord files…" )
                    result = theWordFileCompare( fn1, fn2, mainFolderpath, outputFolderpath, exitCount=10 )
                    if not result:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "theWord modules did NOT match" )
                        #if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                break
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )
# end of BibleWriter.briefDemo


def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    from BibleOrgSys.Formats.USFMBible import USFMBible
    from BibleOrgSys.InputOutput.USFMFilenames import USFMFilenames

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    BiblesFolderpath = Path( '/srv/Bibles/' )

    # Since this is only designed to be a virtual base class, it can't actually do much at all
    BW = BibleWriter()
    BW.objectNameString = 'Dummy test Bible Writer object'
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BW )


    if 0: # Test reading and writing a (shortish) USFM Bible (with ALL exports so it's SLOW)
        testData = ( # name, abbreviation, folder for USFM files
                ("USFM2-AllMarkers", 'USFM2-All', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/') ),
                ("USFM3-AllMarkers", 'USFM3-All', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/') ),
                ("UEP", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMErrorProject/') ),
                ("OEB", 'OEB', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM-OEB/') ),
                ("OSISTest1", 'OSIS1', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest1/') ),
                ) # You can put your USFM test folder here

        for j, (name, abbrev, testFolder) in enumerate( testData ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nBibleWriter A{j+1}/…" )
            if os.access( testFolder, os.R_OK ):
                UB = USFMBible( testFolder, name, abbrev )
                UB.load()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' ', UB )
                if BibleOrgSysGlobals.strictCheckingFlag: UB.check()
                if UB.books:
                    #result = UB.toBibleDoor(); vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{result[0]} {result[1]!r}\n{result[2]}" ); assert False, "We want to stop here"
                    doaResults = UB.doAllExports( wantPhotoBible=True, wantODFs=True, wantPDFs=True )
                    if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the exported USFM files
                        outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Reexport/' )
                        fN = USFMFilenames( testFolder )
                        folderContents1 = os.listdir( testFolder ) # Originals
                        folderContents2 = os.listdir( outputFolderpath ) # Derived
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported USFM files…" )
                        for jj, (BBB,filename1) in enumerate( fN.getMaximumPossibleFilenameTuples() ):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, jj, BBB, filename1 )
                            UUU, nn = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper(), bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, jj, BBB, filename1, UUU )
                            filename2 = None
                            for fn in folderContents2:
                                if nn in fn and UUU in fn: filename2 = fn; break
                            if filename1 in folderContents1 and filename2 in folderContents2:
                                if BibleOrgSysGlobals.verbosityLevel > 2:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nAbout to compare {jj+1}: {BBB} {filename1} with {filename2}…" )
                                result = BibleOrgSysGlobals.fileCompareUSFM( filename1, filename2, testFolder, outputFolderpath )
                                if result and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Matched." )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  result", result )
                                #if BibleOrgSysGlobals.debugFlag:
                                    #if not result: assert False, "We want to stop here"
                            else:
                                if filename1 not in folderContents1: logger.warning( f"  1/ Couldn't find {filename1} ({BBB}) in {folderContents1}" )
                                if filename2 not in folderContents2: logger.warning( f"  2/ Couldn't find {filename2} ({UUU}) in {folderContents2}" )
                else: logger.error( f"Sorry, test folder {testFolder!r} has no loadable books." )
            else: logger.error( f"Sorry, test folder '{testFolder}' is not readable on this computer." )


    if 1: # Test reading and writing a USFM Bible (with MOST exports — unless debugging)
        testData = ( # name, abbreviation, folder for USFM files
                #("CustomTest", 'Custom', '../'),
                #("USFMTest1", 'USFM1', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/'),
                #("USFMTest2", 'MBTV', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest2/'),
                #("ESFMTest1-LV", 'ESFM1', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ESFMTest1/'),
                #("ESFMTest2-RV", 'ESFM2', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ESFMTest2/'),
                #("WEB", 'WEB', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM-WEB/'),
                # ("Matigsalug", 'MBTV', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/' ) ),
                # ("Matigsalug", 'MBTV', Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/Exports/USX/MBTV/USFM.save/' ) ),
                #("MS-BT", 'MBTBT', Path( '/mnt/HDs/Matigsalug/Bible/MBTBT/') ),
                #("MS-ABT", 'MBTABT', Path( '/mnt/HDs/Matigsalug/Bible/MBTABT/') ),
                #("WEB2", 'WEB', BiblesFolderpath.joinpath( 'English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/') ),
                #("WEB3", 'WEB', BiblesFolderpath.joinpath( 'From eBible/WEB/eng-web_usfm 2013-07-18/'),
                #("WEB4", 'WEB', BiblesFolderpath.joinpath( 'English translations/WEB (World English Bible)/2014-03-05 eng-web_usfm/') ),
                #("WEB5", 'WEB', BiblesFolderpath.joinpath( 'English translations/WEB (World English Bible)/2014-04-23 eng-web_usfm/') ),
                #("WEB6", 'WEB', BiblesFolderpath.joinpath( 'English translations/WEB (World English Bible)/2017-08-22 eng-web_usfm') ),
                #("WEBLatest", 'WEB', BiblesFolderpath.joinpath( 'USFM Bibles/Haiola USFM test versions/eng-web_usfm/') ),
                ('ULT','ULT',BiblesFolderpath.joinpath( 'English translations/unfoldingWordVersions/en_ult/') ),
                #('UST','UST',BiblesFolderpath.joinpath( 'English translations/unfoldingWordVersions/en_ust/') ),
                #('UEB','UEB',BiblesFolderpath.joinpath( 'English translations/Door43Versions/UEB/en_ueb/') ),
                #('ULB','ULB',BiblesFolderpath.joinpath( 'English translations/Door43Versions/ULB/en_ulb/') ),
                #('UDB','UDB',BiblesFolderpath.joinpath( 'English translations/Door43Versions/UDB/en_udb/') ),
                ) # You can put your USFM test folder here

        for j, (name, abbrev, testFolder) in enumerate( testData ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nBibleWriter B{j+1}/ {abbrev} from {testFolder}…" )
            if os.access( testFolder, os.R_OK ):
                UB = USFMBible( testFolder, givenName=name, givenAbbreviation=abbrev )
                if name in ('ULT','UST'): UB.uWencoded = True
                UB.load()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f" {UB}" )
                if BibleOrgSysGlobals.strictCheckingFlag: UB.check()
                if UB.books:
                    if DEBUGGING_THIS_MODULE:
                        # result = UB.toUSXXML(); vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"result={result}" ); assert False, "We want to stop here"
                        result = UB.makeLists(); vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"result={result}" ); assert False, "We want to stop here"
                    myFlag = DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.verbosityLevel > 3
                    doaResults = UB.doAllExports( wantPhotoBible=myFlag, wantODFs=myFlag, wantPDFs=myFlag )
                    if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the exported USFM files
                        outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Reexport/' )
                        fN = USFMFilenames( testFolder )
                        folderContents1 = os.listdir( testFolder ) # Originals
                        folderContents2 = os.listdir( outputFolderpath ) # Derived
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported USFM files…" )
                        for jj, (BBB,filename1) in enumerate( fN.getMaximumPossibleFilenameTuples() ):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, jj, BBB, filename1 )
                            UUU, nn = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper(), bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, jj, BBB, filename1, UUU )
                            filename2 = None
                            for fn in folderContents2:
                                if nn in fn and UUU in fn: filename2 = fn; break
                            if filename1 in folderContents1 and filename2 in folderContents2:
                                if BibleOrgSysGlobals.verbosityLevel > 2:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nAbout to compare {jj+1}: {BBB} {filename1} with {filename2}…" )
                                result = BibleOrgSysGlobals.fileCompareUSFM( filename1, filename2, testFolder, outputFolderpath )
                                if result and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Matched." )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  result", result )
                                #if BibleOrgSysGlobals.debugFlag:
                                    #if not result: assert False, "We want to stop here"
                            else:
                                if filename1 not in folderContents1: logger.warning( f"  1/Couldn't find {filename1} ({BBB}) in {folderContents1}" )
                                if filename2 not in folderContents2: logger.warning( f"  2/Couldn't find {filename2} ({UUU}) in {folderContents2}" )
                else: logger.error( f"Sorry, test folder {testFolder!r} has no loadable books." )
            else: logger.error( f"Sorry, test folder '{testFolder}' is not readable on this computer." )


    if 0: # Test reading and writing any Bible
        from BibleOrgSys.UnknownBible import UnknownBible
        from BibleOrgSys.Bible import Bible
        testData = ( # name, abbreviation, folder for USFM files
                #('USFM2-AllMarkers', 'USFM2-All', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/'),
                #('USFM3-AllMarkers', 'USFM3-All', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/'),
                #('CustomTest', 'Custom', '../'),
                #('USFMTest1', 'USFM1', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/'),
                #('USFMTest2', 'MBTV', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest2/'),
                #('ESFMTest1', 'ESFM1', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ESFMTest1/'),
                #('ESFMTest2', 'ESFM2', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ESFMTest2/'),
                #('WEB', 'WEB', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM-WEB/'),
                #('OEB', 'OEB', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM-OEB/'),
                #('Matigsalug', 'MBTV', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/') ),
                #('MS-BT', 'MBTBT', Path( '/mnt/HDs/Matigsalug/Bible/MBTBT/') ),
                #('MS-ABT', 'MBTABT', Path( '/mnt/HDs/Matigsalug/Bible/MBTABT/') ),
                #('WEB', 'WEB', BiblesFolderpath.joinpath( 'English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/') ),
                #('WEB', 'WEB', BiblesFolderpath.joinpath( 'From eBible/WEB/eng-web_usfm 2013-07-18/') ),
                #('WEB', 'WEB', BiblesFolderpath.joinpath( 'English translations/WEB (World English Bible)/2014-03-05 eng-web_usfm/') ),
                #('WEB', 'WEB', BiblesFolderpath.joinpath( 'English translations/WEB (World English Bible)/2014-04-23 eng-web_usfm/') ),
                #('OSISTest1', 'OSIS1', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest1/'),
                ) # You can put your test folder here

        for j, (name, abbrev, testFolder) in enumerate( testData ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nBibleWriter C'+str(j+1)+'/…' )
            if os.access( testFolder, os.R_OK ):
                UnkB = UnknownBible( testFolder )
                result = UnkB.search( autoLoadAlways=True, autoLoadBooks=True )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Bible loaded", result )
                if isinstance( result, Bible ):
                    thisBible = result
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' ', thisBible )
                    if BibleOrgSysGlobals.strictCheckingFlag: thisBible.check()
                    thisBible.toBibleDoor(); assert False, "We want to stop here"
                    myFlag = DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.verbosityLevel > 3
                    doaResults = thisBible.doAllExports( wantPhotoBible=myFlag, wantODFs=myFlag, wantPDFs=myFlag )
                    if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the exported USFM files
                        outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Reexport/' )
                        fN = USFMFilenames( testFolder )
                        folderContents1 = os.listdir( testFolder ) # Originals
                        folderContents2 = os.listdir( outputFolderpath ) # Derived
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported USFM files…" )
                        for jj, (BBB,filename1) in enumerate( fN.getMaximumPossibleFilenameTuples() ):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, jj, BBB, filename1 )
                            UUU, nn = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper(), bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, jj, BBB, filename1, UUU )
                            filename2 = None
                            for fn in folderContents2:
                                if nn in fn and UUU in fn: filename2 = fn; break
                            if filename1 in folderContents1 and filename2 in folderContents2:
                                if BibleOrgSysGlobals.verbosityLevel > 2:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nAbout to compare {jj+1}: {BBB} {filename1} with {filename2}…" )
                                result = BibleOrgSysGlobals.fileCompareUSFM( filename1, filename2, testFolder, outputFolderpath )
                                if result and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Matched." )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  result", result )
                                #if BibleOrgSysGlobals.debugFlag:
                                    #if not result: assert False, "We want to stop here"
                            else:
                                if filename1 not in folderContents1: logger.warning( f"  1/ Couldn't find {filename1} ({BBB}) in {folderContents1}" )
                                if filename2 not in folderContents2: logger.warning( f"  2/ Couldn't find {filename2} ({UUU}) in {folderContents2}" )
                else:
                    logger.critical( f"Unable to load {abbrev} Bible from {testFolder!r}—aborting" )
            else: logger.error( f"Sorry, test folder '{testFolder}' is not readable on this computer." )


    if 0: # Test reading and writing a USX Bible
        from BibleOrgSys.Formats.USXXMLBible import USXXMLBible
        from BibleOrgSys.InputOutput.USXFilenames import USXFilenames
        testData = (
                #('Matigsalug', BibleOrgSysGlobals.BADBAD_PARALLEL_RESOURCES_BASE_FOLDERPATH.joinpath( '../../../../Data/Work/VirtualBox_Shared_Folder/PT7.3 Exports/USXExports/Projects/MBTV/') ),
                ('MatigsalugUSX', BibleOrgSysGlobals.BADBAD_PARALLEL_RESOURCES_BASE_FOLDERPATH.joinpath( '../../../../Data/Work/VirtualBox_Shared_Folder/PT7.4 Exports/USX Exports/MBTV/') ),
                ) # You can put your USX test folder here

        for j, (name, testFolder) in enumerate( testData ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nBibleWriter D'+str(j+1)+'/…' )
            if os.access( testFolder, os.R_OK ):
                UB = USXXMLBible( testFolder, name )
                UB.load()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' ', UB )
                if BibleOrgSysGlobals.strictCheckingFlag: UB.check()
                doaResults = UB.doAllExports( wantPhotoBible=True, wantODFs=False, wantPDFs=False )
                if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the derived USX XML files
                    outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USX_Reexport/' )
                    fN = USXFilenames( testFolder )
                    folderContents1 = os.listdir( testFolder ) # Originals
                    folderContents2 = os.listdir( outputFolderpath ) # Derived
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported USX files…" )
                    for jj, (BBB,filename) in enumerate( fN.getPossibleFilenameTuples() ):
                        if filename in folderContents1 and filename in folderContents2:
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{jj+1}: {BBB} {filename}" )
                            result = BibleOrgSysGlobals.fileCompareXML( filename, filename, testFolder, outputFolderpath )
                            if BibleOrgSysGlobals.debugFlag:
                                if not result: assert False, "We want to stop here"
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )


    if 0: # Test reading USFM Bibles and exporting to theWord and MySword
        from BibleOrgSys.Formats.USFMBible import USFMBible
        from BibleOrgSys.Formats.theWordBible import theWordFileCompare
        mainFolderpath = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/' )
        testData = (
                ('aai', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/aai 2013-05-13/') ),
                ('acc', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/accNT 2012-01-20/') ),
                ('acf', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/acfDBL 2013-02-03/') ),
                ('acr-n', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/acrNDBL 2013-03-08/') ),
                ('acr-t', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/accTDBL 2013-03-08/') ),
                ('agr', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/agrDBL 2013-03-08/') ),
                ('agu', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/aguDBL 2013-03-08/') ),
                ('ame', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/ameDBL 2013-02-13/') ),
                ('amr', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/amrDBL 2013-02-13/') ),
                ('apn', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/apnDBL 2013-02-13/') ),
                ('apu', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/apuDBL 2013-02-14/') ),
                ('apy', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/apyDBL 2013-02-15/') ),
                ('arn', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/arnDBL 2013-03-08/') ),
                ('auc', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/aucDBL 2013-02-26/') ),
                ) # You can put your USFM test folder here

        for j, (name, testFolder) in enumerate( testData ):
            if os.access( testFolder, os.R_OK ):
                UB = USFMBible( testFolder, name )
                UB.load()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nBibleWriter E'+str(j+1)+'/', UB )
                #if BibleOrgSysGlobals.strictCheckingFlag: UB.check()
                #result = UB.totheWord()
                doaResults = UB.doAllExports( wantPhotoBible=True, wantODFs=True, wantPDFs=True )
                if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the supplied and the exported theWord modules
                    outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_theWord_Export/' )
                    if os.path.exists( mainFolderpath.joinpath( name + '.nt' ) ): ext = '.nt'
                    elif os.path.exists( mainFolderpath.joinpath( name + '.ont' ) ): ext = '.ont'
                    elif os.path.exists( mainFolderpath.joinpath( name + '.ot' ) ): ext = '.ot'
                    else: assert False, "We want to stop here"
                    fn1 = name + ext # Supplied
                    fn2 = name + ext # Created
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing supplied and exported theWord files…" )
                    result = theWordFileCompare( fn1, fn2, mainFolderpath, outputFolderpath, exitCount=10 )
                    if not result:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "theWord modules did NOT match" )
                        #if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )
# end of BibleWriter.fullDemo

if __name__ == '__main__':
    multiprocessing.set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( SHORT_PROGRAM_NAME, PROGRAM_VERSION )
# end of BibleWriter.py
