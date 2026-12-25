#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# USFMBibleBook.py
#
# Module handling the importation of USFM Bible books
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating USFM Bible books.

CHANGELOG:
    2022-06-10 Make uw alignment loading more robust to handle formatting errors
    2025-05-30 Handled /tc1 on new line (after /tr) which was being completely lost
    2025-06-24 Improved some error handling for invalid markers
    2026-07-02 Try to make uW handling more robust
    2026-08-07 Try to make uW handling more robust again
    2026-08-25 Handle special cases for T4T
    2026-10-25 Preserve ordinary line-leading character fields and adjacent verse notes
    2026-11-16 Accept uW lines containing only \\zaln-s milestone(s) with the aligned words on following lines,
                and \\zaln-e\\* milestones at the start of a line, and words ending with '{' plus punctuation,
                and multi-line \\qa acrostic headings, and lines starting with nested \\+ markers
    2026-12-17 Handle unbalanced uW \\zaln alignment markers (e.g., ULT 2SA 23:8, NEH 2:13) instead of crashing
                (They're only repaired if mission critical)
    2026-12-17 Keep self-closed milestones at the start of a line (e.g., \\ts-s\\*, \\vid|MRK 4:26\\*) instead of crashing
    2026-12-18 Only log note markers at the start of a line in strict mode (common in uW files), but still record them as load errors
    2026-12-24 Handle character markers immediately followed by an alignment milestone or word, e.g., \\it\\zaln-s … (e.g., HI-IRV PRO 1:2)
                and guess where to close unclosed character fields (only if mission critical, otherwise they're just reported)
    2026-12-24 Keep \\qs* when it's on a line by itself (e.g., ULT Psa 3:2) so that the \\qs field gets closed
"""
from typing import Any
import os
from pathlib import Path
import logging
import re

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.InputOutput.USFMFile import USFMFile
from BibleOrgSys.Bible import Bible, BibleBook
import usfm_markers_py
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-12-26' # by Claude for RJH
SHORT_PROGRAM_NAME = "USFMBibleBook"
PROGRAM_NAME = "USFM Bible book handler"
PROGRAM_VERSION = '0.77'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False

MAX_REFERENCES_SHOWN = 10 # For a load error that occurs many times in the book
MAX_TEXT_SHOWN = 100 # characters of the line


TABLE_CELL_MARKER_RE = re.compile( r't[hc][rc]?\d*(-\d+)?$' ) # th, th1, thr2, tc1, tcr3, tcc1, tc1-2, etc.
LEADING_VERSE_NUMBER_RE = re.compile( r'\\v (\d\S*)' )
NEWLINE_CLOSING_MARKER_RE = re.compile( r'\\([a-z][a-z0-9]*)\*' ) # e.g., \\lit* (which isn't valid USFM)
ALIGNMENT_END = '\\zaln-e\\*'
ALIGNMENT_TOKEN_RE = re.compile( r'((?:\\zaln-e ?\\\*)+|\\zaln-e|\\zaln-s[^\\]*(?:\\\*)?|\\v \d+)' ) # Consecutive end markers are a single token
LEADING_MILESTONES_RE = re.compile( r'(?:\\(?!ts\\|zaln-)[a-z][a-z0-9-]*\s*(?:\|[^\\]*)?\\\*\s*)+' ) # e.g., \\qt-s |who="Pilate"\\* or \\list-e\\*\\table-s\\*
LEFTOVER_ALIGNMENT_RE = re.compile( r'\\zaln-s[^\\]*(?:\\\*)?|\\zaln-e(?: ?\\\*)?' )


# Character formatting fields that always need a closing marker (so excludes words, table cells, note fields, etc.)
CLOSED_CHARACTER_MARKERS = ('add','addpn','bd','bdit','bk','dc','em','it','k','lit','nd','no','ord','pn','png','qs','qt','rq','sc','sig','sls','sup','tl','wj')
CHARACTER_FIELD_TOKEN_RE = re.compile( r'\\(\+?)([a-z]+\d?)(\*|(?![a-z0-9*-]))|(?:(?<=\s)|^)\*(?!\w)' ) # An opening or closing marker, or else an asterisk by itself
UNSPACED_MARKER_RE = re.compile( r'(\\\+?[a-z]+\d?)(?=\\(?:zaln-s|\+?[a-z]+\d?[ \\]))' ) # e.g., the \\it in \\it\\zaln-s … or \\it\\w …

def checkCharacterFields( lines:list[tuple[str,str]], repair:bool ) -> list[tuple[str,str,str]]:
    """
    Finds any character formatting fields (e.g., \\it …\\it*) with a missing closing marker (or a missing opening marker).

    If repair is set (for mission-critical mode), we guess what was intended and adjust the lines (in place):
        1/ An asterisk by itself after an unclosed field is assumed to be a damaged closing marker, e.g., \\it word * becomes \\it word \\it*
        2/ An asterisk by itself immediately after a closing marker is assumed to be left over, e.g., \\it* * becomes \\it*
        3/ Any other unclosed field is closed where the same field is started again, or else at the end of the paragraph
        4/ A closing marker without any opening marker is removed.
    Otherwise the lines aren't changed. (The words are never changed in either case.)

    Fields can continue across verses, but not across paragraphs. The contents of notes are ignored.

    Returns a list of (C, V, problem description) 3-tuples.
    """
    C, V = '-1', '0'
    problems:list[tuple[str,str,str]] = []
    edits:dict[int,list[tuple[int,int,str]]] = {} # For each lineIndex: a list of start index, end index, replacement text
    openFields:list[tuple[str,str,str,str]] = [] # nesting, marker, C, V
    noteMarker = lastTextLineIndex = None
    lastClose = None # The line index and the end index of the last closing marker

    def addEdit( lineIndex:int, startIndex:int, endIndex:int, replacement:str ) -> None:
        if repair: edits.setdefault( lineIndex, [] ).append( (startIndex,endIndex,replacement) )

    def closeAll( lineIndex:int|None ) -> None:
        """ Called at the end of each paragraph. """
        nonlocal noteMarker
        while openFields: # Close the innermost ones first
            nesting, marker, startC, startV = openFields.pop()
            problems.append( (startC, startV, f"Unclosed \\{nesting}{marker} field{' (closed at end of paragraph)' if repair else ''}") )
            if lineIndex is not None: # Put it at the end of the text, but before any spaces
                endIndex = len( lines[lineIndex][1].rstrip() )
                openingMarker = f'\\{nesting}{marker}'
                if lines[lineIndex][1].rstrip().endswith( openingMarker ): addEdit( lineIndex, endIndex-len(openingMarker), endIndex, '' ) # It's an empty field
                else: addEdit( lineIndex, endIndex, endIndex, f'{openingMarker}*' )
        noteMarker = None

    for lineIndex,(lineMarker,lineText) in enumerate( lines ):
        lineText = lineText or ''
        if lineMarker == 'c' or ( lineMarker and lineMarker not in ('v','ts','ts\\*') and BibleOrgSysGlobals.isNewlineMarker( lineMarker ) ):
            closeAll( lastTextLineIndex )
            lastTextLineIndex = lastClose = None
        if lineMarker=='c' and lineText.strip(): C, V = lineText.split()[0], '0'
        elif lineMarker=='v' and lineText.strip(): V = lineText.split()[0]

        # Lines can start with a character marker (which we can't edit here)
        prefix = f"\\{lineMarker}{'' if lineMarker.endswith('*') else ' '}" if lineMarker else ''
        fullText = prefix + lineText
        for match in CHARACTER_FIELD_TOKEN_RE.finditer( fullText ):
            nesting, marker, closing = match.groups()
            startIndex, endIndex = match.start()-len(prefix), match.end()-len(prefix) # Can be negative
            if noteMarker: # Ignore everything inside notes
                if marker==noteMarker and closing: noteMarker = None
                continue
            if marker is None: # It's an asterisk by itself
                if startIndex < 0: continue
                if openFields:
                    nesting, marker, startC, startV = openFields.pop()
                    problems.append( (startC, startV, f"Damaged closing marker for \\{nesting}{marker} field") )
                    addEdit( lineIndex, startIndex, endIndex, f'\\{nesting}{marker}*' )
                elif lastClose and lastClose[0]==lineIndex and not lineText[lastClose[1]:startIndex].strip():
                    problems.append( (C, V, "Extra asterisk after a closing marker") )
                    addEdit( lineIndex, lastClose[1], endIndex, '' )
            elif marker in ('f','fe','x','ef','ex','fig') and not closing: noteMarker = marker
            elif marker not in CLOSED_CHARACTER_MARKERS: continue
            elif closing:
                openMarkers = [openField[1] for openField in openFields]
                if marker in openMarkers:
                    del openFields[len(openMarkers)-1-openMarkers[::-1].index( marker )]
                    lastClose = (lineIndex,endIndex)
                else:
                    problems.append( (C, V, f"Unexpected \\{nesting}{marker}* closing marker") )
                    if startIndex >= 0: addEdit( lineIndex, startIndex, endIndex, '' )
            else: # it's an opening marker
                if openFields and openFields[-1][1] == marker: # The same field again, so the last one can't have been closed
                    lastNesting, _marker, startC, startV = openFields.pop()
                    problems.append( (startC, startV, f"Unclosed \\{lastNesting}{marker} field before another one") )
                    if startIndex >= 0: addEdit( lineIndex, startIndex, startIndex, f'\\{lastNesting}{marker}*' )
                openFields.append( (nesting,marker,C,V) )
        if lineText.strip(): lastTextLineIndex = lineIndex
    closeAll( lastTextLineIndex )

    for lineIndex,lineEdits in edits.items():
        lineMarker, lineText = lines[lineIndex]
        # Work backwards so that the earlier indexes stay correct (and edits at the same place stay in order)
        for _editIndex,(startIndex,endIndex,replacement) in sorted( enumerate( lineEdits ), key=lambda item: (item[1][0],item[0]), reverse=True ):
            lineText = f'{lineText[:startIndex]}{replacement}{lineText[endIndex:]}'
        lines[lineIndex] = (lineMarker, lineText)
    return problems
# end of checkCharacterFields


def checkAlignmentMarkers( lines:list[tuple[str,str]], repair:bool ) -> list[tuple[str,str,str]]:
    """
    Finds any unbalanced uW \\zaln-s and \\zaln-e alignment markers and adjusts the lines (in place)
        so that our alignment handling can cope with them.
    The words of the translation are never changed, and neither are lines without any problems.

    If repair is set (for mission-critical mode), we deduce what the alignment should probably be.
    Otherwise we don't guess, so the markers for a faulty alignment are ignored, i.e., its words are left unaligned.

    Afterwards, each group of nested alignments has the same number of end markers as start markers, and they're all together.

    Alignments never cross a verse boundary, so any that are still open there have missing end markers.

    Returns a list of (C, V, problem description) 3-tuples.
    """
    C, V = '-1', '0'
    problems:list[tuple[str,str,str]] = []
    pieces:list[list] = [] # Each one is [lineIndex, string]
    changedLineIndexes:set[int] = set()
    # These are all for the current group of nested alignments
    startIndexes:list[int] = [] # Indexes into pieces
    endIndexes:list[int] = [] # Indexes into pieces
    numEnds, haveContent, isFaulty, lastWordIndex = 0, False, False, None

    def change( pieceIndex:int, newString:str ) -> None:
        pieces[pieceIndex][1] = newString
        changedLineIndexes.add( pieces[pieceIndex][0] )

    def finishGroup() -> None:
        """ Called when we have enough end markers, or else at a verse boundary (or the end of the book). """
        nonlocal startIndexes, endIndexes, numEnds, isFaulty
        numStarts = len( startIndexes )
        if numStarts:
            description = f"alignment with {numStarts} \\zaln-s and {numEnds} \\zaln-e\\* marker(s)"
            if not haveContent or (numEnds<numStarts and lastWordIndex is None):
                problems.append( (C, V, f"Ignored {description} but no words") )
                for index in startIndexes + endIndexes: change( index, '' )
            elif numEnds != numStarts or len(endIndexes) != 1 or isFaulty:
                details = "" if len(endIndexes) < 2 else " (and the end markers aren't all together)"
                problems.append( (C, V, f"{'Repaired' if repair else 'Ignored'} {description}{details}") )
                for index in endIndexes: change( index, '' )
                if not repair:
                    for index in startIndexes: change( index, '' )
                elif numEnds >= numStarts: change( endIndexes[-1], ALIGNMENT_END*numStarts )
                else: # Put the missing end markers after the last word
                    before, wordEnd, after = pieces[lastWordIndex][1].rpartition( '\\w*' )
                    change( lastWordIndex, before + wordEnd + ALIGNMENT_END*numStarts + after )
        startIndexes, endIndexes, numEnds, isFaulty = [], [], 0, False

    for lineIndex,(marker,text) in enumerate( lines ):
        if marker in ('c','v'):
            finishGroup()
            number = text.split( maxsplit=1 )[0] if text and text.strip() else '?'
            if marker == 'c': C, V = number, '0'
            else: V = number
        fullText = f'\\{marker} {text}' if marker and marker.startswith( 'zaln-' ) else text
        for piece in ALIGNMENT_TOKEN_RE.split( fullText or '' ):
            pieceIndex = len( pieces )
            pieces.append( [lineIndex, piece] )
            if piece.startswith( '\\v ' ):
                finishGroup()
                V = piece[3:]
            elif piece.startswith( '\\zaln-s |' ) and piece.endswith( '\\*' ):
                if not startIndexes: haveContent, lastWordIndex = False, None
                startIndexes.append( pieceIndex )
            elif piece.startswith( '\\zaln-e' ) and piece.endswith( '\\*' ):
                if startIndexes:
                    endIndexes.append( pieceIndex )
                    numEnds += piece.count( '\\*' )
                    if numEnds >= len( startIndexes ): finishGroup()
                else:
                    problems.append( (C, V, f"Ignored {piece.count( '\\*' )} unexpected \\zaln-e\\* marker(s)") )
                    change( pieceIndex, '' )
            elif piece.startswith( '\\zaln-' ):
                problems.append( (C, V, f"Ignored badly formed alignment marker {piece!r}") )
                change( pieceIndex, '' )
                isFaulty = bool( startIndexes )
            elif piece.strip():
                haveContent = True
                if '\\w*' in piece: lastWordIndex = pieceIndex
    finishGroup()

    if changedLineIndexes:
        newTexts = { lineIndex:'' for lineIndex in changedLineIndexes }
        for lineIndex,piece in pieces:
            if lineIndex in newTexts: newTexts[lineIndex] += piece
        for lineIndex in sorted( changedLineIndexes, reverse=True ): # backwards, because we might delete lines
            marker, newText = lines[lineIndex][0], newTexts[lineIndex]
            if not marker or not marker.startswith( 'zaln-' ): lines[lineIndex] = (marker, newText)
            elif newText.startswith( '\\zaln-s ' ): lines[lineIndex] = ('zaln-s', newText[8:])
            elif newText.startswith( '\\w ' ): lines[lineIndex] = ('w', newText[3:])
            else: # There's no marker at the beginning of the line now, so join any remaining text onto the previous line
                if newText.strip():
                    if lineIndex-1 in newTexts: newTexts[lineIndex-1] += f' {newText.lstrip()}'
                    else: lines[lineIndex-1] = (lines[lineIndex-1][0], f'{lines[lineIndex-1][1]} {newText.lstrip()}')
                del lines[lineIndex]
    return problems
# end of checkAlignmentMarkers


sortedNLMarkers = None



class USFMBibleBook( BibleBook ):
    """
    Class to load and manipulate a single USFM file / book.
    """

    def __init__( self, containerBibleObject:Bible, BBB:BookCode ) -> None:
        """
        Create the USFM Bible book object.
        """
        super().__init__( containerBibleObject, BBB ) # Initialise the base class
        self.objectNameString = 'USFM Bible Book object'
        self.objectTypeString = 'USFM'

        global sortedNLMarkers
        if sortedNLMarkers is None:
            sortedNLMarkers = sorted( usfm_markers_py.get_newline_markers_list('Combined'), key=len, reverse=True )
    # end of USFMBibleBook.__init__


    def load( self, filename:str, folder:str|None=None, encoding:str|None=None ) -> None:
        """
        Load the USFM Bible book from a file.

        Tries to combine physical lines into logical lines,
            i.e., so that all lines begin with a USFM paragraph marker.

        Uses the addLine function of the base class to save the lines.

        Note: the base class later on will try to break apart lines with a paragraph marker in the middle --
                we don't need to worry about that here.
        """
        # DEBUGGING_THIS_MODULE = 99 if filename=='16-EZReng-t4t.usfm' else False
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USFMBibleBook.load( filename={filename}, folder={folder}, encoding={encoding} )…" )


        def doAddLine( addMarker:str, addText:str ) -> None:
            """
            Check for newLine markers within the line (if so, break the line) and save the information in our database.

            Also convert ~ to a proper non-break space.

            Uses C and V from the surrounding program context to make user messages more useful.

            Note: for uwAligned data, calls will look something like this:
                    doAddLine( 'XXXp~', '\\w Simon|x-occurrence="1" x-occurrences="1"\\w*' )
                    doAddLine( 'XXXp~', '\\w of|x-occurrence="1" x-occurrences="2"\\w* \\w Cyrene|x-occurrence="1" x-occurrences="1"\\w* (\\w the|x-occurrence="1" x-occurrences="2"\\w*' )
            """
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                fnPrint( DEBUGGING_THIS_MODULE, f"doAddLine( '{addMarker}', '{addText}' )" )
            # assert addText.count('\\w ') == addText.count('\\w*') # Logged around line 445
            # The below is a false assumption
            #   See: \w='480|x-occurrence="1" x-occurrences="1"\w*\w th|x-occurrence="1" x-occurrences="1"\w*' after ULT KI1 6:1
            # assert '\\w*\\w' not in addText
            # if '\\v' in addText:
            # if self.workName=='ULT' and self.BBB=='JER' and C=='4':
            # print( f"\n\ndoAddLine( '{addMarker}', '{addText}' ) for {self.workName} {self.BBB} {C}:{V}" )

            marker, text = addMarker, addText.replace( '~', ' ' ) # NBSP = Non-breaking space
            if marker == 'v':
                # A character/note marker is also an unambiguous delimiter for
                # the verse label (e.g. CEV's 9\\f), even without a space.
                text = re.sub(r'^(\d+[a-z]?(?:-\d+[a-z]?)?)(?=\\)', r'\1 ', text)
            # TODO: Why do these next two lines not catch ULT JER ???
            assert not marker.startswith('zaln-e'), f"{self.workName} {self.BBB} {C}:{V} {marker=} shouldn't begin a line"
            if marker.startswith('zaln-e'): print( f"{self.workName} {self.BBB} {C}:{V} {marker=} shouldn't begin a line" ); ALWAYS_STOP
            if self.workName in ('ULT','UST'): # Try to fix some common inconsistencies
                # Move closing punctuation outside closing alignment markers (there can be many in a row)
                while '.\\zaln-e\\*' in text: text = text.replace( '.\\zaln-e\\*', '\\zaln-e\\*.' )
                while ',\\zaln-e\\*' in text: text = text.replace( ',\\zaln-e\\*', '\\zaln-e\\*,' )
                # unfoldingWord uses braces to indicate added text
                # but they often open and close on different lines so try to automagically fix that
                if text.count('{') > text.count('}'): text = f'{text}\\add*'
                elif text.count('}') > text.count('{'): text = f'\\add {text}'
                text = text.replace( '{', '\\add ' ).replace( '}', '\\add*' )
            elif self.workName == 'T4T':
                text = text.replace( '<', '◄' ).replace( '>', '►' ) # Not sure why these angle brackets occur occasionally

            if marker != 'c' and '\\ca ' in text: # An alternate chapter number should only follow the chapter number, e.g., \\c 3 \\ca 4\\ca*
                ixCA = text.index( '\\ca ' )
                caContext = f"{'…' if ixCA>30 else ''}{text[max(0,ixCA-30):ixCA+20]}{'…' if len(text)>ixCA+20 else ''}"
                loadErrors.append( f"{self.BBB} {C}:{V} Found alternate chapter number (\\ca) not after a chapter number (\\c) in \\{marker}: {caContext!r}" )
                logging.error( f"Found alternate chapter number (\\ca) not after a chapter number (\\c) in \\{marker} after {self.workName} {self.BBB} {C}:{V}: {caContext!r}" )
                self.addPriorityError( 60, C, V, "Found alternate chapter number (\\ca) not after a chapter number (\\c)" )
                if BibleOrgSysGlobals.strictCheckingFlag:
                    raise ValueError( f"{self.workName} {self.BBB} {C}:{V} Alternate chapter number (\\ca) not after a chapter number (\\c) in \\{marker}: {caContext!r}" )

            if '*' in text: # Remove any invalid closing markers for newLine markers, e.g., '\lit*' (they contain no text, and would otherwise start an empty paragraph)
                for closingMarker in set( NEWLINE_CLOSING_MARKER_RE.findall( text ) ):
                    if usfm_markers_py.is_newline_marker( closingMarker ):
                        loadErrors.append( f"{self.BBB} {C}:{V} Removed invalid '\\{closingMarker}*' closing marker for newLine marker within line in \\{marker}: {text!r}" )
                        logging.warning( f"Removed invalid '\\{closingMarker}*' closing marker for newLine marker after {marker} {self.workName} {self.BBB} {C}:{V}: {text!r}" )
                        text = text.replace( f'\\{closingMarker}*', '' )
            if '\\zaln-' in text: # Shouldn't happen because checkAlignmentMarkers() was called first
                loadErrors.append( f"{self.BBB} {C}:{V} Found leftover alignment marker(s) within line in \\{marker}: {text!r}" )
                logging.critical( f"Found leftover alignment marker(s) within line after {self.workName} {self.BBB} {C}:{V} in \\{marker}: {text!r}" )
                if BibleOrgSysGlobals.missionCriticalFlag: text = LEFTOVER_ALIGNMENT_RE.sub( '', text )
            if '\\' in text: # Check the markers inside the lines (in case they're newLine markers)
                ix, haveReported = 0, False
                for insideMarker, iMIndex, nextSignificantChar, fullMarker, characterContext, endIndex, markerField in usfm_markers_py.get_marker_list_from_text( text ):
                    # if self.workName=='ULT' and self.BBB=='JER' and C=='4' and V=='14':
                    # print( f"\n{insideMarker=} {iMIndex=} {nextSignificantChar=} {fullMarker=} {characterContext=} {endIndex=} {markerField=}" )
                    # print( f"   {text[:iMIndex]=}")
                    # print( f"   {text[iMIndex:]=}")
                    assert text[iMIndex:].startswith( fullMarker ) # The Rust code had a Unicode error that made this fail
                    if insideMarker == '\\': # it's a free-standing backslash
                        loadErrors.append( f"{self.BBB} {C}:{V} Improper free-standing backslash character within line in \\{marker}: {text!r}" )
                        logging.critical( f"Improper free-standing backslash character within line after {self.workName} {self.BBB} {C}:{V} in \\{marker}: {text!r}" ) # Only log the first error in the line
                        self.addPriorityError( 100, C, V, "Improper free-standing backslash character inside a line" )
                    elif usfm_markers_py.is_newline_marker( insideMarker ): # Need to split the line for everything else to work properly
                        thisText = text[ix:iMIndex].rstrip()
                        # A marker straight after another one is fine, e.g., '\\q1 \\v 2', because USFM treats newlines like spaces
                        if thisText and not haveReported:
                            haveReported = True
                            loadErrors.append( f"{self.BBB} {C}:{V} NewLine marker {insideMarker!r} shouldn't appear within line in \\{marker}: {text[:MAX_TEXT_SHOWN]+('…' if len(text)>MAX_TEXT_SHOWN else '')!r}" )
                            # (logging.critical if self.workName=='ULT' and self.BBB=='JER' and C=='4' else logging.warning)( f"NewLine marker {insideMarker!r} shouldn't appear within line after {marker} {self.workName} {self.BBB} {C}:{V}: {text!r}" ) # Only log the first error in the line
                            logging.warning( f"NewLine marker {insideMarker!r} shouldn't appear within line after {marker} {self.workName} {self.BBB} {C}:{V}: {text!r}" ) # Only log the first error in the line
                            self.addPriorityError( 96, C, V, f"NewLine marker \\{insideMarker} shouldn't be inside a line" )
                        self.addLine( marker, thisText )
                        # if self.workName=='ULT' and self.BBB=='JER' and C=='4':
                        #     print( f"Added split line: {marker}={thisText!r}" )
                        ix = iMIndex + 1 + len(insideMarker) + len(nextSignificantChar) # Get the start of the next text -- the 1 is for the backslash
                        # dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Did a split from {addMarker}:{addText!r} to {marker}:{thisText!r} leaving {insideMarker}:{text[ix:]!r}" )
                        marker = insideMarker # setup for the next line
                if ix != 0: # We must have separated multiple lines
                    text = text[ix:] # Get the final bit of the line

            # assert '\\v' not in text
            # if '\\v' in text: print( f"doAddLine( '{addMarker}', '{addText}' ) -> {marker=} {text=}" ); assert False, "We want to stop here"
            # if self.workName=='ULT' and self.BBB=='JER' and C=='4':
            #     print( f"Added final line: {marker}={text!r}\n" )
            self.addLine( marker, text ) # Call the function in the base class to save the line (or the remainder of the line if we split it above)
        # end of doAddLine


        MAX_EXPECTED_NESTING_LEVELS = 25 # Don't allow unlimited nesting -- 22 in UST Rom 9:21-22
        # NOTE: It's encoded as either nested or overlapping \zaln-s fields, but logically it's a sequence of original language words

        def handleUWEncoding( givenMarker:str, givenText:str, variables:dict[str,Any] ) -> tuple[str,str]:
            """
            Extracts all of the uW alignment information from a translation.
                This uses custom \\zaln fields (with complex nesting)
                    and also \\w fields.

            Alters variables dict as a side-effect.

            Returns a new marker and text with uW alignment markers (zaln-s and zaln-e) removed
                (but \\w markers left in the text)
            """
            debuggingThisFunction = DEBUGGING_THIS_MODULE or False # (99 if self.BBB=='NEH' and C=='1' else False)
            # if self.BBB=='NEH' and C=='1' and V=='2': assert False, "We want to stop here"
            if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag:
                fnPrint( debuggingThisFunction, f"'{self.workName}' {self.BBB}_{C}:{V} handleUWEncoding( {givenMarker}={givenText!r}\n              level={variables['level']}, aText='{variables['text']}', aWords='{variables['words']}' )…" )
            # TODO: Why do these next two lines not catch ULT JER ???
            assert not givenMarker.startswith('zaln-e'), f"{self.workName} {self.BBB} {C}:{V} {givenMarker=} shouldn't begin a line"
            if givenMarker.startswith('zaln-e'): print( f"{self.workName} {self.BBB} {C}:{V} {givenMarker=} shouldn't begin a line" ); ALWAYS_STOP
            if variables['text']:
                assert variables['text'].startswith( 'x-strong="' )
                assert variables['text'].endswith( '"' )
                assert 'zaln' not in variables['text']
            if variables['words']:
                if not BibleOrgSysGlobals.strictCheckingFlag:
                    variables['words'] = variables['words'].rstrip() # Shouldn't really be necessary
                #assert variables['words'].startswith( '\\w ' ) # Not currently true (e.g., might have verse number)
                if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 4:
                    dPrint( 'Verbose', debuggingThisFunction, f"{self.workName} {self.BBB}_{C}:{V} words={variables['words']}=")
                try: dPrint( 'Verbose', debuggingThisFunction, f"-1={variables['words'][-1]} -2={variables['words'][-2]}" )
                except IndexError: pass
                # dPrint( 'Quiet', debuggingThisFunction, f"-5:-1={variables['words'][-5:-1]} -6:-2={variables['words'][-6:-2]}" )
                if variables['words'].endswith( '"\\w**' ):
                    if (debuggingThisFunction) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', debuggingThisFunction, "Drop final double asterisk!!!! (for Hindi IRV ???)")
                    variables['words'] = variables['words'][:-1]
                if not ( variables['words'].endswith( '"\\w*' )
                or variables['words'].endswith( '\\w*{' ) # UST Act 1:18 (or should this have been handled earlier)
                or (variables['words'][-1] in BibleOrgSysGlobals.TRAILING_WORD_PUNCT_CHARS
                    and variables['words'][:-1].endswith( '\\w*{' )) # e.g., UST 1CH 4:12 '\\w Jephunneh\\w*{, another descendant…}'
                or ((variables['words'][-1] in '-\u200c' # Zero-width non-joiner (for Kannada IEV)
                    or variables['words'][-1] in BibleOrgSysGlobals.TRAILING_WORD_PUNCT_CHARS)
                        and variables['words'][-5:-1] == '"\\w*' ) \
                or (variables['words'][-1] in BibleOrgSysGlobals.TRAILING_WORD_PUNCT_CHARS
                    and len(variables['words'])>1 and variables['words'][-2] in BibleOrgSysGlobals.TRAILING_WORD_PUNCT_CHARS
                    and variables['words'][-6:-2] == '"\\w*' ) ):
                        logging.critical( f"handleUWEncoding({givenMarker=} {givenText=} {variables['level']=} {variables['maxLevel']=}) got a problem at '{self.workName}' {self.BBB}_{C}:{V} with {variables['words']=}" )
                        # ['words']=' \\w the|x-occurrence="2" x-occurrences="3"\\w* {\\w head|x-occurrence="2" x-occurrences="2"\\w*|'
                assert 'zaln' not in variables['words']
            if variables['level'] > MAX_EXPECTED_NESTING_LEVELS:
                logging.critical( f"handleUWEncoding: exceeded maximum nesting levels ({givenMarker=} {givenText=} {variables['level']=} {variables['maxLevel']=}) got a problem at {self.BBB}_{C}:{V} with {variables['words']=}" )


            def saveAlignment( C:str, V:str, textStr:str, wordsStr:str ) -> None:
                """
                A new alignment is a 4-tuple: C, V, (Heb/Grk) textStr, (translated) wordStr.

                Normally a new alignment is just appended to the variables['saved'] list.

                However, some alignments are discontiguous, i.e., the Heb/Grk words aren't side-by-side
                    so we have to append this alignment (with a joiner ' & ') to a previously saved alignment in this case.
                """
                if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag:
                    fnPrint( debuggingThisFunction, f"  saveAlignment( {C}:{V}, '{textStr}', '{wordsStr}' ) for {self.BBB} with {len(variables['saved'])} entries…" )
                assert '\\w' not in textStr
                assert wordsStr.count('\\w ') == wordsStr.count('\\w*')

                for j,entry in enumerate( reversed( variables['saved'] ) ):
                    oldC, oldV, oldTextStr, oldWordsStr = entry
                    # if self.BBB=='NEH' and C=='1' and V=='1': dPrint( 'Quiet', debuggingThisFunction, f"saveAlignment() got previously saved {self.BBB} {oldC}:{oldV}, {oldTextStr}, {oldWordsStr}")
                    if oldV != V or oldC != C: break
                    # if self.BBB=='NEH' and C=='1' and V=='1': dPrint( 'Quiet', debuggingThisFunction, f"saveAlignment() still in same {self.BBB} verse {C}:{V} @ -{j}!" )
                    if oldTextStr == textStr: # we have a discontiguous alignment
                        ix = len(variables['saved']) - j - 1
                        # if self.BBB=='NEH' and C=='1' and V=='1': dPrint( 'Quiet', debuggingThisFunction, f"saveAlignment() discontiguous still have same {self.BBB}_{C}:{V} original word @ {ix}!" )
                        # if self.BBB=='NEH' and C=='1' and V=='1': dPrint( 'Quiet', debuggingThisFunction, "saveAlignment() discontiguous check:", variables['saved'][ix] )
                        discard = variables['saved'].pop( ix ) # Remove old entry from list
                        assert discard == entry
                        # Append non-contiguous join to oldWordsStr and insert where we deleted
                        #   We use a joiner ' & ' that can easily be detected
                        # if self.BBB=='NEH' and C=='1' and V=='1': dPrint( 'Quiet', debuggingThisFunction, f"    saveAlignment: Combined {self.BBB}_{C}:{V} discontiguous will be: '{oldWordsStr} & {wordsStr}'" )
                        variables['saved'].insert( ix, (C,V, textStr, f'{oldWordsStr} & {wordsStr}') )
                        return

                # if not appended: # Just add a normal new entry
                variables['saved'].append( (C,V, textStr, wordsStr) )
                # if self.BBB=='NEH' and C=='1' and V=='1': dPrint( 'Quiet', debuggingThisFunction, f"    saveAlignment: Appended new alignment 4-tuple to variables for {self.BBB}_{C}:{V} to get saved({len(variables['saved'])})={variables['saved']}" )
            # end of saveAlignment helper function inside handleUWEncoding


            def findInternalStarts( marker:str, text:str, variables:dict[str,Any] ) -> tuple[str,str]:
                """
                Finds self-closed \\zaln-s alignment start markers that may occur inside the line.

                Removes the markers, and increments variables['level']
                    and appends the enclosed text to the variables['text'] variable
                Thus alters variables dict as a side-effect.

                Returns a new marker and text with uW start alignment markers removed.
                """
                if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag:
                    fnPrint( debuggingThisFunction, f"  findInternalStarts( {marker!r}, {text!r}, level={variables['level']}, aText='{variables['text']}', aWords='{variables['words']}' )…" )
                assert marker not in ('zaln-s','zaln-e')

                for numFound in range( 99 ):
                    if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                        dPrint( 'Never', debuggingThisFunction, f"    findInternalStarts: Loop {numFound} with text='{text}'" )
                    ixAlignmentStart = text.find( '\\zaln-s |' )
                    if ixAlignmentStart == -1:
                        if text.find('zaln-s') > 0:
                            logging.error( f"Found unexpected 'zaln-s' without backslash in {self.BBB}_{C}:{V} {marker}='{text}'" )
                        break # Didn't find it
                    #else: # Found zaln-s alignment start marker
                    lookForCount = max( 1, variables['level'] ) # How many consecutive self-closed end-markers to search for
                    ixAlignmentEnd = text.find( '\\zaln-e\\*' * lookForCount )
                    if ixAlignmentEnd!=-1 and ixAlignmentEnd < ixAlignmentStart:
                        # Usually this happens around punctuation such as Hebrew maqqef (where spaces aren't wanted)
                        # We have to process the end of the previous field first
                        assert variables['level'] > 0, f"uW alignment format error in {self.workName} {self.BBB}_{C}:{V} {variables['level']=} {marker}='{text}'"
                        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                            dPrint( 'Never', debuggingThisFunction, f"        findInternalStarts: Found {lookForCount} preceding level {variables['level']} end marker(s) inside line" )
                        assert variables['text']
                        if marker == 'INLINE': assert not variables['words']
                        text = text.replace( '\\zaln-e\\*' * lookForCount, '', 1 ) # Remove whatever we found above
                        while ixAlignmentEnd<len(text) and text[ixAlignmentEnd] in BibleOrgSysGlobals.TRAILING_WORD_PUNCT_CHARS:
                            #dPrint( 'Quiet', debuggingThisFunction, f"        findInternalStarts: Appended punctuation {text[ixAlignmentEnd]} to '{variables['words']}'" )
                            # variables['words'] += text[ixAlignmentEnd+9] # Append the punctuation
                            ixAlignmentEnd += 1 # Account for the punctuation or space
                        variables['words'] += text[:ixAlignmentEnd] if marker=='INLINE' \
                                                else f' \\{marker} {text[:ixAlignmentEnd]}'
                        assert variables['words']
                        #dPrint( 'Quiet', debuggingThisFunction, "words1", variables['words'] )
                        saveAlignment( C, V, variables['text'], variables['words'] )
                        # if marker=='v' or f'\\{marker}*' in text[:ixAlignmentEnd]: # the bit we're about to drop
                        #     marker = 'INLINE' # not totally sure that this is the right thing to do
                        # 9 below is len('\zaln-e\*')
                        # if text[:ixAlignmentEnd+9*lookForCount]: dPrint( 'Never', debuggingThisFunction, f"{self.workName} {self.BBB}_{C}:{V} {marker} findInternalStarts: Dropped '{text[:ixAlignmentEnd+9*lookForCount]}' before '{text[ixAlignmentEnd+9*lookForCount:]}' with text={variables['text']} and words={variables['words']}" )
                        # text = text[ixAlignmentEnd+9*lookForCount:] # 9=len('\zaln-e\*')
                        variables['text'] = variables['words'] = ''
                        variables['level'] = 0
                        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                            dPrint( 'Never', debuggingThisFunction, f"      findInternalStarts: Decreased level to {variables['level']}" )
                        assert variables['level'] >= 0
                        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                            dPrint( 'Never', debuggingThisFunction, f"      Now got rest1 text='{text}'" )
                        continue
                    assert 'zaln-e' not in text[:ixAlignmentStart] # Make sure our nesting isn't confused
                    ixAlignmentStartEnding = text.find( '\\*' ) # Even start marker should be (self-)closed
                    if ixAlignmentStartEnding == -1: # Wasn't self-closing
                        loadErrors.append( f"{self.BBB} {C}:{V} Unclosed '\\{marker}' Door43 custom alignment marker at beginning of line (with no text)" )
                        logging.warning( f"Unclosed '\\{marker}' Door43 custom alignment marker after {self.BBB} {C}:{V} at beginning of line (with no text)" )
                        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                            dPrint( 'Info', debuggingThisFunction, "The above warnings and error messages need fixing!")
                        if debuggingThisFunction or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag: assert False, "We want to stop here" # Error messages need fixing
                    else: # self-closing was ok
                        variables['level'] += 1
                        if variables['level'] > variables['maxLevel']:
                            variables['maxLevel'] = variables['level']
                        if variables['level'] > MAX_EXPECTED_NESTING_LEVELS:
                            logging.critical( f"findInternalStarts exceeded max nesting levels ({MAX_EXPECTED_NESTING_LEVELS}) at {self.workName} {self.BBB}_{C}:{V} {marker}='{text[:100]}'" )
                            break # TODO: what trouble does this cause ???
                        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                            dPrint( 'Never', debuggingThisFunction, f"      findInternalStarts: Increased level to {variables['level']}" )
                        variables['text'] += ('|' if variables['text'] else '') \
                                    + text[ixAlignmentStart+9:ixAlignmentStartEnding].strip() # Can still be a space after the |
                        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                            dPrint( 'Never', debuggingThisFunction, f"      Now got alignmentText='{variables['text']}'" )
                        text = text[:ixAlignmentStart] + text[ixAlignmentStartEnding+2:]
                        if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                            dPrint( 'Never', debuggingThisFunction, f"      Now got rest2 text='{text}'" )

                #if variables['level'] > 0:
                    #variables['words'] += f'{marker} {text}'

                if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                    dPrint( 'Never', debuggingThisFunction, f"    findInternalStarts returning {marker}='{text}' with lev={variables['level']}, aText='{variables['text']}', aWords='{variables['words']}'" )
                if 'zaln-s' in text:
                    logging.critical( f"findInternalStarts() missed processing a zaln-s marker in {self.BBB}_{C}:{V} {marker}='{text}'" )
                return marker, text
            # end of findInternalStarts function


            # handleUWEncoding function main code
            marker, text = givenMarker, givenText
            if marker == 'zaln-s':
                assert not variables['text']
                assert text.startswith('|')
                # Put marker into line then we can use the same function for inline milestone starts
                marker, text = findInternalStarts( 'INLINE', f'\\{marker} {text}', variables )
            elif marker == 'zaln-e': # unexpected
                logging.critical( "Didn't expect zaln-e marker at beginning of line" )
                assert False, "We want to stop here"

            # Could be v, w, etc. -- now look inside the text
            marker, text = findInternalStarts( marker, text, variables ) # Could be more

            # Look for any self-closed end-alignment milestones
            if variables['level'] > 0:
                if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                    dPrint( 'Never', debuggingThisFunction, f"     handleUWEncoding:  Looking for {variables['level']} end marker(s)…" )
                endMarkers = '\\zaln-e\\*' * variables['level']
                ixEndMarkers = text.find( endMarkers )
                assert ixEndMarkers != 0 # Not expected at the beginning of a line
                if ixEndMarkers > 0: # Found end alignment marker(s)
                    if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                        dPrint( 'Never', debuggingThisFunction, f"        handleUWEncoding: Found {variables['level']} end marker(s)" )
                    assert variables['text']
                    if marker == 'INLINE': assert not variables['words']
                    adjustedText = text.replace( endMarkers, '', 1 ) # Remove whatever we found above
                    punctCount = 0
                    while (ixEndMarkers+punctCount)<len(adjustedText) and adjustedText[ixEndMarkers+punctCount] in BibleOrgSysGlobals.TRAILING_WORD_PUNCT_CHARS:
                        #dPrint( 'Quiet', debuggingThisFunction, f"        findInternalStarts: Appended punctuation {text[ixAlignmentEnd]} to '{variables['words']}'" )
                        # variables['words'] += text[ixAlignmentEnd+9] # Append the punctuation
                        punctCount += 1 # Account for the punctuation or space
                    variables['words'] += adjustedText[:ixEndMarkers+punctCount] if marker=='INLINE' \
                                            else f' \\{marker} {adjustedText[:ixEndMarkers+punctCount]}'
                    if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                        dPrint( 'Never', debuggingThisFunction, f"{marker}='{text}' GOT1 variables['words']='{variables['words']}'" )
                    assert variables['words']
                    assert variables['words'].count('\\w ') == variables['words'].count('\\w*')
                    #dPrint( 'Quiet', debuggingThisFunction, "words2", variables['words'] )
                    saveAlignment( C, V, variables['text'], variables['words'] )
                    text = text[:ixEndMarkers] + text[ixEndMarkers+len(endMarkers):] # Could be punctuation or more on the end
                    variables['text'] = variables['words'] = ''
                    if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                        dPrint( 'Never', debuggingThisFunction, f"      handleUWEncoding: Reset level from {variables['level']} to zero" )
                    variables['level'] = 0
                    #dPrint( 'Never', debuggingThisFunction, f"      Decreased level to {variables['level']}" )
                    #assert variables['level'] >= 0
                elif '\\zaln-e' in text:
                    logging.critical( f"Not enough {self.workName} {self.BBB} zaln-e markers (expected {variables['level']}) in {marker}={text}" )
                    assert False, "We want to stop here" # Not enough zaln-e markers
                else: # end marker(s) must be on a following line
                    #dPrint( 'Quiet', debuggingThisFunction, self.wordName, self.BBB, C, V, "words3a", variables['words'] )
                    #dPrint( 'Quiet', debuggingThisFunction, f"{marker}={text}" )
                    if marker == 'INLINE':
                        assert not variables['words']
                        if not text.strip(): # Line held only \zaln-s milestone(s) -- valid USFM: the aligned words follow on later lines (e.g., ULT 1KI, JER)
                            return None, None # Caller has nothing to add for this line
                    variables['words'] += text if marker=='INLINE' else f' \\{marker} {text}'
                    #dPrint( 'Quiet', debuggingThisFunction, "words3b", variables['words'] )
                    if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                        dPrint( 'Never', debuggingThisFunction, f"{marker}='{text}' GOT2 variables['words']='{variables['words']}'" )
                    assert variables['words'], f"{self.workName} {self.BBB} {C}:{V} has no words variables -- does it have a \\zaln-s line that ends with '\"\\*'???"
                    assert variables['words'].count('\\w ') == variables['words'].count('\\w*')

            if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                dPrint( 'Never', debuggingThisFunction, f"handleUWEncoding: Got near end1 with {marker}='{text}'" )
            #dPrint( 'Quiet', debuggingThisFunction, "rawLines", self._rawLines[-4:] )
            if 'zaln' in text: # error because we have no open levels
                logging.critical( f"Why is zaln in '{self.BBB}' {marker}='{text}' with no open levels" )
            if marker=='INLINE' and text: # then we need to supply a remaining marker
                if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                    dPrint( 'Never', debuggingThisFunction, f"handleUWEncoding: Find a new marker to replace {marker}='{text}'" )
                # if text.startswith( '\\w ' ) \
                # or text[1:].startswith( '\\w ' ): # There may be preceding punctuation (actually, maybe something like ', “\w Then...')
                if text[0]=='\\' and text[1]!='w' and text[2]==' ': # e.g., startswith( '\\p ') or startswith( '\\q ') or startswith( '\\v ') or startswith( '\\f ')
                    marker, text = text[1], text[3:]
                elif text[0]=='\\' and text[3]==' ': # e.g., startswith( '\\pi ') or startswith( '\\q1 ')
                    marker, text = text[1:3], text[4:]
                else:
                    if text[0] not in ',:;.?!”’} -—[‘"' and not text.startswith( '\\w '): dPrint( 'Never', debuggingThisFunction, f"handleUWEncoding '{self.workName}' {self.BBB}_{C}:{V}: handled INLINE '{text}'" )
                    marker = 'v~' # 'XXXp~'
            if marker == 'INLINE':
                logging.critical( f"Programming error in {self.BBB} handleUWEncoding() with INLINE='{text}'" )

            if (debuggingThisFunction) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                dPrint( 'Never', debuggingThisFunction, f"  handleUWEncoding returning {marker}='{text}' with level={variables['level']}, aText='{variables['text']}', aWords='{variables['words']}'" )
            assert 'zaln' not in variables['text']
            assert '\\w' not in variables['text']
            assert 'zaln' not in variables['words']
            if givenText and givenText[-1] in BibleOrgSysGlobals.TRAILING_WORD_PUNCT_CHARS:
                assert text[-1] == givenText[-1]
            return marker, text
        # end of handleUWEncoding


        # Main code for USFMBibleBook.load()
        issueLinePositioningErrors = True # internal markers at beginning of line, etc.
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "OBNS", self.containerBibleObject.objectNameString )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, dir(self.containerBibleObject) )

        # gotUWEncoding = False
        # alignmentVariables = { 'level':0, 'maxLevel':0, 'text':'', 'words':'', 'saved':[] }
        # try:
        #     if self.containerBibleObject.uWencoded:
        #         gotUWEncoding = True
        #         issueLinePositioningErrors = False
        # except AttributeError: pass # Don't worry about it

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"Loading {filename}…" )
        #self.BBB = BBB
        #self.isSingleChapterBook = bos_books_codes_py.is_single_chapter_book( BBB )
        self.sourceFilename = filename
        self.sourceFolder = folder
        self.sourceFilepath = os.path.join( folder, filename ) if folder else filename
        originalBook = USFMFile()
        if encoding is None: encoding = 'utf-8'
        originalBook.read( self.sourceFilepath, encoding=encoding )

        # A nested character marker (e.g., \\+w inside a footnote) can't start a new paragraph,
        #   so a line beginning with one just continues the previous line (e.g., UHB 2SA 23:8 multi-line Qere footnote)
        for ix in range( len(originalBook.lines)-1, 0, -1 ): # backwards, so consecutive lines all get joined
            nestedMarker, nestedText = originalBook.lines[ix]
            if nestedMarker and nestedMarker[0] == '+':
                prevMarker, prevText = originalBook.lines[ix-1]
                originalBook.lines[ix-1] = (prevMarker, f"{prevText.rstrip()} \\{nestedMarker}{'' if nestedMarker.endswith('*') else ' '}{nestedText}")
                del originalBook.lines[ix]

        # Self-closed milestones (e.g., \\ts-s\\*, \\vid|MRK 4:26\\*, \\list-s\\*) don't start a new paragraph even if they're at the start of a line,
        #   so put them at the end of the previous line (along with any following text, unless it starts with a newline marker)
        # (\\ts\\* and \\zaln-…\\* milestones are handled separately below)
        for ix in range( len(originalBook.lines)-1, 0, -1 ): # backwards, so consecutive lines all get joined
            marker, text = originalBook.lines[ix]
            if not marker or ( '\\*' not in marker and '\\*' not in text ): continue
            line = f"\\{marker}{'' if marker.endswith('*') else ' '}{text}"
            match = LEADING_MILESTONES_RE.match( line )
            if not match: continue
            milestones, remainder = match.group(), line[match.end():]
            nextMarkerMatch = re.match( r'\\([a-z][a-z0-9]*)(?: |$)', remainder )
            if nextMarkerMatch and usfm_markers_py.is_newline_marker( nextMarkerMatch.group(1) ):
                originalBook.lines[ix] = (nextMarkerMatch.group(1), remainder[nextMarkerMatch.end():])
                remainder = ''
            else: del originalBook.lines[ix]
            prevMarker, prevText = originalBook.lines[ix-1]
            prevSpace = '' if not prevText or prevText[-1]==' ' or prevMarker.endswith('*') else ' '
            originalBook.lines[ix-1] = (prevMarker, f"{prevText}{prevSpace}{milestones if remainder else milestones.rstrip()}{remainder}")

        # Pre-check for uW alignment encoding in this file (it's not in FRT, etc.)
        gotUWEncoding = False
        for marker,text in originalBook.lines:
            # NOTE: UHB and SR-GNT use the uW /w fields at the beginnings of lines, but doesn't contain /zaln or /ts fields
            if marker in ('zaln-s','zaln-e\\*','ts\\*','w') or '\\zaln-' in text:
                gotUWEncoding = True
                break
        if gotUWEncoding:
            self.containerBibleObject.uWencoded = True
            issueLinePositioningErrors = False
            # A \zaln-e\* end milestone may validly start a new line (e.g., ULT JER 31:35, EZK 22:9)
            #   but our alignment handling expects it on the same line as the last aligned word, so join it on
            for ix in range( len(originalBook.lines)-1, 0, -1 ): # backwards, so consecutive lines all get joined
                if originalBook.lines[ix][0] == 'zaln-e\\*':
                    prevMarker, prevText = originalBook.lines[ix-1]
                    originalBook.lines[ix-1] = (prevMarker, f"{prevText.rstrip()}\\zaln-e\\*{originalBook.lines[ix][1]}")
                    del originalBook.lines[ix]
        alignmentVariables = { 'level':0, 'maxLevel':0, 'text':'', 'words':'', 'saved':[] }

        # Do some important cleaning up before we save the data
        C, V = '-1', '-1' # So first/id line starts at -1:0
        lastMarker = lastText = None
        loadErrors:list[str] = []
        repeatedProblems:dict[str,list[str]] = {} # Things that can happen thousands of times, so we only give one error for each in the book
        # Make sure that character markers stay separate from the word when the alignment or word markers get removed, e.g., \\it\\zaln-s …\\*\\w word
        for lineIndex,(marker,text) in enumerate( originalBook.lines ):
            if text and UNSPACED_MARKER_RE.search( text ):
                originalBook.lines[lineIndex] = (marker, UNSPACED_MARKER_RE.sub( r'\1 ', text ))
        for problemC,problemV,problem in checkCharacterFields( originalBook.lines, repair=BibleOrgSysGlobals.missionCriticalFlag ):
            loadErrors.append( f"{self.BBB} {problemC}:{problemV} {problem}" )
            logging.error( f"{problem} in {self.workName} {self.BBB} {problemC}:{problemV}" )
            self.addPriorityError( 40, problemC, problemV, problem )
        if gotUWEncoding:
            for problemC,problemV,problem in checkAlignmentMarkers( originalBook.lines, repair=BibleOrgSysGlobals.missionCriticalFlag ):
                if BibleOrgSysGlobals.strictCheckingFlag: raise ValueError( f"{self.workName} {self.BBB} {problemC}:{problemV} {problem}" )
                loadErrors.append( f"{self.BBB} {problemC}:{problemV} {problem}" )
                logging.error( f"{problem} in {self.workName} {self.BBB} {problemC}:{problemV}" )
                self.addPriorityError( 40, problemC, problemV, problem )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "USFMBibleBook.load():", type(originalBook), type(originalBook.lines), len(originalBook.lines), originalBook.lines[0] )
        for marker,text in originalBook.lines: # Always process a line behind in case we have to combine lines
            if marker:
                marker = BibleOrgSysGlobals.fixInvalidMarkerLevel( marker, f"{self.workName} {self.BBB} {C}:{V}", loadErrors ) # e.g., ili3 (or ili2 if mission critical)
                marker, text = BibleOrgSysGlobals.fixMissingChapterVerseSpace( marker, text, f"{self.workName} {self.BBB} {C}:{V}", loadErrors ) # e.g., \v24
            # if self.workName=='SR-GNT' and self.BBB=='MRK' and C=='5' and V=='26': assert False, "We want to stop here"
            if DEBUGGING_THIS_MODULE and gotUWEncoding:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'''\n'{self.workName}' {self.BBB} USFMBible.load() loop for line {marker}='{text}' for alignment level = {alignmentVariables['level']} (Max so far = {alignmentVariables['maxLevel']})
    Alignment text = {alignmentVariables['text']!r}{chr(10) if alignmentVariables['text'] else ''}    Alignment words = {alignmentVariables['words']!r}''' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Alignments ({len(alignmentVariables['saved'])}) = {alignmentVariables['saved']}" )
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Num saved alignments = {len(alignmentVariables['saved']):,}:" )
                if len(alignmentVariables['saved']) >= 3:
                    dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"      Saved -3 is {alignmentVariables['saved'][-3][0]}:{alignmentVariables['saved'][-3][1]} with {alignmentVariables['saved'][-3][2]}='{alignmentVariables['saved'][-3][3]}'" )
                if len(alignmentVariables['saved']) >= 2:
                    dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"      Saved -2 is {alignmentVariables['saved'][-2][0]}:{alignmentVariables['saved'][-2][1]} with {alignmentVariables['saved'][-2][2]}='{alignmentVariables['saved'][-2][3]}'" )
                if len(alignmentVariables['saved']) >= 1:
                    dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"      Saved -1 is {alignmentVariables['saved'][-1][0]}:{alignmentVariables['saved'][-1][1]} with {alignmentVariables['saved'][-1][2]}='{alignmentVariables['saved'][-1][3]}'" )

            # Check for lines like:
            #   \w='480|x-occurrence="1" x-occurrences="1"\w*\w th|x-occurrence="1" x-occurrences="1"\w*' after ULT KI1 6:1
            # I'm not totally sure why we needed to detect this??? Removed Feb2023
            # if '\\w*\\w ' in text: # two separate words with no space or punctuation between them
            #     if marker in ('w','v','p','zaln-s'):
            #         ixWordEndIndex = text.index( '|' )
            #         firstWord = text[:ixWordEndIndex]
            #         if not firstWord.isdigit():
            #             loadErrors.append( "{} {}:{} Found suspect concatenated w fields in \\{}='{}'" \
            #                         .format( self.BBB, C, V, marker, text ) )
            #             logging.warning( "Found suspect concatenated w fields in \\{}='{}' after {} {} {}:{}" \
            #                         .format( marker, text, self.workName, self.BBB, C, V ) )
            #         # else: print( f"handleUWEncoding(): Got '{text[ixWordEndIndex+1:]}' immediately following '{firstWord}' in '{self.workName}' {self.BBB}_{C}:{V}")
            #     else: print( f"Mismatched in \\w fields {marker}='{text}'" ); assert False, "We want to stop here" # Some other marker

            if (marker=='w' and text.count('\\w ')+1 !=  text.count('\\w*')) \
            or (marker!='w' and text.count('\\w ') !=  text.count('\\w*')):
                loadErrors.append( f"{self.BBB} {C}:{V} Found wrongly coded w fields in \\{marker}='{text}'" )
                logging.error( f"Found wrongly coded w fields in \\{marker}='{text}' after {self.workName} {self.BBB} {C}:{V}" )
                text = f'{text}\\w*' if marker=='w' else ' '
            if (marker == 'w' and text.count('\\w ')+1 !=  text.count('\\w*')) \
            or (marker != 'w' and  text.count('\\w ') !=  text.count('\\w*')):
                loadErrors.append( f"{self.BBB} {C}:{V} Found mismatched w fields in \\{marker}='{text}'" )
                logging.critical( f"Found mismatched w fields in \\{marker}='{text}' after {self.workName} {self.BBB} {C}:{V}" )

            if marker == 's5': # it's a Door43 translatable section, i.e., not a section heading at all but an obsolete chunking marker
                # We remove these
                # TODO: Shouldn't we be converting these to the correct \\ts\\* ???
                if text:
                    if text.strip():
                        loadErrors.append( f"{self.BBB} {C}:{V} Removed '\\{marker}' Door43 custom marker at beginning of line (WITH text)" )
                        logging.error( f"Removed '\\{marker}' Door43 custom marker after {self.workName} {self.BBB} {C}:{V} at beginning of line (WITH text)" )
                        text = text.lstrip() # Can be an extra space in here!!! (eg., ULT MAT 12:17)
                        if text.startswith( '\\v ' ):
                            marker, text = 'v', text[3:] # Drop s5 and adjust marker
                        else:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USFMBibleBook.load() {self.workName} {self.BBB} s5 {text=}" )
                            if self.doExtraChecking: assert False, "We want to stop here"
                    else: # was just whitespace
                        repeatedProblems.setdefault( f"Removed '\\{marker}' Door43 chunking marker", [] ).append( f'{C}:{V}' )
                        logging.warning( f"Removed '\\{marker}' Door43 custom marker after {self.BBB} {C}:{V} at beginning of line (with following whitespace)" )
                        continue # so it just gets ignored, effectively deleted
                else: # have s5 field without text!
                    repeatedProblems.setdefault( f"Removed '\\{marker}' Door43 chunking marker", [] ).append( f'{C}:{V}' )
                    logging.warning( f"Removed '\\{marker}' Door43 custom marker after {self.BBB} {C}:{V} at beginning of line (with no text)" )
                    continue # so it just gets ignored, effectively deleted
            elif marker == 'ts\\*': # it's a Door43 translatable section, i.e., self-closed chunking milestone
                # We remove these
                # TODO: Shouldn't we be keeping these?
                if text:
                    if text.strip():
                        loadErrors.append( f"{self.BBB} {C}:{V} Removed '\\{marker}' Door43 chunking marker at beginning of line (WITH text)" )
                        logging.error( f"Removed '\\{marker}' Door43 chunking marker after {self.workName} {self.BBB} {C}:{V} at beginning of line (WITH text)" )
                        text = text.lstrip() # Can be an extra space in here!!! (eg., ULT MAT 12:17)
                        if text.startswith( '\\v ' ):
                            marker, text = 'v', text[3:] # Drop \ts\\* and adjust marker
                        elif text.startswith( '\\w ' ):
                            marker, text = 'w', text[3:] # Drop \ts\\* and adjust marker
                        elif text.startswith( '{\\w ' ): # uW UST Exo 17:10 (probably bad USFM???)
                            marker = 'v~' # 'XXXp~' # Drop \ts\\* -- try a continuation paragraph???
                        else:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USFMBibleBook.load() {self.workName} {self.BBB} {C}:{V} ts\\* {text=}" )
                            if self.doExtraChecking: assert False, "We want to stop here"
                    else: # was just whitespace
                        repeatedProblems.setdefault( f"Removed '\\{marker}' Door43 chunking marker", [] ).append( f'{C}:{V}' )
                        logging.warning( f"Removed '\\{marker}' Door43 chunking marker after {self.BBB} {C}:{V} at beginning of line (with following whitespace)" )
                        continue # so it just gets ignored, effectively deleted
                else: # have \\ts\\* field without text (as it should be)
                    repeatedProblems.setdefault( f"Removed '\\{marker}' Door43 chunking marker", [] ).append( f'{C}:{V}' )
                    logging.warning( f"Removed '\\{marker}' Door43 chunking marker after {self.BBB} {C}:{V} at beginning of line (with no text)" )
                    continue # so it just gets ignored, effectively deleted

            # Keep track of where we are for more helpful error messages
            if marker=='c' and text:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bits", text.split() )
                try: C = text.split()[0]
                except IndexError: # Seems we had a \c field that's just whitespace
                    loadErrors.append( f"{self.BBB} {C}:{V} Found {text!r} invalid chapter field" )
                    logging.critical( f"Found {text!r} invalid chapter field after {self.BBB} {C}:{V}" )
                    self.addPriorityError( 100, C, V, "Found invalid/empty chapter field in file" )
                V = '0'
            elif marker=='v' and text.strip():
                # print( f"{self.workName} {self.BBB} {C}:{V} v {text=}" )
                newV = text.split()[0] # Why does this give an IndexError if text==' '
                if V=='0' and not re.match( r'1(?!\d)', newV ): # Allows for 1a, 1-2, 1–2, etc.
                    loadErrors.append( f"{self.BBB} {C}:{V} Expected v1 after chapter marker not {newV!r}" )
                    logging.error( f"Unexpected {newV!r} verse number immediately after chapter field after {self.BBB} {C}:{V}" )
                V = newV
                if C == '-1': C = '1' # Some single chapter books don't have an explicit chapter 1 marker
            elif C == '-1' and marker not in ('headers','intro'): V = str( int(V) + 1 )
            elif marker=='restore': continue # Ignore these lines completely
            elif text and (vMatch := LEADING_VERSE_NUMBER_RE.match( text )): V = vMatch.group(1) # e.g., \\q1 \\v 2 …

            # Now load the actual Bible book data
            if BibleOrgSysGlobals.isNewlineMarker( marker ): # Also accepts e.g., ili3
                if lastMarker:
                    #  dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Add1")
                    doAddLine( lastMarker, lastText )
                    lastMarker = lastText = None
                if gotUWEncoding:
                    originalMarker, originalText = marker, text
                    marker, text = handleUWEncoding( marker, text, alignmentVariables )
                    # if marker != originalMarker or text != originalText:
                    #     print( f"\n{originalMarker=} {originalText=}")
                    #     print( f"After handleUWEncoding {marker=} {text=}")

            elif usfm_markers_py.is_internal_marker( marker ) \
            or (marker and marker.endswith('*') and usfm_markers_py.is_internal_marker(marker[:-1]) ): # the line begins with an internal marker -- append it to the previous line
                if issueLinePositioningErrors \
                and (not gotUWEncoding or marker!='w') \
                and not (lastMarker=='tr' and TABLE_CELL_MARKER_RE.match( marker )): # Table cells on separate lines after \tr are fine
                    repeatedProblems.setdefault( f"Found '\\{marker}' internal marker at beginning of line", [] ).append( f'{C}:{V}' )
                    if text:
                        logging.warning( f"Found '\\{marker}' internal marker after {self.BBB} {C}:{V} at beginning of line with text: {text!r}" )
                    else: # no text
                        logging.warning( f"Found '\\{marker}' internal marker after {self.BBB} {C}:{V} at beginning of line (with no text)" )
                if gotUWEncoding:
                    #  dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "HERE1", lastMarker, lastText, "now", marker, text)
                    marker, text = handleUWEncoding( marker, text, alignmentVariables )
                    #  dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "HERE2", lastMarker, lastText, "now", marker, text)
                    if marker in BibleOrgSysGlobals.USFMCharacterMarkers and (lastMarker in ('c', 'v', 'XXXp~', 'd', 'q','pi','qm','li', 'qa') or lastMarker in BibleOrgSysGlobals.USFMParagraphMarkers):
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"HereXX with {lastMarker} now {marker}" )
                        if not lastText.endswith(' '): lastText += ' ' # Not always good to add a space, but it's their fault!
                        lastText +=  '\\' + marker + ' ' + text
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                            dPrint( 'Never', DEBUGGING_THIS_MODULE, f"USFMBibleBook.load() {self.BBB} {C} {V} Appended1a {marker}='{text}' to get combined line {lastMarker}='{lastText}'" )
                        marker = text = None # Seems to make no difference
                    elif marker=='v~' and (lastMarker in ('v', 'XXXp~', 'q','pi','qm','li') or lastMarker in BibleOrgSysGlobals.USFMParagraphMarkers):
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"HereYY with {lastMarker} now {marker}='{text}'" )
                        if not lastText.endswith(' '): lastText += ' ' # Not always good to add a space, but it's their fault!
                        lastText += text
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"USFMBibleBook.load()  {self.BBB} {C} {V} Appended1b {marker}='{text}' to get combined line {lastMarker}='{lastText}'" )
                        marker = text = None # Seems to make no difference
                    elif marker == 'w' and lastMarker in ('ts','sp'): # \\ts: A common unfoldingWord USFM encoding error; \\sp in Hindu SNG
                        logging.error( f"USFMBibleBook.load() '{self.workName}' {self.BBB}_{C}:{V} added new paragraph for encoding error after {lastMarker}='{lastText}': {marker}='{text}'" )
                        marker, text = 'p', '\\w {text}'
                    elif marker == 'v~' and lastMarker == 'ts': # A common unfoldingWord USFM encoding error
                        logging.error( f"USFMBibleBook.load() '{self.workName}' {self.BBB}_{C}:{V} added new paragraph for encoding error after {lastMarker}='{lastText}': {marker}='{text}'" )
                        marker = 'p'
                    elif marker=='qs*' and not text.strip() and lastMarker: # selah character ending marker on its own line, e.g., ULT Psa 3:2
                        lastText = f'{lastText.rstrip()}\\qs*' # Otherwise the \\qs field would never be closed
                        marker = text = None
                    elif marker=='qa' and text: # Hebrew letters in Psalm 119
                        pass
                    else:
                        #dPrint( 'Never', debuggingThisFunction, 'USFM Para Markers', BibleOrgSysGlobals.USFMParagraphMarkers )
                        logging.critical( f"Programming error ¬ZALN: USFMBibleBook.load() lost '{self.workName}' {self.BBB}_{C}:{V} text after {lastMarker}='{lastText}': {marker}='{text}'" )
                        if self.doExtraChecking or DEBUGGING_THIS_MODULE: assert False, f"USFMBibleBook.load( {filename} ) for {self.workName}' {self.BBB}_{C}:{V} needs to stop here because of lost ¬ZALN"
                elif marker in ('tc1','tc2','tc3','tc4','tc5'):
                    # and (lastMarker in ('v', 'XXXp~', 'q','pi','qm','li') or lastMarker in BibleOrgSysGlobals.USFMParagraphMarkers):
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                        dPrint( 'Info', DEBUGGING_THIS_MODULE, f"HereTC with {lastMarker}='{lastText}' now {marker}='{text}'" )
                    lastText = f"{lastText}{'' if lastText.endswith(' ') else ' '}\\{marker} {text.strip()}" # Not always good to add a space, but it's their fault! Don't do it for footnotes, though.
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                        dPrint( 'Info', DEBUGGING_THIS_MODULE, f"{self.BBB} {C} {V} AppendedTC {marker}='{text}' to get combined line {lastMarker}='{lastText}'" )
                    marker = text = None # Seems to make no difference
                elif lastMarker is not None:
                    # A physical line break does not end a paragraph or verse.
                    # Keep ordinary character fields such as NLT's line-leading
                    # \\wj, including any subsequent inline verse markers.
                    separator = ' ' if lastText and not lastText.endswith(' ') else ''
                    delimiter = '' if marker.endswith('*') else ' '
                    lastText += f'{separator}\\{marker}{delimiter}{text}'
                    marker = text = None
                else:
                    #dPrint( 'Never', debuggingThisFunction, 'USFM Para Markers', BibleOrgSysGlobals.USFMParagraphMarkers )
                    logging.critical( f"Programming error: USFMBibleBook.load() lost '{self.workName}' {self.BBB}_{C}:{V} text after {lastMarker}='{lastText}': {marker}='{text}'" )
                    if self.doExtraChecking or DEBUGGING_THIS_MODULE: assert False, f"We want to stop here with {marker=} {text=}"
            elif usfm_markers_py.is_note_marker( marker ) \
            or (marker and marker.endswith('*') and usfm_markers_py.is_note_marker(marker[:-1]) ): # the line begins with a note marker -- append it to the previous line
                repeatedProblems.setdefault( f"Found '\\{marker}' note marker at beginning of line", [] ).append( f'{C}:{V}' )
                if text:
                    if BibleOrgSysGlobals.strictCheckingFlag: # Common in uW files, so only log it when strict
                        logging.warning( f"Found '\\{marker}' note marker after {self.BBB} {C}:{V} at beginning of line with text: {text!r}" )
                else: # no text
                    if BibleOrgSysGlobals.strictCheckingFlag: # Common in uW files, so only log it when strict
                        logging.warning( f"Found '\\{marker}' note marker after {self.BBB} {C}:{V} at beginning of line (with no text)" )
                lastText =  f"{lastText}{'' if lastText.endswith(' ') else ' '}\\{marker} {text}" # Not always good to add a space, but it's their fault! Don't do it for footnotes, though.
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                    dPrint( 'Never', DEBUGGING_THIS_MODULE, f"{self.BBB} {C} {V} Appended2 {marker}='{text}' to get combined line {lastMarker}='{lastText}'" )
            else: # the line begins with an unknown marker
                # if lastMarker:
                #     dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Add2", marker)
                #     doAddLine( lastMarker, lastText )
                #     lastMarker = lastText = None
                if marker in ('zaln-s','zaln-e'): # it's a Door43 translation alignment marker (should be self-closed)
                    gotUWEncoding = True
                    marker, text = handleUWEncoding( marker, text, alignmentVariables )
                    if marker is None: # line only opened alignment(s) -- words follow on later lines
                        continue
                    if marker=='v~' and (lastMarker in ('v', 'q','pi','qm','li') or lastMarker in BibleOrgSysGlobals.USFMParagraphMarkers):
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"HereYY with {lastMarker} now {marker}" )
                        if not lastText.endswith(' '): lastText += ' ' # Not always good to add a space, but it's their fault!
                        lastText +=  text
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"{self.BBB} {C} {V} Appended3 {marker}='{text}' to get combined line {lastMarker}='{lastText}'" )
                        marker = text = None # Seems to make no difference
                    elif marker == 'v~' and lastMarker in ('ts','sp','d'): # A common unfoldingWord USFM encoding error
                        logging.error( f"USFMBibleBook.load() '{self.workName}' {self.BBB}_{C}:{V} added new paragraph for encoding error after {lastMarker}='{lastText}': {marker}='{text}'" )
                        marker = 'p'
                    else:
                        # print( 'USFM Para Markers', BibleOrgSysGlobals.USFMParagraphMarkers )
                        logging.critical( f"Programming error ZALN: USFMBibleBook.load() lost '{self.workName}' {self.BBB}_{C}:{V} text {lastMarker}='{lastText}': {marker}='{text}'" )
                        if self.doExtraChecking: assert False, f"We want to stop here with {marker=}"
                elif marker and marker[0] == 'z': # it's a custom marker
                    if text:
                        loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{marker}' unknown custom marker at beginning of line with text: {text!r}" )
                        logging.warning( f"Found '\\{marker}' unknown custom marker after {self.BBB} {C}:{V} at beginning of line with text: {text!r}" )
                    else: # no text
                        loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{marker}' unknown custom marker at beginning of line (with no text)" )
                        logging.warning( f"Found '\\{marker}' unknown custom marker after {self.BBB} {C}:{V} at beginning of line (with no text)" )
                    self.addPriorityError( 80, C, V, f"Found \\{marker} unknown custom marker on new line in file" )
                    if not BibleOrgSysGlobals.missionCriticalFlag: # Keep the custom marker line unchanged (rather than losing it)
                        if lastMarker: doAddLine( lastMarker, lastText )
                        lastMarker, lastText = marker, text
                        continue
                else: # it's an unknown marker
                    if text:
                        loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{marker}' unknown marker at beginning of line with text: {text!r}" )
                        logging.error( f"Found '\\{marker}' unknown marker after {self.BBB} {C}:{V} at beginning of line with text: {text!r}" )
                    else: # no text
                        loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{marker}' unknown marker at beginning of line (with no text)" )
                        logging.error( f"Found '\\{marker}' unknown marker after {self.BBB} {C}:{V} at beginning of line (with no text)" )
                    self.addPriorityError( 100, C, V, f"Found \\{marker} unknown marker on new line in file" )
                    if not BibleOrgSysGlobals.missionCriticalFlag: # Keep the unknown marker line unchanged (unless it's clearly an error)
                        BibleOrgSysGlobals.checkUnknownNewlineMarker( marker, f"{self.workName} {self.BBB} {C}:{V}" )
                        if lastMarker: doAddLine( lastMarker, lastText )
                        lastMarker, lastText = marker, text
                        continue
                    # In mission-critical mode, we try to fix it (which changes the data) or else drop it
                    for tryMarker in sortedNLMarkers: # Try to do something intelligent here -- it might be just a missing space
                        if marker and marker.startswith( tryMarker ): # Let's try changing it
                            if lastMarker:
                                #  dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Add3")
                                doAddLine( lastMarker, lastText )
                                lastMarker = lastText = None
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"TM={tryMarker} LM={lastMarker!r} LT={lastText!r} M={marker!r} T={text!r}")
                            # Move the extra appendage to the marker into the actual text
                            marker, text = tryMarker, f"{marker[len(tryMarker):]} {text}"
                            if text:
                                loadErrors.append( f"{self.BBB} {C}:{V} Changed '\\{marker}' unknown marker to {text!r} at beginning of line: {tryMarker}" )
                                logging.warning( f"Changed '\\{marker}' unknown marker to {text!r} after {tryMarker} {self.BBB}:{C} at beginning of line: {V}" )
                            else:
                                loadErrors.append( f"{self.BBB} {C}:{V} Changed '\\{marker}' unknown marker to {tryMarker!r} at beginning of otherwise empty line" )
                                logging.warning( f"Changed '\\{marker}' unknown marker to {V!r} after {tryMarker} {self.BBB}:{C} at beginning of otherwise empty line" )
                            break
                    else: # No newline marker matched the start of this unknown marker (so we drop this line)
                        loadErrors.append( f"{self.BBB} {C}:{V} Found Bad USFM line with {marker=} {text=}" )
                        logging.critical( f"Bad '{self.workName}' USFM line at {self.BBB} {C}:{V} with {marker=} {text=}" )
                        self.addPriorityError( 100, C, V, f"Found bad USFM line in file with {marker=} {text=}" )
            if (text and '.Καὶ' in text) or (lastText and '.Καὶ' in lastText): assert False, "We want to stop here"
            if marker and not lastMarker:
                lastMarker, lastText = marker, text

        for problem,references in repeatedProblems.items():
            loadErrors.append( f"{self.BBB} {references[0]} {problem}" if len(references)==1 else \
                    f"{self.BBB} {problem} {len(references):,} times: {', '.join( references[:MAX_REFERENCES_SHOWN] )}{', …' if len(references)>MAX_REFERENCES_SHOWN else ''}" )

        if not originalBook.lines: # There were no lines!!!
            assert not lastMarker and not lastText
            loadErrors.append( f"{self.BBB} This USFM file was totally empty: {self.sourceFilename}" )
            logging.error( f"USFM file for {self.BBB} was totally empty: {self.sourceFilename}" )
            marker, text = 'rem', 'This (USFM) file was completely empty' # Save something since we had a file at least

        if lastMarker: doAddLine( lastMarker, lastText ) # Process the final line
        # if marker: print("2", marker, text);doAddLine( marker, text ) # Process the final line

        if gotUWEncoding or alignmentVariables['saved']:
            assert alignmentVariables['level'] == 0 # no left-overs
            assert not alignmentVariables['text'] # no left-overs
            assert not alignmentVariables['words'] # no left-overs
            if alignmentVariables['saved']:
                self.uWalignments = alignmentVariables['saved']
                self.containerBibleObject.uWencoded = True
                if DEBUGGING_THIS_MODULE:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n\nGot {len(self.uWalignments):,} alignments for '{self.workName}' {self.BBB}" )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Alignments max level was {alignmentVariables['maxLevel']}" )
                    #for j, (C,V,text,words) in enumerate( self.uWalignments, start=1 ):
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{j} {self.BBB}_{C}:{V} '{text}'\n    = {words}" )
                        #if j > 8: break
            #if self.BBB == 'GEN': assert False, "We want to stop here"
        if loadErrors: self.checkResultsDictionary['Load Errors'] = loadErrors
        #if debugging: dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self._rawLines ); assert False, "We want to stop here"
    # end of USFMBibleBook.load
# end of class USFMBibleBook



def briefDemo() -> None:
    """
    Demonstrate reading and processing some USFM Bible databases.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    def demoFile( name, filename, folder, BBB:BookCode, encoding ) -> None:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {BBB} from {filename}{f' from {folder}' if BibleOrgSysGlobals.verbosityLevel > 2 else ''}…" )
        UBB = USFMBibleBook( name, BBB )
        UBB.load( filename, folder, encoding )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  ID is {UBB.getField( 'id' )!r}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Header is {UBB.getField( 'h' )!r}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Main titles are {UBB.getField( 'mt1' )!r} and {UBB.getField( 'mt2' )!r}" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBB )
        UBB.validateMarkers()
        UBBVersification = UBB.getVersification()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, UBBVersification )
        UBBAddedUnits = UBB.getAddedUnits()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, UBBAddedUnits )
        discoveryDict = UBB._discover()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "discoveryDict", discoveryDict )
        UBB.checkBook()
        UBErrors = UBB.getCheckResults()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, UBErrors )
    # end of demoFile


    from BibleOrgSys.InputOutput import USFMFilenames

    if 1: # Test individual files -- choose one of these or add your own
        name, encoding, testFolder, filename, BBB = "USFM3Test", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/'), '81-COLeng-amp.usfm', 'COL' # You can put your test file here
        #name, encoding, testFolder, filename, BBB = "WEB", 'utf-8', Path( '/srv/Bibles/English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/'), "06-JOS.usfm", "JOS" # You can put your test file here
        #name, encoding, testFolder, filename, BBB = "WEB", 'utf-8', Path( '/srv/Bibles/English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/'), "44-SIR.usfm", "SIR" # You can put your test file here
        #name, encoding, testFolder, filename, BBB = "Matigsalug", 'utf-8', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT102SA.SCP", "SA2" # You can put your test file here
        #name, encoding, testFolder, filename, BBB = "Matigsalug", 'utf-8', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT15EZR.SCP", "EZR" # You can put your test file here
        #name, encoding, testFolder, filename, BBB = "Matigsalug", 'utf-8', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT41MAT.SCP", "MAT" # You can put your test file here
        #name, encoding, testFolder, filename, BBB = "Matigsalug", 'utf-8', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT67REV.SCP", "REV" # You can put your test file here
        if os.access( testFolder, os.R_OK ):
            demoFile( name, filename, testFolder, BBB, encoding )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' doesn't exist on this computer." )

    if 0: # Test a whole folder full of files
        name, encoding, testFolder = "Matigsalug", 'utf-8', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/' ) # You can put your test folder here
        #name, encoding, testFolder = "WEB", 'utf-8', Path( '/srv/Bibles/English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/' ) # You can put your test folder here
        if os.access( testFolder, os.R_OK ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Scanning {name} from {testFolder}…" )
            fileList = USFMFilenames.USFMFilenames( testFolder ).getMaximumPossibleFilenameTuples()
            for BBB,filename in fileList:
                demoFile( name, filename, testFolder, BBB, encoding )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' doesn't exist on this computer." )

    if 0: # Test with translationCore test files
        testFolder = Path( '/mnt/SSDs/Programming/ExternalPrograms/usfm-js/__tests__/resources/' )
        for filename in os.listdir( testFolder ):
            if filename.endswith( '.usfm' ):
                if BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nLoading translationCore test file: {filename}…" )
                #filepath = os.path.join( testFolder, filename )
                UBB = USFMBibleBook( 'test', 'TST' )
                UBB.load( filename, testFolder )
# end of USFMBibleBook.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    def demoFile( name, filename, folder, BBB:BookCode, encoding ) -> None:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {BBB} from {filename}{f' from {folder}' if BibleOrgSysGlobals.verbosityLevel > 2 else ''}…" )
        UBB = USFMBibleBook( name, BBB )
        UBB.load( filename, folder, encoding )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  ID is {UBB.getField( 'id' )!r}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Header is {UBB.getField( 'h' )!r}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Main titles are {UBB.getField( 'mt1' )!r} and {UBB.getField( 'mt2' )!r}" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UBB )
        UBB.validateMarkers()
        UBBVersification = UBB.getVersification()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, UBBVersification )
        UBBAddedUnits = UBB.getAddedUnits()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, UBBAddedUnits )
        discoveryDict = UBB._discover()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "discoveryDict", discoveryDict )
        UBB.checkBook()
        UBErrors = UBB.getCheckResults()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, UBErrors )
    # end of demoFile


    from BibleOrgSys.InputOutput import USFMFilenames

    if 1: # Test individual files -- choose one of these or add your own
        name, encoding, testFolder, filename, BBB = "USFM3Test", 'utf-8', BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM3AllMarkersProject/'), '81-COLeng-amp.usfm', 'COL' # You can put your test file here
        name, encoding, testFolder, filename, BBB = "WEB", 'utf-8', Path( '/srv/Bibles/English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/'), "06-JOS.usfm", "JOS" # You can put your test file here
        #name, encoding, testFolder, filename, BBB = "WEB", 'utf-8', Path( '/srv/Bibles/English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/'), "44-SIR.usfm", "SIR" # You can put your test file here
        name, encoding, testFolder, filename, BBB = "Matigsalug", 'utf-8', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT102SA.SCP", "SA2" # You can put your test file here
        #name, encoding, testFolder, filename, BBB = "Matigsalug", 'utf-8', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT15EZR.SCP", "EZR" # You can put your test file here
        #name, encoding, testFolder, filename, BBB = "Matigsalug", 'utf-8', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT41MAT.SCP", "MAT" # You can put your test file here
        #name, encoding, testFolder, filename, BBB = "Matigsalug", 'utf-8', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT67REV.SCP", "REV" # You can put your test file here
        if os.access( testFolder, os.R_OK ):
            demoFile( name, filename, testFolder, BBB, encoding )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' doesn't exist on this computer." )

    if 0: # Test a whole folder full of files
        name, encoding, testFolder = "Matigsalug", 'utf-8', Path( '/mnt/HDs/Matigsalug/Bible/MBTV/' ) # You can put your test folder here
        #name, encoding, testFolder = "WEB", 'utf-8', Path( '/srv/Bibles/English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/' ) # You can put your test folder here
        if os.access( testFolder, os.R_OK ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Scanning {name} from {testFolder}…" )
            fileList = USFMFilenames.USFMFilenames( testFolder ).getMaximumPossibleFilenameTuples()
            for BBB,filename in fileList:
                demoFile( name, filename, testFolder, BBB, encoding )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' doesn't exist on this computer." )

    if 0: # Test with translationCore test files
        testFolder = Path( '/mnt/SSDs/Programming/ExternalPrograms/usfm-js/__tests__/resources/' )
        for filename in os.listdir( testFolder ):
            if filename.endswith( '.usfm' ):
                if BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nLoading translationCore test file: {filename}…" )
                #filepath = os.path.join( testFolder, filename )
                UBB = USFMBibleBook( 'test', 'TST' )
                UBB.load( filename, testFolder )
# end of USFMBibleBook.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of USFMBibleBook.py
