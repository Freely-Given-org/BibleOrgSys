#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# RoundtripXMLBible.py
#
# Module handling BibleMultiConverter RoundtripXML Bibles
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading BibleMultiConverter RoundtripXML Bibles.

RoundtripXML is the lossless interchange XML format used by BibleMultiConverter
(https://github.com/schierlm/BibleMultiConverter), namespace
urn:BibleMultiConverter.RoundtripXML.

Example structure:

    <?xml version="1.0" encoding="UTF-8" standalone="no"?>
    <bible name="..." xmlns="urn:BibleMultiConverter.RoundtripXML">
      <book abbr="Gen" id="Gen" shortName="Genesis" longName="Genesis">
        <chapter>
          <prolog>...</prolog>
          <verse number="1">In the beginning...</verse>
        </chapter>
      </book>
    </bible>

This module handles the structural elements (books/chapters/prologs/verses) and
extracts plain text from formatted verse content. Export writes a valid
RoundtripXML file with plain text verse content.
"""

LAST_MODIFIED_DATE = '2026-12-29' # by Claude for RJH
SHORT_PROGRAM_NAME = "RoundtripXMLBible"
PROGRAM_NAME = "Roundtrip XML Bible format handler"
PROGRAM_VERSION = '0.02'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


import logging
import os
import re
from pathlib import Path
from xml.etree.ElementTree import ElementTree, Element, SubElement, tostring

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Formats.BebliaXMLBible import getPlainVerses
from BibleOrgSys.Internals.NotKept import countNotKept
import bos_books_codes_py


FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA',) # Must be UPPERCASE
EXTENSION_TO_IGNORE = ( 'ASC', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'BBLX', 'BC', 'CCT', 'CSS', 'DOC', 'DTS', 'HTM','HTML',
                    'JAR', 'LDS', 'LOG', 'MYBIBLE', 'NT','NTX', 'ODT', 'ONT','ONTX', 'OSIS', 'OT','OTX', 'PDB',
                    'SAV', 'SAVE', 'STY', 'SSF', 'TXT', 'USFM', 'USFX', 'USX', 'VRS', 'YET', 'ZIP', ) # Must be UPPERCASE and NOT begin with a dot

ROUNDTRIP_NS = 'urn:BibleMultiConverter.RoundtripXML'
NS = {'r': ROUNDTRIP_NS}


def _localTag( tag:str ) -> str:
    """Return the local (namespace-stripped) tag name."""
    if tag is None: return ''
    return tag.split('}', 1)[-1] if '}' in tag else tag


FORMATTING_MARKERS = { 'bold':'bd', 'italic':'it', 'superscript':'sup', 'divineName':'nd', 'wordsOfJesus':'wj', 'addition':'add' }

def _getUSFM( el, headlines:list[str], inNote:bool=False ) -> str:
    """
    Get the text content of an element (including nested formatting) as USFM.

    Any headlines are appended to the given list rather than being included in the text.
    """
    if el is None: return ''
    parts = [el.text or '']
    for child in el:
        tag = _localTag( child.tag )
        if tag == 'headline':
            headlines.append( ' '.join( _getUSFM( child, [], inNote ).split() ) )
        elif tag == 'footnote' and not inNote:
            noteText = ' '.join( _getUSFM( child, [], True ).split() )
            if noteText:
                parts.append( f'\\x - \\xt {noteText}\\x*' if child.get( 'ofCrossReferences' )=='true' else f'\\f + \\ft {noteText}\\f*' )
        elif tag == 'lineBreak': parts.append( ' ' )
        elif tag == 'verseSeparator': parts.append( '/' )
        elif tag == 'rawHTML': pass
        else:
            text = _getUSFM( child, headlines, inNote )
            marker = None if inNote else FORMATTING_MARKERS.get( child.get( 'kind', '' ) )
            parts.append( f'\\{marker} {text}\\{marker}*' if marker and text.strip() and '\\' not in text else text )
        parts.append( child.tail or '' )
    return ''.join( parts )
# end of RoundtripXMLBible._getUSFM


def RoundtripXMLBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ):
    """
    Given a folder, search for RoundtripXML Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number found.

    if autoLoad is true and exactly one RoundtripXML Bible is found,
        returns the loaded RoundtripXMLBible object.
    """
    fnPrint( DEBUGGING_THIS_MODULE, f"RoundtripXMLBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"RoundtripXMLBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"RoundtripXMLBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    def lookForRoundtripXMLBibleFile( filename ):
        fnPrint( DEBUGGING_THIS_MODULE, f"RoundtripXMLBibleFileCheck.lookForRoundtripXMLBibleFile( {filename} )" )
        nonlocal foundFolders, foundFiles
        fullFilename = os.path.join( givenFolderName, filename )
        if not os.access( fullFilename, os.R_OK ):
            logging.warning( f"Skipping unreadable probable RoundtripXML file: {filename!r}" )
            return False
        if not strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
            firstLines = BibleOrgSysGlobals.peekIntoFile( filename, givenFolderName, numLines=10, encoding='utf-8' )
            if not firstLines: return False
            content = ''.join( firstLines )
            if ROUNDTRIP_NS in content:
                pass # definite match
            elif '<bible' in content.lower() and 'xmlns' in content.lower() and 'roundtrip' in content.lower():
                pass
            else:
                return False
        foundFiles.append( fullFilename )
        return True
    # end of lookForRoundtripXMLBibleFile

    foundFolders, foundFiles = [], []
    try: somethingFound = False
    except FileNotFoundError: return None
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS: continue
            numFound = 0
            if os.access( somepath, os.R_OK ):
                for something2 in os.listdir( somepath ):
                    somepath2 = os.path.join( somepath, something2 )
                    if os.path.isfile( somepath2 ):
                        something2Upper = something2.upper()
                        something2UpperProper, something2UpperExt = os.path.splitext( something2Upper )
                        ignore = False
                        for ending in FILENAME_ENDINGS_TO_IGNORE:
                            if something2Upper.endswith( ending): ignore=True; break
                        if ignore: continue
                        if something2UpperExt[1:] in EXTENSION_TO_IGNORE: continue
                        numFound += lookForRoundtripXMLBibleFile( os.path.join( something, something2 ) )
            if numFound:
                foundFolders.append( (something,numFound) )
        elif os.path.isfile( somepath ):
            somethingUpper = something.upper()
            somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
            ignore = False
            for ending in FILENAME_ENDINGS_TO_IGNORE:
                if somethingUpper.endswith( ending): ignore=True; break
            if ignore: continue
            if somethingUpperExt[1:] in EXTENSION_TO_IGNORE: continue
            lookForRoundtripXMLBibleFile( something )

    if foundFolders and not foundFiles and len(foundFolders) == 1:
        folderName, foundCount = foundFolders[0]
        newCheckResult = RoundtripXMLBibleFileCheck( os.path.join( givenFolderName, folderName ), strictCheck, autoLoad, autoLoadBooks )
        if autoLoad and isinstance( newCheckResult, Bible ):
            return newCheckResult
        elif newCheckResult:
            return newCheckResult
        return None

    if len( foundFiles ) == 1:
        if autoLoad or autoLoadBooks:
            uB = RoundtripXMLBible( givenFolderName, foundFiles[0] )
            if autoLoadBooks: uB.load()
            return uB
        return 1
    elif len( foundFiles ) > 1:
        if autoLoad or autoLoadBooks:
            if BibleOrgSysGlobals.verbosityLevel > 1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Found multiple '{len(foundFiles)}' {PROGRAM_NAME} files in '{givenFolderName}' -- choosing first one!" )
            uB = RoundtripXMLBible( givenFolderName, foundFiles[0] )
            if autoLoadBooks: uB.load()
            return uB
        return len( foundFiles )
    return None
# end of RoundtripXMLBibleFileCheck



class RoundtripXMLBible( Bible ):
    """
    Class for reading, validating, and converting BibleMultiConverter RoundtripXML files.
    """
    filenameBase = 'RoundtripXMLBible'
    xmlRootTag = 'bible'

    def __init__( self, sourceFolder, givenName, encoding:str='utf-8' ) -> None:
        fnPrint( DEBUGGING_THIS_MODULE, f"RoundtripXMLBible.__init__( {sourceFolder!r}, {givenName!r}, {encoding!r} )" )

        Bible.__init__( self )
        self.objectNameString = 'Roundtrip XML Bible object'
        self.objectTypeString = 'RoundtripXML'

        self.sourceFolder, self.givenName, self.encoding = sourceFolder, givenName, encoding
        self.sourceFilepath =  os.path.join( self.sourceFolder, self.givenName )

        self.tree = self.header = self.frontMatter = None
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( f"RoundtripXMLBible: File {self.sourceFilepath!r} is unreadable" )
        self.name = self.givenName

        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['RoundtripXML'] = {}

        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Preloading {self.sourceFilepath}…" )
        self.tree = ElementTree().parse( self.sourceFilepath )
        assert len(self.tree)

        rootTag = _localTag(self.tree.tag)
        if rootTag == RoundtripXMLBible.xmlRootTag:
            name = self.tree.get('name')
            if name:
                self.name = name
                self.suppliedMetadata['RoundtripXML']['name'] = name
        else:
            logging.critical( f"Expected to load {RoundtripXMLBible.xmlRootTag!r} root element but got {self.tree.tag!r} from {self.sourceFilepath}" )

        self.doPostLoadProcessing()
    # end of RoundtripXMLBible.__init__


    def load( self ) -> None:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )

        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['RoundtripXML'] = self.suppliedMetadata.get('RoundtripXML', {})
        name = self.tree.get('name')
        if name: self.suppliedMetadata['RoundtripXML']['name'] = name

        for bookEl in self.tree:
            if _localTag(bookEl.tag) != 'book':
                continue
            self.__loadBook( bookEl )

        self.applySuppliedMetadata( 'RoundtripXML' )
        self.doPostLoadProcessing()
    # end of RoundtripXMLBible.load


    def __loadBook( self, bookElement ) -> None:
        fnPrint( DEBUGGING_THIS_MODULE, "__loadBook( ... )" )

        abbr = bookElement.get('abbr') or ''
        bookID = bookElement.get('id') or ''
        shortName = bookElement.get('shortName') or abbr
        longName = bookElement.get('longName') or shortName

        # Map book ID (OSIS-like) to BOS BBB
        BBB = None
        osisId = bookID.split('-')[0] if bookID else ''
        if osisId:
            try:
                BBB = bos_books_codes_py.osis_book_code_to_bos_book_code( osisId )
            except Exception:
                BBB = None
        if not BBB and abbr:
            try:
                BBB = bos_books_codes_py.osis_book_code_to_bos_book_code( abbr )
            except Exception:
                BBB = None
        if not BBB:
            logging.warning( f"RoundtripXML: Skipping book with unmapped id={bookID!r} abbr={abbr!r}" )
            countNotKept( 'unknown books' )
            return

        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'Roundtrip XML Bible Book object'
        thisBook.objectTypeString = 'RoundtripXML'
        haveVerses = False

        for chapterIndex, chapterEl in enumerate(bookElement, start=1):
            if _localTag(chapterEl.tag) != 'chapter':
                continue
            thisBook.addLine( 'c', str(chapterIndex) )
            for child in chapterEl:
                ctag = _localTag(child.tag)
                if ctag == 'prolog':
                    headlines = []
                    prologText = ' '.join( _getUSFM( child, headlines ).split() )
                    for headline in headlines: thisBook.addLine( 's1', headline )
                    if prologText:
                        # Store as a paragraph line in chapter context
                        thisBook.addLine( 'p', prologText )
                elif ctag == 'verse':
                    vNumber = (child.get('number') or '').strip()
                    if not vNumber:
                        continue
                    headlines = []
                    verseText = ' '.join( _getUSFM( child, headlines ).split() )
                    for headline in headlines: thisBook.addLine( 's1', headline )
                    thisBook.addLine( 'v', vNumber + ' ' + verseText )
                    haveVerses = True

        if haveVerses:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  RoundtripXML loading {BBB}…" )
            self.stashBook( thisBook )
        else:
            logging.warning( f"RoundtripXML: No verses found in book {BBB} (id {bookID!r})" )
    # end of RoundtripXMLBible.__loadBook
# end of RoundtripXMLBible class



def createRoundtripXMLFile( BibleObject, outputFolderpath:Path|str|None=None, controlDict:dict|None=None, validationSchema=None ) -> bool:
    """
    Export the BibleObject as a BibleMultiConverter RoundtripXML file.
    """
    fnPrint( DEBUGGING_THIS_MODULE, f"createRoundtripXMLFile( {BibleObject}, {outputFolderpath}, {controlDict}, {validationSchema} )" )

    if not BibleObject.books:
        logging.error( "RoundtripXML export: no books to export" )
        return False

    if outputFolderpath is None:
        outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_RoundtripXML_Export/' )
    if isinstance( outputFolderpath, str ): outputFolderpath = Path( outputFolderpath )
    if not os.access( outputFolderpath, os.F_OK ):
        os.makedirs( outputFolderpath )

    try: name = BibleObject.abbreviation or BibleObject.getAName() or 'Bible'
    except Exception: name = 'Bible'
    safeName = BibleOrgSysGlobals.makeSafeFilename( name )
    outputFilepath = outputFolderpath.joinpath( f'{safeName}.xml' )

    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Exporting to RoundtripXML as {outputFilepath}…" )

    # Build XML
    root = Element('bible', {
        'name': _cleanName(str(BibleObject.getAName() or name)),
        'xmlns': ROUNDTRIP_NS,
    })

    for BBB, bookObject in BibleObject.books.items():
        chapters = getPlainVerses( BBB, bookObject )
        if not chapters: continue # e.g., front matter or a glossary (books must have a chapter)
        try:
            osisId = bos_books_codes_py.bos_to_osis_book_code( BBB )
        except Exception:
            osisId = None
        if not osisId:
            # Fall back to BBB for non-OSIS books (e.g. FRT/GLS); skip if nothing usable
            osisId = BBB or ''
        if not osisId:
            continue
        try:
            englishName = bos_books_codes_py.get_english_name_nr( BBB ) or BBB or osisId
        except Exception:
            englishName = BBB or osisId
        abbr = _cleanAbbr(osisId)
        bookEl = SubElement(root, 'book', {
            'abbr': abbr,
            'id': str(osisId),
            'shortName': _cleanName(englishName),
            'longName': _cleanName(englishName),
        })

        # Chapters don't have numbers, so any missing ones must be included (but empty)
        chapterElements = [SubElement(bookEl, 'chapter') for _C in range( max( C for C,_verses in chapters ) )]
        for C, verses in chapters:
            for V, text in verses:
                SubElement(chapterElements[C-1], 'verse', {'number': V}).text = text

    # Write
    xmlBytes = tostring(root, encoding='unicode')
    with open( outputFilepath, 'wt', encoding='utf-8' ) as outf:
        outf.write('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n')
        outf.write(xmlBytes)
        outf.write('\n')

    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  RoundtripXML export finished: {outputFilepath}" )
    return True
# end of createRoundtripXMLFile


def _cleanName( s:str ) -> str:
    """Make a string safe for RoundtripXML NormalizedStringType (no leading/trailing/multi whitespace)."""
    s = re.sub(r'\s+', ' ', str(s)).strip()
    return s or 'Unknown'

def _cleanAbbr( s:str ) -> str:
    """Make a book abbreviation safe for RoundtripXML AbbrType."""
    s = re.sub(r'[^A-Za-z0-9.\u00e4\u00f6\u00fc]', '', str(s))
    if not s: s = 'Bk'
    if not s[0].isupper() and not s[0].isdigit():
        s = 'B' + s
    if len(s) < 2: s = s + '0'
    return s


def briefDemo() -> None:
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )
    testFolders = (
        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'RoundtripXMLTest/' ),
    )
    for testFolder in testFolders:
        if os.access( testFolder, os.R_OK ):
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nRoundtripXML Bibles in {testFolder}/ :" )
            result = RoundtripXMLBibleFileCheck( testFolder, autoLoadBooks=True )
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  RoundtripXML check result: {result}" )
    BibleOrgSysGlobals.closedown( SHORT_PROGRAM_NAME, PROGRAM_VERSION )

if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support()
    briefDemo()
