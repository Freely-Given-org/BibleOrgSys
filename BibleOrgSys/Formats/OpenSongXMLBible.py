#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# OpenSongXMLBible.py
#
# Module handling OpenSong XML Bibles
#
# Copyright (C) 2013-2020 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading OpenSong XML Bibles.

Details of the XML file format can be found at
    http://www.opensong.org/home/file-formats

As of Jan 2018 it said:
    Bible File Format Specification
        As of OpenSong v1.6.2
        Copyright 2003-2010 Sean Lickfold.
        Released under the terms of the GPL.

    File Structure
        OpenSong Scripture files are standard XML files with the following layout:
            <?xml version="1.0" encoding="[W3C encoding code]"?>
            <bible>
            <b n="[book name]">
                <c n="#">
                <v n="#"></v>
                </c>
            </b>
            </bible>

    Notes
        Encoding
            Any W3C encoding can be used. Generally western languages use ISO-8859-1. The best option, however, is to use UTF-8 encoding, to preserve any special characters.
            Book Name

            Book names are the full-length name (e.g. “Genesis”) They can be in the language that the Scripture file is saved in (e.g. in German Genesis would be “1. Mose”). Whatever the book names are is how they will be displayed in the index of the Scripture Lookup dialog.
            Chapter and Verse Numbers

            The ”#” sign refers to the chapter and verse number of a given book chapter and verse.


Sample:
    <?xml version="1.0" encoding="ISO-8859-1"?>
    <bible>
    <b n="Genesis">
    <c n="1">
    <v n="1">In the beginning God created the heaven and the earth.</v>
    <v n="2">And the earth was without form, and void; and darkness was upon the face of the deep. And the Spirit of God moved upon the face of the waters.</v>
"""
import logging
import os
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from xml.etree.ElementTree import ElementTree
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKeptAttribute
from BibleOrgSys.Internals.InlineMarkup import MULTIPLE_SPACES_RE, VERSE_CHARACTER_MARKER_RE
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BibleBooksNames import BibleBooksNamesSystems
from BibleOrgSys.Bible import Bible, BibleBook
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_BIBLE_PARAGRAPH_MARKERS
from BibleOrgSys.InputOutput.MLWriter import MLWriter
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "OpenSongBible"
PROGRAM_NAME = "OpenSong XML Bible format handler"
PROGRAM_VERSION = '0.41'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA',) # Must be UPPERCASE
EXTENSION_TO_IGNORE = ( 'ASC', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'BBLX', 'BC', 'CCT', 'CSS', 'DOC', 'DTS', 'HTM','HTML',
                    'JAR', 'LDS', 'LOG', 'MYBIBLE', 'NT','NTX', 'ODT', 'ONT','ONTX', 'OSIS', 'OT','OTX', 'PDB',
                    'SAV', 'SAVE', 'STY', 'SSF', 'TXT', 'USFM', 'USX', 'VRS', 'YET', 'ZIP', ) # Must be UPPERCASE and NOT begin with a dot
BibleBooksNames = None

OPENSONG_LEFTOVER_MARKER_RE = re.compile( r'\\\+?[a-z0-9]+\*? ?' ) # Any USFM markers left in the clean text



def OpenSongXMLBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | OpenSongXMLBible | int | None':
    """
    Given a folder, search for OpenSong XML Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number found.

    if autoLoad is true and exactly one OpenSong Bible is found,
        returns the loaded OpenSongXMLBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"OpenSongXMLBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)
    if BibleOrgSysGlobals.debugFlag: assert autoLoadBooks in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"OpenSongXMLBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"OpenSongXMLBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" OpenSongXMLBibleFileCheck: Looking for files in given {givenFolderName}" )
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
            ignore = False
            for ending in FILENAME_ENDINGS_TO_IGNORE:
                if somethingUpper.endswith( ending): ignore=True; break
            if ignore: continue
            if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
                foundFiles.append( something )
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'osx1', foundFiles )

    # See if there's an OpenSong project here in this folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
            firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, givenFolderName, numLines=2 )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'osx1b', firstLines )
            if not firstLines or len(firstLines)<2: continue
            if not ( firstLines[0].startswith( '<?xml version="1.0"' ) or firstLines[0].startswith( "<?xml version='1.0'" ) ) \
            and not ( firstLines[0].startswith( '\ufeff<?xml version="1.0"' ) or firstLines[0].startswith( "\ufeff<?xml version='1.0'" ) ): # same but with BOM
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                    vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"OSB (unexpected) first line was {thisFilename!r} in {firstLines}" )
                continue
            if not re.search( r'<bible[ >]', ''.join( firstLines[:2] ), re.IGNORECASE ): # Our own export has a name attribute
                continue
        lastFilenameFound = thisFilename
        numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "OpenSongXMLBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            osb = OpenSongXMLBible( givenFolderName, lastFilenameFound )
            if autoLoadBooks: osb.load() # Load and process the file
            return osb
        return numFound
    elif looksHopeful and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    OpenSongXMLBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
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
                    if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
                        foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'osx2', foundSubfiles )

        # See if there's an OS project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, tryFolderName, numLines=2 )
                if not firstLines or len(firstLines)<2: continue
                if not ( firstLines[0].startswith( '<?xml version="1.0"' ) or firstLines[0].startswith( "<?xml version='1.0'" ) ) \
                and not ( firstLines[0].startswith( '\ufeff<?xml version="1.0"' ) or firstLines[0].startswith( "\ufeff<?xml version='1.0'" ) ): # same but with BOM
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"OSB (unexpected) first line was {thisFilename!r} in {firstLines}" )
                    continue
                if not re.search( r'<bible[ >]', ''.join( firstLines[:2] ), re.IGNORECASE ): # Our own export has a name attribute
                    continue
            foundProjects.append( (tryFolderName, thisFilename,) )
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "OpenSongXMLBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            osb = OpenSongXMLBible( foundProjects[0][0], foundProjects[0][1] ) # Folder and filename
            if autoLoadBooks: osb.load() # Load and process the file
            return osb
        return numFound
# end of OpenSongXMLBibleFileCheck



def createOpenSongXML( BibleObject, outputFolder:Path, controlDict:dict, validationSchema:str|None=None ) -> tuple|bool:
    """
    Write the Bible object (with _processedLines) as a UTF-8 OpenSong XML file (plus a zipped copy)
        using the settings in the controlDict.
    Called by BibleWriter.toOpenSongXML (which does the set-up).

    The format is documented at http://www.opensong.org/home/file-formats (see the top of this module):
        <bible><b n="BookName"><c n="1"><v n="1">Text</v> (or <v n="3" t="4"> for a verse range).

    OpenSong only holds the plain verse text, so headings, introductions, footnotes and cross-references
        and character formatting are left out.
    Each verse becomes one v element, with any line or paragraph breaks inside the verse as newlines
        (as some OpenSong Bibles do for poetry).
    Book names are the short vernacular names from the Bible (as OpenSong displays them).

    Returns the validation result if there's a validationSchema, else True.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Running createOpenSongXML…" )
    if BibleOrgSysGlobals.debugFlag: assert BibleObject.books

    ignoredMarkers, unhandledMarkers, unhandledBooks = set(), set(), []
    lostCounts:dict[str,int] = defaultdict( int ) # Text that OpenSong can't hold, e.g., in chapter zero

    def writeOpenSongBook( writerObject, BBB:BookCode, bkData ) -> None:
        """
        Writes a book to the OpenSong XML writerObject.
        """
        if not any( entry.getMarker()=='c' for entry in bkData._processedLines ):
            logging.warning( f"toOpenSong: Can't write {BBB} OpenSong book because it has no chapters" )
            unhandledBooks.append( BBB )
            return

        haveOpenChapter, C = False, '-1' # C is -1 for the book introduction
        verse:list|None = None # [vnumber:int, endVNumber:int|None, parts:list[str], pendingBreak:bool]
        pendingPrefix:list[str] = [] # Text in a chapter before its first verse (put at the start of that verse)

        def flushVerse() -> None:
            nonlocal verse
            if verse is None: return
            verseText = ''.join( verse[2] ).strip() or '- - -' # Filler for an empty (untranslated) verse
            writerObject.writeLineOpenClose( 'v', verseText, [('n',verse[0])] if verse[1] is None else [('n',verse[0]),('t',verse[1])] )
            verse = None

        def appendToVerse( text:str ) -> None:
            """ Append the (clean) text to the current verse (with a newline if there was a break before it). """
            text = MULTIPLE_SPACES_RE.sub( ' ', OPENSONG_LEFTOVER_MARKER_RE.sub( '', text ) if '\\' in text else text ).strip() # There can be a double space where a note was
            if not text: return
            if verse is None:
                if haveOpenChapter and C != '0': pendingPrefix.append( BibleOrgSysGlobals.makeSafeXML( text ) )
                else: lostCounts['introduction text'] += 1
                return
            parts = verse[2]
            if parts:
                parts.append( '\n' if verse[3] else ' ' )
            verse[3] = False
            parts.append( BibleOrgSysGlobals.makeSafeXML( text ) )

        def markBreak() -> None:
            """ Remember a line or paragraph break (only written if more of the verse follows). """
            if verse is not None and verse[2]: verse[3] = True

        # OpenSong displays the book name so use a short (vernacular) one, e.g., from \\h or \\toc2 rather than \\toc1
        assumedNames = bkData.getAssumedBookNames()
        bookName = (bkData.getField( 'h' ) or bkData.getField( 'toc2' ) or (assumedNames[0] if assumedNames else None)
                    or bos_books_codes_py.get_english_name_nr( BBB ) or BBB).strip()
        writerObject.writeLineOpen( 'b', ('n',BibleOrgSysGlobals.makeSafeXML( VERSE_CHARACTER_MARKER_RE.sub( '', bookName ) )) ) # e.g., OET-LV Yō\sup ʼēl\sup*
        for processedBibleEntry in bkData._processedLines: # Process internal Bible data lines
            marker, text = processedBibleEntry.getMarker(), processedBibleEntry.getCleanText()
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker in ('v=','c#','vp#','c~','cp','ca','va'):
                continue # Just ignore added markers and alternative/published numbers — not needed here

            if marker == 'c':
                if not text.strip().isdigit():
                    logging.error( f"toOpenSong: Can't handle chapter number {text!r} in {BBB}" )
                    unhandledMarkers.add( marker )
                    continue
                flushVerse()
                if not int( text ): # OpenSong has no chapter zero
                    if not haveOpenChapter: C = '0'
                    else: logging.error( f"toOpenSong: Can't handle chapter zero after chapter {C} in {BBB}" ); unhandledMarkers.add( marker )
                    continue
                if pendingPrefix:
                    lostCounts['text after the last verse of a chapter'] += len( pendingPrefix ); pendingPrefix.clear()
                if haveOpenChapter: writerObject.writeLineClose( 'c' )
                C = str( int( text ) )
                writerObject.writeLineOpen( 'c', ('n',C) )
                haveOpenChapter = True
            elif marker == 'v':
                verseMatch = re.match( r'\s*(\d+)\s*(?:[-–—]\s*(\d+))?', text )
                if not verseMatch or not int( verseMatch.group(1) ):
                    logging.error( f"toOpenSong: Can't handle verse number {text!r} in {BBB} {C}" )
                    unhandledMarkers.add( marker )
                    continue
                vNumber = int( verseMatch.group(1) )
                endVNumber = int( verseMatch.group(2) ) if verseMatch.group(2) and int( verseMatch.group(2) ) > vNumber else None
                if verse is not None and verse[0] == vNumber: # e.g., verse 3b after 3a so it's still the same verse
                    if endVNumber: verse[1] = endVNumber
                    continue
                flushVerse()
                if C == '0': # OpenSong has no chapter zero so these verses are lost
                    lostCounts['chapter zero verse'] += 1
                    continue
                if not haveOpenChapter:
                    logging.error( f"toOpenSong: Verse {text!r} in {BBB} before any chapter so starting chapter 1" )
                    C = '1'
                    writerObject.writeLineOpen( 'c', ('n',C) )
                    haveOpenChapter = True
                verse = [vNumber, endVNumber, [' '.join( pendingPrefix )] if pendingPrefix else [], False]
                pendingPrefix.clear()
            elif marker in ('v~','p~'):
                if text: appendToVerse( text )
            elif marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('cl','pb','rem','b','nb','ib','ie',) \
            or marker[0] == 'i' or marker.startswith( ('mt','toc','sd') ) \
            or re.fullmatch( r'(ms|s)\d?|mr|sr|r|d|sp|qa|cd|lit', marker ):
                ignoredMarkers.add( marker ) # OpenSong has nowhere to put titles, headings, introductions, etc.
            elif marker in USFM_BIBLE_PARAGRAPH_MARKERS or marker == 'tr' or marker.startswith( ('z','q','li','pi','ph','mi') ):
                markBreak()
                if text: # Some paragraphs contain text, e.g., \\qd, table rows, or unknown \\z markers
                    appendToVerse( text )
                    if marker.startswith( 'z' ): unhandledMarkers.add( marker )
                elif marker.startswith( 'z' ): ignoredMarkers.add( marker )
            else: # An unknown marker so keep any text in the verse
                if text:
                    markBreak()
                    appendToVerse( text )
                unhandledMarkers.add( marker )
        flushVerse()
        if haveOpenChapter: writerObject.writeLineClose( 'c' )
        writerObject.writeLineClose( 'b' )
    # end of createOpenSongXML.writeOpenSongBook

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to OpenSong format…" )
    try: osOFn = controlDict['OpenSongOutputFilename']
    except KeyError: osOFn = 'Bible.osong'
    filename = BibleOrgSysGlobals.makeSafeFilename( osOFn )
    xw = MLWriter( filename, outputFolder )
    xw.setHumanReadable()
    xw.start()
    bibleName = controlDict.get( 'OpenSongBibleName' ) or BibleObject.getAName()
    if bibleName: xw.writeLineOpen( 'bible', ('n',BibleOrgSysGlobals.makeSafeXML( bibleName )) )
    else: xw.writeLineOpen( 'bible' )
    for BBB,bookData in BibleObject.books.items():
        writeOpenSongBook( xw, BBB, bookData )
    xw.writeLineClose( 'bible' )
    xw.close()

    if ignoredMarkers:
        logging.info( f"createOpenSongXML: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored createOpenSongXML markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logging.warning( f"createOpenSongXML: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toOpenSong markers were {unhandledMarkers}" )
    if unhandledBooks:
        logging.warning( f"createOpenSongXML: Unhandled books were {unhandledBooks}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled createOpenSongXML books were {unhandledBooks}" )
    if lostCounts:
        logging.warning( f"createOpenSongXML: OpenSong couldn't hold {dict(lostCounts)}" )

    # Now create a zipped version
    filepath = os.path.join( outputFolder, filename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} OpenSong file…" )
    zf = zipfile.ZipFile( filepath+'.zip', 'w', compression=zipfile.ZIP_DEFLATED )
    zf.write( filepath, filename )
    zf.close()

    if validationSchema: return xw.validate( validationSchema )
    if BibleOrgSysGlobals.verbosityLevel > 0 and BibleOrgSysGlobals.maxProcesses > 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  createOpenSongXML finished successfully." )
    return True
# end of createOpenSongXML



class OpenSongXMLBible( Bible ):
    """
    Class for reading, validating, and converting OpenSong Bible XML.
    """
    treeTag = 'bible'
    bookTag = 'b'
    chapterTag = 'c'
    verseTag = 'v'


    def __init__( self, sourceFolder, givenName, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the XML Bible file converter object.
        """
        # Setup and initialise the base class first
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"OpenSongXMLBible( {sourceFolder}, {givenName}, {encoding} )" )
        Bible.__init__( self )
        self.objectNameString = 'OpenSong XML Bible object'
        self.objectTypeString = 'OpenSong'

        # Now we can set our object variables
        self.sourceFolder, self.givenName, self.encoding = sourceFolder, givenName, encoding
        self.sourceFilepath =  os.path.join( self.sourceFolder, self.givenName )

        self.XMLTree = None # Will hold the XML data

        # Get the data tables that we need for proper checking
        #self.ISOLanguages = ISO_639_3_Languages().loadData()
        self.genericBOS = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"OpenSongXMLBible: File {self.sourceFilepath!r} is unreadable" )

        self.name = self.givenName
        #if self.name is None:
            #pass
    # end of OpenSongXMLBible.__init__


    def load( self ) -> None:
        """
        Load a single source XML file and load book elements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )
        self.XMLTree = ElementTree().parse( self.sourceFilepath )
        if BibleOrgSysGlobals.debugFlag: assert self.XMLTree # Fail here if we didn't load anything at all

        # Find the main (bible) container
        if self.XMLTree.tag.lower() == OpenSongXMLBible.treeTag: # Older BibleWriter exports used 'Bible'
            location = "XML file"
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, location, '4f6h' )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, location, '1wk8' )

            name = shortName = None
            for attrib,value in self.XMLTree.items():
                if attrib=="n":
                    name = value
                elif attrib=="sn":
                    shortName = value
                else: logging.warning( f"Unprocessed {value!r} attribute ({attrib}) in main element" ); countNotKeptAttribute( self.XMLTree, attrib )

            # Find the submain (book) containers
            self.numBookElements = len( self.XMLTree.findall( OpenSongXMLBible.bookTag ) )
            for element in self.XMLTree:
                if element.tag == OpenSongXMLBible.bookTag:
                    sublocation = "book in " + location
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation, 'g3g5' )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'd3f6' )
                    self.__validateAndExtractBook( element )
                elif element.tag == 'OT':
                    pass
                elif element.tag == 'NT':
                    pass
                else: logging.error( f"Expected to find {OpenSongXMLBible.bookTag!r} but got {element.tag!r}" )
        else: logging.error( f"Expected to load {OpenSongXMLBible.treeTag!r} but got {self.XMLTree.tag!r}" )
        self.doPostLoadProcessing()
    # end of OpenSongXMLBible.load


    def __validateAndExtractBook( self, book ) -> None:
        """
        Check/validate and extract book data from the given XML book record
            finding chapter subelements.
        """
        global BibleBooksNames

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Validating OpenSong XML book…" )

        # Process the div attributes first
        BBB = bookName = None
        for attrib,value in book.items():
            if attrib=="n":
                bookName = value
            else: logging.warning( f"Unprocessed {value!r} attribute ({attrib}) in book element" ); countNotKeptAttribute( book, attrib )
        if bookName:
            BBB = self.genericBOS.getBBBFromText( bookName ) # Booknames are usually in English
            if not BBB: # wasn't English
                if BibleBooksNames is None:
                    BibleBooksNames = BibleBooksNamesSystems().loadData()
                BBB = BibleBooksNames.getBBBFromText( bookName ) # Try non-English booknames
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bookName", bookName, BBB )
            if not BBB or BBB in self.books: # OpenSong only has the book names so guess from the book order (if it's a whole Bible or New Testament)
                bookIndex = list( self.XMLTree ).index( book ) if self.numBookElements == len( self.XMLTree ) else None
                if self.numBookElements == 66 and bookIndex is not None: BBB = self.genericBOS.getBookList()[bookIndex]
                elif self.numBookElements == 27 and bookIndex is not None: BBB = self.genericBOS.getBookList()[39+bookIndex]
                else: BBB = None
                if BBB in self.books: BBB = None
                if BBB: logging.warning( f"OpenSong load guessed {BBB} for book name {bookName!r} from the book order" )
            if BBB:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Validating {BBB} {bookName}…" )
                thisBook = BibleBook( self, BBB )
                thisBook.objectNameString = 'OpenSong XML Bible Book object'
                thisBook.objectTypeString = 'OpenSong'
                #thisBook.sourceFilepath = self.sourceFilepath
                USFMAbbreviation = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB )
                if not USFMAbbreviation:
                    logging.critical( f"Unable to find USFM abbreviation for '{BBB}'" )
                    if BibleOrgSysGlobals.strictCheckingFlag: assert False, "We want to stop here"
                    USFMAbbreviation = 'XXA'
                thisBook.addLine( 'id', f'{USFMAbbreviation.upper()} imported by {PROGRAM_NAME_VERSION}' )
                thisBook.addLine( 'h', bookName )
                thisBook.addLine( 'mt1', bookName )
                for element in book:
                    if element.tag == OpenSongXMLBible.chapterTag:
                        sublocation = f"chapter in {BBB}"
                        BibleOrgSysGlobals.checkXMLNoText( element, sublocation, 'j3jd' )
                        BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                        self.__validateAndExtractChapter( BBB, thisBook, element )
                    else: logging.error( f"Expected to find {OpenSongXMLBible.chapterTag!r} but got {element.tag!r}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Saving {BBB} into results…" )
                self.stashBook( thisBook )
            else: logging.error( f"OpenSong load doesn't recognize book name: {bookName!r}" ) # no BBB
        else: logging.error( "OpenSong load can't find a book name" ) # no bookName
    # end of OpenSongXMLBible.__validateAndExtractBook


    def __validateAndExtractChapter( self, BBB:BookCode, thisBook, chapter ) -> None:
        """
        Check/validate and extract chapter data from the given XML book record
            finding and saving chapter numbers and
            finding and saving verse elements.
        """

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Validating XML chapter…" )

        # Process the div attributes first
        chapterNumber = numVerses = None
        for attrib,value in chapter.items():
            if attrib=="n":
                chapterNumber = value
            elif attrib=="VERSES":
                numVerses = value
            else: logging.warning( f"Unprocessed {value!r} attribute ({attrib}) in chapter element" ); countNotKeptAttribute( chapter, attrib )
        if chapterNumber:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, 'c', chapterNumber )
            chapterNumber = chapterNumber.replace( 'of Solomon ', '' ) # Fix a mistake in the Chinese_SU module
            thisBook.addLine( 'c', chapterNumber )
        else: logging.error( f"Missing 'n' attribute in chapter element for {BBB}" )

        lastVerseNumber = None
        for element in chapter:
            if element.tag == OpenSongXMLBible.verseTag:
                sublocation = f"verse in {BBB} {chapterNumber}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'l5ks' )
                verseNumber = toVerseNumber = None
                for attrib,value in element.items():
                    if attrib=="n":
                        verseNumber = value
                    elif attrib=="t":
                        toVerseNumber = value
                    else: logging.warning( f"Unprocessed {value!r} attribute ({attrib}) in verse element" ); countNotKeptAttribute( element, attrib )
                if not verseNumber:
                    logging.error( f"Missing verse number in {sublocation}" ); continue
                if toVerseNumber and toVerseNumber != verseNumber: verseNumber = f'{verseNumber}-{toVerseNumber}'
                vText = element.text or ''
                for subelement in element:
                    sub2location = f"{subelement.tag} in {sublocation}"
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sub2location, 'ks03' )
                    subText = ''.join( subelement.itertext() )
                    if subelement.tag == 'i': vText += f'\\it {subText}\\it*'
                    else:
                        logging.error( f"Expected to find 'i' but got {subelement.tag!r} in {sublocation} (keeping its text)" )
                        vText += subText
                    vText += subelement.tail or ''
                vText = vText.strip()
                if verseNumber == lastVerseNumber: # Some OpenSong Bibles repeat the verse number for each poetry line
                    for textBit in vText.split( '\n' ):
                        if textBit.strip(): thisBook.addLine( 'q1', textBit.strip() )
                    continue
                lastVerseNumber = verseNumber
                if not vText:
                    logging.warning( f"{BBB} {chapterNumber}:{verseNumber} has no text" )
                    thisBook.addLine( 'v', verseNumber )
                elif '\n' in vText: # This is how some OpenSong Bibles represent poetry (or paragraphs)
                    for j, textBit in enumerate( vText.split( '\n' ) ):
                        textBit = textBit.strip()
                        if j==0:
                            thisBook.addLine( 'q1', '' )
                            thisBook.addLine( 'v', f'{verseNumber} {textBit}' if textBit else verseNumber )
                        elif textBit: thisBook.addLine( 'q1', textBit )
                else: # Just one verse line
                    thisBook.addLine( 'v', f'{verseNumber} {vText}' )
            else: logging.error( f"Expected to find {OpenSongXMLBible.verseTag!r} but got {element.tag!r}" )
    # end of OpenSongXMLBible.__validateAndExtractChapter
# end of OpenSongXMLBible class


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    #testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VerseViewXML/' ) # These are very similar
    testFolder = Path( '/srv/Bibles/OpenSong Bibles/' )
    single1 = ( "KJV.xmm", )
    single2 = ( "BIBLIA warszawska", )
    good = ( "KJV.xmm", "AMP.xmm", "Chinese_SU.xmm", "Contemporary English Version.xmm", "ESV", "MKJV", \
        "MSG.xmm", "NASB.xmm", "NIV", "NKJV.xmm", "NLT", "telugu.xmm", )
    nonEnglish = ( "BIBLIA warszawska", "Chinese Union Version Simplified.txt", "hun_karoli", "KNV_HU", "LBLA.xmm", \
        "Nowe Przymierze", "NVI.xmm", "NVI_PT", "PRT-IBS.xmm", "RV1960", "SVL.xmm", "UJPROT_HU", "vdc", \
        "Vietnamese Bible.xmm", )
    bad = ( "EPS99", )
    allOfThem = good + nonEnglish + bad


    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        resultA1 = OpenSongXMLBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA1", resultA1 )
        resultA2 = OpenSongXMLBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA2", resultA2 )
        resultA3 = OpenSongXMLBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA3", resultA3 )

        testSubfolder = os.path.join( testFolder, 'nrsv_update/' )
        resultB1 = OpenSongXMLBibleFileCheck( testSubfolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestB1", resultB1 )
        resultB2 = OpenSongXMLBibleFileCheck( testSubfolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestB2", resultB2 )
        resultB3 = OpenSongXMLBibleFileCheck( testSubfolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestB3", resultB3 )


    if 0:
        for j, testFilename in enumerate( allOfThem ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n\nOpnSng B{j+1}/ {testFilename}" )
            testFilepath = os.path.join( testFolder, testFilename )

            # Demonstrate the OpenSong XML Bible class
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Demonstrating the OpenSong XML Bible class…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test filepath is {testFilepath!r}" )
            xb = OpenSongXMLBible( testFolder, testFilename )
            xb.load() # Load and process the XML
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, xb ) # Just print a summary
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, xb.books['JDE']._processedLines )
            if 1: # Test verse lookup
                from BibleOrgSys.Reference import VerseReferences
                for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                                    ('OT','DAN','1','21'),
                                    ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                                    ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
                    (t, b, c, v) = reference
                    if t=='OT' and len(xb)==27: continue # Don't bother with OT references if it's only a NT
                    if t=='NT' and len(xb)==39: continue # Don't bother with NT references if it's only a OT
                    if t=='DC' and len(xb)<=66: continue # Don't bother with DC references if it's too small
                    svk = VerseReferences.SimpleVerseKey( b, c, v )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, svk.getShortText(), xb.getVerseText( svk ) )
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE and not xb: assert False, "We want to stop here" # if no books
# end of OpenSongXMLBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    #testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VerseViewXML/' ) # These are very similar
    testFolder = Path( '/srv/Bibles/OpenSong Bibles/' )
    single1 = ( "KJV.xmm", )
    single2 = ( "BIBLIA warszawska", )
    good = ( "KJV.xmm", "AMP.xmm", "Chinese_SU.xmm", "Contemporary English Version.xmm", "ESV", "MKJV", \
        "MSG.xmm", "NASB.xmm", "NIV", "NKJV.xmm", "NLT", "telugu.xmm", )
    nonEnglish = ( "BIBLIA warszawska", "Chinese Union Version Simplified.txt", "hun_karoli", "KNV_HU", "LBLA.xmm", \
        "Nowe Przymierze", "NVI.xmm", "NVI_PT", "PRT-IBS.xmm", "RV1960", "SVL.xmm", "UJPROT_HU", "vdc", \
        "Vietnamese Bible.xmm", )
    bad = ( "EPS99", )
    allOfThem = good + nonEnglish + bad


    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        resultA1 = OpenSongXMLBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA1", resultA1 )
        resultA2 = OpenSongXMLBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA2", resultA2 )
        resultA3 = OpenSongXMLBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA3", resultA3 )

        testSubfolder = os.path.join( testFolder, 'nrsv_update/' )
        resultB1 = OpenSongXMLBibleFileCheck( testSubfolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestB1", resultB1 )
        resultB2 = OpenSongXMLBibleFileCheck( testSubfolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestB2", resultB2 )
        resultB3 = OpenSongXMLBibleFileCheck( testSubfolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestB3", resultB3 )


    if 1:
        for j, testFilename in enumerate( allOfThem ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n\nOpnSng B{j+1}/ {testFilename}" )
            testFilepath = os.path.join( testFolder, testFilename )

            # Demonstrate the OpenSong XML Bible class
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Demonstrating the OpenSong XML Bible class…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test filepath is {testFilepath!r}" )
            xb = OpenSongXMLBible( testFolder, testFilename )
            xb.load() # Load and process the XML
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, xb ) # Just print a summary
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, xb.books['JDE']._processedLines )
            if 1: # Test verse lookup
                from BibleOrgSys.Reference import VerseReferences
                for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                                    ('OT','DAN','1','21'),
                                    ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                                    ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
                    (t, b, c, v) = reference
                    if t=='OT' and len(xb)==27: continue # Don't bother with OT references if it's only a NT
                    if t=='NT' and len(xb)==39: continue # Don't bother with NT references if it's only a OT
                    if t=='DC' and len(xb)<=66: continue # Don't bother with DC references if it's too small
                    svk = VerseReferences.SimpleVerseKey( b, c, v )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
                    try:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                            vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, svk.getShortText(), xb.getVerseText( svk ) )
                    except KeyError:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                            vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, svk.getShortText(), "KEY ERROR: Verse doesn't seem to exist!" )
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE and not xb: assert False, "We want to stop here" # if no books
# end of OpenSongXMLBible.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of OpenSongXMLBible.py
