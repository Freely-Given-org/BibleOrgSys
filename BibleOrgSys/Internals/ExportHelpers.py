# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Helpers for export formats that are more limited than our internal Bibles:

    getBibleWithHebrewCanonBooks() is for formats that only have places for the usual books,
        so a Bible with only the Greek versions of Daniel and/or Esther (e.g., Brenton's Septuagint)
        can put them where Daniel and Esther would usually go.

    getBibleWithoutTableLinks() is for every format except ESFM (and our own ones), so they don't have word numbers
        and other codes in them that only make sense with a word table.

    getBibleForReading() is for formats that are made for reading, so also without the slashes that
        the Open Scriptures Hebrew Bible has between the parts of its words, e.g., בְּ/רֵאשִׁ֖ית,
        and with list headers and footers as normal paragraphs (because most formats don't have anything special for them).

    removeDirectionMarks() is for interpreting references in right-to-left languages, because they often have invisible marks in them
        (but the loader has already removed them from our verse numbers).

    joinLetteredVerses() is for formats that only allow plain numbers for verses,
        so verses like 50a and 50b (after verse 50) can be included at the end of verse 50.

    getVerseEndIndexes() and splitOffPreviousVerse() are for verses that continue after a section heading
        (e.g., Song of Songs 1:4), or in a table or a list header or footer (e.g., KCV Ezra 1:9),
        because our internal ¬v end marker comes before those.

    getAlignedTexts() and getAlignmentMilestones() are for formats that can store unfoldingWord alignments.

CHANGELOG:
    2027-01-02 Made getVerseEndIndexes() and splitOffPreviousVerse() include any table rows, and list headers and footers, at the end of a verse
    2027-01-01 Made getBibleForReading() change list headers and footers to normal paragraphs, and embedded list items to normal ones, so that every format keeps their text
    2026-12-31 Added removeDirectionMarks()
    2026-12-31 Added getBibleForReading()
    2026-12-26 First version
"""
from __future__ import annotations
from bisect import bisect_left
import copy
import logging
import re
from collections.abc import Iterable, Iterator, Sequence

from bible_organisational_system import InternalBibleEntry, InternalBibleEntryList, InternalBibleExtra, InternalBibleExtraList, getEntriesWithoutTableLinks



LAST_MODIFIED_DATE = '2027-01-02' # by Claude for RJH
SHORT_PROGRAM_NAME = "ExportHelpers"
PROGRAM_NAME = "BOS export helpers"
PROGRAM_VERSION = '0.07'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


TABLE_CELL_START_RE = re.compile( r'\\(t[hc])[rc]?\d*(?:-\d+)?(?![a-z\d*-])' ) # e.g., \\th1, \\tcr2, \\tc1-2

GREEK_BOOK_SUBSTITUTIONS = { 'DNG':'DAN', 'ESG':'EST' } # The Greek book, and the usual book whose place it can take


def getBibleWithHebrewCanonBooks( BibleObject, exporterName:str, greekBooks:Iterable[str]=tuple(GREEK_BOOK_SUBSTITUTIONS) ):
    """
    If the Bible has Greek Daniel but no (Hebrew) Daniel, and/or Greek Esther but no Esther,
        returns a shallow copy of the Bible with them as DAN and EST (but with their own names).
    Otherwise just returns the given Bible.

    The given Bible is never changed.
    """
    substitutions = { greekBBB:GREEK_BOOK_SUBSTITUTIONS[greekBBB] for greekBBB in greekBooks
                        if greekBBB in BibleObject.books and GREEK_BOOK_SUBSTITUTIONS[greekBBB] not in BibleObject.books }
    if not substitutions: return BibleObject

    newBible = copy.copy( BibleObject )
    newBible.books = {}
    for BBB,bookObject in BibleObject.books.items():
        if BBB in substitutions:
            bookObject = copy.copy( bookObject )
            BBB = bookObject.BBB = substitutions[BBB]
        newBible.books[BBB] = bookObject
    logging.info( f"{exporterName}: Using {' and '.join( f'{greekBBB} as {BBB}' for greekBBB,BBB in substitutions.items() )} because this format has no other place for them" )
    return newBible
# end of ExportHelpers.getBibleWithHebrewCanonBooks


def getBibleWithoutTableLinks( BibleObject ):
    """
    If any of the books are ESFM, returns a shallow copy of the Bible without the ESFM codes in those books, i.e.,
        the word numbers (e.g., ¦123), the characters that show the kinds of added words and parallel lines (e.g., \\add ≈),
        and the ESFM control lines (e.g., \\rem WORDTABLE).
    Similarly for Paratext's Enhanced Resources, but without the links to their word tables, dictionaries, etc. (e.g., x-target-links).
    Otherwise just returns the given Bible.

    The given Bible is never changed.
    """
    newBooks = {}
    for BBB,bookObject in BibleObject.books.items():
        if not bookObject._processedFlag: bookObject.processLines()
        if (newEntries := getEntriesWithoutTableLinks( bookObject._processedLines )) is None: continue
        newBook = newBooks[BBB] = copy.copy( bookObject )
        newBook._processedLines, newBook._annotations = newEntries, None
        newBook._indexedSectionsFlag = False
        if bookObject._indexedCVFlag: # The index has its own reference to the entries
            newBook._indexedCVFlag = False
            newBook.makeBookCVIndex()
    if not newBooks: return BibleObject

    newBible = copy.copy( BibleObject )
    newBible.books = { BBB:newBooks.get( BBB, bookObject ) for BBB,bookObject in BibleObject.books.items() }
    return newBible
# end of ExportHelpers.getBibleWithoutTableLinks


HEBREW_WORD_PART_DIVIDER_RE = re.compile( '(?<=[\u0590-\u05ff\u034f\u200d])/(?=[\u0590-\u05ff])' ) # But not the // optional line break
NOTE_MARKER_RE = re.compile( r'\\\+?[a-z][a-z0-9]*\*? ?' )

# List headers and footers, and embedded list items can all have text in the marker itself (unlike li1, etc.)
READING_LIST_MARKERS = { 'lh':'m', 'lf':'m', 'lim1':'li1', 'lim2':'li2', 'lim3':'li3', 'lim4':'li4' }

def getBibleForReading( BibleObject, keepListMarkers:bool=False ):
    """
    The same as getBibleWithoutTableLinks(), but if the text of any books has slashes between the parts of Hebrew words,
        i.e., prefixes and suffixes in the Open Scriptures Hebrew Bible (WLC), then those books also don't have the slashes.
    (Books that only have them in the notes aren't changed, because there they could be, e.g., showing alternatives.)

    List headers and footers (lh and lf) become m paragraphs, and embedded list items (lim1, etc.) become list items (unless keepListMarkers is set),
        with any text that's in the marker itself moved into a v~ field (like it is for all other paragraphs).

    The given Bible is never changed.
    """
    def joinWordParts( text:str ) -> str: return HEBREW_WORD_PART_DIVIDER_RE.sub( '', text )

    BibleObject = getBibleWithoutTableLinks( BibleObject )
    newBooks = {}
    for BBB,bookObject in BibleObject.books.items():
        haveWordParts = any( '/' in (text := entry.getAdjustedText() or '') and HEBREW_WORD_PART_DIVIDER_RE.search( text ) for entry in bookObject._processedLines )
        haveListMarkers = not keepListMarkers and any( entry.getMarker() in READING_LIST_MARKERS for entry in bookObject._processedLines )
        if not haveWordParts and not haveListMarkers: continue # This is the usual case
        newEntries = []
        for entry in bookObject._processedLines:
            if haveListMarkers and (newMarker := READING_LIST_MARKERS.get( (marker := entry.getMarker()).lstrip( '¬' ) )):
                if marker[0] == '¬': entry = InternalBibleEntry( f'¬{newMarker}', '' )
                else:
                    newEntries.append( InternalBibleEntry( newMarker, '' ) )
                    if not entry.getAdjustedText() and not entry.getExtras(): continue
                    entry = InternalBibleEntry( 'v~', entry.getOriginalMarker(), entry.getOriginalText(), entry.getAdjustedText(), entry.getExtras() or None, entry.getCleanText() )
            if not haveWordParts: newEntries.append( entry ); continue
            adjustedText, extras = entry.getAdjustedText() or '', entry.getExtras()
            if '/' in (entry.getOriginalText() or '') or '/' in adjustedText or extras:
                newExtras = None
                if extras:
                    dividerIndexes = [match.start() for match in HEBREW_WORD_PART_DIVIDER_RE.finditer( adjustedText )]
                    newExtras = InternalBibleExtraList()
                    for extra in extras: # Those after a slash have to move
                        cleanText = extra.getCleanText()
                        if '\\' in cleanText: cleanText = NOTE_MARKER_RE.sub( '', cleanText ) # We might not be allowed to put markers into a new extra
                        newExtras.append( InternalBibleExtra( extra.getType(), extra.getIndex() - bisect_left( dividerIndexes, extra.getIndex() ),
                                                                joinWordParts( extra.getText() ), joinWordParts( cleanText ) ) )
                entry = InternalBibleEntry( entry.getMarker(), entry.getOriginalMarker(), joinWordParts( entry.getOriginalText() or '' ),
                                            joinWordParts( adjustedText ), newExtras, joinWordParts( entry.getCleanText() or '' ) )
            newEntries.append( entry )
        newBook = newBooks[BBB] = copy.copy( bookObject )
        newBook._processedLines, newBook._annotations = InternalBibleEntryList( newEntries ), None
        newBook._indexedSectionsFlag = False
        if bookObject._indexedCVFlag: # The index has its own reference to the entries
            newBook._indexedCVFlag = False
            newBook.makeBookCVIndex()
    if not newBooks: return BibleObject

    newBible = copy.copy( BibleObject )
    newBible.books = { BBB:newBooks.get( BBB, bookObject ) for BBB,bookObject in BibleObject.books.items() }
    return newBible
# end of ExportHelpers.getBibleForReading


DIRECTION_MARKS_RE = re.compile( '[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]' ) # Invisible marks, e.g., U+200F right-to-left mark

def removeDirectionMarks( text:str ) -> str:
    """
    Remove any invisible direction marks, e.g., from a verse range like 25-26 in Arabic (where there's often a U+200F before the hyphen).
    """
    return text if text.isascii() else DIRECTION_MARKS_RE.sub( '', text )
# end of ExportHelpers.removeDirectionMarks


LETTERED_VERSE_RE = re.compile( r'(\d+)[A-Za-z]+' )

def joinLetteredVerses( entries:Iterable[InternalBibleEntry] ) -> Iterator[InternalBibleEntry]:
    """
    Yields the given entries, except that a lettered verse (e.g., 50a) that follows a verse with the same number
        has its v entry (and any vp# entry) replaced with a v~ entry containing the bracketed verse number, e.g., "(50a)".
    (The v~ entry is left out if the verse has no text.)
    """
    lastVerseNumber:str|None = None
    heldEntry = None # A vp# entry that we haven't yielded yet
    label = ''
    for entry in entries:
        marker = entry.getMarker()
        if marker == 'vp#':
            if heldEntry is not None: yield heldEntry
            heldEntry = entry
            continue
        if marker == 'v':
            verseText = entry.getCleanText().strip()
            if (match := LETTERED_VERSE_RE.fullmatch( verseText )) and match.group(1) == lastVerseNumber:
                label, heldEntry = f'({verseText})', None
                continue
            match = re.match( r'\d+', verseText )
            lastVerseNumber, label = match.group() if match else None, ''
        elif marker == 'c': lastVerseNumber, label = None, ''
        if heldEntry is not None: yield heldEntry; heldEntry = None
        if label and marker in ('v~','p~','tr') and (entry.getCleanText() or '').strip():
            yield InternalBibleEntry( 'v~', 'v', label, label, None, label )
            label = ''
        yield entry
    if heldEntry is not None: yield heldEntry
# end of ExportHelpers.joinLetteredVerses


def getPublishedChapterNumber( processedLines:Sequence[InternalBibleEntry], chapterIndex:int ) -> str:
    """
    Given the index of a c line, returns the published chapter number (from \\cp) or else an empty string.
    """
    for entry in processedLines[chapterIndex+1:chapterIndex+3]: # There can be a c~ line (e.g., for an alternate chapter number) in between
        if entry.getMarker() == 'cp': return entry.getCleanText().strip()
        if entry.getMarker() != 'c~': break
    return ''
# end of ExportHelpers.getPublishedChapterNumber


def getAlignedTexts( bookObject, exporterName:str ) -> dict[int,str]:
    """
    Returns the USFM text (like getFullText()) of the lines with words that are linked to original language words,
        but with the unfoldingWord alignment milestones back in it.

    The dictionary keys are the indexes of the lines.
    """
    if not bookObject._wordLinks: return {}
    texts, problemIndexes = bookObject.getAnnotations().getAlignedTexts( bookObject._processedLines )
    if problemIndexes: logging.error( f"{exporterName}: Some word alignments were left out of {len(problemIndexes):,} line(s) of {bookObject.BBB} because the words don't match" )
    _checkForLostAlignments( bookObject, exporterName )
    return texts
# end of ExportHelpers.getAlignedTexts


def getAlignmentMilestones( bookObject, exporterName:str ) -> dict[int,dict[int,tuple[str,str]]]:
    """
    Returns the unfoldingWord alignment milestones for the lines with words that are linked to original language words.

    The dictionary keys are the indexes of the lines,
        then the number of the word in the line (counting the words with attributes from zero, but not the ones in notes),
        and then we have the USFM milestones to go before and after that word.
    """
    if not bookObject._wordLinks: return {}
    milestones = bookObject.getAnnotations().getAlignmentMilestones( bookObject._processedLines )
    _checkForLostAlignments( bookObject, exporterName )
    return { lineIndex:{ wordNumber:(starts,ends) for wordNumber,starts,ends in lineMilestones } for lineIndex,lineMilestones in milestones.items() }
# end of ExportHelpers.getAlignmentMilestones


def _checkForLostAlignments( bookObject, exporterName:str ) -> None:
    """ This shouldn't happen, but we need to know if it ever does. """
    if (numLost := bookObject.getAnnotations().getNumLostLinks( bookObject._processedLines )):
        logging.error( f"{exporterName}: {numLost:,} word alignments were left out of {bookObject.BBB} because their words couldn't be found" )
# end of ExportHelpers._checkForLostAlignments


def hasLaterVerseText( processedLines:Sequence[InternalBibleEntry], lineIndex:int ) -> bool:
    """
    Returns True if this line (after our ¬v end marker) has more text from the verse, i.e., it's either
        v~ text (after a section heading in the middle of a verse), or
        a list header or footer, e.g., \\lh Jacob had twelve sons:, or
        a table row (but not one with only column headings, or one that the next verse starts in, because they go with the next verse).
    """
    marker, text = processedLines[lineIndex].getMarker(), processedLines[lineIndex].getAdjustedText()
    if marker not in ('v~','lh','lf','tr') or not text: return False
    if marker != 'tr': return bool( text.strip() )
    if lineIndex+1 < len(processedLines) and processedLines[lineIndex+1].getMarker() in ('v','vp#'): return False
    # After splitting, the first part is any text before the first cell, then there's the cell type and the text for each cell
    parts = TABLE_CELL_START_RE.split( text )
    return bool( parts[0].strip() ) or any( cellType=='tc' and cellText.strip() for cellType,cellText in zip( parts[1::2], parts[2::2] ) )
# end of ExportHelpers.hasLaterVerseText


def getVerseEndIndexes( processedLines:Sequence[InternalBibleEntry] ) -> set[int]:
    """
    Returns the indexes of the lines where each verse really ends.
    This is usually a ¬v line, but if there's more text (after a section heading in the middle of a verse, or in a table or a list header or footer),
        it's the verse's last v~, tr, lh, or lf line (and the verse should be closed after writing that text).

    (A blank line or heading inside a verse can give more than one ¬v line for the same verse (e.g., KCV Neh 1:1).)
    """
    endIndexes:set[int] = set()
    haveVerse, endIndex = False, None
    for lineIndex,entry in enumerate( processedLines ):
        marker = entry.getMarker()
        if marker in ('v','c'):
            if endIndex is not None: endIndexes.add( endIndex )
            haveVerse, endIndex = marker == 'v', None
        elif haveVerse and (marker == '¬v' or (endIndex is not None and hasLaterVerseText( processedLines, lineIndex ))):
            endIndex = lineIndex
    if endIndex is not None: endIndexes.add( endIndex )
    return endIndexes
# end of ExportHelpers.getVerseEndIndexes


def splitOffPreviousVerse( entries:Iterable[InternalBibleEntry] ) -> tuple[list[InternalBibleEntry],list[InternalBibleEntry]]:
    """
    Our index ends a verse before any section heading in the middle of it (or any table, or list header or footer, at the end of it),
        so that heading and/or the rest of the verse are at the beginning of the entries for the next verse.

    Returns the entries that belong to the previous verse (usually none), and the entries for this verse.
    """
    entries = list( entries )
    count = 0
    for j,entry in enumerate( entries ):
        marker = entry.getMarker()
        if marker == 'v': break
        if hasLaterVerseText( entries, j ) or (count == j and marker[0] == '¬' and count): count = j + 1 # Include the following end markers
    else: return [], entries # There's no verse number here
    return entries[:count], entries[count:]
# end of ExportHelpers.splitOffPreviousVerse
