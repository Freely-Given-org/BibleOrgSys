#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# BebliaXMLBible.py
#
# Module handling Beblia XML Bibles
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading Beblia XML Bibles (https://beblia.com/).

Beblia is a simple XML Bible format. Example structure:

    <?xml version="1.0" encoding="UTF-8"?>
    <bible translation="RV1960" name="Reina-Valera 1960" language="es">
      <testament name="Old">
        <book number="1">
          <chapter number="1">
            <verse number="1">En el principio...</verse>
          </chapter>
        </book>
      </testament>
      <testament name="New">
        <book number="40">
          <chapter number="1">
            <verse number="1">...</verse>
          </chapter>
        </book>
      </testament>
    </bible>

Books may also appear directly under <bible> without a <testament> wrapper.
Book numbers follow the standard Zefania/1-based Bible book numbering.
"""

LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "BebliaBible"
PROGRAM_NAME = "Beblia XML Bible format handler"
PROGRAM_VERSION = '0.02'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


import logging
import os
import re
from pathlib import Path
from xml.etree.ElementTree import ElementTree

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKeptAttribute
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Internals.InlineMarkup import cleanVerseText, removeOptionalLineBreaks, replaceCharacterMarkers, replaceTableCellMarkers
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BookCode import BookCode
import bos_books_codes_py


FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA',) # Must be UPPERCASE
EXTENSION_TO_IGNORE = ( 'ASC', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'BBLX', 'BC', 'CCT', 'CSS', 'DOC', 'DTS', 'HTM','HTML',
                    'JAR', 'LDS', 'LOG', 'MYBIBLE', 'NT','NTX', 'ODT', 'ONT','ONTX', 'OSIS', 'OT','OTX', 'PDB',
                    'SAV', 'SAVE', 'STY', 'SSF', 'TXT', 'USFM', 'USFX', 'USX', 'VRS', 'YET', 'ZIP', ) # Must be UPPERCASE and NOT begin with a dot



def BebliaXMLBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ):
    """
    Given a folder, search for Beblia XML Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number found.

    if autoLoad is true and exactly one Beblia Bible is found,
        returns the loaded BebliaXMLBible object.
    """
    fnPrint( DEBUGGING_THIS_MODULE, f"BebliaXMLBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"BebliaXMLBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"BebliaXMLBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    def lookForBebliaXMLBibleFile( filename ):
        """
        """
        fnPrint( DEBUGGING_THIS_MODULE, f"BebliaXMLBibleFileCheck.lookForBebliaXMLBibleFile( {filename} )" )
        nonlocal foundFolders, foundFiles
        fullFilename = os.path.join( givenFolderName, filename )
        if not os.access( fullFilename, os.R_OK ): # Skip unreadable files (e.g., because owned by somebody else)
            logging.warning( f"Skipping unreadable probable Beblia file: {filename!r}" )
            return False
        if not strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
            firstLines = BibleOrgSysGlobals.peekIntoFile( filename, givenFolderName, numLines=10, encoding='utf-8' )
            if not firstLines: return False
            content = ''.join( firstLines )
            if '<bible' not in content.lower(): return False
            # Beblia has <testament or <book number="..."><chapter ...><verse
            if '<testament' not in content.lower() and '<book' not in content.lower(): return False
            # Avoid OpenSong (which also uses <bible> but has <b name="..."> style) and OSIS
            if '<osis' in content.lower(): return False
            if '<b name="' in content.lower(): return False
            # Look for Beblia-specific markers: book/@number or translation/@name etc.
            if 'number="' not in content and '<testament' not in content.lower():
                return False
        foundFiles.append( fullFilename )
        return True
    # end of lookForBebliaXMLBibleFile

    # Find how many files/folders are in the given folder
    foundFolders, foundFiles = [], []
    try: somethingFound = False
    except FileNotFoundError: return None # No such folder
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
                        numFound += lookForBebliaXMLBibleFile( os.path.join( something, something2 ) )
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
            lookForBebliaXMLBibleFile( something )

    if foundFolders and not foundFiles and len(foundFolders) == 1: # Only found files in one single folder
        folderName, foundCount = foundFolders[0]
        assert folderName and isinstance( folderName, str ) and foundCount and isinstance( foundCount, int )
        # Check that the folder contains a Bible
        newCheckResult = BebliaXMLBibleFileCheck( os.path.join( givenFolderName, folderName ), strictCheck, autoLoad, autoLoadBooks )
        if autoLoad and isinstance( newCheckResult, Bible ):
            return newCheckResult # The Bible object
        elif newCheckResult:
            return newCheckResult # The count or something
        return None # Nothing found

    if len( foundFiles ) == 1:
        if autoLoad or autoLoadBooks:
            uB = BebliaXMLBible( givenFolderName, foundFiles[0] )
            if autoLoadBooks: uB.load() # Load and process the database
            return uB
        return 1 # Number found
    elif len( foundFiles ) > 1:
        if autoLoad or autoLoadBooks:
            if BibleOrgSysGlobals.verbosityLevel > 1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Found multiple '{len(foundFiles)}' {PROGRAM_NAME} files in '{givenFolderName}' -- choosing first one!" )
            uB = BebliaXMLBible( givenFolderName, foundFiles[0] )
            if autoLoadBooks: uB.load() # Load and process the database
            return uB
        return len( foundFiles ) # Number found
    return None # None found
# end of BebliaXMLBibleFileCheck



class BebliaXMLBible( Bible ):
    """
    Class for reading, validating, and converting Beblia XML Bible files.
    """
    filenameBase = 'BebliaBible'
    xmlRootTag = 'bible'

    def __init__( self, sourceFolder, givenName, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
        fnPrint( DEBUGGING_THIS_MODULE, f"BebliaXMLBible.__init__( {sourceFolder!r}, {givenName!r}, {encoding!r} )" )

        # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'Beblia XML Bible object'
        self.objectTypeString = 'Beblia'

        # Now we can set our object variables
        self.sourceFolder, self.givenName, self.encoding = sourceFolder, givenName, encoding
        self.sourceFilepath =  os.path.join( self.sourceFolder, self.givenName )

        self.tree = self.header = self.frontMatter = None
        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( f"BebliaXMLBible: File {self.sourceFilepath!r} is unreadable" )
        self.name = self.givenName

        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['Beblia'] = {}

        if BibleOrgSysGlobals.verbosityLevel > 2 or BibleOrgSysGlobals.debugFlag:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Preloading {self.sourceFilepath}…" )
        self.tree = ElementTree().parse( self.sourceFilepath )
        assert len(self.tree) # Fail here if we didn't load anything at all

        if self.tree.tag == BebliaXMLBible.xmlRootTag:
            for attrib,value in self.tree.items():
                if attrib in ('translation','name','id','bible','language','status','info','version','link','site','Copyright'):
                    self.suppliedMetadata['Beblia'][attrib] = value
                else:
                    logging.warning( f"Unprocessed {value!r} attribute ({attrib}) in Beblia header" )
                    countNotKeptAttribute( self.tree, attrib )
            if self.suppliedMetadata['Beblia'].get('translation'):
                self.name = self.suppliedMetadata['Beblia']['translation']
            elif self.suppliedMetadata['Beblia'].get('name'):
                self.name = self.suppliedMetadata['Beblia']['name']
        else:
            logging.critical( f"Expected to load {BebliaXMLBible.xmlRootTag!r} root element but got {self.tree.tag!r} from {self.sourceFilepath}" )

        self.doPostLoadProcessing()
    # end of BebliaXMLBible.__init__


    def load( self ) -> None:
        """
        Load a single source XML file and load book elements.
        """
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )

        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['Beblia'] = self.suppliedMetadata.get('Beblia', {})

        for attrib,value in self.tree.items():
            if attrib not in self.suppliedMetadata['Beblia']:
                self.suppliedMetadata['Beblia'][attrib] = value

        # Process books (may be directly under <bible> or under <testament>)
        for element in self.tree:
            if element.tag == 'testament':
                testamentName = element.get('name')
                for bookEl in element:
                    if bookEl.tag == 'book':
                        self.__loadBook( bookEl, testamentName )
                    else:
                        logging.warning( f"Unexpected {bookEl.tag!r} element inside testament" )
            elif element.tag == 'book':
                self.__loadBook( element, None )
            else:
                logging.warning( f"Unexpected {element.tag!r} element inside bible" )

        self.applySuppliedMetadata( 'Beblia' )
        self.doPostLoadProcessing()
    # end of BebliaXMLBible.load


    def __loadBook( self, bookElement, testamentName:str|None ) -> None:
        """
        Load a <book> element into a BibleBook.
        """
        fnPrint( DEBUGGING_THIS_MODULE, f"__loadBook( ..., {testamentName!r} )" )

        bookNumberStr = bookElement.get('number')
        if not bookNumberStr or not bookNumberStr.isdigit():
            logging.error( f"Beblia: Missing/invalid book number {bookNumberStr!r}" )
            return
        bookNumber = int( bookNumberStr )
        try:
            BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( bookNumber )
        except Exception:
            BBB = None
        if not BBB:
            logging.error( f"Beblia: Unable to map book number {bookNumber} to a BOS book code" )
            return

        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'Beblia XML Bible Book object'
        thisBook.objectTypeString = 'Beblia'
        haveVerses = False

        for chapterEl in bookElement:
            if chapterEl.tag != 'chapter':
                logging.warning( f"Beblia: Unexpected {chapterEl.tag!r} inside book {BBB}" )
                continue
            cNumberStr = chapterEl.get('number')
            if not cNumberStr or not cNumberStr.isdigit():
                logging.error( f"Beblia: Missing/invalid chapter number {cNumberStr!r} in {BBB}" )
                continue
            thisBook.addLine( 'c', cNumberStr )
            for verseEl in chapterEl:
                if verseEl.tag != 'verse':
                    logging.warning( f"Beblia: Unexpected {verseEl.tag!r} inside chapter {cNumberStr} of {BBB}" )
                    continue
                vNumberStr = verseEl.get('number')
                if not vNumberStr or not vNumberStr.isdigit():
                    logging.error( f"Beblia: Missing/invalid verse number {vNumberStr!r} in {BBB} {cNumberStr}" )
                    continue
                verseText = (verseEl.text or '').replace('\n',' ').replace('\r',' ').strip()
                thisBook.addLine( 'v', vNumberStr + ' ' + verseText )
                haveVerses = True

        if haveVerses:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  Beblia loading {BBB}…" )
            self.stashBook( thisBook )
        else:
            logging.warning( f"Beblia: No verses found in book {BBB} (number {bookNumber})" )
    # end of BebliaXMLBible.__loadBook
# end of BebliaXMLBible class



NON_VERSE_TEXT_MARKER_RE = re.compile( r'(?:mte?|imte?|ms|s|sd|toc|toca)\d?|mr|sr|r|d|sp|qa|cd|cl|cl¤|cp|ca|c#|c~|v=|vp#|id|ide|h|sts|usfm|iex|ie|rem' )

def getPlainVerses( BBB:BookCode, bookObject ) -> list[tuple[int,list[tuple[str,str]]]]:
    """
    Get the plain text of the verses in a book (without any headings, notes, or character formatting).
        This is also used by RoundtripXMLBible.py.

    Returns a list of (chapterNumber, [(verseNumberString,text), …]) tuples
        where the verse number string may be a range but always starts with a positive number.
    """
    chapters:list[tuple[int,list[tuple[str,list[str]]]]] = []
    for entry in bookObject._processedLines:
        marker, text = entry.getMarker(), entry.getAdjustedText() or ''
        if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or NON_VERSE_TEXT_MARKER_RE.fullmatch( marker ): continue
        if marker == 'c':
            match = re.match( r'[1-9][0-9]*', text.strip() )
            if match: chapters.append( (int( match.group() ),[]) )
            else: logging.error( f"getPlainVerses: Bad chapter number in {BBB}: {text!r}" )
        elif not chapters: pass # Still in the introduction
        elif marker == 'v':
            V = text.strip()
            if re.match( r'[1-9]', V ): chapters[-1][1].append( (V,[]) )
            else: logging.error( f"getPlainVerses: Bad verse number in {BBB} {chapters[-1][0]}: {V!r}" )
        elif text and chapters[-1][1]:
            text = cleanVerseText( text )
            if '\\t' in text: text = replaceTableCellMarkers( text )[0]
            text = replaceCharacterMarkers( removeOptionalLineBreaks( text ), { 'va':(('(',')'),), 'ca':(('(',')'),) } )
            chapters[-1][1][-1][1].append( text )
    return [(C,[(V,' '.join( ' '.join( pieces ).split() )) for V,pieces in verses]) for C,verses in chapters if verses]
# end of BebliaXMLBible.getPlainVerses


def createBebliaXMLFile( BibleObject, outputFolderpath:Path|str|None=None, controlDict:dict|None=None, validationSchema=None ) -> bool:
    """
    Export the BibleObject as a Beblia XML Bible file.
    """
    fnPrint( DEBUGGING_THIS_MODULE, f"createBebliaXMLFile( {BibleObject}, {outputFolderpath}, {controlDict}, {validationSchema} )" )

    if not BibleObject.books:
        logging.error( "Beblia export: no books to export" )
        return False

    if outputFolderpath is None:
        outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_Beblia_Export/' )
    if isinstance( outputFolderpath, str ): outputFolderpath = Path( outputFolderpath )
    if not os.access( outputFolderpath, os.F_OK ):
        os.makedirs( outputFolderpath )

    # Determine filename
    try: name = BibleObject.abbreviation or BibleObject.getAName() or 'Bible'
    except Exception: name = 'Bible'
    safeName = BibleOrgSysGlobals.makeSafeFilename( name )
    outputFilepath = outputFolderpath.joinpath( f'{safeName}.xml' )

    # Gather metadata
    translation = str( BibleObject.abbreviation or BibleObject.getAName() or 'Bible' )
    bibleName = str( BibleObject.getAName() or translation )
    language = ''
    if hasattr(BibleObject,'suppliedMetadata') and BibleObject.suppliedMetadata:
        for metaKey in ('Beblia','Generic'):
            meta = BibleObject.suppliedMetadata.get(metaKey, {}) or {}
            language = language or str(meta.get('language') or meta.get('Language') or '')
    language = language or BibleObject.getMetadata().shortLanguageCode

    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Exporting to Beblia XML as {outputFilepath}…" )

    with open( outputFilepath, 'wt', encoding='utf-8' ) as outf:
        outf.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        # Root attributes
        attrs = f' translation="{_escAttr(translation)}"'
        attrs += f' name="{_escAttr(bibleName)}"'
        if language:
            attrs += f' language="{_escAttr(language)}"'
        outf.write(f'<bible{attrs}>\n')

        # Group by testament
        otBooks, ntBooks, otherBooks = [], [], []
        for BBB,bookObject in BibleObject.books.items():
            try:
                refNum = bos_books_codes_py.get_reference_number( BBB )
            except Exception:
                refNum = None
            if refNum is None:
                otherBooks.append( (BBB, bookObject) ); continue
            if refNum < 40:
                otBooks.append( (refNum, BBB, bookObject) )
            elif refNum < 67:
                ntBooks.append( (refNum, BBB, bookObject) )
            else:
                otherBooks.append( (BBB, bookObject) )

        def writeBook(outf, refNum, BBB, bookObject):
            chapters = getPlainVerses( BBB, bookObject )
            if not chapters: return # e.g., front matter or a glossary
            outf.write(f'  <book number="{refNum}">\n')
            for C, verses in chapters:
                outf.write(f'    <chapter number="{C}">\n')
                joinedVerses:list[tuple[str,str]] = [] # There's only plain verse numbers, so verse ranges just use the first number
                for V, text in verses:
                    verseNumber = re.match( r'[0-9]+', V ).group()
                    if joinedVerses and joinedVerses[-1][0] == verseNumber: # e.g., verse 50a after verse 50
                        if text: joinedVerses[-1] = (verseNumber, f'{joinedVerses[-1][1]} ({V}) {text}'.lstrip())
                    else: joinedVerses.append( (verseNumber,text) )
                for verseNumber, text in joinedVerses:
                    outf.write(f'      <verse number="{verseNumber}">{_escText(text)}</verse>\n')
                outf.write('    </chapter>\n')
            outf.write('  </book>\n')

        if otBooks:
            outf.write('  <testament name="Old">\n')
            for refNum, BBB, bookObject in sorted(otBooks):
                writeBook(outf, refNum, BBB, bookObject)
            outf.write('  </testament>\n')
        if ntBooks:
            outf.write('  <testament name="New">\n')
            for refNum, BBB, bookObject in sorted(ntBooks):
                writeBook(outf, refNum, BBB, bookObject)
            outf.write('  </testament>\n')
        for BBB, bookObject in otherBooks:
            try: refNum = bos_books_codes_py.get_reference_number( BBB )
            except Exception: refNum = 0
            if refNum:
                writeBook(outf, refNum, BBB, bookObject)

        outf.write('</bible>\n')

    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Beblia XML export finished: {outputFilepath}" )
    return True
# end of createBebliaXMLFile


def _escText( s:str ) -> str:
    return str(s).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')

def _escAttr( s:str ) -> str:
    return _escText(s).replace('"','&quot;').replace("'","&apos;")


def briefDemo() -> None:
    """
    Demonstration of this module.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolders = (
        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'BebliaTest/' ),
        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'BebliaXML/' ),
    )
    for testFolder in testFolders:
        if os.access( testFolder, os.R_OK ):
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nBeblia Bibles in {testFolder}/ :" )
            result = BebliaXMLBibleFileCheck( testFolder, autoLoadBooks=True )
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Beblia check result: {result}" )

    BibleOrgSysGlobals.closedown( SHORT_PROGRAM_NAME, PROGRAM_VERSION )
# end of briefDemo

if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support()
    briefDemo()
