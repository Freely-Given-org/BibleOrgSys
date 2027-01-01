#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# PierceOnlineBible.py
#
# Module handling Larry Pierce's "Online Bible" files
#
# Copyright (C) 2015-2027 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

r"""
Module reading and loading Larry Pierce's Online Bible undocumented binary files,
    and also writing the text files that the program can import.
    NOTE: This is NOT an "online" Bible (but preceded widespread internet)

Files are usually:
    Copyrite.Dat (a text file),
    Text.Dat, TextNdx.Dat, TextOpt.Dat, Tokens.Dat, Version.Dat
    Version.Ext (a text file),
    Xref.Dat, XrefNdx.Dat
Some modules have lower-case filenames.

Only some of the files are needed to get the text:
    Version.Dat has a header and then the (capitalised) most common words and punctuation,
        first in 8-bit characters, and then in 16-bit characters for newer modules.
        It also has a flag for each word to say whether or not the capital letter must always be kept, e.g., David.
    Tokens.Dat (the characters) and XrefNdx.Dat (the word lengths) give the dictionary of all the other words.
    TextNdx.Dat gives the length of each of the 31,102 KJV verses (zero if there's no such verse).
    Text.Dat has the encoded verses: bytes less than 0x80 are control codes (0..4) or common words,
        and otherwise two bytes give an index into the dictionary (or a Strong's number).

The dictionary also includes punctuation, which starts with a space and then a character for the spacing:
    '  ,' has no space before it, ' -(' has no space after it, and ' +-' has no space on either side
    ' +\x1e' only joins the two words, and ' +\x1f' is the end of a (wrapped) line.

The text can contain the following markup:
    {note}   [added words]   \\#Ge 1:1\\ reference   \\italics\\   \@italics\@   \!«Psalm title»\!   <<Psalm title>>


We can't write the binary files, but createOnlineBible() writes an .exp text file, e.g.,
    $$$ Ge 1:1
    In the beginning God created the heaven and the earth.
    $$$ Ge 1:2
    …
    which the user has to import into the program and then compile (on Windows).

    The instructions are at https://onlinebible.net/help/helpeng/source/html/howtoaddbibleversions.htm
        with the formatting codes at https://onlinebible.net/help/helpeng/source/html/formatting_text_in_notes.htm
        and the cross-references at https://onlinebible.net/help/helpeng/source/html/adding_cross_references_to_notes.htm
    Other details (the UTF-8 encoding, line breaks as \&, and section headings inside notes) are from the OnLineBible format
        in BibleMultiConverter (https://github.com/schierlm/BibleMultiConverter),
        and the use of brackets for added words, etc., is from the publisher's own modules.

    The filename must be the same as the name that the user gives the new module, plus .exp
        (and an uncompiled module should start with an underline character).
    NewBkNms.Lst has the names of the books, and goes into the control folder of the new module, e.g., _TEST00
    If the Bible has Strong's numbers, there's a second .exp file which includes them,
        because the user has to select that option when defining the module.

    Codes that aren't in the list above:
        \$heading\$   \!(4:1)\! for the original number of a verse that isn't in the KJV   \& new line
        !! before punctuation that's by itself (otherwise the program reports it as an error)
        #7 for an ordinary number if the text has Strong's numbers

    Limitations:
        Only the 66 books can be exported.
        Only KJV verse numbers are allowed, so any others are added to the end of the last allowed verse (with their own number in front).
        Section headings go into notes, because we don't know of any other place for them.
        Introductions aren't included, and nor are red letters or paragraph breaks between verses.

CHANGELOG:
    2026-12-26 Rewrote the loading code
    2026-12-26 Added export of .exp files
"""
from pathlib import Path
import logging
import os
import re
import struct
import zipfile

import bos_books_codes_py
from usfm_markers_py import USFM_BIBLE_PARAGRAPH_MARKERS

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Formats.theWordBible import makeTheWordBookNameMap
from BibleOrgSys.Formats.YETBible import HEADING_MARKER_RE as SECTION_HEADING_MARKER_RE, IGNORED_MARKER_RE, NOTE_FIELD_RE, REFERENCE_MARKER_RE, findYETTargets
from BibleOrgSys.Internals.InlineMarkup import cleanVerseText, removeOptionalLineBreaks, simplifyStudyNotes, replaceCharacterMarkers, replaceTableCellMarkers
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BibleVersificationSystems import BibleVersificationSystem
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-12-29' # by Claude for RJH
SHORT_PROGRAM_NAME = "PierceOnlineBible"
PROGRAM_NAME = "Pierce Online Bible format handler"
PROGRAM_VERSION = '0.42'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


compulsoryFiles = ( 'VERSION.DAT', 'TEXT.DAT', 'TEXTNDX.DAT', ) # Must be UPPERCASE

NUM_KJV_VERSES = 31_102

# Offsets into Version.Dat
COMMON_WORDS_OFFSET, COMMON_WORDS_END = 0x0d, 0x4db # 10-byte entries
KEEP_CAPITAL_FLAGS_OFFSET = 0x4e4
NON_BIBLE_FLAG_OFFSET = 0x576 # Set for dictionaries, commentaries, etc.
STRONGS_OFFSET_OFFSET = 0x579
HAVE_STRONGS_FLAG_OFFSET = 0x57d
NUM_VERSES_OFFSET = 0x58a
WIDE_COMMON_WORDS_OFFSET = 0x590 # 19-byte entries

FIRST_COMMON_WORD_INDEX, FIRST_DICTIONARY_INDEX = 5, 257

# Control codes in the text
NOTE_CODE, CAPITALISE_CODE, ALL_CAPITALS_CODE, HEADING_CODE = 0, 1, 2, 4 # Three has never been seen
HEADING_CHARACTER = '\x04' # Used in our decoded strings



def readOnlineBibleFile( folder, filename:str ) -> bytes:
    """
    Read a binary file, ignoring the case of the filename.
    """
    for something in os.listdir( folder ):
        if something.lower() == filename.lower():
            return Path( folder, something ).read_bytes()
    raise FileNotFoundError( f"No {filename} in Online Bible folder {folder}" )
# end of readOnlineBibleFile


def isOnlineBibleFolder( folder ) -> bool:
    """
    Is this module a Bible (as opposed to a dictionary, commentary, etc.)?

    NOTE: check_pierce_online in format_discovery.rs does the same.
    """
    try: versionBytes = readOnlineBibleFile( folder, 'Version.Dat' )
    except OSError: return False
    return len(versionBytes) >= WIDE_COMMON_WORDS_OFFSET and versionBytes[0] == 8 \
        and versionBytes[NON_BIBLE_FLAG_OFFSET] == 0 \
        and struct.unpack_from( '<H', versionBytes, NUM_VERSES_OFFSET )[0] == NUM_KJV_VERSES
# end of isOnlineBibleFolder


def decode8bit( someBytes:bytes ) -> str:
    """ Older modules have Windows characters (but a few byte values aren't defined). """
    try: return someBytes.decode( 'cp1252' )
    except UnicodeDecodeError: return someBytes.decode( 'latin-1' )
# end of decode8bit


def PierceOnlineBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | PierceOnlineBible | int | None':
    """
    Given a folder, search for Online Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one Online Bible is found,
        returns the loaded PierceOnlineBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"PierceOnlineBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"PierceOnlineBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"PierceOnlineBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" PierceOnlineBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders = []
    numFound = foundFileCount = 0
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                continue # don't visit these directories
            foundFolders.append( something )
        elif os.path.isfile( somepath ):
            somethingUpper = something.upper()
            if somethingUpper in compulsoryFiles: foundFileCount += 1
    if foundFileCount >= len(compulsoryFiles) and isOnlineBibleFolder( givenFolderName ): # Not a dictionary or commentary, etc.
        numFound = 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "PierceOnlineBibleFileCheck got", numFound, givenFolderName )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            oB = PierceOnlineBible( givenFolderName )
            if autoLoadBooks: oB.load() # Load and process the file
            return oB
        return numFound
    elif foundFileCount and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    numFound = foundFileCount = 0
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"PierceOnlineBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    PierceOnlineBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders = []
        foundFileCount = 0
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    if somethingUpper in compulsoryFiles: foundFileCount += 1
            if foundFileCount >= len(compulsoryFiles) and isOnlineBibleFolder( tryFolderName ):
                foundProjects.append( tryFolderName )
                numFound += 1
        except PermissionError: pass # can't read folder, e.g., system folder
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "PierceOnlineBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            oB = PierceOnlineBible( foundProjects[0] )
            if autoLoadBooks: oB.load() # Load and process the file
            return oB
        return numFound
# end of PierceOnlineBibleFileCheck



class OnlineBibleText:
    """
    Decodes the binary files of one module.
    """
    def __init__( self, folder ) -> None:
        versionBytes = readOnlineBibleFile( folder, 'Version.Dat' )
        self.haveStrongs = versionBytes[HAVE_STRONGS_FLAG_OFFSET] != 0
        self.StrongsOffset, = struct.unpack_from( '<H', versionBytes, STRONGS_OFFSET_OFFSET )

        # Load the common words
        commonWords = []
        for index in range( WIDE_COMMON_WORDS_OFFSET, len(versionBytes), 19 ):
            commonWords.append( versionBytes[index+1:index+1+versionBytes[index]].decode( 'utf-16-le' ) )
        self.isWide = bool( commonWords )
        if not self.isWide:
            for index in range( COMMON_WORDS_OFFSET, COMMON_WORDS_END, 10 ):
                commonWords.append( decode8bit( versionBytes[index+1:index+1+versionBytes[index]] ) )
        self.dictionary:dict[int,str] = {}
        for j,word in enumerate( commonWords ):
            keepCapital = versionBytes[KEEP_CAPITAL_FLAGS_OFFSET+j] != 0
            self.dictionary[FIRST_COMMON_WORD_INDEX+j] = word if keepCapital else word.lower()

        # Load the dictionary, where each word usually starts the same as the previous one
        tokenBytes = readOnlineBibleFile( folder, 'Tokens.Dat' )
        tokenString = tokenBytes.decode( 'utf-16-le', errors='replace' ) if self.isWide else decode8bit( tokenBytes )
        indexBytes = readOnlineBibleFile( folder, 'XrefNdx.Dat' )
        word, tokenIndex, wordIndex = '', 0, FIRST_DICTIONARY_INDEX
        for index in range( 102, len(indexBytes), 102 ): # Skip the header entry
            for lengths in indexBytes[index+3:index+35]:
                if lengths == 0: break
                numCommon, numAdded = lengths >> 5, lengths & 0x1f
                word = word[:numCommon] + tokenString[tokenIndex:tokenIndex+numAdded]
                tokenIndex += numAdded
                self.dictionary[wordIndex] = word
                wordIndex += 1

        # Load the verse index, giving the end of each verse
        indexBytes = readOnlineBibleFile( folder, 'TextNdx.Dat' )
        entrySize = indexBytes[1]
        if entrySize not in (35,51): raise ValueError( f"Unexpected Online Bible TextNdx.Dat entry size {entrySize} in {folder}" )
        self.verseEnds:list[int] = []
        for index in range( entrySize, len(indexBytes), entrySize ): # Skip the header entry
            entry = indexBytes[index:index+entrySize]
            pointer = int.from_bytes( entry[:3], 'little' )
            if entrySize == 35: lengths = list( entry[3:] )
            else: # Two 12-bit numbers in every three bytes
                lengths = []
                for j in range( 3, entrySize, 3 ):
                    pair = int.from_bytes( entry[j:j+3], 'little' )
                    lengths += [pair & 0xfff, pair >> 12]
            for length in lengths: # NOTE: A length of zero is a verse that's not in this Bible
                pointer += length
                self.verseEnds.append( pointer )
        self.textBytes = readOnlineBibleFile( folder, 'Text.Dat' )
    # end of OnlineBibleText.__init__


    def getVerse( self, verseIndex:int ) -> str:
        """
        Given a KJV verse index (from zero), returns the text still containing the Online Bible markup
            (plus a heading character before and after any headings, and with \\nd and \\str fields).

        Returns an empty string if the verse isn't in this Bible.
        """
        verseBytes = self.textBytes[self.verseEnds[verseIndex-1] if verseIndex else 0:self.verseEnds[verseIndex]]
        result, joinNext, capitals = '', True, None
        byteIndex = 0
        while byteIndex < len(verseBytes):
            code = verseBytes[byteIndex]; byteIndex += 1
            if code > 0x7f and byteIndex < len(verseBytes): # It's a two-byte code
                code = (verseBytes[byteIndex] << 7) + (code & 0x7f)
                byteIndex += 1
            if code == NOTE_CODE: continue # The notes also have braces
            if code in (CAPITALISE_CODE,ALL_CAPITALS_CODE): capitals = code; continue
            if code == HEADING_CODE:
                result = result.rstrip( ' ' ) + HEADING_CHARACTER
                joinNext = True
                continue
            if self.haveStrongs and code >= self.StrongsOffset:
                field = f'\\str {code - self.StrongsOffset}\\str*'
                result = f'{result[:-1]}{field} ' if result.endswith( ' ' ) else result + field
                continue
            try: word = self.dictionary[code]
            except KeyError:
                logging.error( f"OnlineBibleText.getVerse: No word {code} for verse index {verseIndex}" )
                continue

            if word.startswith( ' ' ): # It's punctuation
                spacing, text = word[1:2], word[2:]
                if text == '\x1e': joinNext = True; continue
                if text == '\x1f': # End of line
                    if not joinNext: result += ' '
                    joinNext = True
                    continue
                text = text.replace( '!!', '' ).replace( '\x1f', '' ).replace( '\x1c', '' ) # Codes for wrapping lines
                if spacing == '-': # Opening
                    result += ('' if joinNext else ' ') + text
                    joinNext = True
                else:
                    if spacing == ' ': result = result.rstrip( ' ' ) # Closing
                    result += text
                    joinNext = spacing=='+' and not ( len(text)>1 and re.search( r"""([,;:?!]|(?<!\.)\.)['"’”)\]>}]*$""", text ) )
            else: # It's a normal word
                if capitals == CAPITALISE_CODE: word = word[:1].upper() + word[1:]
                elif capitals == ALL_CAPITALS_CODE:
                    word = f'\\nd {word.capitalize()}\\nd*' if word.lower() in ('lord','god') else word.upper()
                capitals = None
                if re.match( r'#\d', word ): word = word[1:] # It's just a number
                result += ('' if joinNext else ' ') + word
                joinNext = False
        return result.strip()
    # end of OnlineBibleText.getVerse
# end of OnlineBibleText class



NOTE_RE = re.compile( r'\{([^{}]*)\}' )
REFERENCE_RE = re.compile( r'\\\\#(?:/\w+ )?(.*?)\\\\' )
CROSS_REFERENCE_NOTE_RE = re.compile( r'\\\\#(?:/\w+ )?([^\\]*)\\\\' )
PSALM_TITLE_RE = re.compile( r'(?:\\!)?(?:«(.*?)»|<<(.*?)>>)(?:\\!)? *' )
HEADING_RE = re.compile( f'{HEADING_CHARACTER}+([^{HEADING_CHARACTER}]*){HEADING_CHARACTER} *' )
HEBREW_LETTER_RE = re.compile( r'[A-Z]{2,7}\.?' ) # For Psalm 119
# But not translators' notes in the text, e.g., [that is, Confusion]
ADDED_RE = re.compile( r'(?<!\[)\[(?!(?:that is|or),|\[)([^\[\]]*)\](?!\])', re.IGNORECASE )
NUMBERED_CALLER_RE = re.compile( r' ?\{(\d+)\}' )

def removeFormatting( text:str ) -> str:
    """ Change italics to USFM, and remove any other formatting codes. """
    text = re.sub( r'\\\\(?:[*†]|II)\\\\ ?', lambda match: ' ' if match.group(0).endswith( ' ' ) else '', text ) # Note callers and heading codes
    text = re.sub( r'\\\\([a-z]?)\\\\; #', r'\1; #', text ) # Badly-formed list of references, e.g., 1b
    text = REFERENCE_RE.sub( r'\1', text )
    text = re.sub( r'#(?:/\w+ )?(?=[1-3]?[A-Z][a-z])', '', text ) # Other references
    text = re.sub( r'\\\\([^\\]+)\\\\', r'\\it \1\\it*', text )
    text = re.sub( r'\\([@%])([^\\]+)\\\1', r'\\it \2\\it*', text )
    text = re.sub( r'\\(?:\\|[!@%&])', '', text )
    return re.sub( r'  +', ' ', text )
# end of removeFormatting


def convertNote( note:str, C:str, V:str ) -> str:
    """
    Convert the contents of an Online Bible note to a USFM footnote or cross-reference.
    """
    note = note.strip()
    if (match := CROSS_REFERENCE_NOTE_RE.fullmatch( note )):
        return f'\\x + \\xo {C}:{V} \\xt {match.group(1).strip()}\\x*'
    note = re.sub( r'\\str \d+\\str\*', '', note ) # Strong's numbers aren't expected inside notes
    note = removeFormatting( note ).replace( '\\nd ', '\\+nd ' ).replace( '\\nd*', '\\+nd*' ) \
                                    .replace( '\\it ', '\\+it ' ).replace( '\\it*', '\\+it*' )
    if (match := re.match( r'\[([^\[\]]+:)\] *', note )): # The words that the note is about
        note = f'\\fq {match.group(1)} \\ft {note[match.end():]}'
    else: note = f'\\ft {note}'
    note = re.sub( r'\[([^\[\]]*)\]( *)', r'\\fqa \1\2\\ft ', note )
    note = re.sub( r'(?:\\ft +)+(?=\\f)|\\ft *$', '', note ).strip()
    return f'\\f + \\fr {C}:{V} {note}\\f*'
# end of convertNote


def convertText( text:str, C:str, V:str ) -> str:
    """
    Convert some Online Bible text to USFM (without any newline markers).
    """
    # Some modules have {1} in the text and then have {1) First note 2) Second note} at the end of the verse
    callers = set( NUMBERED_CALLER_RE.findall( text ) )
    if callers and (match := re.search( r'\{(1\).*)\}$', text )):
        pieces = re.split( r'(?:^|(?<=[\s\])]))(\d+)\) ', match.group(1) )[1:]
        numberedNotes = dict( zip( pieces[0::2], pieces[1::2] ) )
        if set( numberedNotes ) == callers:
            text = text[:match.start()].rstrip()
            def replaceCaller( match ) -> str:
                """ The note goes straight after the previous word, and each note is only used once. """
                note = numberedNotes.pop( match.group(1), None )
                return '' if note is None else f'{{{note}}}'
            text = NUMBERED_CALLER_RE.sub( replaceCaller, text ).lstrip()

    # Now convert the notes (but keep them separate until we've done the rest)
    notes = []
    def saveNote( match ) -> str:
        notes.append( convertNote( match.group(1), C, V ) )
        return '\x00' + ( ' ' if match.group(0).endswith( ' ' ) else '' )
    text = re.sub( rf' ?{NOTE_RE.pattern} ?', saveNote, text )

    text = removeFormatting( text ).replace( '\xa0', ' ' )
    def nestField( match ) -> str:
        return '\\add ' + re.sub( r'\\(nd|str|it)\b', r'\\+\1', match.group(1) ) + '\\add*'
    text = ADDED_RE.sub( nestField, text )
    text = re.sub( r' ?\[\[Selah(\.?)$', r' \\qs Selah\1\\qs*', text )
    for note in notes: text = text.replace( '\x00', note, 1 )
    return text.strip()
# end of convertText



class PierceOnlineBible( Bible ):
    """
    Class for reading, validating, and converting Online Bible files.

    KJV OT has 23,145 verses, NT has 7,957 verses, total 31,102 verses.
    """
    def __init__( self, sourceFolder, encoding=None ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'Online Bible object'
        self.objectTypeString = 'OLB'

        # Now we can set our object variables
        self.sourceFolder, self.encoding = sourceFolder, encoding

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFolder, os.R_OK ):
            logging.critical( f"PierceOnlineBible: Folder {self.sourceFolder!r} is unreadable" )
    # end of PierceOnlineBible.__init__


    def loadMetadata( self ) -> None:
        """
        Version.Ext contains lines of text (usually eight).
        """
        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['Online'] = {}
        try: metadataBytes = readOnlineBibleFile( self.sourceFolder, 'Version.Ext' )
        except FileNotFoundError:
            logging.warning( f"PierceOnlineBible: No Version.Ext metadata file in {self.sourceFolder}" )
            return
        if self.encoding: text = metadataBytes.decode( self.encoding, errors='replace' )
        else:
            try: text = metadataBytes.decode( 'utf-8-sig' )
            except UnicodeDecodeError: text = decode8bit( metadataBytes )
        for fieldName,line in zip( ('Abbreviation','VersificationScheme','LongName','Copyright'), text.splitlines() ):
            if line.strip(): self.suppliedMetadata['Online'][fieldName] = line.strip()
        self.applySuppliedMetadata( 'Online' ) # Copy some to self.settingsDict
    # end of PierceOnlineBible.loadMetadata


    def load( self ) -> None:
        """
        Load the compressed data file and import book elements.
        """
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nLoading from {self.sourceFolder}…" )
        self.loadMetadata()
        moduleText = OnlineBibleText( self.sourceFolder )

        isEnglish = {'the','and','that'} <= set( moduleText.dictionary.values() )
        BOS = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )
        bookVerses:dict[str,list[tuple[str,str,str]]] = {}
        for verseIndex in range( min( NUM_KJV_VERSES, len(moduleText.verseEnds) ) ):
            BBB, C, V = BOS.convertAbsoluteVerseNumber( verseIndex+1 )
            bookVerses.setdefault( BBB, [] ).append( (C, V, moduleText.getVerse( verseIndex )) )

        for BBB,verses in bookVerses.items():
            if not any( text for _C,_V,text in verses ): continue # e.g., the OT books if it's only a NT
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loading {BBB}…" )
            thisBook = BibleBook( self, BBB )
            thisBook.objectNameString = 'Online Bible Book object'
            thisBook.objectTypeString = 'Online Bible'
            thisBook.addLine( 'id', f'{bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()} {self.abbreviation or self.name}' )
            if isEnglish: # Online Bible modules don't contain any book names
                bookName = bos_books_codes_py.get_english_name_nr( BBB )
                for marker in ('h','toc2','mt1'): thisBook.addLine( marker, bookName )
            currentC = None
            for C,V,text in verses:
                if C != currentC:
                    thisBook.addLine( 'c', C )
                    currentC = C
                if not text: logging.warning( f"PierceOnlineBible: No text for {self.abbreviation} {BBB} {C}:{V}" )
                self.__addVerse( thisBook, BBB, C, V, text )
            self.stashBook( thisBook )

        self.doPostLoadProcessing()
    # end of PierceOnlineBible.load


    def __addVerse( self, thisBook, BBB:str, C:str, V:str, text:str ) -> None:
        """
        Add the lines for one verse, including any headings that are included with it.
        """
        isStart, needsParagraph = True, V=='1'
        def addText( someText:str ) -> None:
            """ Add the verse number or else a new paragraph after a heading in the middle of a verse. """
            nonlocal isStart, needsParagraph
            converted = convertText( someText, C, V )
            if isStart:
                if needsParagraph: thisBook.addLine( 'p', '' )
                thisBook.addLine( 'v', f'{V} {converted}'.rstrip() )
            elif converted: thisBook.addLine( 'p', converted )
            isStart = needsParagraph = False

        index = 0
        for match in HEADING_RE.finditer( text ):
            if text[index:match.start()].strip(): addText( text[index:match.start()] )
            references = []
            def saveReference( noteMatch ) -> str:
                if noteMatch.group(1).startswith( '[' ): return noteMatch.group(0) # It's a normal note about the heading
                references.append( removeFormatting( noteMatch.group(1) ).strip() )
                return ''
            heading = convertText( NOTE_RE.sub( saveReference, match.group(1) ), C, V )
            if heading: thisBook.addLine( 's1', heading )
            for reference in references: thisBook.addLine( 'r', reference )
            needsParagraph = True
            index = match.end()
        text = text[index:]

        if BBB=='PSA' and isStart and (match := PSALM_TITLE_RE.match( text )):
            title = match.group(1) or match.group(2)
            if C=='119' and HEBREW_LETTER_RE.fullmatch( title ): thisBook.addLine( 'qa', title )
            else: thisBook.addLine( 'd', convertText( title, C, V ) )
            needsParagraph = True
            text = text[match.end():]

        # Any others are colophons, e.g., "Written to the Romans from Corinthus" at the end of Romans
        colophons = []
        def saveColophon( match ) -> str: colophons.append( match.group(1) or match.group(2) ); return ''
        text = PSALM_TITLE_RE.sub( saveColophon, text )
        addText( text )
        for colophon in colophons:
            if colophon.startswith( '[' ) and colophon.endswith( ']' ): colophon = colophon[1:-1] # Not in the original
            thisBook.addLine( 'cls', convertText( colophon, C, V ) )
    # end of PierceOnlineBible.__addVerse
# end of PierceOnlineBible class



# The rest of the file is for exporting

ONLINE_BIBLE_BOOK_ABBREVIATIONS = { 'GEN':'Ge', 'EXO':'Ex', 'LEV':'Le', 'NUM':'Nu', 'DEU':'De', 'JOS':'Jos', 'JDG':'Jud',
                    'RUT':'Ru', 'SA1':'1Sa', 'SA2':'2Sa', 'KI1':'1Ki', 'KI2':'2Ki', 'CH1':'1Ch', 'CH2':'2Ch',
                    'EZR':'Ezr', 'NEH':'Ne', 'EST':'Es', 'JOB':'Job', 'PSA':'Ps', 'PRO':'Pr', 'ECC':'Ec',
                    'SNG':'So', 'ISA':'Isa', 'JER':'Jer', 'LAM':'La', 'EZE':'Eze', 'DAN':'Da', 'HOS':'Ho',
                    'JOL':'Joe', 'AMO':'Am', 'OBA':'Ob', 'JNA':'Jon', 'MIC':'Mic', 'NAH':'Na', 'HAB':'Hab',
                    'ZEP':'Zep', 'HAG':'Hag', 'ZEC':'Zec', 'MAL':'Mal',
                    'MAT':'Mt', 'MRK':'Mr', 'LUK':'Lu', 'JHN':'Joh', 'ACT':'Ac', 'ROM':'Ro',
                    'CO1':'1Co', 'CO2':'2Co', 'GAL':'Ga', 'EPH':'Eph', 'PHP':'Php', 'COL':'Col',
                    'TH1':'1Th', 'TH2':'2Th', 'TI1':'1Ti', 'TI2':'2Ti', 'TIT':'Tit', 'PHM':'Phm',
                    'HEB':'Heb', 'JAM':'Jas', 'PE1':'1Pe', 'PE2':'2Pe',
                    'JN1':'1Jo', 'JN2':'2Jo', 'JN3':'3Jo', 'JDE':'Jude', 'REV':'Re' } # In order
ONLINE_BIBLE_ABBREVIATION_LIST = list( ONLINE_BIBLE_BOOK_ABBREVIATIONS.values() )

# Private characters are used for the codes while the text is being changed
BOLD_CHARACTER, ITALIC_CHARACTER, SMALL_CAPS_START, SMALL_CAPS_END, STRONGS_START, STRONGS_END = '\uF8E0', '\uF8E1', '\uF8E2', '\uF8E3', '\uF8E4', '\uF8E5'
FIRST_NOTE_CHARACTER, NUM_NOTE_CHARACTERS = 0xE000, 0x1800
BOLD_CODES, ITALIC_CODES = (BOLD_CHARACTER,BOLD_CHARACTER), (ITALIC_CHARACTER,ITALIC_CHARACTER)
ONLINE_BIBLE_NOTE_FORMATS = { 'nd':((SMALL_CAPS_START,SMALL_CAPS_END),), **{ marker:(ITALIC_CODES,) for marker in ('it','em','bdit','tl','bk') } }
ONLINE_BIBLE_HEADING_FORMATS = { 'nd':ONLINE_BIBLE_NOTE_FORMATS['nd'], 'add':(('[',']'),) }
ONLINE_BIBLE_FORMATS = { **ONLINE_BIBLE_NOTE_FORMATS, 'add':(('[',']'),), 'bd':(BOLD_CODES,), 'bdit':(BOLD_CODES,ITALIC_CODES),
                    **{ marker:(ITALIC_CODES,) for marker in ('it','em','sls','tl','bk','qs','dc') } }

STRONGS_ATTRIBUTE_RE = re.compile( r'\b(?:x-)?strong="([^"]*)"' )
STRONGS_VALUE_RE = re.compile( r'(?<![A-Za-z0-9])([HG]?) ?(\d+)[A-Za-z]?(?![\d:])' )
MAX_HEBREW_STRONGS, MAX_GREEK_STRONGS = 8674, 5624 # Higher numbers are used for verb tenses, etc.


def getStrongsNumbers( value:str, isNT:bool ) -> list[int]:
    """
    Get the numbers from a Strong's attribute, e.g., 'H1254a' or 'b:H7225' or 'G2316 G3588'.

    The Online Bible works out whether they're Hebrew or Greek from the testament, so any from the other one are left out,
        as are any numbers that aren't really Strong's (e.g., for Hebrew prefixes).
    But numbers without an H or G are from an Online Bible module, so they're always kept (as some are for verb tenses, etc.).
    """
    results = []
    for match in STRONGS_VALUE_RE.finditer( value ):
        digits = match.group(2)
        if not match.group(1):
            results.append( int( digits ) )
            continue
        if (match.group(1)=='G') != isNT: continue
        if isNT and len(digits)==5: # e.g., unfoldingWord has G30560 for 3056, but G41775 for a word without a real Strong's number
            if digits[-1] != '0': continue
            digits = digits[:-1]
        number = int( digits )
        if 0 < number <= (MAX_GREEK_STRONGS if isNT else MAX_HEBREW_STRONGS): results.append( number )
    return results
# end of getStrongsNumbers


def getExtraStrongsNumbers( extra, isNT:bool ) -> list[int]:
    """ Get the numbers from an extra, e.g., 'God|strong="H430"' or just '430'. """
    if extra.getType() == 'str': return getStrongsNumbers( extra.getText(), isNT )
    if extra.getType() == 'ww' and (match := STRONGS_ATTRIBUTE_RE.search( extra.getText() )): return getStrongsNumbers( match.group(1), isNT )
    return []
# end of getExtraStrongsNumbers


def cleanOnlineBibleText( text:str, formats:dict ) -> str:
    """
    Convert text with USFM character formatting to our private characters (and [added words]),
        and change any other characters that the Online Bible would take as codes.
    """
    text = cleanVerseText( text )
    if '\\t' in text: text = replaceTableCellMarkers( text )[0] # There's no tables, so we just write the text of the cells
    text = removeOptionalLineBreaks( text )
    text = text.replace( '{', '[' ).replace( '}', ']' ).replace( '|', '¦' ).replace( '¶', '' ) # Would be footnotes or variants (and some Bibles use braces for added words)
    text = replaceCharacterMarkers( text, formats ).replace( '\\', '/' ).replace( '$$$', '$' )
    text = re.sub( f'{SMALL_CAPS_START}([^{SMALL_CAPS_END}]*){SMALL_CAPS_END}', lambda match: match.group(1).upper(), text ) # e.g., LORD
    # The brackets and codes should be next to the words
    text = re.sub( rf'\[(\s*)([^\[\]]*?)(\s*)\]', lambda match: f'{match.group(1)}[{match.group(2)}]{match.group(3)}' if match.group(2) else match.group(1), text )
    for character in (BOLD_CHARACTER,ITALIC_CHARACTER):
        text = re.sub( f'{character}(\\s*)([^{character}]*?)(\\s*){character}',
                        lambda match: f'{match.group(1)}{character}{match.group(2)}{character}{match.group(3)}' if match.group(2) else match.group(1), text )
    return ' '.join( text.split() )
# end of cleanOnlineBibleText


def linkOnlineBibleReferences( text:str, BBB:BookCode, bookNameMap:dict[str,int] ) -> str:
    """
    Change the references in the text, e.g., 'Ps 90:2; Jes 40:21-22; 41:3', to links with the program's own abbreviations,
        e.g., '\\\\#Ps 90:2; Isa 40:21-22; 41:3\\\\'.
    Any that we can't understand (or aren't in the 66 books) are left as they are.
    """
    pieces, separator, isLinked = [], '', False
    previousBook = previousC = None # In the same link
    for part,target in findYETTargets( text, BBB, bookNameMap ):
        reference = None
        if target:
            positions = [(position>>16, (position>>8) & 0xff, position & 0xff) for position in map( int, target.split( '-' ) )]
            bookIndex, C, V = positions[0]
            if bookIndex < len(ONLINE_BIBLE_ABBREVIATION_LIST):
                if not isLinked: previousBook = previousC = None
                if bookIndex != previousBook: reference = f'{ONLINE_BIBLE_ABBREVIATION_LIST[bookIndex]} {C}:{V}'
                elif C == previousC and ',' in separator: reference = str( V )
                else: reference = f'{C}:{V}'
                previousBook, previousC = bookIndex, positions[-1][1]
                if len(positions) > 1: reference += f'-{positions[1][2]}' if positions[1][1]==C else f'-{positions[1][1]}:{positions[1][2]}'
        elif re.fullmatch( r'\s*[;,]\s*', part ):
            separator = part
            continue
        if reference:
            comment = match.group(0) if (match := re.search( r'\s*\([^()]*\)\s*\.?\s*$', part )) else '' # e.g., Isa 40:3 (LXX)
            if not comment and part.rstrip().endswith( '.' ): reference += '.' # The publisher puts this inside the link
            pieces.append( f'{separator}{reference}' if isLinked else f'{separator}\\\\#{reference}' )
            if comment: pieces.append( f'\\\\{comment.rstrip()}' )
            isLinked = not comment
        else:
            pieces.append( ( '\\\\' if isLinked else '' ) + separator + part )
            isLinked = False
        separator = ''
    return ''.join( pieces ) + ( '\\\\' if isLinked else '' ) + separator.rstrip()
# end of linkOnlineBibleReferences


def createOnlineBibleNote( noteText:str, BBB:BookCode, bookNameMap:dict[str,int] ) -> str:
    """
    Convert the text of a USFM footnote or cross-reference, e.g., '+ \\fr 1:3 \\fq light \\ft Or, \\fqa lamp',
        to the contents of an Online Bible note, e.g., '[light:] Or, [lamp]'.
    """
    noteText = re.sub( r'^\s*\S+\s+(?=\\)', '', simplifyStudyNotes( noteText ) ) # Remove the caller
    fields = NOTE_FIELD_RE.split( noteText ) # Text, then marker, ending, text, marker, ending, text…
    result = ''
    for marker,ending,text in zip( ['']+fields[1::3], ['']+fields[2::3], fields[0::3] ):
        if ending == '*': marker = ''
        if marker in ('fr','xo'): continue # The note is already in the verse
        startSpace, endSpace = ' ' if text[:1].isspace() else '', ' ' if text[-1:].isspace() else ''
        if marker == 'xt':
            text, _bar, link = text.partition( '|' )
            text = cleanOnlineBibleText( text, ONLINE_BIBLE_NOTE_FORMATS )
            linkedText = linkOnlineBibleReferences( text, BBB, bookNameMap )
            if link and '\\\\#' not in linkedText: # The original text wasn't a full reference
                linkedLink = linkOnlineBibleReferences( link.strip(), BBB, bookNameMap )
                if '\\\\#' in linkedLink: linkedText = f'{text} ({linkedLink})'
            text = linkedText
        else:
            text = cleanOnlineBibleText( text, ONLINE_BIBLE_NOTE_FORMATS )
            if text and marker in ('fq','fqa','fk','xq','xk'):
                isHeadword = marker in ('fq','fk') and not result.strip() # The words that the note is about
                match = re.fullmatch( r'(.*?)([\s,;:.]*)' if isHeadword else r'(.*?)([\s,;:]*)', text )
                if match.group(1) and '[' not in match.group(1):
                    if isHeadword: text = f'[{match.group(1)}:]'
                    else: text = f'[{match.group(1)}]{match.group(2)}'
        if text: result += f'{startSpace}{text}{endSpace}'
        elif result: result += endSpace
    return ' '.join( result.split() )
# end of createOnlineBibleNote


ONLINE_BIBLE_CODE_RE = re.compile( r'\\\\#[^\\]*\\\\|\\!\([^()]*\)\\!|\\[\\@$&!]|\n' )

def finishOnlineBibleVerse( text:str, notes:list[str], includeStrongs:bool ) -> str:
    """
    Replace all of our private characters with the Online Bible codes and the notes.
    """
    noteClass = f'[{chr( FIRST_NOTE_CHARACTER )}-{chr( FIRST_NOTE_CHARACTER+NUM_NOTE_CHARACTERS-1 )}]'
    # Any punctuation goes in front of the note, e.g., word, {note} next word
    text = re.sub( rf'((?:\s*{noteClass})+)((?:[,.;:!?)\]’”…{BOLD_CHARACTER}{ITALIC_CHARACTER}]|»(?!\\!))+)(?!\w)', r'\2\1', text )
    if includeStrongs:
        # Don't put numbers in the middle of words, e.g., days 3117' or LORD 3068's
        text = re.sub( rf"(?<=\w)((?:{STRONGS_START}\d+{STRONGS_END})+)(['’-]?\w+(?!\w|{STRONGS_START})|['’](?!\w))", r'\2\1', text )
        # The same with Strong's numbers and closing codes, e.g., [word] 853.
        text = re.sub( rf'((?:{STRONGS_START}\d+{STRONGS_END})+)([\]{BOLD_CHARACTER}{ITALIC_CHARACTER}])(?!\w)', r'\2\1', text )
    for j,note in enumerate( notes ): text = text.replace( chr( FIRST_NOTE_CHARACTER+j ), f' {{{note}}} ' )
    text = text.replace( '} »\\!', '}»\\!' ) # At the end of a Psalm title
    if includeStrongs:
        def markNumber( match ) -> str:
            """ Numbers with internal punctuation, e.g., 4:1 or 2,172, are never taken as Strong's numbers. """
            return match.group(0) if re.search( r'\d[.,:]\d', match.group(0) ) else re.sub( r'(?<!\d)(?=\d)', '#', match.group(0) )
        parts, index = [], 0
        protectedRE = re.compile( rf'{ONLINE_BIBLE_CODE_RE.pattern}|{STRONGS_START}\d+{STRONGS_END}' )
        for match in protectedRE.finditer( text ):
            parts += [re.sub( r'\d+(?:[.,:-]\d+)*', markNumber, text[index:match.start()] ), match.group(0)]
            index = match.end()
        text = ''.join( parts ) + re.sub( r'\d+(?:[.,:-]\d+)*', markNumber, text[index:] )
        text = re.sub( rf'{STRONGS_END}(?=\w)', f'{STRONGS_END} ', text )
        text = re.sub( f'{STRONGS_END}?{STRONGS_START}', ' ', text ).replace( STRONGS_END, '' )
    text = text.replace( BOLD_CHARACTER, '\\\\' ).replace( ITALIC_CHARACTER, '\\@' )

    lines = []
    for line in text.split( '\n' ):
        words = []
        for word in line.split():
            # Punctuation by itself would be reported as an "orphan token"
            leftover = ONLINE_BIBLE_CODE_RE.sub( '', word )
            if leftover and not any( character.isalnum() for character in leftover ) and not re.fullmatch( r'[{}]+', leftover ):
                prefix = re.match( r'(?:\\[\\@$&!]|\{)*', word ).group(0)
                word = f'{prefix}!!{word[len(prefix):]}'
            words.append( word )
        line = re.sub( r'^\\& ', r'\\&', ' '.join( words ) )
        if line: lines.append( line )
    result = '\n'.join( lines )
    result = re.sub( r'\{ ', '{', re.sub( r' \}', '}', result ) )
    return re.sub( r'(?:\n\\&)+$', '', result )
# end of finishOnlineBibleVerse


def getOnlineBibleVerses( BBB:BookCode, bookObject, numVersesList:list[int], bookNameMap:dict[str,int], includeStrongs:bool, unhandledMarkers:set[str] ) -> dict[tuple[int,int],str]:
    """
    Get the text for each verse in a book.

    numVersesList has the number of verses in each chapter that the Online Bible will accept.

    Returns a dictionary with (chapterNumber,verseNumber) keys (but not necessarily in order).
    """
    isNT = list( ONLINE_BIBLE_BOOK_ABBREVIATIONS ).index( BBB ) >= 39
    verses:dict[tuple[int,int],tuple[list[str],list[str]]] = {} # Lists of text pieces and of notes for each verse
    chapterNumber = 0 # Still in the introduction
    currentKey = None
    label = '' # The original verse number, if it needs to be displayed in the text
    pendingHeadings:list[str] = []
    pendingTitles:list[tuple[str,list[str]]] = [] # Each with its own notes
    pendingBreak = False

    def getKey( verseNumber:int ) -> tuple[int,int]:
        """ If the verse isn't in the KJV, returns the key for the last one that is. """
        if chapterNumber > len(numVersesList): return len(numVersesList), numVersesList[-1]
        return chapterNumber, min( verseNumber, numVersesList[chapterNumber-1] )

    def insertExtras( entry, saveNote ) -> str:
        """ Returns the adjusted text with the codes from saveNote for any notes, and any Strong's numbers after their words. """
        text = entry.getAdjustedText() or ''
        for extra in reversed( list( entry.getExtras() or () ) ):
            if extra.getType() in ('fn','en','xr'): code = saveNote( createOnlineBibleNote( extra.getText(), BBB, bookNameMap ) )
            elif includeStrongs: code = ''.join( f'{STRONGS_START}{number}{STRONGS_END}' for number in getExtraStrongsNumbers( extra, isNT ) )
            else: continue
            text = f'{text[:extra.getIndex()]}{code}{text[extra.getIndex():]}'
        return text

    def addText( entry ) -> None:
        nonlocal label, pendingBreak
        pieces, notes = verses.setdefault( currentKey, ([],[]) )
        def saveNote( note:str ) -> str:
            if not note or len(notes) >= NUM_NOTE_CHARACTERS: return ''
            notes.append( note )
            return chr( FIRST_NOTE_CHARACTER+len(notes)-1 )
        text = ''
        if entry is not None:
            text = cleanOnlineBibleText( insertExtras( entry, saveNote ), ONLINE_BIBLE_FORMATS )
            if not text: return
        if pendingBreak and pieces: pieces.append( '\n\\&' )
        pendingBreak = False
        pieces += [saveNote( heading ) for heading in pendingHeadings]
        if label: pieces.append( label )
        for title,titleNotes in pendingTitles:
            noteCodes = { FIRST_NOTE_CHARACTER+j:saveNote( note ) for j,note in enumerate( titleNotes ) }
            pieces.append( f'\\!«{title.translate( noteCodes )}»\\!' )
        if text: pieces.append( text )
        pendingHeadings.clear(); pendingTitles.clear(); label = ''

    for entry in bookObject._processedLines:
        marker, text = entry.getMarker(), entry.getAdjustedText() or ''
        if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker in ('c#','c~','v=','vp#'): continue

        if marker == 'c':
            if pendingTitles: addText( None ) # There was no following verse
            match = re.match( r'\d+', text.strip() )
            if match and int( match.group() ) > 0:
                chapterNumber, label, pendingBreak = int( match.group() ), '', False
                currentKey = getKey( 1 ) # Any text before the first verse goes there too
                if chapterNumber > len(numVersesList):
                    logging.warning( f"toOnlineBible: {BBB} chapter {chapterNumber} isn't in the KJV so it's appended to {currentKey[0]}:{currentKey[1]}" )
            else: logging.error( f"toOnlineBible: Bad chapter number in {BBB}: {text!r}" )
        elif chapterNumber == 0: pass # Ignore the book headers and introduction
        elif marker == 'v':
            V = text.strip()
            match = re.match( r'\d+', V )
            if match:
                verseNumber = max( 1, int( match.group() ) )
                currentKey = getKey( verseNumber )
                needsLabel = V != str( currentKey[1] ) or currentKey[0] != chapterNumber
            else:
                logging.error( f"toOnlineBible: Bad verse number in {BBB} {chapterNumber}: {V!r}" )
                needsLabel = bool( V )
            label = f'\\!({chapterNumber}:{V})\\!' if needsLabel else '' # e.g., for a verse range
        elif SECTION_HEADING_MARKER_RE.fullmatch( marker ):
            headingNotes = []
            def saveHeadingNote( note:str ) -> str:
                if not note: return ''
                headingNotes.append( note )
                return chr( FIRST_NOTE_CHARACTER+len(headingNotes)-1 )
            heading = cleanOnlineBibleText( insertExtras( entry, saveHeadingNote ), ONLINE_BIBLE_HEADING_FORMATS )
            if marker in ('d','qa'):
                if heading: pendingTitles.append( (heading,headingNotes) ) # Psalm titles, etc., go in the text
            else: # It goes into a note, so any other notes have to go after it
                heading = re.sub( f'{STRONGS_START}[0-9]+{STRONGS_END}|[{chr( FIRST_NOTE_CHARACTER )}-{chr( FIRST_NOTE_CHARACTER+NUM_NOTE_CHARACTERS-1 )}]', '', heading )
                if heading: pendingHeadings.append( f'\\${heading}\\$' )
                pendingHeadings += reversed( headingNotes )
        elif REFERENCE_MARKER_RE.fullmatch( marker ):
            references = cleanOnlineBibleText( text, ONLINE_BIBLE_NOTE_FORMATS )
            if re.fullmatch( r'\((?:[^()]|\([^()]*\))*\)|\[[^\[\]]*\]', references ): references = references[1:-1].strip()
            if references: pendingHeadings.append( linkOnlineBibleReferences( references, BBB, bookNameMap ) )
        elif IGNORED_MARKER_RE.fullmatch( marker ) or marker == 'nb': pass
        else:
            if marker in USFM_BIBLE_PARAGRAPH_MARKERS or marker in ('b','pb') or marker.startswith( ('q','li','lh','lf','tr') ): pendingBreak = True
            elif marker not in ('v~','p~','XXXp~') and text: unhandledMarkers.add( marker ) # but still keep the text
            if text or entry.getExtras(): addText( entry ) # Some verses only have a footnote, e.g., ACT 8:37
    if pendingTitles and currentKey: addText( None ) # e.g., at the end of Habakkuk

    results = {}
    for key,(pieces,notes) in verses.items():
        if (text := finishOnlineBibleVerse( ' '.join( pieces ), notes, includeStrongs )): results[key] = text
    return results
# end of getOnlineBibleVerses


def haveStrongsNumbers( BibleObject ) -> bool:
    """ Do any of the words in the 66 books have a Strong's number? """
    for j,BBB in enumerate( ONLINE_BIBLE_BOOK_ABBREVIATIONS ):
        if BBB not in BibleObject.books: continue
        isNT = j >= 39
        for entry in BibleObject.books[BBB]._processedLines:
            if any( getExtraStrongsNumbers( extra, isNT ) for extra in entry.getExtras() or () ): return True
    return False
# end of haveStrongsNumbers


def createOnlineBible( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Write the Bible as an .exp text file (and also a zipped copy including the book names) for Larry Pierce's Online Bible.
    If there are any Strong's numbers, there's also a second file which includes them.

    Called by BibleWriter.toOnlineBible (which does the set-up).
    """
    bookNameMap = makeTheWordBookNameMap( BibleObject )
    if BibleObject.objectTypeString == 'OLB': # References already use the program's own abbreviations, e.g., Jud for Judges
        bookNameMap = { **bookNameMap, **{ abbreviation.lower():j for j,abbreviation in enumerate( ONLINE_BIBLE_ABBREVIATION_LIST, start=1 ) } }
    KJVVersification = BibleVersificationSystem( 'KJV' )
    unhandledMarkers:set[str] = set()

    # Module names can only have up to 31 characters
    name = str( BibleObject.abbreviation or BibleObject.shortName or BibleObject.name or 'Bible' )
    name = re.sub( r'\W+', '_', name, flags=re.ASCII ).strip( '_' ) or 'Bible'

    exports = [(f'_{name[:30]}', False)]
    if haveStrongsNumbers( BibleObject ): exports.append( (f'_{name[:22]}_Strongs', True) )
    exportedFilepaths, exportedBooks = [], []
    for moduleName,includeStrongs in exports:
        lines, exportedBooks = [], []
        for BBB,abbreviation in ONLINE_BIBLE_BOOK_ABBREVIATIONS.items():
            verses = {}
            if BBB in BibleObject.books:
                numVersesList = [int(numVerses) for numVerses in KJVVersification.getNumVersesList( BBB )]
                verses = getOnlineBibleVerses( BBB, BibleObject.books[BBB], numVersesList, bookNameMap, includeStrongs, unhandledMarkers )
                if verses: exportedBooks.append( BBB )
            if BBB=='MAT' and includeStrongs: verses[(1,1)] = f"0 {verses.get( (1,1), '' )}".strip() # Tells the program that there's Strong's numbers
            for (C,V),text in sorted( verses.items() ): lines += [f'$$$ {abbreviation} {C}:{V}', text]
        if not exportedBooks: break
        filepath = Path( outputFolderpath, f'{moduleName}.exp' )
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  toOnlineBible: Writing {filepath}…" )
        with open( filepath, 'wt', encoding='utf-8-sig', newline='\r\n' ) as myFile: # It's a Windows program
            for line in lines: myFile.write( f'{line}\n' )
        exportedFilepaths.append( filepath )

    if unhandledMarkers: logging.warning( f"toOnlineBible: Unhandled markers were {unhandledMarkers}" )
    unhandledBooks = [str(BBB) for BBB in BibleObject.books if BBB not in ONLINE_BIBLE_BOOK_ABBREVIATIONS]
    if unhandledBooks: logging.warning( f"toOnlineBible: Unhandled books were {unhandledBooks}" )
    if not exportedFilepaths:
        logging.error( "toOnlineBible: No verses to export" )
        return False

    # Each line has the name (up to 15 characters) and then the program's abbreviation
    nameLines = []
    for BBB in exportedBooks:
        possibleNames = [' '.join( replaceCharacterMarkers( str( bookName or '' ), {} ).split() ) for bookName in
                            ( BibleObject.getShortTOCName( BBB ), BibleObject.getAssumedBookName( BBB ), BibleObject.getBooknameAbbreviation( BBB ) )]
        possibleNames = [bookName for bookName in possibleNames if bookName] or [bos_books_codes_py.get_english_name_nr( BBB )]
        bookName = next( (bookName for bookName in possibleNames if len(bookName) <= 15), possibleNames[0][:15].strip() )
        nameLines.append( f'{bookName} {ONLINE_BIBLE_BOOK_ABBREVIATIONS[BBB]}\n' )
    namesText = ''.join( nameLines )
    try: namesText.encode( 'cp1252' ); namesEncoding = 'cp1252'
    except UnicodeEncodeError: namesEncoding = 'utf-8-sig'
    namesFilepath = Path( outputFolderpath, 'NewBkNms.Lst' )
    with open( namesFilepath, 'wt', encoding=namesEncoding, newline='\r\n' ) as myFile: myFile.write( namesText )

    for filepath in exportedFilepaths:
        with zipfile.ZipFile( f'{filepath}.zip', 'w', compression=zipfile.ZIP_DEFLATED ) as zf:
            zf.write( filepath, filepath.name )
            zf.write( namesFilepath, namesFilepath.name )

    if BibleOrgSysGlobals.maxProcesses > 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toOnlineBible finished successfully." )
    return True
# end of createOnlineBible



def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PierceOnlineBible/' )
    if not testFolder.is_dir():
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"No Online Bible test modules in {testFolder}" )
        return
    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Online TestA1", PierceOnlineBibleFileCheck( testFolder ) )
    for j,moduleFolder in enumerate( sorted( folder for folder in testFolder.iterdir() if folder.is_dir() ), start=1 ):
        result = PierceOnlineBibleFileCheck( moduleFolder, autoLoadBooks=True )
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nOnline B{j}/ {moduleFolder.name}: {result}" )
# end of PierceOnlineBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    briefDemo()
# end of PierceOnlineBible.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of PierceOnlineBible.py
