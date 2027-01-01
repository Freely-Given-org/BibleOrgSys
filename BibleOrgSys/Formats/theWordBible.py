#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# theWordBible.py
#
# Module handling "theWord" Bible module files
#
# Copyright (C) 2013-2023 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading theWord Bible files.
These can be downloaded from: http://www.theword.net/index.php?downloads.modules

A theWord Bible module file has one verse per line (KJV versification)
    OT (.ot file) has 23145 lines
    NT (.nt file) has 7957 lines
    Bible (.ont file) has 31102 lines.

Some basic HTML-style tags are recognised: <u></u>, <i></i>, <b></b>, <s></s>, <br>, <p>, <sup></sup>, <sub></sub>

Also, custom tags:
    <FI><Fi> for added words
    <FR><Fr> for words of Jesus
    <FO><Fo> for Old Testament quotations
    <CL> = new line (usually at the end of lines)
    <CM> = new paragraph (usually at the end of lines)
    <CI> = new (indented) line, often followed by <PI>, <PI2>, … for the indent level
    <TS>…<Ts> (or <TS1>, <TS2>, <TS3>) for headings
    <RF>…<Rf> for footnotes
    <RX 43.3.16> (book.chapter.verse, also 43.3.16-17) for cross-references
    <WH1234> and <WG1234> for Strong's numbers (after the word)
After the verse lines come the module information lines (key=value, with a final \\ to continue on the next line).

Many modules define extra tags of their own (see the verse.rule lines in their information lines), e.g.,
    <V c:v>, <A c.v>, <WTH5:20> or a coloured (c:v) for the verse numbers of another versification
    <V1{>…<V1}><V2…>, <V1>…</V1><V2>…</V2>, <VX…>, <v>…</v><NB>…<Nb>, <AF…>…<AU…> for variant readings
    <K>…<k><R>…<r> for words that are written (ketiv) but read (qere) differently
    <z1>…<z2> for the words that the following footnote is about
Whatever these mean is converted to USFM where USFM has somewhere for it. Anything else is counted (see Internals/NotKept.py).

When BOS exports a module, verse bridges and extra verses (that don't fit the KJV versification)
    have their verse numbers in parenthesis at the start, e.g., <sup>(3-4)</sup>,
    and the following lines in the bridge are left blank.

e.g.,
    In the beginning of God's preparing the heavens and the earth--
    the earth hath existed waste and void, and darkness <FI>is<Fi> on the face of the deep, and the Spirit of God fluttering on the face of the waters,<CM>
    and God saith, `Let light be;' and light is.
    And God seeth the light that <FI>it is<Fi> good, and God separateth between the light and the darkness,
    and God calleth to the light `Day,' and to the darkness He hath called `Night;' and there is an evening, and there is a morning--day one.<CM>
    And God saith, `Let an expanse be in the midst of the waters, and let it be separating between waters and waters.'
    And God maketh the expanse, and it separateth between the waters which <FI>are<Fi> under the expanse, and the waters which <FI>are<Fi> above the expanse: and it is so.
    And God calleth to the expanse `Heavens;' and there is an evening, and there is a morning--day second.<CM>
"""
import logging
import html
import io
import unicodedata
import os
from pathlib import Path
import re
import multiprocessing

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint, BOOKLIST_OT39, BOOKLIST_NT27
from BibleOrgSys.Internals.NotKept import countNotKept, removeAndCount, removeAndCountTags
from BibleOrgSys.Internals.InlineMarkup import USFM_TABLE_CELL_RE, getStrongsLanguage, getStrongsNumbers, removeMilestonesAndAttributes, removeOptionalLineBreaks, simplifyStudyNotes
from bible_organisational_system import InternalBibleEntry
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
import usfm_markers_py
import bos_books_codes_py
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, remove_usfm_character_field, replace_usfm_character_fields
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "theWordBible"
PROGRAM_NAME = "theWord Bible format handler"
PROGRAM_VERSION = '0.72'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


BOS = None

filenameEndingsToAccept = ('.OT','.NT','.ONT','.OTX','.NTX','.ONTX',) # Must be UPPERCASE


# These are the verses per book in the traditional KJV versification (but only for the 66 books)
#       (They must precede the Bible import)
theWordOTBookCount = 39
theWordOTBooks = BOOKLIST_OT39
assert len( theWordOTBooks ) == theWordOTBookCount
theWordOTTotalLines = 23145
theWordOTBookLines = ( 1533, 1213, 859, 1288, 959, 658, 618, 85, 810, 695, 816, 719, 942, 822, 280, 406, 167, 1070, 2461,
                        915, 222, 117, 1292, 1364, 154, 1273, 357, 197, 73, 146, 21, 48, 105, 47, 56, 53, 38, 211, 55 )
assert len( theWordOTBookLines ) == theWordOTBookCount
total=0
for count in theWordOTBookLines: total += count
assert total == theWordOTTotalLines

theWordNTBookCount = 27
theWordNTBooks = BOOKLIST_NT27
assert len( theWordNTBooks ) == theWordNTBookCount
theWordNTTotalLines = 7957
theWordNTBookLines = ( 1071, 678, 1151, 879, 1007, 433, 437, 257, 149, 155, 104, 95, 89, 47, 113, 83, 46, 25, 303, 108, 105, 61, 105, 13, 14, 25, 404 )
assert len( theWordNTBookLines ) == theWordNTBookCount
total=0
for count in theWordNTBookLines: total += count
assert total == theWordNTTotalLines

theWordBookCount = 66
theWordTotalLines = 31102
theWordBooks = theWordOTBooks + theWordNTBooks
assert len( theWordBooks ) == theWordBookCount
theWordBookLines = theWordOTBookLines + theWordNTBookLines
assert len( theWordBookLines ) == theWordBookCount
total=0
for count in theWordBookLines: total += count
assert total == theWordTotalLines


def theWordBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | theWordBible | int | None':
    """
    Given a folder, search for theWord Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one theWord Bible is found,
        returns the loaded theWordBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"theWordBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"theWordBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"theWordBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" theWordBibleFileCheck: Looking for files in given {givenFolderName}" )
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
            if somethingUpperExt in filenameEndingsToAccept:
                foundFiles.append( something )

    # See if there's an theWordBible project here in this given folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        lastFilenameFound = thisFilename
        numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "theWordBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            twB = theWordBible( givenFolderName, lastFilenameFound )
            if autoLoadBooks: twB.load() # Load and process the file
            return twB
        return numFound
    elif looksHopeful and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"theWordBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    theWordBibleFileCheck: Looking for files in {tryFolderName}" )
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
                    if somethingUpperExt in filenameEndingsToAccept:
                        foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder

        # See if there's an tW project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            foundProjects.append( (tryFolderName, thisFilename,) )
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "theWordBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            twB = theWordBible( foundProjects[0][0], foundProjects[0][1] )
            if autoLoadBooks: twB.load() # Load and process the file
            return twB
        return numFound
# end of theWordBibleFileCheck



def theWordGetBBBCV( lineNumber, volumeType:str='BOTH' ):
    """
    Given a line number (0… )
        return BBB, C, V 3-tuple.

    volumeType is 'OT', 'NT', or 'Both'.

    if lineNumber is beyond the verse lines, returns BBB='MDA' for metadata
    """
    assert 0 <= lineNumber < 32000
    assert volumeType in ('OT','NT','BOTH',)

    global BOS
    if BOS is None: BOS = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )

    if volumeType == 'OT':
        bookCount, books, totalLines, bookLines = theWordOTBookCount, theWordOTBooks, theWordOTTotalLines, theWordOTBookLines
    elif volumeType == 'NT':
        bookCount, books, totalLines, bookLines = theWordNTBookCount, theWordNTBooks, theWordNTTotalLines, theWordNTBookLines
    elif volumeType == 'BOTH':
        bookCount, books, totalLines, bookLines = theWordBookCount, theWordBooks, theWordTotalLines, theWordBookLines

    if lineNumber >= totalLines: return 'MDA', 0, lineNumber - totalLines

    # Find the book chapter and verse
    runningTotal = 0
    for BBB, lines in zip( books, bookLines ):
        if lineNumber < (runningTotal + lines): # we're in this book
            verseList = BOS.getNumVersesList( BBB )
            verseTotal = 0
            for j, verseCount in enumerate( verseList ):
                C = j + 1
                if lineNumber < (runningTotal + verseTotal + verseCount ):
                    return BBB, C, lineNumber - runningTotal - verseTotal + 1
                verseTotal += verseCount
            assert False, "We want to stop here" # programming error
        runningTotal += lines
# end of theWordGetBBBCV



def theWordFileCompare( filename1, filename2, folder1=None, folder2=None, printFlag:bool=True, exitCount=10 ) -> bool|None:
    """
    Compare the two files.
    """
    filepath1 = os.path.join( folder1, filename1 ) if folder1 else filename1
    filepath2 = os.path.join( folder2, filename2 ) if folder2 else filename2
    if BibleOrgSysGlobals.verbosityLevel > 1:
        if filename1==filename2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Comparing {repr(filename1)} files in folders {repr(folder1)} and {repr(folder2)}…" )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Comparing files {repr(filename1)} and {repr(filename2)}…" )

    # Do a preliminary check on the readability of our files
    if not os.access( filepath1, os.R_OK ):
        logging.error( f"theWordFileCompare: File1 {filepath1!r} is unreadable" )
        return None
    if not os.access( filepath2, os.R_OK ):
        logging.error( f"theWordFileCompare: File2 {filepath2!r} is unreadable" )
        return None

    # Read the files
    lineCount, lines1 = 0, []
    with open( filepath1, 'rt', encoding='utf-8' ) as file1:
        for line in file1:
            lineCount += 1
            if lineCount==1 and line[0]==BibleOrgSysGlobals.BOM:
                if printFlag and BibleOrgSysGlobals.verbosityLevel > 2:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "      theWordFileCompare: Detected Unicode Byte Order Marker (BOM) in file1" )
                line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
            if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
            #if not line: continue # Just discard blank lines
            lines1.append( line )
    lineCount, lines2 = 0, []
    with open( filepath2, 'rt', encoding='utf-8' ) as file2:
        for line in file2:
            lineCount += 1
            if lineCount==1 and line[0]==BibleOrgSysGlobals.BOM:
                if printFlag and BibleOrgSysGlobals.verbosityLevel > 2:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "      theWordFileCompare: Detected Unicode Byte Order Marker (BOM) in file2" )
                line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
            if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
            #if not line: continue # Just discard blank lines
            line = line.replace( "ʼ", "'" ) # Change back to a straight apostrophe for comparison
            lines2.append( line )

    len1, len2 = len(lines1), len(lines2 )
    equalFlag = True
    if len1 != len2:
        if printFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Count of lines differ: file1={len1}, file2={len2}" )
        equalFlag = False

    testament = 'BOTH'
    if filename1.lower().endswith( '.nt' ): testament = 'NT'
    elif filename1.lower().endswith( '.ot' ): testament = 'OT'
    diffCount = 0
    for k in range( min( len1, len2 ) ):
        if lines1[k] != lines2[k]:
            if printFlag:
                BBB, C, V = theWordGetBBBCV( k, testament )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} {C}:{V} {k+1}:{repr(lines1[k])} ({len(lines1[k])} chars)\n  {                                 BBB} {C}:{V} {k+1}:{repr(lines2[k])} ({len(lines2[k])} chars)" )
            if printFlag and BibleOrgSysGlobals.verbosityLevel > 2:
                for x in range( min( len(lines1[k]), len(lines2[k]) ) ):
                    if lines1[k][x] != lines2[k][x]:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"      Differ at position {x+1} {lines1[k][x]!r} vs {lines2[k][x]!r}" )
                        break
            equalFlag = False
            diffCount += 1
            if diffCount > exitCount:
                if printFlag and BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"theWordfileCompare: stopped comparing after {exitCount} mismatches" )
                break

    return equalFlag
# end of theWordFileCompare


# These next three functions are used both by theWord and MySword exports
theWordIgnoredIntroMarkers = OFTEN_IGNORED_USFM_HEADER_MARKERS + [
    'imt1','imt2','imt3','imt4', 'imte1','imte2', 'is1','is2',
    'ip','ipi','im','imi','ipq','imq','ipr', 'iq1','iq2','iq3', 'ib', 'ili1','ili2',
    'iot','io1','io2','io3','io4', 'iex','iqt', 'ie', ]

def theWordHandleIntroduction( BBB:BookCode, bookData, ourGlobals ):
    """
    Go through the book introduction (if any) and extract main titles for theWord export.

    Parameters are BBB (for error messages),
        the actual book data, and
        ourGlobals dictionary for persistent variables.

    Returns the information in a composed line string.
    """
    intC, intV = -1, 0
    composedLine = ''
    while True:
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "theWordHandleIntroduction", BBB, intC, intV )
        try: result = bookData.getContextVerseData( (BBB,str(intC),str(intV),) ) # Currently this only gets one line
        except KeyError: break # Reached the end of the introduction
        verseData, context = result
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.strictCheckingFlag:
            assert len(verseData) == 1 # in the introductory section (each individual line is a "verse")
        marker, text = verseData[0].getMarker(), verseData[0].getFullText()
        text, _ = removeMilestonesAndAttributes( text )
        if marker not in theWordIgnoredIntroMarkers and '¬' not in marker and marker not in BOS_CUSTOM_NESTING_MARKERS: # don't need end markers here either
            if marker in ('mt1','mte1'): composedLine += '<TS1>'+theWordAdjustLine(BBB,intC,intV,text,ourGlobals)+'<Ts>'
            elif marker in ('mt2','mte2'): composedLine += '<TS2>'+theWordAdjustLine(BBB,intC,intV,text,ourGlobals)+'<Ts>'
            elif marker == 'mt3': composedLine += '<TS3>'+theWordAdjustLine(BBB,intC,intV,text,ourGlobals)+'<Ts>'
            elif marker == 'mt4': composedLine += '<TS3>'+theWordAdjustLine(BBB,intC,intV,text,ourGlobals)+'<Ts>'
            elif marker=='ms1': composedLine += '<TS2>'+theWordAdjustLine(BBB,intC,intV,text,ourGlobals)+'<Ts>'
            elif marker in ('ms2','ms3'): composedLine += '<TS3>'+theWordAdjustLine(BBB,intC,intV,text,ourGlobals)+'<Ts>'
            elif marker=='mr': composedLine += '<TS3>'+theWordAdjustLine(BBB,intC,intV,text,ourGlobals)+'<Ts>'
            else:
                logging.warning( f"theWordHandleIntroduction: doesn't handle {BBB} {marker!r} yet" )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"theWordHandleIntroduction: doesn't handle {BBB} {marker!r} yet" )
                    assert False, "We want to stop here"
                ourGlobals['unhandledMarkers'].add( marker + ' (in intro)' )
        intV += 1 # Step to the next introductory section "verse"

    # Check what's left at the end
    if '\\' in composedLine:
        logging.warning( f"theWordHandleIntroduction: Doesn't handle formatted line yet: {BBB} {composedLine!r}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"theWordHandleIntroduction: Doesn't handle formatted line yet: {BBB} {composedLine!r}" )
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag:
            assert False, "We want to stop here"
    return composedLine
# end of theWordHandleIntroduction


USFM_WORD_FIELD_RE = re.compile( r'\\(\+?)w (.*?)\\\1w\*', re.DOTALL )
NON_GLOSSARY_ATTRIBUTE_RE = re.compile( r'\b(?:strong|srcloc|x-[\w-]+)\s*=' ) # These are used for tagging or aligning ordinary words

def convertUSFMWordFields( line:str, outputFormat:str, defaultLanguage:str='' ) -> tuple[str,bool]:
    """
    Convert USFM 3 word-level fields like \\w Paul|strong="G3972"\\w* (or \\+w … \\+w*)
        into the given module format, keeping the word and any Strong's numbers:
            'theWord' and 'e-Sword': Paul<WG3972>
            'MyBible': Paul<S>3972</S> (MyBible works out Hebrew/Greek from the book)
    For theWord, \\w fields that seem to be glossary entries are kept (without attributes) and later shown in bold,
        but not words that are only tagged or aligned, e.g., \\w Paul|x-occurrence="1" x-occurrences="1"\\w*
    Other attributes (lemma, morphology, etc.) are dropped,
        as are Strong's numbers without an H or G prefix (unless there's a default language), and any letter suffixes (e.g., H1254a → H1254).

    Returns the converted line and whether any Strong's numbers were included.
    """
    assert outputFormat in ('theWord','e-Sword','MyBible')
    foundStrongs = False
    def convertField( match ) -> str:
        nonlocal foundStrongs
        word, _, attributes = match.group(2).partition( '|' )
        numbers = [(prefix,number) for prefix,number in getStrongsNumbers( attributes, defaultLanguage ) if prefix in ('H','G')]
        if numbers: foundStrongs = True
        elif outputFormat == 'theWord' and not NON_GLOSSARY_ATTRIBUTE_RE.search( attributes ): # Keep plain (e.g., glossary) \\w fields, which theWord shows in bold
            return f'\\{match.group(1)}w {word}\\{match.group(1)}w*'
        if outputFormat == 'MyBible':
            return word + ''.join( f'<S>{number}</S>' for _prefix,number in numbers )
        return word + ''.join( f'<W{prefix}{number}>' for prefix,number in numbers )
    if '\\w ' in line or '\\+w ' in line:
        line = USFM_WORD_FIELD_RE.sub( convertField, line )
    return line, foundStrongs
# end of convertUSFMWordFields


THEWORD_BOOK_NAME_KEY_RE = re.compile( r'[\s.]+' )
SAME_BOOK_WORDS = ('chap','chapter','ch','cha','chp','cap','v','ver','verse','vv','vs')
_englishBookNameMap = None

def _bookNameKey( name:str ) -> str:
    """ Normalise a book name or abbreviation for looking up (lowercase, without spaces or full stops). """
    return THEWORD_BOOK_NAME_KEY_RE.sub( '', name ).lower()

def makeTheWordBookNameMap( BibleObject=None ) -> dict[str,int]:
    """
    Make a dictionary of book names and abbreviations (normalised by _bookNameKey)
        to theWord book numbers (1 for Genesis through to 66 for Revelation).

    The Bible's own names (toc3, toc2, h, toc1) come first, then the English names and abbreviations.

    theWord cross-references, e.g., <RX 43.3.16>, need these book numbers.
    """
    global _englishBookNameMap
    if _englishBookNameMap is None:
        _englishBookNameMap = {}
        for number in range( 1, 66+1 ):
            BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( number )
            names = [BBB, bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ), bos_books_codes_py.bos_to_osis_book_code( BBB ),
                    bos_books_codes_py.get_short_abbreviation( BBB ), bos_books_codes_py.get_sbl_abbreviation( BBB )] \
                    + list( bos_books_codes_py.get_english_name_list_nr( BBB ) )
            for name in names:
                if name: _englishBookNameMap.setdefault( _bookNameKey( name ), number )
    if BibleObject is None: return _englishBookNameMap

    bookNameMap = {}
    for BBB, bookObject in BibleObject.books.items():
        number = bos_books_codes_py.get_reference_number( BBB ) or 0
        if not 1 <= number <= 66: continue
        names = [bookObject.getField( fieldName ) for fieldName in ('toc3','toc2','h','toc1')]
        try: names += list( bookObject.getAssumedBookNames() or [] )
        except Exception: pass
        for name in names:
            if name and isinstance( name, str ): bookNameMap.setdefault( _bookNameKey( name ), number )
    for key, number in _englishBookNameMap.items(): bookNameMap.setdefault( key, number )
    return bookNameMap
# end of makeTheWordBookNameMap


def _findBookNumber( bookName:str, bookNameMap:dict[str,int] ) -> int|None:
    """ Return the theWord book number for the given name (or a unique start of a known name), else None. """
    key = _bookNameKey( bookName )
    if key in bookNameMap: return bookNameMap[key]
    if len(key) >= 3: # Try a unique match on the start of a known name, e.g., 'Psal' for Psalms
        numbers = { number for name,number in bookNameMap.items() if name.startswith( key ) }
        if len(numbers) == 1: return numbers.pop()
    return None
# end of _findBookNumber


XREF_PART_RE = re.compile( r'(?P<book>(?:[1-4]\.?\s*)?[^\W\d_][^\d]*?)?\s*(?P<c>\d+)\s*(?:[:.]\s*(?P<v>\d+)\s*(?:[-–—]\s*(?P<v2>\d+))?)?\s*[a-z]?\s*\.?' )
DOUBLE_ESCAPED_RE = re.compile( r'&amp;(?=(?:amp|lt|gt|quot|apos|nbsp|#\d+|#[xX][0-9A-Fa-f]+);)' )
XREF_SEPARATORS_RE = re.compile( r'\s*(?:[;,]|\band\b|&amp;)\s*' )

def theWordXrefTags( refText:str, BBB:BookCode, bookNameMap:dict[str,int] ) -> str|None:
    """
    Convert the text of a USFM cross-reference, e.g., 'Ps 90:2; Jes 40:21-22; Heb 1:10; 11:3',
        into theWord cross-reference tags, e.g., '<RX 19.90.2><RX 23.40.21-22><RX 58.1.10><RX 58.11.3>'.

    A reference without a book name stays in the book of the previous one (or the current book),
        and a number by itself after a comma is a verse in the previous chapter.

    Returns None if any part can't be understood, so that the caller can keep the text some other way.
    """
    bookNumber = bos_books_codes_py.get_reference_number( BBB ) or 0
    if not 1 <= bookNumber <= 66: bookNumber = None
    lastC = None
    tags = []
    for part in XREF_SEPARATORS_RE.split( refText.strip().rstrip( '.' ) ):
        if not part: continue
        match = XREF_PART_RE.fullmatch( part )
        if not match: return None
        bookName, C, V, V2 = match.group('book'), match.group('c'), match.group('v'), match.group('v2')
        if bookName and _bookNameKey( bookName ) not in SAME_BOOK_WORDS:
            bookNumber = _findBookNumber( bookName, bookNameMap )
            if bookNumber is None: return None
        if bookNumber is None: return None
        if V is None: # Just a number
            if bookName and _bookNameKey( bookName ) in ('v','ver','verse','vv','vs') and lastC: C, V = lastC, C
            elif lastC and not bookName: C, V = lastC, C # A verse in the same chapter
            else: return None # We don't do chapter-only references
        lastC = C
        tags.append( f'<RX {bookNumber}.{C}.{V}-{V2}>' if V2 else f'<RX {bookNumber}.{C}.{V}>' )
    return ''.join( tags ) if tags else None
# end of theWordXrefTags


USFM_XREF_RE = re.compile( r"\\x\s+[^\s\\]+\s*(.*?)\\x\*", re.DOTALL )
USFM_LEFTOVER_MARKER_RE = re.compile( r'\\\+?[a-z][a-z0-9-]*(?:\*|\s)?' ) # Opening markers take their following space

def theWordAdjustLine( BBB:BookCode, C:str, V:str, originalLine:str, ourGlobals=None ) -> str:
    """
    Handle pseudo-USFM markers within the line (cross-references, footnotes, and character formatting).

    Parameters are the Scripture reference (for error messages and cross-references),
        the line (string) containing the backslash codes,
        and optionally the dictionary of persistent variables (which may contain a 'bookNameMap' for cross-references).

    Returns a string with the backslash codes replaced by theWord formatting codes.
    """
    bookNameMap = ourGlobals.get( 'bookNameMap' ) if ourGlobals else None
    if bookNameMap is None: bookNameMap = makeTheWordBookNameMap()

    # theWord lines are HTML-like, so protect any angle brackets in the text
    line = simplifyStudyNotes( removeOptionalLineBreaks( originalLine ) ).replace( '<', '&lt;' ).replace( '>', '&gt;' )
    line, _foundStrongs = convertUSFMWordFields( line, 'theWord', getStrongsLanguage( BBB ) ) # USFM 3 \\w fields, e.g., with Strong's numbers

    if '\\x ' in line: # Handle cross-references
        # Here is a sample of a verse including cross-references:
        #   \\v 1 \\x - \\xo 1:1 \\xt Ps 90:2; Jes 40:21-22; Joh 1:1-3; Heb 1:10; 11:3\\x*In die begin het God die hemel en die aarde geskep.
        # theWord needs the book names converted to book numbers, i.e.,
        #   <RX 19.90.2><RX 23.40.21-22><RX 43.1.1-3><RX 58.1.10><RX 58.11.3>
        # If we can't understand them, we keep the cross-reference text as a footnote so that it's not lost.
        def convertXref( match ) -> str:
            content = match.group(1)
            for marker in ('xo','xq','xk','xop',): # Remove these fields
                content = remove_usfm_character_field( marker, content, closed_flag=None )
            refText = USFM_LEFTOVER_MARKER_RE.sub( ' ', content ).strip()
            if not refText: return ''
            tags = theWordXrefTags( refText, BBB, bookNameMap )
            if tags: return tags
            if ourGlobals is not None: ourGlobals['xrefsAsFootnotes'] = ourGlobals.get( 'xrefsAsFootnotes', 0 ) + 1
            return f'<RF>{refText}<Rf>'
        line = USFM_XREF_RE.sub( convertXref, line )
        if '\\x ' in line:
            logging.error( f"theWordAdjustLine couldn't convert cross-reference in {BBB} {C}:{V} {originalLine!r}" )
            line = remove_usfm_character_field( 'x', line, closed_flag=True )

    if '\\f' in line: # Handle footnotes
        for marker in ( 'fr', 'fm', ): # simply remove these whole fields
            line = remove_usfm_character_field( marker, line, closed_flag=None )
        for marker in ( 'fq', 'fqa', 'fl', 'fk', 'fw', ): # italicise these ones
            while f'\\{marker} ' in line:
                ix = line.find( f'\\{marker} ' )
                ixEnd = line.find( '\\', ix+len(marker)+2 )
                if ixEnd == -1: # no following marker so assume field stops at the end of the line
                    line = line.replace( f'\\{marker} ', '<i>', 1 ) + '</i>'
                elif line[ixEnd:].startswith( f'\\{marker}*' ): # replace the end marker also
                    line = line.replace( f'\\{marker} ', '<i>', 1 ).replace( f'\\{marker}*', '</i>', 1 )
                else: # leave the next marker in place
                    line = line[:ixEnd].replace( f'\\{marker} ', '<i>', 1 ) + '</i>' + line[ixEnd:]
        for marker in ( 'ft', 'fv', 'fdc', 'fp', ): # simply remove these markers (but leave behind the text field)
            line = line.replace( f'\\{marker} ', '' ).replace( f'\\{marker}*', '' )
        line = re.sub( r'\\f [a-z+*-]{1,3} ', '<RF>', line ) # Handle one to three character callers
        line = line.replace( '\\f ', '<RF>' ).replace( '\\f*', '<Rf>' ) # Must be after the italicisation
        line = line.replace( '\\fe ', '<RF>' ).replace( '\\fe*', '<Rf>' )

    if '\\' in line: # Handle character formatting fields
        line = remove_usfm_character_field( 'fig', line, closed_flag=True ) # Remove figures
        line = remove_usfm_character_field( 'str', line, closed_flag=True ) # Remove Strong's numbers
        line = remove_usfm_character_field( 'sem', line, closed_flag=True ) # Remove semantic tagging
        replacements = (
            ( ('add',), '<FI>','<Fi>' ),
            ( ('qt',), '<FO>','<Fo>' ),
            ( ('wj',), '<FR>','<Fr>' ),
            ( ('va','vp','ca',), '(',')' ),
            ( ('bdit',), '<b><i>','</i></b>' ),
            ( ('bd','em','k','pl','w'), '<b>','</b>' ),
            ( ('it','rq','bk','dc','qs','sig','sls','tl','wl',), '<i>','</i>' ),
            ( ('nd','sc',), '<font size=-1>','</font>' ),
            ( ('sup',), '<sup>','</sup>' ),
            ( ('pn','ord','no','png','addpn','qac','ior','iqt','lik','liv','litl','rb','wa','wg','wh','jmp','ta',), '','' ),
            )
        line = replace_usfm_character_fields( replacements, line ) # This function also handles USFM 2.4 nested character markers
    if '\\nd' not in originalLine and '\\+nd' not in originalLine:
        line = re.sub( r'\bLORD\b', '<font size=-1>LORD</font>', line )

    # Remove anything that's left (but keep the text)
    if '\\' in line:
        logging.info( f"theWordAdjustLine: Removed unhandled markers from {BBB} {C}:{V} {line!r}" )
        if ourGlobals is not None:
            for marker in re.findall( r'\\\+?([a-z][a-z0-9-]*)', line ): ourGlobals['unhandledMarkers'].add( f'{marker} (character)' )
        line = USFM_LEFTOVER_MARKER_RE.sub( '', line )
    return line
# end of theWordAdjustLine


def resettheWordMargins( ourGlobals, setKey=None ) -> None:
    """
    Reset all of our persistent margin variables.

    If a key name is given, just set that one to True.
    """
    #nonlocal ourGlobals
    #was = ourGlobals['pi1']
    ourGlobals['pi1'] = ourGlobals['pi2'] = ourGlobals['pi3'] = False
    ourGlobals['title'] = False # not sure yet if we need this one
    if setKey: ourGlobals[setKey] = True
    #if was and not ourGlobals['pi1']:
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Went off at", BBB, C, V, marker, text )
        #if BBB=='MAT' and C==4 and V==17: assert False, "We want to stop here"
# end of resettheWordMargins


THEWORD_HEADING_MARKERS = ('mt1','mt2','mt3','mt4','ms1','ms2','ms3','s1','s2','s3','s4','r','d','sr','mr',)
THEWORD_FIRST_HEADINGS_RE = re.compile( r'(?:\s*(?:<TS\d?>|\\NL\*\\r ).*?<Ts\d?>)+' ) # At the beginning of a line
THEWORD_XREFS_RE = re.compile( r'(?:<AX [^<>]+>|<RX ?\d{1,2}\.\d{1,3}\.\d{1,3}[a-z]?(?:[+.-](?:\d{1,3}:)?(?:\d{1,3}[a-z]?|ff))?>)+' )
THEWORD_XREF_RE = re.compile( r'<RX ?(\d{1,2})\.(\d{1,3})\.(\d{1,3}[a-z]?)(?:[+.-](?:(\d{1,3}):)?(\d{1,3}[a-z]?|ff))?>' ) # e.g., <RX 1.2.3>, <RX 1.2.3-4>, <RX 1.2.3-4:5>, <RX 1.2.3-ff>
THEWORD_VERSE_BRIDGE_START_RE = re.compile( r'\s*<sup>\((\d{1,3})[-–](\d{1,3})\)</sup>\s*' )
THEWORD_EXTRA_VERSE_RE = re.compile( r'\s*<sup>\((\d{1,3}(?:[-–]\d{1,3})?)\)</sup>\s*' )

THEWORD_WORD_TAGS_RE = re.compile( r'([^\s<>]+)((?:<(?:W[GHT]|l=)[^>]*>)+)' )
THEWORD_REFERENCE_TAGS_RE = re.compile( r'<W(?:T?[GH])(\d{1,3})[:-](\d{1,3}(?:[a-z]|-)?)>' ) # Not Strong's numbers, but verse numbers, e.g., <WTH5:20>, <WTG21-44>
THEWORD_CLOSING_THEN_WORD_TAGS_RE = re.compile( r'((?:<(?:F[iro]|/(?:i|b|u|em|font|sup))>)+)((?:<(?:W[GHT]|l=)[^>]*>)+)' )
THEWORD_WORD_TAGS_FIRST_RE = re.compile( r'(^|\s|<(?!W|l=)[^<>]*>)((?:<W[GH][^>]*>)+)((?:\s|<(?!W|l=|R|T|A)[^<>]*>)*)([^\s<>]+)' )

def _convertTheWordWordTags( match ) -> str:
    """
    Convert a word followed by theWord Strong's number, morphology, and/or lemma tags,
            e.g., βιβλος<WG976><WTN-NSF l="βιβλος"> or בָּרָ֣א<WH1254><l=ברא>
        into a USFM word field, e.g., \\w βιβλος|lemma="βιβλος" strong="G976" x-morph="N-NSF"\\w*
    """
    word, tags = match.group(1), match.group(2)
    lemmas, strongs, morphs = [], [], []
    for tag in re.findall( r'<([^>]*)>', tags ):
        if tag.startswith( 'l=' ): lemmas.append( tag[2:] )
        elif (tagMatch := re.fullmatch( r'W([GH])(\d+[a-z]?)', tag )): strongs.append( tagMatch.group(1)+tagMatch.group(2) )
        elif (tagMatch := re.fullmatch( r'W[GHT]([^\s\d]\S*)(?:\s+l="([^"]*)")?\s*', tag )): # Some modules have the odd <WGn-gsm> instead of <WTn-gsm>
            if tagMatch.group(1) not in morphs: morphs.append( tagMatch.group(1) )
            if tagMatch.group(2): lemmas.append( tagMatch.group(2) )
        elif tag not in ('WG','WH','WT'): # There's nothing in those ones
            countNotKept( 'Strong’s number or morphology tags that we can’t understand' )
    attributes = []
    lemmas = [lemma.strip().replace( '"', '”' ) for lemma in lemmas if lemma.strip()]
    if lemmas: attributes.append( f'lemma="{",".join(lemmas)}"' )
    if strongs: attributes.append( f'strong="{",".join(strongs)}"' )
    if morphs: attributes.append( f'x-morph="{",".join(morphs)}"' )
    if not attributes: return word
    # Leave any punctuation outside of the word field (but accents and vowel points are part of the word)
    end = len( word )
    while end and unicodedata.category( word[end-1] )[0] not in 'LMN': end -= 1
    if not end: end = len( word )
    return f"\\w {word[:end]}|{' '.join(attributes)}\\w*{word[end:]}"
# end of _convertTheWordWordTags


def convertTheWordWordTags( line:str ) -> str:
    """
    Convert all the Strong's number, morphology, and lemma tags in the line to USFM word fields.

    This must be done before the character formatting tags are converted.
    """
    line = re.sub( r'<wh>([^\s<>]+)(\s+[^<>]*)((?:<(?:W|l=)[^<>]*>)+)', r'\1\3\2', line ) # Shoroshim can have a section mark after the word
    line = line.replace( '<wt>', '' ).replace( '<wh>', '' ) # These just mark the start of a word
    while True: # Put the word tags right beside the word, e.g., <FR>Suffer<Fr><WG863> or <FI>was<Fi><WH1961>
        line, count = THEWORD_CLOSING_THEN_WORD_TAGS_RE.subn( r'\2\1', line )
        if not count: break
    line = THEWORD_WORD_TAGS_FIRST_RE.sub( r'\1\3\4\2', line ) # The number for an untranslated word before the first word, e.g., <WG1161> In<WG1722>
    line = line.replace( '<Fr><FR>', '' ).replace( '<Fo><FO>', '' ) # kjv ends and restarts these at every word
    line = re.sub( r'(<W[GH]\d[^<>]*>)(\s*[?!.,:;»”’"\')\]]+)((?:\s*<W[GH][^<>]*>)+)', r'\1\3\2', line ) # Numbers can't belong to punctuation
    line = THEWORD_WORD_TAGS_RE.sub( _convertTheWordWordTags, line )
    line = re.sub( '<W[GHT]>', '', line ) # Nothing in these ones
    line = removeAndCount( '<W[GHT][^>]*>', line, 'Strong’s numbers and morphology codes that aren’t beside a word' )
    line = removeAndCount( '<l=[^>]*>', line, 'lemmas that aren’t beside a word' )
    return line
# end of convertTheWordWordTags


def _removeTheWordTags( text:str ) -> str:
    """
    Get the plain words out of some text, e.g., for quoting the words that a footnote is about.
    """
    return ' '.join( re.sub( r'<[^<>]*>', '', re.sub( r'<R[FX].*?<R[fx]>', '', text ) ).replace( '|', ' ' ).split() )
# end of _removeTheWordTags


def _makeTheWordVariantNote( mainText:str, variantText:str ) -> str:
    """
    Make a footnote for a variant reading.

    The variant can have its own tags in guillemets, e.g., «wt»εγνω«WG1097»«RF q="β."»«Rf»
        where the footnote caller is the code for the manuscript(s) or edition(s).
    """
    variantText = variantText.replace( '«', '<' ).replace( '»', '>' )
    sources = [source.strip() for source in re.findall( r'<RF q="?([^">]*)"?>', variantText )]
    sources += [note.strip() for note in re.findall( r'<RF[^>]*>(.*?)<Rf>', variantText )]
    sources = f" ({', '.join( source for source in sources if source )})" if any( sources ) else ''
    variantText = ' '.join( re.sub( r'<RF[^>]*>.*?<Rf>', '', variantText ).replace( '|', ' ' ).split() )
    mainText = _removeTheWordTags( mainText )
    return '<RF>' + (f'\\fq {mainText} \\ft ' if mainText else '') + (f'Variant{sources}: {variantText}' if variantText else f'Variant{sources}: omitted') + '<Rf>'
# end of _makeTheWordVariantNote


THEWORD_WORD_READING_RE = re.compile( r'<AF[^⸂⸄>]([^>]*)>(\s*[^\s<>]*)' ) # For the next word
THEWORD_PHRASE_READING_RE = re.compile( r'<AF[⸂⸄]([^>]*)>(.*?)<AU[⸃⸅]>' ) # For all of the words up to the closing mark
THEWORD_UNFINISHED_READING_RE = re.compile( r'<AF[⸂⸄]([^>]*)>(\s*[^\s<>]*)' ) # The closing mark is in a later verse
def _convertTheWordReadings( match ) -> str:
    """
    Convert SBLGNT alternative readings, e.g., <AF⸂{\\b Βόες... Βόες} WH NIV ] Βοὸς... Βοὸς Treg>Βόες ἐκ τῆς Ῥαχάβ, Βόες<AU⸃>
        into a footnote after the word(s) they're about.
    """
    details, words = match.groups()
    details = re.sub( r'\{\\b ([^{}]*)\}\s*', r'\\fq \1 \\ft ', details ).strip()
    return f'{words}<RF>{details}<Rf>'
# end of _convertTheWordReadings


def _convertTheWordQuotedWords( match ) -> str:
    """
    Quote the words between <z1> and <z2> in the footnote which follows them.
    """
    words, between, note = match.groups()
    quote = _removeTheWordTags( words )
    return f'{words}{between}<RF>\\fq {quote} \\ft {note}<Rf>' if quote else f'{words}{between}<RF>{note}<Rf>'
# end of _convertTheWordQuotedWords


def _convertTheWordModuleTags( myName, BBB:BookCode, C:int, V:int, line:str ) -> str:
    """
    Convert the special tags that particular modules use
        into either USFM or into the standard theWord tags.
    """
    def alternativeVerse( match ) -> str:
        alternativeC, alternativeV = match.groups()
        alternativeV = re.sub( '^0+(?=[0-9])', '', alternativeV )
        if alternativeC != 'P': alternativeC = re.sub( '^0+(?=[0-9])', '', alternativeC )
        if (alternativeC,alternativeV) == (str(C),str(V)): return '' # It's just the number of this verse
        return f'\\va {alternativeC}:{alternativeV}\\va* '

    # Verse numbers from another versification
    line = re.sub( r'<V (\d{1,3}|P):(\d{1,3})>\s*', alternativeVerse, line ) # cpdv, czebible21 (P is for a prologue)
    line = re.sub( r'<A ?(\d{1,3})[:.](\d{1,3})>\s*', alternativeVerse, line ) # Tanakh1917, Shoroshim
    line = THEWORD_REFERENCE_TAGS_RE.sub( alternativeVerse, line ).replace( '\\va*  ', '\\va* ' ) # gersch, frecrl, gerelb, vulgate
    line = re.sub( r'<\d{1,2}-[A-Z][A-Za-z ]+\.(\d{1,3})[.:](\d{1,3})>\s*', alternativeVerse, line ) # Tanakh1917, e.g., <22-Song of Songs.01.02>
    line = re.sub( r'<font color=[^>]+>\((\d{1,3}):(\d{1,3}[a-z]?)\)\s*</font>\s*', alternativeVerse, line ) # lxxe, fpr1776, geneva
    line = re.sub( r'\(<(\d{1,3})>\)\s*', r'\\va \1\\va* ', line ) # afr1953

    # Psalm titles
    if BBB=='PSA' and V==1:
        line = re.sub( r'^\s*<font color=[^>]+>((?:[^<>]|</?F[Ii]>)+)</font>\s*(?=[^\s<>]|<F)', r'<TS3>\\NL*\\d \1<Ts>', line ).replace( '<TS3>\\NL*\\d ', '\\NL*\\d ' ) # sparvg10
    if myName == 'ebr': # Rotherham has titles in angle brackets
        line = re.sub( r'^\s*<(BOOK [^<>]+)>\s*¶?\s*', r'\\NL*\\ms1 \1<Ts>', line )
        if BBB=='PSA' and V==1:
            line = re.sub( r'^((?:\\NL\*\\ms1 [^<>]+<Ts>)?)\s*<((?!TS|PI|PF|CI|CM|CL|FI)[^<>]+)>\s*(?=[^\s<>])', r'\1\\NL*\\d \2<Ts>', line )

    # Variant readings
    if '<V' in line:
        line = re.sub( r'<V1\{>(.*?)<V1\}>\s?<V2([^<>]*)>', lambda m: m.group(1) + _makeTheWordVariantNote( m.group(1), m.group(2) ), line ) # tr, tra
        line = re.sub( r'<V1\{>(.*?)<V1\}>', r'\1', line )
        line = re.sub( r'([^\s<>]*)((?:<(?:W|l=)[^<>]*>)*)<VX([^<>]*)>', lambda m: m.group(1) + m.group(2) + _makeTheWordVariantNote( m.group(1), m.group(3) ), line ) # tr, tra
        line = re.sub( r'<V1>\s*\|?((?:(?!</?V).)*?)\|?\s*</V1>\s*\|?\s*<V2>(.*?)</V2>', lambda m: m.group(1).strip() + _makeTheWordVariantNote( m.group(1), m.group(2) ), line ) # whnu
        line = re.sub( r'<V1>\s*\|?(.*?)\|?\s*</V1>\s*\|?', lambda m: m.group(1).strip() + _makeTheWordVariantNote( m.group(1), '' ), line )
        line = re.sub( r'\s*<V2>(.*?)</V2>', lambda m: _makeTheWordVariantNote( '', m.group(1) ), line )
        line = re.sub( r'<V2([^<>]+)>', lambda m: _makeTheWordVariantNote( '', m.group(1) ), line )
    if '<NB>' in line: # greek (All of the variants are in the text with the codes for their sources after each one)
        line = re.sub( r'<v>(.*?)</v>\s*<NB>(.*?)<Nb>', lambda m: f'{m.group(1)}<RF>\\fq {_removeTheWordTags( m.group(1) )} \\ft {m.group(2)}<Rf>', line )
    if '<AF' in line: # sblgnt
        for readingRE in (THEWORD_WORD_READING_RE, THEWORD_PHRASE_READING_RE, THEWORD_UNFINISHED_READING_RE): # Phrases can have words with their own readings
            line = readingRE.sub( _convertTheWordReadings, line )
    line = line.replace( '<AU⟦>', '⟦' ).replace( '<AU⟧>', '⟧' ) # These brackets are for text that's thought to be a later addition
    line = removeAndCount( '<AU(.)>', line, 'alternative reading marks (after a word)' ) # Any that don't have a matching start

    # Hebrew words that are written one way (ketiv) but read another way (qere)
    if '<K>' in line or '<R>' in line: # Shoroshim (We use the same style as the unfoldingWord Hebrew Bible)
        line = re.sub( r'<wh>(?=<[KR]>)', '', line )
        line = re.sub( r'((?:<K>[^<>]*<k>(?:<[Wl][^<>]*>)*\s*)+)<R>([^<>]*)<r>((?:<[Wl][^<>]*>)*)', # There can be two written words for one read word
                        lambda m: m.group(1).replace( '<K>', '' ).replace( '<k>', '' ).rstrip() + f'<RF>Q {m.group(2)}{m.group(3)}<Rf>', line )
        line = re.sub( r'<R>(.*?)<r>((?:<[Wl][^<>]*>)*)', r'\1\2<RF>Read (qere) but not written<Rf>', line )
        line = re.sub( r'<K>(.*?)<k>((?:<[Wl][^<>]*>)*)', r'\1\2<RF>Written (ketiv) but not read<Rf>', line )

    # Notes
    line = re.sub( r'<WT[GH](\d[^<>]*)>', r'<RF>\1<Rf>', line ) # frecrl, e.g., katsan<WTH400> (the number in digits)
    line = re.sub( r'<CT>(.*?)<CG>', r'<RF>\1<Rf>', line ) # alb, e.g., <CT>aaa part missing<CG>
    line = re.sub( r'<sync type="[^">]*" value="([^">]*)" ?/>', r'<RF>\1<Rf>', line ) # spasev
    if '<z1>' in line: # leb
        for _repeat in range( 5 ): # These can be inside each other
            line, count = re.subn( r'<z1>((?:(?!<z1>|<z2>).)*)<z2>([^\w<>]*)<RF(?: q=[^>]*)?>(.*?)<Rf>', _convertTheWordQuotedWords, line )
            if not count: break
    line = removeAndCount( '<z1>', line, 'marks for the words that a footnote is about' ).replace( '<z2>', '' )
    return line
# end of _convertTheWordModuleTags


THEWORD_CHARACTER_MARKER_RE = re.compile( r'\\(NL\*)|\\(\+?)([a-z]+[0-9]?)(\*?)' )
THEWORD_NESTABLE_MARKERS = ('add','qt','wj','w','bd','it','em','ul','sup','ord','sc','qac','nd','jmp','va')
def nestCharacterMarkers( line:str ) -> str:
    """
    USFM needs a plus sign on character markers that are inside other character markers,
        e.g., \\wj \\w Suffer|strong="G863"\\w*\\wj* must be \\wj \\+w Suffer|strong="G863"\\+w*\\wj*
        and the same for words inside footnotes.
    """
    openMarkers, inNote = [], False
    def adjust( match ) -> str:
        nonlocal inNote
        newline, _plus, marker, star = match.groups()
        if newline: openMarkers.clear(); inNote = False; return match.group(0)
        if marker in ('f','x'):
            inNote = not star
            openMarkers.clear() if star else None
            return match.group(0)
        if marker not in THEWORD_NESTABLE_MARKERS: return match.group(0)
        if star:
            for ix in range( len(openMarkers)-1, -1, -1 ):
                if openMarkers[ix][0] == marker: return f'\\{openMarkers.pop( ix )[1]}{marker}*'
            return match.group(0) # It was opened on a previous line
        plus = '+' if openMarkers or (inNote and marker=='w') else ''
        openMarkers.append( (marker,plus) )
        return f'\\{plus}{marker}'
    return THEWORD_CHARACTER_MARKER_RE.sub( adjust, line )
# end of nestCharacterMarkers


def _convertTheWordXrefs( match ) -> str:
    """
    Convert a sequence of theWord cross-reference tags (with maybe some <AX …> ones), e.g., <RX 19.90.2><RX 43.1.1-3>,
        into a USFM cross-reference, e.g., \\x - \\xt Ps 90:2; John 1:1-3\\x*
    """
    refs = []
    for tag in re.findall( '<[^<>]+>', match.group(0) ):
        if tag.startswith( '<AX' ): # A reference to a book outside of the 66 books (given in the module's own language), e.g., <AX Siir.39:16>
            refs.append( re.sub( r'\.(?=\d)', '. ', tag[3:-1].strip(), count=1 ) )
            continue
        bookNumber, C, V, C2, V2 = THEWORD_XREF_RE.fullmatch( tag ).groups( '' )
        BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( int(bookNumber) )
        if not BBB or BBB == 'UNK':
            countNotKept( 'cross-references to unknown books' )
            continue
        bookName = bos_books_codes_py.get_sbl_abbreviation( BBB ) or BBB
        refs.append( f'{bookName} {C}:{V}' + ('ff' if V2=='ff' else f'-{C2}:{V2}' if C2 else f'-{V2}' if V2 else '') )
    return f"\\x - \\xt {'; '.join(refs)}\\x*" if refs else ''
# end of _convertTheWordXrefs


def handleRTFLine( myName, BBB:BookCode, C:str, V:str, originalLine:str, bookObject, myGlobals ) -> None:
    """
    Adjusts the formatting of the line for Bible reference BBB C:V
        and then writes it to the bookObject.

    Try to convert display formatting to semantic formatting as much as possible

    myGlobals dict contains flags.

    Appends pseudo-USFM results to the supplied bookObject.

    NOTE: There are no checks in here yet to discover nested character-formatting markers.  :-(
    """
    if BibleOrgSysGlobals.debugFlag:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"theWordBible.handleRTFLine( {myName} {BBB} {C}:{V} {repr(originalLine)} … {myGlobals}" )
        if originalLine: assert '\n' not in originalLine and '\r' not in originalLine
    line = originalLine

    writtenV = False
    def addChapterOne() -> None:
        """ Chapter one only starts after any book headings (at the first verse that has something). """
        if C==1 and myGlobals.get( 'chapterAdded' ) != (id(bookObject),1):
            bookObject.addLine( 'c', '1' )
            myGlobals['chapterAdded'] = (id(bookObject),1)

    if line is None: # We don't have an entry for this C:V
        return

    vText = str(V)
    bridgeEnd = myGlobals.get( 'bridgeEnd' )
    if bridgeEnd and bridgeEnd[0]==(BBB,C) and int(V)<=bridgeEnd[1] and not line.strip():
        return # This (empty) verse line is covered by the previous verse bridge
    match = THEWORD_VERSE_BRIDGE_START_RE.match( line ) # e.g., <sup>(3-4)</sup> (as written by BOS)
    if match and match.group(1) == str(V):
        vText = f'{match.group(1)}-{match.group(2)}'
        myGlobals['bridgeEnd'] = ((BBB,C), int(match.group(2)))
        line = line[match.end():]
    if not line.strip(): return # Nothing for this verse
    if C!=1 and myGlobals.get( 'chapterAdded' ) != (id(bookObject),C): # Only add chapters that have something in them
        bookObject.addLine( 'c', str(C) )
        myGlobals['chapterAdded'] = (id(bookObject),C)
    if '<sup>(' in line: # Additional verse numbers, e.g., from a different versification (as written by BOS)
        line = THEWORD_EXTRA_VERSE_RE.sub( r'\\NL*\\v \1 ', line )

    if line.startswith( '<CM>' ) and DEBUGGING_THIS_MODULE:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Why does theWord line start with <CM>?", myName, BBB, C, V, repr(originalLine) )

    # Fix apparent encoding errors in particular modules
    line = line.replace( ' >', '>' ) # fpr1933
    if line.endswith( '<CM' ): line += '>' # asv.ont
    if line.startswith( '>  ' ): line = line[3:] # pinyin.ont
    line = line.replace( '<TS><Ts>', '' ) # Fixes a module bug (has an empty field)
    line = line.replace( '<PF0><PF0>', '<PF0>' ) # 20cNT
    line = line.replace( '<PF0><PF1>', '<PF1>' ) # 20cNT
    line = line.replace( '<CM><CI>', '<CI>' ) # 20cNT
    line = line.replace( '<CI><CI>', '<CI>' ) # Tanakh1917.ot
    line = line.replace( '<CM><TS', '<TS' ) # 20cNT, gertextbibel
    line = line.replace( '</<sup>>', '</sup>' ) # aleppo
    line = _convertTheWordModuleTags( myName, BBB, C, V, line )
    line = removeAndCount( ' ?<CLX>', line, '‘CLX’ tags' ) # aleppo has these after {ר} (undocumented what they mean)
    if line.endswith( '<CI><PI2>' ): line = line[:-5] # remove <PI2> from Tanakh1917
    #if '\xa0' in line: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, myName, BBB, C, V, repr(originalLine) ); assert False, "We want to stop here"
    line = line.replace( '\xa0', ' ' ) # NBSpace? Not sure what this is (in aleppo and arm1967 and others?)
    if line.endswith( ' <CM>\t' ): line = line.replace( ' <CM>\t', '<CM>' ) # asv
    if '<RX' in line or '<AX' in line: line = THEWORD_XREFS_RE.sub( _convertTheWordXrefs, line ) # e.g., <RX 43.3.16> in dutsv, fpr1933
    #line = line.replace( '<BOOK THE FIRST> ', '' ) # ebr
    line = removeAndCount( '(?<!<) /a>', line, 'broken links' ) # jfa-rc(pt)
    line = line.replace( '?>> A', '? A' ).replace( 'viu>.', 'viu.' ) # romorthodox
    line = line.replace( '<CM> <CM> <TS>', '<TS>' ).replace( '<CM> <CM>', '<CM>' ) # web

    line = re.sub( r'<a href=(["\']?)([^"\'>]+)\1[^>]*>(.+?)</a>', r'\\jmp \3|link-href="\2"\\jmp*', line ) # slt.ont has these html links


    # Adjust paragraph formatting at the beginning of lines
    # Don't need to include a \p before a \q1 or whatever
    if line.startswith( '<PF0>' ):
        line = line.replace( '<PF0>', '\\q1 ', 1 )
        myGlobals['haveParagraph'] = False
    elif line.startswith( '<PF1><PI1>' ):
        line = line.replace( '<PF1><PI1>', '\\q1 ', 1 )
        myGlobals['haveParagraph'] = False
    elif line.startswith( '<PF1>' ):
        line = line.replace( '<PF1>', '\\q1 ', 1 )
        myGlobals['haveParagraph'] = False
    elif line.startswith( '<PI>' ):
        line = line.replace( '<PI>', '\\q1 ', 1 )
        myGlobals['haveParagraph'] = False
    elif line.startswith( '<PI1>' ):
        line = line.replace( '<PI1>', '\\q1 ', 1 )
        myGlobals['haveParagraph'] = False
    elif line.startswith( '<PI2>' ):
        line = line.replace( '<PI2>', '\\q2 ', 1 )
        myGlobals['haveParagraph'] = False
    elif line.startswith( '<PI3>' ):
        line = line.replace( '<PI3>', '\\q3 ', 1 )
        myGlobals['haveParagraph'] = False
    elif re.match( '<PI[4-7]>', line ):
        line = f'\\q4 {line[5:]}'
        myGlobals['haveParagraph'] = False
    elif line.startswith( '<CI>' ):
        myGlobals['haveParagraph'] = False
        if line.startswith( '<CI><PI2>' ):
            line = line.replace( '<CI><PI2>', '<CI><PI2>\\NL*', 1 ) # This will cause the first q to be followed by a v
    elif line.startswith( '<CL>' ):
        myGlobals['haveParagraph'] = False

    # Handle some special cases
    line = line.replace('<TS3><i>(','\\NL*\\r (').replace(')</i>',')') # The TS3 ending will be covered below

    # Adjust line formatting
    if line.startswith( ('\\NL*\\d ','\\NL*\\ms1 ') ): myGlobals['haveParagraph'] = False # Don't need a paragraph marker before these headings
    if C==1 and V==1 and (match := THEWORD_FIRST_HEADINGS_RE.match( line )): # These are right at the beginning of the book
        firstHeadings = match.group()
        # Titles have a <TS1> (so if a module never uses that, e.g., LEB, its <TS2> and <TS3> are section headings), and <TS> is a section heading
        #   (but e-Sword doesn't have different kinds of headings)
        if '<TS1>' in firstHeadings or myGlobals.get( 'hasTS' if '<TS>' in firstHeadings else 'hasTS1' ):
            firstHeadings = re.sub( r'<TS([123]?)>', lambda match: f"\\NL*\\mt{match.group(1) or '1'} ", firstHeadings )
            line = firstHeadings + line[match.end():]
    # We'll assume that the others are section headings
    if line.startswith( '<TS' ): myGlobals['haveParagraph'] = False # Don't need a paragraph marker before a section heading
    line = re.sub( r'<TS([123]?)>', lambda match: f"\\NL*\\s{match.group(1) or '1'} ", line ) # Start marker
    line = re.sub( r'<Ts[123]?>', r'\\NL*', line ) # and then a newline at the end
    # Some (poor) modules end even the numbered TS fields with just <Ts>!!!

    # Convert Strong's numbers, morphology, and lemmas (before the character formatting so that the words are still separate)
    if '<W' in line or '<w' in line or '<l=' in line:
        line = convertTheWordWordTags( line ).lstrip()

    # Adjust character formatting with USFM equivalents
    line = line.replace('<FI>','\\add ').replace('<Fi>','\\add*')
    line = line.replace('<FO>','\\qt ').replace('<Fo>','\\qt*')
    line = line.replace('<CI><FR><PF1><PI1>','\\NL*\\q1 \\wj ') # in 20cNT
    line = line.replace('<CI><FR><PF1>','\\NL*\\p \\wj ') # in 20cNT
    line = line.replace('<FR>','\\wj ').replace('<Fr>','\\wj*')
    line = line.replace('<FU>','\\ul ').replace('<Fu>','\\ul*') # Not USFM
    line = line.replace('<RF>\\fq ','\\f + \\fq ').replace('<RF>','\\f + \\ft ').replace('<Rf>','\\f*')
    line = line.replace('<RX>','\\x ').replace('<Rx>','\\x*')

    #Now the more complex ones that need regexs
    #line = line.replace('<RF q=*>','\\f * \\ft ').replace('<Rf>','\\f*')
    #if '<RF' in line:
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "line1", repr(originalLine), '\n', repr(line) )
    line = re.sub( '<RF q=["\']?([^"\'\\s>]{1,3})["\']?>', r'\\f \1 \\ft ', line )
    line = re.sub( '<RF q=["\']?([^"\'>]*)["\']?>', r'\\f + \\ft \1 ', line ) # Longer ones are really text
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "line2", repr(originalLine), '\n', repr(line) )

    # Simple HTML tags (with no semantic info)
    line = line.replace('<b>','\\bd ').replace('</b>','\\bd*')
    line = line.replace('<i>','\\it ').replace('</i>','\\it*')
    line = line.replace('<em>','\\em ').replace('</em>','\\em*')
    line = line.replace('<u>','\\ul ').replace('</u>','\\ul*') # Not USFM
    line = line.replace( ' <BR> ', '\\NL*\\m ' ).replace( '<BR> ', '\\NL*\\m ' ).replace( '<BR>', '\\NL*\\m ' )
    line = re.sub( r' ?<br ?/?> ?', '\\\\NL*\\\\m ', line )
    line = line.replace('<sup>','\\sup ').replace('</sup>','\\sup*')
    line = re.sub('<font size=-1>(.+?)</font>', r'\\sc \1\\sc*', line ) # This causes nested markers in aleppo
    line = re.sub('<font size=\\+1>(.+?)</font>', r'\\em \1\\em*', line )
    if BBB in theWordNTBooks: # Red text in the New Testament is the words of Jesus
        line = re.sub( '<font color=["\']?(?:red|#?ff0000)["\']?>(.+?)</font>', r'\\wj \1\\wj*', line, flags=re.IGNORECASE )
    countNotKept( 'text colours', line.count( '<font color=' ) )
    line = re.sub( '<font color=(.+?)>(.+?)</font>', r'\2', line )
    line = re.sub( '<font color=(.+?)>', '', line ).replace( '</font>','' ) # asv has <font color="850000"> with the closing on the next line
    line = re.sub( '<HEB>(.+?)<heb>', r'\\qac \1\\qac*', line ) # acrostic letter in asv
    line = re.sub( '<HEB>(.+?)<Heb>', r'\\nd \1\\nd*', line ) # divine name in rnkjv

    # Handle the paragraph at the end of the previous line
    if myGlobals['haveParagraph']: # from the end of the previous line
        bookObject.addLine( 'm' if myGlobals['haveParagraph']=='CL' else 'p', '' ) # <CL> is just a new line
        myGlobals['haveParagraph'] = False

    # Adjust paragraph formatting at the end of lines
    line = line.replace( '<CM><CM>', '\\NL*\\b<CM>' ) # 20cNT
    assert not myGlobals['haveParagraph']
    if line.endswith( '<CM>' ): # Means start a new paragraph after this line
        line = line[:-4] # Remove the marker
        myGlobals['haveParagraph'] = 'CM'
    elif line.endswith( '<CI>' ): # Means start a new paragraph (without a space before it) after this line
        line = line[:-4] # Remove the marker
        myGlobals['haveParagraph'] = 'CI'
    elif line.endswith( '<CL>' ): # Means start on a new line
        line = line[:-4] # Remove the marker
        myGlobals['haveParagraph'] = 'CL'

    # Paragraph markers (not at the end of the line)
    #line = re.sub('<CI><PI(\\d)>',r'\\NL*\\q\1 ',line).replace('<Ci>','')
    #line = re.sub('<CI><PF(\\d)>',r'\\NL*\\q\1 ',line)
    line = line.replace( '<CI><PF0>','\\NL*\\p ' )
    line = line.replace( '<CI><PF1><PI1>','\\NL*\\q1 ' )
    line = line.replace( '<CI><PF1>','\\NL*\\p ' )
    line = line.replace( '<CI><PF2><PI2>', '\\NL*\\q2 ' )
    line = line.replace( '<CI><PF3><PI3>', '\\NL*\\q3 ' )
    line = line.replace( '<CI><PI>','\\NL*\\q1 ' )
    line = line.replace( '<CI><PI0>','\\NL*\\p ' )
    line = line.replace( '<CI><PI1>','\\NL*\\q1 ' )
    line = line.replace( '<CI><PI2>','\\NL*\\q2 ' ).replace('<Ci>','')
    line = line.replace( '<CI><PI3>','\\NL*\\q3 ' )
    line = line.replace( '<CI><PI4>','\\NL*\\q4 ' )
    #line = line.replace( '<CI><PI5>','\\NL*\\q4 ' )
    line = line.replace( '<CL><PI2>','\\NL*\\q2 ' )
    line = line.replace( '<CL>','\\NL*\\m ' )
    line = line.replace( '<CM><PI>','\\NL*\\q1 ' )
    line = line.replace( '<CM><PI5>','\\NL*\\q4 ' )
    line = line.replace( '<CM><PI6>','\\NL*\\q4 ' )
    line = line.replace( '<CM><PF1><PI1>', '\\NL*\\q1 ' )
    line = line.replace( '<CM><PF2><PI2>', '\\NL*\\q2 ' )
    line = line.replace( '<CM><PF3><PI3>', '\\NL*\\q3 ' )
    #line = line.replace( '<CM><PF4><PI4>', '\\NL*\\q4 ' )
    line = line.replace( '<CM><PF0>', '\\NL*\\m ' )
    line = re.sub( '(?:<C[MLI]>)?(?<!<PF[0-9]>)<PI([1-7]?)>', lambda match: f'\\NL*\\q{min(4,int(match.group(1) or 1))} ', line ) # Other indents
    line = line.replace( '<CM>', '\\NL*\\p ' )
    line = line.replace( '<PF0>','\\NL*\\p ')
    line = line.replace( '<PF1><PI1>','\\NL*\\q1 ' )
    line = line.replace( '<PI2>', '\\NL*\\q2 ' )
    line = re.sub( r'<PF([0-7])>(?:<PI([0-7])>)?', lambda match: f'\\NL*\\q{min(4,int(match.group(2)) if match.group(2) else int(match.group(1))+1) or 1} ', line ) # Other first-line indents, e.g., <PF1> after <PF0> for poetry
    line = line.replace( '<CI>', '\\NL*\\m ' )

    countNotKept( 'subscripts', line.count( '<sub>' ) )
    line = line.replace( '<sub>','').replace('</sub>','')

    if myName == 'ebr': line = line.replace( '<', '\\em ' ).replace( '>', '\\em*' )

    # Check what's left at the end
    if ('<' in line or '>' in line) and myName not in ('ckjv-sc','ckjv-tc',):
        # NOTE: some modules can use these as speech marks so they might be part of the text!
        if '<W' in originalLine: # Interlinear modules use other tags too (e.g., <wt>, <VN>) which we don't yet handle
            line = removeAndCountTags( line )
        else:
            logging.error( f"{myName} original line: {repr(originalLine)}" )
            logging.error( f"theWordBible.load: Doesn't handle {BBB} {C}:{V} formatted line yet: {repr(line)}" )
            if 1: # Unhandled stuff -- not done properly yet……
                line = removeAndCountTags( line ) # Remove all remaining sets of angle brackets
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"


    if '&' in line:
        if DOUBLE_ESCAPED_RE.search( line ): # e.g., &amp;amp; in the LEB
            logging.warning( f"{myName} {BBB} {C}:{V} has characters that were escaped twice, e.g., &amp;amp; instead of &amp;" )
            while DOUBLE_ESCAPED_RE.search( line ): line = DOUBLE_ESCAPED_RE.sub( '&', line )
        line = html.unescape( line ) # e.g., &lt; &gt; &amp;
    if line.count( '\\' ) > 2: line = nestCharacterMarkers( line )
    line = line.replace( '\\NL*\\NL*', '\\NL*' ) # Don't need double-ups
    if line.startswith( '\\NL*' ): line = line[4:] # Don't need nl at start of line
    if line.endswith( '\\p \\NL*'): line = line[:-5] # Don't need nl and then space at end of line
    if line.endswith( '\\q1 \\NL*'): line = line[:-5] # Don't need nl and then space at end of line
    if line.endswith( '\\q2 \\NL*'): line = line[:-5] # Don't need nl and then space at end of line
    if line.endswith( '\\q3 \\NL*'): line = line[:-5] # Don't need nl and then space at end of line
    if line.endswith( '\\q4 \\NL*'): line = line[:-5] # Don't need nl and then space at end of line
    if line.endswith( '\\NL*' ): line = line[:-4] # Don't need nl at end of line
    if '\\NL*' in line or line.startswith( '\\' ): # We need to break the original line into different USFM markers
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nMessing with segments: {BBB} {C}:{V} {line!r}" )
        segments = line.split( '\\NL*' )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " segments (split by backslash):", segments )
        leftovers = ''
        afterHeading = False # Text after a heading needs a new paragraph
        for segment in segments:
            if segment and segment[0] == '\\':
                bits = segment.split( None, 1 )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " bits", bits )
                marker = bits[0][1:]
                if marker == 'v' and len(bits) == 2: # An additional verse number
                    addChapterOne()
                    if leftovers: bookObject.addLine( 'v~' if writtenV else 'v', leftovers if writtenV else f'{vText} {leftovers}' ); leftovers = ''
                    bookObject.addLine( 'v', ' '.join( bits[1].split( None, 1 ) ) )
                    writtenV = True
                elif len(bits) == 1:
                    #if bits[0] in ('\\p','\\b'):
                    if usfm_markers_py.is_newline_marker( marker ):
                        addChapterOne()
                        bookObject.addLine( marker, '' )
                        afterHeading = False
                    else:
                        logging.error( f"It seems that we had a blank {bits[0]!r} field in {originalLine!r}" )
                        #assert False, "We want to stop here"
                else:
                    assert len(bits) == 2
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{BBB} {C}:{V} {originalLine!r}" )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "line", repr(line) )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "seg", repr(segment) )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "segments:", segments )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bits", bits )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "marker", marker )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "leftovers", repr(leftovers) )
                        assert marker in ('mt1','mt2','mt3', 's1','s2','s3', 'q1','q2','q3', 'r')
                    if usfm_markers_py.is_newline_marker( marker ):
                        if marker[0] in 'ds': addChapterOne() # Psalm titles and section headings belong inside the chapter
                        if writtenV or marker in THEWORD_HEADING_MARKERS or marker.startswith( 'mt' ):
                            bookObject.addLine( marker, bits[1] )
                        else: # The verse starts with a new paragraph (or poetry line)
                            addChapterOne()
                            bookObject.addLine( marker, '' )
                            bookObject.addLine( 'v', f'{vText} {bits[1]}' )
                            writtenV = True
                        afterHeading = marker in THEWORD_HEADING_MARKERS
                        continue
                    elif not writtenV:
                        addChapterOne()
                        if afterHeading: bookObject.addLine( 'p', '' ); afterHeading = False
                        bookObject.addLine( 'v', f'{vText} {segment}' )
                        writtenV = True
                    else: # This starts with a character marker, e.g., \\wj
                        if afterHeading: bookObject.addLine( 'p', '' ); afterHeading = False
                        bookObject.addLine( 'v~', segment )
            else: # What is segment is blank (\\NL* at end of line)???
                addChapterOne()
                if afterHeading and (leftovers+segment).strip(): bookObject.addLine( 'p', '' ); afterHeading = False
                if not writtenV:
                    bookObject.addLine( 'v', f'{vText} {leftovers+segment}' )
                    writtenV = True
                elif (leftovers+segment).strip(): # Don't add blank text
                    bookObject.addLine( 'v~', leftovers+segment )
                leftovers = ''
                #if myGlobals['haveParagraph']:
                    #bookObject.addLine( 'p', '' )
                    #myGlobals['haveParagraph'] = False
        if leftovers: logging.critical( f"Had leftovers {repr(leftovers)}" )
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert not leftovers
        #assert False, "We want to stop here"
    else: # no newlines in the middle
        addChapterOne()
        bookObject.addLine( 'v', f'{vText} {line}' )
        #if myGlobals['haveParagraph']:
            #bookObject.addLine( 'p', '' )
            #myGlobals['haveParagraph'] = False
# end of theWordBible.handleRTFLine




class theWordBible( Bible ):
    """
    Class for reading, validating, and converting theWordBible files.
    """
    def __init__( self, sourceFolder, givenFilename, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'theWord Bible object'
        self.objectTypeString = 'theWord'

        # Now we can set our object variables
        self.sourceFolder, self.sourceFilename, self.encoding = sourceFolder, givenFilename, encoding
        self.sourceFilepath =  os.path.join( self.sourceFolder, self.sourceFilename )

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( f"theWordBible: File {self.sourceFilepath!r} is unreadable" )

        filenameBits = os.path.splitext( self.sourceFilename )
        self.name = filenameBits[0]
        self.fileExtension = filenameBits[1]

        if self.fileExtension.upper().endswith('X'):
            logging.warning( f"theWordBible: File {self.sourceFilepath!r} is encrypted" )
    # end of theWordBible.__init__


    def load( self ) -> None:
        """
        Load a single source file and load book elements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )

        global BOS
        if BOS is None: BOS = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )

        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['theWord'] = {}

        fileExtensionUpper = self.fileExtension.upper()
        assert fileExtensionUpper in filenameEndingsToAccept
        if fileExtensionUpper.endswith('X'):
            logging.error( f"theWordBible: File {self.sourceFilepath!r} is encrypted" )
            return

        if fileExtensionUpper in ('.ONT','.ONTX',):
            testament, BBB = 'BOTH', 'GEN'
            booksExpected, textLineCountExpected = theWordBookCount, theWordTotalLines
        elif fileExtensionUpper in ('.OT','.OTX',):
            testament, BBB = 'OT', 'GEN'
            booksExpected, textLineCountExpected = theWordOTBookCount, theWordOTTotalLines
        elif fileExtensionUpper in ('.NT','.NTX',):
            testament, BBB = 'NT', 'MAT'
            booksExpected, textLineCountExpected = theWordNTBookCount, theWordNTTotalLines

        firstBBB = BBB
        # theWord modules are UTF-8 (usually with a BOM) or else Windows ANSI
        with open( self.sourceFilepath, 'rb' ) as myBinaryFile: fileBytes = myBinaryFile.read()
        encodings = ['utf-8', 'cp1252']
        if self.encoding and self.encoding.lower() not in ('utf-8','utf8'): encodings.insert( 0, self.encoding ) # Try any given encoding first
        for encoding in encodings:
            try: fileText = fileBytes.decode( encoding ); break
            except (UnicodeDecodeError, LookupError): logging.info( f"theWordBible.load: {self.sourceFilename} isn't {encoding}" )
        else:
            encoding = 'utf-8'
            logging.error( f"theWordBible.load: {self.sourceFilename} has encoding errors" )
            fileText = fileBytes.decode( encoding, errors='replace' )
        for encoding in (encoding,): # Just once now (with the encoding that worked)
            # Create the first book
            BBB = firstBBB
            thisBook = BibleBook( self, BBB )
            thisBook.objectNameString = 'theWord Bible Book object'
            thisBook.objectTypeString = 'theWord'
            consecutiveBlankLineCount, hadText = 0, False
            verseList = BOS.getNumVersesList( BBB )
            numC, numV = len(verseList), verseList[0]
            C = V = 1
            lineCount, bookCount = 0, 0
            ourGlobals = { 'hasTS1':'<TS1>' in fileText }
            continued = ourGlobals['haveParagraph'] = False
            try:
                with io.StringIO( fileText, newline=None ) as myFile: # Universal newlines like a text file
                    for sourceLine in myFile:
                        originalLine = sourceLine
                        lineCount += 1
                        if lineCount==1 and originalLine and originalLine[0]==BibleOrgSysGlobals.BOM:
                            logging.info( "      theWordBible.load: Detected Unicode Byte Order Marker (BOM)" )
                            originalLine = originalLine.lstrip( BibleOrgSysGlobals.BOM ) # Remove the Unicode Byte Order Marker (BOM) -- some modules have two
                        if originalLine and originalLine[-1]=='\n': originalLine=originalLine[:-1] # Removing trailing newline character
                        line = originalLine
                        #lastLine = line

                        if lineCount <= textLineCountExpected: # assume it's verse text
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, lineCount, BBB, C, V, 'tW file line is "' + line + '"' )
                            if line:
                                hadText = True
                                consecutiveBlankLineCount = 0
                            else:
                                if consecutiveBlankLineCount < 5:
                                    logging.warning( f"theWordBible.load: Found blank verse line at {lineCount} {BBB} {C}:{V}" )
                                elif consecutiveBlankLineCount == 5:
                                    logging.warning( f'theWordBible.load: Additional {BBB} "Found blank verse line" messages suppressed…' )
                                consecutiveBlankLineCount += 1

                            handleRTFLine( self.name, BBB, C, V, line, thisBook, ourGlobals )
                            V += 1
                            if V > numV:
                                C += 1
                                if C > numC: # Save this book now
                                    if hadText:
                                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                                            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Saving", BBB, bookCount+1 )
                                        self.stashBook( thisBook )
                                    else: logging.warning( f"theWordBible.load: Didn't save {BBB} because it was blank" )

                                    bookCount += 1
                                    if bookCount >= booksExpected: continue # Go on to read the module information lines
                                    BBB = BOS.getNextBookCode( BBB )
                                    # Create the next book
                                    thisBook = BibleBook( self, BBB )
                                    thisBook.objectNameString = 'theWord Bible Book object'
                                    thisBook.objectTypeString = 'theWord'

                                    verseList = BOS.getNumVersesList( BBB )
                                    numC, numV = len(verseList), verseList[0]
                                    C = V = 1
                                    # Don't append c 1 yet, because there might be a book heading to precede it
                                    consecutiveBlankLineCount, hadText = 0, False
                                else: # next chapter only
                                    #thisBook.addLine( 'c', str(C) )
                                    numV = verseList[C-1]
                                    V = 1
                                #thisBook.addLine( 'cc', str(C) ) # All chapter numbers except the first

                            #if ourGlobals['haveParagraph']:
                                #thisBook.addLine( 'p', '' )
                                #ourGlobals['haveParagraph'] = False

                        else: # Should be module info at end of file (after all of the verse lines)
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, lineCount, 'tW file line is "' + line + '"' )
                            if not line: continue # Just discard additional blank lines
                            if line[0] == '#': continue # Just discard comment lines
                            if not continued:
                                if '=' not in line:
                                    logging.warning( f"Missing equals sign from info line (ignored): {lineCount} {line!r}" )
                                else: # Seems like a field=something type line
                                    bits = line.split( '=', 1 )
                                    assert len(bits) == 2
                                    fieldName = bits[0]
                                    fieldContents = bits[1]
                                    if line.endswith( '\\' ): continued = True
                                    else: self.suppliedMetadata['theWord'][fieldName] = fieldContents
                            else: # continued
                                fieldContents += line
                                if not line.endswith( '\\' ):
                                    self.suppliedMetadata['theWord'][fieldName] = fieldContents
                                    continued = False
                        #if lineCount > 3:
                            #self.stashBook( thisBook )
                            #break

                if lineCount < textLineCountExpected:
                    logging.error( f"theWord Bible module file seems too short: {self.sourceFilename}" )
                self.encoding = encoding
                break # Get out of decoding loop because we were successful
            except UnicodeDecodeError:
                logging.critical( f"theWord Bible module file fails with encoding: {self.sourceFilename} {self.encoding}" )

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.suppliedMetadata['theWord'] ); assert False, "We want to stop here"
        #if 'description' in self.suppliedMetadata['theWord'] and len(self.suppliedMetadata['theWord']['description'])<40: self.name = self.suppliedMetadata['theWord']['description']
        #if 'short.title' in self.suppliedMetadata['theWord']: self.shortName = self.suppliedMetadata['theWord']['short.title']

        self.applySuppliedMetadata( 'theWord' ) # Copy some to self.settingsDict
        self.doPostLoadProcessing()
    # end of theWordBible.load
# end of theWordBible class



THEWORD_HEADING_FORMATS = { # USFM marker: (start tags, end tags)
    'mt1':('<TS1>','<Ts>'), 'mte1':('<TS1>','<Ts>'), 'mt2':('<TS2>','<Ts>'), 'mte2':('<TS2>','<Ts>'),
    'mt3':('<TS3>','<Ts>'), 'mt4':('<TS3>','<Ts>'),
    'ms1':('<TS2>','<Ts>'), 'ms2':('<TS3>','<Ts>'), 'ms3':('<TS3>','<Ts>'), 'ms4':('<TS3>','<Ts>'), 'mr':('<TS3>','<Ts>'),
    's1':('<TS1>','<Ts>'), 's2':('<TS2>','<Ts>'), 's3':('<TS3>','<Ts>'), 's4':('<TS3>','<Ts>'), 'sr':('<TS3>','<Ts>'), 'd':('<TS3>','<Ts>'),
    'sd1':('<TS3>','<Ts>'), 'sd2':('<TS3>','<Ts>'), 'sd3':('<TS3>','<Ts>'), 'sd4':('<TS3>','<Ts>'),
    'qa':('<TS3><i>','</i><Ts>'), 'r':('<TS3><i>','</i><Ts>'),
    }
THEWORD_PARAGRAPH_FORMATS = { # USFM marker: (break tag, indent tag)
    'p':('<CM>',''), 'b':('<CM>',''), 'pmo':('<CM>',''), 'po':('<CM>',''), 'lh':('<CM>',''), 'lf':('<CM>',''),
    'm':('<CL>',''), 'nb':('',''),
    'pi1':('<CM>','<PI>'), 'pi2':('<CM>','<PI2>'), 'pi3':('<CM>','<PI3>'),
    'pmc':('<CM>','<PI3>'), 'pc':('<CM>','<PI5>'), 'pr':('<CM>','<PI6>'), 'pmr':('<CM>','<PI6>'), 'cls':('<CM>','<PI6>'),
    'mi1':('<CM>','<PI7>'), 'mi2':('<CM>','<PI7>'), 'mi3':('<CM>','<PI7>'), 'lit':('<CM>','<PI6>'), 'pm':('<CM>','<PI7>'),
    'q1':('<CI>','<PI>'), 'qm1':('<CI>','<PI>'), 'q2':('<CI>','<PI2>'), 'qm2':('<CI>','<PI2>'),
    'q3':('<CI>','<PI3>'), 'qm3':('<CI>','<PI3>'), 'q4':('<CI>','<PI4>'),
    'qr':('<CI>','<PI6>'), 'qc':('<CI>','<PI5>'), 'qd':('<CI>','<PI>'),
    'li1':('<CI>','<PI>• '), 'li2':('<CI>','<PI2>• '), 'li3':('<CI>','<PI3>• '), 'li4':('<CI>','<PI4>• '),
    'lim1':('<CI>','<PI>• '), 'lim2':('<CI>','<PI2>• '),
    'ph1':('<CI>','<PI>'), 'ph2':('<CI>','<PI2>'), 'ph3':('<CI>','<PI3>'),
    'tr':('<CL>',''),
    }
THEWORD_IGNORED_VERSE_MARKERS = ('c','c#','cl','cp','ca','rem','v=','vp#','headers','chapters',)

def _appendTheWordBreak( line:str, breakTag:str ) -> str:
    """
    Append the break tag (<CM> new paragraph, <CL> new line, or <CI> new indented line) to the line,
        without doubling up breaks (a new paragraph is stronger than a new line).
    """
    line = line.rstrip()
    if line.endswith( '<Ts>' ) and breakTag != '<CI>': return line # The heading already ends the paragraph
    for existingTag in ('<CM>','<CL>','<CI>'):
        if line.endswith( existingTag ):
            if existingTag == '<CM>' or breakTag != '<CM>': return line # Already have a break
            line = line[:-len(existingTag)].rstrip() # The new paragraph replaces the line break
            break
    return line + breakTag
# end of _appendTheWordBreak

def theWordComposeVerseLine( BBB:BookCode, C:str, V:str, verseData, ourGlobals ) -> str:
    """
    Composes a single line representing a verse.

    Parameters are the Scripture reference (for error messages),
        the verseData (a list of InternalBibleEntries: pseudo-USFM markers and their contents),
        and a ourGlobals dictionary for holding persistent variables (between calls):
            'line' is any text (e.g., book headings) to go before this verse;
            'lastLine' is the previous verse line (still unwritten) or None,
                so that paragraph markers can be appended to it;
            'unhandledMarkers' is a set;
            'bookNameMap' (optional) is used for cross-references.

    This function handles the paragraph/new-line markers;
        theWordAdjustLine (above) is called to handle internal/character markers.

    Returns the composed line.
    """
    composedLine = ourGlobals['line'] # We might already have some book headings to precede the text for this verse
    ourGlobals['line'] = '' # We've used them so we don't need them any more

    def addBreak( breakTag:str ) -> None:
        """
        Add a paragraph or line break before what comes next.

        At the start of the verse, it goes at the end of the previous line.
        """
        nonlocal composedLine
        if not breakTag: return
        if not composedLine.strip():
            if ourGlobals['lastLine'] is not None: # i.e., don't do it for the very first line of a book
                ourGlobals['lastLine'] = _appendTheWordBreak( ourGlobals['lastLine'], breakTag )
        elif composedLine.endswith( '<Ts>' ) and breakTag != '<CI>': pass # The heading already ends the paragraph
        else: composedLine = _appendTheWordBreak( composedLine, breakTag )

    def addText( newText:str ) -> None:
        """ Append the text, making sure that it doesn't run into the previous text. """
        nonlocal composedLine
        if newText and composedLine and not composedLine[-1].isspace() and composedLine[-1] != '>' and not newText[0].isspace():
            composedLine += ' '
        composedLine += newText

    vCount = 0
    for verseDataEntry in verseData:
        marker, text = verseDataEntry.getMarker(), verseDataEntry.getFullText()
        text, _ = removeMilestonesAndAttributes( text )
        if '\\t' in text: text = USFM_TABLE_CELL_RE.sub( ' ', text ).lstrip() # There are no tables (and cells can also be in v~ lines if a verse starts inside a table row)
        if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker in THEWORD_IGNORED_VERSE_MARKERS: continue

        if marker == 'v': # handle verse bridges and versification differences here
            vCount += 1
            if vCount == 1: # Handle verse bridges
                if text != str(V):
                    composedLine += f' <sup>({text})</sup> ' # Put the verse numbers into the text in parenthesis
            else: # We have an additional verse number
                composedLine += f' <sup>({text})</sup> ' # Put the additional verse number into the text in parenthesis
            continue

        if marker in theWordIgnoredIntroMarkers and marker != 'iex': # Intro/explanatory text can be inside a chapter
            logging.error( f"theWordComposeVerseLine: Found unexpected {marker} introduction marker at {BBB} {C}:{V} {text!r}" )

        if marker in THEWORD_HEADING_FORMATS:
            if text:
                if marker in ('s1','ms1','ms2','ms3','ms4'): addBreak( '<CM>' )
                if marker=='r' and text[0]!='(' and text[-1]!=')': text = f'({text})' # Put parenthesis around this if not already there
                startTags, endTags = THEWORD_HEADING_FORMATS[marker]
                composedLine += f'{startTags}{theWordAdjustLine(BBB,C,V,text,ourGlobals).strip()}{endTags}'
        elif marker in THEWORD_PARAGRAPH_FORMATS:
            breakTag, indentTag = THEWORD_PARAGRAPH_FORMATS[marker]
            addBreak( breakTag )
            composedLine += indentTag
            if text: composedLine += theWordAdjustLine( BBB,C,V, text, ourGlobals )
        elif marker in ('v~','p~',):
            addText( theWordAdjustLine( BBB,C,V, text, ourGlobals ) )
        elif marker in ('cd','sp',):
            if text: composedLine += f'<i>{theWordAdjustLine(BBB,C,V,text,ourGlobals)}</i>'
        elif marker == 'iex':
            addBreak( '<CM>' )
            if text: composedLine += f'<i>{theWordAdjustLine(BBB,C,V,text,ourGlobals).strip()}</i>'
        else: # Keep the text of anything else (so it's not lost)
            ourGlobals['unhandledMarkers'].add( marker )
            if usfm_markers_py.is_newline_marker( marker ): addBreak( '<CM>' )
            if text: addText( theWordAdjustLine( BBB,C,V, text, ourGlobals ) )

    # Final clean-up
    composedLine = composedLine.replace( '<CM><CI>', '<CM>' ) # paragraph mark not needed when following a title close marker
    composedLine = re.sub( r'  +', ' ', composedLine ).strip() # remove double spaces
    return composedLine
# end of theWordComposeVerseLine



VERSE_BRIDGE_RE = re.compile( r'(\d+)[a-z]?\s*[-–—,]\s*(\d+)[a-z]?' )

def composeTheWordBook( BibleObject, BBB:BookCode, BOS, ourGlobals ) -> list[tuple[int,int,str]]:
    """
    Compose the theWord (or MySword) lines for one book: a (C, V, line) tuple for every verse
        in the KJV versification (from BOS), with empty lines where there's no text.

    Verse bridges, e.g., 3-4, go in the first verse (with the verse numbers in parenthesis)
        and the other verses in the bridge are left empty.
    If the Bible has a declared versification, the BOS versification mappings put each verse
        into its KJV slot (see ExportVersificationMapper), and any verse without a slot
        is appended to the previous verse.
    Otherwise, text that doesn't fit the KJV versification is kept by appending extra verses
        (with the verse numbers in parenthesis) to the last verse of the chapter,
        and extra chapters (with numbers like 4:1) to the last verse of the book.

    ourGlobals is a dictionary of persistent variables (see theWordComposeVerseLine),
        and 'missingVerseCount' and 'extraVerseCount' are added up in it,
        and the 'versificationMapper' is kept there.
    """
    from BibleOrgSys.Internals.ExportVersificationMapper import ExportVersificationMapper, splitTrailingHeadings
    bkData = BibleObject.books[BBB] if BBB in BibleObject.books else None
    verseList = BOS.getNumVersesList( BBB )
    numC = len(verseList)

    if 'versificationMapper' not in ourGlobals:
        ourGlobals['versificationMapper'] = ExportVersificationMapper( BibleObject, 'KJV', 'composeTheWordBook' )
    versificationMapper = ourGlobals['versificationMapper']
    getVerseData = versificationMapper.getBookVerseDataFunction( BBB, verseList, includeChapterHeadings=True )
    isRemapped = BBB in versificationMapper.remappedBooks # Then bridges and extra verses are already handled

    resettheWordMargins( ourGlobals )
    ourGlobals['line'] = theWordHandleIntroduction( BBB, bkData, ourGlobals ) if bkData else '' # Book headings (stuff before chapter 1)
    bookLines, bookMissingVerses = [], []
    heldHeadings = [] # Headings that belong to the next verse
    lastTextIndex = None # Paragraph indicators get appended to the last line with text

    nativeVerses:dict[int,list[tuple[int,str]]] = {} # C -> list of (first verse number, verse label, e.g., '3-4')
    if bkData is not None and not isRemapped:
        for thisC,thisV in bkData._CVIndex:
            if thisC.isdigit() and (match := re.match( r'\d+', thisV )) and int(match.group()) > 0:
                nativeVerses.setdefault( int(thisC), [] ).append( (int(match.group()), thisV) )
    extraChapters = sorted( thisC for thisC in nativeVerses if thisC > numC )

    def getExtraVerses( extraC:int, afterV:int ) -> list:
        """
        Return the entries for all verses after the given one in the chapter,
            with the chapter number added to the verse numbers if the KJV doesn't have that chapter.
        """
        entries = []
        for firstV,label in sorted( nativeVerses.get( extraC, [] ), key=lambda item: item[0] ):
            if firstV <= afterV: continue
            ourGlobals['extraVerseCount'] = ourGlobals.get( 'extraVerseCount', 0 ) + 1
            for entry in getVerseData( extraC, label ) or []:
                if extraC > numC and entry.getMarker() == 'v':
                    number = f'{extraC}:{(entry.getCleanText() or label).strip()}'
                    entry = InternalBibleEntry( 'v', 'v', number, number, None, number )
                entries.append( entry )
        return entries
    # end of composeTheWordBook.getExtraVerses

    for C in range( 1, numC+1 ):
        numV = verseList[C-1]
        coveredUpTo = 0 # For verse bridges
        for V in range( 1, numV+1 ):
            composedLine = ''
            isLastSlot = C==numC and V==numV
            if bkData is not None and (V > coveredUpTo or V==numV):
                verseData = getVerseData( C, V ) if V > coveredUpTo else []
                if verseData is None: bookMissingVerses.append( f'{C}:{V}' )
                verseData = list( verseData or [] )
                if not isRemapped: # Bridges and extra verses (from a different versification) are already handled if remapped
                    for entry in verseData: # See if it's a verse bridge, e.g., 3-4
                        if entry.getMarker() == 'v':
                            match = VERSE_BRIDGE_RE.fullmatch( entry.getCleanText() or '' )
                            if match: coveredUpTo = max( coveredUpTo, int(match.group(2)) )
                            break
                    if V == numV: # Append any extra verses (for a different versification)
                        verseData.extend( getExtraVerses( C, max( V, coveredUpTo ) ) )
                    if isLastSlot: # Append any extra chapters, e.g., Joel 4 or Psalm 151
                        for extraC in extraChapters: verseData.extend( getExtraVerses( extraC, 0 ) )
                if verseData:
                    verseData, heldHeadings = splitTrailingHeadings( heldHeadings + list( verseData ) )
                    ourGlobals['lastLine'] = bookLines[lastTextIndex][2] if lastTextIndex is not None else None
                    composedLine = theWordComposeVerseLine( BBB, C, V, verseData, ourGlobals )
                    if lastTextIndex is not None: # It might have had a paragraph indicator appended
                        bookLines[lastTextIndex] = (*bookLines[lastTextIndex][:2], ourGlobals['lastLine'])
            assert '\n' not in composedLine # This would mess everything up
            bookLines.append( (C, V, composedLine) )
            if composedLine: lastTextIndex = len(bookLines) - 1
    if heldHeadings and lastTextIndex is not None: # There's no following verse, so leave them at the end of the last one
        ourGlobals['lastLine'] = bookLines[lastTextIndex][2]
        headingsLine = theWordComposeVerseLine( BBB, *bookLines[lastTextIndex][:2], heldHeadings, ourGlobals )
        bookLines[lastTextIndex] = (*bookLines[lastTextIndex][:2], ourGlobals['lastLine'] + headingsLine)
    elif heldHeadings: logging.warning( f"composeTheWordBook: {BBB} heading(s) with no following verse weren't exported: {[entry.getCleanText() for entry in heldHeadings]}" )
    if bookMissingVerses and len(bookMissingVerses) < sum(verseList):
        ourGlobals['missingVerseCount'] = ourGlobals.get( 'missingVerseCount', 0 ) + len(bookMissingVerses)
        logging.info( f"composeTheWordBook: {BBB} had no text for {len(bookMissingVerses)} verse(s): {bookMissingVerses[:10]}{'…' if len(bookMissingVerses)>10 else ''}" )
    if extraChapters:
        logging.warning( f"composeTheWordBook: {BBB} chapter(s) {extraChapters} aren't in the KJV versification so they're appended to {numC}:{verseList[-1]}" )
    return bookLines
# end of composeTheWordBook


def createTheWordModule( self, outputFolder, controlDict ) -> bool:
    """
    Create a module for the program theWord.

    self here is a Bible object with _processedLines

    The module has one line per verse for the 66 books (or 39 or 27) in the KJV versification,
        followed by the module information lines (key=value).
    Text that doesn't fit the KJV versification is kept by appending extra verses
        (with the verse numbers in parenthesis) to the last verse of the chapter,
        and extra chapters (with numbers like 4:1) to the last verse of the book.
    """
    from datetime import datetime
    import zipfile

    def writetWBook( writerObject, BBB:BookCode, ourGlobals ) -> None:
        """
        Writes a book to the theWord writerObject file (one line per KJV verse).
        """
        nonlocal lineCount
        for _C, _V, composedLine in composeTheWordBook( self, BBB, BOS, ourGlobals ):
            writerObject.write( composedLine + '\n' )
            lineCount += 1
    # end of createTheWordModule.writetWBook


    # Set-up their Bible reference system
    BOS = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )

    # Try to figure out if it's an OT/NT or what (allow for up to 6 extra books like FRT,GLS, etc.)
    if len(self) <= (39+6) and self.containsAnyOT39Books() and not self.containsAnyNT27Books():
        extension, startBBB, endBBB = '.ot', 'GEN', 'MAL'
        checkTotals = theWordOTBookLines
    elif len(self) <= (27+6) and self.containsAnyNT27Books() and not self.containsAnyOT39Books():
        extension, startBBB, endBBB = '.nt', 'MAT', 'REV'
        checkTotals = theWordNTBookLines
    else: # assume it's an entire Bible
        extension, startBBB, endBBB = '.ont', 'GEN', 'REV'
        checkTotals = theWordBookLines

    vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to theWord format…" )
    mySettings = {}
    mySettings['unhandledMarkers'] = set()
    mySettings['bookNameMap'] = makeTheWordBookNameMap( self ) # For cross-references
    from BibleOrgSys.Internals.ExportVersificationMapper import ExportVersificationMapper
    mySettings['versificationMapper'] = ExportVersificationMapper( self, 'KJV', 'createTheWordModule' ) # Puts verses into their KJV slots (if the versification is declared)
    handledBooks = []

    # Choose a filename -- the original one if we're re-exporting a theWord module
    sourceStem, sourceExtension = os.path.splitext( self.sourceFilename ) if self.sourceFilename else ('','')
    if 'theWordOutputFilename' in controlDict: filename = controlDict['theWordOutputFilename']
    elif sourceStem and sourceExtension.lower() in ('.ont','.ot','.nt'): filename = sourceStem
    elif self.abbreviation: filename = self.abbreviation
    elif self.shortName: filename = self.shortName
    elif self.name: filename = self.name
    elif sourceStem: filename = sourceStem
    else: filename = 'export'
    if not filename.endswith( extension ): filename += extension # Make sure that we have the right file extension
    filename = BibleOrgSysGlobals.makeSafeFilename( filename )
    filepath = os.path.join( outputFolder, filename )
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  createTheWordModule: Writing {filepath!r}…" )
    lineCount = 0
    with open( filepath, 'wt', encoding='utf-8', newline='\n' ) as myFile:
        myFile.write( BibleOrgSysGlobals.BOM ) # theWord needs the BOM
        BBB, bookCount, checkCount = startBBB, 0, 0
        while True: # Write each Bible book in the KJV order
            writetWBook( myFile, BBB, mySettings )
            checkCount += checkTotals[bookCount]
            bookCount += 1
            if lineCount != checkCount:
                logging.critical( f"createTheWordModule: Wrong number of lines written: {bookCount} {BBB} {lineCount} {checkCount}" )
                if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            handledBooks.append( BBB )
            if BBB == endBBB: break
            BBB = BOS.getNextBookCode( BBB )

        # Now append the module information (each on one line)
        info = {}
        for keyName in ('id','lang','charset','title','short.title','title.english','description','author',
                        'status','publish.date','version.date','isbn','r2l','font','font.size',
                        'version.major','version.minor','publisher','about','source','creator','keywords',
                        'verse.rule',):
            fieldContents = self.getSetting( keyName )
            if fieldContents and isinstance( fieldContents, str ): info[keyName] = fieldContents
        for keyName, fieldContents in ( ('title',self.getSetting('FullName')), ('title',self.name),
                                        ('short.title',self.abbreviation), ('short.title',self.shortName), ('short.title',self.name),
                                        ('lang',self.getSetting('ISOLanguageCode')), ('lang',self.getSetting('Language')),
                                        ('lang',self.getExportSetting('ISOLanguageCode')),
                                        ('description',self.getSetting('Description')), ('description',info.get('title')),
                                        ('r2l','1' if self.getExportSetting('RightToLeft').lower() in ('true','1','yes','t','y') else ''),
                                        ('author',self.getExportSetting('Author')), ('publisher',self.getExportSetting('Publisher')),
                                        ('about',self.getExportSetting('Comments')), ('source',self.getExportSetting('Source')),
                                        ('publish.date',datetime.now().strftime('%Y')), ):
            if keyName not in info and fieldContents and isinstance( fieldContents, str ):
                if keyName == 'lang' and not re.fullmatch( r'[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]+)*', fieldContents ): continue
                if fieldContents == self.sourceFilename: fieldContents = sourceStem # Rather than, e.g., 'eng-web_usfx.xml'
                info[keyName] = fieldContents
        for keyName, fieldContents in info.items():
            fieldContents = re.sub( r'\s*[\r\n]+\s*', ' ', fieldContents ).strip() # Must be on one line
            if fieldContents: myFile.write( f'{keyName}={fieldContents}\n' )

    if mySettings.get( 'missingVerseCount' ):
        logging.info( f"createTheWordModule: {mySettings['missingVerseCount']:,} verse lines were left blank" )
    if mySettings.get( 'extraVerseCount' ):
        logging.info( f"createTheWordModule: {mySettings['extraVerseCount']:,} extra verses were appended to the previous verse" )
    mySettings['versificationMapper'].logSummary()
    if mySettings.get( 'xrefsAsFootnotes' ):
        logging.info( f"createTheWordModule: {mySettings['xrefsAsFootnotes']:,} cross-references couldn't be converted so were kept as footnotes" )
    if mySettings['unhandledMarkers']:
        logging.warning( f"createTheWordModule: Unhandled markers were {sorted(mySettings['unhandledMarkers'])}" )
    unhandledBooks = [BBB for BBB in self.getBookList() if BBB not in handledBooks]
    if unhandledBooks:
        logging.warning( f"createTheWordModule: theWord modules can't hold these books: {unhandledBooks}" )

    # Now create a zipped version
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} theWord file…" )
    with zipfile.ZipFile( filepath+'.zip', 'w', compression=zipfile.ZIP_DEFLATED ) as zf:
        zf.write( filepath, filename )

    if BibleOrgSysGlobals.verbosityLevel > 0 and BibleOrgSysGlobals.maxProcesses > 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  createTheWordModule finished successfully." )
    return True
# end of createTheWordModule



def testtWB( indexString, twBfolder, twBfilename ) -> None:
    """
    Crudely demonstrate the theWord Bible class.
    """
    from BibleOrgSys.Reference import VerseReferences
    #testFolder = Path( '/srv/Bibles/theWord modules/' ) # Must be the same as below

    #TUBfolder = os.path.join( twBfolder, twBfilename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Demonstrating the theWord Bible class {indexString}…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder is {twBfolder!r} {twBfilename!r}" )
    tWb = theWordBible( twBfolder, twBfilename )
    tWb.load() # Load and process the file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, tWb ) # Just print a summary
    if tWb is not None:
        if BibleOrgSysGlobals.strictCheckingFlag: tWb.check()
        for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                            ('OT','DAN','1','21'),
                            ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                            ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
            (t, b, c, v) = reference
            if t=='OT' and len(tWb)==27: continue # Don't bother with OT references if it's only a NT
            if t=='NT' and len(tWb)==39: continue # Don't bother with NT references if it's only a OT
            if t=='DC' and len(tWb)<=66: continue # Don't bother with DC references if it's too small
            svk = VerseReferences.SimpleVerseKey( b, c, v )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
            try:
                shortText, verseText = svk.getShortText(), tWb.getVerseText( svk )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, shortText, verseText )
            except KeyError:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, "not found!!!" )

        # Now export the Bible and compare the round trip
        tWb.totheWord()
        #doaResults = tWb.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
        if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the derived USX XML files
            outputFolder = "BOSOutputFiles/BOS_theWord_Reexport/"
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported theWord files…" )
            result = BibleOrgSysGlobals.fileCompare( twBfilename, twBfilename, twBfolder, outputFolder )
            if BibleOrgSysGlobals.debugFlag:
                if not result: assert False, "We want to stop here"
# end of testtWB


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the functions
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, theWordGetBBBCV( 1532 ) )
        assert theWordGetBBBCV( 0 ) == ('GEN', 1, 1)
        assert theWordGetBBBCV( 1532 ) == ('GEN', 50, 26)
        assert theWordGetBBBCV( 1533 ) == ('EXO', 1, 1)



    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        #testFolder = Path( '/srv/Bibles/theWord modules/' )
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordTest/' )
        result1 = theWordBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA1", result1 )
        result2 = theWordBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA2", result2 )
        result3 = theWordBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA3", result3 )


    if 1: # all discovered modules in the round-trip folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/' )
        foundFolders, foundFiles = [], []
        if os.access( testFolder, os.R_OK ):
            for something in sorted( os.listdir( testFolder ) ):
                somepath = os.path.join( testFolder, something )
                if os.path.isdir( somepath ): foundFolders.append( something )
                elif os.path.isfile( somepath ):
                    if somepath.endswith('.ont') or somepath.endswith('.ot') or somepath.endswith('.nt'):
                        foundFiles.append( something ); break

            if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
                parameters = [('C'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
                BibleOrgSysGlobals.alreadyMultiprocessing = True
                with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                    results = pool.starmap( testtWB, parameters ) # have the pool do our loads
                    assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
                BibleOrgSysGlobals.alreadyMultiprocessing = False
            else: # Just single threaded
                for j, someFile in enumerate( sorted( foundFiles ) ):
                    indexString = f'C{j+1}'
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\ntW C{indexString}/ Trying {someFile}" )
                    #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                    testtWB( indexString, testFolder, someFile )
                    #break # only do the first one……temp
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )

    if 1: # all discovered modules in the test folder
        testFolder = Path( '/srv/Bibles/theWord modules/' )
        foundFolders, foundFiles = [], []
        if os.access( testFolder, os.R_OK ):
            for something in sorted( os.listdir( testFolder ) ):
                somepath = os.path.join( testFolder, something )
                if os.path.isdir( somepath ): foundFolders.append( something )
                elif os.path.isfile( somepath ) and os.path.splitext( something )[1].upper() in filenameEndingsToAccept: foundFiles.append( something ); break

            if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
                parameters = [('D'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
                BibleOrgSysGlobals.alreadyMultiprocessing = True
                with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                    results = pool.starmap( testtWB, parameters ) # have the pool do our loads
                    assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
                BibleOrgSysGlobals.alreadyMultiprocessing = False
            else: # Just single threaded
                for j, someFile in enumerate( sorted( foundFiles ) ):
                    indexString = f'D{j+1}'
                    #if 'web' not in someFile: continue # Just try this module
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\ntW {indexString}/ Trying {someFile}" )
                    #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                    testtWB( indexString, testFolder, someFile )
                    #break # only do the first one…temp
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )
# end of theWordBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the functions
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, theWordGetBBBCV( 1532 ) )
        assert theWordGetBBBCV( 0 ) == ('GEN', 1, 1)
        assert theWordGetBBBCV( 1532 ) == ('GEN', 50, 26)
        assert theWordGetBBBCV( 1533 ) == ('EXO', 1, 1)



    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        #testFolder = Path( '/srv/Bibles/theWord modules/' )
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordTest/' )
        result1 = theWordBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA1", result1 )
        result2 = theWordBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA2", result2 )
        result3 = theWordBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA3", result3 )


    if 1: # all discovered modules in the round-trip folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/' )
        foundFolders, foundFiles = [], []
        if os.access( testFolder, os.R_OK ):
            for something in sorted( os.listdir( testFolder ) ):
                somepath = os.path.join( testFolder, something )
                if os.path.isdir( somepath ): foundFolders.append( something )
                elif os.path.isfile( somepath ):
                    if somepath.endswith('.ont') or somepath.endswith('.ot') or somepath.endswith('.nt'):
                        foundFiles.append( something )

            if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
                parameters = [('C'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
                BibleOrgSysGlobals.alreadyMultiprocessing = True
                with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                    results = pool.starmap( testtWB, parameters ) # have the pool do our loads
                    assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
                BibleOrgSysGlobals.alreadyMultiprocessing = False
            else: # Just single threaded
                for j, someFile in enumerate( sorted( foundFiles ) ):
                    indexString = f'C{j+1}'
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\ntW C{indexString}/ Trying {someFile}" )
                    #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                    testtWB( indexString, testFolder, someFile )
                    #break # only do the first one……temp
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )

    if 1: # all discovered modules in the test folder
        testFolder = Path( '/srv/Bibles/theWord modules/' )
        foundFolders, foundFiles = [], []
        if os.access( testFolder, os.R_OK ):
            for something in sorted( os.listdir( testFolder ) ):
                somepath = os.path.join( testFolder, something )
                if os.path.isdir( somepath ): foundFolders.append( something )
                elif os.path.isfile( somepath ) and os.path.splitext( something )[1].upper() in filenameEndingsToAccept: foundFiles.append( something )

            if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
                parameters = [(f'D{j+1}',testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
                BibleOrgSysGlobals.alreadyMultiprocessing = True
                with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                    results = pool.starmap( testtWB, parameters ) # have the pool do our loads
                    assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
                BibleOrgSysGlobals.alreadyMultiprocessing = False
            else: # Just single threaded
                for j, someFile in enumerate( sorted( foundFiles ) ):
                    indexString = f'D{j+1}'
                    #if 'web' not in someFile: continue # Just try this module
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\ntW {indexString}/ Trying {someFile}" )
                    #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                    testtWB( indexString, testFolder, someFile )
                    #break # only do the first one…temp
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )
# end of theWordBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of theWordBible.py
