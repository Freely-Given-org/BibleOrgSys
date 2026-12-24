#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# USFXXMLBible.py
#
# Module handling USFX XML Bibles
#
# Copyright (C) 2013-2020 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating complete or partial USFX Bibles.
    <?xml version="1.0" encoding="utf-8"?><usfx xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="usfx.xsd"><languageCode>zia</languageCode><book id="MAT"><id id="MAT">NT0018.MT
    </id><h>MATIU
    </h><toc level="1">BOWI IWAING MATIU MENE GAENA
    </toc><toc level="2">MATIU
    </toc><toc level="3">Mt
    </toc><p sfm="mt">BOWI IWAING MATIU MENE GAENA
    </p><p sfm="ip"><it>Matiu, nung Yesura buro-mani 12 auna zo. Yazo nuna zo Lewi. Nung Yesura ungwe Yuda emo otao mani nuna eno gaena, arare nung porofetera ge gayao witao awiya ge nuna-una susuuno gaena. Awiya Yesu nung Yuda emora Mesia me awiya gipai gaese sero ayero yena ara.
    </it>
    </p><c id="1"/>
    <s>Yesu Kristora aya-ewowo auna yazo.
    </s><p sfm="r"><ref tgt="LUK.3.23">Lu 3:23-38</ref>
    </p><p><v id="1" bcv="MAT.1.1"/>Emo kasa yero butunawe duwa Yesu Kristo nung Abrahamto Dawidira saisibuna nunato zo mene kasa yena, auna ungwe.
    <ve/></p><p sfm="li"><v id="2" bcv="MAT.1.2"/>Abraham nung Isakara mfaung.
    </p><p sfm="li">Isaka nung Yakobora maung. Yakobo nung Yuda meta maingne auna maung.
    <ve/></p><p sfm="li"><v id="3" bcv="MAT.1.3"/>Yuda nung Pereseto Zerara maung. Ai nunato awiya Tema.
    <ve/></p><p sfm="li"><v id="4" bcv="MAT.1.4"/>Ramu nung Aminadapra maung. Aminadap nung Nasonna maung.
    <ve/></p><p sfm="li"><v id="5" bcv="MAT.1.5"/>Salamon nung Boasira maung. Boasira ai awiya Rehap.
    <ve/></p><p sfm="li"><v id="6" bcv="MAT.1.6"/>Zesi nung emo tuwa Dawidi auna maung. Dawidi nung
    </p><p sfm="li">Solomonna maung. Solomonna ai awiya Yurayara bauno noi.
    …
"""
import os
import sys
import logging
from pathlib import Path
import multiprocessing
from xml.etree.ElementTree import ElementTree, ParseError
import zipfile
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BookCode import BookCode
from BibleOrgSys.InputOutput.MLWriter import MLWriter
from BibleOrgSys.Internals.InlineMarkup import FOOTNOTE_CONTENT_MARKER_OPENERS, FOOTNOTE_CONTENT_MARKER_CLOSERS, removeMilestonesAndAttributes, \
                            convertUSFMCharacterMarkersToXML, advancePrechapterV
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BibleReferences import BibleReferenceList
import usfm_markers_py
from usfm_markers_py import USFM_PRECHAPTER_MARKERS


LAST_MODIFIED_DATE = '2026-12-25' # by Claude for RJH
SHORT_PROGRAM_NAME = "USFXBible"
PROGRAM_NAME = "USFX XML Bible handler"
PROGRAM_VERSION = '0.35'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False

logger = logging.getLogger( SHORT_PROGRAM_NAME )


FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA',) # Must be UPPERCASE
EXTENSION_TO_IGNORE = ( 'ASC', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'BBLX', 'BC', 'CCT', 'CSS', 'DOC', 'DTS', 'HTM','HTML',
                    'JAR', 'LDS', 'LOG', 'MYBIBLE', 'NT','NTX', 'ODT', 'ONT','ONTX', 'OSIS', 'OT','OTX', 'PDB',
                    'SAV', 'SAVE', 'STY', 'SSF', 'TXT', 'USFM', 'USX', 'VRS', 'YET', 'ZIP', ) # Must be UPPERCASE and NOT begin with a dot



def USFXXMLBibleFileCheck( sourceFolder, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | USFXXMLBible | int | None':
    """
    Given a folder, search for USFX XML Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number found.

    if autoLoad is true and exactly one USFX Bible is found,
        returns the loaded USFXXMLBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"USFXXMLBibleFileCheck( {sourceFolder}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert sourceFolder and isinstance( sourceFolder, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( sourceFolder, os.R_OK ):
        logging.critical( f"USFXXMLBibleFileCheck: Given {sourceFolder!r} folder is unreadable" )
        return False
    if not os.path.isdir( sourceFolder ):
        logging.critical( f"USFXXMLBibleFileCheck: Given {sourceFolder!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" USFXXMLBibleFileCheck: Looking for files in given {sourceFolder}" )
    foundFolders, foundFiles = [], []
    for something in os.listdir( sourceFolder ):
        somepath = os.path.join( sourceFolder, something )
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

    # See if there's a USFX project here in this folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
            firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, sourceFolder, numLines=3 )
            if not firstLines or len(firstLines)<2: continue
            if not ( firstLines[0].startswith( '<?xml version="1.0"' ) or firstLines[0].startswith( "<?xml version='1.0'" ) ) \
            and not ( firstLines[0].startswith( '\ufeff<?xml version="1.0"' ) or firstLines[0].startswith( "\ufeff<?xml version='1.0'" ) ): # same but with BOM
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                    vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"USFXB (unexpected) first line was {thisFilename!r} in {firstLines}" )
                continue
            if '<usfx ' not in firstLines[0] and '<usfx ' not in firstLines[1]:
                continue
        lastFilenameFound = thisFilename
        numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "USFXXMLBibleFileCheck got", numFound, sourceFolder, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            ub = USFXXMLBible( sourceFolder, lastFilenameFound )
            if autoLoadBooks: ub.load() # Load and process the file
            return ub
        return numFound
    elif looksHopeful and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( sourceFolder, thisFolderName+'/' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    USFXXMLBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( sourceFolder, thisFolderName, something )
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

        # See if there's a USFX project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, tryFolderName, numLines=2 )
                if not firstLines or len(firstLines)<2: continue
                if not ( firstLines[0].startswith( '<?xml version="1.0"' ) or firstLines[0].startswith( "<?xml version='1.0'" ) ) \
                and not ( firstLines[0].startswith( '\ufeff<?xml version="1.0"' ) or firstLines[0].startswith( "\ufeff<?xml version='1.0'" ) ): # same but with BOM
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"USFXB (unexpected) first line was {thisFilename!r} in {firstLines}" )
                    continue
                if '<usfx ' not in firstLines[0] and '<usfx ' not in firstLines[1]:
                    continue
            foundProjects.append( (tryFolderName, thisFilename,) )
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "USFXXMLBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            ub = USFXXMLBible( foundProjects[0][0], foundProjects[0][1] ) # Folder and filename
            if autoLoadBooks: ub.load() # Load and process the file
            return ub
        return numFound
# end of USFXXMLBibleFileCheck



def clean( elementText ):
    """
    Given some text from an XML element (which might be None)
        return a stripped value and with internal CRLF characters replaced by spaces.
    """
    if elementText is not None:
        return elementText.strip().replace( '\r\n', ' ' ).replace( '\n', ' ' ).replace( '\r', ' ' )
# end of clean



class USFXXMLBible( Bible ):
    """
    Class to load and manipulate USFX Bibles.

    """
    def __init__( self, sourceFolder, givenName=None, encoding:str='utf-8' ) -> None:
        """
        Create the internal USFX Bible object.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'USFX XML Bible object'
        self.objectTypeString = 'USFX'

        self.sourceFolder, self.givenName, self.encoding = sourceFolder, givenName, encoding # Remember our parameters

        # Now we can set our object variables
        self.name = self.givenName
        if not self.name: self.name = os.path.basename( self.sourceFolder )
        if not self.name: self.name = os.path.basename( self.sourceFolder[:-1] ) # Remove the final slash
        if not self.name: self.name = "USFX Bible"
        if self.name.endswith( '_usfx' ): self.name = self.name[:-5] # Remove end of name for Haiola projects

        # Do a preliminary check on the readability of our folder
        if not os.access( self.sourceFolder, os.R_OK ):
            logging.error( f"USFXXMLBible: Folder {self.sourceFolder!r} is unreadable" )

        # Do a preliminary check on the contents of our folder
        self.sourceFilename = self.sourceFilepath = None
        foundFiles, foundFolders = [], []
        for something in os.listdir( self.sourceFolder ):
            somepath = os.path.join( self.sourceFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ):
                somethingUpper = something.upper()
                somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                ignore = False
                for ending in FILENAME_ENDINGS_TO_IGNORE:
                    if somethingUpper.endswith( ending): ignore=True; break
                if ignore: continue
                if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
                    foundFiles.append( something )
            else:
                logging.error( f"Not sure what {self.sourceFolder!r} is in {somepath}!" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        if foundFolders: logging.info( f"USFXXMLBible: Surprised to see subfolders in {foundFolders!r}: {self.sourceFolder}" )
        if not foundFiles:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USFXXMLBible: Couldn't find any files in {self.sourceFolder!r}" )
            return # No use continuing

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.sourceFolder, foundFolders, len(foundFiles), foundFiles )
        numFound = 0
        for thisFilename in sorted( foundFiles ):
            firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, sourceFolder, numLines=3 )
            if not firstLines or len(firstLines)<2: continue
            if not ( firstLines[0].startswith( '<?xml version="1.0"' ) or firstLines[0].startswith( "<?xml version='1.0'" ) ) \
            and not ( firstLines[0].startswith( '\ufeff<?xml version="1.0"' ) or firstLines[0].startswith( "\ufeff<?xml version='1.0'" ) ): # same but with BOM
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                    vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"USFXB (unexpected) first line was {thisFilename!r} in {firstLines}" )
                continue
            if '<usfx ' not in firstLines[0] and '<usfx ' not in firstLines[1]:
                continue
            lastFilenameFound = thisFilename
            numFound += 1
        if numFound:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "USFXXMLBible got", numFound, sourceFolder, lastFilenameFound )
            if numFound == 1:
                self.sourceFilename = lastFilenameFound
                self.sourceFilepath = os.path.join( self.sourceFolder, self.sourceFilename )
        else: vPrint( 'Info', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )
    # end of USFXXMLBible.__init_


    def load( self ) -> None:
        """
        Load the XML data file -- we should already know the filepath.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"USFXXMLBible.load: Loading {self.name!r} from {self.sourceFilepath!r}…" )

        try: self.XMLTree = ElementTree().parse( self.sourceFilepath )
        except ParseError:
            errorString = sys.exc_info()[1]
            logging.critical( f"USFXXMLBible.load: failed loading the xml file {self.sourceFilepath}: {errorString!r}." )
            return
        if BibleOrgSysGlobals.debugFlag: assert self.XMLTree # Fail here if we didn't load anything at all

        # Find the main (osis) container
        prefix = self.XMLTree.tag[:-4] if self.XMLTree.tag[0]=='{' and self.XMLTree.tag[-5]=='}' else ''
        if self.XMLTree.tag == prefix + 'usfx':
            location = 'USFX file'
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, location, '4f6h' )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, location, '1wk8' )
            # Process the attributes first
            self.schemaLocation = None
            for attrib,value in self.XMLTree.items():
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "attrib", repr(attrib), repr(value) )
                if attrib.endswith("SchemaLocation"):
                    self.schemaLocation = value
                else:
                    logging.warning( f"fv6g Unprocessed {attrib} attribute ({value}) in {location}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            BBB = C = V = None
            for element in self.XMLTree:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "element", repr(element.tag) )
                sublocation = element.tag + " " + location
                if element.tag == 'languageCode':
                    self.languageCode = element.text
                    BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'cff3' )
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, sublocation, 'des1' )
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, 'dwf2' )
                elif element.tag == 'book':
                    self.loadBook( element )
                    ##BibleOrgSysGlobals.checkXMLNoSubelements( element, sublocation, '54f2' )
                    #BibleOrgSysGlobals.checkXMLNoTail( element, sublocation, 'hd35' )
                    ## Process the attributes
                    #idField = bookStyle = None
                    #for attrib,value in element.items():
                        #if attrib=='id' or attrib=='code':
                            #idField = value # Should be USFM bookcode (not like BBB which is BibleOrgSys BBB bookcode)
                            ##if idField != BBB:
                            ##    logging.warning( f"Unexpected book code ({idField}) in {sublocation}" )
                        #elif attrib=='style':
                            #bookStyle = value
                        #else:
                            #logging.warning( f"gfw2 Unprocessed {attrib} attribute ({value}) in {sublocation}" )
                else:
                    logging.warning( f"dbw1 Unprocessed {element.tag} element after {BBB} {C}:{V} in {sublocation}" )
                    #self.addPriorityError( 1, c, v, f"Unprocessed {element.tag} element" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

        if not self.books: # Didn't successfully load any regularly named books -- maybe the files have weird names??? -- try to be intelligent here
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"USFXXMLBible.load: Didn't find any regularly named USFX files in {self.sourceFolder!r}" )
            #foundFiles = []
            #for something in os.listdir( self.sourceFolder ):
                #somepath = os.path.join( self.sourceFolder, something )
                #if os.path.isfile( somepath ):
                    #somethingUpper = something.upper()
                    #somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                    #ignore = False
                    #for ending in FILENAME_ENDINGS_TO_IGNORE:
                        #if somethingUpper.endswith( ending): ignore=True; break
                    #if ignore: continue
                    #if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
                        #foundFiles.append( something )
            #for thisFilename in foundFiles:
                ## Look for BBB in the ID line (which should be the first line in a USFX file)
                #isUSFX = False
                #thisPath = os.path.join( self.sourceFolder, thisFilename )
                #with open( thisPath ) as possibleUSXFile: # Automatically closes the file when done
                    #for line in possibleUSXFile:
                        #if line.startswith( '\\id ' ):
                            #USXId = line[4:].strip()[:3] # Take the first three non-blank characters after the space after id
                            #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Have possible USFX ID {USXId!r}" )
                            #BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( USXId )
                            #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"BBB is {BBB!r}" )
                            #isUSFX = True
                        #break # We only look at the first line
                #if isUSFX:
                    #UBB = USFXXMLBibleBook( self, BBB )
                    #UBB.load( self.sourceFolder, thisFilename, self.encoding )
                    #UBB.validateMarkers()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBB )
                    #self.books[BBB] = UBB
                    ## Make up our book name dictionaries while we're at it
                    #assumedBookNames = UBB.getAssumedBookNames()
                    #for assumedBookName in assumedBookNames:
                        #self.BBBToNameDict[BBB] = assumedBookName
                        #assumedBookNameLower = assumedBookName.lower()
                        #self.bookNameDict[assumedBookNameLower] = BBB # Store the deduced book name (just lower case)
                        #self.combinedBookNameDict[assumedBookNameLower] = BBB # Store the deduced book name (just lower case)
                        #if ' ' in assumedBookNameLower: self.combinedBookNameDict[assumedBookNameLower.replace(' ','')] = BBB # Store the deduced book name (lower case without spaces)
            #if self.books: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USFXXMLBible.load: Found {len(self.books)} irregularly named USFX files" )

        self.doPostLoadProcessing()
    # end of USFXXMLBible.load


    def loadBook( self, bookElement ) -> None:
        """
        Load the book container from the XML data file.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"USFXXMLBible.loadBook: Loading {self.name} from {self.sourceFolder}…" )
        assert bookElement.tag == 'book'
        mainLocation = self.name + " USFX book"

        # Process the attributes first
        bookCode = None
        for attrib,value in bookElement.items():
            if attrib == 'id':
                bookCode = value
            else:
                logging.warning( f"bce3 Unprocessed {attrib} attribute ({value}) in {mainLocation}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( bookCode )
        mainLocation = f"{self.name} USFX {BBB} book"
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"USFXXMLBible.loadBook: Loading {BBB} from {self.name}…" )
        BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, mainLocation, '4f6h' )
        BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, mainLocation, '1wk8' )

        # Now create our actual book
        self.thisBook = BibleBook( self, BBB )
        self.thisBook.objectNameString = 'USFX XML Bible Book object'
        self.thisBook.objectTypeString = 'USFX'

        C, V = '-1', '-1' # So first/id line starts at -1:0
        for element in bookElement:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "element", repr(element.tag) )
            location = f"{element.tag} of {mainLocation} {BBB}:{C}"
            if element.tag == 'id':
                idText = clean( element.text )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'vsg3' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'ksq2' )
                for attrib,value in element.items():
                    if attrib == 'id':
                        assert value == bookCode
                    else:
                        logging.warning( f"vsg4 Unprocessed {attrib} attribute ({value}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                self.thisBook.addLine( 'id', bookCode + ((' '+idText) if idText else '') )
            elif element.tag == 'ide':
                ideText = clean( element.text )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'jsa0' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'ls01' )
                charset = None
                for attrib,value in element.items():
                    if attrib == 'charset': charset = value
                    else:
                        logging.warning( f"jx53 Unprocessed {attrib} attribute ({value}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                if charset: self.thisBook.addLine( 'ide', charset + ((' '+ideText) if ideText else '') )
                else:
                    logging.critical( f"cx53 Empty charset in {location}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            elif element.tag == 'h':
                hText = element.text
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'dj35' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'hs35' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'hs32' )
                self.thisBook.addLine( 'h', clean(hText) )
            elif element.tag == 'toc':
                tocText = element.text
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'ss13' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'js13' )
                level = None
                for attrib,value in element.items():
                    if attrib == 'level': # Seems compulsory
                        level = value
                    else:
                        logging.warning( f"dg36 Unprocessed {attrib} attribute ({value}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                self.thisBook.addLine( 'toc'+level, clean(tocText) )
            elif element.tag == 'c':
                BibleOrgSysGlobals.checkXMLNoText( element, location, 'ks35' )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'gs35' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'kdr3' ) # This is a milestone
                for attrib,value in element.items():
                    if attrib == 'id':
                        C, V = value, '0'
                    else:
                        logging.warning( f"hj52 Unprocessed {attrib} attribute ({value}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                self.thisBook.addLine( 'c', C )
            elif element.tag == 's':
                sText = clean( element.text )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'wxg0' )
                level = None
                for attrib,value in element.items():
                    if attrib == 'level': # Seems optional
                        level = value
                    else:
                        logging.warning( f"bdy6 Unprocessed {attrib} attribute ({value}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                marker = 's'
                if level: marker += level
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "loadBook cd536", repr(marker), repr(sText) )
                self.thisBook.addLine( marker, '' if sText is None else sText )
                for subelement in element:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "subelement", repr(subelement.tag) )
                    sublocation = subelement.tag + " of " + location
                    if subelement.tag == 'f':
                        self.loadFootnote( subelement, sublocation, BBB, C, V )
                    elif subelement.tag == 'x':
                        self.loadCrossreference( subelement, sublocation )
                    elif subelement.tag == 'fig':
                        self.loadFigure( subelement, sublocation )
                    elif subelement.tag == 'table':
                        self.loadTable( subelement, sublocation, BBB, C, V )
                    elif subelement.tag in ('add','it','bd','bdit','sc','nd',):
                        self.loadCharacterFormatting( subelement, sublocation, BBB, C, V )
                    elif subelement.tag == 'optionalLineBreak':
                        self.thisBook.appendToLastLine( '//' )
                    else:
                        logging.warning( f"jx9q Unprocessed {subelement.tag} element after {BBB} {C}:{V} in {sublocation}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            elif element.tag in ('p','q','d',):
                V = self.loadParagraph( element, location, BBB, C )
            elif element.tag == 'v': # verse milestone outside of a paragraph
                vTail = clean( element.tail ) # Main verse text
                BibleOrgSysGlobals.checkXMLNoText( element, location, 'djf3' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'jsh2' )
                lastV, V = V, None
                for attrib,value in element.items():
                    if attrib == 'id':
                        V = value
                    else:
                        logging.warning( f"sjx9 Unprocessed {attrib} attribute ({value}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                assert V is not None
                assert V
                self.thisBook.addLine( 'v', V + ((' '+vTail) if vTail else '' ) )
            elif element.tag == 'b':
                BibleOrgSysGlobals.checkXMLNoText( element, location, 'ks35' )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'gs35' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'nd04' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'kdr3' )
                self.thisBook.addLine( 'b', '' )
            elif element.tag == 'rem':
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'fs53' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'as24' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'kas2' )
                self.thisBook.addLine( 'rem', clean(element.text) )
            elif element.tag in ('cl','cp'): # Simple single-line paragraph-level markers
                marker, text = element.tag, clean(element.text)
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'od01' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'gd92' )
                idField = None
                for attrib,value in element.items():
                    if attrib == 'id': idField = value
                    else:
                        logging.warning( f"dv35 Unprocessed {attrib} attribute ({value}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                if idField and text is None:
                    text = idField
                elif text and idField is None and element.tag=='cl' and C=='-1':
                    # Contains text for chapter field
                    pass
                else:
                    logging.warning( f"dve4 Unprocessed idField ({idField}) with '{text}' in {location}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                if text is None:
                    logging.critical( f"Why is {marker} empty at {location}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                assert text is not None
                self.thisBook.addLine( marker, text )
            elif element.tag == 'table':
                self.loadTable( element, location, BBB, C, V )
            elif element.tag == 've': # Verse end in Psalms: <c id="4" /><ve /><d>For the Chief Musician; on stringed instruments. A Psalm of David.</d>
                BibleOrgSysGlobals.checkXMLNoText( element, location, 'kds3' )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'ks29' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'kj24' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'js91' )
                #self.thisBook.addLine( 'b', '' )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, "Ignoring 've' field", BBB, C, V )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
            elif element.tag == 'periph':
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'ws29' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'wj24' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'ws91' )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, "Ignoring 'periph' field", BBB, C, V )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
            else:
                logging.critical( f"caf2 Unprocessed {element.tag} element after {BBB} {C}:{V} in {location}" )
                #self.addPriorityError( 1, c, v, f"Unprocessed {element.tag} element" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
        self.stashBook( self.thisBook )
    # end of USFXXMLBible.loadBook


    def loadParagraph( self, paragraphElement, paragraphLocation, BBB:BookCode, C ):
        """
        Load the paragraph (p or q) container from the XML data file.
        """
        #if BibleOrgSysGlobals.verbosityLevel > 3:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USFXXMLBible.loadParagraph: Loading {self.name} from {self.sourceFolder}…" )

        V = None
        pTag, pText = paragraphElement.tag, clean(paragraphElement.text)
        BibleOrgSysGlobals.checkXMLNoTail( paragraphElement, paragraphLocation, 'vsg7' )

        # Process the attributes first
        sfm = level = style = None
        for attrib,value in paragraphElement.items():
            if attrib == 'sfm': sfm = value
            elif attrib == 'level': level = value
            elif attrib == 'style': style = value
            else:
                logging.warning( f"vfh4 Unprocessed {attrib} attribute ({value}) in {paragraphLocation}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        if sfm:
            assert pTag == 'p'
            pTag = sfm
        if level:
            #assert pTag == 'q' # Could also be mt, etc.
            pTag += level
        if style:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(pTag), repr(pText), repr(style) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Ignoring {style!r} style" )

        self.thisBook.addLine( pTag, '' if pText is None else pText )

        for element in paragraphElement:
            location = element.tag + " of " + paragraphLocation
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "element", repr(element.tag) )
            if element.tag == 'v': # verse milestone
                vTail = clean( element.tail ) # Main verse text
                BibleOrgSysGlobals.checkXMLNoText( element, location, 'crc2' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'lct3' )
                lastV, V = V, None
                bcv = None
                for attrib,value in element.items():
                    if attrib == 'id': V = value
                    elif attrib == 'bcv': bcv = value # This is an BCV reference string with periods, e.g., 'MAT.1.11'
                    else:
                        logging.warning( f"cbs2 Unprocessed {attrib} attribute ({value}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                assert V is not None
                assert V
                self.thisBook.addLine( 'v', V + ((' '+vTail) if vTail else '' ) )
            elif element.tag == 've': # verse end milestone -- we can just ignore this
                BibleOrgSysGlobals.checkXMLNoText( element, location, 'lsc3' )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'mfy4' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'bd24' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'ks35' )
            elif element.tag == 'fig':
                self.loadFigure( element, location )
            elif element.tag == 'table':
                self.loadTable( element, location, BBB, C, V )
            elif element.tag == 'f':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USFX.loadParagraph Found footnote at", paragraphLocation, C, V, repr(element.text) )
                self.loadFootnote( element, location, BBB, C, V )
            elif element.tag == 'x':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USFX.loadParagraph Found xref at", paragraphLocation, C, V, repr(element.text) )
                self.loadCrossreference( element, location )
            elif element.tag == 'w':
                self.loadWordFormatting( element, location, BBB, C, V )
            elif element.tag in ('add','nd','wj','rq','sig','sls','bk','k','tl','vp','pn','qs','qt','em','it','bd','bdit','sc','no',): # character formatting
                self.loadCharacterFormatting( element, location, BBB, C, V )
            elif element.tag == 'cs': # character style -- seems like a USFX hack
                text, tail = clean(element.text), clean(element.tail)
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'kf92' )
                sfm = None
                for attrib,value in element.items():
                    if attrib == 'sfm': sfm = value
                    else:
                        logging.warning( f"sh29 Unprocessed {attrib} attribute ({value}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                if sfm not in ('w','ior',): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "cs sfm got", repr(sfm) )
                self.thisBook.appendToLastLine( f" \\{sfm} {text}\\{sfm}*{(' '+tail) if tail else ''}" )
            elif element.tag in ('cp',): # Simple single-line paragraph-level markers
                marker, text = element.tag, clean(element.text)
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'kdf0' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'lkj1' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'da13' )
                self.thisBook.addLine( marker, text )
            elif element.tag == 'ref': # encoded reference -- seems like a USFX hack
                text, tail = clean(element.text), clean(element.tail)
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'bd83' )
                target = None
                for attrib,value in element.items():
                    if attrib == 'tgt': target = value
                    else:
                        logging.warning( f"be83 Unprocessed {attrib} attribute ({value}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                #if target not in ('w','ior',): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "ref sfm got", repr(sfm) )
                self.thisBook.appendToLastLine( f" \\{element.tag} {target}\\{element.tag}*{text}{(' '+tail) if tail else ''}" )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Saved", f"\\{element.tag} {target}\\{element.tag}*{text}{(' '+tail) if tail else ''}" )
            elif element.tag == 'optionalLineBreak':
                self.thisBook.appendToLastLine( '//' )
            elif element.tag == 'milestone': # e.g., <milestone sfm="pb" attribute=""/> (pb = explicit page break)
                BibleOrgSysGlobals.checkXMLNoText( element, location, 'jzx2' )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'ms23' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'dw24' )
                sfm = attribute = None
                for attrib,value in element.items():
                    if attrib == 'sfm': sfm = value
                    elif attrib == 'attribute': attribute = value
                    else:
                        logging.warning( f"mcd2 Unprocessed {attrib} attribute ({value}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                if sfm not in ('bl','pb',):
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "milestone sfm got", repr(sfm) )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                if sfm=='bl': sfm = 'b'
                self.thisBook.addLine( sfm, '' )
            elif element.tag == 'gw': # e.g., <gw sfm="w" root="Vivivirei ma Viaiaina; Aiaii">vovivirei</gw> glossary word
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'gw24' )
                text, tail = clean(element.text), clean(element.tail)
                sfm = root = None
                for attrib,value in element.items():
                    if attrib == 'sfm': sfm = value
                    elif attrib == 'root': root = value
                    else:
                        logging.warning( f"gcd2 Unprocessed {attrib} attribute ({value}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                self.thisBook.appendToLastLine( f' \\{sfm} {text}\\{sfm}* {tail}' )
                logging.error( f"What should we do with the gw root value: {root!r} ?" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            elif element.tag == 'xt' and BBB == 'GLS':
                logging.warning("No code for handling GLS xt field yet!!!")
                BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'bd34' )
                BibleOrgSysGlobals.checkXMLNoText( element, location, 'kz32' )
                BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'ka81' )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'ka16' )
            else:
                logging.warning( f"df45 Unprocessed {repr(element.tag)} element after {self.thisBook.BBB} {C}:{V} in {location}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
        return V
    # end of USFXXMLBible.loadParagraph


    def loadWordFormatting( self, element, location, BBB:BookCode, C:str, V ) -> None:
        """
        """
        marker, text, tail = element.tag, clean(element.text), clean(element.tail)
        assert marker == 'w'
        BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'bs62' )
        self.thisBook.appendToLastLine( f' \\{marker}' )
        strongs = None
        for attrib,value in element.items():
            if attrib == 's':
                strongs = value
            else:
                logging.warning( f"dj75 Unprocessed {attrib} attribute ({value}) in {location}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
        if strongs:
            assert marker == 'w'
            self.thisBook.appendToLastLine( f' \\str {strongs}\\str*' )
        self.thisBook.appendToLastLine( f' {text}' )
        for subelement in element:
            sublocation = subelement.tag + " of " + location
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "element", repr(element.tag) )
            if subelement.tag == 'f':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USFX.loadParagraph Found footnote at", sublocation, C, V, repr(subelement.text) )
                self.loadFootnote( subelement, sublocation, BBB, C, V )
            else:
                logging.warning( f"sh61 Unprocessed {repr(subelement.tag)} element after {self.thisBook.BBB} {C}:{V} in {location}" )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
        self.thisBook.appendToLastLine( f"\\{marker}*{(' '+tail) if tail else ''}" )


    def loadCharacterFormatting( self, element, location, BBB:BookCode, C:str, V ) -> None:
        """
        """
        marker, text, tail = element.tag, clean(element.text), clean(element.tail)
        BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'cb25' )
        self.thisBook.appendToLastLine( f' \\{marker} {text}' )
        for subelement in element:
            sublocation = subelement.tag + " of " + location
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "element", repr(element.tag) )
            if subelement.tag == 'f':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USFX.loadParagraph Found footnote at", sublocation, C, V, repr(subelement.text) )
                self.loadFootnote( subelement, sublocation, BBB, C, V )
            elif subelement.tag == 'w':
                self.loadWordFormatting( subelement, sublocation, BBB, C, V )
            else:
                logging.warning( f"sf31 Unprocessed {repr(subelement.tag)} element after {self.thisBook.BBB} {C}:{V} in {location}" )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
        self.thisBook.appendToLastLine( f"\\{marker}*{(' '+tail) if tail else ''}" )
    # end of USFXXMLBible.loadCharacterFormatting


    def loadFigure( self, element, location ) -> None:
        """
        """
        BibleOrgSysGlobals.checkXMLNoText( element, location, 'ff36' )
        BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'cf35' )
        figDict = { 'description':'', 'catalog':'', 'size':'', 'location':'', 'copyright':'', 'caption':'', 'reference':'' }
        for subelement in element:
            sublocation = subelement.tag + " of " + location
            figTag, figText = subelement.tag, clean(subelement.text)
            assert figTag in figDict
            figDict[figTag] = '' if figText is None else figText
            BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'jkf5' )
            BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, 'ld18' )
            BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 'hb46' )
        newString = ''
        for j,tag in enumerate( ('description', 'catalog', 'size', 'location', 'copyright', 'caption', 'reference',) ):
            newString += ('' if j==0 else '|') + figDict[tag]
        figTail = clean( element.tail )
        self.thisBook.appendToLastLine( f" \\fig {newString}\\fig*{(' '+figTail) if figTail else ''}" )
    # end of USFXXMLBible.loadFigure


    def loadTable( self, element, location, BBB:BookCode, C:str, V ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"\nUSFXXMLBible.loadTable( {BibleOrgSysGlobals.elementStr( element )}, {location} )" )

        BibleOrgSysGlobals.checkXMLNoText( element, location, 'kg92' )
        BibleOrgSysGlobals.checkXMLNoTail( element, location, 'ka92' )
        BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'ks63' )
        for subelement in element:
            sublocation = subelement.tag + " of " + location
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  subelement is {BibleOrgSysGlobals.elementStr( subelement )} at {sublocation}" )
            if subelement.tag == 'tr':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "table", sublocation )
                self.thisBook.addLine( 'tr', '' )
                BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation, 'sg32' )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'dh82' )
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, 'mniq' )
                for sub2element in subelement:
                    sub2location = sub2element.tag + " of " + sublocation
                    tag, text = sub2element.tag, clean(sub2element.text)
                    if DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  loadTable: tag={text!r}, text={sub2location!r} at {tag}" )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    sub2element is {BibleOrgSysGlobals.elementStr( sub2element )}" )
                    if tag not in ('th', 'thr', 'tc', 'tcr',):
                        logging.warning( f"loadTable: unexpected {sublocation!r} inside 'tr' in table at {tag}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location, 'ah82' )
                    level = None
                    for attrib,value in sub2element.items():
                        if attrib == 'level': level = value
                        else:
                            logging.warning( f"vx25 Unprocessed {attrib} attribute ({value}) in {location}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    marker = tag + (level if level else '')
                    for sub3element in sub2element:
                        sub3location = sub3element.tag + " of " + sub2location
                        BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location, 'bf35' )
                        BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location, 'ls01' )
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3location, 'xc40' )
                        for sub4element in sub3element:
                            sub4location = sub4element.tag + " of " + sub3location
                            BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4location, 'aq41' )
                            BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4location, 'fo20' )
                            BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4location, 'ls42' )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4location, 'vl35' )
                    self.thisBook.appendToLastLine( f' \\{marker} {text}' )
            else:
                logging.warning( f"kv64 Unprocessed {subelement.tag} element after {BBB} {C}:{V} in {sublocation}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
    # end of USFXXMLBible.loadTable


    def loadFootnote( self, element, location, BBB:BookCode, C:str, V ) -> None:
        """
        Handles footnote fields, including xt field.
        """
        text, tail = clean(element.text), clean(element.tail)
        caller = None
        for attrib,value in element.items():
            if attrib == 'caller':
                caller = value
            else:
                logging.warning( f"dg35 Unprocessed {attrib} attribute ({value}) in {location}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
        self.thisBook.appendToLastLine( f" \\f {caller}{(' '+text) if text else ''}" )
        for subelement in element:
            sublocation = subelement.tag + " of " + location
            marker, fText, fTail = subelement.tag, clean(subelement.text), clean(subelement.tail)
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USFX.loadFootnote", repr(caller), repr(text), repr(tail), repr(marker), repr(fText), repr(fTail) )
            if BibleOrgSysGlobals.verbosityLevel > 0 and marker not in ('ref','fr','ft','fq','fv','fk','fqa','it','bd','rq','w'):
                logging.warning( f"USFX.loadFootnote found {caller!r} {marker!r} {fText!r} {fTail!r}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag:
                assert marker in ('ref','fr','ft','fq','fv','fk','fqa','it','bd','rq','xt','w')
            if marker=='ref':
                if not fText:
                    logging.error(f"Expected text in footnote ref field at {BBB} {C}:{V}" )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 'ls13' )
                target = None
                for attrib,value in subelement.items():
                    if attrib == 'tgt': target = value
                    else:
                        logging.warning( f"gs35 Unprocessed {attrib} attribute ({value}) in {sublocation}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                if target:
                    self.thisBook.appendToLastLine( f' \\{marker} {target}\\{marker}*{fText}' )
                else: assert False, "We want to stop here"
            elif marker=='w':
                self.loadWordFormatting( subelement, sublocation, BBB, C, V )
            else:
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, 'dq54' )
                self.thisBook.appendToLastLine( f' \\{marker} {fText}' )
                if marker=='xt' or marker[0]=='f': # Starts with f, e.g., fr, ft
                    for sub2element in subelement:
                        sub2location = sub2element.tag + " of " + sublocation
                        marker2, fText2, fTail2 = sub2element.tag, clean(sub2element.text), clean(sub2element.tail)
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location, 'js72' ) # Wrong! has bd XXXXXXXXXX
                        if marker2 == 'ref':
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, sub2location )
                            if fText2:
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'ft2', marker2, repr(fText2), repr(fTail2), sub2location )
                                self.thisBook.appendToLastLine( fText2 )
                            target = None
                            for attrib,value in sub2element.items():
                                if attrib == 'tgt': target = value # OSIS style reference, e.g., '1SA.27.8'
                                else:
                                    logging.warning( f"hd52 Unprocessed {attrib} attribute ({value}) in {sub2location}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                            if target:
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'tg', marker2, repr(target) )
                                self.thisBook.appendToLastLine( f' \\{marker2} {target}' )
                            else:
                                if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                        elif marker2 == 'w':
                            self.loadWordFormatting( sub2element, sub2location, BBB, C, V )
                        elif marker2 in ('add','nd','wj','rq','sig','sls','bk','k','tl','vp','pn','qs','qt','em','it','bd','bdit','sc','no',): # character formatting
                            self.loadCharacterFormatting( sub2element, sub2location, BBB, C, V )
                        else:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'Ignored marker2', repr(marker2), BBB, C, V )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        if fTail2: self.thisBook.appendToLastLine( fTail2 )
                elif marker == 'w':
                    self.loadWordFormatting( subelement, sublocation, BBB, C, V )
                elif marker in ('add','nd','wj','rq','sig','sls','bk','k','tl','vp','pn','qs','qt','em','it','bd','bdit','sc','no',): # character formatting
                    self.loadCharacterFormatting( subelement, sublocation, BBB, C, V )
                else:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'Ignored marker', repr(marker), BBB, C, V )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            if fTail:
                self.thisBook.appendToLastLine( f'\\{marker}*{fTail}' )
        self.thisBook.appendToLastLine( f"\\f*{(' '+tail) if tail else ''}" )
    # end of USFXXMLBible.loadFootnote


    def loadCrossreference( self, element, location ) -> None:
        """
        Has to handle: <x caller="+"><ref tgt="EXO.30.12">Exodus 30:12</ref></x>
        """
        text, tail = clean(element.text), clean(element.tail)
        caller = None
        for attrib,value in element.items():
            if attrib == 'caller':
                caller = value
            else:
                logging.warning( f"fhj2 Unprocessed {attrib} attribute ({value}) in {location}" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
        self.thisBook.appendToLastLine( f' \\x {caller}' )
        for subelement in element:
            sublocation = subelement.tag + " of " + location
            marker, xText, xTail = subelement.tag, clean(subelement.text), clean(subelement.tail)
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USFX.loadCrossreference", repr(caller), repr(text), repr(tail), repr(marker), repr(xText), repr(xTail) )
            #if BibleOrgSysGlobals.verbosityLevel > 0 and marker not in ('ref','xo','xt',):
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USFX.loadCrossreference found", repr(caller), repr(marker), repr(xText), repr(xTail) )
            if BibleOrgSysGlobals.debugFlag: assert marker in ('ref','xo','xt',)
            if marker=='ref':
                assert xText
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 's1sd' )
                target = None
                for attrib,value in subelement.items():
                    if attrib == 'tgt': target = value
                    else:
                        logging.warning( f"aj41 Unprocessed {attrib} attribute ({value}) in {sublocation}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                if target:
                    self.thisBook.appendToLastLine( f' \\{marker} {target}\\{marker}*{xText}' )
                else: assert False, "We want to stop here"
            else: # xo or xt
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, 'sc35' )
                self.thisBook.appendToLastLine( f' \\{marker} {xText}' )
                if marker[0] == 'x': # Starts with x, e.g., xo, xt
                    for sub2element in subelement:
                        sub2location = sub2element.tag + " of " + sublocation
                        marker2, xText2, xTail2 = sub2element.tag, clean(sub2element.text), clean(sub2element.tail)
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location, 'fs63' )
                        if marker2=='ref':
                            if xText2:
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'xt2', marker2, repr(xText2), repr(xTail2), sub2location )
                                self.thisBook.appendToLastLine( xText2 )
                            target = None
                            for attrib,value in sub2element.items():
                                if attrib == 'tgt': target = value
                                else:
                                    logging.warning( f"USFXXMLBible.loadCrossreference: gs34 Unprocessed {attrib} attribute ({value}) in {sub2location}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            if target: self.thisBook.appendToLastLine( f' \\{marker2} {target}' )
                            else: assert False, "We want to stop here"
                        else: # Why do we get xt's embedded inside other xt's???
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                                vPrint( 'Never', DEBUGGING_THIS_MODULE, f"USFXXMLBible.loadCrossreference: m={xText!r} xTxt={marker2!r} m2={xText2!r} xTxt2={xTail2!r} xTl2={sub2location!r} at {marker}" )
                            logging.critical( "USFXXMLBible.loadCrossreference: Bad nesting of xt:", f"m={xText!r} xTxt={marker2!r} m2={xText2!r} xTxt2={xTail2!r} xTl2={sub2location!r} at {marker}" )
                        if xTail2: self.thisBook.appendToLastLine( xTail2 )
                else: assert False, "We want to stop here"
            if xTail:
                self.thisBook.appendToLastLine( f'\\{marker}*{xTail}' )
        self.thisBook.appendToLastLine( f"\\x*{(' '+tail) if tail else ''}" )
    #end of USFXXMLBible.loadCrossreference
# end of class USFXXMLBible



def createUSFXXMLFile( BibleObject, outputFolderpath:Path, controlDict:dict, validationSchema:str|None=None ) -> tuple|bool:
    """
    Using settings from the given control file,
        converts the USFM information to UTF-8 USFX XML files.

    If a schema is given (either a path or URL), the XML output files are validated.

    Called by BibleWriter.toUSFXXML (which does the set-up).
    """
    ignoredMarkers, unhandledMarkers, unhandledBooks = set(), set(), []

    def writeUSFXBook( xw, BBB:BookCode, bkData ) -> None:
        """ Writes a book to the given USFX XML writerObject. """

        def handleInternalTextMarkersForUSFX( original_text ):
            """
            Handles character formatting markers within the original_text.
            Tries to find pairs of markers and replaces them with html char segments.
            """
            if not original_text: return ''
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, "toUSFXXML:hITM4USFX:", BBB, C, V, marker, "'"+original_text+"'" )
            adjText, problems = convertUSFMCharacterMarkersToXML( original_text )
            for problem in problems:
                logger.error( f"toUSFXXML: {problem} in {BBB} {C}:{V} {marker}:{original_text!r}" )
            if '\\' in adjText:
                logger.critical( f"toUSFXXML: Didn't handle a backslash in {BBB} {C}:{V} {marker}:{original_text!r} now {adjText!r}" )
            return adjText
        # end of createUSFXXMLFile.handleInternalTextMarkersForUSFX

        def handleNotes( text, extras ):
            """ Integrate notes into the text again. """

            def processXRef( USFXxref ):
                """
                Return the USFX XML for the processed cross-reference (xref).

                NOTE: The parameter here already has the /x and /x* removed.

                \\x - \\xo 2:2: \\xt Lib 19:9-10; Diy 24:19.\\xt*\\x* (Backslashes are shown doubled here)
                    gives
                <note style="x" caller="-"><char style="xo" closed="false">1:3: </char><char style="xt">2Kur 4:6.</char></note>
                """
                USFXxrefXML = '<x '
                xoOpen = xtOpen = False
                for j,token in enumerate(USFXxref.split('\\')):
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "toUSFXXML:processXRef", j, "'"+token+"'", "from", '"'+USFXxref+'"', xoOpen, xtOpen )
                    lcToken = token.lower()
                    if j==0: # The first token (but the x has already been removed)
                        USFXxrefXML += ('caller="{}" style="x">' if version>=2 else 'caller="{}">') \
                            .format( token.rstrip() )
                    elif lcToken.startswith('xo '): # xref reference follows
                        if xoOpen: # We have multiple xo fields one after the other (probably an encoding error)
                            if BibleObject.doExtraChecking: assert not xtOpen
                            USFXxrefXML += ' closed="false">' + adjToken + '</char>'
                            xoOpen = False
                        if xtOpen: # if we have multiple cross-references one after the other
                            USFXxrefXML += ' closed="false">' + adjToken + '</char>'
                            xtOpen = False
                        adjToken = token[3:]
                        USFXxrefXML += '<char style="xo"'
                        xoOpen = True
                    elif lcToken.startswith('xo*'):
                        if BibleObject.doExtraChecking: assert xoOpen and not xtOpen
                        USFXxrefXML += '>' + adjToken + '</char>'
                        xoOpen = False
                    elif lcToken.startswith('xt '): # xref text follows
                        if xtOpen: # Multiple xt's in a row
                            if BibleObject.doExtraChecking: assert not xoOpen
                            USFXxrefXML += ' closed="false">' + adjToken + '</char>'
                        if xoOpen:
                            USFXxrefXML += ' closed="false">' + adjToken + '</char>'
                            xoOpen = False
                        adjToken = token[3:]
                        USFXxrefXML += '<char style="xt"'
                        xtOpen = True
                    elif lcToken.startswith('xt*'):
                        if BibleObject.doExtraChecking: assert xtOpen and not xoOpen
                        USFXxrefXML += '>' + adjToken + '</char>'
                        xtOpen = False
                    #elif lcToken in ('xo*','xt*','x*',):
                    #    pass # We're being lazy here and not checking closing markers properly
                    else:
                        logger.critical( f"toUSFXXML: Unprocessed {V!r} token in {token} {BBB}:{C} xref {USFXxref!r}" )
                if xoOpen:
                    if BibleObject.doExtraChecking: assert not xtOpen
                    USFXxrefXML += ' closed="false">' + adjToken + '</char>'
                    xoOpen = False
                if xtOpen:
                    USFXxrefXML += ' closed="false">' + adjToken + '</char>'
                USFXxrefXML += '</x>'
                return USFXxrefXML
            # end of createUSFXXMLFile.processXRef

            def processFootnote( USFXfootnote ):
                """
                Return the USFX XML for the processed footnote.

                NOTE: The parameter here already has the /f and /f* removed.

                \\f + \\fr 1:20 \\ft Su ka kaluwasan te Nawumi ‘keupianan,’ piru ka kaluwasan te Mara ‘masakit se geyinawa.’\\f* (Backslashes are shown doubled here)
                    gives
                <note style="f" caller="+"><char style="fr" closed="false">2:23 </char><char style="ft">Te Hibruwanen: bayew egpekegsahid ka ngaran te “malitan” wey “lukes.”</char></note>
                """
                USFXfootnoteXML = '<f '
                frOpen = fTextOpen = fCharOpen = False
                # Convert any character formatting (including nested markers like \\+em) first, so only the note markers are left to split on
                USFXfootnote, problems = convertUSFMCharacterMarkersToXML( USFXfootnote )
                for problem in problems:
                    logger.error( f"toUSFXXML: {problem} in {BBB} {C}:{V} footnote {USFXfootnote!r}" )
                for j,token in enumerate(USFXfootnote.split('\\')):
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USFX processFootnote", j, "'"+token+"'", frOpen, fTextOpen, fCharOpen, USFXfootnote )
                    lcToken = token.lower()
                    if j==0:
                        USFXfootnoteXML += f'caller="{token.rstrip()}">'
                    elif lcToken.startswith('fr '): # footnote reference follows
                        if frOpen:
                            if BibleObject.doExtraChecking: assert not fTextOpen
                            logger.error( f"toUSFXXML: Two consecutive fr fields in {token} {BBB}:{C} footnote {V!r}" )
                        if fTextOpen:
                            if BibleObject.doExtraChecking: assert not frOpen
                            USFXfootnoteXML += ' closed="false">' + adjToken + '</char>'
                            fTextOpen = False
                        if BibleObject.doExtraChecking: assert not fCharOpen
                        adjToken = token[3:]
                        USFXfootnoteXML += '<char style="fr"'
                        frOpen = True
                    elif lcToken.startswith('fr* '):
                        if BibleObject.doExtraChecking: assert frOpen and not fTextOpen and not fCharOpen
                        USFXfootnoteXML += '>' + adjToken + '</char>'
                        frOpen = False
                    elif lcToken.startswith( FOOTNOTE_CONTENT_MARKER_OPENERS ):
                        if fCharOpen:
                            if BibleObject.doExtraChecking: assert not frOpen
                            USFXfootnoteXML += '>' + adjToken + '</char>'
                            fCharOpen = False
                        if frOpen:
                            if BibleObject.doExtraChecking: assert not fTextOpen
                            USFXfootnoteXML += ' closed="false">' + adjToken + '</char>'
                            frOpen = False
                        if fTextOpen:
                            USFXfootnoteXML += ' closed="false">' + adjToken + '</char>'
                            fTextOpen = False
                        fMarker = lcToken.split()[0] # Get the bit before the space
                        USFXfootnoteXML += f'<char style="{fMarker}"'
                        adjToken = token[len(fMarker)+1:] # Get the bit after the space
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{fMarker!r} {adjToken!r}" )
                        fTextOpen = True
                    elif lcToken.startswith( FOOTNOTE_CONTENT_MARKER_CLOSERS ):
                        #if BibleObject.doExtraChecking: assert fTextOpen and not frOpen and not fCharOpen
                        if frOpen or fCharOpen or not fTextOpen:
                            logger.error( f"toUSFXXML.processFootnote: Problem at {BBB} {C}:{V} in footnote {USFXfootnote!r}" )
                        USFXfootnoteXML += '>' + adjToken + '</char>'
                        fTextOpen = False
                    else: # Could be character formatting (or closing of character formatting)
                        subTokens = lcToken.split()
                        firstToken = subTokens[0]
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "ft", firstToken )
                        if firstToken in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # Yes, confirmed
                            if fCharOpen: # assume that the last one is closed by this one
                                if BibleObject.doExtraChecking: assert not frOpen
                                USFXfootnoteXML += '>' + adjToken + '</char>'
                                fCharOpen = False
                            if frOpen:
                                if BibleObject.doExtraChecking: assert not fCharOpen
                                USFXfootnoteXML += ' closed="false">' + adjToken + '</char>'
                                frOpen = False
                            USFXfootnoteXML += f'<char style="{firstToken}"'
                            adjToken = token[len(firstToken)+1:] # Get the bit after the space
                            fCharOpen = firstToken
                        else: # The problem is that a closing marker doesn't have to be followed by a space
                            if firstToken[-1]=='*' and firstToken[:-1] in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # it's a closing tag (that was followed by a space)
                                if fCharOpen:
                                    if BibleObject.doExtraChecking: assert not frOpen
                                    if not firstToken.startswith( fCharOpen+'*' ): # It's not a matching tag
                                        logger.warning( f"toUSFXXML: {C!r} closing tag doesn't match {V!r} in {firstToken} {fCharOpen}:{BBB} footnote {USFXfootnote!r}" )
                                    USFXfootnoteXML += '>' + adjToken + '</char>'
                                    fCharOpen = False
                                logger.warning( f"toUSFXXML: {V!r} closing tag doesn't match in {firstToken} {BBB}:{C} footnote {USFXfootnote!r}" )
                            else:
                                ixAS = firstToken.find( '*' )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, firstToken, ixAS, firstToken[:ixAS] if ixAS!=-1 else '' )
                                if ixAS!=-1 and ixAS<4 and firstToken[:ixAS] in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # it's a closing tag
                                    if fCharOpen:
                                        if BibleObject.doExtraChecking: assert not frOpen
                                        if not firstToken.startswith( fCharOpen+'*' ): # It's not a matching tag
                                            logger.warning( f"toUSFXXML: {C!r} closing tag doesn't match {V!r} in {firstToken} {fCharOpen}:{BBB} footnote {USFXfootnote!r}" )
                                        USFXfootnoteXML += '>' + adjToken + '</char>'
                                        fCharOpen = False
                                    logger.warning( f"toUSFXXML: {V!r} closing tag doesn't match in {firstToken} {BBB}:{C} footnote {USFXfootnote!r}" )
                                else:
                                    logger.critical( f"toUSFXXML: Unprocessed {firstToken!r} token in {BBB} {C}:{V} footnote {USFXfootnote!r}" )
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers )
                                    #assert False, "We want to stop here"
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  ", frOpen, fCharOpen, fTextOpen )
                if frOpen:
                    logger.warning( f"toUSFXXML: Unclosed 'fr' token in {BBB} {C}:{V} footnote {USFXfootnote!r}" )
                    if BibleObject.doExtraChecking: assert not fCharOpen and not fTextOpen
                    USFXfootnoteXML += ' closed="false">' + adjToken + '</char>'
                if fCharOpen: logger.warning( f"toUSFXXML: Unclosed {V!r} token in {fCharOpen} {BBB}:{C} footnote {USFXfootnote!r}" )
                if fTextOpen: USFXfootnoteXML += ' closed="false">' + adjToken + '</char>'
                USFXfootnoteXML += '</f>'
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '', USFXfootnote, USFXfootnoteXML )
                return USFXfootnoteXML
            # end of createUSFXXMLFile.processFootnote


            adjText = text
            if extras:
                offset = 0
                for extra in extras: # do any footnotes and cross-references
                    extraType, extraIndex, extraText, cleanExtraText = extra
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C}:{V} Text={extraIndex!r} eT={text}, eI={extraType}, eText={extraText!r}" )
                    adjIndex = extraIndex - offset
                    lenT = len( adjText )
                    if adjIndex > lenT: # This can happen if we have verse/space/notes at end (and the space was deleted after the note was separated off)
                        logger.warning( f"toUSFXXML: Space before note at end of verse in {BBB} {C}:{V} has been lost" )
                        # No need to adjust adjIndex because the code below still works
                    elif adjIndex<0 or adjIndex>lenT: # The extras don't appear to fit correctly inside the text
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSFXXML: Extras don't fit inside verse at {BBB} {C}:{V}: eI={extraIndex} o={offset} len={len(text)} aI={adjIndex}" )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Verse={text!r}" )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Extras={extras!r}" )
                    #assert 0 <= adjIndex <= len(verse)
                    #adjText = checkText( extraText, checkLeftovers=False ) # do any general character formatting
                    #if adjText!=extraText: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"processXRefsAndFootnotes: {extraType}@{extraIndex}-{offset}={adjIndex} {extraText!r} now {adjText!r}" )
                    if extraType == 'fn':
                        extra = processFootnote( MLWriter.escape_characters( extraText ) )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "fn got", extra )
                    elif extraType == 'xr':
                        extra = processXRef( MLWriter.escape_characters( extraText ) )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "xr got", extra )
                    elif extraType == 'fig':
                        logger.critical( "USXFXML figure not handled yet" )
                        extra = '' # temp
                        #extra = processFigure( extraText )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "fig got", extra )
                    elif extraType == 'str':
                        extra = '' # temp
                    elif extraType == 'sem':
                        extra = '' # temp
                    elif extraType == 'vp':
                        extra = f"\\vp {extraText}\\vp*" # Will be handled later
                    elif extraType == 'ww':
                        extra = '' # temp
                    else:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSFXXML.handleNotes: Unexpected {extraType=}" )
                        extra = f"--UNKNOWN {extraType} EXTRA--"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "was", verse )
                    adjText = adjText[:adjIndex] + str(extra) + adjText[adjIndex:]
                    offset -= len( extra )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "now", verse )
            return adjText
        # end of createUSFXXMLFile.handleNotes

        USFXAbbrev = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()
        if not USFXAbbrev:
            logger.error( f"toUSFXXML: Can't write {BBB} USFX book because no USFM code available" )
            unhandledBooks.append( BBB )
            return

        version = 2
        xtra = ' ' if version<2 else ''
        C, V = '-1', '-1' # So first/id line starts at -1:0
        xw.writeLineOpen( 'book', ('id',USFXAbbrev) )
        haveOpenPara = paraJustOpened = False
        openParaTag = 'p'
        gotVP = None
        for processedBibleEntry in bkData._processedLines: # Process internal Bible data lines
            marker, originalMarker, text, extras = processedBibleEntry.getMarker(), processedBibleEntry.getOriginalMarker(), processedBibleEntry.getAdjustedText(), processedBibleEntry.getExtras()
            text, extras = removeMilestonesAndAttributes( text, extras ) # This format doesn't have them
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker=='v=' or marker=='c#':
                continue # Just ignore added markers — not needed here
            if marker == 'cl¤': marker = 'cl' # Our marker for a chapter label (for the whole book) before chapter 1 (¤ isn't valid in an XML name)
            if marker in USFM_PRECHAPTER_MARKERS:
                if BibleObject.doExtraChecking:
                    assert C=='-1' or marker=='rem' or marker.startswith('mte')
                V = advancePrechapterV( V )
            getMarkerContentType = usfm_markers_py.get_marker_content_type( marker )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, marker, getMarkerContentType, haveOpenPara, paraJustOpened )

            adjText = handleNotes( text, extras )
            if marker == 'id':
                if haveOpenPara: # This should never happen coz the ID line should have been the first line in the file
                    logger.error( "toUSFXXML: Book {}{} has a id line inside an open paragraph: {!r}".format( BBB, f" ({USFXAbbrev})" if USFXAbbrev!=BBB else '', adjText ) )
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                    xw.writeLineClose( openParaTag )
                    haveOpenPara = False
                adjTxLen = len( adjText )
                if adjTxLen<3 or (adjTxLen>3 and adjText[3]!=' '): # Doesn't seem to have a standard BBB at the beginning of the ID line
                    logger.warning( "toUSFXXML: Book {}{} has a non-standard id line: {!r}".format( BBB, f" ({USFXAbbrev})" if USFXAbbrev!=BBB else '', adjText ) )
                if adjText[0:3] != USFXAbbrev:
                    logger.error( "toUSFXXML: Book {}{} might be incorrect — we got: {!r}".format( BBB, f" ({USFXAbbrev})" if USFXAbbrev!=BBB else '', adjText[0:3] ) )
                adjText = adjText[4:] # Remove the book code from the ID line because it's put in as an attribute
                if adjText: xw.writeLineOpenClose( 'id', handleInternalTextMarkersForUSFX(adjText)+xtra, ('code',USFXAbbrev) )
                elif not text: logger.error( f"toUSFXXML: {BBB} {C}:{V} has a blank id line that was ignored" )

            elif marker == 'c':
                if haveOpenPara:
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                    xw.writeLineClose( openParaTag )
                    haveOpenPara = False
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, 'C', repr(text), repr(adjText) )
                C, V = text, '0' # not adjText!
                xw.writeLineOpenSelfclose( 'c', ('id',C) )
                if adjText != text:
                    logger.warning( f"toUSFXXML: Lost additional note text on c for {BBB} {C!r}" )
            elif marker == 'c~': # Don't really know what this stuff is!!!
                if not adjText: logger.warning( "toUSFXXML: Missing text for c~" ); continue
                # TODO: We haven't stripped out character fields from within the text — not sure how USFX handles them yet
                xw.removeFinalNewline( suppressFollowingIndent=True )
                xw.writeLineText( handleInternalTextMarkersForUSFX(adjText)+xtra, noTextCheck=True ) # no checks coz might already have embedded XML
            elif marker == 'vp#': # This precedes a v field and has the verse number to be printed
                gotVP = adjText # Just remember it for now
            elif marker == 'v':
                V = adjText
                if gotVP: # this is the verse number to be published
                    adjText = gotVP
                    gotVP = None
                if paraJustOpened: paraJustOpened = False
                else:
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                 # Remove anything that'll cause a big XML problem later
                if adjText:
                    xw.writeLineOpenSelfclose( 'v', ('id',adjText.replace('<','').replace('>','').replace('"','')) )

            elif marker in ('v~','XXXp~',):
                if not adjText: logger.warning( f"toUSFXXML: Missing text for {marker}" ); continue
                # TODO: We haven't stripped out character fields from within the verse — not sure how USFX handles them yet
                xw.removeFinalNewline( suppressFollowingIndent=True )
                xw.writeLineText( handleInternalTextMarkersForUSFX(adjText)+xtra, noTextCheck=True ) # no checks coz might already have embedded XML
            elif getMarkerContentType == 'N': # N = never, e.g., b, nb
                if haveOpenPara:
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                    xw.writeLineClose( openParaTag )
                    haveOpenPara = False
                if adjText:
                    logger.error( f"toUSFXXML: {BBB} {C}:{V} has a {originalMarker} line containing text ({adjText!r}) that was ignored" )
                xw.writeLineOpenSelfclose( marker )
            elif getMarkerContentType == 'S': # S = sometimes, e.g., p,pi,q,q1,q2,q3,q4,m
                if haveOpenPara:
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                    xw.writeLineClose( openParaTag )
                    haveOpenPara = False
                if not adjText: xw.writeLineOpen( originalMarker )
                else:
                    xw.writeLineOpenText( originalMarker, handleInternalTextMarkersForUSFX(adjText)+xtra, noTextCheck=True ) # no checks coz might already have embedded XML
                openParaTag = originalMarker # Might be q1, etc.
                haveOpenPara = paraJustOpened = True
            else:
                #assert getMarkerContentType == 'A' # A = always, e.g.,  ide, mt, h, s, ip, etc.
                if getMarkerContentType != 'A':
                    logger.debug( f"BibleWriter.toUSFXXML: ToProgrammer — should be 'A': {marker!r} is {getMarkerContentType!r} Why?" )
                if haveOpenPara:
                    xw.removeFinalNewline( suppressFollowingIndent=True )
                    xw.writeLineClose( openParaTag )
                    haveOpenPara = False
                xw.writeLineOpenClose( marker, handleInternalTextMarkersForUSFX(adjText)+xtra, noTextCheck=True ) # no checks coz might already have embedded XML
        if haveOpenPara:
            xw.removeFinalNewline( suppressFollowingIndent=True )
            xw.writeLineClose( openParaTag )
        xw.writeLineClose( 'book' )
    # end of createUSFXXMLFile.writeUSFXBook

    # Set-up our Bible reference system
    if 'PublicationCode' not in controlDict or controlDict['PublicationCode'] == 'GENERIC':
        BOS = BibleObject.genericBOS
        BRL = BibleObject.genericBRL
    else:
        BOS = BibleOrganisationalSystem( controlDict['PublicationCode'] )
        BRL = BibleReferenceList( BOS, BibleObject=None )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to USFX XML format…" )
    #USFXOutputFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( "USFX output/' )
    #if not os.access( USFXOutputFolder, os.F_OK ): os.mkdir( USFXOutputFolder ) # Make the empty folder if there wasn't already one there

    try: filename = BibleOrgSysGlobals.makeSafeFilename( controlDict['usfxOutputFilename'] )
    except KeyError: filename = 'Bible.usfx'
    xw = MLWriter( filename, outputFolderpath )
    #xw = MLWriter( BibleOrgSysGlobals.makeSafeFilename( USFXNumber+USFXAbbrev+"_usfx.xml" ), outputFolderpath )
    xw.setHumanReadable( 'All' ) # Can be set to 'All', 'Header', or 'None' — one output file went from None/Header=4.7MB to All=5.7MB
    xw.spaceBeforeSelfcloseTag = True # Try to imitate Haiola output as closely as possible
    #xw.start( lineEndings='w', writeBOM=True ) # Try to imitate Haiola output as closely as possible
    xw.start()
    xw.writeLineOpen( 'usfx', [('xmlns:xsi',"http://eBible.org/usfx.xsd"), ('xsi:noNamespaceSchemaLocation',"usfx-2013-08-05.xsd")] )
    languageCode = BibleObject.getSetting( 'ISOLanguageCode' )
    #if languageCode is None and 'Language' in BibleObject.settingsDict and len(BibleObject.settingsDict['Language'])==3:
        #languageCode = BibleObject.settingsDict['Language']
    if languageCode: xw.writeLineOpenClose( 'languageCode', languageCode )
    for BBB,bookData in BibleObject.books.items(): # Process each Bible book
        writeUSFXBook( xw, BBB, bookData )
    xw.writeLineClose( 'usfx' )
    xw.close()
    if validationSchema: validationResults = xw.validate( validationSchema ) # Returns a 3-tuple: intCode, logString, errorLogString

    if ignoredMarkers:
        logger.info( f"toUSFXXML: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored toUSFXXML markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logger.warning( f"toUSFXXML: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toUSFXXML markers were {unhandledMarkers}" )
    if unhandledBooks:
        logger.warning( f"toUSFXXML: Unhandled books were {unhandledBooks}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toUSFXXML books were {unhandledBooks}" )

    # Now create a zipped version
    filepath = os.path.join( outputFolderpath, filename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} USFX file…" )
    zf = zipfile.ZipFile( filepath+'.zip', 'w', compression=zipfile.ZIP_DEFLATED )
    zf.write( filepath, filename )
    zf.close()

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toUSFXXML finished successfully." )
    if validationSchema: return validationResults # Returns a 3-tuple: intCode, logString, errorLogString
    return True
# end of USFXXMLBible.createUSFXXMLFile


def briefDemo() -> None:
    """
    Demonstrate reading and checking some Bible databases.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 0: # demo the file checking code -- first with the whole folder and then with only one folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFXTest1/' )
        resultA1 = USFXXMLBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA1", resultA1 )
        resultA2 = USFXXMLBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA2", resultA2 )
        resultA3 = USFXXMLBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA3", resultA3 )

        #testSubfolder = os.path.join( testFolder, 'nrsv_update/' )
        #resultB1 = USFXXMLBibleFileCheck( testSubfolder )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestB1", resultB1 )
        #resultB2 = USFXXMLBibleFileCheck( testSubfolder, autoLoad=True, autoLoadBooks=True )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestB2", resultB2 )


    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1:
        testData = (
                    ('ASV', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFXTest1/') ),
                    ) # You can put your USFX test folder here

        for name, testFolder in testData:
            if os.access( testFolder, os.R_OK ):
                UsfxB = USFXXMLBible( testFolder, name )
                UsfxB.load()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfxB )
                if BibleOrgSysGlobals.strictCheckingFlag: UsfxB.check()
                if BibleOrgSysGlobals.commandLineArguments.export: UsfxB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                #UsfxBErrors = UsfxB.getCheckResults()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfxBErrors )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfxB.getVersification() )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfxB.getAddedUnits() )
                #for ref in ('GEN','Genesis','GeNeSiS','Gen','MrK','mt','Prv','Xyz',):
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Looking for", ref )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Tried finding {ref!r} in {name!r}: got {UsfxB.getXRefBBB( ref )!r}" )
                break
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )
# end of USFXXMLBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 0: # demo the file checking code -- first with the whole folder and then with only one folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFXTest1/' )
        resultA1 = USFXXMLBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA1", resultA1 )
        resultA2 = USFXXMLBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA2", resultA2 )
        resultA3 = USFXXMLBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestA3", resultA3 )

        #testSubfolder = os.path.join( testFolder, 'nrsv_update/' )
        #resultB1 = USFXXMLBibleFileCheck( testSubfolder )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestB1", resultB1 )
        #resultB2 = USFXXMLBibleFileCheck( testSubfolder, autoLoad=True, autoLoadBooks=True )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "TestB2", resultB2 )


    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1:
        testData = (
                    ('GLW', BiblesFolderpath.joinpath( '/USFX Bibles/Haiola USFX test versions/eng-glw_usfx/') ),
                    ('ASV', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFXTest1/') ),
                    ('Tst', BiblesFolderpath.joinpath( 'Formats/USFX/') ,),
                    ('AGM', BiblesFolderpath.joinpath( 'USFX Bibles/Haiola USFX test versions/agm_usfx/'),),
                    ('HBO', BiblesFolderpath.joinpath( 'USFX Bibles/Haiola USFX test versions/hbo_usfx/'),),
                    ('ZIA', BiblesFolderpath.joinpath( 'USFX Bibles/Haiola USFX test versions/zia_usfx/'),),
                    ) # You can put your USFX test folder here

        for name, testFolder in testData:
            if os.access( testFolder, os.R_OK ):
                UsfxB = USFXXMLBible( testFolder, name )
                UsfxB.load()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfxB )
                if BibleOrgSysGlobals.strictCheckingFlag: UsfxB.check()
                if BibleOrgSysGlobals.commandLineArguments.export: UsfxB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
                #UsfxBErrors = UsfxB.getCheckResults()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfxBErrors )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfxB.getVersification() )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfxB.getAddedUnits() )
                #for ref in ('GEN','Genesis','GeNeSiS','Gen','MrK','mt','Prv','Xyz',):
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Looking for", ref )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Tried finding {ref!r} in {name!r}: got {UsfxB.getXRefBBB( ref )!r}" )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )
# end of USFXXMLBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )


    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of USFXXMLBible.py
