#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# OSISXMLBible.py
#
# Module handling OSIS XML Bibles
#
# Copyright (C) 2010-2023 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module handling the reading and import of OSIS XML Bibles.

Unfortunately, the OSIS specification (designed by committee for many different tasks)
    allows many different ways of encoding Bibles so the variations are very many.

This is a quickly updated version of an early module,
    and it's both ugly and fragile  :-(

CHANGELOG:
    2013-09 Updated to also handle Kahunapule's "modified OSIS"
    2026-05-20 Use the new, faster Rust parser
    2026-12-15 Moved the OSIS XML export here from BibleWriter
    2026-12-18 Handle the newer morphhb WLC (type="x-ketiv" with the seg type in subType, and ID attributes)
                and log unknown seg types instead of crashing; segs inside a word (e.g., large letters) no longer give "joining words" warnings
                Keep the load errors from within each book (they were being discarded)
                    but line breaks and indents in the XML file are no longer reported as load errors
                Recognise book files named with English book names (e.g., James.xml, 1Kings.xml, Philemon.xml)
                    and don't assert if a book file isn't recognised
    2026-12-25 Load books inside testament divs, accept files without an XML declaration, and only leave out the malformed books from malformed files
    2026-12-29 Keep the information about the Bible separate from the other works in the header, and keep word IDs, reference targets, and the attributes of words in readings
    2026-12-28 Export the Strong's numbers and lemmas of words (as <w> elements), which also puts them in the Sword modules
                Write unfoldingWord Greek numbers as real Strong's numbers, e.g., G09760 as G976
    2026-12-31 Fix invalid exports of \\wj inside \\tl, \\iex inside a paragraph, and list items that start with a deeper level,
                    and don't log critical errors for lettered verses (e.g., 35a) which are exported correctly
    2026-12-20 Export \\add (and \\wj) inside \\sig as segments, because OSIS doesn't allow transChange (or q) inside signed
    2027-01-01 Export the transliterations of words (as xlit attributes, which the Python loader also reads now), and close any list before a main title
                Separate the Strong's numbers and lemmas of words when loading
                Convert character codes like \\u05c4 in the text (e.g., in WLC footnotes) to the actual characters when loading
"""
import logging
import os
import sys
import re
import unicodedata
import zipfile
from pathlib import Path
from xml.etree.ElementTree import ElementTree, ParseError
import multiprocessing
import tempfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKeptAttribute, countNotKeptElement
from BibleOrgSys.Reference.ISO_639_3_Languages import ISO_639_3_Languages
from BibleOrgSys.Bible import Bible, BibleBook
from usfm_markers_py import USFM_BIBLE_PARAGRAPH_MARKERS, USFM_PRECHAPTER_MARKERS, OFTEN_IGNORED_USFM_HEADER_MARKERS
from BibleOrgSys.InputOutput.MLWriter import MLWriter
from BibleOrgSys.Internals.ExportFigures import FigureFinder
from BibleOrgSys.Internals.ExportHelpers import getPublishedChapterNumber, getVerseEndIndexes
from BibleOrgSys.Internals.InlineMarkup import USFM_MILESTONE_RE, USFM_OPTIONAL_LINE_BREAK_RE, getStrongsLanguage, getStrongsNumbers, removeMilestonesAndAttributes
from BibleOrgSys.Internals.InternalBibleBook import InternalBibleExtraList
from BibleOrgSys.Internals.MalformedXML import keepWellFormedBooks
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BibleReferences import BibleReferenceList, LEADING_REFERENCE_WORDS_RE, quietReferenceMessages
import bos_books_codes_py
from bible_organisational_system import parseOsis, parseReferenceTarget
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "OSISXMLBible"
PROGRAM_NAME = "OSIS XML Bible format handler"
PROGRAM_VERSION = '0.93'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


OSIS_START_RE = re.compile( r'\s*<osis(?:Text)?(?:[\s>]|$)' )
OSIS_BOOK_START_PATTERN = r'''<(?:\w+:)?div\b[^>]*\btype\s*=\s*["']book["'][^>]*>'''

FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA') # Must be UPPERCASE
EXTENSIONS_TO_IGNORE = ( 'ASC', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'BBLX', 'BC', 'CCT', 'CSS', 'DOC', 'DTS', 'HTM','HTML',
                    'JAR', 'LDS', 'LOG', 'MYBIBLE', 'NT','NTX', 'ODT', 'ONT','ONTX', 'OT','OTX', 'PDB',
                    'SAV', 'SAVE', 'STY', 'SSF', 'TXT', 'USFM', 'USX', 'VRS', 'YET', 'ZIP', ) # Must be UPPERCASE and NOT begin with a dot


# Get the data tables that we need for proper checking
ISOLanguages = ISO_639_3_Languages().loadData()



def findOSISBookCodeInFilename( filename:str ) -> str|None:
    """
    Returns the OSIS book code (e.g., 'Gen', '1John') that the filename seems to be for, or None.

    The OSIS codes are mixed case, so the comparison ignores case.
    A filename stem that is exactly a code wins,
        then one that is an English book name (e.g., 'James.xml', '1Kings.xml', 'Philemon.xml'),
        otherwise the longest code found in the filename
        (so '1John.xml' is 1John not John, and 'Zeph.xml' is Zeph not Eph).
    """
    filenameUpper = filename.upper()
    stem = os.path.splitext( filename )[0]
    stemUpper = stem.upper()
    allOSISBookCodes = bos_books_codes_py.get_all_osis_book_codes()
    for osisBkCode in allOSISBookCodes:
        if osisBkCode.upper() == stemUpper: return osisBkCode
    BBB = bos_books_codes_py.english_name_to_bos_book_code( stem )
    if BBB and (osisBkCode := bos_books_codes_py.bos_to_osis_book_code( BBB )): return osisBkCode
    bestCode = None
    for osisBkCode in allOSISBookCodes:
        osisBkCodeUpper = osisBkCode.upper()
        if osisBkCodeUpper in filenameUpper \
        and (bestCode is None or len(osisBkCode) > len(bestCode)):
            bestCode = osisBkCode
    return bestCode
# end of findOSISBookCodeInFilename


def looksLikeOSISXMLFile( filename:str, folderName ) -> bool:
    """
    Returns True if the file starts with an XML declaration followed by an <osis element,
        or just with the <osis element (because the XML declaration is optional).
    """
    firstLine = BibleOrgSysGlobals.peekIntoFile( filename, folderName )
    if not firstLine: return False
    firstLine = firstLine.lstrip( '\ufeff' )
    if OSIS_START_RE.match( firstLine ): return True
    if not firstLine.startswith( ('<?xml version="1.0"', "<?xml version='1.0'") ): return False
    if '<osis' in firstLine: return True
    firstLines = BibleOrgSysGlobals.peekIntoFile( filename, folderName, numLines=3 ) \
                or BibleOrgSysGlobals.peekIntoFile( filename, folderName, numLines=2 ) or [] # peekIntoFile returns None if there's not enough lines
    return any( '<osis' in line for line in firstLines[1:] )
# end of looksLikeOSISXMLFile


def _isOneBibleInBookFiles( osisFilenames:list[str], bookFilenames:list[str], folderName ) -> bool:
    """
    Returns True if the OSIS files found in a folder are one Bible split into book files,
        e.g., the WLC (morphhb) Gen.xml, Exod.xml, … which also has a VerseMap.xml.

    Other files are allowed only if they aren't OSIS themselves.
    """
    if sum( 1 for filename in osisFilenames if filename in bookFilenames ) < 2: return False
    return all( filename in bookFilenames or not looksLikeOSISXMLFile( filename, folderName )
                    for filename in osisFilenames )
# end of _isOneBibleInBookFiles


def OSISXMLBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | OSISXMLBible | int | None':
    """
    Given a folder, search for OSIS XML Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number found.

    if autoLoad is true and exactly one OSIS Bible is found,
        returns the loaded OSISXMLBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"OSISXMLBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"OSISXMLBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"OSISXMLBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    # OSIS is tricky coz a whole Bible can be in one file (normally), or in lots of separate (book) files
    #   and we don't want to think that 66 book files are 66 different OSIS Bibles
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" OSISXMLBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles, foundBookFiles = [], [], []
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                continue # don't visit these directories
            foundFolders.append( something )
        elif os.path.isfile( somepath ):
            somethingUpper = something.upper()
            somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
            ignore = False
            for ending in FILENAME_ENDINGS_TO_IGNORE:
                if somethingUpper.endswith( ending): ignore=True; break
            if ignore: continue
            if not somethingUpperExt[1:] in EXTENSIONS_TO_IGNORE: # Compare without the first dot
                foundFiles.append( something )
                if findOSISBookCodeInFilename( something ):
                    foundBookFiles.append( something )
    #dPrint( 'Never', DEBUGGING_THIS_MODULE, 'OSIS ff', foundFiles, foundBookFiles )

    # See if there's an OSIS project here in this folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    osisFilenamesFound = []
    for thisFilename in sorted( foundFiles ):
        if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
            if not looksLikeOSISXMLFile( thisFilename, givenFolderName ):
                continue
        osisFilenamesFound.append( thisFilename )
        lastFilenameFound = thisFilename
        numFound += 1
    if numFound>1 and _isOneBibleInBookFiles( osisFilenamesFound, foundBookFiles, givenFolderName ):
        lastFilenameFound = None
        numFound = 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "OSISXMLBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            ub = OSISXMLBible( givenFolderName, lastFilenameFound ) # lastFilenameFound can be None
            if autoLoadBooks: ub.loadBooks() # Load and process the file(s)
            return ub
        return numFound
    elif looksHopeful and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    OSISXMLBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles, foundSubBookFiles = [], [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                    ignore = False
                    for ending in FILENAME_ENDINGS_TO_IGNORE:
                        if somethingUpper.endswith( ending): ignore=True; break
                    if ignore: continue
                    if not somethingUpperExt[1:] in EXTENSIONS_TO_IGNORE: # Compare without the first dot
                        foundSubfiles.append( something )
                        if findOSISBookCodeInFilename( something ):
                            foundSubBookFiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder
        #dPrint( 'Never', DEBUGGING_THIS_MODULE, 'OSIS fsf', foundSubfiles, foundSubBookFiles )

        # See if there's an OSIS project here in this folder
        subOSISFilenames = []
        for thisFilename in sorted( foundSubfiles ):
            if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                if not looksLikeOSISXMLFile( thisFilename, tryFolderName ):
                    continue
            subOSISFilenames.append( thisFilename )
        if len(subOSISFilenames)>1 and _isOneBibleInBookFiles( subOSISFilenames, foundSubBookFiles, tryFolderName ):
            foundProjects.append( (tryFolderName, None) ) # One Bible in book files
        else:
            for thisFilename in subOSISFilenames:
                foundProjects.append( (tryFolderName, thisFilename) )
    numFound = len( foundProjects )
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "OSISXMLBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            ub = OSISXMLBible( foundProjects[0][0], foundProjects[0][1] ) # Folder and filename
            if autoLoadBooks: ub.loadBooks() # Load and process the file(s)
            return ub
        return numFound
# end of OSISXMLBibleFileCheck



MULTIPLE_SPACES_WITHIN_LINE_RE = re.compile( r'[^\s]  +(?=[^\s])' ) # Not next to a line break
TAB_WITHIN_LINE_RE = re.compile( r'[^\s][ \t]*\t[ \t]*(?=[^\s])' ) # Not used for indenting
CHARACTER_CODE_RE = re.compile( r'\\u([0-9A-Fa-f]{4})(?![0-9A-Za-z])' ) # e.g., \u05c4


def decodeCharacterCodes( text:str ) -> tuple[str,list[str]]:
    """
    Convert any character codes like \\u05c4 (which would otherwise look like USFM markers) to the actual characters.

    Codes for control characters, line separators, surrogates, and unassigned characters are left unchanged,
        and so are those for backslashes and vertical bars (because they have special meanings in our internal format).

    Returns the new text and a list of the codes that were converted.
    """
    converted:list[str] = []
    def decode( match:re.Match ) -> str:
        character = chr( int( match.group(1), 16 ) )
        if character in '\\|' or unicodedata.category( character ) in ('Cc','Cs','Cn','Zl','Zp'): return match.group(0)
        converted.append( match.group(0) )
        return character
    return CHARACTER_CODE_RE.sub( decode, text ), converted
# end of decodeCharacterCodes


def isPublishedChapterNumber( chapterN:str|None, chapterNumber:str ) -> bool:
    """
    Is the n attribute of a chapter a different number (or letter) from the one in its ID, i.e., what USFM has in \\cp?
    (Some files have something like "Psalm 1" there, which is a label, not a number.)
    """
    chapterN = (chapterN or '').strip()
    return bool( chapterN ) and chapterN != chapterNumber and not re.search( r'\s', chapterN )
# end of isPublishedChapterNumber


def splitOSISLemma( value:str ) -> tuple[str,str]:
    """
    Split an OSIS lemma attribute into its Strong's numbers (separated by commas) and its lemma(s),
        e.g., 'strong:G3588 strong:G2464 lemma.TR:τον lemma.TR:ισαακ' gives ('G3588,G2464','τον ισαακ').
    A part without a prefix belongs to the one before it, e.g., the b in 'strong:4129 b'.

    This must match split_lemma() in osis.rs.
    """
    numbers:list[str] = []
    lemmas:list[str] = []
    currentList = lemmas
    for part in value.split():
        prefix, colon, rest = part.partition( ':' )
        if colon and (prefix in ('strong','Strong','lemma') or prefix.startswith( 'lemma.' )):
            currentList = numbers if prefix in ('strong','Strong') else lemmas
            if rest and (currentList is numbers or rest not in lemmas): currentList.append( rest )
        elif currentList: currentList[-1] = f'{currentList[-1]} {part}'
        else: currentList.append( part )
    return ','.join( numbers ), ' '.join( lemmas )
# end of splitOSISLemma


def clean( elementText, loadErrors=None, location=None, verseMilestone=None ):
    """
    Given some text from an XML element text or tail field (which might be None)
        return a stripped value and with internal CRLF characters replaced by spaces.

    Multiple spaces or tabs within a line are added to loadErrors (if given),
        but not line breaks and indents (which are just the layout of the XML file).

    If the text is None, returns None
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"LEBXMLBible.clean( '{elementText}', '{location}', {verseMilestone} )" )
    if loadErrors: assert isinstance( loadErrors, list )
    if location: assert isinstance( location, str )
    if verseMilestone: assert isinstance( verseMilestone, str )

    if elementText is None: return None
    assert isinstance( elementText, str )
    # else it's not None

    info = ''
    if location: info += ' at ' + location
    if verseMilestone: info += ' at ' + verseMilestone

    result = elementText
    while result.endswith('\n') or result.endswith('\r'): result = result[:-1] # Drop off trailing newlines (assumed to be irrelevant)
    # Line breaks (and the indents after them) are just the layout of the XML file, so they're not errors
    #   but other multiple spaces might be typing errors
    if loadErrors is not None and MULTIPLE_SPACES_WITHIN_LINE_RE.search( result ):
        errorMsg = f"clean: found multiple spaces in {info!r}{result}"
        if DEBUGGING_THIS_MODULE: logging.warning( errorMsg )
        loadErrors.append( errorMsg )
    if '\t' in result:
        if loadErrors is not None and TAB_WITHIN_LINE_RE.search( result ):
            errorMsg = f"clean: found tab in {info!r}{result}"
            if DEBUGGING_THIS_MODULE: logging.warning( errorMsg )
            loadErrors.append( errorMsg )
        result = result.replace( '\t', ' ' )
    if '\n' in result or '\r' in result:
        result = result.replace( '\r\n', ' ' ).replace( '\n', ' ' ).replace( '\r', ' ' )
    while '  ' in result: result = result.replace( '  ', ' ' )
    return result
# end of clean



class OSISXMLBible( Bible ):
    """
    Class for reading, validating, and converting OSISXMLBible XML.
    """
    filenameBase = 'OSISXMLBible'
    # It does not matter if the NameSpace declarations are no longer valid online links
    XMLNameSpace = '{http://www.w3.org/XML/1998/namespace}'
    #OSISNameSpace = '{http://ebible.org/2003/OSIS/namespace}'
    OSISNameSpace = '{http://www.bibletechnologies.net/2003/OSIS/namespace}'
    treeTag = OSISNameSpace + 'osis'
    textTag = OSISNameSpace + 'osisText'
    headerTag = OSISNameSpace + 'header'
    divTag = OSISNameSpace + 'div'


    def __init__( self, sourceFilepath, givenName=None, givenAbbreviation=None, encoding:str='utf-8', *, versification=None ) -> None:
        """
        Constructor: just sets up the OSIS Bible object.

        sourceFilepath can be a folder (esp. if each book is in a separate file)
            or the path of a specific file (probably containing the whole Bible -- most common)
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"OSISXMLBible.__init__( {sourceFilepath}, '{givenName}', '{givenAbbreviation}', {encoding} )" )

         # Setup and initialise the base class first
        Bible.__init__( self, versification=versification )
        self.objectNameString = 'OSIS XML Bible object'
        self.objectTypeString = 'OSIS'

        # Now we can set our object variables
        self.sourceFilepath, self.givenName, self.givenAbbreviation, self.encoding  = sourceFilepath, givenName, givenAbbreviation, encoding


        self.title = self.version = self.date = self.source = None
        self.XMLTree = self.header = self.frontMatter = self.divs = self.divTypesString = None
        #self.bkData, self.USFMBooks = {}, {}
        self.lang = self.language = None


        # Do a preliminary check on the readability of our file(s)
        self.possibleFilenames = []
        self.possibleFilenameDict = {}
        if os.path.isdir( self.sourceFilepath ): # We've been given a folder -- see if we can find the files
            self.sourceFolder = self.sourceFilepath
            # There's no standard for OSIS xml file naming
            fileList = os.listdir( self.sourceFilepath )
            # First try looking for OSIS book names
            BBBList = []
            for filename in fileList:
                if 'VerseMap' in filename: continue # For WLC
                if filename.lower().endswith('.xml'):
                    self.sourceFilepath = os.path.join( self.sourceFolder, filename )
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Trying {self.sourceFilepath}…" )
                    if os.access( self.sourceFilepath, os.R_OK ): # we can read that file
                        self.possibleFilenames.append( filename )
                        foundBBB = None
                        upperFilename = filename.upper()
                        osisBkCode = findOSISBookCodeInFilename( filename )
                        if osisBkCode:
                            foundBBB = bos_books_codes_py.osis_book_code_to_bos_book_code( osisBkCode, strict=True )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  FoundBBB1 = {foundBBB!r}" )
                        if not foundBBB: # Could try a USFM/Paratext book code -- what writer creates these???
                            for bkCode in bos_books_codes_py.get_all_usfm_abbreviations( to_upper=True ):
                                # returned bkCodes are all UPPERCASE
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'bc', bkCode, upperFilename )
                                if bkCode in upperFilename:
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'OSISXMLBible.__init__ ' + f"found {bkCode!r} in {upperFilename!r}" )
                                    if foundBBB: # already -- don't expect doubles
                                        logging.warning( 'OSISXMLBible.__init__: ' + f"Found a second possible book abbreviation for {foundBBB} in {filename}" )
                                    foundBBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( bkCode, strict=False )
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  FoundBBB2 = {foundBBB!r}" )
                        if foundBBB:
                            if isinstance( foundBBB, list ): foundBBB = foundBBB[0] # Take the first option
                            assert isinstance( foundBBB, str )
                            if foundBBB in self.possibleFilenameDict:
                                logging.warning( f"OSISXMLBible: {filename!r} and {self.possibleFilenameDict[foundBBB]!r} both seem to be for {foundBBB}" )
                            BBBList.append( foundBBB )
                            self.availableBBBs.add( foundBBB )
                            self.possibleFilenameDict[foundBBB] = filename
                        else: BBBList.append( None )
            # Now try to sort the booknames in self.possibleFilenames to a better order
            #   (Any files that we couldn't find a book for go at the end -- the loader finds the book inside the file)
            if len(self.possibleFilenames) > 1:
                unknownFilenames = [filename for filename,BBB in zip(self.possibleFilenames,BBBList) if BBB is None]
                if unknownFilenames:
                    logging.warning( f"OSISXMLBible: Couldn't tell which book is in {len(unknownFilenames)} file(s) in {self.sourceFolder}: {unknownFilenames}" )
                bookOrder = { BBB:j for j,BBB in enumerate( bos_books_codes_py.get_all_bos_book_codes() ) }
                self.possibleFilenames = [filename for _key,filename in sorted( (bookOrder.get(BBB,len(bookOrder)),filename) for filename,BBB in zip(self.possibleFilenames,BBBList) )]
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Now", self.possibleFilenames ); assert False, "We want to stop here"
        else: # it's presumably a file name
            self.sourceFolder = os.path.dirname( self.sourceFilepath )
            if not os.access( self.sourceFilepath, os.R_OK ):
                logging.critical( 'OSISXMLBible: ' + f"File {self.sourceFilepath!r} is unreadable" )
                return # No use continuing
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, f"OSISXMLBible possibleFilenames: {self.possibleFilenames}" )

        self.name, self.abbreviation = self.givenName, self.givenAbbreviation
        self.workNames, self.workPrefixes = [], {}
        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['OSIS'] = {}
    # end of OSISXMLBible.__init__


    def loadBooks( self ) -> None:
        """
        Loads the OSIS XML file or files.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "OSISXMLBible.loadBooks()" )

        # Inspect headers in the parent process: both the native parser and worker
        # copies can otherwise lose the distinction between the Bible and cited works.
        if self.possibleFilenames and len(self.possibleFilenames) > 1:
            for filename in self.possibleFilenames:
                self._loadOSISVersificationMetadata(os.path.join(self.sourceFolder, filename))
        else:
            self._loadOSISVersificationMetadata(self.sourceFilepath)

        loadErrors:list[str] = []
        if self.possibleFilenames and len(self.possibleFilenames) > 1: # then we possibly have multiple files, probably one for each book
            if BibleOrgSysGlobals.maxProcesses > 1 \
            and not BibleOrgSysGlobals.alreadyMultiprocessing: # Get our subprocesses ready and waiting for work
                # Load all the books as quickly as possible
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {len(self.possibleFilenames)} OSIS books using {BibleOrgSysGlobals.maxProcesses} processes…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  NOTE: Outputs (including error and warning messages) from loading various books may be interspersed." )
                BibleOrgSysGlobals.alreadyMultiprocessing = True
                with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                    results = pool.map( self._loadBookFileMP, self.possibleFilenames ) # have the pool do our loads
                    assert len(results) == len(self.possibleFilenames)
                    for bBook,bookLoadErrors,headerInformation in results:
                        if bBook is not None: self.stashBook( bBook ) # Saves them in the correct order
                        loadErrors += bookLoadErrors
                        self.__saveHeaderInformation( *headerInformation )
                BibleOrgSysGlobals.alreadyMultiprocessing = False
            else: # Just single threaded
                for filename in self.possibleFilenames:
                    pathname = os.path.join( self.sourceFolder, filename )
                    loadedBooks = self.__loadFileBooks( pathname )
                    for loadedBook,bookLoadErrors in loadedBooks:
                        if loadedBook is not None: self.stashBook( loadedBook )
                        loadErrors += bookLoadErrors
        elif os.path.isfile( self.sourceFilepath ): # most often we have all the Bible books in one file
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Using optimized Rust OSIS parser for {self.sourceFilepath}…" )
            for loadedBook,bookLoadErrors in self.__loadFileBooks( self.sourceFilepath ):
                if loadedBook is not None: self.stashBook( loadedBook )
                loadErrors += bookLoadErrors
        else:
            logging.critical( f"OSISXMLBible: Didn't find anything to load at {self.sourceFilepath}" )
            loadErrors.append( f"OSISXMLBible: Didn't find anything to load at {self.sourceFilepath}" )
        if loadErrors:
            self.checkResultsDictionary['Load Errors'] = loadErrors
            #if BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "loadErrors", len(loadErrors), loadErrors ); assert False, "We want to stop here"
        self.applySuppliedMetadata( 'OSIS' ) # Copy some to self.settingsDict
        if self.possibleFilenames: self.countUnusedFiles( self.possibleFilenames ) # i.e., if we were given a folder
        self.doPostLoadProcessing()
    # end of OSISXMLBible.loadBooks()

    def load( self ) -> None:
        self.loadBooks()


    def loadBook( self, BBB:BookCode, filename=None ) -> None:
        """
        Load the requested book into self.books if it's not already loaded.

        #NOTE: You should ensure that preload() has been called first.
        """
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel > 2 or DEBUGGING_THIS_MODULE:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"OSISXMLBible.loadBook( {BBB}, {filename} )" )
            #assert self.preloadDone

        if not self.possibleFilenames: # then the whole Bible was probably in one file
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Unable to load OSIS by individual book (only whole Bible?) -- returning" )
            return # nothing to do here

        if BBB not in self.bookNeedsReloading or not self.bookNeedsReloading[BBB]:
            if BBB in self.books:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} is already loaded -- returning" )
                return # Already loaded
            if BBB in self.triedLoadingBook:
                logging.warning( f"We had already tried loading OSIS {BBB} for {self.name}" )
                return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True

        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  OSISXMLBible: Loading {BBB} from {self.name} from {self.sourceFolder}…" )
        if filename is None and BBB in self.possibleFilenameDict: filename = self.possibleFilenameDict[BBB]
        if filename is None: raise FileNotFoundError( f"OSISXMLBible.loadBook: Unable to find file for {BBB}" )
        #BB = BibleBook( self, BBB )
        #BB.load( filename, self.sourceFolder, self.encoding )
        #if BB._rawLines:
            #BB.validateMarkers() # Usually activates InternalBibleBook.processLines()
            #self.stashBook( BB )
        #else: logging.info( f"OSIS book {BBB} was completely blank" )
        loadErrors:list[str] = []
        pathname = os.path.join( self.sourceFolder, filename )
        self._loadOSISVersificationMetadata(pathname)
        loadedBooks = self.__loadFileBooks( pathname )
        assert len(loadedBooks) == 1
        for loadedBook,bookLoadErrors in loadedBooks:
            if loadedBook is not None: self.stashBook( loadedBook )
            loadErrors += bookLoadErrors
        self.bookNeedsReloading[BBB] = False
        if loadErrors:
            if 'Load Errors' not in self.checkResultsDictionary: self.checkResultsDictionary['Load Errors'] = []
            self.checkResultsDictionary['Load Errors'].extend( loadErrors )
            #if BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "loadErrors", len(loadErrors), loadErrors ); assert False, "We want to stop here"
        self.applySuppliedMetadata( 'OSIS' ) # Copy some to self.settingsDict
        #self.doPostLoadProcessing() # Should only be done after loading ALL books
    # end of OSISXMLBible.loadBook function


    def _loadBookFileMP( self, XMLBookFilename ) -> tuple[BibleBook|None,list[str],tuple[dict,dict,list]]:
        """
        Multiprocessing version!
        Load the requested book if it's not already loaded (but doesn't save it as that is not safe for multiprocessing)

        Parameter is a 2-tuple containing BBB and the filename.

        Returns the book info.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"_loadBookFileMP( {XMLBookFilename} )" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  LoadingMP {self.name} book from {XMLBookFilename} from {self.sourceFolder}…" )

        pathname = os.path.join( self.sourceFolder, XMLBookFilename )
        result = self.__loadFileBooks( pathname )
        assert len(result) == 1 # only one book
        assert len(result[0]) == 2 # book and errors
        if result[0][0] is not None: result[0][0].collectNotKeptCounts() # because we're being run by another process
        # Also return the information from the header, because our changes to self are lost when this process ends
        return result[0] + ((self.suppliedMetadata['OSIS'], self.suppliedMetadata.get( 'OSISOtherWorks', {} ), self.suppliedMetadata.get( 'OSISHeader', {} ).get( 'Fields', [] )),)
    # end of OSISXMLBible._loadBookFileMP function


    def __saveHeaderInformation( self, metadata:dict, otherWorks:dict, headerFields:list ) -> None:
        """
        Save the information from the header of a file.

        If there are several files, they usually have much the same header.
        """
        self.suppliedMetadata['OSIS'].update( metadata )
        if otherWorks: self.suppliedMetadata.setdefault( 'OSISOtherWorks', {} ).update( otherWorks )
        if headerFields:
            allFields = self.suppliedMetadata.setdefault( 'OSISHeader', {} ).setdefault( 'Fields', [] )
            allFields.extend( field for field in headerFields if field not in allFields )
    # end of OSISXMLBible.__saveHeaderInformation


    def __loadFileBooks( self, OSISFilepath ) -> list[tuple[BibleBook|None,list[str]]]:
        """
        Load a single source XML file and then convert any character codes like \\u05c4 in the text to the actual characters.
        """
        bookList = self.__loadFileQuickly( OSISFilepath )
        for thisBook,bookLoadErrors in bookList:
            if thisBook is None: continue
            C, V = '-1', '0'
            for j,(marker,text) in enumerate( thisBook._rawLines ):
                if not text: continue
                if marker == 'c': C, V = text.split( None, 1 )[0] if text.strip() else C, '0'
                elif marker == 'v': V = text.split( None, 1 )[0] if text.strip() else V
                if '\\u' not in text: continue
                newText, codes = decodeCharacterCodes( text )
                if codes:
                    thisBook._rawLines[j] = (marker, newText)
                    errorMsg = f"{thisBook.BBB} {C}:{V} Converted character codes in the text to the actual characters: {', '.join( dict.fromkeys( codes ) )}"
                    logging.warning( f"OSISXMLBible: {errorMsg}" )
                    bookLoadErrors.append( errorMsg )
        return bookList
    # end of OSISXMLBible.__loadFileBooks


    def __loadFileQuickly( self, OSISFilepath ) -> list[tuple[BibleBook|None,list[str]]]:
        """
        Load a single source XML file with the Rust parser, or with the (slower) Python code if that fails.

        NOTE: The Rust parser handles more OSIS elements (without losing any text),
            e.g., quotations, chapters inside poetry, speakers, and tables.

        In strict checking mode, books in separate files are loaded by the Python code which stops at anything unexpected.

        If the XML is malformed, any malformed books are left out (and reported) but the others are still loaded.
            Then the first entry in the result has None instead of a book, along with the errors.
        """
        if BibleOrgSysGlobals.strictCheckingFlag and self.possibleFilenames and len(self.possibleFilenames) > 1:
            return self.__loadFile( OSISFilepath )
        bookList = []
        try: results = parseOsis( str(OSISFilepath) )
        except Exception as err:
            try: ElementTree().parse( OSISFilepath )
            except (ParseError, LookupError, ValueError) as parseErr: # The XML is malformed, so the Python parser can't load it either
                logging.critical( f"OSISXMLBible: Malformed XML in {OSISFilepath}: {parseErr}" )
                goodXML, problems = keepWellFormedBooks( OSISFilepath, OSIS_BOOK_START_PATTERN )
                for problem in problems: logging.critical( f"OSISXMLBible: {problem}" )
                bookList.append( (None,[f"Malformed XML in {os.path.basename( OSISFilepath )}: {parseErr}"] + problems) )
                if goodXML is None: return bookList
                with tempfile.TemporaryDirectory() as tempFolder:
                    goodFilepath = Path( tempFolder, 'WellFormedBooks.xml' )
                    goodFilepath.write_text( goodXML, encoding='utf-8' )
                    try: results = parseOsis( str(goodFilepath) )
                    except Exception as err2:
                        logging.critical( f"OSISXMLBible: Unable to load the well-formed books from {OSISFilepath}: {err2}" )
                        bookList[0][1].append( f"Unable to load the well-formed books: {err2}" )
                        return bookList
            else:
                logging.warning( f"Rust OSIS parser failed: {err}. Falling back to Python parser." )
                return self.__loadFile( OSISFilepath )

        for BBB, rawLines in results['books'].items():
            thisBook = BibleBook( self, BBB )
            thisBook.objectNameString = 'OSIS XML Bible Book object'
            thisBook.objectTypeString = 'OSIS'
            thisBook._rawLines = rawLines
            bookLoadErrors = results['loadErrors'].get( BBB, [] )
            for errorMsg in bookLoadErrors: logging.error( f"OSISXMLBible {BBB}: {errorMsg}" )
            for notKeptBBB,notKeptCounts in results['notKeptInBooks']:
                if notKeptBBB == BBB:
                    for description,count in notKeptCounts.items(): thisBook.countNotKept( description, count )
            bookList.append( (thisBook,bookLoadErrors) )
        # Any other information that isn't kept, e.g., from the header, usually belongs to the whole Bible,
        #   but if each book has its own file, it has to go with the book (because other processes only return the book)
        severalFiles = self.possibleFilenames and len(self.possibleFilenames) > 1
        loadedBooks = [book for book,_errors in bookList if book is not None]
        for description,count in results['notKeptOutsideBooks'].items():
            (loadedBooks[0] if severalFiles and loadedBooks else self).countNotKept( description, count )
        self.__saveHeaderInformation( results.get( 'metadata', {} ), results.get( 'otherWorks', {} ), results.get( 'headerFields', [] ) )
        return bookList
    # end of OSISXMLBible.__loadFileQuickly


    def __loadFile( self, OSISFilepath ) -> list[BibleBook]:
        """
        Load a single source XML file and remove the header from the tree.
        Also, extracts some useful elements from the header element.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  OSISXMLBible loading {OSISFilepath}…" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "Resetting bookList and loadErrors")
        bookList:list[tuple[BibleBook,list[str]]] = []
        loadErrors:list[str] = []

        try: self.XMLTree = ElementTree().parse( OSISFilepath )
        except ParseError as err:
            logging.critical( f"Loader parse error in xml file {OSISFilepath}: {sys.exc_info()[0]} {err}" )
            loadErrors.append( f"Loader parse error in xml file {OSISFilepath}: {sys.exc_info()[0]} {err}" )
            return [(None,loadErrors)]
        if BibleOrgSysGlobals.debugFlag: assert self.XMLTree # Fail here if we didn't load anything at all

        # Find the main (osis) container
        if self.XMLTree.tag == OSISXMLBible.treeTag:
            location = 'OSIS file'
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, location, '4f6h', loadErrors )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, location, '1wk8', loadErrors )
            # Process the attributes first
            self.schemaLocation = None
            for attrib,value in self.XMLTree.items():
                if attrib.endswith("schemaLocation"):
                    self.schemaLocation = value
                else:
                    logging.warning( f"fv6g Unprocessed {attrib} attribute ({value}) in {location}" )
                    countNotKeptAttribute( self.XMLTree, attrib )
                    loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {location} (fv6g)" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

            # Find the submain (osisText) container
            if len(self.XMLTree)==1 and (self.XMLTree[0].tag == OSISXMLBible.textTag or (not BibleOrgSysGlobals.strictCheckingFlag and self.XMLTree[0].tag == 'osisText')):
                sublocation = "osisText in " + location
                textElement = self.XMLTree[0]
                BibleOrgSysGlobals.checkXMLNoText( textElement, sublocation, '3b5g', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( textElement, sublocation, '7h9k', loadErrors )
                # Process the attributes first
                self.osisIDWork = self.osisRefWork = canonical = None
                for attrib,value in textElement.items():
                    if attrib=='osisIDWork':
                        self.osisIDWork = value
                        if not self.name: self.name = value
                    elif attrib=='osisRefWork': self.osisRefWork = value
                    elif attrib=='canonical':
                        canonical = value
                        assert canonical in ('true','false')
                    elif attrib==OSISXMLBible.XMLNameSpace+'lang': self.lang = value
                    else:
                        logging.warning( f"gb2d Unprocessed {attrib} attribute ({value}) in {sublocation}" )
                        countNotKeptAttribute( textElement, attrib )
                        loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {sublocation} (gb2d)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                if self.osisRefWork:
                    if self.osisRefWork not in ('bible','Bible','defaultReferenceScheme'):
                        logging.warning( f"New variety of osisRefWork: {self.osisRefWork!r}" )
                        loadErrors.append( f"New variety of osisRefWork: {self.osisRefWork!r}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                if self.lang:
                    if self.lang in ('en','de','he'): # Only specifically recognise these ones so far (English, German, Hebrew)
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Language is {self.lang!r}" )
                    else:
                        logging.info( f"Discovered unknown {self.lang!r} language" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  osisIDWork is {self.osisIDWork!r}" )

                # Find (and move) the header container
                if textElement[0].tag == OSISXMLBible.headerTag:
                    self.header = textElement[0]
                    textElement.remove( self.header )
                    self.validateHeader( self.header, loadErrors )
                else:
                    logging.warning( f"Missing header element (looking for {OSISXMLBible.headerTag!r} tag)" )
                    loadErrors.append( f"Missing header element (looking for {OSISXMLBible.headerTag!r} tag)" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

                # Find (and move) the optional front matter (div) container
                if textElement[0].tag == OSISXMLBible.divTag or (not BibleOrgSysGlobals.strictCheckingFlag and textElement[0].tag == 'div'):
                    sub2location = "div of " + sublocation
                    # Process the attributes first
                    div0Type = div0OsisID = canonical = None
                    for attrib,value in textElement[0].items():
                        if attrib=='type': div0Type = value
                        elif attrib=='osisID': div0OsisID = value
                        elif attrib=='canonical':
                            assert canonical is None
                            canonical = value
                            assert canonical in ('true','false')
                        else:
                            logging.warning( f"7j4d Unprocessed {attrib} attribute ({value}) in {sub2location}" )
                            countNotKeptAttribute( textElement, attrib )
                            loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {sub2location} (7j4d)" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if div0Type == 'front':
                        self.frontMatter = textElement[0]
                        textElement.remove( self.frontMatter )
                        self.validateFrontMatter( bookList, self.frontMatter, loadErrors )
                    else: logging.info( "No front matter division" )

                self.divs, self.divTypesString = [], None
                mainElements = []
                for element in textElement:
                    if element.tag in (OSISXMLBible.divTag,'div') and element.get( 'type' ) == 'testament':
                        mainElements += [subelement for subelement in element if subelement.tag in (OSISXMLBible.divTag,'div')] # Skips the testament title
                    else: mainElements.append( element )
                for element in mainElements:
                    if element.tag == OSISXMLBible.divTag or (not BibleOrgSysGlobals.strictCheckingFlag and element.tag == 'div'):
                        sub2location = "div in " + sublocation
                        BibleOrgSysGlobals.checkXMLNoText( element, sub2location, '3a2s', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( element, sub2location, '4k8a', loadErrors )
                        divType = element.get( 'type' )
                        if divType is None:
                            logging.error( "Missing div type in OSIS file" )
                            loadErrors.append( "Missing div type in OSIS file" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if divType != self.divTypesString:
                            if not self.divTypesString: self.divTypesString = divType
                            else: self.divTypesString = 'MixedTypes'
                        self.validateAndExtractMainDiv( bookList, element, loadErrors )
                        self.divs.append( element )
                    else:
                        logging.error( f"Expected to find {OSISXMLBible.divTag!r} but got {element.tag!r}" )
                        loadErrors.append( f"Expected to find {OSISXMLBible.divTag!r} but got {element.tag!r}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            else:
                logging.error( f"Expected to find {OSISXMLBible.textTag!r} but got {self.XMLTree[0].tag!r}" )
                loadErrors.append( f"Expected to find {OSISXMLBible.textTag!r} but got {self.XMLTree[0].tag!r}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        else:
            logging.error( f"Expected to load {OSISXMLBible.treeTag!r} but got {self.XMLTree.tag!r}" )
            loadErrors.append( f"Expected to load {OSISXMLBible.treeTag!r} but got {self.XMLTree.tag!r}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if self.XMLTree.tail is not None and self.XMLTree.tail.strip():
            logging.error( f"Unexpected {self.XMLTree.tag!r} tail data after {self.XMLTree.tail} element" )
            loadErrors.append( f"Unexpected {self.XMLTree.tag!r} tail data after {self.XMLTree.tail} element" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

        if len( bookList ) == 1:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    _loadFile({OSISFilepath}) is returning {bookList[0][0].BBB} with {len(bookList[0][1])} loadErrors" )
        else: # More than one book in this OSIS file
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    _loadFile({OSISFilepath}) is returning {len(bookList)} books" )
        return bookList
    # end of OSISXMLBible._loadFile function


    def validateDivineName( self, thisBook, element, locationDescription, verseMilestone, loadErrors ) -> None:
        """
        """
        assert isinstance( thisBook, BibleBook )

        location = "validateDivineName: " + locationDescription
        BibleOrgSysGlobals.checkXMLNoAttributes( element, location+" at "+verseMilestone, '3f7h', loadErrors )
        thisBook.appendToLastLine( f'\\nd {clean(element.text)}' )
        for subelement in element:
            if subelement.tag == OSISXMLBible.OSISNameSpace+'w':
                sublocation = "w of " + location
                self.validateAndLoadWord( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            else:
                logging.error( f"v4g7 Unprocessed {verseMilestone!r} subelement ({subelement.tag}) in {subelement.text} at {location}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {verseMilestone!r} subelement ({subelement.tag}) in {subelement.text} at {location} (v4g7)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        thisBook.appendToLastLine( '\\nd*' )
        if element.tail and element.tail.strip(): thisBook.appendToLastLine( clean(element.tail) )
    # end of validateDivineName


    def validateAndLoadSEG( self, thisBook, element, locationDescription, verseMilestone, loadErrors, insideWord:bool=False ) -> None:
        """
        Also handles the tail.

        insideWord is set for a seg inside a w element, e.g., a large letter in the WLC.

        Might be nested like:
            <hi type="bold"><hi type="italic">buk</hi></hi> tainoraun ämän
        Nesting doesn't currently work here.
        """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"validateAndLoadSEG( {BibleOrgSysGlobals.elementStr(element)}, {locationDescription}, {verseMilestone} )" )
        assert isinstance( thisBook, BibleBook )
        location = 'validateAndLoadSEG: ' + locationDescription
        SegText = element.text

        # Process the attributes
        theType = theSubType = None
        for attrib,value in element.items():
            if attrib=='type': theType = value
            elif attrib=='subType': theSubType = value
            else:
                logging.warning( f"lj06 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} -element of {element.tag} at {location}" )
                countNotKeptAttribute( element, attrib )
                loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} -element of {element.tag} at {location} (lj06)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

        # In a Ketiv reading, morphhb used to have type="x-maqqef" subType="x-ketiv",
        #   but since 2021 it's type="x-ketiv" subType="x-maqqef" (the type of the seg itself)
        if theType == 'x-ketiv' and theSubType: theType, theSubType = theSubType, theType
        if theSubType and theSubType != 'x-ketiv':
            logging.warning( f"lj07 Unprocessed {verseMilestone!r} subType ({theSubType}) of {theType!r} seg at {location}" )
            loadErrors.append( f"Unprocessed {verseMilestone!r} subType ({theSubType}) of {theType!r} seg at {location} (lj07)" )

        #dPrint( 'Never', DEBUGGING_THIS_MODULE, "khf8", "Have", location, repr(element.text), repr(theType) )
        markerOpen = False
        if theType:
            if theType=='verseNumber': marker = 'fv'
            elif theType=='keyword': marker = 'fk'
            elif theType=='otPassage': marker = 'qt'
            elif theType in ('section',
                             'x-small','x-large','x-suspended',
                             'x-maqqef','x-sof-pasuq','x-pe','x-paseq','x-samekh','x-reversednun'):
                marker = theType # invented -- used below
            else: # Keep the text (but we don't know how to mark it)
                if BibleOrgSysGlobals.strictCheckingFlag: raise ValueError( f"Unknown seg type {theType!r} at {verseMilestone} {location}" )
                logging.error( f"lj08 Unknown {verseMilestone!r} seg type ({theType}) in {SegText!r} at {location}" )
                loadErrors.append( f"Unknown {verseMilestone!r} seg type ({theType}) in {SegText!r} at {location} (lj08)" )
                marker = 'x--' # Only the text is kept below
        else: # What marker do we need ???
            marker = 'fv'
        if marker == 'section': # We don't have marker for this
            thisBook.appendToLastLine( ' ' + clean(SegText) + ' ' )
        elif marker.startswith( 'x-' ): # We don't have marker for this
            thisBook.appendToLastLine( clean(SegText), joinWord=insideWord )
        else:
            thisBook.appendToLastLine( f'\\{marker} {clean(SegText)}' )
            markerOpen = True
        for subelement in element:
            sublocation = element.tag + ' in ' + location
            if subelement.tag == OSISXMLBible.OSISNameSpace+'divineName':
                self.validateDivineName( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            else:
                logging.error( f"8k1w Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {sublocation}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {sublocation} (8k3s)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if markerOpen: thisBook.appendToLastLine( f'\\{marker}*' )
        segTail = clean( element.tail, loadErrors, location, verseMilestone )
        if segTail: thisBook.appendToLastLine( segTail, joinWord=insideWord )
    # end of validateAndLoadSEG


    def validateAndLoadWord( self, thisBook, element, location, verseMilestone, loadErrors ) -> None:
        """
        Handle a 'w' element and submit a string (which may include embedded Strongs' numbers, etc.).

        Nothing is returned.
        """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.sourceFilepath)
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"validateAndLoadWord( {thisBook}, {element}, {location}, … )" )
        assert isinstance( thisBook, BibleBook )

        sublocation = "validateAndLoadWord: w of " + location
        word = clean( element.text, loadErrors, sublocation, verseMilestone )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' w', word )
        #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
            #assert word -- might be false, e.g., in <w lemma="strong:H03069"><divineName>God</divineName></w>
        thisBook.appendToLastLine( '\\w ' + (word if word else '' ) )

        # Process the sub-elements (formatted parts of the word) first
        #assert len(element) <= 1
        if len(element) > 1:
            logging.warning( f"Unusual for word '{word}' to have multiple ({len(element)}) sub-elements in {sublocation} at {verseMilestone} (bd52)" )
        for subelement in element:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '  st', subelement.tag )
            if subelement.tag == OSISXMLBible.OSISNameSpace+'divineName':
                self.validateDivineName( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'seg':
                self.validateAndLoadSEG( thisBook, subelement, sublocation, verseMilestone, loadErrors, insideWord=True )
            else:
                logging.error( f"8k3s Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {sublocation}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {sublocation} (8k3s)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

        # Process the attributes
        ID = lemma = morph = wType = src = gloss = xlit = n = None
        for attrib,value in element.items():
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{word} {attrib}={value} @ {location}" )
            if attrib in ('id','ID'): ID = value # Newer morphhb uses ID
            elif attrib=='lemma':
                lemma = self.workPrefixes['w/@lemma']+':'+value if 'w/@lemma' in self.workPrefixes else value
            elif attrib=='morph':
                morph = self.workPrefixes['w/@morph']+':'+value if 'w/@morph' in self.workPrefixes else value
            elif attrib=='type': wType = value
            elif attrib=='src': src = value
            elif attrib=='gloss': gloss = value
            elif attrib=='xlit': xlit = value # Transliteration
            elif attrib=='n': n = value # Might be something like 1.1.1 (in morphhb/wlc)
            else:
                logging.warning( f"2h6k Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation}" )
                countNotKeptAttribute( element, attrib )
                loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation} (2h6k)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if wType and (BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag or DEBUGGING_THIS_MODULE):
            assert wType.startswith( 'x-split-' ) or wType in ('x-ketiv','x-qere'), f"{wType=}" # Followed by a number 1-10 or more

        attributeDict = {}
        strongs, lemma = splitOSISLemma( lemma ) if lemma else ('','')
        if strongs: attributeDict['strong'] = strongs
        elif gloss and gloss.startswith('s:'):
            if len(gloss)>2:
                gloss = gloss[2:]
                if gloss:
                    thisBook.appendToLastLine( f'\\str {gloss}\\str*' )
                    attributeDict['strong'] = gloss
                    gloss = None # we've used it
        if lemma: attributeDict['lemma'] = lemma
        if morph: attributeDict['x-morph'] = morph
        if wType: attributeDict['x-wType'] = wType
        if src: attributeDict['x-src'] = src
        if gloss: attributeDict['x-gloss'] = gloss
        if xlit: attributeDict['x-xlit'] = xlit
        if n: attributeDict['x-cantillationLevel'] = n
        if ID: attributeDict['x-id'] = ID # e.g., the permanent word IDs in the WLC
        #if lemma or morph or wType or src or gloss:
            #logging.warning( f"Losing lemma or morph or wType or src or gloss here at {verseMilestone} from {BibleOrgSysGlobals.elementStr(element)}" )
            #loadErrors.append( f"Losing lemma or morph or wType or src or gloss here at {verseMilestone}" )
            #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if attributeDict:
            attributeString = '|'
            for attributeName,attributeValue in attributeDict.items():
                if len(attributeString) > 1: attributeString += ' '
                attributeString += f'{attributeName}="{attributeValue}"'
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "attributeString", attributeString )
            thisBook.appendToLastLine( attributeString )
        thisBook.appendToLastLine( '\\w*')

        trailingPunctuation = clean( element.tail, loadErrors, sublocation, verseMilestone )
        if trailingPunctuation: thisBook.appendToLastLine( trailingPunctuation )
        #combinedWord = word + trailingPunctuation
        #return combinedWord
    # end of validateAndLoadWord


    def getWordAttributeString( self, element ) -> str:
        """
        Return the USFM attributes for a 'w' element inside a reading, e.g., strong="4129 b" x-morph="HNcmsa" x-id="08QyS"
            (see validateAndLoadWord for ordinary words).
        """
        attributes = []
        for attrib,name in ( ('lemma','lemma'),('morph','x-morph'),('type','x-wType'),('src','x-src'),('gloss','x-gloss'),('xlit','x-xlit'),('n','x-cantillationLevel'),('ID','x-id'),('id','x-id') ):
            value = element.get( attrib )
            if not value: continue
            if f'w/@{attrib}' in self.workPrefixes: value = f"{self.workPrefixes[f'w/@{attrib}']}:{value}"
            if attrib == 'lemma':
                strongs, value = splitOSISLemma( value )
                if strongs: attributes.append( f'strong="{strongs}"' )
                if not value: continue
            attributes.append( f'{name}="{value}"' )
        return ' '.join( attributes )
    # end of getWordAttributeString


    def validateHighlight( self, thisBook, element, locationDescription, verseMilestone, loadErrors ) -> None:
        """
        Also handles the tail.

        Might be nested like:
            <hi type="bold"><hi type="italic">buk</hi></hi> tainoraun ämän
        Nesting doesn't currently work here.
        """
        assert isinstance( thisBook, BibleBook )
        location = "validateHighlight: " + locationDescription
        #BibleOrgSysGlobals.checkXMLNoSubelements( element, location+" at "+verseMilestone, 'gb5g', loadErrors )
        highlightedText, highlightedTail = element.text, element.tail
        #if not highlightedText: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "validateHighlight", repr(highlightedText), repr(highlightedTail), repr(location), repr(verseMilestone) )
        #if BibleOrgSysGlobals.debugFlag: assert highlightedText # No text if nested!
        highlightType = None
        for attrib,value in element.items():
            if attrib=='type':
                highlightType = value
            else:
                logging.warning( f"7kj3 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} element of {element.tag} at {location}" )
                countNotKeptAttribute( element, attrib )
                loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} element of {element.tag} at {location} (7kj3)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if highlightType == 'italic': marker = 'it'
        elif highlightType == 'bold': marker = 'bd'
        elif highlightType == 'emphasis': marker = 'em'
        elif highlightType == 'small-caps': marker = 'sc'
        elif highlightType == 'super': marker = 'ord'
        elif highlightType == 'normal': marker = 'no'
        elif BibleOrgSysGlobals.debugFlag:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'validateHighlight: highlightX', highlightType, locationDescription, verseMilestone )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
        thisBook.appendToLastLine( f'\\{marker} {clean(highlightedText)}\\{marker}*' )
        for subelement in element:
            if subelement.tag == OSISXMLBible.OSISNameSpace+'hi':
                sublocation = "hi of " + locationDescription
                self.validateHighlight( thisBook, subelement, sublocation, verseMilestone, loadErrors ) # recursive call
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'note':
                sublocation = "note of " + locationDescription
                self.validateCrossReferenceOrFootnote( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            else:
                logging.error( f"bdhj Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {location}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {location} (bdhj)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if highlightedTail and highlightedTail.strip(): thisBook.appendToLastLine( clean(highlightedTail) )
    # end of validateHighlight


    def validateRDG( self, thisBook, element, locationDescription, verseMilestone, loadErrors ) -> None:
        """
        Also handles the tail.

        Might be nested like:
            <hi type="bold"><hi type="italic">buk</hi></hi> tainoraun ämän

        The reading is loaded as \\fqa (and any open \\fq catchword is closed first)
            so that, e.g., the WLC <catchWord>ketiv</catchWord><rdg type="x-qere">qere</rdg>
            becomes \\fq ketiv\\fq* \\fqa qere\\fqa* rather than running the two words together.
        Nesting doesn't currently work here.
        """
        assert isinstance( thisBook, BibleBook )
        location = 'validateRDG: ' + locationDescription
        BibleOrgSysGlobals.checkXMLNoTail( element, location+" at "+verseMilestone, 'c54b', loadErrors )

        # Process the attributes first
        readingType = None
        for attrib,value in element.items():
            if attrib=='type':
                readingType = value
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'readingType', readingType )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag:
                    assert readingType in ('x-qere','x-accent')
            else:
                logging.warning( f"2s3d Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub2-element of {element.tag} at {location}" )
                countNotKeptAttribute( element, attrib )
                loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub2-element of {element.tag} at {location} (2s3d)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

        lastText = thisBook._rawLines[-1][1] if thisBook._rawLines else ''
        if lastText.rfind( '\\fq ' ) > lastText.rfind( '\\fq*' ): # catchword still open
            thisBook.appendToLastLine( '\\fq*' )
        hasReading = bool( (element.text and element.text.strip()) or len(element) ) # Can be empty, e.g., WLC ketiv without a qere
        if hasReading:
            thisBook.appendToLastLine( '\\fqa ' if thisBook._rawLines[-1][1].endswith( ' ' ) else ' \\fqa ' )
        if element.text and element.text.strip(): thisBook.appendToLastLine( clean(element.text).lstrip() ) # Skip any XML formatting whitespace
        for subelement in element:
            if subelement.tag == OSISXMLBible.OSISNameSpace+'w':
                # e.g., \\+w word|strong="4129 b" x-morph="HNcmsa"\\+w* (exports and displays just use the word)
                sublocation = "validateRDG: w of rdg of " + locationDescription
                rdgWord = clean( ''.join( subelement.itertext() ), loadErrors, sublocation, verseMilestone )
                if rdgWord:
                    if thisBook._rawLines[-1][1].endswith( '׀' ): thisBook.appendToLastLine( ' ' ) # Paseq is spaced as in the verse text
                    attributeString = self.getWordAttributeString( subelement )
                    if readingType=='x-qere' and not subelement.get( 'type' ): # So it's like type="x-ketiv" for the word in the text
                        attributeString += f"{' ' if attributeString else ''}x-wType=\"x-qere\""
                    if attributeString: rdgWord = f'\\+w {rdgWord}|{attributeString}\\+w*'
                    thisBook.appendToLastLine( rdgWord )
                rdgWordTail = clean( subelement.tail, loadErrors, sublocation, verseMilestone )
                if rdgWordTail: thisBook.appendToLastLine( rdgWordTail )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'seg': # cross-references ???
                sublocation = "validateRDG: seg of rdg of " + locationDescription
                if subelement.get( 'type' ) == 'x-paseq' and not thisBook._rawLines[-1][1].endswith( ' ' ):
                    thisBook.appendToLastLine( ' ' ) # Paseq is spaced as in the verse text
                self.validateAndLoadSEG( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'hi':
                sublocation = "validateRDG: hi of rdg of " + locationDescription
                self.validateHighlight( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            else:
                logging.error( f"3dxm Unprocessed {verseMilestone!r} subelement ({subelement.tag}) in {subelement.text} at {location}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {verseMilestone!r} subelement ({subelement.tag}) in {subelement.text} at {location} (3dxm)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if hasReading:
            lastMarker, lastText = thisBook._rawLines[-1]
            thisBook._rawLines[-1] = (lastMarker, lastText.rstrip(' ')) # e.g., after the tail of the last word
            thisBook.appendToLastLine( '\\fqa*' )
        if element.tail and element.tail.strip(): thisBook.appendToLastLine( clean(element.tail) )
    # end of validateRDG


    def validateProperName( thisBook, element, locationDescription, verseMilestone, loadErrors ) -> None:
        """
        """
        location = "validateProperName: " + locationDescription
        BibleOrgSysGlobals.checkXMLNoAttributes( element, location+" at "+verseMilestone, 'hsd8', loadErrors )
        BibleOrgSysGlobals.checkXMLNoSubelements( element, location+" at "+verseMilestone, 'ks91', loadErrors )
        divineName = element.text
        thisBook.appendToLastLine( f'\\pn {clean(divineName)}\\pn*' )
        if element.tail and element.tail.strip(): thisBook.appendToLastLine( clean(element.tail) )
    # end of validateProperName


    def validateCrossReferenceOrFootnote( self, thisBook, element, locationDescription, verseMilestone, loadErrors ) -> None:
        """
        Check/validate and process a cross-reference or footnote.
        """
        assert isinstance( thisBook, BibleBook )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "validateCrossReferenceOrFootnote at", locationDescription, verseMilestone )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"element tag={element.tag!r} text={element.text!r} tail={element.tail!r} attr={element.items()} ch={element}" )
        location = "validateCrossReferenceOrFootnote: " + locationDescription

        noteType = noteN = noteOsisRef = noteOsisID = notePlacement = noteResp = None
        for attrib,value in element.items():
            if attrib=='type': noteType = value # cross-reference or empty for a footnote
            elif attrib=='n': noteN = value
            elif attrib=='osisRef': noteOsisRef = value
            elif attrib=='osisID': noteOsisID = value
            elif attrib=='placement': notePlacement = value
            elif attrib=='resp': noteResp = value
            else:
                logging.warning( f"2s4d Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {element.tag} at {location}" )
                countNotKeptAttribute( element, attrib )
                loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {element.tag} at {location} (2s4d)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, notePlacement )
        if notePlacement and BibleOrgSysGlobals.debugFlag: assert notePlacement in ('foot','inline')
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"  Note attributes: noteType={noteN!r} noteN={noteOsisRef!r} noteOsisRef={noteOsisID!r} noteOsisID={verseMilestone!r} at {noteType}" )

        guessed = False
        openFieldname = None
        if not noteType: # easier to handle later if we decide what it is now
            if not element.items(): # it's just a note with NO ATTRIBUTES at all
                noteType = 'footnote'
            else: # we have some attributes
                noteType = 'footnote' if noteN else 'crossReference'
            guessed = True
        #assert noteType and noteN
        if noteType == 'crossReference':
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  noteType =", noteType, "noteN =", noteN, "notePlacement =", notePlacement )
            if BibleOrgSysGlobals.debugFlag:
                if notePlacement: assert notePlacement == 'inline'
            if not noteN: noteN = '-'
            thisBook.appendToLastLine( f'\\x {noteN}' )
            openFieldname = 'x'
        elif noteType == 'footnote':
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  noteType =", noteType, "noteN =", noteN )
            if BibleOrgSysGlobals.debugFlag: assert not notePlacement
            if not noteN: noteN = '+'
            thisBook.appendToLastLine( f'\\f {noteN} ' )
            openFieldname = 'f'
        elif noteType == 'study':
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  noteType =", noteType, "noteN =", noteN )
            if BibleOrgSysGlobals.debugFlag: assert not notePlacement
            if not noteN: noteN = '+'
            thisBook.appendToLastLine( f'\\f {noteN} ' )
            openFieldname = 'f'
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "study note1", location, "Type =", noteType, "N =", noteN, "Ref =", noteOsisRef, "ID =", noteOsisID, "p =", notePlacement ); assert False, "We want to stop here"
        elif noteType == 'translation':
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  noteType =", noteType, "noteN =", noteN, "notePlacement =", notePlacement )
            if BibleOrgSysGlobals.debugFlag:
                if notePlacement: assert notePlacement == 'foot'
            if not noteN: noteN = '+'
            thisBook.appendToLastLine( f'\\f {noteN} ' )
            openFieldname = 'f'
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "study note1", location, "Type =", noteType, "N =", noteN, "Ref =", noteOsisRef, "ID =", noteOsisID, "p =", notePlacement ); assert False, "We want to stop here"
        elif noteType == 'variant':
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  noteType =", noteType, "noteN =", noteN )
            if BibleOrgSysGlobals.debugFlag: assert not notePlacement
            # What do we do here ???? XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
            if not noteN: noteN = '+'
            thisBook.appendToLastLine( f'\\f {noteN} ' )
            openFieldname = 'f'
        elif noteType == 'alternative':
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  noteType =", noteType, "noteN =", noteN )
            if BibleOrgSysGlobals.debugFlag: assert not notePlacement
            # What do we do here ???? XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
            if not noteN: noteN = '+'
            thisBook.appendToLastLine( f'\\f {noteN} ' )
            openFieldname = 'f'
        elif noteType == 'exegesis':
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  noteType =", noteType, "noteN =", noteN )
            if BibleOrgSysGlobals.debugFlag: assert not notePlacement
            # What do we do here ???? XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
            if not noteN: noteN = '+'
            thisBook.appendToLastLine( f'\\f {noteN} ' )
            openFieldname = 'f'
        elif noteType == 'x-index':
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  noteType =", noteType, "noteN =", noteN )
            if BibleOrgSysGlobals.debugFlag: assert notePlacement in ('inline',)
            if not noteN: noteN = '~'
            thisBook.appendToLastLine( f'\\f {noteN} ' ) # Not sure what this is ???
            openFieldname = 'f'
        elif noteType == 'x-strongsMarkup':
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  noteType =", noteType, "noteN =", noteN, repr(notePlacement) )
            if BibleOrgSysGlobals.debugFlag: assert notePlacement is None
            if not noteN: noteN = '+ '
            thisBook.appendToLastLine( f'\\str {noteN} ' )
            openFieldname = 'str'
        else:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, "validateCrossReferenceOrFootnote note1", repr(noteType) )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
        noteText = clean( element.text, loadErrors, location, verseMilestone )
        #if not noteText or noteText.isspace(): # Maybe we can infer the anchor reference
        #    if verseMilestone and verseMilestone.count('.')==2: # Something like Gen.1.3
        #        noteText = verseMilestone.split('.',1)[1] # Just get the verse reference like "1.3"
        #    else: noteText = ''
        if noteText and not noteText.isspace(): # In some OSIS files, this is the anchor reference (in others, that's put in the tail of an enclosed reference subelement)
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "vm", verseMilestone, repr(noteText) ); assert False, "We want to stop here"
            #if verseMilestone.startswith( 'Matt.6'): assert False, "We want to stop here"
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  noteType = {noteType}, noteText = {noteText!r}" )
            if noteType == 'crossReference': # This could be something like '1:6:' or '1:8: a'
                thisBook.appendToLastLine( f'\\xt {clean(noteText)}' )
            elif noteType == 'footnote': # This could be something like '4:3 In Greek: some note.' or it could just be random text
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {noteType=}, {noteText=!r}" )
                if BibleOrgSysGlobals.debugFlag: assert noteText
                if ':' in noteText and noteText[0].isdigit(): # Let's roughly assume that it starts with a chapter:verse reference
                    bits = noteText.split( None, 1 )
                    if BibleOrgSysGlobals.debugFlag: assert len(bits) == 2
                    try: sourceText, footnoteText = bits
                    except ValueError: sourceText, footnoteText = noteText, ''
                    if BibleOrgSysGlobals.debugFlag: assert sourceText and footnoteText
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  footnoteSource = {footnoteSource!r}, sourceText = {sourceText!r}" )
                    if not sourceText[-1] == ' ': sourceText += ' '
                    thisBook.appendToLastLine( f'\\fr {sourceText}' )
                    thisBook.appendToLastLine( f'\\ft {footnoteText}'  )
                else: # Let's assume it's a simple note
                    thisBook.appendToLastLine( f'\\ft {noteText}' )
            elif noteType == 'exegesis':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Need to handle exegesis note properly here" ) # … xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
                thisBook.appendToLastLine( f'\\ft {clean(noteText)}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "exegesis note fl35", location, "Type =", noteType, "N =", repr(noteN), "Ref =", noteOsisRef, "ID =", noteOsisID, "p =", notePlacement )
            elif noteType == 'study':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Need to handle study note properly here" ) # … xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
                thisBook.appendToLastLine( f'\\ft {clean(noteText)}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "study note dg32", location, "Type =", noteType, "N =", repr(noteN), "Ref =", noteOsisRef, "ID =", noteOsisID, "p =", notePlacement )
            elif noteType == 'translation':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Need to handle translation note properly here" ) # … xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
                thisBook.appendToLastLine( f'\\ft {clean(noteText)}' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "translation note fgd1", location, "Type =", noteType, "N =", noteN, "Ref =", noteOsisRef, "ID =", noteOsisID, "p =", notePlacement )
            elif noteType == 'x-index':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Need to handle index note properly here" ) # … xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
                #thisBook.addLine( 'ix~', noteText )
                thisBook.appendToLastLine( f'\\ft {clean(noteText)}' )
            elif noteType == 'x-strongsMarkup':
                thisBook.appendToLastLine( f'\\ft {noteText}' )
            else:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "note2", noteType )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
        for subelement in element:
            if subelement.tag == OSISXMLBible.OSISNameSpace+'reference': # cross-references
                sublocation = "validateCrossReferenceOrFootnote: reference of " + locationDescription
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Have", sublocation, "7h3f" )
                referenceText = (subelement.text if subelement.text is not None else '').strip()
                referenceTail = (subelement.tail if subelement.tail is not None else '').strip()
                referenceOsisRef = referenceType = None
                for attrib,value in subelement.items():
                    if attrib=='osisRef': referenceOsisRef = value
                    elif attrib=='type': referenceType = value
                    else:
                        logging.warning( f"1sc5 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation}" )
                        countNotKeptAttribute( subelement, attrib )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation} (1sc5)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  reference attributes: noteType={noteType!r}, referenceText={referenceText!r}, referenceOsisRef={referenceOsisRef!r}, referenceType={referenceType!r}, referenceTail={referenceTail!r}" )
                if referenceText and not referenceType: # Maybe we can infer the anchor reference
                    if verseMilestone and verseMilestone.count('.')==2: # Something like Gen.1.3
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'vm', verseMilestone )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'ror', referenceOsisRef )
                        anchor = verseMilestone.split('.',1)[1] # Just get the verse reference like "1.3"
                        #referenceType = 'source' # so it works below for cross-references
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'rt', referenceText )
                        if noteType=='crossReference':
                            #assert not noteText and not referenceTail
                            if noteText and not noteText.isspace():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'nt', repr(noteText) )
                                # The following code doesn't work great for bridged verses,
                                #   e.g., <verse sID="Rom.9.11" osisID="Rom.9.11 Rom.9.12"/> (bridge isn't in verseMilestone)
                                if anchor in noteText or anchor.replace('.',':') in noteText \
                                or ( noteText[0].isdigit() and (':' in noteText or '.' in noteText) and '-' in noteText ):
                                    anchor = noteText
                                else:
                                    logging.error( f"What do we do here with the {verseMilestone!r} note at {noteText}" )
                                    loadErrors.append( f"What do we do here with the {verseMilestone!r} note at {noteText}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"What do we do here with the {verseMilestone!r} note at {noteText}" )
                                        assert False, "We want to stop here"
                            thisBook.appendToLastLine( f'\\xo {anchor}' )
                            continue
                        elif noteType=='footnote':
                            thisBook.addLine( 'v~', anchor ) # There's no USFM for this
                        else:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'CATERPILLAR', sublocation, verseMilestone, noteType, referenceType, referenceText )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                if noteType=='crossReference' and referenceType=='source':
                    #assert not noteText and not referenceTail
                    if BibleOrgSysGlobals.debugFlag: assert not noteText or noteText.isspace()
                    thisBook.appendToLastLine( f'\\xt {referenceText}' )
                elif noteType=='crossReference' and not referenceType and referenceOsisRef is not None:
                    if 0 and USFMResults and USFMResults[-1][0]=='xt': # Combine multiple cross-references into one xt field
                        thisBook.appendToLastLine( f'\\xt {USFMResults.pop()[1]+referenceText}' )
                    else:
                        thisBook.appendToLastLine( f'\\xt {clean(referenceText)}' )
                elif noteType=='footnote' and referenceType=='source':
                    if BibleOrgSysGlobals.debugFlag: assert referenceText and not noteText
                    if not referenceText[-1] == ' ': referenceText += ' '
                    thisBook.appendToLastLine( f'\\fr {clean(referenceText)}' )
                elif noteType=='study' and referenceType=='source': # This bit needs fixing up properly …xxxxxxxxxxxxxxxxxxxxxxxxxxxxx
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"rT={referenceText!r} nT={noteText!r} rTail={referenceTail!r}" )
                    if BibleOrgSysGlobals.debugFlag: assert referenceText and not noteText.strip()
                    if not referenceText[-1] == ' ': referenceText += ' '
                    #else: logging.warning( f"How come there's no tail? rT={referenceText!r} nT={noteText!r} rTail={referenceTail!r}" )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "study note3", location, "Type =", noteType, "N =", noteN, "Ref =", noteOsisRef, "ID =", noteOsisID, "p =", notePlacement ); assert False, "We want to stop here"
                elif noteType=='translation' and referenceType=='source': # This bit needs fixing up properly …xxxxxxxxxxxxxxxxxxxxxxxxxxxxx
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{self.abbreviation}: rT={referenceText!r} nT={noteText!r} rTail={referenceTail!r}" )
                        assert referenceText and not noteText
                    if not referenceText[-1] == ' ': referenceText += ' '
                    thisBook.appendToLastLine( f'\\fr {referenceText}' )
                elif noteType=='translation' and referenceType is None: # This bit needs fixing up properly …xxxxxxxxxxxxxxxxxxxxxxxxxxxxx
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{self.abbreviation}: rT={referenceText!r} nT={noteText!r} rTail={referenceTail!r}" )
                        #assert referenceText
                    if noteText:
                        thisBook.appendToLastLine( f'\\fr {referenceText} \\ft {noteText}' )
                    else:
                        if referenceText and referenceText[-1]!=' ': referenceText += ' '
                        thisBook.appendToLastLine( f'\\fr {referenceText}' )
                else:
                    logging.critical( f"Don't know how to handle notetype={noteType!r} and referenceType={referenceType!r} yet" )
                    loadErrors.append( f"Don't know how to handle notetype={noteType!r} and referenceType={referenceType!r} yet" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                for sub2element in subelement: # Can have nested references in some OSIS files
                    if sub2element.tag == OSISXMLBible.OSISNameSpace+'reference': # cross-references
                        sub2location = "validateCrossReferenceOrFootnote: reference of reference of " + locationDescription
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Have", sub2location, "w3r5" )
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location+" at "+verseMilestone, '67t4', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location+" at "+verseMilestone, '6hnm', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location+" at "+verseMilestone, 'x3b7', loadErrors )
                        subreferenceText = sub2element.text
                        if BibleOrgSysGlobals.debugFlag: assert noteType == 'crossReference'
                        thisBook.appendToLastLine( f'\\xo {subreferenceText}' )
                    elif sub2element.tag == OSISXMLBible.OSISNameSpace+'foreign':
                        sub2location = "validateCrossReferenceOrFootnote: foreign of reference of " + locationDescription
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location+" at "+verseMilestone, '67t4', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location+" at "+verseMilestone, '6hnm', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location+" at "+verseMilestone, 'x3b7', loadErrors )
                        subreferenceText = sub2element.text
                        thisBook.appendToLastLine( f'\\tl {clean(subreferenceText)}\\tl*' )
                    elif sub2element.tag == OSISXMLBible.OSISNameSpace+'seg':
                        sub2location = "validateCrossReferenceOrFootnote: seg of reference of " + locationDescription
                        self.validateAndLoadSEG( thisBook, sub2element, sub2location, verseMilestone, loadErrors )
                    else:
                        logging.error( f"7h45 Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation}" )
                        countNotKeptElement( sub2element )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation} (7h45)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.abbreviation, sub2element.tag ); assert False, "We want to stop here"
                if referenceTail and referenceTail.strip():
                    thisBook.appendToLastLine( f"\\{('xt' if noteType=='crossReference' else 'ft')} {clean(referenceTail)}" )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'q':
                sublocation = "validateCrossReferenceOrFootnote: q of " + locationDescription
                qWho = qReferenceType = qMarker = None
                for attrib,value in subelement.items():
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, attrib, value )
                    if attrib=='who': qWho = value
                    elif attrib=='type': qReferenceType = value
                    elif attrib=='marker': qMarker = value # usually a quote character
                    else:
                        logging.warning( f"3d4r Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation}" )
                        countNotKeptAttribute( subelement, attrib )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation} (3d4r)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if qReferenceType: assert qReferenceType in ('x-footnote',)
                    if qMarker:
                        assert qMarker in ( "'", '"', )
                        if BibleOrgSysGlobals.debugFlag: assert not (qWho or qReferenceType)
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "noteType", repr(noteType) )
                if BibleOrgSysGlobals.debugFlag: assert noteType in ('footnote','translation','study')
                qText = subelement.text.strip() if subelement.text else ''
                qTail = subelement.tail
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'qText', repr(qText) )
                #if BibleOrgSysGlobals.debugFlag: assert qText
                if '\n' in qText: # why's this
                    qText = qText.replace( '\n', '\\fp ' )
                thisBook.appendToLastLine( f'\\fq {qText}' )
                for sub2element in subelement:
                    if sub2element.tag == OSISXMLBible.OSISNameSpace+'transChange':
                        #sub2location = "validateCrossReferenceOrFootnote: transChange of " + locationDescription
                        self.validateTransChange( thisBook, sub2element, sublocation, verseMilestone, loadErrors ) # Also handles the tail
                    else:
                        logging.error( f"gk23 Unprocessed {verseMilestone!r} sub-element ({sub2element.tag}) in {sub2element.text} at {sublocation}" )
                        countNotKeptElement( sub2element )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({sub2element.tag}) in {sub2element.text} at {sublocation} (gk23)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                if qTail and qTail.strip():
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'qTail', repr(qTail) )
                    thisBook.appendToLastLine( f'\\ft {clean(qTail)}' )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'catchWord':
                sublocation = "validateCrossReferenceOrFootnote: catchWord of " + locationDescription
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation+" at "+verseMilestone, '2w43', loadErrors )
                catchWordText, catchWordTail = subelement.text, subelement.tail
                if noteType == 'footnote':
                    thisBook.appendToLastLine( f'\\fq {clean(catchWordText)}' )
                    for sub2element in subelement: # Can have nested catchWords in some (horrible) OSIS files)
                        if sub2element.tag == OSISXMLBible.OSISNameSpace+'catchWord': #
                            sub2location = "validateCrossReferenceOrFootnote: catchWord of catchWord of " + locationDescription
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Have", sub2location, "j2f6" )
                            BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location+" at "+verseMilestone, '2d4r', loadErrors )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location+" at "+verseMilestone, '23c6', loadErrors )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location+" at "+verseMilestone, 'c456n', loadErrors )
                            subCatchWordText = sub2element.text
                            if BibleOrgSysGlobals.debugFlag: assert noteType == 'footnote'
                            thisBook.appendToLastLine( f'\\fq {subCatchWordText}' )
                        else:
                            logging.error( f"8j6g Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation}" )
                            countNotKeptElement( sub2element )
                            loadErrors.append( f"Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation} (8j6g)" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif noteType == 'translation':
                    thisBook.appendToLastLine( f'\\fq {clean(catchWordText)}' )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, 'fh36', loadErrors )
                elif noteType == 'variant':
                    thisBook.appendToLastLine( f'\\fq {clean(catchWordText)}' )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, 'fh37', loadErrors )
                elif noteType in ('alternative','study','exegesis','x-index'): # e.g., KJV study notes
                    thisBook.appendToLastLine( f'\\fq {clean(catchWordText)}' )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, 'fh38', loadErrors )
                else:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                        vPrint( 'Never', DEBUGGING_THIS_MODULE, f"{noteType!r} note not handled FG35" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                if catchWordTail:
                    thisBook.appendToLastLine( f'\\fq* {clean(catchWordTail).lstrip()}' ) # Do we need the space
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'hi':
                sublocation = "validateCrossReferenceOrFootnote: hi of " + locationDescription
                self.validateHighlight( thisBook, subelement, sublocation, verseMilestone, loadErrors ) # Also handles the tail
                justFinishedLG = False
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'rdg':
                sublocation = "validateCrossReferenceOrFootnote: rdg of " + locationDescription
                self.validateRDG( thisBook, subelement, sublocation, verseMilestone, loadErrors ) # Also handles the tail
                justFinishedLG = False
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'divineName':
                sublocation = "validateCrossReferenceOrFootnote: divineName of " + locationDescription
                self.validateDivineName( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'name':
                sublocation = "validateCrossReferenceOrFootnote: name of " + locationDescription
                validateProperName( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'seg': # cross-references
                sublocation = "validateCrossReferenceOrFootnote: seg of " + locationDescription
                self.validateAndLoadSEG( thisBook, subelement, sublocation, verseMilestone, loadErrors ) # Also handles the tail
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'note':
                sublocation = "validateCrossReferenceOrFootnote: note of " + locationDescription
                noteText = subelement.text
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, 'vw24', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation+" at "+verseMilestone, 'plq2', loadErrors )
                # Process the attributes
                notePlacement = noteOsisRef = noteOsisID = noteType = None
                for attrib,value in subelement.items():
                    if attrib=='type': noteType = value
                    elif attrib=='placement': notePlacement = value
                    elif attrib=='osisRef': noteOsisRef = value
                    elif attrib=='osisID': noteOsisID = value
                    else:
                        logging.warning( f"f5j3 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation}" )
                        countNotKeptAttribute( subelement, attrib )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation} (f5j3)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                logging.error( f"odf3 Unprocessed note: {repr(noteText)} {repr(noteType)} {repr(notePlacement)} {repr(noteOsisRef)} {repr(noteOsisID)}" )
                loadErrors.append( f"Unprocessed note: {repr(noteText)} {repr(noteType)} {repr(notePlacement)} {repr(noteOsisRef)} {repr(noteOsisID)} (odf3)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'transChange':
                sublocation = "validateCrossReferenceOrFootnote: transChange of " + locationDescription
                self.validateTransChange( thisBook, subelement, sublocation, verseMilestone, loadErrors ) # Also handles the tail
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'foreign':
                sublocation = "validateCrossReferenceOrFootnote: foreign of " + locationDescription
                fText = subelement.text
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, 'cbf6', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation+" at "+verseMilestone, 'cbf4', loadErrors )
                # Process the attributes
                fN = None
                for attrib,value in subelement.items():
                    if attrib=='n': fN = value
                    else:
                        logging.warning( f"h0j3 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation}" )
                        countNotKeptAttribute( subelement, attrib )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation} (h0j3)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                logging.error( f'Unused {fText!r} foreign field at {sublocation+" at "+verseMilestone}' )
                loadErrors.append( f'Unused {fText!r} foreign field at {sublocation+" at "+verseMilestone}' )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            else:
                logging.error( f"1d54 Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {location}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {location} (1d54)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if openFieldname: thisBook.appendToLastLine( f'\\{openFieldname}*' )
        #if element.tail and element.tail.strip(): thisBook.appendToLastLine( clean(element.tail) )
        noteTail = clean( element.tail, loadErrors, location, verseMilestone )
        if noteTail: thisBook.appendToLastLine( noteTail )
    # end of OSISXMLBible.validateCrossReferenceOrFootnote


    def validateTransChange( self, thisBook, element, location, verseMilestone, loadErrors ) -> None:
        """
        Handle a transChange element and return a string.
        """
        assert isinstance( thisBook, BibleBook )
        sublocation = "validateTransChange: transChange of " + location
        # Process the attributes
        transchangeType = None
        for attrib,value in element.items():
            if attrib=='type': transchangeType = value
            else:
                logging.warning( f"8q1k Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation}" )
                countNotKeptAttribute( element, attrib )
                loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation} (8q1k)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if BibleOrgSysGlobals.debugFlag: assert transchangeType in ('added',)
        tcText = clean(element.text) if element.text else ''
        thisBook.appendToLastLine( f'\\add {tcText}' )
        # Now process the subelements
        for subelement in element:
            if subelement.tag == OSISXMLBible.OSISNameSpace+'w':
                sublocation = "validateTransChange: w of transChange of " + location
                self.validateAndLoadWord( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'divineName':
                sublocation = "validateTransChange: divineName of transChange of " + location
                self.validateDivineName( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'name':
                sublocation = "validateTransChange: name of transChange of " + location
                validateProperName( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'note':
                sublocation = "validateTransChange: note of transChange of " + location
                self.validateCrossReferenceOrFootnote( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'seg':
                sublocation = "validateTransChange: seg of transChange of " + location
                self.validateAndLoadSEG( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            else:
                logging.error( f"dfv3 Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {sublocation}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {sublocation} (dfv3)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        tcTail = clean(element.tail) if element.tail else ''
        thisBook.appendToLastLine( f'\\add*{tcTail}' )
    # end of validateTransChange


    def validateVerseElement( self, thisBook, element, verseMilestone, chapterMilestone, locationDescription, loadErrors ):
        """
        Check/validate and process a verse element.

        This currently handles three types of OSIS files:
            1/ Has verse start milestones and end milestones
            2/ Has verse start milestones but no end milestones
            3/ Verse elements are containers for the actual verse information

        Returns one of the following:
            OSIS verse ID string for a startMilestone
            '' for an endMilestone
            'verseContainer.' + verse number string for a container
            'verseContents#' + verse number string + '#' + verse contents for a verse contained within the <verse>…</verse> markers
        """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"OSISXMLBible.validateVerseElement at {locationDescription} with {chapterMilestone!r} and {verseMilestone!r}" )
        assert isinstance( thisBook, BibleBook )
        location = "validateVerseElement: " + locationDescription
        verseText = element.text
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "vT", verseText )
        #BibleOrgSysGlobals.checkXMLNoText( element, location+" at "+verseMilestone, 'x2f5', loadErrors )
        OSISVerseID = sID = eID = n = None
        for attrib,value in element.items():
            if attrib=='osisID': OSISVerseID = value
            elif attrib=='sID': sID = value
            elif attrib=='eID': eID = value
            elif attrib=='n': n = value
            else:
                displayTag = element.tag[len(self.OSISNameSpace):] if element.tag.startswith(self.OSISNameSpace) else element.tag
                logging.warning( f"8jh6 Unprocessed {location!r} attribute ({attrib}) in {value} subelement of {displayTag}" )
                countNotKeptAttribute( element, attrib )
                loadErrors.append( f"Unprocessed {location!r} attribute ({attrib}) in {value} subelement of {displayTag} (8jh6)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f" validateVerseElement attributes: OSISVerseID = {OSISVerseID!r} sID = {sID!r} eID = {eID!r} n = {n!r}" )
        if sID and eID:
            logging.critical( f"Invalid combined sID and eID verse attributes in {location}: {element.items()}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if sID and not OSISVerseID:
            logging.error( f"Missing verse attributes in {location}: {element.items()}" )
            loadErrors.append( f"Missing verse attributes in {location}: {element.items()}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

        # See if this is a milestone or a verse container
        if len(element)==0 and ( sID or eID ): # it's a milestone (no sub-elements)
            if BibleOrgSysGlobals.debugFlag: assert not verseText
            if sID and OSISVerseID and not eID: # we have a start milestone
                if verseMilestone: # but we already have an open milestone
                    if self.haveEIDs:
                        logging.error( f"Got a {sID} verse milestone while {verseMilestone} is still open at {location}" )
                        loadErrors.append( f"Got a {sID} verse milestone while {verseMilestone} is still open at {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                verseMilestone = sID
                #for char in (' ','-'):
                #    if char in verseMilestone: # it contains a range like 'Mark.6.17 Mark.6.18' or 'Mark.6.17-Mark.6.18'
                #        chunks = verseMilestone.split( char )
                #        if BibleOrgSysGlobals.debugFlag: assert len(chunks) == 2
                #        verseMilestone = chunks[0] # Take the start of the range
                #if not verseMilestone.count('.')==2: logging.error( f"validateVerseElement: {verseMilestone} verse milestone seems wrong format for {OSISVerseID}" )
                vmBits, cmBits = verseMilestone.split( '.' ), chapterMilestone.split( '.' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "cv milestone stuff", repr(verseMilestone), repr(chapterMilestone), vmBits, cmBits )
                if chapterMilestone.startswith( 'chapterContainer.' ): # The chapter is a container but the verse is a milestone!
                    if not verseMilestone.startswith( chapterMilestone[17:] ):
                        logging.error( f"{chapterMilestone!r} verse milestone seems wrong in {location!r} chapter milestone at {verseMilestone}" )
                        loadErrors.append( f"{chapterMilestone!r} verse milestone seems wrong in {location!r} chapter milestone at {verseMilestone}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif vmBits[0:2] != cmBits[0:2]:
                    logging.error( f"This {chapterMilestone!r} verse milestone seems wrong in {location!r} chapter milestone at {verseMilestone}" )
                    loadErrors.append( f"This {chapterMilestone!r} verse milestone seems wrong in {location!r} chapter milestone at {verseMilestone}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            elif eID and not OSISVerseID and not sID: # we have an end milestone
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here", repr(verseMilestone), repr(OSISVerseID), repr(sID), repr(eID) )
                self.haveEIDs = True
                if verseMilestone:
                    if eID==verseMilestone: pass # Good -- the end milestone matched the open start milestone
                    else:
                        logging.error( f"{eID!r} verse milestone end didn't match last end milestone {location!r} at {verseMilestone}" )
                        loadErrors.append( f"{eID!r} verse milestone end didn't match last end milestone {location!r} at {verseMilestone}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                else:
                    logging.critical( f"Have {location!r} verse end milestone but no verse start milestone encountered at {eID}" )
                    loadErrors.append( f"Have {location!r} verse end milestone but no verse start milestone encountered at {eID}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                return '' # end milestone closes any open milestone
            else:
                logging.critical( f"Unrecognized verse milestone in {location}: {element.items()}" )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", verseMilestone ); assert False, "We want to stop here"
                return '' # don't have any other way to handle this

            if verseMilestone: # have an open milestone
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "'"+verseMilestone+"'" )
                if BibleOrgSysGlobals.debugFlag: assert ' ' not in verseMilestone
                if '-' in verseMilestone: # Something like Jas.1.7-Jas.1.8
                    chunks = verseMilestone.split( '-' )
                    if len(chunks) != 2:
                        logging.error( f"Shouldn't have multiple hyphens in verse milestone {verseMilestone!r}" )
                        loadErrors.append( f"Shouldn't have multiple hyphens in verse milestone {verseMilestone!r}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    bits1 = chunks[0].split( '.' )
                    if len(bits1) != 3:
                        logging.error( f"Expected three components before hyphen in verse milestone {verseMilestone!r}" )
                        loadErrors.append( f"Expected three components before hyphen in verse milestone {verseMilestone!r}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    bits2 = chunks[1].split( '.' )
                    if len(bits2) != 3:
                        logging.error( f"Expected three components after hyphen in verse milestone {verseMilestone!r}" )
                        loadErrors.append( f"Expected three components after hyphen in verse milestone {verseMilestone!r}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        bits2 = [bits1[0],bits1[1],'999'] # Try to do something intelligent
                    thisBook.addLine( 'v', bits1[2]+'-'+bits2[2] )
                else: # no hyphen
                    bits = verseMilestone.split( '.' )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "sdfssf", verseMilestone, bits )
                    if BibleOrgSysGlobals.debugFlag: assert len(bits) >= 3
                    thisBook.addLine( 'v', bits[2]+' ' )
                vTail = clean(element.tail) # Newlines and leading spaces are irrelevant to USFM formatting
                if vTail: # This is the main text of the verse (follows the verse milestone)
                    thisBook.appendToLastLine( vTail )
                return verseMilestone
            if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here" # Should not happen

        else: # not a milestone -- it's verse container
            BibleOrgSysGlobals.checkXMLNoTail( element, location+" at "+verseMilestone, 's2d4', loadErrors )
            bits = OSISVerseID.split('.')
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "OSISXMLBible.validateVerseElement verse container bits", bits, 'vT', verseText )
            if BibleOrgSysGlobals.debugFlag: assert len(bits)==3 and bits[1].isdigit() and bits[2].isdigit()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "validateVerseElement: Have a verse container at", verseMilestone )
            if verseText and verseText.strip():
                if self.source == "ftp://unboundftp.biola.edu/pub/albanian_utf8.zip": # Do some special handling
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here", "&amp;quot;" in verseText, "&quot;" in verseText )
                    verseText = verseText.lstrip().replace('&quot;','"').replace('&lt;','<').replace('&gt;','>') # Fix some encoding issues
                    if "&" in verseText: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Still have ampersand in {verseText!r}" )
                return 'verseContents#' + bits[2] + '#' + verseText
            else: # it's a container for subelements
                return 'verseContainer.' + bits[2]

        if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here" # Should never reach this point in the code
    # end of OSISXMLBible.validateVerseElement


    def validateTitle( self, thisBook, element, locationDescription, chapterMilestone, verseMilestone, loadErrors ) -> None:
        """
        Check/validate and process a OSIS Bible paragraph, including all subfields.
        """
        assert isinstance( thisBook, BibleBook )
        location = "validateTitle: " + locationDescription
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"validateTitle @ {locationDescription} @ {chapterMilestone}/{verseMilestone}" )

        BibleOrgSysGlobals.checkXMLNoTail( element, location+" at "+verseMilestone, 'c4vd', loadErrors )
        titleText = clean( element.text, loadErrors, location, verseMilestone )

        titleType = titleSubType = titleShort = titleLevel = titleCanonicalFlag = None
        for attrib,value in element.items():
            if attrib=='type':
                titleType = value
            elif attrib=='subType':
                titleSubType = value
            elif attrib=='short':
                titleShort = value
            elif attrib=='level':
                titleLevel = value
            elif attrib=='canonical':
                titleCanonicalFlag = value
                assert titleCanonicalFlag in ('true','false')
            else:
                logging.warning( f"4b8e Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {location}" )
                countNotKeptAttribute( element, attrib )
                loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {location} (4b8e)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'vdq2', repr(titleType), repr(titleSubType), repr(titleText), titleLevel, titleCanonicalFlag )
        if BibleOrgSysGlobals.debugFlag:
            if titleType: assert titleType in ('main','chapter','psalm','scope','sub','parallel','acrostic')
            if titleSubType: assert titleSubType == 'x-preverse'
        if chapterMilestone:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'title', verseMilestone, repr(titleText), repr(titleType), repr(titleSubType), repr(titleShort), repr(titleLevel) )
            if titleText:
                if not titleType and not titleShort and self.language=='ksw': # it's a Karen alternate chapter number
                    thisBook.addLine( 'cp', titleText )
                elif titleType == 'parallel':
                    thisBook.addLine( 'sr', titleText )
                elif titleCanonicalFlag=='true':
                    assert titleType == 'psalm'
                    thisBook.addLine( 'd', titleText )
                else: # let's guess that it's a section heading
                    if DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "title assumed to be section heading", verseMilestone, repr(titleText), repr(titleType), repr(titleSubType), repr(titleShort), repr(titleLevel) )
                    sfm = 's'
                    if titleLevel:
                        assert titleLevel in ('1','2','3')
                        sfm += titleLevel
                    thisBook.addLine( sfm, titleText )
        else: # must be in the introduction if it's before all chapter milestones
        #if self.haveBook:
            #assert titleText
            if titleText:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'title', repr(titleText) )
                thisBook.addLine( 'imt', titleText ) # Could it also be 'is'?
        #else: # Must be a book group title
            #BibleOrgSysGlobals.checkXMLNoSubelements( element, location+" at book group", 'vcw5', loadErrors )
            #if BibleOrgSysGlobals.debugFlag: assert titleText
            #if titleText:
                #dPrint( 'Info', DEBUGGING_THIS_MODULE, "    Got book group title", repr(titleText) )
                #self.divisions[titleText] = []
                ##thisBook.addLine( 'bgt', titleText ) # Could it also be 'is'?
        for subelement in element:
            if subelement.tag == OSISXMLBible.OSISNameSpace+'title': # section reference(s)
                sublocation = "validateTitle: title of " + locationDescription
                BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation+" at "+verseMilestone, '21d5', loadErrors )
                titleText = clean( subelement.text, loadErrors, sublocation, verseMilestone )
                # Handle attributes
                titleType = titleLevel = None
                for attrib,value in subelement.items():
                    if attrib== 'type': titleType = value
                    elif attrib== 'level': titleLevel = value
                    else:
                        logging.warning( f"56v3 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub2element of {subelement.tag} at {sublocation}" )
                        countNotKeptAttribute( subelement, attrib )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub2element of {subelement.tag} at {sublocation} (56v3)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                if titleText:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(mainDivType), repr(titleType), repr(titleLevel), repr(chapterMilestone) )
                    if chapterMilestone: marker = 'sr'
                    else: marker = f"mt{titleLevel if titleLevel else ''}"
                    thisBook.addLine( marker, titleText )
                for sub2element in subelement:
                    if sub2element.tag == OSISXMLBible.OSISNameSpace+'reference':
                        sub2location = "reference of " + sublocation
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location+" at "+verseMilestone, 'f5g2', loadErrors )
                        referenceText = clean( sub2element.text, loadErrors, sub2location, verseMilestone )
                        referenceTail = clean( sub2element.tail, loadErrors, sub2location, verseMilestone )
                        referenceOsisRef = None
                        for attrib,value in sub2element.items():
                            if attrib=='osisRef':
                                referenceOsisRef = value
                            else:
                                logging.warning( f"89n5 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub3element of {sub2element.tag} at {sublocation}" )
                                countNotKeptAttribute( sub2element, attrib )
                                loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub3element of {sub2element.tag} at {sublocation} (89n5)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if BibleOrgSysGlobals.debugFlag:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'here bd02', repr(referenceText), repr(referenceOsisRef), repr(referenceTail) )
                        thisBook.addLine( 'r', referenceText+referenceTail )
                    else:
                        logging.error( f"2d6h Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation}" )
                        countNotKeptElement( sub2element )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation} (2d6h)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'hi':
                sublocation = "validateTitle: hi of " + locationDescription
                self.validateHighlight( thisBook, subelement, sublocation, verseMilestone, loadErrors ) # Also handles the tail
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'note':
                sublocation = "validateTitle: note of " + locationDescription
                self.validateCrossReferenceOrFootnote( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'w': # Probably a canonical Psalm title
                sublocation = "validateTitle: w of " + locationDescription
                self.validateAndLoadWord( thisBook, subelement, sublocation, verseMilestone, loadErrors )
                #if 0:
                    #word = subelement.text if subelement.text else ''
                    ## Handle attributes
                    #lemma = morph = None
                    #for attrib,value in subelement.items():
                        #if attrib=='lemma': lemma = value
                        #elif attrib=='morph': morph = value
                        #else:
                            #logging.warning( f"dv42 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation}" )
                            #loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation} (dv42)" )
                    #if lemma and lemma.startswith('strong:'):
                        #word += f"\\str {lemma[7:]}\\str*"
                        #lemma = None # we've used it
                    #if lemma or morph:
                        #if BibleOrgSysGlobals.debugFlag: logging.info( f"Losing lemma or morph here at {verseMilestone}" )
                        #loadErrors.append( f"Losing lemma or morph here at {verseMilestone}" )
                    ## Handle sub-elements
                    #for sub2element in subelement:
                        #if sub2element.tag == OSISXMLBible.OSISNameSpace+'xyz':
                            #sub2location = "divineName of " + sublocation
                            #BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location+" at "+verseMilestone, 'fbf3', loadErrors )
                            #BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location+" at "+verseMilestone, 'kje3', loadErrors )
                            #if BibleOrgSysGlobals.debugFlag: assert sub2element.text
                            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Here scw2", repr(sub2element.text) )
                            #word += f"\\nd {sub2element.text}\\nd*"
                            #if sub2element.tail: word += sub2element.tail
                        #else:
                            #logging.error( f"kd92 Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation}" )
                            #loadErrors.append( f"Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation} (kd92)" )
                            #if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    #if subelement.tail: word += subelement.tail
                    #thisBook.appendToLastLine( word )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'abbr':
                sublocation = "validateTitle: abbr of " + locationDescription
                abbrText = subelement.text
                abbrTail = subelement.tail
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, 'gd56', loadErrors )
                # Handle attributes
                abbrExpansion = None
                for attrib,value in subelement.items():
                    if attrib== 'expansion': abbrExpansion = value
                    else:
                        logging.warning( f"vsy3 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub2element of {subelement.tag} at {sublocation}" )
                        countNotKeptAttribute( subelement, attrib )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub2element of {subelement.tag} at {sublocation} (vsy3)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                #thisBook.appendToLastLine( f'{abbrText}\\abbr {abbrExpansion}\\abbr*{abbrTail}' )
                logging.warning( f'Unused {repr(abbrText)}={repr(abbrExpansion)} abbr field at {sublocation+" at "+verseMilestone}' )
                loadErrors.append( f'Unused {repr(abbrText)}={repr(abbrExpansion)} abbr field at {sublocation+" at "+verseMilestone}' )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"abbr in title: {abbrText!r} -> {abbrExpansion!r}" )
                    pass
                    #assert False, "We want to stop here"
                thisBook.appendToLastLine( f'{abbrText}{abbrTail}' )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'transChange':
                sublocation = "validateTitle: transChange of " + locationDescription
                self.validateTransChange( thisBook, subelement, sublocation, verseMilestone, loadErrors ) # Also handles the tail
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'foreign':
                sublocation = "validateTitle: foreign of " + locationDescription
                foreignText = subelement.text
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, 'cbf6', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation+" at "+verseMilestone, 'cbf4', loadErrors )
                # Process the attributes
                foreignN = None
                for attrib,value in subelement.items():
                    if attrib=='n': foreignN = value # This can be a Hebrew letter/number in OS KJV
                    else:
                        logging.warning( f"h0j3 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation}" )
                        countNotKeptAttribute( subelement, attrib )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation} (h0j3)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                if 'Ps' in verseMilestone: # or 'Lam' in verseMilestone:
                    # Assume it's an acrostic heading (but we don't use the foreignN field)
                    thisBook.addLine( 'qa', foreignText )
                else:
                    logging.error( f'Unused {foreignText!r} foreign field at {sublocation+" at "+verseMilestone}' )
                    loadErrors.append( f'Unused {foreignText!r} foreign field at {sublocation+" at "+verseMilestone}' )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'reference':
                sublocation = "validateTitle: reference of " + locationDescription
                rText = subelement.text
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation+" at "+verseMilestone, 'ld10', loadErrors )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, 'js12', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation+" at "+verseMilestone, 'jsv2', loadErrors )
                logging.error( f'Unused {rText!r} reference field at {sublocation+" at "+verseMilestone}' )
                loadErrors.append( f'Unused {rText!r} reference field at {sublocation+" at "+verseMilestone}' )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'verse':
                sublocation = "validateTitle: verse of " + locationDescription
                verseMilestone = validateVerseElement( thisBook, subelement, verseMilestone, chapterMilestone, sublocation, loadErrors )
            elif subelement.tag == OSISXMLBible.OSISNameSpace+'seg':
                sublocation = "validateTitle: verse of " + locationDescription
                self.validateAndLoadSEG( thisBook, subelement, sublocation, verseMilestone, loadErrors )
            else:
                logging.error( f"jkd7 Unprocessed {verseMilestone!r} subelement ({subelement.tag}) in {subelement.text} at {locationDescription}" )
                countNotKeptElement( subelement )
                loadErrors.append( f"Unprocessed {verseMilestone!r} subelement ({subelement.tag}) in {subelement.text} at {locationDescription} (jkd7)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
        #titleTail = clean( element.tail, loadErrors, location, verseMilestone )
    # end of OSISXMLBible.validateTitle


    def validateHeader( self, header, loadErrors ) -> None:
        """
        Check/validate the given OSIS header record.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Loading {self.abbreviation+' ' if self.abbreviation else ''}OSIS header…" )
        headerlocation = 'header'
        BibleOrgSysGlobals.checkXMLNoText( header, headerlocation, '2s90', loadErrors )
        BibleOrgSysGlobals.checkXMLNoAttributes( header, headerlocation, '4f6h', loadErrors )
        BibleOrgSysGlobals.checkXMLNoTail( header, headerlocation, '0k6l', loadErrors )

        # The header can also describe other works, e.g., lexicons, so the Bible is the one with the name given in the osisIDWork attribute (or else the first one)
        headerWorkNames = [element.get( 'osisWork' ) for element in header if element.tag == OSISXMLBible.OSISNameSpace+'work']
        BibleWorkName = self.osisIDWork if self.osisIDWork in headerWorkNames else headerWorkNames[0] if headerWorkNames else None

        for element in header:
            if element.tag == OSISXMLBible.OSISNameSpace+'revisionDesc':
                location = "revisionDesc of " + headerlocation
                BibleOrgSysGlobals.checkXMLNoText( header, location, '2t5y', loadErrors )
                BibleOrgSysGlobals.checkXMLNoAttributes( header, location, '6hj8', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( header, location, '3a1l', loadErrors )
                # Process the attributes first
                resp = None
                for attrib,value in element.items():
                    if attrib=='resp': resp = value
                    else:
                        logging.warning( f"4j6a Unprocessed {attrib} attribute ({value}) in {location}" )
                        countNotKeptAttribute( element, attrib )
                        loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {location} (4j6a)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

                # Now process the subelements
                for subelement in element:
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, '4f3f', loadErrors )
                    if len(subelement):
                        logging.error( f"Unexpected {len(subelement)} subelements in subelement {subelement.tag} in {osisWork} revisionDesc" )
                        loadErrors.append( f"Unexpected {len(subelement)} subelements in subelement {subelement.tag} in {osisWork} revisionDesc" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if subelement.tag == OSISXMLBible.OSISNameSpace+'date':
                        sublocation = "date of " + location
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '9hj5', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '6g3s', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '4sd2', loadErrors )
                        date = subelement.text
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'p':
                        sublocation = "p of " + location
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '4f4s', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '3c5g', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '9k5a', loadErrors )
                        p = element.text
                    else:
                        logging.error( f"6g4g Unprocessed {subelement.text!r} sub-element ({subelement.tag}) in revisionDesc element" )
                        countNotKeptElement( subelement )
                        loadErrors.append( f"Unprocessed {subelement.text!r} sub-element ({subelement.tag}) in revisionDesc element (6g4g)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            elif element.tag == OSISXMLBible.OSISNameSpace+'work':
                location = "work of " + headerlocation
                BibleOrgSysGlobals.checkXMLNoText( header, location, '5h9k', loadErrors )
                BibleOrgSysGlobals.checkXMLNoAttributes( header, location, '2s3d', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( header, location, '1d4f', loadErrors )
                # Process the attributes first
                osisWorkName = lang = None
                for attrib,value in element.items():
                    if attrib=='osisWork':
                        osisWorkName = value
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Have a {osisWorkName!r} work" )
                    elif attrib==OSISXMLBible.XMLNameSpace+"lang": lang = value
                    else:
                        logging.warning( f"2k5s Unprocessed {attrib} attribute ({value}) in work element" )
                        countNotKeptAttribute( element, attrib )
                        loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in work element (2k5s)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                assert osisWorkName
                BibleMetadata = self.suppliedMetadata['OSIS']
                if osisWorkName != BibleWorkName: # Keep the information about other works separate
                    self.suppliedMetadata['OSIS'] = self.suppliedMetadata.setdefault( 'OSISOtherWorks', {} ).setdefault( osisWorkName, {} )
                # Now process the subelements
                for subelement in element:
                    if len(subelement):
                        logging.error( f"hf54 Unexpected {len(subelement)} subelements in subelement {subelement.tag} in {osisWork} work" )
                        loadErrors.append( f"Unexpected {len(subelement)} subelements in subelement {subelement.tag} in {osisWork} work (hf54)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if subelement.tag == OSISXMLBible.OSISNameSpace+'title':
                        sublocation = "title of " + location
                        if 0: self.validateTitle( thisBook, subelement, sublocation, chapterMilestone, verseMilestone, loadErrors )
                        else:
                            BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '0k5f', loadErrors )
                            BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '8k0k', loadErrors )
                            if subelement.text: self.suppliedMetadata['OSIS']['Title'] = subelement.text
                            if not self.title: self.title = subelement.text # Take the first title
                            titleType = None
                            for attrib,value in subelement.items():
                                if attrib=='type': titleType = value
                                else:
                                    logging.warning( f"8f83 Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                    countNotKeptAttribute( subelement, attrib )
                                    loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (8f83)" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'version':
                        sublocation = "version of " + location
                        BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation, '3g1h', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '7h4f', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '2j9z', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '0k3d', loadErrors )
                        self.suppliedMetadata['OSIS']['Version'] = subelement.text
                        for attrib,value in subelement.items():
                            logging.warning( f"93d2 Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                            countNotKeptAttribute( subelement, attrib )
                            loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (93d2)" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'date':
                        sublocation = "date of " + location
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '4x5h', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '3f9j', loadErrors )
                        date = subelement.text
                        dateType = dateEvent = None
                        for attrib,value in subelement.items():
                            if attrib=='type': dateType = value
                            elif attrib=='event': dateEvent = value
                            else:
                                logging.warning( f"2k4d Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (2k4d)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if BibleOrgSysGlobals.debugFlag: assert dateType in (None,'Gregorian')
                        if BibleOrgSysGlobals.debugFlag: assert dateEvent in (None,'eversion')
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'creator':
                        sublocation = "creator of " + location
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '9n3z', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '3n5z', loadErrors )
                        self.suppliedMetadata['OSIS']['Creator'] = subelement.text
                        creatorRole = creatorType = None
                        for attrib,value in subelement.items():
                            if attrib=='role': creatorRole = value
                            elif attrib=='type': creatorType = value
                            else:
                                logging.warning( f"9f2d Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (9f2d)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Creator (role={creatorRole!r}{f', type={creatorType!r}' if creatorType else ''}) was {self.suppliedMetadata['OSIS']['Creator']!r}" )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'contributor':
                        sublocation = "contributor of " + location
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '2u5z', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '3z4o', loadErrors )
                        self.suppliedMetadata['OSIS']['Contributor'] = subelement.text
                        contributorRole = None
                        for attrib,value in subelement.items():
                            if attrib=='role': contributorRole = value
                            else:
                                logging.warning( f"1s5g Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (1s5g)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Contributor ({contributorRole}) was {self.suppliedMetadata['OSIS']['Contributor']!r}" )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'subject':
                        sublocation = "subject of " + location
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, 'frg3', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 'ft4g', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'c35g', loadErrors )
                        self.suppliedMetadata['OSIS']['Subject'] = subelement.text
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Subject was {self.suppliedMetadata['OSIS']['Subject']!r}" )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'description':
                        sublocation = "description of " + location
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '4a7s', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '1j6z', loadErrors )
                        self.suppliedMetadata['OSIS']['Description'] = subelement.text
                        descriptionType = descriptionSubType = resp = None
                        for attrib,value in subelement.items():
                            if attrib=='type': descriptionType = value
                            elif attrib=='subType': descriptionSubType = value
                            elif attrib=='resp': resp = value
                            else:
                                logging.warning( f"6f3d Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (6f3d)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if descriptionType: assert descriptionType in ('usfm','x-english','x-lwc')
                        if self.suppliedMetadata['OSIS']['Description'] and BibleOrgSysGlobals.verbosityLevel > 2:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Description{f' ({descriptionType})' if descriptionType else ''} is {self.suppliedMetadata['OSIS']['Description']!r}" )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'format':
                        sublocation = "format of " + location
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '8v3x', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '5n3x', loadErrors )
                        self.suppliedMetadata['OSIS']['Format'] = subelement.text
                        formatType = None
                        for attrib,value in subelement.items():
                            if attrib=='type': formatType = value
                            else:
                                logging.warning( f"2f5s Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (2f5s)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if BibleOrgSysGlobals.debugFlag: assert formatType == 'x-MIME'
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Format ({formatType}) is {self.suppliedMetadata['OSIS']['Format']!r}" )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'type':
                        sublocation = "type of " + location
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '8j8b', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '3b4z', loadErrors )
                        self.suppliedMetadata['OSIS']['Type'] = subelement.text
                        typeType = None
                        for attrib,value in subelement.items():
                            if attrib=='type': typeType = value
                            else:
                                logging.warning( f"7j3f Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (7j3f)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if BibleOrgSysGlobals.debugFlag: assert typeType == 'OSIS'
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Type ({typeType}) is {self.suppliedMetadata['OSIS']['Type']!r}" )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'identifier':
                        sublocation = "identifier of " + location
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '2x6e', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '5a2m', loadErrors )
                        identifier = subelement.text
                        identifierType = None
                        for attrib,value in subelement.items():
                            if attrib=='type': identifierType = value
                            else:
                                logging.warning( f"2d5g Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (2d5g)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "id", repr(identifierType) )
                        if BibleOrgSysGlobals.debugFlag: assert identifierType in ('OSIS','URL','ISBN','x-ebible-id')
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Identifier ({identifierType}) is {identifier!r}" )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Here vds1", repr(self.name), repr(self.abbreviation) )
                        if identifierType=='OSIS':
                            if not self.name: self.name = identifier
                            if identifier.startswith( 'Bible.' ) and not self.abbreviation:
                                self.abbreviation = identifier[6:]
                        self.suppliedMetadata['OSIS']['Identifier'] = identifier
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Here vds2", repr(self.name), repr(self.abbreviation) )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'source':
                        sublocation = "source of " + location
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '4gh7', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '6p3a', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '1i8p', loadErrors )
                        self.suppliedMetadata['OSIS']['Source'] = subelement.text
                        sourceRole = None
                        for attrib,value in subelement.items():
                            if attrib=='role': sourceRole = value
                            else:
                                logging.warning( f"6h7h Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (6h7h)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Source{f' ({sourceRole})' if sourceRole else ''} was {self.suppliedMetadata['OSIS']['Source']!r}" )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'publisher':
                        sublocation = "publisher of " + location
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '8n3x', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '3z7g', loadErrors )
                        self.suppliedMetadata['OSIS']['Publisher'] = subelement.text.replace( '&amp;', '&' )
                        publisherType = None
                        for attrib,value in subelement.items():
                            if attrib=='type': publisherType = value
                            else:
                                logging.warning( f"7g5g Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (7g5g)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Publisher {f'({publisherType}) ' if publisherType else ''}is/was {self.suppliedMetadata['OSIS']['Publisher']!r}" )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'scope':
                        sublocation = "scope of " + location
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '3d4d', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '2g5z', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '1z4i', loadErrors )
                        self.suppliedMetadata['OSIS']['Scope'] = subelement.text
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Scope is {self.suppliedMetadata['OSIS']['Scope']!r}" )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'coverage':
                        sublocation = "coverage of " + location
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '3d6g', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '3a6p', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '9l2p', loadErrors )
                        self.suppliedMetadata['OSIS']['Coverage'] = subelement.text
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Coverage is {self.suppliedMetadata['OSIS']['Coverage']!r}" )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'refSystem':
                        sublocation = "refSystem of " + location
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '2s4f', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '3mtp', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '3p65', loadErrors )
                        self.suppliedMetadata['OSIS']['RefSystem'] = subelement.text
                        if self.suppliedMetadata['OSIS']['RefSystem'] in ('Bible','Bible.KJV','Bible.MT','Bible.NRSVA','Dict.Strongs','Dict.Robinsons','Dict.strongMorph'):
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Reference system is {self.suppliedMetadata['OSIS']['RefSystem']!r}" )
                        else:
                            logging.info( f"Discovered an unknown {self.suppliedMetadata['OSIS']['RefSystem']!r} refSystem" )
                            loadErrors.append( f"Discovered an unknown {self.suppliedMetadata['OSIS']['RefSystem']!r} refSystem" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'language':
                        sublocation = "language of " + location
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '8n34', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '4v2n', loadErrors )
                        self.suppliedMetadata['OSIS']['Language'] = subelement.text
                        languageType = None
                        for attrib,value in subelement.items():
                            if attrib=='type': languageType = value
                            else:
                                logging.warning( f"6g4f Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (6g4f)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if languageType in ('SIL','IETF','x-ethnologue','x-in-english','x-vernacular'):
                            if ISOLanguages.isValidLanguageCode( self.suppliedMetadata['OSIS']['Language'] ):
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Language is: {ISOLanguages.getLanguageName( self.suppliedMetadata['OSIS']['Language'] )}" )
                            elif BibleOrgSysGlobals.verbosityLevel>2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Discovered an unknown {self.suppliedMetadata['OSIS']['Language']!r} language" )
                        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Discovered an unknown {languageType!r} languageType" )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'rights':
                        sublocation = "rights of " + location
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '6v2x', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '9l5b', loadErrors )
                        copyrightType = None
                        for attrib,value in subelement.items():
                            if attrib=='type': copyrightType = value
                            else:
                                logging.warning( f"1s3d Unprocessed {sublocation!r} attribute ({attrib}) in {value}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {sublocation!r} attribute ({attrib}) in {value} (1s3d)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                            vPrint( 'Never', DEBUGGING_THIS_MODULE, "copyrightType", copyrightType )
                        if BibleOrgSysGlobals.debugFlag:
                            assert copyrightType in (None,'x-copyright','x-license','x-license-url','x-BY-SA','x-BY','x-comments-to')
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Rights{f' ({copyrightType})' if copyrightType else ''} are/were {subelement.text!r}" )
                        self.suppliedMetadata['OSIS']['Rights'] = subelement.text
                        if copyrightType: self.suppliedMetadata['OSIS']['CopyrightType'] = copyrightType
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'relation':
                        sublocation = "relation of " + location
                        BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation, 'g4h2', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, 'd2fd', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 's2fy', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'gh53', loadErrors )
                    else:
                        logging.error( f"7h5g Unprocessed {location!r} sub-element ({subelement.tag}) in {subelement.text}" )
                        countNotKeptElement( subelement )
                        loadErrors.append( f"Unprocessed {location!r} sub-element ({subelement.tag}) in {subelement.text} (7h5g)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                #if element.find('date') is not None: self.date = element.find('date').text
                #if element.find('title') is not None: self.title = element.find('title').text
                self.suppliedMetadata['OSIS'] = BibleMetadata
                self.workNames.append( osisWorkName )
            elif element.tag == OSISXMLBible.OSISNameSpace+'workPrefix':
                location = "workPrefix of " + headerlocation
                BibleOrgSysGlobals.checkXMLNoText( header, location, 'f5h8', loadErrors )
                BibleOrgSysGlobals.checkXMLNoAttributes( header, location, '6g4f', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( header, location, 'f2g7', loadErrors )
                # Process the attributes first
                workPrefixPath = workPrefixWork = None
                for attrib,value in element.items():
                    if attrib=='path':
                        workPrefixPath = value
                        assert workPrefixPath.startswith( '//' )
                        assert '/@' in workPrefixPath
                        workPrefixPath = workPrefixPath[2:] # Remove two leading slashes
                        assert workPrefixPath in ( 'w/@lemma', 'w/@morph' ) # All we've discovered so far
                    elif attrib=='osisWork':
                        workPrefixWork = value
                        assert workPrefixWork in self.workNames
                    else:
                        logging.warning( f"7yh4 Unprocessed {attrib} attribute ({value}) in workPrefix element" )
                        countNotKeptAttribute( element, attrib )
                        loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in workPrefix element (7yh4)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                assert workPrefixPath and workPrefixWork
                # Now process the subelements
                for subelement in element:
                    if subelement.tag == OSISXMLBible.OSISNameSpace+'revisionDesc':
                        sublocation = "revisionDesc of " + location
                        BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation, 'c3t5', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '2w3e', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 'm5o0', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'z2f8', loadErrors )
                        #self.something = subelement.text
                        for attrib,value in subelement.items():
                            logging.warning( f"3h6r Unprocessed {subelement.tag!r} attribute ({attrib}) in {value} subelement of workPrefix element" )
                            countNotKeptAttribute( subelement, attrib )
                            loadErrors.append( f"Unprocessed {subelement.tag!r} attribute ({attrib}) in {value} subelement of workPrefix element (3h6r)" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    else:
                        logging.error( f"8h4g Unprocessed {subelement.text!r} sub-element ({subelement.tag}) in workPrefix element" )
                        countNotKeptElement( subelement )
                        loadErrors.append( f"Unprocessed {subelement.text!r} sub-element ({subelement.tag}) in workPrefix element (8h4g)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                # NOTE: These subelements are not currently saved
                self.workPrefixes[workPrefixPath] = workPrefixWork
            else:
                logging.error( f"Expected to load {OSISXMLBible.OSISNameSpace+'work'!r} but got {element.tag!r}" )
                loadErrors.append( f"Expected to load {OSISXMLBible.OSISNameSpace+'work'!r} but got {element.tag!r}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            if element.tail is not None and element.tail.strip():
                logging.error( f"Unexpected {element.tag!r} tail data after {element.tail} element in header element" )
                loadErrors.append( f"Unexpected {element.tag!r} tail data after {element.tail} element in header element" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if not self.workNames:
            logging.warning( "OSIS header doesn't specify any work records." )
            loadErrors.append( "OSIS header doesn't specify any work records." )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
    # end of OSISXMLBible.validateHeader


    def validateFrontMatter( self, bookList, frontMatter, loadErrors ) -> None:
        """
        Check/validate the given OSIS front matter (div) record.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Loading {self.abbreviation+' ' if self.abbreviation else ''}OSIS front matter…" )
        assert isinstance( bookList, list )

        frontMatterLocation = "frontMatter"
        BibleOrgSysGlobals.checkXMLNoText( frontMatter, frontMatterLocation, 'c3a2', loadErrors )
        BibleOrgSysGlobals.checkXMLNoTail( frontMatter, frontMatterLocation, 'm7s9', loadErrors )
        # Process the attributes first
        for attrib,value in frontMatter.items():
            if attrib=='type':
                pass # We've already processed this
            else:
                logging.warning( f"98h4 Unprocessed {attrib} attribute ({value}) in {frontMatterLocation}" )
                countNotKeptAttribute( frontMatter, attrib )
                loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {frontMatterLocation} (98h4)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

        thisBook = BibleBook( self, 'FRT' )
        thisBook.objectNameString = 'OSIS XML Bible Book object'
        thisBook.objectTypeString = 'OSIS'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Appending {thisBook.BBB} and {len(loadErrors)} load errors to bookList" )
        for bkLE in bookList:
            assert len(bkLE) == 2 # bookObject and loadErrors
            assert bkLE[0].BBB != 'FRT' # Don't allow duplicate books
        bookList.append( (thisBook,loadErrors.copy()) )
        loadErrors.clear()
        self.haveBook = True

        chapterMilestone = verseMilestone = 'FrontMatter'
        for element in frontMatter:
            if element.tag == OSISXMLBible.OSISNameSpace+'titlePage':
                location = "titlePage of " + frontMatterLocation
                BibleOrgSysGlobals.checkXMLNoText( element, location, 'k9l3', loadErrors )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, location, '1w34', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'a3s4', loadErrors )
                # Process the attributes first
                for attrib,value in element.items():
                    if attrib=='type':
                        if BibleOrgSysGlobals.debugFlag: assert value == 'front' # We've already processed this in the calling routine
                    else:
                        logging.warning( f"3f5d Unprocessed {attrib} attribute ({value}) in {location}" )
                        countNotKeptAttribute( element, attrib )
                        loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {location} (3f5d)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

                # Now process the subelements
                for subelement in element:
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, location, 'dv61', loadErrors )
                    if subelement.tag == OSISXMLBible.OSISNameSpace+'p':
                        sublocation = "p of " + location
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '5ygg', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, '8j54', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'h3x5', loadErrors )
                        p = element.text
                    else:
                        logging.error( f"1dc5 Unprocessed {location!r} sub-element ({subelement.tag}) in {subelement.text}" )
                        countNotKeptElement( subelement )
                        loadErrors.append( f"Unprocessed {location!r} sub-element ({subelement.tag}) in {subelement.text} (1dc5)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            elif element.tag == OSISXMLBible.OSISNameSpace+'div':
                location = "div of " + frontMatterLocation
                BibleOrgSysGlobals.checkXMLNoText( element, location, 'b3f4', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'd3s2', loadErrors )
                # Process the attributes first
                divType = None
                for attrib,value in element.items():
                    if attrib=='type': divType = value
                    else:
                        logging.warning( f"7h4g Unprocessed {attrib} attribute ({value}) in {location}" )
                        countNotKeptAttribute( element, attrib )
                        loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {location} (7h4g)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                if BibleOrgSysGlobals.debugFlag: assert divType == 'x-license'

                # Now process the subelements
                for subelement in element:
                    if subelement.tag == OSISXMLBible.OSISNameSpace+'title':
                        sublocation = "title of " + location
                        self.validateTitle( thisBook, subelement, sublocation, chapterMilestone, verseMilestone, loadErrors )
                        #if 0:
                            #BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '48j6', loadErrors )
                            #BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 'l0l0', loadErrors )
                            #BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'k8j8', loadErrors )
                            #date = subelement.text
                            #logging.warning( "sdh3 Not handled yet", subelement.text )
                            #loadErrors.append( "sdh3 Not handled yet", subelement.text )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'p':
                        sublocation = "p of " + location
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '2de5', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'd4d4', loadErrors )
                        p = element.text
                        # Now process the subelements
                        for sub2element in subelement:
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sublocation, 's3s3', loadErrors )
                            if sub2element.tag == OSISXMLBible.OSISNameSpace+'a':
                                sub2location = "a of " + sublocation
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location, 'j4h3', loadErrors )
                                aText, aTail = element.text, element.tail
                                # Process the attributes
                                href = None
                                for attrib,value in sub2element.items():
                                    if attrib=='href': href = value
                                    else:
                                        logging.warning( f"7g4a Unprocessed {attrib} attribute ({value}) in {sub2location}" )
                                        countNotKeptAttribute( sub2element, attrib )
                                        loadErrors.append( f"Unprocessed {attrib} attribute ({value}) in {sub2location} (7g4a)" )
                                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            else:
                                logging.error( f"3d45 Unprocessed {sublocation!r} sub2-element ({sub2element.tag}) in {sub2element.text}" )
                                countNotKeptElement( sub2element )
                                loadErrors.append( f"Unprocessed {sublocation!r} sub2-element ({sub2element.tag}) in {sub2element.text} (3d45)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    else:
                        logging.error( f"034f Unprocessed {location!r} sub-element ({subelement.tag}) in {subelement.text}" )
                        countNotKeptElement( subelement )
                        loadErrors.append( f"Unprocessed {location!r} sub-element ({subelement.tag}) in {subelement.text} (034f)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            else:
                logging.error( f"2sd4 Unprocessed {frontMatterLocation!r} sub-element ({element.tag}) in {element.text}" )
                countNotKeptElement( element )
                loadErrors.append( f"Unprocessed {frontMatterLocation!r} sub-element ({element.tag}) in {element.text} (2sd4)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            if element.tail is not None and element.tail.strip():
                logging.error( f"Unexpected {element.tag!r} tail data after {element.tail} element in header element" )
                loadErrors.append( f"Unexpected {element.tag!r} tail data after {element.tail} element in header element" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        self.stashBook( thisBook )
        self.haveBook = True
    # end of OSISXMLBible.validateFrontMatter


    def validateAndExtractMainDiv( self, bookList, div, loadErrors ) -> None:
        """
        Check/validate and extract data from the given OSIS div record.
            This may be a book group, or directly into a book
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"validateAndExtractMainDiv( {len(bookList)}, {len(div)}, {len(loadErrors)} )…" )
        assert isinstance( bookList, list )
        assert isinstance( loadErrors, list )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Loading {self.abbreviation+' ' if self.abbreviation else ''}OSIS main div…" )
        self.haveEIDs = False
        self.haveBook = False


        def validateGroupTitle( element, locationDescription ) -> None:
            """
            Check/validate and process a OSIS Bible paragraph, including all subfields.
            """
            location = "validateGroupTitle: " + locationDescription
            BibleOrgSysGlobals.checkXMLNoTail( element, location, 'c4vd', loadErrors )
            titleText = element.text
            titleType = titleSubType = titleShort = titleLevel = None
            for attrib,value in element.items():
                #if attrib=='type':
                    #titleType = value
                #elif attrib=='subType':
                    #titleSubType = value
                if attrib=='short':
                    titleShort = value
                #elif attrib=='level':
                    #titleLevel = value # Not used anywhere yet :(
                else:
                    logging.warning( f"vdv3 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {location}" )
                    countNotKeptAttribute( element, attrib )
                    loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {location} (vdv3)" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            #if titleSubType: assert titleSubType == 'x-preverse'
            BibleOrgSysGlobals.checkXMLNoSubelements( element, location+" at book group", 'js21', loadErrors )
            if BibleOrgSysGlobals.debugFlag: assert titleText
            if titleText:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, "    Got book group title", repr(titleText) )
                self.divisions[titleText] = []
        # end of OSISXMLBible.validateGroupTitle


        # Process the div attributes first
        mainDivType = mainDivOsisID = mainDivCanonical = None
        BBB = USFMAbbreviation = USFMNumber = ''
        for attrib,value in div.items():
            if attrib=='type':
                mainDivType = value
                if mainDivOsisID and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Loading {mainDivOsisID} {mainDivType}…" )
            elif attrib=='osisID':
                mainDivOsisID = value
                if mainDivType and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Loading {mainDivOsisID} {mainDivType}…" )
            elif attrib=='canonical':
                mainDivCanonical = value
            else:
                logging.warning( f"93f5 Unprocessed {value!r} attribute ({attrib}) in main div element" )
                countNotKeptAttribute( div, attrib )
                loadErrors.append( f"Unprocessed {value!r} attribute ({attrib}) in main div element (93f5)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if not mainDivType or not (mainDivOsisID or mainDivCanonical):
            logging.warning( f"Incomplete mainDivType {mainDivType!r} and mainDivOsisID {mainDivOsisID!r} attributes in main div element" )
            loadErrors.append( f"Incomplete mainDivType {mainDivType!r} and mainDivOsisID {mainDivOsisID!r} attributes in main div element" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

        if mainDivType == 'bookGroup': # this is all the books lumped in together into one big div
            if BibleOrgSysGlobals.debugFlag: assert mainDivCanonical == 'true'
            # We have to set BBB when we get a chapter reference
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Loading a book group…" )
            self.haveBook = False
            if not any( element.tag == OSISXMLBible.OSISNameSpace+'div' for element in div ) \
            and any( element.tag == OSISXMLBible.OSISNameSpace+'chapter' for element in div ):
                # Some OSIS Bibles have no book divs: the books just follow each other in the group, separated by chapter elements
                self.validateAndExtractBookDiv( bookList, div, loadErrors )
                return
            for element in div:
                if element.tag == OSISXMLBible.OSISNameSpace+'title':
                    location = f"title of {mainDivType} div"
                    validateGroupTitle( element, location )
                elif element.tag == OSISXMLBible.OSISNameSpace+'div': # Assume it's a book
                    self.validateAndExtractBookDiv( bookList, element, loadErrors )
                else:
                    logging.error( f"hfs6 Unprocessed {mainDivType!r} sub-element ({element.tag}) in {element.text} div" )
                    countNotKeptElement( element )
                    loadErrors.append( f"Unprocessed {mainDivType!r} sub-element ({element.tag}) in {element.text} div (hfs6)" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        elif mainDivType == 'book': # this is a single book (not in a group)
            self.validateAndExtractBookDiv( bookList, div, loadErrors )
        else:
            logging.critical( f"What kind of OSIS book div is this? {repr(mainDivType)} {repr(mainDivOsisID)} {repr(mainDivCanonical)}" )
            loadErrors.append( f"What kind of OSIS book div is this? {repr(mainDivType)} {repr(mainDivOsisID)} {repr(mainDivCanonical)}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
    # end of OSISXMLBible.validateAndExtractMainDiv


    def validateAndExtractBookDiv( self, bookList, div, loadErrors ) -> None:
        """
        Check/validate and extract data from the given OSIS div record.
            This should be a book division.
        """
        assert isinstance( bookList, list )
        assert isinstance( loadErrors, list )

        def validateChapterElement( bookList, element, chapterMilestone, verseMilestone, locationDescription ):
            """
            Check/validate and process a chapter element.

            Returns one of the following:
                OSIS chapter ID string for a startMilestone
                '' for an endMilestone
                'chapter' + chapter number string for a container
            """
            nonlocal BBB, USFMAbbreviation, USFMNumber, thisBook
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"validateChapterElement at {locationDescription} with {chapterMilestone} and {verseMilestone}" )
            assert isinstance( bookList, list )

            location = "validateChapterElement: " + locationDescription
            BibleOrgSysGlobals.checkXMLNoText( element, location+" at "+verseMilestone, 's2a8', loadErrors )
            BibleOrgSysGlobals.checkXMLNoTail( element, location+" at "+verseMilestone, 'j9k7', loadErrors )
            OSISChapterID = sID = eID = chapterN = canonical = chapterTitle = None
            for attrib,value in element.items():
                if attrib=='osisID': OSISChapterID = value
                elif attrib=='sID': sID = value
                elif attrib=='eID': eID = value
                elif attrib=='n': chapterN = value
                elif attrib=='canonical': canonical = value
                elif attrib=='chapterTitle': chapterTitle = value
                else:
                    displayTag = element.tag[len(self.OSISNameSpace):] if element.tag.startswith(self.OSISNameSpace) else element.tag
                    logging.warning( f"5f3d Unprocessed {location!r} attribute ({attrib}) in {value} subelement of {displayTag}" )
                    countNotKeptAttribute( element, attrib )
                    loadErrors.append( f"Unprocessed {location!r} attribute ({attrib}) in {value} subelement of {displayTag} (5f3d)" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            if sID and not OSISChapterID:
                logging.error( f"Missing chapter ID attribute in {location}: {element.items()}" )
                loadErrors.append( f"Missing chapter ID attribute in {location}: {element.items()}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

            if len(element)==0 and ( sID or eID or OSISChapterID): # it's a chapter milestone (no sub-elements)
                # No verse milestone should be open because verses can't cross chapter boundaries
                if verseMilestone:
                    if self.haveEIDs:
                        logging.error( f"Unexpected {element.items()} chapter milestone while {verseMilestone} verse milestone is still open at {location}" )
                        loadErrors.append( f"Unexpected {element.items()} chapter milestone while {verseMilestone} verse milestone is still open at {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

                if OSISChapterID and sID and not eID:
                    chapterMilestone = sID
                    #if not chapterMilestone.count('.')==1: logging.warning( f"{chapterMilestone} chapter milestone seems wrong format for {OSISChapterID} at {location}" )
                elif eID and not OSISChapterID and not sID:
                    if chapterMilestone and eID==chapterMilestone: chapterMilestone = ''
                    else:
                        logging.error( f"Chapter milestone {eID} end didn't match {chapterMilestone} at {location}" )
                        loadErrors.append( f"Chapter milestone {eID} end didn't match {chapterMilestone} at {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif OSISChapterID and not (sID or eID): # some OSIS formats use this
                    if BibleOrgSysGlobals.debugFlag: assert canonical == 'true'
                    chapterMilestone = OSISChapterID
                else:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'SQUIGGLE', repr(OSISChapterID), repr(sID), repr(eID) )
                    logging.error( f"Unrecognized chapter milestone in {location}: {element.items()} at {location}" )
                    loadErrors.append( f"Unrecognized chapter milestone in {location}: {element.items()} at {location}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

                if chapterMilestone: # Have a chapter milestone like Jas.1
                    if not OSISChapterID:
                        logging.error( f"Missing chapter ID for {chapterMilestone} at {location}" )
                        loadErrors.append( f"Missing chapter ID for {chapterMilestone} at {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    else:
                        if not OSISChapterID.count('.')==1:
                            logging.error( f"{OSISChapterID} chapter ID seems wrong format for {chapterMilestone} at {location}" )
                            loadErrors.append( f"{OSISChapterID} chapter ID seems wrong format for {chapterMilestone} at {location}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        bits = OSISChapterID.split( '.' )
                        if BibleOrgSysGlobals.debugFlag: assert len(bits) == 2
                        cmBBB = None
                        try:
                            cmBBB = bos_books_codes_py.osis_book_code_to_bos_book_code( bits[0] )
                        except KeyError:
                            logging.critical( f"{bits[0]!r} is not a valid OSIS book identifier in chapter milestone {OSISChapterID}" )
                            loadErrors.append( f"{bits[0]!r} is not a valid OSIS book identifier in chapter milestone {OSISChapterID}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if cmBBB and isinstance( cmBBB, list ): # There must be multiple alternatives for BBB from the OSIS one
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Multiple alternatives for OSIS {cmBBB!r}: {mainDivOsisID} (Choosing the first one)" )
                            cmBBB = cmBBB[0]
                        if cmBBB and cmBBB != BBB: # We've started on a new book
                            # Move any final section heading of the previous book to be the main title of the new one
                            movedTitle = None
                            if len(thisBook._rawLines) > 5 and thisBook._rawLines[-1][0] == 's1':
                                movedTitle = thisBook._rawLines.pop()[1]
                            BBB = cmBBB[0] if isinstance( cmBBB, list) else cmBBB # It can be a list like: ['EZR', 'EZN']
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "23f4 BBB is", BBB )
                            USFMAbbreviation = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB )
                            USFMNumber = bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  It seems we have {BBB}" )
                            thisBook = BibleBook( self, BBB )
                            thisBook.objectNameString = 'OSIS XML Bible Book object'
                            thisBook.objectTypeString = 'OSIS'
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Appending {thisBook.BBB} and {len(loadErrors)} load errors to bookList" )
                            for bkLE in bookList:
                                assert len(bkLE) == 2 # bookObject and loadErrors
                                assert bkLE[0].BBB != BBB # Don't allow duplicate books
                            bookList.append( (thisBook,loadErrors.copy()) )
                            loadErrors.clear()
                            self.haveBook = True
                            thisBook.addLine( 'id', (USFMAbbreviation if USFMAbbreviation else bits[0]).upper() + f" converted to USFM from OSIS by {PROGRAM_NAME} V{PROGRAM_VERSION}" )
                            thisBook.addLine( 'h', USFMAbbreviation if USFMAbbreviation else bits[0] )
                            if movedTitle: thisBook.addLine( 'mt1', movedTitle )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "validateChapterElement bookList", len(bookList), [bkLE[0].BBB for bkLE in bookList] )
                        bookList[-1][0].addLine( 'c', bits[1] )
                        if isPublishedChapterNumber( chapterN, bits[1] ): bookList[-1][0].addLine( 'cp', chapterN.strip() )

                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "validateChapterElement returning milestone:", chapterMilestone )
                return chapterMilestone

            else: # not a milestone -- it's a chapter container
                bits = OSISChapterID.split('.')
                if BibleOrgSysGlobals.debugFlag: assert len(bits)==2 and bits[1].isdigit()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "validateChapterElement returning data:", 'chapterContainer.' + OSISChapterID )
                return 'chapterContainer.' + OSISChapterID
        # end of OSISXMLBible.validateChapterElement


        def validateSigned( thisBook, element, locationDescription, verseMilestone ) -> None:
            """
            """
            location = "validateSigned: " + locationDescription
            BibleOrgSysGlobals.checkXMLNoAttributes( element, location+" at "+verseMilestone, '9i6h', loadErrors )
            BibleOrgSysGlobals.checkXMLNoSubelements( element, location+" at "+verseMilestone, 'vd62', loadErrors )
            BibleOrgSysGlobals.checkXMLNoTail( element, location+" at "+verseMilestone, 'fc3v3', loadErrors )
            signedName = subelement.text
            if BibleOrgSysGlobals.debugFlag and subelement.tail: assert False, "We want to stop here"
            thisBook.appendToLastLine( f'\\sg {clean(signedName)}\\sg*' )
        # end of validateSigned


        def validateLB( thisBook, element, locationDescription, verseMilestone ) -> None:
            """
            """
            location = "validateLB: " + locationDescription
            BibleOrgSysGlobals.checkXMLNoText( element, location+" at "+verseMilestone, 'cf4g', loadErrors )
            BibleOrgSysGlobals.checkXMLNoAttributes( element, location+" at "+verseMilestone, '5t3x', loadErrors )
            BibleOrgSysGlobals.checkXMLNoSubelements( element, location+" at "+verseMilestone, 'sn52', loadErrors )
            BibleOrgSysGlobals.checkXMLNoTail( element, location+" at "+verseMilestone, '3c5f', loadErrors )
            thisBook.addLine( 'm', '' )
        # end of OSISXMLBible.validateLB


        def validateLG( thisBook, element, locationDescription, verseMilestone ):
            """
            Check/validate and process a OSIS Bible lg field, including all subfields.

            Returns a possibly updated verseMilestone.
            """
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"validateLG at {location} at {verseMilestone}" )
            location = "validateLG: " + locationDescription
            BibleOrgSysGlobals.checkXMLNoText( element, location+" at "+verseMilestone, '3f6v', loadErrors )
            BibleOrgSysGlobals.checkXMLNoAttributes( element, location+" at "+verseMilestone, 'vdj4', loadErrors )
            for subelement in element:
                if subelement.tag == OSISXMLBible.OSISNameSpace+'l':
                    sublocation = "validateLG l of " + locationDescription
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation+" at "+verseMilestone, '3d56g', loadErrors )
                    lgLevel = None
                    for attrib,value in subelement.items():
                        if attrib=='level':
                            lgLevel = value
                        else:
                            logging.warning( f"2xc4 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation}" )
                            countNotKeptAttribute( subelement, attrib )
                            loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation} (2xc4)" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if not lgLevel: # This is probably an OSIS formatting error
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "LG lgLevel problem", verseMilestone, repr(element.text), subelement.items() )
                        logging.warning( f"No level attribute specified in {sublocation} at {verseMilestone}" )
                        loadErrors.append( f"No level attribute specified in {sublocation} at {verseMilestone}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        lgLevel = '1' # Dunno what we have here ???
                    if BibleOrgSysGlobals.debugFlag: assert lgLevel in ('1','2','3','4')
                    thisBook.addLine( 'q'+lgLevel, '' if subelement.text is None else clean(subelement.text) )
                    for sub2element in subelement:
                        if sub2element.tag == OSISXMLBible.OSISNameSpace+'verse':
                            sub2location = "validateLG: verse of l of " + locationDescription
                            verseMilestone = self.validateVerseElement( thisBook, sub2element, verseMilestone, chapterMilestone, sub2location, loadErrors )
                        elif sub2element.tag == OSISXMLBible.OSISNameSpace+'note':
                            sub2location = "validateLG: note of l of " + locationDescription
                            self.validateCrossReferenceOrFootnote( thisBook, sub2element, sub2location, verseMilestone, loadErrors )
                        elif sub2element.tag == OSISXMLBible.OSISNameSpace+'divineName':
                            sub2location = "validateLG: divineName of l of " + locationDescription
                            self.validateDivineName( thisBook, sub2element, sub2location, verseMilestone, loadErrors )
                        elif sub2element.tag == OSISXMLBible.OSISNameSpace+'hi':
                            sub2location = "validateLG: hi of l of " + locationDescription
                            self.validateHighlight( thisBook, sub2element, sub2location, verseMilestone, loadErrors ) # Also handles the tail
                        elif sub2element.tag == OSISXMLBible.OSISNameSpace+'w':
                            sub2location = "validateLG: w of l of " + locationDescription
                            self.validateAndLoadWord( thisBook, sub2element, sub2location, verseMilestone, loadErrors )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "wordStuff", repr(wordStuff), sublocation, verseMilestone, BibleOrgSysGlobals.elementStr(subelement) )
                            #if wordStuff: thisBook.appendToLastLine( wordStuff )
                        else:
                            logging.error( f"4j12 Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation}" )
                            countNotKeptElement( sub2element )
                            loadErrors.append( f"Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation} (4j12)" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'divineName':
                    sublocation = "validateLG divineName of " + locationDescription
                    self.validateDivineName( thisBook, subelement, sublocation, verseMilestone, loadErrors )
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'verse':
                    sublocation = "validateLG verse of " + locationDescription
                    verseMilestone = self.validateVerseElement( thisBook, subelement, verseMilestone, chapterMilestone, sublocation, loadErrors )
                else:
                    logging.error( f"q2b6 Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {location}" )
                    countNotKeptElement( subelement )
                    loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {location} (q2b6)" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            if element.tail: # and lgTail!='\n': # This is the main text of the verse (outside of the quotation indents)
                thisBook.addLine( 'm', clean(element.tail) )
            return verseMilestone
        # end of OSISXMLBible.validateLG


        def validateList( thisBook, element, locationDescription, verseMilestone, level=None ):
            """
            Check/validate and process a OSIS Bible list field, including all subfields.

            Returns a possibly updated verseMilestone.
            """
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"validateList for {self.name} at {locationDescription} at {verseMilestone}" )
            if level is None: level = 1
            location = "validateList: " + locationDescription

            BibleOrgSysGlobals.checkXMLNoText( element, f"{location} at {verseMilestone}", '2dx3', loadErrors )
            BibleOrgSysGlobals.checkXMLNoTail( element, f"{location} at {verseMilestone}", '2c5b', loadErrors )
            canonical = None
            for attrib,value in element.items():
                if attrib== 'canonical':
                    canonical = value
                    assert canonical == 'false'
                else:
                    logging.warning( f"h2f5 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} element of {element.tag} at {location}" )
                    countNotKeptAttribute( element, attrib )
                    loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} element of {element.tag} at {location} (h2f5)" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            for subelement in element:
                if subelement.tag == OSISXMLBible.OSISNameSpace+'item':
                    sublocation = "item of " + location
                    itemText = subelement.text
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "itemText", repr(itemText) )
                    if chapterMilestone: marker = 'li' + str(level)
                    else: marker = 'io' + str(level) # No chapter so we're in the introduction
                    if itemText and itemText.strip(): thisBook.addLine( marker, clean(itemText) )
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation+" at "+verseMilestone, 'xf52', loadErrors )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation+" at "+verseMilestone, 'ad36', loadErrors )
                    for sub2element in subelement:
                        if sub2element.tag == OSISXMLBible.OSISNameSpace+'verse':
                            sub2location = "verse of " + sublocation
                            verseMilestone = self.validateVerseElement( thisBook, sub2element, verseMilestone, chapterMilestone, sub2location, loadErrors )
                            #verseTail = sub3element.tail
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "verseTail", repr(verseTail) )
                            #BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location+" at "+verseMilestone, 'cvf4', loadErrors )
                            #BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location+" at "+verseMilestone, 'sdyg', loadErrors )
                            #osisID = verseSID = verseEID = verseN = None
                            #for attrib,value in sub3element.items():
                                #if attrib=='osisID':
                                    #osisID = value
                                #elif attrib=='sID':
                                    #verseSID = value
                                #elif attrib=='eID':
                                    #verseEID = value
                                #elif attrib=='n':
                                    #verseN = value
                                #else: logging.warning( f"fghb Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub3element of {sub3element.tag} at {sub2location}" )
                            #if osisID: assert verseSID and verseN and not verseEID
                            #elif verseEID: assert not verseSID and not verseN
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "verseStuff", repr(osisID), repr(verseSID), repr(verseN), repr(verseEID) )
                            ##thisBook.addLine( 'r~', referenceText+referenceTail )
                        elif sub2element.tag == OSISXMLBible.OSISNameSpace+'note':
                            sub2location = "note of " + sublocation
                            self.validateCrossReferenceOrFootnote( thisBook, sub2element, sub2location, verseMilestone, loadErrors )
                        elif sub2element.tag == OSISXMLBible.OSISNameSpace+'hi':
                            sub2location = "hi of " + sublocation
                            self.validateHighlight( thisBook, sub2element, sub2location, verseMilestone, loadErrors )
                        elif sub2element.tag == OSISXMLBible.OSISNameSpace+'list':
                            sub2location = "list of " + sublocation
                            verseMilestone = validateList( thisBook, sub2element, sub2location, verseMilestone, level+1 )
                        else:
                            logging.error( f"f153 Unprocessed {verseMilestone!r} sub3element ({sub2element.tag}) in {sub2element.text} at {sublocation}" )
                            countNotKeptElement( sub2element )
                            loadErrors.append( f"Unprocessed {verseMilestone!r} sub3element ({sub2element.tag}) in {sub2element.text} at {sublocation} (f153)" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                else:
                    logging.error( f"s154 Unprocessed {verseMilestone!r} subelement ({subelement.tag}) in {subelement.text} at {location}" )
                    countNotKeptElement( subelement )
                    loadErrors.append( f"Unprocessed {verseMilestone!r} subelement ({subelement.tag}) in {subelement.text} at {location} (s154)" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            return verseMilestone

            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'list', divType, subDivType )
            #BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2location+" at "+verseMilestone, '3x6g', loadErrors )
            #BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location+" at "+verseMilestone, '8j4g' )
            #BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location+" at "+verseMilestone, '7tgf' )
            #for sub3element in sub2element:
                #if sub3element.tag == OSISXMLBible.OSISNameSpace+'item':
                    #sub3location = "item of " + sub2location
                    #BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location+" at "+verseMilestone, '3d8n' )
                    #BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location+" at "+verseMilestone, '4g7g' )
                    #item = sub3element.text
                    #if item and item.strip():
                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, subDivType )
                        #if subDivType == 'outline':
                            #thisBook.addLine( 'io1', item.strip() )
                        #elif subDivType == 'section':
                            #thisBook.addLine( 'io1', item.strip() )
                        #elif BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    #for sub4element in sub3element:
                        #if sub4element.tag == OSISXMLBible.OSISNameSpace+'list':
                            #sub4location = "list of " + sub3location
                            #BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4location+" at "+verseMilestone, '5g3d' )
                            #BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4location+" at "+verseMilestone, '4w5x' )
                            #BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4location+" at "+verseMilestone, '3d45' )
                            #for sub5element in sub4element:
                                #if sub5element.tag == OSISXMLBible.OSISNameSpace+'item':
                                    #sub5location = "item of " + sub4location
                                    #BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5location+" at "+verseMilestone, '4c5t' )
                                    #BibleOrgSysGlobals.checkXMLNoAttributes( sub5element, sub5location+" at "+verseMilestone, '2sd1' )
                                    #BibleOrgSysGlobals.checkXMLNoSubelements( sub5element, sub5location+" at "+verseMilestone, '8j7n' )
                                    #subItem = sub5element.text
                                    #if subItem:
                                        #if subDivType == 'outline':
                                            #thisBook.addLine( 'io2', clean(subItem) )
                                        #elif subDivType == 'section':
                                            #thisBook.addLine( 'io2', clean(subItem) )
                                        #elif BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, subDivType ); assert False, "We want to stop here"
                                #else: logging.error( f"3kt6 Unprocessed {verseMilestone!r} sub5element ({sub5element.tag}) in {sub5element.text} at {sub4location}" )
                        #elif sub4element.tag == OSISXMLBible.OSISNameSpace+'verse':
                            #sub4location = "list of " + sub3location
                            #self.validateVerseElement( thisBook, sub4element, verseMilestone, chapterMilestone, sub4location )
                        #else: logging.error( f"2h4s Unprocessed {verseMilestone!r} sub4element ({sub4element.tag}) in {sub4element.text} at {sub3location}" )
                #else: logging.error( f"8k4j Unprocessed {verseMilestone!r} sub3element ({sub3element.tag}) in {sub3element.text} at {sub2location}" )
        # end of OSISXMLBible.validateList


        def validateMilestone( thisBook, subelement, location, verseMilestone ) -> None:
            """
            """
            sublocation = "milestone of " + location
            BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation+" at "+verseMilestone, 'f9s5', loadErrors )
            BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, 'q9v5', loadErrors )
            milestoneType = milestoneMarker = milestoneSubtype = milestoneResp = None
            for attrib,value in subelement.items():
                if attrib=='type': milestoneType = value
                elif attrib=='marker': milestoneMarker = value
                elif attrib=='subType': milestoneSubtype = value
                elif attrib=='resp': milestoneResp = value
                else:
                    logging.warning( f"8h6k Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation}" )
                    countNotKeptAttribute( subelement, attrib )
                    loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation} (8h6k)" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here bd63", repr(milestoneType) )
            if BibleOrgSysGlobals.debugFlag:
                assert milestoneType in ('x-p','x-extra-p','x-strongsMarkup')
                assert milestoneMarker in (None,'¶') # What are these?
                assert milestoneSubtype in (None,'x-added') # What are these?
            thisBook.addLine( 'p', '' )
            trailingText = subelement.tail
            if trailingText and trailingText.strip(): thisBook.appendToLastLine( clean(trailingText) )
            #return subelement.tail if subelement.tail else ''
        # end of validateMilestone


        def validateParagraph( thisBook, element, locationDescription, verseMilestone ):
            """
            Check/validate and process a OSIS Bible paragraph, including all subfields.

            Returns a possibly updated verseMilestone.
            """
            nonlocal chapterMilestone
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"validateParagraph at {locationDescription} at {verseMilestone}" )
            location = "validateParagraph: " + locationDescription
            paragraphType = canonical = None
            for attrib,value in element.items():
                if attrib=='type':
                    paragraphType = value
                elif attrib=='canonical':
                    canonical = value
                    assert canonical in ('true','false')
                else:
                    logging.warning( f"6g3f Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} element of {element.tag} at {location}" )
                    countNotKeptAttribute( element, attrib )
                    loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} element of {element.tag} at {location} (6g3f)" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            paragraphCode = None
            if paragraphType:
                if BibleOrgSysGlobals.debugFlag:
                    assert paragraphType.startswith( 'x-')
                    if paragraphType not in  ('x-center','x-iex','x-mi','x-pc','x-ph','x-pm','x-pmr','x-qa','x-qc','x-qm','x-qr','x-sr'): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, paragraphType )
                    if DEBUGGING_THIS_MODULE:
                        assert paragraphType in ('x-center','x-iex','x-mi','x-pc','x-ph','x-pm','x-pmr','x-qa','x-qc','x-qm','x-qr','x-sr')
                paragraphCode = paragraphType[2:]
            justFinishedLG = False
            if not element.text: # A new paragraph starting
                pContents = None
            else: # A new paragraph in the middle of a verse, e.g., James 3:5b
                pContents = clean( element.text )
                #if pContents.isspace(): pContents = None # Ignore newlines and blank lines in the xml file
            if paragraphCode in USFM_BIBLE_PARAGRAPH_MARKERS:
                thisBook.addLine( paragraphCode, '' if pContents is None else pContents )
            elif chapterMilestone:
                thisBook.addLine( 'p', '' if pContents is None else pContents )
            else: # Must be in the introduction
                thisBook.addLine( 'ip', '' if pContents is None else pContents )
            for subelement in element:
                if subelement.tag == OSISXMLBible.OSISNameSpace+'chapter': # A chapter break within a paragraph (relatively rare)
                    sublocation = "validateParagraph: chapter of " + locationDescription
                    chapterMilestone = validateChapterElement( bookList, subelement, chapterMilestone, verseMilestone, sublocation )
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'verse':
                    sublocation = "validateParagraph: verse of " + locationDescription
                    if justFinishedLG: # Have a verse straight after a LG (without an intervening p)
                        thisBook.addLine( 'm', '' )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Added m" )
                    verseMilestone = self.validateVerseElement( thisBook, subelement, verseMilestone, chapterMilestone, sublocation, loadErrors )
                    justFinishedLG = False
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'note':
                    sublocation = "validateParagraph: note of " + locationDescription
                    self.validateCrossReferenceOrFootnote( thisBook, subelement, sublocation, verseMilestone, loadErrors )
                    justFinishedLG = False
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'lg':
                    sublocation = "validateParagraph: lg of " + locationDescription
                    verseMilestone = validateLG( thisBook, subelement, sublocation, verseMilestone )
                    #if 0:
                        #BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation+" at "+verseMilestone, '3ch6', loadErrors )
                        ##lgText = subelement.text
                        #lgTail = subelement.tail
                        #for attrib,value in subelement.items():
                            #if attrib=='type':
                                #assert False, "We want to stop here"
                            #elif attrib=='n':
                                #assert False, "We want to stop here"
                            #elif attrib=='osisRef':
                                #assert False, "We want to stop here"
                            #elif attrib=='osisID':
                                #assert False, "We want to stop here"
                            #else:
                                #logging.warning( f"1s5g Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation}" )
                                #loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {subelement.tag} at {sublocation} (1s5g)" )
                        #for sub2element in subelement:
                            #if sub2element.tag == OSISXMLBible.OSISNameSpace+'l':
                                #sub2location = "l of " + sublocation
                                #BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location+" at "+verseMilestone, '4vw3', loadErrors )
                                #lText = sub2element.text
                                #level3 = None
                                #for attrib,value in sub2element.items():
                                    #if attrib=='level':
                                        #level3 = value
                                    #else:
                                        #logging.warning( f"9d3k Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {sub2element.tag} at {sub2location}" )
                                        #loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub-element of {sub2element.tag} at {sub2location} (9d3k)" )
                                #if not level3:
                                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "level3 problem", verseMilestone, lText, sub2element.items() )
                                    #logging.warning( f"validateParagraph: No level attribute specified in {sub2location} at {verseMilestone}" )
                                    #loadErrors.append( f"validateParagraph: No level attribute specified in {sub2location} at {verseMilestone}" )
                                    #level3 = '1' # Dunno what we have here ???
                                #if BibleOrgSysGlobals.debugFlag: assert level3 in ('1','2','3')
                                #thisBook.addLine( 'q'+level3, lText )
                                #for sub3element in sub2element:
                                    #if sub3element.tag == OSISXMLBible.OSISNameSpace+'verse':
                                        #sub3location = "verse of " + sub2location
                                        #verseMilestone = validateVerseElement( thisBook, sub3element, verseMilestone, chapterMilestone, sub3location )
                                    #elif sub3element.tag == OSISXMLBible.OSISNameSpace+'note':
                                        #sub3location = "note of " + sub2location
                                        #self.validateCrossReferenceOrFootnote( thisBook, sub3element, sub3location, verseMilestone, loadErrors )
                                        #noteTail = sub3element.tail
                                        #if noteTail: # This is the main text of the verse (follows the inserted note)
                                            #bookResults.append( ('lverse+', noteTail) )
                                            #adjNoteTail = noteTail.replace('\n','') # XML line formatting is irrelevant to USFM
                                            #if adjNoteTail: USFMResults.append( ('v~',adjNoteTail) )
                                    #else:
                                        #logging.error( f"32df Unprocessed {verseMilestone!r} sub3element ({sub3element.tag}) in {sub3element.text} at {sub2location}" )
                                        #loadErrors.append( f"Unprocessed {verseMilestone!r} sub3element ({sub3element.tag}) in {sub3element.text} at {sub2location} (32df)" )
                            #else:
                                #logging.error( f"5g1e Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation}" )
                                #loadErrors.append( f"Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation} (5g1e)" )
                        #if lgTail and lgTail!='\n': # This is the main text of the verse (outside of the quotation indents)
                            #thisBook.addLine( 'm', lgTail )
                    justFinishedLG = True
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'reference':
                    sublocation = "validateParagraph: reference of " + locationDescription
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, 'vbs4', loadErrors )
                    reference = subelement.text
                    theType = None
                    for attrib,value in subelement.items():
                        if attrib=='type':
                            theType = value
                        else:
                            logging.warning( f"4f5f Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub2-element of {subelement.tag} at {sublocation}" )
                            countNotKeptAttribute( subelement, attrib )
                            loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub2-element of {subelement.tag} at {sublocation} (4f5f)" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if theType:
                        if theType == 'x-bookName':
                            thisBook.appendToLastLine( f'\\bk {clean(reference)}\\bk*' )
                        elif BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, theType ); assert False, "We want to stop here"
                    pTail = subelement.tail
                    if pTail and pTail.strip(): # Just ignore XML spacing characters
                        thisBook.appendToLastLine( clean(pTail) )
                    justFinishedLG = False
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'hi':
                    sublocation = "validateParagraph: hi of " + locationDescription
                    self.validateHighlight( thisBook, subelement, sublocation, verseMilestone, loadErrors ) # Also handles the tail
                    justFinishedLG = False
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'lb':
                    sublocation = "validateParagraph: lb of " + locationDescription
                    validateLB( thisBook, subelement, sublocation, verseMilestone )
                    justFinishedLG = False
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'w':
                    sublocation = "validateParagraph: w of " + locationDescription
                    self.validateAndLoadWord( thisBook, subelement, sublocation, verseMilestone, loadErrors )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "wordStuff", repr(wordStuff), sublocation, verseMilestone, BibleOrgSysGlobals.elementStr(subelement) )
                    #if wordStuff: thisBook.appendToLastLine( wordStuff )
                    #BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation+" at "+verseMilestone, '3s5f', loadErrors )
                    #BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, 'f3v5', loadErrors )
                    #word, trailingPunctuation = subelement.text, subelement.tail
                    #if trailingPunctuation is None: trailingPunctuation = ''
                    #combined = word + trailingPunctuation
                    #thisBook.addLine( 'w~', combined )
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'signed':
                    sublocation = "validateParagraph: signed of " + locationDescription
                    validateSigned( thisBook, subelement, sublocation, verseMilestone )
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'divineName':
                    sublocation = "validateParagraph: divineName of " + locationDescription
                    self.validateDivineName( thisBook, subelement, sublocation, verseMilestone, loadErrors )
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'name':
                    sublocation = "validateParagraph: name of " + locationDescription
                    validateProperName( thisBook, subelement, sublocation, verseMilestone, loadErrors )
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'seg':
                    sublocation = "validateParagraph: seg of " + locationDescription
                    self.validateAndLoadSEG( thisBook, subelement, sublocation, verseMilestone, loadErrors )
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'transChange':
                    sublocation = "validateParagraph: transChange of " + locationDescription
                    self.validateTransChange( thisBook, subelement, sublocation, verseMilestone, loadErrors )
                elif subelement.tag == OSISXMLBible.OSISNameSpace+'foreign':
                    sublocation = "validateParagraph: foreign of reference of " + locationDescription
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation+" at "+verseMilestone, 'kd02', loadErrors )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, 'kls2', loadErrors )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation+" at "+verseMilestone, 'ks10', loadErrors )
                    subreferenceText = subelement.text
                    thisBook.appendToLastLine( f'\\tl {clean(subreferenceText)}\\tl*' )
                else:
                    logging.error( f"3kj6 Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {location}" )
                    countNotKeptElement( subelement )
                    loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {location} (3kj6)" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            if element.tail and not element.tail.isspace(): # Just ignore XML spacing characters
                thisBook.appendToLastLine( clean(element.tail) )
            return verseMilestone
        # end of OSISXMLBible.validateParagraph


        def validateTable( thisBook, element, locationDescription, verseMilestone ):
            """
            Check/validate and process a OSIS Bible table, including all subfields.

            Returns a possibly updated verseMilestone.
            """
            location = "validateTable: " + locationDescription
            thisBook.addLine( 'tr', ' ' )
            BibleOrgSysGlobals.checkXMLNoText( element, location+" at "+verseMilestone, 'kd20', loadErrors )
            BibleOrgSysGlobals.checkXMLNoAttributes( element, location+" at "+verseMilestone, 'kd21', loadErrors )
            BibleOrgSysGlobals.checkXMLNoSubelements( element, location+" at "+verseMilestone, 'ks20', loadErrors )
            BibleOrgSysGlobals.checkXMLNoTail( element, location+" at "+verseMilestone, 'so20', loadErrors )
            tableTail = clean(element.tail, loadErrors, location, verseMilestone )
            if tableTail: thisBook.appendToLastLine( tableTail )
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
            return verseMilestone
        # end of OSISXMLBible.validateTable



        # Main code for validateAndExtractBookDiv
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Loading {self.abbreviation+' ' if self.abbreviation else ''}OSIS book div…" )
        self.haveEIDs = False
        self.haveBook = False

        # Process the div attributes first
        mainDivType = mainDivOsisID = mainDivCanonical = None
        BBB = USFMAbbreviation = USFMNumber = ''
        for attrib,value in div.items():
            if attrib=='type':
                mainDivType = value
                if mainDivOsisID and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Loading {mainDivOsisID} {mainDivType}…" )
            elif attrib=='osisID':
                mainDivOsisID = value
                if mainDivType and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Loading {mainDivOsisID} {mainDivType}…" )
            elif attrib=='canonical':
                mainDivCanonical = value
            else:
                logging.warning( f"93f5 Unprocessed {value!r} attribute ({attrib}) in main div element" )
                countNotKeptAttribute( div, attrib )
                loadErrors.append( f"Unprocessed {value!r} attribute ({attrib}) in main div element (93f5)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if not mainDivType or not (mainDivOsisID or mainDivCanonical):
            logging.warning( f"Incomplete mainDivType {mainDivType!r} and mainDivOsisID {mainDivOsisID!r} attributes in main div element" )
            loadErrors.append( f"Incomplete mainDivType {mainDivType!r} and mainDivOsisID {mainDivOsisID!r} attributes in main div element" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if mainDivType=='bookGroup': # A book group without book divs -- start with the book of the first chapter
            firstChapter = div.find( OSISXMLBible.OSISNameSpace+'chapter' )
            firstChapterID = firstChapter.get('osisID') or firstChapter.get('sID') or '' if firstChapter is not None else ''
            mainDivOsisID = firstChapterID.split('.')[0]
        if mainDivType in ('book','bookGroup'):
            # This is a single book (or the first book of a group)
            if len(mainDivOsisID)>3 and mainDivOsisID[-1] in ('1','2','3') and mainDivOsisID[-2]=='.': # Fix a bug in the Snowfall USFM to OSIS software
                logging.critical( f"Fixing single-book bug in OSIS {mainDivOsisID!r} book ID" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                mainDivOsisID = mainDivOsisID[:-2] # Change 1Kgs.1 to 1Kgs
            try:
                BBB = bos_books_codes_py.osis_book_code_to_bos_book_code( mainDivOsisID )
            except KeyError:
                logging.critical( f"{mainDivOsisID!r} is not a valid OSIS book identifier in mainDiv" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                for tryBBB in ( 'XXA', 'XXB', 'XXC', 'XXD', 'XXE' ):
                    if tryBBB not in self:
                        BBB = tryBBB; break
            if BBB:
                if isinstance( BBB, list ): # There must be multiple alternatives for BBB from the OSIS one
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Multiple alternatives for OSIS {BBB!r}: {mainDivOsisID} (Choosing the first one)" )
                    BBB = BBB[0]
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loading {self.abbreviation+' ' if self.abbreviation else ''}{BBB}…" )
                USFMAbbreviation = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB )
                USFMNumber = bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )
                thisBook = BibleBook( self, BBB )
                thisBook.objectNameString = 'OSIS XML Bible Book object'
                thisBook.objectTypeString = 'OSIS'
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                    vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Appending {thisBook.BBB} and {len(loadErrors)} load errors to bookList" )
                for bkLE in bookList:
                    assert len(bkLE) == 2 # bookObject and loadErrors
                    assert bkLE[0].BBB != BBB, f"OSIS loader stopped at duplicate {BBB} book"
                bookList.append( (thisBook,loadErrors.copy()) )
                loadErrors.clear()
                haveBook = True
            thisBook.addLine( 'id', (USFMAbbreviation if USFMAbbreviation else mainDivOsisID).upper() + f" converted to USFM from OSIS by {PROGRAM_NAME} V{PROGRAM_VERSION}" )
            thisBook.addLine( 'h', USFMAbbreviation if USFMAbbreviation else mainDivOsisID )
        else:
            logging.critical( f"What kind of OSIS book div is this? {repr(mainDivType)} {repr(mainDivOsisID)} {repr(mainDivCanonical)}" )
            loadErrors.append( f"What kind of OSIS book div is this? {repr(mainDivType)} {repr(mainDivOsisID)} {repr(mainDivCanonical)}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

        chapterMilestone = verseMilestone = ''
        foundH = False
        for element in div:
########### Title -- could be a book title or (in some OSIS files) a section title (with no way to tell the difference)
#               or even worse still (in the Karen), an alternate chapter number
            if element.tag == OSISXMLBible.OSISNameSpace+'title':
                location = f"title of {mainDivType} div"
                self.validateTitle( thisBook, element, location, chapterMilestone, verseMilestone, loadErrors )
########### Div (of the main div) -- most stuff would be expected to be inside a section div inside the book div
            elif element.tag == OSISXMLBible.OSISNameSpace+'div':
                location = f"div of {mainDivType} div"
                #if verseMilestone is None: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, location, chapterMilestone ); assert False, "We want to stop here"
                BibleOrgSysGlobals.checkXMLNoText( element, location+" at "+verseMilestone, '3f6h', loadErrors )
                BibleOrgSysGlobals.checkXMLNoTail( element, location+" at "+verseMilestone, '0j6h', loadErrors )
                # Process the attributes
                divType = divCanonical = divScope = osisID = None
                for attrib,value in element.items():
                    if attrib==OSISXMLBible.XMLNameSpace+'space':
                        divSpace = value
                    elif attrib=='type':
                        divType = value
                        location = value + ' ' + location
                    elif attrib=='canonical':
                        divCanonical = value
                        #assert divCanonical == 'false'
                    elif attrib=='scope': divScope = value
                    elif attrib=='osisID': osisID = value # Unused, e.g., "Rom.c" colophon div in OS KJV
                    else:
                        logging.warning( f"2h56 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {location}" )
                        countNotKeptAttribute( element, attrib )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {location} (2h56)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {location} (2h56)" )
                            assert False, "We want to stop here"
                # Now process the subelements
                for subelement in element:
###                 ### chapter in div
                    if subelement.tag == OSISXMLBible.OSISNameSpace+'chapter':
                        sublocation = "chapter of " + location
                        chapterMilestone = validateChapterElement( bookList, subelement, chapterMilestone, verseMilestone, sublocation )
###                 ### verse in div
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'verse':
                        sublocation = "verse of " + location
                        verseMilestone = self.validateVerseElement( thisBook, subelement, verseMilestone, chapterMilestone, sublocation, loadErrors )
###                 ### title in div
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'title':  # section heading
                        sublocation = "title of " + location
                        self.validateTitle( thisBook, subelement, sublocation, chapterMilestone, verseMilestone, loadErrors )
                        #if 0:
                            #BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation+" at "+verseMilestone, '3d4f', loadErrors )
                            #sectionHeading = subelement.text
                            #titleType = None
                            #for attrib,value in subelement.items():
                                #if attrib=='type':
                                    #titleType = value
                                #else:
                                    #logging.warning( f"4h2x Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation}" )
                                    #loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation} (4h2x)" )
                            #if chapterMilestone:
                                #bookResults.append( ('title', titleType, sectionHeading) )
                                #USFMResults.append( ('s', sectionHeading) )
                            #else: # Must be in the introduction
                                #bookResults.append( ('title', titleType, sectionHeading) )
                                #USFMResults.append( ('is', sectionHeading) )
                            #for sub2element in subelement:
                                #if sub2element.tag == OSISXMLBible.OSISNameSpace+'title': # section reference(s)
                                    #sub2location = "title of " + sublocation
                                    #BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location+" at "+verseMilestone, '3d5g', loadErrors )
                                    #sectionReference = sub2element.text
                                    #sectionReferenceType = None
                                    #for attrib,value in sub2element.items():
                                        #if attrib=='type':
                                            #sectionReferenceType = value
                                        #else:
                                            #logging.warning( f"8h4d Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub2element of {sub2element.tag} at {sub2location}" )
                                            #loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub2element of {sub2element.tag} at {sub2location} (8h4d)" )
                                    #if sectionReference:
                                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, divType, self.subDivType, sectionReferenceType ); assert False, "We want to stop here"
                                        ##assert divType=='section' and self.subDivType in ('outline',) and sectionReferenceType=='parallel'
                                        #if BibleOrgSysGlobals.debugFlag: assert divType=='section' and sectionReferenceType=='parallel'
                                        #thisBook.addLine( 'sr', clean(sectionReference) )
                                    #for sub3element in sub2element:
                                        #if sub3element.tag == OSISXMLBible.OSISNameSpace+'reference':
                                            #sub3location = "reference of " + sub2location
                                            #BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location+" at "+verseMilestone, '3d3d', loadErrors )
                                            #referenceText = sub3element.text
                                            #referenceTail = sub3element.tail
                                            #referenceOsisRef = None
                                            #for attrib,value in sub3element.items():
                                                #if attrib=='osisRef':
                                                    #referenceOsisRef = value
                                                #else:
                                                    #logging.warning( f"7k43 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub3element of {sub3element.tag} at {sub2location}" )
                                                    #loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub3element of {sub3element.tag} at {sub2location} (7k43)" )
                                            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, referenceText, referenceOsisRef, referenceTail )
                                            #bookResults.append( ('reference',referenceText) )
                                            #USFMResults.append( ('r+',referenceText+referenceTail) )
                                        #else:
                                            #logging.error( f"46g2 Unprocessed {verseMilestone!r} sub3element ({sub3element.tag}) in {sub3element.text} at {sub2location}" )
                                            #loadErrors.append( f"Unprocessed {verseMilestone!r} sub3element ({sub3element.tag}) in {sub3element.text} at {sub2location} (46g2)" )
###                 ### p in div
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'p': # Most scripture data occurs in here
                        sublocation = "p of " + location
                        verseMilestone = validateParagraph( thisBook, subelement, sublocation, verseMilestone )
###                 ### list in div
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'list':
                        sublocation = "list of " + location
                        verseMilestone = validateList( thisBook, subelement, sublocation, verseMilestone )
###                 ### lg in div
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'lg':
                        sublocation = "lg of " + location
                        verseMilestone = validateLG( thisBook, subelement, sublocation, verseMilestone )
###                 ### div in div
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'div':
                        sublocation = "div of " + location
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation+" at "+verseMilestone, '2c5bv', loadErrors )
                        subDivType = subDivScope = subDivSpace = canonical = None
                        for attrib,value in subelement.items():
                            if attrib=='type':
                                subDivType = value
                                sublocation = value + ' ' + sublocation
                            elif attrib=='scope':
                                subDivScope = value # Should be an OSIS verse range
                            elif attrib=='canonical':
                                canonical = value
                                assert canonical in ('true','false')
                            elif attrib==self.XMLNameSpace+"space":
                                subDivSpace = value
                                if BibleOrgSysGlobals.debugFlag: assert subDivSpace == 'preserve'
                            else:
                                logging.warning( f"84kf Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation}" )
                                countNotKeptAttribute( subelement, attrib )
                                loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation} (84kf)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "self.subDivType", self.subDivType )
                        for sub2element in subelement:
                            if sub2element.tag == OSISXMLBible.OSISNameSpace+'title':
                                sub2location = "title of " + sublocation
                                self.validateTitle( thisBook, sub2element, sub2location, chapterMilestone, verseMilestone, loadErrors )
                                #if 0:
                                    #BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location+" at "+verseMilestone, '4v5g', loadErrors )
                                    #titleText = clean( sub2element.text, loadErrors, sub2location, verseMilestone )
                                    #titleType = titleSubType = titleCanonicalFlag = None
                                    #for attrib,value in sub2element.items():
                                        #if attrib=='type': titleType = value
                                        #elif attrib=='subType': titleSubType = value
                                        #elif attrib=='canonical': titleCanonicalFlag = value
                                        #else:
                                            #logging.warning( f"1d4r Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub2element of {sub2element.tag} at {sub2location}" )
                                            #loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub2element of {sub2element.tag} at {sub2location} (1d4r)" )
                                    #if titleType: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "titleType", titleType )
                                    #if BibleOrgSysGlobals.debugFlag:
                                        #if titleType: assert titleType in ('psalm','parallel','sub')
                                        #if titleSubType: assert titleSubType == 'x-preverse'
                                    #if titleText:
                                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, divType, subDivType )
                                        #if titleCanonicalFlag=='true' and titleType=='psalm':
                                            #thisBook.addLine( 'd', titleText )
                                        #elif divType=='introduction' and subDivType in ('section','outline'):
                                            #thisBook.addLine( 'iot' if subDivType == 'outline' else 'is', titleText )
                                        #elif divType=='majorSection' and subDivType=='section':
                                            #thisBook.addLine( 'xxxx1' if subDivType == 'outline' else 's1', titleText )
                                        #elif divType=='majorSection' and subDivType=='subSection':
                                            #thisBook.addLine( 'xxxx1' if subDivType == 'outline' else 'ms1', titleText )
                                        #elif divType=='section' and subDivType=='subSection':
                                            #thisBook.addLine( 'xxxx3' if subDivType == 'outline' else 's', titleText )
                                        #elif divType=='section' and subDivType=='outline':
                                            #thisBook.addLine( 'iot', titleText )
                                        #else:
                                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "What title?", divType, subDivType, repr(titleText), titleType, titleSubType, titleCanonicalFlag, verseMilestone )
                                            #if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                    #for sub3element in sub2element:
                                        #if sub3element.tag == OSISXMLBible.OSISNameSpace+'reference':
                                            #sub3location = "reference of " + sub2location
                                            #BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location+" at "+verseMilestone, 'k6l3', loadErrors )
                                            #referenceText = clean( sub3element.text, loadErrors, sub3location, verseMilestone )
                                            #referenceTail = clean( sub3element.tail, loadErrors, sub3location, verseMilestone )
                                            #referenceOsisRef = None
                                            #for attrib,value in sub3element.items():
                                                #if attrib=='osisRef':
                                                    #referenceOsisRef = value
                                                #else:
                                                    #logging.warning( f"nm46 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub3element of {sub3element.tag} at {sub2location}" )
                                                    #loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} sub3element of {sub3element.tag} at {sub2location} (nm46)" )
                                            #logging.error( f'Unused {referenceText!r} reference field at {sublocation+" at "+verseMilestone}' )
                                            #loadErrors.append( f'Unused {referenceText!r} reference field at {sublocation+" at "+verseMilestone}' )
                                            #if BibleOrgSysGlobals.debugFlag:
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "What's this?", referenceText, referenceOsisRef, referenceTail )
                                                #if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                                        #elif sub3element.tag == OSISXMLBible.OSISNameSpace+'note':
                                            #sub3location = "note of " + sub2location
                                            #self.validateCrossReferenceOrFootnote( thisBook, sub3element, sub3location, verseMilestone, loadErrors )
                                        #elif sub3element.tag == OSISXMLBible.OSISNameSpace+'hi':
                                            #sub3location = "hi of " + sub2location
                                            #self.validateHighlight( thisBook, sub3element, sub3location, verseMilestone, loadErrors ) # Also handles the tail
                                        #else:
                                            #logging.error( f"m4g5 Unprocessed {verseMilestone!r} sub3element ({sub3element.tag}) in {sub3element.text} at {sub2location}" )
                                            #loadErrors.append( f"Unprocessed {verseMilestone!r} sub3element ({sub3element.tag}) in {sub3element.text} at {sub2location} (m4g5)" )
                            elif sub2element.tag == OSISXMLBible.OSISNameSpace+'p':
                                sub2location = "p of " + sublocation
                                verseMilestone = validateParagraph( thisBook, sub2element, sub2location, verseMilestone )
                            elif sub2element.tag == OSISXMLBible.OSISNameSpace+'lg':
                                sub2location = "lg of " + sublocation
                                verseMilestone = validateLG( thisBook, sub2element, sub2location, verseMilestone )
                            elif sub2element.tag == OSISXMLBible.OSISNameSpace+'list':
                                sub2location = "list of " + sublocation
                                verseMilestone = validateList( thisBook, sub2element, sub2location, verseMilestone )
                            elif sub2element.tag == OSISXMLBible.OSISNameSpace+'chapter':
                                sub2location = "chapter of " + sublocation
                                chapterMilestone = validateChapterElement( bookList, sub2element, chapterMilestone, verseMilestone, sub2location )
                            elif sub2element.tag == OSISXMLBible.OSISNameSpace+'verse':
                                sub2location = "verse of " + sublocation
                                verseMilestone = self.validateVerseElement( thisBook, sub2element, verseMilestone, chapterMilestone, sub2location, loadErrors )
                            elif sub2element.tag == OSISXMLBible.OSISNameSpace+'hi':
                                sub2location = "hi of " + sublocation
                                self.validateHighlight( thisBook, sub2element, sub2location, verseMilestone, loadErrors )
                            elif sub2element.tag == OSISXMLBible.OSISNameSpace+'lb':
                                sub2location = "lb of " + sublocation
                                validateLB( thisBook, sub2element, sub2location, verseMilestone )
                            else:
                                logging.error( f"14k5 Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation}" )
                                countNotKeptElement( sub2element )
                                loadErrors.append( f"Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation} (14k5)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
###                 ### lb in div
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'lb':
                        sublocation = "lb of " + location
                        validateLB( thisBook, subelement, sublocation, verseMilestone )
###                 ### closer in div
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'closer':
                        sublocation = "closer of " + location
                        clsText = clean(subelement.text, loadErrors, sublocation, verseMilestone )
                        clsTail = clean(subelement.tail, loadErrors, sublocation, verseMilestone )
                        BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation+" at "+verseMilestone, 'js29', loadErrors )
                        thisBook.appendToLastLine( f'\\cls {clsText}' )
                        for sub2element in subelement:
                            if sub2element.tag == OSISXMLBible.OSISNameSpace+'p':
                                sub2location = "p of " + sublocation
                                verseMilestone = validateParagraph( thisBook, sub2element, sub2location, verseMilestone )
                            else:
                                logging.error( f"dc63 Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation}" )
                                countNotKeptElement( sub2element )
                                loadErrors.append( f"Unprocessed {verseMilestone!r} sub2element ({sub2element.tag}) in {sub2element.text} at {sublocation} (dc63)" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        thisBook.appendToLastLine( f'\\cls*{clsTail if clsTail else ""}' )
###                 ### table in div
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'table': # not actually written yet! XXXXXXX ……
                        sublocation = 'table of ' + location
                        verseMilestone = validateTable( thisBook, subelement, sublocation, verseMilestone )
###                 ### w in colophon div
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'w':
                        sublocation = 'w of ' + location
                        self.validateAndLoadWord( thisBook, subelement, sublocation, verseMilestone, loadErrors )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'transChange':
                        sublocation = 'transChange of ' + location
                        self.validateTransChange( thisBook, subelement, sublocation, verseMilestone, loadErrors ) # Also handles the tail
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'milestone':
                        sublocation = 'milestone of ' + location
                        validateMilestone( thisBook, subelement, sublocation, verseMilestone )
                    else:
                        logging.error( f"3f67 Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {location}" )
                        countNotKeptElement( subelement )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {location} (3f67)" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
########### P
            elif element.tag == OSISXMLBible.OSISNameSpace+'p':
                location = f"p of {mainDivType} div"
                verseMilestone = validateParagraph( thisBook, element, location, verseMilestone )
########### Q
            elif element.tag == OSISXMLBible.OSISNameSpace+'q':
                location = f"q of {mainDivType} div"
                qText = element.text
                qTail = element.tail
                # Process the attributes
                sID = eID = level = marker = None
                for attrib,value in element.items():
                    if attrib=='sID': sID = value
                    elif attrib=='eID': eID = value
                    elif attrib=='level': level = value
                    elif attrib=='marker':
                        marker = value
                        if BibleOrgSysGlobals.debugFlag: assert len(marker) == 1
                    else:
                        logging.warning( f"6j33 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {location}" )
                        countNotKeptAttribute( element, attrib )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                # Now process the subelements
                for subelement in element:
                    if subelement.tag == OSISXMLBible.OSISNameSpace+'verse':
                        sublocation = "verse of " + location
                        verseMilestone = self.validateVerseElement( thisBook, subelement, verseMilestone, chapterMilestone, sublocation, loadErrors )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'transChange':
                        sublocation = "transChange of " + location
                        self.validateTransChange( thisBook, subelement, sublocation, verseMilestone, loadErrors ) # Also handles the tail
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'note':
                        sublocation = "note of " + location
                        self.validateCrossReferenceOrFootnote( thisBook, subelement, sublocation, verseMilestone, loadErrors )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'w':
                        sublocation = "w of " + location
                        self.validateAndLoadWord( thisBook, subelement, sublocation, verseMilestone, loadErrors )
                    elif subelement.tag == OSISXMLBible.OSISNameSpace+'p':
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation+" at "+verseMilestone, '8h4g', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation+" at "+verseMilestone, '2k3m', loadErrors )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation+" at "+verseMilestone, '2s7z', loadErrors )
                        p = element.text
                        if p == '¶':
                            #bookResults.append( ('paragraph', None) )
                            #bookResults.append( ('p', None) )
                            thisBook.addLine( 'p', '' )

                        else:
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"p = {element.text!r}" ); assert False, "We want to stop here"
                            #bookResults.append( ('paragraph', p) )
                            #bookResults.append( ('p', p) )
                            thisBook.addLine( 'p', p )
                    else:
                        logging.error( f"95k3 Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {location}" )
                        countNotKeptElement( subelement )
                        loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({subelement.tag}) in {subelement.text} at {location} (95k3)" )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, subelement.tag )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
########### Chapter
            elif element.tag == OSISXMLBible.OSISNameSpace+'chapter' or (not BibleOrgSysGlobals.strictCheckingFlag and element.tag=='chapter'):
                location = f"chapter of {mainDivType} div"
                chapterMilestone = validateChapterElement( bookList, element, chapterMilestone, verseMilestone, location )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BBB is", BBB )
                if chapterMilestone.startswith('chapterContainer.'): # it must have been a container -- process the subelements
                    OSISChapterID = chapterMilestone[17:] # Remove the 'chapterContainer.' prefix
                    chapterBits = OSISChapterID.split( '.' )
                    if BibleOrgSysGlobals.debugFlag: assert len(chapterBits) == 2
                    if BibleOrgSysGlobals.debugFlag: assert chapterBits[1].isdigit()
                    thisBook.addLine( 'c', chapterBits[1] )
                    if isPublishedChapterNumber( element.get( 'n' ), chapterBits[1] ): thisBook.addLine( 'cp', element.get( 'n' ).strip() )
                    #sentence = ""
                    #thisBook.addLine( 'v~', '' ) # Start our line
                    for subelement in element:
                        if subelement.tag == OSISXMLBible.OSISNameSpace+'p': # Most scripture data occurs in here
                            #if sentence: thisBook.appendToLastLine( sentence ); sentence = ""
                            sublocation = 'p of ' + location
                            verseMilestone = validateParagraph( thisBook, subelement, sublocation, verseMilestone )
                        elif subelement.tag == OSISXMLBible.OSISNameSpace+'title':  # section heading
                            #if sentence: thisBook.appendToLastLine( sentence ); sentence = ''
                            sublocation = 'title of ' + location
                            self.validateTitle( thisBook, subelement, sublocation, chapterMilestone, verseMilestone, loadErrors )
                        elif subelement.tag == OSISXMLBible.OSISNameSpace+'w':
                            self.validateAndLoadWord( thisBook, subelement, location, verseMilestone, loadErrors )
                        elif subelement.tag == OSISXMLBible.OSISNameSpace+'transChange':
                            self.validateTransChange( thisBook, subelement, location, verseMilestone, loadErrors )
                        elif subelement.tag == OSISXMLBible.OSISNameSpace+'divineName':
                            self.validateDivineName( thisBook, subelement, location, verseMilestone, loadErrors )
                        elif subelement.tag == OSISXMLBible.OSISNameSpace+'milestone':
                            #if sentence: thisBook.appendToLastLine( sentence ); sentence = ''
                            validateMilestone( thisBook, subelement, location, verseMilestone )
                        elif subelement.tag == OSISXMLBible.OSISNameSpace+'q':
                            sublocation = 'q of ' + location
                            #words = ""
                            #if subelement.text: words += subelement.text
                            trailingPunctuation = subelement.tail if subelement.tail else ''
                            # Process the attributes
                            qWho = qMarker = None
                            for attrib,value in subelement.items():
                                if attrib=='who': qWho = value
                                elif attrib=='marker': qMarker = value
                                else:
                                    logging.warning( f"zq1k Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation}" )
                                    countNotKeptAttribute( subelement, attrib )
                                    loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sublocation} (zq1k)" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'who', repr(qWho), 'marker', repr(qMarker) )
                            for sub2element in subelement:
                                if sub2element.tag == OSISXMLBible.OSISNameSpace+'w':
                                    self.validateAndLoadWord( thisBook, sub2element, sublocation, verseMilestone, loadErrors )
                                elif sub2element.tag == OSISXMLBible.OSISNameSpace+'transChange':
                                    self.validateTransChange( thisBook, sub2element, sublocation, verseMilestone, loadErrors )
                                elif sub2element.tag == OSISXMLBible.OSISNameSpace+'divineName':
                                    self.validateDivineName( thisBook, sub2element, sublocation, verseMilestone, loadErrors )
                                elif sub2element.tag == OSISXMLBible.OSISNameSpace+'milestone':
                                    #sentence += words
                                    #if sentence: thisBook.appendToLastLine( sentence ); sentence = ""
                                    validateMilestone( thisBook, sub2element, sublocation, verseMilestone )
                                elif sub2element.tag == OSISXMLBible.OSISNameSpace+'verse':
                                    #sentence += words
                                    #if sentence: thisBook.appendToLastLine( sentence ); sentence = ""
                                    sub2location = "verse of " + sublocation
                                    verseMilestone = self.validateVerseElement( thisBook, sub2element, verseMilestone, chapterMilestone, sub2location, loadErrors )
                                elif sub2element.tag == OSISXMLBible.OSISNameSpace+'note':
                                    #sentence += words
                                    #if sentence: thisBook.appendToLastLine( sentence ); sentence = ""
                                    sub2location = "note of " + sublocation
                                    self.validateCrossReferenceOrFootnote( thisBook, sub2element, sub2location, verseMilestone, loadErrors )
                                else:
                                    logging.error( f"d33s Unprocessed {verseMilestone!r} sub-element ({sub2element.tag}) in {sub2element.text} at {sublocation}" )
                                    countNotKeptElement( sub2element )
                                    loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({sub2element.tag}) in {sub2element.text} at {sublocation} (d33s)" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                            if 0 and qWho=="Jesus": sentence += f"\\wj {words}\\wj*{trailingPunctuation}"
                            else:
                                logging.info( f"qWho of {repr(qWho)} unused" )
                                #sentence += words + trailingPunctuation
                            thisBook.addLine( 'q1', '' )
                        elif subelement.tag == OSISXMLBible.OSISNameSpace+'note':
                            #if sentence: thisBook.appendToLastLine( sentence ); sentence = ""
                            sublocation = "note of " + location
                            self.validateCrossReferenceOrFootnote( thisBook, subelement, sublocation, verseMilestone, loadErrors )
                        elif subelement.tag == OSISXMLBible.OSISNameSpace+'inscription':
                            #inscription = ""
                            sublocation = "inscription of " + location
                            thisBook.appendToLastLine( '\\sc ' )
                            BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation+" at "+verseMilestone, 'r9s5', loadErrors )
                            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation+" at "+verseMilestone, 'r9v5', loadErrors )
                            for sub2element in subelement:
                                if sub2element.tag == OSISXMLBible.OSISNameSpace+'w':
                                    self.validateAndLoadWord( thisBook, sub2element, sublocation, verseMilestone, loadErrors )
                                else:
                                    logging.error( f"4k3s Unprocessed {verseMilestone!r} sub-element ({sub2element.tag}) in {sub2element.text} at {sublocation}" )
                                    countNotKeptElement( sub2element )
                                    loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({sub2element.tag}) in {sub2element.text} at {sublocation} (4k3s)" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                            thisBook.appendToLastLine( f"\\sc*{clean(subelement.tail)}" )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Here 3c52", repr(sentence) )
                        elif subelement.tag == OSISXMLBible.OSISNameSpace+'verse' or (not BibleOrgSysGlobals.strictCheckingFlag and subelement.tag=='verse'):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here cx35", repr(sentence) )
                            #if sentence: thisBook.appendToLastLine( sentence ); sentence = ""
                            sublocation = "verse of " + location
                            verseMilestone = self.validateVerseElement( thisBook, subelement, verseMilestone, chapterMilestone, sublocation, loadErrors )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'vM', verseMilestone ); assert False, "We want to stop here"
                            if verseMilestone and verseMilestone.startswith('verseContainer.'): # it must have been a container -- process the subelements
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Yikes!" ) # Why??????????????
                                thisBook.addLine( 'v', verseMilestone[15:]+' ' ) # Remove the 'verseContainer.' prefix
                                for sub2element in subelement:
                                    if sub2element.tag == OSISXMLBible.OSISNameSpace+'w':
                                        sub2location = "w of " + sublocation
                                        self.validateAndLoadWord( thisBook, sub2element, sub2location, verseMilestone, loadErrors )
                                        #BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location+" at "+verseMilestone, '2k3c', loadErrors )
                                        #word = sub2element.text
                                        #if BibleOrgSysGlobals.debugFlag: assert word # That should be the actual word
                                        ## Process the attributes
                                        #lemma = morph = n = None
                                        #for attrib,value in sub2element.items():
                                            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Attribute w1 {attrib}={value!r}" )
                                            #if attrib=='lemma': lemma = value # e.g., '7679'
                                            #elif attrib=='morph': morph = value
                                            #elif attrib=='n': n = value # e.g. '1.1'
                                            #else:
                                                #logging.warning( f"2h54 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sub2location}" )
                                                #loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sub2location} (2h54)" )
                                                #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "wlm", word, lemma, morph )
                                        #thisBook.appendToLastLine( f"{word} [{lemma}]" )
                                        ## Now process the subelements
                                        #segText = segTail = segType = None
                                        #for sub3element in sub2element:
                                            #if sub3element.tag == OSISXMLBible.OSISNameSpace+'seg':
                                                #sub3location = "seg of " + sub2location
                                                #BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location+" at "+verseMilestone, '43gx', loadErrors )
                                                #segText, segTail = sub3element.text, sub3element.tail # XXXxxxxxxxxxxxxxx unused …
                                                ## Process the attributes
                                                #segType = None
                                                #for attrib,value in sub3element.items():
                                                    #if attrib=='type': segType = value
                                                    #else:
                                                        #logging.warning( f"963k Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sub3location}" )
                                                        #loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sub3location} (963k)" )
                                                        #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "segTTT", segText, segTail, segType )
                                    elif sub2element.tag == OSISXMLBible.OSISNameSpace+'seg':
                                        sub2location = "seg of " + sublocation
                                        self.validateAndLoadSEG( thisBook, sub2element, sub2location, verseMilestone, loadErrors )
                                        #BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location+" at "+verseMilestone, '9s8v', loadErrors )
                                        #BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location+" at "+verseMilestone, '93dr', loadErrors )
                                        #seg = sub2element.text
                                        #if BibleOrgSysGlobals.debugFlag: assert seg # That should be the actual segment character
                                        ## Process the attributes first
                                        #for attrib,value in sub2element.items():
                                            #if attrib=='type':
                                                #segType = value
                                            #else:
                                                #logging.warning( f"5jj2 Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sub2location}" )
                                                #loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sub2location} (5jj2)" )
                                        #thisBook.addLine( 'segment', f"{seg} [{segType}]" )
                                    elif sub2element.tag == OSISXMLBible.OSISNameSpace+'note':
                                        sub2location = "note of " + sublocation
                                        self.validateCrossReferenceOrFootnote( thisBook, sub2element, sub2location, verseMilestone, loadErrors )
                                        #if 0:
                                            #noteTail = sub2element.tail
                                            #if noteTail: # This is the main text of the verse (follows the inserted note)
                                                #thisBook.appendToLastLine( clean(noteTail) )
                                            ## Now process the subelements
                                            #for sub3element in sub2element:
                                                #if sub3element.tag == OSISXMLBible.OSISNameSpace+'catchWord':
                                                    #sub3location = "catchword of " + sub2location
                                                    #BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location+" at "+verseMilestone, '3d2a', loadErrors )
                                                    #BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location+" at "+verseMilestone, '0o9i', loadErrors )
                                                    #BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location+" at "+verseMilestone, '9k8j', loadErrors )
                                                    #catchWord = sub3element.text
                                                #elif sub3element.tag == OSISXMLBible.OSISNameSpace+'rdg':
                                                    #sub3location = "rdg of " + sub2location
                                                    #self.validateRDG( thisBook, sub3element, sub3location, verseMilestone, loadErrors ) # Also handles the tail
                                                    ##if 0:
                                                        ##BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location+" at "+verseMilestone, '8h7g', loadErrors )
                                                        ##rdg = sub3element.text
                                                        ### Process the attributes
                                                        ##rdgType = None
                                                        ##for attrib,value in sub3element.items():
                                                            ##if attrib=='type': rdgType = value
                                                            ##else:
                                                                ##logging.warning( f"3hgh Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sub3location}" )
                                                                ##loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sub3location} (3hgh)" )
                                                        ### Now process the subelements
                                                        ##for sub4element in sub3element:
                                                            ##if sub4element.tag == OSISXMLBible.OSISNameSpace+'w':
                                                                ##sub4location = "w of " + sub3location
                                                                ##BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4location+" at "+verseMilestone, '6g5d', loadErrors )
                                                                ##BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4location+" at "+verseMilestone, '5r4d', loadErrors )
                                                                ##word = sub4element.text
                                                                ### Process the attributes
                                                                ##lemma = None
                                                                ##for attrib,value in sub4element.items():
                                                                    ##if attrib=='lemma': lemma = value
                                                                    ##else:
                                                                        ##logging.warning( f"85kd Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sub4location}" )
                                                                        ##loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sub4location} (85kd)" )
                                                            ##elif sub4element.tag == OSISXMLBible.OSISNameSpace+'seg':
                                                                ##sub4location = "seg of " + sub3location
                                                                ##BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4location+" at "+verseMilestone, '5r4q', loadErrors )
                                                                ##BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4location+" at "+verseMilestone, '4s3a', loadErrors )
                                                                ##word = sub4element.text
                                                                ### Process the attributes
                                                                ##segType = None
                                                                ##for attrib,value in sub4element.items():
                                                                    ##if attrib=='type': segType = value
                                                                    ##else:
                                                                        ##logging.warning( f"9r5j Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sub4location}" )
                                                                        ##loadErrors.append( f"Unprocessed {verseMilestone!r} attribute ({attrib}) in {value} at {sub4location} (9r5j)" )
                                                            ##else:
                                                                ##logging.error( f"7k3s Unprocessed {verseMilestone!r} sub-element ({sub4element.tag}) in {sub4element.text} at {sub3location}" )
                                                                ##loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({sub4element.tag}) in {sub4element.text} at {sub3location} (7k3s)" )
                                                                ##if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                #else:
                                                    #logging.error( f"9y5g Unprocessed {verseMilestone!r} sub-element ({sub3element.tag}) in {sub3element.text} at {sub2location}" )
                                                    #loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({sub3element.tag}) in {sub3element.text} at {sub2location} (9y5g)" )
                                                    #if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                    else:
                                        logging.error( f"05kq Unprocessed {sub2element.tag!r} sub-element {repr(sub2element.text)} in {sublocation} at {verseMilestone}" )
                                        countNotKeptElement( sub2element )
                                        loadErrors.append( f"Unprocessed {sub2element.tag!r} sub-element {repr(sub2element.text)} in {sublocation} at {verseMilestone} (05kq)" )
                                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                            elif verseMilestone and verseMilestone.startswith('verseContents#'): # it must have been a container -- process the string
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "verseContents", verseMilestone )
                                bits = verseMilestone.split( '#', 2 )
                                if BibleOrgSysGlobals.debugFlag: assert len(bits) == 3
                                if BibleOrgSysGlobals.debugFlag: assert bits[0] == 'verseContents'
                                if BibleOrgSysGlobals.debugFlag: assert bits[1].isdigit()
                                if BibleOrgSysGlobals.debugFlag: assert bits[2]
                                thisData = bits[1]
                                if bits[2].strip(): thisData += ' ' + bits[2].replace('\n','')
                                #assert bits[2].strip()
                                thisBook.addLine( 'v', thisData )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, USFMResults[-4:] )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'CHOCOLATE', thisBook._rawLines[-4:] )
                        else:
                            logging.error( f"4s9j Unprocessed {subelement.tag!r} sub-element {repr(subelement.text)} in {location} at {verseMilestone}" )
                            countNotKeptElement( subelement )
                            loadErrors.append( f"Unprocessed {subelement.tag!r} sub-element {repr(subelement.text)} in {location} at {verseMilestone} (4s9j)" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
########### Verse
            elif element.tag == OSISXMLBible.OSISNameSpace+'verse': # Some OSIS Bibles have verse milestones directly in a bookgroup div
                location = f"verse of {mainDivType} div"
                verseMilestone = self.validateVerseElement( thisBook, element, verseMilestone, chapterMilestone, location, loadErrors )
########### Lg
            elif element.tag == OSISXMLBible.OSISNameSpace+'lg':
                location = f"lg of {mainDivType} div"
                verseMilestone = validateLG( thisBook, element, location, verseMilestone )
########### TransChange
            elif element.tag == OSISXMLBible.OSISNameSpace+'transChange':
                location = f"transChange of {mainDivType} div"
                self.validateTransChange( thisBook, element, location, verseMilestone, loadErrors )
########### Note
            elif element.tag == OSISXMLBible.OSISNameSpace+'note':
                location = f"note of {mainDivType} div"
                self.validateCrossReferenceOrFootnote( thisBook, element, location, verseMilestone, loadErrors )
########### LB
            elif element.tag == OSISXMLBible.OSISNameSpace+'lb':
                location = f"lb of {mainDivType} div"
                validateLB( thisBook, element, location, verseMilestone )
########### List
            elif element.tag == OSISXMLBible.OSISNameSpace+'list':
                location = f"list of {mainDivType} div"
                verseMilestone = validateList( thisBook, element, location, verseMilestone )
########### Table
            elif element.tag == OSISXMLBible.OSISNameSpace+'table':
                location = f"table of {mainDivType} div"
                verseMilestone = validateTable( thisBook, element, location, verseMilestone )
########### W
            elif element.tag == OSISXMLBible.OSISNameSpace+'w':
                location = f"w of {mainDivType} div"
                self.validateAndLoadWord( thisBook, element, location, verseMilestone, loadErrors )
########### Left-overs!
            else:
                logging.critical( f"5ks1 Unprocessed {verseMilestone!r} sub-element ({element.tag}) in {element.text} div at {mainDivType}" )
                countNotKeptElement( element )
                loadErrors.append( f"Unprocessed {verseMilestone!r} sub-element ({element.tag}) in {element.text} div at {mainDivType} (5ks1)" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            #if element.tail is not None and element.tail.strip(): logging.error( f"Unexpected left-over {verseMilestone!r} tail data after {element.tail} element in {element.tag} div at {mainDivType}" )

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Done Validating", BBB, mainDivOsisID, mainDivType )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bookResults", bookResults )
        if BBB:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Saving {self.abbreviation+' ' if self.abbreviation else ''}{BBB} book into results…" )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, mainDivOsisID, "results", BBB, bookResults[:10], "…" )
            #if bookResults: self.bkData[BBB] = bookResults
            #if USFMResults: self.USFMBooks[BBB] = USFMResults
            # self.stashBook( thisBook )
            # Should be already there I think
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Appending {thisBook.BBB} and {len(loadErrors)} load errors to bookList" )
            found = False
            for bkLE in bookList:
                assert len(bkLE) == 2 # bookObject and loadErrors
                if bkLE[0].BBB == BBB:
                    bkLE[1].extend( loadErrors ) # Keep the errors from loading the book itself
                    found = True; break
            assert found # book should already be in list
            loadErrors.clear() # Ready for next book
    # end of OSISXMLBible.validateAndExtractBookDiv
# end of OSISXMLBible class


# Writing OSIS XML
OSISNameSpace = 'http://www.bibletechnologies.net/2003/OSIS/namespace' # NOTE: not a working URL but doesn't matter
OSISSchemaLocation = 'http://www.bibletechnologies.net/osisCore.2.1.1.xsd' # NOTE: not a working URL but doesn't matter

# USFM character markers to OSIS (opening and closing strings) -- any others become <seg type="x-MARKER">
OSIS_CHARACTER_MARKERS:dict[str,tuple[str,str]] = {
    'add':('<transChange type="added">','</transChange>'), 'addpn':('<transChange type="added">','</transChange>'),
    'bk':('<reference type="x-bookName">','</reference>'), 'ior':('<reference>','</reference>'),
    'rq':('<reference>','</reference>'), 'ref':('<reference>','</reference>'), 'xt':('<reference>','</reference>'),
    'nd':('<divineName>','</divineName>'), 'pn':('<name>','</name>'), 'png':('<name type="geographic">','</name>'),
    'wj':('<q who="Jesus" marker="">','</q>'), 'sig':('<signed>','</signed>'), 'tl':('<foreign>','</foreign>'), 'wl':('<foreign>','</foreign>'),
    'it':('<hi type="italic">','</hi>'), 'bd':('<hi type="bold">','</hi>'), 'pl':('<hi type="bold">','</hi>'), 'bdit':('<hi type="bold"><hi type="italic">','</hi></hi>'),
    'em':('<hi type="emphasis">','</hi>'), 'sc':('<hi type="small-caps">','</hi>'), 'sup':('<hi type="super">','</hi>'),
    'ord':('<hi type="super">','</hi>'), 'no':('<hi type="normal">','</hi>'), 'qac':('<hi type="acrostic">','</hi>'),
    'k':('<seg type="keyword">','</seg>'), 'qt':('<seg type="otPassage">','</seg>'), 'qs':('<seg type="x-selah">','</seg>'),
    }
OSIS_WORD_MARKERS = ('w','wg','wh','wa',) # These become <w> elements (keeping lemma/strong/gloss/x-xlit attributes)
OSIS_WORD_ATTRIBUTE_RE = re.compile( r'(?:^|\s)(?:strong|lemma|gloss|x-xlit)="[^"]' ) # Ones that we can use
# OSIS elements that the schema doesn't allow inside the given (containing) OSIS element
OSIS_DISALLOWED_CHILDREN:dict[str,tuple[str,...]] = {
    'note':('transChange','signed'), 'hi':('transChange','q','signed'), 'reference':('transChange','q','reference','signed'),
    'l':('signed',), 'title':('signed',), 'item':('signed',), 'seg':('signed',), 'w':('transChange','q','reference','signed','w'),
    'divineName':('transChange','q','reference','signed'), 'name':('transChange','q','reference','signed'),
    'foreign':('q','signed',), 'transChange':('transChange','signed',), 'catchWord':('signed',), 'rdg':('signed',),
    'speaker':('transChange','q','seg','hi','signed'), # So any markup is dropped (but the text is kept)
    'signed':('transChange','q','signed'), # e.g., \add inside \sig (in OET-RV PHM) becomes <seg type="x-add">
    }
# USFM note content markers to OSIS (following CrossWire's usfm2osis where the schema allows)
OSIS_NOTE_ELEMENTS:dict[str,tuple[str,str]] = {
    'ft':('',''), 'xta':('',''), 'fp':('<lb/>',''),
    'fk':('<catchWord>','</catchWord>'), 'xk':('<catchWord>','</catchWord>'),
    'fq':('<q marker="">','</q>'), 'xq':('<q marker="">','</q>'),
    'fqa':('<rdg type="alternative">','</rdg>'),
    'fv':('<hi type="super">','</hi>'), 'fm':('<hi type="super">','</hi>'),
    'fl':('<seg type="x-label">','</seg>'), 'fw':('<seg type="x-witness">','</seg>'), 'xop':('<seg type="x-published">','</seg>'),
    }
OSIS_NOTE_WRAPPERS:dict[str,str] = { # These can contain other note markers
    'fdc':'<seg editions="dc">', 'xdc':'<seg editions="dc">', 'xot':'<seg type="x-ot">', 'xnt':'<seg type="x-nt">', }
OSIS_NOTE_MARKER_RE = re.compile( r'\\(\+?)([a-z][a-z0-9]*)(?:(\*)| ?)' ) # A space after an opening marker isn't part of the text
USFM_TABLE_CELL_RE = re.compile( r'\\(t[hc])([rc]?)\d+(?:-\d+)? ?' ) # e.g., \th1 \tcr2 \tc3-4 (OSIS has no column spans)
USFM_FOREIGN_WORDS_OF_JESUS_RE = re.compile( r'\\(\+?)([tw]l) \\\+?wj ([^\\]*)\\\+?wj\*(\s*)\\\1\2\*' ) # e.g., \tl \+wj Talitha koum!\+wj*\tl*
OSIS_VERSE_NUMBER_RE = re.compile( r'\d+[a-z]*' ) # Includes lettered verses, e.g., 35a in 1 Kings 2 in the Septuagint
USFM_CHARACTER_MARKER_RE = re.compile( r'\\(\+?)([a-z][a-z0-9]*)(\*|\s|$)' )


def getOSISRefFromTarget( target:str ) -> str|None:
    """
    Convert the target of a USFM reference, e.g., MIC 6:8-9 becomes Mic.6.8-Mic.6.9
        (or None if we don't understand it, e.g., it might be a web address).
    """
    if (places := parseReferenceTarget( target )) is None: return None
    osisIDs = []
    for BBB,C,V in places:
        if not (abbreviation := bos_books_codes_py.bos_to_osis_book_code( BBB )): return None
        osisIDs.append( f'{abbreviation}.{C}.{V.rstrip("abcdefghijklmnopqrstuvwxyz")}'.rstrip( '.' ) )
    return osisIDs[0] if osisIDs[0]==osisIDs[1] else '-'.join( osisIDs )
# end of getOSISRefFromTarget


OSIS_FIGURE_PARENTS = ('p','title','cell','div','chapter','note') # The only elements where the schema allows a <figure> (e.g., not in <l> or <item>)
OSIS_CHARACTER_FIELD_RE = re.compile( r'\\\+?(?!t[hc]|v[ap])[a-z][a-z0-9]*([ *])' ) # Start or end of a character field


def convertUSFMCharacterMarkersToOSIS( text:str, context:str='p', location:str='', defaultLanguage:str='' ) -> str:
    """
    Convert the USFM character markers (including nested \\+ markers) in the (already XML-escaped) text
        into OSIS XML elements.

    context is the OSIS element that the text will go into, e.g., 'p', 'l', 'title', or 'note'.
        Inside a note, the note markers (e.g., \\fr, \\ft, \\xo, \\xt) are left for the note processing.
    Markers that OSIS doesn't have an element for (or that aren't allowed where they are)
        become <seg type="x-MARKER"> elements, so their text isn't lost.
    A closing marker without an opening one (e.g., \\wj spanning verses) is opened at the start of the text,
        and any unclosed markers are closed at the end.
    USFM attributes (after |) are dropped, except for lemma, strong, gloss, and x-xlit (transliteration) on word markers, and the targets of references.
    """
    if '\\' not in text: return text
    if '\\*' in text: text = USFM_MILESTONE_RE.sub( '', text ) # OSIS milestones don't carry the same information
    if 'wj*' in text: text = USFM_FOREIGN_WORDS_OF_JESUS_RE.sub( r'\\\1wj \\+\2 \3\\+\2*\\\1wj*\4', text ) # OSIS doesn't allow <q> inside <foreign>
    output:list[str] = []
    openStack:list[tuple[str,str,str,int]] = [] # (USFMMarker, OSISTag, closeString, outputIndexOfOpen)
    closedEarly:list[str] = [] # Markers of fields that we had to close before their closing markers

    def parentTag() -> str:
        return openStack[-1][1] if openStack else context

    def getOpenClose( marker:str, parent:str ) -> tuple[str,str,str]:
        """ Returns the OSIS tag, open string, and close string for the marker when inside the parent element. """
        if marker in OSIS_WORD_MARKERS: openString, closeString = '<w>', '</w>'
        elif marker in OSIS_CHARACTER_MARKERS: openString, closeString = OSIS_CHARACTER_MARKERS[marker]
        else: openString, closeString = f'<seg type="x-{marker}">', '</seg>'
        tag = openString[1:].split( ' ', 1 )[0].split( '>', 1 )[0]
        if tag in OSIS_DISALLOWED_CHILDREN.get( parent, () ):
            if 'seg' in OSIS_DISALLOWED_CHILDREN[parent] or (marker=='ref' and parent=='reference') or tag==parent=='transChange': tag, openString, closeString = parent, '', '' # Just keep the text
            else: tag, openString, closeString = 'seg', f'<seg type="x-{marker}">', '</seg>'
        elif tag == 'divineName' and parent == 'w': # The schema only allows it inside a <seg> there (and CrossWire's KJV does the same)
            openString, closeString = f'<seg>{openString}', f'{closeString}</seg>'
        return tag, openString, closeString

    def closeEntry( entry:tuple[str,str,str,int] ) -> None:
        """ Append the close string, handling any USFM attributes in the element's content. """
        marker, _tag, closeString, openIndex = entry
        content = ''.join( output[openIndex+1:] )
        if '|' in content.rpartition( '>' )[2]: # USFM attributes, e.g., \w gracious|lemma="grace" strong="H1234"\w* (but not ones inside a nested element)
            content, attributes = content.rsplit( '|', 1 )
            del output[openIndex+1:]
            output.append( content )
            if marker in OSIS_WORD_MARKERS:
                attribDict = dict( re.findall( r'([a-z-]+)="([^"]*)"', attributes ) )
                if not attribDict and attributes.strip(): attribDict['lemma'] = attributes.strip() # Default attribute
                lemmas = [f'strong:{prefix}{number}' for prefix,number in getStrongsNumbers( attributes, defaultLanguage )]
                if 'lemma' in attribDict and (lemma := re.sub( r'[\s:]+', '_', attribDict['lemma'].strip() )): lemmas.append( f'lemma:{lemma}' )
                OSISAttributes = (f' lemma="{" ".join(lemmas)}"' if lemmas else '') \
                                + (f' gloss="{attribDict["gloss"]}"' if 'gloss' in attribDict else '') \
                                + (f' xlit="{attribDict["x-xlit"]}"' if attribDict.get( 'x-xlit' ) else '') # The transliteration
                output[openIndex] = f'<w{OSISAttributes}>'
            elif osisRef := getOSISRefFromTarget( attributes ):
                if marker=='ref' and not closeString and openStack: openIndex = openStack[-1][3] # Put it on the containing field, e.g., \\rq
                if output[openIndex] == '<reference>': output[openIndex] = f'<reference osisRef="{osisRef}">'
        output.append( closeString )

    ix = 0
    for match in USFM_CHARACTER_MARKER_RE.finditer( text ):
        output.append( text[ix:match.start()] )
        ix = match.end()
        _plus, marker, terminator = match.groups()
        if context == 'note' and (marker in OSIS_NOTE_ELEMENTS or marker in OSIS_NOTE_WRAPPERS or marker in ('fr','xo','xt','f','fe','x','ef','ex')):
            if openStack and terminator != '*': # Don't let a character field cross into the next note field, e.g., \\it \\+xo Is 40-66\\it* (in NET Isaiah 43:24)
                markerEndIndex, fieldEndMatch = text.find( f'\\{_plus}{marker}*', ix ), re.compile( rf'\\\+?{openStack[-1][0]}\*' ).search( text, ix )
                if markerEndIndex == -1 or (fieldEndMatch and fieldEndMatch.start() < markerEndIndex): # So it's not completely inside the field
                    while openStack:
                        closedEarly.append( openStack[-1][0] )
                        closeEntry( openStack.pop() )
            output.append( match.group() ) # Leave the note markers for the note processing
            continue
        if terminator == '*': # A closing marker
            for stackIndex in range( len(openStack)-1, -1, -1 ):
                if openStack[stackIndex][0] == marker: break
            else: # No matching opening marker so open it at the start of the text
                if marker in closedEarly: closedEarly.remove( marker ); continue
                _tag, openString, closeString = getOpenClose( marker, context )
                if openString in output: continue # It must be an extra one, e.g., \\add were\\add* threescore and ten.\\add* (in Bishops Genesis 46:27)
                output.insert( 0, openString )
                for n,entry in enumerate( openStack ): openStack[n] = entry[:3] + (entry[3]+1,)
                output.append( closeString )
                continue
            while len(openStack) > stackIndex: closeEntry( openStack.pop() ) # Also closes anything still open inside it
        else: # An opening marker
            tag, openString, closeString = getOpenClose( marker, parentTag() )
            openStack.append( (marker, tag, closeString, len(output)) )
            output.append( openString )
    output.append( text[ix:] )
    while openStack: closeEntry( openStack.pop() ) # Close any unclosed markers at the end of the text
    return ''.join( output )
# end of convertUSFMCharacterMarkersToOSIS


def makeOSISWorkName( name:str ) -> str:
    """
    Make a valid OSIS work name (letters, digits, and underscores, optionally in dot-separated parts),
        e.g., 'eng-web_usfx.xml' becomes 'eng_web_usfx.xml'.
    """
    workName = re.sub( r'[^\w.]+', '_', re.sub( r'''[()'"]''', '', name ) ) # Drop brackets and quotes, then replace other invalid characters
    workName = '.'.join( part.strip('_') or '_' for part in workName.split( '.' ) if part )
    return workName or 'Bible'
# end of makeOSISWorkName


def createOSISXMLFile( BibleObject, outputFolderpath:Path, controlDict:dict, validationSchema:str|None=None ) -> tuple|bool:
    """
    Write the Bible object (with _processedLines) as one or more UTF-8 OSIS XML files (plus a zipped copy)
        using the settings in the controlDict.
    Called by BibleWriter.toOSISXML (which does the set-up).

    If a schema is given (either a path or URL), the XML output file(s) is validated.
    Returns the validation result 3-tuple (intCode, logString, errorLogString) if there's a validationSchema, else True.
    """
    # Set-up our Bible reference system
    #if BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BibleWriter:toOSISXML publicationCode =", controlDict['PublicationCode'] )
    if 'PublicationCode' not in controlDict or controlDict['PublicationCode'] == 'GENERIC':
        BOS = BibleObject.genericBOS
        BRL = BibleObject.genericBRL
    else:
        BOS = BibleOrganisationalSystem( controlDict['PublicationCode'] )
        BRL = BibleReferenceList( BOS, BibleObject=None )

    booksNamesSystemName = BOS.getOrganisationalSystemValue( 'booksNamesSystem' )
    if booksNamesSystemName and booksNamesSystemName!='None' and booksNamesSystemName!='Unknown': # default (if we know the book names system)
        getBookNameFunction = BOS.getBookName
    else: # else use our local functions from our deduced book names
        getBookNameFunction = BibleObject.getAssumedBookName # from BibleOrgSys.Formats.USFMBible (which gets it from BibleOrgSys.Formats.USFMBibleBook)

    ignoredMarkers, unhandledMarkers, unhandledBooks = set(), set(), []
    metadata = BibleObject.getMetadata()
    figureFinder = FigureFinder( BibleObject, 'toOSISXML' ) # We only use the names of the pictures (not the files)
    includeFigures = controlDict.get( 'osisFigures', 'Yes' ) != 'No' # else only show the captions (as footnotes)

    # Let's write a Sword locale while we're at it — might be useful if we make a Sword module from this OSIS file
    xlg = controlDict.get( 'xmlLanguage' ) or metadata.shortLanguageCode or 'und' # Undetermined
    ln = controlDict.get( 'LanguageName' ) or metadata.getSetting( 'LanguageName' ) or xlg
    from BibleOrgSys.Formats.SwordBible import getSwordLocaleBookName, writeSwordLocale # Here because not every OSIS user needs the Sword modules
    writeSwordLocale( BibleObject, xlg, ln, BOS,
                getBookNameFunction if getBookNameFunction == BOS.getBookName else lambda BBB: getSwordLocaleBookName( BibleObject, BBB ), # Not the long \toc1 names
                os.path.join( outputFolderpath, 'SwLocale-utf8.conf' ) )
    #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Writing Sword locale file {SwLocFilepath}…" )
    #with open( SwLocFilepath, 'wt', encoding='utf-8' ) as SwLocFile:
        #SwLocFile.write( f"[Meta]\nName={controlDict['xmlLanguage']}\n" )
        #SwLocFile.write( f"Description={controlDict['LanguageName']}\n" )
        #SwLocFile.write( 'Encoding=UTF-8\n\n[Text]\n' )
        #for BBB in BOS.getBookList():
            #if BBB in BibleObject.books:
                #SwLocFile.write( f'{bos_books_codes_py.get_english_name_nr(BBB)}={getBookNameFunction(BBB)}\n' ) # Write the first English book name and the language book name
        #SwLocFile.write( '\n[Book Abbrevs]\n' )
        #for BBB in BOS.getBookList():
            #if BBB in BibleObject.books:
                #SwLocFile.write( f'{bos_books_codes_py.get_english_name_nr(BBB).upper()}={bos_books_codes_py.bos_to_sword_book_code(BBB)}\n' ) # Write the UPPER CASE language book name and the Sword abbreviation

    def writeHeader( writerObject ) -> None:
        """
        Writes the OSIS header to the OSIS XML writerObject.
        """
        writerObject.writeLineOpen( 'header' )
        try: ow = makeOSISWorkName( controlDict['osisWork'] )
        except KeyError: ow = 'Bible'
        writerObject.writeLineOpen( 'work', ('osisWork', ow) )
        try: tit = controlDict['Title']
        except KeyError: tit = 'Bible'
        writerObject.writeLineOpenClose( 'title', MLWriter.escape_characters(tit) )
        writerObject.writeLineOpenClose( 'creator', "BibleWriter.py", ('role',"encoder") )
        if metadata.description: writerObject.writeLineOpenClose( 'description', MLWriter.escape_characters(metadata.description) )
        for publisher in metadata.getContributors( 'publisher' ): writerObject.writeLineOpenClose( 'publisher', MLWriter.escape_characters(publisher) )
        writerObject.writeLineOpenClose( 'type',  "Bible", ('type',"OSIS") )
        try: idr = controlDict['Identifier']
        except KeyError: idr = 'XXX'
        writerObject.writeLineOpenClose( 'identifier', MLWriter.escape_characters(idr), ('type',"OSIS") )
        if source := metadata.getSetting( 'Source' ): writerObject.writeLineOpenClose( 'source', MLWriter.escape_characters(source) )
        if metadata.languageCode: writerObject.writeLineOpenClose( 'language', MLWriter.escape_characters(metadata.shortLanguageCode), ('type',"IETF") )
        if metadata.rightsStatement: writerObject.writeLineOpenClose( 'rights', MLWriter.escape_characters(metadata.rightsStatement) )
        writerObject.writeLineOpenClose( 'scope', "dunno" )
        writerObject.writeLineOpenClose( 'refSystem', "Bible" )
        writerObject.writeLineClose( 'work' )
        # Snowfall software write two work entries ???
        writerObject.writeLineOpen( 'work', ('osisWork',"bible" ) )
        writerObject.writeLineOpenClose( 'creator', "BibleWriter.py", ('role',"encoder") )
        writerObject.writeLineOpenClose( 'type',  "Bible", ('type',"OSIS") )
        writerObject.writeLineOpenClose( 'refSystem', "Bible" )
        writerObject.writeLineClose( 'work' )
        writerObject.writeLineClose( 'header' )
    # end of createOSISXMLFile.writeHeader

    toOSISGlobals = { "verseRef":'', "XRefNum":0, "FootnoteNum":0, "lastRef":'', "OneChapterOSISBookCodes":bos_books_codes_py.get_osis_single_chapter_books_list() } # These are our global variables

    # Markers that can go inside an open paragraph or poetry line without closing it
    OSIS_INLINE_MARKERS = ('v','v~','XXXp~','v=','vp#','c','c#','c~','rem','nb',)
    OSIS_PARAGRAPH_MARKERS = ('p','m','mi1','mi2','mi3','po','pc','pr','pm','pmo','pmc','pmr','cls', 'pi1','pi2','pi3', 'ph1','ph2','ph3', 'lit',)
    OSIS_POETRY_MARKERS = ('q1','q2','q3','q4', 'qr','qc','qd', 'qm1','qm2','qm3',) # Lines inside an <lg>
    OSIS_INTRO_PARAGRAPH_MARKERS = ('ip','ipi','im','imi','ipq','imq','ipr', 'iq1','iq2','iq3', 'iex',)
    OSIS_TITLE_MARKERS = ('d','r','sr','mr','qa','cl',) # Output as <title>s (but don't open a <div>)
    HEADING_DIV_RANKS = { 'ms1':1,'ms2':2,'ms3':3, 's1':4,'s2':5,'s3':6,'s4':7, } # Headings that open a <div>
    INTRO_HEADING_DIV_RANKS = { 'is1':1,'is2':2, } # Introduction headings that open a <div>
    OSIS_EXTRAS_HANDLED_MARKERS = ('v~','XXXp~','c~','d', 'li1','li2','li3','li4', 'lim1','lim2','lim3','lim4', 'lf','lh', 'ili1','ili2', 'tr','cd',
                                    'mt1','mt2','mt3','mt4', 'mte1','mte2', 'imt1','imt2','imt3','imt4', 'imte1','imte2',
                                    'is1','is2', 'iot', 'io1','io2','io3','io4', 'mr','r','sr','sp','qa','cl',) \
                                    + OSIS_PARAGRAPH_MARKERS + OSIS_POETRY_MARKERS + OSIS_INTRO_PARAGRAPH_MARKERS + tuple(HEADING_DIV_RANKS)


    def writeOSISBook( writerObject, BBB:BookCode, bkData ) -> None:
        """
        Writes a book to the OSIS XML writerObject.
        """

        def escapeOSISText( rawText:str ) -> str:
            """
            XML-escape the raw BOS text (before any OSIS markup is added to it).

            Quotes don't need escaping in element content, so we leave them alone.
            """
            return rawText.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
        # end of createOSISXMLFile.escapeOSISText

        def checkOSISText( textToCheck:str, context:str='p' ) -> str:
            """
            Convert the USFM character markers in the (already XML-escaped) text to OSIS
                and warn about any backslashes still unprocessed.

            context is the OSIS element that the text goes into (see convertUSFMCharacterMarkersToOSIS).
                In a 'note', the note markers are left for processFootnote/processXRef.
            """
            adjText = textToCheck
            if '&lt;&lt;' in adjText or '&gt;&gt;' in adjText: # The text has already been escaped
                logging.warning( f"toOSIS: Unexpected double angle brackets in {toOSISGlobals['verseRef']}: {marker!r} field is {textToCheck!r}" )
                adjText = adjText.replace('&lt;&lt;','“' ).replace('&gt;&gt;','”' )
            if '\\t' in adjText: adjText = USFM_TABLE_CELL_RE.sub( ' ', adjText ) # e.g., after a verse number that's in the middle of a table row
            if '//' in adjText: adjText = USFM_OPTIONAL_LINE_BREAK_RE.sub( ' ', adjText )
            adjText = convertUSFMCharacterMarkersToOSIS( adjText, context, toOSISGlobals['verseRef'], getStrongsLanguage( BBB ) )
            if context != 'note' and '\\' in adjText:
                logging.error( f"toOSIS: We still have some unprocessed backslashes for OSIS in {toOSISGlobals['verseRef']}: {marker!r} field is {textToCheck!r}" )
                adjText = adjText.replace('\\','ENCODING ERROR HERE ' )
            return adjText
        # end of createOSISXMLFile.checkOSISText

        def processXRefsAndFootnotes( verse, extras:InternalBibleExtraList, offset=0, context:str='p' ):
            """
            Convert cross-references, footnotes, and figures and return the adjusted verse text.

            context is the OSIS element that the text goes into (because some of them can't contain figures).
            """
            selfReference = None # The last xo anchor, used for following xo fields with only a letter (b, c, etc.)

            def processNote( USFMnote:str, noteType:str ) -> str:
                """
                Return the OSIS code for the processed footnote (noteType 'fn') or cross-reference (noteType 'xr').

                NOTE: The parameter here already has the \\f or \\x and the closing marker removed,
                    and the character markers (other than \\xt) have already been converted to OSIS.

                \\f + \\fr 1:20 \\ft Su ka kaluwasan te Nawumi ‘keupianan,’ piru ka kaluwasan te Mara ‘masakit se geyinawa.’\\f* (Backslashes are shown doubled here)
                    gives
                <note osisRef="Ruth.1.20" osisID="Ruth.1.20!footnote.1"><reference type="source" osisRef="Ruth.1.20">1:20 </reference>Su ka kaluwasan te Nawumi ‘keupianan,’ piru ka kaluwasan te Mara ‘masakit se geyinawa.’</note>
                \\x - \\xo 2:2: \\xt Lib 19:9-10; Diy 24:19.\\xt*\\x*
                    gives
                <note type="crossReference" osisRef="Ruth.2.2" osisID="Ruth.2.2!crossreference.1"><reference type="source" osisRef="Ruth.2.2">2:2: </reference><reference osisRef="Lev.19.9-Lev.19.10 Deut.24.19">Lib 19:9-10; Diy 24:19</reference>.</note>
                \\x - \\xo 3:5: a \\xt Rum 11:1; \\xo b \\xt Him 23:6; 26:5.\\xt*\\x* is more complex still.
                """
                if noteType == 'xr':
                    toOSISGlobals["XRefNum"] += 1
                    OSISnote = [f'<note type="crossReference" osisRef="{toOSISGlobals["verseRef"]}" osisID="{toOSISGlobals["verseRef"]}!crossreference.{toOSISGlobals["XRefNum"]}"']
                else:
                    toOSISGlobals["FootnoteNum"] += 1
                    OSISnote = [f'<note osisRef="{toOSISGlobals["verseRef"]}" osisID="{toOSISGlobals["verseRef"]}!footnote.{toOSISGlobals["FootnoteNum"]}"']
                parts = OSIS_NOTE_MARKER_RE.split( USFMnote ) # [caller, plus, marker, star, text, plus, marker, star, text, …]
                caller, _space, leadingText = parts[0].lstrip().partition( ' ' ) # The note text might follow the caller directly (without \\ft)
                OSISnote.append( f' n="{caller.replace(chr(34),"&quot;")}">' if caller and caller not in '+-' else '>' )
                if leadingText: OSISnote.append( leadingText )

                def addAnchor( anchorText:str, marker:str ) -> None:
                    """ Add the \\fr or \\xo reference (to the verse that the note is about) """
                    nonlocal selfReference
                    adjToken = anchorText.strip()
                    if marker=='xo' and selfReference and adjToken in ('b','c','d','e','f','g','h',): # this xo field only contains a letter suffix
                        adjToken = selfReference
                    else:
                        if len(adjToken)>2 and adjToken[-2]==' ' and adjToken[-1]=='a':
                            adjToken = adjToken[:-2] # Remove any suffix (occurs when a cross-reference has multiple (a and b) parts
                        adjToken = adjToken.rstrip( ':.' ) # Remove any final colon or full stop, e.g., 1:2. (this is a language dependent hack)
                        if (match := re.fullmatch( r'(\d+), ?(\d.*)', adjToken )) and match.group(1) == currentChapterNumberString:
                            adjToken = f'{match.group(1)}:{match.group(2)}' # A comma is the usual chapter/verse separator in some languages, e.g., German 1,2
                        if marker == 'xo': selfReference = adjToken
                    # The anchor usually has no book name (e.g., 8:0), so tell the parser which book we're in
                    #   (rather than prepending an abbreviation, e.g., AddDan, which the parser might not recognise)
                    with quietReferenceMessages(): osisRef = BRL.parseToOSIS( adjToken, toOSISGlobals['verseRef'], defaultBBB=BBB ) # Note that this may return None
                    if osisRef is None: OSISnote.append( f'<reference type="source">{anchorText}</reference>' )
                    else:
                        OSISnote.append( f'<reference type="source" osisRef="{osisRef}">{anchorText}</reference>' )
                        if currentChapterNumberString != '-1' and not BRL.containsReference( BBB, currentChapterNumberString, verseNumberString ):
                            logging.error( f"toOSIS: {'Cross-reference' if noteType=='xr' else 'Footnote'} at {BBB} {currentChapterNumberString}:{verseNumberString} seems to contain the wrong self-reference anchor {anchorText.rstrip()!r}" )

                def addReferences( refText:str ) -> None:
                    """ Add the \\xt (target) references, keeping any surrounding spaces and punctuation outside the reference element """
                    if '<reference ' in refText: # Leave any that already have a target
                        for ix,piece in enumerate( re.split( r'(<reference .*?</reference>)', refText ) ):
                            if ix % 2: OSISnote.append( piece )
                            elif piece: addReferences( piece )
                        return
                    osisRef = None
                    if '|' in refText: # Drop any other USFM attributes, e.g., link-href
                        refText, target = refText.split( '|', 1 )
                        osisRef = getOSISRefFromTarget( target )
                    stripped = refText.rstrip( ' ,;.' )
                    finalPunct = refText[len(stripped):]
                    leadingSpace = stripped[:len(stripped)-len(stripped.lstrip())]
                    stripped = stripped.lstrip()
                    if (match := LEADING_REFERENCE_WORDS_RE.match( stripped )): # Keep any first word (e.g., See) outside the reference element too
                        leadingSpace, stripped = leadingSpace + match.group(), stripped[match.end():]
                    if not stripped or '<' in stripped: osisRef = None
                    elif not osisRef:
                        with quietReferenceMessages(): osisRef = BRL.parseToOSIS( stripped, toOSISGlobals['verseRef'], defaultBBB=BBB ) # A reference without a book name is to this book
                    OSISnote.append( f'{leadingSpace}<reference osisRef="{osisRef}">{stripped}</reference>{finalPunct}' if osisRef else refText )

                openStack:list[tuple[str,str,bool,bool]] = [] # (USFMMarker, OSISCloseString, textIsReferences, isWrapper)
                def closeTo( stackLength:int ) -> None:
                    while len(openStack) > stackLength: OSISnote.append( openStack.pop()[1] )
                def addText( noteText:str ) -> None:
                    if openStack and openStack[-1][2]: addReferences( noteText )
                    else: OSISnote.append( noteText )

                for ix in range( 1, len(parts), 4 ):
                    plus, marker, star, noteText = parts[ix:ix+4]
                    if star: # A closing marker -- close it (and anything inside it) if it's open
                        for stackIndex in range( len(openStack)-1, -1, -1 ):
                            if openStack[stackIndex][0] == marker: closeTo( stackIndex ); break
                        if noteText: addText( noteText )
                        continue
                    if not plus: # Close the previous note content marker (but not any wrapper marker like \\fdc or \\xot)
                        for stackIndex in range( len(openStack)-1, -1, -1 ):
                            if openStack[stackIndex][3]: closeTo( stackIndex+1 ); break
                        else: closeTo( 0 )
                    if marker in ('fr','xo'):
                        openStack.append( (marker, '', False, False) )
                        if noteText: addAnchor( noteText, marker )
                    elif marker == 'xt':
                        openStack.append( (marker, '', True, False) )
                        if noteText: addReferences( noteText )
                    elif marker in OSIS_NOTE_ELEMENTS:
                        openString, closeString = OSIS_NOTE_ELEMENTS[marker]
                        OSISnote.append( openString )
                        openStack.append( (marker, closeString, False, False) )
                        OSISnote.append( noteText )
                    elif marker in OSIS_NOTE_WRAPPERS: # These can contain other note markers
                        OSISnote.append( OSIS_NOTE_WRAPPERS[marker] )
                        openStack.append( (marker, '</seg>', marker[0]=='x', True) )
                        if noteText: addText( noteText )
                    else: # Keep the text even though we don't know what to do with the marker
                        logging.critical( f"toOSIS: Unprocessed {marker!r} marker in {toOSISGlobals['verseRef']} {'xref' if noteType=='xr' else 'footnote'} {USFMnote!r}" )
                        OSISnote.append( noteText )
                closeTo( 0 )
                OSISnote.append( '</note>' )
                result = ''.join( OSISnote )
                if '\\' in result:
                    logging.error( f"toOSIS: Removed leftover backslashes from {toOSISGlobals['verseRef']} {'xref' if noteType=='xr' else 'footnote'} {USFMnote!r}" )
                    result = result.replace( '\\', '' )
                return result
            # end of createOSISXMLFile.processNote

            def processFigure( figureText:str, textBefore:str ) -> str:
                """
                Return the OSIS code for the figure
                    (or for a footnote with any caption, if we can't have a figure here).
                """
                figure = figureFinder.getFigure( figureText )
                openCount = sum( 1 if match.group(1)==' ' else -1 for match in OSIS_CHARACTER_FIELD_RE.finditer( textBefore ) )
                if not includeFigures or context not in OSIS_FIGURE_PARENTS or openCount > 0: # e.g., in a poetry line or in the words of Jesus
                    return processNote( escapeOSISText( figure.getUSFMNote( C, V ) ), 'fn' ) if figure.caption else ''
                def escapeValue( value:str ) -> str: return escapeOSISText( value.replace( '\\', '/' ) ).replace( '"', '&quot;' )
                attributes = ''.join( f' {name}="{escapeValue( value )}"' for name,value in (('src',figure.source),('alt',figure.description),('size',figure.size),('rights',figure.copyright)) if value )
                return f"<figure{attributes}>{f'<caption>{escapeValue( figure.caption )}</caption>' if figure.caption else ''}" \
                        f"{f'<reference>{escapeValue( figure.reference )}</reference>' if figure.reference else ''}</figure>"
            # end of createOSISXMLFile.processFigure

            # XML-escape the text before any markup is inserted,
            #   remembering how far each position moves so that the notes still go in the right places
            shiftAt = None
            if '&' in verse or '<' in verse or '>' in verse:
                if extras:
                    shiftAt, shift = [], 0 # shiftAt[ix] is the total expansion before original position ix
                    for char in verse:
                        shiftAt.append( shift )
                        if char == '&': shift += 4 # &amp;
                        elif char in '<>': shift += 3 # &lt; &gt;
                    shiftAt.append( shift ) # For a note right at the end of the text
                verse = escapeOSISText( verse )

            if extras:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n', chapterRef )
                if BibleObject.doExtraChecking: assert offset >= 0
                originalOffset = offset
                for extra in extras: # do any footnotes and cross-references
                    extraType, extraIndex, extraText, cleanExtraText = extra
                    adjIndex = extraIndex - offset
                    if shiftAt is not None:
                        adjIndex += shiftAt[min( max(extraIndex-originalOffset, 0), len(shiftAt)-1 )]
                    lenV = len( verse )
                    if adjIndex > lenV: # This can happen if we have verse/space/notes at end (and the space was deleted after the note was separated off)
                        logging.warning( f"toOSIS: Space before note at end of verse in {toOSISGlobals['verseRef']} has been lost" )
                        # No need to adjust adjIndex because the code below still works
                    elif adjIndex<0 or adjIndex>lenV: # The extras don't appear to fit correctly inside the verse
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toOSIS: Extras don't fit inside verse at {toOSISGlobals['verseRef']}: eI={extraIndex} o={offset} len={len(verse)} aI={adjIndex}" )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Verse={verse!r}" )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Extras={extras!r}" )
                    #assert 0 <= adjIndex <= len(verse)
                    adjText = checkOSISText( escapeOSISText(extraText), 'note' ) # do any general character formatting on the notes (but leave the note markers)
                    #if adjText!=extraText: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"processXRefsAndFootnotes: {extraType}@{extraIndex}-{offset}={adjIndex} {extraText!r} now {adjText!r}" )
                    if extraType in ('fn','en','xr'): # Endnotes are handled like footnotes
                        extra = processNote( adjText, extraType )
                    elif extraType == 'fig':
                        extra = processFigure( extraText, verse[:adjIndex] )
                    elif extraType == 'str':
                        extra = '' # temp
                    elif extraType == 'sem':
                        extra = '' # temp
                    elif extraType == 'vp':
                        extra = f"\\vp {extraText}\\vp*" # Will be handled later
                    elif extraType == 'ww': # The attributes of the word that finishes here, e.g., light|strong="G5457"
                        extra = ''
                        word, _bar, attributes = escapeOSISText( extraText ).partition( '|' )
                        if word and OSIS_WORD_ATTRIBUTE_RE.search( attributes ) and verse[:adjIndex].endswith( word ):
                            wordField = f'\\+w {word}|{attributes}\\+w*' # Will become a <w> element in checkOSISText
                            verse = verse[:adjIndex-len(word)] + wordField + verse[adjIndex:]
                            offset -= len( wordField ) - len( word )
                            continue
                    else:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"createOSISXMLFile.handleNotes: Unexpected {extraType=}" )
                        extra = f"--UNKNOWN {extraType} EXTRA--"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "was", verse )
                    verse = verse[:adjIndex] + str(extra) + verse[adjIndex:]
                    offset -= len( extra )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "now", verse )
            return verse
        # end of createOSISXMLFile.processXRefsAndFootnotes

        def writeVerseStart( writerObject, BBB:BookCode, chapterRef, verseNumberText ) -> None:
            """
            Processes and writes a verse milestone to the OSIS XML writerObject.
                <verse sID="Gen.1.31" osisID="Gen.1.31"/>
                Ne nakita te Manama ka langun ne innimu rin wey natelesan amana sikandin. Ne nasagkup e wey napawe, ne seeye ka igkeen-em ne aldew.
                <verse eID="Gen.1.31"/>

            Has to handle joined verses, e.g.,
                <verse sID="Esth.9.16" osisID="Esth.9.16 Esth.9.17"/>text<verse eID="Esth.9.16"/> (Crosswire)
                <verse sID="Esth.9.16-Esth.9.17" osisID="Esth.9.16 Esth.9.17" n="16-17"/>text<verse eID="Esth.9.16-Esth.9.17"/> (Snowfall)
            """
            nonlocal haveOpenVsID
            if haveOpenVsID != False: # Should have been closed by a ¬v end marker
                logging.warning( f"toOSIS: {toOSISGlobals['verseRef']} had no ¬v end marker before verse {verseNumberString}" )
                writerObject.writeLineOpenSelfclose( 'verse', ('eID',haveOpenVsID) )
            #verseNumberString = text.split()[0] # Get the first token which is the first number
            #offset = len(verseNumberString) + 1 # Add one for the following space
            ##while offset<len(text): # Remove any additional leading spaces (this can easily happen if verse initial xrefs are followed by an extra space)
            ##    if text[offset]==' ': offset += 1
            ##    else: break
            #verseText = text[offset:] # Get the rest of the string which is the verse text
            if '-' in verseNumberString:
                bits = verseNumberString.split('-')
                if len(bits)!=2 or not OSIS_VERSE_NUMBER_RE.fullmatch( bits[0] ) or not OSIS_VERSE_NUMBER_RE.fullmatch( bits[1] ): logging.critical( f"toOSIS: {BibleObject.abbreviation} doesn't handle verse number of form {chapterRef!r} yet for {verseNumberString}" )
                toOSISGlobals['verseRef']  = chapterRef + '.' + bits[0]
                verseRef2 = chapterRef + '.' + bits[1]
                sID    = toOSISGlobals['verseRef'] + '-' + verseRef2
                osisID = toOSISGlobals['verseRef'] + ' ' + verseRef2
            elif ',' in verseNumberString:
                bits = verseNumberString.split(',')
                if len(bits)<2 or not OSIS_VERSE_NUMBER_RE.fullmatch( bits[0] ) or not OSIS_VERSE_NUMBER_RE.fullmatch( bits[1] ): logging.critical( f"toOSIS: {BibleObject.abbreviation} doesn't handle verse number of form {chapterRef!r} yet for {verseNumberString}" )
                sID = toOSISGlobals['verseRef'] = chapterRef + '.' + bits[0]
                osisID = ''
                for bit in bits: # Separate the OSIS ids by spaces
                    osisID += ' ' if osisID else ''
                    osisID += chapterRef + '.' + bit
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Hey comma verses {sID!r} {osisID!r}" )
            elif OSIS_VERSE_NUMBER_RE.fullmatch( verseNumberString ):
                sID = osisID = toOSISGlobals['verseRef'] = chapterRef + '.' + verseNumberString
            else:
                logging.critical( f"toOSIS: {BibleObject.abbreviation} doesn't handle verse number of form {chapterRef!r} yet for {verseNumberString}" )
                tempID = toOSISGlobals['verseRef'] = chapterRef + '.' + verseNumberString # Try it anyway
                sID = osisID = tempID.replace('<','').replace('>','').replace('"','') # But remove anything that'll cause a big XML problem later
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"here SID={sID!r} osisID={osisID!r}" )
            writerObject.writeLineOpenSelfclose( 'verse', [('sID',sID), ('osisID',osisID)] ); haveOpenVsID = sID
            #adjText = processXRefsAndFootnotes( verseText, extras, offset )
            #writerObject.writeLineText( checkOSISText(adjText), noTextCheck=True )
            ##writerObject.writeLineOpenSelfclose( 'verse', ('eID',sID) )
        # end of createOSISXMLFile.writeVerseStart

        # The OSIS elements that we currently have open (inside the book <div>), as a stack of
        #   (BOSMarker, OSISTag, explicit, attribInfo) entries, where explicit means that the BOS internal lines
        #   will give us a matching ¬BOSMarker end marker to close it.
        # Implicit elements (e.g., <lg>, subsection <div>s, and paragraphs that BOS doesn't nest)
        #   have to be closed by us when we see something that can't go inside them.
        openStack:list[tuple[str,str,bool,tuple|list|None]] = []
        # Explicit elements that we had to close early (to make room for a <title>) before their ¬BOSMarker came,
        #   as (BOSMarker, OSISTag, attribInfo) entries, outermost first, so we can reopen them if more text comes
        suspendedElements:list[tuple[str,str,tuple|list|None]] = []

        def openElement( BOSMarker:str, OSISTag:str, attribInfo=None, explicit:bool|None=None ) -> None:
            """ Open an OSIS element and remember it on our stack. """
            if explicit is None: explicit = BOSMarker in closedMarkers
            writerObject.writeLineOpen( OSISTag, attribInfo )
            openStack.append( (BOSMarker, OSISTag, explicit, attribInfo) )
        # end of createOSISXMLFile.openElement

        def closeTop() -> None:
            """ Close the most recently opened OSIS element. """
            _BOSMarker, OSISTag, _explicit, _attribInfo = openStack.pop()
            writerObject.writeLineClose( OSISTag )
        # end of createOSISXMLFile.closeTop

        def closeImplicit( OSISTags:tuple[str,...] ) -> None:
            """ Close any implicit elements with the given OSIS tags from the top of our stack. """
            while openStack and not openStack[-1][2] and openStack[-1][1] in OSISTags:
                closeTop()
        # end of createOSISXMLFile.closeImplicit

        def closeImplicitDivs( rank:int, intro:bool=False ) -> None:
            """
            Close any implicit heading <div>s with the same or a lower (i.e., higher number) rank.

            These are only needed if the BOS nesting code didn't give the heading an end marker.
            """
            ranks = INTRO_HEADING_DIV_RANKS if intro else HEADING_DIV_RANKS
            while openStack and not openStack[-1][2] and openStack[-1][1] == 'div' \
            and ranks.get( openStack[-1][0], 0 ) >= rank:
                closeTop()
        # end of createOSISXMLFile.closeImplicitDivs

        def closeUpTo( BOSMarker:str ) -> None:
            """
            Handle a ¬BOSMarker end marker by closing the most recent element opened by BOSMarker,
                plus any (implicit) elements still open inside it.
            """
            for ix,(suspendedMarker,_tag,_attribInfo) in enumerate( suspendedElements ):
                if suspendedMarker == BOSMarker: # Already closed (for a <title>) so just forget it (and anything inside it)
                    del suspendedElements[ix:]
                    return
            for ix in range( len(openStack)-1, -1, -1 ):
                if openStack[ix][0] == BOSMarker: break
            else:
                logging.warning( f"toOSIS: {toOSISGlobals['verseRef']} ignored unmatched ¬{BOSMarker} end marker" )
                return
            while len(openStack) > ix + 1:
                if openStack[-1][2]:
                    logging.error( f"toOSIS: {toOSISGlobals['verseRef']} had to close unfinished {openStack[-1][0]!r} before ¬{BOSMarker}" )
                closeTop()
            closeTop()
        # end of createOSISXMLFile.closeUpTo

        def canOpenDiv( marker:str ) -> bool:
            """ OSIS <div>s can only go inside other <div>s (including the book <div>). """
            if not openStack or openStack[-1][1] == 'div': return True
            logging.error( f"toOSIS: {toOSISGlobals['verseRef']} can't open a <div> for {marker!r} inside <{openStack[-1][1]}> (from {openStack[-1][0]!r})" )
            return False
        # end of createOSISXMLFile.canOpenDiv

        def makeRoomForTitle() -> None:
            """
            OSIS doesn't allow a <title> inside <l>, <lg>, or <list>
                (e.g., the BOS nesting leaves a poetry line open around the acrostic \\d headings in Psalm 119),
                so close those now, but remember them so they can be reopened if more text follows.
            """
            while openStack and openStack[-1][1] in ('l','lg','list'):
                BOSMarker, OSISTag, explicit, attribInfo = openStack[-1]
                if explicit: suspendedElements.insert( 0, (BOSMarker, OSISTag, attribInfo) )
                closeTop()
        # end of createOSISXMLFile.makeRoomForTitle

        def writeText( text:str, extras:InternalBibleExtraList, offset:int|None=None ) -> None:
            """ Write (possibly formatted) text with any footnotes and cross-references. """
            if suspendedElements: # Reopen anything that we had to close for a <title>
                for BOSMarker, OSISTag, attribInfo in suspendedElements:
                    if OSISTag == 'l' and (not openStack or openStack[-1][1] != 'lg'):
                        openElement( 'lg', 'lg', explicit=False )
                    openElement( BOSMarker, OSISTag, attribInfo, explicit=True )
                suspendedElements.clear()
            if openStack and openStack[-1][1] == 'lg': closeTop() # <lg> can't directly contain text
            context = openStack[-1][1] if openStack else 'div'
            adjText = processXRefsAndFootnotes( text, extras, offset or 0, context )
            writerObject.writeLineText( checkOSISText( adjText, context ), noTextCheck=True )
        # end of createOSISXMLFile.writeText


        # Main code for createOSISXMLFile.writeOSISBook
        bookRef = bos_books_codes_py.bos_to_osis_book_code( BBB ) # OSIS book name
        if not bookRef:
            logging.error( f"toOSIS: Can't write {BBB} OSIS book because no OSIS code available" )
            unhandledBooks.append( BBB )
            return
        chapterRef = bookRef + '.0' # Not used by OSIS
        toOSISGlobals['verseRef'] = chapterRef + '.0' # Not used by OSIS
        writerObject.writeLineOpen( 'div', [('type',"book"), ('osisID',bookRef)] )
        # The BOS markers that get explicit ¬ end markers (as determined by the nesting code at load time)
        closedMarkers = { m[1:] for m in (entry.getMarker() for entry in bkData._processedLines) if m[0]=='¬' }
        needChapterEID = haveOpenVsID = False
        gotVP = None
        C, V = '-1', '-1' # So first/id line starts at -1:0
        currentChapterNumberString, verseNumberString = '-1', '0' # Updated at each c and v line (but notes can occur in the introduction)
        # Blank lines and headings inside a verse can give extra end markers for the same verse, so find the real ends
        verseEndIndexes = getVerseEndIndexes( bkData._processedLines )
        for lineIndex,processedBibleEntry in enumerate( bkData._processedLines ): # Process internal Bible data lines
            marker, text, extras = processedBibleEntry.getMarker(), processedBibleEntry.getAdjustedText(), processedBibleEntry.getExtras()
            text, extras = removeMilestonesAndAttributes( text, extras, keepReferences=True, keepCustomMarkers=True )
            if marker != 'tr' and openStack and openStack[-1][1] == 'table': closeTop() # USFM tables don't have end markers
            if marker in USFM_PRECHAPTER_MARKERS:
                if BibleObject.doExtraChecking:
                    assert C=='-1' or marker=='rem' or marker.startswith('mte')
                if V.isdigit(): V = str( int(V) + 1 ) # Not after a verse range like 12-13 (e.g., an \iex there)
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'BibleWriter.toOSIS: {BBB} {C}:{V} {marker}={repr(text)}{" + extras" if extras else ""}' )

            if marker[0] == '¬': # A BOS end marker
                baseMarker = marker[1:]
                if baseMarker == 'v':
                    if haveOpenVsID != False and lineIndex in verseEndIndexes:
                        writerObject.writeLineOpenSelfclose( 'verse', ('eID',haveOpenVsID) )
                        haveOpenVsID = False
                elif baseMarker == 'c':
                    if needChapterEID:
                        writerObject.writeLineOpenSelfclose( 'chapter', ('eID',chapterRef) ) # This is an end milestone marker
                        needChapterEID = False
                elif baseMarker not in ('headers','chapters','nb'): # We don't output anything for those ones
                    closeUpTo( baseMarker )
                continue

            if marker not in OSIS_INLINE_MARKERS:
                if suspendedElements and marker not in OSIS_TITLE_MARKERS:
                    logging.warning( f"toOSIS: {toOSISGlobals['verseRef']} never got end markers for {[e[0] for e in suspendedElements]} before {marker!r}" )
                    suspendedElements.clear()
                closeImplicit( ('l','p') ) # Close any paragraphs that don't have BOS end markers
                if openStack and openStack[-1][0] == 'ili-list' and marker not in ('ili1','ili2',):
                    closeTop()
                if openStack and openStack[-1][0] == 'li-list' and marker not in ('list','lh','lf') and marker[:2] != 'li':
                    closeTop()
                if marker not in OSIS_POETRY_MARKERS: closeImplicit( ('lg',) )

            if marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('ie',):
                ignoredMarkers.add( marker )
            elif marker in ('headers','chapters','v='): pass # BOS nesting and pre-heading markers not needed here
            elif marker in ('mt1','mt2','mt3','mt4', 'mte1','mte2',):
                makeRoomForTitle()
                if (adjustedText := processXRefsAndFootnotes( text, extras )): # It might only have a picture
                    writerObject.writeLineOpenClose( 'title', checkOSISText( adjustedText, 'title' ), [('type','main'),('level',marker[-1]),('canonical',"false")], noTextCheck=bool(extras) )
            elif marker == 'intro':
                openElement( marker, 'div', [('type',"introduction"),('canonical',"false")] )
            elif marker in ('is1','is2'): # These have BOS end markers
                closeImplicitDivs( 1 if marker=='is1' else 2, intro=True )
                if canOpenDiv( marker ): openElement( marker, 'div', ('type', "section" if marker=='is1' else "subSection") )
                if text: writerObject.writeLineOpenClose( 'title', checkOSISText( processXRefsAndFootnotes( text, extras ), 'title' ) ) # Introduction section heading
            elif marker in ('imt1','imt2','imt3','imt4', 'imte1','imte2', ):
                makeRoomForTitle()
                if text: writerObject.writeLineOpenClose( 'title', checkOSISText( processXRefsAndFootnotes( text, extras ), 'title' ), ('level',marker[-1]) ) # Introduction heading
                else: logging.error( f"toOSIS: {toOSISGlobals['verseRef']} Have a blank {marker} field—ignoring it" )
            elif marker in OSIS_INTRO_PARAGRAPH_MARKERS: # These don't have BOS end markers
                attribInfo = [('type',f'x-{marker}'),('canonical',"false")] if marker=='iex' else None if marker=='ip' else ('type',f'x-{marker}')
                if openStack and openStack[-1][1] in ('p','l','item'): # We can't have a paragraph inside these, e.g., an \\iex in the middle of a chapter
                    if text or extras:
                        adjustedText = processXRefsAndFootnotes( text, extras, context='seg' )
                        writerObject.writeLineText( f'<lb/><seg type="x-{marker}">{checkOSISText( adjustedText, "seg" )}</seg><lb/>', noTextCheck=True )
                else:
                    adjustedText = processXRefsAndFootnotes( text, extras )
                    writerObject.writeLineOpenClose( 'p', checkOSISText(adjustedText), attribInfo, noTextCheck=True )
            elif marker == 'iot':
                if canOpenDiv( marker ): openElement( marker, 'div', ('type',"outline") )
                if text: writerObject.writeLineOpenClose( 'title', checkOSISText( processXRefsAndFootnotes( text, extras ), 'title' ) )
                openElement( 'iot-list', 'list', explicit=False ) # Closed by ¬iot
            elif marker in ('io1','io2','io3','io4',):
                if text: writerObject.writeLineOpenClose( 'item', checkOSISText( processXRefsAndFootnotes( text, extras, context='item' ), 'item' ), noTextCheck='\\' in text )
            elif marker in ('ilist','list'):
                openElement( marker, 'list' )
            elif marker in ('ili1','ili2',): # These don't have BOS end markers
                if not openStack or openStack[-1][1] != 'list': # The BOS nesting didn't put this one inside an 'ilist'
                    openElement( 'ili-list', 'list', explicit=False )
                adjustedText = processXRefsAndFootnotes( text, extras, 0, 'item' )
                writerObject.writeLineOpenClose( 'item', checkOSISText( adjustedText, 'item' ), ('type','x-indent-'+marker[-1]), noTextCheck=True )
            elif marker in ('li1','li2','li3','li4', 'lim1','lim2','lim3','lim4', 'lf',):
                if not openStack or openStack[-1][1] != 'list': # The BOS nesting didn't put this one inside a 'list', e.g., an li1 after an li2
                    openElement( 'li-list', 'list', explicit=False )
                openElement( marker, 'item', ('type', 'x-indent-'+marker[-1] if marker.startswith('li') else f'x-lim-indent-{marker[-1]}' if marker.startswith('lim') else f'x-{marker}') )
                if text or extras: writeText( text, extras, 0 )
            elif marker == 'lh': # List header
                endIndex = lineIndex + 1
                while endIndex < len(bkData._processedLines) and bkData._processedLines[endIndex].getMarker() == 'v~': endIndex += 1
                if endIndex < len(bkData._processedLines) and bkData._processedLines[endIndex].getMarker() == '¬lh' and openStack and openStack[-1][1] == 'list':
                    openElement( marker, 'head' )
                else: # <head> can't have verse markers (or another list) inside it
                    if not openStack or openStack[-1][1] != 'list': openElement( 'li-list', 'list', explicit=False )
                    openElement( marker, 'item', ('type','x-head') )
                if text or extras: writeText( text, extras, 0 )

            elif marker=='c':
                if haveOpenVsID != False: # Should have had a ¬v end marker
                    logging.warning( f"toOSIS: {toOSISGlobals['verseRef']} had no ¬v end marker before chapter {text}" )
                    writerObject.writeLineOpenSelfclose( 'verse', ('eID',haveOpenVsID) )
                    haveOpenVsID = False
                if needChapterEID: # Should have had a ¬c end marker
                    logging.warning( f"toOSIS: {chapterRef} had no ¬c end marker before chapter {text}" )
                    writerObject.writeLineOpenSelfclose( 'chapter', ('eID',chapterRef) ) # This is an end milestone marker
                C, V = text, '0'
                currentChapterNumberString, verseNumberString = text, '0'
                if not currentChapterNumberString.isdigit(): logging.critical( f"toOSIS: Can't handle non-digit {text!r} chapter number yet" )
                chapterRef = bookRef + '.' + checkOSISText(currentChapterNumberString)
                chapterAttributes = [('sID',chapterRef), ('osisID',chapterRef)]
                if (publishedNumber := getPublishedChapterNumber( bkData._processedLines, lineIndex )):
                    chapterAttributes.append( ('n',MLWriter.escape_characters( publishedNumber ).replace( '"', '&quot;' )) )
                writerObject.writeLineOpenSelfclose( 'chapter', chapterAttributes ) # This is a milestone marker
                needChapterEID = True
            elif marker=='c~':
                writeText( text, extras, 0 )
            elif marker in ('c#','cp'): # Chapter number for printing (which was written with the chapter if it's a published number)
                ignoredMarkers.add( marker ) # Just ignore it completely
            elif marker == 'vp#': # This precedes a v field and has the verse number to be printed
                gotVP = text # Just remember it for now
            elif marker=='v':
                if gotVP: # this is the verse number to be published
                    text = gotVP
                    gotVP = None
                verseNumberString = text
                V = text
                writeVerseStart( writerObject, BBB, chapterRef, verseNumberString )
            elif marker in ('v~','XXXp~',):
                writeText( text, extras, 0 )
                if haveOpenVsID != False and lineIndex in verseEndIndexes: # This text came after a heading in the middle of the verse
                    writerObject.writeLineOpenSelfclose( 'verse', ('eID',haveOpenVsID) )
                    haveOpenVsID = False

            elif marker in HEADING_DIV_RANKS: # ms1..ms3, s1..s4
                rank = HEADING_DIV_RANKS[marker]
                closeImplicitDivs( rank )
                if canOpenDiv( marker ):
                    openElement( marker, 'div', ('type', "majorSection" if marker[0]=='m' else "section" if marker=='s1' else "subSection") )
                flag = '\\' in text or extras # Set this flag if the text already contains XML formatting
                adjustedText = processXRefsAndFootnotes( text, extras )
                if adjustedText:
                    writerObject.writeLineOpenClose( 'title', checkOSISText( adjustedText, 'title' ), noTextCheck=flag ) # Section heading
                elif marker[0] == 'm': logging.info( f"toOSIS: {toOSISGlobals['verseRef']} Blank {marker} section heading encountered" )
            elif marker=='mr':
                makeRoomForTitle()
                if openStack and openStack[-1][0] not in ('ms1','ms2','ms3'): logging.error( f"toOSIS: Didn't expect major reference 'mr' marker after {toOSISGlobals['verseRef']}" )
                if text: writerObject.writeLineOpenClose( 'title', checkOSISText( processXRefsAndFootnotes( text, extras ), 'title' ), ('type',"scope") )
            elif marker == 'd':
                flag = '\\' in text or extras # Set this flag if the text already contains XML formatting
                makeRoomForTitle()
                adjustedText = processXRefsAndFootnotes( text, extras )
                if adjustedText:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, repr(adjustedText) )
                    writerObject.writeLineOpenClose( 'title', checkOSISText( adjustedText, 'title' ), [('canonical','true'),('type','psalm')], noTextCheck=flag )
            elif marker=='r':
                makeRoomForTitle()
                if openStack and openStack[-1][1] != 'div': logging.info( f"toOSIS: Didn't expect reference 'r' marker after {toOSISGlobals['verseRef']}" )
                if text: writerObject.writeLineOpenClose( 'title', checkOSISText( processXRefsAndFootnotes( text, extras ), 'title' ), ('type',"parallel") ) # Section cross-reference
            elif marker=='sr':
                makeRoomForTitle()
                if openStack and openStack[-1][1] != 'div': logging.info( f"toOSIS: Didn't expect reference 'sr' marker after {toOSISGlobals['verseRef']}" )
                if text:
                    writerObject.writeLineOpen( 'title', ('type','scope') )
                    writerObject.writeLineOpenClose( 'reference', checkOSISText( processXRefsAndFootnotes( text, extras, context='reference' ), 'reference' ) )
                    writerObject.writeLineClose( 'title' )
            elif marker == 'sp':
                if text: writerObject.writeLineOpenClose( 'speaker', checkOSISText( processXRefsAndFootnotes( text, extras, context='speaker' ), 'speaker' ) )
            elif marker == 'qa': # Acrostic heading
                makeRoomForTitle()
                if text: writerObject.writeLineOpenClose( 'title', checkOSISText( processXRefsAndFootnotes( text, extras ), 'title' ), ('type',"acrostic") )
            elif marker in OSIS_PARAGRAPH_MARKERS:
                openElement( marker, 'p', None if marker=='p' else ('type',f'x-{marker}') )
                if text or extras: writeText( text, extras )
            elif marker in OSIS_POETRY_MARKERS:
                if not openStack or openStack[-1][1] != 'lg':
                    openElement( 'lg', 'lg', explicit=False ) # We close this ourselves
                attribInfo = []
                if marker[-1].isdigit(): attribInfo.append( ('level',marker[-1]) )
                if marker[:2] in ('qr','qc','qd','qm'): attribInfo.append( ('type',f'x-{marker[:2]}') )
                openElement( marker, 'l', attribInfo or None )
                if text or extras: writeText( text, extras )
            elif marker == 'tr': # Table row, e.g., \\th1 Day \\th2 Tribe \\thr3 Number
                if not openStack or openStack[-1][1] != 'table':
                    openElement( marker, 'table', explicit=False )
                writerObject.writeLineOpen( 'row' )
                cells = USFM_TABLE_CELL_RE.split( processXRefsAndFootnotes( text, extras ) ) # [before, cellType, align, cellText, …]
                if cells[0].strip(): logging.error( f"toOSIS: {toOSISGlobals['verseRef']} has text {cells[0]!r} before the first table cell" )
                for ix in range( 1, len(cells), 3 ):
                    cellType, align, cellText = cells[ix:ix+3]
                    attribInfo = ([('role','label')] if cellType=='th' else []) + ([('align','right' if align=='r' else 'center')] if align else [])
                    writerObject.writeLineOpenClose( 'cell', checkOSISText( cellText.strip(), 'cell' ), attribInfo or None, noTextCheck=True )
                writerObject.writeLineClose( 'row' )
            elif marker == 'cl': # Chapter label (a cl before the first chapter is cl¤ which is ignored)
                makeRoomForTitle()
                if text: writerObject.writeLineOpenClose( 'title', checkOSISText( processXRefsAndFootnotes( text, extras ), 'title' ), ('type','chapter') )
            elif marker == 'cd': # Chapter description
                writerObject.writeLineOpenClose( 'p', checkOSISText( processXRefsAndFootnotes( text, extras ) ), [('type','x-cd'),('canonical','false')], noTextCheck=True )
            elif marker in ('pb','sd','sd1','sd2','sd3','sd4'): # Page break and semantic divisions (vertical space)
                writerObject.writeLineOpenSelfclose( 'milestone', ('type', 'pb' if marker=='pb' else f'x-{marker}') )
            elif marker in ('b','ib'): # Blank line (any <lg> has already been closed above, so the next poetry starts a new one)
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'b', BBB, C, V )
                if BibleObject.doExtraChecking: assert not text and not extras
                # Doesn't seem that OSIS has a way to encode this presentation element
                writerObject.writeNewLine() # We'll do this for now
            elif marker=='nb': # No-break (the BOS nesting keeps the paragraph open across the chapter break)
                if BibleObject.doExtraChecking: assert not text and not extras
                ignoredMarkers.add( marker )
            else: # An unknown (or custom) marker -- keep any text as a generic paragraph (or a segment if we're already in one)
                if text or extras:
                    logging.warning( f"toOSIS: {BibleObject.abbreviation} wrote unhandled {marker} field in {BBB} {C}:{V} as a generic paragraph: {text!r}" )
                    OSISTag = 'seg' if openStack and openStack[-1][1] in ('p','l','item','head','q') else 'p'
                    writerObject.writeLineOpenClose( OSISTag, checkOSISText( processXRefsAndFootnotes( text, extras, context=OSISTag ), OSISTag ), ('type',f'x-{marker}'), noTextCheck=True )
                unhandledMarkers.add( marker )
                continue
            if extras and marker not in OSIS_EXTRAS_HANDLED_MARKERS:
                logging.critical( f"toOSIS: Programming note: Didn't handle {extras!r} extras: {marker}" )

        # At the end of everything (the BOS end markers should normally have closed everything already)
        if haveOpenVsID != False:
            logging.warning( f"toOSIS: {toOSISGlobals['verseRef']} had no ¬v end marker at end of {BBB}" )
            writerObject.writeLineOpenSelfclose( 'verse', ('eID',haveOpenVsID) )
        if needChapterEID:
            logging.warning( f"toOSIS: {chapterRef} had no ¬c end marker at end of {BBB}" )
            writerObject.writeLineOpenSelfclose( 'chapter', ('eID',chapterRef) ) # This is an end milestone marker
        while openStack:
            if openStack[-1][2]: logging.error( f"toOSIS: {openStack[-1][0]!r} was still open at end of {BBB}" )
            closeTop()
        writerObject.writeLineClose( 'div' ) # Close book division
        writerObject.writeNewLine()
    # end of createOSISXMLFile.writeOSISBook


    # Start of main toOSIS code
    if 'osisFiles' not in controlDict or controlDict['osisFiles']=='byBook': # Write an individual XML file for each book
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting individually to OSIS XML format…" )
        validationResults = ( 0, '', '', ) # xmllint result code, program output, error output
        for BBB,bookData in BibleObject.books.items(): # Process each Bible book
            try: fn = controlDict['osisOutputFilename'].replace( '_Bible', f"_Book-{BBB}" )
            except KeyError: fn = f'Book-{BBB}.osis'
            xw = MLWriter( BibleOrgSysGlobals.makeSafeFilename( fn ), outputFolderpath )
            xw.setHumanReadable( 'All' ) # Can be set to 'All', 'Header', or 'None' — one output file went from None/Header=4.7MB to All=5.7MB
            xw.start()
            xw.writeLineOpen( 'osis', [('xmlns',OSISNameSpace), ('xmlns:xsi',"http://www.w3.org/2001/XMLSchema-instance"), ('xsi:schemaLocation',OSISNameSpace+' '+OSISSchemaLocation)] )
            try: oIDw = makeOSISWorkName( controlDict['osisIDWork'] )
            except KeyError: oIDw = 'Bible'
            xw.writeLineOpen( 'osisText', [('osisRefWork','Bible' ), ('xml:lang',xlg), ('osisIDWork',oIDw)] )
            xw.setSectionName( 'Header' )
            writeHeader( xw )
            xw.setSectionName( 'Main' )
            writeOSISBook( xw, BBB, bookData )
            xw.writeLineClose( 'osisText' )
            xw.writeLineClose( 'osis' )
            xw.close()
            if validationSchema:
                bookResults = xw.validate( validationSchema ) # Returns a 3-tuple: intCode, logString, errorLogString
                if bookResults[0] > validationResults[0]: validationResults = ( bookResults[0], validationResults[1], validationResults[2], )
                if bookResults[1]: validationResults = ( validationResults[0], validationResults[1] + bookResults[1], validationResults[2], )
                if bookResults[2]: validationResults = ( validationResults[0], validationResults[1], validationResults[2] + bookResults[2], )
        if validationSchema:
            if validationResults[0] > 0:
                with open( os.path.join( outputFolderpath, 'ValidationErrors.txt' ), 'wt', encoding='utf-8' ) as veFile:
                    if validationResults[1]: veFile.write( validationResults[1] + '\n\n\n' ) # Normally empty
                    if validationResults[2]: veFile.write( validationResults[2] )
    elif controlDict['osisFiles']=='byBible': # write all the books into a single file
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to OSIS XML format…" )
        filename = BibleOrgSysGlobals.makeSafeFilename( controlDict['osisOutputFilename'] )
        xw = MLWriter( filename, outputFolderpath )
        xw.setHumanReadable( 'All' ) # Can be set to 'All', 'Header', or 'None' — one output file went from None/Header=4.7MB to All=5.7MB
        xw.start()
        xw.writeLineOpen( 'osis', [('xmlns',OSISNameSpace), ('xmlns:xsi',"http://www.w3.org/2001/XMLSchema-instance"), ('xsi:schemaLocation',OSISNameSpace+' '+OSISSchemaLocation)] )
        xw.writeLineOpen( 'osisText', [('osisRefWork',"Bible" ), ('xml:lang',xlg), ('osisIDWork',makeOSISWorkName( controlDict.get( 'osisIDWork', 'Bible' ) ))] )
        xw.setSectionName( 'Header' )
        writeHeader( xw )
        xw.setSectionName( 'Main' )
        for BBB,bookData in BibleObject.books.items(): # Process each Bible book
            writeOSISBook( xw, BBB, bookData )
        xw.writeLineClose( 'osisText' )
        xw.writeLineClose( 'osis' )
        xw.close()
        if controlDict.get( 'osisZipFile', 'Yes' ) != 'No': # Now create a zipped version
            filepath = os.path.join( outputFolderpath, filename )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} OSIS file…" )
            zf = zipfile.ZipFile( filepath+'.zip', 'w', compression=zipfile.ZIP_DEFLATED )
            zf.write( filepath, filename )
            zf.close()
        if validationSchema: validationResults = xw.validate( validationSchema ) # Returns a 3-tuple: intCode, logString, errorLogString
    else:
        logging.critical( f"Unrecognized toOSIS control \"osisFiles\" = {controlDict['osisFiles']!r}" )

    if ignoredMarkers:
        logging.info( f"toOSISXML: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"ERROR: Ignored toOSISXML markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logging.error( f"toOSISXML: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"ERROR: Unhandled toOSISXML markers were {unhandledMarkers}" )
    if unhandledBooks:
        logging.warning( f"toOSISXML: Unhandled books were {unhandledBooks}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toOSISXML books were {unhandledBooks}" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "Need to find and look at an example where a new chapter isn't a new <p> to see how chapter eIDs should be handled there" )
    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toOSISXML finished successfully." )
    if validationSchema: return validationResults
    return True
# end of createOSISXMLFile


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        for standardTestFolder in (
                        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest1/' ),
                        ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nStandard testfolder is: {standardTestFolder}" )
            result1 = OSISXMLBibleFileCheck( standardTestFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "OSIS TestA1", result1 )
            result2 = OSISXMLBibleFileCheck( standardTestFolder, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "OSIS TestA2", result2 )
            result3 = OSISXMLBibleFileCheck( standardTestFolder, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "OSIS TestA3", result3 )


    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # Test OSISXMLBible object
        testFilepaths = (
            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest1/' ), # Matigsalug test sample
            )
        justOne = ( testFilepaths[0], )

        # Demonstrate the OSIS Bible class
        #for j, testFilepath in enumerate( justOne ): # Choose testFilepaths or justOne
        for j, testFilepath in enumerate( testFilepaths, start=1 ): # Choose testFilepaths or justOne
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nB/ OSIS {j}/ Demonstrating the OSIS Bible class…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test filepath is {testFilepath!r}" )
            oB = OSISXMLBible( testFilepath ) # Load and process the XML
            oB.load()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, oB ) # Just print a summary

            if 1: # Test verse lookup
                from BibleOrgSys.Reference import VerseReferences
                for referenceTuple in (
                                    ('OT','GEN','1','1'), ('OT','GEN','1','3'),
                                    ('OT','RUT','1','1'), ('OT','RUT','3','3'),
                                    ('OT','SA1','1','1'),
                                    ('OT','PSA','3','0'), ('OT','PSA','3','1'),
                                    ('OT','DAN','1','21'),
                                    ('NT','MAT','3','5'), ('NT','JAM','1','6'),
                                    ('NT','JDE','1','4'), ('NT','REV','22','21'),
                                    ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1'),
                                    ):
                    (t, b, c, v) = referenceTuple
                    if t=='OT' and len(oB)==27: continue # Don't bother with OT references if it's only a NT
                    if t=='NT' and len(oB)==39: continue # Don't bother with NT references if it's only a OT
                    if t=='DC' and len(oB)<=66: continue # Don't bother with DC references if it's too small
                    if BibleOrgSysGlobals.verbosityLevel > 0:
                        try:
                            svk = VerseReferences.SimpleVerseKey( b, c, v )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, oB.getVerseDataList( svk ) )
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "OSISXMLBible.demo:", svk, oB.getVerseText( svk ) )
                        except KeyError:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"OSISXMLBible.demo: {b} {c}:{v} can't be found!" )

            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag:
                oB.check()
            if BibleOrgSysGlobals.commandLineArguments.export:
                #oB.toODF(); assert False, "We want to stop here"
                oB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
            break
# end of OSISXMLBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        for standardTestFolder in (
                        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest1/' ),
                        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest2/' ),
                        BibleOrgSysGlobals.BOS_DATAFILES_FOLDERPATH.joinpath( 'wlc/' ),
                        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest3/' ),
                        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/' ),
                        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/' ),
                        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMErrorProject/' ),
                        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX7Test/' ),
                        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX8Test1/' ),
                        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PTX8Test2/' ),
                        Path( '/mnt/HDs/Matigsalug/Bible/MBTV/' ),
                        BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Export/' ),
                        BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM2_Reexport/' ),
                        BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM3_Export/' ),
                        BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USFM3_Reexport/' ),
                        'MadeUpFolder/',
                        ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nStandard testfolder is: {standardTestFolder}" )
            result1 = OSISXMLBibleFileCheck( standardTestFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "OSIS TestA1", result1 )
            result2 = OSISXMLBibleFileCheck( standardTestFolder, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "OSIS TestA2", result2 )
            result3 = OSISXMLBibleFileCheck( standardTestFolder, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "OSIS TestA3", result3 )


    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # Test OSISXMLBible object
        testFilepaths = (
            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest1/' ), # Matigsalug test sample
            BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'OSISTest2/' ), # Full KJV from Crosswire
            BiblesFolderpath.joinpath( 'Original languages/SBLGNT/sblgnt.osis/SBLGNT.osis.xml' ),
            BibleOrgSysGlobals.BOS_DATAFILES_FOLDERPATH.joinpath( 'wlc/', 'Ruth.xml' ), # Hebrew Ruth
            BibleOrgSysGlobals.BOS_DATAFILES_FOLDERPATH.joinpath( 'wlc/', 'Dan.xml' ), # Hebrew Daniel
            BibleOrgSysGlobals.BOS_DATAFILES_FOLDERPATH.joinpath( 'wlc/' ), # Hebrew Bible
            BibleOrgSysGlobals.BOS_DATAFILES_FOLDERPATH.joinpath( 'wlc/', '1Sam.xml' ), # Hebrew 1 Samuel
            BiblesFolderpath.joinpath( 'Formats/OSIS/Crosswire USFM-to-OSIS (Perl)/Matigsalug.osis.xml' ), # Entire Bible in one file 4.4MB
            '../../MatigsalugOSIS/OSIS-Output/MBTGEN.xml',
            '../../MatigsalugOSIS/OSIS-Output/MBTRUT.xml', # Single books
            '../../MatigsalugOSIS/OSIS-Output/MBTJAS.xml', # Single books
               '../../MatigsalugOSIS/OSIS-Output/MBTMRK.xml', '../../MatigsalugOSIS/OSIS-Output/MBTJAS.xml', # Single books
               '../../MatigsalugOSIS/OSIS-Output/MBT2PE.xml', # Single book
            '../../MatigsalugOSIS/OSIS-Output', # Entire folder of single books
            )
        justOne = ( testFilepaths[0], )

        # Demonstrate the OSIS Bible class
        #for j, testFilepath in enumerate( justOne ): # Choose testFilepaths or justOne
        for j, testFilepath in enumerate( testFilepaths, start=1 ): # Choose testFilepaths or justOne
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nB/ OSIS {j}/ Demonstrating the OSIS Bible class…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test filepath is {testFilepath!r}" )
            oB = OSISXMLBible( testFilepath ) # Load and process the XML
            oB.load()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, oB ) # Just print a summary

            if 1: # Test verse lookup
                from BibleOrgSys.Reference import VerseReferences
                for referenceTuple in (
                                    ('OT','GEN','1','1'), ('OT','GEN','1','3'),
                                    ('OT','RUT','1','1'), ('OT','RUT','3','3'),
                                    ('OT','SA1','1','1'),
                                    ('OT','PSA','3','0'), ('OT','PSA','3','1'),
                                    ('OT','DAN','1','21'),
                                    ('NT','MAT','3','5'), ('NT','JAM','1','6'),
                                    ('NT','JDE','1','4'), ('NT','REV','22','21'),
                                    ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1'),
                                    ):
                    (t, b, c, v) = referenceTuple
                    if t=='OT' and len(oB)==27: continue # Don't bother with OT references if it's only a NT
                    if t=='NT' and len(oB)==39: continue # Don't bother with NT references if it's only a OT
                    if t=='DC' and len(oB)<=66: continue # Don't bother with DC references if it's too small
                    if BibleOrgSysGlobals.verbosityLevel > 0:
                        try:
                            svk = VerseReferences.SimpleVerseKey( b, c, v )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, oB.getVerseDataList( svk ) )
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "OSISXMLBible.demo:", svk, oB.getVerseText( svk ) )
                        except KeyError:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"OSISXMLBible.demo: {b} {c}:{v} can't be found!" )

            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag:
                oB.check()
            if BibleOrgSysGlobals.commandLineArguments.export:
                #oB.toODF(); assert False, "We want to stop here"
                oB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
# end of OSISXMLBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of OSISXMLBible.py
