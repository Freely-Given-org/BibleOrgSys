#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# PlainTextBible.py
#
# Module exporting a Bible as plain text files
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for exporting a Bible as plain text files.

    createPlainTextFiles( BibleObject, outputFolderpath:Path )

The code was moved here from BibleWriter.py in December 2026.
"""
from pathlib import Path
import logging
import os
import re
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint
from BibleOrgSys.Internals.ExportHelpers import getPublishedChapterNumber
from BibleOrgSys.Internals.InlineMarkup import MULTIPLE_SPACES_RE, removeMilestonesAndAttributes, removeOptionalLineBreaks
from BibleOrgSys.Reference.BookCode import BookCode
from bible_organisational_system import withPublishedVerseNumbers
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_ALL_INTRODUCTION_MARKERS, USFM_BIBLE_PARAGRAPH_MARKERS


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "PlainTextBible"
PROGRAM_NAME = "Plain text Bible exporter"
PROGRAM_VERSION = '0.05'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


logger = logging.getLogger( SHORT_PROGRAM_NAME )


def createPlainTextFiles( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Write the pseudo USFM out into a simple plain-text format.
        The format varies, depending on whether or not there are paragraph markers in the text.
        Introductions and several other fields are ignored.

    Called by BibleWriter.toText (which does the set-up).
    """
    outputFolderpath2 = os.path.join( outputFolderpath, 'Without_ByteOrderMarker' )
    if not os.access( outputFolderpath2, os.F_OK ): os.makedirs( outputFolderpath2 ) # Make the empty folder if there wasn't already one there

    ignoredMarkers = set()

    # First determine our format
    columnWidth = 80
    #verseByVerse = True

    try:
        import bible_organisational_system
        if hasattr(bible_organisational_system, 'exportToText'):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint('Normal', DEBUGGING_THIS_MODULE, "  toText: Using Rust bible_organisational_system for parallel plain text export...")
            ignoredMarkers = bible_organisational_system.exportToText(BibleObject.books, str(outputFolderpath), columnWidth)
            
            # Zip the output folders to match Python's expectations
            for folder in (outputFolderpath, outputFolderpath2):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping text files in {folder}…" )
                zf = zipfile.ZipFile( os.path.join( folder, 'AllTextFiles.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
                for filename in os.listdir( folder ):
                    filepath = os.path.join( folder, filename )
                    if not filename.endswith( '.zip' ) and os.path.isfile( filepath ):
                        zf.write( filepath, filename ) # Save in the archive without the path
                zf.close()
            
            if ignoredMarkers:
                logger.info( f"toText: Ignored markers were {ignoredMarkers}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  WARNING: Ignored toText markers were {ignoredMarkers}" )

            if BibleOrgSysGlobals.maxProcesses > 1:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toText finished successfully." )
            return True
    except ImportError:
        pass

    ALTERNATE_NUMBER_RE = re.compile( r'\\\+?(?:ca|va) ([^\\]*)\\\+?(?:ca|va)\*' )
    MARKER_RE = re.compile( r'\\(?:t[hc][rc]?[0-9]+-[0-9]+|\+?[a-z0-9]+)(?:\*| )?' ) # The same as when making the clean text in the Rust processing code

    def plainTextWithAlternateNumbers( entry ) -> str:
        """
        Returns the clean text of the entry, but with any alternate chapter or verse numbers (\\ca and \\va) in brackets, e.g., "(3:1)",
            so that they don't run into the text or into the chapter number (as in UHB JOL 2:27 and 3)
        (The same as plain_text_with_alternate_numbers in the Rust export code.)
        """
        adjustedText = entry.getAdjustedText()
        if not adjustedText or ('\\ca ' not in adjustedText and '\\va ' not in adjustedText): return entry.getCleanText()
        bracketedText, _ = removeMilestonesAndAttributes( ALTERNATE_NUMBER_RE.sub( r'(\1)', adjustedText ) )
        return MARKER_RE.sub( '', removeOptionalLineBreaks( bracketedText.lstrip() ) )
    # end of createPlainTextFiles.plainTextWithAlternateNumbers

    def getVerselessLineStart( marker:str ) -> str|None:
        """
        Returns how a line begins in a book that has no verses, e.g., a preface or glossary (or None if it just continues the line).

        The introduction paragraphs and headings are left out of ordinary books, but they're the main contents of these ones.
        (The same as verseless_line_start in the Rust export code.)
        """
        if marker.startswith( 'imt' ): return None # These are handled with the other main titles
        if marker in ('is','is1','is2','iot', 's','s1','s2','s3','s4', 'ms','ms1','ms2','ms3'): return '\n\n'
        if marker in ('tr','b','ib','nb') or marker in USFM_ALL_INTRODUCTION_MARKERS or marker in USFM_BIBLE_PARAGRAPH_MARKERS: return '\n'
        return None
    # end of createPlainTextFiles.getVerselessLineStart

    def writeTextFile( BBB:BookCode, internalBibleBookData, columnWidth, wtfOutputFolder, withBOMFlag ) -> None:
        """
        Helper function to write the actual text file
        """
        filename = f"BOS-BibleWriter-{BBB}.txt"
        filepath = os.path.join( wtfOutputFolder, BibleOrgSysGlobals.makeSafeFilename( filename ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f'  toText: Writing {filepath!r}…' )
        textBuffer = ''
        with open( filepath, 'wt', encoding='utf-8' ) as myFile:
            if withBOMFlag:
                try: myFile.write(BibleOrgSysGlobals.BOM)
                except UnicodeEncodeError: # why does this fail on Windows???
                    logger.critical( "toText.writeTextFile: Unable to write BOM to file" )
            gotVP = None
            hasVerses = any( entry.getMarker()=='v' for entry in internalBibleBookData )
            for entryIndex,entry in enumerate( internalBibleBookData ):
                marker, text = entry.getMarker(), plainTextWithAlternateNumbers( entry ) # Clean text has no notes or character formatting
                if marker.startswith('¬') or marker in ('c#','v=','list','ilist'): # (list has its level number as the text)
                    continue # silent ignore some of our added markers
                if marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('r','sp','cp','ie'):
                    ignoredMarkers.add( marker ) # Just ignore these lines
                elif marker == 'h':
                    if textBuffer: myFile.write( f"{textBuffer}" ); textBuffer = ''
                    myFile.write( f"{text}\n\n" )
                elif not hasVerses and (lineStart := getVerselessLineStart( marker )):
                    if textBuffer.strip(): myFile.write( textBuffer )
                    textBuffer = lineStart + MULTIPLE_SPACES_RE.sub( ' ', text )
                elif hasVerses and marker in USFM_ALL_INTRODUCTION_MARKERS: # Drop the introduction
                    ignoredMarkers.add( marker )
                elif marker in ('mt1','mt2','mt3','mt4', 'imt1','imt2','imt3','imt4',):
                    if textBuffer: myFile.write( f"{textBuffer}" ); textBuffer = ''
                    myFile.write( f"\n{' '*((columnWidth-len(text))//2)}{text}\n" )
                elif marker in ('mte1','mte2', 'imte1','imte2',):
                    if textBuffer: myFile.write( f"{textBuffer}" ); textBuffer = ''
                    myFile.write( f"\n{' '*((columnWidth-len(text))//2)}{text}\n\n" )
                elif marker == 'c':
                    C = text
                    if textBuffer: myFile.write( f"{textBuffer}" ); textBuffer = ''
                    myFile.write( f"\n\nChapter {getPublishedChapterNumber( internalBibleBookData, entryIndex ) or text}" )
                elif marker == 'c~': # Anything after the chapter number, e.g., an alternate chapter number like "(4)"
                    if text: myFile.write( f" {text}" )
                elif marker == 'vp#': # This precedes a v field and has the verse number to be printed
                    gotVP = text # Just remember it for now
                elif marker == 'v':
                    V = text
                    if gotVP: # this is the verse number to be published
                        text = gotVP
                        gotVP = None
                    if textBuffer: myFile.write( f"{textBuffer}" ); textBuffer = ''
                    myFile.write( f"\n{text} " )
                elif marker == 'd': # Psalm titles are part of the text, so put them on their own line
                    if text:
                        if textBuffer: myFile.write( f"{textBuffer}" )
                        textBuffer = '\n' + MULTIPLE_SPACES_RE.sub( ' ', text )
                elif marker in ('p','pi1','pi2','pi3', 's1','s2','s3','s4', 'ms1','ms2','ms3',): # Drop out these fields
                    ignoredMarkers.add( marker )
                elif text:
                    #if marker not in ('XXXp~','v~'): # The most common ones
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toText.writeTextFile: Using marker {marker!r}:{text!r}" )
                    textBuffer += (' ' if textBuffer and textBuffer[-1] != '\n' else '') + MULTIPLE_SPACES_RE.sub( ' ', text ) # There can be a double space where a note was
            if textBuffer: myFile.write( f"{textBuffer}\n" ) # Write the last bit

                #if verseByVerse:
                    #myFile.write( "{} ({}): {!r} {!r} {}\n" \
                        #.format( entry.getMarker(), entry.getOriginalMarker(), entry.getAdjustedText(), entry.getCleanText(), entry.getExtras() ) )

        # Now create a zipped collection
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping text files…" )
        zf = zipfile.ZipFile( os.path.join( wtfOutputFolder, 'AllTextFiles.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
        for filename in os.listdir( wtfOutputFolder ):
            if not filename.endswith( '.zip' ):
                filepath = os.path.join( wtfOutputFolder, filename )
                zf.write( filepath, filename ) # Save in the archive without the path
        zf.close()

    # Main code for toText()
    # Write the plain text files
    for BBB,bookObject in BibleObject.books.items():
        # NOTE: We currently write ALL books, even though some books (e.g., FRT,GLS,XXA,… may end up blank)
        writeTextFile( BBB, withPublishedVerseNumbers( bookObject._processedLines ), columnWidth, outputFolderpath, withBOMFlag=True )
        writeTextFile( BBB, withPublishedVerseNumbers( bookObject._processedLines ), columnWidth, outputFolderpath2, withBOMFlag=False )

    if ignoredMarkers:
        logger.info( f"toText: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  WARNING: Ignored toText markers were {ignoredMarkers}" )

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toText finished successfully." )
    return True
# end of PlainTextBible.createPlainTextFiles
