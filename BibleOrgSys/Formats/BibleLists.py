#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# BibleLists.py
#
# Module writing lists of the headings, notes, characters, and words in a Bible
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for writing lists (as TXT, CSV, XML, and HTML files) of the headings, notes, characters, and words in a Bible.

    createListFiles( BibleObject, outputFolderpath:Path )

The code was moved here from BibleWriter.py in December 2026.
"""
from pathlib import Path
import logging
import os
import re

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
import usfm_markers_py


LAST_MODIFIED_DATE = '2026-12-28' # by Claude for RJH
SHORT_PROGRAM_NAME = "BibleLists"
PROGRAM_NAME = "Bible lists exporter"
PROGRAM_VERSION = '0.02'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


# The charset must be declared, otherwise browsers can guess wrongly and show, e.g., ‘ as â€˜
HTML_START = '<!DOCTYPE html>\n<html><head><meta charset="utf-8"><title>{title}</title></head>\n<body><h1>{title}</h1>\n'


logger = logging.getLogger( SHORT_PROGRAM_NAME )


def createListFiles( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Write lists (as TXT, CSV, XML, and HTML files) of:
        the main headings (book titles) and section headings (with any section references),
        the footnotes (and endnotes) and cross-references,
        the character counts (all text, and main text only), sorted by character and by count,
        the word counts (from the discovery results) (all text, and main text only, and both case-insensitive),
            sorted by word and by count.
    Returns False if the discovery results have no word counts.

    Called by BibleWriter.makeLists (which does the set-up).
    """
    # Create separate sub-folders
    txtOutputFolder = os.path.join( outputFolderpath, 'TXT/' )
    if not os.access( txtOutputFolder, os.F_OK ): os.makedirs( txtOutputFolder ) # Make the empty folder if there wasn't already one there
    csvOutputFolder = os.path.join( outputFolderpath, 'CSV/' )
    if not os.access( csvOutputFolder, os.F_OK ): os.makedirs( csvOutputFolder ) # Make the empty folder if there wasn't already one there
    xmlOutputFolder = os.path.join( outputFolderpath, 'XML/' )
    if not os.access( xmlOutputFolder, os.F_OK ): os.makedirs( xmlOutputFolder ) # Make the empty folder if there wasn't already one there
    htmlOutputFolder = os.path.join( outputFolderpath, 'HTML/' )
    if not os.access( htmlOutputFolder, os.F_OK ): os.makedirs( htmlOutputFolder ) # Make the empty folder if there wasn't already one there

    #def countWords( marker, segment, location ):
        #""" Breaks the segment into words and counts them.
        #"""
        #def stripWordEndsPunctuation( word ):
            #"""Removes leading and trailing punctuation from a word.
                #Returns the "clean" word."""
            #while word and word[0] in InternalBibleBook.LEADING_WORD_PUNCT_CHARS:
                #word = word[1:] # Remove leading punctuation
            #while word and word[-1] in InternalBibleBook.TRAILING_WORD_PUNCT_CHARS:
                #word = word[:-1] # Remove trailing punctuation
            #if  '<' in word or '>' in word or '"' in word: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BibleWriter.makeLists: Need to escape HTML chars here 3s42", BBB, C, V, repr(word) )
            #return word
        ## end of stripWordEndsPunctuation

        #words = segment.replace('—',' ').replace('–',' ').split() # Treat em-dash and en-dash as word break characters
        #for j,rawWord in enumerate(words):
            #if marker=='c' or marker=='v' and j==1 and rawWord.isdigit(): continue # Ignore the chapter and verse numbers (except ones like 6a)
            #word = rawWord
            #for internalMarker in InternalBibleBook.INTERNAL_SFMS_TO_REMOVE: word = word.replace( internalMarker, '' )
            #word = stripWordEndsPunctuation( word )
            #if word and not word[0].isalnum():
                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, word, stripWordEndsPunctuation( word ) )
                #if len(word) > 1:
                    #if BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter.makeLists: {BBB} {C}:{V} " + f"Have unexpected character starting word {word!r}" )
                    #word = word[1:]
            #if word: # There's still some characters remaining after all that stripping
                #if BibleOrgSysGlobals.verbosityLevel > 3: # why???
                    #for k,char in enumerate(word):
                        #if not char.isalnum() and (k==0 or k==len(word)-1 or char not in InternalBibleBook.MEDIAL_WORD_PUNCT_CHARS):
                            #if BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter.makeLists: {BBB} {C}:{V} " + f"Have unexpected {char!r} in word {word!r}" )
                #lcWord = word.lower()
                #isAReferenceOrNumber = True
                #for char in word:
                    #if not char.isdigit() and char not in ':-,.': isAReferenceOrNumber = False; break
                #if not isAReferenceOrNumber:
                    #allWordCounts[word] = 1 if word not in allWordCounts else allWordCounts[word] + 1
                    #allCaseInsensitiveWordCounts[lcWord] = 1 if lcWord not in allCaseInsensitiveWordCounts else allCaseInsensitiveWordCounts[lcWord] + 1
                    #if location == "main":
                        #mainTextWordCounts[word] = 1 if word not in mainTextWordCounts else mainTextWordCounts[word] + 1
                        #mainTextCaseInsensitiveWordCounts[lcWord] = 1 if lcWord not in mainTextCaseInsensitiveWordCounts else mainTextCaseInsensitiveWordCounts[lcWord] + 1
                ##else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "excluded reference or number", word )
    ## end of countWords


    def printWordCounts( typeString:str, dictionary:dict[str,int] ) -> None:
        """
        Given a description and a dictionary,
            sorts and writes the word count data to text, csv, xml, and html files
            (once sorted by word, and once sorted by count),
            with the sort key in the first column.
        """
        import csv
        for sortName, sortedWords in ( ('word', sorted( dictionary )),
                                       ('count', sorted( dictionary, key=lambda word: (dictionary[word],word) )) ):
            title = BibleOrgSysGlobals.makeSafeXML( f"{typeString.replace('_',' ')} sorted by {sortName}" )
            filenamePortion = BibleOrgSysGlobals.makeSafeFilename( f'{typeString}_sorted_by_{sortName}.' )
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Writing '{filenamePortion}*'…" )
            countFirst = sortName == 'count'
            with open( os.path.join( txtOutputFolder, filenamePortion )+'txt', 'wt', encoding='utf-8' ) as txtFile, \
                 open( os.path.join( csvOutputFolder, filenamePortion )+'csv', 'wt', encoding='utf-8', newline='' ) as csvFile, \
                 open( os.path.join( xmlOutputFolder, filenamePortion )+'xml', 'wt', encoding='utf-8' ) as xmlFile, \
                 open( os.path.join( htmlOutputFolder, filenamePortion )+'html', 'wt', encoding='utf-8' ) as htmlFile:
                if BibleOrgSysGlobals.prependBOMFlag:
                    txtFile.write( BibleOrgSysGlobals.BOM )
                csvWriter = csv.writer( csvFile )
                csvWriter.writerow( ('Count','Word') if countFirst else ('Word','Count') )
                xmlFile.write( '<?xml version="1.0" encoding="utf-8"?>\n<entries>\n' )
                htmlFile.write( HTML_START.format( title=title ) )
                htmlFile.write( '<table><tr><th>Count</th><th>Word</th></tr>\n' if countFirst else '<table><tr><th>Word</th><th>Count</th></tr>\n' )
                for word in sortedWords:
                    if BibleObject.doExtraChecking: assert ' ' not in word
                    count, safeWord = dictionary[word], BibleOrgSysGlobals.makeSafeXML( word )
                    if countFirst:
                        txtFile.write( f'{count} {word}\n' )
                        csvWriter.writerow( (count, word) )
                        xmlFile.write( f'<entry><count>{count}</count><word>{safeWord}</word></entry>\n' )
                        htmlFile.write( f'<tr><td>{count}</td><td>{safeWord}</td></tr>\n' )
                    else:
                        txtFile.write( f'{word} {count}\n' )
                        csvWriter.writerow( (word, count) )
                        xmlFile.write( f'<entry><word>{safeWord}</word><count>{count}</count></entry>\n' )
                        htmlFile.write( f'<tr><td>{safeWord}</td><td>{count}</td></tr>\n' )
                xmlFile.write( '</entries>' )
                htmlFile.write( '</table></body></html>' )
    # end of printWordCounts


    ## Initialise all our counters
    #allWordCounts, allCaseInsensitiveWordCounts = {}, {}
    #mainTextWordCounts, mainTextCaseInsensitiveWordCounts = {}, {}


    ## Determine all the counts
    #for BBB,bookObject in BibleObject.books.items():
        #C, V = '-1', '0' # Just for error messages
        #for entry in bookObject._processedLines:
            #marker, text, cleanText, extras = entry.getMarker(), entry.getText(), entry.getCleanText(), entry.getExtras()
            #if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker=='v=':
                #continue # Just ignore added markers — not needed here

            ## Keep track of where we are for more helpful error messages
            #if marker=='c' and text: C, V = text.split()[0], '0'
            #elif marker=='v' and text: V = text.split()[0]

            #if text and usfm_markers_py.isPrinted(marker): # process this main text
                #countWords( marker, cleanText, "main" )

            #if extras:
                #for extra in extras: # do any footnotes and cross-references
                    #extraType, extraIndex, extraText, cleanExtraText = extra
                    #if BibleOrgSysGlobals.debugFlag:
                        #assert extraText # Shouldn't be blank
                        ##assert extraText[0] != '\\' # Shouldn't start with backslash code
                        #assert extraText[-1] != '\\' # Shouldn't end with backslash code
                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, extraType, extraIndex, len(text), "'"+extraText+"'", "'"+cleanExtraText+"'" )
                        #assert extraIndex >= 0
                        ##assert 0 <= extraIndex <= len(text)+3
                        ##assert extraType in ('fn','xr',)
                        #assert '\\f ' not in extraText and '\\f*' not in extraText and '\\x ' not in extraText and '\\x*' not in extraText # Only the contents of these fields should be in extras
                    #countWords( extraType, cleanExtraText, "notes" )

    def printCharacterCounts( typeString:str, counts:dict[str,int] ) -> None:
        """
        Given a description and a dictionary of character counts,
            sorts them and writes them to text, csv, xml, and html files
            (once sorted by character, and once sorted by count),
            showing the Unicode code point and name of each character,
            with the sort key in the first column.
        """
        import csv, unicodedata
        def getDisplay( char:str ) -> str:
            """ Show a combining mark on a dotted circle, and nothing for spaces and control characters. """
            if unicodedata.combining( char ): return f'◌{char}'
            return char if char.isprintable() and not char.isspace() else ''
        def getName( char:str ) -> str:
            return unicodedata.name( char, '' ) or f'<{unicodedata.category( char )}>' # e.g., <Cc> for a control character
        for sortName, sortedChars in ( ('character', sorted( counts )),
                                       ('count', sorted( counts, key=lambda char: (counts[char],char) )) ):
            title = BibleOrgSysGlobals.makeSafeXML( f"{typeString.replace('_',' ')} sorted by {sortName}" )
            filenamePortion = BibleOrgSysGlobals.makeSafeFilename( f'{typeString}_sorted_by_{sortName}.' )
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Writing '{filenamePortion}*'…" )
            with open( os.path.join( txtOutputFolder, filenamePortion )+'txt', 'wt', encoding='utf-8' ) as txtFile, \
                 open( os.path.join( csvOutputFolder, filenamePortion )+'csv', 'wt', encoding='utf-8', newline='' ) as csvFile, \
                 open( os.path.join( xmlOutputFolder, filenamePortion )+'xml', 'wt', encoding='utf-8' ) as xmlFile, \
                 open( os.path.join( htmlOutputFolder, filenamePortion )+'html', 'wt', encoding='utf-8' ) as htmlFile:
                if BibleOrgSysGlobals.prependBOMFlag:
                    txtFile.write( BibleOrgSysGlobals.BOM )
                csvWriter = csv.writer( csvFile )
                countFirst = sortName == 'count'
                csvWriter.writerow( ('Count','Character','CodePoint','Name') if countFirst else ('Character','CodePoint','Name','Count') )
                xmlFile.write( '<?xml version="1.0" encoding="utf-8"?>\n<entries>\n' )
                htmlFile.write( HTML_START.format( title=title ) )
                htmlFile.write( '<table><tr><th>Count</th><th>Character</th><th>Code point</th><th>Name</th></tr>\n' if countFirst
                                else '<table><tr><th>Character</th><th>Code point</th><th>Name</th><th>Count</th></tr>\n' )
                for char in sortedChars:
                    display, codePoint, name, count = getDisplay( char ), f'U+{ord(char):04X}', getName( char ), counts[char]
                    fields = (display, codePoint, name)
                    txtFile.write( '\t'.join( (str(count),)+fields if countFirst else fields+(str(count),) ) + '\n' )
                    csvWriter.writerow( (count,)+fields if countFirst else fields+(count,) )
                    xmlFields = f'<character>{BibleOrgSysGlobals.makeSafeXML(display)}</character><codePoint>{codePoint}</codePoint><name>{BibleOrgSysGlobals.makeSafeXML(name)}</name>'
                    xmlFile.write( f'<entry><count>{count}</count>{xmlFields}</entry>\n' if countFirst else f'<entry>{xmlFields}<count>{count}</count></entry>\n' )
                    htmlFields = f'<td>{BibleOrgSysGlobals.makeSafeXML(display)}</td><td>{codePoint}</td><td>{BibleOrgSysGlobals.makeSafeXML(name)}</td>'
                    htmlFile.write( f'<tr><td>{count}</td>{htmlFields}</tr>\n' if countFirst else f'<tr>{htmlFields}<td>{count}</td></tr>\n' )
                xmlFile.write( '</entries>' )
                htmlFile.write( '</table></body></html>' )
    # end of printCharacterCounts


    # Count the characters (the word counts come from the discovery results)
    #   Main text is the same as for the word counts (printed markers and verse text, but not chapter and verse numbers) plus any continuation text (p~)
    #   and all text also includes the footnotes, endnotes, and cross-references (without their callers).
    from collections import Counter
    USFM_MARKER_RE = re.compile( r'\\\+?[a-z][a-z0-9-]*\*?\s?' )
    mainTextCharacterCounts, notesCharacterCounts = Counter(), Counter()
    for bookObject in BibleObject.books.values():
        for entry in bookObject._processedLines:
            marker, cleanText, extras = entry.getMarker(), entry.getCleanText(), entry.getExtras()
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS: continue # Just ignore added markers
            if cleanText and marker not in ('c','v') and (marker in ('v~','p~') or usfm_markers_py.is_printed( marker )):
                mainTextCharacterCounts.update( USFM_MARKER_RE.sub( '', cleanText ) )
            for extra in extras or ():
                if extra.getType() not in ('fn','en','xr'): continue # Not notes, e.g., figures, word attributes, published verse numbers
                callerAndNote = ( extra.getCleanText() or '' ).split( None, 1 )
                if len(callerAndNote) == 2: # Ignore the caller
                    notesCharacterCounts.update( USFM_MARKER_RE.sub( '', callerAndNote[1] ) )

    def printTable( typeString:str, columnNames:tuple[str,...], rows:list[list[str]] ) -> None:
        """
        Given a description, the column names (starting with Book, Chapter, Verse), and the rows (in Bible order),
            writes them to text, csv, xml, and html files.
        The text and html files combine the book, chapter, and verse into one reference column.
        """
        import csv
        title = BibleOrgSysGlobals.makeSafeXML( typeString.replace('_',' ') )
        filenamePortion = BibleOrgSysGlobals.makeSafeFilename( f'{typeString}.' )
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Writing '{filenamePortion}*'…" )
        assert columnNames[:3] == ('Book','Chapter','Verse')
        xmlTags = [ (lambda parts: parts[0].lower() + ''.join( part.capitalize() for part in parts[1:] ))( re.split( '[- ]', columnName ) )
                    for columnName in columnNames] # e.g., Cross-references -> crossReferences
        with open( os.path.join( txtOutputFolder, filenamePortion )+'txt', 'wt', encoding='utf-8' ) as txtFile, \
             open( os.path.join( csvOutputFolder, filenamePortion )+'csv', 'wt', encoding='utf-8', newline='' ) as csvFile, \
             open( os.path.join( xmlOutputFolder, filenamePortion )+'xml', 'wt', encoding='utf-8' ) as xmlFile, \
             open( os.path.join( htmlOutputFolder, filenamePortion )+'html', 'wt', encoding='utf-8' ) as htmlFile:
            if BibleOrgSysGlobals.prependBOMFlag:
                txtFile.write( BibleOrgSysGlobals.BOM )
            csvWriter = csv.writer( csvFile )
            csvWriter.writerow( columnNames )
            xmlFile.write( '<?xml version="1.0" encoding="utf-8"?>\n<entries>\n' )
            htmlFile.write( HTML_START.format( title=title ) )
            htmlFile.write( '<table><tr><th>Reference</th>' + ''.join( f'<th>{columnName}</th>' for columnName in columnNames[3:] ) + '</tr>\n' )
            for row in rows:
                BBB, C, V = row[:3]
                reference = f'{BBB} {C}:{V}' if C else BBB
                txtFile.write( '\t'.join( [reference] + list(row[3:]) ).rstrip( '\t' ) + '\n' )
                csvWriter.writerow( row )
                xmlFile.write( '<entry>' + ''.join( f'<{xmlTag}>{BibleOrgSysGlobals.makeSafeXML(field)}</{xmlTag}>'
                                            for n,(xmlTag,field) in enumerate( zip( xmlTags, row ) ) if field or n < 3 ) + '</entry>\n' )
                htmlFile.write( f'<tr><td>{reference}</td>' + ''.join( f'<td>{BibleOrgSysGlobals.makeSafeXML(field)}</td>' for field in row[3:] ) + '</tr>\n' )
            xmlFile.write( '</entries>' )
            htmlFile.write( '</table></body></html>' )
    # end of printTable


    # Collect the main headings (book titles, including introduction titles)
    #   and the section headings (major, normal, and introduction sections) with any following section references,
    #   along with the chapter and verse that each heading comes before (blank before chapter one)
    MAIN_HEADING_RE, SECTION_HEADING_RE = re.compile( r'i?mte?\d?$' ), re.compile( r'(ms|s|is)\d?$' )
    mainHeadings, sectionHeadings = [], []
    for BBB,bookObject in BibleObject.books.items():
        C = V = ''
        pendingHeadings = [] # Waiting for the following verse number
        lastSectionHeading = None # For adding following section references to
        for entry in bookObject._processedLines:
            marker, cleanText = entry.getMarker(), entry.getCleanText()
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS: continue # Just ignore added markers
            if marker == 'c': C, V = (cleanText or '').strip(), '0'
            elif marker == 'v': V = (cleanText or '').strip()
            if marker in ('v','v~','p~'): # We've found where the pending headings go
                for heading in pendingHeadings: heading[1], heading[2] = C, V
                pendingHeadings = []
            headingText = USFM_MARKER_RE.sub( '', cleanText or '' ).strip()
            if marker in ('mr','sr','r') and lastSectionHeading is not None:
                if headingText:
                    lastSectionHeading[5] = f'{lastSectionHeading[5]} {headingText}'.strip()
                continue
            lastSectionHeading = None
            if headingText and (MAIN_HEADING_RE.match( marker ) or SECTION_HEADING_RE.match( marker )):
                heading = [BBB, C, V, marker, headingText, '']
                if MAIN_HEADING_RE.match( marker ): mainHeadings.append( heading )
                else: sectionHeadings.append( heading ); lastSectionHeading = heading
                if C and marker not in ('mte','mte1','mte2','imte','imte1','imte2'): # (book) ending titles go after the last verse
                    pendingHeadings.append( heading )
    HEADINGS_COLUMN_NAMES = ('Book','Chapter','Verse','Marker','Heading','References')
    printTable( 'Main_headings', HEADINGS_COLUMN_NAMES, mainHeadings )
    printTable( 'Section_headings', HEADINGS_COLUMN_NAMES, sectionHeadings )

    # Collect the footnotes (and endnotes) and cross-references
    #   with their callers and origin references (e.g., from \\fr or \\xo) separated out from the note text
    ORIGIN_RE = re.compile( r'\\(?:fr|xo) ([^\\]*)' )
    footnotes, crossReferences = [], []
    for BBB,bookObject in BibleObject.books.items():
        C = V = ''
        for entry in bookObject._processedLines:
            marker = entry.getMarker()
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS: continue # Just ignore added markers
            if marker == 'c': C, V = (entry.getCleanText() or '').strip(), '0'
            elif marker == 'v': V = (entry.getCleanText() or '').strip()
            for extra in entry.getExtras() or ():
                extraType = extra.getType()
                if extraType not in ('fn','en','xr'): continue
                callerAndNote = ( extra.getCleanText() or '' ).split( None, 1 )
                caller, noteText = ( callerAndNote[0], callerAndNote[1] if len(callerAndNote)==2 else '' ) \
                                    if callerAndNote and not callerAndNote[0].startswith( '\\' ) else ( '', ' '.join( callerAndNote ) )
                origin = ''
                originMatch = ORIGIN_RE.search( extra.getText() or '' )
                if originMatch and (originText := originMatch.group( 1 ).strip()):
                    prefixMatch = re.match( r'\\(?:fr|xo) ', noteText ) # The clean text keeps the first origin marker
                    if prefixMatch and noteText[prefixMatch.end():].startswith( originText ):
                        origin, noteText = originText, noteText[prefixMatch.end()+len(originText):]
                noteText = ' '.join( USFM_MARKER_RE.sub( ' ', noteText ).split() ) # Any other origins (sub-labels) are kept as text
                if noteText:
                    if extraType == 'xr': crossReferences.append( [BBB, C, V, caller, origin, noteText] )
                    else: footnotes.append( [BBB, C, V, extraType, caller, origin, noteText] )
    printTable( 'Footnotes', ('Book','Chapter','Verse','Type','Caller','Origin','Footnote'), footnotes )
    printTable( 'Cross-references', ('Book','Chapter','Verse','Caller','Origin','Cross-references'), crossReferences )

    # Now sort the lists and write them each twice (sorted by word and sorted by count)
    printCharacterCounts( 'All_character_counts', mainTextCharacterCounts + notesCharacterCounts )
    printCharacterCounts( 'Main_text_character_counts', mainTextCharacterCounts )
    #   The word counts come from the (combined) discovery results
    missingWordCountKeys = []
    for typeString,key in ( ('All_word_counts','allWordCounts'), ('Main_text_word_counts','mainTextWordCounts'),
                            ('All_word_counts_case_insensitive','allCaseInsensitiveWordCounts'),
                            ('Main_text_word_counts_case_insensitive','mainTextCaseInsensitiveWordCounts') ):
        try: wordCounts = BibleObject.discoveryResults['ALL'][key]
        except KeyError:
            logger.error( f"BibleWriter.makeLists: Discovery results for {BibleObject.abbreviation or BibleObject.name} have no '{key}' so can't write {typeString} lists" )
            missingWordCountKeys.append( key )
        else: printWordCounts( typeString, wordCounts )
    if len(missingWordCountKeys) == 4: # None of the word lists could be written
        return False

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.makeLists finished successfully." )
    return True
# end of BibleLists.createListFiles
