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

This only needs the tables themselves. (It's used by CSVBible when a table is discovered by CSVBibleFileCheck,
    e.g., via UnknownBible. The other Berean loader in CSVBible links the words to the OET-LV word tables,
    so it needs those files as well, and it leaves out the words of Jesus, etc.)

The tables have some small mistakes. Known ones are corrected here.
    Any others are logged, and then we carry on as best we can.

CHANGELOG:
    2026-12-30 Created from the converter in the Bible Drop Box's makeDemoSubmissions.py
"""
from pathlib import Path
import html
import logging
import re

import bos_books_codes_py


LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "BereanTables"
PROGRAM_NAME = "Berean Bible tables converter"
PROGRAM_VERSION = '0.10'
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

FOOTNOTE_CALLER = '\uE000' # Private use character which marks the place of a footnote until the spaces have been fixed

VERSE_ID_REGEX = re.compile( r'(.+) (\d+):(\d+)' )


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


def convertBereanTables( filepaths, workName:str, specifiedBooks:list[str]|None=None ) -> dict[str,list[tuple[str,str]]]:
    """
    Convert Berean Bible (BSB/MSB) table(s) into USFM lines.
        MSB comes as separate tables for the OT and NT.

    Returns a dict of BBB: list of (marker,text) lines.
    """
    books:dict[str,list[tuple[str,str]]] = {}
    for filepath in filepaths:
        columnNames, lines = _readTable( filepath )
        columns = [ _findColumn( filepath, columnNames, *names ) for names in ( ('VerseId','Verse'), ('Hdg',), ('Crossref',), ('Par',), ('begQ','“'),
                                ('BSB version','MSB'), ('pnc','Pnc'), ('endQ','”'), ('footnotes','Footnotes'), ('End text',) ) ]
        HebrewColumn = columnNames.index( 'Str Heb' ) if 'Str Heb' in columnNames else None
        GreekColumn = _findColumn( filepath, columnNames, 'Str Grk', 'MT Strongs' )

        currentBookName = converter = None # The converter stays as None for any book that we don't want
        for lineNumber,line in enumerate( lines, start=2 ):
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
                        if converter: books[converter.BBB] = converter.finish()
                        currentBookName, converter = bookName, None
                        BBB = bos_books_codes_py.english_name_to_bos_book_code( bookName )
                        if not BBB: logging.critical( f"BereanTables: {filepath} line {lineNumber} has an unknown book {bookName!r}" )
                        elif BBB in books: logging.critical( f"BereanTables: Ignored repeated {bookName} from {filepath} line {lineNumber}" )
                        elif not specifiedBooks or BBB in specifiedBooks: converter = _BookConverter( BBB, bookName, workName )
                    if converter: converter.startVerse( C, V )
            if converter is None: continue
            strongs = f'H{row[HebrewColumn]}' if HebrewColumn is not None and row[HebrewColumn] else f'G{row[GreekColumn]}' if row[GreekColumn] else ''
            converter.addRow( strongs, *( row[column] for column in columns[1:] ) )
        if converter: books[converter.BBB] = converter.finish()
    return books
# end of convertBereanTables


class _BookConverter:
    """
    Converts the table rows for one book to USFM lines.

    The text of each paragraph (or part of a paragraph up to the next verse) is saved as a list of (text, isAdded, isRed, Strong's number)
        so that the spaces can be fixed before the character markers are added.
    """
    def __init__( self, BBB:str, bookName:str, workName:str ) -> None:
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

    def startVerse( self, C:str, V:str ) -> None:
        self.flush()
        if self.isAdded:
            self.logProblem( "has an unclosed bracket" )
            self.isAdded = False
        # If there's still a pending verse, it's one that isn't in this translation, e.g., Mat 17:21, so we leave it out (like the publisher does)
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
            originalText = html.unescape( originalText )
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
            else: self.pieces.append( (part, self.isAdded, self.redSpan or self.redParagraph, '' if self.isAdded else strongs) )
    # end of _BookConverter.addText

    def addRow( self, strongs:str, heading:str, crossReference:str, paragraph:str, openQuote:str, text:str, punctuation:str, closeQuote:str, footnote:str, endText:str ) -> None:
        for htmlText in (heading, crossReference, paragraph):
            if htmlText.strip(): self.addHTML( htmlText )
        if openQuote.startswith( '<span class=|reftext|>' ): openQuote = '' # The number for verse 1 after a psalm title
        text = text.strip()
        for wrong,right in CORRECTIONS.items(): text = text.replace( wrong, right )
        if text == '-': text = '' # There's no English word for this one
        text = re.sub( r'^(\(?)\s*(\. \. \.|vvv|-(?=\s|$))\s*', r'\1', text ) # The translation is with one of the words nearby
        if not( openQuote or text or punctuation or closeQuote or footnote or endText ): return
        self.addText( f' {openQuote}'.replace( '[“]', '“' ) ) # The brackets are for repeated quote marks at the start of a chapter
        self.rowNumber += 1 # So that two words in a row with the same Strong's number are kept separate
        self.addText( text, (strongs, self.rowNumber) if strongs else '' )
        self.addText( punctuation + closeQuote )
        if footnote.strip():
            self.footnotes.append( self.convertFootnote( footnote.strip() ) )
            self.pieces.append( (FOOTNOTE_CALLER, False, self.redSpan or self.redParagraph, '') )
        endText = endText.replace( '[’’]', '' ) # The quotation continues in the next chapter (where the quote mark is repeated)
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
                part = html.unescape( part )
                result += f'\\+it {part}\\+it*' if isItalic else part
        if isItalic: self.logProblem( f"has unclosed italics in footnote {footnote!r}" )
        return f"\\f + \\fr {self.C}:{'0' if self.marker=='d' else self.V} \\ft {result}\\f*"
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
        if self.pendingVerse and self.marker != 'd':
            self.lines.append( ['v',f'{self.V} {result}'] ); self.pendingVerse = False
        else: self.lines[-1][1] = f'{self.lines[-1][1]} {result}'.lstrip()
    # end of _BookConverter.flush

    def finish( self ) -> list[tuple[str,str]]:
        self.flush()
        return [(marker,text) for marker,text in self.lines]
    # end of _BookConverter.finish
# end of _BookConverter class

# end of BereanTables.py
