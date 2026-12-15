#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# ESwordBible.py
#
# Module handling "e-Sword" Bible module files
#
# Copyright (C) 2013-2020 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading e-Sword Bible files, and writing (exporting) them.
These can be downloaded from: http://www.BibleSupport.com and http://www.biblemodulesresource.com.
Official e-Sword modules (and many others) are encrypted so can't be read here.

An e-Sword Bible module (.bblx) is an SQLite3 database with
    a Details table (one row: Description, Abbreviation, Comments, Version, Font, RightToLeft, OT, NT, Apocrypha, Strong), and
    a Bible table with one row per verse (Book number 1-66, Chapter, Verse, Scripture) in the KJV versification.

The Scripture text is plain text or RTF (see http://en.wikipedia.org/wiki/Rich_Text_Format), e.g., as in real modules:
    \\cf10\\b\\i A Heading\\cf0\\b0\\i0\\line   for a section heading
    \\cf15\\i added\\cf0\\i0   for added words
    \\line   for a new line (and \\par for a new paragraph)
    \\'b6   (¶) in some modules for the start of a paragraph
    \\uN? (or \\'xx for Windows-1252)   for non-ASCII characters
The reader converts the RTF into theWord tags and then uses the theWord reader (see Formats/theWordBible.py).
The writer composes the verses as for theWord and then converts the tags to RTF.
    Footnotes, cross-references, poetry indents, Strong's numbers and the words of Jesus aren't exported.
"""

LAST_MODIFIED_DATE = '2026-12-15' # by RJH
SHORT_PROGRAM_NAME = "e-SwordBible"
PROGRAM_NAME = "e-Sword Bible format handler"
PROGRAM_VERSION = '0.42'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


import html
import logging
import os
import re
from pathlib import Path
import sqlite3
import multiprocessing

import usfm_markers_py
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BookCode import BookCode



FILENAME_ENDINGS_TO_ACCEPT = ('.BBLX',) # Must be UPPERCASE here
BIBLE_FILENAME_ENDINGS_TO_ACCEPT = ('.BBLX',) # Must be UPPERCASE here



def ESwordBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | ESwordBible | int | None':
    """
    Given a folder, search for e-Sword Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one e-Sword Bible is found,
        returns the loaded ESwordBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"ESwordBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"ESwordBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"ESwordBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" ESwordBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles = [], []
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                continue # don't visit these directories
            foundFolders.append( something )
        elif os.path.isfile( somepath ):
            somethingUpper = something.upper()
            somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
            #ignore = False
            #for ending in FILENAME_ENDINGS_TO_IGNORE:
                #if somethingUpper.endswith( ending): ignore=True; break
            #if ignore: continue
            #if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
            if somethingUpperExt in FILENAME_ENDINGS_TO_ACCEPT:
                foundFiles.append( something )

    # See if there's an ESwordBible project here in this given folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        lastFilenameFound = thisFilename
        numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "ESwordBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"{PROGRAM_NAME_VERSION} doing autoload of {lastFilenameFound}…" )
            eSB = ESwordBible( givenFolderName, lastFilenameFound )
            if autoLoad or autoLoadBooks: eSB.preload()
            if autoLoadBooks: eSB.load() # Load and process the database
            return eSB
        return numFound
    elif looksHopeful and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"ESwordBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    ESwordBibleFileCheck: Looking for files in {tryFolderName!r}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                    #ignore = False
                    #for ending in FILENAME_ENDINGS_TO_IGNORE:
                        #if somethingUpper.endswith( ending): ignore=True; break
                    #if ignore: continue
                    #if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
                    if somethingUpperExt in FILENAME_ENDINGS_TO_ACCEPT:
                        foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder

        # See if there's an e-Sword project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            foundProjects.append( (tryFolderName, thisFilename,) )
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "ESwordBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad and autoLoadBooks):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"{PROGRAM_NAME_VERSION} doing autoload of {foundProjects[0][1]}…" )
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            eSB = ESwordBible( foundProjects[0][0], foundProjects[0][1] )
            if autoLoad or autoLoadBooks: eSB.preload()
            if autoLoadBooks: eSB.load() # Load and process the database
            return eSB
        return numFound
# end of ESwordBibleFileCheck



def handleRTFLine( self, myName, BBB:BookCode, C:str, V:str, originalLine, bookObject, myGlobals ) -> None:
    """
    self here is a BibleObject

    Adjusts the formatting of the RTF line for Bible reference BBB C:V
        and then writes it to the bookObject.

    C and V might be strings or integers

    Try to convert display formatting to semantic formatting as much as possible

    myGlobals dict contains flags.

    Appends pseudo-USFM results to the supplied bookObject.

    NOTE: originalLine can be None here.

    NOTE: There are no checks in here yet to discover nested character-formatting markers.  :-(
    """
    if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag:
        #if DEBUGGING_THIS_MODULE:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ESwordModule.handleRTFLine( {myName} {BBB} {C}:{V} {myGlobals!r} … {originalLine}" )
        assert originalLine is None or '\r' not in originalLine
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ESwordModule.handleRTFLine: {BBB} {C}:{V} {originalLine!r}" )
    line = originalLine

    writtenV = False
    if V==1: appendedCFlag = False
    if C!=1 and V==1: bookObject.addLine( 'c', str(C) ); appendedCFlag = True

    # It seems that some commentaries can have newlines in the entries
    line = line.replace( '\n', '#$#' ) # Replace \n with our temporary newline sequence

    # Now we have to convert RTF codes to our internal codes
    # First do special characters
    line = line.replace( '\\ldblquote', '“' ).replace( '\\rdblquote', '”' ) \
                .replace( '\\lquote', '‘' ).replace( '\\rquote', '’' ) \
                .replace( '\\emdash', '—' ).replace( '\\endash', '–' )
    # Now do Unicode characters
    while True: # Find patterns like \\'d3
        match = re.search( r"\\'[0-9a-f][0-9a-f]", line )
        if not match: break
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, originalLine )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, line )
        #h1, h2 = line[match.start()+2], line[match.start()+3]
        i = int( line[match.start()+2:match.end()], 16 ) # Convert two hex characters to decimal
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, h1, h2, i, chr(i) )
        line = line[:match.start()] + chr( i ) + line[match.end():]
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, line )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(line) )
    while True: # Find patterns like \\u253?
        match = re.search( r'\\u[1-2][0-9][0-9]\?', line )
        if not match: break
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, originalLine )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, line )
        #h1, h2 = line[match.start()+2], line[match.start()+3]
        i = int( line[match.start()+2:match.end()-1] ) # Convert three digits to decimal
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, h1, h2, i, chr(i) )
        line = line[:match.start()] + chr( i ) + line[match.end():]
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, line )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(line) )

    # We will temporarily use ~^~ instead of backslash so we can distinguish our own codes from the RTF codes
    # Try to guess some semantic formatting
    #line = re.sub( r'\\cf14 (.+?)\\cf0', r'~^~add \1~^~add*', line )
    #line = re.sub( r'\\cf15\\i (.+?)\\cf0\\i0', r'~^~add \1~^~add*', line )
    line = re.sub( r'\\cf6\\super (.{1,5})\\cf1\\nosupersub[ —”]', r'~^~ord \1~^~ord*', line ) # For Free Bible -- ordinal gives superscript
    line = re.sub( r'\\cf6\\super (.{1,5})\\cf0\\i0\\b0\\ulnone\\nosupersub', r'~^~ord \1~^~ord*', line ) # For Free Bible at end of line -- ordinal gives superscript

    # Stuff to just remove -- not sure what most of this RTF stuff is about yet
    while True:
        line = line.lstrip()
        changed = False
        for stuff in ( '\\viewkind4', '\\uc1', '\\nowidctlpar',
                '\\paperw12240', '\\paperh15840',
                '\\fi-360','\\li360',
                '\\tx360','\\tx720', '\\tx1440', '\\tx2160' '\\tx2880', '\\tx3600', '\\tx4320','\\tx5040','\\tx5760','\\tx6480','\\tx7200', '\\tx7920', '\\tx8640', '\\tx9360', '\\tx10080',
                '\\margl1440', '\\margt1440', '\\margr1440', '\\margb1440', '\\deftab1134', '\\widowctrl',
                '\\formshade', '\\sectd', '\\pard', '\\keepn',
                '\\headery720', '\\footery720', '\\pgwsxn12240', '\\pghsxn15840', '\\marglsxn1800',
                '\\margtsxn1440', '\\margrsxn1800', '\\margbsxn1440', '\\pgbrdropt32',
                '\\s17', '\\s1', '\\sa120','\\sb120'
                '\\itap0', '\\nosupersub', '\\ulnone',
                '\\cf15','\\cf14','\\cf10', '\\cf1','\\cf0',
                '\\lang1030', '\\lang1033', '\\f0', '\\i0', '\\b0', ):
            if line.startswith( stuff ): line = line[len(stuff):]; changed = True
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "stuff", repr(stuff) )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "line", repr(line[:20]) )
            #if line.startswith( '\\pd' ): assert False, "We want to stop here"
        if not changed: break
    for stuff in ( '\\nosupersub', '\\ulnone', '\\b0', '\\i0', '\\cf0', ):
        if line.endswith( stuff ): line = line[:-len(stuff)]
    if BibleOrgSysGlobals.debugFlag: savedLine = line

    # Try to guess some semantic formatting
    line = re.sub( r'\\b\\i\\f0 (.+?)\\cf0\\b0\\i0\\line', r'~^~s1 \1*#$#', line ) # section heading
    line = re.sub( r'\\cf10\\b\\i (.+?)\\cf0\\b0\\i0\\line', r'~^~s1 \1*#$#', line ) # section heading in LEB
    line = re.sub( r'\\cf14 (.+?)\\cf0', r'~^~add \1~^~add*', line )
    line = re.sub( r'\\cf15\\i (.+?)\\cf0\\i0', r'~^~add \1~^~add*', line )
    line = re.sub( r'\\cf15\\i(.+?)\\cf0\\i0 ', r'~^~add \1~^~add*', line ) # LEB (error???)
    line = re.sub( r'^\\i (.+?)\\cf0\\i0 ', r'~^~add \1~^~add*', line ) # LEB (error???)
    line = re.sub( r'{\\cf15\\I (.+?)}', r'~^~add \1~^~add*', line )
    line = re.sub( r'{\\cf15 (.+?)}', r'~^~add \1~^~add*', line )
    line = re.sub( r'\\i\\f0 (.+?)\\cf0\\i0', r'~^~add \1~^~add*', line )

    # Unfortunately, it's all display formatting, no semantic formatting  :-(
    # NOTE: This doesn't handle nesting yet
    line = re.sub( r'{\\cf10\\b\\i (.+?)\\cf0\\b0\\i0', r'~^~bdit \1~^~bdit*', line )
    line = re.sub( r'{\\b (.+?)}', r'~^~bd \1~^~bd*', line )
    line = re.sub( r'{\\cf15\\i (.+?)}', r'~^~it \1~^~it*', line )
    line = re.sub( r'{\\cf10\\i (.+?)}', r'~^~it \1~^~it*', line ) # What is different about these?
    line = re.sub( r'{\\cf2\\i (.+?)}', r'~^~it \1~^~it*', line )
    line = re.sub( r'{\\i (.+?)}', r'~^~it \1~^~it*', line )
    line = re.sub( r'{\\i(.+?)}', r'~^~it \1~^~it*', line ) # Also occurs without the space in some modules
    line = re.sub( r'{\\qc (.+?)}', r'~^~qc \1~^~qc*', line )

    line = line.replace( '\\b1', '~^~bd ' ).replace( '\\b0', '~^~bd*' )
    line = line.replace( '\\cf15\\i ', '~^~+it ' ).replace( '\\cf14\\i0', '~^~it*' ) # Attempt to handle some nesting in LEB
    line = line.replace( '\\i ', '~^~it ' ).replace( '\\i1', '~^~it ' ).replace( '\\i0', '~^~it*' )

    # Not sure what this is
    line = re.sub( r'{\\cf2\\super (.+?)}', r'', line ) # Notes like '[2]' -- deleted for now
    line = line.replace( '\\cf2  \\cf0', '' ) # LEB
    line = line.replace( '\\cf0 ', '' ) # Calvin
    line = line.replace( '\\loch\\f0', '' ).replace( '\\hich\\f0', '' ) # Calvin

    line = line.replace( '\\par\\par', '\\par' )
    #line = line.replace( '\\par', '#$#~^~p' ) # Hits \\pard wrongly
    line = re.sub( r'\\par([^d])', r'#$#~^~p\1', line )
    line = line.replace( '\\m ', '#$#~^~m ' )

    # Handle module formatting errors -- formatting that goes across verses!
    line = line.replace( '{\\cf2\\super [ ','[ ' ) # In one module Luke 22:42 -- weird
    line = line.replace( '{\\cf 2 [','[' ) # In one module John 1:4 -- weird
    line = line.replace( ']}',']' ) # In one module Luke 22:44; 23:34 -- weird
    if myName=="Lexham English Bible": line = line.replace( '\\cf14 ','') # Not sure what this is in LEB

    # Handle other left-overs
    line = line \
                .replace( '\\pard', '' ) \
                .replace( '\\keepn', '' ) \
                .replace( '\\sa120', '' ) \
                .replace( '\\sb120', '' )

    # Check what's left at the end
    line = line.replace( '\\line', '#$#' ) # Use this for our newline marker
    line = line.strip() # There seem to be extra spaces in many modules
    if '\\' in line or '{' in line or '}' in line:
        if BibleOrgSysGlobals.debugFlag:
            logging.error( f"{myName} original line: {originalLine!r}" )
            logging.error( f"Saved line: {savedLine!r}" )
        logging.error( f"ESwordModule.load: Doesn't handle {BBB} {C}:{V} formatted line yet: {line!r}" )
        if 1: # Unhandled stuff -- not done properly yet… xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
            line = re.sub( '<(.+?)>', '', line ) # Remove all remaining sets of angle brackets
        if 0 and BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
    line = line.replace( '~^~', '\\' ) # Restore our internal formatting codes


    if '#$#' in line: # We need to break the original line into different USFM markers
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nMessing with segments: {BBB} {C}:{V} {line!r}" )
        segments = line.split( '#$#' )
        assert len(segments) >= 2
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " segments (split by backslash):", segments )
        leftovers = ''
        for segment in segments:
            if segment and segment[0] == '\\':
                bits = segment.split( None, 1 )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " bits", bits )
                marker = bits[0][1:]
                if len(bits) == 1:
                    #if bits[0] in ('\\p','\\b'):
                    if usfm_markers_py.is_newline_marker( marker ):
                        if C==1 and V==1 and not appendedCFlag: bookObject.addLine( 'c', str(C) ); appendedCFlag = True
                        bookObject.addLine( marker, '' )
                    else:
                        logging.error( f"It seems that we had a blank {bits[0]!r} field in {originalLine!r}" )
                        #assert False, "We want to stop here"
                else:
                    assert len(bits) == 2
                    if 0 and BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{BBB} {C}:{V} {originalLine!r}" )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "line", repr(line) )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "seg", repr(segment) )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "segments:", segments )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bits", bits )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "marker", marker )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "leftovers", repr(leftovers) )
                    if usfm_markers_py.is_newline_marker( marker ):
                        if BibleOrgSysGlobals.debugFlag:
                            assert marker in ('mt1','mt2','mt3', 's1','s2','s3', 'p', 'q1','q2','q3', 'm', 'r', 'b',)
                        bookObject.addLine( marker, bits[1] )
                    elif not writtenV:
                        bookObject.addLine( 'v', f'{V} \\{marker} {segment}' )
                        writtenV = True
                    else: leftovers += f'\\{marker} {segment}'
            else: # What is segment is blank (\\NL* at end of line)???
                if C==1 and V==1 and not appendedCFlag: bookObject.addLine( 'c', str(C) ); appendedCFlag = True
                if not writtenV:
                    bookObject.addLine( 'v', f'{V} {leftovers+segment}' )
                    writtenV = True
                else:
                    bookObject.addLine( 'v~', leftovers+segment )
                leftovers = ''
                #if myGlobals['haveParagraph']:
                    #bookObject.addLine( 'p', '' )
                    #myGlobals['haveParagraph'] = False
        if leftovers:
            if 1 or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                logging.critical( f"ESwordModule.handleRTFLine: Had leftovers {leftovers!r} from {originalLine!r}" )
            else:
                logging.critical( f"ESwordModule.handleRTFLine: Had leftovers {leftovers!r}" )
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag: assert not leftovers
    else: # no newlines in the middle
        if C in (0,'0') and V in (0,'0'):
            bookObject.addLine( 'ip', line )
        else:
            if C==1 and V==1 and not appendedCFlag: bookObject.addLine( 'c', str(C) ); appendedCFlag = True
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, repr(line) )
            bookObject.addLine( 'v', f'{V} {line}' )
# end of ESwordModule.handleRTFLine


def handleHTMLLine( self, myName, BBB:BookCode, C:str, V:str, originalLine, bookObject, myGlobals ) -> None:
    """
    self here is a BibleObject

    Adjusts the formatting of the RTF line for Bible reference BBB C:V
        and then writes it to the bookObject.

    C and V might be strings or integers

    Try to convert display formatting to semantic formatting as much as possible

    myGlobals dict contains flags.

    Appends pseudo-USFM results to the supplied bookObject.

    NOTE: originalLine can be None here.

    NOTE: There are no checks in here yet to discover nested character-formatting markers.  :-(
    """
    if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag:
        #if DEBUGGING_THIS_MODULE:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ESwordModule.handleHTMLLine( {myName} {BBB} {C}:{V} {myGlobals!r} … {originalLine}" )
        assert originalLine is None or '\r' not in originalLine
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ESwordModule.handleHTMLLine: {BBB} {C}:{V} {originalLine!r}" )
    line = originalLine

    if line and line[0]=='\n': line = line[1:] # Remove leading newline
    if line and line[-1]=='\n': line = line[:-1] # Remove trailing newline
    line = line.replace( '\n', '<br />' )

    writtenV = False
    if V==1: appendedCFlag = False
    if C!=1 and V==1: bookObject.addLine( 'c', str(C) ); appendedCFlag = True

    if '#$#' in line: # We need to break the original line into different USFM markers
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nMessing with segments: {BBB} {C}:{V} {line!r}" )
        segments = line.split( '#$#' )
        assert len(segments) >= 2
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " segments (split by backslash):", segments )
        leftovers = ''
        for segment in segments:
            if segment and segment[0] == '\\':
                bits = segment.split( None, 1 )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " bits", bits )
                marker = bits[0][1:]
                if len(bits) == 1:
                    #if bits[0] in ('\\p','\\b'):
                    if usfm_markers_py.is_newline_marker( marker ):
                        if C==1 and V==1 and not appendedCFlag: bookObject.addLine( 'c', str(C) ); appendedCFlag = True
                        bookObject.addLine( marker, '' )
                    else:
                        logging.error( f"It seems that we had a blank {bits[0]!r} field in {originalLine!r}" )
                        #assert False, "We want to stop here"
                else:
                    assert len(bits) == 2
                    if 0 and BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{BBB} {C}:{V} {originalLine!r}" )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "line", repr(line) )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "seg", repr(segment) )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "segments:", segments )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bits", bits )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "marker", marker )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "leftovers", repr(leftovers) )
                    if usfm_markers_py.is_newline_marker( marker ):
                        if BibleOrgSysGlobals.debugFlag:
                            assert marker in ('mt1','mt2','mt3', 's1','s2','s3', 'p', 'q1','q2','q3', 'm', 'r', 'b',)
                        bookObject.addLine( marker, bits[1] )
                    elif not writtenV:
                        bookObject.addLine( 'v', f'{V} \\{marker} {segment}' )
                        writtenV = True
                    else: leftovers += f'\\{marker} {segment}'
            else: # What is segment is blank (\\NL* at end of line)???
                if C==1 and V==1 and not appendedCFlag: bookObject.addLine( 'c', str(C) ); appendedCFlag = True
                if not writtenV:
                    bookObject.addLine( 'v', f'{V} {leftovers+segment}' )
                    writtenV = True
                else:
                    bookObject.addLine( 'v~', leftovers+segment )
                leftovers = ''
                #if myGlobals['haveParagraph']:
                    #bookObject.addLine( 'p', '' )
                    #myGlobals['haveParagraph'] = False
        if leftovers: logging.critical( f"ESwordModule.handleRTFLine: Had leftovers {leftovers!r}" )
        if BibleOrgSysGlobals.debugFlag: assert not leftovers
        #assert False, "We want to stop here"
    else: # no newlines in the middle
        if C in (0,'0') and V in (0,'0'):
            bookObject.addLine( 'ip', line )
        else:
            if C==1 and V==1 and not appendedCFlag: bookObject.addLine( 'c', str(C) ); appendedCFlag = True
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, repr(line) )
            bookObject.addLine( 'v', f'{V} {line}' )
# end of ESwordModule.handleHTMLLine


def handleESwordLine( self, myName, BBB:BookCode, C:str, V:str, originalLine, bookObject, myGlobals ) -> None:
    """
    self here is a BibleObject

    Adjusts the formatting of the RTF line for Bible reference BBB C:V
        and then writes it to the bookObject.

    C and V might be strings or integers

    Try to convert display formatting to semantic formatting as much as possible

    myGlobals dict contains flags.

    Appends pseudo-USFM results to the supplied bookObject.

    NOTE: originalLine can be None here.

    NOTE: There are no checks in here yet to discover nested character-formatting markers.  :-(
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"ESwordModule.handleESwordLine( {myName} {BBB} {C}:{V} {myGlobals!r} … {originalLine}" )
    if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag:
        assert originalLine is None or '\r' not in originalLine

    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ESwordModule.handleESwordLine: {BBB} {C}:{V} {originalLine!r}" )
    if originalLine is None: # We don't have an entry for this C:V
        return

    if '<span ' in originalLine or '<p ' in originalLine: # Seems to be HTML
        handleHTMLLine( self, myName, BBB, C, V, originalLine, bookObject, myGlobals )
        return
    elif '\\viewkind' in originalLine or '\\uc1' in originalLine \
    or '\\paper' in originalLine or '\\par' in originalLine: # Seems to be RTF
        handleRTFLine( self, myName, BBB, C, V, originalLine, bookObject, myGlobals )
        return
    else:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ESwordModule.handleESwordLine: What's this: {myName} {BBB} {C}:{V} {originalLine!r}" )
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag: assert False, "We want to stop here" # What's this???
        bookObject.addLine( 'v', f'{V} {originalLine}' )
# end of ESwordModule.handleESwordLine



def rtfEscapeText( text:str ) -> str:
    """
    Escape plain text for RTF: backslashes and braces,
        and non-ASCII characters as \\uN? (with UTF-16 surrogate pairs where needed).
    """
    text = text.replace( '\\', '\\\\' ).replace( '{', '\\{' ).replace( '}', '\\}' )
    if text.isascii(): return text
    result = []
    for char in text:
        if ord(char) < 128: result.append( char ); continue
        codeUnits = char.encode( 'utf-16-le' )
        for ix in range( 0, len(codeUnits), 2 ):
            n = int.from_bytes( codeUnits[ix:ix+2], 'little' )
            result.append( f"\\u{n-65536 if n>32767 else n}?" )
    return ''.join( result )
# end of rtfEscapeText


THEWORD_TO_ESWORD_TAGS = { # theWord tags (see Formats/theWordBible.py) and the e-Sword RTF to replace them with
    '<CM>':'\\par ', '<CL>':'\\line ', '<CI>':'\\line ', # Paragraphs and new lines
    '<Ts>':'\\cf0\\b0\\i0\\line ', # End of a heading (started by <TS> or <TS1>, etc.)
    '<FI>':'\\cf15\\i ', '<Fi>':'\\cf0\\i0 ', # Added words -- the same as in real e-Sword modules
    '<i>':'\\i ', '</i>':'\\i0 ', '<b>':'\\b ', '</b>':'\\b0 ',
    '<sup>':'\\super ', '</sup>':'\\nosupersub ', # e.g., for verse bridges like (3-4)
    '<font size=-1>':'\\scaps ', '</font>':'\\scaps0 ', # Small caps, e.g., for LORD
    }
ESWORD_HEADING_START = '\\cf10\\b\\i ' # As found in real e-Sword modules
THEWORD_IGNORED_TAGS_RE = re.compile( r'<(?:F[ROU]|F[rou]|PI\d?|PF\d|RX [^>]*|W[GH]\d+[a-z]?|WT[^>]*)>' ) # Words of Jesus, OT quotes, indents, cross-references, Strong's numbers
THEWORD_FOOTNOTE_RE = re.compile( r'<RF[^>]*>.*?<Rf>', re.DOTALL )
THEWORD_TAG_SPLIT_RE = re.compile( r'(<[^<>]+>)' )

def theWordLineToESwordRTF( line:str, ourGlobals:dict|None=None ) -> str:
    """
    Convert a verse line with theWord tags (from composeTheWordBook)
        into the RTF used in e-Sword Bible modules.

    e-Sword Bible modules don't contain footnotes or cross-references (e-Sword has its own),
        and there's no known code here for the words of Jesus or for Strong's numbers,
        so those are dropped.
    """
    if '<RF' in line:
        line, count = THEWORD_FOOTNOTE_RE.subn( '', line )
        if ourGlobals is not None: ourGlobals['droppedFootnoteCount'] = ourGlobals.get( 'droppedFootnoteCount', 0 ) + count
    result, inHeading = [], False
    for bit in THEWORD_TAG_SPLIT_RE.split( line ):
        if not bit: continue
        if bit[0] != '<': # It's text
            result.append( rtfEscapeText( html.unescape( bit ) ) ) # theWord lines have &lt; and &gt; for < and >
        elif inHeading and bit in ('<FI>','<Fi>','<i>','</i>','<b>','</b>'): pass # Would change the heading formatting
        elif bit in THEWORD_TO_ESWORD_TAGS:
            result.append( THEWORD_TO_ESWORD_TAGS[bit] )
            if bit == '<Ts>': inHeading = False
        elif re.fullmatch( r'<TS\d?>', bit ): result.append( ESWORD_HEADING_START ); inHeading = True
        elif THEWORD_IGNORED_TAGS_RE.fullmatch( bit ): pass
        else:
            logging.warning( f"theWordLineToESwordRTF: Dropped unexpected {bit!r} tag" )
            if ourGlobals is not None: ourGlobals.setdefault( 'unhandledMarkers', set() ).add( bit )
    RTFLine = re.sub( r'(\\cf0\\b0\\i0\\line )(?:\\line |\\par )+', r'\1', ''.join( result ) ) # A heading already ends the line
    return RTFLine.strip() # NOTE: Don't collapse double spaces -- a control word swallows one following space
# end of theWordLineToESwordRTF


RTF_TOKEN_RE = re.compile( r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z'])|([{}])|([^\\{}]+)" )
RTF_SPECIAL_CHARACTERS = { 'ldblquote':'“', 'rdblquote':'”', 'lquote':'‘', 'rquote':'’', 'emdash':'—', 'endash':'–',
                            'bullet':'•', 'tab':' ', 'emspace':' ', 'enspace':' ', 'qmspace':' ', }
RTF_SPECIAL_SYMBOLS = { '~':'\u00a0', '-':'', '_':'‑', '\\':'\\', '{':'{', '}':'}', }
ESWORD_STYLE_TAGS = { 'TS':('<TS>','<Ts>'), 'FI':('<FI>','<Fi>'), 'b':('<b>','</b>'), 'i':('<i>','</i>'),
                        'sup':('<sup>','</sup>'), 'sc':('<font size=-1>','</font>'), }

def eSwordRTFToTheWord( line:str ) -> str:
    """
    Convert an e-Sword Bible verse line (RTF, or plain text) into a line with theWord tags
        that the theWord reader (handleRTFLine in Formats/theWordBible.py) can then handle.

    Character formatting is tracked (including inside {} groups) and converted to tags:
        \\cf10\\b (\\i) = heading, \\cf14 or \\cf15 = added words, \\b = bold, \\i = italic,
        \\super = superscript, \\scaps = small caps;
        \\par = new paragraph, \\line = new line.
    Non-ASCII characters (\\'xx in Windows-1252, and \\uN) are converted,
        and other RTF control words (page layout, fonts, languages, etc.) are ignored.
    """
    line = re.sub( r'\{\\cf2\\super [^{}]*\}', '', line ) # Notes like '[2]' (with nothing to link to)
    result, openTags = [], []
    state = { 'b':False, 'i':False, 'cf':0, 'super':False, 'scaps':False }
    groupStack = []
    skipFallback = 0 # Characters to skip after a \uN

    def wantedTags() -> list:
        if state['cf'] == 10 and state['b']: tags = ['TS']
        elif state['cf'] in (14,15): tags = ['FI']
        else: tags = (['b'] if state['b'] else []) + (['i'] if state['i'] else [])
        if state['super']: tags.append( 'sup' )
        if state['scaps']: tags.append( 'sc' )
        return tags
    def closeTags( keep:int=0 ) -> None:
        while len(openTags) > keep: result.append( ESWORD_STYLE_TAGS[openTags.pop()][1] )
    def addText( text:str ) -> None:
        if not text: return
        wanted = wantedTags()
        common = 0
        while common < len(openTags) and common < len(wanted) and openTags[common]==wanted[common]: common += 1
        closeTags( common )
        if text.strip(): # Only open tags for real text (not for spaces)
            for tag in wanted[common:]:
                result.append( ESWORD_STYLE_TAGS[tag][0] ); openTags.append( tag )
        result.append( text.replace( '&', '&amp;' ).replace( '<', '&lt;' ).replace( '>', '&gt;' ) )

    unicodeChars = [] # UTF-16 code units (for surrogate pairs)
    def flushUnicode() -> None:
        if unicodeChars:
            addText( b''.join( n.to_bytes(2,'little') for n in unicodeChars ).decode( 'utf-16-le', errors='replace' ) )
            unicodeChars.clear()

    skipGroupDepth = None # For ignorable destinations, e.g., {\*\…}
    for match in RTF_TOKEN_RE.finditer( line ):
        word, parameter, hexChars, symbol, brace, text = match.groups()
        if skipGroupDepth is not None:
            if brace == '{': groupStack.append( dict(state) )
            elif brace == '}':
                if groupStack: state.update( groupStack.pop() )
                if len(groupStack) < skipGroupDepth: skipGroupDepth = None
            continue
        if skipFallback and (hexChars or text): # Skip the fallback character after \uN
            skipFallback -= 1
            if text: text = text[1:]
            if not text: continue
        if word != 'u': flushUnicode()
        if word:
            n = int(parameter) if parameter else None
            if word == 'u' and n is not None: unicodeChars.append( n % 65536 ); skipFallback = 1
            elif word == 'b': state['b'] = n != 0
            elif word == 'i': state['i'] = n != 0
            elif word == 'cf': state['cf'] = n or 0
            elif word == 'super': state['super'] = True
            elif word in ('nosupersub','sub'): state['super'] = False
            elif word == 'scaps': state['scaps'] = n != 0
            elif word == 'plain': state.update( b=False, i=False, cf=0, super=False, scaps=False )
            elif word in ('line','par'):
                closeTags()
                result.append( '<CL>' if word=='line' else '<CM>' )
            elif word in RTF_SPECIAL_CHARACTERS: addText( RTF_SPECIAL_CHARACTERS[word] )
            # else ignore other control words (\viewkind4, \uc1, \pard, \tx720, \lang1033, \f0, \paperw12240, etc.)
        elif hexChars: addText( bytes( [int(hexChars,16)] ).decode( 'cp1252', errors='replace' ) )
        elif symbol:
            if symbol == '*': skipGroupDepth = len(groupStack) # Skip the rest of this destination group
            else: addText( RTF_SPECIAL_SYMBOLS.get( symbol, symbol ) )
        elif brace == '{': groupStack.append( dict(state) )
        elif brace == '}':
            if groupStack: state.update( groupStack.pop() )
        elif text: addText( text )
    flushUnicode()
    closeTags()

    line = ''.join( result )
    line = re.sub( r'<Ts>\s*<C[LM]>', '<Ts>', line ) # A heading already ends the line
    line = re.sub( r'^(\s*)<b><i>(.+?)</i></b>\s*<CL>', r'\1<TS>\2<Ts>', line ) # Bold italic headings without a colour, e.g., in some older modules
    line = re.sub( r'(?:<CL>\s*)+$', '<CL>', line ) # Don't need multiple line breaks at the end
    line = re.sub( r'  +', ' ', line ) # e.g., where notes were removed, or spaces used for indenting
    return line.strip()
# end of eSwordRTFToTheWord


class ESwordBible( Bible ):
    """
    Class for reading, validating, and converting ESwordBible files.
    """
    def __init__( self, sourceFolder, givenFilename, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"ESwordBible.init( {sourceFolder!r}, {givenFilename!r}, {encoding!r} )" )

         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'e-Sword Bible object'
        self.objectTypeString = 'e-Sword-Bible'

        # Now we can set our object variables
        self.sourceFolder, self.sourceFilename, self.encoding = sourceFolder, givenFilename, encoding
        self.sourceFilepath =  os.path.join( self.sourceFolder, self.sourceFilename )

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( f"ESwordBible: File {self.sourceFilepath!r} is unreadable" )

        filenameBits = os.path.splitext( self.sourceFilename )
        self.name = filenameBits[0]
        self.fileExtension = filenameBits[1]

        #if self.fileExtension.upper().endswith('X'):
            #logging.warning( f"ESwordBible: File {self.sourceFilepath!r} is encrypted" )
        self.preloaded = self.preloadDone = False
        self.encrypted = False
    # end of ESwordBible.__init__


    #def handleRTFLine( self, myName, BBB:str, C:str, V:str, originalLine, bookObject, myGlobals ):
        #"""
        #Adjusts the formatting of the RTF line for Bible reference BBB C:V
            #and then writes it to the bookObject.

        #Try to convert display formatting to semantic formatting as much as possible

        #myGlobals dict contains flags.

        #Appends pseudo-USFM results to the supplied bookObject.

        #NOTE: originalLine can be None here.

        #NOTE: There are no checks in here yet to discover nested character-formatting markers.  :-(
        #"""
        #if BibleOrgSysGlobals.debugFlag:
            #if 0 and DEBUGGING_THIS_MODULE:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ESwordBible.handleRTFLine( {myName} {BBB} {C}:{V} {myGlobals!r} … {originalLine}" )
            #assert originalLine is None or ('\n' not in originalLine and '\r' not in originalLine )

        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, repr(originalLine) )
        #line = originalLine

        #writtenV = False
        #if V==1: appendedCFlag = False
        #if C!=1 and V==1: bookObject.addLine( 'c', str(C) ); appendedCFlag = True

        #if line is None: # We don't have an entry for this C:V
            #return

        ## Now we have to convert RTF codes to our internal codes
        ## First do special characters
        #line = line.replace( '\\ldblquote', '“' ).replace( '\\rdblquote', '”' ).replace( '\\lquote', '‘' ).replace( '\\rquote', '’' )
        #line = line.replace( '\\emdash', '—' ).replace( '\\endash', '–' )
        ## Now do Unicode characters
        #while True: # Find patterns like \\'d3
            #match = re.search( r"\\'[0-9a-f][0-9a-f]", line )
            #if not match: break
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, originalLine )
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, line )
            ##h1, h2 = line[match.start()+2], line[match.start()+3]
            #i = int( line[match.start()+2:match.end()], 16 ) # Convert two hex characters to decimal
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, h1, h2, i, chr(i) )
            #line = line[:match.start()] + chr( i ) + line[match.end():]
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, line )
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(line) )
        #while True: # Find patterns like \\u253?
            #match = re.search( r"\\u[1-2][0-9][0-9]\?", line )
            #if not match: break
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, originalLine )
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, line )
            ##h1, h2 = line[match.start()+2], line[match.start()+3]
            #i = int( line[match.start()+2:match.end()-1] ) # Convert three digits to decimal
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, h1, h2, i, chr(i) )
            #line = line[:match.start()] + chr( i ) + line[match.end():]
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, line )
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(line) )

        ## We will temporarily use ~^~ instead of backslash so we can distinguish our own codes from the RTF codes
        ## Try to guess some semantic formatting
        ##line = re.sub( r'\\cf14 (.+?)\\cf0', r'~^~add \1~^~add*', line )
        ##line = re.sub( r'\\cf15\\i (.+?)\\cf0\\i0', r'~^~add \1~^~add*', line )

        ## Stuff to just remove -- not sure what most of this is about yet
        #while True:
            #line = line.lstrip()
            #changed = False
            #for stuff in ( '\\viewkind4', '\\uc1', '\\nowidctlpar',
                    #'\\paperw12240', '\\paperh15840',
                    #'\\tx720', '\\tx1440', '\\tx2160' '\\tx2880', '\\tx3600', '\\tx4320', '\\tx5040', '\\tx5760', '\\tx6480', '\\tx7200', '\\tx7920', '\\tx8640', '\\tx9360', '\\tx10080',
                    #'\\margl1440', '\\margt1440', '\\margr1440', '\\margb1440', '\\deftab1134', '\\widowctrl',
                    #'\\formshade', '\\sectd',
                    #'\\headery720', '\\footery720', '\\pgwsxn12240', '\\pghsxn15840', '\\marglsxn1800',
                    #'\\margtsxn1440', '\\margrsxn1800', '\\margbsxn1440', '\\pgbrdropt32', '\\s17',
                    #'\\itap0', '\\nosupersub', '\\ulnone',
                    #'\\cf15', '\\cf14', '\\cf10', '\\cf0', '\\lang1030', '\\lang1033', '\\f0', '\\i0', '\\b0', ):
                #if line.startswith( stuff ): line = line[len(stuff):]; changed = True
            #if not changed: break
        #for stuff in ( '\\nosupersub', '\\ulnone', '\\b0', '\\i0', '\\cf0', ):
            #if line.endswith( stuff ): line = line[:-len(stuff)]
        #if BibleOrgSysGlobals.debugFlag: savedLine = line

        ## Try to guess some semantic formatting
        #line = re.sub( r'\\b\\i\\f0 (.+?)\\cf0\\b0\\i0\\line', r'~^~s1 \1*#$#', line ) # section heading
        #line = re.sub( r'\\cf10\\b\\i (.+?)\\cf0\\b0\\i0\\line', r'~^~s1 \1*#$#', line ) # section heading in LEB
        #line = re.sub( r'\\cf14 (.+?)\\cf0', r'~^~add \1~^~add*', line )
        #line = re.sub( r'\\cf15\\i (.+?)\\cf0\\i0', r'~^~add \1~^~add*', line )
        #line = re.sub( r'\\cf15\\i(.+?)\\cf0\\i0 ', r'~^~add \1~^~add*', line ) # LEB (error???)
        #line = re.sub( r'^\\i (.+?)\\cf0\\i0 ', r'~^~add \1~^~add*', line ) # LEB (error???)
        #line = re.sub( r'{\\cf15\\I (.+?)}', r'~^~add \1~^~add*', line )
        #line = re.sub( r'{\\cf15 (.+?)}', r'~^~add \1~^~add*', line )
        #line = re.sub( r'\\i\\f0 (.+?)\\cf0\\i0', r'~^~add \1~^~add*', line )

        ## Unfortunately, it's all display formatting, no semantic formatting  :-(
        ## NOTE: This doesn't handle nesting yet
        #line = re.sub( r'{\\cf10\\b\\i (.+?)\\cf0\\b0\\i0', r'~^~bdit \1~^~bdit*', line )
        #line = re.sub( r'{\\b (.+?)}', r'~^~bd \1~^~bd*', line )
        #line = re.sub( r'{\\cf15\\i (.+?)}', r'~^~it \1~^~it*', line )
        #line = re.sub( r'{\\cf10\\i (.+?)}', r'~^~it \1~^~it*', line ) # What is different about these?
        #line = re.sub( r'{\\cf2\\i (.+?)}', r'~^~it \1~^~it*', line )
        #line = re.sub( r'{\\i (.+?)}', r'~^~it \1~^~it*', line )
        #line = re.sub( r'{\\i(.+?)}', r'~^~it \1~^~it*', line ) # Also occurs without the space in some modules
        #line = re.sub( r'{\\qc (.+?)}', r'~^~qc \1~^~qc*', line )

        #line = line.replace( '\\b1', '~^~bd ' ).replace( '\\b0', '~^~bd*' )
        #line = line.replace( '\\cf15\\i ', '~^~+it ' ).replace( '\\cf14\\i0', '~^~it*' ) # Attempt to handle some nesting in LEB
        #line = line.replace( '\\i ', '~^~it ' ).replace( '\\i1', '~^~it ' ).replace( '\\i0', '~^~it*' )

        ## Not sure what this is
        #line = re.sub( r'{\\cf2\\super (.+?)}', r'', line ) # Notes like '[2]' -- deleted for now
        #line = line.replace( '\\cf2  \\cf0', '' ) # LEB
        #line = line.replace( '\\cf0 ', '' ) # Calvin
        #line = line.replace( '\\loch\\f0', '' ).replace( '\\hich\\f0', '' ) # Calvin

        #line = line.replace( '\\par\\par', '#$#~^~p' )
        #line = line.replace( '\\par', '#$#~^~p' )
        #line = line.replace( '\\m ', '#$#~^~m ' )

        ## Handle module formatting errors -- formatting that goes across verses!
        #line = line.replace( '{\\cf2\\super [ ','[ ' ) # In one module Luke 22:42 -- weird
        #line = line.replace( '{\\cf 2 [','[' ) # In one module John 1:4 -- weird
        #line = line.replace( ']}',']' ) # In one module Luke 22:44; 23:34 -- weird
        #if myName=="Lexham English Bible": line = line.replace( '\\cf14 ','') # Not sure what this is in LEB

        ## Check what's left at the end
        #line = line.replace( '\\line', '#$#' ) # Use this for our newline marker
        #line = line.strip() # There seem to be extra spaces in many modules
        #if '\\' in line or '{' in line or '}' in line:
            #if BibleOrgSysGlobals.debugFlag:
                #logging.error( f"{myName} original line: {originalLine!r}" )
                #logging.error( f"Saved line: {savedLine!r}" )
            #logging.error( f"ESwordBible.load: Doesn't handle {BBB} {C}:{V} formatted line yet: {line!r}" )
            #if 1: # Unhandled stuff -- not done properly yet… xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
                #line = re.sub( '<(.+?)>', '', line ) # Remove all remaining sets of angle brackets
            #if 0 and BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
        #line = line.replace( '~^~', '\\' ) # Restore our internal formatting codes


        #if '#$#' in line: # We need to break the original line into different USFM markers
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nMessing with segments: {BBB} {C}:{V} {line!r}" )
            #segments = line.split( '#$#' )
            #assert len(segments) >= 2
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " segments (split by backslash):", segments )
            #leftovers = ''
            #for segment in segments:
                #if segment and segment[0] == '\\':
                    #bits = segment.split( None, 1 )
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " bits", bits )
                    #marker = bits[0][1:]
                    #if len(bits) == 1:
                        ##if bits[0] in ('\\p','\\b'):
                        #if usfm_markers_py.is_newline_marker( marker ):
                            #if C==1 and V==1 and not appendedCFlag: bookObject.addLine( 'c', str(C) ); appendedCFlag = True
                            #bookObject.addLine( marker, '' )
                        #else:
                            #logging.error( f"It seems that we had a blank {bits[0]!r} field in {originalLine!r}" )
                            ##assert False, "We want to stop here"
                    #else:
                        #assert len(bits) == 2
                        #if 0 and BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{BBB} {C}:{V} {originalLine!r}" )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "line", repr(line) )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "seg", repr(segment) )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "segments:", segments )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bits", bits )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "marker", marker )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "leftovers", repr(leftovers) )
                        #if usfm_markers_py.is_newline_marker( marker ):
                            #if BibleOrgSysGlobals.debugFlag:
                                #assert marker in ('mt1','mt2','mt3', 's1','s2','s3', 'p', 'q1','q2','q3', 'm', 'r', 'b',)
                            #bookObject.addLine( marker, bits[1] )
                        #elif not writtenV:
                            #bookObject.addLine( 'v', f'{V} \\{marker} {segment}' )
                            #writtenV = True
                        #else: leftovers += f'\\{marker} {segment}'
                #else: # What is segment is blank (\\NL* at end of line)???
                    #if C==1 and V==1 and not appendedCFlag: bookObject.addLine( 'c', str(C) ); appendedCFlag = True
                    #if not writtenV:
                        #bookObject.addLine( 'v', f'{V} {leftovers+segment}' )
                        #writtenV = True
                    #else:
                        #bookObject.addLine( 'v~', leftovers+segment )
                    #leftovers = ''
                    ##if myGlobals['haveParagraph']:
                        ##bookObject.addLine( 'p', '' )
                        ##myGlobals['haveParagraph'] = False
            #if leftovers: logging.critical( f"Had leftovers {leftovers!r}" )
            #if BibleOrgSysGlobals.debugFlag: assert not leftovers
            ##assert False, "We want to stop here"
        #else: # no newlines in the middle
            #if C==1 and V==1 and not appendedCFlag: bookObject.addLine( 'c', str(C) ); appendedCFlag = True
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, repr(line) )
            #bookObject.addLine( 'v', f'{V} {line}' )
    ## end of ESwordBible.handleRTFLine


    def checkForExtraMaterial( self, cursor, BOS ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "checkForExtraMaterial( …, … )" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Checking {self.sourceFilepath} for extra material…" )

        cursor.execute('select * from Bible' )
        for row in cursor:
            assert len(row) == 4
            BBBn, C, V, text = row # First three are integers, the last is a string
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(BBBn), repr(C), repr(V), repr(text) )
            if BBBn<1 or BBBn>66: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Found book number {BBBn}" )
            BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( BBBn )
            if not BOS.isValidBCVRef( (BBB,str(C),str(V),''), 'checkForExtraMaterial' ):
                logging.error( f"checkForExtraMaterial: {self.name} contains {BBB} {C}:{V} {text!r}" )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"checkForExtraMaterial: {self.name} contains {BBB} {C}:{V} {text!r}" )
                    #assert False, "We want to stop here"
    # end of ESwordBible.checkForExtraMaterial


    def preload( self ) -> None:
        """
        Load Bible details out of the SQLite3 database.
        """
        fnPrint( DEBUGGING_THIS_MODULE, "preload()" )
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Preloading {self.sourceFilepath}…" )

        fileExtensionUpper = self.fileExtension.upper()
        if fileExtensionUpper not in FILENAME_ENDINGS_TO_ACCEPT:
            logging.critical( f"{self.sourceFilename} doesn't appear to be a e-Sword file" )
        elif not self.sourceFilename.upper().endswith( BIBLE_FILENAME_ENDINGS_TO_ACCEPT[0] ):
            logging.critical( f"{self.sourceFilename} doesn't appear to be a e-Sword Bible file" )

        # First get the settings
        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['e-Sword-Bible'] = {}
        row = self._queryRows( 'select * from Details', rowFactory=sqlite3.Row )[0]
        for key in row.keys():
            self.suppliedMetadata['e-Sword-Bible'][key] = row[key]
        self.encrypted = 'encryption' in self.suppliedMetadata['e-Sword-Bible'] \
                        or bool( self._queryRows( "select name from sqlite_master where type='table' and name='sqliteplus_license'" ) )
        if self.encrypted:
            logging.critical( f"{self.sourceFilename} seems to be an encrypted e-Sword module" )

        self.BibleOrganisationalSystem = BibleOrganisationalSystem( 'GENERIC-KJV-66-ENG' )
        self.preloaded = self.preloadDone = True
    # end of ESwordBible.preload


    def _queryRows( self, sql:str, parameters:tuple=(), rowFactory=None ) -> list:
        """
        Open the database read-only, run the query, and close it again.
        """
        connection = sqlite3.connect( f'{Path(self.sourceFilepath).resolve().as_uri()}?mode=ro', uri=True )
        try:
            if rowFactory is not None: connection.row_factory = rowFactory
            return connection.execute( sql, parameters ).fetchall()
        finally: connection.close()
    # end of ESwordBible._queryRows


    def _makeBook( self, BBB:BookCode, rows ) -> BibleBook|None:
        """
        Make a book from the given (Chapter, Verse, Scripture) database rows (in order).

        The RTF (or HTML or plain text) of each verse is converted into theWord tags
            which are then handled by the theWord reader.

        Returns None if there was no text.
        """
        from BibleOrgSys.Formats.theWordBible import handleRTFLine
        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'e-Sword Bible Book object'
        thisBook.objectTypeString = 'e-Sword-Bible'
        ourGlobals = { 'haveParagraph':False }
        haveLines = False
        for C, V, line in rows:
            if not isinstance( line, str ):
                if self.encrypted:
                    logging.critical( f"ESwordBible: Unable to read encrypted verse lines in {self.sourceFilename}" )
                    return None
                try: line = line.decode( 'utf-8' )
                except (AttributeError, UnicodeDecodeError):
                    logging.critical( f"ESwordBible: Unable to decode verse line at {BBB} {C}:{V} {line!r}" )
                    continue
            try: C, V = int(C), int(V)
            except (TypeError, ValueError):
                logging.error( f"ESwordBible: Ignored {BBB} {C}:{V} with a bad chapter or verse number" )
                continue
            if '<span ' in line or '<p ' in line or '<p>' in line: # It seems to be HTML which the theWord reader mostly handles
                line = line.replace( '\r', '' ).replace( '\n', '<br>' )
            else:
                line = eSwordRTFToTheWord( line.replace( '\r', '' ).replace( '\n', ' ' ) )
            match = re.match( r'(\s*(?:<TS>.*?<Ts>)?\s*)¶\s*', line ) # Pilcrow paragraph markers, e.g., in LEB
            if match:
                if not match.group(1).strip(): ourGlobals['haveParagraph'] = 'CM' # i.e., as if the previous line ended with <CM>
                line = match.group(1).rstrip() + line[match.end():]
            if '¶' in line: # A new paragraph in the middle of a verse (but leave any in headings, e.g., in KJB-1611)
                line = ''.join( part if part.startswith('<TS') else re.sub( r'(?:<C[LM]>)?\s*¶\s*', '<CM>', part )
                                    for part in re.split( r'(<TS>.*?<Ts>)', line ) )
            if not line.strip() or line.strip() in ('<CL>','<CM>'): continue
            haveLines = True
            handleRTFLine( self.name, BBB, C, V, line, thisBook, ourGlobals )
        return thisBook if haveLines else None
    # end of ESwordBible._makeBook


    def load( self ) -> None:
        """
        Load all the books out of the SQLite3 database.
        """
        fnPrint( DEBUGGING_THIS_MODULE, "load()…" )
        if not self.preloadDone: self.preload()
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )

        rows = self._queryRows( 'select Book, Chapter, Verse, Scripture from Bible order by Book, Chapter, Verse' )
        if len(rows) not in (31102, 23145, 7957):
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"ESwordBible.load: {self.sourceFilename} has {len(rows):,} verse rows" )
        bookRows, ignoredBooks = {}, set()
        for bookNumber, C, V, line in rows:
            try: bookNumber = int(bookNumber)
            except (TypeError, ValueError): bookNumber = None
            BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( bookNumber ) if bookNumber and 1 <= bookNumber <= 66 else None
            if BBB is None: ignoredBooks.add( bookNumber ); continue
            bookRows.setdefault( BBB, [] ).append( (C, V, line) )
        if ignoredBooks: # e.g., the Apocrypha in some modules (with numbers above 66)
            logging.warning( f"ESwordBible.load: Ignored {self.sourceFilename} books numbered {sorted( ignoredBooks, key=str )}" )
        for BBB, theseRows in bookRows.items():
            thisBook = self._makeBook( BBB, theseRows )
            if thisBook is not None: self.stashBook( thisBook )
            elif self.encrypted: break

        self.applySuppliedMetadata( 'e-Sword-Bible' ) # Copy some to self.settingsDict
        self.doPostLoadProcessing()
    # end of ESwordBible.load


    def loadBook( self, BBB:BookCode ) -> None:
        """
        Load the requested book out of the SQLite3 database.
        """
        fnPrint( DEBUGGING_THIS_MODULE, f"loadBook( {BBB} )" )
        if not self.preloadDone: self.preload()

        if BBB in self.books:
            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} is already loaded -- returning" )
            return # Already loaded
        if BBB in self.triedLoadingBook:
            logging.warning( f"We had already tried loading e-Sword Bible {BBB} for {self.name}" )
            return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True
        self.bookNeedsReloading[BBB] = False
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"ESwordBible: Loading {BBB} from {self.sourceFilepath}…" )
        nBBB = bos_books_codes_py.get_reference_number( BBB )
        rows = self._queryRows( 'select Chapter, Verse, Scripture from Bible where Book=? order by Chapter, Verse', (nBBB,) )
        thisBook = self._makeBook( BBB, rows )
        if thisBook is not None: self.stashBook( thisBook )
    # end of ESwordBible.loadBook
# end of ESwordBible class



ESWORD_DETAILS_COLUMNS = ( # Column name, SQL type -- as found in real e-Sword Bible modules
    ('Description','NVARCHAR(255)'), ('Abbreviation','NVARCHAR(50)'), ('Comments','TEXT'), ('Version','TEXT'),
    ('Font','TEXT'), ('RightToLeft','BOOL'), ('OT','BOOL'), ('NT','BOOL'), ('Apocrypha','BOOL'), ('Strong','BOOL'), )

def createESwordBibleModule( self, outputFolder, controlDict ) -> bool:
    """
    Create a SQLite3 database module for the Windows program e-Sword.

    self here is a Bible object with _processedLines

    The verse lines are first composed as for theWord (see Formats/theWordBible.py)
        and then converted to the RTF used by e-Sword (see theWordLineToESwordRTF above).
    They use the KJV versification, but only verses with text are stored.
    A zipped copy of the module is also made.
    """
    import zipfile
    from BibleOrgSys.Formats.theWordBible import theWordOTBookLines, theWordNTBookLines, theWordBookLines, \
                                        composeTheWordBook, makeTheWordBookNameMap

    def writeESwordBibleBook( sqlObject, BBB:BookCode, ourGlobals ) -> None:
        """
        Writes a book to the e-Sword sqlObject file.
        """
        nonlocal rowCount
        nBBB = bos_books_codes_py.get_reference_number( BBB )
        for C, V, composedLine in composeTheWordBook( self, BBB, BOS, ourGlobals ):
            RTFLine = theWordLineToESwordRTF( composedLine, ourGlobals ) if composedLine else ''
            if RTFLine and RTFLine not in ('\\line','\\par'): # Don't bother writing blank verses
                sqlObject.execute( 'INSERT INTO "Bible" VALUES(?,?,?,?)', (nBBB,C,V,RTFLine) )
                rowCount += 1
    # end of createESwordBibleModule.writeESwordBibleBook


    # Set-up their Bible reference system
    BOS = BibleOrganisationalSystem( 'GENERIC-KJV-66-ENG' )

    # Try to figure out if it's an OT/NT or what (allow for up to 6 extra books like FRT,GLS, etc.)
    if len(self) <= (39+6) and self.containsAnyOT39Books() and not self.containsAnyNT27Books():
        testament, startBBB, endBBB, checkTotals = 'OT', 'GEN', 'MAL', theWordOTBookLines
    elif len(self) <= (27+6) and self.containsAnyNT27Books() and not self.containsAnyOT39Books():
        testament, startBBB, endBBB, checkTotals = 'NT', 'MAT', 'REV', theWordNTBookLines
    else: # assume it's an entire Bible
        testament, startBBB, endBBB, checkTotals = 'BOTH', 'GEN', 'REV', theWordBookLines
    extension = '.bblx'

    vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to e-Sword format…" )
    mySettings = {}
    mySettings['unhandledMarkers'] = set()
    mySettings['bookNameMap'] = makeTheWordBookNameMap( self ) # Needed by composeTheWordBook (for cross-references)
    handledBooks = []

    # Choose a filename -- the original one if we're re-exporting an e-Sword module
    sourceStem = os.path.splitext( self.sourceFilename )[0] if self.sourceFilename else ''
    if 'e-SwordOutputFilename' in controlDict: filename = controlDict['e-SwordOutputFilename']
    elif sourceStem and self.sourceFilename.lower().endswith( extension ): filename = sourceStem
    elif self.abbreviation: filename = self.abbreviation
    elif self.shortName: filename = self.shortName
    elif self.name: filename = self.name
    elif sourceStem: filename = sourceStem
    else: filename = 'export'
    if not filename.endswith( extension ): filename += extension # Make sure that we have the right file extension
    filename = BibleOrgSysGlobals.makeSafeFilename( filename )
    filepath = os.path.join( outputFolder, filename )
    if os.path.exists( filepath ): os.remove( filepath )
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  createESwordBibleModule: Writing {filepath!r}…" )

    # Work out the module details
    def getText( *values ) -> str|None:
        """ Return the first non-blank string (on one line), else None. """
        for value in values:
            if value and isinstance( value, str ):
                value = ' '.join( value.split() )
                if value == self.sourceFilename: value = sourceStem # Rather than, e.g., 'eng-web_usfx.xml'
                if value: return value
        return None
    title = getText( self.getSetting('Title'), self.getSetting('FullName'), self.name, self.shortName, self.abbreviation, sourceStem, self.getAName() )
    rightToLeft = self.getSetting( 'RightToLeft' )
    details = {
        'Description': getText( self.getSetting('Description'), self.getSetting('description'), title ),
        'Abbreviation': getText( self.abbreviation, self.getSetting('Abbreviation'), self.getSetting('WorkAbbreviation'), self.shortName, sourceStem, self.getAName() ),
        'Comments': getText( self.getSetting('Comments') ),
        'Version': getText( self.getSetting('Version') ),
        'Font': getText( self.getSetting('Font') ) or 'DEFAULT',
        'RightToLeft': bool( rightToLeft and str(rightToLeft).lower() not in ('0','false','no','f','n') ),
        'OT': testament in ('OT','BOTH'),
        'NT': testament in ('NT','BOTH'),
        'Apocrypha': False,
        'Strong': False, # Strong's numbers aren't exported
        }

    connection = sqlite3.connect( filepath )
    cursor = connection.cursor()
    cursor.execute( f"CREATE TABLE Details({', '.join( f'{name} {sqlType}' for name,sqlType in ESWORD_DETAILS_COLUMNS )})" )
    cursor.execute( f"INSERT INTO Details VALUES({','.join( '?' * len(ESWORD_DETAILS_COLUMNS) )})",
                        [details[name] for name,_sqlType in ESWORD_DETAILS_COLUMNS] )
    cursor.execute( 'CREATE TABLE Bible(Book INT, Chapter INT, Verse INT, Scripture TEXT)' )

    BBB, rowCount = startBBB, 0
    while True: # Write each Bible book in the KJV order
        writeESwordBibleBook( cursor, BBB, mySettings )
        handledBooks.append( BBB )
        if BBB == endBBB: break
        BBB = BOS.getNextBookCode( BBB )
    cursor.execute( 'CREATE INDEX BookChapterVerseIndex ON Bible (Book, Chapter, Verse)' )
    connection.commit() # save (commit) the changes
    cursor.close()
    connection.close()

    if mySettings.get( 'missingVerseCount' ):
        logging.info( f"createESwordBibleModule: {mySettings['missingVerseCount']:,} verses had no text" )
    if mySettings.get( 'extraVerseCount' ):
        logging.info( f"createESwordBibleModule: {mySettings['extraVerseCount']:,} extra verses were appended to the previous verse" )
    if mySettings.get( 'droppedFootnoteCount' ):
        logging.info( f"createESwordBibleModule: {mySettings['droppedFootnoteCount']:,} footnotes weren't exported" )
    if mySettings['unhandledMarkers']:
        logging.warning( f"createESwordBibleModule: Unhandled markers were {sorted(mySettings['unhandledMarkers'])}" )
    unhandledBooks = [BBB for BBB in self.getBookList() if BBB not in handledBooks]
    if unhandledBooks:
        logging.warning( f"createESwordBibleModule: e-Sword Bible modules can't hold these books: {unhandledBooks}" )

    # Now create a zipped version
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} e-Sword file…" )
    with zipfile.ZipFile( filepath+'.zip', 'w', compression=zipfile.ZIP_DEFLATED ) as zf:
        zf.write( filepath, filename )

    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  createESwordBibleModule wrote {rowCount:,} verses." )
    return True
# end of createESwordBibleModule



def testeSwB( indexString, eSwBfolder, eSwBfilename ) -> None:
    """
    Crudely demonstrate the e-Sword Bible class
    """
    from BibleOrgSys.Reference import VerseReferences
    #BiblesFolderpath = Path( '/srv/Bibles/' )
    #testFolder = Path( '/srv/Bibles/e-Sword modules/' ) # Must be the same as below

    #TUBfolder = os.path.join( eSwBfolder, eSwBfilename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Demonstrating the e-Sword Bible class {indexString}…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder is {eSwBfolder!r} {eSwBfilename!r}" )
    eSwB = ESwordBible( eSwBfolder, eSwBfilename )
    eSwB.preload()
    #eSwB.load() # Load and process the file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "testeSwB1:", eSwB ) # Just print a summary
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, eSwB.suppliedMetadata['e-Sword-Bible'] )
    if eSwB is not None:
        if BibleOrgSysGlobals.strictCheckingFlag: eSwB.check()
        for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                            ('OT','DAN','1','21'),
                            ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                            ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
            (t, b, c, v) = reference
            if t=='OT' and len(eSwB)==27: continue # Don't bother with OT references if it's only a NT
            if t=='NT' and len(eSwB)==39: continue # Don't bother with NT references if it's only a OT
            if t=='DC' and len(eSwB)<=66: continue # Don't bother with DC references if it's too small
            svk = VerseReferences.SimpleVerseKey( b, c, v )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
            try:
                shortText, verseText = svk.getShortText(), eSwB.getVerseText( svk )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, shortText, verseText )
            except KeyError:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, "not found!!!" )

        eSwB.discover() # Just to test this

        #if 0:# Now export the Bible and compare the round trip
            #eSwB.toESword()
            ##doaResults = eSwB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
            #if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the derived USX XML files
                #outputFolder = "BOSOutputFiles/BOS_e-Sword_Reexport/"
                #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported e-Sword files…" )
                #result = BibleOrgSysGlobals.fileCompare( eSwBfilename, eSwBfilename, eSwBfolder, outputFolder )
                #if BibleOrgSysGlobals.debugFlag:
                    #if not result: assert False, "We want to stop here"
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "testeSwB2:", eSwB ) # Just print a summary
# end of testeSwB


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordTest/' )
        result1 = ESwordBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA1", result1 )
        result2 = ESwordBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA2", result2 )
        result3 = ESwordBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA3", result3 )


    if 1: # individual modules in the same test folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordTest/' )
        names = ('King James Bible Pure Cambridge Edition','KJ3.JayPGreen','Wycliffe_New_Testament(1385)',)
        for j, name in enumerate( names):
            indexString = 'B' + str( j+1 )
            fullname = name + '.bblx'
            if not os.path.exists( os.path.join( testFolder, fullname ) ): continue # We don't have that test module
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {fullname}" )
            testeSwB( indexString, testFolder, fullname )
            break


    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # individual modules in the test folder
        testFolder = BiblesFolderpath.joinpath( 'e-Sword modules/' )
        names = ('LEB','Dansk_1819','Miles Coverdale (1535)',)
        for j, name in enumerate( names):
            indexString = 'C' + str( j+1 )
            fullname = name + '.bblx'
            if not os.path.exists( os.path.join( testFolder, fullname ) ): continue # We don't have that test module
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {fullname}" )
            testeSwB( indexString, testFolder, fullname )
            break


    if 1: # individual modules in the output folder
        testFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_e-SwordExport/' )
        names = ('Matigsalug',)
        for j, name in enumerate( names, start=1 ):
            indexString = 'D' + str( j )
            fullname = name + '.bblx'
            pathname = os.path.join( testFolder, fullname )
            if os.path.exists( pathname ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {fullname}" )
                testeSwB( indexString, testFolder, fullname )
            break


    #if 1: # all discovered modules in the test folder
        #testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordRoundtripTestFiles/' )
        #foundFolders, foundFiles = [], []
        #for something in os.listdir( testFolder ):
            #somepath = os.path.join( testFolder, something )
            #if os.path.isdir( somepath ): foundFolders.append( something )
            #elif os.path.isfile( somepath ) and somepath.endswith('.bblx'):
                #if something != 'acc.bblx': # has a corrupted file it seems
                    #foundFiles.append( something )

        #if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            #parameters = [('E'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            #BibleOrgSysGlobals.alreadyMultiprocessing = True
            #with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                #results = pool.map( testeSwB, parameters ) # have the pool do our loads
                #assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            #BibleOrgSysGlobals.alreadyMultiprocessing = False
        #else: # Just single threaded
            #for j, someFile in enumerate( sorted( foundFiles ) ):
                #indexString = 'E' + str( j+1 )
                #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {someFile}" )
                ##myTestFolder = os.path.join( testFolder, someFolder+'/' )
                #testeSwB( indexString, testFolder, someFile )
                ##break # only do the first one…temp

    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # all discovered modules in the test folder
        testFolder = BiblesFolderpath.joinpath( 'e-Sword modules/' ) # Put your test folder here

        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ) and somepath.upper().endswith('.BBLX'): foundFiles.append( something ); break

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [('F'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( testeSwB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFile in enumerate( sorted( foundFiles ) ):
                indexString = 'F' + str( j+1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {someFile}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testeSwB( indexString, testFolder, someFile )
                #break # only do the first one…temp
# end of ESwordBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordTest/' )
        result1 = ESwordBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA1", result1 )
        result2 = ESwordBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA2", result2 )
        result3 = ESwordBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA3", result3 )


    if 1: # individual modules in the same test folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordTest/' )
        names = ('King James Bible Pure Cambridge Edition','KJ3.JayPGreen','Wycliffe_New_Testament(1385)',)
        for j, name in enumerate( names):
            indexString = 'B' + str( j+1 )
            fullname = name + '.bblx'
            if not os.path.exists( os.path.join( testFolder, fullname ) ): continue # We don't have that test module
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {fullname}" )
            testeSwB( indexString, testFolder, fullname )
            #assert False, "We want to stop here"


    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # individual modules in the test folder
        testFolder = BiblesFolderpath.joinpath( 'e-Sword modules/' )
        names = ('LEB','Dansk_1819','Miles Coverdale (1535)',)
        for j, name in enumerate( names):
            indexString = 'C' + str( j+1 )
            fullname = name + '.bblx'
            if not os.path.exists( os.path.join( testFolder, fullname ) ): continue # We don't have that test module
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {fullname}" )
            testeSwB( indexString, testFolder, fullname )
            #assert False, "We want to stop here"


    if 1: # individual modules in the output folder
        testFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_e-SwordExport/' )
        names = ('Matigsalug',)
        for j, name in enumerate( names, start=1 ):
            indexString = 'D' + str( j )
            fullname = name + '.bblx'
            pathname = os.path.join( testFolder, fullname )
            if os.path.exists( pathname ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {fullname}" )
                testeSwB( indexString, testFolder, fullname )


    #if 1: # all discovered modules in the test folder
        #testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordRoundtripTestFiles/' )
        #foundFolders, foundFiles = [], []
        #for something in os.listdir( testFolder ):
            #somepath = os.path.join( testFolder, something )
            #if os.path.isdir( somepath ): foundFolders.append( something )
            #elif os.path.isfile( somepath ) and somepath.endswith('.bblx'):
                #if something != 'acc.bblx': # has a corrupted file it seems
                    #foundFiles.append( something )

        #if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            #parameters = [('E'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            #BibleOrgSysGlobals.alreadyMultiprocessing = True
            #with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                #results = pool.map( testeSwB, parameters ) # have the pool do our loads
                #assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            #BibleOrgSysGlobals.alreadyMultiprocessing = False
        #else: # Just single threaded
            #for j, someFile in enumerate( sorted( foundFiles ) ):
                #indexString = 'E' + str( j+1 )
                #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {someFile}" )
                ##myTestFolder = os.path.join( testFolder, someFolder+'/' )
                #testeSwB( indexString, testFolder, someFile )
                ##break # only do the first one…temp

    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # all discovered modules in the test folder
        testFolder = BiblesFolderpath.joinpath( 'e-Sword modules/' ) # Put your test folder here

        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ) and somepath.upper().endswith('.BBLX'): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [('F'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( testeSwB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFile in enumerate( sorted( foundFiles ) ):
                indexString = 'F' + str( j+1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {someFile}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testeSwB( indexString, testFolder, someFile )
                #break # only do the first one…temp
# end of ESwordBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of ESwordBible.py
