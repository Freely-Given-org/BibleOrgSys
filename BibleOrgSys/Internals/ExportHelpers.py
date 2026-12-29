# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Helpers for export formats that are more limited than our internal Bibles:

    getBibleWithHebrewCanonBooks() is for formats that only have places for the usual books,
        so a Bible with only the Greek versions of Daniel and/or Esther (e.g., Brenton's Septuagint)
        can put them where Daniel and Esther would usually go.

    joinLetteredVerses() is for formats that only allow plain numbers for verses,
        so verses like 50a and 50b (after verse 50) can be included at the end of verse 50.

    getVerseEndIndexes() and splitOffPreviousVerse() are for verses that continue after a section heading
        (e.g., Song of Songs 1:4), because our internal ¬v end marker comes before that heading.

CHANGELOG:
    2026-12-26 First version
"""
from __future__ import annotations
import copy
import logging
import re
from collections.abc import Iterable, Iterator, Sequence

from bible_organisational_system import InternalBibleEntry



LAST_MODIFIED_DATE = '2026-12-29' # by Claude for RJH
SHORT_PROGRAM_NAME = "ExportHelpers"
PROGRAM_NAME = "BOS export helpers"
PROGRAM_VERSION = '0.02'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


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


def getVerseEndIndexes( processedLines:Iterable[InternalBibleEntry] ) -> set[int]:
    """
    Returns the indexes of the lines where each verse really ends.
    This is usually a ¬v line, but if there's more text (after a section heading in the middle of a verse),
        it's the verse's last v~ line (and the verse should be closed after writing that text).

    (A blank line or heading inside a verse can give more than one ¬v line for the same verse (e.g., KCV Neh 1:1).)
    """
    endIndexes:set[int] = set()
    haveVerse, endIndex = False, None
    for lineIndex,entry in enumerate( processedLines ):
        marker = entry.getMarker()
        if marker in ('v','c'):
            if endIndex is not None: endIndexes.add( endIndex )
            haveVerse, endIndex = marker == 'v', None
        elif haveVerse and (marker == '¬v' or (marker == 'v~' and endIndex is not None and entry.getAdjustedText())):
            endIndex = lineIndex
    if endIndex is not None: endIndexes.add( endIndex )
    return endIndexes
# end of ExportHelpers.getVerseEndIndexes


def splitOffPreviousVerse( entries:Iterable[InternalBibleEntry] ) -> tuple[list[InternalBibleEntry],list[InternalBibleEntry]]:
    """
    Our index ends a verse before any section heading in the middle of it,
        so that heading and the rest of the verse are at the beginning of the entries for the next verse.

    Returns the entries that belong to the previous verse (usually none), and the entries for this verse.
    """
    entries = list( entries )
    count = 0
    for j,entry in enumerate( entries ):
        marker = entry.getMarker()
        if marker == 'v': break
        if marker == 'v~' or (count == j and marker[0] == '¬' and count): count = j + 1 # Include the following end markers
    else: return [], entries # There's no verse number here
    return entries[:count], entries[count:]
# end of ExportHelpers.splitOffPreviousVerse
