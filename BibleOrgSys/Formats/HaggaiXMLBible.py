#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# HaggaiXMLBible.py
#
# Module handling Haggai XML Bibles
#
# Copyright (C) 2013-2020 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading Haggai XML Bibles:
    <?xml version="1.0" encoding="utf-8"?>
    <XMLBIBLE xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="haggai_20130620.xsd" biblename="Elberfelder 1871" status="v" version="haggai_3.0.0.9.1" revision="0">
    <INFORMATION>
        <title>Elberfelder 1871</title>
        <creator>Stephan Kreutzer, Michael Ott, Michael Mustun, Markus Oehler, Thomas Laidler, Wolfgang Schultz, Hans Jürgen Herbst, Claas-Fridtjof Lisowski</creator>
        <description>Elberfelder-Bibel von 1871</description>
        <publisher>http://www.freie-bibel.de</publisher>
        <contributor>John Nelson Darby</contributor>
        <contributor>Julius Anton Eugen von Poseck</contributor>
        <contributor>Carl Friedrich Wilhelm Brockhaus</contributor>
        <contributor>Hermanus Cornelis Voorhoeve</contributor>
        <date>2013-08-03</date>
        <type>Text</type>
        <format>Haggai XML Bible Markup Language</format>
        <identifier>elberfelder_1871</identifier>
        <source>Elberfelder 1871, 3. durchgesehene Ausgabe NT</source>
        <language>de-DE</language>
        <coverage>Matthäus, Johannes 1, Apostelgeschichte 1-2, Hebräer, Jakobus</coverage>
        <rights>
        Gemeinfrei seit 1972-01-01.
        </rights>
    </INFORMATION>
    <BIBLEBOOK bnumber="40" bname="Matthäus">
        <CAPTION>Evangelium nach Matthäus.</CAPTION>
        <CHAPTER cnumber="1">
        <PARAGRAPH>
            <VERSE vnumber="1">Das Buch des Geschlechtes Jesu Christi, Sohnes Davids, Sohnes Abrahams.</VERSE>
        </PARAGRAPH>
        <PARAGRAPH>
            <VERSE vnumber="2">Abraham zeugte Isaak, Isaak aber zeugte Jakob, Jakob aber zeugte Juda und seine Brüder,</VERSE>
            <VERSE vnumber="3">Juda aber zeugte Phares und Zarah von der Thamar, Phares aber zeugte Hezron, Hezron aber zeugte Aram,</VERSE>
"""
from pathlib import Path
import logging
import os, sys
import re
import zipfile
from datetime import datetime
from collections import defaultdict
from xml.etree.ElementTree import ElementTree, ParseError
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKeptAttribute
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BookCode import BookCode
from BibleOrgSys.Formats.OSISXMLBible import OSIS_NOTE_ELEMENTS, OSIS_NOTE_WRAPPERS, OSIS_NOTE_MARKER_RE, USFM_TABLE_CELL_RE
from BibleOrgSys.Formats.ZefaniaXMLBible import escapeXMLText, convertUSFMCharacterMarkersToZefania, \
                                    ZEFANIA_NOTE_PLACEHOLDER, ZEFANIA_SUPERSCRIPT_MARKERS, getZefaniaStyleMarker, cleanZefaniaText
from BibleOrgSys.InputOutput.MLWriter import MLWriter
from BibleOrgSys.Internals.ExportStrongs import getOpenFields
from BibleOrgSys.Internals.InlineMarkup import ALTERNATE_NUMBER_RE, USFM_OPTIONAL_LINE_BREAK_RE, getNoteSubLabel, getStrongsNumbers, removeMilestonesAndAttributes
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS, InternalBibleExtraList
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_BIBLE_PARAGRAPH_MARKERS


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "HaggaiBible"
PROGRAM_NAME = "Haggai XML Bible format handler"
PROGRAM_VERSION = '0.44'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA',) # Must be UPPERCASE
EXTENSION_TO_IGNORE = ( 'ASC', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'BBLX', 'BC', 'CCT', 'CSS', 'DOC', 'DTS', 'HTM','HTML',
                    'JAR', 'LDS', 'LOG', 'MYBIBLE', 'NT','NTX', 'ODT', 'ONT','ONTX', 'OSIS', 'OT','OTX', 'PDB',
                    'SAV', 'SAVE', 'STY', 'SSF', 'TXT', 'USFM', 'USFX', 'USX', 'VRS', 'YET', 'ZIP', ) # Must be UPPERCASE and NOT begin with a dot



def HaggaiXMLBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | HaggaiXMLBible | int | None':
    """
    Given a folder, search for Haggai XML Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number found.

    if autoLoad is true and exactly one Haggai Bible is found,
        returns the loaded HaggaiXMLBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"HaggaiXMLBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"HaggaiXMLBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"HaggaiXMLBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" HaggaiXMLBibleFileCheck: Looking for files in given {givenFolderName}" )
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

    # See if there's an Haggai project here in this folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
            firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, givenFolderName, numLines=2 )
            if not firstLines or len(firstLines)<2: continue
            if not ( firstLines[0].startswith( '<?xml version="1.0"' ) or firstLines[0].startswith( "<?xml version='1.0'" ) ) \
            and not ( firstLines[0].startswith( '\ufeff<?xml version="1.0"' ) or firstLines[0].startswith( "\ufeff<?xml version='1.0'" ) ): # same but with BOM
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                    vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"HB (unexpected) first line was {thisFilename!r} in {firstLines}" )
                continue
            if 'haggai_' not in firstLines[1]: continue
        lastFilenameFound = thisFilename
        numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "HaggaiXMLBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            ub = HaggaiXMLBible( givenFolderName, lastFilenameFound )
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
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    HaggaiXMLBibleFileCheck: Looking for files in {tryFolderName}" )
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

        # See if there's an OS project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, tryFolderName, numLines=2 )
                if not firstLines or len(firstLines)<2: continue
                if not ( firstLines[0].startswith( '<?xml version="1.0"' ) or firstLines[0].startswith( "<?xml version='1.0'" ) ) \
                and not ( firstLines[0].startswith( '\ufeff<?xml version="1.0"' ) or firstLines[0].startswith( "\ufeff<?xml version='1.0'" ) ): # same but with BOM
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"HB (unexpected) first line was {thisFilename!r} in {firstLines}" )
                    continue
                if 'haggai_' not in firstLines[1]: continue
            foundProjects.append( (tryFolderName, thisFilename,) )
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "HaggaiXMLBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            ub = HaggaiXMLBible( foundProjects[0][0], foundProjects[0][1] ) # Folder and filename
            if autoLoadBooks: ub.load() # Load and process the file
            return ub
        return numFound
# end of HaggaiXMLBibleFileCheck



HAGGAI_PROLOG_TAG, HAGGAI_REMARK_TAG, HAGGAI_XREF_TAG, HAGGAI_GRAM_TAG = 'PROLOG', 'REMARK', 'XREF', 'GRAM'


class HaggaiXMLBible( Bible ):
    """
    Class for reading, validating, and converting HaggaiXMLBible XML.
    """
    XMLNameSpace = "{http://www.w3.org/2001/XMLSchema-instance}"
    treeTag = 'XMLBIBLE'
    infoTag = 'INFORMATION'
    bookTag = 'BIBLEBOOK'
    chapterTag = 'CHAPTER'
    captionTag = 'CAPTION'
    paragraphTag = 'PARAGRAPH'
    verseTag = 'VERSE'
    noteTag = 'NOTE'
    styleTag = 'STYLE'
    breakTag = 'BR'


    def __init__( self, sourceFolder, givenName, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Haggai Bible object.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'Haggai XML Bible object'
        self.objectTypeString = 'Haggai'

        # Now we can set our object variables
        self.sourceFolder, self.givenName, self.encoding = sourceFolder, givenName, encoding
        self.sourceFilepath =  os.path.join( self.sourceFolder, self.givenName )

        self.XMLTree = self.header = None # Will hold the XML data

        # Get the data tables that we need for proper checking
        #self.ISOLanguages = ISO_639_3_Languages().loadData()
        self.genericBOS = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"HaggaiXMLBible: File {self.sourceFilepath!r} is unreadable" )

        self.name = self.givenName
        #if self.name is None:
            #pass
    # end of HaggaiXMLBible.__init__


    def load( self ) -> None:
        """
        Load a single source XML file and load book elements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )
        try: self.XMLTree = ElementTree().parse( self.sourceFilepath )
        except ParseError as err:
            logging.critical( f"Loader parse error in xml file {self.givenName}: {sys.exc_info()[0]} {err}" )
            #loadErrors.append( f"Loader parse error in xml file {self.givenName}: {sys.exc_info()[0]} {err}" )
            #self.addPriorityError( 100, C, V, f"Loader parse error in xml file {self.givenName}: {err}" )
        if BibleOrgSysGlobals.debugFlag: assert self.XMLTree # Fail here if we didn't load anything at all

        # Find the main (bible) container
        if self.XMLTree.tag == HaggaiXMLBible.treeTag:
            location = "Haggai XML file"
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, location, '4f6h' )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, location, '1wk8' )

            schema = name = status = BibleType = revision = version = lgid = None
            for attrib,value in self.XMLTree.items():
                if attrib == HaggaiXMLBible.XMLNameSpace + 'noNamespaceSchemaLocation':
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
                if element.tag == HaggaiXMLBible.bookTag:
                    sublocation = "book in " + location
                    BibleOrgSysGlobals.checkXMLNoText( element, sublocation, 'g3g5' )
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'd3f6' )
                    self.__validateAndExtractBook( element )
                else: logging.error( f"Expected to find {HaggaiXMLBible.bookTag!r} but got {element.tag!r}" )
        else: logging.error( f"Expected to load {HaggaiXMLBible.treeTag!r} but got {self.XMLTree.tag!r}" )
        self.doPostLoadProcessing()
    # end of HaggaiXMLBible.load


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
            <format>Haggai XML Bible Markup Language</format>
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
                if BibleOrgSysGlobals.debugFlag: assert element.text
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
                if BibleOrgSysGlobals.debugFlag: assert element.text
                self.description = element.text
            elif element.tag == 'publisher':
                sublocation = f"publisher in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if element.text: self.publisher = element.text
            elif element.tag == 'contributor':
                sublocation = f"contributor in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'alj1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jjd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5gk78' )
                if element.text:
                    try: self.contributor = [ self.contributor, element.text ] # Put multiples into a list
                    except AttributeError: self.contributor = element.text # Must be the first (and possibly only) one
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
                if BibleOrgSysGlobals.debugFlag: assert element.text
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
                if BibleOrgSysGlobals.debugFlag: assert element.text
                if BibleOrgSysGlobals.debugFlag: assert element.text == 'Haggai XML Bible Markup Language'
            elif element.tag == 'identifier':
                sublocation = f"identifier in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if BibleOrgSysGlobals.debugFlag: assert element.text
                self.identifier = element.text
            elif element.tag == 'source':
                sublocation = f"source in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if BibleOrgSysGlobals.debugFlag: assert element.text
                self.source = element.text
            elif element.tag == 'language':
                sublocation = f"language in {location}"
                BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'j3jd' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '5g78' )
                if BibleOrgSysGlobals.debugFlag: assert element.text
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
    # end of HaggaiXMLBible.__validateAndExtractHeader


    def __validateAndExtractBook( self, book ) -> None:
        """
        Check/validate and extract book data from the given XML book record
            finding the book title (CAPTION), introduction (PROLOG) and chapter subelements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Validating XML book…" )

        # Process the book attributes first
        BBB = bookName = bookShortName = bookNumber = None
        for attrib,value in book.items():
            if attrib=="bnumber":
                bookNumber = value
            elif attrib=="bname":
                bookName = value
            elif attrib=="bsname":
                bookShortName = value
            else: logging.warning( f"Unprocessed {value!r} attribute ({attrib}) in book element" ); countNotKeptAttribute( book, attrib )
        if bookNumber and bookNumber.strip().isdigit():
            try: BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( int(bookNumber) )
            except Exception: BBB = None
            if BBB == 'UNK': BBB = None
        if BBB is None and bookShortName: # BibleWriter uses OSIS book codes
            try: BBB = bos_books_codes_py.osis_book_code_to_bos_book_code( bookShortName )
            except Exception: BBB = None
        if BBB is None and bookName:
            BBB = self.genericBOS.getBBBFromText( bookName )
        if not BBB:
            logging.warning( f"Unable to deduce which book is number={bookNumber}, name={bookName}, shortName={bookShortName} -- ignoring it" )
            return

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Validating {BBB} {bookName}…" )
        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'Haggai XML Bible Book object'
        thisBook.objectTypeString = 'Haggai'
        for element in book:
            tag = element.tag.upper() # The schema also allows lowercase names for some elements
            sublocation = f"{element.tag} in {BBB}"
            BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'kjh6' )
            if tag == HaggaiXMLBible.captionTag: # The book title (with any extra title lines after BR elements)
                for n,titleText in enumerate( self.__splitAtBreaks( BBB, element, sublocation ) ):
                    titleText = titleText.strip()
                    if titleText: thisBook.addLine( f'mt{min(n+1,4)}', titleText )
            elif tag == HAGGAI_PROLOG_TAG: self.__addPrologue( BBB, thisBook, element, sublocation, 'intro' )
            elif tag == HAGGAI_REMARK_TAG: self.__addRemark( BBB, thisBook, element, sublocation )
            elif tag == HaggaiXMLBible.chapterTag:
                BibleOrgSysGlobals.checkXMLNoText( element, sublocation, 'j3jd' )
                self.__validateAndExtractChapter( BBB, thisBook, element )
            else: logging.error( f"Expected to find {HaggaiXMLBible.chapterTag!r} but got {element.tag!r} in {BBB}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Saving {BBB} into results…" )
        self.stashBook( thisBook )
    # end of HaggaiXMLBible.__validateAndExtractBook


    def __validateAndExtractChapter( self, BBB:BookCode, thisBook, chapter ) -> None:
        """
        Check/validate and extract chapter data from the given XML chapter record
            finding and saving the chapter number and
            the paragraphs, verses, captions (section headings) and prologues (chapter descriptions).

        In the Psalms, the last caption before the first verse is taken as the Psalm title (\\d).
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Validating XML chapter…" )

        # Process the chapter attributes first
        chapterNumber = None
        for attrib,value in chapter.items():
            if attrib=="cnumber":
                chapterNumber = value
            else: logging.warning( f"Unprocessed {value!r} attribute ({attrib}) in chapter element" ); countNotKeptAttribute( chapter, attrib )
        if chapterNumber: thisBook.addLine( 'c', chapterNumber )
        else: logging.error( f"Missing 'cnumber' attribute in chapter element for {BBB}" )
        location = f"{BBB} {chapterNumber}"

        elements = list( chapter )
        titleIndex = None
        if BBB in ('PSA','PS2'):
            for ix,element in enumerate( elements ):
                tag = element.tag.upper()
                if tag == HaggaiXMLBible.captionTag: titleIndex = ix
                elif tag in (HaggaiXMLBible.paragraphTag, HaggaiXMLBible.verseTag): break
        for ix,element in enumerate( elements ):
            tag = element.tag.upper()
            sublocation = f"{element.tag} in {location}"
            BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'al1d' )
            if tag == HaggaiXMLBible.paragraphTag: self.__validateAndExtractParagraph( BBB, chapterNumber, thisBook, element )
            elif tag == HaggaiXMLBible.verseTag: self.__validateAndExtractVerse( BBB, chapterNumber, thisBook, element )
            elif tag == HaggaiXMLBible.captionTag: self.__addCaption( BBB, thisBook, element, sublocation, 'd' if ix==titleIndex else 's1' )
            elif tag == HAGGAI_PROLOG_TAG: self.__addPrologue( BBB, thisBook, element, sublocation, 'chapter' )
            elif tag in (HAGGAI_REMARK_TAG, HAGGAI_XREF_TAG): self.__addRemark( BBB, thisBook, element, sublocation )
            else: logging.error( f"Expected to find {HaggaiXMLBible.verseTag!r} but got {element.tag!r} in {location}" )
    # end of HaggaiXMLBible.__validateAndExtractChapter


    def __validateAndExtractParagraph( self, BBB:BookCode, chapterNumber:str, thisBook, paragraph ) -> None:
        """
        Check/validate and extract paragraph data from the given XML paragraph record
            starting a new paragraph and finding and saving the verse elements (and any captions, etc.).
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Validating XML paragraph…" )

        location = f"paragraph in {BBB} {chapterNumber}"
        BibleOrgSysGlobals.checkXMLNoAttributes( paragraph, location, 'brgw3' )
        BibleOrgSysGlobals.checkXMLNoText( paragraph, location, 'brgw3' )
        needParagraph = True
        for element in paragraph:
            tag = element.tag.upper()
            sublocation = f"{element.tag} in {location}"
            BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'k5k8' )
            if tag == HaggaiXMLBible.verseTag:
                if needParagraph: thisBook.addLine( 'p', '' ); needParagraph = False
                self.__validateAndExtractVerse( BBB, chapterNumber, thisBook, element )
                continue
            if tag == HaggaiXMLBible.captionTag: self.__addCaption( BBB, thisBook, element, sublocation, 's1' )
            elif tag == HAGGAI_PROLOG_TAG: self.__addPrologue( BBB, thisBook, element, sublocation, 'chapter' )
            elif tag in (HAGGAI_REMARK_TAG, HAGGAI_XREF_TAG): self.__addRemark( BBB, thisBook, element, sublocation ); continue
            else: logging.error( f"Expected to find {HaggaiXMLBible.verseTag!r} but got {element.tag!r} in {location}" ); continue
            needParagraph = True # After a caption or prologue, the verses need a new paragraph
    # end of HaggaiXMLBible.__validateAndExtractParagraph


    def __addCaption( self, BBB:BookCode, thisBook, caption, location:str, marker:str ) -> None:
        """
        Add a CAPTION element as a section heading (or Psalm title).
        """
        captionText = self.__convertMixedContent( BBB, caption, location, allowBreaks=False ).strip()
        if captionText: thisBook.addLine( marker, captionText )
        else: logging.warning( f"Empty {location}" )
    # end of HaggaiXMLBible.__addCaption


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
    # end of HaggaiXMLBible.__addPrologue


    def __addRemark( self, BBB:BookCode, thisBook, remark, location:str ) -> None:
        """
        Keep the text of a REMARK (or a cross-reference outside a verse) as a USFM comment line.
        """
        remarkText = cleanZefaniaText( ''.join( remark.itertext() ) ).strip()
        if remarkText:
            logging.info( f"Saved {location} as a comment" )
            thisBook.addLine( 'rem', remarkText )
    # end of HaggaiXMLBible.__addRemark


    def __validateAndExtractVerse( self, BBB:BookCode, chapterNumber:str, thisBook, verse ) -> None:
        """
        Check/validate and extract verse data from the given XML verse element (with its mixed content).

        BR elements in the verse start a new line,
            NOTE elements become footnotes (or cross-references if their type is crossReference),
            XREF elements become cross-references,
            and STYLE and GRAM elements become USFM character markers.
        A verse without a vnumber continues the previous verse.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "Validating XML verse…" )

        location = f"verse in {BBB} {chapterNumber}"
        verseNumber = None
        for attrib,value in verse.items():
            if attrib=="vnumber":
                verseNumber = value
            else: logging.warning( f"Unprocessed {value!r} attribute ({attrib}) in verse element" ); countNotKeptAttribute( verse, attrib )
        location = f"{location}:{verseNumber}" # Get a better location description

        for n,lineText in enumerate( self.__splitAtBreaks( BBB, verse, location ) ):
            lineText = lineText.strip()
            if n: thisBook.addLine( 'm', lineText )
            elif verseNumber: thisBook.addLine( 'v', f'{verseNumber} {lineText}' if lineText else verseNumber )
            elif lineText: thisBook.addLine( 'v~', lineText )
    # end of HaggaiXMLBible.__validateAndExtractVerse


    def __splitAtBreaks( self, BBB:BookCode, element, location:str, nested:bool=False, inNote:bool=False ) -> list[str]:
        """
        Convert the mixed content of the element to USFM, starting a new part at each (top-level) BR element.
        """
        parts:list[str] = [cleanZefaniaText( element.text )]
        for subelement in element:
            if subelement.tag.upper() == HaggaiXMLBible.breakTag: parts.append( '' )
            else: parts[-1] += self.__convertElement( BBB, subelement, location, nested, inNote )
            parts[-1] += cleanZefaniaText( subelement.tail )
        return parts
    # end of HaggaiXMLBible.__splitAtBreaks


    def __convertMixedContent( self, BBB:BookCode, element, location:str, allowBreaks:bool=True, nested:bool=False, inNote:bool=False ) -> str:
        """
        Convert the mixed content (text and subelements) of the element to USFM text.
        """
        result = cleanZefaniaText( element.text )
        for subelement in element:
            if subelement.tag.upper() == HaggaiXMLBible.breakTag and not allowBreaks: result += ' '
            else: result += self.__convertElement( BBB, subelement, location, nested, inNote )
            result += cleanZefaniaText( subelement.tail )
        return result
    # end of HaggaiXMLBible.__convertMixedContent


    def __convertElement( self, BBB:BookCode, element, location:str, nested:bool, inNote:bool=False ) -> str:
        """
        Convert a single subelement (not including its tail) to USFM text.

        nested is set if we're already inside a character marker (so nested markers need a +)
        inNote is set if we're already inside a note (so any notes inside it just keep their text)
        """
        tag = element.tag.upper() # The schema also allows lowercase names for some elements
        plus = '+' if nested else ''
        if tag == HaggaiXMLBible.styleTag:
            marker = getZefaniaStyleMarker( None, element.get('id'), element.get('fs') )
            if marker is None:
                logging.warning( f"Unknown style id={element.get('id')!r} fs={element.get('fs')!r} in {location}" )
                return self.__convertMixedContent( BBB, element, location, allowBreaks=False, nested=nested, inNote=inNote )
            return f'\\{plus}{marker} {self.__convertMixedContent( BBB, element, location, allowBreaks=False, nested=True, inNote=inNote )}\\{plus}{marker}*'
        if tag == HAGGAI_GRAM_TAG:
            wordText = self.__convertMixedContent( BBB, element, location, allowBreaks=False, nested=True, inNote=inNote )
            strongsNumbers = (element.get('str') or '').split()
            morphology = (element.get('rmac') or '').strip().replace( '"', '' ) # Robinson's morphological analysis code, e.g., N-NSF
            if not (strongsNumbers or morphology) or not wordText.strip(): return wordText
            prefix = 'H' if bos_books_codes_py.is_old_testament_nr( BBB ) else 'G'
            strongs = ','.join( number if number[0] in 'HG' else prefix+number for number in strongsNumbers )
            attributes = ( [f'strong="{strongs}"'] if strongs else [] ) + ( [f'x-morph="robinson:{morphology}"'] if morphology else [] )
            return f"\\{plus}w {wordText}|{' '.join( attributes )}\\{plus}w*"
        if tag in (HaggaiXMLBible.noteTag, HAGGAI_XREF_TAG, HAGGAI_REMARK_TAG):
            if inNote: return cleanZefaniaText( ''.join( element.itertext() ) ) # Notes in notes just keep their text
            return self.__convertNote( BBB, element, f"{element.tag} in {location}" )
        if tag == HaggaiXMLBible.breakTag: return ' '
        logging.error( f"Unexpected {element.tag!r} element in {location} (keeping its text)" )
        return self.__convertMixedContent( BBB, element, location, allowBreaks=False, nested=nested, inNote=inNote )
    # end of HaggaiXMLBible.__convertElement


    def __convertNote( self, BBB:BookCode, element, location:str ) -> str:
        """
        Convert a NOTE (or REMARK) element to a USFM footnote,
            or an XREF element or a NOTE type="crossReference" element to a USFM cross-reference.

        If an XREF has no text, it's made from its fscope attribute.
        """
        tag = element.tag.upper()
        if tag == HAGGAI_XREF_TAG or element.get('type') == 'crossReference':
            xrefText = cleanZefaniaText( ''.join( element.itertext() ) ).strip()
            if not xrefText:
                xrefText = ''.join( (xref.get('fscope') or '').strip() for xref in element.iter() if xref.tag.upper() == HAGGAI_XREF_TAG ).strip()
            if not xrefText:
                logging.warning( f"Empty cross-reference in {location}" ); return ''
            return f'\\x - \\xt {xrefText}\\x*'
        noteText = ' \\fp '.join( part.strip() for part in self.__splitAtBreaks( BBB, element, location, nested=True, inNote=True ) if part.strip() )
        if not noteText: return ''
        return f'\\f + \\ft {noteText}\\f*'
    # end of HaggaiXMLBible.__convertNote
# end of HaggaiXMLBible class



# Writing Haggai XML (see ExternalSchemas/haggai_20130620.xsd)
HAGGAI_ITALIC, HAGGAI_BOLD = ('STYLE','<STYLE fs="italic">','</STYLE>'), ('STYLE','<STYLE fs="bold">','</STYLE>')
# USFM character markers to Haggai STYLE elements -- other markers just keep their text
HAGGAI_STYLES:dict[str,tuple[str,str,str]] = {
    'add':HAGGAI_ITALIC, 'addpn':HAGGAI_ITALIC, 'it':HAGGAI_ITALIC, 'sig':HAGGAI_ITALIC, 'tl':HAGGAI_ITALIC, 'wl':HAGGAI_ITALIC, 'bk':HAGGAI_ITALIC, 'qt':HAGGAI_ITALIC,
    'em':('STYLE','<STYLE fs="emphasis">','</STYLE>'), 'bd':HAGGAI_BOLD, 'pl':HAGGAI_BOLD, 'k':HAGGAI_BOLD,
    'bdit':('STYLE','<STYLE fs="bold"><STYLE fs="italic">','</STYLE></STYLE>'),
    'sc':('STYLE','<STYLE fs="small-caps">','</STYLE>'), 'nd':('STYLE','<STYLE fs="divineName">','</STYLE>'),
    'wj':('STYLE','<STYLE id="cl:wordsOfJesus">','</STYLE>'), # Haggai has no colours, so use an external class
    'no':('STYLE','<STYLE fs="normal">','</STYLE>'),
    }
HAGGAI_NOTE_STYLES:dict[str,tuple[str,str]] = { 'fq':HAGGAI_ITALIC[1:], 'fqa':HAGGAI_ITALIC[1:], 'fk':HAGGAI_BOLD[1:], } # Inside footnotes
HAGGAI_MARKUP:dict = {
    'word':'GRAM', # The element for \\w words with Strong's numbers
    'superscript':('STYLE','<STYLE fs="super">','</STYLE>'),
    'styles':HAGGAI_STYLES,
    # The Haggai markup that the schema allows inside each element (STYLE can't contain GRAM)
    'allowed':{ 'VERSE':('STYLE','GRAM'), 'NOTE':('STYLE','GRAM'), 'PROLOG':('STYLE','GRAM'), 'CAPTION':('STYLE',),
                'STYLE':('STYLE',), 'GRAM':('STYLE',), 'XREF':(), },
    }
EMPTY_STYLE_RE = re.compile( r'<STYLE [^>]*></STYLE>' )
HAGGAI_IDENTIFIER_RE = re.compile( r'[a-zA-Z][a-zA-Z0-9_-]*' ) # UniqueIDText in the schema


def createHaggaiXMLFile( BibleObject, outputFolderpath:Path, controlDict:dict, validationSchema:str|None=None ) -> tuple|bool:
    """
    Write the Bible object (with _processedLines) as a UTF-8 Haggai XML file (plus a zipped copy)
        using the settings in the controlDict.
    Called by BibleWriter.toHaggaiXML (which does the set-up).

    This format is roughly documented at http://de.wikipedia.org/wiki/Haggai_XML
        and is defined by ExternalSchemas/haggai_20130620.xsd.

    Each verse becomes one VERSE element inside a PARAGRAPH element,
        with any line breaks (and paragraph breaks inside the verse) as BR elements.
    Section headings and Psalm titles become CAPTION elements (between the paragraphs),
        book titles become a CAPTION element in the book, book introductions become a PROLOG element in the book,
        footnotes become NOTE elements and cross-references become NOTE type="crossReference" elements containing an XREF.

    Returns the validation result 3-tuple (intCode, logString, errorLogString) if there's a validationSchema, else True.
    """
    ignoredMarkers, unhandledMarkers, unhandledBooks = set(), set(), []
    lostCounts:dict[str,int] = defaultdict( int ) # Things that Haggai can't hold, e.g., figures and footnotes in introductions
    toHagGlobals = { 'verseRef':'' }

    def writeHeader( writerObject ) -> None:
        """
        Writes the Haggai header to the Haggai XML writerObject (in the order that the schema documentation gives).
        """
        writerObject.writeLineOpen( 'INFORMATION' )
        for controlName, fieldName in ( ('HaggaiTitle','title'), ):
            if controlDict.get( controlName ): writerObject.writeLineOpenClose( fieldName, escapeXMLText( controlDict[controlName] ) )
        writerObject.writeLineOpenClose( 'creator', 'BibleWriter.py' )
        for controlName, fieldName in ( ('HaggaiDescription','description'), ('HaggaiPublisher','publisher'), ('HaggaiContributors','contributor'), ):
            if controlDict.get( controlName ): writerObject.writeLineOpenClose( fieldName, escapeXMLText( controlDict[controlName] ) )
        writerObject.writeLineOpenClose( 'date', datetime.now().date().isoformat() )
        writerObject.writeLineOpenClose( 'type', 'Text' ) # Fixed by the schema
        writerObject.writeLineOpenClose( 'format', 'Haggai XML Bible Markup Language' ) # Fixed by the schema
        if controlDict.get( 'HaggaiIdentifier' ): # Must start with a letter and only contain letters, digits, underlines and hyphens
            identifier = re.sub( r'[^a-zA-Z0-9_-]', '_', controlDict['HaggaiIdentifier'] ).lstrip( '0123456789_-' )
            if HAGGAI_IDENTIFIER_RE.fullmatch( identifier ): writerObject.writeLineOpenClose( 'identifier', identifier )
            else: logging.warning( f"toHaggai: Can't make an identifier from {controlDict['HaggaiIdentifier']!r}" )
        for controlName, fieldName in ( ('HaggaiSource','source'), ('HaggaiLanguage','language'), ('HaggaiCoverage','coverage'), ('HaggaiRights','rights'), ):
            if controlDict.get( controlName ): writerObject.writeLineOpenClose( fieldName, escapeXMLText( controlDict[controlName] ) )
        writerObject.writeLineClose( 'INFORMATION' )
    # end of createHaggaiXMLFile.writeHeader

    def processNote( USFMnote:str, noteType:str ) -> str:
        """
        Return the Haggai XML for the footnote (noteType 'fn') or cross-reference (noteType 'xr').

        NOTE: The parameter here already has the \\f or \\x and the closing marker removed.

        \\f + \\fr 1:20 \\ft Su ka kaluwasan te Nawumi ‘keupianan.’\\f* (Backslashes are shown doubled here)
            gives
        <NOTE>Su ka kaluwasan te Nawumi ‘keupianan.’</NOTE>
        \\x - \\xo 2:2: \\xt Lib 19:9-10; Diy 24:19.\\xt*
            gives
        <NOTE type="crossReference"><XREF>Lib 19:9-10; Diy 24:19.</XREF></NOTE>

        The \\fr and \\xo anchors are left out because the note is already inside its verse.
        XREF elements can't contain any markup so any character formatting is dropped.
        """
        context = 'NOTE' if noteType == 'fn' else 'XREF'
        parts = OSIS_NOTE_MARKER_RE.split( convertUSFMCharacterMarkersToZefania( escapeXMLText( USFMnote ), context, HAGGAI_MARKUP ) ) # [caller, plus, marker, star, text, …]
        _caller, _space, leadingText = parts[0].lstrip().partition( ' ' ) # The note text might follow the caller directly (without \\ft)
        hagNote:list[str] = [leadingText] if leadingText else []
        haveOrigin = False

        openStack:list[tuple[str,str,bool]] = [] # (USFMMarker, HaggaiCloseString, isWrapper)
        def closeTo( stackLength:int ) -> None:
            while len(openStack) > stackLength: hagNote.append( openStack.pop()[1] )

        for ix in range( 1, len(parts), 4 ):
            plus, marker, star, noteText = parts[ix:ix+4]
            if star: # A closing marker -- close it (and anything inside it) if it's open
                for stackIndex in range( len(openStack)-1, -1, -1 ):
                    if openStack[stackIndex][0] == marker: closeTo( stackIndex ); break
                if noteText: hagNote.append( noteText )
                continue
            if not plus: # Close the previous note content marker (but not any wrapper marker like \\fdc or \\xot)
                for stackIndex in range( len(openStack)-1, -1, -1 ):
                    if openStack[stackIndex][2]: closeTo( stackIndex+1 ); break
                else: closeTo( 0 )
            closeString = ''
            if marker in ('fr','xo'): # The anchor isn't needed (except for the a and b, etc. if there's more than one)
                hagNote.append( getNoteSubLabel( USFMnote, noteText, isFirst=not haveOrigin ) )
                haveOrigin = True
                openStack.append( (marker, '', False) )
                continue
            if marker == 'xt':
                if '|' in noteText: noteText = noteText.split( '|', 1 )[0] # Drop any USFM attributes, e.g., link-href
            elif noteType == 'fn' and marker in HAGGAI_NOTE_STYLES:
                openString, closeString = HAGGAI_NOTE_STYLES[marker]
                hagNote.append( openString )
            elif noteType == 'fn' and marker in ZEFANIA_SUPERSCRIPT_MARKERS:
                hagNote.append( HAGGAI_MARKUP['superscript'][1] ); closeString = HAGGAI_MARKUP['superscript'][2]
            elif noteType == 'fn' and marker == 'fp': # Another footnote paragraph
                hagNote.append( '<BR/>' )
            elif marker not in OSIS_NOTE_ELEMENTS and marker not in OSIS_NOTE_WRAPPERS: # Keep the text even though we don't know what to do with the marker
                logging.critical( f"toHaggai: Unprocessed {marker!r} marker in {toHagGlobals['verseRef']} {'xref' if noteType=='xr' else 'footnote'} {USFMnote!r}" )
            openStack.append( (marker, closeString, marker in OSIS_NOTE_WRAPPERS) )
            hagNote.append( noteText )
        closeTo( 0 )
        noteContents = ''.join( hagNote ).strip()
        if '\\' in noteContents:
            logging.error( f"toHaggai: Removed leftover backslashes from {toHagGlobals['verseRef']} {'xref' if noteType=='xr' else 'footnote'} {USFMnote!r}" )
            noteContents = noteContents.replace( '\\', '' )
        if not noteContents: return '' # e.g., an empty cross-reference (only a caller) in the source
        if noteType == 'fn': return f'<NOTE>{noteContents}</NOTE>'
        return f'<NOTE type="crossReference"><XREF>{noteContents}</XREF></NOTE>'
    # end of createHaggaiXMLFile.processNote

    def makeHaggaiText( text:str, extras:InternalBibleExtraList, context:str ) -> tuple[str,list[str]]:
        """
        Convert the BOS text (with its footnotes and cross-references) into Haggai XML for the context element,
            e.g., 'VERSE', 'CAPTION' or 'PROLOG'.

        Returns the XML, and a list of any notes that aren't allowed in the context element.
        """
        pieces:list[str] = []
        notes:list[str] = []
        ix, haveSplitFormatting = 0, False
        for extra in (extras or ()):
            extraType, extraIndex, extraText, _cleanExtraText = extra
            if extraType in ('fn','xr'): note = processNote( extraText, extraType )
            elif extraType == 'fig': lostCounts['figure'] += 1; continue # Haggai has nowhere to put figures
            elif extraType == 'ww': # The attributes of a \\w word (which is just before the index)
                word, _bar, attributes = extraText.partition( '|' )
                strongsNumbers = getStrongsNumbers( attributes )
                wordStart = extraIndex - len(word)
                if strongsNumbers and word and wordStart >= ix and text[wordStart:extraIndex] == word and 'GRAM' in HAGGAI_MARKUP['allowed'][context]:
                    # GRAM can't be inside STYLE, so any formatting is closed before it, put inside it, and opened again after it
                    openFields = getOpenFields( text, wordStart )
                    openings = ''.join( f'\\{field} ' for field in openFields )
                    closings = ''.join( f'\\{field}*' for field in reversed( openFields ) )
                    number = ' '.join( str( number ) for _language,number in strongsNumbers )
                    pieces.append( escapeXMLText( text[ix:wordStart] ) )
                    pieces.append( f'{closings}<GRAM str="{number}">{openings}{escapeXMLText(word)}{closings}</GRAM>{openings}' )
                    haveSplitFormatting = haveSplitFormatting or bool( openFields )
                    ix = extraIndex
                continue
            elif extraType in ('vp','str','sem'): continue # Nothing extra needed
            else:
                logging.error( f"toHaggai: Unexpected {extraType!r} extra at {toHagGlobals['verseRef']}" )
                continue
            extraIndex = min( max( extraIndex, ix ), len(text) )
            pieces.append( escapeXMLText( text[ix:extraIndex] ) )
            pieces.append( ZEFANIA_NOTE_PLACEHOLDER )
            notes.append( note )
            ix = extraIndex
        pieces.append( escapeXMLText( text[ix:] ) )
        hagText = USFM_OPTIONAL_LINE_BREAK_RE.sub( ' ', ALTERNATE_NUMBER_RE.sub( r'(\3)', ''.join( pieces ) ) )
        hagText = USFM_TABLE_CELL_RE.sub( ' ', hagText ) # e.g., after a verse number that's in the middle of a table row
        hagText = convertUSFMCharacterMarkersToZefania( hagText, context, HAGGAI_MARKUP )
        while haveSplitFormatting: # Remove any formatting that no longer has any text in it
            hagText, haveSplitFormatting = EMPTY_STYLE_RE.subn( '', hagText )
        if '\\' in hagText:
            logging.error( f"toHaggai: Removed leftover backslashes from {toHagGlobals['verseRef']} {context} {text!r}" )
            hagText = hagText.replace( '\\', '' )
        displacedNotes:list[str] = []
        if notes:
            bits = hagText.split( ZEFANIA_NOTE_PLACEHOLDER )
            if BibleObject.doExtraChecking: assert len(bits) == len(notes) + 1
            output = [bits[0]]
            for note, bit in zip( notes, bits[1:] ):
                if note and context != 'VERSE': displacedNotes.append( note ) # Notes are only allowed in verses
                else: output.append( note )
                output.append( bit )
            hagText = ''.join( output )
        return hagText, displacedNotes
    # end of createHaggaiXMLFile.makeHaggaiText

    def writeHagBook( writerObject, BBB:BookCode, bkData ) -> None:
        """
        Writes a book to the Haggai XML writerObject.
        """
        try: bookNumber = bos_books_codes_py.get_reference_number( BBB )
        except Exception: bookNumber = None
        if not bookNumber or not any( entry.getMarker()=='c' for entry in bkData._processedLines ):
            logging.warning( f"toHaggai: Can't write {BBB} Haggai book because it has no {'chapters' if bookNumber else 'book number'}" )
            unhandledBooks.append( BBB )
            return
        OSISAbbrev = bos_books_codes_py.bos_to_osis_book_code( BBB )

        haveOpenChapter = haveOpenParagraph = False
        C = '-1' # C is -1 for the book introduction
        titleParts:list[str] = [] # The book title (written before the first chapter)
        prologParts:list[str] = [] # The book introduction (written before the first chapter)
        chapterPrologParts:list[str] = [] # Chapter descriptions (written before the first verse of the chapter)
        pendingCaptions:list[str] = [] # Headings waiting for the following verse
        pendingPrefix:list[str] = [] # Notes (from headings) or text waiting for the following verse
        verse:list|None = None # [vnumber:int, parts:list[str], pendingBreak:str|None]
        prologVerseNumber = '' # For any verses in chapter zero
        lastVerseNumber = 1

        def closeParagraph() -> None:
            nonlocal haveOpenParagraph
            if haveOpenParagraph: writerObject.writeLineClose( 'PARAGRAPH' ); haveOpenParagraph = False

        def flushVerse( newLineAllowed:bool=True ) -> str|None:
            """ Write the verse and return any break that came after it ('p' or 'nl'). """
            nonlocal verse
            if verse is None: return None
            if verse[2] == 'nl' and newLineAllowed: verse[1].append( '<BR/>' ) # A new line before the next verse
            verseText = ''.join( verse[1] ).strip() or '- - -' # Filler for an empty (untranslated) verse
            writerObject.writeLineOpenClose( 'VERSE', verseText, ('vnumber',verse[0]) )
            pendingBreak, verse = verse[2], None
            return pendingBreak

        def writeChapterStart() -> None:
            """ Write any book title and introduction (before the first chapter) and chapter description. """
            if titleParts:
                writerObject.writeLineOpenClose( 'CAPTION', '<BR/>'.join( titleParts ) )
                titleParts.clear()
            if prologParts:
                writerObject.writeLineOpenClose( 'PROLOG', '<BR/>'.join( prologParts ) )
                prologParts.clear()

        def markBreak( breakType:str ) -> None:
            """ Remember a paragraph ('p') or line ('nl') break after the verse text so far. """
            if verse is not None and verse[1] and verse[2] != 'p': verse[2] = breakType

        def appendToVerse( hagText:str ) -> None:
            if not hagText: return
            if verse is None: pendingPrefix.append( hagText ); return # Text before the first verse of the chapter
            parts = verse[1]
            if verse[2]: parts.append( '<BR/>' ); verse[2] = None # A break inside the verse
            elif parts and not parts[-1][-1:].isspace() and not hagText[:1].isspace(): parts.append( ' ' )
            parts.append( hagText )

        def addToIntroduction( hagText:str, displacedNotes:list[str] ) -> None:
            if displacedNotes: lostCounts['introduction footnote'] += len( displacedNotes )
            if hagText:
                if C == '-1' or not haveOpenChapter: prologParts.append( hagText )
                else: chapterPrologParts.append( hagText )

        writerObject.writeLineOpen( 'BIBLEBOOK', [('bnumber',bookNumber), ('bname',escapeXMLText(bos_books_codes_py.get_english_name_nr(BBB),escapeQuotes=True))]
                                                    + ([('bsname',OSISAbbrev)] if OSISAbbrev else []) )
        for processedBibleEntry in bkData._processedLines: # Process internal Bible data lines
            marker, text, extras = processedBibleEntry.getMarker(), processedBibleEntry.getAdjustedText(), processedBibleEntry.getExtras()
            text, extras = removeMilestonesAndAttributes( text, extras )
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker=='v=':
                continue # Just ignore added markers — not needed here
            toHagGlobals['verseRef'] = f'{BBB} {C}:{verse[0] if verse else lastVerseNumber}'
            inIntroduction = C in ('-1','0')

            if marker == 'c':
                if not text.strip().isdigit():
                    logging.error( f"toHaggai: Can't handle chapter number {text!r} in {BBB}" )
                    unhandledMarkers.add( marker )
                    continue
                if not int( text ): # Haggai has no chapter zero so treat it as part of the introduction
                    if not haveOpenChapter: C = '0'
                    else: logging.error( f"toHaggai: Can't handle chapter zero after chapter {C} in {BBB}" ); unhandledMarkers.add( marker )
                    continue
                flushVerse( newLineAllowed=False )
                closeParagraph()
                if haveOpenChapter: writerObject.writeLineClose( 'CHAPTER' )
                else: writeChapterStart()
                C = str( int( text ) )
                writerObject.writeLineOpen( 'CHAPTER', ('cnumber',C) )
                haveOpenChapter = True
            elif marker == 'v':
                verseMatch = re.match( r'\s*(\d+)\s*(?:[-–—]\s*(\d+))?', text )
                if not verseMatch or not int( verseMatch.group(1) ):
                    logging.error( f"toHaggai: Can't handle verse number {text!r} in {BBB} {C}" )
                    unhandledMarkers.add( marker )
                    continue
                vNumber = int( verseMatch.group(1) )
                if verseMatch.group(2) and int( verseMatch.group(2) ) > vNumber:
                    lostCounts['verse range end'] += 1 # Haggai only has one verse number
                if verse is not None and verse[0] == vNumber: continue # e.g., verse 3b after 3a so it's still the same VERSE
                if C == '0': # Haggai has no chapter zero so keep the verse number in the introduction
                    prologVerseNumber = f'{HAGGAI_MARKUP["superscript"][1]}{escapeXMLText(text)}{HAGGAI_MARKUP["superscript"][2]} '
                    continue
                breakAfter = flushVerse( newLineAllowed=not pendingCaptions and not chapterPrologParts )
                if not haveOpenChapter:
                    logging.error( f"toHaggai: Verse {text!r} in {BBB} before any chapter so starting chapter 1" )
                    writeChapterStart()
                    C = '1'
                    writerObject.writeLineOpen( 'CHAPTER', ('cnumber',C) )
                    haveOpenChapter = True
                if chapterPrologParts or pendingCaptions or breakAfter == 'p': closeParagraph()
                if chapterPrologParts:
                    writerObject.writeLineOpenClose( 'PROLOG', '<BR/>'.join( chapterPrologParts ) )
                    chapterPrologParts.clear()
                for captionText in pendingCaptions: writerObject.writeLineOpenClose( 'CAPTION', captionText )
                pendingCaptions.clear()
                if not haveOpenParagraph:
                    writerObject.writeLineOpen( 'PARAGRAPH' ); haveOpenParagraph = True
                verse = [vNumber, list(pendingPrefix), None]
                pendingPrefix.clear()
                lastVerseNumber = vNumber
            elif marker in ('v~','p~'):
                hagText, displacedNotes = makeHaggaiText( text, extras, 'PROLOG' if inIntroduction else 'VERSE' )
                if inIntroduction:
                    if displacedNotes: lostCounts['introduction footnote'] += len( displacedNotes )
                    if hagText: prologParts.append( prologVerseNumber + hagText ); prologVerseNumber = ''
                else: appendToVerse( hagText )
            elif marker == 'c~': # Text after the chapter number, e.g., \\ca 53\\ca*
                remainingText = re.sub( r'\\c[ap] .*?\\c[ap]\*', '', text ).strip()
                if remainingText:
                    logging.error( f"toHaggai: {BibleObject.abbreviation} lost text after chapter number in {BBB} {C} {remainingText!r}" )
                    unhandledMarkers.add( marker )
                else: ignoredMarkers.add( marker )

            elif marker in ('mt','mt1','mt2','mt3','mt4') and C == '-1': # The book title
                hagText, displacedNotes = makeHaggaiText( text, extras, 'CAPTION' )
                if displacedNotes: lostCounts['book title footnote'] += len( displacedNotes )
                if hagText: titleParts.append( hagText )
            elif marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('c#','cl','cp','ca','va','vp#','pb','ie','ib','rem','iex',) \
            or marker.startswith( ('mt','imte','toc','sd') ):
                ignoredMarkers.add( marker ) # Haggai has nowhere to put these (and some are in the book attributes)
            elif marker[0] == 'i': # The book introduction
                hagText, displacedNotes = makeHaggaiText( text, extras, 'PROLOG' )
                if hagText and marker.startswith( ('imt','is','iot') ): hagText = f'{HAGGAI_BOLD[1]}{hagText}{HAGGAI_BOLD[2]}'
                addToIntroduction( hagText, displacedNotes )
            elif marker == 'cd': # Chapter description
                hagText, displacedNotes = makeHaggaiText( text, extras, 'PROLOG' )
                addToIntroduction( hagText, displacedNotes )
            elif re.fullmatch( r'(ms|s)\d?|mr|sr|r|d|sp|qa', marker ): # Headings
                hagText, displacedNotes = makeHaggaiText( text, extras, 'CAPTION' )
                if inIntroduction:
                    if displacedNotes: lostCounts['introduction footnote'] += len( displacedNotes )
                    if hagText: prologParts.append( f'{HAGGAI_BOLD[1]}{hagText}{HAGGAI_BOLD[2]}' )
                else:
                    pendingPrefix.extend( displacedNotes ) # Put any footnotes at the start of the following verse
                    if hagText: pendingCaptions.append( hagText )
            elif marker in USFM_BIBLE_PARAGRAPH_MARKERS or marker in ('b','nb','tr') or marker.startswith( ('z','q','li','pi','ph','mi') ):
                if marker != 'nb':
                    markBreak( 'nl' if marker[0]=='q' or marker.startswith( ('li','ph','tr') ) else 'p' )
                if text or extras: # Some paragraphs contain text, e.g., \\qd, \\lit, table rows, or unknown \\z markers
                    if marker == 'tr': text = USFM_TABLE_CELL_RE.sub( lambda cellMatch: ' '*len(cellMatch.group()), text ) # Keep the same length for the notes
                    hagText, displacedNotes = makeHaggaiText( text, extras, 'PROLOG' if inIntroduction else 'VERSE' )
                    if marker == 'tr': hagText = re.sub( '  +', ' ', hagText ).strip()
                    if inIntroduction: addToIntroduction( hagText, displacedNotes )
                    else: appendToVerse( hagText )
                    if marker.startswith( 'z' ): unhandledMarkers.add( marker )
                elif marker.startswith( 'z' ): ignoredMarkers.add( marker )
            else: # An unknown marker so keep any text as a separate paragraph
                if text or extras:
                    markBreak( 'p' )
                    hagText, displacedNotes = makeHaggaiText( text, extras, 'PROLOG' if inIntroduction else 'VERSE' )
                    if inIntroduction: addToIntroduction( hagText, displacedNotes )
                    else: appendToVerse( hagText )
                unhandledMarkers.add( marker )
        flushVerse( newLineAllowed=False )
        if pendingCaptions or chapterPrologParts or pendingPrefix: # e.g., a heading at the end of the book
            logging.warning( f"toHaggai: Lost {len(pendingCaptions)} headings, {len(chapterPrologParts)} descriptions and {len(pendingPrefix)} notes or text at the end of {BBB}" )
            lostCounts['heading, description, note or text at end of book'] += len(pendingCaptions) + len(chapterPrologParts) + len(pendingPrefix)
        closeParagraph()
        if haveOpenChapter: writerObject.writeLineClose( 'CHAPTER' )
        writerObject.writeLineClose( 'BIBLEBOOK' )
    # end of createHaggaiXMLFile.writeHagBook

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to Haggai format…" )
    try: hOFn = controlDict['HaggaiOutputFilename']
    except KeyError: hOFn = 'Bible.hag'
    filename = BibleOrgSysGlobals.makeSafeFilename( hOFn )
    xw = MLWriter( filename, outputFolderpath )
    xw.setHumanReadable()
    xw.start()
    try: hBN = controlDict['HaggaiBibleName']
    except KeyError: hBN = 'ExportedBible'
    xw.writeLineOpen( 'XMLBIBLE', [('xmlns:xsi',"http://www.w3.org/2001/XMLSchema-instance"), ('xsi:noNamespaceSchemaLocation','haggai_20130620.xsd'),
                                    ('biblename',escapeXMLText(hBN,escapeQuotes=True)) ] )
    writeHeader( xw )
    for BBB,bookData in BibleObject.books.items():
        writeHagBook( xw, BBB, bookData )
    xw.writeLineClose( 'XMLBIBLE' )
    xw.close()

    if ignoredMarkers:
        logging.info( f"toHaggai: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored toHaggai markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logging.warning( f"toHaggai: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toHaggai markers were {unhandledMarkers}" )
    if unhandledBooks:
        logging.warning( f"toHaggai: Unhandled books were {unhandledBooks}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toHaggai books were {unhandledBooks}" )
    if lostCounts:
        logging.warning( f"toHaggai: Haggai couldn't hold {dict(lostCounts)}" )

    # Now create a zipped version
    filepath = os.path.join( outputFolderpath, filename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} Haggai file…" )
    zf = zipfile.ZipFile( filepath+'.zip', 'w', compression=zipfile.ZIP_DEFLATED )
    zf.write( filepath, filename )
    zf.close()

    if validationSchema: validationResult = xw.validate( validationSchema ) # Returns a 3-tuple: intCode, logString, errorLogString
    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toHaggaiXML finished successfully." )
    if validationSchema: return validationResult # Returns a 3-tuple: intCode, logString, errorLogString
    return True
# end of createHaggaiXMLFile


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'HaggaiTest/' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA1", HaggaiXMLBibleFileCheck( testFolder ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA2", HaggaiXMLBibleFileCheck( testFolder, autoLoad=True ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA3", HaggaiXMLBibleFileCheck( testFolder, autoLoadBooks=True ) )


    if 1:
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'HaggaiTest/' )
        count = totalBooks = 0
        if os.access( testFolder, os.R_OK ): # check that we can read the test data
            for something in sorted( os.listdir( testFolder ) ):
                somepath = os.path.join( testFolder, something )
                if os.path.isfile( somepath ) and something.endswith( '.xml' ):
                    count += 1
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nH B{count}/ {something}" )
                    hB = HaggaiXMLBible( testFolder, something )
                    hB.load()
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, hB )
                    if BibleOrgSysGlobals.strictCheckingFlag:
                        hB.check()
                        #UBErrors = UB.getCheckResults()
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UB.getVersification() )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UB.getAddedUnits() )
                    #for ref in ('GEN','Genesis','GeNeSiS','Gen','MrK','mt','Prv','Xyz',):
                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Looking for", ref )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Tried finding {ref!r} in {name!r}: got {UB.getXRefBBB( ref )!r}" )
                    if 1: # Test verse lookup
                        from BibleOrgSys.Reference import VerseReferences
                        for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                                            ('OT','DAN','1','21'),
                                            ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                                            ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
                            (t, b, c, v) = reference
                            if t=='OT' and len(hB)==27: continue # Don't bother with OT references if it's only a NT
                            if t=='NT' and len(hB)==39: continue # Don't bother with NT references if it's only a OT
                            if t=='DC' and len(hB)<=66: continue # Don't bother with DC references if it's too small
                            svk = VerseReferences.SimpleVerseKey( b, c, v )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
                            try: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, reference, svk.getShortText(), hB.getVerseText( svk ) )
                            except KeyError: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, something, reference, "doesn't exist" )
                    if BibleOrgSysGlobals.commandLineArguments.export:
                        hB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                    else:
                        hB.toHaggaiXML()
                    break
                else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, skipping {something}." )
            if count: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{count} total Haggai Bibles processed." )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )
# end of HaggaiXMLBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'HaggaiTest/' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA1", HaggaiXMLBibleFileCheck( testFolder ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA2", HaggaiXMLBibleFileCheck( testFolder, autoLoad=True ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA3", HaggaiXMLBibleFileCheck( testFolder, autoLoadBooks=True ) )


    if 1:
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'HaggaiTest/' )
        count = totalBooks = 0
        if os.access( testFolder, os.R_OK ): # check that we can read the test data
            for something in sorted( os.listdir( testFolder ) ):
                somepath = os.path.join( testFolder, something )
                if os.path.isfile( somepath ) and something.endswith( '.xml' ):
                    count += 1
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nH B{count}/ {something}" )
                    hB = HaggaiXMLBible( testFolder, something )
                    hB.load()
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, hB )
                    if BibleOrgSysGlobals.strictCheckingFlag:
                        hB.check()
                        #UBErrors = UB.getCheckResults()
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBErrors )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UB.getVersification() )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UB.getAddedUnits() )
                    #for ref in ('GEN','Genesis','GeNeSiS','Gen','MrK','mt','Prv','Xyz',):
                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Looking for", ref )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Tried finding {ref!r} in {name!r}: got {UB.getXRefBBB( ref )!r}" )
                    if 1: # Test verse lookup
                        from BibleOrgSys.Reference import VerseReferences
                        for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                                            ('OT','DAN','1','21'),
                                            ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                                            ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
                            (t, b, c, v) = reference
                            if t=='OT' and len(hB)==27: continue # Don't bother with OT references if it's only a NT
                            if t=='NT' and len(hB)==39: continue # Don't bother with NT references if it's only a OT
                            if t=='DC' and len(hB)<=66: continue # Don't bother with DC references if it's too small
                            svk = VerseReferences.SimpleVerseKey( b, c, v )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
                            try: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, reference, svk.getShortText(), hB.getVerseText( svk ) )
                            except KeyError: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, something, reference, "doesn't exist" )
                    if BibleOrgSysGlobals.commandLineArguments.export:
                        hB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                    else:
                        hB.toHaggaiXML()
                else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, skipping {something}." )
            if count: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{count} total Haggai Bibles processed." )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )
# end of HaggaiXMLBible.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of HaggaiXMLBible.py
