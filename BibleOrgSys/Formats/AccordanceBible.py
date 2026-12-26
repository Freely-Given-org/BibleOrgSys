#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# AccordanceBible.py
#
# Module exporting a Bible as a text file that can be imported into Accordance
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for exporting a Bible as a text file for Accordance (https://www.accordancebible.com/).

    createAccordanceBible( BibleObject, outputFolderpath:Path )

The user imports the file with File / User Files / Import Bible Text, using the standard KJV versification.

e.g.,
    Gen. 1:1 ¶ In the beginning God created the heavens and the earth.
    Gen. 1:2 The earth was formless and empty.
    …
    Psa. 3:0 ¶ <i>A psalm by David.</i>
    Psa. 3:1 ¶ <c>Lord</c>, how my enemies have increased!<br>Many rise up against me.

The rules are from Accordance's help pages at
        https://accordancefiles1.com/helpfiles/14-Win/win14/content/topics/05_dd/preparing_the_text-ub.htm
    with some details (e.g., Psalm titles) from the Accordance format in BibleMultiConverter
        (https://github.com/schierlm/BibleMultiConverter):
    There's one verse per line (but no newline after the last one), and each starts with the reference and a space.
    Paragraphs are marked with ¶ (with spaces around it),
        and the very first verse must have one or else Accordance assumes that there aren't any.
    Verses must be in order, and any verses that aren't in the versification system aren't accepted,
        so they're appended to the last verse that is, with their own number in parentheses.
    Verses can be missing, but not chapters, so those get a blank first verse.
    Formatting must be closed again inside the same verse.

Limitations:
    Footnotes, cross-references, section headings, and introductions aren't included,
        because the format has nowhere to put them (other than in the verse text).
    The deuterocanonical books are only in a second file (along with all of the other books),
        because any errors stop the entire import, and we don't know which versification systems the user has.

CHANGELOG:
    2026-12-25 First version
"""
from pathlib import Path
import logging
import os
import re
import zipfile

from usfm_markers_py import USFM_BIBLE_PARAGRAPH_MARKERS

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint
from BibleOrgSys.Internals.InlineMarkup import cleanVerseText, removeOptionalLineBreaks, replaceCharacterMarkers, replaceTableCellMarkers
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BibleVersificationSystems import BibleVersificationSystem
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-12-26' # by Claude for RJH
SHORT_PROGRAM_NAME = "AccordanceBible"
PROGRAM_NAME = "Accordance Bible exporter"
PROGRAM_VERSION = '0.01'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


logger = logging.getLogger( SHORT_PROGRAM_NAME )


# Accordance's own abbreviations
ACCORDANCE_BOOK_NAMES = { 'GEN':'Gen.', 'EXO':'Ex.', 'LEV':'Lev.', 'NUM':'Num.', 'DEU':'Deut.', 'JOS':'Josh.', 'JDG':'Judg.',
                    'RUT':'Ruth', 'SA1':'1Sam.', 'SA2':'2Sam.', 'KI1':'1Kings', 'KI2':'2Kings', 'CH1':'1Chr.', 'CH2':'2Chr.',
                    'EZR':'Ezra', 'NEH':'Neh.', 'EST':'Esth.', 'JOB':'Job', 'PSA':'Psa.', 'PRO':'Prov.', 'ECC':'Eccl.',
                    'SNG':'Song', 'ISA':'Is.', 'JER':'Jer.', 'LAM':'Lam.', 'EZE':'Ezek.', 'DAN':'Dan.', 'HOS':'Hos.',
                    'JOL':'Joel', 'AMO':'Amos', 'OBA':'Obad.', 'JNA':'Jonah', 'MIC':'Mic.', 'NAH':'Nah.', 'HAB':'Hab.',
                    'ZEP':'Zeph.', 'HAG':'Hag.', 'ZEC':'Zech.', 'MAL':'Mal.',
                    'MAT':'Matt.', 'MRK':'Mark', 'LUK':'Luke', 'JHN':'John', 'ACT':'Acts', 'ROM':'Rom.',
                    'CO1':'1Cor.', 'CO2':'2Cor.', 'GAL':'Gal.', 'EPH':'Eph.', 'PHP':'Phil.', 'COL':'Col.',
                    'TH1':'1Th.', 'TH2':'2Th.', 'TI1':'1Tim.', 'TI2':'2Tim.', 'TIT':'Titus', 'PHM':'Philem.',
                    'HEB':'Heb.', 'JAM':'James', 'PE1':'1Pet.', 'PE2':'2Pet.',
                    'JN1':'1John', 'JN2':'2John', 'JN3':'3John', 'JDE':'Jude', 'REV':'Rev.' }
ACCORDANCE_DEUTEROCANON_NAMES = { 'TOB':'Tob.', 'JDT':'Judith', 'WIS':'Wis.', 'SIR':'Sir.', 'BAR':'Bar.', 'LJE':'LetterJ.',
                    'SUS':'Sus.', 'BEL':'Bel', 'MA1':'1Mac.', 'MA2':'2Mac.', 'MA3':'3Mac.', 'MA4':'4Mac.',
                    'GES':'1Esdr.', 'LES':'2Esdr.', 'MAN':'Man.' }

# The Psalms with titles in the KJV, i.e., where verse zero can be used
KJV_TITLED_PSALMS = frozenset( psalmNumber for first,last in ( (3,9), (11,32), (34,42), (44,70), (72,90), (92,92), (98,98),
                                    (100,103), (108,110), (120,134), (138,145) ) for psalmNumber in range( first, last+1 ) )

# Formatting for USFM character markers — any others just have their text exported
ACCORDANCE_FORMATS = { 'nd':(('<c>','</c>'),), 'sc':(('<c>','</c>'),), 'wj':(('<color=red>','</color>'),),
                    'bd':(('<b>','</b>'),), 'bdit':(('<b>','</b>'),('<i>','</i>')), 'sup':(('<sup>','</sup>'),),
                    **{ marker:(('<i>','</i>'),) for marker in ('it','em','add','sls','tl','bk','qs','dc') } }

HEADING_MARKER_RE = re.compile( r'(?:mte?|ms|s)\d?|mr|sr|r|sp|sd\d?|qa|cd|cl|cl¤|cp|ca|iex|ie|rem' ) # Not exported
LINE_MARKER_RE = re.compile( r'q(?:m?\d?|r|c|d)|li\d?|lim\d?|lh|lf|tr' ) # These start a new line, but not a new paragraph


def convertToAccordanceText( adjText:str ) -> str:
    """
    Convert the USFM character formatting in the adjusted text of an InternalBibleEntry to Accordance's.

    All the formatting is always closed again and correctly nested.
    """
    text = cleanVerseText( adjText )
    if '\\t' in text: text = replaceTableCellMarkers( text )[0]
    text = removeOptionalLineBreaks( text ).replace( '<', '〈' ).replace( '>', '〉' ) # They would be taken as formatting
    text = replaceCharacterMarkers( text, ACCORDANCE_FORMATS )
    text = re.sub( r'<([^/>=]+)(?:=[^>]*)?>\s*</\1>', '', text ) # Remove any empty formatting
    text = re.sub( r'</([^>]+)>(\s*)<\1(?:=red)?>', r'\2', text ) # Join adjacent formatting, e.g., where red letters stop and start again
    return ' '.join( text.split() )
# end of AccordanceBible.convertToAccordanceText


def getAccordanceVerses( BBB:BookCode, bookObject, numVersesList:list[int]|None, ignoredMarkers:set[str], unhandledMarkers:set[str] ) -> dict[tuple[int,int],str]:
    """
    Get the text for each verse in a book.

    numVersesList has the number of verses in each chapter that Accordance will accept (or None if we don't know).

    Returns a dictionary with (chapterNumber,verseNumber) keys (but not necessarily in order).
    """
    verses:dict[tuple[int,int],list[str]] = {}
    chapterNumber = 0 # Still in the introduction
    haveVerse = False # in this chapter
    currentKey = previousKey = None # Where text currently goes, and where the last text went
    label = '' # The original verse number, if it needs to be displayed in the text
    pendingBreak = '' # Either '¶' or '<br>'
    heldTitle = '' # From a \\d line after a verse (e.g., the letter headings in some versions of Psalm 119), which goes into the next verse if there is one

    def getKey( verseNumber:int ) -> tuple[tuple[int,int],bool]:
        """ Returns the key for the verse, and False if it had to be moved into the last allowed verse. """
        if numVersesList:
            if chapterNumber > len(numVersesList): return (len(numVersesList),numVersesList[-1]), False
            if verseNumber > numVersesList[chapterNumber-1]: return (chapterNumber,numVersesList[chapterNumber-1]), False
        return (chapterNumber,verseNumber), True

    def addText( text:str, key:tuple[int,int] ) -> None:
        nonlocal label, pendingBreak, previousKey
        if text.startswith( '¶' ): # Some source texts already have these
            text, pendingBreak = text[1:].lstrip(), '¶'
        if not text: return
        pieces = verses.setdefault( key, [] )
        if pendingBreak=='<br>' and ( previousKey is None or previousKey[0]!=key[0] ):
            pendingBreak = '¶' # Always start a chapter with a new paragraph if it's poetry
        if pendingBreak == '¶': pieces.append( '¶' )
        elif pendingBreak: verses[previousKey][-1] += '<br>' # This may be the end of the previous verse
        if label: pieces.append( label )
        pieces.append( text )
        label = pendingBreak = ''
        previousKey = key

    def addHeldTitle() -> None:
        """ Put any held title into the current verse (before any label). """
        nonlocal heldTitle, label, pendingBreak
        if not heldTitle: return
        savedLabel, label = label, ''
        pendingBreak = pendingBreak or '<br>'
        addText( heldTitle, currentKey )
        pendingBreak = '<br>'
        heldTitle, label = '', savedLabel

    for entry in bookObject._processedLines:
        marker, text = entry.getMarker(), entry.getAdjustedText() or ''
        if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker in ('c#','c~','v=','vp#'): continue

        if marker == 'c':
            addHeldTitle() # There was no following verse
            match = re.match( r'\d+', text.strip() )
            if match and int( match.group() ) > 0:
                chapterNumber, haveVerse, label = int( match.group() ), False, ''
                currentKey, inPlace = getKey( 1 ) # Any text before the first verse goes there too
                if not inPlace: logger.warning( f"toAccordance: {BBB} chapter {chapterNumber} isn't in the KJV so it's appended to {currentKey[0]}:{currentKey[1]}" )
            else: logger.error( f"toAccordance: Bad chapter number in {BBB}: {text!r}" )
        elif chapterNumber == 0: # Ignore the book headers and introduction
            if text: ignoredMarkers.add( marker )
        elif marker == 'v':
            V = text.strip()
            match = re.match( r'\d+', V )
            if not match:
                logger.error( f"toAccordance: Bad verse number in {BBB} {chapterNumber}: {V!r}" )
                label = f'({V})' if V else ''
                continue
            currentKey, inPlace = getKey( max( 1, int( match.group() ) ) )
            if not inPlace: label = f'({V})' if currentKey[0]==chapterNumber else f'({chapterNumber}:{V})'
            else: label = '' if V==str( currentKey[1] ) else f'({V})' # e.g., for a verse range
            haveVerse = True
            addHeldTitle()
        elif marker == 'd' and not haveVerse and BBB=='PSA' and chapterNumber in KJV_TITLED_PSALMS:
            if (titleText := convertToAccordanceText( text )):
                pendingBreak = '¶'
                addText( f"<i>{re.sub( '</?i>', '', titleText )}</i>", (chapterNumber,0) )
                pendingBreak = '¶'
        elif marker == 'd':
            if (titleText := convertToAccordanceText( text )):
                addHeldTitle() # if there's already one
                heldTitle = f"<i>{re.sub( '</?i>', '', titleText )}</i>"
                if not haveVerse: addHeldTitle() # It already goes into the first verse
        elif HEADING_MARKER_RE.fullmatch( marker ):
            if text: ignoredMarkers.add( marker )
        elif marker == 'nb': pass # No break
        else:
            if LINE_MARKER_RE.fullmatch( marker ): pendingBreak = pendingBreak or '<br>'
            elif marker in USFM_BIBLE_PARAGRAPH_MARKERS or marker in ('b','pb'): pendingBreak = '¶'
            elif marker not in ('v~','p~','XXXp~') and text: unhandledMarkers.add( marker ) # but still keep the text
            if text:
                addHeldTitle() # It was in the middle of a verse
                addText( convertToAccordanceText( text ), currentKey )
    addHeldTitle() # e.g., at the end of Habakkuk

    return { key:' '.join( pieces ).replace( '<br> ', '<br>' ) for key,pieces in verses.items() }
# end of AccordanceBible.getAccordanceVerses


def createAccordanceBible( BibleObject, outputFolderpath:Path ) -> bool:
    """
    Write the Bible as a UTF-8 text file (and also a zipped copy) that can be imported into Accordance.
    If there are any deuterocanonical books, there's also a second file which includes them.

    Called by BibleWriter.toAccordance (which does the set-up).
    """
    KJVVersification = BibleVersificationSystem( 'KJV' )
    ignoredMarkers, unhandledMarkers, unhandledBooks = set(), set(), []

    mainLines, allLines = [], []
    for BBB,bookObject in BibleObject.books.items():
        bookName = ACCORDANCE_BOOK_NAMES.get( BBB ) or ACCORDANCE_DEUTEROCANON_NAMES.get( BBB )
        if not bookName:
            unhandledBooks.append( str(BBB) )
            continue
        numVersesList = [int(numVerses) for numVerses in KJVVersification.getNumVersesList( BBB )] if BBB in KJVVersification else None
        verses = getAccordanceVerses( BBB, bookObject, numVersesList, ignoredMarkers, unhandledMarkers )
        if not verses: continue
        chapterNumbers = { chapterNumber for chapterNumber,_verseNumber in verses }
        for chapterNumber in range( 1, max( chapterNumbers ) ):
            if chapterNumber not in chapterNumbers: verses[(chapterNumber,1)] = '' # Accordance doesn't allow missing chapters
        bookLines = [(f'{bookName} {chapterNumber}:{verseNumber}',text) for (chapterNumber,verseNumber),text in sorted( verses.items() )]
        allLines += bookLines
        if BBB in ACCORDANCE_BOOK_NAMES: mainLines += bookLines

    name = BibleObject.abbreviation or BibleObject.shortName or BibleObject.name or 'Bible'
    exports = []
    if mainLines: exports.append( (f'{name}.txt', mainLines) )
    if len(allLines) > len(mainLines): exports.append( (f'{name}-with-Apocrypha.txt', allLines) )
    for filename,lines in exports:
        filename = BibleOrgSysGlobals.makeSafeFilename( filename )
        filepath = os.path.join( outputFolderpath, filename )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f'  toAccordance: Writing {len(lines):,} verses to {filepath!r}…' )
        firstReference, firstText = lines[0]
        if not firstText.startswith( '¶' ): lines = [(firstReference,f'¶ {firstText}')] + lines[1:]
        with open( filepath, 'wt', encoding='utf-8' ) as myFile:
            myFile.write( '\n'.join( f'{reference} {text}' for reference,text in lines ) ) # No newline at the end
        with zipfile.ZipFile( filepath+'.zip', 'w', compression=zipfile.ZIP_DEFLATED ) as zf:
            zf.write( filepath, filename )

    if ignoredMarkers:
        logger.info( f"toAccordance: Ignored markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logger.warning( f"toAccordance: Unhandled markers were {unhandledMarkers}" )
    if unhandledBooks:
        logger.warning( f"toAccordance: Unhandled books were {unhandledBooks}" )
    if not exports: logger.error( "toAccordance: No verses to export" )

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toAccordance finished successfully." )
    return bool( exports )
# end of AccordanceBible.createAccordanceBible
