#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# PierceOnlineBible.py
#
# Module handling Larry Pierce's "Online Bible" files
#
# Copyright (C) 2015-2022 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

r"""
Module reading and loading Larry Pierce's Online Bible undocumented binary files.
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
"""
from pathlib import Path
import logging
import os
import re
import struct

import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem


LAST_MODIFIED_DATE = '2026-12-26' # by RJH
SHORT_PROGRAM_NAME = "PierceOnlineBible"
PROGRAM_NAME = "Pierce Online Bible format handler"
PROGRAM_VERSION = '0.30'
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
