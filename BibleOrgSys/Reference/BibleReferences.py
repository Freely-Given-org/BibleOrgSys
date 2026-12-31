#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# BibleReferences.py
#
# Module for handling Bible references including ranges
#
# Copyright (C) 2010-2022 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for creating and manipulating Bible references.

This module recognises and handles generic/international Bible references.
    The expected/allowed format is controlled by the Bible organisational system,
        which includes vernacular booknames, and particular punctuation systems (including allowedVerseSuffixes).
    So in English 'Gen 1:26' or 'Jud 5' or '1 Jhn 3:1a' may be acceptable Bible references.
    In other languages, the book abbreviations and punctuation will vary.

This module recognises and handles OSIS Bible references.
    They are of the form bookAbbreviation.chapterNumber.verseNumber
        e.g., Gen.1.1 or Exod.20.10 or 2Chr.7.6 or Jude.1.2
    Note that the book abbreviation is not a constant length
            and may also start with a digit
        and that the same separator is repeated.

However, the native Bible reference string format in this system is more tightly defined
    e.g., GEN_1:1 or EXO_20:10 or CH2_7:6 or JDE_1:2!b
We can see that
    1/ The Bible book code is always 3-characters, starting with a letter
        All letters are UPPERCASE
    2/ We use an underline character as the book / chapter separator
    3/ We use a colon as the chapter / verse separator
    4/ We treat all chapter and verse "number" fields as strings
    5/ Verse numbers can include a lowercase letter suffix a..d preceded by !
        representing very approximate portions of a verse
            a = first half of a verse
            b = second half of a verse
            c = final third of a verse
            d = final quarter of a verse
    6/ No spaces are ever allowed.
These are parsed in the VerseReferences module.

Internally, we represent it as a Bible reference tuple (BBB,C,V,S,) also called BCVS where
    BBB is the three-character UPPERCASE reference abbreviation
    C is the chapter number string (There are some examples of letters being used for chapter "numbers")
    V is the verse number string
    S is the suffix --  this can be:
        a single lowercase letter a-d (see above)
        W with a word number (first word is W1) or WxWy for an inclusive range (not including the surrounding spaces)
        L with a letter number (first letter is L1) or LxLy for an inclusive range.

OSIS defines reference ranges with hyphens
    e.g., Gen.1.1-Gen.1.2 or Gen.1.1-Gen.2.3 (inclusive)

Our ranges are slightly different (also inclusive)
    e.g., Gen_1:1-Gen_1:2 but Gen_1:1–Gen_2:3
    i.e., using a hyphen for a verse span but en-dash (–) for a span that crosses chapters or books.

OXES is different again using hyphens but tends to remove the second (redundant) book identifier
    e.g., Gen.1.1-1.2 (if I remember correctly)

Technical note: Our Bible reference parsers use state machines rather than regular expressions.
    Although this is longer and harder to debug, I believe it's able to give more informative error messages.
    Also, I think it's easier to make it more generic/international this way.
    If I'm wrong, please show me.
"""
from collections.abc import Iterator
from contextlib import contextmanager
import logging
import re

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
import bos_books_codes_py
from BibleOrgSys.Reference.BookCode import BookCode


EM_DASH = '—'
BBB_LIKE_RE = re.compile( r'[A-Z0-9]{3}' )

def _firstBBBInResult( result ) -> str|None:
    """ Find the first book code in a (possibly nested) parse result. """
    if isinstance( result, str ):
        return result if len(result)==3 and BBB_LIKE_RE.fullmatch( result ) and not result.isdigit() else None
    if isinstance( result, (tuple,list) ):
        for item in result:
            BBB = _firstBBBInResult( item )
            if BBB: return BBB
    return None
# end of _firstBBBInResult

def _warnAboutEmDashRanges( parseFunction ):
    """
    Decorator for the parse functions that warns (once for each book) about an em dash used for a range,
        e.g., BSB 'Psalms 1—41' (where an en dash or hyphen is usual).
    """
    def wrapper( self, referenceString:str, *args, **kwargs ):
        result = parseFunction( self, referenceString, *args, **kwargs )
        if EM_DASH in referenceString and getattr( self, '_emDashIsRangeCharacter', False ):
            defaultBBB = kwargs.get( 'defaultBBB' ) or (args[1] if len(args) > 1 else None)
            BBB = _firstBBBInResult( result if not isinstance( result, str ) else None ) or defaultBBB or 'unknown book'
            if BBB not in self._emDashRangeBooksWarned:
                self._emDashRangeBooksWarned.add( BBB )
                location = kwargs.get( 'location' ) or (args[0] if args else None)
                logging.warning( f"Em dash used for a range (rather than an en dash or hyphen) in Bible reference {referenceString!r}{f' at {location}' if location else ''}"
                                f" (only the first one for {BBB} is reported)" )
        return result
    wrapper.__name__, wrapper.__doc__ = parseFunction.__name__, parseFunction.__doc__
    return wrapper
# end of _warnAboutEmDashRanges


def _demoteToInfo( record:logging.LogRecord ) -> bool:
    """ A logging filter that changes warnings and errors to information (and drops them unless we're logging that much). """
    if logging.INFO < record.levelno < logging.CRITICAL: record.levelno, record.levelname = logging.INFO, 'INFO'
    return logging.getLogger().isEnabledFor( record.levelno )
# end of _demoteToInfo

@contextmanager
def quietReferenceMessages() -> Iterator[None]:
    """
    While this is active, warnings and errors (including those from the versification system) are only logged as information.

    This is for exporters, because they only want to know if some text is a reference that can be made into a link
        (e.g., a note might have other words before the reference, or it might be in a different language), so failing isn't a problem.
    """
    rootLogger = logging.getLogger()
    if _demoteToInfo in rootLogger.filters: yield; return # We're already inside another one
    rootLogger.addFilter( _demoteToInfo )
    try: yield
    finally: rootLogger.removeFilter( _demoteToInfo )
# end of quietReferenceMessages


BOOKLESS_REFERENCE_RE = re.compile( r'\d+(?:[:.]\d|[a-z]?\s*$|[a-z]?\s*[-–,;])' ) # e.g., 8:0 or 15 or 3-5 but not 1 Chr
PSALM_TITLE_WORD_RE = re.compile( r' [^\s\d.;,:()]+\.?(?=\s*(?:[;,)]|$))' ) # e.g., the last part of Psa 60 header or Psa 60 title; (in any language)
# Words that can come before a reference (if a capital letter or a number follows), e.g., the first part of See Job 9:8 or cf. 1 Cor 2:3
LEADING_REFERENCE_WORDS_RE = re.compile( r'(?<!\w)(?:[Ss]ee also|[Ss]ee|[Cc]f\.?|[Cc]ompare|[Vv]oir aussi|[Vv]oir)\s+(?=[^\W_a-z])' )
MORE_BOOK_NAME_WORDS_RE = re.compile( r'(?: [^\W\d_]+)+(?= \d)' ) # e.g., the last part of Song of Solomon 1:1


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "BibleReferences"
PROGRAM_NAME = "Bible References handler"
PROGRAM_VERSION = '0.41'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


# This is a hack because it's language dependant :-(
ignoredSuffixes = (' (LXX)',) # A hack to cope with these suffixes in cross-references and footnotes :(



class BibleReferenceBase:
    """
    Base class which provides some common functions for the others.
    """

    def __init__( self, BOSObject, BibleObject ) -> None: # The BibleObject passed by the superclass may be None
        """
        Initialize the object with necessary sub-systems.
            A Bible Organisation system, e.g., BibleOrganisationalSystem( 'RSV' )
                gives various things including:
                    a book order (useful for determining ranges that cross books)
                    a punctuation system
                    book names and deduced abbreviations
            Optional Bible object is a loaded Bible (based on InternalBible).
                We can use this to guess book names.
        """
        assert BOSObject
        self._BibleOrganisationalSystem = BOSObject
        if BibleOrgSysGlobals.debugFlag:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleReferenceBase: org={BOSObject.getOrganisationalSystemName()}" )

        # Handle things differently if we don't know the punctuation system
        punctuationSystemName = BOSObject.getOrganisationalSystemValue( 'punctuationSystem' )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'pSN', punctuationSystemName )
        if punctuationSystemName and punctuationSystemName!='None' and punctuationSystemName!='Unknown': # default (if we know the punctuation system)
            assert BibleObject is None
            self.punctuationDict = dict( self._BibleOrganisationalSystem.getPunctuationDict() ) # Our own copy, because we might add to it
            # Typeset ranges often use an en dash (e.g., BSB '3 John 1:1–4') or even an em dash (e.g., BSB 'Psalms 1—41'),
            #   so accept those as well as a hyphen (unless the punctuation system uses them for something else)
            otherPunctuation = ''.join( value for key,value in self.punctuationDict.items()
                                            if isinstance( value, str ) and not key.endswith( 'BridgeCharacter' ) )
            for bridgeKey in ('bookBridgeCharacter','chapterBridgeCharacter','verseBridgeCharacter'):
                bridgeCharacters = self.punctuationDict.get( bridgeKey )
                if bridgeCharacters and '-' in bridgeCharacters:
                    for dash in '–—':
                        if dash not in bridgeCharacters and dash not in otherPunctuation:
                            bridgeCharacters += dash
                    self.punctuationDict[bridgeKey] = bridgeCharacters
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleReferenceBase: punct={BOSObject.getPunctuationSystemName()}" )
        else: # else use a very generic punctuation system
            assert BibleObject is not None
            self.punctuationDict = { 'spaceAllowedAfterBCS': 'E',
                                    'booknameCase': 'ME',
                                    'booknameLength': '3',
                                    'punctuationAfterBookAbbreviation': '',
                                    'allowedVerseSuffixes': 'ab',
                                    'bookBridgeCharacter': '-–—', 'chapterBridgeCharacter': '-–—', 'verseBridgeCharacter': '-–—',
                                    'bookSeparator': ';', 'bookChapterSeparator': ' ', 'chapterSeparator': ';', 'chapterVerseSeparator': ':.', 'verseSeparator': ',',
                                    'startQuoteLevel1': '“', 'startQuoteLevel2': '‘', 'startQuoteLevel3': '“', 'startQuoteLevel4': '',
                                    'endQuoteLevel1': '”', 'endQuoteLevel2': '’', 'endQuoteLevel3': '”', 'endQuoteLevel4': '',
                                    'sentenceCapitalisation': 'Y', 'properNounCapitalisation': 'Y',
                                    'statementTerminator': '.', 'questionTerminator': '?', 'exclamationTerminator': '!',
                                    'commaPauseCharacter': ',', }
        self._emDashIsRangeCharacter = any( EM_DASH in self.punctuationDict.get( bridgeKey, '' )
                            for bridgeKey in ('bookBridgeCharacter','chapterBridgeCharacter','verseBridgeCharacter') )
        self._emDashRangeBooksWarned:set[str] = set() # So we only warn about the first em dash range for each book

        # Handle things differently if we don't know the vernacular book names
        booksNamesSystemName = BOSObject.getOrganisationalSystemValue( 'booksNamesSystem' )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'bNSN', booksNamesSystemName )
        if booksNamesSystemName and booksNamesSystemName!='None' and booksNamesSystemName!='Unknown': # default (if we know the book names system)
            #assert BibleObject is not None
            self.getBookNameFunction = self._BibleOrganisationalSystem.getBookName
            getBookAbbreviationFunction = self._BibleOrganisationalSystem.getBookAbbreviation
            self.getBBBFromText = self._BibleOrganisationalSystem.getBBBFromText # This is the function that finds a book code from the vernacular name or abbreviation
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleReferenceBase: bns={BOSObject.getBooksNamesSystemName()}" )
        else: # else use our local functions from our deduced book names
            assert BibleObject is not None
            self.getBookNameFunction = BibleObject.getAssumedBookName # from InternalBible (which gets it from InternalBibleBook)
            getBookAbbreviationFunction = None
            self.getBBBFromText = BibleObject.guessXRefBBB
    # end of BibleReferenceBase:__init__
# end of class BibleReferenceBase



class BibleSingleReference( BibleReferenceBase ):
    """
    Class for creating and manipulating single Bible reference objects (no range allowed).
        Use this class only if a Bible reference must be just a single Bible verse.

    Uses a state-machine (rather than regular expressions) because I think it can give better error and warning messages.
        Not fully tested for all exceptional cases.

    This class is not so generally useful. Use the BibleReferenceList class for most cases (beause it also handles lists and ranges).
        Only use this class if you really want to enforce that it's only a reference to a single verse.
    """

    def __init__( self, BOSObject, BibleObject=None ) -> None:
        """ Initialize the object with necessary sub-systems. """
        assert BOSObject
        BibleReferenceBase.__init__( self, BOSObject, BibleObject ) # Initialise the base class
        self.objectNameString = 'Bible single reference object'
        self.objectTypeString = 'BibleSingleReference'
        self.reference = ()
    # end of BibleSingleReference:__init__

    def __str__( self ) -> str:
        """
        This method returns the string representation of a Bible object.

        @return: the name of a Bible object formatted as a string
        @rtype: string
        """
        result = "Bible Single Reference object"
        if self.reference: result += ('\n' if result else '') + f"  {str(self.reference)}"
        return result
    # end of BibleSingleReference:__str__

    @_warnAboutEmDashRanges
    def parseReferenceString( self, referenceString:str ) -> tuple[bool,bool,str,str,str,str]:
        """
        Returns a 6-tuple with True/False result, haveWarnings, BBB, C, V, S
        """
        assert referenceString
        haveWarnings, haveErrors = False, False
        strippedReferenceString = referenceString.strip()
        if strippedReferenceString != referenceString:
            logging.warning( f"Reference string {referenceString!r} contains surrounding space(s)" )
            haveWarnings = True
        adjustedReferenceString = strippedReferenceString
        for value in ignoredSuffixes:
            adjustedReferenceString = adjustedReferenceString.replace( value, '' )
        #statusList = {0:"gettingBookname", 1:"gettingBCSeparator", 2:"gettingChapter", 3:"gettingVerse", 4:"gotCV", 5:"done", 9:"finished"}
        status, bookNameOrAbbreviation, BBB, C, V, S, spaceCount = 0, '', None, '', '', '', 0
        for nn, char in enumerate(adjustedReferenceString):
            nnn = referenceString.find( char, nn ) # Best guess of where this char might be in the original reference string (which we will display to users in error messages)
            if nnn!=nn: # Well the character wasn't exactly where we expected it
                assert adjustedReferenceString != referenceString # but this can happen if we messed with the string
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "nnn!=nn", nn, nnn, "'"+referenceString+"'", "'"+adjustedReferenceString+"'" )
            #if referenceString.startswith('Num 22'):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  BSR status: {status}:{statusList[status]} -- got {char!r}", haveErrors, haveWarnings )
            if status == 0: # Getting bookname (with or without punctuation after book abbreviation)
                if char.isalnum(): # doesn't include spaces
                    if char.isdigit() and bookNameOrAbbreviation: # Could this be the chapter number?
                        BBB = self.getBBBFromText( bookNameOrAbbreviation )
                        if BBB is None: # Don't seem to have a valid bookname yet
                            bookNameOrAbbreviation += char
                            continue
                        # else it seems we have a valid bookname -- let's assume this might be the chapter number
                        logging.error( f"It seems that the bookname might be joined onto the chapter number at position {nnn} ({referenceString[nnn]}) in Bible reference {referenceString!r}" )
                        status = 2 # Start getting the chapter number immediately (no "continue" here)
                    else:
                        bookNameOrAbbreviation += char
                        continue
                elif bookNameOrAbbreviation and char == ' ': # Could be something like 1 Cor
                    # A number alone (like the 3 of 3 John) isn't a book name, even if a guess could match it to one
                    BBB = None if bookNameOrAbbreviation.isdigit() else self.getBBBFromText( bookNameOrAbbreviation )
                    if BBB is None: # Don't seem to have a valid bookname yet
                        bookNameOrAbbreviation += char
                    else: # we have a valid bookname
                        status = 2 # Start getting the chapter number
                    continue
                elif 'punctuationAfterBookAbbreviation' in self.punctuationDict and char in self.punctuationDict['punctuationAfterBookAbbreviation']:
                    BBB = self.getBBBFromText( bookNameOrAbbreviation )
                    status = 1 # Default to getting BCS
                    if BBB is None:
                        logging.error( f"Invalid {bookNameOrAbbreviation!r} bookname at position {nnn} in Bible reference {referenceString!r}" )
                        haveErrors = True
                    else: # we found an unambiguous bookname
                        shortBookName = self.getBookNameFunction( BBB )
                        if shortBookName == bookNameOrAbbreviation: # they entered the full bookname -- we didn't really expect this punctuation
                            if char in self.punctuationDict['bookChapterSeparator']: # ok, they are the same character
                                status = 2 # Just accept this as the BCS and go get the chapter number
                            else:
                                logging.warning( f"Didn't expect {self.punctuationDict['punctuationAfterBookAbbreviation']!r} punctuationAfterBookAbbreviation when the full book name was given at position {nnn} in {referenceString!r}" )
                                haveWarnings = True
                    continue
                elif char in self.punctuationDict['bookChapterSeparator'] or char=='_':
                    BBB = self.getBBBFromText( bookNameOrAbbreviation )
                    if BBB is None:
                        logging.error( f"Invalid {bookNameOrAbbreviation!r} bookname in Bible reference {referenceString!r}" )
                        haveErrors = True
                    else: # we found an unambiguous bookname
                        shortBookName = self.getBookNameFunction( BBB )
                        if shortBookName != bookNameOrAbbreviation: # they didn't enter the full bookname -- we really expect the punctuationAfterBookAbbreviation
                            if 'punctuationAfterBookAbbreviation' in self.punctuationDict and self.punctuationDict['punctuationAfterBookAbbreviation']:
                                logging.warning( f"Missing {self.punctuationDict['punctuationAfterBookAbbreviation']!r} punctuationAfterBookAbbreviation when the book name abbreviation was given at position {nnn} ({referenceString[nnn]}) in {referenceString!r}" )
                                haveWarnings = True
                    spaceCount = 1 if char==' ' else 0
                    status = 2 # getting chapter number
                    continue
                else:
                    if ' ' in bookNameOrAbbreviation:
                        if bookNameOrAbbreviation.startswith('1 ') or bookNameOrAbbreviation.startswith('2 ') \
                        or bookNameOrAbbreviation.startswith('I ') or bookNameOrAbbreviation.startswith('II '):
                            if BibleOrgSysGlobals.strictCheckingFlag: # It's a common style (e.g., 1 Chr. 1:1) that we can still parse
                                logging.warning( "BibleSingleReference.parseReferenceString " + f"Unexpected space after book number when getting book name in Bible reference {referenceString!r}" )
                            haveWarnings = True
                            ixSP = bookNameOrAbbreviation.index( ' ' )
                            bookNameOrAbbreviation = bookNameOrAbbreviation[0] + bookNameOrAbbreviation[ixSP+1:] # Remove the space
                    if ' ' in bookNameOrAbbreviation:
                        logging.error( "BibleSingleReference.parseReferenceString " + f"Unable to deduce book name from {bookNameOrAbbreviation!r} in Bible reference {referenceString!r}" )
                        haveErrors = True
                    else:
                        logging.error( f"Unexpected {char!r} character when getting book name at position {nnn} in Bible reference {referenceString!r}" )
                        haveErrors = True
                    if len(bookNameOrAbbreviation)>4: break # Best to break here I think since we've been unsuccessful at finding a book name
                    continue
            if status == 1: # Getting book chapter separator
                if char in self.punctuationDict['bookChapterSeparator']:
                    BBB = self.getBBBFromText( bookNameOrAbbreviation )
                    if BBB is None:
                        logging.error( f"Invalid {bookNameOrAbbreviation!r} bookname in Bible reference {referenceString!r}" )
                        haveErrors = True
                    spaceCount = 1 if char==' ' else 0
                    status = 2
                    continue
                elif char.isdigit(): # Must have missed the BCS
                    logging.warning( f"Missing {self.punctuationDict['bookChapterSeparator']!r} book/chapter separator when the book name abbreviation was given in {referenceString!r}" )
                    haveWarnings = True
                    status = 2 # Fall through below
                else:
                    logging.error( f"Unexpected {char!r} character in Bible reference {referenceString!r} when getting book/chapter separator" )
                    haveErrors = True
                    continue
            if status == 2: # Getting chapter number (or could be the verse number of a one chapter book)
                if char==' ' and not C:
                    spaceCount += 1
                elif char.isdigit():
                    if self.punctuationDict['spaceAllowedAfterBCS']=='Y' and spaceCount<1:
                        logging.warning( f"Missing space after bookname in Bible reference {referenceString!r}" )
                        haveWarnings = True
                    elif self.punctuationDict['spaceAllowedAfterBCS']=='N' or spaceCount>1:
                        logging.warning( f"Extra space(s) after bookname in Bible reference {referenceString!r}" )
                        haveWarnings = True
                    C += char
                elif char in self.punctuationDict['allowedVerseSuffixes'] and not S: # Could be like verse 5b
                    S = char
                elif C and char in self.punctuationDict['chapterVerseSeparator']:
                    status = 3 # Start getting the verse number
                else:
                    logging.error( f"Unexpected {char!r} character when getting {BBB} chapter number at position {nnn} in Bible reference {referenceString!r}" )
                    haveErrors = True
                    break # Seems better to break on this one or else we get an error for every following character (e.g., 'Psa 59 header')
                continue
            if status == 3: # Getting verse number
                if char == ' ' and not V:
                    logging.warning( f"Extra space(s) after chapter in {BBB} Bible reference {referenceString!r}" )
                    haveWarnings = True
                elif char.isdigit():
                    V += char
                elif char in self.punctuationDict['allowedVerseSuffixes'] and not S: # Could be like verse 5b
                    S = char
                else:
                    logging.error( f"BSR: Unexpected {char!r} character when getting {BBB} {C}: verse number at position {nnn} in Bible reference {referenceString!r}" )
                    haveErrors = True
                    if V: status = 4
                    else: break # Seems better to break on this one or else we get lots of errors (e.g., if a fr is left open in a footnote)
                continue
        if status == 3: # Got a C but still getting the V hopefully
            if V: status = 4
        if len(S) > 1:
            logging.error( f"Unexpected long {BBB!r} suffix in {S} Bible reference {referenceString!r}" )
            haveErrors = True
            S = S[0] # Just take the first one
        if BBB is not None:
            if status==2 and C and self._BibleOrganisationalSystem.isSingleChapterBook( BBB ): # Have a single chapter book and what we were given is presumably the verse number
                V = C
                C = '1'
                status = 4
            if status>=4 and not haveErrors:
                if self._BibleOrganisationalSystem.isValidBCVRef( (BBB, C, V, S), referenceString ):
                    status = 9
        self.reference = (BBB, C, V, S,)
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BSR final status: {status}:{statusList[status]} -- got {self.referenceList!r}from {referenceString!r}\n" )
        return status==9 and not haveErrors, haveWarnings, BBB, C, V, S
    # end of BibleSingleReference:parseReferenceString
# end of class BibleSingleReference



class BibleSingleReferences( BibleReferenceBase ):
    """
    Class for creating and manipulating a list of multiple Bible reference objects (no ranges allowed).
        Use this class only if a Bible reference must be just a list of single Bible verses.

    Uses a state-machine (rather than regular expressions) because I think it can give better error and warning messages.
        Not fully tested for all exceptional cases.

    This class is not so generally useful. Use the BibleReferenceList class for most cases (beause it also handles ranges).
        Only use this class if you really want to enforce that it's only references to single verses.
    """

    def __init__( self, BOSObject, BibleObject=None ) -> None:
        """ Initialize the object with necessary sub-systems. """
        assert BOSObject
        BibleReferenceBase.__init__( self, BOSObject, BibleObject ) # Initialise the base class
        self.objectNameString = 'Bible single references object'
        self.objectTypeString = 'BibleSingleReferences'
        self.referenceList = []
    # end of BibleSingleReferences:__init__

    def __str__( self ) -> str:
        """
        This method returns the string representation of a Bible object.

        @return: the name of a Bible object formatted as a string
        @rtype: string
        """
        result = "Bible Single References Object"
        if self.referenceList: result += ('\n' if result else '') + f"  {self.referenceList}"
        return result
    # end ofBibleSingleReferences: __str__

    @_warnAboutEmDashRanges
    def parseReferenceString( self, referenceString:str ) -> tuple[bool,bool,list[tuple[str,str,str,str]]]:
        """
        Returns a tuple with True/False result, haveWarnings, list of (BBB, C, V, S) tuples
        """

        def saveReference( BBB:BookCode, C:str, V:str, S, refList ) -> None:
            """ Checks the reference info then saves it as a referenceTuple in the refList. """
            nonlocal haveErrors, haveWarnings
            if len(S) > 1:
                logging.error( f"Unexpected long {BBB!r} suffix in {S} Bible reference {referenceString!r}" )
                haveErrors = True
                S = S[0] # Just take the first one
            refTuple = ( BBB, C, V, S, )
            if refTuple in refList:
                logging.warning( f"Reference {refTuple} is repeated in Bible reference {referenceString!r}" )
                haveWarnings = True
            if BBB is None or not self._BibleOrganisationalSystem.isValidBCVRef( refTuple, referenceString ):
                haveErrors = True
            refList.append( refTuple )
        # end of saveReference

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {referenceString!r}" )
        assert referenceString
        haveWarnings, haveErrors = False, False
        strippedReferenceString = referenceString.strip()
        if strippedReferenceString != referenceString:
            logging.warning( f"Reference string {referenceString!r} contains surrounding space(s)" )
            haveWarnings = True
        adjustedReferenceString = strippedReferenceString
        for value in ignoredSuffixes:
            adjustedReferenceString = adjustedReferenceString.replace( value, '' )
        #statusList = {0:"gettingBookname", 1:"gettingBCSeparator", 2:"gettingChapter", 3:"gettingVerse", 4:"gettingNextBorC", 5:"done", 9:"finished"}
        status, bookNameOrAbbreviation, BBB, C, V, S, spaceCount, refList = 0, '', None, '', '', '', 0, []
        for nn, char in enumerate(adjustedReferenceString):
            nnn = referenceString.find( char, nn ) # Best guess of where this char might be in the original reference string (which we will display to users in error messages)
            if nnn!=nn: # Well the character wasn't exactly where we expected it
                assert adjustedReferenceString != referenceString # but this can happen if we messed with the string
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "nnn!=nn", nn, nnn, "'"+referenceString+"'", "'"+adjustedReferenceString+"'" )
            #if referenceString.startswith('Num 22'):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  BSRs status: {status}:{statusList[status]} -- got {char!r}", haveErrors, haveWarnings )
            if status == 0: # Getting bookname (with or without punctuation after book abbreviation)
                if char.isalnum(): # doesn't include spaces
                    if char.isdigit() and bookNameOrAbbreviation: # Could this be the chapter number?
                        BBB = self.getBBBFromText( bookNameOrAbbreviation )
                        if BBB is None: # Don't seem to have a valid bookname yet
                            bookNameOrAbbreviation += char
                            continue
                        # else it seems we have a valid bookname -- let's assume this might be the chapter number
                        logging.error( f"It seems that the bookname might be joined onto the chapter number at position {nnn} in Bible reference {referenceString!r}" )
                        status = 2 # Start getting the chapter number immediately (no "continue" here)
                    else:
                        bookNameOrAbbreviation += char
                        continue
                elif bookNameOrAbbreviation and char == ' ': # Could be something like 1 Cor
                    # A number alone (like the 3 of 3 John) isn't a book name, even if a guess could match it to one
                    BBB = None if bookNameOrAbbreviation.isdigit() else self.getBBBFromText( bookNameOrAbbreviation )
                    if BBB is None: # Don't seem to have a valid bookname yet
                        bookNameOrAbbreviation += char
                    else: # we have a valid bookname
                        status = 2 # Start getting the chapter number
                    continue
                elif 'punctuationAfterBookAbbreviation' in self.punctuationDict and char in self.punctuationDict['punctuationAfterBookAbbreviation']:
                    BBB = self.getBBBFromText( bookNameOrAbbreviation )
                    status = 1 # Default to getting BCS
                    if BBB is None:
                        logging.error( f"Invalid {bookNameOrAbbreviation!r} bookname at position {nnn} in Bible reference {referenceString!r}" )
                        haveErrors = True
                    else: # we found an unambiguous bookname
                        shortBookName = self.getBookNameFunction( BBB )
                        if shortBookName == bookNameOrAbbreviation: # they entered the full bookname -- we didn't really expect this punctuation
                            if char in self.punctuationDict['bookChapterSeparator']: # ok, they are the same character
                                status = 2 # Just accept this as the BCS and go get the chapter number
                            else:
                                logging.warning( f"Didn't expect {self.punctuationDict['punctuationAfterBookAbbreviation']!r} punctuationAfterBookAbbreviation when the full book name was given at position {nnn} in {referenceString!r}" )
                                haveWarnings = True
                    continue
                elif char in self.punctuationDict['bookChapterSeparator'] or char=='_':
                    BBB = self.getBBBFromText( bookNameOrAbbreviation )
                    if BBB is None:
                        logging.error( f"Invalid {bookNameOrAbbreviation!r} bookname in Bible reference {referenceString!r}" )
                        haveErrors = True
                    else: # we found an unambiguous bookname
                        shortBookName = self.getBookNameFunction( BBB )
                        if shortBookName != bookNameOrAbbreviation: # they didn't enter the full bookname -- we really expect the punctuationAfterBookAbbreviation
                            if 'punctuationAfterBookAbbreviation' in self.punctuationDict and self.punctuationDict['punctuationAfterBookAbbreviation']:
                                logging.warning( f"Missing {self.punctuationDict['punctuationAfterBookAbbreviation']!r} punctuationAfterBookAbbreviation when the book name abbreviation was given at position {nnn} ({referenceString[nnn]}) in {referenceString!r}" )
                                haveWarnings = True
                    spaceCount = 1 if char==' ' else 0
                    status = 2 # getting chapter number
                    continue
                else:
                    if ' ' in bookNameOrAbbreviation:
                        if bookNameOrAbbreviation.startswith('1 ') or bookNameOrAbbreviation.startswith('2 ') \
                        or bookNameOrAbbreviation.startswith('I ') or bookNameOrAbbreviation.startswith('II '):
                            if BibleOrgSysGlobals.strictCheckingFlag: # It's a common style (e.g., 1 Chr. 1:1) that we can still parse
                                logging.warning( "BibleSingleReferences.parseReferenceString " + f"Unexpected space after book number when getting book name in Bible reference {referenceString!r}" )
                            haveWarnings = True
                            ixSP = bookNameOrAbbreviation.index( ' ' )
                            bookNameOrAbbreviation = bookNameOrAbbreviation[0] + bookNameOrAbbreviation[ixSP+1:] # Remove the space
                    if ' ' in bookNameOrAbbreviation:
                        logging.error( "BibleSingleReferences.parseReferenceString " + f"Unable to deduce book name from {bookNameOrAbbreviation!r} in Bible reference {referenceString!r}" )
                        haveErrors = True
                    else:
                        logging.error( f"Unexpected {char!r} character when getting book name at position {nnn} in Bible reference {referenceString!r}" )
                        haveErrors = True
                    if len(bookNameOrAbbreviation)>4: break # Best to break here I think since we've been unsuccessful at finding a book name
                    continue
            if status == 1: # Getting book chapter separator
                if char in self.punctuationDict['bookChapterSeparator']:
                    BBB = self.getBBBFromText( bookNameOrAbbreviation )
                    if BBB is None:
                        logging.error( f"Invalid {bookNameOrAbbreviation!r} bookname in Bible reference {referenceString!r}" )
                        haveErrors = True
                    spaceCount = 1 if char==' ' else 0
                    status = 2
                    continue
                elif char.isdigit(): # Must have missed the BCS
                    logging.warning( f"Missing {self.punctuationDict['bookChapterSeparator']!r} book/chapter separator when the book name abbreviation was given in {referenceString!r}" )
                    haveWarnings = True
                    status = 2 # Fall through below
                else:
                    logging.error( f"Unexpected {char!r} character in Bible reference {referenceString!r} when getting book/chapter separator" )
                    haveErrors = True
                    continue
            if status == 2: # Getting chapter number (or could be the verse number of a one chapter book)
                if char==' ' and not C:
                    spaceCount += 1
                elif char.isdigit():
                    if self.punctuationDict['spaceAllowedAfterBCS']=='Y' and spaceCount<1:
                        logging.warning( f"Missing space after bookname in Bible reference {referenceString!r}" )
                        haveWarnings = True
                    elif self.punctuationDict['spaceAllowedAfterBCS']=='N' or spaceCount>1:
                        logging.warning( f"Extra space(s) after bookname in Bible reference {referenceString!r}" )
                        haveWarnings = True
                    C += char
                elif char in self.punctuationDict['allowedVerseSuffixes'] and not S: # Could be like verse 5b
                    S = char
                elif C and char in self.punctuationDict['chapterVerseSeparator']:
                    status = 3 # Start getting the verse number
                else:
                    logging.error( f"Unexpected {char!r} character when getting {BBB} chapter number at position {nnn} in Bible reference {referenceString!r}" )
                    haveErrors = True
                    break # Seems better to break on this one or else we get an error for every following character (e.g., 'Psa 59 header')
                continue
            if status == 3: # Getting verse number
                if char == ' ' and not V:
                    logging.warning( f"Extra space(s) after chapter in {BBB} Bible reference {referenceString!r}" )
                    haveWarnings = True
                elif char.isdigit():
                    V += char
                elif char in self.punctuationDict['allowedVerseSuffixes'] and not S: # Could be like verse 5b
                    S = char
                elif V and char in self.punctuationDict['verseSeparator']:
                    saveReference( BBB, C, V, S, refList )
                    V, S = '', ''
                elif V and (char in self.punctuationDict['chapterSeparator'] or char in self.punctuationDict['bookSeparator']):
                    saveReference( BBB, C, V, S, refList )
                    V, S = '', ''
                    if self.punctuationDict['chapterSeparator'] == self.punctuationDict['bookSeparator']:
                        temp, spaceCount = '', 0
                        status = 4 # We don't know what to expect next
                    elif char in self.punctuationDict['chapterSeparator']:
                        C = ''
                        status = 2 # Get the next chapter number
                    elif char in self.punctuationDict['bookSeparator']:
                        bookNameOrAbbreviation, BBB, C = '', None, ''
                        status = 0 # Get the next book name abbreviation
                else:
                    logging.error( f"BSRs: Unexpected {char!r} character when getting {BBB} {C}: verse number at position {nnn} in Bible reference {referenceString!r}" )
                    haveErrors = True
                    if V:
                        saveReference( BBB, C, V, S, refList )
                        V, S = '', ''
                    break # Seems better to break on this one or else we get lots of errors (e.g., if a fr is left open in a footnote)
                continue
            if status == 4: # Getting the next chapter number or book name (not sure which)
                if char == ' ' and not temp:
                    if spaceCount:
                        logging.warning( f"Extra space(s) after chapter or book separator in {BBB} Bible reference {referenceString!r}" )
                        haveWarnings = True
                    spaceCount += 1
                elif char.isalnum():
                    temp += char
                elif 'punctuationAfterBookAbbreviation' in self.punctuationDict and char in self.punctuationDict['punctuationAfterBookAbbreviation']:
                    bookNameOrAbbreviation = temp
                    BBB = self.getBBBFromText( bookNameOrAbbreviation )
                    C, status = '', 1 # Default to getting BCS
                    if BBB is None:
                        logging.error( f"Invalid {bookNameOrAbbreviation!r} bookname in Bible reference {referenceString!r}" )
                        haveErrors = True
                    else: # we found an unambiguous bookname
                        shortBookName = self.getBookNameFunction( BBB )
                        if shortBookName == bookNameOrAbbreviation: # they entered the full bookname -- we didn't really expect this punctuation
                            if char in self.punctuationDict['bookChapterSeparator']: # ok, they are the same character
                                status = 2 # Just accept this as the BCS and go get the chapter number
                            else:
                                logging.warning( f"Didn't expect {self.punctuationDict['punctuationAfterBookAbbreviation']!r} punctuationAfterBookAbbreviation when the full book name was given in {referenceString!r}" )
                                haveWarnings = True
                else:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Got {temp!r}" )
                    if char in self.punctuationDict['chapterVerseSeparator'] and temp and temp.isdigit(): # Assume it's a follow on chapter number
                        C = temp
                        status = 3 # Now get the verse number
                    elif char in self.punctuationDict['bookChapterSeparator']:
                        bookNameOrAbbreviation = temp
                        BBB = self.getBBBFromText( bookNameOrAbbreviation )
                        if BBB is None:
                            logging.error( f"Invalid {bookNameOrAbbreviation!r} bookname in Bible reference {referenceString!r}" )
                            haveErrors = True
                        C, V, S = '', '', ''
                        spaceCount = 1 if char==' ' else 0
                        status = 2 # Start getting the chapter number
                    else:
                        logging.error( f"Unexpected {char!r} character in Bible reference {referenceString!r} when getting book name" )
                        haveErrors = True
                continue
        if status==3: # Got a C but still getting the V hopefully
            if V: status = 4
        if BBB is not None:
            if status==2 and C and self._BibleOrganisationalSystem.isSingleChapterBook( BBB ): # Have a single chapter book and what we were given is presumably the verse number
                V = C
                C = '1'
                status = 4
            if status>=4 and not haveErrors:
                saveReference( BBB, C, V, S, refList )
                status = 9
        self.referenceList = refList
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BSRs final status: {status}:{statusList[status]} -- got {self.referenceList!r}from {referenceString!r}\n" )
        return status==9 and not haveErrors, haveWarnings, self.referenceList
    # end of BibleSingleReferences:parseReferenceString
# end of class BibleSingleReferences



class BibleReferenceList( BibleReferenceBase ):
    """
    Class for creating and manipulating a list of multiple Bible reference objects including optional ranges.
        Use this class unless a Bible reference must be just a single Bible verse or a list of single verses.

    Uses a state-machine (rather than regular expressions) because I think it can give better error and warning messages.
        Not fully tested yet for all exceptional cases.

    __init__ creates the object
    __str__ gives a brief prose description of the object
    makeReferenceString makes a reference string out of a tuple
    parseReferenceString makes a tuple out of a reference string
    parseOSISReferenceString makes a tuple out of an OSIS reference string
    getReferenceList returns our internal reference list of tuples, optionally expanded across ranges
    getOSISRefList converts our internal reference list of tuples to an OSIS reference string
    parseToOSIS attempts to convert a vernacular reference string to an OSIS reference string
    containsReferenceTuple sees if the reference tuple is in our internal list
    containsReference see if the BBB,C,V,S reference is in our internal list
    """

    def __init__( self, BOSObject, BibleObject=None ) -> None:
        """ Initialize the object with necessary sub-systems.
                A Bible Organisation system, e.g., BibleOrganisationalSystem( 'RSV' )
                    gives various things including:
                        a book order (useful for determining ranges that cross books)
                        a punctuation system
                        book names and deduced abbreviations
                Optional Bible object is a loaded Bible (based on InternalBible).
                    We can use this to guess book names.
        """
        assert BOSObject
        BibleReferenceBase.__init__( self, BOSObject, BibleObject ) # Initialise the base class
        self.objectNameString = 'Bible reference list object'
        self.objectTypeString = 'BibleReferenceList'
        self.referenceList = []
    # end of BibleReferenceList.__init__

    def __str__( self ) -> str:
        """
        This method returns- the string representation of a Bible Range References object.

        @return: the name of a Bible object formatted as a string
        @rtype: string
        """
        result = "Bible Range References object"
        if self.referenceList: result += ('\n' if result else '') + f"  {self.referenceList}"
        return result
    # end of BibleReferenceList.__str__

    def makeReferenceString( self, refTuple:tuple[str,str,str|None,str|None], location:str|None=None ) -> str:
        """
        Makes a string out of a reference tuple
        """
        assert refTuple
        lenRef = len( refTuple )
        if lenRef == 2: (BBB, C), V, S = refTuple, '', ''
        elif lenRef == 3: (BBB, C, V), S = refTuple, ''
        elif lenRef == 4: BBB, C, V, S = refTuple
        else: logging.error( f"Unrecognized {refTuple} parameter to makeReferenceString" ); return None

        BnC = self.punctuationDict['booknameCase'] if isinstance(self.punctuationDict['booknameCase'],str) else self.punctuationDict['booknameCase'][0]
        BCS = self.punctuationDict['bookChapterSeparator'] if isinstance(self.punctuationDict['bookChapterSeparator'],str) else self.punctuationDict['bookChapterSeparator'][0]
        CVS = self.punctuationDict['chapterVerseSeparator'] if isinstance(self.punctuationDict['chapterVerseSeparator'],str) else self.punctuationDict['chapterVerseSeparator'][0]

        if BBB[0].isdigit(): # Have a book name like 1SA
            assert "Should never happen I think" == BBB
            BBBstr = BBB[0] + ( BBB[1:] if BnC=='U' else BBB[1:].lower() if BnC=='L' else BBB[1:].capitalize() )
        else:
            BBBstr = BBB if BnC=='U' else BBB.lower() if BnC=='L' else BBB.capitalize()
        if self._BibleOrganisationalSystem.isSingleChapterBook( BBB ):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "makeReferenceString-iSCB", refTuple, location )
            if C!='1': logging.error( f"makeReferenceString: Expected chapter number to be 1 (not {location!r}) for this {C} single chapter book (from {BBB} at {refTuple})" )
            resultString = f"{BBBstr}{BCS}{' ' if self.punctuationDict['spaceAllowedAfterBCS']=='Y' else ''}{V}"
        else: # it's a book with multiple chapters
            resultString = f"{BBBstr}{BCS}{' ' if self.punctuationDict['spaceAllowedAfterBCS']=='Y' else ''}{C}{CVS}{V}"
        return resultString
    # end of BibleReferenceList.makeReferenceString

    @_warnAboutEmDashRanges
    def parseReferenceString( self, referenceString:str, location:str|None=None, defaultBBB:BookCode|None=None ) -> tuple[bool,bool,list[tuple[str,str,str,str]]]:
        """
        A complex state machine that
        returns a tuple with True/False result, haveWarnings, list of (BBB, C, V, S) tuples.
            A range is expressed as a tuple containing a pair of (BBB, C, V, S) tuples.

        All parsed references are checked for validity against the versification system.
        The optional location is a string that helps in error/warning messages.
        The optional defaultBBB is used for a reference without a book name (e.g., 8:0 in a footnote origin),
            and also allows verse 0 (e.g., for a psalm heading).

        We could rewrite this using RegularExpressions, but would it be able to give such precise formatting error messages?
        """

        def saveReference( BBB:BookCode, C:str, V:str, S:str, refList:list[tuple[str,str,str,str]] ) -> None:
            """ Checks the reference info then saves it as a referenceTuple in the refList. """
            nonlocal haveErrors, haveWarnings, totalVerseList
            if len(S) > 1:
                logging.error( f"Unexpected long {BBB!r} suffix in {S} Bible reference {referenceString!r}" )
                haveErrors = True
                S = S[0] # Just take the first one
            refTuple = ( BBB, C, V, S, )
            if refTuple in refList:
                logging.warning( f"Reference {refTuple} is repeated in Bible reference {referenceString!r}" )
                haveWarnings = True
            if BBB is None or not self._BibleOrganisationalSystem.isValidBCVRef( refTuple, referenceString, extended=defaultBBB is not None ):
                haveErrors = True
            refList.append( refTuple )
            totalVerseList.append( refTuple )
        # end of saveReference


        def saveStartReference( BBB:BookCode, C:str, V:str, S:str ) -> None:
            """ Checks the reference info then saves it as a referenceTuple. """
            nonlocal haveErrors, haveWarnings, startReferenceTuple
            if len(S) > 1:
                logging.error( f"Unexpected long {BBB!r} suffix in {S} Bible reference {referenceString!r}" )
                haveErrors = True
                S = S[0] # Just take the first one
            startReferenceTuple = ( BBB, C, V, S, )
            if BBB is None or not self._BibleOrganisationalSystem.isValidBCVRef( startReferenceTuple, referenceString, extended=defaultBBB is not None ):
                haveErrors = True
        # end of saveStartReference


        def saveReferenceRange( startTuple:tuple[str,str,str,str], BBB:BookCode, C:str, V:str, S:str, refList:list[tuple[str,str,str,str]] ) -> None:
            """
            Checks the reference info then saves it as a referenceTuple in the refList.
            """
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                fnPrint( DEBUGGING_THIS_MODULE, f"BibleReferences.saveReferenceRange( startTuple={startTuple}, {BBB}, {C}:{V}, S={S}, refList={refList}" )
            if V and not S and V[-1] in ('a','b','c',): # Remove the suffix
                S = V[-1]; V = V[:-1]
            if V=='3O': V = '30' # Fix a bug in byr-w.usfm
            if not BBB:
                logging.error( f"saveReferenceRange: Missing BBB parameter from {BBB} Bible reference {referenceString!r}" )
            if not C:
                logging.error( f"saveReferenceRange: Missing C parameter from {BBB} Bible reference {referenceString!r}" )
            elif C!='-1' and not C.isdigit():
                logging.error( f"saveReferenceRange: Non-digit {repr(C)} C parameter from {BBB} Bible reference {referenceString!r}" )
            if not V:
                if startTuple[2]: # Not just a chapter range (e.g., Psa 1–41)
                    logging.error( f"saveReferenceRange: Missing V parameter from {BBB} Bible reference {referenceString!r}" )
            elif not V.isdigit():
                logging.error( f"saveReferenceRange: Non-digit {repr(V)} V parameter from {BBB} Bible reference {referenceString!r}" )
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                assert BBB is None or len(BBB) == 3
                assert not C or C.isdigit() # Should be no suffix on C (although it can be blank if the reference is for a whole book)
                assert not V or V.isdigit() # Should be no suffix on V (although it can be blank if the reference is for a whole chapter)
                assert not S or len(S)==1 and S.isalpha() # Suffix should be only one lower-case letter if anything

            nonlocal haveErrors, haveWarnings, totalVerseList
            if len(S) > 1:
                logging.error( f"saveReferenceRange: Unexpected long {BBB!r} suffix in {S} Bible reference {referenceString!r}" )
                haveErrors = True
                S = S[0] # Just take the first one
            finishTuple = ( BBB, C, V, S, )
            if BBB is None or not self._BibleOrganisationalSystem.isValidBCVRef( finishTuple, referenceString, extended=defaultBBB is not None ): # No error messages here because it will be caught at expandCVRange below
                haveErrors = True # Just set this flag
            rangeTuple = (startTuple, finishTuple,)
            verseList = self._BibleOrganisationalSystem.expandCVRange( startTuple, finishTuple, referenceString, self._BibleOrganisationalSystem )
            if verseList is not None: totalVerseList.extend( verseList )
            if rangeTuple in refList:
                logging.warning( f"saveReferenceRange: Reference range {rangeTuple} is repeated in Bible reference {referenceString!r}" )
                haveWarnings = True
            refList.append( rangeTuple )
        # end of saveReferenceRange


        if location is None: location = '(unknown)'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"BibleReferences.parseReferenceString {location!r} from {referenceString}" )
        assert referenceString and isinstance( referenceString, str )
        assert location and isinstance( location, str )
        haveWarnings, haveErrors, totalVerseList = False, False, []
        strippedReferenceString = referenceString.strip()
        if strippedReferenceString != referenceString:
            logging.warning( f"Reference string {referenceString!r} contains surrounding space(s)" )
            haveWarnings = True
        adjustedReferenceString = strippedReferenceString
        for value in ignoredSuffixes:
            adjustedReferenceString = adjustedReferenceString.replace( value, '' )
        adjustedReferenceString = LEADING_REFERENCE_WORDS_RE.sub( '', adjustedReferenceString ) # e.g., See Job 9:8
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
            statusList = {0:"gettingBookname", 1:"gettingBCSeparator", 2:"gettingChapter", 3:"gettingVerse", 4:"gettingNextBorC", 5:"gettingBorCorVRange", 6:"gettingBRange", 7:"gettingCRange", 8:"gettingVRange", 9:"finished"}
        status, bookNameOrAbbreviation, BBB, C, V, S, spaceCount, startReferenceTuple, self.referenceList = 0, '', None, '', '', '', 0, (), []
        if defaultBBB and BOOKLESS_REFERENCE_RE.match( adjustedReferenceString ): # No book name, so use the one we were given
            BBB, status = defaultBBB, 2 # Start getting the chapter number
            spaceCount = 1 if self.punctuationDict['spaceAllowedAfterBCS']=='Y' else 0 # Avoid space warnings since there's no book name
        nameEndIndex = 0
        for nn, char in enumerate(adjustedReferenceString):
            if nn < nameEndIndex: continue # We've already used the rest of the book name
            nnn = referenceString.find( char, nn ) # Best guess of where this char might be in the original reference string (which we will display to users in error messages)
            if nnn!=nn: # Well the character wasn't exactly where we expected it
                assert adjustedReferenceString != referenceString # but this can happen if we messed with the string
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "nnn!=nn", nn, nnn, "'"+referenceString+"'", "'"+adjustedReferenceString+"'" )
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                #if referenceString.startswith('Num 22'):
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  BRL status: {status}:{statusList[status]} -- got {char!r}", haveErrors, haveWarnings, self.referenceList, BBB )
            if status == 0: # Getting bookname (with or without punctuation after book abbreviation)
                if char.isalnum(): # doesn't include spaces
                    if char.isdigit() and bookNameOrAbbreviation: # Could this be the chapter number?
                        BBB = self.getBBBFromText( bookNameOrAbbreviation )
                        if BBB is None: # Don't seem to have a valid bookname yet
                            bookNameOrAbbreviation += char
                            continue
                        # else it seems we have a valid bookname -- let's assume this might be the chapter number
                        logging.error( f"It seems that the bookname might be joined onto the chapter number at position {nnn} in Bible reference {referenceString!r}" )
                        status = 2 # Start getting the chapter number immediately (no "continue" here)
                    else:
                        bookNameOrAbbreviation += char
                        continue
                elif bookNameOrAbbreviation and char == ' ': # Could be something like 1 Cor
                    # A number alone (like the 3 of 3 John) isn't a book name, even if a guess could match it to one
                    BBB = None if bookNameOrAbbreviation.isdigit() else self.getBBBFromText( bookNameOrAbbreviation )
                    if BBB is None: # Don't seem to have a valid bookname yet
                        bookNameOrAbbreviation += char
                    else: # we have a valid bookname
                        status = 2 # Start getting the chapter number
                        if (match := MORE_BOOK_NAME_WORDS_RE.match( adjustedReferenceString, nn )) \
                        and self.getBBBFromText( longerName := bookNameOrAbbreviation + match.group() ) == BBB: # e.g., Song of Solomon (not just Song)
                            bookNameOrAbbreviation, nameEndIndex = longerName, match.end() + 1 # Also skip the space
                    continue
                elif 'punctuationAfterBookAbbreviation' in self.punctuationDict and char in self.punctuationDict['punctuationAfterBookAbbreviation']:
                    BBB = self.getBBBFromText( bookNameOrAbbreviation )
                    status = 1 # Default to getting BCS
                    if BBB is None:
                        logging.error( f"Invalid {bookNameOrAbbreviation!r} bookname at position {nnn} in Bible reference {referenceString!r}" )
                        haveErrors = True
                    else: # we found an unambiguous bookname
                        shortBookName = self.getBookNameFunction( BBB )
                        if shortBookName == bookNameOrAbbreviation: # they entered the full bookname -- we didn't really expect this punctuation
                            if char in self.punctuationDict['bookChapterSeparator']: # ok, they are the same character
                                status = 2 # Just accept this as the BCS and go get the chapter number
                            else:
                                logging.warning( f"Didn't expect {self.punctuationDict['punctuationAfterBookAbbreviation']!r} punctuationAfterBookAbbreviation when the full book name was given at position {nnn} in {referenceString!r}" )
                                haveWarnings = True
                    continue
                elif char in self.punctuationDict['bookChapterSeparator'] or char=='_':
                    if bookNameOrAbbreviation:
                        BBB = self.getBBBFromText( bookNameOrAbbreviation )
                        if BBB is None:
                            logging.error( f"Invalid {bookNameOrAbbreviation!r} bookname in Bible reference {referenceString!r}" )
                            haveErrors = True
                        else: # we found an unambiguous bookname
                            shortBookName = self.getBookNameFunction( BBB )
                            if shortBookName != bookNameOrAbbreviation: # they didn't enter the full bookname -- we really expect the punctuationAfterBookAbbreviation
                                if 'punctuationAfterBookAbbreviation' in self.punctuationDict and self.punctuationDict['punctuationAfterBookAbbreviation']:
                                    logging.warning( f"Missing {self.punctuationDict['punctuationAfterBookAbbreviation']!r} punctuationAfterBookAbbreviation when the book name abbreviation was given at position {nnn} ({referenceString[nnn]}) in {referenceString!r}" )
                                    haveWarnings = True
                    else:
                        logging.error( f"Missing bookname in Bible reference {referenceString!r}" )
                        haveErrors = True
                    spaceCount = 1 if char==' ' else 0
                    status = 2 # getting chapter number
                    continue
                else:
                    if ' ' in bookNameOrAbbreviation:
                        if bookNameOrAbbreviation.startswith('1 ') or bookNameOrAbbreviation.startswith('2 ') \
                        or bookNameOrAbbreviation.startswith('I ') or bookNameOrAbbreviation.startswith('II '):
                            if BibleOrgSysGlobals.strictCheckingFlag: # It's a common style (e.g., 1 Chr. 1:1) that we can still parse
                                logging.warning( "BibleReferenceList.parseReferenceString " + f"Unexpected space after book number when getting book name in Bible reference {referenceString!r}" )
                            haveWarnings = True
                            ixSP = bookNameOrAbbreviation.index( ' ' )
                            bookNameOrAbbreviation = bookNameOrAbbreviation[0] + bookNameOrAbbreviation[ixSP+1:] # Remove the space
                    if ' ' in bookNameOrAbbreviation:
                        logging.error( "BibleReferenceList.parseReferenceString " + f"Unable to deduce book name from {bookNameOrAbbreviation!r} in Bible reference {referenceString!r}" )
                        haveErrors = True
                    elif char == '.':
                        if BibleOrgSysGlobals.strictCheckingFlag: # It's a common style (e.g., 1 Chr. 1:1) that we can still parse
                            logging.warning( "BibleReferenceList.parseReferenceString " + f"Unexpected period when getting book name at position {nnn} in Bible reference {referenceString!r}" )
                        haveWarnings = True
                    else:
                        logging.error( "BibleReferenceList.parseReferenceString " + f"Unexpected {char!r} character when getting book name at position {nnn} in Bible reference {referenceString!r}" )
                        haveErrors = True
                        break # Seems better to break here than to give an error for every following character (e.g., if there's no book name)
                    if len(bookNameOrAbbreviation)>4: break # Best to break here I think since we've been unsuccessful at finding a book name
                    continue
            if status == 1: # Getting book chapter separator
                if char in self.punctuationDict['bookChapterSeparator'] or char=='_':
                    BBB = self.getBBBFromText( bookNameOrAbbreviation )
                    if BBB is None:
                        logging.error( f"Invalid {bookNameOrAbbreviation!r} bookname at position {nnn} in Bible reference {referenceString!r}" )
                        haveErrors = True
                    spaceCount = 1 if char==' ' else 0
                    status = 2
                    continue
                elif char.isdigit(): # Must have missed the BCS
                    logging.warning( f"Missing {self.punctuationDict['bookChapterSeparator']!r} book/chapter separator when the book name abbreviation was given at position {nnn} ({referenceString[nnn]}) in {referenceString!r}" )
                    haveWarnings = True
                    status = 2 # Fall through below
                else:
                    logging.error( f"Unexpected {char!r} character when getting book/chapter separator at position {nnn} in Bible reference {referenceString!r}" )
                    haveErrors = True
                    continue
            if status == 2: # Getting chapter number (or could be the verse number of a one chapter book)
                if char==' ' and not C:
                    spaceCount += 1
                elif char.isdigit():
                    if self.punctuationDict['spaceAllowedAfterBCS']=='Y' and spaceCount<1:
                        logging.warning( f"Missing space after bookname at position {nnn} in Bible reference {referenceString!r}" )
                        haveWarnings = True
                    elif (self.punctuationDict['spaceAllowedAfterBCS']=='N' and spaceCount>0) or spaceCount>1:
                        logging.warning( f"Extra space(s) after bookname at position {nnn} in Bible reference {referenceString!r}" )
                        haveWarnings = True
                    C += char
                elif char in self.punctuationDict['allowedVerseSuffixes'] and not S: # Could be like verse 5b
                    S = char
                elif C and char in self.punctuationDict['chapterVerseSeparator']:
                    status = 3 # Start getting the verse number
                elif C and self._BibleOrganisationalSystem.isSingleChapterBook( BBB ):
                    V = C
                    C = '1'
                    if char in self.punctuationDict['verseSeparator']:
                        saveReference( BBB, C, V, S, self.referenceList )
                        status = 3 # Get the next verse number
                    elif char in self.punctuationDict['bookSeparator']:
                        saveReference( BBB, C, V, S, self.referenceList )
                        BBB, C = None, ''
                        status = 0
                    elif char in self.punctuationDict['verseBridgeCharacter']:
                        saveStartReference( BBB, C, V, S )
                        status = 8 # Getting verse range
                    else:
                        logging.error( f"Unexpected {char!r} character when processing single chapter book {BBB} at position {nnn} in Bible reference {referenceString!r}" )
                        haveErrors = True
                    V, S = '', ''
                elif C and char in self.punctuationDict['chapterBridgeCharacter']:
                    saveStartReference( BBB, C, V, S )
                    status, C, V, S = 7, '', '', '' # Getting chapter range
                elif C and char==' ' and BBB=='PSA' and (match := PSALM_TITLE_WORD_RE.match( adjustedReferenceString, nn )): # e.g., Psa 60 header
                    nameEndIndex = match.end() # Skip that word, i.e., we just refer to the psalm
                elif C and char==self.punctuationDict['chapterSeparator']==self.punctuationDict['bookSeparator']: # Entire chapter followed by something else, e.g., Psa 57; Psa 142
                    saveReference( BBB, C, V, S, self.referenceList )
                    S, temp, spaceCount = '', '', 0
                    status = 4 # We don't know what to expect next
                else:
                    logging.error( f"Unexpected {char!r} character when getting {BBB} chapter number at position {nnn} in Bible reference {referenceString!r}" )
                    haveErrors = True
                    break # Seems better to break on this one or else we get an error for every following character (e.g., 'Psa 59 (header)')
                continue
            if status == 3: # Getting verse number
                if char == ' ' and not V:
                    logging.warning( f"Extra space(s) after chapter at position {nnn} in {BBB} Bible reference {referenceString!r}" )
                    haveWarnings = True
                elif char.isdigit():
                    V += char
                elif char in self.punctuationDict['allowedVerseSuffixes'] and not S: # Could be like verse 5a
                    S = char
                elif V and char in self.punctuationDict['verseSeparator']:
                    saveReference( BBB, C, V, S, self.referenceList )
                    V, S = '', ''
                elif V and (char in self.punctuationDict['chapterSeparator'] or char in self.punctuationDict['bookSeparator']):
                    saveReference( BBB, C, V, S, self.referenceList )
                    V = ''
                    if self.punctuationDict['chapterSeparator'] == self.punctuationDict['bookSeparator']:
                        temp, spaceCount = '', 0
                        status = 4 # We don't know what to expect next
                    elif char in self.punctuationDict['chapterSeparator']:
                        C = ''
                        status = 7
                    elif char in self.punctuationDict['bookSeparator']:
                        bookNameOrAbbreviation, BBB, C = '', None, ''
                        status = 0
                elif char in self.punctuationDict['bookBridgeCharacter']:
                    saveStartReference( BBB, C, V, S )
                    V, S = '', ''
                    if char not in self.punctuationDict['chapterBridgeCharacter'] and char not in self.punctuationDict['verseBridgeCharacter']: # Must be a chapter bridge
                        status, BBB, C = 6, None, ''
                    else: # We don't know what kind of bridge this is
                        status, X = 5, ''
                elif char in self.punctuationDict['chapterBridgeCharacter']:
                    saveStartReference( BBB, C, V, S )
                    V, S = '', ''
                    if char not in self.punctuationDict['verseBridgeCharacter']: # Must be a chapter bridge
                        status, C = 7, ''
                    else: # We don't know what kind of bridge this is
                        status, X = 5, ''
                elif char in self.punctuationDict['verseBridgeCharacter']:
                    saveStartReference( BBB, C, V, S )
                    status, V, S = 8, '', ''
                else:
                    logging.error( f"BRL1: Unexpected {char!r} character when getting {BBB} {C}: verse number at position {nnn} in Bible reference {referenceString!r}" )
                    haveErrors = True
                    if V:
                        saveReference( BBB, C, V, S, self.referenceList )
                        V, S = '', ''
                    break # Seems better to break on this one or else we get lots of errors (e.g., if a fr is left open in a footnote)
                continue
            if status == 4: # Getting the next chapter number or book name (not sure which)
                if char == ' ' and not temp:
                    if spaceCount:
                        logging.warning( f"Extra space(s) after chapter or book separator at position {nnn} in {BBB} Bible reference {referenceString!r}" )
                        haveWarnings = True
                    spaceCount += 1
                elif char.isalnum():
                    temp += char
                elif 'punctuationAfterBookAbbreviation' in self.punctuationDict and char in self.punctuationDict['punctuationAfterBookAbbreviation']:
                    bookNameOrAbbreviation = temp
                    BBB = self.getBBBFromText( bookNameOrAbbreviation )
                    status, C = 1, '' # Default to getting BCS
                    if BBB is None:
                        logging.error( f"Invalid {bookNameOrAbbreviation!r} bookname in Bible reference {referenceString!r}" )
                        haveErrors = True
                    else: # we found an unambiguous bookname
                        shortBookName = self.getBookNameFunction( BBB )
                        if shortBookName == bookNameOrAbbreviation: # they entered the full bookname -- we didn't really expect this punctuation
                            if char in self.punctuationDict['bookChapterSeparator']: # ok, they are the same character
                                status = 2 # Just accept this as the BCS and go get the chapter number
                            else:
                                logging.warning( f"Didn't expect {self.punctuationDict['punctuationAfterBookAbbreviation']!r} punctuationAfterBookAbbreviation when the full book name was given at position {nnn} in {referenceString!r}" )
                                haveWarnings = True
                else:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Char is {char!r}, Temp is {temp!r}" )
                    if char in self.punctuationDict['chapterVerseSeparator'] and temp and temp.isdigit(): # Assume it's a follow on chapter number
                        C = temp
                        status = 3 # Now get the verse number
                    elif char in self.punctuationDict['bookChapterSeparator']: # but this is often a space which also occurs in things like 1 Thess
                        BBB = self.getBBBFromText( temp )
                        if BBB is not None: # Must have found a bookname
                            bookNameOrAbbreviation = temp
                            C, V, S = '', '', ''
                            spaceCount = 1 if char==' ' else 0
                            status = 2 # Start getting the chapter number
                        else: # Not a valid bookname
                            if char != ' ':
                                logging.error( f"Invalid {temp!r} bookname at position {nnn} in Bible reference {referenceString!r}" )
                                haveErrors = True
                    else:
                        if bookNameOrAbbreviation: logging.error( f"Unable to deduce chapter or book name from {temp!r} in Bible reference {referenceString!r}" )
                        else: logging.error( f"Unexpected {char!r} character when getting chapter or book name at position {nnn} in Bible reference {referenceString!r}" )
                        haveErrors = True
                continue
            if status == 5: # Get either book or chapter or verse range
                if char==' ' and not X:
                    logging.warning( f"Extra space(s) after range bridge at position {nnn} in Bible reference {referenceString!r}" )
                    haveWarnings = True
                elif char==' ' and BBB and C and X: # Assume it's the space after a book name
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here with", BBB, C, X )
                    BBB2 = self.getBBBFromText( X )
                    if BBB2 is None: # it seems that we couldn't discover the book name
                        logging.error( f"Unrecognized {X!r} second bookname in Bible reference {referenceString!r}" )
                        BBB2 = "???"
                    BBB = BBB2
                    C = V = S = X = ''
                    status = 7 # Getting chapter range
                    #else: # assume it's a verse
                    #    V = X
                    #    saveReferenceRange( startReferenceTuple, BBB, C, V, S, self.referenceList )
                    #    C = V = S = X = ''
                    #    status = 0 # done
                elif char.isalnum():
                    X += char
                elif X and char in self.punctuationDict['punctuationAfterBookAbbreviation']:
                    BBB = self.getBBBFromText( X )
                    if BBB is not None: # Must have found a bookname
                        bookNameOrAbbreviation = X
                        shortBookName = self.getBookNameFunction( BBB )
                        if shortBookName == bookNameOrAbbreviation: # they entered the full bookname -- we didn't really expect this punctuation
                            if char in self.punctuationDict['bookChapterSeparator']: # ok, they are the same character
                                pass
                            else:
                                logging.warning( f"Didn't expect {self.punctuationDict['punctuationAfterBookAbbreviation']!r} punctuationAfterBookAbbreviation when the full book name was given at position {nnn} in {referenceString!r}" )
                                haveWarnings = True
                        C, V, S = '', '', ''
                        spaceCount = 1 if char==' ' else 0
                        status = 7 # Start getting the chapter range
                    else: # Not a valid bookname
                        if char != ' ':
                            logging.error( f"Invalid second {X!r} bookname in Bible reference {referenceString!r}" )
                            haveErrors = True
                elif X and char in self.punctuationDict['bookChapterSeparator']: # but this is often a space which also occurs in things like 1 Thess
                    BBB = self.getBBBFromText( X )
                    if BBB is not None: # Must have found a bookname
                        bookNameOrAbbreviation = X
                        shortBookName = self.getBookNameFunction( BBB )
                        if shortBookName != bookNameOrAbbreviation and self.punctuationDict['punctuationAfterBookAbbreviation']: # they didn't enter the full bookname -- we expect some punctuation
                            logging.warning( f"Expected {self.punctuationDict['punctuationAfterBookAbbreviation']!r} punctuationAfterBookAbbreviation when the abbreviated book name was given at position {nnn} in {referenceString!r}" )
                            haveWarnings = True
                        C, V, S = '', '', ''
                        spaceCount = 1 if char==' ' else 0
                        status = 7 # Start getting the chapter range
                    else: # Not a valid bookname
                        if char != ' ':
                            logging.error( f"Invalid {X!r} bookname in Bible reference {referenceString!r}" )
                            haveErrors = True
                elif X and char in self.punctuationDict['chapterVerseSeparator']: # This must have been a chapter range
                    C = X
                    status, V, S = 8, '', ''
                elif X and char in self.punctuationDict['verseSeparator']: # This must have been a verse range
                    V = X
                    saveReferenceRange( startReferenceTuple, BBB, C, V, S, self.referenceList )
                    status, V, S = 3, '', '' # Go get a verse number
                elif X and (char in self.punctuationDict['chapterSeparator'] or char in self.punctuationDict['bookSeparator']): # This must have been a verse range
                    V = X
                    saveReferenceRange( startReferenceTuple, BBB, C, V, S, self.referenceList )
                    V, S = '', ''
                    if self.punctuationDict['chapterSeparator'] == self.punctuationDict['bookSeparator']:
                        temp, spaceCount = '', 0
                        status = 4 # We don't know what to expect next
                    elif char in self.punctuationDict['chapterSeparator']:
                        status,C = 1, ''
                    elif char in self.punctuationDict['bookSeparator']:
                        bookNameOrAbbreviation, BBB, C = '', None, ''
                        status = 0
                    else: assert "Should never happen" == 123
                else:
                    logging.error( f"Unexpected {char!r} character when getting second chapter/verse number at position {nnn} in Bible reference {referenceString!r}" )
                    haveErrors = True
                continue
            if status == 7: # Get chapter range
                if char==' ' and not C:
                    if self.punctuationDict['spaceAllowedAfterBCS']=='N' or spaceCount>1:
                        logging.warning( f"Extra space(s) after bridge character at position {nnn} in Bible reference {referenceString!r}" )
                        haveWarnings = True
                    spaceCount += 1
                elif char.isdigit():
                    if self.punctuationDict['spaceAllowedAfterBCS']=='Y' and spaceCount<1:
                        logging.warning( f"Missing space after bridge character at position {nnn} in Bible reference {referenceString!r}" )
                        haveWarnings = True
                    C += char
                elif C and char in self.punctuationDict['chapterVerseSeparator']:
                    status = 8 # Start getting the verse number
                elif C and char in self.punctuationDict['verseSeparator'] and BBB!='???' and self._BibleOrganisationalSystem.isSingleChapterBook(BBB):
                    V = C
                    C = '1'
                    saveReferenceRange( startReferenceTuple, BBB, C, V, S, self.referenceList )
                    status, V, S = 8, '', ''
                elif C and char in self.punctuationDict['bookSeparator'] and BBB!='???' and self._BibleOrganisationalSystem.isSingleChapterBook(BBB):
                    V = C
                    C = '1'
                    saveReferenceRange( startReferenceTuple, BBB, C, V, S, self.referenceList )
                    status, BBB, C, V, S = 0, None, '', '', ''
                elif C and (char in self.punctuationDict['chapterSeparator'] or char in self.punctuationDict['bookSeparator']):
                    saveReferenceRange( startReferenceTuple, BBB, C, V, S, self.referenceList )
                    C, V, S = '', '', ''
                    if self.punctuationDict['chapterSeparator'] == self.punctuationDict['bookSeparator']:
                        temp, spaceCount = '', 0
                        status = 4 # We don't know what to expect next
                    elif char in self.punctuationDict['chapterSeparator']:
                        status = 1
                    elif char in self.punctuationDict['bookSeparator']:
                        bookNameOrAbbreviation, BBB = '', None
                        status = 0
                else:
                    logging.error( f"Unexpected {char!r} character when getting second chapter number at position {nnn} in Bible reference {referenceString!r}" )
                    haveErrors = True
                continue
            if status == 8: # Get verse range
                if char == ' ' and not V:
                    logging.warning( f"Extra space(s) after chapter in range at position {nnn} in {BBB} Bible reference {referenceString!r}" )
                    haveWarnings = True
                elif char.isdigit():
                    V += char
                elif char in self.punctuationDict['allowedVerseSuffixes'] and not S: # Could be like verse 5a
                    S = char
                elif V and char in self.punctuationDict['verseSeparator']:
                    saveReferenceRange( startReferenceTuple, BBB, C, V, S, self.referenceList )
                    status, V, S = 3, '', '' # Go get a verse number
                elif V and (char in self.punctuationDict['chapterSeparator'] or char in self.punctuationDict['bookSeparator']):
                    saveReferenceRange( startReferenceTuple, BBB, C, V, S, self.referenceList )
                    V, S = '', ''
                    if self.punctuationDict['chapterSeparator'] == self.punctuationDict['bookSeparator']:
                        temp, spaceCount = '', 0
                        status = 4 # We don't know what to expect next
                    elif char in self.punctuationDict['chapterSeparator']:
                        status, C = 1, ''
                    elif char in self.punctuationDict['bookSeparator']:
                        bookNameOrAbbreviation, BBB, C = '', None, ''
                        status = 0
                else:
                    logging.error( f"BRL2: Unexpected {char!r} character when getting {BBB} {C}: verse number for range at position {nnn} in Bible reference {referenceString!r}" )
                    haveErrors = True
                    if V:
                        saveReference( BBB, C, V, S, self.referenceList )
                        V, S = '', ''
                    break # Seems better to break on this one or else we get lots of errors (e.g., if a fr is left open in a footnote)
                continue
        if status==2 and C: # Getting chapter number
            if self._BibleOrganisationalSystem.isSingleChapterBook( BBB ): # Have a single chapter book and what we were given is presumably the verse number
                V = C
                C = '1'
                status = 4
            else: # it must be specifying an entire chapter (like Gen. 3)
                saveReference( BBB, C, V, S, self.referenceList )
                status = 9
        elif status==3: # Got a C but still getting the V hopefully
            if V: status = 4
        elif status==4 and temp.isdigit() and self.referenceList and len(self.referenceList[-1])==4 and not self.referenceList[-1][2]: # Another entire chapter, e.g., Gen 5; 6
            saveReference( BBB, temp, '', '', self.referenceList )
            status = 9
        elif status==4: # Must have ended with a separator character
            logging.warning( f"Bible reference {referenceString!r} ended with a separator character" )
            haveWarnings = True
            status = 9
        elif status==5 and X: # Getting C or V range
            V = X
            saveReferenceRange( startReferenceTuple, BBB, C, V, S, self.referenceList )
            status = 9
        #elif status==6 and C: # Getting book range
        #    saveReferenceRange( startReferenceTuple, BBB, C, V, S, self.referenceList )
        #    status = 9
        elif status==7 and C: # Getting C range
            saveReferenceRange( startReferenceTuple, BBB, C, V, S, self.referenceList )
            status = 9
        elif status==8 and V: # Getting V range
            saveReferenceRange( startReferenceTuple, BBB, C, V, S, self.referenceList )
            status = 9
        if status==4 and not haveErrors:
            saveReference( BBB, C, V, S, self.referenceList )
            status = 9

        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"BibleReferences.parseReferenceString BRL final status: {status}:{statusList[status]} -- got {self.referenceList!r}from {referenceString!r}\n" )
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "BibleReferences.parseReferenceString here", len(totalVerseList), totalVerseList )

        singleVerseSet = set( totalVerseList )
        if len(singleVerseSet) < len(totalVerseList):
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleReferences.parseReferenceString Final status: {statusList[status]} -- got {self.referenceList!r}from {referenceString!r}\n" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, f"BibleReferences.parseReferenceString totalVerseList is {totalVerseList}, singleVerseSet is {singleVerseSet}" )
            for entry in singleVerseSet:
                if totalVerseList.count(entry) > 1:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, entry )
                    logging.warning( f"Have duplicate or overlapping range at {self.makeReferenceString(entry)} in Bible references {referenceString!r}" )
            haveWarnings = True
        return status==9 and not haveErrors, haveWarnings, self.referenceList
    # end of BibleReferenceList.parseReferenceString


    def getFirstReference( self, referenceString:str, location:str|None=None, defaultBBB:BookCode|None=None ) -> tuple[str,str,str,str]|None:
        """
        Just return the first reference, even if given a range.

        Basically just returns the first result (if any) from parseReferenceString.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"BibleReferences.getFirstReference( {repr(referenceString)}, {location} )" )
        hE, hW, refList = self.parseReferenceString( referenceString, location, defaultBBB )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "gFR", hE, hW, refList )
        for something in refList: # Just return the first one
            if isinstance( something, tuple ):
                if len(something)==4: return something
                if len(something)==2 and isinstance( something[0], tuple ) and len(something[0])==4: return something[0]
    # end of BibleReferenceList.getFirstReference


    def parseOSISReferenceString( self, referenceString:str ) -> tuple[bool,bool,list[tuple[str,str,str,str]]]:
        """
        Returns a tuple with True/False result, haveWarnings, list of (BBB, C, V, S) tuples.
            A range is expressed as a tuple containing a pair of (BBB, C, V, S) tuples.

        All parsed references are checked for validity against the versification system.

        Assumes that the book names and punctuation are OSIS standard.
        """
        # Set things up for OSIS system e.g., 1Cor.3.5-1Cor.3.9
        self.punctuationDict = {'booknameCase': 'M', 'booknameLength': 'M', 'spaceAllowedAfterBCS': 'N', 'punctuationAfterBookAbbreviation': '', 'chapterVerseSeparator': '.', 'bookChapterSeparator': '.', 'chapterSeparator': ';', 'bookBridgeCharacter': '-', 'chapterBridgeCharacter': '-', 'verseBridgeCharacter': '-', 'bookSeparator': ';', 'verseSeparator': ',', 'allowedVerseSuffixes': ''}
        OSISList = bos_books_codes_py.get_all_osis_book_codes()
        #self.getBBBFromText = lambda s: bos_books_codes_py.osis_book_code_to_bos_book_code(s)
        self.getBBBFromText = bos_books_codes_py.osis_book_code_to_bos_book_code

        # Now do the actual parsing using the standard routine
        sucessFlag, haveWarnings, resultList = self.parseReferenceString( referenceString )

        # Set things up again how they were
        self.punctuationDict = self._BibleOrganisationalSystem.getPunctuationDict()
        self.getBBBFromText = self._BibleOrganisationalSystem.getBBBFromText # This is the function that finds a book by name

        return sucessFlag, haveWarnings, resultList
    # end of BibleReferenceList.parseOSISReferenceString


    def getReferenceList( self, expanded:bool=False ) -> list[tuple[str,str,str,str]]:
        """ Returns the internal list of Bible references.

            If expanded, fills out any ranges according to the specified versification system. """
        if expanded:
            expandedList = []
            for refTuple in self.referenceList:
                if len(refTuple) == 2: # it's a range
                    startRefTuple, endRefTuple = refTuple
                    expandedRange = self._BibleOrganisationalSystem.expandCVRange( startRefTuple, endRefTuple, bookOrderSystem=self._BibleOrganisationalSystem )
                    if expandedRange is not None: expandedList.extend( expandedRange )
                else: expandedList.append( refTuple )
            return expandedList
        else:
            return self.referenceList
    # end of BibleReferenceList.getReferenceList


    def getOSISRefList( self ) -> str:
        """ Converts our internal reference list to OSIS format.
                OSIS defines reference ranges
                    e.g., Gen.1.1-Gen.1.2 or Gen.1.1-Gen.2.3 (inclusive).
                Multiple references are separated by a space (as required for osisRef attributes),
                    e.g., Matt.19.4 Mark.10.6

            We simply ignore the single lower-case letter verse suffixes. """
        assert self.referenceList

        result = ''
        lastBk, lastC, lastV = '', '', ''
        for refOrRefRange in self.referenceList:
            if result: result += ' ' # The separator between multiple references
            if len(refOrRefRange) == 2: # it must be a range (start and end tuples)
                (BBB1, C1, V1, S1), (BBB2, C2, V2, S2) = refOrRefRange
                Bk1 = bos_books_codes_py.bos_to_osis_book_code( BBB1 )
                Bk2 = bos_books_codes_py.bos_to_osis_book_code( BBB2 )
                if V1 and V2: result += f"{Bk1}.{C1}.{V1}-{Bk2}.{C2}.{V2}"
                elif not V1 and not V2: result += f"{Bk1}.{C1}-{Bk2}.{C2}"
                elif V2: result += f"{Bk1}.{C1}.1-{Bk2}.{C2}.{V2}"
                else: result += f"{Bk1}.{C1}.{V1}-{Bk2}.{C2}" # to the end of the chapter
                lastBk, lastC, lastV = Bk2, C2, V2
            else: # It must be a single reference
                BBB, C, V, S = refOrRefRange
                Bk = bos_books_codes_py.bos_to_osis_book_code( BBB )
                if V: result += f"{Bk}.{C}.{V}"
                else: result += f"{Bk}.{C}"
                lastBk, lastC, lastV = Bk, C, V
        return result
    # end of BibleReferenceList.getOSISRefList

    @_warnAboutEmDashRanges
    def parseToOSIS( self, referenceString:str, location:str|None=None, defaultBBB:BookCode|None=None ) -> str:
        """ Just combines the two above routines.
                Parses a vernacular reference string and returns an OSIS reference string
                    or None if a valid reference cannot be parsed. """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "parseToOSIS:", "'"+referenceString+"'", "'"+location+"'" )
        successFlag, haveWarnings, refList = self.parseReferenceString( referenceString, location, defaultBBB )
        if successFlag: return self.getOSISRefList()
        #logging.error( f"You should already have an error above for {referenceString!r}" ) # temp
    # end of BibleReferenceList.parseToOSIS

    #def XXXUnusedXXXMaybeUntestedXXXcontainsReferenceTuple( self, refTuple ):
        #""" Returns True/False if the internal reference list contains the given reference tuple. """
        #assert refTuple and len(refTuple)==4
        #if not self._BibleOrganisationalSystem.isValidBCVRef( refTuple, f"{refTuple[0]} {refTuple[1]}:{refTuple[2]}{refTuple[3]}" ):
            #haveErrors = True

        ## See if we can find this reference in our internal list
        #for refTuple in self.referenceList:
            #if len(refTuple) == 2: # it's a range
                #startRefTuple, endRefTuple = refTuple
                #expandedList = self._BibleOrganisationalSystem.expandCVRange( startRefTuple, endRefTuple, bookOrderSystem=self._BibleOrganisationalSystem )
                #if refTuple in expandedList: return True
            #elif refTuple == refTuple: return True
        #return False
    ## end of BibleReferenceList.containsReferenceTuple


# end of BibleReferenceList.containsReferenceTuple


    def containsReference( self, BBB:BookCode, C:str, V:str, S:str|None=None ) -> bool:
        """ Returns True/False if the internal reference list contains the given reference. """
        #dPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"BibleReferenceList.containsReference( {BBB}, {C}, {V}, {S} )" )
        assert BBB and len(BBB)==3
        assert C
        if not C.isdigit() and C!='-1':
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleReferenceList.containsReference( {BBB}, {C}, {V}, {S} ) expected C to be digits" )
        assert V # May contain a list or range here

        # First find out what we were given
        if V.isdigit(): # it's simple
            myTuple = (BBB, C, V, S)
            if not self._BibleOrganisationalSystem.isValidBCVRef( myTuple, f"{BBB} {C}:{V}{S}", extended=True ):
                haveErrors = True
            myList = [ myTuple, ]
        else: # Must have a list or range
            status, myList = 0, []
            myV = ''
            for char in V+self.punctuationDict['verseSeparator'][0]: # Adds something like a comma at the end to force collecting the final verse digit(s)
                if status == 0: # Getting a verse number
                    if char.isdigit(): myV += char
                    elif myV and char in self.punctuationDict['verseSeparator']: # Just got a verse number
                        myTuple = (BBB, C, myV, S)
                        if not self._BibleOrganisationalSystem.isValidBCVRef( myTuple, f"{BBB} {C}:{myV}{S}", extended=True ):
                            haveErrors = True
                        myList.append( myTuple )
                        myV = ''
                    elif myV and char in self.punctuationDict['verseBridgeCharacter']: # Just got the start verse of a range
                        startTuple = (BBB, C, myV, S)
                        if not self._BibleOrganisationalSystem.isValidBCVRef( startTuple, f"{BBB} {C}:{myV}{S}", extended=True ):
                            haveErrors = True
                        status, myV = 1, ''
                    else:
                        logging.error( f"Invalid {S!r} verse list/range given with {V} {BBB} {C}:{V}" )
                        status, myV = -1, '' # So we don't give the error again below
                        break # Don't repeat the error for every following character
                elif status == 1: # Getting the end of a verse range
                    assert startTuple
                    if char.isdigit(): myV += char
                    elif myV and char in self.punctuationDict['verseSeparator']: # Just got the end of the range
                        endTuple = (BBB, C, myV, S)
                        if not self._BibleOrganisationalSystem.isValidBCVRef( endTuple, f"{BBB} {C}:{myV}{S}", extended=True ):
                            haveErrors = True
                        verseList = self._BibleOrganisationalSystem.expandCVRange( startTuple, endTuple, bookOrderSystem=self._BibleOrganisationalSystem )
                        if verseList is not None: myList.extend( verseList )
                        status, myV = 0, ''
            if status>0 or myV: logging.error( f"Invalid {S!r} verse list/range given with {V} {BBB} {C}:{V}" )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "myList", myList )

        # Now see if we can find any of these references in our internal list
        for myRefTuple in myList:
            for refTuple in self.referenceList:
                if len(refTuple) == 2: # it's a range
                    startRefTuple, endRefTuple = refTuple
                    expandedList = self._BibleOrganisationalSystem.expandCVRange( startRefTuple, endRefTuple, bookOrderSystem=self._BibleOrganisationalSystem )
                    if not expandedList: return False
                    if myRefTuple in expandedList: return True
                    elif S is None:
                        for refTuple in expandedList:
                            if myRefTuple[0]==refTuple[0] and myRefTuple[1]==refTuple[1] and myRefTuple[2]==refTuple[2]: return True # Just compare BBB,C,V (not S)
                elif myRefTuple == refTuple: return True
                elif S is None and myRefTuple[0]==refTuple[0] and myRefTuple[1]==refTuple[1] and myRefTuple[2]==refTuple[2]: return True # Just compare BBB,C,V (not S)
        return False
    # end of BibleReferenceList.containsReference
# end of class BibleReferenceList



class BibleAnchorReference:
    """
    Class for creating and manipulating Bible anchor references (such as used inside footnotes or cross-references).
        Unlike the above classes, it's not based on the BibleReferenceBase class
            and it doesn't require any other objects to be passed to it. (They are mostly used for determining book names.)

    It assumes that we know the book, chapter, and verse being processed
        and that the book name is NOT part of the reference.
    It can handle single verses, a list of verses, or a range.
    It understands that single-chapter books might not include the chapter number (which is always 1).

    Uses a state-machine (rather than regular expressions) because I think it can give better error and warning messages.
        Not fully tested yet for all exceptional cases.

    __init__ creates the object
    __str__ gives a brief prose description of the object
    makeReferenceString makes a reference string out of a tuple
    parseAnchorString makes a tuple out of an anchor string
    getReferenceList returns our internal reference list of tuples, optionally expanded across ranges
    containsReferenceTuple sees if the reference tuple is in our internal list
    containsReference see if the BBB,C,V,S reference is in our internal list
    """

    def __init__( self, BBB:BookCode, chapterString:str, verseString:str, suffixString:str|None=None ) -> None:
        """ Initialize the object with known information.
        """
        self.objectNameString = 'Bible anchor reference object'
        self.objectTypeString = 'BibleAnchorReference'
        assert BBB
        self.BBB = BBB
        assert chapterString
        self.chapterString = chapterString
        assert verseString
        self.verseString = verseString
        self.suffixString = '' if suffixString is None else suffixString
        self.homeTuple = (self.BBB,self.chapterString,self.verseString,self.suffixString,)

        assert bos_books_codes_py.is_valid_bos_book_code( BBB )
        self.isSingleChapterBook = bos_books_codes_py.is_single_chapter_book( BBB )
        self.allowedVerseSuffixes = ( 'a', 'b', 'c', 'd', 'e', )
        self.allowedCVSeparators = ( ':', '.', )
        self.allowedVerseSeparators = ( ',', ) # Not '-' coz that's a range bridge
        self.allowedBridgeCharacters = ( '-', )
        self.allowedChapterSeparators = ( ';', )

        self.referenceList = [] # Will be filled in when we get a string to parse
    # end of BibleAnchorReference:__init__

    def __str__( self ) -> str:
        """
        This method returns- the string representation of a Bible Anchor Reference object.

        @return: the name of a Bible object formatted as a string
        @rtype: string
        """
        result = self.objectNameString
        result += ('\n' if result else '') + f"  BBB, chapter, verse = {self.BBB} {self.chapterString!r} {self.verseString!r}"
        #result += ('\n' if result else '') + f"  Anchor = {self.anchorString!r}"
        if self.referenceList: result += ('\n' if result else '') + f"  {self.referenceList}"
        return result
    # end of BibleAnchorReference:__str__


    def parseAnchorString( self, anchorString:str, location:str|None=None ) -> tuple[bool,bool,list[tuple[str,str,str,str]]]:
        """
        A complex state machine that
        returns a tuple with True/False result, haveWarnings, list of (BBB, C, V, S) tuples.
            A range is expressed as a tuple containing a pair of (BBB, C, V, S) tuples.

        All parsed references are checked for validity against the versification system.
        The optional location is a string that helps in error/warning messages.

        We could rewrite this using RegularExpressions, but would it be able to give such precise formatting error messages?
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"parseAnchorString: {self.homeTuple} passed {anchorString!r}" )
        if location is None: location = '(unknown)'
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {location!r} from {anchorString}" )
        assert anchorString and isinstance( anchorString, str )
        assert location and isinstance( location, str )


        def saveReference( BBB:BookCode, C:str, V:str, S:str, refList:list[tuple[str,str,str,str]] ) -> None:
            """ Checks the reference info then saves it as a referenceTuple in the refList. """
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "saveReference:", BBB, C, V, S, refList )
            nonlocal haveErrors, haveWarnings, totalVerseList
            if len(S) > 1:
                logging.error( "Unexpected long {!r} suffix in {} Bible reference {!r}{}".format( S, BBB, anchorString, '' if location is None else f" at {location}" ) )
                haveErrors = True
                S = S[0] # Just take the first one
            refTuple = ( BBB, C, V, S, )
            if refTuple in refList:
                logging.warning( "Reference {} is repeated in Bible reference {!r}{}".format( refTuple, anchorString, '' if location is None else f" at {location}" ) )
                haveWarnings = True
            if BBB is None: # or not self._BibleOrganisationalSystem.isValidBCVRef( refTuple, referenceString ):
                haveErrors = True
            refList.append( refTuple )
            totalVerseList.append( refTuple )
        # end of saveReference


        def saveStartReference( BBB:BookCode, C:str, V:str, S:str ) -> None:
            """ Checks the reference info then saves it as a referenceTuple. """
            nonlocal haveErrors, haveWarnings, startReferenceTuple
            if len(S) > 1:
                logging.error( "Unexpected long {!r} suffix in {} Bible reference {!r}{}".format( S, BBB, anchorString, '' if location is None else f" at {location}" ) )
                haveErrors = True
                S = S[0] # Just take the first one
            startReferenceTuple = ( BBB, C, V, S, )
            if BBB is None: # or not self._BibleOrganisationalSystem.isValidBCVRef( startReferenceTuple, referenceString ):
                haveErrors = True
        # end of saveStartReference


        def saveReferenceRange( startTuple:tuple[str,str,str,str], BBB:BookCode, C:str, V:str, S:str, refList:list[tuple[str,str,str,str]] ) -> None:
            """
            Checks the reference info then saves it as a referenceTuple in the refList.
            """
            if BibleOrgSysGlobals.debugFlag:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"saveReferenceRange( {startTuple}, {BBB} {C}:{V} {refList!r}, {S} )" )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, startTuple, BBB, C, V, S, refList )
                assert len(BBB) == 3
                assert not C or C.isdigit() # Should be no suffix on C (although it can be blank if the reference is for a whole book)
                if V and not S and V[-1] in ('a','b','c',): # Remove the suffix
                    S = V[-1]; V = V[:-1]
                assert not V or V.isdigit() # Should be no suffix on V (although it can be blank if the reference is for a whole chapter)
                assert not S or len(S)==1 and S.isalpha() # Suffix should be only one lower-case letter if anything

            nonlocal haveErrors, haveWarnings, totalVerseList
            if len(S) > 1:
                logging.error( "Unexpected long {!r} suffix in {} Bible reference {!r}{}".format( S, BBB, anchorString, '' if location is None else f" at {location}" ) )
                haveErrors = True
                S = S[0] # Just take the first one
            finishTuple = ( BBB, C, V, S, )
            if BBB is None: # or not self._BibleOrganisationalSystem.isValidBCVRef( finishTuple, referenceString ): # No error messages here because it will be caught at expandCVRange below
                haveErrors = True # Just set this flag
            rangeTuple = (startTuple, finishTuple,)
            #verseList = self._BibleOrganisationalSystem.expandCVRange( startTuple, finishTuple, referenceString, self._BibleOrganisationalSystem )
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "How do we expand the verse list without a reference system???" ); verseList = None
            if verseList is not None: totalVerseList.extend( verseList )
            if rangeTuple in refList:
                logging.warning( "Reference range {} is repeated in Bible reference {!r}{}".format( rangeTuple, anchorString, '' if location is None else f" at {location}" ) )
                haveWarnings = True
            refList.append( rangeTuple )
        # end of saveReferenceRange


        # Start of main code for parseAnchorString
        haveWarnings, haveErrors, totalVerseList = False, False, []
        strippedAnchorString = anchorString.strip()
        if strippedAnchorString != anchorString:
            logging.warning( "Anchor string {!r}{} contains surrounding space(s)".format( anchorString, '' if location is None else f" at {location}" ) )
            haveWarnings = True
        adjustedAnchorString = strippedAnchorString
        for value in ignoredSuffixes:
            adjustedAnchorString = adjustedAnchorString.replace( value, '' )
        C = V = S = ''
        status, spaceCount, startReferenceTuple, self.referenceList = 0, 0, (), []
        #statusList = {0:"gettingChapter", 1:"gettingVerse", 2:"gettingNextC", 3:"gettingCorVRange", 4:"gettingCRange", 5:"gettingVRange", 6:"finished"}
        for nn, char in enumerate(adjustedAnchorString):
            nnn = anchorString.find( char, nn ) # Best guess of where this char might be in the original anchor string (which we will display to users in error messages)
            if nnn!=nn: # Well the character wasn't exactly where we expected it
                assert adjustedAnchorString != anchorString # but this can happen if we messed with the string
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "nnn!=nn", nn, nnn, "'"+anchorString+"'", "'"+adjustedAnchorString+"'" )
            #if referenceString.startswith('Num 22'):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  BAR status: {status}:{statusList[status]} -- got {char!r}", haveErrors, haveWarnings, self.referenceList )
            if status == 0: # Getting chapter number (or could be the verse number of a one chapter book)
                if char==' ' and not C:
                    spaceCount += 1
                elif char.isdigit():
                    C += char
                elif (C or V) and char in self.allowedVerseSuffixes and not S: # Could be like verse 5b
                    S = char
                elif C and char in self.allowedCVSeparators:
                    status = 1 # Start getting the verse number
                elif C and self.isSingleChapterBook:
                    V = C
                    C = '1'
                    if char in self.allowedVerseSeparators:
                        saveReference( self.BBB, C, V, S, self.referenceList )
                        status = 1 # Get the next verse number
                    elif char in self.allowedBridgeCharacters:
                        saveStartReference( self.BBB, C, V, S )
                        status = 5 # Getting verse range
                    else:
                        logging.error( "Unexpected {!r} character when processing single chapter book {} at position {} in Bible reference {!r}{}".format( char, self.BBB, nnn, anchorString, '' if location is None else f" at {location}" ) )
                        haveErrors = True
                    V = S = ''
                elif C and char in self.allowedBridgeCharacters:
                    saveStartReference( self.BBB, C, V, S )
                    C = V = S = ''
                    status = 4 # Getting chapter range
                else:
                    logging.error( "Unexpected {!r} character when getting chapter number at position {} in {} Bible reference {!r}{}".format( char, nnn, self.BBB, anchorString, '' if location is None else f" at {location}" ) )
                    haveErrors = True
                continue
            if status == 1: # Getting verse number
                if char == ' ' and not V:
                    logging.warning( "Extra space(s) after chapter at position {} in {} Bible reference {!r}{}".format( nnn, self.BBB, anchorString, '' if location is None else f" at {location}" ) )
                    haveWarnings = True
                elif char.isdigit():
                    V += char
                elif V and char in self.allowedVerseSuffixes and not S: # Could be like verse 5a
                    S = char
                elif V and char in self.allowedVerseSeparators:
                    saveReference( self.BBB, C, V, S, self.referenceList )
                    V, S = '', ''
                elif V and char in self.allowedChapterSeparators:
                    saveReference( self.BBB, C, V, S, self.referenceList )
                    V = ''
                    if char in self.allowedChapterSeparators:
                        C = ''
                        status = 4
                elif char in self.allowedBridgeCharacters:
                    saveStartReference( self.BBB, C, V, S )
                    V = S = ''
                    # We don't know what kind of bridge this is
                    status, X = 3, ''
                elif char in self.allowedBridgeCharacters:
                    saveStartReference( self.BBB, C, V, S )
                    V = S = ''
                    status = 5
                else:
                    logging.error( "BRL1: Unexpected {!r} character when getting verse number at position {} in {} {} Bible reference {!r}{}".format( char, nnn, self.BBB, C, anchorString, '' if location is None else f" at {location}" ) )
                    haveErrors = True
                    if V:
                        saveReference( self.BBB, C, V, S, self.referenceList )
                        V = S = ''
                    break # Seems better to break on this one or else we get lots of errors (e.g., if a fr is left open in a footnote)
                continue
            if status == 2: # Getting the next chapter numberXXXXXXXXXXXXXXXXXXXXX
                if char == ' ' and not temp:
                    if spaceCount:
                        logging.warning( "Extra space(s) after chapter or book separator at position {} in {} Bible reference {!r}{}".format( nnn, self.BBB, anchorString, '' if location is None else f" at {location}" ) )
                        haveWarnings = True
                    spaceCount += 1
                elif char.isalnum():
                    temp += char
                else:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Char is {char!r}, Temp is {temp!r}" )
                    if char in self.chapterVerseSeparators and temp and temp.isdigit(): # Assume it's a follow on chapter number
                        C = temp
                        status = 1 # Now get the verse number
                    else:
                        if bookNameOrAbbreviation: logging.error( "Unable to deduce chapter or book name from {!r} in Bible reference {!r}{}".format( temp, anchorString, '' if location is None else f" at {location}" ) )
                        else: logging.error( "Unexpected {!r} character when getting chapter or book name at position {} in Bible reference {!r}{}".format( char, nnn, anchorString, '' if location is None else f" at {location}" ) )
                        haveErrors = True
                continue
            if status == 3: # Get either chapter or verse range
                if char==' ' and not X:
                    logging.warning( "Extra space(s) after range bridge at position {} in Bible reference {!r}{}".format( nnn, anchorString, '' if location is None else f" at {location}" ) )
                    haveWarnings = True
                elif char==' ' and self.BBB and C and X:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here with", self.BBB, C, X )
                    V = X
                    saveReferenceRange( startReferenceTuple, self.BBB, C, V, S, self.referenceList )
                    C = V = S = X = ''
                    status = 0 # done
                elif char.isalnum():
                    X += char
                elif X and char in self.chapterVerseSeparators: # This must have been a chapter range
                    C = X
                    V = S = ''
                    status = 5
                elif X and char in self.allowedVerseSeparators: # This must have been a verse range
                    V = X
                    saveReferenceRange( startReferenceTuple, self.BBB, C, V, S, self.referenceList )
                    V = S = ''
                    status = 1 # Go get a verse number
                elif X and char in self.allowedChapterSeparators: # This must have been a verse range
                    V = X
                    saveReferenceRange( startReferenceTuple, self.BBB, C, V, S, self.referenceList )
                    V = S = ''
                    if char in self.allowedChapterSeparators:
                        status,C = 1, ''
                    else: assert "Should never happen" == 123
                else:
                    logging.error( "Unexpected {!r} character when getting second chapter/verse number at position {} in Bible reference {!r}{}".format( char, nnn, anchorString, '' if location is None else f" at {location}" ) )
                    haveErrors = True
                continue
            if status == 4: # Get chapter range
                if char==' ' and not C:
                    spaceCount += 1
                elif char.isdigit():
                    C += char
                elif C and char in self.allowedCVSeparators:
                    status = 5 # Start getting the verse number
                elif C and self.isSingleChapterBook and char in self.allowedVerseSeparators:
                    V = C
                    C = '1'
                    saveReferenceRange( startReferenceTuple, self.BBB, C, V, S, self.referenceList )
                    V = S = ''
                    status = 5
                elif C and char in self.allowedChapterSeparators:
                    saveReferenceRange( startReferenceTuple, self.BBB, C, V, S, self.referenceList )
                    C = V = S = ''
                    if char in self.allowedChapterSeparators:
                        status = 1
                else:
                    logging.error( "Unexpected {!r} character when getting second chapter number at position {} in Bible reference {!r}{}".format( char, nnn, anchorString, '' if location is None else f" at {location}" ) )
                    haveErrors = True
                continue
            if status == 5: # Get verse range
                if char == ' ' and not V:
                    logging.warning( "Extra space(s) after chapter in range at position {} in {} Bible reference {!r}{}".format( nnn, self.BBB, anchorString, '' if location is None else f" at {location}" ) )
                    haveWarnings = True
                elif char.isdigit():
                    V += char
                elif char in self.allowedVerseSuffixes and not S: # Could be like verse 5a
                    S = char
                elif V and char in self.allowedVerseSeparators:
                    saveReferenceRange( startReferenceTuple, self.BBB, C, V, S, self.referenceList )
                    status, V, S = 1, '', '' # Go get a verse number
                elif V and char in self.allowedChapterSeparators:
                    saveReferenceRange( startReferenceTuple, self.BBB, C, V, S, self.referenceList )
                    V = S = ''
                    if char in self.allowedChapterSeparators:
                        status, C = 1, ''
                else:
                    logging.error( "BRL2: Unexpected {!r} character when getting verse number for range at position {} in {} {} Bible reference {!r}{}".format( char, nnn, self.BBB, C, anchorString, '' if location is None else f" at {location}" ) )
                    haveErrors = True
                    if V:
                        saveReference( self.BBB, C, V, S, self.referenceList )
                        V = S = ''
                    break # Seems better to break on this one or else we get lots of errors (e.g., if a fr is left open in a footnote)
                continue
        if status==0 and C: # Getting chapter number
            if self.isSingleChapterBook: # Have a single chapter book and what we were given is presumably the verse number
                V = C
                C = '1'
                status = 2
            else: # it must be specifying an entire chapter (like Gen. 3)
                saveReference( self.BBB, C, V, S, self.referenceList )
                status = 6
        elif status==1: # Got a C but still getting the V hopefully
            if V: status = 2
        elif status==2: # Must have ended with a separator character
            logging.warning( "Bible reference {!r}{} ended with a separator character".format( anchorString, '' if location is None else f" at {location}" ) )
            haveWarnings = True
            status = 6
        elif status==3 and X: # Getting C or V range
            V = X
            saveReferenceRange( startReferenceTuple, self.BBB, C, V, S, self.referenceList )
            status = 6
        elif status==4 and C: # Getting C range
            saveReferenceRange( startReferenceTuple, self.BBB, C, V, S, self.referenceList )
            status = 6
        elif status==5 and V: # Getting V range
            saveReferenceRange( startReferenceTuple, self.BBB, C, V, S, self.referenceList )
            status = 6
        if status==2 and not haveErrors:
            saveReference( self.BBB, C, V, S, self.referenceList )
            status = 6

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BRL final status: {status}:{statusList[status]} -- got {self.referenceList!r}from {anchorString!r}\n" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here", len(totalVerseList), totalVerseList )

        singleVerseSet = set( totalVerseList )
        if len(singleVerseSet) < len(totalVerseList):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Final status: {statusList[status]} -- got {self.referenceList!r}from {anchorString!r}\n" )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"totalVerseList is {totalVerseList}, singleVerseSet is {singleVerseSet}" )
            for entry in singleVerseSet:
                if totalVerseList.count(entry) > 1:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, entry )
                    logging.warning( "Have duplicate or overlapping range at {} in Bible references {!r}{}".format( self, anchorString, '' if location is None else f" at {location}" ) )
            haveWarnings = True
        return status==6 and not haveErrors, haveWarnings, self.referenceList
    # end of BibleAnchorReference:parseAnchorString


    def getReferenceList( self, expanded:bool=False ) -> list[tuple[str,str,str,str]]:
        """ Returns the internal list of Bible references.

            If expanded, fills out any ranges according to the specified versification system. """
        if expanded:
            expandedList = []
            for refTuple in self.referenceList:
                if len(refTuple) == 2: # it's a range
                    startRefTuple, endRefTuple = refTuple
                    #expandedRange = self._BibleOrganisationalSystem.expandCVRange( startRefTuple, endRefTuple, bookOrderSystem=self._BibleOrganisationalSystem )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "How do we expand the range without a reference system???" ); expandedRange = None
                    if expandedRange is not None: expandedList.extend( expandedRange )
                else: expandedList.append( refTuple )
            return expandedList
        else:
            return self.referenceList
    # end of BibleAnchorReference:getReferenceList


    #def xxxcontainsReference( self, BBB:str, C:str, V:str, S=None ):
        #""" Returns True/False if the internal reference list contains the given reference. """
        #assert BBB and len(BBB)==3
        #assert C and C.isdigit()
        #assert V # May contain a list or range here

        ## First find out what we were given
        #if V.isdigit(): # it's simple
            #myTuple = (BBB, C, V, S)
            #if not self._BibleOrganisationalSystem.isValidBCVRef( myTuple, f"{BBB} {C}:{V}{S}" ):
                #haveErrors = True
            #myList = [ myTuple, ]
        #else: # Must have a list or range
            #status, myList = 0, []
            #myV = ''
            #for char in V+self.punctuationDict['verseSeparator'][0]: # Adds something like a comma at the end to force collecting the final verse digit(s)
                #if status == 0: # Getting a verse number
                    #if char.isdigit(): myV += char
                    #elif myV and char in self.punctuationDict['verseSeparator']: # Just got a verse number
                        #myTuple = (BBB, C, myV, S)
                        #if not self._BibleOrganisationalSystem.isValidBCVRef( myTuple, f"{BBB} {C}:{myV}{S}" ):
                            #haveErrors = True
                        #myList.append( myTuple )
                        #myV = ''
                    #elif myV and char in self.allowedBridgeCharacters: # Just got the start verse of a range
                        #startTuple = (BBB, C, myV, S)
                        #if not self._BibleOrganisationalSystem.isValidBCVRef( startTuple, f"{BBB} {C}:{myV}{S}" ):
                            #haveErrors = True
                        #status, myV = 1, ''
                    #logging.error( f"Invalid {S!r} verse list/range given with {V} {BBB}:{C}{V}" )
                #elif status == 1: # Getting the end of a verse range
                    #assert startTuple
                    #if char.isdigit(): myV += char
                    #elif myV and char in self.punctuationDict['verseSeparator']: # Just got the end of the range
                        #endTuple = (BBB, C, myV, S)
                        #if not self._BibleOrganisationalSystem.isValidBCVRef( endTuple, f"{BBB} {C}:{myV}{S}" ):
                            #haveErrors = True
                        #verseList = self._BibleOrganisationalSystem.expandCVRange( startTuple, endTuple, bookOrderSystem=self._BibleOrganisationalSystem )
                        #if verseList is not None: myList.extend( verseList )
                        #status, myV = 0, ''
            #if (status>0 or myV): logging.error( f"Invalid {S!r} verse list/range given with {V} {BBB}:{C}{V}" )
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "myList", myList )

        ## Now see if we can find any of these references in our internal list
        #for myRefTuple in myList:
            #for refTuple in self.referenceList:
                #if len(refTuple) == 2: # it's a range
                    #startRefTuple, endRefTuple = refTuple
                    #expandedList = self._BibleOrganisationalSystem.expandCVRange( startRefTuple, endRefTuple, bookOrderSystem=self._BibleOrganisationalSystem )
                    #if myRefTuple in expandedList: return True
                    #elif S is None:
                        #for refTuple in expandedList:
                            #if myRefTuple[0]==refTuple[0] and myRefTuple[1]==refTuple[1] and myRefTuple[2]==refTuple[2]: return True # Just compare BBB,C,V (not S)
                #elif myRefTuple == refTuple: return True
                #elif S is None and myRefTuple[0]==refTuple[0] and myRefTuple[1]==refTuple[1] and myRefTuple[2]==refTuple[2]: return True # Just compare BBB,C,V (not S)
        #return False
    ## end of BibleAnchorReference:containsReference


    def matchesAnchorString( self, anchorString:str, location:str|None=None ) -> bool:
        """
        Compares the given footnote or cross-reference anchor string, and sees if it matches where we are in the text.

        Returns True or False.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"matchesAnchorString: {self.homeTuple} passed {anchorString!r}" )
        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag or DEBUGGING_THIS_MODULE:
            assert anchorString
        elif not anchorString: return False

        adjAnchorString = anchorString.strip()
        if adjAnchorString[-2:]==' a': adjAnchorString = adjAnchorString[:-2] # Remove any trailing subnote letter
        if adjAnchorString[-1]==':': adjAnchorString = adjAnchorString[:-1] # Remove any trailing punctuation
        assert adjAnchorString # Make sure there's still something left
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Parsing {adjAnchorString!r}" )
        haveErrors, haveWarnings, resultList = self.parseAnchorString( adjAnchorString, location )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {resultList!r} got {anchorString} {haveErrors} {haveWarnings}" )
        result = self.getReferenceList()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {result!r} got {adjAnchorString}" )

        def getVerseNumber( verseString:str ) -> int|None:
            """ Get the verse number (without any suffix) as an int. """
            digits = ''
            for char in verseString:
                if not char.isdigit(): break
                digits += char
            return int(digits) if digits else None

        # Our home verse(s) could be a single verse, a list, or a range, e.g., 17 or 17,18 or 17-19
        homeVerseRanges = []
        for verseBit in self.verseString.split( ',' ):
            startV, finishV = (verseBit.split( '-', 1 ) + [verseBit])[:2]
            startVint, finishVint = getVerseNumber( startV ), getVerseNumber( finishV )
            if startVint is not None and finishVint is not None:
                homeVerseRanges.append( (startVint, finishVint) )

        for refTuple in result:
            if len(refTuple) == 2: # it's a range, e.g., 12:17-19 or 12:17-13:2
                (_sBBB, sC, sV, _sS), (_fBBB, fC, fV, _fS) = refTuple
            else: (_sBBB, sC, sV, _sS) = (_fBBB, fC, fV, _fS) = refTuple
            if not sC: sC = self.chapterString
            if not fC: fC = sC
            if not (sC.isdigit() and fC.isdigit() and self.chapterString.isdigit()) \
            or not int(sC) <= int(self.chapterString) <= int(fC):
                continue # it's not in our chapter
            startVint = getVerseNumber( sV ) if sC == self.chapterString else 0
            finishVint = getVerseNumber( fV ) if fC == self.chapterString else 999
            if startVint is None or finishVint is None: continue
            for homeStartVint, homeFinishVint in homeVerseRanges:
                if startVint <= homeFinishVint and homeStartVint <= finishVint: # the ranges overlap
                    return True # We don't care about suffixes
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"matchesAnchorString: {self.homeTuple} passed {anchorString!r}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"  Parsing {adjAnchorString!r}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"  From {resultList!r} got {anchorString} {haveErrors} {haveWarnings}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"  From {result!r} got {adjAnchorString}" )
        return False
    # end of BibleAnchorReference:matchesAnchorString
# end of class BibleAnchorReference



def briefDemo() -> None:
    """
    Demonstrate parsing some Bible reference strings.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    ourBOS = BibleOrganisationalSystem( 'RSV' )
    printProcessingMessages = True

    if 1: # test BibleSingleReference
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        BSR = BibleSingleReference( ourBOS )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BSR ) # Just print a summary
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSingle Reference (good)" )
        for ref in ("Mat 7:3","Mat.7:3","Mat. 7:3","Mt. 7:3","Mt.7:3","Jde 7","Jde. 7","Jde 1:7","Jde. 1:7","Job 8:4","Job. 8:4","Job8:4","Job  8:4","Lev. 8:4b"):
            if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BSR got {BSR.parseReferenceString(ref)}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSingle Reference (bad)" )
        for ref in ("Intro","Mat 0:3","Mat.7:0","Mat. 77:3","Mt. 7:93","M 7:3","Mit 7:3","Mt. 7:3","Mit. 7:3","Mat. 7:3ab","Mat, 7:3","Mat. 7:3xyz5"):
            if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BSR got {BSR.parseReferenceString(ref)}" )

    if 1: # test BibleSingleReferences
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        BSRs = BibleSingleReferences( ourBOS )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BSRs ) # Just print a summary
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSingle References (good)" )
        for ref in ("Mat 7:3","Mat.7:3","Mat. 7:3","Mt. 7:3","Mt.7:3","Jde 7","Jde. 7","Jde 1:7","Jde. 1:7","Job 8:4","Job. 8:4","Job8:4","Job  8:4","Lev. 8:4b"):
            if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BSRs got {BSRs.parseReferenceString(ref)}" )
        for ref in ("Mat. 7:3,7","Mat. 7:3; 4:7","Mat. 7:3,7; 4:7","Mat. 7:3,7; 4:7,9,11","Mat. 7:3; Heb. 2:2; Rev. 1:1","Mat. 7:3,7; Heb 2:2,9; Rev. 1:1","Mat. 7:3,7; 8:17; Heb 2:2,9; 4:4,7; Rev. 1:1; 1:1","Mrk. 7:3a,7b,8"):
            if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BSRs got {BSRs.parseReferenceString(ref)}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSingle References (bad)" )
        for ref in ("Mat 0:3","Mat.7:0","Mat. 77:3","Mt. 7:93","M 7:3","Mit 7:3","Mt. 7:3","Mit. 7:3","Mat. 7:3ab","Mat, 7:3","Mat. 7:3xyz5"):
            if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BSRs got {BSRs.parseReferenceString(ref)}" )

    if 1: # test BibleReferenceList
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        BRL = BibleReferenceList( ourBOS )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BRL ) # Just print a summary
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BRL.makeReferenceString(("MAT",'7','3')), BRL.makeReferenceString(("PHM",'1','3')), BRL.makeReferenceString(("CO1",'2','1','a')), BRL.makeReferenceString(("CO2",'7')) )
        if 1:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n\nSingle References for Ranges (good)" )
            for ref in ("Mat 7:3","Mat.7:3","Mat. 7:3","Mt. 7:3","Mt.7:3","Jde 7","Jde. 7","Jde 1:7","Jde. 1:7","Job 8:4","Job. 8:4","Job8:4","Job  8:4","Lev. 8:4b", \
                        "Mat. 7:3,7","Mat. 7:3; 4:7","Mat. 7:3,7; 4:7","Mat. 7:3,7; 4:7,9,11","Mat. 7:3; Heb. 2:2; Rev. 1:1","Mat. 7:3,7; Heb 2:2,9; Rev. 1:1","Mat. 7:3,7; 8:17; Heb 2:2,9; 4:4,7; Rev. 1:1; 1:1","Mrk. 7:3a,7b,8"):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got {BRL.parseReferenceString(ref)}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSingle References for Ranges (bad)" )
            for ref in ("Mat 0:3","Mat.7:0","Mat. 77:3","Mt. 7:93","M 7:3","Mit 7:3","Mt. 7:3","Mit. 7:3","Mat. 7:3ab","Mat, 7:3","Mat. 7:3xyz5"):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BSRs got {BRL.parseReferenceString(ref)}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n\nSingle Ranges (good)" )
            for ref in ("Mat 7:3-7","Mat.7:3-11","Mat. 7:13-8:2","Mt. 7:3,5-9","Mt.7:3-4,6-9","Jde 7-8","Jde. 1-3","Jde 1:7-8","Jud. 1:1-3,5,7-9","EXO.4:14,27c-30;  5:1,4,20; 6:13,20,23,25-27a; 7:1,2,6b-10a,10,12,19,20; 8:1,2,4,8,12,13,21;"):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got {BRL.parseReferenceString(ref)}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"OSIS result is {BRL.getOSISRefList()!r}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSingle Ranges (bad)" )
            for ref in ("EXO.4:14-12; NUM.3:12-1:5; JOS.4:5-5","Mt. 7:7;"):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got {BRL.parseReferenceString(ref)}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n\nNow some chapter Ranges (good)" )
            for ref in ("Dan. 5","Gen. 1-11","Act.4-7; Mat.5-7"):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got {BRL.parseReferenceString(ref)}" )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"OSIS result is {BRL.getOSISRefList()!r}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nNow some chapter Ranges (bad)" )
            for ref in ("Tit. 1:2; 1:2-7","Jer. 95","Exo. 23-99","1 Cor.9-7; 1Tim.5-7:2"):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got {BRL.parseReferenceString(ref)}" )
            for ref in ("Jhn. 3:16", "Rev. 2:1-3" ):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got OSIS {BRL.parseToOSIS(ref)!r}" )
        if 1:
            for ref in ("Mat. 27:15a-Mrk. 2:4b", "1Sml. 16:1-1Kngs. 2:11", "Eze. 27:12-13,22", ):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nProcessing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got OSIS {BRL.parseToOSIS(ref)!r}" )
                l1, l2 = BRL.getReferenceList(), BRL.getReferenceList( expanded=True )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "List is: ", l1 )
                if l2!=l1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Expanded:", l2 )
        if 1:
            originalRefs = ( \
                    #"Mt 3:2; 4:17;  9:35; 10:7; 11:12,13; 12:28; 13:11, 19, 44, 45, 47, 52; 18:23; 19:12; 20:1; 22:2; 24:14, 25:1, 14, 31; Mk 1:15; 4:11; 9:1; 10:15; 11:10; 15:43; Lk 1:32, 33; 3:1,2; 4:43; 8:1, 10; 9:1,2, 11, 27, 60, 62; 10:9, 11; 16:16; 17:19, 20, 22; 18:17, 29; 19:11, 15; 21:31; 22:18, 28-29; 23:43, 50-52; Jn 18:36; Ac 1:2,3,30; 7:18; 8:12; 13:22; 19:8; 20:25; 28:23, 31; Rm 15:12; Col 4:10,11; 2 Ti 4:1; Rev 11:17; 12:10", \
                    #"Mt 5:3, 10, 19, 20; 11:11; 13:24, 31, 33 41; 18:1, 3, 4; 19:14, 23, 24; 21:31, 43; 23:13; Mk 4:30; 10:14, 23, 24, 25; 12:34; Lk 6:20; 7:28; 12:32; 13:18,20, 18:16, 24,25; 19:14, 27; John 3:3, 3:5; Ac 1:6; 7:10; Ac 1 Co 6:9, 10; 15:24-25, 50; Gal 5:21; Eph 5:5; Col 1:12", \
                    #"Mt 7:21; 8:11; 11:12,13; 13:43; 16:19; 24:7; 25:34; 26:29; Mk 6:23; 9:47; 10:37; 13:8; 14:25; Lk 13:21, 24-25; 13:28, 29; 14:15; 17:21; 21:10; 22:16, 30; Ac 1:6; 7:10; 14:22; 15:16,50; Col 1:12; 1 Th 2:11,12; 2 Th 1:5; 4:18; Heb 12:28; Jas 2:5; 2 Pe 1:11; Rev 3:7; 16:10", \
                )
            fixedRefs = ( \
                    "Mt. 3:2; 4:17; 9:35; 10:7; 11:12,13; 12:28; 13:11,19,44,45,47,52; 18:23; 19:12; 20:1; 22:2; 24:14; 25:1,14,31; Mk. 1:15; 4:11; 9:1; 10:15; 11:10; 15:43; Lk. 1:32,33; 3:1,2; 4:43; 8:1,10; 9:1,2,11,27,60,62; 10:9,11; 16:16; 17:19,20,22; 18:17,29; 19:11,15; 21:31; 22:18,28-29; 23:43,50-52; Jn 18:36; Ac. 1:2,3,30; 7:18; 8:12; 13:22; 19:8; 20:25; 28:23,31; Rm. 15:12; Col. 4:10,11; 2 Ti. 4:1; Rev. 11:17; 12:10", \
                    "Mt. 5:3,10,19,20; 11:11; 13:24,31,33,41; 18:1,3,4; 19:14,23,24; 21:31,43; 23:13; Mk. 4:30; 10:14,23,24,25; 12:34; Lk 6:20; 7:28; 12:32; 13:18,20; 18:16,24,25; 19:14,27; John 3:3; 3:5; Ac. 1:6; 7:10; 1 Co. 6:9,10; 15:24-25,50; Gal. 5:21; Eph. 5:5; Col. 1:12", \
                    "Mt. 7:21; 8:11; 11:12,13; 13:43; 16:19; 24:7; 25:34; 26:29; Mk. 6:23; 9:47; 10:37; 13:8; 14:25; Lk 13:21,24-25; 13:28,29; 14:15; 17:21; 21:10; 22:16,30; Ac 1:6; 7:10; 14:22; 15:16,50; Col. 1:12; 1 Th. 2:11,12; 2 Th. 1:5; 4:18; Heb. 12:28; Jas. 2:5; 2 Pe. 1:11; Rev. 3:7; 16:10", \
                )
            for ref in fixedRefs:
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nProcessing {ref!r} reference string…" )
                oL = BRL.parseToOSIS( ref )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"From {ref!r}\n  BRL got OSIS {oL!r}" )
                l1, l2 = BRL.getReferenceList(), BRL.getReferenceList( expanded=True )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "List is: ", l1 )
                #if l2!=l1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Expanded:", l2 )
                if oL is not None:
                    sucessFlag, hvWarnings, l3 = BRL.parseOSISReferenceString( oL )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Now got: ", l3 )
        if 1:
            for ref in ( "1Cor.3.5-1Cor.3.9", ):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nProcessing {ref!r} OSIS reference string…" )
                sucessFlag, hvWarnings, resultList = BRL.parseOSISReferenceString( ref )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"From {ref!r}\n  BRL got {resultList!r}" )
                l1, l2 = BRL.getReferenceList(), BRL.getReferenceList( expanded=True )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "List is: ", l1 )
                if l2!=l1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Expanded:", l2 )

    if 1: # test BibleAnchorReference
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        for ourBBB, ourC, ourV, ourAnchor in ( ('GEN','17','25', '17:25'), \
                                            ('EXO','12','17-18', '12:17'), ('LEV','12','17-18', '12:18'), ('NUM','12','17', '12:17-18'), ('DEU','12','18', '12:17-18'), \
                                            ('JOS','12','17,18', '12:17'), ('JDG','12','17,18', '12:18'), ('SA1','12','17', '12:17,18'), ('SA2','12','18', '12:17,18'), \
                                            ('CH1','12','17-19', '12:18'), ('CH2','12','18', '12:17-19'), ):
            BAR = BibleAnchorReference( ourBBB, ourC, ourV )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"From {ourBBB} '{ourC}' '{ourV}' got BibleAnchorReference = {BAR}" ) # Just print a summary
            result = BAR.matchesAnchorString( ourAnchor )
            if result: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Matched ourAnchor '{ourAnchor}'" )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    DIDN'T MATCH ourAnchor '{ourAnchor}' <--------------------- Oops!" )
# end of BibleReferences.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    ourBOS = BibleOrganisationalSystem( 'RSV' )
    printProcessingMessages = True

    if 1: # test BibleSingleReference
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        BSR = BibleSingleReference( ourBOS )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BSR ) # Just print a summary
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSingle Reference (good)" )
        for ref in ("Mat 7:3","Mat.7:3","Mat. 7:3","Mt. 7:3","Mt.7:3","Jde 7","Jde. 7","Jde 1:7","Jde. 1:7","Job 8:4","Job. 8:4","Job8:4","Job  8:4","Lev. 8:4b"):
            if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BSR got {BSR.parseReferenceString(ref)}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSingle Reference (bad)" )
        for ref in ("Intro","Mat 0:3","Mat.7:0","Mat. 77:3","Mt. 7:93","M 7:3","Mit 7:3","Mt. 7:3","Mit. 7:3","Mat. 7:3ab","Mat, 7:3","Mat. 7:3xyz5"):
            if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BSR got {BSR.parseReferenceString(ref)}" )

    if 1: # test BibleSingleReferences
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        BSRs = BibleSingleReferences( ourBOS )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BSRs ) # Just print a summary
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSingle References (good)" )
        for ref in ("Mat 7:3","Mat.7:3","Mat. 7:3","Mt. 7:3","Mt.7:3","Jde 7","Jde. 7","Jde 1:7","Jde. 1:7","Job 8:4","Job. 8:4","Job8:4","Job  8:4","Lev. 8:4b"):
            if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BSRs got {BSRs.parseReferenceString(ref)}" )
        for ref in ("Mat. 7:3,7","Mat. 7:3; 4:7","Mat. 7:3,7; 4:7","Mat. 7:3,7; 4:7,9,11","Mat. 7:3; Heb. 2:2; Rev. 1:1","Mat. 7:3,7; Heb 2:2,9; Rev. 1:1","Mat. 7:3,7; 8:17; Heb 2:2,9; 4:4,7; Rev. 1:1; 1:1","Mrk. 7:3a,7b,8"):
            if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BSRs got {BSRs.parseReferenceString(ref)}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSingle References (bad)" )
        for ref in ("Mat 0:3","Mat.7:0","Mat. 77:3","Mt. 7:93","M 7:3","Mit 7:3","Mt. 7:3","Mit. 7:3","Mat. 7:3ab","Mat, 7:3","Mat. 7:3xyz5"):
            if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BSRs got {BSRs.parseReferenceString(ref)}" )

    if 1: # test BibleReferenceList
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        BRL = BibleReferenceList( ourBOS )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BRL ) # Just print a summary
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, BRL.makeReferenceString(("MAT",'7','3')), BRL.makeReferenceString(("PHM",'1','3')), BRL.makeReferenceString(("CO1",'2','1','a')), BRL.makeReferenceString(("CO2",'7')) )
        if 1:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n\nSingle References for Ranges (good)" )
            for ref in ("Mat 7:3","Mat.7:3","Mat. 7:3","Mt. 7:3","Mt.7:3","Jde 7","Jde. 7","Jde 1:7","Jde. 1:7","Job 8:4","Job. 8:4","Job8:4","Job  8:4","Lev. 8:4b", \
                        "Mat. 7:3,7","Mat. 7:3; 4:7","Mat. 7:3,7; 4:7","Mat. 7:3,7; 4:7,9,11","Mat. 7:3; Heb. 2:2; Rev. 1:1","Mat. 7:3,7; Heb 2:2,9; Rev. 1:1","Mat. 7:3,7; 8:17; Heb 2:2,9; 4:4,7; Rev. 1:1; 1:1","Mrk. 7:3a,7b,8"):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got {BRL.parseReferenceString(ref)}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSingle References for Ranges (bad)" )
            for ref in ("Mat 0:3","Mat.7:0","Mat. 77:3","Mt. 7:93","M 7:3","Mit 7:3","Mt. 7:3","Mit. 7:3","Mat. 7:3ab","Mat, 7:3","Mat. 7:3xyz5"):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BSRs got {BRL.parseReferenceString(ref)}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n\nSingle Ranges (good)" )
            for ref in ("Mat 7:3-7","Mat.7:3-11","Mat. 7:13-8:2","Mt. 7:3,5-9","Mt.7:3-4,6-9","Jde 7-8","Jde. 1-3","Jde 1:7-8","Jud. 1:1-3,5,7-9","EXO.4:14,27c-30;  5:1,4,20; 6:13,20,23,25-27a; 7:1,2,6b-10a,10,12,19,20; 8:1,2,4,8,12,13,21;"):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got {BRL.parseReferenceString(ref)}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"OSIS result is {BRL.getOSISRefList()!r}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nSingle Ranges (bad)" )
            for ref in ("EXO.4:14-12; NUM.3:12-1:5; JOS.4:5-5","Mt. 7:7;"):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got {BRL.parseReferenceString(ref)}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n\nNow some chapter Ranges (good)" )
            for ref in ("Dan. 5","Gen. 1-11","Act.4-7; Mat.5-7"):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got {BRL.parseReferenceString(ref)}" )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"OSIS result is {BRL.getOSISRefList()!r}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nNow some chapter Ranges (bad)" )
            for ref in ("Tit. 1:2; 1:2-7","Jer. 95","Exo. 23-99","1 Cor.9-7; 1Tim.5-7:2"):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got {BRL.parseReferenceString(ref)}" )
            for ref in ("Jhn. 3:16", "Rev. 2:1-3" ):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Processing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got OSIS {BRL.parseToOSIS(ref)!r}" )
        if 1:
            for ref in ("Mat. 27:15a-Mrk. 2:4b", "1Sml. 16:1-1Kngs. 2:11", "Eze. 27:12-13,22", ):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nProcessing {ref!r} reference string…" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  From {ref!r} BRL got OSIS {BRL.parseToOSIS(ref)!r}" )
                l1, l2 = BRL.getReferenceList(), BRL.getReferenceList( expanded=True )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "List is: ", l1 )
                if l2!=l1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Expanded:", l2 )
        if 1:
            originalRefs = ( \
                    #"Mt 3:2; 4:17;  9:35; 10:7; 11:12,13; 12:28; 13:11, 19, 44, 45, 47, 52; 18:23; 19:12; 20:1; 22:2; 24:14, 25:1, 14, 31; Mk 1:15; 4:11; 9:1; 10:15; 11:10; 15:43; Lk 1:32, 33; 3:1,2; 4:43; 8:1, 10; 9:1,2, 11, 27, 60, 62; 10:9, 11; 16:16; 17:19, 20, 22; 18:17, 29; 19:11, 15; 21:31; 22:18, 28-29; 23:43, 50-52; Jn 18:36; Ac 1:2,3,30; 7:18; 8:12; 13:22; 19:8; 20:25; 28:23, 31; Rm 15:12; Col 4:10,11; 2 Ti 4:1; Rev 11:17; 12:10", \
                    #"Mt 5:3, 10, 19, 20; 11:11; 13:24, 31, 33 41; 18:1, 3, 4; 19:14, 23, 24; 21:31, 43; 23:13; Mk 4:30; 10:14, 23, 24, 25; 12:34; Lk 6:20; 7:28; 12:32; 13:18,20, 18:16, 24,25; 19:14, 27; John 3:3, 3:5; Ac 1:6; 7:10; Ac 1 Co 6:9, 10; 15:24-25, 50; Gal 5:21; Eph 5:5; Col 1:12", \
                    #"Mt 7:21; 8:11; 11:12,13; 13:43; 16:19; 24:7; 25:34; 26:29; Mk 6:23; 9:47; 10:37; 13:8; 14:25; Lk 13:21, 24-25; 13:28, 29; 14:15; 17:21; 21:10; 22:16, 30; Ac 1:6; 7:10; 14:22; 15:16,50; Col 1:12; 1 Th 2:11,12; 2 Th 1:5; 4:18; Heb 12:28; Jas 2:5; 2 Pe 1:11; Rev 3:7; 16:10", \
                )
            fixedRefs = ( \
                    "Mt. 3:2; 4:17; 9:35; 10:7; 11:12,13; 12:28; 13:11,19,44,45,47,52; 18:23; 19:12; 20:1; 22:2; 24:14; 25:1,14,31; Mk. 1:15; 4:11; 9:1; 10:15; 11:10; 15:43; Lk. 1:32,33; 3:1,2; 4:43; 8:1,10; 9:1,2,11,27,60,62; 10:9,11; 16:16; 17:19,20,22; 18:17,29; 19:11,15; 21:31; 22:18,28-29; 23:43,50-52; Jn 18:36; Ac. 1:2,3,30; 7:18; 8:12; 13:22; 19:8; 20:25; 28:23,31; Rm. 15:12; Col. 4:10,11; 2 Ti. 4:1; Rev. 11:17; 12:10", \
                    "Mt. 5:3,10,19,20; 11:11; 13:24,31,33,41; 18:1,3,4; 19:14,23,24; 21:31,43; 23:13; Mk. 4:30; 10:14,23,24,25; 12:34; Lk 6:20; 7:28; 12:32; 13:18,20; 18:16,24,25; 19:14,27; John 3:3; 3:5; Ac. 1:6; 7:10; 1 Co. 6:9,10; 15:24-25,50; Gal. 5:21; Eph. 5:5; Col. 1:12", \
                    "Mt. 7:21; 8:11; 11:12,13; 13:43; 16:19; 24:7; 25:34; 26:29; Mk. 6:23; 9:47; 10:37; 13:8; 14:25; Lk 13:21,24-25; 13:28,29; 14:15; 17:21; 21:10; 22:16,30; Ac 1:6; 7:10; 14:22; 15:16,50; Col. 1:12; 1 Th. 2:11,12; 2 Th. 1:5; 4:18; Heb. 12:28; Jas. 2:5; 2 Pe. 1:11; Rev. 3:7; 16:10", \
                )
            for ref in fixedRefs:
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nProcessing {ref!r} reference string…" )
                oL = BRL.parseToOSIS( ref )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"From {ref!r}\n  BRL got OSIS {oL!r}" )
                l1, l2 = BRL.getReferenceList(), BRL.getReferenceList( expanded=True )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "List is: ", l1 )
                #if l2!=l1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Expanded:", l2 )
                if oL is not None:
                    sucessFlag, hvWarnings, l3 = BRL.parseOSISReferenceString( oL )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Now got: ", l3 )
        if 1:
            for ref in ( "1Cor.3.5-1Cor.3.9", ):
                if printProcessingMessages: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nProcessing {ref!r} OSIS reference string…" )
                sucessFlag, hvWarnings, resultList = BRL.parseOSISReferenceString( ref )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"From {ref!r}\n  BRL got {resultList!r}" )
                l1, l2 = BRL.getReferenceList(), BRL.getReferenceList( expanded=True )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "List is: ", l1 )
                if l2!=l1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Expanded:", l2 )

    if 1: # test BibleAnchorReference
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        for ourBBB, ourC, ourV, ourAnchor in ( ('GEN','17','25', '17:25'), \
                                            ('EXO','12','17-18', '12:17'), ('LEV','12','17-18', '12:18'), ('NUM','12','17', '12:17-18'), ('DEU','12','18', '12:17-18'), \
                                            ('JOS','12','17,18', '12:17'), ('JDG','12','17,18', '12:18'), ('SA1','12','17', '12:17,18'), ('SA2','12','18', '12:17,18'), \
                                            ('CH1','12','17-19', '12:18'), ('CH2','12','18', '12:17-19'), ):
            BAR = BibleAnchorReference( ourBBB, ourC, ourV )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"From {ourBBB} '{ourC}' '{ourV}' got BibleAnchorReference = {BAR}" ) # Just print a summary
            result = BAR.matchesAnchorString( ourAnchor )
            if result: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Matched ourAnchor '{ourAnchor}'" )
            else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    DIDN'T MATCH ourAnchor '{ourAnchor}' <--------------------- Oops!" )
# end of BibleReferences.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of BibleReferences.py
