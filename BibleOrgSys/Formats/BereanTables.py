#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# BereanTables.py
#
# Module converting the Berean Bible (BSB/MSB) translation tables to USFM lines
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module converting the Berean Bible (BSB/MSB) translation tables to USFM lines.

The tables are tab-separated files with a row for each Hebrew/Greek word
    (exported from the bsb_tables.xlsx spreadsheet, etc.).
They have more information than the publisher's own USFM files:
    the words that were added by the translators, the words of Jesus, and the Strong's numbers.

This only needs the tables themselves. But if CSVBible gives us row numbers from the OET-LV word tables,
    then the words are linked to those (with ¦ numbers like an ESFM Bible) instead of having Strong's numbers.

The tables have some small mistakes. Known ones are corrected here.
    Any others are logged, and then we carry on as best we can.

CHANGELOG:
    2026-12-30 Created from the converter in the Bible Drop Box's makeDemoSubmissions.py
    2026-12-30 Keep the Strong's numbers of words that were translated together with the previous or next word,
                and count the Strong's numbers that aren't kept
    2027-01-01 Put the first line of Zechariah 12:1 in the verse (rather than in front of it like a psalm title)
"""
from collections import Counter
from pathlib import Path
import logging
import re

import bos_books_codes_py


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "BereanTables"
PROGRAM_NAME = "Berean Bible tables converter"
PROGRAM_VERSION = '0.21'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


# HTML paragraph classes: (USFM marker, starts a new group (so has a blank line before it), is red (words of Jesus))
PARAGRAPH_CLASSES = {
    'reg':('m',True,False), 'red':('m',True,True), 'tab1stline':('pmo',True,False), 'tab1stlinered':('pmo',True,True), 'tab1':('pmo',False,False),
    'indent1stline':('q1',True,False), 'indent1stlinered':('q1',True,True), 'indent1':('q1',False,False), 'indentred1':('q1',False,True),
    'indent2':('q2',False,False), 'indentred2':('q2',False,True),
    'list1stline':('li1',True,False), 'list1':('li1',False,False), 'list2':('li2',False,False),
    'selah':('qr',False,False), 'inscrip':('pc',True,False) }
HEADING_CLASSES = { 'suphdg':'ms1', 'hdg':'s1', 'subhdg':'s2', 'ihdg':'sp', 'acrostic':'qa' }
NO_BLANK_LINE_AFTER = ('b','c','mt1','ms1','mr','s1','s2','sp','qa','r')

# Known mistakes with the brackets around added words, etc.
CORRECTIONS = {
    '[the Israelites learned':'[the] Israelites learned', # Josh 9:16
    '[Is [it] because':'[Is it] because', # 2 Kings 1:3
    'as his garment [could hold':'as his garment [could] hold', # 2 Kings 4:39
    '[as though they were rams':'[as though] they were rams', # Eze 39:18
    '[the week[':'[the week]', # Acts 28:14
    }

# There's nowhere in USFM for these
NOT_KEPT_COLUMNS = {
    'Hebrew and Greek words': ('WLC / Nestle Base TR RP WH NE NA SBL','MT'),
    'transliterations': ('Translit',),
    'word parsings': ('Parsing','MT Parse') }

# These come instead of a translation (or occasionally before one)
WITH_PREVIOUS, WITH_NEXT, UNTRANSLATED = '. . .', 'vvv', '-' # The first two are for words that were translated together with the previous/next word
PLACEHOLDER_REGEX = re.compile( r'^(\(?)\s*(\. \. \.|vvv|-(?=\s|$))\s*' )

FOOTNOTE_CALLER = '\uE000' # Private use character which marks the place of a footnote until the spaces have been fixed

VERSE_ID_REGEX = re.compile( r'(.+) (\d+):(\d+)' )


# Matches either a word (which is saved as group 1), or else added words inside brackets
#   (including an unmatched bracket to the end, or from the start)
WORD_OR_ADDED_WORDS_REGEX = re.compile( r'\[[^\]]*(?:\]|$)|^[^\[]*\]|{[^}]*(?:}|$)|^[^{]*}|([^\W_]+)' )
def insertWordNumber( text:str, wordTableIndex:int ) -> str:
    """
    Append ¦wordTableIndex to each (non-added) word in the given translation text,
        e.g., ' Many [ in the crowd ]' becomes ' Many¦123 [ in the crowd ]'
            and ' spread [them]' becomes ' spread¦123 [them]'

    Words inside [square brackets] or {curly braces} never get a word number.
        An unmatched bracket means that the text was split, e.g., at a paragraph break in Deu 32:43
            ' Rejoice, [O heavens, with Him,' and 'and let all God’s angels worship Him.]'

    Stand-alone punctuation, e.g., ' )', gets no word number.
    """
    return WORD_OR_ADDED_WORDS_REGEX.sub( lambda match: f'{match.group()}¦{wordTableIndex}' if match.group(1) else match.group(), text )
# end of insertWordNumber


# We don't use Python's html module for this, because OpenBibleData has its own html.py which would get imported instead
CHARACTER_CODE_REGEX = re.compile( r'&(?:#(\d+)|#[xX]([0-9a-fA-F]+)|(amp|lt|gt|quot|nbsp));' )
NAMED_CHARACTERS = { 'amp':'&', 'lt':'<', 'gt':'>', 'quot':'"', 'nbsp':'\u00A0' }
def unescapeCharacterCodes( text:str ) -> str:
    """
    Convert HTML character codes, e.g., '&#275;' becomes 'ē'
    """
    return CHARACTER_CODE_REGEX.sub( lambda match: chr( int(match[1]) ) if match[1] else chr( int(match[2],16) ) if match[2] else NAMED_CHARACTERS[match[3]], text )
# end of unescapeCharacterCodes


def isBereanTableHeader( firstLine:str ) -> bool:
    """
    Returns True if this is the first line (column names) of a Berean BSB or MSB table.
    """
    return '\tBSB Sort\t' in firstLine or '\tMSB Sort\t' in firstLine
# end of isBereanTableHeader


def _readTable( filepath:Path ) -> tuple[list[str],list[str]]:
    """
    Returns the column names and then the remaining lines
    """
    with open( filepath, 'rt', encoding='utf-8-sig' ) as tsvFile: # Handles Windows newlines and any Byte Order Marker (BOM)
        lines = tsvFile.read().rstrip( '\n' ).split( '\n' )
    return [columnName.strip() for columnName in lines[0].split( '\t' )], lines[1:]
# end of _readTable


def _findColumn( filepath:Path, columnNames:list[str], *possibleNames:str ) -> int:
    for name in possibleNames:
        if name in columnNames: return columnNames.index( name )
    raise ValueError( f"No {' or '.join( possibleNames )} column in {filepath}" )
# end of _findColumn


def getBereanTableBooks( filepath:Path ) -> list[str]:
    """
    Returns the list of BBB codes for the books in the table.
    """
    columnNames, lines = _readTable( filepath )
    verseColumn = _findColumn( filepath, columnNames, 'VerseId', 'Verse' )
    bookNames:dict[str,None] = {} # Used as an ordered set
    for line in lines:
        verseId = line.split( '\t', verseColumn+1 )[verseColumn:verseColumn+1]
        if verseId and verseId[0]: bookNames[verseId[0].strip().rpartition( ' ' )[0]] = None
    return [BBB for BBB in (bos_books_codes_py.english_name_to_bos_book_code( bookName ) for bookName in bookNames) if BBB]
# end of getBereanTableBooks


def convertBereanTables( filepaths, workName:str, specifiedBooks:list[str]|None=None, wordTableIndexes:dict[Path,list[int|None]]|None=None ):
    """
    Convert Berean Bible (BSB/MSB) table(s) into USFM lines.
        MSB comes as separate tables for the OT and NT.

    wordTableIndexes has a list for each filepath, with the OET-LV word table row number (or None) for each line after the column names.

    Yields the BBB, a list of (marker,text) lines, and a dict of what wasn't kept (for countNotKept), for each book.
    """
    finishedBooks = set()
    for filepath in filepaths:
        columnNames, lines = _readTable( filepath )
        columns = [ _findColumn( filepath, columnNames, *names ) for names in ( ('VerseId','Verse'), ('Hdg',), ('Crossref',), ('Par',), ('begQ','“'),
                                ('BSB version','MSB'), ('pnc','Pnc'), ('endQ','”'), ('footnotes','Footnotes'), ('End text',) ) ]
        HebrewColumn = columnNames.index( 'Str Heb' ) if 'Str Heb' in columnNames else None
        GreekColumn = _findColumn( filepath, columnNames, 'Str Grk', 'MT Strongs' )
        notKeptColumns = [ (description, columnNames.index( name )) for description,names in NOT_KEPT_COLUMNS.items() for name in names if name in columnNames ]
        indexes = wordTableIndexes[filepath] if wordTableIndexes else [None]*len(lines)
        assert len(indexes) == len(lines), f"{filepath} {len(indexes)=} {len(lines)=}"

        textColumn = columns[5]
        def getStrongs( thisRow:list[str] ) -> str:
            if HebrewColumn is not None and thisRow[HebrewColumn]: return f'H{thisRow[HebrewColumn]}'
            return f'G{thisRow[GreekColumn]}' if thisRow[GreekColumn] else ''

        verseStrongs:list[str] = []
        currentBookName = converter = None # The converter stays as None for any book that we don't want
        for lineNumber,(line,wordTableIndex) in enumerate( zip( lines, indexes ), start=2 ):
            row = line.split( '\t' )
            if len(row) != len(columnNames):
                logging.error( f"BereanTables: {filepath} line {lineNumber} has {len(row)} columns instead of {len(columnNames)}" )
                row = (row + ['']*len(columnNames))[:len(columnNames)]
            verseId = row[columns[0]].strip()
            if verseId: # It's the first word of a verse
                match = VERSE_ID_REGEX.fullmatch( verseId )
                if not match:
                    logging.error( f"BereanTables: {filepath} line {lineNumber} has a bad verse reference {verseId!r}" )
                else:
                    bookName, C, V = match.groups()
                    if bookName != currentBookName:
                        if converter: yield converter.BBB, converter.finish(), converter.notKept
                        currentBookName, converter = bookName, None
                        BBB = bos_books_codes_py.english_name_to_bos_book_code( bookName )
                        if not BBB: logging.critical( f"BereanTables: {filepath} line {lineNumber} has an unknown book {bookName!r}" )
                        elif BBB in finishedBooks: logging.critical( f"BereanTables: Ignored repeated {bookName} from {filepath} line {lineNumber}" )
                        elif not specifiedBooks or BBB in specifiedBooks:
                            finishedBooks.add( BBB )
                            converter = _BookConverter( BBB, bookName, workName )
                    if converter: converter.startVerse( C, V )
            if converter is None: continue
            if wordTableIndex is None: # These are in the word table for the linked words
                for description,column in notKeptColumns:
                    if row[column].strip(): converter.notKept[description] += 1
            if wordTableIndexes: strongs = getStrongs( row ) # Most words only use the word table
            else:
                if verseId or not verseStrongs: # Look ahead to get all the words of this verse
                    verseRows = [row]
                    for nextIndex in range( lineNumber-1, len(lines) ): # (The line numbers started from 2)
                        nextRow = lines[nextIndex].split( '\t' ) + ['']*len(columnNames) # in case it's too short
                        if nextRow[columns[0]].strip(): break
                        verseRows.append( nextRow )
                    verseStrongs, notKept = _attachNearbyStrongs( [(getStrongs( verseRow ),verseRow[textColumn]) for verseRow in verseRows] )
                    converter.notKept.update( notKept )
                    verseStrongs.reverse() # So that we can use pop()
                strongs = verseStrongs.pop()
            converter.addRow( strongs, wordTableIndex, *( row[column] for column in columns[1:] ) )
        if converter: yield converter.BBB, converter.finish(), converter.notKept
# end of convertBereanTables


def _attachNearbyStrongs( verseRows:list[tuple[str,str]] ) -> tuple[list[str],Counter]:
    """
    Given (Strong's number, translation) for each of the words in a verse,
        returns the Strong's number(s) for each of them, and a dict of how many numbers couldn't be kept.

    The number of a word that was translated together with the previous or next word gets added after that word's own number,
        e.g., 'the Israelites' (H1121) then '. . .' (H3478) gives 'H1121,H3478' for the first one, and nothing for the second.
    """
    results, notKept = [strongs for strongs,_text in verseRows], Counter()

    # Find which rows have translated words, i.e., that aren't all added words in brackets (which don't get Strong's numbers)
    rowTypes, isAdded = [], False
    for _strongs,text in verseRows:
        text = _correctText( text )
        match = PLACEHOLDER_REGEX.match( text )
        remainder = re.sub( r'<[^>]*>', '', text[match.end():] if match else text )
        hasWord = hasAddedWord = False
        for part in re.split( r'([][{}])', remainder ):
            if part in ('[','{'): isAdded = True
            elif part in (']','}'): isAdded = False
            elif re.search( r'\w', part ):
                if isAdded: hasAddedWord = True
                else: hasWord = True
        rowTypes.append( 'word' if hasWord else 'added' if hasAddedWord else match.group( 2 ) if match else UNTRANSLATED )

    for n,(strongs,_text) in enumerate( verseRows ):
        if not strongs or rowTypes[n] == 'word': continue
        results[n] = ''
        # Follow a chain like '. . .', '. . .' back to the word (or forward for 'vvv')
        target, direction = n, 0
        while 0 <= target < len(verseRows) and rowTypes[target] not in ('word','added'):
            if rowTypes[target] == WITH_NEXT: direction = 1 # Even if we were going back, i.e., 'vvv', '. . .' both go to the next word
            elif rowTypes[target] == WITH_PREVIOUS and not direction: direction = -1
            if not direction: break # It's just untranslated
            target += direction
        if direction and 0 <= target < len(verseRows) and rowTypes[target] == 'word':
            results[target] = ','.join( filter( None, (results[target],strongs) ) )
        else: notKept["Strong's numbers of added words" if rowTypes[n] == 'added' else "Strong's numbers of untranslated words"] += 1
    return results, notKept
# end of _attachNearbyStrongs


def _correctText( text:str ) -> str:
    """
    Fix the known mistakes in the translation of a word.
    """
    text = text.strip()
    for wrong,right in CORRECTIONS.items(): text = text.replace( wrong, right )
    return text
# end of _correctText


class _BookConverter:
    """
    Converts the table rows for one book to USFM lines.

    The text of each paragraph (or part of a paragraph up to the next verse) is saved as a list of (text, isAdded, isRed, Strong's number)
        so that the spaces can be fixed before the character markers are added.
    """
    def __init__( self, BBB:str, bookName:str, workName:str ) -> None:
        self.wordTableIndex, self.notKept = None, Counter()
        self.BBB, self.C, self.V = BBB, '0', '0'
        self.lines:list[list[str]] = [ ['id', f'{bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()} - {workName}'],
            ['usfm','3.0'], ['ide','UTF-8'], ['h',bookName], ['toc1',bookName], ['toc2',bookName], ['mt1',bookName] ]
        self.marker, self.pieces, self.crossReference, self.rowNumber = None, [], '', 0
        self.pendingVerse = False # True until we get to the text of the verse
        self.redParagraph = self.redSpan = self.isAdded = False
        self.footnotes = []
    # end of _BookConverter.__init__

    def logProblem( self, message:str ) -> None:
        logging.error( f"BereanTables: {self.BBB}_{self.C}:{self.V} {message}" )
    # end of _BookConverter.logProblem

    def isPsalmTitle( self ) -> bool:
        """
        Psalm titles come before verse 1, but in other books the same style is used for text that's part of the verse, i.e., in Zechariah 12:1.
        """
        return self.marker == 'd' and self.BBB == 'PSA'
    # end of _BookConverter.isPsalmTitle

    def finishVerse( self ) -> None:
        self.flush()
        if self.isAdded:
            self.logProblem( "has an unclosed bracket" )
            self.isAdded = False
        # If there's still a pending verse, it's one that has no text in this translation, e.g., Mat 17:21
        if self.pendingVerse: self.lines.append( ['v',f'{self.V} '] )
        self.pendingVerse = False
    # end of _BookConverter.finishVerse

    def startVerse( self, C:str, V:str ) -> None:
        self.finishVerse()
        if C != self.C:
            self.lines.append( ['c',C] )
            self.marker = None # Need a new paragraph
        self.C, self.V, self.pendingVerse = C, V, True
    # end of _BookConverter.startVerse

    def startParagraph( self, marker:str, isNewGroup:bool=False ) -> None:
        self.flush()
        if isNewGroup and self.lines[-1][0] not in NO_BLANK_LINE_AFTER: self.lines.append( ['b',''] )
        self.marker = marker
        self.lines.append( [marker,''] )
    # end of _BookConverter.startParagraph

    def addHTML( self, htmlText:str ) -> None:
        """
        Handle the headings and paragraphs, etc. (They're not always in the correct column.)
        """
        for tag,originalText in re.findall( r'(<[^>]*>)?([^<]*)', htmlText ):
            originalText = unescapeCharacterCodes( originalText )
            text = originalText.strip()
            if not tag and not text: continue
            match = re.fullmatch( r'<(?:p|span|div) class=\|(\w+)\|>', tag )
            className = match.group(1) if match else None
            if tag == '<span class=|red|>': self.redSpan = True
            elif className == 'cross' or tag == '</a>' or tag.startswith( '<a href' ): self.crossReference += originalText; continue
            elif tag == '</span>' and self.crossReference:
                self.flush()
                self.lines.append( ['r',f'{self.crossReference}{text}'] ); self.crossReference = ''; self.marker = None; continue
            elif className in HEADING_CLASSES:
                self.flush()
                self.lines.append( [HEADING_CLASSES[className],text] ); self.marker = None; continue
            elif tag == '<br>' and self.lines[-1][0] == 'qa': self.lines[-1][1] += f' {text}'; continue
            elif className == 'pshdg':
                self.redParagraph = False
                if text and self.lines[-1][0] == 'ms1': self.lines.append( ['mr',text] ); continue
                self.startParagraph( 'd' if self.pendingVerse else 'pc' ) # There's a note after the last verse of Habakkuk
            elif className in PARAGRAPH_CLASSES:
                marker, isNewGroup, self.redParagraph = PARAGRAPH_CLASSES[className]
                if self.redSpan and not self.redParagraph: self.logProblem( "has unclosed words of Jesus" )
                self.redSpan = False # The new paragraph is already red
                if self.lines[-1] in (['m',''],['q1',''],['pmo','']) and not self.pieces: self.lines.pop() # Two paragraph markers together
                self.startParagraph( marker, isNewGroup )
            elif tag == '<br />' and not self.crossReference:
                if self.marker == 'pc': self.startParagraph( 'pc' )
                continue # Otherwise, it's before a cross-reference
            else: self.logProblem( f"has unexpected {tag!r} in {htmlText!r}" )
            if text:
                self.logProblem( f"has unexpected {text!r} in {htmlText!r}" )
                self.pieces.append( (f' {text} ', self.isAdded, self.redSpan or self.redParagraph, '') ) # Don't lose it
    # end of _BookConverter.addHTML

    def addText( self, text:str, strongs='' ) -> None:
        """
        Add some text which might contain [ ] or { } around added words, or HTML codes.
        """
        for part in re.split( r'(<[^>]*>|[][{}])', text ):
            if not part: continue
            if part == '</span>':
                if not self.redSpan and not self.redParagraph: self.logProblem( "has an unexpected </span>" )
                self.redSpan = False
            elif part == '</div>': pass
            elif part[0] == '<' and part[-1] == '>': self.addHTML( part )
            elif part in ('[','{'):
                if self.isAdded: self.logProblem( f"has an extra opening bracket in {text!r}" )
                self.isAdded = True
            elif part in (']','}'):
                if not self.isAdded: self.logProblem( f"has an extra closing bracket in {text!r}" )
                self.isAdded = False
            elif strongs and not self.isAdded and self.wordTableIndex is not None: # Link the words instead of using the Strong's number
                part = re.sub( r'\s+(?=[,.;:?!’”)—])', '', part ) # e.g., '1 ,700' in Judges 8:26
                self.pieces.append( (insertWordNumber( part, self.wordTableIndex ), False, self.redSpan or self.redParagraph, '') )
            else: self.pieces.append( (part, self.isAdded, self.redSpan or self.redParagraph, '' if self.isAdded else strongs) )
    # end of _BookConverter.addText

    def addRow( self, strongs:str, wordTableIndex:int|None, heading:str, crossReference:str, paragraph:str, openQuote:str, text:str, punctuation:str, closeQuote:str, footnote:str, endText:str ) -> None:
        self.wordTableIndex = wordTableIndex
        for htmlText in (heading, crossReference, paragraph):
            if htmlText.strip(): self.addHTML( htmlText )
        if openQuote.startswith( '<span class=|reftext|>' ): openQuote = '' # The number for verse 1 after a psalm title
        text = PLACEHOLDER_REGEX.sub( r'\1', _correctText( text ) ) # There's no English word for this one, or else it's with one of the words nearby
        if not( openQuote or text or punctuation or closeQuote or footnote or endText ): return
        self.addText( f' {openQuote}' ) # Repeated quote marks at the start of a chapter are inside brackets
        self.rowNumber += 1 # So that two words in a row with the same Strong's number are kept separate
        self.addText( text, (strongs, self.rowNumber) if strongs or wordTableIndex is not None else '' )
        self.addText( punctuation + closeQuote )
        if footnote.strip():
            self.footnotes.append( self.convertFootnote( footnote.strip() ) )
            self.pieces.append( (FOOTNOTE_CALLER, False, self.redSpan or self.redParagraph, '') )
        self.addText( f' {endText}' if endText[:1].isalpha() else endText )
        self.addText( ' ' )
    # end of _BookConverter.addRow

    def convertFootnote( self, footnote:str ) -> str:
        footnote = footnote.replace( ' for Elihu</i>', ' for <i>Elihu</i>' ).replace( '</i>Gaza</i>', '<i>Gaza</i>' ) # Mistakes in 1 Ch 6:27 and 7:28
        footnote = re.sub( r'<span class=\|fnv\|>(\d+)</span>', r'\1 ', footnote ) # Verse numbers (as plain text)
        result, isItalic = '', False
        for part in re.split( r'(</?i>)', footnote ):
            if part in ('<i>','</i>'):
                if isItalic == (part == '<i>'): self.logProblem( f"has bad italics in footnote {footnote!r}" )
                isItalic = part == '<i>'
            elif part:
                if '<' in part or '|' in part:
                    self.logProblem( f"has unexpected codes in footnote {footnote!r}" )
                    part = re.sub( r'<[^>]*>', '', part ).replace( '|', '' )
                part = unescapeCharacterCodes( part )
                result += f'\\+it {part}\\+it*' if isItalic else part
        if isItalic: self.logProblem( f"has unclosed italics in footnote {footnote!r}" )
        return f"\\f + \\fr {self.C}:{'0' if self.isPsalmTitle() else self.V} \\ft {result}\\f*"
    # end of _BookConverter.convertFootnote

    def flush( self ) -> None:
        """
        Fix the spaces in the text that we have so far, then add it to the USFM lines with the character markers.
        """
        pieces, self.pieces = self.pieces, []
        footnotes, self.footnotes = self.footnotes, []
        if not any( text.strip() for text,*_others in pieces ): return
        characters = [(character,*others) for text,*others in pieces for character in text]
        text = ''.join( character for character,*_others in characters )
        # Find the unwanted spaces (without changing the length of the text yet)
        unwanted = set()
        for regex in ( r'^\s+', r'\s+$', rf'\s+(?=[\s{FOOTNOTE_CALLER},.;:?!’”)—])', r'(?<=[“‘(—])\s+' ):
            for match in re.finditer( regex, text ): unwanted.update( range( *match.span() ) )
        result, isAdded, isRed, strongs = '', False, False, ''

        def close( marker:str ) -> None:
            nonlocal result
            spaces = result[len(result.rstrip( ' ' )):] # Put any spaces after the marker
            result = f"{result.rstrip( ' ' )}{marker}{spaces}"
        def closeWord() -> None:
            nonlocal strongs
            if strongs: close( f'|strong="{strongs[0]}"\\{"+" if isRed else ""}w*' )
            strongs = ''
        def closeAdded() -> None:
            nonlocal isAdded
            if isAdded: close( f'\\{"+" if isRed else ""}add*' )
            isAdded = False

        kept = [characterInfo for n,characterInfo in enumerate( characters ) if n not in unwanted]
        for character,newAdded,newRed,newStrongs in kept:
            if character == ' ': result += ' '; continue # Don't start anything new with a space
            if not newAdded or character == FOOTNOTE_CALLER: closeAdded()
            if newStrongs != strongs: closeWord()
            if newRed != isRed:
                closeWord(); closeAdded()
                if isRed: close( '\\wj*' )
                else: result += '\\wj '
                isRed = newRed
            if character == FOOTNOTE_CALLER: closeWord(); result += footnotes.pop( 0 ); continue
            if newAdded and not isAdded: result += f'\\{"+" if isRed else ""}add '; isAdded = True
            if newStrongs and not strongs: result += f'\\{"+" if isRed else ""}w '; strongs = newStrongs
            result += character
        closeWord(); closeAdded()
        if isRed: close( '\\wj*' )

        if self.marker is None:
            self.logProblem( "has text without a paragraph" )
            self.marker = 'm'
            self.lines.append( ['m',''] )
        if self.pendingVerse and not self.isPsalmTitle():
            self.lines.append( ['v',f'{self.V} {result}'] ); self.pendingVerse = False
        else: self.lines[-1][1] = f'{self.lines[-1][1]} {result}'.lstrip()
    # end of _BookConverter.flush

    def finish( self ) -> list[tuple[str,str]]:
        self.finishVerse()
        return [(marker,text) for marker,text in self.lines]
    # end of _BookConverter.finish
# end of _BookConverter class

# end of BereanTables.py
