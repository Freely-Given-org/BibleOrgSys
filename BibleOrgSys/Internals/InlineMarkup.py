#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# InlineMarkup.py
#
# Module for handling USFM milestones and attributes inside lines of Bible text
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Functions for handling USFM3 milestones, e.g., \\qt-s |who="Pilate"\\* or \\vid|MRK 4:26\\*,
    attributes, e.g., the |lang="ro" in \\wl word|lang="ro"\\wl*,
    and custom markers, e.g., \\z1 or \\zuntr DOM\\zuntr* (where just the markers are removed, not the text inside them),
    inside lines of Bible text.

These are kept in the full and adjusted texts of InternalBibleEntry (so that they can be exported again),
    but they're not part of the text that people read, so most exports need to remove them
    with removeMilestonesAndAttributes( text, extras ) -> (text, extras), which is in the Rust code (inline_markup.rs).
(They're not in the clean text.)
"""
import re
import unicodedata

from bible_organisational_system import parseStrongsNumbers
from bible_organisational_system import removeMilestonesAndAttributes # Also used from here by other modules

from BibleOrgSys import BibleOrgSysGlobals
import bos_books_codes_py
import usfm_markers_py


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "InlineMarkup"
PROGRAM_NAME = "USFM inline markup functions"
PROGRAM_VERSION = '0.18'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'


# Any self-closed milestone, including unfoldingWord \\ts\\* and custom \\z…\\* ones. The groups are the marker and any attributes.
USFM_MILESTONE_RE = re.compile( r'\\([a-z][a-z0-9-]*)\s*(?:\|([^\\]*))?\\\*' )

STRONGS_ATTRIBUTE_RE = re.compile( r'(?<![\w-])strong="([^"]*)"' ) # But not x-strong

def getStrongsLanguage( BBB:str ) -> str:
    """
    Returns 'H' for Old Testament books, 'G' for the New Testament, or else an empty string,
        for Strong's numbers that don't say if they're Hebrew or Greek, e.g., strong="c/1254 a" in OSHB texts.
    """
    return 'H' if bos_books_codes_py.is_old_testament_nr( BBB ) else 'G' if bos_books_codes_py.is_new_testament_nr( BBB ) else ''
# end of getStrongsLanguage


def getStrongsNumbers( attributes:str, defaultLanguage:str='' ) -> list[tuple[str,int]]:
    """
    Get the Strong's numbers from the attributes of a word, e.g., lemma="grace" strong="H1234"

    There might be more than one, e.g., strong="G3756,G3361"

    Letter suffixes are dropped, e.g., H1254a
        as are the letters for Hebrew prefixes in unfoldingWord texts, e.g., c:b:H3605

    unfoldingWord Greek numbers always have five digits, but the last one is an extension, e.g., G09760 is G976.
        If it's not zero, e.g., G41775, then it's a word that doesn't have a real Strong's number.

    The default language (see getStrongsLanguage) is for numbers that don't have a letter in front.

    Returns a list of 2-tuples with the prefix (H, G, or A, or the default language if there wasn't one) and the number.

    (Use InternalBibleBook.getWords() if you also need the letter suffixes, etc.)
    """
    if not (match := STRONGS_ATTRIBUTE_RE.search( attributes )): return []
    return [(strongsNumber.language, strongsNumber.number) for strongsNumber in parseStrongsNumbers( match.group(1), defaultLanguage )]
# end of getStrongsNumbers


# The name of the attribute if only a value is given, e.g., \\vid|MRK 4:26\\*
DEFAULT_ATTRIBUTE_NAMES = {
    'w':'lemma', 'rb':'gloss', 'k':'key', 'tl':'lang', 'wl':'lang', 'jmp':'link-href', 'xt':'link-href', 'ref':'loc',
    'vid':'ref', 'ts-s':'sid', 'ts-e':'eid', 't-s':'sid', 't-e':'eid',
    **{ f'qt{n}-s':'who' for n in ('','1','2','3','4','5') }, **{ f'qt{n}-e':'eid' for n in ('','1','2','3','4','5') },
    }


def parseAttributes( marker:str, attributeString:str|None ) -> list[tuple[str,str]]:
    """
    Convert a USFM attribute string, e.g., h="Mark" ref="MRK 4:26" or just MRK 4:26 (for the default attribute),
        into a list of (name,value) pairs.

    Also works if the quote marks have already been escaped (for XML).
    """
    attributeString = ( attributeString or '' ).strip()
    if not attributeString: return []
    attributes = re.findall( r'([A-Za-z][\w:-]*)\s*=\s*(?:"|&quot;)(.*?)(?:"|&quot;)', attributeString )
    if not attributes and marker in DEFAULT_ATTRIBUTE_NAMES: attributes = [(DEFAULT_ATTRIBUTE_NAMES[marker],attributeString)]
    return attributes
# end of parseAttributes


# USFM optional line break, but not the // in a URL, or without any spaces, e.g., drought//sword (alternative words in the OET-LV)
USFM_OPTIONAL_LINE_BREAK_RE = re.compile( r'(?:^|\s+)//\s*|(?<!:)//(?:\s+|$)' )

USFM_ATTRIBUTES_OR_LINE_BREAK_RE = re.compile( rf'\|[^\\]*(?=\\)|<[^<>]*>|{USFM_OPTIONAL_LINE_BREAK_RE.pattern}' )

def replaceOptionalLineBreaks( text:str, replacement:str ) -> str:
    """
    Replace the // of any USFM optional line breaks (but not any spaces around them) with the replacement, e.g., <optbreak/>
        but not in any attributes, e.g., \\w word|x-gloss="to // from"\\w* (or if that's already been converted to an XML element)
    """
    if '//' not in text: return text
    return USFM_ATTRIBUTES_OR_LINE_BREAK_RE.sub( lambda match: match.group() if match.group()[0] in '|<' else match.group().replace( '//', replacement ), text )
# end of InlineMarkup.replaceOptionalLineBreaks

MULTIPLE_SPACES_RE = re.compile( r' {2,}' ) # e.g., left where a note between two spaces was removed

def removeOptionalLineBreaks( text:str ) -> str:
    """
    Replace any USFM optional line breaks, e.g., Yosefu, //wanawe, with a single space (for exports that can't use them).
    """
    return USFM_OPTIONAL_LINE_BREAK_RE.sub( ' ', text ).strip() if '//' in text else text
# end of InlineMarkup.removeOptionalLineBreaks


USFM_TABLE_CELL_RE = re.compile( r'\s*\\t[hc][rc]?\d*(?:-\d+)?(?![a-z\d*-])\s*' ) # e.g., \\th1, \\tcr2, \\tc1-2 (spans two columns), including any spaces around it

STUDY_NOTE_MARKER_RE = re.compile( r'\\e(fe|f|x)(?= |\*)' )
NOTE_CATEGORY_RE = re.compile( r'\\\+?cat [^\\]*\\\+?cat\*' )

REFERENCE_FIELD_RE = re.compile( r'\\(\+?)ref ([^\\|]*)(?:\|[^\\]*)?\\\1ref\*' )

def simplifyStudyNotes( fullText:str ) -> str:
    """
    Convert any extended study notes, e.g., \\ef - \\cat People\\cat*\\fr 1.1 \\ft Text\\ef*
        into ordinary footnotes, endnotes, and cross-references (without the category)
        and just keep the text of any references, e.g., \\ref 6:8|MIC 6:8\\ref* becomes 6:8,
        for exports that can't use them.

    Can also be used for just the contents of a note.
    """
    if 'ref ' in fullText: fullText = REFERENCE_FIELD_RE.sub( r'\2', fullText )
    if '\\e' in fullText:
        fullText = STUDY_NOTE_MARKER_RE.sub( lambda match: '\\fe' if match.group(1)=='fe' else f'\\{match.group(1)}', fullText )
    return NOTE_CATEGORY_RE.sub( '', fullText ) if '\\cat ' in fullText or '\\+cat ' in fullText else fullText
# end of InlineMarkup.simplifyStudyNotes


NOTE_ORIGIN_RE = re.compile( r'\\(?:fr|xo) ' )
NOTE_SUB_LABEL_RE = re.compile( r'(?<![^\W\d_])([^\W\d_])[:.]?$' ) # A single letter at the end, e.g., 49:31: a

def getNoteSubLabel( noteText:str, originText:str, isFirst:bool ) -> str:
    """
    Some notes have more than one origin,
        e.g., \\x + \\xo 49:31: a \\xt Gen 25:9-10; \\xo b \\xt Gen 35:29.\\x*

    For exports that don't show the origin of a note (because the note's already at the right place),
        returns what still needs to be shown (with a trailing space) for this origin, e.g., 'a ' and then 'b ',
        or an empty string for a normal note.
    """
    if len( NOTE_ORIGIN_RE.findall( noteText ) ) < 2: return ''
    label = originText.strip()
    if isFirst:
        match = NOTE_SUB_LABEL_RE.search( label )
        label = match.group(1) if match else '' # We don't need the verse reference itself
    return f'{label} ' if label else ''
# end of InlineMarkup.getNoteSubLabel


def replaceTableCellMarkers( text:str, extras=None, separator:str=' ', startsRow:bool=True ) -> tuple[str,list[tuple[int,...]]]:
    """
    Replace the cell markers in a table row, e.g., \\tc1 Parosh \\tcr2 2,172 with the given separator,
        for exports that can't make proper tables.
    If startsRow is set, then there's no separator before the first cell.

    Note that if a verse starts inside a table row, the text of the rest of the row is in the following v~ line
        (so use startsRow=False for that).

    Returns the new text, and a list of the extras as (type, index, text, cleanText) tuples with their indexes adjusted.
    """
    pieces:list[str] = []
    changes:list[tuple[int,int,int]] = [] # Start and end of each marker in the old text, and the start of its separator in the new text
    lastIndex = newLength = 0
    for match in USFM_TABLE_CELL_RE.finditer( text ):
        pieces.append( text[lastIndex:match.start()] )
        newLength += len( pieces[-1] )
        changes.append( (match.start(), match.end(), newLength) )
        pieces.append( '' if startsRow and match.start()==0 else separator )
        newLength += len( pieces[-1] )
        lastIndex = match.end()
    pieces.append( text[lastIndex:] )

    newExtras = []
    for extraType, extraIndex, extraText, cleanExtraText in extras or ():
        newIndex = extraIndex
        for changeNumber, (start, end, newStart) in enumerate( changes ):
            if extraIndex < start: break
            if extraIndex < end: newIndex = newStart # The note belongs to the end of the previous cell
            else: newIndex = newStart + len( pieces[2*changeNumber+1] ) + extraIndex - end
        newExtras.append( (extraType, newIndex, extraText, cleanExtraText) )
    return ''.join( pieces ), newExtras
# end of InlineMarkup.replaceTableCellMarkers


USFM_MARKER_TOKEN_RE = re.compile( r'\\(\+?)([a-z][a-z0-9]*)(\*| |$)' )
BARE_AMPERSAND_RE = re.compile( r'&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)' )

def convertUSFMCharacterMarkersToXML( text:str ) -> tuple[str,list[str]]:
    """
    Converts USFM character markers (including nested ones, e.g., \\bd Shim’on \\+add (Simeon)\\+add* and Levi\\bd*)
        to USX/USFX XML, e.g., <char style="bd">Shim’on <char style="add">(Simeon)</char> and Levi</char>.

    A non-nested opening marker (except for custom \\z… markers that get closed) closes any open character styles (as in USFM),
        and any that aren't closed by their own closing markers get closed="false".
    Other markers (e.g., \\ft in a footnote) are left as they are,
        but they close any open character styles, so that the XML elements always nest properly.

    Any bare ampersands (e.g., in "H&G") are also escaped for XML.

    Returns the converted text and a list of any problems (for the caller to log with its location).
    """
    if '&' in text: text = BARE_AMPERSAND_RE.sub( '&amp;', text )
    if '\\' not in text: return text, []
    pieces:list[str] = []
    openStack:list[tuple[str,int]] = [] # The marker name and the index in pieces for its opening tag
    problems:list[str] = []

    def closeTop( explicit:bool ) -> None:
        name, ix = openStack.pop()
        pieces[ix] = f'<char style="{name}"{"" if explicit else " closed="+chr(34)+"false"+chr(34)}>'
        pieces.append( '</char>' )
    def closeAll() -> None:
        while openStack: closeTop( explicit=False )

    lastIndex = 0
    for match in USFM_MARKER_TOKEN_RE.finditer( text ):
        plus, name, ending = match.groups()
        pieces.append( text[lastIndex:match.start()] )
        lastIndex = match.end()
        if name not in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers and not name.startswith('z'): # e.g., \ft in a footnote
            closeAll()
            pieces.append( match.group(0) ) # Leave it for the caller
        elif ending == '*': # A closing marker
            for stackIndex in range( len(openStack)-1, -1, -1 ):
                if openStack[stackIndex][0] == name: break
            else:
                problems.append( f"Ignored unmatched \\{plus}{name}* closing marker" )
                continue
            while len(openStack) > stackIndex+1: closeTop( explicit=False )
            closeTop( explicit=True )
        else: # An opening marker
            isCustomField = name.startswith( 'z' ) and f'\\{name}*' in text[match.end():] # e.g., \\add \\z1hilite horses\\z1hilite*\\add*
            if not plus and not isCustomField: closeAll() # A non-nested marker closes any open ones
            openStack.append( (name, len(pieces)) )
            pieces.append( '' ) # Filled in when it's closed
    pieces.append( text[lastIndex:] )
    closeAll()
    return ''.join( pieces ), problems
# end of InlineMarkup.convertUSFMCharacterMarkersToXML


VERSE_CHARACTER_MARKER_RE = re.compile( r'\\\+?[a-z][a-z0-9-]*(?:\*| ?)' )
CHAR_ELEMENT_RE = re.compile( r'<char style="([^"]+)"(?: closed="false")?>|</char>' )

def replaceCharacterMarkers( text:str, formats:dict[str,tuple[tuple[str,str],...]] ) -> str:
    """
    Replace the USFM character markers in the text with some other formatting,
        given a dictionary with one or more (opening,closing) codes for each marker, e.g., { 'bdit':(('<b>','</b>'),('<i>','</i>')) }.
    Any other markers are removed (but not the text inside them).

    The new formatting is always closed and nested properly, and isn't repeated inside itself (e.g., for \\add inside \\it).
    Milestones and attributes should have already been removed, e.g., by cleanVerseText.
    """
    if '\\' not in text: return text
    hadEscapedAmpersand = '&amp;' in text
    text, _problems = convertUSFMCharacterMarkersToXML( text ) # Any problems have already been logged when the Bible was loaded

    openCodes:list[list[tuple[str,str]]] = []
    def replaceElement( match ) -> str:
        marker = match.group( 1 )
        if marker is None: return ''.join( closer for _opener,closer in reversed( openCodes.pop() ) )
        alreadyOpen = [codes for codesList in openCodes for codes in codesList]
        openCodes.append( [codes for codes in formats.get( marker, () ) if codes not in alreadyOpen] )
        return ''.join( opener for opener,_closer in openCodes[-1] )
    text = VERSE_CHARACTER_MARKER_RE.sub( '', CHAR_ELEMENT_RE.sub( replaceElement, text ) )
    return text if hadEscapedAmpersand else text.replace( '&amp;', '&' )
# end of InlineMarkup.replaceCharacterMarkers

VERSE_ATTRIBUTES_RE = re.compile( r'\|[^\\|]*(?=\\\+?w[gha]?\*)' )

USFM2_FIGURE_ATTRIBUTE_NAMES = ('alt','src','size','loc','copy',None,'ref') # \\fig DESC|FILE|SIZE|LOC|COPY|CAP|REF\\fig*

def getFigureFields( figureText:str ) -> list[str]:
    """
    Get the seven USFM2 figure fields (DESC,FILE,SIZE,LOC,COPY,CAP,REF) from the text of either a USFM2 or USFM3 figure,
        e.g., Caption|src="a.jpg" size="col" ref="1:9" gives ['','a.jpg','col','','','Caption','1:9'].
    """
    fields = figureText.split( '|' )
    if '="' not in figureText: return ( fields + ['']*7 )[:7] # It's already USFM2
    values = dict( re.findall( r'([a-z]+)="([^"]*)"', figureText ) )
    return [fields[0] if name is None else values.get( name, '' ) for name in USFM2_FIGURE_ATTRIBUTE_NAMES]
# end of InlineMarkup.getFigureFields


ALTERNATE_NUMBER_RE = re.compile( r'\\(\+?)(va|ca) ([^\\]*?)\s*\\\1\2\*' )

def cleanVerseText( adjText:str ) -> str:
    """
    Remove milestones and word attributes while leaving character markers intact.

    Alternate chapter and verse numbers are put into parentheses, e.g., \\va 2\\va* becomes (2),
        so that they can be distinguished from the text.
    """
    adjText, _ = removeMilestonesAndAttributes( adjText )
    if '\\' in adjText: adjText = ALTERNATE_NUMBER_RE.sub( r'(\3)', adjText )
    return VERSE_ATTRIBUTES_RE.sub( '', adjText )
# end of InlineMarkup.cleanVerseText


# Footnote content markers (USFM 3) that the USX and USFX writers turn into <char style="...">
FOOTNOTE_CONTENT_MARKERS = ('ft','fq','fqa','fk','fl','fw','fp','fv','fdc','fm','xt') # \xt in a footnote runs until the next marker, like \ft
FOOTNOTE_CONTENT_MARKER_OPENERS = tuple( f'{marker} ' for marker in FOOTNOTE_CONTENT_MARKERS )
FOOTNOTE_CONTENT_MARKER_CLOSERS = tuple( f'{marker}*' for marker in FOOTNOTE_CONTENT_MARKERS )


def isMostlyRightToLeft( internalBibleBookData ) -> bool:
    """
    Returns True if most of the letters in the (first part of the) verse text are right-to-left ones (e.g., Hebrew or Arabic)
    """
    numRTL = numLTR = 0
    for entry in internalBibleBookData:
        if entry.getMarker() not in ('v~','p~'): continue
        for char in entry.getCleanText():
            direction = unicodedata.bidirectional( char )
            if direction in ('R','AL'): numRTL += 1
            elif direction == 'L': numLTR += 1
        if numRTL + numLTR > 5_000: break # That's enough to decide
    return numRTL > numLTR
# end of InlineMarkup.isMostlyRightToLeft


def getSourceMarker( entry ) -> str:
    """
    Returns the marker to write in a USFM (or similar) export, i.e., the one that was in the source, including:
        1/ an unnumbered marker (e.g., s) which was processed as the standard marker (e.g., s1)
        2/ a numbered level above what USFM3 allows (e.g., ili3) which was processed as the highest valid level (e.g., ili2)
            (but not if it was loaded in mission critical mode).
    """
    marker, originalMarker = entry.getMarker(), entry.getOriginalMarker()
    if marker == 'cl¤': return 'cl' # The BOS marker for a chapter label that's before chapter one (so applies to the whole book)
    if originalMarker != marker \
    and marker in ( usfm_markers_py.to_standard_marker( originalMarker ), BibleOrgSysGlobals.getValidNewlineMarkerLevel( originalMarker ) ):
        return originalMarker
    return marker
# end of InlineMarkup.getSourceMarker


def advancePrechapterV( V:str ) -> str:
    """
    Pre-chapter markers (like \\rem, \\ip or \\iex) step V on, as a line counter in the introduction.

    But markers like \\iex or \\rem can also follow a verse range (e.g., \\v 38-39)
        and that V isn't a number, so it's left as it is.
    """
    return str( int(V) + 1 ) if V.isdigit() or V=='-1' else V # V starts at -1 (which isdigit() doesn't accept)
# end of InlineMarkup.advancePrechapterV
