#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# DrupalBible.py
#
# Module handling DrupalBible Bible files
#
# Copyright (C) 2013-2020 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading DrupalBible Bible files.


http://drupalbible.org/node/47

http://drupalbible.mikelee.idv.tw/?q=node/27


e.g.,
    *Bible
    #shortname fullname language
    KJaV1|King James(en)|en

    *Chapter
    #book,fullname,shortname,chap-count
    GEN|Genesis|GEN|50
    EXO|Exodus|EXO|40
    LEV|Leviticus|LEV|27
    NUM|Numbers|NUM|36
    …
    JUD|Jude|JUD|1
    REV|Revelation|REV|22

    *Context
    #Book,Chapter,Verse,LineMark,Context
    GEN|1|1||In the beginning God created the heaven and the earth.
    GEN|1|2||And the earth was without form, and void; and darkness [was] upon the face of the deep. And the Spirit of God moved upon the face of the waters.
    GEN|1|3||And God said, Let there be light: and there was light.
    GEN|1|4||And God saw the light, that [it was] good: and God divided the light from the darkness.
    GEN|1|5||And God called the light Day, and the darkness he called Night. And the evening and the morning were the first day.
    …
    PS|2|12||Kiss the Son, lest he be angry, and ye perish [from] the way, when his wrath is kindled but a little. Blessed [are] all they that put their trust in him.
    PS|3|1||<A Psalm of David, when he fled from Absalom his son.> LORD, how are they increased that trouble me! many [are] they that rise up against me.
    PS|3|2||Many [there be] which say of my soul, [There is] no help for him in God. Selah.
    …
    ROM|16|26||But now is made manifest, and by the scriptures of the prophets, according to the commandment of the everlasting God, made known to all nations for the obedience of faith:
    ROM|16|27||To God only wise, [be] glory through Jesus Christ for ever. Amen. <Written to the Romans from Corinthus, [and sent] by Phebe servant of the church at Cenchrea.>
    1CO|1|1||Paul, called [to be] an apostle of Jesus Christ through the will of God, and Sosthenes [our] brother,
    …
    REV|22|19||And if any man shall take away from the words of the book of this prophecy, God shall take away his part out of the book of life, and out of the holy city, and [from] the things which are written in this book.
    REV|22|20||He which testifieth these things saith, Surely I come quickly. Amen. Even so, come, Lord Jesus.
    REV|22|21||The grace of our Lord Jesus Christ [be] with you all. Amen.

Limitations:
    Only checked one one file so far kjv.bc
    <…> were converted to \\it …\\it* (Psalms and signatures to Paul's letters.)
    Need to do Bible books codes properly -- current implementation is just a hack
"""
from pathlib import Path
import logging
import os
import multiprocessing
import re
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKept
from BibleOrgSys.Bible import Bible, BibleBook
import bos_books_codes_py
from BibleOrgSys.Internals.InlineMarkup import USFM_TABLE_CELL_RE, removeMilestonesAndAttributes, removeOptionalLineBreaks, advancePrechapterV
from BibleOrgSys.Internals.ExportHelpers import joinLetteredVerses
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BookCode import BookCode
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_ALL_INTRODUCTION_MARKERS, USFM_PRECHAPTER_MARKERS, USFM_BIBLE_PARAGRAPH_MARKERS
from BibleOrgSys.Formats.VPLBible import guessBookCode


LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "DrupalBible"
PROGRAM_NAME = "DrupalBible Bible format handler"
PROGRAM_VERSION = '0.16'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False

logger = logging.getLogger( SHORT_PROGRAM_NAME )


filenameEndingsToAccept = ('.BC','.TXT') # Must be UPPERCASE



def DrupalBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | DrupalBible | int | None':
    """
    Given a folder, search for DrupalBible Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one DrupalBible Bible is found,
        returns the loaded DrupalBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"DrupalBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"DrupalBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"DrupalBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" DrupalBibleFileCheck: Looking for files in given {givenFolderName}" )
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
            if somethingUpperExt in filenameEndingsToAccept:
                foundFiles.append( something )

    # See if there's an DrupalBible project here in this given folder
    numFound = 0
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        if thisFilename.lower().endswith( ('.bc','.txt') ):
            if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                firstLine = BibleOrgSysGlobals.peekIntoFile( thisFilename, givenFolderName )
                if firstLine is None: continue # seems we couldn't decode the file
                if ( not firstLine.startswith( '\ufeff*Bible' ) ) and ( not firstLine.startswith( "*Bible" ) ):
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"DrupalBible (unexpected) first line was {thisFilename!r} in {firstLine}" )
                    continue
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "DrupalBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            uB = DrupalBible( givenFolderName, lastFilenameFound )
            if autoLoadBooks: uB.load() # Load and process the file
            return uB
        return numFound

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"DrupalBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    DrupalBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                    if somethingUpperExt in filenameEndingsToAccept:
                        foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder

        # See if there's an DrupalBible project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            if thisFilename.lower().endswith( ('.bc','.txt') ):
                if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                    firstLine = BibleOrgSysGlobals.peekIntoFile( thisFilename, tryFolderName )
                    if firstLine is None: continue # seems we couldn't decode the file
                    if ( not firstLine.startswith( '\ufeff*Bible' ) ) and ( not firstLine.startswith( "*Bible" ) ):
                        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"DrupalBible (unexpected) first line was {thisFilename!r} in {firstLine}" )
                        continue
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BFC_here", repr(tryFolderName), repr(thisFilename) )
                foundProjects.append( (tryFolderName, thisFilename,) )
                lastFilenameFound = thisFilename
                numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "DrupalBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            uB = DrupalBible( foundProjects[0][0], foundProjects[0][1] )
            if autoLoadBooks: uB.load() # Load and process the file
            return uB
        return numFound
# end of DrupalBibleFileCheck



class DrupalBible( Bible ):
    """
    Class for reading, validating, and converting DrupalBible files.
    """
    def __init__( self, sourceFolder, givenName, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"DrupalBible__init__ ( {sourceFolder!r}, {givenName!r}, {encoding!r} )" )
        assert sourceFolder
        assert givenName

         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'DrupalBible Bible object'
        self.objectTypeString = 'DrupalBible'

        # Now we can set our object variables
        filename = givenName if givenName.lower().endswith( ('.bc','.txt') ) else givenName+'.bc'
        self.sourceFolder, self.givenName, self.encoding = sourceFolder, os.path.splitext( filename )[0], encoding
        self.sourceFilepath = os.path.join( self.sourceFolder, filename )

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( f"DrupalBible: File {self.sourceFilepath!r} is unreadable" )

        self.name = self.givenName
        #if self.name is None:
            #pass
    # end of DrupalBible.__init__


    def load( self ) -> None:
        """
        Load a single source file and load book elements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )

        def getBBB( bookCode:str ) -> str|None:
            try: return bos_books_codes_py.drupal_book_code_to_bos_book_code( bookCode )
            except KeyError: return guessBookCode( bookCode )
        # end of getBBB

        status = 0 # 1 = getting chapters, 2 = getting verse data
        lastLine, lineCount = '', 0
        BBB = lastBBB = None
        bookDetails = {}
        with open( self.sourceFilepath, encoding=self.encoding ) as myFile: # Automatically closes the file when done
            for line in myFile:
                lineCount += 1
                if lineCount==1:
                    if line[0]==BibleOrgSysGlobals.BOM:
                        logging.info( f"DrupalBible.load1: Detected Unicode Byte Order Marker (BOM) in {self.sourceFilepath}" )
                        line = line[1:] # Remove the UTF-16 Unicode Byte Order Marker (BOM)
                    elif line[:3] == 'ï»¿': # 0xEF,0xBB,0xBF
                        logging.info( f"DrupalBible.load2: Detected Unicode Byte Order Marker (BOM) in {self.sourceFilepath}" )
                        line = line[3:] # Remove the UTF-8 Unicode Byte Order Marker (BOM)
                if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
                if not line: continue # Just discard blank lines

                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'DB file line is "' + line + '"' )
                if line[0] == '#': continue # Just discard comment lines
                lastLine = line
                if lineCount == 1:
                    if line != '*Bible':
                        logging.warning( f"Unknown DrupalBible first line: {repr(line)}" )

                elif status == 0:
                    if line == '*Chapter': status = 1
                    else: # Get the version name details
                        bits = line.split( '|' )
                        shortName, fullName, language = bits
                        self.name = fullName

                elif status == 1:
                    if line == '*Context': status = 2
                    else: # Get the book name details
                        bits = line.split( '|' )
                        bookCode, bookFullName, bookShortName, numChapters = bits
                        BBB = getBBB( bookCode )
                        if BBB: bookDetails[BBB] = bookFullName.strip(), bookShortName, numChapters
                        else: logging.critical( f"DrupalBible.load: Skipping book because unable to determine the book code from {bookCode!r} ({bookFullName})" )

                elif status == 2: # Get the verse text
                    bits = line.split( '|', 4 )
                    bookCode, chapterNumberString, verseNumberString, lineMark, verseText = bits
                    #chapterNumber, verseNumber = int( chapterNumberString ), int( verseNumberString )
                    if lineMark: logging.warning( f"DrupalBible.load: Ignored {lineMark!r} line mark at {bookCode} {chapterNumberString}:{verseNumberString}" ); countNotKept( 'line marks' )
                    BBB = getBBB( bookCode )
                    if not BBB: continue # We already reported this above
                    if BBB != lastBBB:
                        if lastBBB is not None:
                            self.stashBook( thisBook )
                        thisBook = BibleBook( self, BBB )
                        thisBook.objectNameString = 'DrupalBible Bible Book object'
                        thisBook.objectTypeString = 'DrupalBible'
                        lastChapterNumberString = None
                        lastBBB = BBB
                    if chapterNumberString != lastChapterNumberString:
                        thisBook.addLine( 'c', chapterNumberString )
                        lastChapterNumberString = chapterNumberString
                    verseText = verseText.replace( '<', '\\it ' ).replace( '>', '\\it*' )
                    thisBook.addLine( 'v', verseNumberString + ' ' + verseText )

                else: assert False, "We want to stop here"

        # Save the final book
        if lastBBB is not None: self.stashBook( thisBook )
        self.doPostLoadProcessing()
    # end of DrupalBible.load
# end of DrupalBible class



def createDrupalBible( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Write the pseudo USFM out into the DrupalBible format.

    Called by BibleWriter.toDrupalBible (which does the set-up).
    """
    ignoredMarkers, unhandledMarkers, unhandledBooks = set(), set(), []

    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'status' in BibleObject ) # False
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'status' in BibleObject.__dict__ ) # True
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nself', dir(BibleObject) )
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\nsettings', dir(BibleObject.settingsDict) )


    def writeDrupalBibleHeader( writer ) -> None:
        """
        Write the header data
        """
        #writer.write( "\ufeff*Bible\n#shortname fullname language\n" ) # Starts with BOM
        writer.write( "*Bible\n#shortname fullname language\n" ) # No BOM
        fullName = BibleObject.getAName()
        shortName = BibleObject.shortName if BibleObject.shortName else BibleObject.name
        if shortName is None \
        or BibleObject.abbreviation and len(shortName)>5:
            shortName = BibleObject.abbreviation
        if shortName is None: shortName = fullName
        shortName = shortName[:5] # Maximum of five characters
        writer.write( f"{shortName}|{fullName}|{BibleObject.getMetadata().shortLanguageCode or 'en'}\n\n" )
    # end of createDrupalBible.writeDrupalBibleHeader


    def writeDrupalBibleChapters( writer ) -> None:
        """
        Write the header data
        """
        writer.write( "*Chapter\n#book,fullname,shortname,chap-count\n" )
        for BBB,bookObject in BibleObject.books.items():
            numChapters = None
            try: bookCode = bos_books_codes_py.bos_to_drupal_book_code( BBB ).upper()
            except AttributeError: continue # Don't know how to encode this book (which gets logged below)
            for entry in bookObject._processedLines:
                marker = entry.getMarker()
                if marker == 'c': numChapters = entry.getCleanText()
            if numChapters:
                writer.write( f"{bookCode}|{bookObject.assumedBookName.strip().replace( '|', '¦' )}|{bookCode}|{numChapters}\n" )
        writer.write( '\n*Context\n#Book,Chapter,Verse,LineMark,Context\n' )
    # end of createDrupalBible.writeDrupalBibleChapters


    def doDrupalTextFormat( givenTextField ) -> str:
        """
        """
        textField = givenTextField
        textField = textField.replace( ' ', ' ' ) # Replace non-breaking spaces (temp)
        while '  ' in textField: textField = textField.replace( '  ', ' ' ) # Remove multiple spaces
        textField = textField.replace( '\\it ', '<' ).replace( '\\it*', '>' ) \
                                    .replace( '\\add ', '<' ).replace( '\\add*', '>' )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(textField) )
        #textField = re.sub( r'(\\[a-z][a-z0-9]{0,3} )', '', textField ) # Remove any remaining character fields, e.g., '\tcr1 '
        #textField = re.sub( r'(\\[a-z][a-z0-9]{0,3}\*)', '', textField ) # Remove any remaining character end fields, e.g., '\tcr1*'
        #textField = re.sub( r'(\\\+?[a-z][a-z0-9]{0,3} )', '', textField ) # Remove any remaining character fields, e.g., '\+add '
        textField = re.sub( r'(\\\+?[a-z][a-z0-9]{0,3}[ \*])', '', textField ) # Remove any remaining character end fields, e.g., '\+add*'
        if '\\' in textField: # Catch any left-overs
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toDrupalBible.doDrupalTextFormat: unprocessed code in {textField!r} from {givenTextField!r}" )
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
        return textField.replace( '|', '¦' ).strip() # Vertical bars separate the fields, so Drupal would lose any text after one, e.g., LSV has || between poetry lines
    # end of doDrupalTextFormat


    def writeDrupalBibleBook( writer, BBB:BookCode, bookObject ) -> None:
        """
        Convert the internal Bible data to DrupalBible output.
        """
        try: bookCode = bos_books_codes_py.bos_to_drupal_book_code( BBB ).upper()
        except AttributeError:
            unhandledBooks.append( BBB )
            return
        started, gotVP, accumulator = False, None, "" # Started flag ignores fields in the book introduction
        linemark = ''
        C, V = '-1', '-1' # So first/id line starts at -1:0
        for entry in joinLetteredVerses( bookObject._processedLines ): # This format only has plain verse numbers
            marker, text = entry.getMarker(), entry.getAdjustedText()
            text, _ = removeMilestonesAndAttributes( text )
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker=='v=':
                continue # Just ignore added markers — not needed here
            if marker in USFM_PRECHAPTER_MARKERS:
                if BibleObject.doExtraChecking:
                    assert C=='-1' or marker=='rem' or marker.startswith('mte')
                V = advancePrechapterV( V )

            if marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('ie',): # Just ignore these lines
                ignoredMarkers.add( marker )
            elif marker == 'c':
                if accumulator:
                    writer.write( f"{bookCode}|{C}|{V}|{linemark}|{doDrupalTextFormat( accumulator )}\n" )
                    accumulator, linemark = '', ''
                C, V = text, '0'
            elif marker in ( 'c#', ): # Just ignore these unneeded fields
                ignoredMarkers.add( marker )
            elif marker == 'vp#': # This precedes a v field and has the verse number to be printed
                gotVP = text # Just remember it for now
            elif marker == 'v':
                started = True
                if accumulator:
                    writer.write( f"{bookCode}|{C}|{V}|{linemark}|{doDrupalTextFormat( accumulator )}\n" )
                    accumulator, linemark = '', ''
                V = text
                if gotVP: # this is the verse number to be published
                    V = gotVP
                    gotVP = None
                if not V.isdigit(): # Remove verse bridges
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "toDrupalBible V was", repr(V) )
                    Vcopy, V = V, ''
                    for char in Vcopy:
                        if not char.isdigit(): break
                        V += char
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "toDrupalBible V is now", repr(V) )

            elif marker in ('mt1','mt2','mt3','mt4', 'mte1','mte2', 'ms1','ms2','ms3', ) \
            or marker in USFM_ALL_INTRODUCTION_MARKERS \
            or marker in ('s1','s2','s3','s4', 'r','sr','mr', 'd','sp','cd','qa', 'cl','lit', ):
                ignoredMarkers.add( marker )
            elif marker in USFM_BIBLE_PARAGRAPH_MARKERS:
                if BibleObject.doExtraChecking: assert not text
                ignoredMarkers.add( marker )
            elif marker in ('b', 'nb', 'ib', ):
                if BibleObject.doExtraChecking: assert not text
                ignoredMarkers.add( marker )
            elif marker in ('v~', 'XXXp~', 'tr',):
                if '\\t' in text: text = USFM_TABLE_CELL_RE.sub( ' ', text ).strip() # There's no tables, so we just write the text of the cells
                text = removeOptionalLineBreaks( text )
                if started and text: accumulator += (' ' if accumulator else '') + text
            else:
                if text:
                    logger.warning( f"toDrupalBible: {BibleObject.abbreviation} lost text in {marker} field in {BBB} {C}:{V} {text!r}" )
                    #if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                unhandledMarkers.add( marker )
            #if extras and marker not in ('v~','XXXp~',): logger.critical( f"toDrupalBible: extras not handled for {marker} at {BBB} {C}:{V}" )
        if accumulator: writer.write( f"{bookCode}|{C}|{V}|{linemark}|{doDrupalTextFormat( accumulator )}\n" )
    # end of toDrupalBible:writeDrupalBibleBook


    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to DrupalBible format…" )
    filename = "Bible.txt"
    filepath = os.path.join( outputFolderpath, BibleOrgSysGlobals.makeSafeFilename( filename ) )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, '  toDrupalBible: ' + f"Writing {filepath!r}…" )
    with open( filepath, 'wt', encoding='utf-8' ) as myFile:
        writeDrupalBibleHeader( myFile )
        writeDrupalBibleChapters( myFile )
        for BBB,bookObject in BibleObject.books.items():
            if BibleOrgSysGlobals.debugFlag: writeDrupalBibleBook( myFile, BBB, bookObject ) # halts on errors
            else:
                writeDrupalBibleBook( myFile, BBB, bookObject )
                #except: logger.critical( f"BibleWriter.toDrupalBible: Unable to output {BBB}" )

    if ignoredMarkers:
        logger.info( f"toDrupalBible: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored toDrupalBible markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logger.warning( f"toDrupalBible: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toDrupalBible markers were {unhandledMarkers}" )
    if unhandledBooks:
        logger.warning( f"toDrupalBible: Unhandled books were {unhandledBooks}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toDrupalBible books were {unhandledBooks}" )

    # Now create a zipped version
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {filename} DrupalBible file…" )
    zf = zipfile.ZipFile( filepath+'.zip', 'w', compression=zipfile.ZIP_DEFLATED )
    zf.write( filepath )
    zf.close()

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toDrupalBible finished successfully." )
    return True
# end of DrupalBible.createDrupalBible


def testDB( TUBfilename ) -> None:
    # Crudely demonstrate the DrupalBible class
    from BibleOrgSys.Reference import VerseReferences
    TUBfolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DrupalTest/') # Must be the same as below

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Demonstrating the DrupalBible Bible class…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder is {TUBfolder!r} {TUBfilename!r}" )
    db = DrupalBible( TUBfolder, TUBfilename )
    db.load() # Load and process the file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, db ) # Just print a summary
    if BibleOrgSysGlobals.strictCheckingFlag: db.check()
    if BibleOrgSysGlobals.commandLineArguments.export: db.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
    for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                        ('OT','DAN','1','21'),
                        ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                        ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
        (t, b, c, v) = reference
        if t=='OT' and len(db)==27: continue # Don't bother with OT references if it's only a NT
        if t=='NT' and len(db)==39: continue # Don't bother with NT references if it's only a OT
        if t=='DC' and len(db)<=66: continue # Don't bother with DC references if it's too small
        svk = VerseReferences.SimpleVerseKey( b, c, v )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
        shortText = svk.getShortText()
        try:
            verseText = db.getVerseText( svk )
        except KeyError:
            verseText = "Verse not available!"
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, shortText, verseText )
# end of testDB


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DrupalTest/' )


    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = DrupalBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DrupalBible TestA1", result1 )
        result2 = DrupalBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DrupalBible TestA2", result2 )
        result3 = DrupalBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DrupalBible TestA3", result3 )
        #testSubfolder = os.path.join( testFolder, 'kjv/' )
        #result3 = DrupalBibleFileCheck( testSubfolder )
        #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "DrupalBible TestB1", result3 )
        #result4 = DrupalBibleFileCheck( testSubfolder, autoLoad=True )
        #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "DrupalBible TestB2", result4 )


    if 1: # specified modules
        single = ( 'kjv', )
        good = ( 'kjv', )
        nonEnglish = (  )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: single, good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDrupalBible C{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            testDB( testFilename )
            break


    if 1: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something ); break
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [folderName for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( testDB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDrupalBible D{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testDB( someFolder )
# end of DrupalBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'DrupalTest/' )


    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = DrupalBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DrupalBible TestA1", result1 )
        result2 = DrupalBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DrupalBible TestA2", result2 )
        result3 = DrupalBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "DrupalBible TestA3", result3 )
        #testSubfolder = os.path.join( testFolder, 'kjv/' )
        #result3 = DrupalBibleFileCheck( testSubfolder )
        #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "DrupalBible TestB1", result3 )
        #result4 = DrupalBibleFileCheck( testSubfolder, autoLoad=True )
        #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "DrupalBible TestB2", result4 )


    if 1: # specified modules
        single = ( 'kjv', )
        good = ( 'kjv', )
        nonEnglish = (  )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: single, good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDrupalBible C{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            testDB( testFilename )


    if 1: # all discovered modules in the test folder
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
                results = pool.map( testDB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nDrupalBible D{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testDB( someFolder )
# end of DrupalBible.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of DrupalBible.py
