#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# YETBible.py
#
# Module handling YET Bible files
#
# Copyright (C) 2013-2022 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading YET Bible files,
    and also writing them for the Quick Bible (Alkitab) Android app.

e.g.,
    info    shortName       KJV
    info    longName        King James Version
    info    description     King James Version (1611 Authorized Version)
    info    locale  en
    book_name       1       Genesis
    book_name       2       Exodus
    …
    verse   1       1       1       In the beginning God created the heaven and the earth.
    verse   1       1       2       @@And the earth was without form, and void; and darkness @9was@7 upon the face of the deep. And the Spirit of God moved upon the face of the waters.
    verse   1       1       3       And God said, Let there be light: and there was light.
    verse   1       1       4       @@And God saw the light, that @9it was@7 good: and God divided the light from the darkness.
    verse   1       1       5       And God called the light Day, and the darkness he called Night. And the evening and the morning were the first day.
    verse   1       1       6       @@@^And God said, Let there be a firmament in the midst of the waters, and let it divide the waters from the waters.
    …
Plus optional
    xref    40      1       23      1       @<ta:1443598@>Mrk. 7:14@/
    xref    40      2       6       1       @<ta:2098435@>Act. 5:2@/
    …
    footnote        40      1       11      1       1:11 @9word @7Some note about word in Mat 1:11.
    footnote        40      1       16      1       1:16 @9Christ @7Not in all versions.
    …
Plus optional
    pericope        40      1       1       Heading to precede Mat 1:1 here
    parallel        Luk. 3:23-38
    pericope        40      1       18      Heading2 here
    parallel        Luk. 2:1-7
    parallel        Jhn. 3:2-7
    …

The documentation is at https://github.com/yukuku/androidbible/blob/develop/docs/developer/yet.md
    with the numbers for the deuterocanonical books at https://github.com/yukuku/androidbible/blob/develop/publication/doc/book%20numbers.txt

The app can't open a YET file, so it has to be converted to a (binary) YES file first,
    with java -jar YetToYes2.jar Bible.yet (see the documentation above for where to get it).
    (We don't yet read or write .yes files.)

The codes in the text are:
    @@ at the start means that the text contains codes
    @^ new paragraph        @0 to @4 new line with that level of indentation        @8 line break
    @6…@5 words of Jesus    @9…@7 italics
    @<f1@>@/ and @<x1@>@/ show where the numbered footnotes and cross-references go
    @<ta:1443598@>Isa. 7:14@/ links to a verse (ta: is a number, to: is an OSIS reference, tlid: is a KJV verse count)

Limitations:
    Unsure whether italic codes in verse text could just be \\it instead of \\add
    When exporting:
        Headings can only go before a verse, so one in the middle of a verse goes before the whole verse (like the app developer's own converter does).
        Every verse number has to be there, so missing verses are left blank (and the app doesn't display those).
        Verse ranges, etc., go into the first verse with the actual verse numbers in front of the text.
        Introductions aren't included, and nor is formatting other than italics and red letters.

CHANGELOG:
    2022-04-24 Disable asserts in non-debug mode
    2026-12-25 Fixed loading (it failed on the book names), put headings after the chapter number, handle more than nine notes in a verse,
                    keep multiple headings, book names, and the targets of cross-references, and handle deuterocanonical books
    2026-12-25 Added export
"""
import logging
import os
from pathlib import Path
import re
import multiprocessing
import zipfile

import bos_books_codes_py
from usfm_markers_py import USFM_BIBLE_PARAGRAPH_MARKERS

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Formats.theWordBible import _findBookNumber, makeTheWordBookNameMap
from BibleOrgSys.Internals.InlineMarkup import cleanVerseText, getNoteSubLabel, removeOptionalLineBreaks, simplifyStudyNotes, replaceCharacterMarkers, replaceTableCellMarkers
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Internals.NotKept import countNotKept
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "YETBible"
PROGRAM_NAME = "YET Bible format handler"
PROGRAM_VERSION = '0.22'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


filenameEndingsToAccept = ( '.YET', ) # Must be UPPERCASE


logger = logging.getLogger( SHORT_PROGRAM_NAME )


# Book numbers after the usual 1 to 66
YET_EXTRA_BOOK_NUMBERS = { 'GES':67, 'LES':68, 'TOB':69, 'JDT':70, 'MA1':71, 'MA2':72, 'MA3':73, 'MA4':74, 'ODE':76, 'WIS':77, 'SIR':78, 'PSS':79,
                        'LJE':80, 'BAR':81, 'SUS':82, 'PAZ':83, 'BEL':84, 'MAN':85, 'ESG':86, 'PS2':87, 'LAO':88, 'DNA':89 }
YET_EXTRA_BOOK_CODES = { number:BBB for BBB,number in YET_EXTRA_BOOK_NUMBERS.items() }

def getYETBookNumber( BBB:BookCode ) -> int|None:
    """ Returns the number used for the book in YET files, or None if there isn't one. """
    if BBB in YET_EXTRA_BOOK_NUMBERS: return YET_EXTRA_BOOK_NUMBERS[BBB]
    number = bos_books_codes_py.get_reference_number( BBB )
    return number if number and 1 <= number <= 66 else None
# end of getYETBookNumber

def getBBBFromYETNumber( number:int ) -> BookCode|None:
    """ Returns the book code for the number used in YET files, or None if we don't know it. """
    if 1 <= number <= 66: return bos_books_codes_py.get_bos_book_code_from_reference_number( number )
    return YET_EXTRA_BOOK_CODES.get( number )
# end of getBBBFromYETNumber



def _decodeAri( ariString:str ) -> tuple[BookCode,int,int]|None:
    """ Decode a (decimal or hexadecimal) verse number, e.g., 1443598 or 0x16070e for Isaiah 7:14. """
    try: ari = int( ariString, 0 )
    except ValueError: return None
    BBB = getBBBFromYETNumber( (ari >> 16) + 1 )
    return (BBB, (ari >> 8) & 255, ari & 255) if BBB else None

def _decodeOSIS( OSISString:str ) -> tuple[BookCode,int,int]|None:
    """ Decode an OSIS reference, e.g., Isa.7.14 """
    match = re.fullmatch( r'(\w+)\.(\d+)(?:\.(\d+))?', OSISString )
    if not match: return None
    try: BBB = bos_books_codes_py.osis_book_code_to_bos_book_code( match.group(1) )
    except KeyError: return None
    return (BBB, int( match.group(2) ), int( match.group(3) or 0 )) if BBB else None

def decodeYETTarget( target:str ) -> str|None:
    """
    Convert the target of a link, e.g., ta:1202955-1202956 or to:Ps.91.11-Ps.91.12, to a USFM reference, e.g., PSA 91:11-12.

    Returns None if we can't.
    """
    if target.startswith( 'ta:' ): decode, target = _decodeAri, target[3:]
    elif target.startswith( 'to:' ): decode, target = _decodeOSIS, target[3:]
    else: return None
    results = []
    for part in target.split( ',' ):
        ends = [decode( end.strip() ) for end in part.split( '-' )]
        if None in ends or len(ends) > 2: return None
        BBB, C, V = ends[0]
        result = f'{bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()} {C}' + (f':{V}' if V else '')
        if len(ends)==2 and ends[1]!=ends[0]:
            BBB2, C2, V2 = ends[1]
            if BBB2 != BBB or not V or not V2: return None
            result += f'-{V2}' if C2==C else f'-{C2}:{V2}'
        results.append( result )
    return '; '.join( results )
# end of decodeYETTarget


YET_CODE_RE = re.compile( r'@(?:<([^@]*)@>|(.))' )

def decodeYETText( encodedText:str, italicMarker:str, notes:dict[str,str]|None=None, problems:list[str]|None=None ) -> list[tuple[str,str]]:
    """
    Convert the text of a YET field to USFM.

    notes has the finished USFM for the footnotes and cross-references in this verse, with keys like f1 and x1.
    Any problems are appended to the problems list.

    Returns a list of (newlineMarker,text) pairs. The first marker is empty if the text doesn't start with a new line or paragraph.
    """
    if problems is None: problems = []
    lines:list[list[str]] = [['','']]
    openMarkers:list[str] = [] # Character markers
    linkTargets:list[str|None] = []

    def openMarker( marker:str ) -> str:
        openMarkers.append( marker )
        return f"\\{'+' if len(openMarkers)>1 else ''}{marker} "
    def closeMarker( marker:str ) -> str:
        if marker not in openMarkers:
            problems.append( f"Unexpected end of {marker} formatting" )
            return ''
        result = ''
        while openMarkers:
            thisMarker = openMarkers.pop()
            result += f"\\{'+' if openMarkers else ''}{thisMarker}*"
            if thisMarker == marker: break
        return result
    def closeAll() -> str:
        return closeMarker( openMarkers[0] ) if openMarkers else ''

    lastIndex = 0
    for match in YET_CODE_RE.finditer( encodedText ):
        lines[-1][1] += encodedText[lastIndex:match.start()]
        lastIndex = match.end()
        tag, code = match.groups()
        if tag is not None:
            if tag[:1] in ('f','x') and tag[1:].isdigit():
                if notes and tag in notes: lines[-1][1] += notes[tag]
                else: problems.append( f"Missing note for {tag}" )
                linkTargets.append( None )
            else:
                linkTargets.append( decodeYETTarget( tag ) )
                if linkTargets[-1]: lines[-1][1] += '\\+xt '
                else:
                    countNotKept( 'link targets' )
                    if not tag.startswith( 'tlid:' ): problems.append( f"Unknown {tag!r} tag" )
        elif code == '/': # End of tag
            if linkTargets and (target := linkTargets.pop()): lines[-1][1] += f'|{target}\\+xt*'
        elif code == '@': pass # Just means that there's codes in the text
        elif code in '^012348':
            lines[-1][1] += closeAll()
            if code == '8': # It's a blank line if there's nothing after it
                rest = encodedText[lastIndex:].lstrip()
                marker = 'b' if not rest or re.match( '@[@^0-48]', rest ) else 'm'
            else: marker = { '^':'p', '0':'m' }.get( code, f'q{code}' )
            lines.append( [marker,''] )
        elif code == '6': lines[-1][1] += openMarker( 'wj' )
        elif code == '5': lines[-1][1] += closeMarker( 'wj' )
        elif code == '9': lines[-1][1] += openMarker( italicMarker )
        elif code == '7': lines[-1][1] += closeMarker( italicMarker )
        else:
            countNotKept( f'‘@{code}’ codes' )
            problems.append( f"Unknown '@{code}' code" )
    lines[-1][1] += encodedText[lastIndex:]
    lines[-1][1] += closeAll()
    if len(lines) > 1 and not lines[0][1].strip(): lines.pop( 0 )
    return [(marker,text.strip()) for marker,text in lines]
# end of decodeYETText



def YETBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | YETBible | int | None':
    """
    Given a folder, search for YET Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one YET Bible is found,
        returns the loaded YETBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"YETBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"YETBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"YETBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" YETBibleFileCheck: Looking for files in given {givenFolderName}" )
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
            if somethingUpperExt in filenameEndingsToAccept:
                foundFiles.append( something )

    # See if there's an YETBible project here in this given folder
    numFound = 0
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        if thisFilename.endswith( '.yet' ):
            if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                firstLine = BibleOrgSysGlobals.peekIntoFile( thisFilename, givenFolderName )
                if not firstLine.startswith( "info\t"):
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"YETBible (unexpected) first line was {thisFilename!r} in {firstLine}" )
                    continue
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "YETBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            uB = YETBible( givenFolderName, lastFilenameFound[:-4] ) # Remove the end of the actual filename ".yet"
            if autoLoadBooks: uB.load() # Load and process the file
            return uB
        return numFound

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"YETBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    YETBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                    if somethingUpperExt in filenameEndingsToAccept:
                        foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder

        # See if there's an YETBible project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            if thisFilename.endswith( '.yet' ):
                if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                    firstLine = BibleOrgSysGlobals.peekIntoFile( thisFilename, tryFolderName )
                    if not firstLine.startswith( "info\t"):
                        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"YETBible (unexpected) first line was {thisFilename!r} in {firstLine}" )
                        continue
                foundProjects.append( (tryFolderName, thisFilename,) )
                lastFilenameFound = thisFilename
                numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "YETBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            uB = YETBible( foundProjects[0][0], foundProjects[0][1][:-4] ) # Remove the end of the actual filename ".yet"
            if autoLoadBooks: uB.load() # Load and process the file
            return uB
        return numFound
# end of YETBibleFileCheck



class YETBible( Bible ):
    """
    Class for reading, validating, and converting YETBible files.
    """
    def __init__( self, sourceFolder, givenName, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'YET Bible object'
        self.objectTypeString = 'YET'

        # Now we can set our object variables
        self.sourceFolder, self.givenName, self.encoding = sourceFolder, givenName, encoding
        self.sourceFilepath =  os.path.join( self.sourceFolder, self.givenName+'.yet' )

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( f"YETBible: File {self.sourceFilepath!r} is unreadable" )

        self.name = self.givenName
        #if self.name is None:
            #pass
    # end of YETBible.__init__


    def load( self ) -> None:
        """
        Load a single source file and load book elements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )

        loadErrors:list[str] = []
        def logError( errorString:str ) -> None:
            loadErrors.append( errorString )
            logging.error( f"YETBible: {errorString}" )

        # Read all the lines first
        info:dict[str,str] = {}
        bookNames:dict[BookCode,tuple[str,str]] = {}
        bookVerses:dict[BookCode,dict[tuple[int,int],str]] = {}
        verseHeadings:dict[tuple[BookCode,int,int],list[tuple[str,list[str]]]] = {}
        verseNotes:dict[tuple[BookCode,int,int],dict[str,str]] = {} # The inside dictionary has keys like f1 and x1
        lastHeading = None
        numFields = { 'verse':5, 'pericope':5, 'footnote':6, 'xref':6 }
        with open( self.sourceFilepath, encoding=self.encoding ) as myFile: # Automatically closes the file when done
            for lineNumber,line in enumerate( myFile, start=1 ):
                line = line.rstrip( '\n' ).lstrip( BibleOrgSysGlobals.BOM )
                if not line.strip() or line.lstrip().startswith( '#' ): continue # Blank lines and comments
                bits = line.split( '\t' )
                lineType = bits[0]
                if lineType == 'info' and len(bits) >= 3: info[bits[1]] = bits[2].strip()
                elif lineType == 'parallel' and len(bits) >= 2: # These lines optionally follow pericope lines
                    if lastHeading is None: logError( f"Line {lineNumber}: parallel reference without a heading" )
                    else: lastHeading[1].append( re.sub( r'^@(?:o|a|lid):\S+\s*', '', bits[1] ).strip() or bits[1] )
                elif lineType in ('book_name',*numFields) and len(bits) >= numFields.get( lineType, 3 ):
                    BBB = getBBBFromYETNumber( int( bits[1] ) ) if bits[1].isdigit() else None
                    if BBB is None:
                        countNotKept( 'lines with unknown book numbers' )
                        logError( f"Line {lineNumber}: unknown book number {bits[1]!r}" )
                        lastHeading = None
                        continue
                    if lineType == 'book_name':
                        bookNames[BBB] = bits[2].strip(), bits[3].strip() if len(bits) > 3 else ''
                        continue
                    try: C, V = int( bits[2] ), int( bits[3] )
                    except ValueError:
                        countNotKept( 'lines with bad references' )
                        logError( f"Line {lineNumber}: bad reference {BBB} {bits[2]}:{bits[3]}" )
                        continue
                    if lineType == 'verse':
                        if (C,V) in bookVerses.setdefault( BBB, {} ):
                            countNotKept( 'verses with a duplicate number' )
                            logError( f"Line {lineNumber}: duplicate verse {BBB} {C}:{V}" )
                        else: bookVerses[BBB][(C,V)] = bits[4]
                    elif lineType == 'pericope':
                        lastHeading = bits[4], []
                        verseHeadings.setdefault( (BBB,C,V), [] ).append( lastHeading )
                    else: verseNotes.setdefault( (BBB,C,V), {} )[f'{lineType[0]}{bits[4]}'] = bits[5]
                else:
                    countNotKept( 'lines that BibleOrgSys doesn’t recognise' )
                    logError( f"Line {lineNumber}: unknown line {line[:60]!r}" )

        self.abbreviation = info.get( 'shortName' ) or self.abbreviation
        self.name = info.get( 'longName' ) or info.get( 'shortName' ) or self.givenName
        for fieldName,settingName in ( ('shortName','Abbreviation'), ('longName','FullName'), ('description','Description'), ('locale','Language') ):
            if info.get( fieldName ): self.settingsDict[settingName] = info[fieldName]
        if self.settingsDict.get( 'Language' ) == 'in': self.settingsDict['Language'] = 'id' # YET uses the old code for Indonesian

        # Now process the books
        for BBB,verses in bookVerses.items():
            thisBook = BibleBook( self, BBB )
            thisBook.objectNameString = 'YET Bible Book object'
            thisBook.objectTypeString = 'YET'
            bookName, bookAbbreviation = bookNames.get( BBB, ('','') )
            thisBook.addLine( 'id', f'{bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()} {self.name}' )
            if bookName:
                thisBook.addLine( 'h', bookName )
                thisBook.addLine( 'toc2', bookName )
                if bookAbbreviation: thisBook.addLine( 'toc3', bookAbbreviation )
                thisBook.addLine( 'mt1', bookName )
            lastC = None
            for (C,V),encodedVerse in verses.items():
                problems:list[str] = []
                if C != lastC:
                    thisBook.addLine( 'c', str(C) )
                    lastC = C

                for encodedHeading,references in verseHeadings.get( (BBB,C,V), () ): # They can only occur before verses
                    heading = ' '.join( text for _marker,text in decodeYETText( encodedHeading, 'it', problems=problems ) ).strip()
                    if BBB=='PSA' and V==1 and (match := re.fullmatch( r'\\it ([^\\]+)\\it\*', heading )): thisBook.addLine( 'd', match.group(1) ) # Our own export does this
                    else: thisBook.addLine( 's1', heading )
                    if references: thisBook.addLine( 'r', f"({'; '.join( references )})" )

                notes:dict[str,str] = {}
                for key,encodedNote in verseNotes.get( (BBB,C,V), {} ).items():
                    noteText = ' '.join( text for _marker,text in decodeYETText( encodedNote, 'fq' if key[0]=='f' else 'xk', problems=problems ) ).strip()
                    if key[0] == 'f':
                        origin = ''
                        if (match := re.match( rf'{C}[:.]{V}\s+', noteText )): origin, noteText = f'\\fr {C}:{V} ', noteText[match.end():]
                        noteText = re.sub( r'\\fq\*\s*', r'\\ft ', re.sub( r'\s*\\fq\*', r' \\fq*', noteText ) )
                        notes[key] = f"\\f + {origin}{'' if noteText.startswith( chr(92)+'fq ' ) else chr(92)+'ft '}{noteText.removesuffix( chr(92)+'ft ' ).strip()}\\f*"
                    else:
                        noteText = re.sub( r'\\xk\*\s*', r'\\xt ', noteText )
                        notes[key] = f"\\x - {'' if noteText.startswith( chr(92)+'xk ' ) else chr(92)+'xt '}{noteText}\\x*"

                for j,(marker,text) in enumerate( decodeYETText( encodedVerse, 'add', notes, problems ) ):
                    if j == 0:
                        if marker: thisBook.addLine( marker, '' )
                        thisBook.addLine( 'v', f'{V} {text}'.rstrip() )
                    else: thisBook.addLine( marker, text )
                for problem in problems: logError( f"{BBB} {C}:{V} {problem}" )
            self.stashBook( thisBook )
        if loadErrors: self.checkResultsDictionary['Load Errors'] = loadErrors
        self.doPostLoadProcessing()
    # end of YETBible.load
# end of YETBible class



YET_ITALICS = (('@9','@7'),)
YET_FORMATS = { 'wj':(('@6','@5'),), **{ marker:YET_ITALICS for marker in ('it','em','add','sls','tl','bk','qs','dc','bd','bdit') } }
YET_ITALIC_FORMATS = { marker:codes for marker,codes in YET_FORMATS.items() if marker != 'wj' }

HEADING_MARKER_RE = re.compile( r'(?:ms|s)\d?|sp|sd\d?|qa|d' )
REFERENCE_MARKER_RE = re.compile( r'mr|sr|r' )
IGNORED_MARKER_RE = re.compile( r'mte?\d?|cd|cl|cl¤|cp|ca|iex|ie|rem' )
INDENTED_MARKER_RE = re.compile( r'(?:q|qm|li|lim|pi|ph)([1-4])' )

REFERENCE_RE = re.compile( r'(?P<book>(?:[1-4]\.?\s*)?[^\W\d_][^\d]*?)?\s*(?P<c>\d+)(?:\s*[:.]\s*(?P<v>\d+))?[a-z]?(?:\s*[-–—]\s*(?:(?P<c2>\d+)\s*[:.]\s*)?(?P<v2>\d+)[a-z]?)?' )
REFERENCE_SEPARATOR_RE = re.compile( r'(\s*[;,]\s*)' )

def findYETTargets( text:str, BBB:BookCode, bookNameMap:dict[str,int] ) -> list[tuple[str,str|None]]:
    """
    Divide a list of references, e.g., 'Ps 90:2; Jes 40:21-22; 41:3 (LXX)', into (text,target) pairs,
        where the target is a YET verse number or range, e.g., '1202690' or '1452053-1452054',
        or None for the separators and anything that we can't understand.

    A reference without a book name stays in the book of the previous one (or the current book),
        and a number by itself after a comma is a verse in the previous chapter.
    """
    bookNumber, C = getYETBookNumber( BBB ), None
    results:list[tuple[str,str|None]] = []
    for part in REFERENCE_SEPARATOR_RE.split( text ):
        stripped = re.sub( r'\s*\([^()]*\)$', '', part.strip().rstrip( '.' ) ) # Allow for a comment, e.g., Isa 40:3 (LXX)
        match = REFERENCE_RE.fullmatch( stripped )
        target = None
        if match:
            if match.group( 'book' ):
                bookNumber, C = _findBookNumber( match.group( 'book' ), bookNameMap ), None
            first, V = int( match.group( 'c' ) ), match.group( 'v' )
            if V is not None: C, V = first, int( V )
            elif C is not None and results and results[-1][0].strip() == ',': V = first # A verse in the same chapter
            elif bookNumber and match.group( 'book' ) and bos_books_codes_py.is_single_chapter_book( getBBBFromYETNumber( bookNumber ) ): C, V = 1, first
            else: C = None # We can't link to a whole chapter
            if bookNumber and C and V:
                C2, V2 = int( match.group( 'c2' ) or C ), int( match.group( 'v2' ) or V )
                if max( C, V, C2, V2 ) <= 255:
                    start, end = ( ((bookNumber-1) << 16) | (c << 8) | v for c,v in ((C,V),(C2,V2)) )
                    target = f'{start}-{end}' if end > start else str( start )
                C = C2
        elif stripped and not REFERENCE_SEPARATOR_RE.fullmatch( part ): bookNumber = C = None # We've lost track of where we are
        if part: results.append( (part,target) )
    return results
# end of findYETTargets


NOTE_FIELD_RE = re.compile( r'\\\+?(f[a-z]+|xta|xt|xo[pt]?|xnt|xdc|xk|xq)(\*| |$)' )

def createYETNote( noteText:str, BBB:BookCode, bookNameMap:dict[str,int] ) -> str:
    """
    Convert the text of a USFM footnote or cross-reference, e.g., '+ \\fr 1:3 \\fq light \\ft Or, \\+it lamp\\+it*',
        to the text for a YET footnote or xref line, e.g., '@9light@7 Or, @9lamp@7'.
    """
    noteText = re.sub( r'^\s*\S+\s+(?=\\)', '', simplifyStudyNotes( noteText ) ).replace( '@', '﹫' ) # Remove the caller
    pieces = NOTE_FIELD_RE.split( noteText ) # Text, then marker, ending, text, marker, ending, text…
    result, haveOrigin = '', False
    for marker,ending,text in zip( ['']+pieces[1::3], ['']+pieces[2::3], pieces[0::3] ):
        if ending == '*': marker = ''
        if marker in ('fr','xo'): # The app shows the verse reference itself
            result += getNoteSubLabel( noteText, text, isFirst=not haveOrigin )
            haveOrigin = True
            continue
        if marker == 'xt':
            text, _bar, link = text.partition( '|' )
            linkTargets = [target for _text,target in findYETTargets( link, BBB, bookNameMap ) if target] if link else []
            if linkTargets: text = f"@<ta:{','.join( linkTargets )}@>{text.strip()}@/"
            else:
                text = replaceCharacterMarkers( text, {} )
                text = ''.join( f'@<ta:{target}@>{part}@/' if target else part for part,target in findYETTargets( text, BBB, bookNameMap ) )
        elif marker in ('fk','fq','fqa','xk','xq'):
            spaces = ' ' if text.endswith( ' ' ) else ''
            text = replaceCharacterMarkers( cleanVerseText( text ), {} ).strip()
            text = f'@9{text}@7{spaces}' if text else ''
        else: text = replaceCharacterMarkers( cleanVerseText( text ), YET_ITALIC_FORMATS )
        result += text
    return ' '.join( result.split() )
# end of createYETNote


def createYETBible( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Write the Bible as a YET file (and also a zipped copy) for the Quick Bible app.

    Called by BibleWriter.toYET (which does the set-up).
    """
    bookNameMap = makeTheWordBookNameMap( BibleObject ) # Has the same numbers for the 66 books
    unhandledMarkers, unhandledBooks = set(), []

    def cleanField( text ) -> str:
        return ' '.join( replaceCharacterMarkers( str( text or '' ), {} ).split() )

    def getText( adjText:str, formats ) -> str:
        """ Convert text with USFM character formatting. """
        text = cleanVerseText( adjText.replace( '@', '﹫' ) )
        if '\\t' in text: text = replaceTableCellMarkers( text )[0] # There's no tables, so we just write the text of the cells
        text = replaceCharacterMarkers( removeOptionalLineBreaks( text ), formats )
        text = re.sub( r'@9(\s*)@7|@6(\s*)@5', lambda match: match.group(1) or match.group(2) or '', text ) # Remove any empty formatting
        text = re.sub( r'@7(\s*)@9|@5(\s*)@6', lambda match: match.group(1) or match.group(2) or '', text ) # Join adjacent formatting
        return ' '.join( text.split() )

    verseLines, headingLines, footnoteLines, xrefLines, bookLines = [], [], [], [], []

    def processBook( bookNumber:int, BBB:BookCode, bookObject ) -> None:
        verses:dict[tuple[int,int],str] = {}
        headings:dict[tuple[int,int],list[tuple[str,list[str]]]] = {}
        numNotes:dict[tuple[str,int,int],int] = {}
        pendingHeadings:list[tuple[str,list[str]]] = []
        pendingHeadingNotes:list = [] # Headings can't have notes, so these go at the start of the verse text after the heading, e.g., for psalm titles
        pendingCode = label = ''
        pendingBlankLine = False
        currentKey = previousKey = None
        chapterOffset = 0

        def placeHeadings() -> None:
            nonlocal pendingHeadings
            if pendingHeadings: headings.setdefault( currentKey, [] ).extend( pendingHeadings )
            pendingHeadings = []

        def addNote( noteType:str, noteText:str ) -> str:
            """ Save the note, and return the code for the verse text. """
            content = createYETNote( noteText, BBB, bookNameMap )
            noteKey = (noteType, *currentKey)
            if not content or numNotes.get( noteKey, 0 ) >= 255: return ''
            numNotes[noteKey] = noteNumber = numNotes.get( noteKey, 0 ) + 1
            fields = f'{bookNumber}\t{currentKey[0]}\t{currentKey[1]}\t{noteNumber}\t'
            if noteType == 'f': footnoteLines.append( f"footnote\t{fields}{'@@' if '@' in content else ''}{content}" )
            else: xrefLines.append( f'xref\t{fields}{content}' )
            return f'@<{noteType}{noteNumber}@>@/'

        def addHeadingNotes() -> str:
            codes = ''.join( addNote( 'x' if extra.getType()=='xr' else 'f', extra.getText() ) for extra in pendingHeadingNotes )
            pendingHeadingNotes.clear()
            return codes

        def addText( entry ) -> None:
            nonlocal pendingCode, pendingBlankLine, label, previousKey
            adjText = adjText0 = entry.getAdjustedText() or ''
            # Use private characters to mark the places for the notes while the text gets changed
            notes = [extra for extra in entry.getExtras() or () if extra.getType() in ('fn','en','xr')]
            for j,extra in reversed( list( enumerate( notes ) ) ):
                adjText = f'{adjText[:extra.getIndex()]}{chr( 0xE000+j )}{adjText[extra.getIndex():]}'
            text = getText( adjText, YET_FORMATS )
            if not text: return
            noteByItself = not adjText0.strip() and verses.get( currentKey ) and not label
            if pendingHeadingNotes and not noteByItself:
                text = f'{addHeadingNotes()}{text}'
            for j,extra in enumerate( notes ):
                text = text.replace( chr( 0xE000+j ), addNote( 'x' if extra.getType()=='xr' else 'f', extra.getText() ) )
            if not text: return # There was only an empty note
            if noteByItself:
                verses[currentKey] += text # A note by itself belongs to the text before it, and any new line belongs to the text after it
                return
            placeHeadings()
            if label: text, label = f'{label} {text}', ''
            verseText = verses.get( currentKey, '' )
            if pendingBlankLine and previousKey and previousKey[0]==currentKey[0]:
                if verseText: verseText += '@8'
                else: verses[previousKey] += '@8'
            separator = pendingCode or ( ' ' if verseText else '' )
            verses[currentKey] = f'{verseText}{separator}{text}'
            pendingCode, pendingBlankLine, previousKey = '', False, currentKey

        chapterNumbers = [int( match.group() ) for entry in bookObject._processedLines
                            if entry.getMarker()=='c' and (match := re.match( r'\d+', entry.getCleanText() ))]
        if len(chapterNumbers)==1 and bookNumber > 66 and bos_books_codes_py.is_single_chapter_book( BBB ):
            chapterOffset = chapterNumbers[0] - 1 # e.g., Psalm 151, or Letter of Jeremiah as Baruch 6

        for entry in bookObject._processedLines:
            marker, text = entry.getMarker(), entry.getAdjustedText() or ''
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker in ('c#','c~','v=','vp#'): continue

            if marker == 'c':
                match = re.match( r'\d+', text.strip() )
                if match and 0 < int( match.group() ) - chapterOffset <= 255:
                    currentKey, label, pendingBlankLine = (int( match.group() )-chapterOffset,1), '', False
                else: logger.error( f"toYET: Bad chapter number in {BBB}: {text!r}" )
            elif currentKey is None: pass # Ignore the book headers and introduction
            elif marker == 'v':
                V = text.strip()
                match = re.match( r'\d+', V )
                if not match or int( match.group() ) > 255:
                    logger.error( f"toYET: Bad verse number in {BBB} {currentKey[0]}: {V!r}" )
                    label = f'@9({V})@7' if V else ''
                    continue
                currentKey = currentKey[0], max( 1, int( match.group() ) )
                alreadyExists = currentKey in verses and currentKey != (currentKey[0],1)
                label = f'@9({V})@7' if V!=str( currentKey[1] ) or alreadyExists else '' # e.g., for a verse range
                verses.setdefault( currentKey, '' )
                placeHeadings()
            elif HEADING_MARKER_RE.fullmatch( marker ):
                heading = getText( text, YET_ITALIC_FORMATS )
                if marker == 'd' and heading: heading = f"@9{heading.replace( '@9', '' ).replace( '@7', '' )}@7"
                if heading: pendingHeadings.append( (heading,[]) )
                pendingHeadingNotes += [extra for extra in entry.getExtras() or () if extra.getType() in ('fn','en','xr')]
            elif REFERENCE_MARKER_RE.fullmatch( marker ):
                references = getText( text, {} ).strip( '()[] ' )
                if pendingHeadings: parallels = pendingHeadings[-1][1]
                else:
                    if references: pendingHeadings.append( (f'({references})',[]) )
                    continue
                target = previousPart = ''
                for part,partTarget in [*findYETTargets( references, BBB, bookNameMap ), (';',None)]:
                    if part.strip() == ';':
                        if previousPart.strip(): parallels.append( f'@a:{target} {previousPart.strip()}' if target else previousPart.strip() )
                        target = previousPart = ''
                    else:
                        previousPart += part
                        target = target or partTarget # Just use the first one
            elif IGNORED_MARKER_RE.fullmatch( marker ) or marker == 'nb': pass
            else:
                if marker == 'b': pendingBlankLine = True
                elif (match := INDENTED_MARKER_RE.fullmatch( marker )): pendingCode = f'@{match.group(1)}'
                elif marker.startswith( ('q','li','pi','ph') ): pendingCode = '@1'
                elif marker in ('m','mi','mi1','tr','lh','lf','pc'): pendingCode = '@0'
                elif marker in USFM_BIBLE_PARAGRAPH_MARKERS or marker == 'pb': pendingCode = '@^'
                elif marker not in ('v~','p~','XXXp~') and text: unhandledMarkers.add( marker ) # but still keep the text
                if text or entry.getExtras(): addText( entry ) # Some verses only have a footnote, e.g., ACT 8:37

        if pendingHeadingNotes and verses.get( currentKey ): verses[currentKey] += addHeadingNotes() # There wasn't any more text after the last heading
        if not verses: return
        for C in range( 1, max( C for C,_V in verses )+1 ): # Every chapter and verse number must be there
            for V in range( 1, max( (V for c,V in verses if c==C), default=1 )+1 ):
                text = verses.get( (C,V), '' )
                verseLines.append( f"verse\t{bookNumber}\t{C}\t{V}\t{'@@' if '@' in text else ''}{text}" )
                for heading,parallels in headings.get( (C,V), () ):
                    headingLines.append( f'pericope\t{bookNumber}\t{C}\t{V}\t{heading}' )
                    for parallel in parallels: headingLines.append( f'parallel\t{parallel}' )
        bookName = cleanField( BibleObject.getShortTOCName( BBB ) or BibleObject.getAssumedBookName( BBB ) or bos_books_codes_py.get_english_name_nr( BBB ) or BBB )
        abbreviation = cleanField( BibleObject.getBooknameAbbreviation( BBB ) )
        bookLines.append( f'book_name\t{bookNumber}\t{bookName}' + ( f'\t{abbreviation}' if 1 <= len(abbreviation) <= 3 else '' ) ) # The app recommends this maximum
    # end of createYETBible.processBook

    numberedBooks = []
    for BBB,bookObject in BibleObject.books.items():
        if (bookNumber := getYETBookNumber( BBB )): numberedBooks.append( (bookNumber,BBB,bookObject) )
        else: unhandledBooks.append( str(BBB) )
    for bookNumber,BBB,bookObject in sorted( numberedBooks, key=lambda item: item[0] ): processBook( bookNumber, BBB, bookObject )

    if unhandledMarkers: logger.warning( f"toYET: Unhandled markers were {unhandledMarkers}" )
    if unhandledBooks: logger.warning( f"toYET: Unhandled books were {unhandledBooks}" )
    if not verseLines:
        logger.error( "toYET: No verses to export" )
        return False

    name = cleanField( BibleObject.abbreviation or BibleObject.shortName or BibleObject.name ) or 'Bible'
    infoLines = [f'info\tshortName\t{name}', f'info\tlongName\t{cleanField( BibleObject.name or BibleObject.getAName() ) or name}']
    description = cleanField( BibleObject.getExportSetting( 'Description' ) or BibleObject.getExportSetting( 'Copyright' ) )
    if description: infoLines.append( f'info\tdescription\t{description}' )
    language = cleanField( BibleObject.getMetadata().shortLanguageCode )
    if re.fullmatch( '[a-z]{2,3}', language ): infoLines.append( f"info\tlocale\t{'in' if language in ('id','ind') else language}" ) # The app uses the old code for Indonesian

    filename = BibleOrgSysGlobals.makeSafeFilename( f'{name}.yet' )
    filepath = os.path.join( outputFolderpath, filename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f'  toYET: Writing {len(verseLines):,} verses to {filepath!r}…' )
    with open( filepath, 'wt', encoding='utf-8', newline='\n' ) as myFile: # Mustn't have a BOM
        for line in infoLines + bookLines + verseLines + headingLines + footnoteLines + xrefLines: myFile.write( f'{line}\n' )
    with zipfile.ZipFile( filepath+'.zip', 'w', compression=zipfile.ZIP_DEFLATED ) as zf:
        zf.write( filepath, filename )

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toYET finished successfully." )
    return True
# end of YETBible.createYETBible



def testYB( TUBfilename ) -> None:
    # Crudely demonstrate the YET Bible class
    from BibleOrgSys.Reference import VerseReferences
    TUBfolder = Path( '/srv/Bibles/YET modules/' ) # Must be the same as below

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Demonstrating the YET Bible class…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder is {TUBfolder!r} {TUBfilename!r}" )
    yb = YETBible( TUBfolder, TUBfilename )
    yb.load() # Load and process the file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, yb ) # Just print a summary
    if BibleOrgSysGlobals.strictCheckingFlag: yb.check()
    if BibleOrgSysGlobals.commandLineArguments.export: yb.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
    for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                        ('OT','DAN','1','21'),
                        ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                        ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
        (t, b, c, v) = reference
        if t=='OT' and len(yb)==27: continue # Don't bother with OT references if it's only a NT
        if t=='NT' and len(yb)==39: continue # Don't bother with NT references if it's only a OT
        if t=='DC' and len(yb)<=66: continue # Don't bother with DC references if it's too small
        svk = VerseReferences.SimpleVerseKey( b, c, v )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
        shortText = svk.getShortText()
        try:
            verseText = yb.getVerseText( svk )
        except KeyError:
            verseText = "Verse not available!"
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, shortText, verseText )
# end of testYB


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = Path( '/srv/Bibles/YET modules/' )


    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = YETBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "YET TestA1", result1 )
        result2 = YETBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "YET TestA2", result2 )
        result3 = YETBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "YET TestA3", result3 )

        #testSubfolder = os.path.join( testFolder, 'kjv/' )
        #result3 = YETBibleFileCheck( testSubfolder )
        #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "YET TestB1", result3 )
        #result4 = YETBibleFileCheck( testSubfolder, autoLoad=True )
        #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "YET TestB2", result4 )


    if 1: # specified modules
        single = ( 'kjv', )
        good = ( 'kjv', 'kjv-red', 'in-tsi', )
        nonEnglish = (  )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: single, good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nYET C{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            testYB( testFilename )
            break


    if 1: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something ); break
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [folderName for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( testYB, parameters ) # have the pool do our loads
                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag:
                    assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nYET D{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testYB( someFolder )
# end of YETBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = Path( '/srv/Bibles/YET modules/' )


    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = YETBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "YET TestA1", result1 )
        result2 = YETBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "YET TestA2", result2 )
        result3 = YETBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "YET TestA3", result3 )

        #testSubfolder = os.path.join( testFolder, 'kjv/' )
        #result3 = YETBibleFileCheck( testSubfolder )
        #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "YET TestB1", result3 )
        #result4 = YETBibleFileCheck( testSubfolder, autoLoad=True )
        #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "YET TestB2", result4 )


    if 1: # specified modules
        single = ( 'kjv', )
        good = ( 'kjv', 'kjv-red', 'in-tsi', )
        nonEnglish = (  )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: single, good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nYET C{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            testYB( testFilename )


    if 1: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [folderName for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( testYB, parameters ) # have the pool do our loads
                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag:
                    assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nYET D{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testYB( someFolder )
# end of YETBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of YETBible.py
