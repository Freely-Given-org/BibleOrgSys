#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# ZefaniaXMLBible.py
#
# Module handling Zefania XML Bibles
#
# Copyright (C) 2013-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading Zefania XML Bibles:
    <?xml version="1.0" encoding="utf-8"?>
    <!--Nice Viewer for this file are found here-->     # May or may not have these editor lines
    <!--http://www.theword.gr-->
    <!--http://www.mybible.de-->
    <!--http://bgfdb.de/zefaniaxml/bml/-->
    <!--Visit the online documentation for Zefania XML Markup-->
    <XMLBIBLE xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="zef2005.xsd" version="2.0.1.18" status="v" biblename="King James Version" type="x-bible" revision="0">
    <INFORMATION>
        <title>King James Version</title>
        <creator></creator>
        <subject>The Holy Bible</subject>
        <description>In 1604, King James I of England authorized that a new translation of the Bible into English be started. It was finished in 1611, just 85 years after the first translation of the New Testament into English appeared (Tyndale, 1526). The Authorized Version, or King James Version, quickly became the standard for English-speaking Protestants. Its flowing language and prose rhythm has had a profound influence on the literature of the past 300 years.</description>
        <publisher>FREE BIBLE SOFTWARE GROUP</publisher>
        <contributors />
        <date>2009-01-23</date>
        <type>Bible</type>
        <format>Zefania XML Bible Markup Language</format>
        <identifier>kjv</identifier>
        <source>http://www.unboundbible.com/zips/index.cfm?lang=English</source>
        <language>ENG</language>
        <coverage>provide the Bible to the nations of the world</coverage>
        <rights>We believe that this Bible is found in the Public Domain.</rights>
    </INFORMATION>
    <BIBLEBOOK bnumber="1" bname="Genesis" bsname="Gen">
        <CHAPTER cnumber="1">
        <VERS vnumber="1">In the beginning God created the heaven and the earth.</VERS>
        <VERS vnumber="2">And the earth was without form, and void; and darkness was upon the face of the deep. And the Spirit of God moved upon the face of the waters.</VERS>

or

    <CHAPTER cnumber="3">
      <CAPTION vref="1">A Psalm of David, when he fled from Absalom his son.</CAPTION>
      <VERS vnumber="1">LORD, how are they increased that trouble me! many are they that rise up against me.</VERS>

or
      <VERS vnumber="3">to snap their bondsand fling their cords away? <BR art="x-nl" /></VERS>

CHANGELOG:
    2023-04-20 Allowed for up to five lines of XML comments before the '<XMLBIBLE'
    2023-10-11 Better handling of Strongs numbers
    2024-06-13 Work on making the class able to be pickled
    2026-04-08 Reduce some verbosity
    2026-05-09 Upgraded to bos_books_codes_py
    2026-12-15 Moved the (rewritten) Zefania XML export here from BibleWriter
    2026-12-15 Rewrote the chapter and verse loading (notes, cross-references, styles, breaks, captions and prologues)
"""
import logging
import os
import re
import zipfile
from datetime import datetime
from collections import defaultdict
from pathlib import Path
from xml.etree.ElementTree import ElementTree, ParseError, fromstring

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKept, countNotKeptAttribute
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Formats.OSISXMLBible import OSIS_NOTE_ELEMENTS, OSIS_NOTE_WRAPPERS, OSIS_WORD_MARKERS, OSIS_NOTE_MARKER_RE, \
                                    USFM_CHARACTER_MARKER_RE, USFM_TABLE_CELL_RE
from BibleOrgSys.InputOutput.MLWriter import MLWriter
from BibleOrgSys.Internals.InlineMarkup import ALTERNATE_NUMBER_RE, USFM_MILESTONE_RE, USFM_OPTIONAL_LINE_BREAK_RE, getNoteSubLabel, getStrongsNumbers, removeMilestonesAndAttributes
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS, InternalBibleExtraList
from BibleOrgSys.Internals.MalformedXML import keepWellFormedBooks
from BibleOrgSys.Reference.BibleReferences import BibleReferenceList, quietReferenceMessages
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_BIBLE_PARAGRAPH_MARKERS
import bos_books_codes_py
from BibleOrgSys.Reference.BookCode import BookCode

LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "ZefaniaBible"
PROGRAM_NAME = "Zefania XML Bible format handler"
PROGRAM_VERSION = '0.57'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA',) # Must be UPPERCASE
EXTENSION_TO_IGNORE = ( 'ASC', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'BBLX', 'BC', 'CCT', 'CSS', 'DOC', 'DTS', 'HTM','HTML',
                    'JAR', 'LDS', 'LOG', 'MYBIBLE', 'NT','NTX', 'ODT', 'ONT','ONTX', 'OSIS', 'OT','OTX', 'PDB',
                    'SAV', 'SAVE', 'STY', 'SSF', 'TXT', 'USFM', 'USFX', 'USX', 'VRS', 'YET', 'ZIP', ) # Must be UPPERCASE and NOT begin with a dot



def ZefaniaXMLBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | ZefaniaXMLBible | int | None':
    """
    Given a folder, search for Zefania XML Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number found.

    if autoLoad is true and exactly one Zefania Bible is found,
        returns the loaded ZefaniaXMLBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"ZefaniaXMLBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"ZefaniaXMLBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"ZefaniaXMLBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" ZefaniaXMLBibleFileCheck: Looking for files in given {givenFolderName}" )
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
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'ff', foundFiles )

    # See if there's an Zefania project here in this folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
            firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, givenFolderName, numLines=7 )
            if not firstLines or len(firstLines)<2: continue
            if not ( firstLines[0].startswith( '<?xml version="1.0"' ) or firstLines[0].startswith( "<?xml version='1.0'" ) ) \
            and not ( firstLines[0].startswith( '\ufeff<?xml version="1.0"' ) or firstLines[0].startswith( "\ufeff<?xml version='1.0'" ) ): # same but with BOM
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                    vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"ZB (unexpected) first line was {thisFilename!r} in {firstLines}" )
                continue
            if not firstLines[1].startswith( '<XMLBIBLE' ) \
            and not firstLines[2].startswith( '<XMLBIBLE' ) \
            and not firstLines[3].startswith( '<XMLBIBLE' ) \
            and not firstLines[4].startswith( '<XMLBIBLE' ) \
            and not firstLines[5].startswith( '<XMLBIBLE' ) \
            and not firstLines[6].startswith( '<XMLBIBLE' ) \
            and not firstLines[1].startswith( '<!--Nice Viewer' ) \
            and not firstLines[1].startswith( '<!--Builded with' ) \
            and not firstLines[1].startswith( '<!--For Programmers' ) \
            and not firstLines[1].startswith( '<!--Visit the' ) \
            and not firstLines[1].startswith( '<!--http://zefania' ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                    dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"ZefaniaXMLBibleFileCheck rejecting1 second line: {firstLines[1]}" )
                continue
        lastFilenameFound = thisFilename
        numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "ZefaniaXMLBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            ub = ZefaniaXMLBible( givenFolderName, lastFilenameFound )
            if autoLoadBooks: ub.load() # Load and process the file
            return ub
        return numFound
    elif looksHopeful and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    ZefaniaXMLBibleFileCheck: Looking for files in {tryFolderName}" )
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
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'fsf', foundSubfiles )

        # See if there's an Zefania project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, tryFolderName, numLines=7 )
                if not firstLines or len(firstLines)<2: continue
                if not ( firstLines[0].startswith( '<?xml version="1.0"' ) or firstLines[0].startswith( "<?xml version='1.0'" ) ) \
                and not ( firstLines[0].startswith( '\ufeff<?xml version="1.0"' ) or firstLines[0].startswith( "\ufeff<?xml version='1.0'" ) ): # same but with BOM
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"ZB (unexpected) first line was {thisFilename!r} in {firstLines}" )
                    continue
                if not firstLines[1].startswith( '<XMLBIBLE' ) \
                and not firstLines[2].startswith( '<XMLBIBLE' ) \
                and not firstLines[3].startswith( '<XMLBIBLE' ) \
                and not firstLines[4].startswith( '<XMLBIBLE' ) \
                and not firstLines[5].startswith( '<XMLBIBLE' ) \
                and not firstLines[6].startswith( '<XMLBIBLE' ) \
                and not firstLines[1].startswith( '<!--Nice Viewer' ) \
                and not firstLines[1].startswith( '<!--Builded with' ) \
                and not firstLines[1].startswith( '<!--For Programmers' ) \
                and not firstLines[1].startswith( '<!--Visit the' ) \
                and not firstLines[1].startswith( '<!--http://zefania' ):
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                        dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"ZefaniaXMLBibleFileCheck rejecting2 second line: {firstLines[1]}" )
                    continue
            foundProjects.append( (tryFolderName, thisFilename,) )
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "ZefaniaXMLBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            ub = ZefaniaXMLBible( foundProjects[0][0], foundProjects[0][1] ) # Folder and filename
            if autoLoadBooks: ub.load() # Load and process the file
            return ub
        return numFound
# end of ZefaniaXMLBibleFileCheck


XML_NAME_SPACE = "{http://www.w3.org/2001/XMLSchema-instance}"
TREE_TAG = 'XMLBIBLE'
INFO_TAG = 'INFORMATION'
BOOK_TAG = 'BIBLEBOOK'
CHAPTER_TAG = 'CHAPTER'
CAPTION_TAG = 'CAPTION'
DIV_TAG = 'DIV'
VERSE_TAG = 'VERS'
NOTE_TAG = 'NOTE'
STYLE_TAG = 'STYLE'
BREAK_TAG = 'BR'
GR_TAG = 'gr'
GRAM_TAG = 'GRAM'
SUP_TAG = 'SUP'
XREF_TAG = 'XREF'
REMARK_TAG = 'REMARK'
PROLOG_TAG = 'PROLOG'
MEDIA_TAG = 'MEDIA'

class ZefaniaXMLBible( Bible ):
    """
    Class for reading, validating, and converting ZefaniaXMLBible XML.
    """

    def __init__( self, sourceFileOrFolder, givenName, givenAbbreviation=None, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Zefania Bible object.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'Zefania XML Bible object'
        self.objectTypeString = 'Zefania'

        # Now we can set our object variables
        self.givenName, self.givenAbbreviation, self.encoding = givenName, givenAbbreviation, encoding
        if os.path.isfile( sourceFileOrFolder ):
            self.sourceFilepath = sourceFileOrFolder
        elif os.path.isdir( sourceFileOrFolder ):
            self.sourceFolder = sourceFileOrFolder
            self.sourceFilepath =  os.path.join( self.sourceFolder, self.givenName )
        else:
            raise FileNotFoundError( f"ZefaniaXMLBible: File {self.sourceFilepath} is invalid" )

        self.XMLTree = self.header = None # Will hold the XML data

        # Get the data tables that we need for proper checking
        #self.ISOLanguages = ISO_639_3_Languages().loadData()
        self.genericBOS = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.warning( f"ZefaniaXMLBible: File {self.sourceFilepath!r} is unreadable" )

        self.name, self.abbreviation = self.givenName, self.givenAbbreviation
    # end of ZefaniaXMLBible.__init__


    def loadBooks( self ) -> None:
        self.load()
    def load( self ) -> None:
        """
        Load a single source XML file and load book elements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )
        try: self.XMLTree = ElementTree().parse( self.sourceFilepath )
        except ParseError as err: # Leave out any malformed books (but still load the others)
            logging.critical( f"ZefaniaXMLBible: Malformed XML in {self.sourceFilepath}: {err}" )
            goodXML, problems = keepWellFormedBooks( self.sourceFilepath, rf'<{BOOK_TAG}\b[^>]*>' )
            for problem in problems: logging.critical( f"ZefaniaXMLBible: {problem}" )
            self.checkResultsDictionary['Load Errors'] = [f"Malformed XML in {self.sourceFilename}: {err}"] + problems
            if goodXML is None: return
            self.XMLTree = fromstring( goodXML )
        if BibleOrgSysGlobals.debugFlag: assert self.XMLTree # Fail here if we didn't load anything at all

        # Find the main (bible) container
        if self.XMLTree.tag == TREE_TAG:
            location = "Zefania XML file"
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, location, '4f6h' )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, location, '1wk8' )

            schema = name = status = BibleType = revision = version = lgid = None
            for attrib,value in self.XMLTree.items():
                if attrib == XML_NAME_SPACE + 'noNamespaceSchemaLocation':
                    schema = value
                elif attrib == "biblename":
                    name = value
                elif attrib == "lgid":
                    lgid = value # In italian.xml this is set to "german"
                elif attrib == "status":
                    status = value
                elif attrib == "type":
                    BibleType = value
                elif attrib == "revision":
                    revision = value
                elif attrib == 'version':
                    version = value
                else: logging.warning( f"Unprocessed {value!r} attribute ({attrib}) in main element" ); countNotKeptAttribute( self.XMLTree, attrib )
            if name: self.name = name
            if status: self.status = status
            if revision: self.revision = revision
            if version: self.version = version

            if self.XMLTree[0].tag == 'INFORMATION':
                self.header = self.XMLTree[0]
                self.XMLTree.remove( self.header )
                self.__validateAndExtractHeader()
            else: # Handle information records at the END of the file
                ix = len(self.XMLTree) - 1
                if self.XMLTree[ix].tag == 'INFORMATION':
                    self.header = self.XMLTree[ix]
                    self.XMLTree.remove( self.header )
                    self.__validateAndExtractHeader()

            # Find the submain (book) containers
            for element in self.XMLTree:
                if element.tag == BOOK_TAG:
                    sublocation = "book in " + location
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation, 'g3g5' )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'd3f6' )
                    self.__validateAndExtractBook( element )
                else: logging.error( f"Expected to find {BOOK_TAG!r} but got {element.tag!r}" )
        else: logging.error( f"Expected to load {TREE_TAG!r} but got {self.XMLTree.tag!r}" )
        self.doPostLoadProcessing()
        del self.XMLTree # There's no need to save this source file since we've fully processed it
    # end of ZefaniaXMLBible.load


    def __validateAndExtractHeader( self ) -> None:
        """
        Extracts information out of the header record, such as:
            <INFORMATION>
            <title>King James Version</title>
            <creator></creator>
            <subject>The Holy Bible</subject>
            <description>In 1604, King James I of England authorized that a new translation of the Bible into English be started. It was finished in 1611, just 85 years after the first translation of the New Testament into English appeared (Tyndale, 1526). The Authorized Version, or King James Version, quickly became the standard for English-speaking Protestants. Its flowing language and prose rhythm has had a profound influence on the literature of the past 300 years.</description>
            <publisher>FREE BIBLE SOFTWARE GROUP</publisher>
            <contributors />
            <date>2009-01-23</date>
            <type>Bible</type>
            <format>Zefania XML Bible Markup Language</format>
            <identifier>kjv</identifier>
            <source>http://www.unboundbible.com/zips/index.cfm?lang=English</source>
            <language>ENG</language>
            <coverage>provide the Bible to the nations of the world</coverage>
            <rights>We believe that this Bible is found in the Public Domain.</rights>
        </INFORMATION>
        """
        if BibleOrgSysGlobals.debugFlag: assert self.header
        location = 'Header'
        BibleOrgSysGlobals.checkXMLNoAttributes( self.header, location, 'j4j6' )
        BibleOrgSysGlobals.checkXMLNoText( self.header, location, 'sk4l' )
        BibleOrgSysGlobals.checkXMLNoTail( self.header, location, 'a2d4' )

        # TODO: We probably need to rationalise some of the self.xxx stores
        for element in self.header:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'header', element.tag )
            if element.tag == 'title':
                sublocation = f"title in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert element.text
                self.title = element.text
            elif element.tag == 'creator':
                sublocation = f"creator in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if element.text: self.creator = element.text
            elif element.tag == 'subject':
                sublocation = f"subject in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if element.text: self.subject = element.text
            elif element.tag == 'description':
                sublocation = f"description in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert element.text
                self.description = element.text
            elif element.tag == 'publisher':
                sublocation = f"publisher in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if element.text: self.publisher = element.text
            elif element.tag == 'contributors':
                sublocation = f"contributors in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if element.text: self.contributors = element.text
            elif element.tag == 'date':
                sublocation = f"date in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert element.text
                self.date = element.text
            elif element.tag == 'type':
                sublocation = f"type in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if element.text: self.documentType = element.text
            elif element.tag == 'format':
                sublocation = f"format in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert element.text
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert element.text == 'Zefania XML Bible Markup Language'
            elif element.tag == 'identifier':
                sublocation = f"identifier in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert element.text
                self.identifier = element.text
            elif element.tag == 'source':
                sublocation = f"source in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert element.text
                self.source = element.text
            elif element.tag == 'language':
                sublocation = f"language in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert element.text
                self.language = element.text
            elif element.tag == 'coverage':
                sublocation = f"coverage in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if element.text: self.coverage = element.text
            elif element.tag == 'rights':
                sublocation = f"rights in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if element.text: self.rights = element.text
            else: logging.error( f"Found unexpected {location!r} tag in {element.tag}" )
    # end of ZefaniaXMLBible.__validateAndExtractHeader


    def __validateAndExtractBook( self, book ) -> None:
        """
        Check/validate and extract book data from the given XML book record
            finding chapter subelements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"__validateAndExtractBook( ... )" )

        # Process the div attributes first
        BBB = bookName = bookShortName = bookNumber = None
        for attrib,value in book.items():
            if attrib=="bnumber":
                bookNumber = value
            elif attrib=="bname":
                bookName = value
            elif attrib=="bsname":
                bookShortName = value
            else: logging.error( f"Unprocessed {value!r} attribute ({attrib}) in book element" ); countNotKeptAttribute( book, attrib )
        if bookNumber and bookNumber.isdigit() and 1 <= int(bookNumber) <= 66:
            BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( int(bookNumber)
             )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                dPrint( 'Never', DEBUGGING_THIS_MODULE, f"Zefania got '{BBB}' from {bookNumber}" )
        if BBB is None and bookShortName: # BibleWriter uses OSIS book codes (which are less ambiguous than the names)
            try: BBB = bos_books_codes_py.osis_book_code_to_bos_book_code( bookShortName )
            except Exception: BBB = None
        if BBB is None:
            BBB1 = bos_books_codes_py.english_name_to_bos_book_code( bookName ) if bookName else None
            BBB2 = bos_books_codes_py.english_name_to_bos_book_code( bookShortName ) if bookShortName else None
            if BBB1 == BBB2: BBB = BBB1
            else:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                    dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Zefania got '{BBB1}' from '{bookName}' and '{BBB2}' from '{bookShortName}'" )
                if BBB1 and not BBB2: BBB = BBB1
                elif not BBB1 and BBB2: BBB = BBB2
                else: BBB = BBB2 # bookShortName is perhaps more reliable ???
            # logging.critical( "Unable to deduce which book is number={}, name={}, shortName={} -- ignoring it" \
            #                                                         .format( bookNumber, bookName, bookShortName ) )
        if BBB is None and bookName:
            BBB = self.genericBOS.getBBBFromText( bookName )

        if BBB:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Validating Zefania {BBB} {bookName=} {bookShortName=}…" )
            thisBook = BibleBook( self, BBB )
            thisBook.objectNameString = 'Zefania XML Bible Book object'
            thisBook.objectTypeString = 'Zefania'
            #thisBook.sourceFilepath = self.sourceFilepath
            if bookName and bookName.strip():
                for marker in ('h','toc2'): thisBook.addLine( marker, bookName.strip() )
            if bookShortName and bookShortName.strip(): thisBook.addLine( 'toc3', bookShortName.strip() )
            if bookName and bookName.strip(): thisBook.addLine( 'mt1', bookName.strip() )
            isFirstChapter = True
            for element in book:
                if element.tag == CHAPTER_TAG:
                    sublocation = f"chapter in {BBB}"
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation, 'j3jd' )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                    self.__validateAndExtractChapter( BBB, thisBook, element, isFirstChapter )
                    isFirstChapter = False
                else: logging.error( f"Expected to find {CHAPTER_TAG!r} but got {element.tag!r}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Saving {BBB} into results…" )
            self.stashBook( thisBook )
    # end of ZefaniaXMLBible.__validateAndExtractBook


    def __validateAndExtractChapter( self, BBB:BookCode, thisBook, chapter, isFirstChapter:bool=False ) -> None:
        """
        Check/validate and extract chapter data from the given XML book record
            finding and saving chapter numbers and
            finding and saving verse elements.

        CAPTION elements become section headings (or \\d in Psalms),
            PROLOG elements become the book introduction (or a chapter description after the first chapter),
            and chapter-level REMARK and XREF elements become notes at the end of their verse.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Validating {BBB} XML chapter…" )

        # Process the chapter attributes first
        chapterNumber = None
        for attrib,value in chapter.items():
            if attrib=="cnumber":
                chapterNumber = value
            else: logging.warning( f"Unprocessed {value!r} attribute ({attrib}) in chapter element" ); countNotKeptAttribute( chapter, attrib )
        if not chapterNumber: logging.error( f"Missing 'cnumber' attribute in chapter element for {BBB}" )
        location = f"{BBB} {chapterNumber}"

        # Chapter-level notes go at the end of their verse
        verseNotes:dict[str,list[str]] = defaultdict( list )
        for element in chapter:
            if element.tag in (REMARK_TAG, XREF_TAG):
                vRef = element.get( 'vref' )
                if vRef: verseNotes[vRef].append( self.__convertNote( BBB, element, f"{element.tag} in {location}:{vRef}" ) )
                else: logging.warning( f"Ignored {element.tag} without vref in {location}" ); countNotKept( 'captions and notes that don’t say which verse they belong to' )

        # A prologue in the first chapter is the book introduction (so it goes before the chapter number)
        if isFirstChapter:
            for element in chapter:
                if element.tag == PROLOG_TAG: self.__addPrologue( BBB, thisBook, element, f"prologue in {location}", 'intro' )
        if chapterNumber: thisBook.addLine( 'c', chapterNumber )

        for element in chapter:
            if element.tag == VERSE_TAG:
                self.__validateAndExtractVerse( BBB, chapterNumber, thisBook, element, verseNotes )
            elif element.tag == CAPTION_TAG: # Section headings and Psalm titles
                sublocation = f"caption in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'k5k8' )
                captionType = element.get( 'type' )
                for attrib,value in element.items():
                    if attrib not in ('vref','type','count','mscope'):
                        logging.warning( f"Unprocessed {value!r} attribute ({attrib}) in {sublocation}" )
                        countNotKeptAttribute( element, attrib )
                captionText = self.__convertMixedContent( BBB, element, sublocation, allowBreaks=False ).strip()
                if not captionText:
                    logging.warning( f"Empty {sublocation}" ); continue
                if captionType in ZEFANIA_CAPTION_TYPE_MARKERS: marker = ZEFANIA_CAPTION_TYPE_MARKERS[captionType]
                else:
                    if captionType: logging.warning( f"Unexpected {captionType!r} type in {sublocation}" )
                    marker = 'd' if BBB in ('PSA','PS2') else 's1'
                thisBook.addLine( marker, captionText )
            elif element.tag == PROLOG_TAG:
                if not isFirstChapter: self.__addPrologue( BBB, thisBook, element, f"prologue in {location}", 'chapter' )
            elif element.tag in (REMARK_TAG, XREF_TAG): pass # Already handled above
            elif element.tag == MEDIA_TAG: logging.warning( f"Ignored media element in {location}" ); countNotKept( 'media links' )
            else: logging.error( f"Expected to find {VERSE_TAG!r} but got {element.tag!r} in {location}" )
        for vRef in verseNotes: logging.warning( f"Lost {len(verseNotes[vRef])} chapter-level notes for missing verse {location}:{vRef}" )
    # end of ZefaniaXMLBible.__validateAndExtractChapter


    def __addPrologue( self, BBB:BookCode, thisBook, prologue, location:str, kind:str ) -> None:
        """
        Add the prologue (split into paragraphs at the BR elements) as introduction paragraphs (kind 'intro')
            or chapter description paragraphs (kind 'chapter').
        A paragraph that's just bold text is taken as an introduction section heading.
        """
        for paragraph in self.__splitAtBreaks( BBB, prologue, location ):
            paragraph = paragraph.strip()
            if not paragraph: continue
            if kind == 'chapter': thisBook.addLine( 'cd', paragraph ); continue
            headingMatch = re.fullmatch( r'\\bd ((?:(?!\\bd\*).)*)\\bd\*', paragraph )
            if headingMatch: thisBook.addLine( 'is1', headingMatch.group(1).strip() )
            else: thisBook.addLine( 'ip', paragraph )
    # end of ZefaniaXMLBible.__addPrologue


    def __validateAndExtractVerse( self, BBB:BookCode, chapterNumber:str, thisBook, verse, verseNotes:dict[str,list[str]] ) -> None:
        """
        Check/validate and extract verse data from the given XML verse element (with its mixed content).

        BR elements in the verse start a new paragraph (x-p) or line (x-nl),
            NOTE elements become footnotes, XREF elements become cross-references,
            and STYLE, SUP and gr (GRAM) elements become USFM character markers.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"Validating {BBB} C{chapterNumber} XML verse…" )

        location = f"verse in {BBB} {chapterNumber}"
        BibleOrgSysGlobals.checkXMLNoTail( verse, location, 'l5ks' )

        # Handle verse attributes
        verseNumber = endVerseNumber = None
        for attrib,value in verse.items():
            if attrib == 'vnumber':
                verseNumber = value
            elif attrib == 'enumber':
                endVerseNumber = value
            elif attrib not in ('aix','pfr','vg','ix'): logging.warning( f"Unprocessed {value!r} attribute ({attrib}) in verse element" ); countNotKeptAttribute( verse, attrib )
        if not verseNumber:
            logging.error( f"Missing vnumber in {location}" ); return
        location = f"{location}:{verseNumber}" # Get a better location description

        lines = self.__splitAtBreaks( BBB, verse, location, keepBreakTypes=True )
        if verseNumber in verseNotes: lines[-1] = (lines[-1][0], lines[-1][1] + ''.join( verseNotes.pop( verseNumber ) ))
        verseText = f'{verseNumber}-{endVerseNumber}' if endVerseNumber and endVerseNumber != verseNumber else verseNumber
        for n,(breakType,lineText) in enumerate( lines ):
            lineText = lineText.strip()
            if n == 0: thisBook.addLine( 'v', f'{verseText} {lineText}' if lineText else verseText )
            else: thisBook.addLine( 'p' if breakType == 'x-p' else 'm', lineText )
    # end of ZefaniaXMLBible.__validateAndExtractVerse


    def __splitAtBreaks( self, BBB:BookCode, element, location:str, keepBreakTypes:bool=False, nested:bool=False ) -> list:
        """
        Convert the mixed content of the element to USFM, starting a new part at each (top-level) BR element.

        Returns a list of strings, or if keepBreakTypes is set, a list of (breakType, text) tuples
            where the breakType of the first part is None.
        """
        parts:list[list] = [[None, cleanZefaniaText( element.text )]]
        for subelement in element:
            if subelement.tag == BREAK_TAG:
                BibleOrgSysGlobals.checkXMLNoText( subelement, f"break in {location}", 'c1d4' )
                parts.append( [subelement.get( 'art', 'x-nl' ), ''] )
            else: parts[-1][1] += self.__convertElement( BBB, subelement, location, nested=nested )
            parts[-1][1] += cleanZefaniaText( subelement.tail )
        return [tuple(part) for part in parts] if keepBreakTypes else [part[1] for part in parts]
    # end of ZefaniaXMLBible.__splitAtBreaks


    def __convertMixedContent( self, BBB:BookCode, element, location:str, allowBreaks:bool=True, nested:bool=False ) -> str:
        """
        Convert the mixed content (text and subelements) of the element to USFM text.
        """
        result = cleanZefaniaText( element.text )
        for subelement in element:
            if subelement.tag == BREAK_TAG and not allowBreaks: result += ' '
            else: result += self.__convertElement( BBB, subelement, location, nested )
            result += cleanZefaniaText( subelement.tail )
        return result
    # end of ZefaniaXMLBible.__convertMixedContent


    def __convertElement( self, BBB:BookCode, element, location:str, nested:bool ) -> str:
        """
        Convert a single subelement (not including its tail) to USFM text.

        nested is set if we're already inside a character marker (so nested markers need a +)
        """
        plus = '+' if nested else ''
        if element.tag == STYLE_TAG or element.tag == 'st':
            marker = getZefaniaStyleMarker( element.get('css'), element.get('id'), element.get('fs') )
            if marker is None:
                logging.warning( f"Unknown style css={element.get('css')!r} id={element.get('id')!r} fs={element.get('fs')!r} in {location}" )
                return self.__convertMixedContent( BBB, element, location, allowBreaks=False, nested=nested )
            return f'\\{plus}{marker} {self.__convertMixedContent( BBB, element, location, allowBreaks=False, nested=True )}\\{plus}{marker}*'
        if element.tag == SUP_TAG:
            return f'\\{plus}sup {self.__convertMixedContent( BBB, element, location, allowBreaks=False, nested=True )}\\{plus}sup*'
        if element.tag in (GR_TAG, GRAM_TAG):
            wordText = self.__convertMixedContent( BBB, element, location, allowBreaks=False, nested=True )
            strongsNumbers = (element.get('str') or '').split()
            morphology = (element.get('rmac') or '').strip().replace( '"', '' ) # Robinson's morphological analysis code, e.g., N-NSF
            if not (strongsNumbers or morphology) or not wordText.strip(): return wordText
            prefix = 'H' if bos_books_codes_py.is_old_testament_nr( BBB ) else 'G'
            strongs = ','.join( number if number[0] in 'HG' else prefix+number for number in strongsNumbers )
            attributes = ( [f'strong="{strongs}"'] if strongs else [] ) + ( [f'x-morph="robinson:{morphology}"'] if morphology else [] )
            return f"\\{plus}w {wordText}|{' '.join( attributes )}\\{plus}w*"
        if element.tag in (NOTE_TAG, XREF_TAG, REMARK_TAG):
            return self.__convertNote( BBB, element, f"{element.tag} in {location}" )
        if element.tag == DIV_TAG: # Seems to contain notes
            return ''.join( self.__convertNote( BBB, subelement, f"DIV in {location}" ) if subelement.tag == NOTE_TAG
                            else self.__convertElement( BBB, subelement, location, nested ) for subelement in element )
        if element.tag == BREAK_TAG: return ' '
        if element.tag == MEDIA_TAG:
            logging.warning( f"Ignored media element in {location}" )
            countNotKept( 'media links' )
            return ''
        logging.error( f"Unexpected {element.tag!r} element in {location} (keeping its text)" )
        return self.__convertMixedContent( BBB, element, location, allowBreaks=False, nested=nested )
    # end of ZefaniaXMLBible.__convertElement


    def __convertNote( self, BBB:BookCode, element, location:str ) -> str:
        """
        Convert a NOTE (or REMARK) element to a USFM footnote, or an XREF element to a USFM cross-reference.

        If an XREF has no text, it's made from its fscope or mscope attribute.
        """
        if element.tag == XREF_TAG:
            xrefText = self.__convertMixedContent( BBB, element, location, allowBreaks=False, nested=True ).strip()
            if not xrefText: xrefText = (element.get('fscope') or '').strip()
            if not xrefText and element.get('mscope'): xrefText = zefaniaScopeToText( element.get('mscope') )
            if not xrefText:
                logging.warning( f"Empty cross-reference in {location}" ); return ''
            return f'\\x - \\xt {xrefText}\\x*'
        noteText = ''.join( (' \\fp ' if breakType else '') + partText for breakType,partText in self.__splitAtBreaks( BBB, element, location, keepBreakTypes=True, nested=True ) ).strip()
        if not noteText: return ''
        return f'\\f + \\ft {noteText}\\f*'
    # end of ZefaniaXMLBible.__convertNote
# end of ZefaniaXMLBible class


ZEFANIA_CAPTION_TYPE_MARKERS = { 'x-h1':'ms1', 'x-h2':'s1', 'x-h3':'s2', 'x-h4':'s3', 'x-h5':'s4', 'x-h6':'s4', }
# CSS (lowercase, without spaces or a final semicolon) and old fs attribute values to USFM character markers
ZEFANIA_CSS_MARKERS = {
    'font-style:italic':'it', 'font-weight:bold':'bd', 'font-style:italic;font-weight:bold':'bdit', 'font-weight:bold;font-style:italic':'bdit',
    'font-variant:small-caps':'sc', 'color:#ff0000':'wj', 'color:red':'wj', 'font-style:normal;font-weight:normal':'no', 'font-style:normal':'no',
    'font-size:x-small;color:#8b8378':'add', 'vertical-align:super':'sup',
    }
ZEFANIA_FS_MARKERS = { 'italic':'it', 'bold':'bd', 'divineName':'nd', 'small-caps':'sc', 'illuminated':'wj', 'super':'sup',
                       'added':'add', 'emphasis':'em', 'underline':'em', 'normal':'no', 'speaker':'sp',
                       'wordsOfJesus':'wj', } # The last one is what BibleWriter uses for Haggai


def getZefaniaStyleMarker( css:str|None, idStyle:str|None, fs:str|None ) -> str|None:
    """
    Return the USFM character marker (without the backslash) for a Zefania STYLE element, or None if we don't know it.
    """
    if idStyle and idStyle.startswith( 'cl:' ):
        marker = ZEFANIA_FS_MARKERS.get( idStyle[3:] )
        if marker: return marker
    if css:
        marker = ZEFANIA_CSS_MARKERS.get( css.replace( ' ', '' ).lower().rstrip( ';' ) )
        if marker: return marker
    if fs: return ZEFANIA_FS_MARKERS.get( fs )
    return None
# end of getZefaniaStyleMarker


def cleanZefaniaText( text:str|None ) -> str:
    """
    Return the text with any newlines (and the indenting after them) replaced by single spaces.
    """
    if not text: return ''
    return re.sub( r'\s*\n\s*', ' ', text ) if '\n' in text else text
# end of cleanZefaniaText


def zefaniaScopeToText( mscope:str ) -> str:
    """
    Convert a Zefania TScope string, e.g., '3;19;9-10 5;24;19' into text references, e.g., 'LEV 19:9-10; DEU 24:19'.
    """
    references = []
    for scope in mscope.split():
        bits = scope.split( ';' )
        if len(bits) != 3: continue
        try: BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( int(bits[0]) )
        except Exception: BBB = bits[0]
        references.append( f'{BBB} {bits[1]}:{bits[2]}' )
    return '; '.join( references )
# end of zefaniaScopeToText


# Writing Zefania XML 2005 (see ExternalSchemas/zef2005.xsd)
ZEFANIA_ITALIC, ZEFANIA_BOLD = 'css="font-style:italic"', 'css="font-weight:bold"'
# USFM character markers to Zefania STYLE attributes -- other markers just keep their text
ZEFANIA_STYLE_ATTRIBUTES:dict[str,str] = {
    'add':ZEFANIA_ITALIC, 'addpn':ZEFANIA_ITALIC, 'it':ZEFANIA_ITALIC, 'em':ZEFANIA_ITALIC, 'sig':ZEFANIA_ITALIC,
    'tl':ZEFANIA_ITALIC, 'wl':ZEFANIA_ITALIC, 'bk':ZEFANIA_ITALIC, 'qt':ZEFANIA_ITALIC,
    'bd':ZEFANIA_BOLD, 'pl':ZEFANIA_BOLD, 'k':ZEFANIA_BOLD, 'bdit':'css="font-style:italic;font-weight:bold"',
    'sc':'css="font-variant:small-caps"', 'nd':'id="cl:divineName"', 'wj':'css="color:#FF0000"',
    'no':'css="font-style:normal;font-weight:normal"',
    }
ZEFANIA_NOTE_STYLE_ATTRIBUTES:dict[str,str] = { 'fq':ZEFANIA_ITALIC, 'fqa':ZEFANIA_ITALIC, 'fk':ZEFANIA_BOLD, } # Inside footnotes
ZEFANIA_SUPERSCRIPT_MARKERS = ('sup','ord','fv','fm',)
# The Zefania markup that the schema allows inside each element (gr is a substitute for GRAM)
ZEFANIA_ALLOWED_CHILDREN:dict[str,tuple[str,...]] = {
    'VERS':('STYLE','SUP','gr'), 'NOTE':('STYLE','SUP','gr'), 'CAPTION':('STYLE','SUP','gr'), 'PROLOG':('STYLE','SUP','gr'),
    'STYLE':('STYLE','SUP','gr'), 'SUP':('STYLE','gr'), 'gr':('gr','STYLE','SUP'), 'XREF':(),
    }
# How each kind of character markup is written (also used for Haggai XML with different values)
ZEFANIA_MARKUP:dict = {
    'word':'gr', # The element for \w words with Strong's numbers
    'superscript':('SUP','<SUP art="x-sup">','</SUP>'),
    'styles':{ marker:('STYLE',f'<STYLE {attributes}>','</STYLE>') for marker,attributes in ZEFANIA_STYLE_ATTRIBUTES.items() },
    'allowed':ZEFANIA_ALLOWED_CHILDREN,
    }
ZEFANIA_NOTE_MARKERS = set(OSIS_NOTE_ELEMENTS) | set(OSIS_NOTE_WRAPPERS) | {'fr','xo','xt','f','fe','x','ef','ex'}
ZEFANIA_NOTE_PLACEHOLDER = '' # Marks where a note goes while the character markers are converted
ZEFANIA_SCOPE_RE = re.compile( r'\d{1,3};\d{1,3};\d{1,3}(?:-\d{1,3})?' ) # TScope in the schema, e.g., 1;2;3-4


def escapeXMLText( rawText:str, escapeQuotes:bool=False ) -> str:
    """
    XML-escape the text (for element content, or attribute values if escapeQuotes is set).
    """
    rawText = rawText.replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
    return rawText.replace('"','&quot;') if escapeQuotes else rawText
# end of escapeXMLText


def convertUSFMCharacterMarkersToZefania( text:str, context:str='VERS', markup:dict|None=None ) -> str:
    """
    Convert the USFM character markers (including nested \\+ markers) in the (already XML-escaped) text
        into Zefania STYLE, SUP and gr elements.

    context is the Zefania element that the text will go into, e.g., 'VERS', 'CAPTION', 'NOTE' or 'XREF'.
        Inside a note, the note markers (e.g., \\fr, \\ft, \\xo, \\xt) are left for the note processing.
    Markers that Zefania doesn't have an element for (or that aren't allowed where they are)
        just keep their text.
    The ZEFANIA_NOTE_PLACEHOLDER character can't be inside an element
        so any open elements are closed before it and reopened after it.
    A closing marker without an opening one (e.g., \\wj spanning verses) is opened at the start of the text,
        and any unclosed markers are closed at the end.
    USFM attributes (after |) are dropped, except for the Strong's number on word markers.

    markup gives the elements to use (default ZEFANIA_MARKUP).
    """
    if '\\' not in text: return text
    if markup is None: markup = ZEFANIA_MARKUP
    wordTag = markup['word']
    if '\\*' in text: text = USFM_MILESTONE_RE.sub( '', text )
    output:list[str] = []
    openStack:list[list] = [] # [USFMMarker, ZefaniaTag, openString, closeString, outputIndexOfOpen]

    def getOpenClose( marker:str, parent:str ) -> tuple[str,str,str]:
        """ Returns the Zefania tag, open string, and close string for the marker when inside the parent element. """
        if marker in OSIS_WORD_MARKERS: tag, openString, closeString = wordTag, f'<{wordTag}>', f'</{wordTag}>' # The Strong's number is added when it's closed
        elif marker in ZEFANIA_SUPERSCRIPT_MARKERS: tag, openString, closeString = markup['superscript']
        elif marker in markup['styles']: tag, openString, closeString = markup['styles'][marker]
        else: return parent, '', '' # Just keep the text
        if tag not in markup['allowed'].get( parent, () ): return parent, '', ''
        return tag, openString, closeString

    def closeEntry( entry:list ) -> None:
        """ Append the close string, handling any USFM attributes in the element's content. """
        marker, tag, _openString, closeString, openIndex = entry
        content = ''.join( output[openIndex+1:] )
        strongsNumber = None
        if '|' in content: # USFM attributes, e.g., \w gracious|lemma="grace" strong="H1234"\w*
            content, attributes = content.rsplit( '|', 1 )
            del output[openIndex+1:]
            output.append( content )
            if (strongsNumbers := getStrongsNumbers( attributes )): strongsNumber = ' '.join( str( number ) for _language,number in strongsNumbers )
        if tag == wordTag and marker in OSIS_WORD_MARKERS and output[openIndex] == f'<{wordTag}>': # Not reopened after a note
            if strongsNumber: output[openIndex] = f'<{wordTag} str="{strongsNumber}">'
            else: output[openIndex], closeString = '', '' # No point in an empty gr element
        output.append( closeString )

    def appendText( textPiece:str ) -> None:
        """ Append the text, closing and reopening any open elements around notes. """
        if ZEFANIA_NOTE_PLACEHOLDER not in textPiece or not openStack:
            output.append( textPiece ); return
        bits = textPiece.split( ZEFANIA_NOTE_PLACEHOLDER )
        output.append( bits[0] )
        for bit in bits[1:]:
            for entry in reversed( openStack ): output.append( entry[3] )
            output.append( ZEFANIA_NOTE_PLACEHOLDER )
            for entry in openStack:
                entry[4] = len( output )
                output.append( entry[2] )
            output.append( bit )

    ix = 0
    for match in USFM_CHARACTER_MARKER_RE.finditer( text ):
        appendText( text[ix:match.start()] )
        ix = match.end()
        _plus, marker, terminator = match.groups()
        if context in ('NOTE','XREF') and marker in ZEFANIA_NOTE_MARKERS:
            output.append( match.group() ) # Leave the note markers for the note processing
            continue
        if terminator == '*': # A closing marker
            for stackIndex in range( len(openStack)-1, -1, -1 ):
                if openStack[stackIndex][0] == marker: break
            else: # No matching opening marker so open it at the start of the text
                _tag, openString, closeString = getOpenClose( marker, context )
                if not openStack: # Drop any USFM attributes
                    soFar = ''.join( output )
                    output[:] = [soFar.rsplit( '|', 1 )[0] if '|' in soFar else soFar]
                output.insert( 0, openString )
                for entry in openStack: entry[4] += 1
                output.append( closeString )
                continue
            while len(openStack) > stackIndex: closeEntry( openStack.pop() ) # Also closes anything still open inside it
        else: # An opening marker
            tag, openString, closeString = getOpenClose( marker, openStack[-1][1] if openStack else context )
            openStack.append( [marker, tag, openString, closeString, len(output)] )
            output.append( openString )
    appendText( text[ix:] )
    while openStack: closeEntry( openStack.pop() ) # Close any unclosed markers at the end of the text
    return ''.join( output )
# end of convertUSFMCharacterMarkersToZefania


def OSISRefToZefaniaScopes( osisRef:str ) -> list[str]:
    """
    Convert a (space-separated) OSIS reference list, e.g., 'Lev.19.9-Lev.19.10 Deut.24.19'
        into Zefania TScope strings (book number;chapter;verse(s)), e.g., ['3;19;9-10', '5;24;19'].

    References that don't fit (e.g., whole chapters or ranges across chapters) are left out.
    """
    scopes:list[str] = []
    for osisItem in osisRef.split():
        start, _hyphen, end = osisItem.partition( '-' )
        startBits = start.split( '.' )
        if len(startBits) != 3: continue
        try: bookNumber = bos_books_codes_py.get_reference_number( bos_books_codes_py.osis_book_code_to_bos_book_code( startBits[0] ) )
        except Exception: continue # Not a book that we know
        verseString = startBits[2]
        if end:
            endBits = end.split( '.' )
            if len(endBits) == 3 and endBits[:2] == startBits[:2]: verseString = f'{verseString}-{endBits[2]}'
            else: continue
        scope = f'{bookNumber};{startBits[1]};{verseString}'
        if ZEFANIA_SCOPE_RE.fullmatch( scope ): scopes.append( scope )
    return scopes
# end of OSISRefToZefaniaScopes


def createZefaniaXMLFile( BibleObject, outputFolderpath:Path, controlDict:dict, validationSchema:str|None=None ) -> tuple|bool:
    """
    Write the Bible object (with _processedLines) as a UTF-8 Zefania XML (2005) file (plus a zipped copy)
        using the settings in the controlDict.
    Called by BibleWriter.toZefaniaXML (which does the set-up).

    This format is roughly documented at http://de.wikipedia.org/wiki/Zefania_XML
        and at http://www.bgfdb.de/zefaniaxml/bml/
        and is defined by ExternalSchemas/zef2005.xsd.

    Each verse becomes one VERS element (with any paragraph and poetry line breaks as BR elements inside it),
        section headings and Psalm titles become CAPTION elements before the verse that follows them,
        book introductions become a PROLOG element in the first chapter,
        footnotes become NOTE elements and cross-references become XREF elements.

    Returns the validation result 3-tuple (intCode, logString, errorLogString) if there's a validationSchema, else True.
    """
    # Set-up our Bible reference system
    if 'PublicationCode' not in controlDict or controlDict['PublicationCode'] == 'GENERIC':
        BRL = BibleObject.genericBRL
    else:
        BRL = BibleReferenceList( BibleOrganisationalSystem( controlDict['PublicationCode'] ), BibleObject=None )

    ignoredMarkers, unhandledMarkers, unhandledBooks = set(), set(), []
    lostCounts:dict[str,int] = defaultdict( int ) # Things that Zefania can't hold, e.g., figures and footnotes in introductions
    toZefGlobals = { 'verseRef':'' }

    def writeHeader( writerObject ) -> None:
        """
        Writes the Zefania header to the Zefania XML writerObject.
        """
        writerObject.writeLineOpen( 'INFORMATION' )
        for controlName, fieldName in ( ('ZefaniaTitle','title'), ('ZefaniaSubject','subject'), ('ZefaniaDescription','description'),
                                        ('ZefaniaPublisher','publisher'), ('ZefaniaContributors','contributors'), ('ZefaniaIdentifier','identifier'),
                                        ('ZefaniaSource','source'), ('ZefaniaCoverage','coverage'), ):
            if controlDict.get( controlName ): writerObject.writeLineOpenClose( fieldName, escapeXMLText( controlDict[controlName] ) )
        writerObject.writeLineOpenClose( 'format', 'Zefania XML Bible Markup Language' )
        writerObject.writeLineOpenClose( 'date', datetime.now().date().isoformat() )
        writerObject.writeLineOpenClose( 'creator', 'BibleWriter.py' )
        writerObject.writeLineOpenClose( 'type', 'bible text' )
        for controlName, fieldName in ( ('ZefaniaLanguage','language'), ('ZefaniaRights','rights'), ):
            if controlDict.get( controlName ): writerObject.writeLineOpenClose( fieldName, escapeXMLText( controlDict[controlName] ) )
        writerObject.writeLineClose( 'INFORMATION' )
    # end of createZefaniaXMLFile.writeHeader

    def processNote( USFMnote:str, noteType:str ) -> str:
        """
        Return the Zefania XML for the footnote (noteType 'fn') or cross-reference (noteType 'xr').

        NOTE: The parameter here already has the \\f or \\x and the closing marker removed.

        \\f + \\fr 1:20 \\ft Su ka kaluwasan te Nawumi ‘keupianan,’ piru ka kaluwasan te Mara ‘masakit se geyinawa.’\\f* (Backslashes are shown doubled here)
            gives
        <NOTE type="x-studynote">Su ka kaluwasan te Nawumi ‘keupianan,’ piru ka kaluwasan te Mara ‘masakit se geyinawa.’</NOTE>
        \\x - \\xo 2:2: \\xt Lib 19:9-10; Diy 24:19.\\xt*
            gives
        <XREF mscope="3;19;9-10 5;24;19">Lib 19:9-10; Diy 24:19.</XREF>

        The \\fr and \\xo anchors are left out because the note is already inside its verse.
        XREF elements can't contain any markup so any character formatting is dropped.
        """
        context = 'NOTE' if noteType == 'fn' else 'XREF'
        parts = OSIS_NOTE_MARKER_RE.split( convertUSFMCharacterMarkersToZefania( escapeXMLText( USFMnote ), context ) ) # [caller, plus, marker, star, text, …]
        _caller, _space, leadingText = parts[0].lstrip().partition( ' ' ) # The note text might follow the caller directly (without \\ft)
        zefNote:list[str] = [leadingText] if leadingText else []
        haveOrigin = False
        scopes:list[str] = []

        openStack:list[tuple[str,str,bool]] = [] # (USFMMarker, ZefaniaCloseString, isWrapper)
        def closeTo( stackLength:int ) -> None:
            while len(openStack) > stackLength: zefNote.append( openStack.pop()[1] )

        for ix in range( 1, len(parts), 4 ):
            plus, marker, star, noteText = parts[ix:ix+4]
            if star: # A closing marker -- close it (and anything inside it) if it's open
                for stackIndex in range( len(openStack)-1, -1, -1 ):
                    if openStack[stackIndex][0] == marker: closeTo( stackIndex ); break
                if noteText: zefNote.append( noteText )
                continue
            if not plus: # Close the previous note content marker (but not any wrapper marker like \\fdc or \\xot)
                for stackIndex in range( len(openStack)-1, -1, -1 ):
                    if openStack[stackIndex][2]: closeTo( stackIndex+1 ); break
                else: closeTo( 0 )
            closeString = ''
            if marker in ('fr','xo'): # The anchor isn't needed (except for the a and b, etc. if there's more than one)
                zefNote.append( getNoteSubLabel( USFMnote, noteText, isFirst=not haveOrigin ) )
                haveOrigin = True
                openStack.append( (marker, '', False) )
                continue
            if marker == 'xt':
                if '|' in noteText: noteText = noteText.split( '|', 1 )[0] # Drop any USFM attributes, e.g., link-href
                refText = noteText.strip( ' ,;.' )
                with quietReferenceMessages(): osisRef = BRL.parseToOSIS( refText, toZefGlobals['verseRef'], defaultBBB=toZefGlobals['verseRef'].split()[0] if toZefGlobals['verseRef'] else None ) if refText and '&' not in refText and '<' not in refText else None
                if osisRef: scopes.extend( OSISRefToZefaniaScopes( osisRef ) )
            elif noteType == 'fn' and marker in ZEFANIA_NOTE_STYLE_ATTRIBUTES:
                zefNote.append( f'<STYLE {ZEFANIA_NOTE_STYLE_ATTRIBUTES[marker]}>' ); closeString = '</STYLE>'
            elif noteType == 'fn' and marker in ZEFANIA_SUPERSCRIPT_MARKERS:
                zefNote.append( '<SUP art="x-sup">' ); closeString = '</SUP>'
            elif noteType == 'fn' and marker == 'fp': # Another footnote paragraph
                zefNote.append( '<BR art="x-p"/>' )
            elif marker not in OSIS_NOTE_ELEMENTS and marker not in OSIS_NOTE_WRAPPERS: # Keep the text even though we don't know what to do with the marker
                logging.critical( f"toZefania: Unprocessed {marker!r} marker in {toZefGlobals['verseRef']} {'xref' if noteType=='xr' else 'footnote'} {USFMnote!r}" )
            openStack.append( (marker, closeString, marker in OSIS_NOTE_WRAPPERS) )
            zefNote.append( noteText )
        closeTo( 0 )
        noteContents = ''.join( zefNote ).strip()
        if '\\' in noteContents:
            logging.error( f"toZefania: Removed leftover backslashes from {toZefGlobals['verseRef']} {'xref' if noteType=='xr' else 'footnote'} {USFMnote!r}" )
            noteContents = noteContents.replace( '\\', '' )
        if not noteContents: return '' # e.g., an empty cross-reference (only a caller) in the source
        if noteType == 'fn': return f'<NOTE type="x-studynote">{noteContents}</NOTE>'
        # NOTE: Each scope ends with a space because the TScope pattern in zef2005.xsd ends with (\s|$)
        #           and $ isn't an anchor in XML Schema patterns (so it only matches a literal dollar sign)
        return f'<XREF mscope="{"".join( scope+" " for scope in scopes )}">{noteContents}</XREF>' if scopes else f'<XREF>{noteContents}</XREF>'
    # end of createZefaniaXMLFile.processNote

    def makeZefaniaText( text:str, extras:InternalBibleExtraList, context:str ) -> tuple[str,list[str]]:
        """
        Convert the BOS text (with its footnotes and cross-references) into Zefania XML for the context element,
            e.g., 'VERS', 'CAPTION' or 'PROLOG'.

        Returns the XML, and a list of any footnotes that aren't allowed in the context element.
        """
        pieces:list[str] = []
        notes:list[str] = []
        ix = 0
        for extra in (extras or ()):
            extraType, extraIndex, extraText, _cleanExtraText = extra
            if extraType in ('fn','xr'): note = processNote( extraText, extraType )
            elif extraType == 'fig': lostCounts['figure'] += 1; continue # Zefania has nowhere to put figures
            elif extraType == 'ww': # The attributes of a \\w word (which is just before the index)
                word, _bar, attributes = extraText.partition( '|' )
                strongsNumbers = getStrongsNumbers( attributes )
                wordStart = extraIndex - len(word)
                if strongsNumbers and word and wordStart >= ix and text[wordStart:extraIndex] == word:
                    pieces.append( escapeXMLText( text[ix:wordStart] ) )
                    pieces.append( f'<gr str="{' '.join( str( number ) for _language,number in strongsNumbers )}">{escapeXMLText(word)}</gr>' )
                    ix = extraIndex
                continue
            elif extraType in ('vp','str','sem'): continue # Nothing extra needed
            else:
                logging.error( f"toZefania: Unexpected {extraType!r} extra at {toZefGlobals['verseRef']}" )
                continue
            extraIndex = min( max( extraIndex, ix ), len(text) )
            pieces.append( escapeXMLText( text[ix:extraIndex] ) )
            pieces.append( ZEFANIA_NOTE_PLACEHOLDER )
            notes.append( note )
            ix = extraIndex
        pieces.append( escapeXMLText( text[ix:] ) )
        zefText = USFM_OPTIONAL_LINE_BREAK_RE.sub( ' ', ALTERNATE_NUMBER_RE.sub( r'(\3)', ''.join( pieces ) ) )
        zefText = USFM_TABLE_CELL_RE.sub( ' ', zefText ) # e.g., after a verse number that's in the middle of a table row
        zefText = convertUSFMCharacterMarkersToZefania( zefText, context )
        if '\\' in zefText:
            logging.error( f"toZefania: Removed leftover backslashes from {toZefGlobals['verseRef']} {context} {text!r}" )
            zefText = zefText.replace( '\\', '' )
        displacedNotes:list[str] = []
        if notes:
            bits = zefText.split( ZEFANIA_NOTE_PLACEHOLDER )
            if BibleObject.doExtraChecking: assert len(bits) == len(notes) + 1
            output = [bits[0]]
            for note, bit in zip( notes, bits[1:] ):
                if note.startswith( '<NOTE' ) and context != 'VERS': displacedNotes.append( note )
                else: output.append( note )
                output.append( bit )
            zefText = ''.join( output )
        return zefText, displacedNotes
    # end of createZefaniaXMLFile.makeZefaniaText

    def writeZefBook( writerObject, BBB:BookCode, bkData ) -> None:
        """
        Writes a book to the Zefania XML writerObject.
        """
        try: bookNumber = bos_books_codes_py.get_reference_number( BBB )
        except Exception: bookNumber = None
        if not bookNumber or not any( entry.getMarker()=='c' for entry in bkData._processedLines ):
            logging.warning( f"toZefania: Can't write {BBB} Zefania book because it has no {'chapters' if bookNumber else 'book number'}" )
            unhandledBooks.append( BBB )
            return
        OSISAbbrev = bos_books_codes_py.bos_to_osis_book_code( BBB )

        haveOpenChapter, C = False, '-1' # C is -1 for the book introduction
        prologParts:list[str] = [] # The book introduction (written in the first chapter)
        pendingCaptions:list[tuple[str,str|None]] = [] # Headings waiting for the following verse
        pendingPrefix:list[str] = [] # Notes (from headings) or text waiting for the following verse
        verse:list|None = None # [vnumber:int, enumber:int|None, parts:list[str], pendingBreak:str|None]
        prologVerseNumber = '' # For any verses in chapter zero
        lastVerseNumber = 1

        def flushVerse() -> None:
            nonlocal verse
            if verse is None: return
            verseText = ''.join( verse[2] ).strip() or '- - -' # Filler for an empty (untranslated) verse
            writerObject.writeLineOpenClose( 'VERS', verseText,
                    [('vnumber',verse[0])] if verse[1] is None else [('vnumber',verse[0]),('enumber',verse[1])] )
            verse = None

        def writeCaptions( vref:int ) -> None:
            for captionText, captionType in pendingCaptions:
                writerObject.writeLineOpenClose( 'CAPTION', captionText, [('vref',vref)] if captionType is None else [('vref',vref),('type',captionType)] )
            pendingCaptions.clear()

        def markBreak( breakType:str ) -> None:
            """ Remember a paragraph (x-p) or line (x-nl) break in the verse (only written if more of the verse follows). """
            if verse is not None and verse[2] and verse[3] != 'x-p': verse[3] = breakType

        def appendToVerse( zefText:str ) -> None:
            if not zefText: return
            if verse is None: pendingPrefix.append( zefText ); return # Text before the first verse of the chapter
            parts = verse[2]
            if verse[3]: parts.append( f'<BR art="{verse[3]}"/>' ); verse[3] = None
            elif parts and not parts[-1][-1:].isspace() and not zefText[:1].isspace(): parts.append( ' ' )
            parts.append( zefText )

        writerObject.writeLineOpen( 'BIBLEBOOK', [('bnumber',bookNumber), ('bname',escapeXMLText(bos_books_codes_py.get_english_name_nr(BBB),escapeQuotes=True))]
                                                    + ([('bsname',OSISAbbrev)] if OSISAbbrev else []) )
        for processedBibleEntry in bkData._processedLines: # Process internal Bible data lines
            marker, text, extras = processedBibleEntry.getMarker(), processedBibleEntry.getAdjustedText(), processedBibleEntry.getExtras()
            text, extras = removeMilestonesAndAttributes( text, extras )
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker=='v=':
                continue # Just ignore added markers — not needed here
            toZefGlobals['verseRef'] = f'{BBB} {C}:{verse[0] if verse else lastVerseNumber}'

            if marker == 'c':
                if not text.strip().isdigit():
                    logging.error( f"toZefania: Can't handle chapter number {text!r} in {BBB}" )
                    unhandledMarkers.add( marker )
                    continue
                if not int( text ): # Zefania has no chapter zero so treat it as part of the introduction
                    if not haveOpenChapter: C = '0'
                    else: logging.error( f"toZefania: Can't handle chapter zero after chapter {C} in {BBB}" ); unhandledMarkers.add( marker )
                    continue
                flushVerse()
                if haveOpenChapter: writerObject.writeLineClose( 'CHAPTER' )
                C = str( int( text ) )
                writerObject.writeLineOpen( 'CHAPTER', ('cnumber',C) )
                haveOpenChapter = True
                if prologParts:
                    writerObject.writeLineOpenClose( 'PROLOG', '<BR art="x-p"/>'.join( prologParts ), ('vref','1') )
                    prologParts.clear()
            elif marker == 'v':
                verseMatch = re.match( r'\s*(\d+)\s*(?:[-–—]\s*(\d+))?', text )
                if not verseMatch or not int( verseMatch.group(1) ):
                    logging.error( f"toZefania: Can't handle verse number {text!r} in {BBB} {C}" )
                    unhandledMarkers.add( marker )
                    continue
                vNumber = int( verseMatch.group(1) )
                eNumber = int( verseMatch.group(2) ) if verseMatch.group(2) and int( verseMatch.group(2) ) > vNumber else None
                if verse is not None and verse[0] == vNumber: # e.g., verse 3b after 3a so it's still the same VERS
                    if eNumber: verse[1] = eNumber
                    continue
                if C == '0': # Zefania has no chapter zero so keep the verse number in the introduction
                    prologVerseNumber = f'<SUP art="x-sup">{escapeXMLText(text)}</SUP> '
                    continue
                flushVerse()
                if not haveOpenChapter:
                    logging.error( f"toZefania: Verse {text!r} in {BBB} before any chapter so starting chapter 1" )
                    C = '1'
                    writerObject.writeLineOpen( 'CHAPTER', ('cnumber',C) )
                    haveOpenChapter = True
                writeCaptions( vNumber )
                verse = [vNumber, eNumber, list(pendingPrefix), None]
                pendingPrefix.clear()
                lastVerseNumber = vNumber
            elif marker in ('v~','p~'):
                zefText, displacedNotes = makeZefaniaText( text, extras, 'PROLOG' if C in ('-1','0') else 'VERS' )
                if C in ('-1','0'): # In chapter zero
                    if displacedNotes: lostCounts['introduction footnote'] += len( displacedNotes )
                    if zefText: prologParts.append( prologVerseNumber + zefText ); prologVerseNumber = ''
                else: appendToVerse( zefText )
            elif marker == 'c~': # Text after the chapter number, e.g., \\ca 53\\ca*
                remainingText = re.sub( r'\\c[ap] .*?\\c[ap]\*', '', text ).strip()
                if remainingText:
                    logging.error( f"toZefania: {BibleObject.abbreviation} lost text after chapter number in {BBB} {C} {remainingText!r}" )
                    unhandledMarkers.add( marker )
                else: ignoredMarkers.add( marker )

            elif marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('c#','cl','cp','ca','va','vp#','pb','ie','ib','rem','iex',) \
            or marker.startswith( ('mt','imte','toc','sd') ):
                ignoredMarkers.add( marker ) # Zefania has nowhere to put these (and some are in the book attributes)
            elif marker[0] == 'i': # The book introduction
                zefText, displacedNotes = makeZefaniaText( text, extras, 'PROLOG' )
                if displacedNotes: lostCounts['introduction footnote'] += len( displacedNotes )
                if zefText: prologParts.append( f'<STYLE {ZEFANIA_BOLD}>{zefText}</STYLE>' if marker.startswith( ('imt','is','iot') ) else zefText )
            elif re.fullmatch( r'(ms|s)\d?|mr|sr|r|d|sp|qa|cd', marker ): # Headings
                zefText, displacedNotes = makeZefaniaText( text, extras, 'CAPTION' )
                pendingPrefix.extend( displacedNotes ) # Put any footnotes at the start of the following verse
                if zefText:
                    captionType = 'x-h1' if marker.startswith('ms') else f'x-h{min(int(marker[1:] or 1)+1,6)}' if marker[0]=='s' and marker not in ('sr','sp') else None
                    if C in ('-1','0'): prologParts.append( f'<STYLE {ZEFANIA_BOLD}>{zefText}</STYLE>' )
                    else: pendingCaptions.append( (zefText, captionType) )
            elif marker in USFM_BIBLE_PARAGRAPH_MARKERS or marker in ('b','nb','tr') or marker.startswith( ('z','q','li','pi','ph','mi') ):
                if marker != 'nb':
                    markBreak( 'x-nl' if marker[0]=='q' or marker.startswith( ('li','ph','tr') ) else 'x-p' )
                if text or extras: # Some paragraphs contain text, e.g., \\qd, \\lit, table rows, or unknown \\z markers
                    if marker == 'tr': text = USFM_TABLE_CELL_RE.sub( lambda cellMatch: ' '*len(cellMatch.group()), text ) # Keep the same length for the notes
                    zefText, displacedNotes = makeZefaniaText( text, extras, 'PROLOG' if C in ('-1','0') else 'VERS' )
                    if marker == 'tr': zefText = re.sub( '  +', ' ', zefText ).strip()
                    if C in ('-1','0'):
                        if displacedNotes: lostCounts['introduction footnote'] += len( displacedNotes )
                        if zefText: prologParts.append( zefText )
                    else: appendToVerse( zefText )
                    if marker.startswith( 'z' ): unhandledMarkers.add( marker )
                elif marker.startswith( 'z' ): ignoredMarkers.add( marker )
            else: # An unknown marker so keep any text as a separate paragraph
                if text or extras:
                    markBreak( 'x-p' )
                    zefText, displacedNotes = makeZefaniaText( text, extras, 'PROLOG' if C in ('-1','0') else 'VERS' )
                    if C in ('-1','0'):
                        if displacedNotes: lostCounts['introduction footnote'] += len( displacedNotes )
                        if zefText: prologParts.append( zefText )
                    else: appendToVerse( zefText )
                unhandledMarkers.add( marker )
        flushVerse()
        if pendingCaptions: writeCaptions( lastVerseNumber ) # e.g., a heading at the end of the book
        if pendingPrefix:
            logging.warning( f"toZefania: Lost {len(pendingPrefix)} notes or text at the end of {BBB}" )
            lostCounts['note or text at end of book'] += len( pendingPrefix )
        if haveOpenChapter: writerObject.writeLineClose( 'CHAPTER' )
        writerObject.writeLineClose( 'BIBLEBOOK' )
    # end of createZefaniaXMLFile.writeZefBook

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to Zefania format…" )
    try: zOFn = controlDict['ZefaniaOutputFilename']
    except KeyError: zOFn = 'Bible.zef'
    filename = BibleOrgSysGlobals.makeSafeFilename( zOFn )
    xw = MLWriter( filename, outputFolderpath )
    xw.setHumanReadable()
    xw.start()
    try: zBN = controlDict['ZefaniaBibleName']
    except KeyError: zBN = 'ExportedBible'
    xw.writeLineOpen( 'XMLBIBLE', [('xmlns:xsi',"http://www.w3.org/2001/XMLSchema-instance"), ('xsi:noNamespaceSchemaLocation','zef2005.xsd'),
                                    ('biblename',escapeXMLText(zBN,escapeQuotes=True)), ('type','x-bible') ] )
    writeHeader( xw )
    for BBB,bookData in BibleObject.books.items():
        writeZefBook( xw, BBB, bookData )
    xw.writeLineClose( 'XMLBIBLE' )
    xw.close()

    if ignoredMarkers:
        logging.info( f"toZefania: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored toZefania markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logging.warning( f"toZefania: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toZefania markers were {unhandledMarkers}" )
    if unhandledBooks:
        logging.warning( f"toZefania: Unhandled books were {unhandledBooks}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toZefania books were {unhandledBooks}" )
    if lostCounts:
        logging.warning( f"toZefania: Zefania couldn't hold {dict(lostCounts)}" )

    # Now create a zipped version
    filepath = os.path.join( outputFolderpath, filename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} Zefania file…" )
    zf = zipfile.ZipFile( filepath+'.zip', 'w', compression=zipfile.ZIP_DEFLATED )
    zf.write( filepath, filename )
    zf.close()

    if validationSchema: validationResult = xw.validate( validationSchema ) # Returns a 3-tuple: intCode, logString, errorLogString
    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toZefaniaXML finished successfully." )
    if validationSchema: return validationResult # Returns a 3-tuple: intCode, logString, errorLogString
    return True
# end of createZefaniaXMLFile


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ZefaniaTest/' )
        #testFolder = Path( '/srv/Bibles/Zefania modules/' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Z TestA1", ZefaniaXMLBibleFileCheck( testFolder ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Z TestA2", ZefaniaXMLBibleFileCheck( testFolder, autoLoad=True ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Z TestA3", ZefaniaXMLBibleFileCheck( testFolder, autoLoadBooks=True ) )

    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # demo the file checking code
        testFolder = BiblesFolderpath.joinpath( 'Zefania modules/' )
        #testFolder = Path( '/srv/Bibles/Zefania modules/' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Z TestB1", ZefaniaXMLBibleFileCheck( testFolder ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Z TestB2", ZefaniaXMLBibleFileCheck( testFolder, autoLoad=True ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Z TestB3", ZefaniaXMLBibleFileCheck( testFolder, autoLoadBooks=True ) )

    if 1:
        testFolder = BiblesFolderpath.joinpath( 'Zefania modules/' )
        #testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ZefaniaTest/' )
        single = ( "kjv.xml", )
        good = ( "BWE_zefania.xml", "en_gb_KJV2000.xml", "Etheridge_zefania.xml", "kjv.xml", "OEB_zefania.xml", \
            'sf_elb_1871_original_NT_rev1.xml', 'sf_wycliffe.xml', 'ylt.xml')
        nonEnglish = ( "italian.xml", )
        bad = (  )
        allOfThem = good + nonEnglish + bad

        for j, testFilename in enumerate( allOfThem ): # Choose one of the above lists for testing
            testFilepath = os.path.join( testFolder, testFilename )

            # Demonstrate the XML Bible class
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nZ C{j+1}/ Demonstrating the Zefania Bible class…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test filepath is {testFilepath!r}" )
            zb = ZefaniaXMLBible( testFolder, testFilename )
            zb.load() # Load and process the XML
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, zb ) # Just print a summary
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, zb.books['JDE']._processedLines )
            if 1: # Test verse lookup
                from BibleOrgSys.Reference import VerseReferences
                for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                                    ('OT','DAN','1','21'),
                                    ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                                    ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
                    (t, b, c, v) = reference
                    if t=='OT' and len(zb)==27: continue # Don't bother with OT references if it's only a NT
                    if t=='NT' and len(zb)==39: continue # Don't bother with NT references if it's only a OT
                    if t=='DC' and len(zb)<=66: continue # Don't bother with DC references if it's too small
                    svk = VerseReferences.SimpleVerseKey( b, c, v )
                    if BibleOrgSysGlobals.verbosityLevel > 0:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
                        try: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, reference, svk.getShortText(), zb.getVerseText( svk ) )
                        except KeyError: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, testFilename, reference, "doesn't exist" )
            break

    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1:
        testFolder = BiblesFolderpath.joinpath( 'Zefania modules/' )
        fileList = []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if something.endswith( '.xml') and os.path.isfile( somepath ):
                fileList.append( something )

        for j, testFilename in enumerate( fileList ):
            testFilepath = os.path.join( testFolder, testFilename )

            # Demonstrate the XML Bible class
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nZ D{j+1}/ Demonstrating the Zefania Bible class…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test filepath is {testFilepath!r}" )
            zb = ZefaniaXMLBible( testFolder, testFilename )
            zb.load() # Load and process the XML
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, zb ) # Just print a summary
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, zb.books['JDE']._processedLines )
            if 1: # Test verse lookup
                from BibleOrgSys.Reference import VerseReferences
                for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                                    ('OT','DAN','1','21'),
                                    ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                                    ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
                    (t, b, c, v) = reference
                    if t=='OT' and len(zb)==27: continue # Don't bother with OT references if it's only a NT
                    if t=='NT' and len(zb)==39: continue # Don't bother with NT references if it's only a OT
                    if t=='DC' and len(zb)<=66: continue # Don't bother with DC references if it's too small
                    svk = VerseReferences.SimpleVerseKey( b, c, v )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
                    try: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, reference, svk.getShortText(), zb.getVerseText( svk ) )
                    except KeyError: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, testFilename, reference, "doesn't exist" )
            break
# end of ZefaniaXMLBible.briefDemo


def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ZefaniaTest/' )
        #testFolder = Path( '/srv/Bibles/Zefania modules/' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Z TestA1", ZefaniaXMLBibleFileCheck( testFolder ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Z TestA2", ZefaniaXMLBibleFileCheck( testFolder, autoLoad=True ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Z TestA3", ZefaniaXMLBibleFileCheck( testFolder, autoLoadBooks=True ) )

    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # demo the file checking code
        testFolder = BiblesFolderpath.joinpath( 'Zefania modules/' )
        #testFolder = Path( '/srv/Bibles/Zefania modules/' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Z TestB1", ZefaniaXMLBibleFileCheck( testFolder ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Z TestB2", ZefaniaXMLBibleFileCheck( testFolder, autoLoad=True ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Z TestB3", ZefaniaXMLBibleFileCheck( testFolder, autoLoadBooks=True ) )

    if 1:
        testFolder = BiblesFolderpath.joinpath( 'Zefania modules/' )
        #testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'ZefaniaTest/' )
        single = ( "kjv.xml", )
        good = ( "BWE_zefania.xml", "en_gb_KJV2000.xml", "Etheridge_zefania.xml", "kjv.xml", "OEB_zefania.xml", \
            'sf_elb_1871_original_NT_rev1.xml', 'sf_wycliffe.xml', 'ylt.xml')
        nonEnglish = ( "italian.xml", )
        bad = (  )
        allOfThem = good + nonEnglish + bad

        for j, testFilename in enumerate( allOfThem ): # Choose one of the above lists for testing
            testFilepath = os.path.join( testFolder, testFilename )

            # Demonstrate the XML Bible class
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nZ C{j+1}/ Demonstrating the Zefania Bible class…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test filepath is {testFilepath!r}" )
            zb = ZefaniaXMLBible( testFolder, testFilename )
            zb.load() # Load and process the XML
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, zb ) # Just print a summary
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, zb.books['JDE']._processedLines )
            if 1: # Test verse lookup
                from BibleOrgSys.Reference import VerseReferences
                for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                                    ('OT','DAN','1','21'),
                                    ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                                    ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
                    (t, b, c, v) = reference
                    if t=='OT' and len(zb)==27: continue # Don't bother with OT references if it's only a NT
                    if t=='NT' and len(zb)==39: continue # Don't bother with NT references if it's only a OT
                    if t=='DC' and len(zb)<=66: continue # Don't bother with DC references if it's too small
                    svk = VerseReferences.SimpleVerseKey( b, c, v )
                    if BibleOrgSysGlobals.verbosityLevel > 0:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
                        try: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, reference, svk.getShortText(), zb.getVerseText( svk ) )
                        except KeyError: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, testFilename, reference, "doesn't exist" )

    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1:
        testFolder = BiblesFolderpath.joinpath( 'Zefania modules/' )
        fileList = []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if something.endswith( '.xml') and os.path.isfile( somepath ):
                fileList.append( something )

        for j, testFilename in enumerate( fileList ):
            testFilepath = os.path.join( testFolder, testFilename )

            # Demonstrate the XML Bible class
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nZ D{j+1}/ Demonstrating the Zefania Bible class…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test filepath is {testFilepath!r}" )
            zb = ZefaniaXMLBible( testFolder, testFilename )
            zb.load() # Load and process the XML
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, zb ) # Just print a summary
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, zb.books['JDE']._processedLines )
            if 1: # Test verse lookup
                from BibleOrgSys.Reference import VerseReferences
                for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                                    ('OT','DAN','1','21'),
                                    ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                                    ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
                    (t, b, c, v) = reference
                    if t=='OT' and len(zb)==27: continue # Don't bother with OT references if it's only a NT
                    if t=='NT' and len(zb)==39: continue # Don't bother with NT references if it's only a OT
                    if t=='DC' and len(zb)<=66: continue # Don't bother with DC references if it's too small
                    svk = VerseReferences.SimpleVerseKey( b, c, v )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
                    try: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, reference, svk.getShortText(), zb.getVerseText( svk ) )
                    except KeyError: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, testFilename, reference, "doesn't exist" )
# end of ZefaniaXMLBible.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of ZefaniaXMLBible.py
