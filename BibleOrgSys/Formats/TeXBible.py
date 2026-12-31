#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# TeXBible.py
#
# Module exporting a Bible as TeX files (and thence to PDF)
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for exporting a Bible as TeX files,
    and then making PDFs from them with XeLaTeX.

    createTeXFiles( BibleObject, outputFolderpath:Path, defaultControlFolderpath:Path )

The code was moved here from BibleWriter.py in December 2026.

CHANGELOG:
    2026-12-31 Write any chapter labels (instead of the chapter numbers)
    2026-12-30 Use fonts for other scripts (e.g., the PDFs of Hindi and Tamil Bibles were blank) and for symbols that aren't in our main font,
                    allow line breaks inside long joined words, e.g., the_surface_of, and show the book and chapter at the top of each page
    2026-12-30 Run xelatex twice so that the contents are right (but on several books at once), leave out empty contents,
                    and set out right-to-left Bibles from right to left
    2026-12-31 Allow long book names to take several lines (with a shorter name at the top of each page), and hyphenate long Cyrillic words
"""
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import logging
import os
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unicodedata
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint
from BibleOrgSys.Internals.ExportHelpers import getPublishedChapterNumber
from BibleOrgSys.Internals.InlineMarkup import removeMilestonesAndAttributes, advancePrechapterV, isMostlyRightToLeft
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BookCode import BookCode
from bible_organisational_system import withPublishedVerseNumbers
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_PRECHAPTER_MARKERS


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "TeXBible"
PROGRAM_NAME = "TeX Bible exporter"
PROGRAM_VERSION = '0.08'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


logger = logging.getLogger( SHORT_PROGRAM_NAME )


# Our main font (Charis SIL) only has Latin and Cyrillic (and some Greek) letters, so other scripts need their own fonts
#   (Greek and Hebrew are handled separately: see Bible1.cls and Bible2.cls)
# Each entry is the characters, then the fontspec options, then the fonts to try (the first one that's installed is used)
INDIC_PUNCTUATION = '\u0964\u0965' # Dandas are used by lots of scripts
TEX_SCRIPT_FONTS = {
    'Devanagari': ('\u0900-\u097f\ua8e0-\ua8ff', 'Script=Devanagari', ('Noto Serif Devanagari','Noto Sans Devanagari','FreeSerif')),
    'Bengali': (f'\u0980-\u09ff{INDIC_PUNCTUATION}', 'Script=Bengali', ('Noto Serif Bengali','Noto Sans Bengali','FreeSerif')),
    'Gurmukhi': (f'\u0a00-\u0a7f{INDIC_PUNCTUATION}', 'Script=Gurmukhi', ('Noto Serif Gurmukhi','Noto Sans Gurmukhi','FreeSerif')),
    'Gujarati': (f'\u0a80-\u0aff{INDIC_PUNCTUATION}', 'Script=Gujarati', ('Noto Serif Gujarati','Noto Sans Gujarati','FreeSerif')),
    'Oriya': (f'\u0b00-\u0b7f{INDIC_PUNCTUATION}', 'Script=Oriya', ('Noto Serif Oriya','Noto Sans Oriya','FreeSerif')),
    'Tamil': (f'\u0b80-\u0bff{INDIC_PUNCTUATION}', 'Script=Tamil', ('Noto Serif Tamil','Noto Sans Tamil','FreeSerif')),
    'Telugu': (f'\u0c00-\u0c7f{INDIC_PUNCTUATION}', 'Script=Telugu', ('Noto Serif Telugu','Noto Sans Telugu')),
    'Kannada': (f'\u0c80-\u0cff{INDIC_PUNCTUATION}', 'Script=Kannada', ('Noto Serif Kannada','Noto Sans Kannada','FreeSerif')),
    'Malayalam': (f'\u0d00-\u0d7f{INDIC_PUNCTUATION}', 'Script=Malayalam', ('Noto Serif Malayalam','Noto Sans Malayalam','FreeSerif')),
    'Sinhala': ('\u0d80-\u0dff', 'Script=Sinhala', ('Noto Serif Sinhala','Noto Sans Sinhala','FreeSerif')),
    'Thai': ('\u0e00-\u0e7f', 'Script=Thai', ('Noto Serif Thai','Noto Sans Thai','FreeSerif')),
    'Lao': ('\u0e80-\u0eff', 'Script=Lao', ('Noto Serif Lao','Noto Sans Lao')),
    'Tibetan': ('\u0f00-\u0fff', 'Script=Tibetan', ('Noto Serif Tibetan','Noto Sans Tibetan')),
    'Myanmar': ('\u1000-\u109f\ua9e0-\ua9ff\uaa60-\uaa7f', 'Script=Myanmar', ('Noto Serif Myanmar','Noto Sans Myanmar','Padauk')),
    'Khmer': ('\u1780-\u17ff\u19e0-\u19ff', 'Script=Khmer', ('Noto Serif Khmer','Noto Sans Khmer')),
    'Georgian': ('\u10a0-\u10ff\u1c90-\u1cbf\u2d00-\u2d2f', 'Script=Georgian', ('Noto Serif Georgian','Noto Sans Georgian','DejaVu Serif')),
    'Armenian': ('\u0530-\u058f\ufb13-\ufb17', 'Script=Armenian', ('Noto Serif Armenian','Noto Sans Armenian','DejaVu Serif')),
    'Ethiopic': ('\u1200-\u139f\u2d80-\u2ddf\uab00-\uab2f', 'Script=Ethiopic', ('Noto Serif Ethiopic','Noto Sans Ethiopic','Abyssinica SIL','FreeSerif')),
    'Arabic': ('\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufefc', 'Script=Arabic', ('Scheherazade New','Scheherazade','Noto Naskh Arabic','FreeSerif')),
    'Syriac': ('\u0700-\u074f', 'Script=Syriac', ('Noto Sans Syriac','Noto Sans Syriac Estrangela','Estrangelo Edessa')),
    'Hangul': ('\u1100-\u11ff\u3130-\u318f\uac00-\ud7af', 'Script=Hangul', ('Noto Serif CJK KR','Noto Sans CJK KR')),
    'CJK': ('\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef\U00020000-\U0002fa1f', 'Script=CJK', ('Noto Serif CJK SC','Noto Sans CJK SC','Droid Sans Fallback')),
    'Symbol': ('\u2190-\u2bff\U0001f000-\U0001faff', '', ('DejaVu Sans','Noto Sans Symbols2','FreeSerif')), # Only used if the main font doesn't have it
    }
TEX_RIGHT_TO_LEFT_SCRIPTS = ('Arabic','Syriac')
TEX_LTR_START_PLACEHOLDER, TEX_LTR_END_PLACEHOLDER = '\x1c', '\x1d'
TEX_LTR_WORDS_RE = re.compile( '[A-Za-z\u00c0-\u024f][0-9A-Za-z\u00c0-\u024f]*(?:[ ,.;:\'’“”"&–-]+[0-9A-Za-z\u00c0-\u024f]+)+' ) # At least two words, e.g., in a Hebrew footnote
TEX_NOTE_RE = re.compile( r'\\(f|fe|ef|x|ex|fig) .*?\\\1\*' )
TEX_MIRRORED_BRACKETS = { '(':')',')':'(', '[':']',']':'[', '{':'}','}':'{', '<':'>','>':'<', '«':'»','»':'«', '‹':'›','›':'‹' }
TEX_RTL_BRACKET_RE = re.compile( r'[(\[{<«‹](?=[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc])|(?<=[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc])[)\]}>»›]' )

TEX_STYLE_NAMES = ('Bible1','Bible2') # Our class files: one and two columns
MAX_TEX_THREADS = 4 # How many copies of xelatex to run at once
TEX_BOOK_TIMEOUT_SECONDS, TEX_BIBLE_TIMEOUT_SECONDS = 60, 300 # For each run of xelatex
TEX_LINE_BREAK_LOCALES = { 'Thai':'th', 'Lao':'lo', 'Khmer':'km', 'Myanmar':'my', 'CJK':'zh' } # They don't have spaces between words
def _getScriptRegex( scriptName:str, characters:str ) -> str:
    """ Returns the regex (as a named group) for one run of that script. """
    if scriptName == 'Symbol': return f'(?P<Symbol>[{characters}])\ufe0f?' # One at a time, without any emoji variation selector
    run = f'[{characters}][{characters}\u0300-\u036f\u200c\u200d]*'
    if scriptName in TEX_RIGHT_TO_LEFT_SCRIPTS: run += f'(?:[ \u00a0]+{run})*' # Includes spaces so that the word order is right
    return f'(?P<{scriptName}>{run})'
TEX_SCRIPT_RE = re.compile( '|'.join( _getScriptRegex( scriptName, characters ) for scriptName,(characters,_options,_fonts) in TEX_SCRIPT_FONTS.items() ) )

# These scripts have lots of very long words (and TeX usually has no hyphenation patterns for them), so allow lines to break between syllables,
#   i.e., before a consonant that's not part of a conjunct (so not after a virama), with at least three characters on each side
TEX_SYLLABLE_BREAK_RES = {
    'Tamil': re.compile( '(?<=[\u0b80-\u0bff]{3})(?<!\u0b95\u0bcd(?=\u0bb7))(?<!\u0bb8\u0bcd(?=\u0bb0))(?=[\u0b95-\u0bb9](?!\u0bcd)[\u0b80-\u0bff]{2})' ), # (Tamil has very few conjuncts)
    'Telugu': re.compile( '(?<=[\u0c00-\u0c7f]{3})(?<!\u0c4d)(?=[\u0c15-\u0c39][\u0c00-\u0c7f]{2})' ),
    'Kannada': re.compile( '(?<=[\u0c80-\u0cff]{3})(?<!\u0ccd)(?=[\u0c95-\u0cb9][\u0c80-\u0cff]{2})' ),
    'Malayalam': re.compile( '(?<=[\u0d00-\u0d7f]{3})(?<!\u0d4d)(?=[\u0d15-\u0d39][\u0d00-\u0d7f]{2})' ),
    }

# Similarly for long Cyrillic words, except that these get a hyphen before a consonant and vowel, i.e., after a vowel or between two consonants (which suits the Slavic languages)
TEX_LONG_CYRILLIC_WORD_RE = re.compile( '[\u0400-\u0481\u048a-\u052f\u0300-\u036f]{10,}' )
TEX_CYRILLIC_VOWELS, TEX_CYRILLIC_CONSONANTS = '[аеёиоуыэюяєіїѣѵ]', '[бвгґджзклмнпрстфхцчшщ]'
TEX_CYRILLIC_BREAK_RE = re.compile( '(?<=[\u0400-\u052f\u0300-\u036f]{3})'
                        + ''.join( ('(?:(?<=',TEX_CYRILLIC_VOWELS,')|(?<=',TEX_CYRILLIC_VOWELS,'[\u0300-\u036f])|(?<=',TEX_CYRILLIC_VOWELS,TEX_CYRILLIC_CONSONANTS,'))') )
                        + f'(?={TEX_CYRILLIC_CONSONANTS}{TEX_CYRILLIC_VOWELS}[\u0400-\u052f])', re.IGNORECASE )

# Allow lines to break after these characters inside joined words, e.g., the_surface_of, and=the=earth, earth/land, or by÷faith (but not the // optional line break)
TEX_WORD_BREAK_RE = re.compile( r'(?<!\s)(?:[_=÷]|(?<!/)/(?!/))(?!\s)' )
TEX_WORD_BREAK_PLACEHOLDER = '\x1e'

MAX_TEX_HEADER_NAME_LENGTH = 45 # The book name has to fit at the top of each page (along with the chapter number)

def getTeXHeaderName( bookNames:list[str] ) -> str:
    """
    Choose the book name to go at the top of each page:
        the first one that will fit on the line or else the shortest one, shortened if necessary.
    """
    plainNames = [plainName for bookName in bookNames if (plainName := re.sub( r'\\\+?[a-z][a-z0-9-]*(?:\*|[ \n]|$)', '', bookName ).strip())]
    for plainName in plainNames:
        if len(plainName) <= MAX_TEX_HEADER_NAME_LENGTH: return plainName
    if not plainNames: return ''
    shortenedName = min( plainNames, key=len )[:MAX_TEX_HEADER_NAME_LENGTH]
    if ' ' in shortenedName: shortenedName = shortenedName.rsplit( ' ', 1 )[0]
    return f'{shortenedName}…'
# end of getTeXHeaderName


def createTeXFiles( BibleObject, outputFolderpath:Path, defaultControlFolderpath:Path ) -> bool:
    """
    Write the pseudo USFM out into a TeX (typeset) format.
        The format varies, depending on whether or not there are paragraph markers in the text.

    Called by BibleWriter.toTeX (which does the set-up).
    """
    ignoredMarkers, unhandledMarkers = set(), set()

    # First determine our format
    #verseByVerse = True

    # Copy auxiliary XeTeX files to our output folder
    for filename in ( "lettrine.sty", ):
        filepath = os.path.join( defaultControlFolderpath, filename )
        try: shutil.copy( filepath, outputFolderpath )
        except FileNotFoundError: logger.warning( f"Unable to find TeX control file: {filepath}" )
    ipMarkerTranslate = { 'ip':'IP','ipi':'IPI', 'im':'IM','imi':'IMI', 'ipq':'IPQ','imq':'IMQ','ipr':'IPR', 'ipc':'IPC',
                        'iq1':'IQ','iq2':'IQQ','iq3':'IQQQ',
                        'iot':'IOT', 'io1':'IO', 'io2':'IOO', 'io3':'IOOO', 'io4':'IOOOO',
                        'iex':'IEX', }
    ipListMarkerTranslate = { 'ili1':'ILI','ili2':'ILII' }
    listMarkerTranslate = { 'li1':'LI','li2':'LII','li3':'LIII','li4':'LIIII', 'lh':'LH', 'lf':'LF', 'lim1':'LIM','lim2':'LIMM','lim3':'LIMM','lim4':'LIMM', }
    pMarkerTranslate = { 'p':'P','pc':'PC','pr':'PR', 'm':'M','mi1':'MI','mi2':'MI','mi3':'MI', 'po':'PO', 'nb':'NB',
                        'pm':'PM','pmo':'PMO','pmc':'PMC','pmr':'PMR',
                        'pi1':'PI','pi2':'PII','pi3':'PIII', 'ph1':'PH','ph2':'PHH','ph3':'PHHH',
                        'q1':'Q','q2':'QQ','q3':'QQQ','q4':'QQQQ', 'qr':'QR','qc':'QC','qd':'QD', 'qm1':'QM','qm2':'QMM','qm3':'QMMM',
                        'lit':'LIT', 'cls':'CLS', }
    cMarkerTranslate = { 'bk':'BK', 'add':'ADD', 'nd':'ND', 'wj':'WJ', 'sig':'SIG',
                        'bdit':'BDIT', 'it':'IT', 'bd':'BD', 'em':'EM', 'sc':'SC', 'no':'NO',
                        'sup':'SUP', 'ord':'SUP', 'qs':'QS', 'qac':'QAC', 'qt':'QT', 'iqt':'QT', 'tl':'TL', 'wl':'TL', 'pl':'BD',
                        'ior':'IOR', 'k':'KW', 'va':'VA', 'ca':'CA', }
    # These character markers are only semantic, so their text is just shown plainly
    cMarkersShownPlainly = ( 'w','wg','wh','wa', 'pn','png','addpn', 'ndx', 'rb', 'pro', 'dc', 'sls', 'rq', 'jmp', 'ta', 'fm',
                            'lik','liv','litl', 'xt','xta','ft','fl','fw','fp','fdc','xdc','xot','xnt','xop', )
    noteSpanTranslate = { 'fr':'BibleFootnoteAnchor', 'xo':'BibleCrossReferenceAnchor', # Within notes, these are closed by the next note marker
                        'fq':'BibleCharacterStyleIT', 'fqa':'BibleCharacterStyleIT', 'xq':'BibleCharacterStyleIT',
                        'fk':'BibleCharacterStyleKW', 'xk':'BibleCharacterStyleKW', 'fv':'BibleCharacterStyleSUP', }
    noteInternalMarkers = set( noteSpanTranslate ) | { marker for marker in cMarkersShownPlainly if marker[0] in 'fx' }
    imtMarkerTranslate = { 'imte1':'BibleIntroMainEndTitle', 'imt1':'BibleIntroTitle', 'imt2':'BibleIntroTitleTwo', 'imt3':'BibleIntroTitleThree', 'imt4':'BibleIntroTitleFour',
                           'imte2':'BibleIntroEndTitleTwo', }
    mtMarkerTranslate = { 'mt1':'BibleMainTitle', 'mt2':'BibleTitleTwo', 'mt3':'BibleTitleThree', 'mt4':'BibleTitleFour', }
    mteMarkerTranslate = { 'mte1':'BibleMainEndTitle', 'mte2':'BibleEndTitleTwo', }
    sMarkerTranslate = { 'ms1':'BibleMainSectionHeading', 'ms2':'BibleMainSectionHeadingTwo', 'ms3':'BibleMainSectionHeadingThree',
                         's1':'BibleSectionHeading', 's2':'BibleSectionHeadingTwo', 's3':'BibleSectionHeadingThree', 's4':'BibleSectionHeadingFour',
                         'is1':'BibleIntroSectionHeading', 'is2':'BibleIntroSectionHeadingTwo', }
    otherHeadingTranslate = { 'r':'BibleSectionCrossReference', 'sr':'BibleSectionReference', 'mr':'BibleSectionReference',
                              'd':'BibleDescriptiveTitle', 'qa':'BibleAcrosticHeading', 'sp':'BibleSpeaker', 'cd':'BibleChapterDescription',
                              'sd1':'BibleSemanticDivision', 'sd2':'BibleSemanticDivision', 'sd3':'BibleSemanticDivision', 'sd4':'BibleSemanticDivision', }
    TEX_ESCAPES = { '\\':'\\textbackslash{}', '{':'\\{', '}':'\\}', '$':'\\$', '&':'\\&', '#':'\\#', '%':'\\%',
                    '^':'\\textasciicircum{}', '_':'\\_',
                    TEX_WORD_BREAK_PLACEHOLDER:'\\BibleWordBreak{}', TEX_LTR_START_PLACEHOLDER:'\\BibleLTRText{', TEX_LTR_END_PLACEHOLDER:'}', } # Note: ~ is a non-breaking space in both USFM and TeX
    USFM_MARKER_RE = re.compile( r'\\(\+?)([a-z][a-z0-9-]*)(\*|[ \n]|$)' )
    ATTRIBUTES_RE = re.compile( r'\|[^\\|]*(?=\\\+?[a-z][a-z0-9-]*\*)' ) # e.g., the |strong="H1234" in \w word|strong="H1234"\w*
    TABLE_CELL_RE = re.compile( r'\\t[hc][rc]?\d+(?:-\d+)? ?' )

    # Find which fonts we need
    usedCharacters = set()
    for bookObject in BibleObject.books.values():
        for bookName in bookObject.getAssumedBookNames(): usedCharacters.update( bookName )
        for entry in bookObject._processedLines: usedCharacters.update( entry.getFullText() or '' )
    usedScripts = { match.lastgroup for match in map( TEX_SCRIPT_RE.match, usedCharacters ) if match }
    scriptFontLines = []
    for scriptName,(_characters,fontOptions,fontNames) in TEX_SCRIPT_FONTS.items():
        if scriptName in usedScripts:
            scriptFontLines.append( '\\BibleFontFoundfalse' )
            scriptFontLines.extend( f'\\BibleTryScriptFont{{{scriptName}}}{{{fontOptions}}}{{{fontName}}}' for fontName in fontNames )
            if scriptName in TEX_LINE_BREAK_LOCALES: scriptFontLines.append( f'\\BibleLineBreakLocale{{{TEX_LINE_BREAK_LOCALES[scriptName]}}}' )


    isRightToLeft = isMostlyRightToLeft( entry for bookObject in BibleObject.books.values() for entry in bookObject._processedLines )

    def writeTeXHeader( writer ) -> None:
        """
        Write the XeTeX header data — the file can be processed with xelatex
            I had to run "sudo apt-get install fonts-linuxlibertine" first.
        """
        for line in (
            "\\documentclass[a4paper]{Bible} % use our own Bible document class found in Bible.cls",
            *scriptFontLines,
            *(['\\BibleRightToLeft'] if isRightToLeft else []),
            "",
            #"\\usepackage{xltxtra} % Extra customizations for XeLaTeX;",
            #"% xltxtra automatically loads fontspec and xunicode, both of which you need",
            #"",
            #"\\setmainfont[Ligatures=TeX]{Charis SIL}",
            #"\\setromanfont[Mapping=tex-text]{Linux Libertine O}",
            #"\\setsansfont[Mapping=tex-text]{Myriad Pro}",
            #"\\setmonofont[Mapping=tex-text]{Courier New}",
            #"",
            #"\\usepackage{geometry}",
            #"\\geometry{a4paper}",
            #"",
            "\\begin{document}",
            #"\\maketitle",
            #"",
            #"\\section{Ligatures}",
            #"\\fontspec[Ligatures={Common, Historical}]{Linux Libertine O Italic}",
            #"Questo è strano assai!",
            #"",
            #"\\section{Numerals}",
            #"\\fontspec[Numbers={OldStyle}]{Linux Libertine O}Old style: 1234567\\",
            #"\\fontspec[Numbers={Lining}]{Linux Libertine O}Lining: 1234567",
            #"",
            ):
            writer.write( f"{line}\n" )
    # end of createTeXFiles.writeTeXHeader


    # Our main font doesn't have all the Greek characters or any Hebrew ones, so those have their own fonts (see Bible1.cls and Bible2.cls)
    MAIN_FONT_GREEK_CHARACTERS_RE = re.compile( '[\u0387\u0393\u0394\u0398\u039e\u03a0\u03a8\u03a9\u03b1-\u03b4\u03b8\u03bb\u03bc\u03c0\u03c1\u03c3\u03c6\u03c7\u03c9\u03d1\u03f4]+' )
    GREEK_OR_HEBREW_RE = re.compile( r'(?P<Greek>[\u0370-\u03ff\u1f00-\u1fff][\u0300-\u036f\u0370-\u03ff\u1f00-\u1fff\u2019]*)'
                                     r'|(?P<Hebrew>[\u0590-\u05ff\ufb1d-\ufb4f][\u0590-\u05ff\ufb1d-\ufb4f\u034f\u200c\u200d]*'
                                                r'(?:[ \u00a0\u2009]+[\u0590-\u05ff\ufb1d-\ufb4f\u034f\u200c\u200d]+)*)' ) # Hebrew includes spaces so that the word order is right
    def markScript( match:re.Match ) -> str:
        if match.group( 'Hebrew' ): return f'\\BibleHebrewText{{{match.group()}}}'
        return match.group() if MAIN_FONT_GREEK_CHARACTERS_RE.fullmatch( match.group() ) else f'\\BibleGreekText{{{match.group()}}}'

    def markOtherScript( match:re.Match ) -> str:
        """ Mark the text (or symbol) that needs a different font """
        if match.lastgroup == 'Symbol': return f'\\BibleSymbolText{{{match.group( "Symbol" )}}}'
        text = match.group()
        if match.lastgroup in TEX_SYLLABLE_BREAK_RES: text = TEX_SYLLABLE_BREAK_RES[match.lastgroup].sub( r'\\BibleSyllableBreak{}', text )
        return f"\\{'BibleRTLScriptText' if match.lastgroup in TEX_RIGHT_TO_LEFT_SCRIPTS else 'BibleScriptText'}{{{match.lastgroup}}}{{{text}}}"

    def isLeftToRightText( USFMText:str ) -> bool:
        """ Is this mostly in a left-to-right language (when the Bible isn't), e.g., an English footnote in a Hebrew Bible? """
        if not isRightToLeft: return False
        directions = [unicodedata.bidirectional( char ) for char in USFM_MARKER_RE.sub( ' ', USFMText )]
        return directions.count( 'L' ) > directions.count( 'R' ) + directions.count( 'AL' )

    def escapeTeX( plainText:str, isLTR:bool=False ) -> str:
        """ Escape TeX special characters (and convert USFM optional line breaks), and mark any Greek and Hebrew (and other scripts) """
        plainText = TEX_WORD_BREAK_RE.sub( rf'\g<0>{TEX_WORD_BREAK_PLACEHOLDER}', plainText )
        if isRightToLeft and not isLTR:
            plainText = TEX_LTR_WORDS_RE.sub( rf'{TEX_LTR_START_PLACEHOLDER}\g<0>{TEX_LTR_END_PLACEHOLDER}', plainText ) # Keep the words in order
            plainText = TEX_RTL_BRACKET_RE.sub( lambda match: TEX_MIRRORED_BRACKETS[match.group()], plainText ) # XeTeX doesn't do this
        escapedText = ''.join( TEX_ESCAPES.get( char, char ) for char in plainText ).replace( '//', '\\allowbreak{}' )
        escapedText = GREEK_OR_HEBREW_RE.sub( markScript, escapedText )
        escapedText = TEX_LONG_CYRILLIC_WORD_RE.sub( lambda match: TEX_CYRILLIC_BREAK_RE.sub( r'\\BibleHyphenBreak{}', match.group() ), escapedText )
        return TEX_SCRIPT_RE.sub( markOtherScript, escapedText ) if usedScripts else escapedText

    def texText( givenText:str ) -> str:
        """
        Given some (USFM) text containing possible character formatting, notes, and figures,
            convert it to TeX, escaping any TeX special characters
            and making sure that all braces are matched.
        """
        text = ATTRIBUTES_RE.sub( '', givenText )
        output, stack = [], [] # Each stack entry is (USFMMarker, TeXClosingText, isNote)
        isMainLTR, isNoteLTR = isLeftToRightText( TEX_NOTE_RE.sub( '', text ) ), False
        if isMainLTR: output.append( '\\BibleLTRText{' )
        pos = 0
        def closeEntries( toIndex:int ) -> None:
            """ Close any open stack entries back to the given index """
            while len(stack) > toIndex: output.append( stack.pop()[1] )
        def innermostNoteIndex() -> int|None:
            """ Return the stack index of the innermost open note (if any) """
            return next( (ix for ix in range(len(stack)-1, -1, -1) if stack[ix][2]), None )
        while True:
            match = USFM_MARKER_RE.search( text, pos )
            output.append( escapeTeX( text[pos:match.start() if match else len(text)], isMainLTR if innermostNoteIndex() is None else isNoteLTR ) )
            if not match: break
            pos = match.end()
            marker, ending = match.group(2), match.group(3)
            noteIndex = innermostNoteIndex()
            if ending == '*': # A closing marker
                if noteIndex is not None and marker in noteInternalMarkers:
                    closeEntries( noteIndex+1 )
                else:
                    for ix in range( len(stack)-1, -1, -1 ):
                        if stack[ix][0] == marker: closeEntries( ix ); break
                    # else it's an unmatched closing marker which we just drop
            elif marker == 'fig': # Show the caption as a footnote
                ixEnd = text.find( '\\fig*', pos )
                if ixEnd == -1: ixEnd = len(text)
                figureFields = text[pos:ixEnd].split( '|' ) # Our ATTRIBUTES_RE above has already removed USFM3 attributes
                caption = figureFields[5] if len(figureFields) >= 6 else figureFields[0] # USFM2 or USFM3
                if caption.strip(): output.append( f'\\BibleFigure{{{texText(caption.strip())}}}' )
                pos = ixEnd + 5
            elif marker in ('vp','cat'): # Not displayed here (withPublishedVerseNumbers handles the published verse numbers)
                ixEnd = text.find( f'\\{marker}*', pos )
                pos = len(text) if ixEnd == -1 else ixEnd + len(marker) + 2
                while text[pos:pos+1] == ' ': pos += 1 # Don't leave a leading space
            elif marker in ('f','fe','ef','x','ex'):
                callerMatch = re.match( r'\s*\S+ ?', text[pos:] ) # Skip the note caller, e.g., +
                if callerMatch: pos += callerMatch.end()
                output.append( '\\BibleCrossReference{' if marker[-1]=='x' else '\\BibleFootnote{' )
                ixEnd = text.find( f'\\{marker}*', pos )
                isNoteLTR = isLeftToRightText( text[pos:ixEnd if ixEnd != -1 else len(text)] )
                if isNoteLTR: output.append( '\\BibleLTRText{' )
                stack.append( (marker, '}}' if isNoteLTR else '}', True) )
            elif noteIndex is not None and marker in noteInternalMarkers:
                closeEntries( noteIndex+1 ) # Each note marker ends the previous one
                if marker in noteSpanTranslate:
                    output.append( f'\\{noteSpanTranslate[marker]}{{' )
                    stack.append( (marker, '}', False) )
            elif marker in cMarkerTranslate:
                output.append( f'\\BibleCharacterStyle{cMarkerTranslate[marker]}{{' )
                stack.append( (marker, '}', False) )
            else: # Just display the contents
                if marker not in cMarkersShownPlainly: unhandledMarkers.add( marker )
                stack.append( (marker, '', False) )
        closeEntries( 0 ) # Close anything that's still open
        if isMainLTR: output.append( '}' )
        return ''.join( output )
    # end of toTeX:texText


    def makePDF( BBB:BookCode, texFilepath:Path, styleName:str, numRuns:int, timeoutSeconds:int ) -> None:
        """
        Call xelatex to make a Bible PDF file from the .tex file. (Several of these can run at once, each in its own temporary folder.)

        It has to run twice if there's a table of contents, because the first run is what finds the page numbers.
        """
        with TemporaryDirectory( prefix='BOS_TeX_' ) as temporaryFolder:
            workFolderpath = Path( temporaryFolder )
            shutil.copy( texFilepath, workFolderpath )
            for sourceName,name in ((f'{styleName}.cls','Bible.cls'), ('lettrine.sty','lettrine.sty')):
                try: shutil.copy( Path( defaultControlFolderpath ).joinpath( sourceName ), workFolderpath.joinpath( name ) )
                except FileNotFoundError: pass # We've already given a warning
            problem = ''
            for runNumber in range( 1, numRuns+1 ):
                parameters = ['xelatex', '-interaction=batchmode'] + (['-no-pdf'] if runNumber < numRuns else []) + [texFilepath.name]
                try: subprocess.run( parameters, cwd=workFolderpath, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeoutSeconds )
                except subprocess.TimeoutExpired: problem = f" (xelatex timed out after {timeoutSeconds}s)"; break
            for extension in ('log','pdf'):
                try: shutil.copy( workFolderpath.joinpath( f'{texFilepath.stem}.{extension}' ), texFilepath.with_name( f'{texFilepath.stem}.{styleName}.{extension}' ) )
                except FileNotFoundError:
                    if extension == 'pdf': problem = problem or ' (see the log file)'
            if problem: logger.error( f"toTeX: Couldn't make the {styleName} PDF for {BBB}{problem}" )
    # end of createTeXFiles.makePDF


    # Copy the class files for different styles of Bible layouts into our output folder (in case the user wants to run xelatex)
    for styleName in TEX_STYLE_NAMES:
        filepath = os.path.join( defaultControlFolderpath, styleName+'.cls' )
        try:
            shutil.copy( filepath, outputFolderpath ) # Copy it under its own name
            shutil.copy( filepath, os.path.join( outputFolderpath, 'Bible.cls' ) ) # Copy it also under the generic name
        except FileNotFoundError: logger.warning( f"Unable to find TeX control file: {filepath}" )

    PDFExecutor = ThreadPoolExecutor( max_workers=max( 1, min( MAX_TEX_THREADS, BibleOrgSysGlobals.maxProcesses ) ) ) if shutil.which( 'xelatex' ) else None
    if not PDFExecutor: logger.warning( "toTeX: Can't make any PDF files because xelatex isn't installed" )
    PDFFutures:list[Future] = []
    def makePDFs( BBB:BookCode, texFilepath:str, numRuns:int, timeoutSeconds:int ) -> None:
        """ Start making the PDF file(s) in the background """
        if PDFExecutor:
            PDFFutures.extend( PDFExecutor.submit( makePDF, BBB, Path( texFilepath ).resolve(), styleName, numRuns, timeoutSeconds ) for styleName in TEX_STYLE_NAMES )


    # Write the plain text XeTeX file
    allFilename = "All-BOS-BibleWriter.tex"
    allFilepath = os.path.join( outputFolderpath, BibleOrgSysGlobals.makeSafeFilename( allFilename ) )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, '  toTeX: ' + f"Writing {allFilepath!r}…" )
    with open( allFilepath, 'wt', encoding='utf-8' ) as allFile:
        writeTeXHeader( allFile )
        for j, (BBB,bookObject) in enumerate( BibleObject.books.items() ):
            filename = f"{j:02}-{BBB}_BOS-BibleWriter.tex"
            filepath = os.path.join( outputFolderpath, BibleOrgSysGlobals.makeSafeFilename( filename ) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, '  toTeX: ' + f"Writing {filepath!r}…" )
            with open( filepath, 'wt', encoding='utf-8' ) as bookFile:
                def writeBoth( texString:str ) -> None:
                    """ Write to both the book file and the whole Bible file """
                    allFile.write( texString )
                    bookFile.write( texString )
                def endTitlePage() -> None:
                    """ End the title page (if we're in one) """
                    nonlocal inTitlePage
                    if inTitlePage:
                        writeBoth( "\\BibleTitlePageEnd\n" )
                        inTitlePage = False

                writeTeXHeader( bookFile )
                bookNames = bookObject.getAssumedBookNames()
                headerName = getTeXHeaderName( bookNames ) # Long names don't fit at the top of the page
                if isRightToLeft: writeBoth( f"\\renewcommand{{\\BibleHeaderDirection}}{{{'L' if isLeftToRightText( headerName ) else 'R'}}}\n" )
                writeBoth( f"\n\\BibleBook[{{{texText( headerName )}}}]{{{texText( bookNames[0] )}}}\n" )
                entries = withPublishedVerseNumbers( bookObject._processedLines )
                haveContents = any( entry.getMarker() in sMarkerTranslate or entry.getMarker()=='periph' for entry in entries )
                if haveContents: bookFile.write( "\n\\BibleBookTableOfContents\n" )
                inTitlePage = haveIntro = inText = False
                pendingChapterNumber = None # Written at the start of the first verse text (not before any Psalm title, etc.)
                C, V = '-1', '-1' # So first/id line starts at -1:0
                gotVP = None
                chapterIndex, haveChapterLabel = 0, False
                for entryIndex,entry in enumerate( entries ):
                    marker, text = entry.getMarker(), entry.getFullText()
                    text, _ = removeMilestonesAndAttributes( text )
                    if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker == 'v=':
                        continue # Just ignore added markers — not needed here
                    if marker in USFM_PRECHAPTER_MARKERS:
                        if BibleObject.doExtraChecking:
                            assert C=='-1' or marker=='rem' or marker.startswith('mte')
                        V = advancePrechapterV( V )

                    if marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('ie','cl¤','pb') or marker[0]=='z': # Just ignore these lines
                        ignoredMarkers.add( marker )
                    elif marker in mtMarkerTranslate:
                        if not inTitlePage and not haveIntro and not inText:
                            writeBoth( "\n\\BibleTitlePage\n" )
                            inTitlePage = True
                        writeBoth( f"\\{mtMarkerTranslate[marker]}{{{texText(text)}}}\n" )
                    elif marker in imtMarkerTranslate or marker in ipMarkerTranslate or marker in ipListMarkerTranslate:
                        endTitlePage()
                        if not haveIntro:
                            writeBoth( "\n\\BibleIntro\n" )
                            haveIntro = True
                        if marker in imtMarkerTranslate:
                            writeBoth( f"\\{imtMarkerTranslate[marker]}{{{texText(text)}}}\n" )
                        else:
                            writeBoth( f"\\BibleParagraphStyle{ipMarkerTranslate[marker] if marker in ipMarkerTranslate else ipListMarkerTranslate[marker]}\n" )
                            if text: writeBoth( f"{texText(text)}\n" )

                    elif marker=='c':
                        C, V = text, '0'
                        chapterIndex, haveChapterLabel = entryIndex, False
                        endTitlePage()
                        if not inText: # Assume the first chapter is the start of the actual Bible text
                            writeBoth( "\n\\BibleText\n" )
                            inText = True
                    elif marker=='cl': # The label for this chapter (which goes before any headings)
                        if text:
                            chapterNumber = getPublishedChapterNumber( entries, chapterIndex ) or C
                            writeBoth( f"\n\\BibleChapterLabel{{{texText(chapterNumber)}}}{{{texText(text)}}}\n" )
                            haveChapterLabel = True
                    elif marker=='c#':
                        if not haveChapterLabel: pendingChapterNumber = f"\\chapterNumber{{{texText(text)}}}"
                    elif marker=='vp#': gotVP = text # The verse number to show for the next verse
                    elif marker=='v':
                        V = text
                        if pendingChapterNumber: # Don't write a verse number with the chapter number
                            writeBoth( pendingChapterNumber ) # no NL
                            pendingChapterNumber = None
                            if gotVP: writeBoth( f"\\verseNumber{{{texText(gotVP)}}}" ) # (Except for a published verse number)
                        elif gotVP or V != '1': # Don't write verse 1 number
                            writeBoth( f"\\verseNumber{{{texText(gotVP or text)}}}" ) # no NL
                        gotVP = None

                    elif marker == 'periph': # The title of a peripheral division, e.g., Preface
                        endTitlePage()
                        nextMarker = next( (laterEntry.getMarker() for laterEntry in entries[entryIndex+1:] if '¬' not in laterEntry.getMarker() and laterEntry.getMarker() not in BOS_CUSTOM_NESTING_MARKERS), None )
                        if nextMarker in mtMarkerTranslate and not haveIntro and not inText: # Keep it on the same page as the main title
                            writeBoth( "\n\\BibleTitlePage\n" )
                            inTitlePage = True
                        if text: # which can still include attributes, e.g., |id="preface"
                            writeBoth( f"\n\\BibleMainSectionHeading{{{texText(entry.getCleanText())}}}\n" )
                            bookFile.write( f"\\addcontentsline{{toc}}{{section}}{{{texText(entry.getCleanText())}}}\n" )
                    elif marker in sMarkerTranslate:
                        endTitlePage()
                        writeBoth( f"\n\\{sMarkerTranslate[marker]}{{{texText(text)}}}\n" )
                        bookFile.write( f"\\addcontentsline{{toc}}{{section}}{{{texText(entry.getCleanText())}}}\n" )
                    elif marker in otherHeadingTranslate:
                        writeBoth( f"\\{otherHeadingTranslate[marker]}{{{texText(text)}}}\n" )
                    elif marker in mteMarkerTranslate:
                        writeBoth( f"\\{mteMarkerTranslate[marker]}{{{texText(text)}}}\n" )
                    elif marker in pMarkerTranslate or marker in listMarkerTranslate:
                        endTitlePage()
                        writeBoth( f"\\BibleParagraphStyle{pMarkerTranslate[marker] if marker in pMarkerTranslate else listMarkerTranslate[marker]}\n" )
                        if text: writeBoth( f"{texText(text)}\n" )
                    elif marker in ('b','ib'):
                        writeBoth( "\\BibleBlankLine\n" )
                    elif marker == 'tr': # Put each table row in a paragraph with the cells separated
                        writeBoth( "\\BibleParagraphStyleTR\n" )
                        writeBoth( ' \\BibleTableCellSeparator '.join( texText(cell.strip()) for cell in TABLE_CELL_RE.split( text ) if cell.strip() ) + '\n' )
                    elif marker in ('v~','p~','c~'):
                        if pendingChapterNumber and marker == 'v~':
                            writeBoth( pendingChapterNumber ) # no NL
                            pendingChapterNumber = None
                        writeBoth( f"{texText(text)}\n" )
                    else:
                        if text:
                            logger.error( f"toTeX: {BibleObject.abbreviation} lost text in {marker} field in {BBB} {C}:{V} {text!r}" )
                        unhandledMarkers.add( marker )
                if inTitlePage: writeBoth( "\\BibleTitlePageEnd\n" )
                if inText: writeBoth( "\\BibleTextEnd\n" )
                writeBoth( "\\BibleBookEnd\n" )
                bookFile.write( "\\end{document}\n" )
            makePDFs( BBB, filepath, 2 if haveContents else 1, TEX_BOOK_TIMEOUT_SECONDS )
        allFile.write( "\\end{document}\n" )
    makePDFs( 'All', allFilepath, 1, TEX_BIBLE_TIMEOUT_SECONDS )
    if PDFExecutor:
        for future in PDFFutures: future.result() # Waits for it, and raises any exception
        PDFExecutor.shutdown()

    if ignoredMarkers:
        logger.info( f"toTeX: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored toTeX markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logger.warning( f"toTeX: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toTeX markers were {unhandledMarkers}" )

    # Now create a zipped collection
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping PDF files…" )
    zf = zipfile.ZipFile( os.path.join( outputFolderpath, 'AllBible1PDFFiles.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
    for filename in os.listdir( outputFolderpath ):
        if filename.endswith( '.Bible1.pdf' ):
            filepath = os.path.join( outputFolderpath, filename )
            zf.write( filepath, filename ) # Save in the archive without the path
    zf.close()
    zf = zipfile.ZipFile( os.path.join( outputFolderpath, 'AllBible2PDFFiles.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
    for filename in os.listdir( outputFolderpath ):
        if filename.endswith( '.Bible2.pdf' ):
            filepath = os.path.join( outputFolderpath, filename )
            zf.write( filepath, filename ) # Save in the archive without the path
    zf.close()

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  BibleWriter.toTeX finished successfully at {datetime.now().strftime('%H:%M')}" )
    return True
# end of TeXBible.createTeXFiles
