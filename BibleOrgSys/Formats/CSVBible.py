#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# CSVBible.py
#
# Module handling comma-separated-values and tab-separated_values text Bible files
#
# Copyright (C) 2014-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading comma-separated-values (CSV) and tab-separated_values (TSV) text Bible files.

e.g.,
    "Book","Chapter","Verse","Scripture"
    "1","1","1","Cuando Dios, en el principio, creó* los cielos y la tierra,"
    "1","1","2","la tierra era una masa caótica* y las tinieblas cubrían el abismo, mientras un viento impetuoso sacudía la superficie de las aguas."
    "1","1","3","Entonces dijo Dios: — ¡Que exista la luz! Y la luz existió."
    …
    "66","22","19","Si suprime algo del mensaje profético del libro, Dios lo desgajará del árbol de la vida y lo excluirá de la ciudad santa descritos en este libro."
    "66","22","20","El que da fe de todo esto proclama: — Sí, estoy a punto de llegar. ¡Amén! ¡Ven, Señor Jesús!"
    "66","22","21","Que la gracia de Jesús, el Señor, esté con todos. Amén."

Note: CSV can also be used for a generic term and include tab-separated values
        or include separators other than commas. (Modified May 2022)
e.g.,
    Book|Chapter|Verse|Text
    Gen|1|1|<pb/>In the beginning when God created <f>[1]</f> the heavens and the earth,
    Gen|1|2|the earth was a formless void and darkness covered the face of the deep, while a wind from God <f>[2]</f> swept over the face of the waters.
    Gen|1|3|Then God said, ‘Let there be light’; and there was light.

CHANGELOG:
    2023-02-01 Allowed for multiple files as well as one single file for the whole Bible
                TODO: It hasn't been fully tested, and filecheck has not yet been updated to reflect this
    2023-05-30 Allow for a filepath to be given to the class (as well as a folderpath)
    2025-09-02 Handle CSV folder with books in separate files
    2025-09-27 Added (exported) BibleHub TSV spreadsheet/table format
    2025-11-20 Added our wordtables for BibleHub TSV spreadsheet/table format
    2026-02-03 Updated for changes in BibleHub TSV spreadsheet format with improved column names
    2026-08-29 Speed up Berean loads when only a few books are specified to be loaded
    2026-11-16 Handle renamed RP-GNT CSV files (MAR, ACT24)
    2026-11-30 Align each Berean (BSB/MSB) verse with the word table instead of only matching word positions
                (so added/omitted/reordered words don't stop the following words getting word numbers)
    2026-11-30 Don't put word numbers on any words inside [square brackets] (added words) or {curly braces}
    2026-12-28 Skip empty verses when each book is in a separate file (RP-GNT v4.0.0 has them for omitted verses)
    2026-12-30 Berean (BSB/MSB) tables which are discovered by CSVBibleFileCheck no longer need the OET-LV word tables:
                they keep the words of Jesus, added words, blank lines, and their own Strong's numbers (see BereanTables.py)
                Fix Berean lines that start in the middle of a table entry (they started before the verse), e.g., Deu 32:43
"""
from pathlib import Path
import logging
import os
import re
import multiprocessing
from difflib import SequenceMatcher

# BibleOrgSys imports
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKept
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.OriginalLanguages import Hebrew, Greek
from BibleOrgSys.Formats.BereanTables import isBereanTableHeader, getBereanTableBooks, convertBereanTables
import bos_books_codes_py


LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "CSVBible"
PROGRAM_NAME = "CSV Bible format handler"
PROGRAM_VERSION = '0.63'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA',) # Must be UPPERCASE
EXTENSION_TO_IGNORE = ('ZIP', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'LOG', 'HTM','HTML', 'XML', 'OSIS', 'USX',
                      'STY', 'LDS', 'SSF', 'VRS', 'ASC', 'CSS', 'ODT','DOC', 'JAR', 'SAVE', 'SAV' ) # Must be UPPERCASE


def alignVerseWordsToWordTable( verseWords:list[tuple[int,str]], tableWords:list[tuple[int,int,str]] ) -> dict[int,int]:
    """
    Match the original-language words of one verse from a Berean table
        to the words of the same verse in our word table.

    verseWords is a list of (wordNumberInVerse, normalisedWord)
        where the word numbers come from the Berean original-language text (e.g., WLC, Nestle or Majority Text).
    tableWords is a list of (wordTableIndex, wordNumberInTable, normalisedWord) in word-table order.
        (The word table can contain extra words from variant readings.)

    Words are matched by:
        1. the same word at the same word number,
        2. then aligning the remaining words in sequence (so added, omitted or reordered words don't upset the rest),
        3. then a word that occurs only once among the remaining table words.

    Returns a dict of {wordNumberInVerse: wordTableIndex} for the words that could be matched.
    """
    result:dict[int,int] = {}
    usedTableIndexes:set[int] = set()
    def use( wordNumber:int, tableIndex:int ) -> None:
        result[wordNumber] = tableIndex
        usedTableIndexes.add( tableIndex )

    # Remove any duplicate word numbers and put them in original-language order
    verseWordDict:dict[int,str] = {}
    for wordNumber, word in verseWords:
        verseWordDict.setdefault( wordNumber, word )
    orderedVerseWords = sorted( verseWordDict.items() )

    # 1. Same word at the same position
    tableIndexByWordNumber = {wordNumberInTable:(tableIndex,word) for tableIndex,wordNumberInTable,word in tableWords}
    for wordNumber, word in orderedVerseWords:
        tableIndex, tableWord = tableIndexByWordNumber.get( wordNumber, (None,None) )
        if tableWord == word and tableIndex not in usedTableIndexes:
            use( wordNumber, tableIndex )

    # 2. Align the word sequences
    if len(result) < len(orderedVerseWords):
        matcher = SequenceMatcher( None, [word for _n,word in orderedVerseWords], [word for _ix,_n,word in tableWords], autojunk=False )
        for block in matcher.get_matching_blocks():
            for k in range( block.size ):
                wordNumber = orderedVerseWords[block.a+k][0]
                tableIndex = tableWords[block.b+k][0]
                if wordNumber not in result and tableIndex not in usedTableIndexes:
                    use( wordNumber, tableIndex )

    # 3. A word that only occurs once in the remaining table words
    for wordNumber, word in orderedVerseWords:
        if wordNumber not in result:
            candidateIndexes = [tableIndex for tableIndex,_n,tableWord in tableWords if tableWord==word and tableIndex not in usedTableIndexes]
            if len(candidateIndexes) == 1:
                use( wordNumber, candidateIndexes[0] )

    return result
# end of alignVerseWordsToWordTable


SQUARE_BRACKETED_REGEX = re.compile( r'\[[^\]]*(?:\]|$)|^[^\[]*\]' ) # Also matches an unmatched bracket to the end, or from the start
CURLY_BRACED_REGEX = re.compile( r'{[^}]*(?:}|$)|^[^{]*}' )
def insertWordNumber( text:str, wordTableIndex:int ) -> str:
    """
    Append ¦wordTableIndex to each (non-added) word in the given translation text,
        e.g., ' Many [ in the crowd ]' becomes ' Many¦123 [ in the crowd ]'
            and ' spread [them]' becomes ' spread¦123 [them]'

    Words inside [square brackets] or {curly braces} never get a word number.

    Stand-alone punctuation, e.g., ' )', gets no word number.
    """
    result = text.rstrip( ' ' ) # Trailing spaces would stop the final-character handling below from progressing
    trailingSpaces = text[len(result):]
    insertionIndex = len(result)
    while insertionIndex > 0:
        insertionIndex -= 1
        if insertionIndex < 1: break
        # print( f"        {insertionIndex=} {result[insertionIndex]=} from ({len(result)}) {result=}")
        if insertionIndex==len(result)-1: # it's the final character of the string
            if result[insertionIndex] in ']}': # then it's an added word and we don't want a word number on it
                continue
            while insertionIndex > 1 and result[insertionIndex] in ',.?!’)—”…\'': # then it's final punctuation
                insertionIndex -= 1
            if result[insertionIndex] in ']}': # then it's an added word and we don't want a word number on it
                continue
            if result[insertionIndex] == ' ': # it's stand-alone final punctuation, e.g., ' tetrarch )'
                insertionIndex += 1 # so the next loop handles the space like any other word boundary
                continue
            if not result[insertionIndex].isalpha() and not result[insertionIndex].isdigit():
                continue # it's only punctuation, e.g., ' )'
            result = f'{result[:insertionIndex+1]}¦{wordTableIndex}{result[insertionIndex+1:]}'
        # Else we're not at the final character of the string
        elif not result[insertionIndex].isalpha() and not result[insertionIndex].isdigit():
            if result[insertionIndex] in '[{(“‘': # then it's an opening punctuation and we don't want a word number on it
                continue
            insertionIndex -= 1
            if result[insertionIndex] in ']}[{': # then it's an added word or a free-standing opening bracket and we don't want a word number on it
                continue
            while result[insertionIndex] in ',.?!’”[(-…': # then it's word-ending punctuation character(s) or stand=alone punctuation
                insertionIndex -= 1
            if result[insertionIndex] in ']}) ': # then it's an added word or stand-alone punctuation (with space), and we don't want a word number on it
                continue
            assert result[insertionIndex].isalpha() or result[insertionIndex].isdigit()
            result = f'{result[:insertionIndex+1]}¦{wordTableIndex}{result[insertionIndex+1:]}'
    # Remove any word numbers that got put on added words, e.g., ' [the¦123 Sea]', ' [ in¦123 the¦123 crowd¦123 ]', or ' {as¦123 well}'
    # An unmatched bracket means that the text was split, e.g., at a paragraph break in Deu 32:43 ' Rejoice, [O heavens, with Him,' and 'and let all God’s angels worship Him.]'
    for addedWordsRegex in (SQUARE_BRACKETED_REGEX, CURLY_BRACED_REGEX):
        result = addedWordsRegex.sub( lambda match: match.group().replace( f'¦{wordTableIndex}', '' ), result )
    return f'{result}{trailingSpaces}'
# end of insertWordNumber



def isBereanTableFile( folderpath, filename:str ) -> bool:
    """
    Returns True if the file is a Berean Bible (BSB/MSB) translation table.
    """
    return filename.endswith( ('.tsv','.txt') ) and isBereanTableHeader( BibleOrgSysGlobals.peekIntoFile( filename, folderpath ) or '' )
# end of isBereanTableFile


def findSingleBereanBible( folderpath, foundFilenames:list[str] ) -> 'CSVBible | None':
    """
    If all of the given files are Berean Bible (BSB/MSB) tables and together they only make one Bible,
            i.e., one table, or else tables with different books, e.g., the MSB OT and NT,
        returns the CSVBible object (not loaded yet).
    Otherwise returns None.
    """
    if not foundFilenames or not all( isBereanTableFile( folderpath, filename ) for filename in foundFilenames ): return None
    filepaths = [Path( folderpath, filename ) for filename in foundFilenames]
    if len(filepaths) > 1:
        bookLists = [getBereanTableBooks( filepath ) for filepath in filepaths]
        allBooks = [BBB for bookList in bookLists for BBB in bookList]
        if len(set(allBooks)) != len(allBooks): return None # Some books are repeated, so it's more than one Bible
        filepaths = [filepath for _bookNumber,filepath in sorted( (min( map( bos_books_codes_py.get_reference_number, bookList ), default=999 ), filepath)
                                                                    for bookList,filepath in zip( bookLists, filepaths ) )] # OT first
    if any( '\tMSB Sort\t' in BibleOrgSysGlobals.peekIntoFile( filepath ) for filepath in filepaths ):
        name, abbreviation = 'Majority Standard Bible', 'MSB'
    else: name, abbreviation = 'Berean Standard Bible', 'BSB'
    result = CSVBible( filepaths[0], name, abbreviation, encoding='utf-8' )
    result.bereanTableFilepaths = filepaths
    return result
# end of findSingleBereanBible


def CSVBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | CSVBible | int | None':
    """
    Given a folder, search for CSV or TSV Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one CSV Bible is found,
        returns the loaded CSVBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"CSVBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag:
        assert givenFolderName and isinstance( givenFolderName, (str,Path) )
        assert autoLoad in (True,False,) and autoLoadBooks in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"CSVBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"CSVBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" CSVBibleFileCheck: Looking for files in given {givenFolderName!r}" )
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

    # See if there's an CSV or TSV Bible here in this given folder
    numFound = 0
    looksHopeful = False
    lastFilenameFound = None
    foundFilenames = []
    for thisFilename in sorted( foundFiles ):
        if thisFilename in ('book_names.txt','Readme.txt' ): looksHopeful = True
        elif thisFilename.endswith( '.csv' ) or thisFilename.endswith( '.tsv' ) or thisFilename.endswith( '.txt' ):
            if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                firstLine = BibleOrgSysGlobals.peekIntoFile( thisFilename, givenFolderName )
                if firstLine is None: continue # seems we couldn't decode the file
                if not firstLine.startswith( '"Book","Chapter","Verse",' ) and not firstLine.startswith( '"1","1","1",') \
                and not firstLine.startswith( 'Book,Chapter,Verse,' ) and not firstLine.startswith( '1,1,1,') \
                and not firstLine.startswith( 'Book|Chapter|Verse|' ) \
                and not '\tBSB Sort\t' in firstLine and not '\tMSB Sort\t' in firstLine:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"CSVBibleFileCheck: (unexpected) first line was {thisFilename!r} in {firstLine}" )
                    continue
            lastFilenameFound = thisFilename
            foundFilenames.append( thisFilename )
            numFound += 1
    if numFound:
        bereanBible = findSingleBereanBible( givenFolderName, foundFilenames )
        if bereanBible is not None: # (Can't just use "if bereanBible" because it has no books yet)
            if not (autoLoad or autoLoadBooks): return 1
            if autoLoadBooks: bereanBible.load()
            return bereanBible
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "CSVBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            uB = CSVBible( givenFolderName, lastFilenameFound[:-4] ) # Remove the end of the actual filename ".txt"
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
            logging.warning( f"CSVBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    CSVBibleFileCheck: Looking for files in {tryFolderName}" )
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

        # See if there's an CSV Bible here in this folder
        for thisFilename in sorted( foundSubfiles ):
            if thisFilename.endswith( '.csv' ) or thisFilename.endswith( '.txt' ) or isBereanTableFile( tryFolderName, thisFilename ):
                if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                    firstLine = BibleOrgSysGlobals.peekIntoFile( thisFilename, tryFolderName )
                    if firstLine is None: continue # seems we couldn't decode the file
                    if not firstLine.startswith( '"Book","Chapter","Verse",' ) and not firstLine.startswith( '"1","1","1",') \
                    and not firstLine.startswith( 'Book,Chapter,Verse,' ) and not firstLine.startswith( '1,1,1,') \
                    and not firstLine.startswith( 'Book|Chapter|Verse|' ) \
                    and not isBereanTableHeader( firstLine ):
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"CSVBibleFileCheck: (unexpected) first line was {thisFilename!r} in {firstLine}" )
                        if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                        continue
                foundProjects.append( (tryFolderName, thisFilename,) )
                lastFilenameFound = thisFilename
                numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "CSVBibleFileCheck foundProjects", numFound, foundProjects )
        bereanBible = findSingleBereanBible( foundProjects[0][0], [filename for _folderName,filename in foundProjects] ) \
                        if len( set( folderName for folderName,_filename in foundProjects ) ) == 1 else None
        if bereanBible is not None:
            if not (autoLoad or autoLoadBooks): return 1
            if autoLoadBooks: bereanBible.load()
            return bereanBible
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            uB = CSVBible( foundProjects[0][0], foundProjects[0][1][:-4] ) # Remove the end of the actual filename ".txt"
            if autoLoadBooks: uB.load() # Load and process the file
            return uB
        return numFound
# end of CSVBibleFileCheck



class CSVBible( Bible ):
    """
    Class for reading, validating, and converting CSV or TSV Bible files.
    """
    def __init__( self, sourceFileOrFolder, givenName:str, givenAbbreviation:str|None=None, encoding:str|None=None ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"CSVBible.__init__( '{sourceFileOrFolder}', gN='{givenName}', gA='{givenAbbreviation}', e='{encoding}' )" )
        # self.doExtraChecking = DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag
        assert givenName != 'utf-8'
        assert givenAbbreviation != 'utf-8'

         # Setup and initialise the base class first
        super().__init__()
        self.objectNameString = 'CSV Bible object'
        self.objectTypeString = 'CSV'

        # Now we can set our object variables
        self.givenName, self.abbreviation, self.encoding = givenName, givenAbbreviation, encoding
        if self.givenName and not self.name:
            self.name = self.givenName
        self.bereanTableFilepaths = None # Set by findSingleBereanBible() to load the table(s) without needing any other files
        self.sourceBookFileExtension = None
        abbreviationNames = (self.abbreviation, self.abbreviation.lower()) if self.abbreviation else ()
        if os.path.isfile( sourceFileOrFolder ):
            self.sourceFilepath = Path( sourceFileOrFolder )
            self.sourceFolder = self.sourceFilepath.parent
            self.sourceFilename = self.sourceFilepath.name
        elif os.path.isdir( sourceFileOrFolder ):
            self.sourceFolder = sourceFileOrFolder
            # NOTE: The following loop assumes one file for the entire work
            #           but load() can also handle one file per book
            for self.sourceFilename in (f'{self.givenName}.csv',f'{self.givenName}.CSV',
                                        f'{self.givenName}.tsv',f'{self.givenName}.TSV',
                                        f'{self.givenName}.txt',f'{self.givenName}.TXT',
                                        self.givenName,
                                        *(f'{name}.{extension}' for lowerExtension in ('csv','tsv','txt') for name in abbreviationNames for extension in (lowerExtension,lowerExtension.upper())),
                                        *((self.abbreviation,) if self.abbreviation else ()),
                                        ):
                self.sourceFilepath =  os.path.join( self.sourceFolder, self.sourceFilename )
                # Do a preliminary check on the readability of our file
                if os.access( self.sourceFilepath, os.R_OK ): # great -- found it
                    break
            else: # no whole Bible files found -- might be a folder of separate book files
                self.sourceFilename = self.sourceFilepath = None
                bookFileCount = 0
                for filename in os.listdir( sourceFileOrFolder ):
                    # dPrint( 'Info', DEBUGGING_THIS_MODULE, f"{filename=}" )
                    filepath = os.path.join( self.sourceFolder, filename )
                    if os.path.isfile( filepath ) \
                    and ( filename.lower().endswith( '.csv' ) or filename.lower().endswith( '.tsv' ) or filename.lower().endswith( '.txt' ) ):
                        for Uuu in bos_books_codes_py.get_all_usfm_abbreviations():
                            # dPrint( 'Info', DEBUGGING_THIS_MODULE, f"{Uuu=}" )
                            if Uuu in filename or Uuu.upper() in filename or Uuu.lower() in filename:
                                bookFileCount += 1
                                break
                        if bookFileCount > 5: # Found enough to be pretty sure
                            self.sourceBookFileExtension = filename[-3:]
                            break
                else: # no files found
                    logging.critical( f"CSVBible: Unable to discover a single filename in {self.sourceFolder}" )
        self.specifiedBooks = None
    # end of CSVBible.__init__


    def _loadFile( self, filepath:Path|str, temporaryBookStore:dict|None=None ) -> Bible:
        """
        Does the work of loading a CSV file into memory.

        Parameter 'temporaryBookStore' is optionally used to save the books
            (because we don't always load them in the correct order)
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"CSVBible._loadFile( {filepath}, {temporaryBookStore} )")
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loading {filepath}…" )

        haveBereanWordSpreadsheet = False
        separator = numColumns = quoted = BBB = None # Empty defaults
        lastLine, lineCount = '', 0
        bookNumber = lastBookNumber = lastChapterNumber = lastVerseNumber = -1
        lastVText = ''
        with open( filepath, encoding=self.encoding ) as myFile: # Automatically closes the file when done
            for line in myFile:
                lineCount += 1
                #if lineCount==1 and self.encoding.lower()=='utf-8' and line[0]==BibleOrgSysGlobals.BOM:
                    #logging.info( "      CSVBible.load: Detected Unicode Byte Order Marker (BOM)" )
                    #line = line[1:] # Remove the Unicode Byte Order Marker (BOM)
                if line and line[-1]=='\n': line=line[:-1] # Removing trailing newline character
                if not line: continue # Just discard blank lines
                if line==' ': continue # Handle special case which has blanks on every second line -- HACK
                lastLine = line
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                    dPrint( 'Info', DEBUGGING_THIS_MODULE, f"CSV file line {lineCount} is {line!r}" )
                if line[0]=='#': continue # Just discard comment lines
                if not separator and lineCount < 4:
                    if line.startswith( '"Book",' ):
                        separator, quoted, numColumns = ',', True, 4
                        continue # Just discard header line
                    elif line.startswith( 'Book,' ):
                        separator, quoted, numColumns = ',', False, 4
                        continue # Just discard header line
                    elif line.startswith( '"Book"|' ):
                        separator, quoted, numColumns = '|', True, 4
                        continue # Just discard header line
                    elif line.startswith( 'Book|' ):
                        separator, quoted, numColumns = '|', False, 4
                        continue # Just discard header line
                    elif line.startswith( 'chapter,' ):
                        separator, quoted, numColumns = ',', False, 3
                        continue # Just discard header line
                    elif '\t' in line:
                        separator = '\t'
                        numColumns = line.count( '\t' ) + 1
                    elif ',' in line:
                        separator = ','
                        numColumns = line.count( ',' ) + 1 # Might be wrong if text is quoted
                    if not separator: continue # keep searching
                if lineCount <= 3: dPrint( 'Info', DEBUGGING_THIS_MODULE, f"{lineCount}: {separator=} {numColumns=} {quoted=} {BBB=}" )

                bits = line.split( separator, numColumns-1 )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                    dPrint( 'Info', DEBUGGING_THIS_MODULE, lineCount, self.givenName, BBB, bits )
                if len(bits) == 4:
                    booknameString, chapterNumberString, verseNumberString, vText = bits
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                        dPrint( 'Info', DEBUGGING_THIS_MODULE, f"{booknameString=}, {chapterNumberString=}, {verseNumberString=}, {vText=}" )
                elif len(bits) == 3:
                    chapterNumberString, verseNumberString, vText = bits
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                        dPrint( 'Info', DEBUGGING_THIS_MODULE, f"{chapterNumberString=}, {verseNumberString=}, {vText=}" )
                    booknameString = ''
                elif len(bits) == 2:
                    refString, vText = bits
                    if BBB is None and refString.count(':') != 1:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                            dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Skipping the rest of 2-bit line because no BBB yet: {lineCount}: {bits} '{line}'" )
                        continue # Still in header lines ???
                    booknameString, CV = refString.rsplit( ' ', 1) # e.g., Genesis 1:1, 3 John 1:2, Song of Songs 2:3
                    assert 0 <= booknameString.count( ' ' ) <= 3, f"{booknameString=}"
                    assert CV.count( ':' ) == 1
                    chapterNumberString, verseNumberString = CV.split( ':' )
                elif len(bits) >= 20 and 'Hdg' in bits and 'Crossref' in bits and 'Par' in bits and ('Pnc' in bits or 'pnc' in bits):
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                        dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Have a likely Berean word table with {self.givenName=} {numColumns=}: {lineCount}: {bits} '{line}'" )
                    haveBereanWordSpreadsheet = True
                    break # We'll use a separate function for this
                else:
                    logging.critical( f"Unexpected number of {'CSV' if separator==',' else 'TSV'} bits {self.givenName=} {BBB=} {line=} ({len(bits)}) {bits=}" )

                # Remove quote marks from these strings
                if 1 or quoted:
                    if len(booknameString)>=2 and booknameString[0]==booknameString[-1] and booknameString[0] in '"\'': booknameString = booknameString[1:-1]
                    if len(chapterNumberString)>=2 and chapterNumberString[0]==chapterNumberString[-1] and chapterNumberString[0] in '"\'': chapterNumberString = chapterNumberString[1:-1]
                    if len(verseNumberString)>=2 and verseNumberString[0]==verseNumberString[-1] and verseNumberString[0] in '"\'': verseNumberString = verseNumberString[1:-1]
                    if len(vText)>=2 and vText[0]==vText[-1] and vText[0] in '"\'': vText = vText[1:-1]
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bString, chapterNumberString, verseNumberString, vText", bString, chapterNumberString, verseNumberString, vText )

                #if not bookCode and not chapterNumberString and not verseNumberString:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Skipping empty line in {self.givenName} {BBB} {bookCode} {chapterNumberString}:{verseNumberString}" )
                    #continue
                #if BibleOrgSysGlobals.debugFlag: assert 2  <= len(bookCode) <= 4
                #if BibleOrgSysGlobals.debugFlag: assert chapterNumberString.isdigit()
                #if BibleOrgSysGlobals.debugFlag: assert verseNumberString.isdigit()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                    dPrint( 'Never', DEBUGGING_THIS_MODULE, f"  Now have {lineCount}: {booknameString=} {chapterNumberString=} {verseNumberString=}" )
                if booknameString:
                    try: bookNumber = int( booknameString )
                    except ValueError: # Assume it's a book code of some sort or a book name
                        BBB = bos_books_codes_py.english_name_to_bos_book_code( booknameString )
                        if BBB:
                            bookNumber = bos_books_codes_py.get_reference_number( BBB )
                elif not BBB: # Try the filename
                    thisFilepath = Path(filepath) if isinstance( filepath, str ) else filepath
                    filename = thisFilepath.stem
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                        dPrint( 'Info', DEBUGGING_THIS_MODULE, f"{filename=}" )
                    try: BBB = {'AC':'ACT', 'JOH':'JHN', 'MT':'MAT', 'MAR':'MRK', 'JUDE':'JDE', '1JO':'JN1','2JO':'JN2','3JO':'JN3'}[filename]
                    except KeyError: pass # no problem
                    if not BBB:
                        if len(filename) == 3:
                            for tryBBB in bos_books_codes_py.get_all_bos_book_codes():
                                if filename.upper() == tryBBB:
                                    BBB = tryBBB
                                    break
                            if not BBB:
                                for Uuu in bos_books_codes_py.get_all_usfm_abbreviations():
                                    if filename.upper() == Uuu.upper():
                                        BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( Uuu )
                                        break
                        elif len(filename) == 2:
                            for tryBBB in bos_books_codes_py.get_all_bos_book_codes():
                                if tryBBB.startswith( filename.upper() ):
                                    BBB = tryBBB
                                    break
                            if not BBB:
                                for Uuu in bos_books_codes_py.get_all_usfm_abbreviations():
                                    if Uuu.upper().startswith( filename.upper() ):
                                        BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( Uuu )
                                        break
                    if BBB:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                            dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Got {BBB=}" )
                        bookNumber = bos_books_codes_py.get_reference_number( BBB )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                            dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Got {bookNumber=}" )
                    else:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                            dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Got {filename=} {booknameString=} {BBB=} {bookNumber=}" )
                        assert False, "We want to stop here"

                if lastBookNumber==-1 and not BBB:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                        dPrint( 'Never', DEBUGGING_THIS_MODULE, f"Skipping the rest of (introductory?) line because no BBB yet: {lineCount}: '{line}'" )
                    continue

                chapterNumber = int( chapterNumberString )
                verseNumber = int( verseNumberString )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                    dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    which gives: {bookNumber=} {BBB=} {chapterNumber=} {verseNumber=}" )

                if bookNumber != lastBookNumber: # We've started a new book
                    if lastBookNumber != -1: # Better save the last book
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                            dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Stashing previous {self.abbreviation} book: {thisBook.BBB=}…" )
                        if temporaryBookStore is not None: temporaryBookStore[thisBook.BBB] = thisBook
                        else: self.stashBook( thisBook )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                            dPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Now have {len(temporaryBookStore)=} books: {temporaryBookStore.keys()=}." )
                    BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( bookNumber )  # Try to guess
                    assert BBB
                    thisBook = BibleBook( self, BBB )
                    thisBook.objectNameString = 'CSV Bible Book object'
                    thisBook.objectTypeString = 'CSV'
                    lastBookNumber = bookNumber
                    lastChapterNumber = lastVerseNumber = -1
                if chapterNumber != lastChapterNumber: # We've started a new chapter
                    if BibleOrgSysGlobals.debugFlag: assert chapterNumber > lastChapterNumber or BBB=='ESG' # Esther Greek might be an exception
                    if chapterNumber == 0:
                        logging.info( f"Have chapter zero in {self.givenName} {BBB} {bookNumber} {chapterNumberString}:{verseNumberString}" )
                    thisBook.addLine( 'c', chapterNumberString )
                    lastChapterNumber = chapterNumber
                    lastVerseNumber = -1

                if temporaryBookStore is not None and not vText.strip():
                    # From RP-GNT, which (since v4.0.0) has empty entries for verses that it omits: LUK 17:36, ACT 8:37, 15:34, 24:7
                    logging.info( f"Skipped empty verse in {self.givenName} {BBB} {chapterNumberString}:{verseNumberString}" )
                    continue # so they're missing verses, not blank ones

                # Now we have to convert any possible RTF codes to our internal codes
                vTextOriginal = vText
                # First do special characters
                vText = vText.replace( '\\ldblquote', '“' ).replace( '\\rdblquote', '”' ).replace( '\\lquote', '‘' ).replace( '\\rquote', '’' )
                vText = vText.replace( '\\emdash', '—' ).replace( '\\endash', '–' )
                # Now do Unicode characters
                while True: # Find patterns like \\'d3
                    match = re.search( r"\\'[0-9a-f][0-9a-f]", vText )
                    if not match: break
                    i = int( vText[match.start()+2:match.end()], 16 ) # Convert two hex characters to decimal
                    vText = vText[:match.start()] + chr( i ) + vText[match.end():]
                while True: # Find patterns like \\u253?
                    match = re.search( r"\\u[1-2][0-9][0-9]\?", vText )
                    if not match: break
                    i = int( vText[match.start()+2:match.end()-1] ) # Convert three digits to decimal
                    vText = vText[:match.start()] + chr( i ) + vText[match.end():]
                #if vText != vTextOriginal: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(vTextOriginal) ); vPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(vText) )

                ## Handle special formatting
                ##   [brackets] are for Italicized words
                ##   <brackets> are for the Words of Christ in Red
                ##   «brackets»  are for the Titles in the Book  of Psalms.
                #vText = vText.replace( '[', '\\add ' ).replace( ']', '\\add*' ) \
                    #.replace( '<', '\\wj ' ).replace( '>', '\\wj*' )
                #if vText and vText[0]=='«':
                    #assert BBB=='PSA' and verseNumberString=='1'
                    #vBits = vText[1:].split( '»' )
                    ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "vBits", vBits )
                    #thisBook.addLine( 'd', vBits[0] ) # Psalm title
                    #vText = vBits[1].lstrip()

                # Handle the verse info
                if verseNumber==lastVerseNumber and vText==lastVText:
                    logging.warning( f"Ignored duplicate verse line in {self.givenName} {BBB} {bookNumber} {chapterNumberString}:{verseNumberString}" )
                    countNotKept( 'duplicate verses' )
                    continue
                if BBB=='PSA' and verseNumberString=='1' and vText.startswith('&lt;') and self.givenName=='basic_english':
                    # Move Psalm titles to verse zero
                    verseNumber = 0
                if verseNumber < lastVerseNumber:
                    logging.warning( f"Ignored receding verse number (from {lastVerseNumber} to {verseNumber}) in {self.givenName} {BBB} {bookNumber} {chapterNumberString}:{verseNumberString}" )
                    countNotKept( 'verses that were out of order' )
                elif verseNumber == lastVerseNumber:
                    if vText == lastVText:
                        logging.warning( f"Ignored duplicated {verseNumber} verse in {self.givenName} {BBB} {bookNumber} {chapterNumberString}:{verseNumberString}" )
                        countNotKept( 'duplicate verses' )
                    else:
                        logging.warning( f"Ignored duplicated {verseNumber} verse number in {self.givenName} {BBB} {bookNumber} {chapterNumberString}:{verseNumberString}" )
                        countNotKept( 'verses with a duplicate number' )
                thisBook.addLine( 'v', verseNumberString + ' ' + vText )
                lastVText = vText
                lastVerseNumber = verseNumber

        if haveBereanWordSpreadsheet:
            return self._loadBereanSpreadsheetTable( filepath ) # Use a separate loading function
        
        # Save the final book
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
            dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Stashing final {self.abbreviation} book: {thisBook.BBB=}…" )
        if temporaryBookStore is None: self.stashBook( thisBook )
        else: temporaryBookStore[thisBook.BBB] = thisBook
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
            dPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Now have {len(temporaryBookStore)=} books: {temporaryBookStore.keys()=}." )
    # end of CSVBible._loadFile


    def _loadBereanSpreadsheetTable( self, filepath:Path ) -> Bible:
        """
        Does the work of loading a Berean word table TSV (exported from a downloaded Excel spreadsheet) file into memory.
        """
        from csv import DictReader
        from BibleOrgSys.Formats.ESFMBibleBook import ESFMBibleBook

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"CSVBible._loadBereanSpreadsheetTable( {filepath} )")
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loading Berean word table from {filepath}…" )
        filepath = Path( filepath ) if not isinstance( filepath, Path ) else filepath # Ensure we have a Path

        WORD_TABLE_FILENAMES = ('OET-LV_OT_word_table.tsv', 'OET-LV_NT_word_table.tsv')
        self.ESFMWordTables, self.ESFMColumnNameList = {}, {}

        def removeHebrewAccents( hebText:str ) -> str:
            """
            Return the text with cantillation marks and Meteg removed.
            """
            h = Hebrew.Hebrew( hebText )
            return h.removeCantillationMarks( removeMetegOrSiluq=True )
        # end of apply_Clear_Macula_OT_glosses.removeHebrewAccents

        def removeGreekAccents( grkText:str ) -> str:
            """
            Return the text with accents removed.
            """
            h = Greek.Greek( grkText )
            return h.removeAccents()
        # end of apply_Clear_Macula_OT_glosses.removeHebrewAccents

        # def removeHebrewMarks( text:str ) -> str:
        #     """
        #     Return the text with accents removed.
        #     """
        #     h = Hebrew.Hebrew( text )
        #     # resultA = h.removeCantillationMarks( removeMetegOrSiluq=True )
        #     return h.removeOtherMarks( removeSinShinDots=False )
        # # end of apply_Clear_Macula_OT_glosses.removeHebrewMarks

        def _loadPossibleWordTables( folderpath:Path ) -> int:
            """
            Some code copied from ESFMBible.py loadESFMWordFile()

            Returns the number of tables loaded into self.abbreviatedWordTables
            """
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                fnPrint( DEBUGGING_THIS_MODULE, f"CSVBible._loadBereanSpreadsheetTable._loadPossibleWordTables( {folderpath} )")

            # Only load the word tables we actually need for the requested books.
            #   (If no books are specified, we need both testaments.)
            if self.specifiedBooks:
                needOT = any( bos_books_codes_py.is_old_testament_nr( BBB ) for BBB in self.specifiedBooks )
                needNT = any( bos_books_codes_py.is_new_testament_nr( BBB ) for BBB in self.specifiedBooks )
                neededFilenames = [filename for filename in WORD_TABLE_FILENAMES
                                   if ('_OT_' in filename and needOT) or ('_NT_' in filename and needNT)]
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"_loadPossibleWordTables: Only loading {neededFilenames} because {self.specifiedBooks=}" )
            else:
                neededFilenames = WORD_TABLE_FILENAMES

            # loadedWordTable = []
            self.abbreviatedWordTables = {}
            for filename in neededFilenames:
                filepath = folderpath.joinpath( filename )
                print( f"_loadPossibleWordTables looking for {filepath}…" )
                with open(filepath, 'rt', encoding='utf-8') as wordFile:
                    wordFileText = wordFile.read()

                # Remove any BOM
                if wordFileText.startswith( BibleOrgSysGlobals.BOM ):
                    logging.info( f"CSVBible._loadBereanSpreadsheetTable._loadPossibleWordTables: Detected UTF-16 Byte Order Marker in {filename}" )
                    wordFileText = wordFileText[1:] # Remove the Unicode Byte Order Marker (BOM)

                self.ESFMWordTables[filename] = wordFileText.rstrip( '\n' ).split( '\n' ) # Remove any blank line at the end then split
                # Uses less memory to keep the rows as single strings, rather than separating the columns at the tabs now
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"CSVBible._loadBereanSpreadsheetTable._loadPossibleWordTables for {self.abbreviation} loaded {len(self.ESFMWordTables[filename]):,} total rows from {filename}" )
                self.ESFMColumnNameList[filename] = self.ESFMWordTables[filename][0].split( '\t' )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                    dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"CSVBible._loadBereanSpreadsheetTable._loadPossibleWordTables for {self.abbreviation} loaded column names were: ({len(self.ESFMColumnNameList[filename])}) {self.ESFMColumnNameList[filename]}" )

                self.abbreviatedWordTables[filename] = []
                for tableRow in self.ESFMWordTables[filename]:
                    bits = tableRow.split( '\t' )
                    
                    selectedBits = (bits[0],removeHebrewAccents(bits[6].replace(',',''))) \
                                        if '_OT_' in filename else \
                                   (bits[0],removeGreekAccents(bits[1]))
                    self.abbreviatedWordTables[filename].append( selectedBits )

            #     # Get the headers before we start
            #     tsv_column_headers = [header for header in tsv_lines[0].strip().split('\t')]
            #     dPrint('Info', DEBUGGING_THIS_MODULE, f"Column headers: ({len(tsv_column_headers)}): {tsv_column_headers}")
            #     assert len(tsv_column_headers) == 19 if 'OT' in filename else 12

            #     dict_reader = DictReader( tsv_lines, delimiter='\t' )
            #     for n, row in enumerate( dict_reader, start=1 ):
            #         # print( f"\n{n}: {row=}")
            #         loadedWordTable.append( (n, row['Ref'], row['NoCantillations'] if 'OT' in filename else row['GreekWord']) )

            # vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"_loadBereanSpreadsheetTable._loadPossibleWordTables loaded {len(loadedWordTable):,} word entries.")
            return 2
        # end of _loadBereanSpreadsheetTable._loadPossibleWordTables

        _loadPossibleWordTables( filepath.parent )
        # Make a BCV index to the word tables (only for the tables we loaded)
        word_table_indexes = {}
        for wordTableFilename in self.ESFMWordTables:
            word_table_indexes[wordTableFilename] = {}
            lastBCVref = None
            startIx = 1
            for n, columns_string in enumerate( self.ESFMWordTables[wordTableFilename][1:], start=1 ):
                # print( f"ZZZ {n} {columns_string}" )
                wordRef = columns_string.split( '\t', 1 )[0] # Something like 'MAT_1:1w1'
                BCVref = wordRef.split( 'w', 1 )[0] # Something like 'MAT_1:1'
                if BCVref != lastBCVref:
                    if lastBCVref is not None:
                        # print( f"   Adding {lastBCVref} = ({startIx},{n-1})" ); assert False, "We want to stop here"
                        word_table_indexes[wordTableFilename][lastBCVref] = (startIx,n-1)
                    startIx = n
                    lastBCVref = BCVref
            word_table_indexes[wordTableFilename][lastBCVref] = (startIx,n) # Save the final one
        for somefilename in word_table_indexes:
            print( f"\nHave {len(word_table_indexes[somefilename]):,} items in {somefilename} word table index" )

        with open(filepath, 'rt', encoding='utf-8') as tsv_file:
            tsv_lines = tsv_file.readlines()

        # Remove any BOM
        if tsv_lines[0].startswith("\ufeff"):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  Handling Byte Order Marker (BOM) at start of our tsv file…")
            tsv_lines[0] = tsv_lines[0][1:]

        # Get the headers before we start
        tsv_column_headers = [header for header in tsv_lines[0].strip().split('\t')]
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
            dPrint('Info', DEBUGGING_THIS_MODULE, f"Column headers: ({len(tsv_column_headers)}): {tsv_column_headers}")
        assert len(tsv_column_headers) >= 20

        lastMarker = lastText = None
        def addLine( marker:str, text:str, ref:str, bookObject) -> None:
            """
            """
            nonlocal lastMarker, lastText
            # if ref.startswith( 'GEN_1:' ):
            #     print( f"{ref} addLine( {marker=}, {text=} )" )
            assert '  ' not in text, f"{ref} addLine( {marker=}, {text=} )"
            bookObject.addLine( marker, text )
            lastMarker, lastText = marker, text
            if marker=='v' and text.rstrip().isdigit(): # no text
                lastText = None # To force appendToLastLine() to do an lstrip()
            # if ref.startswith( 'MAT_1:3' ): assert False, "We want to stop here"
        # end of addLine
            
        def appendToLastLine( extraText:str, ref:str, bookObject) -> None:
            """
            """
            nonlocal lastText
            if not lastText: extraText = extraText.lstrip()
            # if ref.startswith( 'GEN_1:' ):
            #     print( f"{ref} {lastMarker=} appendToLastLine( {extraText=} ) with {lastText=}" )
            assert '  ' not in extraText, f"{ref} appendToLastLine( {extraText=} )"
            bookObject.appendToLastLine( extraText )
            lastText = extraText
        # end of addLine
            
        def cleanAndCheckVerseText( originalVerseText:str ) -> str:
            thisVerseText = originalVerseText.replace( '{}', '' ).replace( '[]', '' ) # Remove superfluous empty fields
            if includeADDfields: # Seems printed BSB doesn't distinguish added fields
                assert '{}' not in thisVerseText and '[]' not in thisVerseText, f"{fgRef} {thisVerseText=}"
                thisVerseText = thisVerseText.replace( '[', '\\add ').replace( ']', '\\add*').replace( '{', '\\add ').replace( '}', '\\add*')
            if not includeWJfield:
                thisVerseText = thisVerseText.replace( '\\wj ', '' ).replace( '\\wj*', '' ) # wj is too troublesome and not particularly desired anyway
            # Now clean up the line
            thisVerseText = ( thisVerseText
                                .replace( '“', ' “' ).replace( '‘', ' ‘' )
                                # Haven't figured out yet what the following two fields are supposed to mean
                                .replace( 'vvv', '' ) # Sometimes we have something like ' vvv him' (Gen 35:18) so it gets in this far
                                .replace( '...', '…' )
                                .replace( '. . .', '' ) # Sometimes we have something like ' . . . 40,500' (Num 26:18) so it gets in this far
                                .replace( ' - ', ' ' ).replace( ' -', ' ' )
            # )
            # if not thisVerseText.startswith(' \\qs '):
            #     thisVerseText = thisVerseText.strip()
            # thisVerseText = ( thisVerseText
                            .replace( '    ', ' ' ).replace( '   ', ' ' ).replace( '  ', ' ' )
                            .replace( '“ ', '“' ).replace( '‘ ', '‘' ).replace( ' ”', '”' ).replace( ' ’', '’' )
                            .replace( ' \\f ', '\\f ' ).replace( ' \\f*', '\\f*' ).replace( ' \\x ', '\\x ' ).replace( ' \\x*', '\\x*' )
                            .replace( ' \\add*', '\\add*' ).replace( ' \\wj*', '\\wj*' ).replace( ' \\qs*', '\\qs*' ).replace( ' \\it*', '\\it*' )
                            .replace( ' —', '—' ).replace( '— ', '—' )
                                .replace( '\\+it—', '\\+it —' ) # Repairs the above
                            # .replace( '\\qs\\qs* His loving devotion endures forever.', '\\qs His loving devotion endures forever.\\qs*' ) # Response in Psa 136
                            )
            if '\\qs\\qs* His¦' in thisVerseText and thisVerseText.endswith('.') and thisVerseText.count('.')==1:
                thisVerseText = thisVerseText.replace( '\\qs\\qs* His¦', '\\qs His¦').replace( '.', '.\\qs*' )
            for punctuation in ',.?!;:':
                thisVerseText = thisVerseText.replace( f' {punctuation}', punctuation )
            # thisVerseText = thisVerseText.replace( '\\ft.', '\\ft .' ) # Fix an overzealous correction from the above loop at 1Chr 17:19 footnote with '...'

            # Final checks
            # print( f"  {fgRef} {thisVerseText=}")
            for htmlCode in ('<i>','</i>','<b>','<em>'):
                assert htmlCode not in thisVerseText, f"{fgRef} Illegal {htmlCode=} in {thisVerseText=}"
            for errorSequence in ('  ', ',“', '“ ', '‘ ', ' ”', ' ’', ' \\f ', ' \\f*', ' \\x ', ' \\x*'):
                assert errorSequence not in thisVerseText, f"{fgRef} Illegal {errorSequence=} in {thisVerseText=}"
            for warningSequence in ('{', '}'):
                if warningSequence in thisVerseText: logging.warning( f"{fgRef} {warningSequence=} in {thisVerseText=}" )
            for charMarker in ( 'add', 'wj', 'qs', 'it','em','bd','bdit', 'f','x'):
                assert thisVerseText.count( f'\\{charMarker} ' ) == thisVerseText.count( f'\\{charMarker}*' ), f"{fgRef} {charMarker=} {thisVerseText.count( f'\\{charMarker} ' )} {thisVerseText.count( f'\\{charMarker}*' )} in {thisVerseText=} from {originalVerseText=}"
                assert thisVerseText.count( f'\\+{charMarker} ' ) == thisVerseText.count( f'\\+{charMarker}*' ), f"{fgRef} +{charMarker=} {thisVerseText.count( f'\\+{charMarker} ' )} {thisVerseText.count( f'\\+{charMarker}*' )} in {thisVerseText=} from {originalVerseText=}"
            # assert thisVerseText.strip() == thisVerseText, f"Strip failed on {fgRef} {thisVerseText=}"
            assert '|' not in thisVerseText and '<' not in thisVerseText and '>' not in thisVerseText, f"{fgRef} {thisVerseText=}"
            assert '{}' not in thisVerseText and '[]' not in thisVerseText, f"{fgRef} {thisVerseText=}"
            assert '. .' not in thisVerseText and 'vvv' not in thisVerseText, f"{fgRef} {thisVerseText=}"
            assert ' ¦' not in thisVerseText and ',¦' not in thisVerseText, f"{fgRef} {thisVerseText=}"
            # print( f"cleanAndCheckVerseText is returning {thisVerseText=}" )
            return thisVerseText
        # end of cleanAndCheckVerseText

        def appendWordNumber( fgWRef:str, originalLanguageWord:str, text:str ) -> str:
            """
            Also uses word_table_filename and self.abbreviatedWordTables
            """
            # if fgWRef.startswith('MRK'): print( f"  appendWordNumber( {fgWRef=} {originalLanguageWord=} {text=} ) for {self.abbreviation}" )
            assert fgWRef and fgWRef.count('w')==1, f"appendWordNumber( {fgWRef=} {originalLanguageWord=} {text=} )"
            assert originalLanguageWord and originalLanguageWord.strip()==originalLanguageWord, f"appendWordNumber( {fgWRef=} {originalLanguageWord=} {text=} )"
            # return '' # Uncomment this line to disable word numbers

            if text in (' . . .',' -',' vvv',' ( -',' ( vvv'): # this word is untranslated so don't bother with a word number
                return text
            if not text.strip(): # Nothing to do for an empty field (occurs in MSB NT)
                return text

            text = ( text.replace( ' ”', '”' ).replace( ' ,', ',' ).replace( ' [,', '[,' ).replace( ' — ', '—' ).replace( ' —', '—' ).replace( '‘ ', '‘' ) # Remove extra space
                         .replace( '1 ,700', '1,700' ) # Jdg 8:26 w7
                         .replace( '. . .', '' ) # Sometimes we have something like ' . . . 40,500' (Num 26:18) so it gets in this far
                         .replace( 'vvv', '' )
                         .replace( '...', '…' )
                         .replace( '  ', ' ' )
                )
            assert text and not text.endswith(' '), f"{fgWRef} {originalLanguageWord=} {text=}"
            
            # if fgWRef.startswith('MRK'): print( f"{fgWRef} {originalLanguageWord=} got {text=}")
            verseAlignment = wordTableAlignments.get( fgRef )
            if verseAlignment is None:
                logging.error( f"Why couldn't Berean {self.abbreviation} appendWordNumber( {fgWRef}, {originalLanguageWord=} ) find a table entry ???" )
                return text
            fgwRefWordNumber = int( fgWRef.split('w')[1] )
            wordTableIndex = verseAlignment.get( fgwRefWordNumber )
            if wordTableIndex is None: # This word is probably not in the OET-LV (SR/UHB) text
                wordMatchCounts['unmatched'] += 1
                logging.info( f"appendWordNumber() {self.abbreviation} couldn't match {fgWRef=} {originalLanguageWord=} {text=} to the word table" )
                return text
            # Check that the alignment pre-pass worked with the same word as we have here
            tableWordKey = getTableWordKey( self.abbreviatedWordTables[word_table_filename][wordTableIndex][1], isOT )
            if tableWordKey != getVerseWordKey( originalLanguageWord, isOT ):
                wordMatchCounts['unmatched'] += 1
                logging.error( f"appendWordNumber() {self.abbreviation} alignment mismatch for {fgWRef=} {originalLanguageWord=} {text=} with {wordTableIndex=} {tableWordKey=}" )
                return text
            wordMatchCounts['matched'] += 1
            return insertWordNumber( text, wordTableIndex )
        # end of appendWordNumber


        verseWordKeyCache:dict[tuple[str,bool],str] = {}
        def getVerseWordKey( originalLanguageWord:str, isOT:bool ) -> str:
            """
            Normalise a Hebrew/Greek word from the Berean table so it can be compared with getTableWordKey().
            """
            try: return verseWordKeyCache[(originalLanguageWord,isOT)]
            except KeyError: pass
            key = removeHebrewAccents( originalLanguageWord.replace('׃','').removesuffix('־').removesuffix('פ').removesuffix('ס').removesuffix('׀') ) \
                    if isOT else \
                  removeGreekAccents( originalLanguageWord.replace('’','ʼ') ).lower()
            verseWordKeyCache[(originalLanguageWord,isOT)] = key
            return key
        # end of getVerseWordKey

        def getTableWordKey( abbreviatedTableWord:str, isOT:bool ) -> str:
            """
            Normalise a (already accent-stripped) word from our abbreviated word table
                so it can be compared with getVerseWordKey().
            """
            return abbreviatedTableWord.removesuffix('ס') if isOT else abbreviatedTableWord.lower()
        # end of getTableWordKey

        def buildWordTableAlignments() -> dict[str,dict[int,int]]:
            """
            Go through the Berean table and collect the original-language words for each verse,
                (numbered by their position in the Berean original-language text,
                    i.e., the WLC/Nestle base for BSB and the Majority Text for MSB NT)
                then align each verse with the words in our (OET-LV, i.e., UHB/SR) word table.

            The word numbers differ between the two texts wherever a word is added, omitted or reordered,
                so this finds the word-table row for most words even when the positions don't match.

            Uses the same word numbering (Sort column minus the offset from the blank rows) as the main loop below.

            Returns a dict with verse references as keys and dicts of {wordNumberInVerse: wordTableIndex} as values.
            """
            verseWords:dict[str,list[tuple[int,str]]] = {}
            verseIsOT:dict[str,bool] = {}
            offset = 0
            ref = None
            refIsOT = wanted = False
            for row in DictReader( tsv_lines, delimiter='\t' ):
                isBSBTable = ' BSB version ' in row
                verseId = row['VerseId' if isBSBTable else 'Verse']
                if verseId: # Occurs on the first word in the verse
                    bits = verseId.split( ' ' )
                    refBBB = bos_books_codes_py.english_name_to_bos_book_code( ' '.join(bits[:-1]) )
                    refC, refV = bits[-1].split( ':', 1 )
                    ref = f'{refBBB}_{refC}:{refV}'
                    refIsOT = bos_books_codes_py.is_old_testament_nr( refBBB )
                    if ref == 'MAT_1:1': offset = 0 # Special case for start of NT (as in the main loop)
                    wanted = not self.specifiedBooks or refBBB in self.specifiedBooks
                sortColumnName = 'Heb Sort' if isBSBTable and refIsOT else 'Greek Sort'
                originalLanguageWord = row['WLC / Nestle Base TR RP WH NE NA SBL' if isBSBTable else 'MT']
                if not originalLanguageWord: # it's one of those blank rows between each verse
                    offset = int( float( row[sortColumnName] ) )
                    continue
                if not wanted or ref is None: continue
                wordNumberInVerse = int( float( row[sortColumnName] ) ) - offset
                verseWords.setdefault( ref, [] ).append( (wordNumberInVerse, getVerseWordKey( originalLanguageWord, refIsOT )) )
                verseIsOT[ref] = refIsOT

            alignments:dict[str,dict[int,int]] = {}
            for ref, words in verseWords.items():
                refIsOT = verseIsOT[ref]
                tableFilename = WORD_TABLE_FILENAMES[0 if refIsOT else 1]
                try: startIx, endIx = word_table_indexes[tableFilename][ref]
                except KeyError: continue # appendWordNumber() will log an error if it's needed
                tableWords:list[tuple[int,int,str]] = []
                for tableIx in range( startIx, endIx+1 ):
                    tableRef, tableWord = self.abbreviatedWordTables[tableFilename][tableIx]
                    tableBCVRef, _w, tableWordNumberString = tableRef.partition( 'w' )
                    if tableBCVRef != ref or not tableWordNumberString.isdigit(): continue
                    tableWords.append( (tableIx, int(tableWordNumberString), getTableWordKey( tableWord, refIsOT )) )
                alignments[ref] = alignVerseWordsToWordTable( words, tableWords )
            return alignments
        # end of buildWordTableAlignments

        wordTableAlignments = buildWordTableAlignments() if self.ESFMWordTables else {}
        wordMatchCounts = {'matched':0, 'unmatched':0}


        # Read each row and convert groups of rows into our pseudo-USFM internal format
        includeADDfields, includeWJfield = False, False # These tables use [] for added words (but there's MANY mistakes e.g., using { or } sometimes)
        BBB = lastBBB = thisVerseText = None
        wordBSBOffset = 0 # Used to calculate word numbers within a verse
        fgRef = C = V = vStr = None
        wJ = qs = False
        currentBBB = None
        skipCurrentBook = False # True while a row belongs to a book that was NOT requested
        dict_reader = DictReader( tsv_lines, delimiter='\t' )
        for n, row in enumerate( dict_reader, start=1 ):
            # if fgRef and fgRef.startswith( 'GEN_1:' ):
            # print( f"\n{n}: {row}" )
            # if fgRef == 'GEN_1:2': assert False, "We want to stop here"

            # BibleHub improved some column names around December 2025
            verseIdColumnName, openQuoteColumnName, closeQuoteColumnName = ('VerseId','begQ','endQ') if ' BSB version ' in row else ('Verse','“','”')

            if skipCurrentBook and not row[verseIdColumnName]:
                # Skip content rows belonging to a book that wasn't requested ...
                if row.get( ' BSB version ' ) or row.get( 'MSB' ) or row.get( 'Hdg' ) \
                   or row.get( 'Par' ) or row.get( 'Crossref' ):
                    continue
                # ... but still process the cheap blank (placeholder) rows so that the
                #    running wordBSBOffset stays correct for the next requested book.
                #    (Falls through to the per-word try block below which just updates wordBSBOffset.)

            if row[verseIdColumnName]: # Occurs on the first word in the verse
                if vStr: # Write the last verse number
                    addLine( 'v', f'{vStr.strip()} ', fgRef, thisBook )
                    vStr = None
                if thisVerseText: # Write the last verse text
                    # thisBook.appendToLastLine( cleanAndCheckVerseText( thisVerseText ) )
                    appendToLastLine( cleanAndCheckVerseText( thisVerseText ), fgRef, thisBook )
                # if fgRef == 'JHN_3:13': assert False, "We want to stop here"
                thisVerseText = ''

                bits = row[verseIdColumnName].split( ' ' )
                bookName, CV = ' '.join( bits[:-1] ), bits[-1]
                C, V = CV.split( ':', 1 )
                vStr = V # Tells us that we need to print it
                BBB = bos_books_codes_py.english_name_to_bos_book_code( bookName )
                if self.specifiedBooks and BBB not in self.specifiedBooks:
                    skipCurrentBook = True # Skip every row for this non-requested book (incl. its word rows above)
                    currentBBB = BBB
                    # Remember this book's testament so we can keep maintaining wordBSBOffset
                    #   from its cheap blank (placeholder) rows as we skip past it.
                    isOT = bos_books_codes_py.is_old_testament_nr( BBB )
                    isNT = bos_books_codes_py.is_new_testament_nr( BBB )
                    vStr = None # Don't carry any pending verse over from a book we're skipping
                    continue # Only load the requested books
                skipCurrentBook = False
                currentBBB = BBB

                # print( f"  {BBB} {C}:{V} with {self.specifiedBooks=}")
                assert BBB, f"{n} {row[verseIdColumnName]=}"
                fgRef = f'{BBB}_{C}:{V}'
                if fgRef == 'MAT_1:1': wordBSBOffset = 0 # Special case for start of NT
                chapterNumber, verseNumber = int(C), int(V)
                isOT = bos_books_codes_py.is_old_testament_nr( BBB )
                isDC = bos_books_codes_py.is_deuterocanon_nr( BBB )
                isNT = bos_books_codes_py.is_new_testament_nr( BBB )
                assert not isDC
                word_table_filename = WORD_TABLE_FILENAMES[0 if isOT else 1]
                # print( f"\n\n\n{fgRef} {word_table_filename=} {word_table_indexes[word_table_filename][fgRef]=}" )

                if BBB != lastBBB: # We've started a new book
                    if lastBBB: # Better save the last book
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                            dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Stashing previous {self.abbreviation} book: {thisBook.BBB=}…" )
                        self.stashBook( thisBook )
                    thisBook = (ESFMBibleBook if self.ESFMWordTables else BibleBook)( self, BBB )
                    # thisBook.objectNameString = 'CSV Bible Book object'
                    # thisBook.objectTypeString = 'CSV'
                    # lastBookNumber = bookNumber
                    lastChapterNumber = lastVerseNumber = -1
                    lastBBB = BBB
                    addLine( 'id', bos_books_codes_py.bos_book_code_to_usfm_abbrev(BBB), fgRef, thisBook )
                    addLine( 'usfm', '3.0', fgRef, thisBook )
                    addLine( 'ide', 'UTF-8', fgRef, thisBook )
                    if self.ESFMWordTables:
                        addLine( 'rem', f'ESFM v0.7 {BBB}', fgRef, thisBook )
                        wordTableFilename = f"OET-LV_{'OT' if isOT else 'NT'}_word_table.tsv"
                        addLine( 'rem', f'WORDTABLE {wordTableFilename}', fgRef, thisBook )
                        thisBook.ESFMWordTableFilename = wordTableFilename
                    addLine( 'h', bookName, fgRef, thisBook )
                    addLine( 'toc1', bookName, fgRef, thisBook )
                    addLine( 'toc2', bookName, fgRef, thisBook )
                    addLine( 'mt1', bookName, fgRef, thisBook )
                    
                if chapterNumber != lastChapterNumber: # We've started a new chapter
                    if BibleOrgSysGlobals.debugFlag: assert chapterNumber > lastChapterNumber or BBB=='ESG' # Esther Greek might be an exception
                    if chapterNumber == 0:
                        logging.info( f"Have chapter zero in {self.givenName} {BBB} {C}:{V}" )
                    addLine( 'c', C, fgRef, thisBook )
                    lastChapterNumber = chapterNumber
                    lastVerseNumber = -1
            elif skipCurrentBook:
                # Content rows of a non-requested book were already skipped at the top.
                #    A pure blank (placeholder) row reaching here only updates wordBSBOffset.
                if row.get( 'footnotes' ) or row.get( 'End text' ):
                    continue # residual content on a non-requested book's word row
                else:
                    pass # let the blank row fall through to maintain wordBSBOffset

            try: # BSB
                if row['WLC / Nestle Base TR RP WH NE NA SBL']:
                    originalLanguageWord = row['WLC / Nestle Base TR RP WH NE NA SBL'].replace('׃','')
                else: # it's one of those nine blank rows between each verse
                    try: wordBSBOffset = int( row['Heb Sort' if isOT else 'Greek Sort'] ) #+ (1 if isNT else 0)
                    except ValueError: wordBSBOffset = int( float( row['Heb Sort' if isOT else 'Greek Sort'] ) )
            except KeyError: # Must be MSB NT
                if row['MT']:
                    originalLanguageWord = row['MT']
                else: # it's one of those nine blank rows between each verse
                    wordBSBOffset = int( row['Greek Sort'] )

            if qs and thisVerseText: # Close the last verse
                # thisBook.appendToLastLine( '\\qs*' )
                thisVerseText = f'{thisVerseText}\\qs*'
                qs = False

            if row['Hdg']:
                # print( f"  {n} {row['Hdg']=}" )
                if vStr and thisVerseText: # Write the last verse number
                    addLine( 'v', f'{vStr.strip()} ', fgRef, thisBook )
                    vStr = None
                if thisVerseText: # Write the last verse or the previous part of the verse
                    # thisBook.appendToLastLine( cleanAndCheckVerseText( thisVerseText ) )
                    appendToLastLine( cleanAndCheckVerseText( thisVerseText ), fgRef, thisBook )
                    thisVerseText = ''
                    lastMarker = None
                # Easier to process these next ones by hand rather than trying to divide them up programmatically
                if row['Hdg'] == '<p class=|suphdg|>BOOK I <p class=|pshdg|>Psalms 1–41 <p class=|hdg|>The Two Paths':
                    addLine( 'ms1', 'BOOK I', fgRef, thisBook )
                    addLine( 'mr', 'Psalms 1–41', fgRef, thisBook )
                    addLine( 's1', 'The Two Paths', fgRef, thisBook )
                elif row['Hdg'] == '<p class=|suphdg|>BOOK II <p class=|pshdg|>Psalms 42–72 <p class=|hdg|>As the Deer Pants for the Water':
                    addLine( 'ms1', 'BOOK II', fgRef, thisBook )
                    addLine( 'mr', 'Psalms 42–72', fgRef, thisBook )
                    addLine( 's1', 'As the Deer Pants for the Water', fgRef, thisBook )
                elif row['Hdg'] == '<p class=|suphdg|>BOOK III <p class=|pshdg|>Psalms 73–89 <p class=|hdg|>Surely God Is Good to Israel':
                    addLine( 'ms1', 'BOOK III', fgRef, thisBook )
                    addLine( 'mr', 'Psalms 73–89', fgRef, thisBook )
                    addLine( 's1', 'Surely God Is Good to Israel', fgRef, thisBook )
                elif row['Hdg'] == '<p class=|suphdg|>BOOK IV <p class=|pshdg|>Psalms 90–106 <p class=|hdg|>From Everlasting to Everlasting':
                    addLine( 'ms1', 'BOOK IV', fgRef, thisBook )
                    addLine( 'mr', 'Psalms 90–106', fgRef, thisBook )
                    addLine( 's1', 'From Everlasting to Everlasting', fgRef, thisBook )
                elif row['Hdg'] == '<p class=|suphdg|>BOOK V <p class=|pshdg|>Psalms 107–150 <p class=|hdg|>Thanksgiving for Deliverance':
                    addLine( 'ms1', 'BOOK V', fgRef, thisBook )
                    addLine( 'mr', 'Psalms 107–150', fgRef, thisBook )
                    addLine( 's1', 'Thanksgiving for Deliverance', fgRef, thisBook )
                elif row['Hdg'] == '<p class=|hdg|>Your Word Is a Lamp to My Feet<p class=|acrostic|>&#1488;<br> ALEPH':
                    addLine( 's1', 'Your Word Is a Lamp to My Feet', fgRef, thisBook )
                    addLine( 'qa', '&#1488 ALEPH', fgRef, thisBook )
                elif row['Hdg'] == '<p class=|hdg|>Thirty Sayings of the Wise<p class=|subhdg|>Saying 1':
                    addLine( 's1', 'Thirty Sayings of the Wise', fgRef, thisBook )
                    addLine( 's2', 'Saying 1', fgRef, thisBook )
                elif row['Hdg'] == '<p class=|hdg|>Do Not Envy<p class=|indent1stline|><p class=|subhdg|>Saying 20':
                    addLine( 's1', 'Do Not Envy', fgRef, thisBook )
                    addLine( 's2', 'Saying 20', fgRef, thisBook )
                    addLine( 'q1', '', fgRef, thisBook )
                elif row['Hdg'] == '<p class=|hdg|>The Bride’s Admiration<p class=|ihdg|>The Bride':
                    addLine( 's1', 'The Bride’s Admiration', fgRef, thisBook )
                    addLine( 'sp', 'The Bride', fgRef, thisBook )
                elif row['Hdg'] == '<p class=|hdg|>Solomon Admires His Bride<p class=|ihdg|>The Bridegroom':
                    addLine( 's1', 'Solomon Admires His Bride', fgRef, thisBook )
                    addLine( 'sp', 'The Bridegroom', fgRef, thisBook )
                elif row['Hdg'] == '<p class=|hdg|>The Bride and Her Beloved<p class=|ihdg|>The Bridegroom':
                    addLine( 's1', 'The Bride and Her Beloved', fgRef, thisBook )
                    addLine( 'sp', 'The Bridegroom', fgRef, thisBook )
                elif row['Hdg'] == '<p class=|hdg|>Together in the Garden<p class=|ihdg|>The Friends':
                    addLine( 's1', 'Together in the Garden', fgRef, thisBook )
                    addLine( 'sp', 'The Friends', fgRef, thisBook )

                elif row['Hdg'].startswith( '<p class=|hdg|>' ):
                    headingText = row['Hdg'][15:]
                    assert '|' not in headingText and '<' not in headingText and '>' not in headingText
                    addLine( 's1', headingText.lstrip(), fgRef, thisBook )
                elif row['Hdg'].startswith( '<p class=|subhdg|>' ):
                    headingText = row['Hdg'][18:]
                    assert '|' not in headingText and '<' not in headingText and '>' not in headingText
                    addLine( 's2', headingText.lstrip(), fgRef, thisBook )
                elif row['Hdg'].startswith( '<p class=|ihdg|>' ):
                    headingText = row['Hdg'][16:]
                    assert '|' not in headingText and '<' not in headingText and '>' not in headingText
                    addLine( 'sp', headingText.lstrip(), fgRef, thisBook )
                elif row['Hdg'].startswith( '<p class=|acrostic|>' ): # &#1489;<br> BETH'
                    headingText = row['Hdg'][20:].replace( ';<br>', '' )
                    assert '|' not in headingText and '<' not in headingText and '>' not in headingText
                    addLine( 'qa', headingText.lstrip(), fgRef, thisBook )
                elif row['Hdg'].startswith( '<p class=|pshdg|>' ): # Hab 3:19
                    headingText = row['Hdg'][17:]
                    assert '|' not in headingText and '<' not in headingText and '>' not in headingText
                    addLine( 'pc', headingText.lstrip(), fgRef, thisBook  )

                elif row['Hdg'] == '<p class=|list2|>': # Seems to be in the WRONG COLUMN at 1Chr 1:5
                    addLine( 'li2', '', fgRef, thisBook )
                elif row['Hdg'] == '<p class=|tab1stline|>': # Seems to be in the WRONG COLUMN at Psa 72:20
                    addLine( 'pmo', '', fgRef, thisBook )
                elif row['Hdg'] == '<span class=|red|>': # Seems to be in the WRONG COLUMN at Mat 27:63
                    wJ = True
                else: raise ValueError( f"Bad Hdg: {row}")

            if row['Crossref']:
                if row['Crossref'].startswith( '<br /><span class=|cross|>' ):
                    sectionCrossRef = row['Crossref'][26:].replace( '</span>', '' ).replace( '</a>', '' )
                    link_REGEX = re.compile( '<a href =\\|[^|]+?\\|>' )
                    sectionCrossRef = link_REGEX.sub( '', sectionCrossRef ) # Remove the HTML anchors
                    # thisBook.addLine( 'r', sectionCrossRef )
                    addLine( 'r', sectionCrossRef.lstrip(), fgRef, thisBook )
                elif row['Crossref'] == '<p class=|indent1|>': # Seems to be in the WRONG COLUMN at Pro 26:24
                    addLine( 'q1', '', fgRef, thisBook )
                elif row['Crossref'] == '<p class=|reg|>': # Seems to be in the WRONG COLUMN at Jer 38:7
                    addLine( 'm', '', fgRef, thisBook )
                elif row['Crossref'] == '<p class=|red|>': # Seems to be in the WRONG COLUMN at Mat 25:16
                    addLine( 'm', '', fgRef, thisBook )
                    wJ = True
                else: raise ValueError( f"Bad Crossref: {row}")

            if row['Par'] and row['Par'] != ' ': # Eze 40:49
                if vStr and thisVerseText and lastMarker not in ('d',): # Write the last verse number
                    addLine( 'v', f'{vStr.strip()} ', fgRef, thisBook )
                    vStr = None
                if thisVerseText: # Write the last verse or the previous part of the verse
                    # thisBook.appendToLastLine( cleanAndCheckVerseText( thisVerseText ) )
                    appendToLastLine( cleanAndCheckVerseText( thisVerseText ), fgRef, thisBook )
                    thisVerseText = ''
                    lastMarker = None
                if row['Par'] == '<p class=|subhdg|>Saying 7<p class=|indent1stline|>':
                    addLine( 's2', 'Saying 7', fgRef, thisBook )
                    addLine( 'q1', '', fgRef, thisBook )
                elif row['Par'].endswith( '<p class=|reg|>' ): # lstrip needed at Num 4:21 and endswith needed at Num 24:20
                    # thisBook.addLine( 'm', '' )
                    addLine( 'm', '', fgRef, thisBook )
                elif row['Par'] == '<p class=|tab1stline|>':
                    addLine( 'pmo', '', fgRef, thisBook )
                elif row['Par'] == '<p class=|tab1|>': # First one at 1 Kings 5:4
                    addLine( 'pmo', '', fgRef, thisBook )
                elif row['Par'] == '<p class=|indent1stline|>' or row['Par'] == '<p class=|indent1stline|> ': # Isa 1:2
                    addLine( 'q1', '', fgRef, thisBook )
                elif row['Par'] == '<p class=|indent1|>':
                    addLine( 'q1', '', fgRef, thisBook )
                elif row['Par'] == '<p class=|indent2|>':
                    addLine( 'q2', '', fgRef, thisBook )
                elif row['Par'] == '<p class=|list1stline|>':
                    addLine( 'li1', '', fgRef, thisBook )
                elif row['Par'] == '<p class=|list1|>':
                    addLine( 'li1', '', fgRef, thisBook )
                elif row['Par'] == '<p class=|list2|>':
                    addLine( 'li2', '', fgRef, thisBook )
                elif row['Par'] == '<p class=|inscrip|>':
                    addLine( 'pc', '', fgRef, thisBook )
                elif row['Par'] == '<p class=|reg|><div class=|inscrip|>': # Mat 27:37
                    addLine( 'b', '', fgRef, thisBook )
                    addLine( 'pc', '', fgRef, thisBook )
                elif row['Par'] == '<br />':
                    assert fgRef in ('MAT_27:37', 'JHN_19:19', 'REV_17:5')
                    addLine( 'pc', '', fgRef, thisBook )
                elif row['Par'] == '<p class=|selah|>':
                    # thisBook.appendToLastLine( '\\qs ' )
                    thisVerseText = f'{thisVerseText} \\qs '
                    qs = True
                elif row['Par'] == '<p class=|pshdg|>':
                    addLine( 'd', '', fgRef, thisBook  )
                elif row['Par'] == '<p class=|reg|><span class=|red|>':
                    addLine( 'm', '', fgRef, thisBook )
                    wJ = True
                elif row['Par'] == '<p class=|indent1stlinered|>' or row['Par'] == '<p class=|indentred1|>':
                    addLine( 'q1', '', fgRef, thisBook )
                    wJ = True
                elif row['Par'] == '<p class=|indentred2|>':
                    addLine( 'q2', '', fgRef, thisBook )
                    wJ = True
                elif row['Par'] == '<p class=|tab1stlinered|>': # Rev 2:1
                    addLine( 'pmo', '', fgRef, thisBook )
                    wJ = True
                elif row['Par'] == '<p class=|red|>':
                    addLine( 'm', '', fgRef, thisBook )
                    wJ = True
                elif row['Par'] == '<span class=|red|>':
                    wJ = True
                else: raise ValueError( f"Bad Par: {row['Par']=} from {row}")

            if ' BSB version ' in row and row[' BSB version ']:
                # TODO: We need to fix NT word numbers here I think
                try: thisSortNumber = int(row['Heb Sort' if isOT else 'Greek Sort'])
                except ValueError: thisSortNumber = int( float( row['Heb Sort' if isOT else 'Greek Sort'] ) )
                wordNumberInVerse = thisSortNumber - wordBSBOffset
                if DEBUGGING_THIS_MODULE and fgRef.startswith( 'MAT' ): print( f"{row=}\n  {fgRef} {thisSortNumber=} {wordBSBOffset=} -> {wordNumberInVerse=}" )
                if ( fgRef not in ('NUM_26:1','SA1_21:15','NEH_7:68', 'MRK_10:24')
                # and BBB not in ('MAT','MRK','LUK','JHN','ACT','ROM','CO1','CO2','GAL','EPH','PHP','COL')
                ):
                                #  'MAT_7:20','MAT_12:48','MAT_17:22','MAT_17:26','MAT_18:12','MAT_23:15',
                                #  'MRK_1:14','MRK_3:4','MRK_7:17','MRK_9:8','MRK_9:45','MRK_9:47','MRK_10:24',
                                #  'LUK_2:48','ACT_8:38','ROM_16:25','GAL_1:1'):
                    assert wordNumberInVerse >= 1, f"From {fgRef} {thisSortNumber=} ({wordBSBOffset=}) got {wordNumberInVerse=} for {row[' BSB version ']=}"

                original_text = ( row[' BSB version ']
                                    # I just guessed at these BSB fixes, so they really need checking out properly
                                    # (I presume that having different opening and closing [] and {} is a human error and not some code for something special ???)
                                    .replace( '{He did this]', '{He did this}' ) # Josh 4:24
                                    .replace( '[the Israelites learned', '[the] Israelites learned' ) # Josh 9:16
                                    .replace( '[Is [it] because', '[Is it] because' ) # 2 Kings 1:3
                                    .replace( 'as his garment [could hold', 'as his garment [could] hold' ) # 2 Kings 4:39
                                    .replace( '{Amaziah]', '{Amaziah}' ) # 2 Kings 14:19
                                    .replace( 'to [Baruch}', 'to [Baruch]' ) # Jer 45:4
                                    .replace( '[as though they were rams', '[as though] they were rams' ) # Eze 39:18
                                    .replace( '{does] this', '{does} this' ) # Mrk 8:12
                                    .replace( '[Do} not', '[Do] not' ) # Luk 9:50
                                    .replace( '{do] not', '{do} not' ) # Luk 10:20
                                    .replace( '{did] His', '{did} His' ) # Act 2:31
                                    .replace( '{After] the', '{After} the' ) # Act 16:6
                                    .replace( '[the week[', '[the week]' ) # Act 28:14
                                    .replace( '[When}', '[When]' ) # Act 28:15
                                    .replace( '{Let] the', '{Let} the' ) # Col 3:15
                                )
                # print( f"From {thisSortNumber=} ({wordBSBOffset=}) got {wordNumberInVerse=} for {originalLanguageWord=} {original_text=}" )
                assert original_text.count( '[' ) == original_text.count( ']' ), f"    {n} {BBB} {C}:{V} {original_text=}"
                assert original_text.count( '<i>' ) == original_text.count( '</i>' ), f"    {n} {BBB} {C}:{V} {original_text=}"
                # print( f"    {n} {BBB} {C}:{V}w{wordNumberInVerse} {original_text=}" ); assert False, "We want to stop here"
                fgWRef = f'{fgRef}w{wordNumberInVerse}'
                if '<' in original_text: # e.g., a q2 in the middle of a verse
                    for tt, textBit in enumerate( original_text.split( '<' ) ):
                        # print( f"      {n} {BBB} {C}:{V} {tt} {textBit=}" )
                        text = textBit.rstrip()
                        for paragraphCode, paragraphMarker in (('p class=|indent2|>','q2'), ('p class=|list2|>','li2')):
                            if text.startswith( paragraphCode ):
                                # Write the previous part of the verse first, so that the new line starts in the correct place
                                if thisVerseText:
                                    if vStr:
                                        addLine( 'v', f'{vStr.strip()} ', fgRef, thisBook )
                                        vStr = None
                                    appendToLastLine( cleanAndCheckVerseText( thisVerseText ), fgRef, thisBook )
                                    thisVerseText = ''
                                addLine( paragraphMarker, '', fgRef, thisBook )
                                text = text[len(paragraphCode):]
                                break
                        if wJ and text.endswith('</span>'): text = text[:-7]
                        assert '|' not in text and '<' not in text and '>' not in text and '/' not in text
                        textWithWordNumber = appendWordNumber( fgWRef, originalLanguageWord, text )
                        textEntry = f"{'\\wj ' if wJ and row[openQuoteColumnName] else ''}{row[openQuoteColumnName]}{textWithWordNumber}{row['pnc']}{row[closeQuoteColumnName]}{'\\wj*' if wJ and row[closeQuoteColumnName] else ''}"
                        assert '|' not in textEntry and '<' not in textEntry and '>' not in textEntry and '/' not in textEntry
                        # print( f"      {n} {BBB} {C}:{V} {textEntry=}" )
                        if textEntry:
                            thisVerseText = f'{thisVerseText} {textEntry.lstrip()}'
                            # thisBook.appendToLastLine( textEntry )
                    if '\\wj*' in textEntry:
                        wJ = False
                    footnoteText = ( row['footnotes']
                                        .replace( ' for Elihu</i>', ' for <i>Elihu</i>' ) # 1 Chr 6:27 x2
                                        .replace('<i>','\\+it ').replace('</i>','\\+it*')
                                        .replace( '<span class=|fnv|>', '\\xt ', ).replace( '</span>', '\\ft ', )
                                    )
                    assert '|' not in footnoteText and '<' not in footnoteText and '>' not in footnoteText and '/' not in footnoteText, f"{BBB} {C}:{V} {footnoteText=}\n from {row['footnotes']}"
                    footnote = f'\\f + \\fr {C}:{V} \\ft {footnoteText}\\f*' if row['footnotes'] else ''
                    assert '|' not in footnote and '<' not in footnote and '>' not in footnote and '/' not in footnote, f"{BBB} {C}:{V} {footnote=} from {row['footnotes']}"
                    textEntry = f"{footnote}{row['End text']}"
                    if textEntry:
                        assert '|' not in textEntry and '<' not in textEntry and '>' not in textEntry and '/' not in textEntry
                        # print( f"      {n} {fgWRef} appended (without html now) {textEntry=}" )
                        thisVerseText = f'{thisVerseText} {textEntry.lstrip()}'
                        # thisBook.appendToLastLine( textEntry )
                else: # should be just a simple text string (without any HTML)
                    text = original_text.rstrip()
                    assert '|' not in text and '<' not in text and '>' not in text and '/' not in text

                    footnoteText = ( row['footnotes']
                                        .replace( ' for Elihu</i>', ' for <i>Elihu</i>' ) # 1 Chr 6:27 x2
                                        .replace( '</i>Gaza</i>', '<i>Gaza</i>' ) # 1 Chr 7:28
                                        .replace('<i>','\\+it ').replace('</i>','\\+it*')
                                        .replace( '<span class=|fnv|>', '\\xt ', ).replace( '</span>', '\\ft ', )
                                    )
                    assert '|' not in footnoteText and '<' not in footnoteText and '>' not in footnoteText, f"{BBB} {C}:{V} {footnoteText=}\n from {row['footnotes']}"
                    footnote = f'\\f + \\fr {C}:{V} \\ft {footnoteText}\\f*' if row['footnotes'] else ''
                    assert '|' not in footnote and '<' not in footnote and '>' not in footnote, f"{BBB} {C}:{V} {footnote=} from {row['footnotes']}"
                    if row[openQuoteColumnName].startswith( '<span class=|reftext|><a href=|#|><b>' ) and row[openQuoteColumnName].endswith( '</b></a></span>' ): # A verse number after a d in PSA
                        assert BBB == 'PSA'
                        row[openQuoteColumnName] = ''
                    if '</span>' in row['pnc']: # Mat 17:20
                        assert BBB in ('MAT','MRK','LUK','JHN','CO1')
                        assert wJ
                        row['pnc'] = row['pnc'].replace( '</span>', '\\wj*' )
                    if '</span>' in row[closeQuoteColumnName]: # Luk 17:14
                        assert BBB in ('LUK','JHN')
                        assert wJ
                        row[closeQuoteColumnName] = row[closeQuoteColumnName].replace( '</span>', '\\wj*' )
                    if '</span>' in row['End text']: # Mat 3:14
                        assert BBB in ('MAT','MRK','LUK','JHN','ACT','CO1','CO2','HEB','REV')
                        # assert wJ # Do we have this wrong then at Mat 19:6 ????
                        row['End text'] = row['End text'].replace( '</span>', '' if footnote else '\\wj*' )
                    elif row['End text'] == '</div>': # Mat 27:37
                        assert fgRef in ('MAT_27:37','MRK_15:26','LUK_23:38','JHN_19:19','ACT_17:23','REV_17:5','REV_19:16') # inscriptions
                        row['End text'] = ''
                    textWithWordNumber = appendWordNumber( fgWRef, originalLanguageWord, text )
                    textEntry = f"{'\\wj ' if wJ and row[openQuoteColumnName] else ''}{row[openQuoteColumnName]}{textWithWordNumber}{row['pnc']}{row[closeQuoteColumnName]}{'\\wj*' if wJ and row[closeQuoteColumnName] else ''}{footnote}{row['End text']}"
                    # print( f"      {n} {BBB} {C}:{V} whole {textEntry=}" )
                    if textEntry:
                        assert '|' not in textEntry and '<' not in textEntry and '>' not in textEntry, f"{BBB} {C}:{V} {textEntry=}\n from {row}"
                        # print( f"      {n} {fgWRef} appended {textEntry=}" )
                        thisVerseText = f'{thisVerseText} {textEntry.lstrip()}'
                        # thisBook.appendToLastLine( textEntry )
                    if '\\wj*' in textEntry:
                        wJ = False
            elif 'MSB' in row and row['MSB'] and row['MSB'] != ' ': # and row['MSB'] != ' . . . ' and row['MSB'] != ' - ' and row['MSB'] != ' vvv ':
                thisSortNumber = int( row['Greek Sort'] )
                wordNumberInVerse = thisSortNumber - wordBSBOffset
                assert wordNumberInVerse >= 1, f"From {fgRef} {thisSortNumber=} ({wordBSBOffset=}) got {wordNumberInVerse=} for {original_text=}"
                original_text = row['MSB']
                assert original_text.count( '[' ) == original_text.count( ']' ), f"    {n} {BBB} {C}:{V} {original_text=}"
                assert original_text.count( '<i>' ) == original_text.count( '</i>' ), f"    {n} {BBB} {C}:{V} {original_text=}"
                # print( f"    {n} {BBB} {C}:{V} {original_text=}" )
                fgWRef = f'{fgRef}w{wordNumberInVerse}'
                if '<' in original_text: # e.g., a q2 in the middle of a verse
                    assert False, "We want to stop here"
                    for tt, textBit in enumerate( original_text.split( '<' ) ):
                        # print( f"      {n} {BBB} {C}:{V} {tt} {textBit=}" )
                        text = textBit.rstrip()
                        if text.startswith( 'p class=|indent2|>' ):
                            thisBook.addLine( 'q2', '' )
                            text = text[18:]
                        elif text.startswith( 'p class=|list2|>' ):
                            thisBook.addLine( 'li2', '' )
                            text = text[18:]
                        if wJ and text.endswith('</span>'): text = text[:-7]
                        assert '|' not in text and '<' not in text and '>' not in text and '/' not in text
                        textWithWordNumber = appendWordNumber( fgWRef, originalLanguageWord, text )
                        textEntry = f"{'\\wj ' if wJ and row[openQuoteColumnName] else ''}{row[openQuoteColumnName]}{textWithWordNumber}{row['Pnc']}{row[closeQuoteColumnName]}{'\\wj*' if wJ and row[closeQuoteColumnName] else ''}"
                        assert '|' not in textEntry and '<' not in textEntry and '>' not in textEntry and '/' not in textEntry
                        # print( f"      {n} {BBB} {C}:{V} {textEntry=}" )
                        if textEntry:
                            thisVerseText = f'{thisVerseText} {textEntry.lstrip()}'
                            # thisBook.appendToLastLine( textEntry )
                    if '\\wj*' in textEntry:
                        wJ = False
                    footnoteText = row['Footnotes'].replace('<i>','\\+it ').replace('</i>','\\+it*') \
                                        .replace( '<span class=|fnv|>', '\\xt ', ).replace( '</span>', '\\ft ', )
                    assert '|' not in footnoteText and '<' not in footnoteText and '>' not in footnoteText and '/' not in footnoteText, f"{BBB} {C}:{V} {footnoteText=}\n from {row['Footnotes']}"
                    footnote = f'\\f + \\fr {C}:{V} \\ft {footnoteText}\\f*' if row['Footnotes'] else ''
                    assert '|' not in footnote and '<' not in footnote and '>' not in footnote and '/' not in footnote, f"{BBB} {C}:{V} {footnote=} from {row['Footnotes']}"
                    textEntry = f"{footnote}{row['End text']}"
                    if textEntry:
                        assert '|' not in textEntry and '<' not in textEntry and '>' not in textEntry and '/' not in textEntry
                        # print( f"      {n} {BBB} {C}:{V} appended {textEntry=}" )
                        thisVerseText = f'{thisVerseText} {textEntry.lstrip()}'
                        # thisBook.appendToLastLine( textEntry )
                else: # should be just a simple text string (without any HTML)
                    text = original_text.rstrip()
                    assert '|' not in text and '<' not in text and '>' not in text and '/' not in text
                    footnoteText = row['Footnotes'].replace('<i>','\\+it ').replace('</i>','\\+it*') \
                                        .replace( '<span class=|fnv|>', '\\xt ', ).replace( '</span>', '\\ft ', )
                    assert '|' not in footnoteText and '<' not in footnoteText and '>' not in footnoteText, f"{BBB} {C}:{V} {footnoteText=}\n from {row['Footnotes']}"
                    footnote = f'\\f + \\fr {C}:{V} \\ft {footnoteText}\\f*' if row['Footnotes'] else ''
                    assert '|' not in footnote and '<' not in footnote and '>' not in footnote, f"{BBB} {C}:{V} {footnote=} from {row['Footnotes']}"
                    if '</span>' in row['Pnc']: # Mat 18:23
                        assert BBB in ('MAT','MRK','LUK','JHN','CO1')
                        assert wJ
                        row['Pnc'] = row['Pnc'].replace( '</span>', '\\wj*' )
                    if '</span>' in row[closeQuoteColumnName]: # Mat 17:21
                        assert BBB in ('MAT','MRK','LUK','JHN')
                        assert wJ
                        row[closeQuoteColumnName] = row[closeQuoteColumnName].replace( '</span>', '\\wj*' )
                    if '</span>' in row['End text']: # Mat 3:15
                        assert BBB in ('MAT','MRK','LUK','JHN','ACT','CO1','CO2','HEB','REV')
                        # assert wJ # Do we have this wrong then at Mat 19:6 ????
                        row['End text'] = row['End text'].replace( '</span>', '' if footnote else '\\wj*' )
                    elif row['End text'] == '</div>': # Mat 27:37
                        assert fgRef in ('MAT_27:37','MRK_15:26','LUK_23:38','JHN_19:19','ACT_17:23','REV_17:5','REV_19:16') # inscriptions
                        row['End text'] = ''
                    textWithWordNumber = appendWordNumber( fgWRef, originalLanguageWord, text )
                    textEntry = f"{'\\wj ' if wJ and row[openQuoteColumnName] else ''}{row[openQuoteColumnName]}{textWithWordNumber}{row['Pnc']}{row[closeQuoteColumnName]}{'\\wj*' if wJ and row[closeQuoteColumnName] else ''}{footnote}{row['End text']}"
                    # print( f"      {n} {BBB} {C}:{V} whole {textEntry=}" )
                    if textEntry:
                        assert '|' not in textEntry and '<' not in textEntry and '>' not in textEntry
                        thisVerseText = f'{thisVerseText} {textEntry.lstrip()}'
                        # thisBook.appendToLastLine( textEntry )
                    if '\\wj*' in textEntry:
                        wJ = False

        if lastBBB: # Save the final book
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Stashing final {self.abbreviation} book: {thisBook.BBB=}…" )
            self.stashBook( thisBook )

        totalWordCount = wordMatchCounts['matched'] + wordMatchCounts['unmatched']
        if wordMatchCounts['unmatched']:
            logging.warning( f"CSVBible {self.abbreviation} {filepath.name}: {wordMatchCounts['unmatched']:,} of {totalWordCount:,} translated words couldn't be matched to the word table (use logging level INFO to list them)" )
        elif totalWordCount:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"CSVBible {self.abbreviation} {filepath.name}: All {totalWordCount:,} translated words matched to the word table" )
    # end of CSVBible._loadBereanWoordTable

    def _loadBereanTables( self ) -> None:
        """
        Load the Berean Bible table(s) with all of their own information, i.e., like loading a USFM Bible.

        (Unlike _loadBereanSpreadsheetTable(), the words aren't linked to the OET-LV word tables.)
        """
        for BBB,lines in convertBereanTables( self.bereanTableFilepaths, self.givenName, self.specifiedBooks ).items():
            thisBook = BibleBook( self, BBB )
            thisBook.objectNameString = 'CSV Bible Book object'
            thisBook.objectTypeString = 'CSV'
            for marker,text in lines: thisBook.addLine( marker, text )
            self.stashBook( thisBook )
    # end of CSVBible._loadBereanTables

    def load( self ) -> None:
        """
        Assumes self.sourceFilepath is set
            (If not, use loadBooks() instead.)

        Load a single source file and load book elements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"CSVBible: Loading {self.sourceFilepath}…" )
        assert self.sourceFilepath is not None

        if self.bereanTableFilepaths: self._loadBereanTables()
        else: self._loadFile( self.sourceFilepath )
        self.doPostLoadProcessing()
    # end of CSVBible.load


    def _loadBooks( self ):
        """
        Assumes self.sourceFilepath is not set
            (If not, use load() instead.)

        Finds and loads multiple source files and load book elements.
        """
        if self.sourceFilepath:
            return self.load()
        # else: # we have a folder
        assert self.sourceBookFileExtension
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading books from {self.sourceFolder}…" )

        tempBookStore = {}
        for filename in os.listdir( self.sourceFolder ):
            # dPrint( 'Info', DEBUGGING_THIS_MODULE, f"  {filename=}" )
            if filename.endswith( f'.{self.sourceBookFileExtension}' ):
                filenameStart = filename[:-4]
                if filenameStart in ('AC24','ACT24'): # from RP-GNT (renamed upstream 2023)
                    continue # Alternative longer reading of Acts 24:6-8 (not in the main ACT file)
                if filenameStart == 'PA': # from RP-GNT
                    continue # Pericope Adulterae (John 7:53-8:11) -- already included in the main JOH file
                BBB = bos_books_codes_py.english_name_to_bos_book_code( filenameStart )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                    dPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Got {BBB=} from {filenameStart=}")
                self._loadFile( os.path.join( self.sourceFolder, filename ), tempBookStore )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
            dPrint( 'Info', DEBUGGING_THIS_MODULE, f"{len(tempBookStore)}" )

        # Now save the books in the right Biblical order
        for BBB in bos_books_codes_py.get_all_bos_book_codes():
            if BBB in tempBookStore:
                self.stashBook( tempBookStore[BBB] )

        self.doPostLoadProcessing()
    # end of VPLBible._loadBooks


    def loadBooks( self ):
        """
        Assumes self.sourceFilepath is not set
            (If not, use load() instead.)

        Finds and loads multiple source files and load book elements.
        """
        self.specifiedBooks = None
        return self._loadBooks()
    # end of VPLBible.loadBooks


    def loadSpecifiedBooks( self, desiredBookList ):
        """
        Assumes self.sourceFilepath is not set
            (If not, use load() instead.)

        Finds and loads multiple source files and load book elements.
        """
        assert desiredBookList
        self.specifiedBooks = desiredBookList
        return self._loadBooks()
    # end of VPLBible.loadSpecifiedBooks
# end of CSVBible class



def testCSV( CSVfolder ) -> None:
    # Crudely demonstrate the CSV Bible class
    from BibleOrgSys.Reference import VerseReferences

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Demonstrating the CSV Bible class…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder is {CSVfolder!r}" )
    vb = CSVBible( CSVfolder, "demo" )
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
# end of testCSV


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    import random

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolders =  ( BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'CSVTest1/'),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'CSVTest2/') )


    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        testFolder = random.choice( testFolders )
        result1 = CSVBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "CSV TestA1", result1 )

        result2 = CSVBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "CSV TestA2", result2 )

        result3 = CSVBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "CSV TestA3", result3 )
        #result3.loadMetadataFile( os.path.join( testFolder, "BooknamesMetadata.txt" ) )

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
                results = pool.map( testCSV, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nCSV D{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testCSV( someFolder )
# end of CSVBible.briefDemo

BEREAN_SPREADSHEET_DEMO_BOOKS = ('AMO', 'MRK', 'EPH') # A representative OT + two NT books for the speed test


def speedComparisonDemo() -> None:
    """
    Times loading the whole Berean (BibleHub) spreadsheet word-table Bible versus loading
    just a few requested books, and verifies that the requested books' verse text matches.

    This only runs if the Berean source data can be found (it's not part of the repo's
    small test data folders). The expected location is
    'OpenBibleData/copiedBibles/English/Berean.Bible/BSB' alongside the repo, but we also
    search a couple of common alternatives so this test is harmless when the data is absent.
    """
    import time

    candidateFolders = [
        Path('/srv/FreelyGiven/OpenBibleData/copiedBibles/English/Berean.Bible/BSB'),
        Path('OpenBibleData/copiedBibles/English/Berean.Bible/BSB'),
        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'Berean.Bible/BSB' ),
    ]
    bereanFolder = None
    for candidate in candidateFolders:
        if candidate.joinpath( 'bsb_tables.tsv' ).is_file():
            bereanFolder = candidate
            break
    if bereanFolder is None:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE,
                    "Skipping the Berean speed-comparison test (couldn't find the BSB spreadsheet data)." )
        return

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nSpeed comparison using the full Berean spreadsheet at {bereanFolder}…" )

    # 1. A full load of every book
    fullVB = CSVBible( bereanFolder, 'bsb_tables', 'BSB' )
    tStart = time.time()
    fullVB.load()
    fullTime = time.time() - tStart
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"    Full load of all {len(fullVB)} books took {fullTime:.2f} s" )

    # 2. A load of only a few requested books
    fewVB = CSVBible( bereanFolder, 'bsb_tables', 'BSB' )
    fewVB.specifiedBooks = list( BEREAN_SPREADSHEET_DEMO_BOOKS )
    tStart = time.time()
    fewVB.load()
    fewTime = time.time() - tStart
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE,
                f"    Load of only {len(fewVB)} book(s) {BEREAN_SPREADSHEET_DEMO_BOOKS} took {fewTime:.2f} s" )

    if fullTime > 0:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"    => few-books load is {fullTime/fewTime:.1f}x faster than the full load" )

    # 3. Verify the few-books load produces identical verse text to the full load
    #    for the books that were requested.
    mismatches = checked = 0
    for BBB in BEREAN_SPREADSHEET_DEMO_BOOKS:
        fewBook = fewVB.books.get( BBB )
        fullBook = fullVB.books.get( BBB )
        if fewBook is None or fullBook is None:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"    WARNING: {BBB} missing from one of the loads" )
            continue
        versification, *_ = fullBook.getVersification()
        for chapter, numVerses in versification:
            for verse in range( 1, int( numVerses ) + 1 ):
                checked += 1
                reference = ( BBB, str( chapter ), str( verse ) )
                fullText = fullVB.getVerseText( reference )
                fewText = fewVB.getVerseText( reference )
                if fullText != fewText:
                    mismatches += 1
                    if mismatches <= 5:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                            vPrint( 'Normal', DEBUGGING_THIS_MODULE,
                                    f"    MISMATCH {reference}:\n        full: {fullText!r}\n        few : {fewText!r}" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE,
                f"    Compared {checked:,} verse(s) of {BEREAN_SPREADSHEET_DEMO_BOOKS} between the two loads: {mismatches} mismatch(es)" )
    assert mismatches == 0, f"{mismatches} verse mismatches between the few-books and full loads!"
# end of speedComparisonDemo


def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolders =  ( BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'CSVTest1/'),
                    BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'CSVTest2/') )

    speedComparisonDemo() # Compare full-load vs few-books-load timing on the real Berean data (if available)

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        for testFolder in testFolders:
            result1 = CSVBibleFileCheck( testFolder )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "CSV TestA1", result1 )

            result2 = CSVBibleFileCheck( testFolder, autoLoad=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "CSV TestA2", result2 )

            result3 = CSVBibleFileCheck( testFolder, autoLoadBooks=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "CSV TestA3", result3 )
            #result3.loadMetadataFile( os.path.join( testFolder, "BooknamesMetadata.txt" ) )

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
                results = pool.map( testCSV, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nCSV D{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testCSV( someFolder )
# end of CSVBible.fullDemo

if __name__ == '__main__':
    multiprocessing.set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of CSVBible.py
