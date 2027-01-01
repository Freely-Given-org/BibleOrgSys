#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later
#
# ExportStrongs.py
#
# Module for putting Strong's numbers onto the words of a Bible before it's exported
#
# License: See gpl-3.0.txt
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with this program.  If not, see <http://www.gnu.org/licenses/>.

"""
Exporters only know about Strong's numbers that are in the attributes of words, e.g., \\w God|strong="H430"\\w*
But we can also have access to them in other ways:
    1/ from the word table of an ESFM Bible, e.g., God¦5
    2/ from unfoldingWord alignments to original language words
    3/ from numbers by themselves after a word (\\str), which is what we get from MyBible and Online Bible modules.

So getBibleWithStrongsNumbers() makes a copy of the Bible where those numbers are also in the attributes of the words.
"""
import copy
import logging
import re
from collections import defaultdict

from bible_organisational_system import InternalBibleEntry, InternalBibleEntryList, InternalBibleExtra, InternalBibleExtraList, parseStrongsNumbers

from BibleOrgSys.Internals.InlineMarkup import getStrongsLanguage


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "ExportStrongs"
PROGRAM_NAME = "BOS Strong's numbers export helper"
PROGRAM_VERSION = '0.03'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


NOTE_FIELD = r'\\(?P<note>f|fe|x|ef|efe|ex|fig) .*?\\(?P=note)\*'
NOTE_RE = re.compile( NOTE_FIELD, re.DOTALL )
MARKER_RE = re.compile( r'\\(\+?)([a-z][a-z0-9-]*)(\*?)' )

# These all skip any notes, because we only handle the words in the text itself
NUMBERED_WORD_RE = re.compile( NOTE_FIELD + r'|¦(?P<rows>[1-9][0-9]*(?:\+[1-9][0-9]*)*)', re.DOTALL )
WORD_FIELD_RE = re.compile( NOTE_FIELD + r'|\\(?P<plus>\+?)w (?P<word>(?:[^|\\]|\\(?!\+?w\*))*)\|(?P<attributes>[^\\]*)\\(?P=plus)w\*', re.DOTALL )
BARE_NUMBER_RE = re.compile( NOTE_FIELD + r'|\\(?P<plus>\+?)str (?P<number>[^\\]*)\\(?P=plus)str\*', re.DOTALL )
WORD_OR_NUMBER_RE = re.compile( WORD_FIELD_RE.pattern + r'|\\(?P<numberPlus>\+?)str (?P<number>[^\\]*)\\(?P=numberPlus)str\*', re.DOTALL )

WORD_JOINERS = ('',' ','-','_','=','÷') # The characters that can be between the words of a phrase (some are only used in the OET-LV)
ONLY_ALIGNMENT_ATTRIBUTES_RE = re.compile( r'\s*(?:x-occurrences?="[^"]*"\s*)*' ) # These have no meaning without the alignments
STRONGS_ATTRIBUTE_RE = re.compile( r'(?<![\w-])strong="[^"]' )

# While we're finding which word a bare number belongs to, these private-use characters take the place of numbers and notes, etc.
NUMBER_PLACE, OTHER_PLACE, WORD_END = '\uE000', '\uE001', '\uE002'
WORD_PATTERN = r"(?<![\\+\w'’-])(?P<word>[^\W_](?:[\w'’\u0300-\u036F\u0591-\u05C7\u2060-])*)"
TAIL_PATTERN = rf'(?P<tail>(?:\\\+?[a-z]+\d?\*|{OTHER_PLACE}|[^\w\s\\{NUMBER_PLACE}])*)' # Punctuation, etc. can be before the number
ATTACHED_NUMBERS_RE = re.compile( rf'{WORD_PATTERN}{TAIL_PATTERN}(?P<numbers>{NUMBER_PLACE}(?: *{NUMBER_PLACE})*)' )
SPACED_NUMBERS_RE = re.compile( rf'{WORD_PATTERN}{TAIL_PATTERN}(?P<numbers> *{NUMBER_PLACE}(?: *{NUMBER_PLACE})*)' )
ANY_MARKER_RE = re.compile( r'\\\+?[a-z][a-z0-9-]*(?:\*| ?)' )


def _joinNumbers( strongsNumbers ) -> str:
    """ Returns the value for a strong attribute, e.g., 'H1254a' or 'G3756,G3361' """
    return ','.join( map( str, strongsNumbers ) )

def getOpenFields( text:str, index:int ) -> list[str]:
    """
    Returns the markers of any character fields that are still open at this index into the text, e.g., ['wj','+nd']

    Custom \\z… markers might be standalone ones, so they're only fields if they get closed later in the text.
    """
    text, textAfter = NOTE_RE.sub( '', text[:index] ), text[index:]
    openMarkers:list[str] = []
    for match in MARKER_RE.finditer( text ):
        plus, marker, closed = match.groups()
        if closed:
            for index in range( len(openMarkers)-1, -1, -1 ):
                if openMarkers[index].removeprefix( '+' ) == marker: del openMarkers[index:]; break
        elif not marker.startswith( ('tc','th') ) and text[match.end():match.end()+1] == ' ': openMarkers.append( plus + marker ) # Table cells aren't closed
    return [marker for marker in openMarkers if not marker.removeprefix( '+' ).startswith( 'z' ) or f'\\{marker}*' in textAfter]

def _makeField( text:str, start:int, word:str, strongs:str ) -> str:
    plus = '+' if getOpenFields( text, start ) else '' # Fields inside other fields have to be nested ones
    return f'\\{plus}w {word}|strong="{strongs}"\\{plus}w*'

def _cleanExtraText( extra ) -> str:
    """ The clean text of a note can still have bare numbers in it (which we aren't allowed to put into a new extra). """
    text = extra.getCleanText()
    return ANY_MARKER_RE.sub( '', BARE_NUMBER_RE.sub( '', text ) ) if '\\' in text else text

def _withNewTexts( entry, *, originalText:str|None=None, adjustedText:str|None=None, extras=None, cleanText:str|None=None ) -> InternalBibleEntry:
    return InternalBibleEntry( entry.getMarker(), entry.getOriginalMarker(),
                    entry.getOriginalText() if originalText is None else originalText,
                    entry.getAdjustedText() if adjustedText is None else adjustedText,
                    InternalBibleExtraList( extras ) if extras else None,
                    entry.getCleanText() if cleanText is None else cleanText )


def _findNumberedPhrases( text:str, words, extras=() ) -> list[tuple[int,int,tuple[int,...]]]|None:
    """
    Find the words that have ESFM word numbers, e.g., in¦1 the¦1 days¦1 gives one phrase.

    The extras should be given for adjusted text, because a note in the middle of a phrase splits it (like it does in the original text).

    Returns the start and end of each one (but not including its last number) and the word table rows,
        or None if the words don't match the text.
    """
    matches = [match for match in NUMBERED_WORD_RE.finditer( text ) if match['rows']]
    if [[int(row) for row in match['rows'].split( '+' )] for match in matches] != [word.tableRows for word in words]: return None

    phrases:list[tuple[int,int,tuple[int,...]]] = []
    lastNumberStart = lastEnd = 0
    for match,word in zip( matches, words ):
        start = text.rfind( word.text, lastEnd, match.start() ) if word.text else -1
        if start != -1: # It can't be found if there's some formatting in the middle of the word
            rows, end = tuple( word.tableRows ), start + len(word.text)
            if phrases and phrases[-1][2] == rows and phrases[-1][1] == lastNumberStart and text[lastEnd:start] in WORD_JOINERS \
            and not any( lastEnd <= extra.getIndex() <= start for extra in extras ): # with no punctuation or note between them
                phrases[-1] = (phrases[-1][0], end, rows)
            else: phrases.append( (start, end, rows) )
        lastNumberStart, lastEnd = match.span()
    return phrases
# end of _findNumberedPhrases


def _addTableNumbers( bookObject ) -> dict[int,InternalBibleEntry]:
    """
    For ESFM books, put the Strong's numbers from the word table onto the words.
        (The word numbers and other ESFM codes are still there afterwards.)

    Returns the new entries, along with their indexes.
    """
    strongsDict:dict[tuple[int,...],str] = {}
    for link in bookObject.getWordLinks():
        if link.origin == 'wordTable':
            if (strongs := _joinNumbers( number for source in link.sourceWords for number in source.strongsNumbers )):
                strongsDict[tuple( source.tableRow for source in link.sourceWords )] = strongs
    if not strongsDict: return {} # The word table might be missing

    entryWords = defaultdict( list )
    for word in bookObject.getWords():
        if word.noteIndex is None and word.tableRows: entryWords[word.entryIndex].append( word )

    newEntries = {}
    for entryIndex,words in entryWords.items():
        entry = bookObject._processedLines[entryIndex]
        original, adjusted = entry.getOriginalText(), entry.getAdjustedText()
        originalPhrases, adjustedPhrases = _findNumberedPhrases( original, words ), _findNumberedPhrases( adjusted, words, entry.getExtras() or () )
        if originalPhrases is None or adjustedPhrases is None or len(originalPhrases) != len(adjustedPhrases):
            logging.error( f"Unable to export the Strong's numbers for {bookObject.BBB} {words[0].C}:{words[0].V} because the words don't match" )
            continue

        pieces, lastIndex = [], 0
        for start,end,rows in originalPhrases:
            if (strongs := strongsDict.get( rows )):
                pieces += (original[lastIndex:start], _makeField( original, start, original[start:end], strongs ))
                lastIndex = end
        if not pieces: continue
        pieces.append( original[lastIndex:] )
        wordExtras = [InternalBibleExtra( 'ww', end, f'{adjusted[start:end]}|strong="{strongsDict[rows]}"', adjusted[start:end] )
                            for start,end,rows in adjustedPhrases if rows in strongsDict]
        extras = sorted( wordExtras + list( entry.getExtras() or () ), key=lambda extra: extra.getIndex() ) # Words come before any note at the same place
        newEntries[entryIndex] = _withNewTexts( entry, originalText=''.join( pieces ), extras=extras )
    return newEntries
# end of _addTableNumbers


def _addAlignedNumbers( bookObject ) -> dict[int,InternalBibleEntry]:
    """
    For unfoldingWord Bibles, put the Strong's numbers from the alignments onto the words.

    If consecutive words are linked to the same original language word(s), then they're combined into a phrase.

    Returns the new entries, along with their indexes.
    """
    wordLinks:dict[int,tuple[int,str]] = {}
    for link in bookObject.getWordLinks():
        if link.origin == 'alignment' and (strongs := _joinNumbers( number for source in link.sourceWords for number in source.strongsNumbers )):
            for word in link.words: wordLinks[word.index] = (link.index, strongs)
    if not wordLinks: return {}

    entryWords = defaultdict( list )
    for word in bookObject.getWords():
        if word.noteIndex is None: entryWords[word.entryIndex].append( word )

    newEntries = {}
    for entryIndex,words in entryWords.items():
        if not any( word.index in wordLinks for word in words ): continue
        entry = bookObject._processedLines[entryIndex]
        original, extras = entry.getOriginalText(), list( entry.getExtras() or () )
        matches = [match for match in WORD_FIELD_RE.finditer( original ) if match['word'] is not None]
        wordExtraIndexes = [j for j,extra in enumerate( extras ) if extra.getType() == 'ww']
        if len(matches) != len(words) or len(wordExtraIndexes) != len(words):
            logging.error( f"Unable to export the Strong's numbers for {bookObject.BBB} {words[0].C}:{words[0].V} because the words don't match" )
            continue

        groups:list[tuple[list[int],tuple[int,str]]] = [] # The words of each phrase
        for j,(match,word) in enumerate( zip( matches, words ) ):
            if (link := wordLinks.get( word.index )) is None or STRONGS_ATTRIBUTE_RE.search( match['attributes'] ): continue
            if groups and groups[-1][1] == link and groups[-1][0][-1] == j-1 and original[matches[j-1].end():match.start()] == ' ' \
            and all( ONLY_ALIGNMENT_ATTRIBUTES_RE.fullmatch( field['attributes'] ) and '\\' not in field['word'] and field['plus'] == match['plus'] for field in (matches[j-1],match) ):
                groups[-1][0].append( j )
            else: groups.append( ([j],link) )

        pieces, lastIndex, removedExtras = [], 0, set()
        for wordIndexes,(_linkIndex,strongs) in groups:
            first, last = matches[wordIndexes[0]], matches[wordIndexes[-1]]
            attributes = first['attributes'] if len(wordIndexes) == 1 else ''
            attributes = f'{attributes} ' if attributes and not ONLY_ALIGNMENT_ATTRIBUTES_RE.fullmatch( attributes ) else ''
            attributes += f'strong="{strongs}"'
            plus = first['plus']
            pieces += (original[lastIndex:first.start()], f'\\{plus}w {" ".join( matches[j]["word"] for j in wordIndexes )}|{attributes}\\{plus}w*')
            lastIndex = last.end()
            phraseExtras = [extras[wordExtraIndexes[j]] for j in wordIndexes]
            phrase = ' '.join( extra.getText().partition( '|' )[0] for extra in phraseExtras )
            removedExtras.update( wordExtraIndexes[j] for j in wordIndexes[:-1] )
            extras[wordExtraIndexes[wordIndexes[-1]]] = InternalBibleExtra( 'ww', phraseExtras[-1].getIndex(), f'{phrase}|{attributes}', phrase )
        if not pieces: continue
        pieces.append( original[lastIndex:] )
        newEntries[entryIndex] = _withNewTexts( entry, originalText=''.join( pieces ), extras=[extra for j,extra in enumerate( extras ) if j not in removedExtras] )
    return newEntries
# end of _addAlignedNumbers


def _addToAttributes( attributes:str, before:list[str], after:list[str] ) -> str:
    """ Add more Strong's numbers to the attributes of a word, e.g., strong="G4250" with G2228 after it becomes strong="G4250,G2228" """
    if attributes.strip() and '=' not in attributes: attributes = f'lemma="{attributes.strip()}"' # The default attribute doesn't need its name when it's by itself
    match = STRONGS_ATTRIBUTE_RE.search( attributes )
    if match:
        end = attributes.index( '"', match.end()-1 )
        numbers = ','.join( before + [attributes[match.end()-1:end]] + after )
        return f'{attributes[:match.end()-1]}{numbers}{attributes[end:]}'
    return f'strong="{",".join( before+after )}" {attributes}'.rstrip()
# end of _addToAttributes


def _mergeNumbersIntoWordFields( entry, language:str ):
    """
    If the words in a line already have their Strong's numbers, any numbers by themselves are for words that aren't translated,
        e.g., \\w before|strong="G4250"\\w*\\str G2228\\str* they
    (We get these from Sword modules like the KJV.)

    Because most formats can only put a number on a word, put them onto the nearest word,
        i.e., the word that they're beside, otherwise the last word before them, otherwise the first word after them.
    But we don't guess if there's other (unnumbered) words in between, so then they're left as they were.

    Returns either a new entry, or the same one if there's nothing to change.
    """
    extras = list( entry.getExtras() or () )
    places = [j for j,extra in enumerate( extras ) if extra.getType() in ('ww','str')]
    original = entry.getOriginalText() or ''
    fields = [match for match in WORD_OR_NUMBER_RE.finditer( original ) if match['note'] is None]
    if [extras[j].getType() for j in places] != ['str' if match['word'] is None else 'ww' for match in fields]: return entry
    if 'ww' not in (extras[j].getType() for j in places): return entry

    def getGap( start:int, end:int ) -> str|None:
        """ Returns any punctuation and spaces between two fields, or None if there's any other words there. """
        gap = ANY_MARKER_RE.sub( '', BARE_NUMBER_RE.sub( '', original[start:end] ) )
        return None if re.search( r'\w', gap ) else gap

    addBefore, addAfter, usedNumbers = defaultdict( list ), defaultdict( list ), set()
    for n,match in enumerate( fields ):
        if match['word'] is not None or not (numbers := parseStrongsNumbers( match['number'], language )): continue
        previousWord = next( (k for k in range( n-1, -1, -1 ) if fields[k]['word'] is not None), None )
        nextWord = next( (k for k in range( n+1, len(fields) ) if fields[k]['word'] is not None), None )
        gapBefore = None if previousWord is None else getGap( fields[previousWord].end(), match.start() )
        gapAfter = None if nextWord is None else getGap( match.end(), fields[nextWord].start() )
        if gapBefore is not None and ( gapAfter != '' or not any( char.isspace() for char in gapBefore ) ): addAfter[previousWord] += map( str, numbers )
        elif gapAfter is not None: addBefore[nextWord] += map( str, numbers )
        else: continue
        usedNumbers.add( n )
    if not usedNumbers: return entry

    pieces, lastIndex = [], 0
    for n,match in enumerate( fields ):
        if n in usedNumbers:
            pieces.append( original[lastIndex:match.start()] )
            lastIndex = match.end()
        elif n in addBefore or n in addAfter:
            pieces += (original[lastIndex:match.start('attributes')], _addToAttributes( match['attributes'], addBefore[n], addAfter[n] ))
            lastIndex = match.end('attributes')
            extra = extras[places[n]]
            word, _bar, attributes = extra.getText().partition( '|' )
            extras[places[n]] = InternalBibleExtra( 'ww', extra.getIndex(), f'{word}|{_addToAttributes( attributes, addBefore[n], addAfter[n] )}', _cleanExtraText( extra ) )
    pieces.append( original[lastIndex:] )
    removedPlaces = { places[n] for n in usedNumbers }
    return _withNewTexts( entry, originalText=''.join( pieces ), extras=[extra for j,extra in enumerate( extras ) if j not in removedPlaces] )
# end of _mergeNumbersIntoWordFields


def _addBareNumbers( bookObject ) -> dict[int,InternalBibleEntry]:
    """
    Put Strong's numbers that are by themselves, e.g., days\\str 3117\\str*, onto the word before them.

    Some modules always have a space between the word and its number, so then we remove that space.
    If there's more than one number after a word (e.g., for an untranslated word), then the word gets them all.
    But we don't guess about any other numbers that aren't straight after a word, so they're left as they were.

    Returns the new entries, along with their indexes.
    """
    language = getStrongsLanguage( bookObject.BBB )
    newEntries:dict[int,InternalBibleEntry] = {}
    markedTexts:dict[int,tuple[str,str,list,list]] = {}
    numAttached = numSpaced = 0
    for entryIndex,entry in enumerate( bookObject._processedLines ):
        if not any( extra.getType() == 'str' for extra in entry.getExtras() or () ): continue
        mergedEntry = _mergeNumbersIntoWordFields( entry, language )
        if mergedEntry is not entry:
            entry = newEntries[entryIndex] = mergedEntry
            if not any( extra.getType() == 'str' for extra in entry.getExtras() or () ): continue
        originalFields, extras, pieces, lastIndex = [], list( entry.getExtras() ), [], 0
        def markField( match ) -> str:
            originalFields.append( match )
            return OTHER_PLACE if match['number'] is None else NUMBER_PLACE
        markedOriginal = BARE_NUMBER_RE.sub( markField, entry.getOriginalText() )
        for extra in extras:
            pieces += (entry.getAdjustedText()[lastIndex:extra.getIndex()], NUMBER_PLACE if extra.getType() == 'str' else OTHER_PLACE)
            lastIndex = max( lastIndex, extra.getIndex() )
        pieces.append( entry.getAdjustedText()[lastIndex:] )
        markedTexts[entryIndex] = (markedOriginal, ''.join( pieces ), originalFields, extras)
        numAttached += len( re.findall( rf'[^ {NUMBER_PLACE}]{NUMBER_PLACE}', markedOriginal ) )
        numSpaced += len( re.findall( rf'[^ {NUMBER_PLACE}] {NUMBER_PLACE}', markedOriginal ) )
    numbersRE = SPACED_NUMBERS_RE if numSpaced > numAttached else ATTACHED_NUMBERS_RE

    numLeft = 0
    for entryIndex,(markedOriginal,markedAdjusted,originalFields,extras) in markedTexts.items():
        entry = newEntries.get( entryIndex, bookObject._processedLines[entryIndex] )
        originalMatches, adjustedMatches = list( numbersRE.finditer( markedOriginal ) ), list( numbersRE.finditer( markedAdjusted ) )
        summaries = [[(match['word'], match['numbers'], markedText[:match.start('numbers')].count( NUMBER_PLACE )) for match in matches]
                        for matches,markedText in ((originalMatches,markedOriginal),(adjustedMatches,markedAdjusted))]
        if summaries[0] != summaries[1]:
            logging.error( f"Unable to export some Strong's numbers for {bookObject.BBB} because the words don't match: {entry.getCleanText()!r}" )
            continue

        numbers = [extra.getText() for extra in extras if extra.getType() == 'str']
        def getStrongs( summary:tuple[str,str,int] ) -> str:
            _word, places, first = summary
            return _joinNumbers( number for text in numbers[first:first+places.count( NUMBER_PLACE )] for number in parseStrongsNumbers( text, language ) )
        phrases = [(strongs,originalMatch,adjustedMatch) for summary,originalMatch,adjustedMatch in zip( summaries[0], originalMatches, adjustedMatches )
                        if (strongs := getStrongs( summary ))]
        numLeft += len(numbers) - sum( match['numbers'].count( NUMBER_PLACE ) for _strongs,match,_adjustedMatch in phrases )
        if not phrases: continue

        # Make the new original text, and then put any notes, etc. back into it
        pieces, lastIndex = [], 0
        for strongs,match,_adjustedMatch in phrases:
            pieces += (markedOriginal[lastIndex:match.start()], _makeField( markedOriginal, match.start(), match['word'], strongs ), match['tail'])
            lastIndex = match.end()
        pieces.append( markedOriginal[lastIndex:] )
        usedNumbers = { index for _strongs,match,_adjustedMatch in phrases
                            for index in range( markedOriginal[:match.start('numbers')].count( NUMBER_PLACE ), markedOriginal[:match.end()].count( NUMBER_PLACE ) ) }
        def getKept( allFields ) -> list: # The notes, etc., and any numbers that don't belong to a word
            kept, numberIndex = [], -1
            for field,isNumber in allFields:
                if isNumber: numberIndex += 1
                if not isNumber or numberIndex not in usedNumbers: kept.append( field )
            return kept
        keptFields = iter( getKept( (match.group(),match['number'] is not None) for match in originalFields ) )
        newOriginal = re.sub( f'[{NUMBER_PLACE}{OTHER_PLACE}]', lambda _match: next( keptFields ), ''.join( pieces ) )

        # Make the new adjusted text, and work out the new indexes of the extras
        pieces, lastIndex = [], 0
        for _strongs,_match,match in phrases:
            pieces += (markedAdjusted[lastIndex:match.end('word')], WORD_END, match['tail'])
            lastIndex = match.end()
        pieces.append( markedAdjusted[lastIndex:] )
        keptExtras = iter( getKept( (extra,extra.getType() == 'str') for extra in extras ) )
        wordExtras = iter( (match['word'],strongs) for strongs,_originalMatch,match in phrases )
        newAdjusted, newExtras = '', []
        for piece in re.split( f'([{NUMBER_PLACE}{OTHER_PLACE}{WORD_END}])', ''.join( pieces ) ):
            if piece == WORD_END:
                word, strongs = next( wordExtras )
                newExtras.append( InternalBibleExtra( 'ww', len(newAdjusted), f'{word}|strong="{strongs}"', word ) )
            elif piece in (NUMBER_PLACE,OTHER_PLACE):
                extra = next( keptExtras )
                newExtras.append( InternalBibleExtra( extra.getType(), len(newAdjusted), extra.getText(), _cleanExtraText( extra ) ) )
            else: newAdjusted += piece

        # We might have removed some spaces
        clean = entry.getCleanText()
        if ANY_MARKER_RE.sub( '', entry.getAdjustedText() ).strip() == clean.strip(): clean = ANY_MARKER_RE.sub( '', newAdjusted ).strip()
        newEntries[entryIndex] = _withNewTexts( entry, originalText=newOriginal, adjustedText=newAdjusted, extras=newExtras, cleanText=clean )
    if numLeft: logging.info( f"{numLeft:,} Strong's number(s) in {bookObject.BBB} aren't after a word, so some exports can't include them" )
    return newEntries
# end of _addBareNumbers


def getBibleWithStrongsNumbers( BibleObject, fromLinks:bool=True, fromAlignments:bool=True ):
    """
    If there are any Strong's numbers that aren't in the attributes of the words yet (see the top of this file),
        returns a shallow copy of the Bible where they are.
    Otherwise just returns the given Bible.

    fromLinks should be False for formats that have ESFM word numbers themselves,
        and fromAlignments should be False for formats that have the unfoldingWord alignments (which include the Strong's numbers).
    Words that already have a Strong's number aren't changed.

    ESFM codes aren't removed here, so use getBibleWithoutTableLinks afterwards.

    The given Bible is never changed.
    """
    newBooks = {}
    for BBB,bookObject in BibleObject.books.items():
        if not bookObject._processedFlag: bookObject.processLines()
        newEntries = _addBareNumbers( bookObject )
        if not newEntries and fromAlignments and bookObject._wordLinks: newEntries = _addAlignedNumbers( bookObject )
        if not newEntries and fromLinks and bookObject.getAnnotations().isESFM: newEntries = _addTableNumbers( bookObject )
        if not newEntries: continue
        newBook = newBooks[BBB] = copy.copy( bookObject )
        newBook._processedLines = InternalBibleEntryList( [newEntries.get( j, entry ) for j,entry in enumerate( bookObject._processedLines )] )
        newBook._annotations = None
        if newBook._wordLinks and fromAlignments: newBook._wordLinks = None # because some of the words have been combined
        newBook._indexedSectionsFlag = False
        if bookObject._indexedCVFlag: # The index has its own reference to the entries
            newBook._indexedCVFlag = False
            newBook.makeBookCVIndex()
    if not newBooks: return BibleObject

    newBible = copy.copy( BibleObject )
    newBible.books = { BBB:newBooks.get( BBB, bookObject ) for BBB,bookObject in BibleObject.books.items() }
    return newBible
# end of ExportStrongs.getBibleWithStrongsNumbers

# end of ExportStrongs.py
