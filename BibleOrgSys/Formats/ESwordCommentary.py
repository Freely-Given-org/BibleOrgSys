#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# ESwordCommentary.py
#
# Module handling "e-Sword" Bible commentary module files
#
# Copyright (C) 2013-2020 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading e-Sword Bible commentary files, and writing (exporting) them.
These can be downloaded from: http://www.BibleSupport.com and http://www.biblemodulesresource.com.
Official e-Sword modules (and many others) are encrypted so can't be read here.

An e-Sword commentary module (.cmtx, or the older .cmti) is an SQLite3 database with
    a Details table (one row: Description, Abbreviation, Comments, Version),
    a Books table (Book number 1-66, Comments) for comments on a whole book,
    a Chapters table (Book, Chapter, Comments) for comments on a whole chapter, and
    a Verses table (Book, ChapterBegin, ChapterEnd, VerseBegin, VerseEnd, Comments) for comments on a verse or range of verses
        in the KJV versification.
The comments are RTF (see http://en.wikipedia.org/wiki/Rich_Text_Format), like in e-Sword Bible modules (see ESwordBible.py),
    with links to Bible references like \\cf11\\ul Gen_1:1-3\\cf0\\ulnone (using e-Sword book abbreviations).

The reader converts the RTF into theWord tags (as for e-Sword Bibles) and puts
    the book comments into the book introduction (as is1 headings and ip paragraphs),
    the chapter comments after the c marker (as s1 headings and p paragraphs), and
    the verse comments into the verses (with a range of verses as a bridge, e.g., v 1-25).

The writer makes a companion notes module for an e-Sword Bible module (which can't contain them) with
    the book introductions in the Books table,
    notes before the first verse of a chapter (e.g., on a Psalm title) in the Chapters table, and
    the footnotes and cross-references (as links) for each verse in the Verses table,
        each starting with the word that it follows (in bold).
For a commentary (e.g., loaded from an e-Sword commentary module), the text is written as well.
"""
from pathlib import Path
import html
import logging
import os
import re
import sqlite3
import multiprocessing
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKept, removeAndCountTags
from BibleOrgSys.Internals.InlineMarkup import removeMilestonesAndAttributes
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Formats.ESwordBible import eSwordRTFToTheWord, theWordLineToESwordRTF, rtfEscapeText
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-12-29' # by Claude for RJH
SHORT_PROGRAM_NAME = "e-SwordCommentary"
PROGRAM_NAME = "e-Sword Commentary format handler"
PROGRAM_VERSION = '0.11'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False



FILENAME_ENDINGS_TO_ACCEPT = ('.CMTI','.CMTX') # Must be UPPERCASE here
COMMENTARY_FILENAME_ENDINGS_TO_ACCEPT = ('.CMTI','.CMTX') # Must be UPPERCASE here



def ESwordCommentaryFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | ESwordCommentary | int | None':
    """
    Given a folder, search for e-Sword Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one e-Sword Bible is found,
        returns the loaded ESwordCommentary object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"ESwordCommentaryFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"ESwordCommentaryFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"ESwordCommentaryFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" ESwordCommentaryFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles = [], []
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS: continue # don't visit these directories
            foundFolders.append( something )
        elif os.path.isfile( somepath ):
            somethingUpper = something.upper()
            somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
            #ignore = False
            #for ending in FILENAME_ENDINGS_TO_IGNORE:
                #if somethingUpper.endswith( ending): ignore=True; break
            #if ignore: continue
            #if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
            if somethingUpperExt in FILENAME_ENDINGS_TO_ACCEPT:
                foundFiles.append( something )

    # See if there's an ESwordCommentary project here in this given folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        lastFilenameFound = thisFilename
        numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "ESwordCommentaryFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"{PROGRAM_NAME_VERSION} doing autoload of {lastFilenameFound}…" )
            eSB = ESwordCommentary( givenFolderName, lastFilenameFound )
            if autoLoad or autoLoadBooks: eSB.preload()
            if autoLoadBooks: eSB.load() # Load and process the database
            return eSB
        return numFound
    elif looksHopeful and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"ESwordCommentaryFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    ESwordCommentaryFileCheck: Looking for files in {tryFolderName!r}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                    #ignore = False
                    #for ending in FILENAME_ENDINGS_TO_IGNORE:
                        #if somethingUpper.endswith( ending): ignore=True; break
                    #if ignore: continue
                    #if not somethingUpperExt[1:] in EXTENSION_TO_IGNORE: # Compare without the first dot
                    if somethingUpperExt in FILENAME_ENDINGS_TO_ACCEPT:
                        foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder

        # See if there's an e-Sword project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            foundProjects.append( (tryFolderName, thisFilename,) )
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "ESwordCommentaryFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad and autoLoadBooks):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"{PROGRAM_NAME_VERSION} doing autoload of {foundProjects[0][1]}…" )
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            eSB = ESwordCommentary( foundProjects[0][0], foundProjects[0][1] )
            if autoLoad or autoLoadBooks: eSB.preload()
            if autoLoadBooks: eSB.load() # Load and process the database
            return eSB
        return numFound
# end of ESwordCommentaryFileCheck



class ESwordCommentary( Bible ):
    """
    Class for reading, validating, and converting ESwordCommentary files.

    Book comments go into the book introduction (as is1 headings and ip paragraphs),
        chapter comments go after the c marker (as s1 headings and p paragraphs),
        and verse comments go into the verses (with verse ranges as bridges, e.g., v 1-25).
    """
    def __init__( self, sourceFolder, givenFilename, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
        fnPrint( DEBUGGING_THIS_MODULE, f"ESwordCommentary.__init__( {sourceFolder}, {givenFilename}, {encoding} )" )

         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'e-Sword Commentary object'
        self.objectTypeString = 'e-Sword-Commentary'

        # Now we can set our object variables
        self.sourceFolder, self.sourceFilename, self.encoding = sourceFolder, givenFilename, encoding
        self.sourceFilepath =  os.path.join( self.sourceFolder, self.sourceFilename )

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( f"ESwordCommentary: File {self.sourceFilepath!r} is unreadable" )

        filenameBits = os.path.splitext( self.sourceFilename )
        self.name = filenameBits[0]
        self.fileExtension = filenameBits[1]
        self.tableNames = ('Books','Chapters','Verses') if self.fileExtension.upper()=='.CMTX' else ('BookCommentary','ChapterCommentary','VerseCommentary')

        self.preloaded = self.preloadDone = False
        self.encrypted = self.unreadable = False
    # end of ESwordCommentary.__init__


    def preload( self ) -> None:
        """
        Load the commentary details out of the SQLite3 database.
        """
        fnPrint( DEBUGGING_THIS_MODULE, "ESwordCommentary.preload()…" )
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Preloading {self.sourceFilepath}…" )

        if self.fileExtension.upper() not in FILENAME_ENDINGS_TO_ACCEPT:
            logging.critical( f"{self.sourceFilename} doesn't appear to be a e-Sword commentary file" )

        # First get the settings
        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['e-Sword-Commentary'] = {}
        try:
            row = self._queryRows( 'select * from Details', rowFactory=sqlite3.Row )[0]
            for key in row.keys():
                self.suppliedMetadata['e-Sword-Commentary'][key] = row[key]
            self.encrypted = 'encryption' in self.suppliedMetadata['e-Sword-Commentary'] \
                            or bool( self._queryRows( "select name from sqlite_master where type='table' and name='sqliteplus_license'" ) )
            if self.encrypted:
                logging.critical( f"{self.sourceFilename} seems to be an encrypted e-Sword module" )
        except (sqlite3.DatabaseError, IndexError) as err: # e.g., an empty file
            logging.critical( f"ESwordCommentary: Unable to read {self.sourceFilename} details: {err}" )
            self.unreadable = True

        self.BibleOrganisationalSystem = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )
        self.preloaded = self.preloadDone = True
    # end of ESwordCommentary.preload


    def _queryRows( self, sql:str, parameters:tuple=(), rowFactory=None ) -> list:
        """
        Open the database read-only, run the query, and close it again.
        """
        connection = sqlite3.connect( f'{Path(self.sourceFilepath).resolve().as_uri()}?mode=ro', uri=True )
        try:
            if rowFactory is not None: connection.row_factory = rowFactory
            return connection.execute( sql, parameters ).fetchall()
        finally: connection.close()
    # end of ESwordCommentary._queryRows


    def _queryTables( self, bookNumber:int|None=None ) -> tuple[list,list,list]:
        """
        Get the rows of the book, chapter, and verse comment tables
            (for all books, or for the given book number).
        """
        results = []
        for tableName in self.tableNames:
            sql, parameters = f'select * from {tableName}', ()
            if bookNumber is not None: sql, parameters = f'{sql} where Book=?', (bookNumber,)
            try: results.append( self._queryRows( sql, parameters ) )
            except sqlite3.OperationalError as err: # e.g., a missing table
                logging.warning( f"ESwordCommentary: Unable to read {self.sourceFilename} {tableName} table: {err}" )
                results.append( [] )
        return tuple( results )
    # end of ESwordCommentary._queryTables


    def _getTheWordLine( self, line, where:str ) -> str:
        """
        Convert a comment (RTF, HTML, or plain text) into theWord tags.
        """
        if not isinstance( line, str ):
            try: line = line.decode( 'utf-8' )
            except (AttributeError, UnicodeDecodeError):
                logging.critical( f"ESwordCommentary: Unable to decode {self.sourceFilename} comment for {where} {line!r}" )
                return ''
        if '<span ' in line or '<p ' in line or '<p>' in line: # It seems to be HTML which the theWord reader mostly handles
            return line.replace( '\r', '' ).replace( '\n', '<br>' )
        line = ESWORD_LINK_REFERENCE_RE.sub( r'\1 \2', line ) # e.g., Gen_1:1 (a link) -> Gen 1:1
        line = eSwordRTFToTheWord( line.replace( '\r', '' ).replace( '\n', ' ' ) )
        line = re.sub( r'<CM>(?:\s*<C[MLI]>)+', '<CM>', line ) # Blank lines between paragraphs are just for spacing
        return re.sub( r'^(?:\s*<C[MLI]>)+|(?:<C[MLI]>\s*)+$', '', line ).strip()
    # end of ESwordCommentary._getTheWordLine


    def _makeBook( self, BBB:BookCode, bookRows, chapterRows, verseRows ) -> BibleBook|None:
        """
        Make a book from the given database rows.
        Returns None if there were no comments.
        """
        from BibleOrgSys.Formats.theWordBible import handleRTFLine

        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'e-Sword Commentary Book object'
        thisBook.objectTypeString = 'e-Sword-Commentary'
        ourGlobals = { 'haveParagraph':False }
        haveLines = False

        for row in bookRows: # Book comments go into the introduction
            for isHeading, text in theWordToUSFMParagraphs( self._getTheWordLine( row[-1], f'{BBB} book' ) ):
                thisBook.addLine( 'is1' if isHeading else 'ip', text )
                haveLines = True

        chapterComments, verseComments = {}, {}
        for row in chapterRows:
            try: chapterComments[int(row[1])] = row[-1]
            except (TypeError, ValueError): logging.error( f"ESwordCommentary: Ignored {BBB} chapter {row[1]!r} comment" ); countNotKept( 'comments with a bad reference' )
        for row in verseRows:
            try: CB, CE, VB, VE = (int(number) for number in row[1:5])
            except (TypeError, ValueError):
                logging.error( f"ESwordCommentary: Ignored {BBB} comment with a bad reference {row[1:5]}" ); countNotKept( 'comments with a bad reference' ); continue
            if VB == 0: chapterComments.setdefault( CB, row[-1] ); continue # Seems to be a chapter comment
            if CE != CB:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"ESwordCommentary: {self.sourceFilename} {BBB} {CB}:{VB}–{CE}:{VE} comment is only kept as {CB}:{VB}" )
                countNotKept( 'ends of verse ranges (for comments that go into another chapter)' )
            verseComments.setdefault( CB, [] ).append( (VB, f'{VB}-{VE}' if CE==CB and VE>VB else str(VB), row[-1]) )

        for C in sorted( set(chapterComments) | set(verseComments) ):
            thisBook.addLine( 'c', str(C) )
            ourGlobals['chapterAdded'] = (id(thisBook),C) # So that the theWord reader doesn't add it again
            haveLines = True
            if C in chapterComments:
                for isHeading, text in theWordToUSFMParagraphs( self._getTheWordLine( chapterComments[C], f'{BBB} {C}' ) ):
                    thisBook.addLine( 's1' if isHeading else 'p', text )
            for _VB, VText, comment in sorted( verseComments.get( C, [] ) ):
                line = self._getTheWordLine( comment, f'{BBB} {C}:{VText}' )
                if not line: continue
                ourGlobals['haveParagraph'] = 'CM' # Each comment starts a new paragraph
                handleRTFLine( self.name, BBB, C, VText, line, thisBook, ourGlobals ) # VText is a string, e.g., '1-25' for a range
        return thisBook if haveLines else None
    # end of ESwordCommentary._makeBook


    def load( self ) -> None:
        """
        Load all the books out of the SQLite3 database.
        """
        fnPrint( DEBUGGING_THIS_MODULE, "ESwordCommentary.load()…" )
        if not self.preloadDone: self.preload()
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )

        if self.encrypted:
            logging.critical( f"ESwordCommentary: Unable to read the encrypted comments in {self.sourceFilename}" )
        elif not self.unreadable:
            allRows, ignoredBooks = {}, set()
            for tableIndex, rows in enumerate( self._queryTables() ):
                for row in rows:
                    try: bookNumber = int(row[0])
                    except (TypeError, ValueError): bookNumber = None
                    if not bookNumber or not 1 <= bookNumber <= 66: ignoredBooks.add( row[0] ); countNotKept( 'comments on books with unknown numbers' ); continue
                    allRows.setdefault( bookNumber, ([],[],[]) )[tableIndex].append( row )
            if ignoredBooks:
                logging.warning( f"ESwordCommentary.load: Ignored {self.sourceFilename} books numbered {sorted( ignoredBooks, key=str )}" )
            for bookNumber in sorted( allRows ):
                BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( bookNumber )
                thisBook = self._makeBook( BBB, *allRows[bookNumber] )
                if thisBook is not None: self.stashBook( thisBook )

        self.applySuppliedMetadata( 'e-Sword-Commentary' ) # Copy some to self.settingsDict
        self.doPostLoadProcessing()
    # end of ESwordCommentary.load


    def loadBook( self, BBB:BookCode ) -> None:
        """
        Load the requested book out of the SQLite3 database.
        """
        fnPrint( DEBUGGING_THIS_MODULE, f"ESwordCommentary.loadBook( {BBB} )" )
        if not self.preloadDone: self.preload()
        if BBB in self.books:
            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BBB} is already loaded -- returning" )
            return # Already loaded
        if BBB in self.triedLoadingBook:
            logging.warning( f"We had already tried loading e-Sword commentary {BBB} for {self.name}" )
            return # We've already attempted to load this book
        self.triedLoadingBook[BBB] = True
        self.bookNeedsReloading[BBB] = False
        if self.encrypted or self.unreadable:
            if self.encrypted: logging.critical( f"ESwordCommentary: Unable to read the encrypted comments in {self.sourceFilename}" )
            return
        nBBB = bos_books_codes_py.get_reference_number( BBB )
        thisBook = self._makeBook( BBB, *self._queryTables( nBBB ) )
        if thisBook is not None: self.stashBook( thisBook )
    # end of ESwordCommentary.loadBook
# end of ESwordCommentary class



ESWORD_LINK_REFERENCE_RE = re.compile( r'\b([1-3]?[A-Z][a-z]{1,2})_(\d{1,3}:\d)' ) # e-Sword links are like Gen_1:1 or Gen_1:1-3
THEWORD_PARAGRAPH_SPLIT_RE = re.compile( r'(<TS\d?>.*?<Ts\d?>)|<C[MLI]>' )
THEWORD_TO_USFM_INLINE_TAGS = ( ('<FI>','\\add '), ('<Fi>','\\add*'), ('<b>','\\bd '), ('</b>','\\bd*'), ('<i>','\\it '), ('</i>','\\it*'),
                                ('<sup>','\\sup '), ('</sup>','\\sup*'), ('<font size=-1>','\\sc '), ('</font>','\\sc*'), )

def theWordToUSFMParagraphs( line:str ) -> list[tuple[bool,str]]:
    """
    Split a theWord line (as converted from an e-Sword comment) into paragraphs
        and convert its formatting tags into USFM character markers.
    Returns a list of (isHeading, text) tuples.
    """
    paragraphs = []
    for part in THEWORD_PARAGRAPH_SPLIT_RE.split( line ):
        if not part or not part.strip(): continue
        isHeading = part.startswith( '<TS' )
        if isHeading: part = re.sub( r'</?T[Ss]\d?>', '', part )
        for tag, marker in THEWORD_TO_USFM_INLINE_TAGS: part = part.replace( tag, marker )
        part = html.unescape( removeAndCountTags( part ) ) # Remove any other tags
        part = ' '.join( part.split() )
        if part: paragraphs.append( (isHeading, part) )
    return paragraphs
# end of theWordToUSFMParagraphs



ESWORD_BOOK_ABBREVIATIONS = ( # As used in e-Sword links, e.g., Gen_1:1 (for book numbers 1-66)
    'Gen','Exo','Lev','Num','Deu','Jos','Jdg','Rth','1Sa','2Sa','1Ki','2Ki','1Ch','2Ch','Ezr','Neh','Est','Job','Psa','Pro',
    'Ecc','Son','Isa','Jer','Lam','Eze','Dan','Hos','Joe','Amo','Oba','Jon','Mic','Nah','Hab','Zep','Hag','Zec','Mal',
    'Mat','Mar','Luk','Joh','Act','Rom','1Co','2Co','Gal','Eph','Php','Col','1Th','2Th','1Ti','2Ti','Tit','Phm','Heb',
    'Jas','1Pe','2Pe','1Jn','2Jn','3Jn','Jud','Rev' )
assert len(ESWORD_BOOK_ABBREVIATIONS) == 66
THEWORD_XREF_TAG_RE = re.compile( r'<RX (\d+)\.(\d+)\.(\d+)(?:-(\d+))?>' )
HEADING_MARKERS_RE = re.compile( r'(?:s\d?|ms\d?|mr|sr|r|d|sp|qa|cd|mte\d?)' )
INTRO_HEADING_MARKERS_RE = re.compile( r'(?:imt\d?|imte\d?|is\d?|iot)' )
NOTE_ANCHOR_WORD_RE = re.compile( r"\w[\w’'-]*" )


def eSwordNoteToRTF( BBB:BookCode, C:str, V:str, extra, anchorText:str, ourGlobals:dict ) -> str:
    """
    Convert a BOS footnote, endnote or cross-reference into e-Sword commentary RTF,
        starting with the word that it follows (in bold) if there is one.
    Cross-references become e-Sword links, e.g., \\cf11\\ul Gen_1:1\\cf0\\ulnone,
        if we can understand them.
    """
    from usfm_markers_py import remove_usfm_character_field
    from BibleOrgSys.Formats.theWordBible import theWordAdjustLine, theWordXrefTags, USFM_LEFTOVER_MARKER_RE

    noteText = extra.getText()
    if extra.getType() == 'xr':
        content = noteText.split( None, 1 )[1] if ' ' in noteText.strip() else '' # Remove the caller
        for marker in ('xo','xop',): # Don't need the origin reference
            content = remove_usfm_character_field( marker, content, closed_flag=None )
        refText = ' '.join( USFM_LEFTOVER_MARKER_RE.sub( ' ', content ).split() )
        tags = theWordXrefTags( refText, BBB, ourGlobals['bookNameMap'] ) if refText else None
        if tags:
            body = '; '.join( f"\\cf11\\ul {ESWORD_BOOK_ABBREVIATIONS[int(match.group(1))-1]}_{match.group(2)}:{match.group(3)}{'-'+match.group(4) if match.group(4) else ''}\\cf0\\ulnone "
                                for match in THEWORD_XREF_TAG_RE.finditer( tags ) ).rstrip()
        else: body = rtfEscapeText( refText )
    else: # footnote or endnote
        noteText = re.sub( r'\\x(?:o|op|t|ta|q|k|ot|nt|dc)\*? ?', '', noteText ) # e.g., a cross-reference inside the footnote (keep the text)
        theWordLine = theWordAdjustLine( BBB, C, V, f'\\f {noteText}\\f*', ourGlobals )
        body = theWordLineToESwordRTF( theWordLine.replace( '<RF>', '' ).replace( '<Rf>', '' ), ourGlobals )
    if not body: return ''

    # Find the word that the note follows (if any)
    prefix = re.sub( r'\|[^\\]*', '', anchorText[:extra.getIndex()] ) # Remove any word attributes, e.g., |strong="H3320"
    words = NOTE_ANCHOR_WORD_RE.findall( USFM_LEFTOVER_MARKER_RE.sub( '', prefix ) )
    return f'\\b {rtfEscapeText(words[-1])}\\b0  {body}' if words else body
# end of eSwordNoteToRTF


def composeESwordCommentaryBook( BibleObject, BBB:BookCode, includeText:bool, ourGlobals:dict ) -> tuple[str,dict[int,str],dict[tuple[int,int],tuple[int,str]]]:
    """
    Compose the e-Sword commentary RTF for one book:
        the book introduction (and any notes in it),
        any notes before the first verse of each chapter (e.g., on a Psalm title),
        and the footnotes and cross-references for each verse.
    If includeText is set (e.g., for a commentary), the other text is also included,
        i.e., the text before the first verse of a chapter, and the text of each verse.

    Returns the book comments, a dictionary of chapter comments (by chapter number),
        and a dictionary of verse comments (by (chapter number, first verse number)) containing (last verse number, comments).
    """
    from usfm_markers_py import USFM_ALL_INTRODUCTION_MARKERS, is_newline_marker
    from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
    from BibleOrgSys.Formats.theWordBible import theWordAdjustLine

    collected = {} # Keys are ('B',), ('C',C), or ('V',C,V)
    C = V = None # Book introduction until we get a chapter number
    for entry in BibleObject.books[BBB]._processedLines:
        marker = entry.getMarker()
        if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS: continue
        if marker == 'c':
            match = re.match( r'\d+', entry.getCleanText().strip() )
            C, V = (int(match.group()) if match else None), None
            if C is None: logging.error( f"composeESwordCommentaryBook: Ignored {BBB} chapter {entry.getCleanText()!r}" )
            continue
        if marker == 'v':
            V = entry.getCleanText().strip()
            continue
        if C is None and marker not in USFM_ALL_INTRODUCTION_MARKERS: continue # e.g., id, h, toc1, mt1 lines
        key = ('B',) if C is None else ('C',C) if V is None else ('V',C,V)
        stored = collected.setdefault( key, {'paragraphs':[], 'notes':[]} )
        paragraphs = stored['paragraphs']
        text, extras = removeMilestonesAndAttributes( entry.getAdjustedText() or '', entry.getExtras() )
        strC, strV = str(C if C is not None else -1), V or '0'

        if key == ('B',) or includeText:
            theWordText = theWordAdjustLine( BBB, strC, strV, text, ourGlobals ) if text else ''
            if key == ('B',): # Each introduction line is a paragraph
                if theWordText:
                    paragraphs.append( f'<TS>{theWordText}<Ts>' if INTRO_HEADING_MARKERS_RE.fullmatch( marker ) else theWordText )
            elif marker in ('v~','p~'):
                if not paragraphs: paragraphs.append( '' )
                paragraphs[-1] = f'{paragraphs[-1]} {theWordText}'.strip()
            elif HEADING_MARKERS_RE.fullmatch( marker ):
                if theWordText: paragraphs.extend( (f'<TS>{theWordText}<Ts>', '') )
            elif is_newline_marker( marker ):
                paragraphs.append( theWordText )

        for extra in extras or ():
            if extra.getType() in ('fn','en','xr'):
                noteRTF = eSwordNoteToRTF( BBB, strC, strV, extra, text, ourGlobals )
                if noteRTF: stored['notes'].append( noteRTF )

    bookComments, chapterComments, verseComments = '', {}, {}
    for key, stored in collected.items():
        textRTF = theWordLineToESwordRTF( '<CM>'.join( paragraph for paragraph in stored['paragraphs'] if paragraph.strip() ), ourGlobals )
        comments = '\\par '.join( part for part in [textRTF] + stored['notes'] if part )
        if not comments: continue
        if key[0] == 'B': bookComments = comments
        elif key[0] == 'C': chapterComments[key[1]] = comments
        else:
            match = re.match( r'(\d+)[a-z]?(?:[-–](\d+))?', key[2] )
            if not match:
                logging.error( f"composeESwordCommentaryBook: Ignored {BBB} {key[1]}:{key[2]} comments (bad verse number)" ); continue
            V1 = int( match.group(1) )
            V2 = max( V1, int(match.group(2)) ) if match.group(2) else V1
            if (key[1],V1) in verseComments: # e.g., from verses 3a and 3b
                lastV, previousComments = verseComments[(key[1],V1)]
                verseComments[(key[1],V1)] = (max(lastV,V2), f'{previousComments}\\par {comments}')
            else: verseComments[(key[1],V1)] = (V2, comments)
    return bookComments, chapterComments, verseComments
# end of composeESwordCommentaryBook



def createESwordCommentaryModule( self, outputFolder, controlDict ) -> bool:
    """
    Create a SQLite3 database commentary module (.cmtx) for the Windows program e-Sword.

    self here is a Bible object with _processedLines.

    For a Bible, this makes a companion notes module for the e-Sword Bible module
        (which can't contain them) with the book introductions, footnotes, and cross-references.
    For a commentary (e.g., one loaded from an e-Sword commentary module), the text is included as well.

    Nothing is written if there's nothing to put in the module.
    A zipped copy of the module is also made.
    """
    import zipfile
    from BibleOrgSys.Formats.theWordBible import makeTheWordBookNameMap

    fnPrint( DEBUGGING_THIS_MODULE, f"createESwordCommentaryModule( {outputFolder}, {controlDict} )" )
    includeText = 'commentary' in self.objectTypeString.lower()
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Exporting to e-Sword commentary format{'' if includeText else ' (notes only)'}…" )
    ourGlobals = { 'unhandledMarkers':set(), 'bookNameMap':makeTheWordBookNameMap( self ) }

    bookRows, chapterRows, verseRows, ignoredBooks = [], [], [], []
    for BBB in self.books:
        nBBB = bos_books_codes_py.get_reference_number( BBB )
        if not nBBB or not 1 <= nBBB <= 66: ignoredBooks.append( BBB ); continue # e-Sword commentaries only have the 66 books
        bookComments, chapterComments, verseComments = composeESwordCommentaryBook( self, BBB, includeText, ourGlobals )
        if bookComments: bookRows.append( (nBBB, bookComments) )
        chapterRows.extend( (nBBB, C, comments) for C, comments in chapterComments.items() )
        verseRows.extend( (nBBB, C, C, V1, V2, comments) for (C,V1), (V2,comments) in verseComments.items() )
    if ignoredBooks:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"createESwordCommentaryModule: Ignored books {ignoredBooks} (not in e-Sword)" )
    if not bookRows and not chapterRows and not verseRows:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  createESwordCommentaryModule: Nothing to write" )
        return True

    # Choose a filename -- the original one if we're re-exporting an e-Sword commentary
    sourceStem = os.path.splitext( self.sourceFilename )[0] if self.sourceFilename else ''
    if 'e-SwordCommentaryOutputFilename' in controlDict: filename = controlDict['e-SwordCommentaryOutputFilename']
    else:
        if sourceStem and self.sourceFilename.lower().endswith( ('.bblx','.cmtx','.cmti') ): filename = sourceStem
        else: filename = self.abbreviation or self.shortName or self.name or sourceStem or 'export'
        if not includeText: filename = f'{filename} Notes'
    if not filename.lower().endswith( '.cmtx' ): filename += '.cmtx'
    filename = BibleOrgSysGlobals.makeSafeFilename( filename )
    filepath = os.path.join( outputFolder, filename )
    if os.path.exists( filepath ): os.remove( filepath )
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  createESwordCommentaryModule: Writing {filepath!r}…" )

    # Work out the module details
    def getText( *values ) -> str|None:
        """ Return the first non-blank string (on one line), else None. """
        for value in values:
            if value and isinstance( value, str ):
                value = ' '.join( value.split() )
                if value == self.sourceFilename: value = sourceStem # Rather than, e.g., 'eng-web_usfx.xml'
                if value: return value
        return None
    title = getText( self.getSetting('Title'), self.getSetting('FullName'), self.name, self.shortName, self.abbreviation, sourceStem, self.getAName() ) or 'export'
    description = getText( self.getSetting('Description'), self.getSetting('description'), title )
    abbreviation = getText( self.abbreviation, self.getSetting('Abbreviation'), self.getSetting('WorkAbbreviation'), self.shortName, sourceStem, self.getAName() ) or title
    comments = self.getSetting( 'Comments' )
    if includeText:
        if comments and isinstance( comments, str ) and not re.search( r'\\[a-z]', comments ): comments = rtfEscapeText( comments ) # It's not already RTF
    else:
        description, abbreviation = f'{description} Notes', f'{abbreviation} Notes'
        comments = rtfEscapeText( f'Book introductions, footnotes and cross-references from {title}.' )
    try: version = int( self.getSetting( 'Version' ) )
    except (TypeError, ValueError): version = 1

    connection = sqlite3.connect( filepath )
    cursor = connection.cursor()
    # These are the tables (and indexes) found in real (unencrypted) e-Sword commentary modules
    cursor.execute( 'CREATE TABLE Details(Description NVARCHAR(255), Abbreviation NVARCHAR(50), Comments TEXT, Version INT)' )
    cursor.execute( 'INSERT INTO Details VALUES(?,?,?,?)', (description, abbreviation, comments, version) )
    cursor.execute( 'CREATE TABLE Books(Book INT, Comments TEXT)' )
    cursor.execute( 'CREATE TABLE Chapters(Book INT, Chapter INT, Comments TEXT)' )
    cursor.execute( 'CREATE TABLE Verses(Book INT, ChapterBegin INT, ChapterEnd INT, VerseBegin INT, VerseEnd INT, Comments TEXT)' )
    cursor.executemany( 'INSERT INTO Books VALUES(?,?)', sorted( bookRows ) )
    cursor.executemany( 'INSERT INTO Chapters VALUES(?,?,?)', sorted( chapterRows ) )
    cursor.executemany( 'INSERT INTO Verses VALUES(?,?,?,?,?,?)', sorted( verseRows ) )
    cursor.execute( 'CREATE INDEX BookIndex ON Books (Book)' )
    cursor.execute( 'CREATE INDEX BookChapterIndex ON Chapters (Book, Chapter)' )
    cursor.execute( 'CREATE INDEX BookChapterVerseIndex ON Verses (Book, ChapterBegin, VerseBegin)' )
    connection.commit()
    connection.close()

    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  createESwordCommentaryModule: Wrote {len(bookRows)} book, {len(chapterRows)} chapter, and {len(verseRows)} verse comments to {filename}" )
    if ourGlobals['unhandledMarkers']:
        logging.warning( f"createESwordCommentaryModule: Unhandled markers were {ourGlobals['unhandledMarkers']}" )

    # Now create a zipped version
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} e-Sword commentary file…" )
    with zipfile.ZipFile( filepath+'.zip', 'w', compression=zipfile.ZIP_DEFLATED ) as zf:
        zf.write( filepath, filename )

    vPrint( 'Info', DEBUGGING_THIS_MODULE, "  createESwordCommentaryModule finished successfully." )
    return True
# end of createESwordCommentaryModule



def testeSwC( indexString, eSwCfolder, eSwCfilename ) -> None:
    """
    Crudely demonstrate the e-Sword Bible commentary class
    """
    from BibleOrgSys.Reference import VerseReferences
    #BiblesFolderpath = Path( '/srv/Bibles/' )
    #testFolder = Path( '/srv/Bibles/e-Sword modules/' ) # Must be the same as below

    #TUBfolder = os.path.join( eSwCfolder, eSwCfilename )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Demonstrating the e-Sword Bible class {indexString}…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder is {eSwCfolder!r} {eSwCfilename!r}" )
    eSwC = ESwordCommentary( eSwCfolder, eSwCfilename )
    eSwC.preload()
    #eSwC.load() # Load and process the file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "testeSwC1:", eSwC ) # Just print a summary
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, eSwC.suppliedMetadata['e-Sword-Commentary'] )
    if eSwC is not None:
        if BibleOrgSysGlobals.strictCheckingFlag: eSwC.check()
        for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                            ('OT','DAN','1','21'),
                            ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                            ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
            (t, b, c, v) = reference
            if t=='OT' and len(eSwC)==27: continue # Don't bother with OT references if it's only a NT
            if t=='NT' and len(eSwC)==39: continue # Don't bother with NT references if it's only a OT
            if t=='DC' and len(eSwC)<=66: continue # Don't bother with DC references if it's too small
            svk = VerseReferences.SimpleVerseKey( b, c, v )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
            try:
                shortText, verseText = svk.getShortText(), eSwC.getVerseText( svk )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, shortText, verseText )
            except KeyError:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, "not found!!!" )

        eSwC.discover() # Just to test this

        if 0:# Now export the Bible and compare the round trip
            eSwC.toESword()
            #doaResults = eSwC.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
            if BibleOrgSysGlobals.strictCheckingFlag: # Now compare the original and the derived USX XML files
                outputFolder = "BOSOutputFiles/BOS_e-Sword_Reexport/"
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nComparing original and re-exported e-Sword files…" )
                result = BibleOrgSysGlobals.fileCompare( eSwCfilename, eSwCfilename, eSwCfolder, outputFolder )
                if BibleOrgSysGlobals.debugFlag:
                    if not result: assert False, "We want to stop here"
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "testeSwC2:", eSwC ) # Just print a summary
# end of testeSwC


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordTest/' )
        result1 = ESwordCommentaryFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA1", result1 )
        result2 = ESwordCommentaryFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA2", result2 )
        result3 = ESwordCommentaryFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA3", result3 )


    if 1: # individual module
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordTest/' )
        filename = 'comentario_exegetico_al_texto_griego_nt_samuel_perez_millos.cmti'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSwC B/ Trying {filename}" )
        testeSwC( 'B', testFolder, filename )


    if 1: # individual modules in the same test folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordTest/' )
        names = ('King James Bible Pure Cambridge Edition','KJ3.JayPGreen','Wycliffe_New_Testament(1385)',)
        for j, name in enumerate( names):
            indexString = 'C' + str( j+1 )
            fullname = name + '.cmtx'
            if os.path.exists( os.path.join( testFolder, fullname ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {fullname}" )
                testeSwC( indexString, testFolder, fullname )
                break
            else:
                logging.error( f"{indexString} File '{fullname}' doesn't exist in folder '{testFolder}'" )


    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # individual modules in the same test folder
        testFolder = BiblesFolderpath.joinpath( 'e-Sword modules/Commentaries/' )
        names = ('darby(2)','clarke(2)','Darby-John-Synopsis-of-the-New-Testament',)
        for j, name in enumerate( names):
            indexString = 'D' + str( j+1 )
            fullname = name + '.cmtx'
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {fullname}" )
            testeSwC( indexString, testFolder, fullname )
            break

    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # all discovered modules in the test folder
        testFolder = BiblesFolderpath.joinpath( 'e-Sword modules/Commentaries/' ) # Put your test folder here

        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ) and somepath.endswith('.cmtx'):
                foundFiles.append( something )
                break

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [('G'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( testeSwC, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFile in enumerate( sorted( foundFiles ) ):
                indexString = 'G' + str( j+1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {someFile}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testeSwC( indexString, testFolder, someFile )
                #break # only do the first one…temp
# end of ESwordCommentary.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordTest/' )
        result1 = ESwordCommentaryFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA1", result1 )
        result2 = ESwordCommentaryFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA2", result2 )
        result3 = ESwordCommentaryFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "TestA3", result3 )


    if 1: # individual module
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordTest/' )
        filename = 'comentario_exegetico_al_texto_griego_nt_samuel_perez_millos.cmti'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSwC B/ Trying {filename}" )
        testeSwC( 'B', testFolder, filename )


    if 1: # individual modules in the same test folder
        testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordTest/' )
        names = ('King James Bible Pure Cambridge Edition','KJ3.JayPGreen','Wycliffe_New_Testament(1385)',)
        for j, name in enumerate( names):
            indexString = 'C' + str( j+1 )
            fullname = name + '.cmtx'
            if os.path.exists( os.path.join( testFolder, fullname ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {fullname}" )
                testeSwC( indexString, testFolder, fullname )
            else:
                logging.error( f"{indexString} File '{fullname}' doesn't exist in folder '{testFolder}'" )


    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # individual modules in the same test folder
        testFolder = BiblesFolderpath.joinpath( 'e-Sword modules/Commentaries/' )
        names = ('darby(2)','clarke(2)','Darby-John-Synopsis-of-the-New-Testament',)
        for j, name in enumerate( names):
            indexString = 'D' + str( j+1 )
            fullname = name + '.cmtx'
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {fullname}" )
            testeSwC( indexString, testFolder, fullname )


    #if 0: # individual modules in the output folder
        #testFolder = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_e-SwordExport/' )
        #names = ("Matigsalug",)
        #for j, name in enumerate( names):
            #indexString = 'E' + str( j+1 )
            #fullname = name + '.cmtx'
            #pathname = os.path.join( testFolder, fullname )
            #if os.path.exists( pathname ):
                #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {fullname}" )
                #testeSwC( indexString, testFolder, fullname )


    #if 0: # all discovered modules in the test folder
        #testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'e-SwordRoundtripTestFiles/' )
        #foundFolders, foundFiles = [], []
        #for something in os.listdir( testFolder ):
            #somepath = os.path.join( testFolder, something )
            #if os.path.isdir( somepath ): foundFolders.append( something )
            #elif os.path.isfile( somepath ) and somepath.endswith('.bblx'):
                #if something != 'acc.bblx': # has a corrupted file it seems
                    #foundFiles.append( something )

        #if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            #parameters = [('E'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            #BibleOrgSysGlobals.alreadyMultiprocessing = True
            #with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                #results = pool.map( testeSwC, parameters ) # have the pool do our loads
                #assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            #BibleOrgSysGlobals.alreadyMultiprocessing = False
        #else: # Just single threaded
            #for j, someFile in enumerate( sorted( foundFiles ) ):
                #indexString = 'E' + str( j+1 )
                #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {someFile}" )
                ##myTestFolder = os.path.join( testFolder, someFolder+'/' )
                #testeSwC( indexString, testFolder, someFile )
                ##break # only do the first one…temp

    BiblesFolderpath = Path( '/srv/Bibles/' )
    if 1: # all discovered modules in the test folder
        testFolder = BiblesFolderpath.joinpath( 'e-Sword modules/Commentaries/' ) # Put your test folder here

        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ) and somepath.endswith('.cmtx'): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [('G'+str(j+1),testFolder,filename) for j,filename in enumerate(sorted(foundFiles))]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.starmap( testeSwC, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFile in enumerate( sorted( foundFiles ) ):
                indexString = 'G' + str( j+1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\neSw {indexString}/ Trying {someFile}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testeSwC( indexString, testFolder, someFile )
                #break # only do the first one…temp
# end of ESwordCommentary.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of ESwordCommentary.py
