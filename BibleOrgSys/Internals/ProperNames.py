#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt
# SPDX-License-Identifier: GPL-3.0-or-later
#
# ProperNames.py
#
# Find names that are spelt differently from usual by knowing which names should be in each verse
#
# Author: Claude for Robert Hunt
#
"""
Checks how the names of people and places are spelt in a Bible in any language.

We know which verses each name is in, so we can work out how a Bible usually spells it
        by finding the word that's in most of those verses (and hardly anywhere else).
    Then we can find verses that have a similar word instead.
    A translation might well use a pronoun instead of the name, so a verse without the name isn't a mistake
        (except perhaps in a very literal translation).

The names and their verses come from TIPNR, i.e., Translators Individualised Proper Names with all References
        which was created by www.STEPBible.org based on work at Tyndale House, Cambridge (CC BY 4.0).
    They ask people not to redistribute it, so it's not included here. Get it from https://github.com/STEPBible/STEPBible-Data
        and either put it into the folder below, or put its filepath into the BOS_PROPER_NAMES_FILE environment variable.
    It only has the names in the Hebrew and Greek Scriptures, i.e., not the ones that are only in the deuterocanon.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
import logging
import os
from pathlib import Path
import re
import unicodedata

import bos_books_codes_py


LAST_MODIFIED_DATE = '2026-12-28' # by Claude for RJH
SHORT_PROGRAM_NAME = "ProperNames"
PROGRAM_NAME = "Proper names checker"
PROGRAM_VERSION = '0.10'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


NAMES_FILE_VARIABLE = 'BOS_PROPER_NAMES_FILE'
MANY_ENDINGS = 12 # English has a few, e.g., Egypt/Egyptian and Moab/Moabite
DEFAULT_NAMES_FOLDERPATH = Path( '/srv/Bibles/DataSets/STEPBible/' )

type VerseKey = tuple[str,int,int] # BBB,C,V
type NameKey = tuple[str,str] # Strong's number, English spelling (because some names have more than one spelling in Hebrew as well)

# Where the abbreviations in the names file aren't the USFM ones
GENERAL_WORDS = { 'Mount','Sea','Queen','King','Valley','Brook','Great','House','Plain' } # These aren't the name itself
BOOK_ABBREVIATIONS = { 'EZE':'EZK', 'JOE':'JOL', 'JOH':'JHN', 'MAR':'MRK', 'NAH':'NAM', 'SOL':'SNG', 'PHI':'PHP', 'PHL':'PHP', 'JAM':'JAS', '1JO':'1JN', '2JO':'2JN', '3JO':'3JN', 'JDE':'JUD' }

def _getMarkRanges() -> str:
    """ Vowel signs, etc. aren't matched by \\w so make a list of them for a regular expression. """
    marks = [j for j in range( 0x300, 0x1F000 ) if unicodedata.category( chr(j) )[0]=='M'] + [0x200C,0x200D,0x2060]
    ranges = []
    for mark in marks:
        if ranges and mark==ranges[-1][1]+1: ranges[-1][1] = mark
        else: ranges.append( [mark,mark] )
    return ''.join( chr(start) if start==end else f'{chr(start)}-{chr(end)}' for start,end in ranges )
MARKS = _getMarkRanges()
WORD_RE = re.compile( rf"[^\W\d_][\w{MARKS}]*(?:[-‑'’ʼ][^\W\d_][\w{MARKS}]*)*" )


@dataclass
class ProperName:
    """ One name, and all the verses that have it (with the usual English verse numbers) """
    english: str
    verses: set[VerseKey]
    longNames: set[str] # Everything in the English field, e.g., Mount Zion
    relatedVerses: set[VerseKey] # Verses that only mention it in some other way, e.g., as part of a longer name


@dataclass
class Difference:
    """ A word that's similar to the usual spelling of the name that should be in those verses """
    usual: str
    usualCount: int
    other: str
    otherCount: int
    english: str
    verses: list[VerseKey]
    isLikelyMistake: bool # Otherwise it's quite likely to be a related word, e.g., Egypt and Egyptian


@dataclass
class MovedName:
    """ A name that's missing from some verses or that's in some extra ones """
    usual: str
    english: str
    verses: list[VerseKey]


def getSortKey( verseKey:VerseKey ) -> tuple[int,int,int]: return bos_books_codes_py.get_reference_number( verseKey[0] ), verseKey[1], verseKey[2]

def isOriginalLanguageText( texts:list[str] ) -> bool:
    """ Is it Hebrew with cantillation marks, or Greek with the ancient accents? (Not a modern translation in those languages) """
    return sum( len(re.findall( r'[\u0591-\u05AF\u1F00-\u1FFF]', text )) > 2 for text in texts[:50] ) > min( 50, len(texts) ) / 2

def removeMarks( text:str ) -> str:
    """ Remove Hebrew vowel points and Greek accents (which change even when it's the same name), and separate any Hebrew prefixes. """
    return ''.join( char for char in unicodedata.normalize( 'NFD', text.replace( '\u2060', ' ' ) ) if not unicodedata.combining( char ) )


def findNamesFile() -> Path|None:
    """ Returns None if we don't have the file. """
    if filename := os.environ.get( NAMES_FILE_VARIABLE ):
        filepath = Path( filename )
        if filepath.is_file(): return filepath
        logging.warning( f"ProperNames: {NAMES_FILE_VARIABLE} file is missing: {filepath}" )
        return None
    try: return max( DEFAULT_NAMES_FOLDERPATH.glob( 'TIPNR*.txt' ), default=None )
    except OSError: return None
# end of findNamesFile


@lru_cache( maxsize=2 )
def loadProperNames( filepath:Path ) -> dict[NameKey,ProperName]:
    """
    Load the verses for each name.

    The lines that we need are like (with tabs between the fields):
        - Named	Elishua@2Sa.5.15	H0474«H0474=אֱלִישׁוּעַ	Elishua	https://…	2Sa.5.15; 1Ch.14.5;
        Greek	Moses@Exo.2.10	G3475«G3475=Μωϋσῆς, Μωσῆς	Moses	https://…	Mat.8.4; Mat.17.3; …
    """
    bookCodes = { (bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ) or '').upper():BBB for BBB in bos_books_codes_py.get_all_bos_book_codes() }
    bookCodes.update( { abbreviation:bookCodes[usfm] for abbreviation,usfm in BOOK_ABBREVIATIONS.items() if usfm in bookCodes } )
    names:dict[NameKey,ProperName] = {}
    with open( filepath, 'rt', encoding='utf-8-sig' ) as namesFile:
        for line in namesFile:
            fields = line.rstrip( '\n' ).split( '\t' )
            if len(fields) < 6 or '«' not in fields[2] or line[0]=='$': continue
            match = re.search( r'([HG]\d{4})[A-Z]?=', fields[2].split( '«', 1 )[-1] )
            longName = re.sub( r'\(([^()=]*)\)', r'\1', fields[3] ) # e.g., (Mount )Zion
            longName = re.split( r'[(,;]', longName )[0].strip() # e.g., Queen/ of Sheba, or Moses (=LXX; KJV= Manasseh)
            english = next( (word for word in longName.split() if word[0].isupper() and '/' not in word and word not in GENERAL_WORDS), longName.split( ' ' )[0] )
            if not match or not english: continue
            verses = { (bookCodes[abbreviation.upper()],int(C),int(V)) for abbreviation,C,V in re.findall( r'(\w{3})\.(\d+)\.(\d+)', fields[5] ) if abbreviation.upper() in bookCodes }
            if not verses: continue
            name = names.setdefault( (match[1],english), ProperName( english, set(), set(), set() ) )
            name.longNames.add( longName )
            # It's not a name if only some manuscripts or translations have it there, e.g., he (KJV, NIV= Jesus)
            isRelated = not english[0].isupper() or any( word in fields[0] for word in ('Mentioned','Combined','Means') )
            (name.relatedVerses if isRelated else name.verses).update( verses )
    if not names: logging.error( f"ProperNames: didn't find any names in {filepath}" )
    return names
# end of loadProperNames


@lru_cache( maxsize=100_000 )
def simplify( word:str ) -> str:
    """ Ignore the case, hyphens, and (only for the Latin script) accents. """
    if 'LATIN' in unicodedata.name( word[0], '' ): word = ''.join( char for char in unicodedata.normalize( 'NFD', word ) if not unicodedata.combining( char ) )
    return re.sub( r"[-‑'’ʼ]", '', word ).casefold()

@lru_cache( maxsize=200_000 )
def getSimilarity( word1:str, word2:str ) -> float: return SequenceMatcher( None, word1, word2, autojunk=False ).ratio()

def getNearbyVerses( verseKey:VerseKey, distance:int, verses:set[VerseKey] ) -> list[VerseKey]:
    """ Some Bibles number the verses differently, so also include the ones around it (if they shouldn't have the name themselves). """
    BBB, C, V = verseKey
    nearby = [(BBB,C,V+offset) for offset in range( -distance, distance+1 ) if offset]
    return [verseKey] + [nearbyKey for nearbyKey in nearby if nearbyKey not in verses]
# end of getNearbyVerses


class ProperNamesChecker:
    """
    Works out how this Bible usually spells each name.
    """
    def __init__( self, names:dict[NameKey,ProperName], verseTexts:dict[VerseKey,str] ) -> None:
        self.names = names
        self.words:dict[VerseKey,list[str]] = {} # The words in each verse
        self.verses:dict[str,set[VerseKey]] = defaultdict( set ) # The verses that each word is in
        self.counts:Counter = Counter()
        capitalCounts, lowerCounts = Counter(), Counter()
        for verseKey,text in verseTexts.items():
            words = self.words[verseKey] = [re.sub( r"['’][sS]$", '', word ) for word in WORD_RE.findall( text )]
            self.counts.update( words )
            for word in words:
                self.verses[word].add( verseKey )
                (lowerCounts if word[0].islower() else capitalCounts)[word.lower()] += 1
        self.hasCapitals = hasCapitals = lowerCounts.total() > capitalCounts.total() * 0.3
        self.possibleNames = { word for word in self.verses if len(word) > 2 and (not hasCapitals or (word[0].isupper() and lowerCounts[word.lower()]==0)) }
        self.isLatin = sum( count for word,count in self.counts.items() if 'LATIN' in unicodedata.name( word[0], '' ) ) > self.counts.total() / 2
        self.knownBooks = { BBB for name in names.values() for BBB,_C,_V in name.verses }

        # Find the usual spelling of each name
        self.usual:dict[NameKey,str] = {}
        self.confidence:dict[NameKey,float] = {}
        self.expectedVerses:dict[NameKey,set[VerseKey]] = {} # Only the verses that this Bible has
        self.namesForWord:dict[str,set[NameKey]] = defaultdict( set )
        for nameKey,name in names.items():
            verses = self.expectedVerses[nameKey] = { verseKey for verseKey in name.verses if self.words.get( verseKey ) }
            if not verses: continue
            wordCounts = Counter( word for verseKey in verses for word in self.possibleNames.intersection( self.words[verseKey] ) )
            best = None
            for word,count in wordCounts.items():
                score = 2 * count / (len(verses) + len(self.verses[word])) # 1.0 if it's in all of those verses and no others
                similarity = getSimilarity( simplify( word ), simplify( name.english ) ) if self.isLatin else 0.0
                candidate = (score + 0.6*similarity, word, score, similarity, count)
                if best is None or candidate > best: best = candidate
            if best is None: continue
            _total, word, score, similarity, count = best
            if (count >= 3 and score >= 0.35) or (similarity >= 0.6 and score >= 0.15):
                self.usual[nameKey], self.confidence[nameKey] = word, score
                self.namesForWord[word].add( nameKey )
    # end of ProperNamesChecker.__init__

    def findDifferences( self ) -> list[Difference]:
        """ Find words that are similar to the name that we'd expect in that verse, but not the same. """
        expectedWords:dict[VerseKey,set[str]] = defaultdict( set )
        for nameKey,word in self.usual.items():
            for BBB,C,V in self.expectedVerses[nameKey]:
                for offset in (-1,0,1): expectedWords[(BBB,C,V+offset)].add( word )

        found:list[tuple[NameKey,str,VerseKey,tuple[str,str]|None]] = []
        endings:dict[tuple[str,str],set[str]] = defaultdict( set )
        for nameKey,usual in self.usual.items():
            simpleUsual = simplify( usual )
            if len(simpleUsual) < 4: continue # Too many short names are similar
            verses = self.expectedVerses[nameKey]
            for verseKey in verses:
                isPresent = any( usual in self.words.get( nearbyKey, () ) for nearbyKey in getNearbyVerses( verseKey, 1, verses ) )
                for word in self.possibleNames.intersection( self.words[verseKey] ) - expectedWords[verseKey]:
                    if word.casefold() == usual.casefold(): continue # e.g., JESUS
                    simpleWord = simplify( word )
                    similarity = getSimilarity( simpleWord, simpleUsual )
                    if similarity < 0.75: continue
                    # If the usual spelling is there as well, then it's probably a different name unless it's a very rare word
                    if isPresent and (similarity < 0.85 or self.counts[word] > 1 or len(self.verses[usual]) < 10): continue
                    sameLength = len( os.path.commonprefix( [simpleWord,simpleUsual] ) )
                    ending = None
                    if sameLength >= 3 and simpleWord!=simpleUsual and len(simpleUsual)-sameLength <= 4 and len(simpleWord)-sameLength <= 5:
                        ending = (simpleUsual[sameLength:],simpleWord[sameLength:])
                        endings[ending].add( usual )
                    found.append( (nameKey,word,verseKey,ending) )

        # If there's a lot of different endings (e.g., Tamil or Latin), then a difference that's only at the end probably isn't a mistake
        numCommonEndings = sum( len(usuals) >= 3 for usuals in endings.values() )
        hasManyEndings = numCommonEndings >= MANY_ENDINGS

        differences:dict[tuple[str,str],Difference] = {}
        for nameKey,word,verseKey,ending in found:
            if ending and len(endings[ending]) >= 3: continue # The language must have different endings on names
            usual = self.usual[nameKey]
            if (usual,word) not in differences:
                simpleUsual, simpleWord = simplify( usual ), simplify( word )
                isLikely = self.counts[word] <= 3 and self.counts[usual] >= max( 5, 5*self.counts[word] ) and getSimilarity( simpleWord, simpleUsual ) >= 0.8 \
                            and not simpleUsual.startswith( simpleWord ) and not simpleWord.startswith( simpleUsual ) \
                            and not simpleUsual.endswith( simpleWord ) and not simpleWord.endswith( simpleUsual ) \
                            and not (hasManyEndings and len( os.path.commonprefix( [simpleWord,simpleUsual] ) ) >= max( 3, len(simpleUsual)*0.6 ))
                differences[(usual,word)] = Difference( usual, self.counts[usual], word, self.counts[word], self.names[nameKey].english, [], isLikely )
            if verseKey not in differences[(usual,word)].verses: differences[(usual,word)].verses.append( verseKey )
        for difference in differences.values(): difference.verses.sort( key=getSortKey )
        return sorted( differences.values(), key=lambda difference: (difference.otherCount/difference.usualCount,-difference.usualCount,difference.usual,difference.other) )
    # end of ProperNamesChecker.findDifferences

    def isDifferentName( self, word:str, otherWord:str ) -> bool:
        """ Do we know that the word isn't a mistake for the other one, because that other name shouldn't be in any of its verses? """
        nameKeys = self.namesForWord.get( otherWord )
        if not nameKeys or not self.verses.get( word ): return False
        for BBB,C,V in self.verses[word]:
            if BBB not in self.knownBooks: return False
            if any( (BBB,C,V+offset) in self.names[nameKey].verses for nameKey in nameKeys for offset in (-1,0,1) ): return False
        return True
    # end of ProperNamesChecker.isDifferentName

    def __getForms( self, usual:str ) -> set[str]:
        """ Get all the words that could be the usual spelling with different endings. """
        simpleUsual = simplify( usual )
        start = simpleUsual[:max( 3, len(simpleUsual)-2 )]
        return { word for word in self.possibleNames if (simpleWord := simplify( word )).startswith( start ) and len(simpleWord) <= len(simpleUsual)+4 }
    # end of ProperNamesChecker.__getForms

    def __getRelatedNames( self, nameKey:NameKey ) -> list[NameKey]:
        """ Get the names with the same Strong's number, or that include most of the same English letters. """
        english = simplify( nameKey[1] )
        start = english[:max( 4, len(english)-2 )]
        return [otherKey for otherKey,name in self.names.items() if otherKey[0]==nameKey[0] or any( start in simplify( longName ) for longName in name.longNames )]
    # end of ProperNamesChecker.__getRelatedNames

    def findMissingAndAddedNames( self, renumberedChapters:set[tuple[str,int]] ) -> tuple[list[MovedName],list[MovedName],list[tuple[str,int]]]:
        """
        Find verses that don't have a name that's in the original languages, or have one that isn't.
            (This only makes sense for the original texts or for a literal translation.)

        We only use names in at least five verses where we're quite certain about the usual spelling.

        The renumberedChapters don't have the usual English verse numbers, so we have to skip them.

        Returns the missing names, the added names,
            and a list of the chapters that we couldn't check because the verse numbers must be too different.
        """
        formsCache:dict[str,set[str]] = {}
        allVerses:dict[str,set[VerseKey]] = defaultdict( set ) # Names with the same spelling, e.g., all the Marys
        for nameKey,usual in self.usual.items():
            if usual not in formsCache: formsCache[usual] = self.__getForms( usual )
            allVerses[usual].update( self.expectedVerses[nameKey] )

        groups:dict[str,tuple[str,set[str],set[VerseKey],set[VerseKey]]] = {}
        for nameKey,usual in self.usual.items():
            expected = allVerses[usual]
            if usual in groups or len(expected) < 5: continue
            forms = formsCache[usual]
            actual = set().union( *(self.verses[word] for word in forms) )
            exactScore = 2 * len(expected & self.verses[usual]) / (len(expected) + len(self.verses[usual]))
            formsScore = 2 * len(expected & actual) / (len(expected) + len(actual))
            if max( exactScore, formsScore ) < 0.8: continue
            groups[usual] = (self.names[nameKey].english, forms if formsScore >= exactScore else {usual}, expected, actual if formsScore >= exactScore else self.verses[usual])

        missing:dict[str,list[VerseKey]] = defaultdict( list )
        expectedCounts, missingCounts = Counter(), Counter()
        for usual,(english,forms,expected,actual) in groups.items():
            simpleUsual = simplify( usual )
            start = simpleUsual[:max( 3, len(simpleUsual)-2 )]
            for verseKey in expected:
                expectedCounts[verseKey[:2]] += 1
                if verseKey in actual: continue
                # Allow for different endings, prefixes, and spelling mistakes
                if any( simpleWord.startswith( start ) or simpleUsual in simpleWord or (len(simpleWord) > 2 and getSimilarity( simpleWord, simpleUsual ) >= 0.7)
                            for nearbyKey in getNearbyVerses( verseKey, 5, expected ) for simpleWord in map( simplify, self.words.get( nearbyKey, () ) ) ): continue
                missing[usual].append( verseKey )
                missingCounts[verseKey[:2]] += 1
        skippedChapters = renumberedChapters | { BBC for BBC,count in missingCounts.items() if count >= 4 and count > expectedCounts[BBC]*0.25 }

        relatedVerses = { nameKey:name.verses | name.relatedVerses for nameKey,name in self.names.items() }
        added:dict[str,list[VerseKey]] = defaultdict( list )
        # If there's no capital letters, then many names are the same as ordinary words, e.g., Saul and Sheol in Hebrew without the vowels
        for usual,(english,forms,expected,actual) in (groups.items() if self.hasCapitals else ()):
            # Similar names like Judah and Judas might be mixed up in the forms, so allow for all of them
            allowed = expected.union( *(verses for otherUsual,verses in allVerses.items() if otherUsual!=usual and (otherUsual in forms or usual in formsCache[otherUsual])) )
            # Also allow for related names, e.g., Israel and Israelite, or Aram and Paddan-aram
            for nameKey in self.namesForWord[usual]:
                allowed = allowed.union( *(relatedVerses[relatedKey] for relatedKey in self.__getRelatedNames( nameKey )) )
            # A name in another verse might be because the verses are numbered differently
            for verseKey in actual - allowed:
                if verseKey[0] not in self.knownBooks or any( nearbyKey in expected and nearbyKey not in actual for nearbyKey in getNearbyVerses( verseKey, 5, set() ) ): continue
                added[usual].append( verseKey )

        def makeList( found:dict[str,list[VerseKey]] ) -> list[MovedName]:
            results = []
            for usual,verses in found.items():
                verses = sorted( (verseKey for verseKey in verses if verseKey[:2] not in skippedChapters), key=getSortKey )
                if verses: results.append( MovedName( usual, groups[usual][0], verses ) )
            return sorted( results, key=lambda result: (-len(result.verses),result.usual) )
        return makeList( missing ), makeList( added ), sorted( skippedChapters, key=lambda BBC: (bos_books_codes_py.get_reference_number( BBC[0] ),BBC[1]) )
    # end of ProperNamesChecker.findMissingAndAddedNames
# end of class ProperNamesChecker

# end of ProperNames.py
