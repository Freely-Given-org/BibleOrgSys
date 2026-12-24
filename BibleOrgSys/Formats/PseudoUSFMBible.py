#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# PseudoUSFMBible.py
#
# Module exporting a Bible as pseudo-USFM files
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for exporting a Bible as pseudo-USFM files, i.e., our internal Bible format (for debugging, etc.).
    For more details see InternalBible.py and InternalBibleBook.py

    createPseudoUSFMFiles( BibleObject, outputFolderpath:Path )

The code was moved here from BibleWriter.py in December 2026.
"""
from pathlib import Path
import logging
import os
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint
from BibleOrgSys.Internals.InlineMarkup import advancePrechapterV
from BibleOrgSys.Internals.InternalBibleBook import BOS_NESTING_MARKERS
import bos_books_codes_py
from usfm_markers_py import USFM_PRECHAPTER_MARKERS


LAST_MODIFIED_DATE = '2026-12-25' # by Claude for RJH
SHORT_PROGRAM_NAME = "PseudoUSFMBible"
PROGRAM_NAME = "Pseudo-USFM Bible exporter"
PROGRAM_VERSION = '0.01'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


MAX_PSEUDO_USFM_INDENT_LEVEL = 16 # Nested lists can have verses at each level, e.g., chapters c s1 list li1 v list li2 v list li3 v list li4 v (15)


logger = logging.getLogger( SHORT_PROGRAM_NAME )


def createPseudoUSFMFiles( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Write the pseudo USFM out directly (for debugging, etc.).
        May write the rawLines 2-tuples to .rSFM files (if _rawLines still exists)
        Always writes the processed 5-tuples to .pSFM files (from _processedLines).

    Called by BibleWriter.toPseudoUSFM (which does the set-up).
    """
    NUM_INDENT_SPACES = 3
    INDENT_SPACES = ' ' * NUM_INDENT_SPACES

    # Write the raw and pseudo-USFM files
    for j, (BBB,bookObject) in enumerate( BibleObject.books.items() ):
        try: rawUSFMData = bookObject._rawLines
        except AttributeError: rawUSFMData = None # it's been deleted  :-(
        if rawUSFMData:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\ninternalBibleBookData", internalBibleBookData[:50] ); assert False, "We want to stop here"
            #USFMAbbreviation = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB )
            #USFMNumber = bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )

            filename = f"{j:02}_{BBB}_BibleWriter.rSFM"
            filepath = os.path.join( outputFolderpath, BibleOrgSysGlobals.makeSafeFilename( filename ) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f'  toPseudoUSFM: Writing {filepath!r}…' )
            with open( filepath, 'wt', encoding='utf-8' ) as myFile:
                if BibleOrgSysGlobals.prependBOMFlag:
                    myFile.write( BibleOrgSysGlobals.BOM )
                for marker,text in rawUSFMData:
                    myFile.write( f"{marker}: {text!r}\n" )

        internalBibleBookData = bookObject._processedLines
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\ninternalBibleBookData", internalBibleBookData[:50] ); assert False, "We want to stop here"
        USFMAbbreviation = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB )
        USFMNumber = bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )

        filename = f"{j:02}_{BBB}_BibleWriter.pSFM"
        filepath = os.path.join( outputFolderpath, BibleOrgSysGlobals.makeSafeFilename( filename ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f'  toPseudoUSFM: Writing {filepath!r}…' )
        indentLevel = 0
        C, V = '-1', '-1' # So first/id line starts at -1:0
        with open( filepath, 'wt', encoding='utf-8' ) as myFile:
            if BibleOrgSysGlobals.prependBOMFlag:
                myFile.write( BibleOrgSysGlobals.BOM )
            for entry in internalBibleBookData:
                marker, adjText, cleanText, extras = entry.getMarker(), entry.getAdjustedText(), entry.getCleanText(), entry.getExtras()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(marker), repr(cleanText), repr(adjText) )
                if marker in USFM_PRECHAPTER_MARKERS:
                    if BibleObject.doExtraChecking:
                        assert C=='-1' or marker=='rem' or marker.startswith('mte')
                    V = advancePrechapterV( V )
                if marker == 'c': C, V = adjText, '0'
                elif marker == 'v': V = adjText

                myFile.write( f"{INDENT_SPACES*indentLevel}{' ' if len(marker)<2 and marker not in ('h',) else ''}{marker} = {repr(adjText) if adjText is not None else ''} {repr(cleanText) if cleanText and cleanText!=adjText else ''} {entry.getExtras().fullSummary() if extras else ''}\n" )

                if marker in BOS_NESTING_MARKERS:
                    indentLevel += 1
                elif indentLevel and marker[0]=='¬': indentLevel -= 1
                # Nested lists add levels, e.g., BSB NUM 1:10 is chapters c s1 list li1 v list li2 (8)
                if indentLevel > MAX_PSEUDO_USFM_INDENT_LEVEL:
                    logger.warning( f"BibleWriter.toPseudoUSFM: {BBB} {C}:{V} unexpectedly deep nesting: indentLevel={indentLevel} marker={marker}" )
                    if BibleObject.doExtraChecking: assert indentLevel <= MAX_PSEUDO_USFM_INDENT_LEVEL
        if BibleObject.doExtraChecking: assert indentLevel == 0

    # Now create a zipped collection
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping PseudoUSFM files…" )
    zf = zipfile.ZipFile( os.path.join( outputFolderpath, 'AllFiles.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
    for filename in os.listdir( outputFolderpath ):
        if not filename.endswith( '.zip' ):
            filepath = os.path.join( outputFolderpath, filename )
            zf.write( filepath, filename ) # Save in the archive without the path
    zf.close()

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toPseudoUSFM finished successfully." )
    return True
# end of PseudoUSFMBible.createPseudoUSFMFiles
