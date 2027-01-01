#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# SoftProjectorBible.py
#
# Module exporting a Bible as a SoftProjector .spb file
#
# Copyright (C) 2010-2027 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for exporting a Bible as a SoftProjector .spb file.

    createSoftProjectorBible( BibleObject, outputFolderpath:Path )

The code was moved here from BibleWriter.py in December 2026.

CHANGELOG:
    2026-12-25 Keep the text of table rows, and remove optional line breaks (//)
"""
from pathlib import Path
import logging
import os
import re

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint
from BibleOrgSys.Internals.InlineMarkup import VERSE_CHARACTER_MARKER_RE, cleanVerseText, removeOptionalLineBreaks, replaceTableCellMarkers
from BibleOrgSys.Internals.ExportHelpers import joinLetteredVerses
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
import bos_books_codes_py


LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "SoftProjectorBible"
PROGRAM_NAME = "SoftProjector Bible exporter"
PROGRAM_VERSION = '0.02'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


logger = logging.getLogger( SHORT_PROGRAM_NAME )


def createSoftProjectorBible( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Write the Bible in SoftProjector .spb format (format version 1).

    The export contains metadata, a book table, and one tab-separated
    verse record per verse. Headings, introductions, notes, and other
    non-verse markers aren't included.

    Called by BibleWriter.toSPB (which does the set-up).
    """
    def getSPBText( adjText:str ) -> str:
        text = cleanVerseText( adjText )
        if '\\t' in text: text = replaceTableCellMarkers( text )[0] # There's no tables, so we just write the text of the cells
        return VERSE_CHARACTER_MARKER_RE.sub( '', removeOptionalLineBreaks( text ) )

    name = BibleObject.abbreviation or BibleObject.shortName or BibleObject.name or 'Bible'
    filename = BibleOrgSysGlobals.makeSafeFilename( f'{name}.spb' )
    filepath = os.path.join( outputFolderpath, filename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f'  toSPB: Writing {filepath!r}…' )

    bookEntries = []
    unhandledBooks = []
    for BBB,bookObject in BibleObject.books.items():
        try:
            bookNumber = bos_books_codes_py.get_reference_number( BBB )
            bookName = bos_books_codes_py.get_english_name_nr( BBB )
        except KeyError:
            unhandledBooks.append( BBB )
            continue
        bookEntries.append( (BBB, bookObject, bookNumber, bookName, bookObject.getNumChapters()) )

    title = BibleObject.name or BibleObject.shortName or name
    abbreviation = BibleObject.abbreviation or name
    information = BibleObject.getSetting( 'Copyright' ) or BibleObject.getSetting( 'Rights' ) or BibleObject.getSetting( 'Information' ) or BibleObject.getExportSetting( 'Copyright' )
    information = str(information).replace( '\r\n', '\n' ).replace( '\r', '\n' ).replace( '\n', '@%' )
    rightToLeft = BibleObject.getExportSetting( 'RightToLeft' )
    rightToLeftText = '1' if rightToLeft and str(rightToLeft).lower() not in ('0','false','no','f','n','') else ''

    numVerses = 0
    ignoredMarkers = set()
    with open( filepath, 'wt', encoding='utf-8' ) as myFile:
        myFile.write( '##spDataVersion:\t1\n' )
        myFile.write( f'##Title:\t{title}\n' )
        myFile.write( f'##Abbreviation:\t{abbreviation}\n' )
        myFile.write( f'##Information:\t{information}\n' )
        myFile.write( f'##RightToLeft:\t{rightToLeftText}\n' )
        for _,_,bookNumber,bookName,chapterCount in bookEntries:
            myFile.write( f'{bookNumber}\t{bookName}\t{chapterCount}\n' )
        myFile.write( '-----\n' )

        for BBB,bookObject,bookNumber,_,_ in bookEntries:
            C = V = None
            verseBits = []

            def writeVerse() -> None:
                nonlocal numVerses
                if C is None or V is None: return
                verseText = ' '.join( ' '.join( verseBits ).split() )
                if not verseText: return
                myFile.write( f'B{bookNumber:03}C{int(C):03}V{int(V):03}\t'
                              f'{bookNumber}\t{C}\t{V}\t{verseText}\n' )
                numVerses += 1

            for entry in joinLetteredVerses( bookObject._processedLines ): # This format only has plain verse numbers
                marker = entry.getMarker()
                if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker in ('c#','v=','vp#'):
                    continue
                if marker == 'c':
                    writeVerse()
                    C, V, verseBits = entry.getCleanText().strip(), None, []
                elif marker == 'v':
                    writeVerse()
                    V = re.match( r'\d*', entry.getCleanText().strip() ).group()
                    if not V or V == '0': V = None
                    verseBits = []
                    if C is None: C = '1'
                elif marker in ('v~','p~','tr'):
                    if V is not None: verseBits.append( getSPBText( entry.getAdjustedText() or '' ) )
                elif (entry.getCleanText() or '').strip():
                    ignoredMarkers.add( marker )
            writeVerse()

    if ignoredMarkers:
        logger.info( f"toSPB: Ignored markers were {ignoredMarkers}" )
    if unhandledBooks:
        logger.warning( f"toSPB: Unable to write books {unhandledBooks} (no reference number)" )
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  toSPB wrote {numVerses:,} verses to {filepath}" )

    # Also create a zipped version (matches OpenSong/EasyWorship exports)
    try:
        import zipfile
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} SoftProjector file…" )
        zf = zipfile.ZipFile( str(filepath)+'.zip', 'w', compression=zipfile.ZIP_DEFLATED )
        zf.write( filepath, filename )
        zf.close()
    except Exception as err:
        logging.warning( f"toSPB: Unable to create zipped copy of {filepath}: {err}" )

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toSPB finished successfully." )
    return numVerses > 0
# end of SoftProjectorBible.createSoftProjectorBible
