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
import re
import sys
import logging
from pathlib import Path
import multiprocessing
from xml.etree.ElementTree import ElementTree, ParseError
import zipfile
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKept, countNotKeptAttribute, countNotKeptElement
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BookCode import BookCode
from BibleOrgSys.InputOutput.MLWriter import MLWriter
from BibleOrgSys.Internals.InlineMarkup import getFigureFields, removeMilestonesAndAttributes, replaceCharacterMarkers, getSourceMarker, \
                            convertUSFMCharacterMarkersToXML, advancePrechapterV, parseAttributes
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BibleReferences import BibleReferenceList
import usfm_markers_py
from usfm_markers_py import USFM_PRECHAPTER_MARKERS


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "USFXBible"
PROGRAM_NAME = "USFX XML Bible handler"
PROGRAM_VERSION = '0.47'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


OPTIONAL_LINE_BREAK_RE = re.compile( r'(<[^>]*>)|(?<!:)//' ) # But not inside an XML tag, e.g., in the attributes of a word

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



USFX_FIGURE_PARTS = ('description', 'catalog', 'size', 'location', 'copyright', 'caption', 'reference')
USFX_WORD_ATTRIBUTES = (('l','lemma'), ('s','strong'), ('m','x-morph'), ('srcloc','srcloc')) # USFX and USFM names

# Character formatting that has its own USFX elements -- anything else goes into <cs sfm="…">
USFX_CHARACTER_ELEMENTS = {'qt','nd','tl','qs','qac','sls','dc','bk','k','add','sig','bd','it','bdit','sc','wj','rq','em','w'}
USFX_TEXT_ONLY_CHARACTER_ELEMENTS = {'va','vp','pn','ord','no','ndx','wh','wg','ior','fs'}
USFX_NOTE_CHARACTER_ELEMENTS = {'nd','tl','it','qt','sls','dc','bdit','bk','pn','k','ord','add','bd','sc','wh','wg','wj','em'}
USFX_NOTE_ELEMENTS = {'fp','fr','fk','fq','fqa','fl','fdc','fv','ft','fm','xo','xk','xq','xt','xot','xnt','xdc'}

CHAR_ELEMENT_RE = re.compile( r'<char style="([^"]+)"(?: closed="false")?>|</char>' )
NOTE_MARKER_RE = re.compile( r'\\\+?((?:f|x)[a-z]+)(\*| |$)' )
XT_FIELD_RE = re.compile( r'\\(\+?)xt ([^|]*?)(?:\|[^\\]*)?\\\1xt\*' ) # e.g., \\xt Mark 1:2\\xt*
TABLE_CELL_RE = re.compile( r'\\(thr|th|tcr|tc)(\d?)(?:-\d)?(?: |$)' )


def clean( elementText ):
    """
    Given some text from an XML element (which might be None)
        return a stripped value and with internal CRLF characters replaced by spaces.
    """
    if elementText is not None:
        return elementText.strip().replace( '\r\n', ' ' ).replace( '\n', ' ' ).replace( '\r', ' ' )
# end of clean



USFX_REFERENCE_TARGET_RE = re.compile( r'([A-Z1-4][A-Z0-9]{2})\.(\d+)(?:\.(\d+))?(?:-\1\.(\d+)(?:\.(\d+))?)?' ) # e.g., ISA.7.14 or ISA.7.14-ISA.7.15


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
                    countNotKeptAttribute( self.XMLTree, attrib )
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
                    countNotKeptElement( element )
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

        self.countUnusedFiles( [self.sourceFilename] ) # Also loads the information files that come with USFX Bibles from eBible.org
        self.doPostLoadProcessing()
    # end of USFXXMLBible.load


    def loadBook( self, bookElement ) -> None:
        """
        Load the book container from the XML data file.

        The XML is converted back into USFM lines.
        """
        assert bookElement.tag == 'book'
        bookCode = bookElement.get( 'id' )
        if not bookCode and bookElement.find( 'id' ) is not None: bookCode = bookElement.find( 'id' ).get( 'id' )
        for attrib,value in bookElement.items():
            if attrib != 'id':
                logging.warning( f"bce3 Unprocessed {attrib} attribute ({value}) in {self.name} USFX {bookCode} book" )
                countNotKeptAttribute( bookElement, attrib )
        try: BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( bookCode )
        except (KeyError, TypeError):
            logging.critical( f"USFXXMLBible.loadBook: Skipped a book with an unknown {bookCode!r} book code in {self.name}" )
            countNotKept( 'books with an unknown book code' )
            return
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"USFXXMLBible.loadBook: Loading {BBB} from {self.name}…" )

        # Now create our actual book
        self.thisBook = BibleBook( self, BBB )
        self.thisBook.objectNameString = 'USFX XML Bible Book object'
        self.thisBook.objectTypeString = 'USFX'

        self._C, self._V = '-1', '-1' # So first/id line starts at -1:0
        self._lineMarker, self._linePieces, self._openCharacterMarkers = None, [], [] # The USFM line that's being assembled
        self.loadContents( bookElement, bookCode )
        self.finishLine()
        self.stashBook( self.thisBook )
    # end of USFXXMLBible.loadBook


    def finishLine( self ) -> None:
        """
        Save the USFM line that's being assembled (if any).
        """
        text = re.sub( r'\s+', ' ', ''.join( self._linePieces ) ).strip()
        if self._lineMarker is not None:
            self.thisBook.addLine( self._lineMarker, text )
        elif text: # e.g., loose text after a paragraph
            self.thisBook.appendToLastLine( ' ' + text )
        self._lineMarker, self._linePieces = None, []
    # end of USFXXMLBible.finishLine


    def startLine( self, marker:str, text:str='' ) -> None:
        """
        Start a new USFM line (after finishing the previous one).
        """
        # Any open character markers can't go across lines, so close them and then reopen them
        reopeners = ''.join( f"\\{'+' if j else ''}{openMarker} " for j,openMarker in enumerate( self._openCharacterMarkers ) )
        for j in range( len(self._openCharacterMarkers)-1, -1, -1 ):
            self._linePieces.append( f"\\{'+' if j else ''}{self._openCharacterMarkers[j]}*" )
        self.finishLine()
        self._lineMarker, self._linePieces = marker, [text, reopeners]
    # end of USFXXMLBible.startLine


    def loadContents( self, element, bookCode:str ) -> None:
        """
        Load the text and all the subelements of the given element.

        This is recursive because USFX allows most elements to be nested.
        """
        if element.text: self._linePieces.append( element.text )
        for subelement in element:
            self.loadElement( subelement, bookCode )
            if subelement.tail: self._linePieces.append( subelement.tail )
    # end of USFXXMLBible.loadContents


    def loadElement( self, element, bookCode:str ) -> None:
        """
        Load one USFX element, which might be a paragraph, a milestone (like c and v), a note, or some character formatting.
        """
        tag, sfm, level = element.tag, element.get( 'sfm' ), element.get( 'level' )
        location = f"{tag} of {self.name} USFX {self.thisBook.BBB} {self._C}:{self._V}"

        if tag == 'v':
            self._V = element.get( 'id' ) or element.text
            if not self._V:
                logging.critical( f"USFXXMLBible: Verse number is missing in {location}" )
                return
            published = element.get( 'vp' )
            self.startLine( 'v', self._V + ' ' + ( f'\\vp {published}\\vp* ' if published else '' ) )
        elif tag == 'c':
            self._C, self._V = element.get( 'id' ) or (element.text or '').strip(), '0'
            self.startLine( 'c', self._C )
            self.finishLine()
        elif tag in ('ve','languageCode','generated'): pass # Verse ends don't exist in USFM
        elif tag == 'id':
            self.startLine( 'id', bookCode + ' ' )
            self.loadContents( element, bookCode )
            self.finishLine()
        elif tag == 'ide':
            self.startLine( 'ide', ( element.get( 'charset' ) or '' ) + ' ' )
            self.loadContents( element, bookCode )
            self.finishLine()
        elif tag == 'cp':
            self.startLine( 'cp', element.get( 'id' ) or element.text or '' )
            self.finishLine()
        elif tag == 'ca':
            self.finishLine()
            self.thisBook.appendToLastLine( f' \\ca {(element.text or "").strip()}\\ca*' )
        elif tag in ('milestone','sectionBoundary') and sfm: # e.g., <milestone sfm="pb" attribute=""/> (pb = explicit page break)
            self.startLine( 'b' if sfm=='bl' else sfm+(level or '') )
            self.loadContents( element, bookCode )
        elif tag == 'optionalLineBreak': self._linePieces.append( '//' )
        elif tag == 'table': self.loadContents( element, bookCode )
        elif tag == 'tr':
            self.startLine( 'tr' )
            for cell in element:
                if cell.tag not in ('th','thr','tc','tcr'):
                    logging.warning( f"USFXXMLBible: Unexpected {cell.tag!r} inside {location}" )
                    self.loadElement( cell, bookCode )
                    continue
                self._linePieces.append( f" \\{cell.tag}{cell.get( 'level' ) or ''} " )
                self.loadContents( cell, bookCode )
        elif tag in ('f','ef','x','ex','fe'): self.loadNote( element, bookCode )
        elif tag == 'fig': self.loadFigure( element )
        elif tag == 'ref': # The text has the visible reference
            target = USFX_REFERENCE_TARGET_RE.fullmatch( element.get( 'tgt' ) or '' )
            if target and element.text and element.text.strip(): # e.g., \\ref 7:14|ISA 7:14\\ref*
                bookAbbreviation, C, V, endC, endV = target.groups()
                loc = f'{bookAbbreviation} {C}' + ( f':{V}' if V else '' )
                if endC: loc += f'-{endV}' if endC==C and endV else f'-{endC}:{endV}' if endV else f'-{endC}'
                self._linePieces.append( '\\ref ' )
                self.loadContents( element, bookCode )
                self._linePieces.append( f'|{loc}\\ref*' )
            else: self.loadContents( element, bookCode )
        elif tag in ('p','q','s','d','b','h','cl','mt','rem','periph') or usfm_markers_py.is_newline_marker( tag ) or tag=='toc':
            # Note that BOS USFX files before v0.13.6 had elements like <q1>
            if tag == 'rem' and self._openCharacterMarkers: return
            self.startLine( ( sfm if sfm else tag ) + ( level or '' ) )
            self.loadContents( element, bookCode )
            self.finishLine()
        else:
            if tag in ('cs','gw','wtp','da') and sfm: marker = sfm
            elif tag == 'char' and element.get( 'style' ): marker = element.get( 'style' ) # From BOS before v0.13.6
            else: marker = tag
            if not usfm_markers_py.is_valid_marker( marker ) and marker != 'w':
                logging.warning( f"USFXXMLBible: Unexpected {marker!r} character formatting in {location}" )
            attributes = [f'{name}="{element.get( attribute )}"' for attribute,name in USFX_WORD_ATTRIBUTES if element.get( attribute )]
            self.loadCharacterFormatting( element, marker, attributes, bookCode )
    # end of USFXXMLBible.loadElement


    def loadCharacterFormatting( self, element, marker:str, attributes:list[str], bookCode:str ) -> None:
        """
        Load an element with character formatting, e.g., <nd>LORD</nd>, which might also have other elements inside it.
        """
        if element.text and element.text[0].isspace(): self._linePieces.append( ' ' ) # because the one after the marker isn't part of the text
        plus = '+' if self._openCharacterMarkers else ''
        self._linePieces.append( f'\\{plus}{marker} ' )
        self._openCharacterMarkers.append( marker )
        self.loadContents( element, bookCode )
        self._openCharacterMarkers.pop()
        if attributes: self._linePieces.append( '|' + ' '.join( attributes ) )
        self._linePieces.append( f'\\{plus}{marker}*' )
    # end of USFXXMLBible.loadCharacterFormatting


    def loadNote( self, element, bookCode:str ) -> None:
        """
        Load a footnote or cross-reference, e.g., <f caller="+"><fr>1:3 </fr><ft>Or Judah</ft></f>
            or <x caller="+"><ref tgt="EXO.30.12">Exodus 30:12</ref></x>
        """
        savedMarkers, self._openCharacterMarkers = self._openCharacterMarkers, [] # A note doesn't close any character formatting that it's inside
        self._linePieces.append( f"\\{element.tag} {element.get( 'caller' ) or '+'} " )
        if element.text: self._linePieces.append( element.text )
        for subelement in element:
            marker = subelement.get( 'style' ) if subelement.tag=='char' else subelement.tag
            if marker and marker[0] in 'fx' and marker not in ('f','x','fig','fs'): # A note marker like fr, ft, xo, xt
                self._linePieces.append( f'\\{marker} ' )
                self.loadContents( subelement, bookCode )
                if marker == 'fv' or subelement.tail and subelement.tail.strip():
                    self._linePieces.append( f'\\{marker}*' )
            else: self.loadElement( subelement, bookCode )
            if subelement.tail: self._linePieces.append( subelement.tail )
        self._linePieces.append( f'\\{element.tag}*' )
        self._openCharacterMarkers = savedMarkers
    # end of USFXXMLBible.loadNote


    def loadFigure( self, element ) -> None:
        """
        Load the parts of a figure.
        """
        parts = [' '.join( ( element.findtext( name ) or '' ).split() ) for name in USFX_FIGURE_PARTS]
        self._linePieces.append( f"\\fig {'|'.join( parts )}\\fig*" )
    # end of USFXXMLBible.loadFigure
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

        def convertCharacterFormatting( USFMtext:str, insideNote:bool=False ) -> str:
            """
            Convert USFM character markers to USFX elements, e.g., <nd>LORD</nd> or <cs sfm="sup">2</cs>.

            The other parts of the text must already be escaped for XML.
            """
            if not insideNote and 'xt ' in USFMtext: # A cross-reference in the text, e.g., in an introduction
                USFMtext = XT_FIELD_RE.sub( r'\2', USFMtext )
            text, problems = convertUSFMCharacterMarkersToXML( USFMtext )
            for problem in problems:
                logger.error( f"toUSFXXML: {problem} in {BBB} {C}:{V} {marker}:{USFMtext!r}" )
            pieces, openStack, lastIndex = [], [], 0
            for match in CHAR_ELEMENT_RE.finditer( text ):
                pieces.append( text[lastIndex:match.start()] )
                lastIndex = match.end()
                if match.group( 1 ): # An opening tag
                    openStack.append( (match.group( 1 ), len(pieces)) )
                    pieces.append( '' ) # Filled in when it's closed
                else:
                    name, ix = openStack.pop()
                    if insideNote: gotElement = name in USFX_NOTE_CHARACTER_ELEMENTS or name in USFX_NOTE_ELEMENTS
                    else: gotElement = name in USFX_CHARACTER_ELEMENTS \
                                        or name in USFX_TEXT_ONLY_CHARACTER_ELEMENTS and not any( '<' in piece for piece in pieces[ix+1:] )
                    pieces[ix] = f'<{name}>' if gotElement else f'<cs sfm="{name}">'
                    pieces.append( f'</{name}>' if gotElement else '</cs>' )
            pieces.append( text[lastIndex:] )
            return ''.join( pieces )
        # end of createUSFXXMLFile.convertCharacterFormatting

        def getNoteXML( tag:str, noteText:str ) -> str:
            """
            Return the USFX XML for a footnote or cross-reference, e.g., from + \\fr 1:3 \\ft Or Judah
                to <f caller="+"><fr>1:3 </fr><ft>Or Judah</ft></f>
            """
            text = convertCharacterFormatting( MLWriter.escape_characters( noteText ), insideNote=True )
            ixMarker = min( [ix for ix in (text.find('\\'),text.find('<')) if ix!=-1], default=-1 )
            if ixMarker == -1: caller, _space, text = text.partition( ' ' )
            else: caller, text = text[:ixMarker], text[ixMarker:]
            if ' ' in caller.strip(): # There's some text before the first marker
                caller, _space, initialText = caller.partition( ' ' )
                text = initialText + text
            pieces, closer, lastIndex = [], '', 0
            for match in NOTE_MARKER_RE.finditer( text ):
                pieces.append( text[lastIndex:match.start()] + closer )
                lastIndex, closer = match.end(), ''
                if match.group( 2 ) != '*': # Any new note marker closes the previous one
                    name = match.group( 1 )
                    pieces.append( f'<{name}>' if name in USFX_NOTE_ELEMENTS else f'<cs sfm="{name}">' )
                    closer = f'</{name}>' if name in USFX_NOTE_ELEMENTS else '</cs>'
            pieces.append( text[lastIndex:] + closer )
            noteXML = ''.join( pieces )
            if '\\' in noteXML:
                logger.critical( f"toUSFXXML: Didn't handle a backslash in {BBB} {C}:{V} note {noteText!r}" )
            return f'<{tag} caller="{caller.strip() or "+"}">{noteXML}</{tag}>'
        # end of createUSFXXMLFile.getNoteXML

        def getFigureXML( figureText:str ) -> str:
            """
            Return the USFX XML for a figure, from either the USFM2 or USFM3 fields.
            """
            parts = getFigureFields( figureText )
            return '<fig>' + ''.join( f'<{name}>{MLWriter.escape_characters( part.strip() )}</{name}>' for name,part in zip( USFX_FIGURE_PARTS, parts ) ) + '</fig>'
        # end of createUSFXXMLFile.getFigureXML

        def getInlineXML( text:str, extras ) -> str:
            """
            Return the USFX XML for the text with its character formatting, and with the notes put back in.
            """
            pieces, lastIndex = [], 0
            for extraType, extraIndex, extraText, _cleanExtraText in extras or ():
                if extraIndex > len(text): # This can happen if we have verse/space/notes at end (and the space was deleted after the note was separated off)
                    logger.warning( f"toUSFXXML: Space before note at end of verse in {BBB} {C}:{V} has been lost" )
                index = max( lastIndex, min( extraIndex, len(text) ) )
                if extraType == 'ww': # The attributes of the word that finishes here, e.g., light|strong="G5457"
                    word, _bar, attributeString = extraText.partition( '|' )
                    attributeDict = dict( parseAttributes( 'w', attributeString ) )
                    attributes = ''.join( f''' {attribute}="{MLWriter.escape_characters( attributeDict[name] ).replace( '"', '&quot;' )}"'''
                                                for attribute,name in USFX_WORD_ATTRIBUTES if attributeDict.get( name ) )
                    if word and attributes and text[lastIndex:index].endswith( word ):
                        pieces += (MLWriter.escape_characters( text[lastIndex:index-len(word)] ), f'<w{attributes}>{MLWriter.escape_characters( word )}</w>')
                        lastIndex = index
                    continue
                pieces.append( MLWriter.escape_characters( text[lastIndex:index] ) )
                lastIndex = index
                if extraType == 'fn': pieces.append( getNoteXML( 'f', extraText ) )
                elif extraType == 'en': pieces.append( getNoteXML( 'fe', extraText ) )
                elif extraType == 'xr': pieces.append( getNoteXML( 'x', extraText ) )
                elif extraType == 'fig': pieces.append( getFigureXML( extraText ) )
                elif extraType == 'vp': pieces.append( f'<vp>{MLWriter.escape_characters( extraText )}</vp>' )
                elif extraType not in ('str','sem'): # We don't have these ones in USFX
                    logger.error( f"toUSFXXML: Ignored unexpected {extraType!r} extra in {BBB} {C}:{V}" )
            pieces.append( MLWriter.escape_characters( text[lastIndex:] ) )
            return OPTIONAL_LINE_BREAK_RE.sub( lambda match: match.group( 1 ) or '<optionalLineBreak/>', convertCharacterFormatting( ''.join( pieces ) ) )
        # end of createUSFXXMLFile.getInlineXML

        def writeParagraphLevel( thisMarker:str, contents:str|None ) -> None:
            """
            Write a paragraph (or heading, etc.) element, e.g., <q level="2"> or <p sfm="pi" level="1">.

            If contents is None, it's left open.
            """
            nonlocal openParaTag
            name, level = re.fullmatch( r'(.*?)(\d*)', thisMarker ).groups()
            tag, attributes = name, []
            if name not in ('p','q','s','d'): tag = 'p'; attributes.append( ('sfm',name) )
            if level: attributes.append( ('level',level) )
            if contents is None:
                xw.writeLineOpen( tag, attributes )
                openParaTag = tag
            else: xw.writeLineOpenClose( tag, checkXML( contents ), attributes, noTextCheck=True )
        # end of createUSFXXMLFile.writeParagraphLevel

        def checkXML( contents:str ) -> str:
            """ Log any left-over USFM markers """
            if '\\' in contents:
                logger.critical( f"toUSFXXML: Didn't handle a backslash in {BBB} {C}:{V} {marker}:{contents!r}" )
            return contents
        # end of createUSFXXMLFile.checkXML

        def closeParagraph() -> None:
            """ Close any open paragraph or table """
            nonlocal openParaTag, haveOpenTable, haveOpenTitle
            haveOpenTitle = False
            if openParaTag:
                xw.removeFinalNewline( suppressFollowingIndent=True )
                xw.writeLineClose( openParaTag )
                openParaTag = None
            if haveOpenTable:
                closeTableRow()
                xw.writeLineClose( 'table' )
                haveOpenTable = False
        # end of createUSFXXMLFile.closeParagraph

        def closeTableRow() -> None:
            """ Write the current row, now that we have all the text (including any verses that start inside it) """
            nonlocal rowXML
            if rowXML is None: return
            matches = list( TABLE_CELL_RE.finditer( rowXML ) )
            beforeCells = rowXML[:matches[0].start()].strip() if matches else rowXML.strip()
            cells = []
            for j,match in enumerate( matches ):
                cellText = rowXML[match.end():matches[j+1].start() if j+1<len(matches) else len(rowXML)].strip()
                if j == 0: cellText = beforeCells + cellText # e.g., a verse number
                cells.append( (match.group( 1 ), match.group( 2 ) or '1', cellText) )
            if not matches and beforeCells: cells.append( ('tc','1',beforeCells) )
            xw.writeLineOpenClose( 'tr', checkXML( ''.join( f'<{tag} level="{level}">{cellText}</{tag}>' for tag,level,cellText in cells ) ), noTextCheck=True )
            rowXML = None
        # end of createUSFXXMLFile.closeTableRow

        def writeInline( xml:str ) -> None:
            """ Write verse numbers and text inside a paragraph or a table row """
            nonlocal rowXML, paraJustOpened
            if haveOpenTable:
                rowXML = ( rowXML or '' ) + xml
                return
            if not openParaTag: # USFX doesn't allow character formatting outside of paragraphs
                writeParagraphLevel( 'p', None )
            elif not paraJustOpened: xw.removeFinalNewline( suppressFollowingIndent=True )
            paraJustOpened = False
            xw.writeLineText( checkXML( xml ), noTextCheck=True )
        # end of createUSFXXMLFile.writeInline

        USFXAbbrev = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()
        if not USFXAbbrev:
            logger.error( f"toUSFXXML: Can't write {BBB} USFX book because no USFM code available" )
            unhandledBooks.append( BBB )
            return

        C, V = '-1', '-1' # So first/id line starts at -1:0
        xw.writeLineOpen( 'book', ('id',USFXAbbrev) )
        openParaTag, haveOpenTable, haveOpenTitle, rowXML, paraJustOpened = None, False, False, None, False
        gotVP = None
        for processedBibleEntry in bkData._processedLines: # Process internal Bible data lines
            marker, originalMarker, text, extras = processedBibleEntry.getMarker(), processedBibleEntry.getOriginalMarker(), processedBibleEntry.getAdjustedText(), processedBibleEntry.getExtras()
            text, extras = removeMilestonesAndAttributes( text, extras, keepCustomMarkers=True ) # This format doesn't have them
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker=='v=' or marker=='c#' \
            or (marker=='iot' and processedBibleEntry.isAdded()):
                continue # Just ignore added markers — not needed here
            if marker == 'cl¤': marker = 'cl' # Our marker for a chapter label (for the whole book) before chapter 1 (¤ isn't valid in an XML name)
            if marker in USFM_PRECHAPTER_MARKERS:
                if BibleObject.doExtraChecking:
                    assert C=='-1' or marker=='rem' or marker.startswith('mte')
                V = advancePrechapterV( V )
            markerContentType = usfm_markers_py.get_marker_content_type( marker )

            if marker == 'vp#': # This precedes a v field and has the verse number to be printed
                gotVP = text # Just remember it for now
            elif marker == 'v':
                V = text
                if V:
                    verseXML = f'<v id="{MLWriter.escape_characters( V )}" />'
                    if gotVP and gotVP != V: verseXML += f'<vp>{MLWriter.escape_characters( gotVP )}</vp>' # The verse number to be published
                    gotVP = None
                    if haveOpenTitle: closeParagraph() # There's no paragraph marker between the title (e.g., of a psalm) and the verse
                    writeInline( verseXML )
            elif marker in ('v~','c~','XXXp~'):
                if text or extras: writeInline( getInlineXML( text, extras ) )
                else: logger.warning( f"toUSFXXML: Missing text for {marker} in {BBB} {C}:{V}" )
            elif marker == 'tr': # Table row, e.g., \\th1 Day \\th2 Tribe \\thr3 Number
                if haveOpenTable: closeTableRow()
                else:
                    closeParagraph()
                    xw.writeLineOpen( 'table' )
                    haveOpenTable = True
                rowXML = getInlineXML( text, extras )
            elif marker == 'usfm': pass # The USFM version number doesn't apply to USFX (and the schema doesn't allow for it)
            else: # They're all paragraph level now
                closeParagraph()
                if marker == 'id':
                    if text[:3].upper() != USFXAbbrev:
                        logger.error( f"toUSFXXML: Book {BBB} id line might be incorrect — we got: {text[:3]!r} instead of {USFXAbbrev!r}" )
                    # The book code is removed from the ID line because it's put in as an attribute
                    xw.writeLineOpenClose( 'id', MLWriter.escape_characters( text[4:] ), ('id',USFXAbbrev) )
                elif marker == 'ide':
                    charset, _space, rest = text.partition( ' ' )
                    xw.writeLineOpenClose( 'ide', MLWriter.escape_characters( rest ), ('charset',MLWriter.escape_characters( charset )) )
                elif marker == 'c':
                    C, V = text, '0'
                    xw.writeLineOpenSelfclose( 'c', ('id',C) )
                    if extras: logger.warning( f"toUSFXXML: Lost additional note text on c for {BBB} {C!r}" )
                elif marker == 'cp': xw.writeLineOpenSelfclose( 'cp', ('id',MLWriter.escape_characters( text )) )
                elif marker in ('h','cl','rem','periph'): # These can only have plain text
                    xw.writeLineOpenClose( marker, MLWriter.escape_characters( replaceCharacterMarkers( text, {} ) ) )
                elif marker in ('toc1','toc2','toc3'):
                    xw.writeLineOpenClose( 'toc', checkXML( getInlineXML( text, extras ) ), ('level',marker[3]), noTextCheck=True )
                elif marker == 'b':
                    if text: logger.error( f"toUSFXXML: {BBB} {C}:{V} has a b line containing text ({text!r}) that was ignored" )
                    xw.writeLineOpenSelfclose( 'b' )
                elif markerContentType=='S' or marker=='nb': # S = sometimes, e.g., p,pi,q,q1,q2,q3,q4,m
                    writeParagraphLevel( originalMarker, None ) # Verses can follow
                    paraJustOpened = True
                    if text or extras: writeInline( getInlineXML( text, extras ) )
                    haveOpenTitle = marker == 'd' and bool( text.strip() )
                else: # e.g., mt, s, ip, ib
                    if markerContentType not in ('A','N'):
                        logger.debug( f"BibleWriter.toUSFXXML: ToProgrammer — should be 'A': {marker!r} is {markerContentType!r} Why?" )
                    writeParagraphLevel( getSourceMarker( processedBibleEntry ), getInlineXML( text, extras ) )
        closeParagraph()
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
    xw.writeLineOpen( 'usfx', [('xmlns:xsi',"http://www.w3.org/2001/XMLSchema-instance"), ('xsi:noNamespaceSchemaLocation',"usfx-2013-08-05.xsd")] )
    languageCode = BibleObject.getExportSetting( 'ISOLanguageCode' )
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
