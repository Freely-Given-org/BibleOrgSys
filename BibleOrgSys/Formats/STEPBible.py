#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
#
# STEPBible.py
#
# Module handling the STEPBible tagged Hebrew and Greek text files

"""
Module reading and loading the STEPBible Translators Amalgamated Hebrew OT (TAHOT) and Greek NT (TAGNT) files.

The files (CC BY 4.0) are in the 'Translators Amalgamated OT+NT' folder of https://github.com/STEPBible/STEPBible-Data
    and the format is described at the beginning of each file.

They're tab-separated text files with one word on each line, e.g.,
    Gen.1.1#01=L	בְּ/רֵאשִׁ֖ית	be./re.Shit	in/ beginning	H9003/{H7225G}	HR/Ncfsa	…
    Mat.1.1#01=NKO	Βίβλος (Biblos)	[The] book	G0976=N-NSF	βίβλος=book	NA28+NA27+Tyn+SBL+WH+Treg+TR+Byz	…
All the other lines are explanations, or interlinear copies of the same information.

Each word becomes a USFM \\w field with these attributes:
    lemma       the dictionary form
    strong      the plain Strong's number, e.g., H7225
    x-dstrong   STEPBible's extended Strong's numbers (if they have more information), e.g., H9003/H7225G
    x-morph     the grammar code
    x-gloss     the English gloss
    x-xlit      the transliteration
    x-submeaning the meaning here of a word that has several meanings, or who or where a name is,
                    e.g., : beginning»first:1_beginning or David»David:David@Rut.4.17
    x-morphemes the word with slashes between the prefixes, root, and suffixes (Hebrew only, when there's more than one)

Hebrew:
    The text is the one that translators use, i.e., the Qere rather than the Ketiv.
    The Ketiv, and other variants which affect the meaning, are put in footnotes.
    Words restored from the Greek (which aren't in any Hebrew manuscript) are marked as added words.
    An open section (פ) starts a new \\p paragraph, and a closed section (ס) starts a new \\m paragraph.
    The files have both the English (NRSV) and the Hebrew chapter and verse numbers, and either can be used.

Greek:
    The files have all the words from several editions, so only the words in the requested edition are loaded.
    Words and variants from the other editions are put in footnotes.

Limitations:
    The different spellings and the different word orders in the editions are ignored,
        so editions other than NA28/NA27 have the correct words, but not always the exact text of that edition.
    The spelling variants, Spanish glosses, and links between words aren't loaded.
"""
from pathlib import Path
import logging
import os
import re
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKept
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "STEPBible"
PROGRAM_NAME = "STEPBible tagged text format handler"
PROGRAM_VERSION = '0.11'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


FILENAME_RE = re.compile( r'TA(?:HOT|GNT) .+\.txt' )

GREEK_EDITIONS = ( 'NA28', 'NA27', 'Tyn', 'SBL', 'WH', 'Treg', 'TR', 'Byz' )
HEBREW_SOURCES = { 'K':'Ketiv', 'Q':'Qere', 'L':'Leningrad', 'A':'Aleppo', 'B':'BHS', 'C':'Cairensis', 'D':'Dead Sea Scrolls', 'E':'Emendation',
                'F':'Different word division', 'H':'Ben Chaim', 'P':'Different punctuation', 'S':'Scribal tradition', 'V':'Some manuscripts', 'X':'Greek' }

# The groups are the book, chapter, verse, alternative chapter and verse, word number, and type
WORD_REFERENCE_RE = re.compile( r'([1-3A-Z][A-Za-z]{2})\.(\d+)\.(\d+)(?:([(\[{])(\d+)\.(\d+)[)\]}])?#(\d+)=(\S+)' )
HEBREW_VARIANT_RE = re.compile( r'\s*([A-Za-z]+)= .*? \((.*?)\) "(.*?)"\+? \(.*\)\s*;?\s*' ) # e.g., K= 'o.ho.Lo/h (אָהֳלֹ/ה\׃) "tent/ his" (H0168G/H9023\H9016=HNcbsc/Sp3ms)
GREEK_VARIANT_RE = re.compile( r'\s*(.+?) \((?:\w+=)?[^()]*\) (.*?) - ([GH]\d.*) in: (.*?)\s*;?\s*' ) # e.g., ὡς (t=hōs) about - G5613=PRT in: NA28+Tyn
HEBREW_SUBMEANING_RE = re.compile( r'\{H\d+[A-Za-z]?(?:#\d+)?=[^={}]*=([^{}]*)\}' ) # Only for the root, e.g., {H7225G=רֵאשִׁית=: beginning»first:1_beginning}
GREEK_VARIANT_TRANSLITERATION_RE = re.compile( r' \((?:\w+=)?([^()]*)\)' ) # e.g., ὡς (t=hōs)
STRONGS_RE = re.compile( r'([GH])0*(\d+)[A-Za-z]?' )



def isSTEPBibleFile( filepath ) -> bool:
    """
    Check both the filename and the start of the file.
    """
    filepath = Path( filepath )
    if not FILENAME_RE.fullmatch( filepath.name ): return False
    try:
        with open( filepath, encoding='utf-8-sig' ) as myFile: return myFile.readline( 100 ).startswith( filepath.name[:5] )
    except (OSError, UnicodeDecodeError): return False
# end of isSTEPBibleFile


def findSTEPBibleFiles( folder ) -> list[str]:
    """ Returns the sorted filenames of any STEPBible Hebrew and Greek files in the folder. """
    try: return sorted( filename for filename in os.listdir( folder ) if isSTEPBibleFile( os.path.join( folder, filename ) ) )
    except OSError: return [] # e.g., can't read system folder
# end of findSTEPBibleFiles


def STEPBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | STEPBible | int | None':
    """
    Given a folder, search for STEPBible files in the folder and in the next level down.
        All the files in one folder are taken as one Bible.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one STEPBible Bible is found,
        returns the loaded STEPBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"STEPBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"STEPBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"STEPBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Look in the given folder, and if there's nothing there, look one level down
    foundFolders = [givenFolderName] if findSTEPBibleFiles( givenFolderName ) else []
    if not foundFolders:
        for something in sorted( os.listdir( givenFolderName ) ):
            somepath = os.path.join( givenFolderName, something )
            if os.path.isdir( somepath ) and something not in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS and findSTEPBibleFiles( somepath ):
                foundFolders.append( somepath )
    if not foundFolders: return None

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"STEPBibleFileCheck found {len(foundFolders)} {foundFolders}" )
    if len(foundFolders) == 1 and (autoLoad or autoLoadBooks):
        sB = STEPBible( foundFolders[0] )
        if autoLoadBooks: sB.load() # Load and process the files
        return sB
    return len(foundFolders)
# end of STEPBibleFileCheck



def makeWordField( word:str, attributes:dict[str,str], nested:bool=False ) -> str:
    """
    Make a USFM word field, e.g., \\w Βίβλος|lemma="βίβλος" strong="G976"\\w*
    """
    attributeString = ' '.join( f'''{name}="{re.sub( r'[|"]', "'", value ).replace( chr(92), '' )}"''' for name,value in attributes.items() if value )
    plus = '+' if nested else ''
    return f"\\{plus}w {word}{'|' if attributeString else ''}{attributeString}\\{plus}w*"
# end of makeWordField


def getPlainStrongs( extendedStrongs:str ) -> str:
    """ Convert to the usual Strong's numbers, e.g., H0430G to H430. Skips STEPBible's own numbers for prefixes, etc. """
    results = []
    for letter,number in STRONGS_RE.findall( extendedStrongs ):
        if letter=='H' and int(number) > 8674: continue
        if letter+number not in results: results.append( letter+number )
    return ','.join( results )
# end of getPlainStrongs


def tidySubmeaning( submeaning:str ) -> str:
    """ The Greek files have a vertical bar (which starts the attributes in USFM) where the Hebrew files mostly have a colon. """
    return submeaning.replace( '|', ':' ).strip()
# end of tidySubmeaning


def tidyHebrew( text:str ) -> str:
    """ Remove the dividers and the section marks. """
    return re.sub( r'\\ \\[ספ]', '', text ).replace( '/', '' ).replace( '\\', '' ).strip()
# end of tidyHebrew


def tidyGloss( gloss:str ) -> str:
    """ Make a gloss suitable for a footnote. """
    return re.sub( r'\s+', ' ', gloss.replace( '/', ' ' ) ).strip()
# end of tidyGloss


def makeNote( entries:list[str] ) -> str:
    """ Make a footnote if there's anything to go in it. """
    return f"\\f + \\ft {'; '.join( entries )}\\f*" if entries else ''
# end of makeNote


def convertHebrewWord( fields:list[str], wordType:str, problems:list[str] ) -> tuple[str,str,str|None]:
    """
    Convert the fields from one Hebrew line.

    Returns the USFM text, any footnote, and the marker (p or m) if there's a new paragraph after it.
        The text is empty if the word was written but not read.
    """
    hebrew, gloss, extendedStrongs, morphology, variants, expandedTags = fields[1].strip(), fields[3].strip(), fields[4], fields[5].strip(), fields[6], fields[11]
    newMarker = 'p' if hebrew.endswith( '\\פ' ) else 'm' if hebrew.endswith( '\\ס' ) else None

    word, _divider, punctuation = re.sub( r'\\ \\[ספ]$', '', hebrew ).partition( '\\' )
    if re.search( '[א-ת]', punctuation ): word, punctuation = f'{word}{punctuation}', '' # It's really two words
    if text := tidyHebrew( word ):
        root = ','.join( re.findall( r'\{(.*?)\}', extendedStrongs ) )
        lemmaMatch = re.search( r'\{H\d+[A-Za-z]?(?:#\d+)?=([^={}]+)=', expandedTags )
        wordStrongs = re.sub( r'\\.*', '', extendedStrongs ).translate( { ord(character):None for character in '{}+ ' } ) # Without the punctuation numbers
        attributes = { 'lemma':lemmaMatch.group(1) if lemmaMatch else '', 'strong':getPlainStrongs( root ), 'x-dstrong':wordStrongs, 'x-morph':morphology, 'x-gloss':gloss,
                        'x-xlit':fields[2].strip(), 'x-submeaning':', '.join( tidySubmeaning( submeaning ) for submeaning in HEBREW_SUBMEANING_RE.findall( expandedTags ) if submeaning.strip() ) }
        if '/' in word: attributes['x-morphemes'] = word.replace( '\\', '' )
        if getPlainStrongs( wordStrongs ) and re.fullmatch( r'H\d+', wordStrongs ): del attributes['x-dstrong'] # It doesn't tell us anything more
        isAdded = wordType.startswith( 'X' )
        text = f"{'\\add ' if isAdded else ''}{makeWordField( text, attributes, isAdded )}{'\\add*' if isAdded else ''}{punctuation.replace( '\\', '' )}"

    entries = []
    for variant in variants.split( ' ¦ ' ):
        if not variant.strip(): continue
        if (match := HEBREW_VARIANT_RE.fullmatch( variant )):
            sources, variantHebrew, variantGloss = match.groups()
            entries.append( f"{', '.join( HEBREW_SOURCES.get( letter, letter ) for letter in sources.upper() )}: {tidyHebrew( variantHebrew )} “{tidyGloss( variantGloss )}”" )
        else: problems.append( f"unknown variant {variant!r}" )
    return text, makeNote( entries ), newMarker
# end of convertHebrewWord


def convertGreekWord( fields:list[str], edition:str, problems:list[str] ) -> tuple[str,str,tuple[str,str,str]|None]:
    """
    Convert the fields from one Greek line.

    Returns the USFM text, any footnote, and None if the word is in the requested edition,
        else empty text, any footnote, and the (editions,word,gloss) which have the word.
    The text might end with ¶ for a new paragraph.
    """
    def getEditions( editionString ): return [re.split( '[»«]', entry )[0].strip() for entry in editionString.split( '+' )]
    def joinEditions( editionNames ): return '+'.join( dict.fromkeys( editionNames ) )
    def removePunctuation( text ): return re.sub( r'^\W+|[^\w᾽\u0300-\u036F]+$', '', text )

    greek, gloss, strongsMorphology, dictionary, editionString, variants = fields[1].strip(), fields[2].strip(), fields[3], fields[4], fields[5], fields[6]
    transliterationMatch, submeaning = re.search( r'\(([^()]*)\)$', greek ), tidySubmeaning( fields[9] )
    greek = re.sub( r'\s*\([^()]*\)$', '', greek ).replace( '¬', '' ).strip() # Remove the transliteration
    if greek.endswith( '¶]]' ): greek = f'{greek[:-3]}]]¶'
    editions = getEditions( editionString )
    lemma = dictionary.partition( '=' )[0].strip()
    ownWord, ownGloss = removePunctuation( greek ), tidyGloss( gloss ).rstrip( '.,;:?!' )

    # See if a variant is what's in our edition
    entries = []
    inEdition, usedVariant = edition in editions, False
    for variant in variants.split( ' ¦ ' ):
        if not variant.strip(): continue
        match = GREEK_VARIANT_RE.fullmatch( variant )
        if not match:
            problems.append( f"unknown variant {variant!r}" )
            continue
        variantGreek, variantGloss, variantStrongs, variantEditionString = match.groups()
        variantEditions = getEditions( variantEditionString )
        if edition in variantEditions and not inEdition:
            entries.insert( 0, f'{joinEditions( editions )}: {ownWord} “{ownGloss}”' )
            greek = greek.replace( ownWord, variantGreek )
            gloss, strongsMorphology, lemma = variantGloss, variantStrongs, ''
            transliterationMatch, submeaning = GREEK_VARIANT_TRANSLITERATION_RE.search( variant ), '' # The sub-meaning is for the other word
            inEdition = usedVariant = True
        else: entries.append( f'{joinEditions( variantEditions )}: {variantGreek} “{tidyGloss( variantGloss )}”' )
    if not inEdition: return '', makeNote( entries ), (joinEditions( editions ),ownWord,ownGloss)

    strongs, morphologies = [], []
    for entry in strongsMorphology.split( ' + ' ):
        extendedStrongs, _equals, morphology = entry.strip().partition( '=' )
        strongs.append( extendedStrongs ); morphologies.append( morphology )
    extendedStrongs = ','.join( strongs )
    attributes = { 'lemma':lemma, 'strong':getPlainStrongs( extendedStrongs ), 'x-dstrong':extendedStrongs, 'x-morph':','.join( morphologies ), 'x-gloss':gloss,
                    'x-xlit':transliterationMatch.group(1).strip() if transliterationMatch else '', 'x-submeaning':submeaning }
    if re.fullmatch( r'(?:G\d+,?)+', extendedStrongs ): del attributes['x-dstrong'] # It doesn't tell us anything more
    word = removePunctuation( greek )
    before, _word, after = greek.partition( word )
    return f'{before}{makeWordField( word, attributes )}{after}', makeNote( entries ), None
# end of convertGreekWord



HEBREW_COLUMNS_NOT_KEPT = { 7:'spelling variants', 9:'alternative Strong’s numbers', 10:'links between words' }
GREEK_COLUMNS_NOT_KEPT = { 7:'spelling variants', 8:'Spanish glosses', 10:'links between words', 12:'alternative Strong’s numbers' }

def countColumnsNotKept( fields:list[str], isGreek:bool ) -> None:
    """
    Count the information that we don't load from one line.
    """
    for columnNumber,description in (GREEK_COLUMNS_NOT_KEPT if isGreek else HEBREW_COLUMNS_NOT_KEPT).items():
        if len(fields) > columnNumber and fields[columnNumber].strip(): countNotKept( description )
    if isGreek:
        dictionaryMeaning = fields[4].partition( '=' )[2].strip()
        if dictionaryMeaning and dictionaryMeaning != fields[9].strip(): countNotKept( 'dictionary meanings' )
        countNotKept( 'editions with a different spelling or word order', len( re.findall( '[»«]', fields[5] ) ) )
# end of countColumnsNotKept



class STEPBible( Bible ):
    """
    Class for reading, validating, and converting STEPBible files.
    """
    def __init__( self, sourceFolder, givenName:str|None=None, encoding:str='utf-8', GreekEdition:str='NA28', useHebrewNumbers:bool=False ) -> None:
        """
        Constructor: just sets up the Bible object.

        GreekEdition should be one of the GREEK_EDITIONS above.
        useHebrewNumbers gives the Hebrew chapter and verse numbers for the OT instead of the English ones.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'STEPBible Bible object'
        self.objectTypeString = 'STEP'

        if GreekEdition not in GREEK_EDITIONS: raise ValueError( f"GreekEdition should be one of {GREEK_EDITIONS} not {GreekEdition!r}" )

        # Now we can set our object variables
        self.sourceFolder, self.givenName, self.encoding = sourceFolder, givenName, encoding
        self.GreekEdition, self.useHebrewNumbers = GreekEdition, useHebrewNumbers
        self.sourceFilenames = findSTEPBibleFiles( sourceFolder )
        if not self.sourceFilenames: logging.critical( f"STEPBible: No TAHOT or TAGNT files found in {sourceFolder!r}" )

        # So exporters can convert the chapter and verse numbers
        #   (TAGNT has only 13 verses in 2 Corinthians 13, like our NRS89 system, but our NRSV system has 14)
        self._recordVersificationMetadata( 'STEPBible', 'numbering', 'org' if useHebrewNumbers else 'NRS89' )

        haveHebrew, haveGreek = [any( filename.startswith( start ) for filename in self.sourceFilenames ) for start in ('TAHOT','TAGNT')]
        self.abbreviation = 'STEP' if haveHebrew and haveGreek else 'TAGNT' if haveGreek else 'TAHOT'
        self.name = givenName or { 'STEP':'STEPBible Hebrew and Greek Bible', 'TAHOT':'STEPBible Hebrew OT', 'TAGNT':'STEPBible Greek NT' }[self.abbreviation]
    # end of STEPBible.__init__


    def load( self ) -> None:
        """
        Load all the source files and load book elements.
        """
        loadErrors:list[str] = []
        def logError( errorString:str ) -> None:
            loadErrors.append( errorString )
            logging.error( f"STEPBible: {errorString}" )

        self.settingsDict['Abbreviation'], self.settingsDict['FullName'] = self.abbreviation, self.name
        self.settingsDict['Copyright'] = 'Data created by www.STEPBible.org based on work at Tyndale House Cambridge (CC BY 4.0)'
        self.settingsDict['Source'] = 'https://STEPBible.github.io/STEPBible-Data'

        loadedBooks:dict[BookCode,BibleBook] = {}
        for filename in self.sourceFilenames:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {filename}…" )
            isGreek = filename.startswith( 'TAGNT' )

            # Collect the word lines for each verse of each book
            fileBooks:dict[str,dict[tuple[int,int],list[tuple[str,list[str]]]]] = {}
            otherNumbers:dict[tuple[str,int,int],tuple[int,int]] = {}
            with open( os.path.join( self.sourceFolder, filename ), encoding=f'{self.encoding}-sig' if self.encoding=='utf-8' else self.encoding ) as myFile:
                for lineNumber,line in enumerate( myFile, start=1 ):
                    if '#' not in line[:25] or line[0] == '#': continue
                    fields = line.rstrip( '\n' ).split( '\t' )
                    match = WORD_REFERENCE_RE.fullmatch( fields[0].strip() )
                    if not match: continue # Must be an explanation
                    if len(fields) < 12:
                        logError( f"{filename} line {lineNumber}: only has {len(fields)} fields: {fields[0]}" )
                        continue
                    bookAbbreviation, C, V, bracket, otherC, otherV, _wordNumber, wordType = match.groups()
                    CV = int( C ), int( V )
                    if otherC and not isGreek: # The round brackets have the Hebrew numbers
                        otherCV = int( otherC ), int( otherV )
                        if self.useHebrewNumbers: CV = otherCV
                        else: otherNumbers.setdefault( (bookAbbreviation,*CV), otherCV )
                    fileBooks.setdefault( bookAbbreviation, {} ).setdefault( CV, [] ).append( (wordType,fields) )

            for bookAbbreviation,verses in fileBooks.items():
                try: BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( bookAbbreviation )
                except KeyError:
                    logError( f"{filename}: unknown book {bookAbbreviation!r}" )
                    continue
                if BBB in loadedBooks:
                    logError( f"{filename}: ignored second copy of {BBB}" )
                    continue
                loadedBooks[BBB] = self._makeBook( BBB, verses, otherNumbers, bookAbbreviation, isGreek, logError )
                loadedBooks[BBB].collectNotKeptCounts()

        # The files aren't in the right order
        for BBB in sorted( loadedBooks, key=bos_books_codes_py.get_reference_number ): self.stashBook( loadedBooks[BBB] )
        if loadErrors: self.checkResultsDictionary['Load Errors'] = loadErrors
        self.doPostLoadProcessing()
    # end of STEPBible.load


    def _makeBook( self, BBB:BookCode, verses, otherNumbers, bookAbbreviation:str, isGreek:bool, logError ) -> BibleBook:
        """
        Make the book from the word lines for each verse.
        """
        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'STEPBible Bible Book object'
        thisBook.objectTypeString = 'STEP'
        bookName = bos_books_codes_py.get_english_name_nr( BBB )
        thisBook.addLine( 'id', f'{bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()} {self.name}' )
        thisBook.addLine( 'h', bookName )
        thisBook.addLine( 'toc2', bookName )
        thisBook.addLine( 'mt1', bookName )

        lastC, nextMarker = None, 'p'
        for (C,V),wordLines in verses.items():
            if C != lastC:
                thisBook.addLine( 'c', str(C) )
                lastC, nextMarker = C, 'p'

            # Divide the verse into paragraphs
            problems:list[str] = []
            paragraphs:list[tuple[str|None,str]] = []
            text = ''
            missingWords:list[tuple[str,str,str]] = [] # From the other Greek editions
            verseMarker = nextMarker
            nextMarker = None
            def addMissingWords() -> None:
                """ Make a footnote for each run of words from the same editions. """
                nonlocal text
                while missingWords:
                    editions = missingWords[0][0]
                    run = []
                    while missingWords and missingWords[0][0] == editions: run.append( missingWords.pop( 0 ) )
                    text = f"{text.rstrip()}{makeNote( [f'{editions} add: {' '.join( word for _editions,word,_gloss in run )} “{' '.join( gloss for _editions,_word,gloss in run )}”'] )} "

            for wordType,fields in wordLines:
                countColumnsNotKept( fields, isGreek )
                if isGreek:
                    wordText, note, missing = convertGreekWord( fields, self.GreekEdition, problems )
                    if missing:
                        missingWords.append( missing )
                        countNotKept( 'details of words that are only in other editions' )
                        if note: addMissingWords(); text = f'{text.rstrip()}{note} '
                        continue
                    addMissingWords()
                    newMarker = 'p' if wordText.endswith( '¶' ) else None
                    wordText = wordText.removesuffix( '¶' ).rstrip()
                else: wordText, note, newMarker = convertHebrewWord( fields, wordType, problems )
                if nextMarker and wordText: # Start a new paragraph in the middle of the verse
                    paragraphs.append( (verseMarker,text.strip()) )
                    text, verseMarker, nextMarker = '', nextMarker, None
                if not wordText: text = text.rstrip() # There's only a note
                text += f"{wordText}{note}{'' if wordText.endswith( '־' ) and not note else ' '}"
                if newMarker: nextMarker = newMarker
            addMissingWords()
            paragraphs.append( (verseMarker,text.strip()) )

            if V == 0: # It's a Psalm title
                for _marker,paragraph in paragraphs: thisBook.addLine( 'd', paragraph )
                nextMarker = 'p'
            else:
                for j,(marker,paragraph) in enumerate( paragraphs ):
                    if j == 0:
                        if marker: thisBook.addLine( marker, '' )
                        otherCV = otherNumbers.get( (bookAbbreviation,C,V) )
                        otherNumber = '' if otherCV is None else f"\\va {otherCV[1] if otherCV[0]==C else f'{otherCV[0]}:{otherCV[1]}'}\\va* "
                        thisBook.addLine( 'v', f'{V} {otherNumber}{paragraph}'.rstrip() )
                    else: thisBook.addLine( marker, paragraph )
            for problem in problems: logError( f"{BBB} {C}:{V} {problem}" )
        return thisBook
    # end of STEPBible._makeBook
# end of STEPBible class



def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    from BibleOrgSys.Reference import VerseReferences
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = Path( '/mnt/SSDs/Programming/ExternalPrograms/STEPBible-Data/Translators Amalgamated OT+NT/' )
    if not testFolder.is_dir():
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' is not readable on this computer." )
        return
    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "STEP TestA1", STEPBibleFileCheck( testFolder ) )
    sB = STEPBibleFileCheck( testFolder, autoLoadBooks=True )
    vPrint( 'Normal', DEBUGGING_THIS_MODULE, sB ) # Just print a summary
    for b,c,v in ( ('GEN','1','1'), ('PSA','3','1'), ('MAL','4','6'), ('MAT','1','1'), ('JDE','1','4'), ('REV','22','21') ):
        svk = VerseReferences.SimpleVerseKey( b, c, v )
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, svk.getShortText(), sB.getVerseText( svk ) )
# end of STEPBible.briefDemo


def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    briefDemo()
# end of STEPBible.fullDemo

if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of STEPBible.py
