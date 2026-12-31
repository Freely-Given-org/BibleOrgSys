#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# MySwordBible.py
#
# Module handling "MySword" Bible module files
#
# Copyright (C) 2013-2020 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading MySword Bible files.
The format is documented at https://mysword.info/modules-format

A MySword Bible module (.bbl.mybible) is an SQLite3 database with
    a Details table (one row with the title, abbreviation, OT and NT flags, etc.), and
    a Bible table with one row per verse (Book number 1-66, Chapter, Verse, Scripture) in the KJV versification.
The Scripture text uses the same tags as theWord modules (see Formats/theWordBible.py).

Some basic HTML-style tags are recognised: <u></u>, <i></i>, <b></b>, <s></s>, <br>, <p>, <sup></sup>, <sub></sub>

Also, custom tags:
    <FI><Fi> for added words
    <CL> = new line (usually at the end of lines)
    <CM> = new paragraph (usually at the end of lines)

e.g.,
    In the beginning of God's preparing the heavens and the earth--
    the earth hath existed waste and void, and darkness <FI>is<Fi> on the face of the deep, and the Spirit of God fluttering on the face of the waters,<CM>
    and God saith, `Let light be;' and light is.
    And God seeth the light that <FI>it is<Fi> good, and God separateth between the light and the darkness,
    and God calleth to the light `Day,' and to the darkness He hath called `Night;' and there is an evening, and there is a morning--day one.<CM>
    And God saith, `Let an expanse be in the midst of the waters, and let it be separating between waters and waters.'
    And God maketh the expanse, and it separateth between the waters which <FI>are<Fi> under the expanse, and the waters which <FI>are<Fi> above the expanse: and it is so.
    And God calleth to the expanse `Heavens;' and there is an evening, and there is a morning--day second.<CM>
"""

LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "MySwordBible"
PROGRAM_NAME = "MySword Bible format handler"
PROGRAM_VERSION = '0.39'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


import logging
import os
import re
from pathlib import Path
import sqlite3
import multiprocessing
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKept
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Formats.theWordBible import handleRTFLine
from BibleOrgSys.Reference.BookCode import BookCode



FILENAME_ENDINGS_TO_ACCEPT = ('.MYBIBLE',) # Must be UPPERCASE
BIBLE_FILENAME_ENDINGS_TO_ACCEPT = ('.BBL.MYBIBLE',) # Must be UPPERCASE
NON_BIBLE_FILENAME_ENDINGS = ('.CMT.MYBIBLE','.DCT.MYBIBLE','.BOK.MYBIBLE','.JOR.MYBIBLE') # Commentaries, dictionaries, books, and journals -- must be UPPERCASE



def MySwordBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | MySwordBible | int | None':
    """
    Given a folder, search for MySword Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one MySword Bible is found,
        returns the loaded MySwordBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"MySwordBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag:
        assert givenFolderName and isinstance( givenFolderName, (str,Path) )
        assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"MySwordBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"MySwordBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" MySwordBibleFileCheck: Looking for files in given {givenFolderName}" )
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
            if somethingUpper.endswith( NON_BIBLE_FILENAME_ENDINGS ):
                logging.warning( f"MySwordBibleFileCheck: Ignored {something!r} because it's not a Bible module" )
                continue
            #if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
            if somethingUpperExt in FILENAME_ENDINGS_TO_ACCEPT:
                foundFiles.append( something )

    # See if there's an MySwordBible project here in this given folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        lastFilenameFound = thisFilename
        numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "MySwordBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            MySwB = MySwordBible( givenFolderName, lastFilenameFound )
            if autoLoad or autoLoadBooks: MySwB.preload()
            if autoLoadBooks: MySwB.load() # Load and process the database
            return MySwB
        return numFound
    elif looksHopeful and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"MySwordBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    MySwordBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                    if somethingUpper.endswith( NON_BIBLE_FILENAME_ENDINGS ):
                        logging.warning( f"MySwordBibleFileCheck: Ignored {something!r} because it's not a Bible module" )
                        continue
                    #if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
                    if somethingUpperExt in FILENAME_ENDINGS_TO_ACCEPT:
                        foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder

        # See if there's an MySword project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            foundProjects.append( (tryFolderName, thisFilename,) )
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "MySwordBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            MySwB = MySwordBible( foundProjects[0][0], foundProjects[0][1] )
            if autoLoad or autoLoadBooks: MySwB.preload()
            if autoLoadBooks: MySwB.load() # Load and process the database
            return MySwB
        return numFound
# end of MySwordBibleFileCheck



class MySwordBible( Bible ):
    """
    Class for reading, validating, and converting MySwordBible files.
    """
    def __init__( self, sourceFolder, givenFilename, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'MySword Bible object'
        self.objectTypeString = 'MySword'

        # Now we can set our object variables
        self.sourceFolder, self.sourceFilename, self.encoding = sourceFolder, givenFilename, encoding
        self.sourceFilepath =  os.path.join( self.sourceFolder, self.sourceFilename )

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( f"MySwordBible: File {self.sourceFilepath!r} is unreadable" )

        self._hasTS1:bool|None = None # Not known yet
        filenameBits = os.path.splitext( self.sourceFilename )
        self.name = filenameBits[0]
        self.fileExtension = filenameBits[1]

        #if self.fileExtension.upper().endswith('X'):
            #logging.warning( f"MySwordBible: File {self.sourceFilepath!r} is encrypted" )
    # end of MySwordBible.__init__


    def preload( self ) -> None:
        """
        Load the metadata from the SQLite3 database.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "preload()…" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Preloading {self.sourceFilepath}…" )

        fileExtensionUpper = self.fileExtension.upper()
        if fileExtensionUpper not in FILENAME_ENDINGS_TO_ACCEPT:
            logging.critical( f"{self.sourceFilename} doesn't appear to be a MySword file" )
        elif not self.sourceFilename.upper().endswith( BIBLE_FILENAME_ENDINGS_TO_ACCEPT[0] ):
            logging.critical( f"{self.sourceFilename} doesn't appear to be a MySword Bible file" )

        # First get the settings
        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['MySword'] = {}
        row = self._queryRows( 'select * from Details', rowFactory=sqlite3.Row )[0]
        for key in row.keys():
            self.suppliedMetadata['MySword'][key] = row[key]
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.suppliedMetadata['MySword'] ); assert False, "We want to stop here"
        #if 'Description' in self.settingsDict and len(self.settingsDict['Description'])<40: self.name = self.settingsDict['Description']
        #if 'Abbreviation' in self.settingsDict: self.abbreviation = self.settingsDict['Abbreviation']
        if 'encryption' in self.suppliedMetadata['MySword']:
            logging.critical( f"{self.sourceFilename} is encrypted: level {self.suppliedMetadata['MySword']['encryption']}" )

        self.BibleOrganisationalSystem = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )

        self.preloadDone = True
    # end of MySwordBible.preload


    def _queryRows( self, sql:str, parameters:tuple=(), rowFactory=None ) -> list:
        """
        Open the database read-only, run the query, and close it again.
        """
        connection = sqlite3.connect( f'{Path(self.sourceFilepath).resolve().as_uri()}?mode=ro', uri=True )
        try:
            if rowFactory is not None: connection.row_factory = rowFactory
            return connection.execute( sql, parameters ).fetchall()
        finally: connection.close()
    # end of MySwordBible._queryRows


    def _makeBook( self, BBB:BookCode, rows ) -> BibleBook|None:
        """
        Make a book from the given (Chapter, Verse, Scripture) database rows (in order).

        Returns None if there was no text.
        """
        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'MySword Bible Book object'
        thisBook.objectTypeString = 'MySword'
        if self._hasTS1 is None: # Does this module have any main titles?
            self._hasTS1 = bool( self._queryRows( "SELECT 1 FROM Bible WHERE Scripture LIKE '%<TS1>%' LIMIT 1" ) )
        ourGlobals = { 'haveParagraph':False, 'hasTS1':self._hasTS1 }
        haveLines = False
        for C, V, line in rows:
            if not isinstance( line, str ):
                if 'encryption' in self.suppliedMetadata['MySword'] or 'compressed' in self.suppliedMetadata['MySword']:
                    logging.critical( f"MySwordBible: Unable to read encrypted or compressed verse lines in {self.sourceFilename}" )
                    return None
                try: line = line.decode( 'utf-8' )
                except (AttributeError, UnicodeDecodeError):
                    logging.critical( f"MySwordBible: Unable to decode verse line at {BBB} {C}:{V} {line!r}" )
                    countNotKept( 'verses that couldn’t be decoded' )
                    continue
            try: C, V = int(C), int(V)
            except (TypeError, ValueError):
                logging.error( f"MySwordBible: Ignored {BBB} {C}:{V} with a bad chapter or verse number" )
                countNotKept( 'verses with a bad chapter or verse number' )
                continue
            line = line.strip( '\r\n' )
            if '\r' in line or '\n' in line: # (in the middle)
                line = line.replace( '\r\n', ' ' ).replace( '\r', ' ' ).replace( '\n', ' ' )
            if not line.strip(): continue
            haveLines = True
            handleRTFLine( self.name, BBB, C, V, line, thisBook, ourGlobals )
        return thisBook if haveLines else None
    # end of MySwordBible._makeBook


    def load( self ) -> None:
        """
        Load all the books out of the SQLite3 database.
        """
        fnPrint( DEBUGGING_THIS_MODULE, "load()…" )
        if not self.preloadDone: self.preload()
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )

        rows = self._queryRows( 'select Book, Chapter, Verse, Scripture from Bible order by Book, Chapter, Verse' )
        bookRows = {}
        for bookNumber, C, V, line in rows:
            try: bookNumber = int(bookNumber)
            except (TypeError, ValueError): bookNumber = None
            BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( bookNumber ) if bookNumber and 1 <= bookNumber <= 66 else None
            if BBB is None:
                logging.warning( f"MySwordBible.load: Ignored {self.sourceFilename} verse with unknown book number {bookNumber!r}" )
                countNotKept( 'verses in books with unknown numbers' )
                continue
            bookRows.setdefault( BBB, [] ).append( (C, V, line) )
        for BBB, theseRows in bookRows.items():
            thisBook = self._makeBook( BBB, theseRows )
            if thisBook is not None: self.stashBook( thisBook )
            elif 'encryption' in self.suppliedMetadata['MySword'] or 'compressed' in self.suppliedMetadata['MySword']: break

        self.applySuppliedMetadata( 'MySword' ) # Copy some to self.settingsDict
        self.doPostLoadProcessing()
    # end of MySwordBible.load


    def loadBook( self, BBB:BookCode ) -> None:
        """
        Load the requested book out of the SQLite3 database.
        """
        fnPrint( DEBUGGING_THIS_MODULE, f"loadBook( {BBB} )" )
        if not self.preloadDone: self.preload()

        if BBB in self.books:
            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} is already loaded -- returning" )
            return # Already loaded
        if BBB in self.triedLoadingBook:
            logging.warning( f"We had already tried loading MySwordBible {BBB} for {self.name}" )
            return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True
        self.bookNeedsReloading[BBB] = False
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"MySwordBible: Loading {BBB} from {self.sourceFilepath}…" )
        nBBB = bos_books_codes_py.get_reference_number( BBB )
        rows = self._queryRows( 'select Chapter, Verse, Scripture from Bible where Book=? order by Chapter, Verse', (nBBB,) )
        thisBook = self._makeBook( BBB, rows )
        if thisBook is not None: self.stashBook( thisBook )
    # end of MySwordBible.loadBook
# end of MySwordBible class



MYSWORD_DETAILS_COLUMNS = ( # Column name, SQL type -- as found in real MySword Bible modules
    ('Title','NVARCHAR(255)'), ('Abbreviation','NVARCHAR(50)'), ('Description','TEXT'), ('Comments','TEXT'),
    ('Version','TEXT'), ('VersionDate','DATETIME'), ('PublishDate','DATETIME'), ('Publisher','TEXT'),
    ('Author','TEXT'), ('Creator','TEXT'), ('Source','TEXT'), ('Language','NVARCHAR(3)'),
    ('RightToLeft','BOOL'), ('OT','BOOL'), ('NT','BOOL'), ('Strong','BOOL'), ('CustomCSS','TEXT'), )

def createMySwordModule( self, outputFolder, controlDict ) -> bool:
    """
    Create a SQLite3 database module for the program MySword.

    self here is a Bible object with _processedLines

    The verse lines are the same as for theWord (see Formats/theWordBible.py)
        and use the KJV versification, but only verses with text are stored.
    A gzipped copy of the module is also made.
    """
    import gzip, shutil
    from BibleOrgSys.Formats.theWordBible import theWordOTBookLines, theWordNTBookLines, theWordBookLines, \
                                        composeTheWordBook, makeTheWordBookNameMap

    def writeMSBook( sqlObject, BBB:BookCode, ourGlobals ) -> None:
        """
        Writes a book to the MySword sqlObject file.
        """
        nonlocal rowCount, haveStrongs
        nBBB = bos_books_codes_py.get_reference_number( BBB )
        for C, V, composedLine in composeTheWordBook( self, BBB, BOS, ourGlobals ):
            if composedLine: # Don't bother writing blank verses
                sqlObject.execute( 'INSERT INTO "Bible" VALUES(?,?,?,?)', (nBBB,C,V,composedLine) )
                rowCount += 1
                if not haveStrongs and ('<WH' in composedLine or '<WG' in composedLine): haveStrongs = True
    # end of createMySwordModule.writeMSBook


    # Set-up their Bible reference system
    BOS = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )

    # Try to figure out if it's an OT/NT or what (allow for up to 6 extra books like FRT,GLS, etc.)
    if len(self) <= (39+6) and self.containsAnyOT39Books() and not self.containsAnyNT27Books():
        testament, startBBB, endBBB, checkTotals = 'OT', 'GEN', 'MAL', theWordOTBookLines
    elif len(self) <= (27+6) and self.containsAnyNT27Books() and not self.containsAnyOT39Books():
        testament, startBBB, endBBB, checkTotals = 'NT', 'MAT', 'REV', theWordNTBookLines
    else: # assume it's an entire Bible
        testament, startBBB, endBBB, checkTotals = 'BOTH', 'GEN', 'REV', theWordBookLines
    extension = '.bbl.mybible'

    vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to MySword format…" )
    mySettings = {}
    mySettings['unhandledMarkers'] = set()
    mySettings['bookNameMap'] = makeTheWordBookNameMap( self ) # For cross-references
    from BibleOrgSys.Internals.ExportVersificationMapper import ExportVersificationMapper
    mySettings['versificationMapper'] = ExportVersificationMapper( self, 'KJV', 'createMySwordModule' ) # Puts verses into their KJV slots (if the versification is declared)
    handledBooks = []

    # Choose a filename -- the original one if we're re-exporting a MySword module
    sourceStem = ''
    if self.sourceFilename:
        sourceStem = self.sourceFilename[:-len(extension)] if self.sourceFilename.lower().endswith( extension ) \
                        else os.path.splitext( self.sourceFilename )[0]
    if 'MySwordOutputFilename' in controlDict: filename = controlDict['MySwordOutputFilename']
    elif sourceStem and self.sourceFilename.lower().endswith( extension ): filename = sourceStem
    elif self.abbreviation: filename = self.abbreviation
    elif self.shortName: filename = self.shortName
    elif self.name: filename = self.name
    elif sourceStem: filename = sourceStem
    else: filename = 'export'
    if not filename.endswith( extension ): filename += extension # Make sure that we have the right file extension
    filename = BibleOrgSysGlobals.makeSafeFilename( filename )
    filepath = os.path.join( outputFolder, filename )
    if os.path.exists( filepath ): os.remove( filepath )
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  createMySwordModule: Writing {filepath!r}…" )

    # Work out the module details
    def getText( *values ) -> str|None:
        """ Return the first non-blank string (on one line), else None. """
        for value in values:
            if value and isinstance( value, str ):
                value = ' '.join( value.split() )
                if value == self.sourceFilename: value = sourceStem # Rather than, e.g., 'eng-web_usfx.xml'
                if value: return value
        return None
    title = getText( self.getSetting('Title'), self.getSetting('FullName'), self.name, self.shortName, self.abbreviation, sourceStem, self.getAName() )
    abbreviation = getText( self.abbreviation, self.getSetting('Abbreviation'), self.getSetting('WorkAbbreviation'), self.shortName, sourceStem, self.getAName() )
    language = getText( self.getSetting('Language'), self.getExportSetting('ISOLanguageCode') )
    if language and not re.fullmatch( r'[A-Za-z]{2,3}', language ): language = None
    rightToLeft = self.getExportSetting( 'RightToLeft' )
    details = {
        'Title': title,
        'Abbreviation': abbreviation,
        'Description': getText( self.getSetting('Description'), self.getSetting('description'), self.getExportSetting('Description'), title ),
        'Comments': getText( self.getExportSetting('Comments') ),
        'Version': getText( self.getExportSetting('Version') ),
        'VersionDate': getText( self.getSetting('VersionDate') ),
        'PublishDate': getText( self.getSetting('PublishDate') ),
        'Publisher': getText( self.getExportSetting('Publisher') ),
        'Author': getText( self.getExportSetting('Author') ),
        'Creator': getText( self.getExportSetting('Creator') ),
        'Source': getText( self.getExportSetting('Source') ),
        'Language': language,
        'RightToLeft': bool( rightToLeft and str(rightToLeft).lower() not in ('0','false','no','f','n') ),
        'OT': testament in ('OT','BOTH'),
        'NT': testament in ('NT','BOTH'),
        'Strong': False, # Updated below
        'CustomCSS': getText( self.getSetting('CustomCSS') ),
        }

    connection = sqlite3.connect( filepath )
    cursor = connection.cursor()
    cursor.execute( f"CREATE TABLE Details({', '.join( f'{name} {sqlType}' for name,sqlType in MYSWORD_DETAILS_COLUMNS )})" )
    cursor.execute( f"INSERT INTO Details VALUES({','.join( '?' * len(MYSWORD_DETAILS_COLUMNS) )})",
                        [details[name] for name,_sqlType in MYSWORD_DETAILS_COLUMNS] )
    cursor.execute( 'CREATE TABLE Bible(Book INT, Chapter INT, Verse INT, Scripture TEXT, Primary Key(Book,Chapter,Verse))' )

    BBB, rowCount, haveStrongs = startBBB, 0, False
    while True: # Write each Bible book in the KJV order
        writeMSBook( cursor, BBB, mySettings )
        handledBooks.append( BBB )
        if BBB == endBBB: break
        BBB = BOS.getNextBookCode( BBB )
    if haveStrongs: cursor.execute( 'UPDATE Details SET Strong=?', (True,) )
    connection.commit() # save (commit) the changes
    cursor.close()
    connection.close()

    if mySettings.get( 'missingVerseCount' ):
        logging.info( f"createMySwordModule: {mySettings['missingVerseCount']:,} verses had no text" )
    if mySettings.get( 'extraVerseCount' ):
        logging.info( f"createMySwordModule: {mySettings['extraVerseCount']:,} extra verses were appended to the previous verse" )
    mySettings['versificationMapper'].logSummary()
    if mySettings.get( 'xrefsAsFootnotes' ):
        logging.info( f"createMySwordModule: {mySettings['xrefsAsFootnotes']:,} cross-references couldn't be converted so were kept as footnotes" )
    if mySettings['unhandledMarkers']:
        logging.warning( f"createMySwordModule: Unhandled markers were {sorted(mySettings['unhandledMarkers'])}" )
    unhandledBooks = [BBB for BBB in self.getBookList() if BBB not in handledBooks]
    if unhandledBooks:
        logging.warning( f"createMySwordModule: MySword modules can't hold these books: {unhandledBooks}" )

    # Now create a gzipped version
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Compressing {filename} MySword file…" )
    with open( filepath, 'rb' ) as sourceFile, gzip.open( filepath+'.gz', 'wb' ) as gzipFile:
        shutil.copyfileobj( sourceFile, gzipFile )

    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  createMySwordModule wrote {rowCount:,} verses." )
    return True
# end of createMySwordModule



def testMySwB( indexString, MySwBfolder, MySwBfilename ) -> None:
    """
    Crudely demonstrate the MySword Bible class.
    """
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "tMSB", MySwBfolder )
    from BibleOrgSys.Reference import VerseReferences
    #testFolder = Path( '/srv/Bibles/MySword modules/' ) # Must be the same as below

    #TUBfolder = os.path.join( MySwBfolder, MySwBfilename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Demonstrating the MySword Bible class {indexString}…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder is {MySwBfolder!r} {MySwBfilename!r}" )
    MySwB = MySwordBible( MySwBfolder, MySwBfilename )
    MySwB.preload()
    #MySwB.load() # Load and process the file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, MySwB ) # Just print a summary
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, MySwB.suppliedMetadata['MySword'] )
    if MySwB is not None:
        if BibleOrgSysGlobals.strictCheckingFlag: MySwB.check()
        for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                            ('OT','DAN','1','21'),
                            ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                            ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
            (t, b, c, v) = reference
            if t=='OT' and len(MySwB)==27: continue # Don't bother with OT references if it's only a NT
            if t=='NT' and len(MySwB)==39: continue # Don't bother with NT references if it's only a OT
            if t=='DC' and len(MySwB)<=66: continue # Don't bother with DC references if it's too small
            svk = VerseReferences.SimpleVerseKey( b, c, v )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
            try:
                shortText, verseText = svk.getShortText(), MySwB.getVerseText( svk )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, shortText, verseText )
            except KeyError:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, "not found!!!" )

        if 0: # Now export the Bible and compare the round trip
            MySwB.createMySwordModule()
            #doaResults = MySwB.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
            if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the derived USX XML files
                outputFolder = "BOSOutputFiles/BOS_MySword_Reexport/"
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported MySword files…" )
                result = BibleOrgSysGlobals.fileCompare( MySwBfilename, MySwBfilename, MySwBfolder, outputFolder )
                if BibleOrgSysGlobals.debugFlag:
                    if not result: assert False, "We want to stop here"
# end of testMySwB


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'MySwordTest/' )
        result1 = MySwordBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA1", result1 )
        result2 = MySwordBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA2", result2 )
        result3 = MySwordBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA3", result3 )


    if 1: # individual modules in the test folder
        testFolder = Path( '/srv/Bibles/MySword modules/' )
        names = ('nheb-je','nko','ts1998',)
        for j, name in enumerate( names):
            fullname = name + '.bbl.mybible'
            pathname = os.path.join( testFolder, fullname )
            if os.path.exists( pathname ):
                indexString = 'B' + str( j+1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMySw {indexString}/ Trying {fullname}" )
                testMySwB( indexString, testFolder, fullname )
                break


    if 1: # individual modules in the output folder
        testFolder = "BOSOutputFiles/BOS_MySwordExport"
        names = ("Matigsalug",)
        for j, name in enumerate( names):
            fullname = name + '.bbl.mybible'
            pathname = os.path.join( testFolder, fullname )
            if os.path.exists( pathname ):
                indexString = 'C' + str( j+1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMySw {indexString}/ Trying {fullname}" )
                testMySwB( indexString, testFolder, fullname )
                break


    if 0: # all discovered modules in the test folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/' )
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ) and somepath.endswith('.mybible'):
                if something != 'acc.bbl.mybible': # has a corrupted file it seems
                    foundFiles.append( something )
                    break

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [('D'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( testMySwB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFile in enumerate( sorted( foundFiles ) ):
                indexString = 'D' + str( j+1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMySw {indexString}/ Trying {someFile}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testMySwB( indexString, testFolder, someFile )
                #break # only do the first one…temp

    if 1: # all discovered modules in the test folder
        testFolder = Path( '/srv/Bibles/MySword modules/' )
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ) and somepath.endswith('.mybible'):
                foundFiles.append( something )
                break

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [('E'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( testMySwB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFile in enumerate( sorted( foundFiles ) ):
                indexString = 'E' + str( j+1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMySw {indexString}/ Trying {someFile}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testMySwB( indexString, testFolder, someFile )
                #break # only do the first one…temp
# end of MySwordBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'MySwordTest/' )
        result1 = MySwordBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA1", result1 )
        result2 = MySwordBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA2", result2 )
        result3 = MySwordBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA3", result3 )


    if 1: # individual modules in the test folder
        testFolder = Path( '/srv/Bibles/MySword modules/' )
        names = ('nheb-je','nko','ts1998',)
        for j, name in enumerate( names):
            fullname = name + '.bbl.mybible'
            pathname = os.path.join( testFolder, fullname )
            if os.path.exists( pathname ):
                indexString = 'B' + str( j+1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMySw {indexString}/ Trying {fullname}" )
                testMySwB( indexString, testFolder, fullname )


    if 1: # individual modules in the output folder
        testFolder = "BOSOutputFiles/BOS_MySwordExport"
        names = ("Matigsalug",)
        for j, name in enumerate( names):
            fullname = name + '.bbl.mybible'
            pathname = os.path.join( testFolder, fullname )
            if os.path.exists( pathname ):
                indexString = 'C' + str( j+1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMySw {indexString}/ Trying {fullname}" )
                testMySwB( indexString, testFolder, fullname )


    if 0: # all discovered modules in the test folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'theWordRoundtripTestFiles/' )
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ) and somepath.endswith('.mybible'):
                if something != 'acc.bbl.mybible': # has a corrupted file it seems
                    foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [('D'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( testMySwB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFile in enumerate( sorted( foundFiles ) ):
                indexString = 'D' + str( j+1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMySw {indexString}/ Trying {someFile}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testMySwB( indexString, testFolder, someFile )
                #break # only do the first one…temp

    if 1: # all discovered modules in the test folder
        testFolder = Path( '/srv/Bibles/MySword modules/' )
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ) and somepath.endswith('.mybible'): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [('E'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( testMySwB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFile in enumerate( sorted( foundFiles ) ):
                indexString = 'E' + str( j+1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nMySw {indexString}/ Trying {someFile}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testMySwB( indexString, testFolder, someFile )
                #break # only do the first one…temp
# end of MySwordBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of MySwordBible.py
