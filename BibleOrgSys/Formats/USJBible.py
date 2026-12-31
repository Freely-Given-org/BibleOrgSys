#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# USJBible.py
#
# Module handling Unified Scripture JSON (USJ) Bible files
#
# Copyright (C) 2027 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

r"""
Module handling Unified Scripture JSON (USJ) Bible files, both reading and writing them.

USJ is the JSON form of USFM and USX, and has been part of the USFM standard since version 3.1.
    See https://docs.usfm.bible/usfm/latest/usj/index.html
    and the schema at https://github.com/usfm-bible/tcdocs/blob/main/grammar/usj.js

Each USJ file has one book, e.g.,
    {
      "type": "USJ",
      "version": "3.1",
      "content": [
        { "type": "book", "marker": "id", "code": "RUT", "content": ["- Some Bible"] },
        { "type": "chapter", "marker": "c", "number": "1", "sid": "RUT 1" },
        { "type": "para", "marker": "p", "content": [
            { "type": "verse", "marker": "v", "number": "1", "sid": "RUT 1:1" },
            "In the days when…" ] }
      ]
    }

The names of the nodes and attributes are the same as in USX, except that
    1/ style is called marker,
    2/ row and cell are called table:row and table:cell, and
    3/ the ends of chapters and verses aren't marked, and para nodes don't have a vid.
So we load USJ files by converting them to USX in memory, and we export them by converting our USX3 export
    -- that means that anything that works for USX also works for USJ.

CHANGELOG:
    2027-01-01 First version
"""
from pathlib import Path
import json
import logging
import os
import re
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Formats.USXXMLBible import USXXMLBible, createUSXXMLBible, logger as USXLogger
from BibleOrgSys.Formats.USXXMLBibleBook import USXXMLBibleBook
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "USJBible"
PROGRAM_NAME = "USJ Bible handler"
PROGRAM_VERSION = '0.01'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


USJ_VERSION = '3.1' # The USFM/USX/USJ version that we export
FILENAME_EXTENSIONS = ('.usj','.json')

USJ_TYPE_RE = re.compile( r'"type"\s*:\s*"USJ"' )
USJ_BOOK_CODE_RE = re.compile( r'"code"\s*:\s*"([0-9A-Za-z]{3})"' ) # Only book nodes have this attribute
BOOK_CODE_RE = re.compile( r'[0-9A-Z]{3}' )
NEWLINE_RE = re.compile( r'[ \t]*\n\s*' )

# The names of nodes in USJ, and their names in USX
USJ_NODE_TYPES = { 'USJ':'usx', 'table:row':'row', 'table:cell':'cell',
                **{ name:name for name in ('book','chapter','verse','para','char','note','table','row','cell','ms','ref','figure','optbreak',
                                            'sidebar','periph','list','unmatched') } }
USX_NODE_TYPES = { 'usx':'USJ', 'row':'table:row', 'cell':'table:cell' } # The others don't change
CONTAINER_TYPES = ('USJ','table','table:row','sidebar','periph','list') # These only contain other nodes, not text
PARAGRAPH_TYPES = ('para','table:cell','book')
WORD_STYLES = ('w','wg','wh','wa','nd','add','addpn','pn','png','tl','wj','qt') # Character styles for whole words (not ones like bd and sc)
UNSPACED_LETTER_RE = re.compile( r'[\u0E00-\u0FFF\u1000-\u109F\u1780-\u17FF\u2E80-\u9FFF\uAA60-\uAA7F\uF900-\uFAFF\U00020000-\U0003FFFF]' ) # Thai, Lao, Tibetan, Burmese, Khmer, Chinese, and Japanese
UNCLOSED_NOTE_STYLES = ('fr','fq','fqa','fk','fl','fw','fp','ft','xo','xop','xk','xq','xt','xta')
USX_ONLY_ATTRIBUTES = ('vid','closed','status') # Paratext's own details that aren't used in USJ

logger = logging.getLogger( SHORT_PROGRAM_NAME )



def convertUSJToUSX( document:dict ) -> ET.Element:
    """
    Convert a USJ document (that's already been parsed by the json module) to a USX one.

    Raises a ValueError if there's something that can't be converted (rather than losing some text).
    """
    def convertNode( node ) -> ET.Element:
        if not isinstance( node, dict ) or not isinstance( node.get( 'type' ), str ):
            raise ValueError( f"Malformed USJ node: {str(node)[:100]}" )
        nodeType, marker = node['type'], node.get( 'marker' )
        if nodeType not in USJ_NODE_TYPES and ':' in nodeType: # Early versions had the marker in with the type, e.g., para:p
            nodeType, _colon, oldMarker = nodeType.partition( ':' )
            if marker is None: marker = oldMarker
        if nodeType not in USJ_NODE_TYPES:
            raise ValueError( f"Unsupported USJ node type {nodeType!r}; refusing to discard content" )

        element = ET.Element( USJ_NODE_TYPES[nodeType] )
        if marker is not None: element.set( 'style', str(marker) )
        for name,value in node.items():
            if name in ('type','marker','content') or value is None: continue
            if not isinstance( value, (str,int,float,bool) ):
                raise ValueError( f"Unsupported USJ attribute {name!r} in {nodeType} node" )
            element.set( name, str(value).lower() if isinstance( value, bool ) else str(value) )

        content = node.get( 'content' )
        if content is None: content = []
        if not isinstance( content, list ): raise ValueError( f"USJ content must be an array in {nodeType} node" )
        for child in content:
            if isinstance( child, str ):
                if len(element): element[-1].tail = ( element[-1].tail or '' ) + child
                else: element.text = ( element.text or '' ) + child
            else: element.append( convertNode( child ) )
        if nodeType == 'note':
            for charElement in element: # USJ doesn't say if fields like \\ft and \\xt were closed, and they normally aren't
                if charElement.get( 'style' ) in UNCLOSED_NOTE_STYLES and 'closed' not in charElement.attrib and not charElement.tail:
                    charElement.set( 'closed', 'false' )
        return element
    # end of convertNode

    if not isinstance( document, dict ) or document.get( 'type' ) != 'USJ':
        raise ValueError( "Not a USJ document" )
    USXRoot = convertNode( document )
    if USXRoot.get( 'version', '0' ).startswith( '0' ): USXRoot.set( 'version', USJ_VERSION ) # Early versions of USJ had their own numbers, e.g., 0.2.1
    for name in list( USXRoot.attrib ): # e.g., $schema
        if name != 'version': del USXRoot.attrib[name]
    restoreMissingSpaces( USXRoot )
    return USXRoot
# end of convertUSJToUSX


def restoreMissingSpaces( USXRoot:ET.Element ) -> int:
    r"""
    The USFM committee's reference converter (usfmtc) leaves out any text that's only a space,
        so \w In\w* \w the\w* \w beginning\w* would otherwise be loaded as ‘Inthebeginning’.
    That's also true for the samples that come with the USFM standard.

    So if there's no text like that anywhere in the document,
        put a space between any words that are right beside each other (but not in languages that don't use spaces).

    Returns the number of spaces added.
    """
    def getFullText( element:ET.Element ) -> str:
        """ The text without any combining marks, e.g., Hebrew vowels """
        return ''.join( char for char in ''.join( element.itertext() ) if unicodedata.category( char )[0] not in 'MC' )

    if any( text and not text.strip() for element in USXRoot.iter() for text in (element.text,element.tail) ): return 0 # They weren't left out

    numAdded = 0
    for element in USXRoot.iter():
        lastWord = None
        for child in element:
            if child.tag == 'char' and child.get( 'style' ) in WORD_STYLES:
                if lastWord is not None:
                    lastText, thisText = getFullText( lastWord ), getFullText( child )
                    if lastText and thisText and ( lastText[-1].isalnum() or lastText[-1] in '.,;:!?’”»)' ) and ( thisText[0].isalnum() or thisText[0] in '‘“«(' ) \
                    and not UNSPACED_LETTER_RE.match( lastText[-1] ) and not UNSPACED_LETTER_RE.match( thisText[0] ):
                        lastWord.tail = ' '
                        numAdded += 1
                lastWord = child
            elif child.tag != 'ms': lastWord = None # There can be alignment milestones in between words
            if child.tail: lastWord = None
    if numAdded:
        bookElement = USXRoot.find( 'book' )
        logger.warning( f"restoreMissingSpaces: Added {numAdded:,} space{'' if numAdded==1 else 's'} between words that were joined together"
                        f" in {'USJ file' if bookElement is None else bookElement.get( 'code' )}" )
    return numAdded
# end of restoreMissingSpaces


def convertUSXToUSJ( USXRoot:ET.Element ) -> dict:
    """
    Convert a USX document to a USJ one (ready to be written by the json module).

    Follows the same conventions as the converter in the USFM committee's reference code (usfmtc).
    """
    def convertElement( element:ET.Element ) -> dict:
        nodeType = USX_NODE_TYPES.get( element.tag, element.tag )
        node:dict = { 'type':nodeType }
        if 'style' in element.attrib: node['marker'] = element.attrib['style']
        for name,value in element.attrib.items():
            if name == 'style' or name in USX_ONLY_ATTRIBUTES: continue
            if name in ('type','marker','content'): # Only possible in custom milestones
                logger.warning( f"convertUSXToUSJ: Can't export the {name!r} attribute ({value!r}) of {element.tag} {node.get('marker','')}" )
                continue
            node[name] = value

        content:list = []
        def addText( text:str|None ) -> None:
            if not text: return
            if nodeType in ('char','note') and '\n' in text and not text.strip(): return # Just the layout of the XML file
            text = NEWLINE_RE.sub( ' ', text ) # Our USX has newlines and indents in between verses
            if content and isinstance( content[-1], str ):
                content[-1] += text.lstrip( ' ' ) if content[-1].endswith( ' ' ) else text
            else: content.append( text )
        # end of addText

        addText( element.text )
        for child in element:
            if child.tag not in ('verse','chapter') or 'eid' not in child.attrib: # The ends of chapters and verses aren't marked in USJ
                if child.tag == 'verse' and content and not ( isinstance( content[-1], str ) and content[-1].endswith( ' ' ) ):
                    addText( ' ' ) # Same as the newline before \v in USFM
                content.append( convertElement( child ) )
                if child.tag == 'verse': # The text starts straight after the verse number
                    addText( ( child.tail or '' ).lstrip() )
                    continue
            addText( child.tail )
        if nodeType in CONTAINER_TYPES:
            content = [item for item in content if not isinstance( item, str ) or item.strip()]
        elif nodeType in PARAGRAPH_TYPES:
            if content and isinstance( content[0], str ): content[0] = content[0].lstrip( ' ' )
            if content and isinstance( content[-1], str ): content[-1] = content[-1].rstrip( ' ' )
            content = [item for item in content if item]
        if content or not ( nodeType in ('chapter','verse','optbreak','ms') or node.get( 'marker' ) in ('va','ca','b') ):
            node['content'] = content
        return node
    # end of convertElement

    if USXRoot.tag != 'usx': raise ValueError( f"Expected a USX document, not {USXRoot.tag!r}" )
    return { 'type':'USJ', 'version':USJ_VERSION, 'content':convertElement( USXRoot )['content'] }
# end of convertUSXToUSJ


def checkUSJ( document ) -> list[str]:
    """
    Check a USJ document against the same rules as the official schema (see the URL at the top of this file),
        plus check that the node types are ones that are used in USJ.

    Returns a list of errors, each with the path of the node, e.g., 'content[3].content[0]: marker should be a string'
    """
    errors:list[str] = []

    def checkNode( node:dict, path:str ) -> None:
        location = path or 'USJ'
        nodeType = node.get( 'type' )
        if not isinstance( nodeType, str ): errors.append( f"{location}: type should be a string" )
        elif path and ( nodeType not in USJ_NODE_TYPES or nodeType in ('USJ','row','cell') ): errors.append( f"{location}: unknown type {nodeType!r}" )
        for name,value in node.items():
            if name not in ('type','content') and not isinstance( value, str ): errors.append( f"{location}: {name} should be a string" )
        if isinstance( node.get( 'code' ), str ) and not BOOK_CODE_RE.fullmatch( node['code'] ):
            errors.append( f"{location}: invalid book code {node['code']!r}" )
        content = node.get( 'content', [] )
        if not isinstance( content, list ): errors.append( f"{location}: content should be an array" ); return
        for j,item in enumerate( content ):
            itemPath = f"{path}{'.' if path else ''}content[{j}]"
            if isinstance( item, dict ): checkNode( item, itemPath )
            elif not isinstance( item, str ): errors.append( f"{itemPath}: should be a string or an object" )
    # end of checkNode

    if not isinstance( document, dict ): return ["USJ: should be an object"]
    if document.get( 'type' ) != 'USJ': errors.append( "USJ: type should be 'USJ'" )
    for name in ('version','content'):
        if name not in document: errors.append( f"USJ: missing {name}" )
    checkNode( document, '' )
    return errors
# end of checkUSJ



def readUSJFile( filepath:Path|str ) -> dict:
    """
    Raises a ValueError if it's not a valid JSON file.
    """
    with open( filepath, encoding='utf-8-sig' ) as USJFile: return json.load( USJFile )
# end of readUSJFile


def isUSJFile( filepath:Path|str ) -> bool:
    """
    Check both the filename extension and the contents,
        because there's lots of other kinds of JSON files.
    """
    filepath = Path( filepath )
    if filepath.suffix.lower() not in FILENAME_EXTENSIONS: return False
    try:
        with open( filepath, 'rb' ) as possibleFile:
            if USJ_TYPE_RE.search( possibleFile.read( 4096 ).decode( 'utf-8', errors='replace' ) ): return True
            # JSON fields can be in any order, so the type might come after the content
            possibleFile.seek( max( 0, filepath.stat().st_size - 4096 ) )
            return USJ_TYPE_RE.search( possibleFile.read().decode( 'utf-8', errors='replace' ) ) is not None
    except OSError: return False
# end of isUSJFile


def findUSJFiles( folder:Path|str ) -> list[Path]:
    """
    Returns a sorted list of the USJ files in the folder.
    """
    try: return sorted( filepath for filepath in Path( folder ).iterdir() if filepath.is_file() and isUSJFile( filepath ) )
    except OSError: return [] # Can't read the folder, e.g., a system folder
# end of findUSJFiles


def USJBibleFileCheck( givenFolderName:Path|str, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | USJBible | int | None':
    """
    Given a folder, search for USJ Bible files in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one USJ Bible is found,
        returns the loaded USJBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"USJBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )

    # Check that the given folder is readable
    folderpath = Path( givenFolderName )
    if not os.access( folderpath, os.R_OK ):
        logging.critical( f"USJBibleFileCheck: Given {str(folderpath)!r} folder is unreadable" )
        return False
    if not folderpath.is_dir():
        logging.critical( f"USJBibleFileCheck: Given {str(folderpath)!r} path is not a folder" )
        return False

    if findUSJFiles( folderpath ): foundFolders = [folderpath]
    else: # Look one level down
        foundFolders = [subfolder for subfolder in sorted( folderpath.iterdir() )
                            if subfolder.is_dir() and subfolder.name not in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS and findUSJFiles( subfolder )]
    if not foundFolders: return None
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"USJBibleFileCheck got {len(foundFolders)} from {givenFolderName}" )
    if len(foundFolders) == 1 and (autoLoad or autoLoadBooks):
        uB = USJBible( foundFolders[0] )
        uB.preload() # Determine the filenames
        if autoLoadBooks: uB.loadBooks() # Load and process the book files
        return uB
    return len( foundFolders )
# end of USJBibleFileCheck



class USJBible( USXXMLBible ):
    """
    Class to load and manipulate USJ Bibles.
    """
    def __init__( self, givenFolderName, givenName=None, givenAbbreviation=None, encoding:str='utf-8', *, versification=None ) -> None:
        """
        Create the internal USJ Bible object.
        """
        USXXMLBible.__init__( self, givenFolderName, givenName, givenAbbreviation, encoding, versification=versification )
        self.objectNameString = 'USJ Bible object'
        self.objectTypeString = 'USJ'
    # end of USJBible.__init_


    def preload( self ) -> None:
        """
        Find out which books are in which files.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USJBible.preload() from {self.sourceFolder}" )

        self._loadVersificationProjectMetadata()
        self.possibleFilenameDict = {}
        for filepath in findUSJFiles( self.givenFolderName ):
            bookCodes = USJ_BOOK_CODE_RE.findall( filepath.read_text( encoding='utf-8-sig', errors='replace' ) )
            if not bookCodes: logging.critical( f"USJBible: No book code found in {filepath.name} -- skipping" )
            for bookCode in dict.fromkeys( bookCodes ): # There's normally only one
                try: BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( bookCode.upper() )
                except (KeyError, ValueError): BBB = None
                if not BBB:
                    logging.critical( f"USJBible: Unknown book code {bookCode!r} in {filepath.name} -- skipping" )
                elif BBB in self.possibleFilenameDict:
                    logging.critical( f"USJBible: {BBB} is in both {self.possibleFilenameDict[BBB]} and {filepath.name} -- ignoring the second one" )
                else: self.possibleFilenameDict[BBB] = filepath.name
        # Put the books into order (in case the filenames don't have numbers)
        self.possibleFilenameDict = dict( sorted( self.possibleFilenameDict.items(), key=lambda item: bos_books_codes_py.get_sequence_number( item[0] ) ) )
        self.availableBBBs.update( self.possibleFilenameDict )

        self.preloadDone = True
    # end of USJBible.preload


    def _readBook( self, BBB:BookCode, filename:str ) -> USXXMLBibleBook:
        """
        Read the file, convert it to USX, and then use the USX loader.

        Raises a ValueError if the file can't be converted.
        """
        filepath = Path( self.givenFolderName ).joinpath( filename )
        try: USXRoot = convertUSJToUSX( readUSJFile( filepath ) )
        except ValueError as err: raise ValueError( f"Cannot parse USJ source {filepath}: {err}" ) from err

        bookElements = USXRoot.findall( 'book' )
        if len(bookElements) > 1: # Then we only want our book
            keepElement = False
            for element in list( USXRoot ):
                if element.tag == 'book':
                    keepElement = bos_books_codes_py.usfm_abbrev_to_bos_book_code( element.get( 'code', '' ).upper() ) == BBB
                if not keepElement: USXRoot.remove( element )

        UBB = USXXMLBibleBook( self, BBB )
        UBB.load( filename, self.givenFolderName, self.encoding, XMLTree=USXRoot )
        return UBB
    # end of USJBible._readBook
# end of class USJBible



def createUSJBible( self, outputFolderpath:Path|str, controlDict:dict ) -> tuple[int,str,str]:
    """
    self is a BibleWriter object.

    Writes one USJ file for each book, and a zip file with all of them.

    We make USX3 files in a temporary folder, and then convert those.

    Returns the same kind of 3-tuple as when XML files are validated: result code (0 for no errors), '', error messages.
    """
    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Running createUSJBible( {outputFolderpath} )…" )
    if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag: assert self.books

    outputFolderpath = Path( outputFolderpath )
    filesFolderpath = outputFolderpath.joinpath( 'USJFiles/' )
    filesFolderpath.mkdir( parents=True, exist_ok=True )

    USXMessages:list[str] = []
    def catchUSXMessage( record:logging.LogRecord ) -> bool:
        """
        The USX3 export gives the same messages, so don't repeat them all unless they're critical, e.g., a book that was left out.
        """
        if record.levelno >= logging.CRITICAL:
            record.msg, record.args = record.getMessage().replace( 'toUSXXML', 'toUSJ' ), None
            return True
        if record.levelno >= logging.WARNING: USXMessages.append( record.getMessage() )
        return False
    # end of catchUSXMessage

    errors:list[str] = []
    filepaths:list[Path] = []
    with tempfile.TemporaryDirectory( prefix='BOS_USJ_' ) as temporaryFolder:
        savedVerbosityLevel = BibleOrgSysGlobals.verbosityLevel
        USXLogger.addFilter( catchUSXMessage )
        BibleOrgSysGlobals.verbosityLevel = 0 # Don't say that we've finished a USX export
        try: createUSXXMLBible( self, temporaryFolder, controlDict, validationSchema=False )
        finally:
            BibleOrgSysGlobals.verbosityLevel = savedVerbosityLevel
            USXLogger.removeFilter( catchUSXMessage )

        for USXFilepath in sorted( Path( temporaryFolder ).joinpath( 'USX3Files/' ).glob( '*.usx' ) ):
            try: USJDocument = convertUSXToUSJ( ET.parse( USXFilepath ).getroot() )
            except ET.ParseError as err:
                errors.append( f"{USXFilepath.stem} left out because it couldn't be converted: {err}" )
                logger.critical( f"toUSJ: {errors[-1]}" )
                continue
            filepath = filesFolderpath.joinpath( f'{USXFilepath.stem}.usj' )
            errors += [f'{filepath.name}: {error}' for error in checkUSJ( USJDocument )]
            with open( filepath, 'wt', encoding='utf-8' ) as USJFile:
                json.dump( USJDocument, USJFile, ensure_ascii=False, indent=2 )
                USJFile.write( '\n' )
            filepaths.append( filepath )
    if USXMessages:
        logger.warning( f"toUSJ: Making the USJ files gave {len(USXMessages):,} warning{'' if len(USXMessages)==1 else 's'}"
                        f" (use toUSXXML to see them all), e.g., {USXMessages[0]}" )
    if errors:
        with open( outputFolderpath.joinpath( 'ValidationErrors.txt' ), 'wt', encoding='utf-8' ) as errorsFile:
            errorsFile.write( '\n'.join( errors ) + '\n' )

    # Now create a zipped collection
    vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping USJ files…" )
    with zipfile.ZipFile( outputFolderpath.joinpath( 'AllUSJFiles.zip' ), 'w', compression=zipfile.ZIP_DEFLATED ) as zf:
        for filepath in filepaths: zf.write( filepath, filepath.name ) # Save in the archive without the path

    if BibleOrgSysGlobals.verbosityLevel > 0 and BibleOrgSysGlobals.maxProcesses > 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toUSJ finished successfully." )
    return ( 1 if errors else 0, '', '\n'.join( errors ) )
# end of createUSJBible



def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_USJ_Export/USJFiles/' )
    if not testFolder.is_dir():
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )
        return
    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "USJ TestA1", USJBibleFileCheck( testFolder ) )
    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "USJ TestA2", USJBibleFileCheck( testFolder, autoLoadBooks=True ) ) # Just print a summary
# end of USJBible.briefDemo


def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    briefDemo()
# end of USJBible.fullDemo

if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of USJBible.py
