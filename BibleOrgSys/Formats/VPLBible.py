#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# VPLBible.py
#
# Module handling verse-per-line text Bible files
#
# Copyright (C) 2014-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading verse-per-line text Bible files.

e.g.,
vplType 1
    Ge 1:1 En el principio creó Dios el cielo y la tierra.
    Ge 1:2 Y la tierra estaba desordenada y vacía, y las tinieblas [estaban] sobre la faz del abismo, y el Espíritu de Dios se movía sobre la faz de las aguas.
    Ge 1:3 Y dijo Dios: Sea la luz; y fue la luz.
    …
    Re 22:19 Y si alguno quitare de las palabras del libro de esta profecía, Dios quitará su parte del libro de la vida, y de la santa ciudad, y de las cosas que están escritas en este libro.
    Re 22:20 El que da testimonio de estas cosas, dice: <Ciertamente vengo en breve.> Amén, así sea. Ven: Señor Jesús.
    Re 22:21 La gracia de nuestro Señor Jesucristo [sea] con todos vosotros. Amén.
or
vplType 2-3
    # language_name:        Matigsalug
    # closest ISO 639-3:    mbt
    # year_short:           Not available
    # year_long:            Not available
    # title:                The New Testament in Matigsalug
    # URL:                  http://www.bible.is/MBTWBT/Mark/3/D
    # copyright_short:      © Wycliffe Bible Translators Inc.
    # copyright_long:       Not available
    41001001	Seini ka Meupiya ne Panugtulen meyitenged ki Hisu Kristu ne anak te Manama , ne migbunsud
    41001002	sumale te impasulat te Manama ki prupita Isayas , “ Igpewun-a ku keykew ka suluhuanen ku ne iyan eg-andam te egbayaan nu .
    41001003	Due egpanguleyi diye te mammara ne inged ne kene egkeugpaan ne egkahi : ‘ Andama niyu ka dalan te Magbebaye . Tul-ira niyu ka egbayaan din ! ’ ”
    41001004	Ne natuman sika te pegginguma ni Huwan diye te mammara ne inged ne kene egkeugpaan ne migpamewutismu wey migwali ne migkahi , “ Inniyuhi niyu ka me sale niyu wey pabewutismu kew eyew egpasayluwen te Manama ka me sale niyu . ”
or
vplType 4 (Forge for SwordSearcher -- see http://www.swordsearcher.com/forge/index.html)
NOTE: These are now moved to a separate module ForgeForSwordSearcherBible.py
    ; TITLE: Some new version
    ; ABBREVIATION: SNV
    ; HAS ITALICS
    ; HAS FOOTNOTES
    ; HAS REDLETTER
    $$ {AUTHORDETAIL}
    <p>Translated by me, myself and I.</p>
    <p>Copyright © 2006-2015.</p>
    <p>That's all!</p>

    $$ Ge 1:1
    ¶ In the beginning God{Heb: Elohim} made the heavens and the earth.
    $$ Ge 1:2
    And everything was great.
    $$ Ge 1:3
    And God rested.
or
vplType 5
    Bishops Bible

    This Bible is in the Public Domain.


    Genesis

    Chapter 1

    1 In the beginnyng GOD created ye heauen and the earth.
    2 And the earth was without fourme, and was voyde: & darknes was vpon the face
    of the deepe, and the spirite of God moued vpon the face of the waters.
    3 And God sayde, let there be light: and there was light.
    4 And God sawe the lyght that it was good: and God deuided the lyght from the
    darknes.

or
vplType 6 (from BibleHub.com)
    SLT
    Smith's Literal Translation
    Genesis 1:1	In the beginning God formed the heavens and the earth.
    Genesis 1:2	And the earth was desolation and emptiness, and darkness over the face of the deep: and the spirit of God moved over the face of the waters.
    Genesis 1:3	And God will say there shall be light, and there shall be light.
or
vplType 7 (SoftProjector .spb, format version 1)
    ##spDataVersion:	1
    ##Title:	New International Version (UK)
    ##Abbreviation:	NIB
    ##Information:	Imported from XML file
    ##RightToLeft:
    1	Genesis	50
    2	Exodus	40
    …
    -----
    B001C001V001	1	1	1	In the beginning God created the heavens and the earth.

The metadata lines are tab-separated. The book table follows, with
one tab-separated book number, name, and chapter count per line. A "-----"
line separates the book table from verse records. Each verse record contains
a padded B/C/V identifier, numeric book/chapter/verse fields, and verse text.


CHANGELOG:
    2022-06-04 correctly tested for Bible instance in full and brief demos
    2023-02-01 Allowed for multiple files as well as one single file for the whole Bible
                TODO: It hasn't been fully tested, and filecheck has not yet been updated to reflect this
    2023-02-28 Added vplType 5 file handling
    2025-06-29 Added vplType 6 file handing for SLT
    2025-09-26 Improved vplType 6 file handling for BLB and MSB
    2026-06-22 Added USFM id lines, etc. at beginning of each book
    2026-12-21 Added vplType 7 file handling for SoftProjector .spb files
    2026-12-30 vplType 6 (BibleHub.com) improvements, e.g., for BLB: leave out books that don't have any text (e.g., an unfinished OT),
                convert <i> to \\add, and keep the book names, work name, and header information
                Also put the USFM book code in uppercase in id lines (for all types)
"""
from pathlib import Path
import logging
import os
import re
import multiprocessing
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKept
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
import bos_books_codes_py
from BibleOrgSys.Internals.InlineMarkup import VERSE_CHARACTER_MARKER_RE, removeOptionalLineBreaks, replaceTableCellMarkers, cleanVerseText
from BibleOrgSys.Internals.ExportHelpers import joinLetteredVerses
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "VPLBible"
PROGRAM_NAME = "VPL Bible format handler"
PROGRAM_VERSION = '0.64'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False

logger = logging.getLogger( SHORT_PROGRAM_NAME )


BOS66 = BOS81 = BOSx = None

FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA', '.PICKLE') # Must be UPPERCASE
EXTENSION_TO_IGNORE = ('ZIP', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'LOG', 'HTM','HTML', 'XML', 'OSIS', 'USX',
                      'STY', 'LDS', 'SSF', 'VRS', 'ASC', 'CSS', 'ODT','DOC', 'JAR', 'SAV', 'SAVE', ) # Must be UPPERCASE


def guessBookCode( bookText:str, previousBBB:str|None=None ) -> str|None:
    """
    Given a book code, abbreviation, or name, e.g., Ge, GEN, 1SA, or Genesis (from formats that don't have any standard codes)
        return our best guess at the BOS book code (or None if we don't know).
    """
    global BOS66, BOS81, BOSx
    if BOS66 is None: BOS66 = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )
    if BOS81 is None: BOS81 = BibleOrganisationalSystem( 'GENERIC-KJB-80-ENG' )
    if BOSx is None: BOSx = BibleOrganisationalSystem( 'GENERIC-ENG' )

    if bookText == 'Ge': return 'GEN'
    if bookText == 'Le': return 'LEV'
    if bookText == 'La': return 'LAM'
    if bookText == 'Jud' and previousBBB == 'JOS': return 'JDG'
    if len(bookText)==3 and bookText.isupper(): # Then it's most likely a USFM code
        try: return bos_books_codes_py.usfm_abbrev_to_bos_book_code( bookText )
        except KeyError: pass
        if bos_books_codes_py.is_valid_bos_book_code( bookText ): return bookText
    for system in (BOS66, BOS81, BOSx):
        BBB = system.getBBBFromText( bookText )
        if BBB: return BBB
    try: return bos_books_codes_py.english_name_to_bos_book_code( bookText )
    except KeyError: return None
# end of guessBookCode


def _detectVPLType( lines ) -> int|None:
    """
    Detect a supported VPL type from the first nonblank file lines.

    A SoftProjector .spb file is vplType 7 only when its format version is 1.
    """
    if isinstance( lines, str ): lines = (lines,)
    for line in lines:
        if not line: continue
        line = line.lstrip( BibleOrgSysGlobals.BOM )
        if re.search( r'^(\w{2,5}?)\s(\d{1,3})[:\.](\d{1,3})(?:[-–,]\d{1,3})?\s', line ): return 1
        if re.search( r'^(\d{8})\s', line ): return 2
        if re.search( r'^# language_name:\s', line ): return 3
        if line.startswith( '##spDataVersion:' ):
            bits = line.split( '\t', 1 )
            if len(bits)==2 and bits[1].strip()=='1': return 7
            return None
        if line == 'Chapter 1': return 5
        if line.startswith( 'Genesis 1:1\t' ): return 6
    return None



def VPLBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | VPLBible | int | None':
    """
    Given a folder, search for VPL Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one VPL Bible is found,
        returns the loaded VPLBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"VPLBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"VPLBibleFileCheck: Given {repr(givenFolderName)} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"VPLBibleFileCheck: Given {repr(givenFolderName)} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" VPLBibleFileCheck: Looking for files in given {repr(givenFolderName)}" )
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

    # See if there's an VPLBible project here in this given folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        if thisFilename in ('book_names.txt','Readme.txt' ): looksHopeful = True
        elif thisFilename.endswith( ('.txt', '.spb') ):
            if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, givenFolderName, numLines=4 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                    dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Check 1: {firstLines=}" )
                if firstLines is None: continue # seems we couldn't decode the file
                if firstLines and firstLines[0] and firstLines[0][0]==BibleOrgSysGlobals.BOM:
                    logging.info( f"VPLBibleFileCheck: Detected Unicode Byte Order Marker (BOM) in {thisFilename}" )
                    firstLines[0] = firstLines[0][1:] # Remove the Unicode Byte Order Marker (BOM)
                vplType = _detectVPLType( firstLines )
                if vplType:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"First lines got type #{vplType} from {firstLines!r}" )
                else:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"VPLBibleFileCheck: Nothing helpful found in {firstLines} from {thisFilename}" )
                    continue
                lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "VPLBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            uB = VPLBible( givenFolderName, lastFilenameFound[:-4] ) # Remove the end of the actual filename ".txt"
            if autoLoadBooks: uB.load() # Load and process the file
            return uB
        return numFound
    elif looksHopeful and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"VPLBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    VPLBibleFileCheck: Looking for files in {tryFolderName}" )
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

        # See if there's an VPLBible here in this folder
        for thisFilename in sorted( foundSubfiles ):
            if thisFilename.endswith( ('.txt', '.spb') ):
                if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                    firstLines = BibleOrgSysGlobals.peekIntoFile( thisFilename, tryFolderName, numLines=4 )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '2', repr(firstLine) )
                    if firstLines is None: continue # seems we couldn't decode the file
                    if firstLines and firstLines[0] and firstLines[0][0]==BibleOrgSysGlobals.BOM:
                        logging.info( f"VPLBibleFileCheck: Detected Unicode Byte Order Marker (BOM) in {thisFilename}" )
                        firstLines[0] = firstLines[0][1:] # Remove the Unicode Byte Order Marker (BOM)
                    vplType = _detectVPLType( firstLines )
                    if vplType:
                        if BibleOrgSysGlobals.debugFlag:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"First lines got type #{vplType} from {firstLines!r}" )
                    else:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"VPLBibleFileCheck: (unexpected) first line was {thisFilename!r} in {firstLines}" )
                        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                        continue
                foundProjects.append( (tryFolderName, thisFilename,) )
                lastFilenameFound = thisFilename
                numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "VPLBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            uB = VPLBible( foundProjects[0][0], foundProjects[0][1][:-4] ) # Remove the end of the actual filename ".txt"
            if autoLoadBooks: uB.load() # Load and process the file
            return uB
        return numFound
# end of VPLBibleFileCheck



class VPLBible( Bible ):
    """
    Class for reading, validating, and converting VPLBible files.
    """
    def __init__( self, sourceFileOrFolder, givenName:str, givenAbbreviation:str|None=None, encoding:str|None=None ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"VPLBible.__init__( '{sourceFileOrFolder}', gN='{givenName}', gA='{givenAbbreviation}', e='{encoding}' )" )
        # self.doExtraChecking = DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag
        assert givenName != 'utf-8'
        assert givenAbbreviation != 'utf-8'

         # Setup and initialise the base class first
        super().__init__()
        self.objectNameString = 'VPL Bible object'
        self.objectTypeString = 'VPL'

        # Now we can set our object variables
        self.givenName, self.abbreviation, self.encoding = givenName, givenAbbreviation, encoding or 'utf-8'
        if self.givenName and not self.name:
            self.name = self.givenName
        if os.path.isfile( sourceFileOrFolder ):
            self.sourceFilepath = Path( sourceFileOrFolder )
            self.sourceFolder = self.sourceFilepath.parent
            self.sourceFilename = self.sourceFilepath.name
        elif os.path.isdir( sourceFileOrFolder ):
            self.sourceFolder = sourceFileOrFolder
            self.sourceFilepath = self.sourceFilename = None
            # NOTE: The following code assumes one file for the entire work
            #           but load() can also handle one file per book

            # First check if there's only one file in the entire folder
            for someName in os.listdir( self.sourceFolder ):
                bad = False
                for someEnding in FILENAME_ENDINGS_TO_IGNORE:
                    if someName.upper().endswith( someEnding ):
                        bad = True
                        break
                if bad: continue
                for someExtension in EXTENSION_TO_IGNORE:
                    if someName.upper().endswith( f'.{someExtension}' ):
                        bad = True
                        break
                if bad: continue
                somePath = os.path.join( self.sourceFolder, someName )
                if os.path.isfile( somePath ):
                    if self.sourceFilepath is None:
                        self.sourceFilepath = somePath
                        self.sourceFilename = someName
                    else: # there's more than one file
                        self.sourceFilepath = None
                        break
        
            if not self.sourceFilepath: # Presumably there was more than one file in the folder
                for self.sourceFilename in (f'{self.givenName}.vpl', f'{self.givenName}.VPL',
                                            f'{self.givenName}.txt', f'{self.givenName}.TXT',
                                            self.givenName,
                                            f'{self.abbreviation}.vpl', f'{self.abbreviation}.VPL',
                                            f'{self.abbreviation}.txt', f'{self.abbreviation}.TXT',
                                            self.abbreviation,):
                    self.sourceFilepath =  os.path.join( self.sourceFolder, self.sourceFilename )
                    # Do a preliminary check on the readability of our file
                    if os.path.isfile( self.sourceFilepath ): # We would expect any/all of these to be files, not folders, but double-check
                        break
                else:
                    logging.critical( f"VPLBible: Unable to discover a single filename in {self.sourceFolder}" )
                    self.sourceFilename = self.sourceFilepath = None

        if self.sourceFilepath: # Do a preliminary check on the readability of our file
            if not os.access( self.sourceFilepath, os.R_OK ):
                logging.critical( f"VPLBible: File {self.sourceFilepath!r} is unreadable" )
    # end of VPLBible.__init__


    def _loadFile( self, filepath:Path|str, settingsDict:dict ) -> Bible:
        """
        Does the work of loading a VPL file into memory.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {filepath}…" )

        # Preview the file
        vplType = None
        with open( filepath, 'rt', encoding=self.encoding ) as myFile: # Automatically closes the file when done
            for lineNumber, line in enumerate( myFile, start=1 ):
                line = line.rstrip( '\n\r' ) # Removing trailing newline characters
                if not line: continue # Just discard blank lines
                if lineNumber == 1:
                    if self.encoding.lower()=='utf-8' and line[0]==BibleOrgSysGlobals.BOM:
                        logging.info( "      VPLBible.load: Detected Unicode Byte Order Marker (BOM)" )
                        line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
                    vplType = _detectVPLType( line )
                    if vplType:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"First line got type #{vplType} from {line!r}" )
                        break
                    # Try to identify the VPL type
                    match = re.search( '^(\\w{2,5}?)\\s(\\d{1,3})[:\\.](\\d{1,3})\\s', line )
                    if match:
                        vplType = 1
                        break
                    #else:
                    match = re.search( '^(\\d{8})\\s', line )
                    if match:
                        vplType = 2
                        break
                    #else:
                    match = re.search( '^# language_name:\\s', line )
                    if match:
                        vplType = 3
                        break
                    #else:
                    #match = re.search( '^; TITLE:\\s', line )
                    #if match: vplType = 4
                    if match:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"First line got type #{vplType} {match.group(0)!r} match from {line!r}" )
                    else:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"VPLBible.load: (unexpected) first line was {self.sourceFilepath!r} in {line}" )
                        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                if line == 'Chapter 1':
                    vplType = 5
                    break
                if line.startswith( 'Genesis 1:1\t'):
                    vplType = 6
                    break
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Set VPL type to {vplType}" )

        # Now process the file
        bookCodeText = lastBookCodeText = BBB = lastBBB = lastChapterNumberString = None
        chapterNumber = verseNumber = blankLineCount = 0
        lastChapterNumber = lastVerseNumber = -1
        lastVerseText = ''
        thisBook = psalmTitle = None
        skippedBooks = set()
        bookHasText = True # Only gets set to False for vplType 6
        spbBooksDict = {}
        inSpbVerses = False
        with open( filepath, 'rt', encoding=self.encoding ) as myFile: # Automatically closes the file when done
            for lineNumber, line in enumerate( myFile, start=1 ):
                line = line.rstrip( '\n\r' ) # Removing trailing newline characters
                #if not line: continue # Just discard blank lines # NO, needed for vplType 5
                if lineNumber == 1:
                    if self.encoding.lower()=='utf-8' and line[0]==BibleOrgSysGlobals.BOM:
                        logging.info( "      VPLBible.load: Detected Unicode Byte Order Marker (BOM)" )
                        line = line[1:] # Remove the Unicode Byte Order Marker (BOM)

                # Process header stuff
                if vplType == 3:
                    if   line.startswith( '# language_name:' ):
                        string = line[16:].strip()
                        if string and string != 'Not available': settingsDict['LanguageName'] = string
                        continue
                    elif line.startswith( '# closest ISO 639-3:' ):
                        string = line[20:].strip()
                        if string and string != 'Not available': settingsDict['ISOLanguageCode'] = string
                        continue
                    elif line.startswith( '# year_short:' ):
                        string = line[13:].strip()
                        if string and string != 'Not available': settingsDict['Year.short'] = string
                        continue
                    elif line.startswith( '# year_long:' ):
                        string = line[12:].strip()
                        if string and string != 'Not available': settingsDict['Year.long'] = string
                        continue
                    elif line.startswith( '# title:' ):
                        string = line[8:].strip()
                        if string and string != 'Not available': settingsDict['WorkTitle'] = string
                        continue
                    elif line.startswith( '# URL:' ):
                        string = line[6:].strip()
                        if string and string != 'Not available': settingsDict['URL'] = string
                        continue
                    elif line.startswith( '# copyright_short:' ):
                        string = line[18:].strip()
                        if string and string != 'Not available': settingsDict['Copyright.short'] = string
                        continue
                    elif line.startswith( '# copyright_long:' ):
                        string = line[17:].strip()
                        if string and string != 'Not available': settingsDict['Copyright.long'] = string
                        continue
                    elif line[0]=='#':
                        logging.warning( f"VPLBible.load {vplType} is skipping unknown line: {line}" )
                        countNotKept( 'unknown lines' )
                        continue # Just discard comment lines
                #elif vplType == 4:
                    #if line.startswith( '; TITLE:' ):
                        #string = line[8:].strip()
                        #if string: settingsDict['TITLE'] = string
                        #continue
                    #elif line.startswith( '; ABBREVIATION:' ):
                        #string = line[15:].strip()
                        #if string: settingsDict['ABBREVIATION'] = string
                        #continue
                    #elif line.startswith( '; HAS ITALICS:' ):
                        #string = line[15:].strip()
                        #if string: settingsDict['HAS_ITALICS'] = string
                        #continue
                    #elif line.startswith( '; HAS FOOTNOTES:' ):
                        #string = line[15:].strip()
                        #if string: settingsDict['HAS_FOOTNOTES'] = string
                        #continue
                    #elif line.startswith( '; HAS FOOTNOTES' ):
                        #string = line[14:].strip()
                        #if string: settingsDict['HAS_FOOTNOTES'] = string
                        #continue
                    #elif line.startswith( '; HAS REDLETTER:' ):
                        #string = line[15:].strip()
                        #if string: settingsDict['HAS_REDLETTER'] = string
                        #continue
                    #elif line[0]==';':
                        #logging.warning( f"VPLBible.load{vplType} is skipping unknown header/comment line: {line}" )
                        #continue # Just discard comment lines

                # Process the main segment
                if vplType == 1:
                    bits = line.split( ' ', 2 )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.givenName, BBB, bits )
                    if len(bits) == 2 and ':' in bits[1]: bits.append( '' ) # An empty verse
                    if len(bits) == 3 and ':' in bits[1]:
                        bookCodeText, CVString, verseText = bits
                        chapterNumberString, verseNumberString = CVString.split( ':' )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{self.givenName} {BBB} bc={bookCodeText!r} c={chapterNumberString!r} v={verseNumberString!r} txt={vText!r}" )
                        if chapterNumberString == '': chapterNumberString = '1' # Handle a bug in some single chapter books in VPL
                    else: # Don't continue with the values from the previous line
                        if line.strip(): logging.warning( f"VPLBible.load{vplType} is skipping unexpected line {lineNumber} after {BBB} {chapterNumberString}:{verseNumberString}: {line!r}" ); countNotKept( 'unknown lines' )
                        continue

                    if not bookCodeText and not chapterNumberString and not verseNumberString:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Skipping empty line in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString}" )
                        continue
                    verseMatch = re.fullmatch( r'(\d+)(?:[-–,]\d+)?', verseNumberString ) # Allows for verse bridges, e.g., 5-7
                    if not verseMatch or not chapterNumberString.isdigit():
                        logging.error( f"Invalid verse number field at {bookCodeText}/{BBB} {chapterNumberString}:{verseNumberString!r}" )
                        continue
                    chapterNumber = int( chapterNumberString )
                    verseNumber = int( verseMatch.group( 1 ) )

                    if bookCodeText != lastBookCodeText: # We've started a new book
                        lastBBB = BBB
                        BBB = guessBookCode( bookCodeText, lastBBB )
                        if not BBB:
                            if bookCodeText not in skippedBooks:
                                logging.critical( f"VPL Bible: Skipped book because unable to determine book code from {bookCodeText!r} after {lastBBB}" )
                                skippedBooks.add( bookCodeText )
                            BBB = lastBBB
                            continue

                    # Handle special formatting
                    #   [square-brackets] are for Italicized words
                    #   <angle-brackets> are for the Words of Christ in Red
                    #   «chevrons»  are for the Titles in the Book  of Psalms.
                    verseText = verseText.replace( '[', '\\add ' ).replace( ']', '\\add*' ) \
                        .replace( '<', '\\wj ' ).replace( '>', '\\wj*' )
                    if verseText and verseText[0]=='«':
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Oh!", BBB, chapterNumberString, verseNumberString, repr(vText) )
                        if BBB=='PSA' and verseNumberString=='1' and '»' in verseText: # Psalm title
                            psalmTitle, verseText = verseText[1:].split( '»', 1 )
                            verseText = verseText.lstrip() # The title gets added after the \c line below

                    # Handle the verse info
                    #if verseNumber==lastVerseNumber and vText==lastVText:
                        #logging.warning( f"Ignored duplicate verse line in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString}" )
                        #continue
                    if BBB=='PSA' and verseNumberString=='1' and verseText.startswith('&lt;') and self.givenName=='basic_english':
                        # Move Psalm titles to verse zero
                        verseNumber = 0
                    #if verseNumber < lastVerseNumber:
                        #logging.warning( f"Ignored receding verse number (from {lastVerseNumber} to {verseNumber}) in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString}" )
                    #elif verseNumber == lastVerseNumber:
                        #if vText == lastVText:
                            #logging.warning( f"Ignored duplicated {verseNumber} verse in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString}" )
                        #else:
                            #logging.warning( f"Ignored duplicated {verseNumber} verse number in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString}" )

                elif vplType in (2,3):
                    bits = line.split( '\t', 1 )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.givenName, BBB, bits )
                    bookNumberString, chapterNumberString, verseNumberString = bits[0][:2], bits[0][2:5], bits[0][5:]
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bookNumberString, chapterNumberString, verseNumberString )
                    chapterNumberString = chapterNumberString.lstrip( '0' ) # Remove leading zeroes
                    verseNumberString = verseNumberString.lstrip( '0' ) # Remove leading zeroes
                    bookCodeText, chapterNumber, verseNumber = int( bookNumberString), int(chapterNumberString), int(verseNumberString)
                    verseText = bits[1].replace(' ,',',').replace(' .','.').replace(' ;',';').replace(' :',':') \
                                    .replace(' !','!').replace(' )',')').replace(' ]',']').replace(' ”','”') \
                                    .replace('“ ','“').replace('( ','(').replace('[ ','[') #.replace(' !','!')

                    if bookCodeText != lastBookCodeText: # We've started a new book
                        lastBBB = BBB
                        bnDict = { 67:'TOB', 68:'JDT', 69:'ESG', 70:'WIS', 71:'SIR', 72:'BAR', 73:'LJE', 74:'PAZ', 75:'SUS',
                                76:'BEL', 77:'MA1', 78:'MA2', 79:'MA3', 80:'MA4', 81:'GES', 82:'LES', 83:'MAN', 84:'PS2',
                                85:'PSS', 86:'ODE', }
                        if 1 <= bookCodeText <= 66: BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( bookCodeText )
                        else: BBB = bnDict[bookCodeText]

                #elif vplType == 4:
                    #if line.startswith( '$$ ' ):
                        #if metadataName and metadataContents:
                            #settingsDict[metadataName] = metadataContents
                            #metadataName = None
                        #pointer = line[3:]
                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "pointer", repr(pointer) )
                        #if pointer and pointer[0]=='{' and pointer[-1]=='}':
                            #metadataName = pointer[1:-1]
                            #if metadataName:
                                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "metadataName", repr(metadataName) )
                                #metadataContents = ''
                        #else: # let's assume it's a BCV reference
                            #pointer = pointer.replace( '1 K','1K' ).replace( '2 K','2K' ) \
                                            #.replace( '1 Chr','1Chr' ).replace( '2 Chr','2Chr' ) \
                                            #.replace( '1 Cor','1Cor' ).replace( '2 Cor','2Cor' ) \
                                            #.replace( '1 Thess','1Thess' ).replace( '2 Thess','2Thess' ) \
                                            #.replace( '1 Tim','1Tim' ).replace( '2 Tim','2Tim' ) \
                                            #.replace( '1 Pet','1Pet' ).replace( '2 Pet','2Pet' ) \
                                            #.replace( '1 J','1J' ).replace( '2 J','2J' ).replace( '3 J','3J' )
                            #B_CV_Bits = pointer.split( ' ', 1 )
                            #if len(B_CV_Bits) == 2 and ':' in B_CV_Bits[1]:
                                #bookCodeText, CVString = B_CV_Bits
                                #chapterNumberString, verseNumberString = CVString.split( ':' )
                                #chapterNumber = int( chapterNumberString )
                                #verseNumber = int( verseNumberString )
                                #if bookCodeText != lastBookCodeText: # We've started a new book
                                    #if bookCodeText in ('Ge',): BBB = 'GEN'
                                    #elif bookCodeText in ('Le',): BBB = 'LEV'
                                    #elif bookCodeText in ('La',): BBB = 'LAM'
                                    #else:
                                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "4bookCodeText =", repr(bookCodeText) )
                                        ##BBB = BOS.getBBBFromText( bookCodeText )  # Try to guess
                                        #BBB = BOS66.getBBBFromText( bookCodeText )  # Try to guess
                                        #if not BBB: BBB = BOS81.getBBBFromText( bookCodeText )  # Try to guess
                                        #if not BBB: BBB = BOSx.getBBBFromText( bookCodeText )  # Try to guess
                                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "4BBB =", repr(BBB) )
                            #else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Unexpected number of bits", self.givenName, BBB, bookCodeText, chapterNumberString, verseNumberString, len(bits), bits )
                        #continue # Just save the pointer information which refers to the text on the next line
                    #else: # it's not a $$ line
                        #text = line
                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "text", repr(text) )
                        #if metadataName:
                            #metadataContents += ('\n' if metadataContents else '') + text
                            #continue
                        #else:
                            #vText = text
                            ## Handle bits like (<scripref>Pr 2:7</scripref>)
                            #vText = vText.replace( '(<scripref>', '\\x - \\xt ' ).replace( '</scripref>)', '\\x*' )
                            #vText = vText.replace( '<scripref>', '\\x - \\xt ' ).replace( '</scripref>', '\\x*' )
                            ##if '\\' in vText: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'VPL vText', repr(vText) )
                            #if vplType == 4: # Forge for SwordSearcher
                                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, chapterNumber, verseNumber, repr(vText) )
                                ## Convert {stuff} to footnotes
                                #match = re.search( '\\{(.+?)\\}', vText )
                                #while match:
                                    #footnoteText = f'\\f + \\fr {chapterNumber}:{verseNumber} \\ft {match.group(1)}\\f*'
                                    #vText = vText[:match.start()] + footnoteText + vText[match.end():] # Replace this footnote
                                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, chapterNumber, verseNumber, repr(vText) )
                                    #match = re.search( '\\{(.+?)\\}', vText )
                                ## Convert [stuff] to added fields
                                #match = re.search( '\\[(.+?)\\]', vText )
                                #while match:
                                    #addText = f'\\add {match.group(1)}\\add*'
                                    #vText = vText[:match.start()] + addText + vText[match.end():] # Replace this chunk
                                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, chapterNumber, verseNumber, repr(vText) )
                                    #match = re.search( '\\[(.+?)\\]', vText )
                                #for badChar in '{}[]':
                                    #if badChar in vText:
                                        #logging.warning( f"Found remaining braces or brackets in SwordSearcher Forge VPL {BBB} {chapterNumberString}:{verseNumberString} {vText!r}" )
                                        #break

                elif vplType == 5:
                    # print( f"{lineNumber:,}: '{line}'")
                    if line.startswith( 'Chapter ') or line.startswith( 'Psalm ' ):
                        blankLineCount = 0
                        if thisBook is None:
                            assert BBB
                            thisBook = BibleBook( self, BBB )
                            thisBook.objectNameString = 'VPL Bible Book object'
                            thisBook.objectTypeString = 'VPL'
                            thisBook.addLine( 'id', bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper() )
                            thisBook.addLine( 'usfm', '3.0' )
                            thisBook.addLine( 'ide', 'UTF-8' )
                            try: numChapters = len( BOSx.getNumVersesList( BBB ) )
                            except KeyError: numChapters = None # Not in the versification system, e.g., some deuterocanonical books
                            lastBookCodeText = bookCodeText
                            lastChapterNumber = lastVerseNumber = -1
                        chapterNumberString = line[line.index(' ')+1:]
                        chapterNumber = int( chapterNumberString )
                        assert chapterNumber > lastChapterNumber
                        if chapterNumber == 0:
                            logging.info( f"Have chapter zero in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString}" )
                        elif numChapters and chapterNumber > numChapters:
                            logging.error( f"Have high chapter number in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString} (expected max of {numChapters})" )
                        thisBook.addLine( 'c', chapterNumberString )
                        lastChapterNumber, lastVerseNumber = chapterNumber, -1
                    elif lineNumber == 1:
                        # This is probably the work name
                        blankLineCount = 0
                        self.workName = line
                    # Look for a book name
                    elif line and blankLineCount > 1\
                    and ( line[0].isalpha() or ( line.count(' ')==1 and line[:2] in ('1 ','2 ','3 ') ) ):
                        blankLineCount = 0
                        bookCodeText = line
                        lastBBB = BBB
                        BBB = BOS66.getBBBFromText( bookCodeText )  # Try to guess
                        if not BBB: BBB = BOS81.getBBBFromText( bookCodeText )  # Try to guess
                        if not BBB: BBB = BOSx.getBBBFromText( bookCodeText )  # Try to guess
                        if not BBB: BBB = bos_books_codes_py.english_name_to_bos_book_code( bookCodeText )  # Try to guess
                        if lastBBB and not BBB:
                            logging.critical( f"VPL5 Bible: Unable to determine book code from text '{bookCodeText}' after '{lastBookCodeText}' -> '{lastBBB}'" )
                        # if BBB:
                        #     print( f"Got {BBB=}" )
                    elif line and line[0].isdigit():
                        # Probably a new verse (but might not be see '45 beames in fifteene rowes.')
                        blankLineCount = 0
                        verseNumberString, verseText = line.split( ' ', 1 )
                        verseNumber = int( verseNumberString )
                        if verseNumber == lastVerseNumber+1 or lastVerseNumber == -1:
                            thisBook.addLine( 'v', line )
                            lastVerseNumber = verseNumber
                        elif thisBook is not None and lastChapterNumber and lastVerseNumber:
                            # might be a continuation line
                            logging.warning( f"{self.workName}: Assuming a continuation line at {BBB} {lineNumber:,}: '{line}'" )
                            thisBook.appendToLastLine( f' {line}' )
                        else: assert False, "We want to stop here"
                    elif line:
                        blankLineCount = 0
                        if thisBook is not None and lastChapterNumber and lastVerseNumber:
                            thisBook.appendToLastLine( f' {line}' )
                        else:
                            logging.critical( f"Unknown VPL 5 continuation line {lineNumber:,}: '{line}'")
                    else:
                        blankLineCount += 1
                        if blankLineCount == 2: # end of book
                            if thisBook is not None:
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                                    dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  Saving {BBB} book…" )
                                self.stashBook( thisBook )
                                thisBook = BBB = None
                                lastChapterNumber = lastVerseNumber = -1
                    continue # We've done all our VPL type #5 processing above


                elif vplType == 6:
                    # print( f"{lineNumber:,}: {line.count('\t')=} {blankLineCount=} {lastBBB} {lastChapterNumber=} {lastVerseNumber=}\n  {line=}")
                    if line.count( '\t' ) != 1:
                        if lineNumber == 1: # This is probably the work abbreviation
                            blankLineCount = 0
                            self.abbreviation = line
                        elif lineNumber == 2: # This is probably the work name
                            blankLineCount = 0
                            self.workName = line
                        elif line.strip():
                            logging.warning( f"VPLBible.load6 is skipping unknown line {lineNumber}: {line!r}" )
                            countNotKept( 'unknown lines' )
                    else:
                        ref, text = line.split( '\t' )
                        if ':' not in ref or len(ref) > 30:
                            if chapterNumber==0 and verseNumber==0:
                                if ref.strip() == 'Verse' and text.strip(): self.workName = text.strip() # It's the column headings
                                elif line.strip(): # It's information about the work, e.g., copyright or draft status
                                    settingsDict['INFORMATION'] = '\n'.join( filter( None, (settingsDict.get( 'INFORMATION' ), ' '.join( line.split() )) ) )
                                continue
                            else:
                                raise ValueError( f"Ignoring unexpected{line=} from {filepath}" )
                        refB, refCV = ref.rsplit( ' ', 1 )
                        newBBB = BOS66.getBBBFromText( refB )  # Try to guess
                        if not newBBB: newBBB = BOS81.getBBBFromText( refB )  # Try to guess
                        if not newBBB: newBBB = BOSx.getBBBFromText( refB )  # Try to guess
                        if not newBBB: newBBB = bos_books_codes_py.english_name_to_bos_book_code( refB )  # Try to guess
                        if not newBBB:
                            logging.critical( f"VPL6 Bible: Unable to determine book code from text '{refB}' after '{lastBBB}'" )
                            assert False, "We want to stop here"
                        if newBBB != lastBBB:
                            if lastBBB is not None:
                                if bookHasText:
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Saving {BBB} book…" )
                                    self.stashBook( thisBook )
                                else: skippedBooks.add( BBB )
                            BBB, bookHasText = newBBB, False
                            assert BBB
                            thisBook = BibleBook( self, BBB )
                            thisBook.objectNameString = 'VPL Bible Book object'
                            thisBook.objectTypeString = 'VPL'
                            thisBook.addLine( 'id', bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper() )
                            thisBook.addLine( 'usfm', '3.0' )
                            thisBook.addLine( 'ide', 'UTF-8' )
                            try: numChapters = len( BOSx.getNumVersesList( BBB ) )
                            except KeyError: numChapters = None # Not in the versification system, e.g., some deuterocanonical books
                            for marker in ('h','toc1','mt1'): thisBook.addLine( marker, refB )
                            lastBBB, lastChapterNumberString, lastChapterNumber = BBB, None, 0

                        chapterNumberString, verseNumberString = refCV.split( ':' )
                        if chapterNumberString != lastChapterNumberString:
                            chapterNumber = int( chapterNumberString )
                            assert chapterNumber==lastChapterNumber or chapterNumber==lastChapterNumber+1, f"{chapterNumber=} {lastChapterNumber=} {line=}"
                            if chapterNumber == 0:
                                logging.info( f"Have chapter zero in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString}" )
                            elif numChapters and chapterNumber > numChapters:
                                logging.error( f"Have high chapter number in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString} (expected max of {numChapters})" )
                            thisBook.addLine( 'c', chapterNumberString )
                            lastChapterNumberString, lastChapterNumber, lastVerseNumber = chapterNumberString, chapterNumber, 0

                        verseNumber = int( verseNumberString )
                        assert verseNumber == lastVerseNumber+1
                        text = re.sub( r'<i>(.*?)</i>', r'\\add \1\\add*', text ) # Italics are the words added by the translators
                        if text.strip(): bookHasText = True
                        thisBook.addLine( 'v', f'{verseNumberString} {text}' )
                        lastVerseNumber = verseNumber
                    continue # We've done all our VPL type #6 processing above

                elif vplType == 7:
                    if line.startswith( '##' ):
                        if '\t' not in line:
                            logging.warning( f"VPLBible.load7 is skipping malformed metadata line {lineNumber}: {line!r}" )
                            countNotKept( 'malformed metadata lines' )
                            continue
                        metadataName, metadataValue = line.split( '\t', 1 )
                        metadataName = metadataName[2:-1]
                        metadataValue = metadataValue.strip()
                        if metadataName == 'spDataVersion':
                            if metadataValue != '1':
                                raise ValueError( f"Unsupported SoftProjector .spb version {metadataValue!r}" )
                        elif metadataName == 'Title':
                            settingsDict['TITLE'] = metadataValue
                            self.workName = metadataValue
                        elif metadataName == 'Abbreviation':
                            settingsDict['ABBREVIATION'] = metadataValue
                            self.abbreviation = metadataValue
                        elif metadataName == 'Information':
                            metadataValue = metadataValue.replace( '@%', '\n' )
                            settingsDict['INFORMATION'] = metadataValue
                            settingsDict['Copyright'] = metadataValue
                        elif metadataName == 'RightToLeft':
                            if metadataValue: settingsDict['RightToLeft'] = metadataValue
                        else:
                            logging.warning( f"VPLBible.load7 is skipping unknown metadata line {lineNumber}: {line!r}" )
                            countNotKept( 'unknown metadata lines' )
                        continue

                    if line == '-----':
                        inSpbVerses = True
                        continue

                    if not inSpbVerses:
                        bits = line.split( '\t' )
                        if len(bits) != 3:
                            logging.warning( f"VPLBible.load7 is skipping malformed book line {lineNumber}: {line!r}" )
                            countNotKept( 'malformed book lines' )
                            continue
                        bookNumberString, bookName, chapterCountString = bits
                        if not bookNumberString.isdigit() or not chapterCountString.isdigit():
                            logging.warning( f"VPLBible.load7 is skipping malformed book line {lineNumber}: {line!r}" )
                            countNotKept( 'malformed book lines' )
                            continue
                        bookNumber = int( bookNumberString )
                        try: newBBB = bos_books_codes_py.get_bos_book_code_from_reference_number( bookNumber )
                        except KeyError: newBBB = None
                        if not newBBB:
                            newBBB = BOS66.getBBBFromText( bookName )
                            if not newBBB: newBBB = BOS81.getBBBFromText( bookName )
                            if not newBBB: newBBB = BOSx.getBBBFromText( bookName )
                            if not newBBB: newBBB = bos_books_codes_py.english_name_to_bos_book_code( bookName )
                        if not newBBB:
                            raise ValueError( f"VPL7 Bible: Unable to determine book code from {bookName!r}" )
                        spbBooksDict[bookNumber] = (newBBB, int(chapterCountString))
                        continue

                    bits = line.split( '\t', 4 )
                    if len(bits) != 5:
                        logging.warning( f"VPLBible.load7 is skipping malformed verse line {lineNumber}: {line!r}" )
                        countNotKept( 'malformed verses' )
                        continue
                    verseID, bookNumberString, chapterNumberString, verseNumberString, verseText = bits
                    if not bookNumberString.isdigit() or not chapterNumberString.isdigit() or not verseNumberString.isdigit():
                        logging.warning( f"VPLBible.load7 is skipping malformed verse line {lineNumber}: {line!r}" )
                        countNotKept( 'malformed verses' )
                        continue
                    bookNumber, chapterNumber, verseNumber = int(bookNumberString), int(chapterNumberString), int(verseNumberString)
                    expectedVerseID = f'B{bookNumber:03}C{chapterNumber:03}V{verseNumber:03}'
                    if verseID != expectedVerseID:
                        logging.warning( f"VPLBible.load7 is ignoring inconsistent verse ID {verseID!r} at line {lineNumber}; expected {expectedVerseID!r}" )
                    if bookNumber not in spbBooksDict:
                        raise ValueError( f"VPL7 Bible: Verse at line {lineNumber} refers to unknown book number {bookNumber}" )
                    newBBB, chapterCount = spbBooksDict[bookNumber]
                    if chapterNumber > chapterCount:
                        raise ValueError( f"VPL7 Bible: Chapter {chapterNumber} exceeds chapter count {chapterCount} for {newBBB}" )

                    if newBBB != lastBBB:
                        if lastBBB is not None:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Saving {BBB} book…" )
                            self.stashBook( thisBook )
                        BBB = newBBB
                        assert BBB
                        thisBook = BibleBook( self, BBB )
                        thisBook.objectNameString = 'VPL Bible Book object'
                        thisBook.objectTypeString = 'VPL'
                        thisBook.addLine( 'id', bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper() )
                        thisBook.addLine( 'usfm', '3.0' )
                        thisBook.addLine( 'ide', 'UTF-8' )
                        lastBBB, lastChapterNumber, lastVerseNumber = BBB, 0, 0

                    if chapterNumber != lastChapterNumber:
                        if chapterNumber != lastChapterNumber+1:
                            logging.warning( f"VPLBible.load7 has a chapter gap at line {lineNumber}: {chapterNumber} after {lastChapterNumber}" )
                        thisBook.addLine( 'c', chapterNumberString )
                        lastChapterNumber, lastVerseNumber = chapterNumber, 0

                    if verseNumber != lastVerseNumber+1:
                        logging.warning( f"VPLBible.load7 has a verse gap at line {lineNumber}: {verseNumber} after {lastVerseNumber}" )
                    thisBook.addLine( 'v', f'{verseNumberString} {verseText}' )
                    lastVerseNumber = verseNumber
                    continue # We've done all our VPL type #7 processing above

                else:
                    logging.critical( f"Unknown VPL type {vplType} while processing line {lineNumber}: '{line}'" )
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

                # TODO: Blank lines now get thru (and this might mess things up a little)
                #if not line: continue # Just discard blank lines # Might want to enable this line ????

                # Do the processing for vplTypes 1-4
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                    dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"About to process {BBB} {chapterNumber}:{verseNumber} line {lineNumber:,}: '{line}'…" )
                if bookCodeText and chapterNumber and verseNumber:
                    if bookCodeText != lastBookCodeText: # We've started a new book
                        if lastBookCodeText is not None: # Better save the last book
                            self.stashBook( thisBook )
                        if BBB:
                            if BBB in self:
                                logging.critical( f"Have duplicated {self.givenName} book in {BBB}" )
                            if BibleOrgSysGlobals.debugFlag: assert BBB not in self
                            thisBook = BibleBook( self, BBB )
                            thisBook.objectNameString = 'VPL Bible Book object'
                            thisBook.objectTypeString = 'VPL'
                            thisBook.addLine( 'id', bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper() )
                            thisBook.addLine( 'usfm', '3.0' )
                            thisBook.addLine( 'ide', 'UTF-8' )
                            try: numChapters = len( BOSx.getNumVersesList( BBB ) )
                            except KeyError: numChapters = None # Not in the versification system, e.g., some deuterocanonical books
                            lastBookCodeText = bookCodeText
                            lastChapterNumber = lastVerseNumber = -1
                        else:
                            logging.critical( f"VPLBible{vplType} could not figure out {bookCodeText!r} book code" )
                            if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

                    if BBB:
                        if chapterNumber != lastChapterNumber: # We've started a new chapter
                            if BibleOrgSysGlobals.debugFlag: assert chapterNumber > lastChapterNumber or BBB=='ESG' # Esther Greek might be an exception
                            if chapterNumber == 0:
                                logging.info( f"Have chapter zero in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString}" )
                            elif numChapters and chapterNumber > numChapters:
                                logging.error( f"Have high chapter number in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString} (expected max of {numChapters})" )
                            thisBook.addLine( 'c', chapterNumberString )
                            lastChapterNumber = chapterNumber
                            lastVerseNumber = -1

                        # Handle the verse info
                        if verseNumber==lastVerseNumber and verseText==lastVerseText:
                            logging.warning( f"Ignored duplicate verse line in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString}" )
                            countNotKept( 'duplicate verses' )
                            continue
                        if verseNumber < lastVerseNumber:
                            logging.warning( f"Ignored receding verse number (from {lastVerseNumber} to {verseNumber}) in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString}" )
                            countNotKept( 'verses that were out of order' )
                        elif verseNumber == lastVerseNumber:
                            if verseText == lastVerseText:
                                logging.warning( f"Ignored duplicated {verseNumber} verse in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString}" )
                                countNotKept( 'duplicate verses' )
                            else:
                                logging.warning( f"Ignored duplicated {verseNumber} verse number in {self.givenName} {BBB} {bookCodeText} {chapterNumberString}:{verseNumberString}" )
                                countNotKept( 'verses with a duplicate number' )

                        if psalmTitle:
                            thisBook.addLine( 'd', psalmTitle )
                            psalmTitle = None

                        # Check for paragraph markers
                        if verseText and verseText[0]=='¶':
                            thisBook.addLine( 'p', '' )
                            verseText = verseText[1:].lstrip()

                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'{BBB} {chapterNumberString}:{verseNumberString} = {verseText!r}' )
                        thisBook.addLine( 'v', f'{verseNumberString} {verseText}' )
                        lastVerseText = verseText
                        lastVerseNumber = verseNumber

                else: # No bookCodeText yet
                    logging.warning( f"VPLBible.load{vplType} is skipping unknown pre-book line: {line}" )
                    countNotKept( 'unknown lines before a book' )

        # Save the final book
        if not bookHasText: skippedBooks.add( BBB )
        if vplType == 6 and skippedBooks:
            logging.info( f"VPLBible.load6 left out {len(skippedBooks)} books which don't have any text" )
        if thisBook is not None and bookHasText:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Saving {BBB} book…" )
            self.stashBook( thisBook )
    # end of VPLBible._loadFile

    def load( self ) -> None:
        """
        Assumes self.sourceFilepath is set
            (If not, use loadBooks() instead.)

        Load a single source file and load book elements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )
        assert self.sourceFilepath is not None

        global BOS66, BOS81, BOSx
        if BOS66 is None: BOS66 = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )
        if BOS81 is None: BOS81 = BibleOrganisationalSystem( 'GENERIC-KJB-80-ENG' )
        if BOSx is None: BOSx = BibleOrganisationalSystem( 'GENERIC-ENG' )

        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        settingsDict = {}
        self._loadFile( self.sourceFilepath, settingsDict )

        # Clean up
        if settingsDict:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "VPL settingsDict", settingsDict )
            if self.suppliedMetadata is None: self.suppliedMetadata = {}
            self.suppliedMetadata['VPL'] = settingsDict
            self.applySuppliedMetadata( 'VPL' ) # Copy some to self.settingsDict

        self.doPostLoadProcessing()
    # end of VPLBible.load

    def loadBooks( self ) -> None:
        """
        Assumes self.sourceFilepath is not set
            (If not, use load() instead.)

        Finds and loads multiple source files and load book elements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading books from {self.sourceFolder}…" )
        assert self.sourceFilepath is None

        settingsDict = {}

        for filename in os.listdir( self.sourceFolder ):
            # print( f"  {filename=}" )
            if filename.endswith('.txt') or filename.endswith('.TXT') or filename.endswith('.vpl') or filename.endswith('.VPL'):
                filenameStart = filename[:-4]
                BBB = bos_books_codes_py.english_name_to_bos_book_code( filenameStart )
                # print( f"  Got {BBB=} from {filenameStart=}")
                self._loadFile( os.path.join( self.sourceFolder, filename ), settingsDict )

        # Clean up
        if settingsDict:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "VPL settingsDict", settingsDict )
            if self.suppliedMetadata is None: self.suppliedMetadata = {}
            self.suppliedMetadata['VPL'] = settingsDict
            self.applySuppliedMetadata( 'VPL' ) # Copy some to self.settingsDict

        self.doPostLoadProcessing()
    # end of VPLBible.loadBooks
# end of VPLBible class



def createVPLFile( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Write the pseudo USFM out into a simple verse-per-line (VPL) text file
        (as read by VPLBible as vplType 1, similar to the eBible.org VPL files), e.g.,
            GEN 1:1 ¶ In the beginning, God created the heavens and the earth.
            PSA 3:1 «A Psalm by David.» Yahweh, how my adversaries have increased!
            MAT 3:15 But Jesus, answering, said to him, <Allow it now, for this is the fitting way.> Then he allowed him.
        with USFM book codes,
            ¶ at the start of a verse which starts a new paragraph,
            [square brackets] around added words (\\add),
            <angle brackets> around the words of Jesus (\\wj),
            and «chevrons» around Psalm titles (\\d) at the start of verse one (before any ¶).
    Headings, introductions, and notes aren't included.
    The text of a verse range (e.g., 3-4) is put in the first verse, and empty verses are omitted.
    Note: The format has no way to escape any square or angle brackets already in the text
        so VPLBible will read them back as \\add or \\wj markers.

    Note: The Forge for SwordSearcher format is written by toSwordSearcher.

    Called by BibleWriter.toVPL (which does the set-up).
    """
    VPL_PARAGRAPH_MARKERS = ('p','m','pi1','pi2','pi3','mi1','mi2','mi3','po','pm','pmo','pmc','pmr','pc','pr','cls','lit','ph1','ph2','ph3')
    def getVPLText( adjText:str ) -> str:
        """
        Convert the (adjusted) text of a line into VPL text.
        """
        adjText = removeOptionalLineBreaks( cleanVerseText( adjText ) )
        for marker, openVPL, closeVPL in ( ('add','[',']'), ('wj','<','>') ):
            adjText = adjText.replace( f'\\{marker} ', openVPL ).replace( f'\\+{marker} ', openVPL ) \
                            .replace( f'\\{marker}*', closeVPL ).replace( f'\\+{marker}*', closeVPL )
        return VERSE_CHARACTER_MARKER_RE.sub( '', adjText ) # Remove any other character markers
    # end of createVPLFile.getVPLText

    ignoredMarkers, unhandledBooks = set(), []
    name = BibleObject.abbreviation or BibleObject.shortName or BibleObject.name or 'Bible'
    filename = BibleOrgSysGlobals.makeSafeFilename( f'{name}_vpl.txt' )
    filepath = os.path.join( outputFolderpath, filename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f'  toVPL: Writing {filepath!r}…' )
    numVerses = 0
    with open( filepath, 'wt', encoding='utf-8' ) as myFile:
        for BBB,bookObject in BibleObject.books.items():
            try: bookCode = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()
            except KeyError:
                unhandledBooks.append( BBB )
                continue
            C = V = None
            verseBits, psalmTitle = [], ''
            startsParagraph = pendingParagraph = False # A paragraph marker before a verse sets pendingParagraph

            def writeVerse() -> None:
                """ Write any accumulated verse (but not empty ones) """
                nonlocal numVerses, pendingParagraph
                if C is None or V is None: return
                verseText = ' '.join( ' '.join( verseBits ).split() )
                if not verseText: # e.g., a verse which was combined with an earlier one
                    if startsParagraph: pendingParagraph = True # Move the paragraph break onto the next verse
                    return
                if startsParagraph and verseText[0] != '¶': verseText = f'¶ {verseText}' # Some texts (e.g., KJB-1611) already contain them
                if psalmTitle and V == '1': verseText = f'«{psalmTitle}» {verseText}' # VPLBible expects the title first
                myFile.write( f'{bookCode} {C}:{V} {verseText}'.rstrip() + '\n' )
                numVerses += 1
            # end of createVPLFile.writeVerse

            for entry in joinLetteredVerses( bookObject._processedLines ): # This format only has plain verse numbers
                marker = entry.getMarker()
                if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker in ('c#','v=','vp#'):
                    continue # Just ignore added markers — not needed here
                if marker == 'c':
                    writeVerse()
                    C, V, verseBits, psalmTitle = entry.getCleanText().strip(), None, [], ''
                elif marker == 'v':
                    writeVerse()
                    V = re.match( r'\d*', entry.getCleanText().strip() ).group() # Just the first number of a verse range like 3-4
                    if not V or V == '0': V = None # Nothing we can write
                    verseBits, startsParagraph, pendingParagraph = [], pendingParagraph, False
                    if C is None: C = '1' # Some single chapter books have no \c
                elif marker in VPL_PARAGRAPH_MARKERS:
                    pendingParagraph = True
                elif marker == 'd' and BBB == 'PSA' and V is None:
                    psalmTitle = ' '.join( getVPLText( entry.getAdjustedText() or '' ).split() )
                elif marker in ('v~','p~'):
                    if V is not None: verseBits.append( getVPLText( entry.getAdjustedText() or '' ) )
                    pendingParagraph = False # We can't show a paragraph break inside a verse
                elif marker == 'tr' and V is not None: # A table row in the middle of a verse
                    verseBits.append( getVPLText( replaceTableCellMarkers( entry.getAdjustedText() or '' )[0] ) )
                elif (entry.getCleanText() or '').strip():
                    ignoredMarkers.add( marker ) # e.g., headings and introductions
            writeVerse()

    if ignoredMarkers:
        logger.info( f"toVPL: Ignored markers were {ignoredMarkers}" )
    if unhandledBooks:
        logger.warning( f"toVPL: Unable to write books {unhandledBooks} (no USFM book code)" )
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  toVPL wrote {numVerses:,} verses to {filepath}" )

    # Now create a zipped version
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping VPL text file…" )
    with zipfile.ZipFile( f'{filepath}.zip', 'w', compression=zipfile.ZIP_DEFLATED ) as zf:
        zf.write( filepath, filename ) # Save in the archive without the path

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toVPL finished successfully." )
    return numVerses > 0
# end of VPLBible.createVPLFile


def testVPL( VPLfolder ) -> None:
    # Crudely demonstrate the VPL Bible class
    from BibleOrgSys.Reference import VerseReferences

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Demonstrating the VPL Bible class…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder is {VPLfolder!r}" )
    vb = VPLBible( VPLfolder, "demo" )
    vb.load() # Load and process the file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, vb ) # Just print a summary
    if BibleOrgSysGlobals.strictCheckingFlag:
        vb.check()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
        vBErrors = vb.getCheckResults()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, vBErrors )
    if BibleOrgSysGlobals.commandLineArguments.export:
        ##vb.toDrupalBible()
        vb.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
    for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                        ('OT','DAN','1','21'),
                        ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                        ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
        (t, b, c, v) = reference
        if t=='OT' and len(vb)==27: continue # Don't bother with OT references if it's only a NT
        if t=='NT' and len(vb)==39: continue # Don't bother with NT references if it's only a OT
        if t=='DC' and len(vb)<=66: continue # Don't bother with DC references if it's too small
        svk = VerseReferences.SimpleVerseKey( b, c, v )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
        shortText = svk.getShortText()
        try:
            verseText = vb.getVerseText( svk )
        except KeyError:
            verseText = "Verse not available!"
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, shortText, verseText )
# end of testVPL


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    import random

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        testFolder  = random.choice( (
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VPLTest1/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VPLTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VPLTest2/' ),
                    ) )
        result1 = VPLBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nVPL TestA1", result1 )

        result2 = VPLBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "VPL TestA2", result2 )
        if isinstance( result2, Bible):
            try: result2.loadMetadataTextFile( os.path.join( testFolder, "BooknamesMetadata.txt" ) )
            except FileNotFoundError: pass # it's not compulsory
            if BibleOrgSysGlobals.strictCheckingFlag:
                result2.check()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
                vBErrors = result2.getCheckResults()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, vBErrors )
            if BibleOrgSysGlobals.commandLineArguments.export:
                ##result2.toDrupalBible()
                result2.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )

        result3 = VPLBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "VPL TestA3", result3 )
        if isinstance( result3, Bible):
            try: result3.loadMetadataTextFile( os.path.join( testFolder, "BooknamesMetadata.txt" ) )
            except FileNotFoundError: pass # it's not compulsory
            if BibleOrgSysGlobals.strictCheckingFlag:
                result3.check()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
                vBErrors = result3.getCheckResults()
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, vBErrors )
            if BibleOrgSysGlobals.commandLineArguments.export:
                ##result3.toDrupalBible()
                result3.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )


    if 0: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [folderName for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( testVPL, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nVPL D{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testVPL( someFolder )
# end of VPLBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        for testFolder in (
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VPLTest1/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VPLTest2/' ),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'VPLTest2/' ),
                    ):
            result1 = VPLBibleFileCheck( testFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nVPL TestA1", result1 )

            result2 = VPLBibleFileCheck( testFolder, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "VPL TestA2", result2 )
            if isinstance( result2, Bible):
                try: result2.loadMetadataTextFile( os.path.join( testFolder, "BooknamesMetadata.txt" ) )
                except FileNotFoundError: pass # it's not compulsory
                if BibleOrgSysGlobals.strictCheckingFlag:
                    result2.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
                    vBErrors = result2.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, vBErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    ##result2.toDrupalBible()
                    result2.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )

            result3 = VPLBibleFileCheck( testFolder, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "VPL TestA3", result3 )
            if isinstance( result3, Bible):
                try: result3.loadMetadataTextFile( os.path.join( testFolder, "BooknamesMetadata.txt" ) )
                except FileNotFoundError: pass # it's not compulsory
                if BibleOrgSysGlobals.strictCheckingFlag:
                    result3.check()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
                    vBErrors = result3.getCheckResults()
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, vBErrors )
                if BibleOrgSysGlobals.commandLineArguments.export:
                    ##result3.toDrupalBible()
                    result3.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )


    if 0: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [folderName for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( testVPL, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nVPL D{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testVPL( someFolder )
# end of VPLBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )


    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of VPLBible.py
