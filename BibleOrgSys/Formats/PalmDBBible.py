#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# PalmDBBible.py
#
# Module handling PDB Bible files
#
# Copyright (C) 2013-2020 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading PalmBible+ (also called Bible Plus) PDB files.

See documentation of the format here:
    http://yohan.es/bible-pdb/bible-plus-pdb-format/

A PDB file is just a list of binary records:
    Record 0 has the version details and the list of books.
    Then come the word lists. Longer "words" are pairs of the numbers of earlier words.
    Then each book has an index record (with the position of every verse) followed by its verses,
        which are just lists of word numbers. (In a "byte-shifted" file, each number only takes 14 bits.)
    There are special word numbers for the start of a book title, chapter title, description (i.e., section heading), or verse text.

Punctuation characters are separate words, so the original spacing around them has to be deduced.

Within the text:
    {…} is a footnote (or a Strong's number)
    \x0ei\x0e starts and stops italics (used for added words)
    \x0er\x0e starts and stops red letters
    \x0eb\x0e starts and stops bold (used for Psalm titles)
    \x0en\x0e is a new line (as is a newline character)

Limitations:
    Chapter titles which are just a name and the chapter number (e.g., Genesis 1) are dropped.
    A decimal comma can't be distinguished from a list, so 2,5 is loaded as 2, 5.
    Greek files (with their own character set and filenames starting with z) haven't been tested, because we don't have any.
"""
from pathlib import Path
import logging
import os
import re
import struct
import multiprocessing
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKept
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-12-29' # by Claude for RJH
SHORT_PROGRAM_NAME = "PDBBible"
PROGRAM_NAME = "PDB Bible format handler"
PROGRAM_VERSION = '0.70'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


filenameEndingsToAccept = ('.PDB',) # Must be UPPERCASE


# Book numbers which don't fit the regular pattern in getBBBFromPalmDBNumber() below
PALM_EXTRA_BOOK_CODES = { 145:'GES', 146:'LES', 170:'TOB', 180:'JDT', 190:'EST', 200:'MA1', 210:'MA2', 215:'MA3', 216:'MA4',
                        231:'PSA', # Psalms from the Hebrew
                        235:'ODE', 270:'WIS', 280:'SIR', 285:'PSS', 315:'LJE', 320:'BAR', 335:'SUS', 345:'PAZ', 346:'BEL',
                        740:'GES', 750:'LES', 760:'LJE', 770:'PAZ', 780:'BEL', 790:'MAN', 900:'DNA', 980:'ESA', 991:'PS2', 1802:'LAO' }

def getBBBFromPalmDBNumber( number:int ) -> BookCode|None:
    """ Returns the book code for the number used in PDB files, or None if we don't know it. """
    if number in PALM_EXTRA_BOOK_CODES: return PALM_EXTRA_BOOK_CODES[number]
    if number % 10: return None
    for first,last,offset in ( (10,160,0), (220,260,40), (290,310,60), (330,730,70) ): # The gaps are for the deuterocanonical books
        if first <= number <= last: return bos_books_codes_py.get_bos_book_code_from_reference_number( (number-offset) // 10 )
    return None
# end of getBBBFromPalmDBNumber


# The upper halves of the character sets for the special Hebrew and Greek fonts -- \uFEFF is for an unused character
PALM_HEBREW_CHARACTERS = 'Ä\uFB1FÇÉÑÖÜáàâäãåçéèêëíìîïñóòôöõúùûü' \
        + '\uFEFF'*6 + '\u20AA' + '\uFEFF'*25 \
        + '\uFEFF\u201E\uFEFF\uFEFF\u05D1\uFEFF\u05BC\uFB4B\uFB35\u2026\u00A0\u05B8\u05B7\u05B5\u05B6\u05B4' \
        + '\u2013\u2014\u201C\u201D\u2018\u2019\uFB2A\uFB2B\u05BF\u05B0\u05B2\u05B1\u05BB\u05B9\uFEFF\u05B3' \
        + ''.join( chr( n ) for n in range( 0x05D0, 0x05EB ) ) + '\uFEFF'*5
PALM_GREEK_CHARACTERS = \
        ' ϲ"ϋ\u231Eϲᾳ\'()?ͺ,-./0123456789\u0387\u037E<ῥ>?' \
        + 'ΰΑΒΨΔΕΦΓΗΙΞΚΛΜΝΟΠϠΡΣΤΥΩϜΧΘΖ[\\]?[' \
        + '\u0323αβψδεφγηιξκλμνοπϞρστυωςχθζ{|}\u2020?' \
        + '\u0080\u0081\u0082\u0083\u0084\u0085\u0086\u0087\u0088\u0089\u008Aάὰᾶἀἁἄἅἂἃἆἇᾴᾲᾷᾀᾁᾄᾅᾂᾃᾆ' \
        + '?έὲῢἐἑἔἕἒἓᾇ]??ήὴῆἠἡἤἥἢἣἦἧῄῂῇᾐᾑᾔᾕ' \
        + 'ᾒᾓᾖᾗῳώὼῶὠὡὤὥὢὣὦὧῴῲῷᾠᾡᾤᾥᾢᾣᾦᾧίὶῖἰἱ' \
        + 'ἴἵἲἳἶἷύὺῦὐὑὔὕὒὓὖὗόὸϊὀὁὄὅὂὃῃϚ\u231Fΐῒ?'
assert len( PALM_HEBREW_CHARACTERS ) == 128 and len( PALM_GREEK_CHARACTERS ) == 224


BOOK_TITLE, CHAPTER_TITLE, DESCRIPTION, VERSE_TEXT = 0xFFFF, 0xFFFE, 0xFFFD, 0xFFFC # The special word numbers
FIRST_SPECIAL_NUMBER = 0xFFF0
PALM_FORMATS = { 'i':'add', 'r':'wj', 'b':'bd' }
FORMATTING_CODE_RE = re.compile( r'(\x0e[^\x0e]+\x0e)' )
NEW_LINE_CODES = ( '\n', '\x0en\x0e' )

OPENING_CHARACTERS = '([{-<“‘«'
CLOSING_CHARACTERS = ')]}.,:;?!->”»'
CLOSING_QUOTES_RE = re.compile( r'["\'”’»]+' ) # A quote mark on its own is always a closing one -- opening ones are left on their word
NUMBER_PUNCTUATION_RE = re.compile( r'\d+[:.]\d+|\d{1,3},\d{3}' ) # e.g., 3:16, 2.5, 12,000


def needsPalmDBSpace( words:list[str], nextWord:str ) -> bool:
    """
    Decide whether there should be a space between the last of the given words and the next word.
    """
    if not words: return False
    lastWord, wordBefore = words[-1], words[-2] if len(words) > 1 else ''
    if lastWord[-1] in OPENING_CHARACTERS or nextWord[0] in CLOSING_CHARACTERS or CLOSING_QUOTES_RE.fullmatch( nextWord ): return False
    if '\u2E80' <= lastWord[-1] <= '\u9FFF' or '\u2E80' <= nextWord[0] <= '\u9FFF': return False # Chinese, etc.
    if CLOSING_QUOTES_RE.fullmatch( lastWord ):
        if not wordBefore or wordBefore[-1] in OPENING_CHARACTERS: return False # It must have been an opening quote after all
        if lastWord in ("'",'’') and wordBefore[-1].isalpha() and nextWord in ('s','t','d','m','ll','re','ve'): return False # e.g., Christ's
    if nextWord[0]=='—' and not any( character.isalnum() for character in lastWord ): return False # e.g., Barabbas!"—
    if lastWord in (':','.',',') and NUMBER_PUNCTUATION_RE.fullmatch( f'{wordBefore}{lastWord}{nextWord}' ): return False
    return True
# end of needsPalmDBSpace


def assemblePalmDBText( words:list[str], problems:list[str], strongsLetter:str='', reverseNotes:bool=False, inNote:bool=False ) -> list[str]:
    """
    Put the given words (including the punctuation, notes, and formatting codes) together into USFM paragraphs.

    If strongsLetter is given, notes which are only a number are taken as the Strong's number for the word before.
    Right-to-left files have the digits and letters of the notes backwards.

    Returns a list of strings. Appends any problems to the given list.
    """
    paragraphs:list[str] = []
    pieces:list[str] = []
    textWords:list[str] = [] # The words without any formatting
    openFormats:list[str] = []
    waitingFormats:list[str] = [] # We put the opening markers right before the next word
    lastWordIndex, lastStrongs = None, []

    def closeFormat( marker:str ) -> None:
        """ Also closes and reopens any formats inside it. """
        while True:
            closedMarker = openFormats.pop()
            pieces.append( f"\\{'+' if openFormats or inNote else ''}{closedMarker}*" )
            if closedMarker == marker: break
            waitingFormats.append( closedMarker )

    def endParagraph() -> None:
        nonlocal lastWordIndex
        stillOpen = list( openFormats )
        if openFormats: closeFormat( openFormats[0] )
        if text := ''.join( pieces ).strip(): paragraphs.append( text )
        waitingFormats[:] = stillOpen + [marker for marker in waitingFormats if marker not in stillOpen]
        pieces.clear(); textWords.clear()
        lastWordIndex = None

    index = 0
    while index < len( words ):
        word = words[index]
        index += 1
        if word in NEW_LINE_CODES:
            if inNote: continue
            endParagraph()
        elif word[0] == '\x0e':
            marker = PALM_FORMATS.get( word.strip( '\x0e' ) )
            if marker is None: problems.append( f"unknown formatting code {word!r}" )
            elif marker in waitingFormats: waitingFormats.remove( marker ) # There was nothing inside it
            elif marker in openFormats: closeFormat( marker )
            else: waitingFormats.append( marker )
        elif word == '{' and '}' in words[index:]:
            endIndex = words.index( '}', index )
            noteWords = words[index:endIndex]
            index = endIndex + 1
            noteText = ' '.join( assemblePalmDBText( noteWords, problems, inNote=True ) )
            if reverseNotes: noteText = noteText[::-1]
            if strongsLetter and noteText.isdigit() and lastWordIndex is not None:
                lastStrongs.append( f'{strongsLetter}{int(noteText)}' )
                plus = '+' if openFormats else ''
                pieces[lastWordIndex] = f"\\{plus}w {textWords[-1]}|strong=\"{','.join(lastStrongs)}\"\\{plus}w*"
            elif noteText: pieces.append( f'\\f + \\ft {noteText}\\f*' )
        else:
            if word in ('{','}'): problems.append( f"unmatched {word}" )
            if needsPalmDBSpace( textWords, word ): pieces.append( ' ' )
            for marker in waitingFormats:
                pieces.append( f"\\{'+' if openFormats or inNote else ''}{marker} " )
                openFormats.append( marker )
            waitingFormats.clear()
            pieces.append( word )
            textWords.append( word )
            lastWordIndex, lastStrongs = len(pieces) - 1, []
    if openFormats: problems.append( f"unclosed formatting: {', '.join( openFormats )}" )
    endParagraph()
    return paragraphs
# end of assemblePalmDBText



def isPalmDBBibleFile( filepath ) -> bool:
    """
    Check the database type in the header, because other kinds of files are also named .pdb,
        e.g., debugging symbols, protein structures, and other Palm databases.
    """
    try:
        with open( filepath, 'rb' ) as myFile: return myFile.read( 68 )[60:64] == b'bibl'
    except OSError: return False
# end of isPalmDBBibleFile


def readPalmDBRecords( fileData:bytes ) -> list[bytes]:
    """
    Split the contents of a PDB file into its records.
    """
    numRecords, = struct.unpack_from( '>H', fileData, 76 )
    offsets = [struct.unpack_from( '>I', fileData, 78 + 8*n )[0] for n in range( numRecords )] + [len(fileData)]
    return [fileData[start:end] for start,end in zip( offsets, offsets[1:] )]
# end of readPalmDBRecords



def PalmDBBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | PalmDBBible | int | None':
    """
    Given a folder, search for PDB Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one PDB Bible is found,
        returns the loaded PalmDBBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"PalmDBBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"PalmDBBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"PalmDBBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" PalmDBBibleFileCheck: Looking for files in given {givenFolderName}" )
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

    # See if there's an PalmDBBible project here in this given folder
    numFound = 0
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        if isPalmDBBibleFile( os.path.join( givenFolderName, thisFilename ) ):
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "PalmDBBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            uB = PalmDBBible( givenFolderName, lastFilenameFound[:-4] ) # Remove the end of the actual filename ".PDB"
            if autoLoadBooks: uB.load() # Load and process the file
            return uB
        return numFound

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"PalmDBBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    PalmDBBibleFileCheck: Looking for files in {tryFolderName}" )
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

        # See if there's an PalmDBBible project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            if isPalmDBBibleFile( os.path.join( tryFolderName, thisFilename ) ):
                foundProjects.append( (tryFolderName, thisFilename,) )
                lastFilenameFound = thisFilename
                numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "PalmDBBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            uB = PalmDBBible( foundProjects[0][0], foundProjects[0][1][:-4] ) # Remove the end of the actual filename ".PDB"
            if autoLoadBooks: uB.load() # Load and process the file
            return uB
        return numFound
# end of PalmDBBibleFileCheck



class PalmDBBible( Bible ):
    """
    Class for reading, validating, and converting PalmDBBible files.
    """
    def __init__( self, sourceFolder, givenName, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'PDB Bible object'
        self.objectTypeString = 'PDB'

        # Now we can set our object variables
        self.sourceFolder, self.givenName, self.encoding = sourceFolder, givenName, encoding
        for extension in ( '.PDB', '.pdb', '.Pdb' ):
            self.sourceFilepath = os.path.join( self.sourceFolder, f'{self.givenName}{extension}' )
            if os.access( self.sourceFilepath, os.R_OK ): break

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( f"PalmDBBible: File {self.sourceFilepath!r} is unreadable" )

        self.name = self.givenName
    # end of PalmDBBible.__init__


    def load( self ) -> None:
        """
        Load a single source file and load book elements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )

        loadErrors:list[str] = []
        def logError( errorString:str ) -> None:
            loadErrors.append( errorString )
            logging.error( f"PalmDBBible: {errorString}" )

        def finish() -> None:
            if loadErrors: self.checkResultsDictionary['Load Errors'] = loadErrors
            self.doPostLoadProcessing()

        if not isPalmDBBibleFile( self.sourceFilepath ):
            logError( f"{self.sourceFilepath} isn't a PalmBible+ file" )
            finish(); return
        with open( self.sourceFilepath, 'rb' ) as myFile: # Automatically closes the file when done
            fileData = myFile.read()

        # Read the version details, the list of books, and the lists of words
        try:
            records = readPalmDBRecords( fileData )
            infoRecord = records[0]
            separator = infoRecord[144:145].strip( b'\0' )
            versionAttributes, wordIndexNumber, numWordRecords, numBooks = struct.unpack_from( '>BHHH', infoRecord, 145 )
            isByteShifted, isRightToLeft = not versionAttributes & 2, bool( versionAttributes & 4 )
            bookList = [struct.unpack_from( '>HHH8s32s', infoRecord, 152 + 46*n ) for n in range( numBooks )]

            wordIndexRecord = records[wordIndexNumber]
            wordData = b''.join( records[wordIndexNumber+1 : wordIndexNumber+1+numWordRecords] )
            wordTable:list[bytes|tuple[int,...]] = [b''] # The word numbers start from one
            offset = 0
            for n in range( struct.unpack_from( '>H', wordIndexRecord )[0] ):
                wordLength, numWords, isCompressed, _unused = struct.unpack_from( '>HHBB', wordIndexRecord, 2 + 6*n )
                for _count in range( numWords ):
                    if isCompressed: wordTable.append( struct.unpack_from( f'>{wordLength//2}H', wordData, offset ) )
                    else: wordTable.append( wordData[offset:offset+wordLength] )
                    offset += wordLength
        except (struct.error, IndexError) as err:
            logError( f"{self.sourceFilepath} is damaged: {err}" )
            finish(); return
        if versionAttributes & 1: logging.warning( f"PalmDBBible: {self.sourceFilepath} is marked as copy-protected" )

        # Work out the character set
        filenameLetter, characterTable = self.givenName[:1].lower(), None
        allWordBytes = b'\n'.join( word for word in wordTable if isinstance( word, bytes ) )
        encoding, strongsLetter = self.encoding, ''
        try: allWordBytes.decode( encoding )
        except UnicodeDecodeError:
            if filenameLetter == 'q' and isRightToLeft: characterTable, strongsLetter = bytes( range( 128 ) ).decode( 'ascii' ) + PALM_HEBREW_CHARACTERS, 'H'
            elif filenameLetter == 'z': characterTable, strongsLetter = bytes( range( 32 ) ).decode( 'ascii' ) + PALM_GREEK_CHARACTERS, 'G'
            else:
                encoding = 'cp1252'
                logging.warning( f"PalmDBBible: {self.sourceFilepath} isn't {self.encoding} so will try {encoding}" )

        def decode( someBytes:bytes ) -> str:
            if characterTable: return ''.join( characterTable[value] for value in someBytes ).replace( '\uFEFF', '' )
            return someBytes.decode( encoding, errors='replace' )

        def decodeField( someBytes:bytes ) -> str:
            """ These have a fixed length, so might be cut off in the middle of a character. """
            someBytes = someBytes.split( b'\0' )[0]
            return (decode( someBytes ) if characterTable or someBytes.isascii() else someBytes.decode( encoding, errors='ignore' )).strip()

        words:list[str] = []
        for wordEntry in wordTable:
            if isinstance( wordEntry, tuple ): break # There's only pairs of word numbers from here on
            word = decode( wordEntry )
            if 'Ãƒ' in word: # It was mistakenly converted to UTF-8 more than once
                try: word = word.encode( 'cp1252' ).decode( 'utf-8' ).encode( 'latin-1' ).decode( 'utf-8' )
                except UnicodeError: pass
                logError( f"Badly encoded word {decode( wordEntry )!r} changed to {word!r}" )
            if '\\' in word: # That would cause havoc in USFM
                fixedWord = re.sub( r'\\$', '»', re.sub( r'^\\', '«', word ) ).replace( '\\', '/' )
                logError( f"Backslash in word {word!r} changed to {fixedWord!r}" )
                word = fixedWord
            words.append( word if word == '\n' else word.strip( ' \t\r\0' ) )

        def expandWordNumber( number:int ) -> list[int]:
            """ Convert the number of a pair of words, etc. (which might themselves be pairs) to the numbers of the actual words. """
            if number >= FIRST_SPECIAL_NUMBER or number < len(words): return [number]
            if number >= len(wordTable): raise IndexError( f"word number {number} is too big" )
            result = []
            for smallerNumber in wordTable[number]:
                if isByteShifted and 0x3FF0 <= smallerNumber < 0x4000: smallerNumber |= 0xC000
                if number <= smallerNumber < FIRST_SPECIAL_NUMBER: raise IndexError( f"word {number} contains later word {smallerNumber}" )
                result += expandWordNumber( smallerNumber )
            return result

        # Save the version details
        versionName, versionInfo = decodeField( infoRecord[:16] ), decodeField( infoRecord[16:144] )
        if '{#}' in versionName and not strongsLetter: strongsLetter = '?' # It has Strong's numbers
        self.abbreviation = versionName.replace( '{#}', '' ).strip() or self.givenName
        self.name = versionInfo.split( '\n' )[0].strip() or self.abbreviation
        for settingName,setting in ( ('Abbreviation',self.abbreviation), ('FullName',self.name), ('Description',' '.join( versionInfo.split() )) ):
            if setting: self.settingsDict[settingName] = setting
        if separator not in (b'',b' '): logging.warning( f"PalmDBBible: Ignored unusual word separator {separator!r}" )

        # Now process the books
        numDoubledTitles = 0
        for bookNumber,bookIndexNumber,numBookRecords,shortNameBytes,longNameBytes in bookList:
            shortName, longName = decodeField( shortNameBytes ), decodeField( longNameBytes )
            BBB = getBBBFromPalmDBNumber( bookNumber )
            if BBB is None:
                logError( f"Unknown book number {bookNumber} for {longName or shortName!r}" )
                continue
            if BBB in self.books:
                logError( f"Ignored extra {BBB} book: number {bookNumber} {longName or shortName!r}" )
                continue
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loading {self.name} {BBB}…" )

            # The index gives the running totals: verses per chapter, words before each chapter, then words within the chapter up to the end of each verse
            try:
                indexRecord = records[bookIndexNumber]
                numChapters, = struct.unpack_from( '>H', indexRecord )
                verseTotals = struct.unpack_from( f'>{numChapters}H', indexRecord, 2 )
                chapterStarts = struct.unpack_from( f'>{numChapters}I', indexRecord, 2 + 2*numChapters )
                verseEnds = struct.unpack_from( f'>{verseTotals[-1]}H', indexRecord, 2 + 6*numChapters )
                bookData = b''.join( records[bookIndexNumber+1 : bookIndexNumber+1+numBookRecords] )
            except (struct.error, IndexError) as err:
                logError( f"Damaged index for {BBB} {longName}: {err}" )
                continue
            if isByteShifted: # Every seven bytes has four 14-bit numbers
                wordNumbers = []
                for n in range( 0, len(bookData), 7 ):
                    bits = int.from_bytes( bookData[n:n+7].ljust( 7, b'\0' ), 'big' )
                    wordNumbers += [(bits >> shift) & 0x3FFF for shift in (42,28,14,0)]
                wordNumbers = [number | 0xC000 if number >= 0x3FF0 else number for number in wordNumbers]
            else: wordNumbers = struct.unpack_from( f'>{len(bookData)//2}H', bookData )

            thisBook = BibleBook( self, BBB )
            thisBook.objectNameString = 'Palm Bible Book object'
            thisBook.objectTypeString = 'Palm'
            thisBook.addLine( 'id', f'{bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()} {self.name}' )
            if longName:
                thisBook.addLine( 'h', longName )
                thisBook.addLine( 'toc2', longName )
            if shortName: thisBook.addLine( 'toc3', shortName )
            bookStrongsLetter = ('G' if bos_books_codes_py.is_new_testament_nr( BBB ) else 'H') if strongsLetter == '?' else strongsLetter

            hadBookTitle, needsParagraph = False, True
            waitingHeadings:list[str] = [] # They might be at the end of the verse before
            def addHeadings() -> None:
                nonlocal needsParagraph
                for heading in waitingHeadings:
                    thisBook.addLine( 'r' if re.fullmatch( r'\(.*\d.*\)', heading ) else 's1', heading )
                    needsParagraph = True
                waitingHeadings.clear()

            verseIndex = 0
            for C,(chapterStart,verseTotal) in enumerate( zip( chapterStarts, verseTotals ), start=1 ):
                verseStart = V = 0
                while verseIndex < verseTotal:
                    V += 1
                    problems:list[str] = []

                    # Get the words for this verse and divide them into the different kinds of text
                    verseEnd = verseEnds[verseIndex]
                    verseIndex += 1
                    sections:list[tuple[int,list[str]]] = [(VERSE_TEXT,[])]
                    if chapterStart + verseEnd > len(wordNumbers): problems.append( "is cut off" )
                    try:
                        for wordNumber in wordNumbers[chapterStart+verseStart:chapterStart+verseEnd]:
                            for number in expandWordNumber( wordNumber ):
                                if number >= VERSE_TEXT: sections.append( (number,[]) )
                                elif number >= FIRST_SPECIAL_NUMBER: problems.append( f"unknown special number {number:X}" )
                                elif words[number]: # There might be a formatting code stuck on the front
                                    sections[-1][1].extend( bit for bit in FORMATTING_CODE_RE.split( words[number] ) if bit )
                    except IndexError as err: problems.append( f"has bad data: {err}" )
                    verseStart = max( verseStart, verseEnd )

                    for sectionType,sectionWords in sections:
                        if sectionType == BOOK_TITLE and sectionWords and not hadBookTitle:
                            thisBook.addLine( 'mt1', ' '.join( assemblePalmDBText( sectionWords, problems ) ) )
                            hadBookTitle = True
                    if V == 1:
                        if C==1 and longName and not hadBookTitle: thisBook.addLine( 'mt1', longName )
                        thisBook.addLine( 'c', str(C) )
                        needsParagraph = True

                    hadVerseNumber = False
                    for sectionType,sectionWords in sections:
                        if not sectionWords or sectionType == BOOK_TITLE: continue
                        paragraphs = assemblePalmDBText( sectionWords, problems, bookStrongsLetter, isRightToLeft and bool( characterTable ) )
                        if sectionType == CHAPTER_TITLE:
                            chapterTitle = ' '.join( paragraphs )
                            if not re.fullmatch( rf'(?:.*\D)?{C}', chapterTitle ): thisBook.addLine( 'cl', chapterTitle )
                        elif sectionType == DESCRIPTION: waitingHeadings += paragraphs
                        else: # it's verse text
                            addHeadings()
                            if BBB=='PSA' and V==1 and not hadVerseNumber:
                                titles = []
                                while len(paragraphs) > 1 and (match := re.fullmatch( r'\\bd ((?:(?!\\bd).)+)\\bd\*', paragraphs[0] )):
                                    if titles and titles[-1] == match.group(1): numDoubledTitles += 1 # Seems to be how these files are made
                                    else: titles.append( match.group(1) )
                                    paragraphs.pop( 0 )
                                for title in titles: thisBook.addLine( 'd', title )
                            for paragraph in paragraphs:
                                if not hadVerseNumber:
                                    if needsParagraph: thisBook.addLine( 'p', '' )
                                    thisBook.addLine( 'v', f'{V} {paragraph}' )
                                    hadVerseNumber = True
                                else: thisBook.addLine( 'p' if needsParagraph else 'm', paragraph )
                                needsParagraph = False
                    if not hadVerseNumber: thisBook.addLine( 'v', str(V) )
                    for problem in problems: logError( f"{BBB} {C}:{V} {problem}" )
            addHeadings() # in case there's any after the last verse
            self.stashBook( thisBook )
        if numDoubledTitles: logging.warning( f"PalmDBBible: Dropped the second copy of {numDoubledTitles} Psalm titles" ); countNotKept( 'second copies of Psalm titles', numDoubledTitles )
        finish()
    # end of PalmDBBible.load
# end of PalmDBBible class



def testPB( TUBfilename ) -> None:
    # Crudely demonstrate the PDB Bible class
    from BibleOrgSys.Reference import VerseReferences
    #TUBfolder = Path( '/srv/Bibles/PalmBiblePlus/' ) # Must be the same as below
    TUBfolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PDBTest/' )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Demonstrating the PDB Bible class…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder is {TUBfolder!r} {TUBfilename!r}" )
    ub = PalmDBBible( TUBfolder, TUBfilename )
    ub.load() # Load and process the file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, ub ) # Just print a summary
    for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                        ('OT','DAN','1','21'),
                        ('NT','MAT','3','5'), ('NT','MAT','27','46'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                        ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
        (t, b, c, v) = reference
        if t=='OT' and len(ub)==27: continue # Don't bother with OT references if it's only a NT
        if t=='NT' and len(ub)==39: continue # Don't bother with NT references if it's only a OT
        if t=='DC' and len(ub)<=66: continue # Don't bother with DC references if it's too small
        svk = VerseReferences.SimpleVerseKey( b, c, v )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
        shortText = svk.getShortText()
        try:
            verseText = ub.getVerseText( svk )
        except KeyError:
            verseText = "Verse not available!"
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, shortText, verseText )
# end of testPB


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    #testFolder = Path( '/srv/Bibles/PalmBiblePlus/' )
    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PDBTest/' )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = PalmDBBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PDB TestA1", result1 )
        result2 = PalmDBBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PDB TestA2", result2 )
        result3 = PalmDBBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PDB TestA3", result3 )


    if 1: # specified modules
        single = ( 'HCSB', )
        good = ( 'kjv', 'HCSB', 'CEVUK', 'test', '1974_TB', '2013_AYT', '1985_BIS', 'web', )
        nonEnglish = (  )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: single, good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPDB B{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            testPB( testFilename )
            break


    if 0: # all discovered modules in the test folder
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
                results = pool.map( testPB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPDB C{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testPB( someFolder )
# end of PalmDBBible.briefDemo


def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    #testFolder = Path( '/srv/Bibles/PalmBiblePlus/' )
    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PDBTest/' )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = PalmDBBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PDB TestA1", result1 )
        result2 = PalmDBBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PDB TestA2", result2 )
        result3 = PalmDBBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PDB TestA3", result3 )


    if 1: # specified modules
        single = ( 'HCSB', )
        good = ( 'kjv', 'HCSB', 'CEVUK', 'test', '1974_TB', '2013_AYT', '1985_BIS', 'web', )
        nonEnglish = (  )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: single, good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPDB B{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            testPB( testFilename )


    if 0: # all discovered modules in the test folder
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
                results = pool.map( testPB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPDB C{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testPB( someFolder )
# end of PalmDBBible.fullDemo

if __name__ == '__main__':
    multiprocessing.set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of PalmDBBible.py
