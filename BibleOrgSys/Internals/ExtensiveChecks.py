#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt
# SPDX-License-Identifier: GPL-3.0-or-later
#
# ExtensiveChecks.py
#
# Slower, more thorough checks of an entire Bible
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# License: See gpl-3.0.txt
#
"""
The extensive checks look at a whole Bible, so they're slower than the regular checks
    (which are only for problems that might affect the loading of the Bible).

    0/ Books that are meant to be filled/drafted should be complete, i.e., no missing books, chapters, verses, or text
        (If they're not all filled yet, we expect to find gaps, so we only give a summary of them.)
    1/ Every footnote and cross-reference should have an origin that matches the verse that it's in
    2/ Every reference (in cross-references, section references, footnotes, etc.) should be to a verse in this Bible
    3/ All references should be formatted the same way, e.g., 12:13 or 12.13, but not both
    4/ Related books (e.g., 1&2 Timothy) should have the same header fields, and with the same style
    5/ Names should be spelt consistently (see also ProperNames.py)
        and shouldn't be missing from any verses if it's a literal translation
    6/ The shortest and longest section headings are listed for each book,
        along with all the sections that cross a chapter boundary
    7/ All the major headings and their references are listed
    8/ All the links (\\jmp) are listed, and should have some text and a sensible target

Bibles can be in any language, so the book names used in references are learnt from the Bible itself
    (from the h and toc fields). English names and abbreviations are only used if that doesn't help.
Any names that we can't recognise are listed once, rather than giving an error for every reference.

We only report things here -- the Bible data is never changed.
Only the markers from the source files are ever mentioned, not the ones that are added by BOS.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import html
import logging
from pathlib import Path
import re
import unicodedata

import bos_books_codes_py
from bible_organisational_system import checkNoteOrigins

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint
from BibleOrgSys.Internals.ProperNames import ProperNamesChecker, VerseKey, findNamesFile, isOriginalLanguageText, loadProperNames, removeMarks
from BibleOrgSys.Reference.BibleVersificationSystems import BibleVersificationSystems


LAST_MODIFIED_DATE = '2026-12-29' # by Claude for RJH
SHORT_PROGRAM_NAME = "ExtensiveChecks"
PROGRAM_NAME = "Extensive Bible checks"
PROGRAM_VERSION = '0.25'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


OUTPUT_FOLDER_NAME = 'Extensive_Checks'
MAX_ITEMS_SHOWN = 200 # for each list on the web page (all of them are in the returned results)
PLACEHOLDER_SYSTEMS = ( 'BibMaxRef', ) # This has the maximum from many Bibles, so no real Bible would match it

# Some Bibles have the longer Greek books instead of the Hebrew ones, or join Ezra and Nehemiah
ALTERNATIVE_BOOKS = { 'EST':('ESG',), 'DAN':('DNG','DNT'), 'EZR':('EZN',), 'NEH':('EZN',) }

MAJOR_HEADINGS_TITLE = 'Major headings'
LINKS_TITLE = 'Links'
CROSSING_SECTIONS_TITLE = 'Sections that cross a chapter boundary'
MAX_PLACES_SHOWN = 10 # for each kind of format, etc.

REFERENCE_LINE_MARKERS = ( 'r','mr','sr','ior','rq' ) # These lines only contain references
REFERENCE_NOTE_MARKERS = ( 'xt','rq' ) # These fields inside notes only contain references
NOTE_TEXT_MARKERS = ( 'ft','xta','fqa','fq' ) # These might contain references amongst other words
HEADER_MARKERS = ( 'h','toc1','toc2','toc3','toca1','toca2','toca3','mt1','mt2','mt3','mt4','imt1','imt2','imt3' )

RELATED_BOOKS = ( ('SA1','SA2'), ('KI1','KI2'), ('CH1','CH2'), ('CO1','CO2'), ('TH1','TH2'), ('TI1','TI2'),
                  ('PE1','PE2'), ('JN1','JN2','JN3'), ('MA1','MA2','MA3','MA4'), )

# A word is anything that isn't a number, space, or punctuation (Indic vowel signs, etc. aren't matched by \w)
WORD_PATTERN = r'''[^\d\s:;,.()\[\]{}<>⟨⟩–—―−\-…!?"“”‘«»&/*+=|\\¦·]+'''
DASHES = '-–—―−‐‑'
REFERENCE_TOKEN_RE = re.compile( rf'(?P<num>\d+)(?P<suffix>[a-e](?![^\W\d_]))?|(?P<word>{WORD_PATTERN})|(?P<dash>\s*[{DASHES}]\s*)|(?P<sep>\s*[:.,;]\s*)|(?P<space>\s+)|(?P<other>.)' )
ROMAN_NUMERAL_RE = re.compile( r'(?=[ivxlc])(c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})' )
FIELD_MARKER_RE = re.compile( r'\\(\+?[a-z][a-z0-9-]*)(\*?) ?' )

# Words that mean a chapter in the current book, e.g., Kap. 3,19
CHAPTER_WORDS = { 'ch','chs','chap','chaps','chapter','chapters','kap','kapitel','cap','chapitre','chapitres','capitulo','capitulos' }
# Words that mean the current book (or chapter or verse), rather than the name of a book
CURRENT_BOOK_WORDS = CHAPTER_WORDS | { 'v','vv','vs','vss','ver','verse','verses','cf','see','and','also','with','und','et','y','voir','ver','compare','siehe','vease','veanse','above','below' }


def normaliseName( name:str ) -> str:
    """ Ignore the case, spaces, periods, and (only for the Latin script) accents in book names, e.g., '1 Sam.' -> '1sam' """
    name = re.sub( r'[\s.\u200b-\u200f\u2060]+', '', unicodedata.normalize( 'NFC', name ) ).casefold()
    withoutAccents = removeAccents( name )
    return withoutAccents if withoutAccents.isascii() else name

def removeAccents( text:str ) -> str:
    return ''.join( char for char in unicodedata.normalize( 'NFD', text ) if not unicodedata.combining( char ) )

def removeInvisible( text:str ) -> str:
    return re.sub( '[\u200b-\u200f\u2060\ufeff]', '', unicodedata.normalize( 'NFC', text ) )

def isAbbreviation( shortName:str, longName:str ) -> bool:
    """ Are the letters of the short name all in the long one (in order, and with the same first letter or number), e.g., mt and matthew? """
    if shortName[:1]!=longName[:1] or (shortName[:1].isdigit() and shortName[1:2]!=longName[1:2]): return False
    letters = iter( longName )
    return all( letter in letters for letter in shortName )

def fromRomanNumeral( text:str ) -> int|None:
    if not ROMAN_NUMERAL_RE.fullmatch( text ): return None
    values = { 'i':1, 'v':5, 'x':10, 'l':50, 'c':100 }
    numbers = [values[char] for char in text]
    return sum( -n if n < max( numbers[j:] ) else n for j,n in enumerate( numbers ) )

def plural( count:int, singular:str, pluralForm:str|None=None ) -> str:
    return f"{count:,} {singular if count==1 else (pluralForm or f'{singular}s')}"


@dataclass
class CheckSection:
    """ The results of one kind of check. """
    title: str
    description: str
    problems: list[tuple[str,str]] = field( default_factory=list ) # (place, message)
    notes: list[str] = field( default_factory=list ) # Other information that's not a problem
    tables: list[tuple[str,list[str],list[list[str]]]] = field( default_factory=list ) # (heading, column headings, rows)

    def addProblem( self, place:str, message:str ) -> None: self.problems.append( (place,message) )


LINK_START_RE = re.compile( r'\\\+?jmp ' )
LINK_END_RE = re.compile( r'\\\+?jmp\*' )
ATTRIBUTES_RE = re.compile( r'(?:\s*[A-Za-z][\w-]*\s*=\s*"[^"]*")+\s*' ) # What they should look like
ATTRIBUTE_RE = re.compile( r'([A-Za-z][\w-]*)\s*=\s*"([^"]*)"' )


@dataclass
class Link:
    """ One link, e.g., \\jmp Song 25|link-href="https://…"\\jmp* """
    text: str
    target: str # Might be an id if it’s only something to link to
    problems: list[str]


def findLinks( text:str ) -> list[Link]:
    """
    Find all the \\jmp links in some USFM text (including any notes), along with anything that's wrong with each one.
    """
    links = []
    starts = list( LINK_START_RE.finditer( text ) )
    for j,start in enumerate( starts ):
        problems = []
        content = text[start.end() : starts[j+1].start() if j+1 < len(starts) else len(text)]
        if endMatch := LINK_END_RE.search( content ): content = content[:endMatch.start()]
        else:
            problems.append( 'isn’t closed with \\jmp*' )
            content = re.split( r'\\f\*|\\x\*', content )[0] # It can't go past the end of a note
        content = re.sub( r'\|[^\\|]*(?=\\\+[a-z]+\d?\*)', '', content ) # Remove the attributes of any nested fields
        linkText, _separator, attributes = content.partition( '|' )
        linkText = re.sub( r'\\\+?[a-z]+\d?(?:\*| )|¦\d+(?:\+\d+)*', '', linkText ).strip()
        attributes = attributes.strip()

        target, isAnchor, isReadable = '', False, True
        if re.match( r'[A-Za-z][\w-]*\s*=', attributes ):
            values = dict( ATTRIBUTE_RE.findall( attributes ) )
            if endMatch and not ATTRIBUTES_RE.fullmatch( attributes ):
                problems.append( 'has attributes that aren’t formatted correctly (maybe a missing quote mark)' )
                target, isReadable = attributes, False # So that they can see what's wrong
            elif 'link-href' in values: target = values['link-href'].strip()
            elif 'link-id' in values: target, isAnchor = values['link-id'].strip(), True # It’s not a link, but something to link to
        else: target = attributes # link-href is the default attribute

        if not linkText and not isAnchor: problems.append( 'doesn’t have any text to click on' )
        if not target: problems.append( 'doesn’t have a target (link-href)' )
        elif isReadable:
            if re.match( r'(?:https?|mailto)\b', target, re.IGNORECASE ) and not re.match( r'https?://[^/\s]|mailto:[^/\s]', target, re.IGNORECASE ):
                problems.append( 'has a target that doesn’t start correctly' )
            elif re.match( r'(?:[\w-]+\.)+[A-Za-z]{2,}(?:/|$)', target ): problems.append( 'has a target that doesn’t start with https://' )
            elif re.match( r'https?:', target, re.IGNORECASE ) and re.search( r'\s', target ): problems.append( 'has a space in its target' )
        links.append( Link( linkText, target, problems ) )
    return links
# end of findLinks


@dataclass
class FilledOptions:
    """
    Which parts the translators say have all of their planned verses filled/drafted/completed (None means that we don't know, which is the same as not filled).
        (This is only about whether the verses have some text, not about whether the translation has been checked or published.)

    If the NT or OT is filled, we expect all the books to be there.
    The deuterocanon has different books in different traditions, so we can't tell if any of those are missing.
    """
    nt: bool|None = None
    ot: bool|None = None
    dc: bool|None = None
    all: bool|None = None # All the submitted books (but there might be other books still to come)
    originalOrLiteral: bool|None = None # The text is in the original languages or is a literal translation, so it shouldn't have pronouns instead of names

    def isFilled( self, BBB:str ) -> bool:
        return bool( self.all or (self.nt and bos_books_codes_py.is_new_testament_nr( BBB )) or (self.ot and bos_books_codes_py.is_old_testament_nr( BBB ))
                    or (self.dc and isDeuterocanonicalBook( BBB )) )


@dataclass
class Reference:
    """ One reference, e.g., Gen 1:2-3 or Gen 1:31–2:3 or Gen 1 """
    BBB: str
    C: int
    V: int|None
    endC: int
    endV: int|None
    text: str # As it is in the source
    name: str|None # The book name that was used (if any)


@dataclass
class ReferenceField:
    """ Some text that contains references """
    BBB: str
    C: str
    V: str
    marker: str
    text: str
    strictFlag: bool # Set if the field should only contain references

    @property
    def place( self ) -> str: return makePlace( self.BBB, self.C, self.V )


def makePlace( BBB:str, C:str, V:str ) -> str:
    name = bos_books_codes_py.get_english_name_nr( BBB ) or BBB
    if C not in ('-1','0'): return f'{name} {C}:{V}'
    return f'{name} introduction' if bos_books_codes_py.is_chapter_verse_book( BBB ) else name # e.g., Glossary
# end of makePlace


def getPosition( C:str, V:str ) -> tuple[int,int,str]|None:
    """
    Returns the chapter number, the (first) verse number, and any letter for part of the verse, e.g., (29,14,'b')
        or None if it’s not in a chapter.
    """
    match = re.match( r'(\d+)([a-z]?)', V )
    return (int(C),int(match[1]),match[2]) if C.isdigit() and C!='0' and match else None
# end of getPosition


def isDeuterocanonicalBook( BBB:str ) -> bool:
    """ Includes books like 3 Maccabees and Greek Daniel that are only used in some traditions, but not front matter, etc. """
    return bos_books_codes_py.is_deuterocanon_nr( BBB ) or (bos_books_codes_py.is_chapter_verse_book( BBB )
            and not bos_books_codes_py.is_old_testament_nr( BBB ) and not bos_books_codes_py.is_new_testament_nr( BBB ))
# end of isDeuterocanonicalBook

def summariseNumbers( numbers:list[int] ) -> str:
    """ e.g., [1,2,3,5] -> 1-3, 5 """
    ranges:list[list[int]] = []
    for number in sorted( numbers ):
        if ranges and ranges[-1][1]==number-1: ranges[-1][1] = number
        else: ranges.append( [number,number] )
    return ', '.join( str(start) if start==end else f'{start}-{end}' for start,end in ranges )
# end of summariseNumbers

def summariseVerses( verses:list[tuple[int,int]] ) -> str:
    """ e.g., [(1,2),(1,3),(1,4),(2,6)] -> 1:2-4, 2:6 """
    ranges:list[list[int]] = [] # C, startV, endV
    for C,V in sorted( verses ):
        if ranges and ranges[-1][0]==C and ranges[-1][2]==V-1: ranges[-1][2] = V
        else: ranges.append( [C,V,V] )
    return ', '.join( f'{C}:{startV}' + (f'-{endV}' if endV>startV else '') for C,startV,endV in ranges )
# end of summariseVerses


class VersificationFinder:
    """ The number of verses that we'd expect in each chapter depends on the tradition, so compare a book with all of the versification systems. """
    def __init__( self ) -> None:
        systems = BibleVersificationSystems().loadData()
        self.systems = { name:systems.getVersificationSystem( name ) for name in systems.getAvailableVersificationSystemNames() if name not in PLACEHOLDER_SYSTEMS }
        self.cache:dict[str,dict[str,tuple[list[int],set[tuple[int,int]]]]] = {}

    def getSchemes( self, BBB:str ) -> dict[str,tuple[list[int],set[tuple[int,int]]]]:
        """ Returns the number of verses in each chapter, and the verses that are left out, for each system that has this book. """
        if BBB not in self.cache:
            self.cache[BBB] = {}
            for name,system in self.systems.items():
                if BBB not in system['CV']: continue # Doesn't have this book
                numVerses = [int(number) for C,number in system['CV'][BBB].items() if C.isdigit()] # Skips numChapters
                omittedVerses = { (int(C),int(V)) for C,V in system['omitted'].get( BBB, [] ) }
                self.cache[BBB][name] = (numVerses,omittedVerses)
        return self.cache[BBB]

    def getOmittedVerses( self, BBB:str ) -> set[tuple[int,int]]:
        """ Returns the verses that are left out in at least three of the systems, e.g., Mat 17:21
                (because a verse that's only listed for one system might just be part of a verse bridge).
            Ignores the Hebrew books, where these are always verses that some Bibles have joined or put in a different order. """
        if bos_books_codes_py.is_old_testament_nr( BBB ): return set()
        counts = Counter( CV for _numVerses,omittedVerses in self.getSchemes( BBB ).values() for CV in omittedVerses )
        return { CV for CV,count in counts.items() if count >= 3 }

    def mightExist( self, BBB:str, C:int, V:int|None ) -> bool:
        """ Is there any system that has this chapter and verse? """
        schemes = self.getSchemes( BBB )
        return not schemes or any( 1 <= C <= len(numVerses) and (V is None or V <= numVerses[C-1]) for numVerses,_omittedVerses in schemes.values() )

    def isPossibleChapterEnd( self, BBB:str, C:int, V:int ) -> bool:
        """ Is this the last verse of the chapter in any of the systems? """
        return any( 1 <= C <= len(numVerses) and numVerses[C-1]==V for numVerses,_omittedVerses in self.getSchemes( BBB ).values() )

    def findMissingVerses( self, BBB:str, verses:dict[int,set[int]] ) -> tuple[list[int],list[tuple[int,int]],int]|None:
        """
        Returns the missing chapters, the missing verses in the other chapters, and the expected number of verses,
                according to the system that's closest to what we have,
            or None if we don't have any information about this book.
        """
        best = None
        for numVerses,_omittedVerses in self.getSchemes( BBB ).values():
            missingChapters = [C for C in range( 1, len(numVerses)+1 ) if not verses.get( C )]
            missingVerses = [(C,V) for C,number in enumerate( numVerses, start=1 ) if verses.get( C ) for V in range( 1, number+1 ) if V not in verses[C]]
            extraCount = sum( 1 for C,Vs in verses.items() for V in Vs if V > (numVerses[C-1] if 1 <= C <= len(numVerses) else 0) )
            difference = sum( numVerses[C-1] for C in missingChapters ) + len(missingVerses) + extraCount
            if best is None or difference < best[0]: best = (difference, missingChapters, missingVerses, sum(numVerses))
        return best[1:] if best else None
# end of class VersificationFinder


class BookNameFinder:
    """
    Works out what book is meant by a book name or abbreviation in a reference.

    An abbreviation might fit more than one book (e.g., Ph or Mc), so find() returns ?name if it's not certain,
        and then chooseBooks() uses the chapter and verse numbers of all the references that use it to decide which one it is.
    """
    def __init__( self, bible ) -> None:
        self.exactNames:dict[str,str] = {}
        ambiguousNames = set()
        self.shortNames:dict[str,str] = {} # Not the long titles, which might all start with something like 'The epistle of Paul to'
        for BBB,bookObject in bible.books.items():
            names = { bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ) or '' }
            for entry in bookObject._processedLines:
                marker = entry.getMarker()
                if marker == 'c': break
                if marker in ('h','toc1','toc2','toc3','toca1','toca2','toca3','mt1'): names.add( entry.getCleanText() )
                if marker in ('h','toc2','toc3','toca2','toca3') and (shortName := normaliseName( entry.getCleanText() )): self.shortNames[shortName] = BBB
            for name in map( normaliseName, names ):
                if not name: continue
                if self.exactNames.setdefault( name, BBB ) != BBB: ambiguousNames.add( name )
        for name in ambiguousNames: del self.exactNames[name]; self.shortNames.pop( name, None ) # e.g., if every file had the same title
        self.likelyBooks:dict[str,set[str]] = {} # For each uncertain name, the books that it probably is
        self.englishBooks:dict[str,str] = {} # The uncertain names that are also in English
        self.booksInBible = set( bible.books )
        self.cache:dict[str,str|None] = {}

    def find( self, name:str ) -> str|None:
        """ Returns the BBB, or ?name if we're not certain, or None if it doesn't look like the name of a book. """
        key = normaliseName( name )
        if key not in self.cache: self.cache[key] = self.__find( name, key )
        return self.cache[key]

    def __find( self, name:str, key:str ) -> str|None:
        letters = key.lstrip( '0123456789' )
        if not letters: return None
        if key in self.exactNames: return self.exactNames[key]
        possibleBooks = { BBB for shortName,BBB in (self.shortNames or self.exactNames).items() if shortName.startswith( key ) }
        englishBBB = None
        if key.isascii() and len(letters) > 1: # Books that aren't in this Bible, or abbreviations that miss out letters, e.g., Mt or Jn
            englishBBB = bos_books_codes_py.english_name_to_bos_book_code( re.sub( r'^(\d)\s*', r'\1 ', name.replace( '.', '' ).strip() ) )
        if len(letters) > 2: # Short ones are often not what you'd expect in another language, e.g., Mc isn't Micah in French
            if englishBBB and not possibleBooks - {englishBBB}: return englishBBB
            if len(possibleBooks)==1 and not englishBBB: return next( iter( possibleBooks ) )
        if englishBBB: self.englishBooks[key] = englishBBB
        self.likelyBooks[key] = possibleBooks | ({englishBBB} if englishBBB else set())
        return f'?{key}'

    def chooseBooks( self, references:list[Reference], isOkFunction ) -> dict[str,str]:
        """ Choose the books for the uncertain names. Returns a dictionary for the ones that we can work out. """
        namedReferences = defaultdict( set )
        for reference in references:
            if reference.BBB[0] == '?': namedReferences[reference.BBB].add( (reference.C,reference.V,reference.endC,reference.endV) )
        chosen:dict[str,str] = {}
        for uncertainName,itsReferences in namedReferences.items():
            key = uncertainName[1:]
            likelyBooks = self.likelyBooks[key]
            def getScore( BBB:str ) -> float: return sum( isOkFunction( BBB, *each ) for each in itsReferences ) / len(itsReferences)
            scores = { BBB:getScore( BBB ) for BBB in likelyBooks }
            if len(itsReferences) >= 5 and max( scores.values(), default=0 ) < 0.9: # Then there's enough to also consider books that it's less likely to be
                for shortName,BBB in self.shortNames.items(): # (We don't always do this because nearly all references would fit a long book)
                    if BBB not in scores and isAbbreviation( key, shortName ): scores[BBB] = getScore( BBB )
            if not scores: continue
            if likelyBooks.isdisjoint( self.booksInBible ) and len(likelyBooks)==1 and max( scores.values() ) < 0.9: # We can't check it
                chosen[uncertainName] = next( iter( likelyBooks ) )
                continue
            bestScore = max( scores.values() )
            bestBooks = [BBB for BBB,score in scores.items() if score==bestScore]
            if len(bestBooks) > 1: bestBooks = [BBB for BBB in bestBooks if BBB in likelyBooks]
            if len(bestBooks) > 1 and self.englishBooks.get( key ) in bestBooks: bestBooks = [self.englishBooks[key]] # e.g., Daniel and Greek Daniel
            if len(bestBooks)==1 and (bestScore > 0.9 or (len(scores)==1 and (bestScore >= 0.5 or len(itsReferences) < 3))): chosen[uncertainName] = bestBooks[0]
        return chosen
# end of class BookNameFinder


class ReferenceParser:
    """
    Finds the references in a text field.

    It has to handle many styles, e.g., 'Gen. 1:2,4-5; 6:7', '1 S 16:17. 1 Ch 28:9; 29:17.', 'Kap. 3,19.21.23; 7,35',
        'Ezra iv. 7', 'Ésaïe 56 :7', 'Gen. 1. 9.', 'उत्प. 27:36', and '15:1–21:34'.
    """
    def __init__( self, nameFinder:BookNameFinder, singleChapterBooks:set[str] ) -> None:
        self.nameFinder, self.singleChapterBooks = nameFinder, singleChapterBooks
        self.chapterVerseSeparator, self.romanFlag = ':', False

    def setStyle( self, texts:list[str] ) -> None:
        """ Find what's usually used between the chapter and the verse. """
        counts = Counter()
        romanCount = 0
        for text in texts:
            for separator in re.findall( r'\d\s?([:.,])\s?(?=\d)', text ): counts[separator] += 1
            romanCount += len( re.findall( r'\b[ivxlc]+\. ?\d', text ) )
        self.romanFlag = romanCount > sum( counts.values() ) / 2
        # A comma or period is also used between verses, so any reasonable number of colons is more significant
        if counts[':'] * 5 >= counts['.'] and counts[':'] * 5 >= counts[',']: self.chapterVerseSeparator = ':'
        else: self.chapterVerseSeparator = '.' if counts['.'] >= counts[','] else ','

    def parse( self, referenceField:ReferenceField ) -> list[Reference]:
        text = referenceField.text
        tokens = [(match.lastgroup if match.lastgroup!='suffix' else 'num', match) for match in REFERENCE_TOKEN_RE.finditer( text )]
        kinds = [kind for kind,_match in tokens]
        references:list[Reference] = []
        BBB, name = referenceField.BBB, None # Assume it's the current book until we find a name
        C:int|None = None # The chapter that a following bare verse number belongs to
        ix = 0

        def isNumber( j:int ) -> bool: return j < len(tokens) and kinds[j]=='num'
        def isChapterVerseSeparator( j:int, laterInList:bool=False ) -> bool:
            """ Is this what separates the chapter from the verse? """
            if j+1 >= len(tokens) or kinds[j]!='sep' or kinds[j+1]!='num': return False
            separator = tokens[j][1].group().strip()
            if separator == ':': return True
            if separator == ';': return False
            if separator == self.chapterVerseSeparator: return True
            # Allow for one that's the wrong style, e.g., 12.13 when the others are all 12:13
            return separator=='.' and self.chapterVerseSeparator==':' and not laterInList and not tokens[j][1].group()[-1].isspace() \
                    and not (j+3 < len(tokens) and tokens[j+2][1].group().strip()==':' and kinds[j+3]=='num')

        while ix < len(tokens):
            kind, match = tokens[ix]

            # Look for a book name, which might start with a number and have several words
            nameStart = ix if kind=='word' else None
            if kind=='num' and len(match['num'])==1 and match['num'] in '12345':
                j = ix + 1
                while j < len(tokens) and (kinds[j]=='space' or tokens[j][1].group().strip()=='.'): j += 1
                if j < len(tokens) and kinds[j]=='word':
                    foundBBB = self.nameFinder.find( match['num'] + tokens[j][1].group() )
                    if j==ix+1 or (C is None and name is None): nameStart = ix # but not the 1 in Ge 1. Ps 2:3
                    elif not any( tokens[k][1].group().strip()=='.' for k in range( ix, j ) ): # e.g., 5:8. 1 Jn 3:2
                        if foundBBB: nameStart = ix
                    elif foundBBB and foundBBB[0]!='?' and self.__getPrevious( tokens, kinds, ix )==';': nameStart = ix # e.g., 3,5; 2. Mose 4,5 but not 25:3, 4. Ap 1:2
            if nameStart is not None:
                roman = fromRomanNumeral( match.group() ) if self.romanFlag and kind=='word' and name else None
                if roman and ix+2 < len(tokens) and kinds[ix+1]=='sep' and kinds[ix+2]=='num': # e.g., Ezra iv. 7
                    ix = self.__finish( references, tokens, kinds, ix, ix, BBB, name, roman, int(tokens[ix+2][1]['num']), ix+3, text )
                    C = roman
                    continue
                wordEnds = [] # Possible ends of the name
                j = nameStart + 1 if kind=='num' else nameStart
                while j < len(tokens) and len(wordEnds) < 6:
                    if kinds[j] == 'word': wordEnds.append( j+1 )
                    elif not (kinds[j]=='space' or tokens[j][1].group().strip() in ('.','-') ): break
                    j += 1
                possibleNames = [(end,text[match.start():tokens[end-1][1].end()].strip()) for end in wordEnds]
                for end,possibleName in reversed( possibleNames ): # Prefer the longest name that we're certain about
                    foundBBB = self.nameFinder.find( possibleName )
                    if foundBBB and foundBBB[0]!='?' and normaliseName( possibleName ) not in CURRENT_BOOK_WORDS: break
                else: foundBBB = None
                if foundBBB is None and possibleNames: # Then it must be the word(s) right before the number
                    end, possibleName = possibleNames[-1]
                    if kind=='word' and len(possibleNames) > 1: # e.g., See Mt 5:8 -- start again from the last word
                        lastWordIx = end - 1
                        while kinds[lastWordIx]!='word': lastWordIx -= 1
                        ix = lastWordIx
                        if ix >= 2 and kinds[ix-1] in ('space','sep') and kinds[ix-2]=='num' and nameStart <= ix-2: ix -= 2
                        if ix > nameStart: continue
                    j = end
                    while j < len(tokens) and (kinds[j]=='space' or tokens[j][1].group().strip()=='.'): j += 1
                    word = possibleName.lstrip( '0123456789. ' )
                    if normaliseName( possibleName ) in CURRENT_BOOK_WORDS:
                        if normaliseName( possibleName ).startswith( 'v' ): # Verse numbers without any chapter, e.g., V. 4-7:
                            while j < len(tokens) and (kinds[j] in ('num','dash','space') or tokens[j][1].group().strip()==','): j += 1
                            if j < len(tokens) and tokens[j][1].group().strip()==':': j += 1
                            end = j
                    elif isNumber( j ) and not word[:1].islower(): foundBBB = self.nameFinder.find( possibleName )
                    if foundBBB is None: ix = max( end, ix+1 ); continue
                if foundBBB is None: ix += 1; continue
                BBB, name, C = foundBBB, possibleName, None
                ix = end
                continue

            if kind == 'num':
                number = int( match['num'] )
                previous = self.__getPrevious( tokens, kinds, ix )
                if isChapterVerseSeparator( ix+1, laterInList=C is not None and previous==self.__verseListSeparator() ):
                    C = number
                    ix = self.__finish( references, tokens, kinds, ix, ix, BBB, name, C, int(tokens[ix+2][1]['num']), ix+3, text )
                    if references[-1].endC != C: C = references[-1].endC
                elif C is not None and previous and previous in ',.' : # Another verse in the same chapter
                    ix = self.__finish( references, tokens, kinds, ix, ix, BBB, name, C, number, ix+1, text )
                elif name and (C is None or previous==';'): # An entire chapter (or a verse in a book that doesn't have chapters)
                    if BBB in self.singleChapterBooks: ix = self.__finish( references, tokens, kinds, ix, ix, BBB, name, 1, number, ix+1, text )
                    elif C is None:
                        endIx, endNumber = ix+1, number
                        if ix+2 < len(tokens) and kinds[ix+1]=='dash' and kinds[ix+2]=='num':
                            endIx, endNumber = ix+3, int( tokens[ix+2][1]['num'] )
                            if isChapterVerseSeparator( ix+3 ): endIx = ix+5
                        references.append( Reference( BBB, number, None, endNumber, None, text[match.start():tokens[endIx-1][1].end()], name ) )
                        ix = endIx
                    else: ix += 1 # Something like 5:3; 8 could be a chapter or a verse
                else: ix += 1
                continue
            ix += 1
        return references

    def __getPrevious( self, tokens, kinds, ix:int ) -> str: return next( (tokens[j][1].group().strip() for j in range( ix-1, -1, -1 ) if kinds[j]!='space'), '' )

    def __verseListSeparator( self ) -> str: return '.' if self.chapterVerseSeparator==',' else ','

    def __finish( self, references, tokens, kinds, startIx:int, _ix:int, BBB:str, name:str|None, C:int, V:int, ix:int, text:str ) -> int:
        """ We have the chapter and verse, so get the end of any range, save the reference, and return the next index. """
        endC, endV = C, V
        if ix+1 < len(tokens) and kinds[ix]=='dash' and kinds[ix+1]=='num':
            endV = int( tokens[ix+1][1]['num'] )
            ix += 2
            if ix+1 < len(tokens) and kinds[ix]=='sep' and kinds[ix+1]=='num' \
            and (tokens[ix][1].group().strip() in (':',self.chapterVerseSeparator) or (tokens[ix][1].group()=='.' and self.chapterVerseSeparator==':')): # e.g., 1:57–2.4
                endC, endV = endV, int( tokens[ix+1][1]['num'] )
                ix += 2
        references.append( Reference( BBB, C, V, endC, endV, text[tokens[startIx][1].start():tokens[ix-1][1].end()], name ) )
        return ix
# end of class ReferenceParser


class ExtensiveBibleChecker:
    """
    Call run() to do all the checks.
    """
    def __init__( self, bible, filledOptions:FilledOptions|None=None ) -> None:
        self.bible = bible
        self.filledOptions = filledOptions or FilledOptions()
        self.versificationFinder = VersificationFinder()
        self.verseContents:dict[str,dict[tuple[int,int],str]] = {} # 'text', 'note' (if there's only a footnote), or '' for each verse
        self.verses:dict[str,dict[int,set[int]]] = {} # The verses that are in each chapter of each book
        self.incompleteBooks:set[str] = set() # Have missing chapters or verses because it's a translation that's in progress
        self.referenceFields:list[ReferenceField] = []
        self.origins:dict[str,list[tuple[str,str,str,str]]] = { 'fr':[], 'xo':[] } # BBB,C,V,origin
        self.missingOrigins:dict[str,list[tuple[str,str,str]]] = { 'fr':[], 'xo':[] } # BBB,C,V
        self.headings:dict[str,list[tuple[str,str,str,str,int]]] = defaultdict( list ) # C,V,marker,text,level
        self.majorHeadings:dict[str,list[list[str]]] = defaultdict( list ) # C,V,marker,text,references
        self.headers:dict[str,dict[str,str]] = {}
        self.sourceMarkers:dict[tuple[str,str],str] = {}
        self.textLines:list[tuple[str,str,str,str]] = [] # BBB,C,V,text
        self.psalmTitles:list[tuple[str,str,str]] = [] # BBB,C,text
        self.nameDifferences:list = [] # The ones that we've listed
        self.links:list[tuple[str,str,str,Link]] = [] # BBB,C,V,link

    def run( self ) -> list[CheckSection]:
        self.__collect()
        return [ self.checkCompleteness(), self.checkOrigins(), *self.checkReferences(), self.checkHeaders(), self.checkNames(), self.listHeadings(), self.listMajorHeadings(), self.listLinks() ]

    def __collect( self ) -> None:
        """ Go through the whole Bible once and save everything that we need. """
        for BBB,bookObject in self.bible.books.items():
            C, V = '-1', '0'
            verses:dict[int,set[int]] = defaultdict( set )
            contents:dict[tuple[int,int],str] = {}
            currentVerses:list[tuple[int,int]] = []
            self.verseContents[BBB] = contents
            headers = self.headers[BBB] = {}
            previousMarker = '' # Used to match major references with their heading
            for entry in bookObject._processedLines:
                marker = entry.getMarker()
                if marker == 'c':
                    C, V = entry.getCleanText().split( ' ', 1 )[0], '0'
                    if C.isdigit(): verses[int(C)] # Creates an empty set
                    currentVerses = []
                    continue
                if marker in ('v','v='): # v= gives the number of the verse after a heading
                    V = entry.getCleanText()
                    if marker=='v' and C.isdigit():
                        numbers = [int(number) for number in re.findall( r'\d+', V )]
                        if numbers and 0 <= numbers[-1]-numbers[0] < 200:
                            verses[int(C)].update( range( numbers[0], numbers[-1]+1 ) )
                            currentVerses = [(int(C),number) for number in range( numbers[0], numbers[-1]+1 )] # All the verses in a bridge have the same text
                            for CV in currentVerses: contents.setdefault( CV, '' )
                    continue
                if marker[0]=='¬' or entry.isAdded(): continue
                text = entry.getCleanText()
                sourceMarker = entry.getOriginalMarker()
                if BibleOrgSysGlobals.isAlternativeMarker( marker ): continue # e.g., zalt_s1 isn't displayed
                if marker != 'rem' and 'jmp ' in (originalText := entry.getOriginalText() or ''): # which still has the notes in it
                    self.links += [(BBB,C,V,link) for link in findLinks( originalText )]
                if currentVerses and marker not in ('s1','s2','s3','s4','rem','sts','cp','vp#','cl','cd') and marker not in REFERENCE_LINE_MARKERS:
                    if any( char.isalpha() for char in text ): content = 'text' # but not just dots or underlines, etc.
                    else: content = 'note' if any( extra.getType() in ('fn','en') for extra in entry.getExtras() or [] ) else ''
                    for CV in currentVerses:
                        if content=='text' or not contents[CV]: contents[CV] = content
                if marker[:2] == 'ms': self.majorHeadings[BBB].append( [C,V,sourceMarker,text,''] )
                elif marker[:2] == 'mr':
                    if previousMarker[:2] not in ('ms','mr'): self.majorHeadings[BBB].append( [C,V,sourceMarker,'',''] ) # There's no heading with it
                    self.majorHeadings[BBB][-1][4] = f'{self.majorHeadings[BBB][-1][4]} {text}'.strip()
                previousMarker = marker
                if marker in HEADER_MARKERS and C=='-1':
                    headers[marker] = f'{headers[marker]} {text}' if marker in headers else text
                    self.sourceMarkers[(BBB,marker)] = sourceMarker
                elif marker in ('s1','s2','s3','s4'): self.headings[BBB].append( (C,V,sourceMarker,text,int(marker[1])) )
                elif marker in REFERENCE_LINE_MARKERS:
                    self.referenceFields.append( ReferenceField( BBB, C, V, sourceMarker, text, True ) )
                elif marker in ('v~','p~','c~'):
                    self.textLines.append( (BBB,C,V,text) )
                elif marker == 'd': self.psalmTitles.append( (BBB,C,text) )
                adjustedText = entry.getAdjustedText()
                if '\\xt' in adjustedText or '\\rq' in adjustedText or '\\ior' in adjustedText: self.__collectFields( BBB, C, V, adjustedText, None )
                for extra in entry.getExtras() or []:
                    extraType = extra.getType()
                    if extraType in ('fn','en','xr'): self.__collectFields( BBB, C, V, extra.getText(), 'xo' if extraType=='xr' else 'fr' )
            self.verses[BBB] = dict( verses )
    # end of ExtensiveBibleChecker.__collect

    def __collectFields( self, BBB:str, C:str, V:str, text:str, originMarker:str|None ) -> None:
        """ Find any origin and references in a note (or in the text if originMarker is None). """
        fields:list[list[str]] = [] # marker, text
        lastIndex, openMarker = 0, ''
        for match in FIELD_MARKER_RE.finditer( text ):
            marker = match[1].lstrip( '+' )
            isField = marker in REFERENCE_NOTE_MARKERS or marker in NOTE_TEXT_MARKERS or marker in ('fr','xo','ior') or marker[:2] in ('xk','xq','fk','fl','fw','fp')
            fields.append( [openMarker, text[lastIndex:match.start()]] )
            lastIndex = match.end()
            if isField: openMarker = '' if match[2] else marker
            # else it's just formatting, e.g., \it ...\it*
        fields.append( [openMarker, text[lastIndex:]] )
        joinedFields:list[list[str]] = []
        for marker,fieldText in fields:
            fieldText = re.sub( r'\|[^\\|]*$', '', fieldText ) # Remove any attributes
            if joinedFields and joinedFields[-1][0]==marker: joinedFields[-1][1] += fieldText
            else: joinedFields.append( [marker,fieldText] )

        origin = ''
        for marker,fieldText in joinedFields:
            if marker and marker==originMarker: origin = origin or fieldText.strip()
            elif marker in REFERENCE_NOTE_MARKERS or marker=='ior': self.referenceFields.append( ReferenceField( BBB, C, V, marker, fieldText.strip(), True ) )
            elif marker in NOTE_TEXT_MARKERS and re.search( r'\d', fieldText ):
                self.referenceFields.append( ReferenceField( BBB, C, V, marker, fieldText.strip(), False ) )
        if originMarker and C.isdigit() and C!='0':
            if origin: self.origins[originMarker].append( (BBB,C,V,origin) )
            else: self.missingOrigins[originMarker].append( (BBB,C,V) )
    # end of ExtensiveBibleChecker.__collectFields


    def checkCompleteness( self ) -> CheckSection:
        """ Check that the filled books are complete, and give a summary of the others. """
        section = CheckSection( 'Completeness', 'Any books that are said to be filled/drafted/completed should have all of their chapters and verses, and they should all have some text.' )
        options = self.filledOptions
        filledParts = [description for flag,description in ((options.ot,'the Old Testament'),(options.nt,'the New Testament'),(options.dc,'the deuterocanonical books'),(options.all,'all the submitted books')) if flag]
        section.notes.append( f'We were told that all planned verses are filled/drafted/completed in: {", ".join( filledParts )}.' if filledParts
                                else 'We weren’t told that any books have all of their planned verses filled/drafted/completed, so any gaps are only listed as information.' )

        def showVerses( someVerses:list[tuple[int,int]] ) -> str:
            return summariseVerses( someVerses ) if len(someVerses) <= MAX_PLACES_SHOWN else f'{len(someVerses):,} verses'

        def isTestamentBook( BBB:str ) -> bool: return bos_books_codes_py.is_new_testament_nr( BBB ) or bos_books_codes_py.is_old_testament_nr( BBB )
        for flag,description,isInTestament in ((options.ot,'Old Testament',bos_books_codes_py.is_old_testament_nr),(options.nt,'New Testament',bos_books_codes_py.is_new_testament_nr)):
            testamentBooks = [BBB for BBB in bos_books_codes_py.get_all_bos_book_codes() if isInTestament( BBB )]
            missingBooks = [BBB for BBB in testamentBooks if BBB not in self.verses and not any( alternative in self.verses for alternative in ALTERNATIVE_BOOKS.get( BBB, () ) )]
            if 'NEH' in missingBooks and len(self.verses.get( 'EZR', () )) > 13: missingBooks.remove( 'NEH' ) # Ezra only has 10 chapters, so Nehemiah must be in there
            if flag:
                for BBB in missingBooks: section.addProblem( makeBookName( BBB ), 'This book is missing' )
            elif len(missingBooks) == len(testamentBooks): section.notes.append( f'There aren’t any {description} books.' )
            elif missingBooks: section.notes.append( f'{plural( len(missingBooks), f"{description} book" )} {"isn’t" if len(missingBooks)==1 else "aren’t"} here (yet): {", ".join( makeBookName( BBB ) for BBB in missingBooks )}.' )

        rows, omittedPlaces, renumberedPlaces = [], [], []
        for BBB,verses in self.verses.items():
            if not isTestamentBook( BBB ) and not isDeuterocanonicalBook( BBB ): continue # e.g., front matter
            isFilled = options.isFilled( BBB )
            result = self.versificationFinder.findMissingVerses( BBB, verses )
            missingChapters, missingVerses, expectedCount = result if result else ([],[],0)
            if BBB == 'ESG' and 'EST' in self.verses and verses and min( verses ) >= 10: # Only has the Greek additions to Esther
                missingChapters, missingVerses = [C for C in missingChapters if C >= 10], [(C,V) for C,V in missingVerses if C > 10]
            contents = self.verseContents[BBB]
            mayBeOmitted = self.versificationFinder.getOmittedVerses( BBB )
            emptyVerses = [CV for CV,content in contents.items() if not content and CV not in mayBeOmitted]
            noteOnlyVerses = [CV for CV,content in contents.items() if content=='note' and CV not in mayBeOmitted]
            omittedVerses = [CV for CV in missingVerses if CV in mayBeOmitted] + [CV for CV,content in contents.items() if content!='text' and CV in mayBeOmitted]
            missingVerses = [CV for CV in missingVerses if CV not in mayBeOmitted]
            # Many traditions have their chapter breaks in slightly different places, and some Bibles have a mixture of them
            #   (but it's only ever a few verses, so if there's more, the chapter is probably just not filled yet)
            missingCounts = Counter( C for C,_V in missingVerses )
            renumberedVerses = [(C,V) for C,V in missingVerses if missingCounts[C] <= 4 and V > max( verses[C] ) and self.versificationFinder.isPossibleChapterEnd( BBB, C, max( verses[C] ) )]
            missingVerses = [CV for CV in missingVerses if CV not in renumberedVerses]
            isIncomplete = bool( not verses or missingChapters or missingVerses or emptyVerses )
            if isIncomplete and not isFilled: omittedVerses, renumberedVerses = [], [] # Those details don't matter yet
            if renumberedVerses: renumberedPlaces.append( f'{makeBookName( BBB )} {summariseVerses( renumberedVerses )}' )
            if omittedVerses: omittedPlaces.append( f'{makeBookName( BBB )} {summariseVerses( omittedVerses )}' )
            if isFilled:
                name = makeBookName( BBB )
                if not verses: section.addProblem( name, 'This book doesn’t have any chapters' ); continue
                for C in missingChapters: section.addProblem( f'{name} {C}', 'This chapter is missing or doesn’t have any verses' )
                for C in sorted( { C for C,_V in missingVerses } ):
                    inChapter = [CV for CV in missingVerses if CV[0]==C]
                    lastV = max( verses[C] )
                    if len(inChapter) <= 4 and (atEnd := [CV for CV in inChapter if CV[1] > lastV]): # The numbering is often different there
                        section.addProblem( f'{name} {summariseVerses( atEnd )}', f'This chapter ends at verse {lastV}, but it goes to verse {atEnd[-1][1]} in similar Bibles, so please check that no text is missing (because the verses might just be numbered differently)' )
                        inChapter = [CV for CV in inChapter if CV not in atEnd]
                        if not inChapter: continue
                    section.addProblem( f'{name} {summariseVerses( inChapter )}', f'{"This verse is" if len(inChapter)==1 else "These verses are"} missing (or might be joined to another verse)' )
                for C in sorted( { C for C,_V in emptyVerses } ):
                    inChapter = [CV for CV in emptyVerses if CV[0]==C]
                    section.addProblem( f'{name} {summariseVerses( inChapter )}', f'{"This verse doesn’t" if len(inChapter)==1 else "These verses don’t"} have any text' )
                for CV in noteOnlyVerses: section.addProblem( f'{name} {summariseVerses( [CV] )}', 'This verse only has a footnote' )
            elif isIncomplete:
                self.incompleteBooks.add( BBB )
                numDone = sum( 1 for content in contents.values() if content=='text' )
                rows.append( [makeBookName( BBB ), f'{min( 99, numDone*100//expectedCount )}%' if expectedCount else '', summariseNumbers( missingChapters ), showVerses( missingVerses ), showVerses( emptyVerses )] )
        if omittedPlaces: section.notes.append( 'These verses are missing or don’t have any text, but many Bibles leave them out because they’re not in the oldest manuscripts, so that’s probably intentional: ' + '; '.join( omittedPlaces ) + '.' )
        if renumberedPlaces: section.notes.append( 'These verses would be at the end of a chapter, but some other Bibles don’t have them either because they number the verses differently, so please just check that no text is missing: ' + '; '.join( renumberedPlaces ) + '.' )
        if rows: section.tables.append( ('Books that seem to be incomplete', ['Book','Verses with text','Missing chapters','Other missing verses','Verses without text'], rows) )
        return section
    # end of ExtensiveBibleChecker.checkCompleteness


    def checkOrigins( self ) -> CheckSection:
        """ Check that all the notes have an origin and that it matches the verse that it's in. """
        section = CheckSection( 'Footnote and cross-reference origins', 'Every footnote (\\fr) and cross-reference (\\xo) origin should match the verse that it’s in.' )
        for BBB,bookObject in self.bible.books.items():
            for kind,originMarker,C,V,_lineMarker,origin,_noteText in checkNoteOrigins( bookObject._processedLines ):
                message = { 'Mismatch':'doesn’t match its verse', 'Unparseable':'isn’t a chapter and verse',
                            'RangeInNoteText':'should be the same range as in the note', 'UnusualRangeSeparator':'has an unusual dash character' }.get( kind, kind )
                section.addProblem( makePlace( BBB, C, V ), f'\\{originMarker} {origin} {message}' )
        for originMarker,description in (('fr','footnote'),('xo','cross-reference')):
            present, missing = self.origins[originMarker], self.missingOrigins[originMarker]
            if present: section.notes.append( f'Checked {plural( len(present), f"{description} origin" )}.' )
            if missing and len(missing) >= len(present): # It's obviously their style
                section.notes.append( f'{plural( len(missing), description )} {"doesn’t" if len(missing)==1 else "don’t"} have any \\{originMarker} origin.' )
            else:
                for BBB,C,V in missing: section.addProblem( makePlace( BBB, C, V ), f'This {description} doesn’t have any \\{originMarker} origin' )
        return section
    # end of ExtensiveBibleChecker.checkOrigins


    def checkReferences( self ) -> tuple[CheckSection,CheckSection]:
        """ Check that the verses exist, and that the references are all in the same format. """
        section = CheckSection( 'References to other verses', 'Every cross-reference, section reference, etc. should be to a chapter and verse that’s in this Bible.' )
        nameFinder = BookNameFinder( self.bible )
        singleChapterBooks = { BBB for BBB in bos_books_codes_py.get_all_bos_book_codes() if bos_books_codes_py.is_single_chapter_book( BBB ) } \
                                - { BBB for BBB,chapters in self.verses.items() if len(chapters) > 1 }
        parser = ReferenceParser( nameFinder, singleChapterBooks )
        strictFields = [referenceField for referenceField in self.referenceFields if referenceField.strictFlag]
        parser.setStyle( [referenceField.text for referenceField in strictFields]
                            or [origin for origins in self.origins.values() for _BBB,_C,_V,origin in origins] )

        found:list[tuple[ReferenceField,Reference]] = []
        uncertain:list[tuple[ReferenceField,Reference]] = [] # From ordinary text, so we can't be as sure about what they are
        for referenceField in strictFields:
            for reference in parser.parse( referenceField ): found.append( (referenceField,reference) )
        # If there's a comma after the chapter, then there's a period between separate verses, e.g., Kap. 3,19.21.23; 7,35
        moreSeparators, moreVerses = (r'[:.,]', r'(?:\.\d+(?![\d,]))*') if parser.chapterVerseSeparator==',' else (r'[:.]', '')
        looseRE = re.compile( rf'(?<![^\W\d_])(?:[1-5]\.? ?)?{WORD_PATTERN}\.? ?\d+ ?[:.,] ?\d+(?: ?[{DASHES}] ?\d+(?:{moreSeparators}\d+)?)?{moreVerses}'
                              rf'(?:; ?\d+{moreSeparators}\d+(?:[{DASHES}]\d+)?{moreVerses})*' )
        nameAtEndRE = re.compile( rf'((?:[1-5]\.? ?)?{WORD_PATTERN})[.,]* *$' )
        singleSeparator = r',' if parser.chapterVerseSeparator==',' else r'[:.]'
        for referenceField in self.referenceFields:
            if referenceField.strictFlag: continue
            for match in looseRE.finditer( referenceField.text ):
                text = match.group()
                name = re.match( rf'(?:[1-5]\.? ?)?{WORD_PATTERN}', text ).group()
                if re.search( r'[A-Z]{2,}:\s*$', referenceField.text[:match.start()] ): continue # e.g., KJB: Ps.30.5 is about some other version
                if not re.search( rf'\d ?{singleSeparator} ?\d', text ): continue
                if ':' not in text: text = re.sub( r'(\d)\. (?=\d)', r'\1.', text ) # e.g., Mich 7. 18
                currentBBB = referenceField.BBB
                isChapterWord = normaliseName( name ) in CHAPTER_WORDS
                if isChapterWord: # It's in this book unless there's a book name right before it, e.g., Jes., Kap. 3,19
                    if (match2 := nameAtEndRE.search( referenceField.text[:match.start()] )) \
                    and (namedBBB := nameFinder.find( match2[1] )) and namedBBB[0]!='?' and normaliseName( match2[1] ) not in CURRENT_BOOK_WORDS: currentBBB = namedBBB
                else:
                    BBB = nameFinder.find( name )
                    if not BBB or BBB[0]=='?': # Then it might just be an ordinary word, e.g., approximately 3.5 metres
                        word = name.lstrip( '12345. ' )
                        if BBB and len(word) > 1 and word[0].isupper() and normaliseName( name ) not in CURRENT_BOOK_WORDS \
                        and re.search( rf'\d{parser.chapterVerseSeparator if parser.chapterVerseSeparator!="." else "[.]"}[1-9]\d?(?!\d)', text ):
                            for reference in parser.parse( ReferenceField( referenceField.BBB, referenceField.C, referenceField.V, referenceField.marker, text, False ) ):
                                if reference.name and reference.BBB[0]=='?': uncertain.append( (referenceField,reference) )
                        continue
                for reference in parser.parse( ReferenceField( currentBBB, referenceField.C, referenceField.V, referenceField.marker, text, False ) ):
                    if reference.name or isChapterWord: found.append( (referenceField,reference) )

        chosenBooks = nameFinder.chooseBooks( [reference for _referenceField,reference in found+uncertain],
                                lambda BBB,C,V,endC,endV: self.__findProblem( Reference( BBB, C, V, endC, endV, '', None ) ) is None )
        checked:list[tuple[ReferenceField,Reference,str|None]] = []
        unknownNames:dict[str,list[ReferenceField]] = defaultdict( list )
        for referenceField,reference in uncertain:
            BBB = chosenBooks.get( reference.BBB )
            if BBB and self.__findProblem( Reference( BBB, reference.C, reference.V, reference.endC, reference.endV, '', None ) ) is None: found.append( (referenceField,reference) )
            else: unknownNames[reference.name].append( referenceField ) # It might not even be a reference
        for referenceField,reference in found:
            reference.BBB = chosenBooks.get( reference.BBB, reference.BBB )
            if reference.BBB[0] == '?': unknownNames[reference.name].append( referenceField )
            else: checked.append( (referenceField,reference,self.__findProblem( reference )) )

        missingBooks, incompleteCount, okCount = Counter(), 0, 0
        for referenceField,reference,problem in checked:
            if problem == 'noBook': missingBooks[reference.BBB] += 1
            elif problem == 'incomplete': incompleteCount += 1
            elif problem:
                text = reference.text
                if reference.V is not None and not re.match( r'\d+[a-e]?\s*[:.,]\s*\d', text ) and reference.C: text = f'{reference.C}:{text}' # e.g., for the 9 in 3:5,9
                section.addProblem( referenceField.place, f'\\{referenceField.marker} {f"{reference.name} " if reference.name else ""}{text}: {problem}' )
            else: okCount += 1
        section.notes.append( f'Found {plural( okCount, "reference" )} to chapters and verses that are in this Bible.' if found else 'No references to other verses were found.' )
        if missingBooks:
            section.notes.append( f'{plural( sum(missingBooks.values()), "reference" )} couldn’t be checked because the books aren’t in this Bible: '
                                  + ', '.join( f'{bos_books_codes_py.get_english_name_nr( BBB ) or BBB} ({count:,})' for BBB,count in missingBooks.most_common() ) + '.' )
        if incompleteCount: section.notes.append( f'{plural( incompleteCount, "reference" )} couldn’t be checked because those chapters or verses aren’t in this Bible (yet).' )
        if unknownNames:
            section.tables.append( ('Book names that weren’t recognised (so these references weren’t checked)', ['Name','Count','First places'],
                [ [name, f'{len(places):,}', ', '.join( dict.fromkeys( place.place for place in places[:3] ) )]
                    for name,places in sorted( unknownNames.items(), key=lambda item: -len(item[1]) ) ] ) )
        return section, self.__checkReferenceFormats( strictFields, checked, parser )
    # end of ExtensiveBibleChecker.checkReferences

    def __findProblem( self, reference:Reference ) -> str|None:
        """ Returns None if the reference is ok. """
        if not self.verses.get( reference.BBB ): return 'noBook'
        chapters = self.verses[reference.BBB]
        problem = self.__findChapterProblem( chapters, reference )
        if problem and problem!='the range is backwards' and reference.BBB in self.incompleteBooks \
        and self.versificationFinder.mightExist( reference.BBB, reference.C, reference.V ) and self.versificationFinder.mightExist( reference.BBB, reference.endC, reference.endV ):
            return 'incomplete' # It's probably just not translated yet
        return problem
    # end of ExtensiveBibleChecker.__findProblem

    def __findChapterProblem( self, chapters:dict[int,set[int]], reference:Reference ) -> str|None:
        def checkOne( C:int, V:int|None ) -> str|None:
            if C not in chapters: return f'there’s no chapter {C} (the last one is {max(chapters)})'
            if V is None or V==0 or V in chapters[C]: return None # Verse 0 is sometimes used for the title of a psalm
            lastV = max( chapters[C], default=0 )
            return f'there’s no verse {V} in chapter {C} (the last one is {lastV})' if V > lastV else f'verse {V} is missing from chapter {C}'
        if problem := checkOne( reference.C, reference.V ): return problem
        if (reference.endC,reference.endV) != (reference.C,reference.V):
            if (reference.endC,reference.endV or 0) < (reference.C,reference.V or 0): return 'the range is backwards'
            return checkOne( reference.endC, reference.endV )
        return None
    # end of ExtensiveBibleChecker.__findChapterProblem

    def __checkReferenceFormats( self, strictFields:list[ReferenceField], checked, parser:ReferenceParser ) -> CheckSection:
        """ Compare the punctuation, etc. that's used in the references. """
        section = CheckSection( 'Reference formats', 'All references should be written the same way, e.g., 12:13 or 12.13, but not both.' )
        # Each of these is feature -> format -> places
        usage:dict[str,dict[str,list[tuple[str,str]]]] = defaultdict( lambda: defaultdict( list ) )
        def getSeparator( text:str ) -> str|None:
            match = re.match( r'\d+[a-e]?(\s*[:.,]\s*)\d', text )
            return match[1] if match else None
        def show( separator:str ) -> str: return f'12{separator}13'
        def describe( character:str ) -> str: # e.g., U+2013 en dash
            return f'U+{ord( character ):04X} {unicodedata.name( character, "" ).lower()}'.rstrip()

        for referenceField,reference,_problem in checked:
            if not referenceField.strictFlag: continue
            place = (referenceField.place, f'\\{referenceField.marker} {reference.text}')
            if separator := getSeparator( reference.text ): usage['Between the chapter and verse in references'][show( separator )].append( place )
            if match := re.search( rf'(\s*[{DASHES}]\s*)\d+[a-e]?$', reference.text ):
                if reference.V is not None: usage['Between the verses of a range'][f'2{match[1]}3 ({describe( match[1].strip() )})'].append( place )
            elif match := re.search( rf'(\s*[{DASHES}]\s*)\d+[:.,]\s?\d+$', reference.text ):
                usage['In a range that goes into another chapter'][f'1:2{match[1]}3:4 ({describe( match[1].strip() )})'].append( place )
        for originMarker,description in (('fr','footnotes'),('xo','cross-references')):
            for BBB,C,V,origin in self.origins[originMarker]:
                place = (makePlace( BBB, C, V ), f'\\{originMarker} {origin}')
                if separator := getSeparator( origin ): usage[f'Between the chapter and verse in the origins of {description}'][show( separator )].append( place )
                if match := re.search( r'\d[a-z]?([^\w\s]?)$', origin ): usage[f'After the origins of {description}'][f'‘{match[1]}’' if match[1] else 'nothing'].append( place )
        listSeparator = '.' if parser.chapterVerseSeparator==',' else ','
        for referenceField in strictFields:
            place = (referenceField.place, f'\\{referenceField.marker} {referenceField.text}')
            for match in re.finditer( rf'\d[a-e]?(\s*{re.escape( listSeparator )}\s*)\d+(?!\d*\s?:)', referenceField.text ):
                usage['Between separate verses'][f'2{match[1]}5'].append( place )
            for match in re.finditer( r'\d[a-e]?(\s*[;,.]\s*)\d+:\d', referenceField.text ):
                usage['Between references in the same book'][f'1:2{match[1]}3:4'].append( place )
            if referenceField.marker in ('r','mr','sr'):
                usage[f'Parentheses around \\{referenceField.marker} lines']['with' if referenceField.text.strip().startswith( '(' ) else 'without'].append( place )

        rows = []
        for feature,formats in usage.items():
            orderedFormats = sorted( formats.items(), key=lambda item: -len(item[1]) )
            shownFormats = [f'{showSpaces( shownFormat )} × {len(places):,}' for shownFormat,places in orderedFormats]
            if feature.startswith( 'Parentheses' ) and len(formats) == 1: shownFormats.append( f'{"without" if "with" in formats else "with"} × 0' )
            rows.append( [feature, ', '.join( shownFormats )] )
            usual = orderedFormats[0][0]
            for unusual,places in orderedFormats[1:]:
                self.__addMinority( section, feature, usual, len( orderedFormats[0][1] ), unusual, places )
        if rows: section.tables.append( ('Formats that are used (␣ shows a space)', ['Where','Format'], rows) )

        # Different names or abbreviations for the same book
        namesUsed:dict[str,Counter] = defaultdict( Counter )
        namePlaces:dict[tuple[str,str],list[str]] = defaultdict( list )
        for referenceField,reference,_problem in checked:
            if referenceField.strictFlag and reference.name:
                namesUsed[reference.BBB][reference.name] += 1
                namePlaces[(reference.BBB,reference.name)].append( referenceField.place )
        rows = []
        for BBB,names in namesUsed.items():
            if len(names) > 1:
                rows.append( [bos_books_codes_py.get_english_name_nr( BBB ) or BBB,
                              ', '.join( f'{name} × {count:,}' + (f' ({", ".join( dict.fromkeys( namePlaces[(BBB,name)] ) )})' if count<=3 and j else '') for j,(name,count) in enumerate( names.most_common() ) )] )
        if rows: section.tables.append( ('Books that are referred to by more than one name or abbreviation', ['Book','Names'], rows) )
        if not usage: section.notes.append( 'No references were found.' )
        return section
    # end of ExtensiveBibleChecker.__checkReferenceFormats

    def __addMinority( self, section:CheckSection, feature:str, usual:str, usualCount:int, unusual:str, places:list[tuple[str,str]] ) -> None:
        """ Report a format that's not the usual one. """
        usual, unusual = showSpaces( usual ), showSpaces( unusual )
        if len(places) > MAX_PLACES_SHOWN: # Give one message, otherwise there might be thousands
            section.addProblem( 'Many places', f'{feature}: {unusual} is used {plural( len(places), "time" )} but {usual} is used {plural( usualCount, "time" )}, e.g., '
                                                + '; '.join( f'{place} {text}' for place,text in places[:3] ) )
        else:
            for place,text in places: section.addProblem( place, f'{text} — {feature[0].lower()}{feature[1:]}: usually {usual}, not {unusual}' )
    # end of ExtensiveBibleChecker.__addMinority


    def checkHeaders( self ) -> CheckSection:
        """ Check that the header fields are consistent, especially in related books. """
        section = CheckSection( 'Book headers', 'The header fields (\\h, \\tocN, \\mtN, etc.) should be similar in related books like 1&2 Timothy, and most of them should be in every book.' )
        numberedBooks = { BBB:markers for BBB,markers in self.headers.items() if self.verses[BBB]
                            and (bos_books_codes_py.is_old_testament_nr( BBB ) or bos_books_codes_py.is_new_testament_nr( BBB ) or bos_books_codes_py.is_deuterocanon_nr( BBB )) } # Not front matter, etc.
        for marker in ('h','toc1','toc2','toc3','mt1'):
            missing = [BBB for BBB,markers in numberedBooks.items() if marker not in markers]
            if missing and len(numberedBooks) >= 5 and len(missing) <= len(numberedBooks)/10:
                for BBB in missing: section.addProblem( makeBookName( BBB ), f'There’s no \\{marker} field, but {len(numberedBooks)-len(missing)} of the {len(numberedBooks)} books have one' )
        for group in RELATED_BOOKS:
            books = [BBB for BBB in group if BBB in numberedBooks]
            if len(books) < 2: continue
            place = ' & '.join( makeBookName( BBB ) for BBB in books )
            for marker in HEADER_MARKERS:
                texts = [(BBB,numberedBooks[BBB].get( marker )) for BBB in books]
                if all( text is None for _BBB,text in texts ): continue
                if any( text is None for _BBB,text in texts ):
                    section.addProblem( place, f'\\{marker} is only in ' + ' and '.join( makeBookName( BBB ) for BBB,text in texts if text is not None ) )
                    continue
                sourceMarkers = { self.sourceMarkers[(BBB,marker)] for BBB in books }
                if len(sourceMarkers) > 1: section.addProblem( place, 'Different markers are used: ' + ' and '.join( f'\\{sourceMarker}' for sourceMarker in sorted( sourceMarkers ) ) )
                if marker=='toc1' or marker[:2]=='mt' or marker[:3]=='imt': # These can be long titles with different ordinals, e.g., The First Epistle…
                    wordLists = [text.split() for _BBB,text in texts]
                    isDifferent = any( len(words)!=len(wordLists[0]) or sum( word1!=word2 for word1,word2 in zip( words, wordLists[0] ) ) > max( 1, len(words)*0.3 ) for words in wordLists[1:] )
                else: # These should be the same except for the number
                    wordLists = [re.findall( r'\d+|[^\d\s]+|\s+', text ) for _BBB,text in texts]
                    isDifferent = any( len(words)!=len(wordLists[0]) or sum( word1!=word2 for word1,word2 in zip( words, wordLists[0] ) ) > 1 for words in wordLists[1:] )
                if isDifferent: section.addProblem( place, f'The \\{marker} fields aren’t the same style: ' + ' and '.join( f'‘{text}’' for _BBB,text in texts ) )
        section.notes.append( f'Checked the headers of {plural( len(numberedBooks), "book" )}.' )
        return section
    # end of ExtensiveBibleChecker.checkHeaders


    def checkNames( self ) -> CheckSection:
        """
        Look for names that might be spelt more than one way.

        If we have the list of which names are in which verses, we can do this for any language.
        Otherwise (and for the deuterocanon), we use words that only occur with a capital letter, even in the middle of a sentence.
        """
        section = CheckSection( 'Spelling of names', 'These names are nearly the same as another one, so they might be mistakes (but many of them will be quite correct).' )
        isOriginal = isOriginalLanguageText( [text for _BBB,_C,_V,text in self.textLines[:50]] )
        if isOriginal: section.notes.append( 'The spelling wasn’t checked because names have so many different forms in Hebrew and ancient Greek texts.' )
        properNamesChecker = self.__checkKnownNames( section, isOriginal )
        if isOriginal: return section
        knownMistakes = { frozenset( (difference.usual,difference.other) ) for difference in self.nameDifferences }
        only = 'Names that are only in the deuterocanon weren’t checked' if properNamesChecker else 'This check wasn’t done'
        counts, lowerWords, midCapitals, places = Counter(), Counter(), Counter(), defaultdict( list )
        midWordCount = 0
        wordRE = re.compile( r"[^\W\d_][\w\u0300-\u036f]*(?:[-‑'’ʼ][^\W\d_][\w\u0300-\u036f]*)*" )
        for BBB,C,V,text in self.textLines:
            previousEnd = 0
            for match in wordRE.finditer( text ):
                word = re.sub( r"['’][sS]$", '', match.group() )
                between = text[previousEnd:match.start()]
                isMiddle = previousEnd > 0 and between.isspace()
                previousEnd = match.end()
                if isMiddle: midWordCount += 1
                if word[0].isupper():
                    counts[word] += 1
                    if isMiddle: midCapitals[word] += 1
                    if len(places[word]) < 3: places[word].append( makePlace( BBB, C, V ) )
                elif word[0].islower(): lowerWords[word] += 1
        if not midWordCount or not lowerWords:
            section.notes.append( f'{only} because this writing system doesn’t have capital letters, so we can’t tell which words are names.' if midWordCount else 'There’s no text to check.' )
            return section
        if sum( midCapitals.values() ) > midWordCount * 0.2: # e.g., German nouns
            section.notes.append( f'{only} because too many words start with a capital letter, so we can’t tell which words are names.' )
            return section
        names = { word for word in midCapitals if len(word) > 3 and not word.isupper() and lowerWords[word.lower()]==0 }

        # First, names that only differ in their accents, hyphens, or capitals
        reported = set()
        sameLetters = defaultdict( list )
        for name in names: sameLetters[re.sub( r"[-‑'’ʼ]", '', removeAccents( name ) ).lower()].append( name )
        rows = []
        for variants in sameLetters.values():
            if len(variants) > 1:
                variants.sort( key=lambda name: (-counts[name],name) )
                reported.update( (variants[0],name) for name in variants[1:] )
                rows.append( (counts[variants[0]], variants) )
        for _count,variants in sorted( rows, key=lambda row: -row[0] ):
            for name in variants[1:]:
                if frozenset( (name,variants[0]) ) in knownMistakes: continue
                section.addProblem( ', '.join( places[name] ) + ('…' if counts[name]>3 else ''), f'{name} (× {counts[name]:,}) only differs from {variants[0]} (× {counts[variants[0]]:,}) in its accents, punctuation, or capitals' )

        # Now rare names which are only one letter different from a common one
        shortened = defaultdict( set )
        for name in names:
            if len(name) < 6: continue # Short names are often only one letter different, e.g., Asa and Ara
            for j in range( len(name) ): shortened[name[:j]+name[j+1:]].add( name )
            shortened[name].add( name )
        pairs = set()
        for similarNames in shortened.values():
            if len(similarNames) < 2: continue
            for rareName in similarNames:
                if counts[rareName] > 2: continue
                for commonName in similarNames:
                    if counts[commonName] < 5 or counts[commonName] < counts[rareName]*5 or (commonName,rareName) in reported: continue
                    if rareName[0]!=commonName[0]: continue # A different first letter is usually a different name, e.g., Abijah and Ahijah
                    if rareName[:-1]==commonName or commonName[:-1]==rareName: continue # Probably a grammatical ending, e.g., Israelite and Israelites
                    if not isOneLetterDifferent( rareName, commonName ): continue
                    if frozenset( (rareName,commonName) ) in knownMistakes: continue # We already have those
                    if properNamesChecker and properNamesChecker.isDifferentName( rareName, commonName ): continue
                    pairs.add( (commonName,rareName) )
        endingPairs = { (commonName,rareName) for commonName,rareName in pairs if commonName[:-2]==rareName[:len(commonName)-2] }
        if len(endingPairs) > 10 and len(endingPairs) > len(pairs)*0.4: # Then the language must change the endings of names
            pairs -= endingPairs
            section.notes.append( f'{plural( len(endingPairs), "pair" )} with only different endings aren’t listed, because this language seems to have different endings on names.' )
        for commonName,rareName in sorted( pairs, key=lambda pair: (-counts[pair[0]],pair) ):
            section.addProblem( ', '.join( places[rareName] ), f'{rareName} (× {counts[rareName]:,}) is only one letter different from {commonName} (× {counts[commonName]:,})' )
        section.notes.append( f'Checked {plural( len(names), "different name" )}.' )
        return section
    # end of ExtensiveBibleChecker.checkNames

    def __getRenumberedChapters( self ) -> set[tuple[str,int]]:
        """ Find the chapters that don't finish at the same verse as in most English Bibles. """
        renumbered:set[tuple[str,int]] = set()
        englishChapters = self.versificationFinder.systems['KJV']['CV']
        for BBB,chapters in self.verses.items():
            if BBB not in englishChapters: continue
            for C,Vs in chapters.items():
                if Vs and str(max( Vs )) != englishChapters[BBB].get( str(C) ): renumbered.add( (BBB,C) )
        return renumbered
    # end of ExtensiveBibleChecker.__getRenumberedChapters

    def __checkKnownNames( self, section:CheckSection, isOriginal:bool ) -> ProperNamesChecker|None:
        """ Use the list of the names that should be in each verse. Returns None if we don't have the list (or none of the names match). """
        if not (namesFilepath := findNamesFile()): return None
        verseTexts:dict[VerseKey,str] = {}
        titleLines = [(BBB,C,'1',text) for BBB,C,text in self.psalmTitles] # The names data has those names in verse 1
        for BBB,C,V,text in titleLines + self.textLines:
            if C.isdigit() and (match := re.match( r'\d+', V )):
                if isOriginal: text = removeMarks( text )
                verseKey = (BBB,int(C),int(match.group()))
                verseTexts[verseKey] = f'{verseTexts[verseKey]} {text}' if verseKey in verseTexts else text
        checker = ProperNamesChecker( loadProperNames( namesFilepath ), verseTexts )
        if not checker.usual: return None

        def showPlaces( verseKeys:list[VerseKey], maxPlaces:int=3 ) -> str:
            return ', '.join( makePlace( BBB, str(C), str(V) ) for BBB,C,V in verseKeys[:maxPlaces] ) + ('…' if len(verseKeys) > maxPlaces else '')

        self.nameDifferences = [] if isOriginal else checker.findDifferences()
        rows = []
        for difference in self.nameDifferences:
            if difference.isLikelyMistake:
                section.addProblem( showPlaces( difference.verses ), f'{difference.other} (× {difference.otherCount:,}) is where we’d expect {difference.usual} (× {difference.usualCount:,}), i.e., {difference.english}' )
            else:
                invisible = ' (the difference is only in invisible characters)' if removeInvisible( difference.other )==removeInvisible( difference.usual ) else ''
                rows.append( [difference.english, f'{difference.usual} × {difference.usualCount:,}', f'{difference.other} × {difference.otherCount:,}{invisible}', showPlaces( difference.verses )] )
        if rows: section.tables.append( ('Other names that aren’t quite what we’d expect in those verses (but most of these will be ok, e.g., Egyptian instead of Egypt)', ['Name','Usual spelling','Spelling here','Places'], rows) )
        section.notes.append( f'Worked out how {plural( len(checker.usual), "name" )} of people, places, etc. are usually spelt here, by using the names data from STEPBible.org (CC BY 4.0).' )

        if self.filledOptions.originalOrLiteral:
            # Pronouns shouldn't have been swapped for names (or vice versa) so these are all worth checking
            missingNames, addedNames, skippedChapters = checker.findMissingAndAddedNames( self.__getRenumberedChapters() )
            for movedNames,description in ((missingNames,'seems to be missing from'), (addedNames,'seems to have been added to')):
                for movedName in movedNames:
                    shownName = movedName.usual if movedName.usual==movedName.english else f'{movedName.usual} ({movedName.english})'
                    section.addProblem( showPlaces( movedName.verses, MAX_PLACES_SHOWN ), f'{shownName} {description} {plural( len(movedName.verses), "verse" )}' )
            section.notes.append( 'This is an original text or a literal translation, so we also checked that names weren’t swapped for pronouns'
                                    + (' or vice versa' if checker.hasCapitals else '') + '. (Some differences might be because the manuscripts are different, and not because of the translation.)' )
            if skippedChapters:
                chapters:dict[str,list[int]] = defaultdict( list )
                for BBB,C in skippedChapters: chapters[BBB].append( C )
                section.notes.append( 'Missing names weren’t checked in these chapters because the verses are probably numbered differently (or some are missing): '
                                        + '; '.join( f'{makeBookName( BBB )} {summariseNumbers( numbers )}' for BBB,numbers in chapters.items() ) + '.' )
        return checker
    # end of ExtensiveBibleChecker.__checkKnownNames


    def listHeadings( self ) -> CheckSection:
        """ List the shortest and longest section headings in each book, and all the sections that cross a chapter boundary. """
        section = CheckSection( 'Section headings', 'The shortest and longest section headings in each book, in case any are unusual, and all the sections that start in one chapter and finish in a later one.' )
        rows = []
        for BBB,headings in self.headings.items():
            for C,V,marker,text,_level in headings:
                if not text.strip(): section.addProblem( makePlace( BBB, C, V ), f'\\{marker} heading is empty' )
            headings = [heading for heading in headings if heading[3].strip()]
            if not headings: continue
            longest, shortest = max( headings, key=lambda heading: len(heading[3]) ), min( headings, key=lambda heading: len(heading[3]) )
            rows.append( [makeBookName( BBB ), f'{len(headings):,}', *( f'{C}:{V} {text} ({plural( len(text), "character" )})' if C not in ('-1','0') else f'{text} ({plural( len(text), "character" )})'
                                                                            for C,V,_marker,text,_level in (shortest,longest) )] )
        if rows:
            section.tables.append( ('Shortest and longest', ['Book','Headings','Shortest','Longest'], rows) )
            crossingRows = [row for BBB in self.headings for row in self.__findCrossingSections( BBB )]
            if crossingRows: section.tables.append( (CROSSING_SECTIONS_TITLE, ['Section','Marker','Heading'], crossingRows) )
            else: section.notes.append( 'No sections cross a chapter boundary.' )
        else: section.notes.append( 'This Bible doesn’t have any section headings.' )
        return section
    # end of ExtensiveBibleChecker.listHeadings


    def __findCrossingSections( self, BBB:str ) -> list[list[str]]:
        """
        Find the sections which start in one chapter and finish in a later one.

        A section goes up to the next heading of the same level or higher, or the next major heading, or the end of the book.

        Returns a list of [place,marker,heading].
        """
        verses = sorted( (C,V) for C,Vs in self.verses[BBB].items() for V in Vs )
        if not verses: return []
        headings = [(position,marker,text,level) for C,V,marker,text,level in self.headings[BBB] if (position := getPosition( C, V ))]
        majorPositions = [position for C,V,marker,_text,_references in self.majorHeadings.get( BBB, [] ) if marker.startswith( 'ms' ) and (position := getPosition( C, V ))]

        rows = []
        for j,(start,marker,text,level) in enumerate( headings ):
            ends = [position for position in majorPositions if position > start]
            for nextPosition,_marker,_text,nextLevel in headings[j+1:]:
                if nextLevel <= level:
                    ends.append( nextPosition )
                    break
            startC, startV, startPart = start
            endPart = ''
            if ends:
                endC, endV, nextPart = min( ends )
                if nextPart > 'a': endPart = chr( ord( nextPart ) - 1 ) # The next heading is part way through the verse
                else:
                    previousVerses = [CV for CV in verses if CV < (endC,endV)]
                    if not previousVerses: continue
                    endC, endV = previousVerses[-1]
            else: endC, endV = verses[-1]
            if endC > startC:
                place = f'{makePlace( BBB, str(startC), f"{startV}{startPart}" )}–{endC}:{endV}{endPart}'
                if rows and rows[-1][0] == place: # It’s another heading for the same section
                    rows[-1][1] += f', \\{marker}'; rows[-1][2] += f' / {text}'
                else: rows.append( [place, f'\\{marker}', text] )
        return rows
    # end of ExtensiveBibleChecker.__findCrossingSections


    def listMajorHeadings( self ) -> CheckSection:
        """ List all the major headings with their references (because there's not usually many of them). """
        section = CheckSection( MAJOR_HEADINGS_TITLE, 'All the major headings (\\msN) and their references (\\mrN).' )
        rows = []
        for BBB,headings in self.majorHeadings.items():
            for C,V,marker,text,references in headings:
                if not text.strip():
                    section.addProblem( makePlace( BBB, C, V ), f'\\{marker} heading is empty' if marker.startswith( 'ms' ) else f'\\{marker} {references} doesn’t follow a major heading' )
                rows.append( [makePlace( BBB, C, V ), f'\\{marker}', text, references] )
        if rows: section.tables.append( ('Major headings and references', ['Place','Marker','Heading','References'], rows) )
        else: section.notes.append( 'This Bible doesn’t have any major headings.' )
        return section
    # end of ExtensiveBibleChecker.listMajorHeadings


    def listLinks( self ) -> CheckSection:
        """ List all the links (because there's not usually many of them). """
        section = CheckSection( LINKS_TITLE, 'All the links (\\jmp) to web pages, etc. (We don’t check if the pages exist.)' )
        for BBB,C,V,link in self.links:
            for problem in link.problems: section.addProblem( makePlace( BBB, C, V ), f'\\jmp ‘{link.text}’ {problem}' + (f': {link.target}' if link.target else '') )
        if self.links: section.tables.append( ('All the links', ['Place','Text','Target'], [[makePlace( BBB, C, V ), link.text, link.target] for BBB,C,V,link in self.links]) )
        else: section.notes.append( 'This Bible doesn’t have any links.' )
        return section
    # end of ExtensiveBibleChecker.listLinks
# end of class ExtensiveBibleChecker


def showSpaces( formatString:str ) -> str:
    """ Make any spaces visible, but not the ones in the description of the character, e.g., 1:2 – 3:4 (U+2013 en dash) """
    example, bracket, description = formatString.partition( ' (U+' )
    return example.replace( ' ', '␣' ) + bracket + description
# end of showSpaces


def makeBookName( BBB:str ) -> str: return bos_books_codes_py.get_english_name_nr( BBB ) or BBB


def isOneLetterDifferent( word1:str, word2:str ) -> bool:
    """ Returns True if one letter is changed, added, or removed (or two adjacent letters are swapped). """
    if word1 == word2: return False
    if len(word1) > len(word2): word1, word2 = word2, word1
    start = 0
    while start < len(word1) and word1[start]==word2[start]: start += 1
    if len(word1) == len(word2):
        return word1[start+1:]==word2[start+1:] or (word1[start:start+2]==word2[start:start+2][::-1] and word1[start+2:]==word2[start+2:])
    return len(word2)==len(word1)+1 and word1[start:]==word2[start+1:]
# end of isOneLetterDifferent


def makeHTML( bibleName:str, sections:list[CheckSection] ) -> str:
    """ Makes one web page that doesn't need any other files. """
    esc = html.escape
    def showCell( cell:str ) -> str: return f'<a href="{esc( cell )}">{esc( cell )}</a>' if re.fullmatch( r'https?://[^\s"]+', cell ) else esc( cell )
    def showSummary( section:CheckSection ) -> str:
        if section.problems: return f'{plural( len(section.problems), "thing" )} to check'
        return 'list' if section.title in ('Section headings',MAJOR_HEADINGS_TITLE) or (section.title==LINKS_TITLE and section.tables) else 'nothing to check'

    result = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Extensive checks: {esc( bibleName )}</title>
<style>
body {{ font-family:sans-serif; line-height:1.4; max-width:75em; margin:1em auto; padding:0 1em; }}
table {{ border-collapse:collapse; margin:0.5em 0 1.5em; }}
th,td {{ border:1px solid #bbb; padding:0.2em 0.5em; text-align:left; vertical-align:top; overflow-wrap:anywhere; }}
th {{ background:#eee; }}
td:first-child {{ min-width:9em; }}
</style></head>
<body><h1>Extensive checks: {esc( bibleName )}</h1>
<p>These are things to look at. They’re not all mistakes.</p>
<ul>
'''
    for j,section in enumerate( sections, start=1 ):
        result += f'<li><a href="#s{j}">{esc( section.title )}</a>: {showSummary( section )}</li>\n'
    result += '</ul>\n'
    for j,section in enumerate( sections, start=1 ):
        result += f'<h2 id="s{j}">{esc( section.title )}</h2>\n<p>{esc( section.description )}</p>\n'
        for note in section.notes: result += f'<p>{esc( note )}</p>\n'
        if section.problems:
            result += '<table><tr><th>Place</th><th>What to check</th></tr>\n'
            result += ''.join( f'<tr><td>{esc( place )}</td><td>{esc( message )}</td></tr>\n' for place,message in section.problems[:MAX_ITEMS_SHOWN] )
            result += '</table>\n'
            if len(section.problems) > MAX_ITEMS_SHOWN: result += f'<p>Only the first {MAX_ITEMS_SHOWN:,} of {len(section.problems):,} are shown.</p>\n'
        for heading,columnHeadings,rows in section.tables:
            maxRows = len(rows) if section.title==MAJOR_HEADINGS_TITLE or heading==CROSSING_SECTIONS_TITLE else MAX_ITEMS_SHOWN # We want to see all of those
            result += f'<h3>{esc( heading )}</h3>\n<table><tr>{"".join( f"<th>{esc( columnHeading )}</th>" for columnHeading in columnHeadings )}</tr>\n'
            result += ''.join( f'<tr>{"".join( f"<td>{showCell( cell )}</td>" for cell in row )}</tr>\n' for row in rows[:maxRows] )
            result += '</table>\n'
            if len(rows) > maxRows: result += f'<p>Only the first {MAX_ITEMS_SHOWN:,} of {len(rows):,} are shown.</p>\n'
    return result + '</body></html>\n'
# end of makeHTML


def runExtensiveChecks( bible, outputFolderpath:Path|str|None=None, filledOptions:FilledOptions|None=None ) -> list[CheckSection]:
    """
    Do all the extensive checks on a loaded Bible.

    If there's an output folder, also writes the results to Extensive_Checks/index.html in it.
    """
    sections = ExtensiveBibleChecker( bible, filledOptions ).run()
    if outputFolderpath is not None:
        folderpath = Path( outputFolderpath ).joinpath( OUTPUT_FOLDER_NAME )
        folderpath.mkdir( exist_ok=True )
        filepath = folderpath.joinpath( 'index.html' )
        filepath.write_text( makeHTML( bible.getAName() or 'Bible', sections ), encoding='utf-8' )
        logging.info( f"Wrote extensive check results to {filepath}" )
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Wrote extensive check results to {filepath}" )
    return sections
# end of runExtensiveChecks

# end of ExtensiveChecks.py
