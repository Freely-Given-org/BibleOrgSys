#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# HTML5Bible.py
#
# Module exporting a Bible as HTML5 pages
#
# Copyright (C) 2010-2027 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for exporting a Bible as a set of HTML5 pages,
    including the functions (also used by BibleDoorBible.py) for formatting verse text as HTML.

    createHTML5Files( BibleObject, outputFolderpath:Path, controlDict:dict, defaultControlFolderpath:Path, validationSchema:str|None=None, humanReadable:bool=True )

The code was moved here from BibleWriter.py in December 2026.

CHANGELOG:
    2026-12-31 Write any chapter descriptions, and ignore direction marks in the origins of notes
    2026-12-31 Write any chapter labels (instead of the chapter numbers), and handle extra footnote paragraphs
    2026-12-31 Escape any angle brackets in the text, e.g., <dust/dirt>, so that browsers display the words
"""
from datetime import datetime
import html
from pathlib import Path
import logging
import os
import re
import shutil
import traceback
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint, dPrint
from BibleOrgSys.BibleWriter import PROGRAM_NAME as BW_PROGRAM_NAME, PROGRAM_VERSION as BW_PROGRAM_VERSION
from BibleOrgSys.InputOutput.MLWriter import MLWriter
from BibleOrgSys.Internals.ExportFigures import Figure, FigureFinder, getAllFigureTexts
from BibleOrgSys.Internals.InlineMarkup import getFigureFields, USFM_OPTIONAL_LINE_BREAK_RE, USFM_TABLE_CELL_RE, removeMilestonesAndAttributes, advancePrechapterV
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS, InternalBibleExtraList
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BibleReferences import BibleReferenceList, quietReferenceMessages
from BibleOrgSys.Reference.BookCode import BookCode
from bible_organisational_system import withPublishedVerseNumbers
import usfm_markers_py
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_PRECHAPTER_MARKERS


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "HTML5Bible"
PROGRAM_NAME = "HTML5 Bible exporter"
PROGRAM_VERSION = '0.09'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


logger = logging.getLogger( SHORT_PROGRAM_NAME )


# HTML classes for the character markers that formatHTMLVerseText doesn't handle individually
#   (keep these in step with format_html_verse_text in Rust/bos-internals/src/export.rs and with ControlFiles/BibleBook.css)
HTML_OTHER_CHARACTER_CLASSES = ( ('em','emphasis'), ('no','normal'), ('sup','superscript'), ('ord','ordinal'),
                ('pn','properName'), ('png','geographicName'), ('addpn','addedProperName'),
                ('dc','deuterocanonical'), ('sls','secondaryLanguageSource'), ('qt','quotedText'), ('qac','acrosticCharacter'),
                ('wg','greekWord'), ('wh','hebrewWord'), ('wa','aramaicWord'), ('pro','pronunciation'),
                ('lik','listKey'), ('liv','listValue'), ('liv1','listValue'), ('liv2','listValue'), ('liv3','listValue'), ('litl','listTotal'),
                ('jmp','link'), ('xt','crossReferenceTarget'), ('ndx','indexEntry') )
HTML_VP_RE = re.compile( r'\\vp [^\\]*\\vp\*' )
HTML_CHARACTER_MARKER_RE = re.compile( r'\\\+?([a-z][a-z0-9]*)(?:\*| )' )
HTML_TABLE_CELL_RE = re.compile( r'\\t[hc][rc]?\d+(?:-\d+)? ?' ) # e.g., \\th1, \\tcr2, \\tc1-2
HTML_TABLE_CELL_PLACEHOLDER_RE = re.compile( r'\x1et([hc])([rc]?)\d+(?:-\d+)? ?' )
SECTION_REF_BOOK_TEXT_RE = re.compile( r'^((?:\d\s*)?\D+?)\s*\d' ) # The book name part of a section reference, e.g., '2 Kgs' from '2 Kgs 8:25-29'

# The following are used by both toHTML5 and toBibleDoor
ipHTMLClassDict = {'ip':'introductionParagraph', 'ipi':'introductionParagraphIndented',
                    'ipq':'introductionQuoteParagraph', 'ipr':'introductionRightAlignedParagraph', 'ipc':'introductionCenteredParagraph',
                    'im':'introductionFlushLeftParagraph', 'imi':'introductionIndentedFlushLeftParagraph',
                    'imq':'introductionFlushLeftQuoteParagraph',
                    'iq1':'introductionPoetryParagraph1','iq2':'introductionPoetryParagraph2','iq3':'introductionPoetryParagraph3',
                    'iex':'introductionExplanation', }
pqHTMLClassDict = {'p':'proseParagraph', 'm':'flushLeftParagraph',
                    'pmo':'embeddedOpeningParagraph', 'pm':'embeddedParagraph', 'pmc':'embeddedClosingParagraph',
                    'pmr':'embeddedRefrainParagraph',
                    'pi1':'indentedProseParagraph1','pi2':'indentedProseParagraph2','pi3':'indentedProseParagraph3',
                    'mi1':'indentedFlushLeftParagraph','mi2':'indentedFlushLeftParagraph2','mi3':'indentedFlushLeftParagraph3', 'cls':'closureParagraph',
                    'pc':'centeredProseParagraph', 'pr':'rightAlignedProseParagraph',
                    'ph1':'hangingProseParagraph1','ph2':'hangingProseParagraph2','ph3':'hangingProseParagraph3',
                    'po':'openingParagraph', 'lit':'liturgicalParagraph',

                    'q1':'poetryParagraph1','q2':'poetryParagraph2','q3':'poetryParagraph3','q4':'poetryParagraph4',
                    'qr':'rightAlignedPoetryParagraph', 'qc':'centeredPoetryParagraph', 'qd':'poetryNoteParagraph',
                    'qm1':'embeddedPoetryParagraph1','qm2':'embeddedPoetryParagraph2','qm3':'embeddedPoetryParagraph3', }


def getFigureHTML( figure:Figure ) -> tuple[bool,str]:
    """
    Returns True and the HTML for the picture if we have it, otherwise False and the caption to use in a footnote.
    """
    if figure.filepath: address = f'images/{figure.outputFilename}'
    elif re.match( r'https?://', figure.source, re.IGNORECASE ): address = figure.source
    else: return False, figure.caption
    caption = f'<span class="figureCaption">{html.escape( figure.captionLine )}</span>' if figure.captionLine else ''
    return True, f'<span class="figure"><img src="{html.escape( address )}" alt="{html.escape( figure.alternativeText )}">{caption}</span>'.replace( '\\', '&#92;' ) # Not a USFM marker
# end of HTML5Bible.getFigureHTML


def zipWebsite( WEBoutputFolder:Path|str, zipFilepath:Path|str ) -> None:
    """
    Zip all the files (including any in an images folder).
    """
    with zipfile.ZipFile( zipFilepath, 'w', compression=zipfile.ZIP_DEFLATED ) as zf:
        for filepath in sorted( Path( WEBoutputFolder ).rglob( '*' ) ):
            if filepath.is_file() and filepath.suffix != '.zip':
                zf.write( filepath, filepath.relative_to( WEBoutputFolder ) ) # Save in the archive without the path to the output folder
# end of HTML5Bible.zipWebsite


def convertUSFMCharacterMarkersToHTML( text:str, BBB:BookCode, C:str, V:str ) -> str:
    """
    Converts the USFM character markers in the text (including nested ones) to HTML spans
        (used by formatHTMLVerseText for the main text and for the text inside notes).
    """
    if '//' in text: text = USFM_OPTIONAL_LINE_BREAK_RE.sub( ' ', text )

    # Semantic stuff
    text = text.replace( '\\ior ', '<span class="outlineReferenceRange">' ).replace( '\\ior*', '</span>' )
    text = text.replace( '\\bk ', '<span class="bookName">' ).replace( '\\bk*', '</span>' )
    text = text.replace( '\\+bk ', '<span class="bookName">' ).replace( '\\+bk*', '</span>' )
    text = text.replace( '\\iqt ', '<span class="introductionQuotedText">' ).replace( '\\iqt*', '</span>' )

    text = text.replace( '\\add ', '<span class="addedText">' ).replace( '\\add*', '</span>' )
    text = text.replace( '\\+add ', '<span class="addedText">' ).replace( '\\+add*', '</span>' )
    text = text.replace( '\\nd ', '<span class="divineName">' ).replace( '\\nd*', '</span>' )
    text = text.replace( '\\+nd ', '<span class="divineName">' ).replace( '\\+nd*', '</span>' )
    text = text.replace( '\\wj ', '<span class="wordsOfJesus">' ).replace( '\\wj*', '</span>' )
    text = text.replace( '\\+wj ', '<span class="wordsOfJesus">' ).replace( '\\+wj*', '</span>' )
    text = text.replace( '\\sig ', '<span class="signature">' ).replace( '\\sig*', '</span>' )
    text = text.replace( '\\+sig ', '<span class="signature">' ).replace( '\\+sig*', '</span>' )
    for wordMarker in ('tl','wl'):
        text = text.replace( f'\\{wordMarker} ', '<span class="foreignWords">' ).replace( f'\\{wordMarker}*', '</span>' )
        text = text.replace( f'\\+{wordMarker} ', '<span class="foreignWords">' ).replace( f'\\+{wordMarker}*', '</span>' )
    text = text.replace( '\\pl ', '<span class="paragraphLabel">' ).replace( '\\pl*', '</span>' )
    for plainMarker in ('ta','rb'): # Just use the main text (not the alternatives or the glosses)
        text = text.replace( f'\\{plainMarker} ', '' ).replace( f'\\{plainMarker}*', '' ).replace( f'\\+{plainMarker} ', '' ).replace( f'\\+{plainMarker}*', '' )
    if BBB in ('GLS',): # it's a glossary keyword entry
        text = text.replace( '\\k ', '<span class="glossaryKeyword">' ).replace( '\\k*', '</span>' )
    else: # it's a keyword in context
        text = text.replace( '\\k ', '<span class="keyword">' ).replace( '\\k*', '</span>' )
    text = text.replace( '\\w ', '<span class="wordlistEntry">' ).replace( '\\w*', '</span>' )
    text = text.replace( '\\+w ', '<span class="wordlistEntry">' ).replace( '\\+w*', '</span>' )
    text = text.replace( '\\rq ', '<span class="quotationReference">' ).replace( '\\rq*', '</span>' )
    text = text.replace( '\\qs ', '<span class="Selah">' ).replace( '\\qs*', '</span>' )
    text = text.replace( '\\+qs ', '<span class="Selah">' ).replace( '\\+qs*', '</span>' )
    text = text.replace( '\\ca ', '<span class="alternativeChapterNumber">(' ).replace( '\\ca*', ')</span>' )
    text = text.replace( '\\va ', '<span class="alternativeVerseNumber">(' ).replace( '\\va*', ')</span>' )

    # Direct formatting
    text = text.replace( '\\bdit ', '<span class="boldItalic">' ).replace( '\\bdit*', '</span>' )
    text = text.replace( '\\+bdit ', '<span class="boldItalic">' ).replace( '\\+bdit*', '</span>' )
    text = text.replace( '\\it ', '<span class="italic">' ).replace( '\\it*', '</span>' )
    text = text.replace( '\\+it ', '<span class="italic">' ).replace( '\\+it*', '</span>' )
    text = text.replace( '\\bd ', '<span class="bold">' ).replace( '\\bd*', '</span>' )
    text = text.replace( '\\+bd ', '<span class="bold">' ).replace( '\\+bd*', '</span>' )
    text = text.replace( '\\sc ', '<span class="smallCaps">' ).replace( '\\sc*', '</span>' )
    text = text.replace( '\\+sc ', '<span class="smallCaps">' ).replace( '\\+sc*', '</span>' )

    # Other character markers (in their plain and nested forms)
    for marker,HTMLClass in HTML_OTHER_CHARACTER_CLASSES:
        if f'\\{marker}' in text or f'\\+{marker}' in text:
            text = text.replace( f'\\{marker} ', f'<span class="{HTMLClass}">' ).replace( f'\\{marker}*', '</span>' ) \
                        .replace( f'\\+{marker} ', f'<span class="{HTMLClass}">' ).replace( f'\\+{marker}*', '</span>' )
    if '\\vp ' in text: # Any published verse numbers that are shown have already been changed by withPublishedVerseNumbers
        text = HTML_VP_RE.sub( '', text )
    if '\\' in text: # Any other character markers just show their text
        ignoredMarkers = set()
        def removeCharacterMarker( match:re.Match ) -> str:
            if match.group(1)[0] in 'fx' or match.group(1) in ('ef','ex'):
                return match.group(0) # Leave note markers for the error message below
            ignoredMarkers.add( match.group(1) )
            return ''
        text = HTML_CHARACTER_MARKER_RE.sub( removeCharacterMarker, text )
        for marker in sorted( ignoredMarkers ):
            logger.warning( f"formatHTMLVerseText: Ignored unexpected '\\{marker}' marker at {BBB} {C}:{V}" )
    return text
# end of HTML5Bible.convertUSFMCharacterMarkersToHTML


def escapeNoteText( noteText:str ) -> str:
    """
    Escape any special HTML characters in the text of a note,
        because a browser takes something like <the> for an unknown tag and doesn't display it,
        and because the text of the note is also used in a title attribute.

    Leaves any existing entities (e.g., &nbsp;) alone.
    """
    noteText = re.sub( r'&(?!#?\w+;)', '&amp;', noteText )
    return noteText.replace( '<', '&lt;' ).replace( '>', '&gt;' ).replace( '"', '&quot;' )
# end of HTML5Bible.escapeNoteText


# These are like escapeNoteText but for the main text, where the angle brackets have to be replaced by single characters at first
#   so that the notes still fit in the right places (Must match hide_angle_brackets and show_angle_brackets in export.rs)
def hideAngleBrackets( text:str ) -> str: return text.replace( '<', '\x02' ).replace( '>', '\x03' )
def showAngleBrackets( HTMLText:str ) -> str: return HTMLText.replace( '\x02', '&lt;' ).replace( '\x03', '&gt;' )


def getHTMLAnchor( C:str, V:str ) -> str|None:
    """
    Returns the ID of the chapter or verse that we're currently in, e.g., C3V16 (must be the same as the ID that the verse gets),
        or CS3 before the first verse of a chapter, e.g., for a note in a psalm title,
        or None if there's nothing to link to, e.g., in an introduction.

    We don't use the origin that's printed in a note, because that can be anything, e.g., 3.16 or 3,16 or 3:16a or just 16.
        (Must match html_anchor in export.rs)
    """
    if C in ('','-1','0'): return None
    if C.isdecimal() and not C.isascii(): C = str( int( C ) ) # A reference might use the digits of its own language
    if V.isdecimal() and not V.isascii(): V = str( int( V ) )
    return f'CS{C}' if V in ('','-1','0') else f'C{C}V{V}'

def getVerseNumbersIn( V:str ) -> list[int]:
    """
    Returns the numbers of the verses in a verse field which isn't just a number, e.g., [50,51] for 50-51, or [4] for 4a.
        (Must match verse_numbers_in in export.rs)
    """
    numbers:list[int] = []
    if not V.isdigit():
        for part in V.split( ',' ):
            if (found := [int(digits) for digits in re.findall( '[0-9]+', part )]):
                numbers += range( found[0], min( max( found[0], found[-1] ), found[0]+200 ) + 1 ) # (No chapter has more than 176 verses)
    return numbers
# end of getVerseNumbersIn


def getNoteOriginHTML( className:str, originCV:str, origin:str, C:str, V:str ) -> str:
    """ Returns the HTML for the origin of a note, with a link back to the place in the text if there is one. """
    anchor = getHTMLAnchor( C, V )
    return f'<a class="{className}" title="Go back up to {originCV} in the text" href="#{anchor}">{origin}</a> ' if anchor \
            else f'<a class="{className}">{origin}</a> '


def formatHTMLVerseText( BBB:BookCode, C:str, V:str, givenText:str, extras:InternalBibleExtraList, ourGlobals:dict ):
    """
    Format character codes within the text into HTML
        (just with the text of any links, whereas the Rust version makes them live)

    Called by createHTML5Files and createBibleDoorCHTMLFiles
    """
    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"__formatHTMLVerseText( {repr(givenText)}, {len(extras)}, {ourGlobals.keys()} )" )
    if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag: assert givenText or extras

    def handleExtras( text:str, extras:InternalBibleExtraList, ourGlobals:dict ) -> str:
        """
        Returns the HTML5 text with footnotes and xrefs processed.
        It also accumulates HTML5 in ourGlobals for the end notes.
        """
        def processNote( rawFootnoteContents, ourGlobals, noteType ) -> str:
            """
            Return the HTML5 for the processed footnote or endnote.
            It also accumulates HTML5 in ourGlobals for the end notes.

            NOTE: The first parameter here already has the /f or (/fe) and /f* (or /fe*) removed.

            \\f + \\fr 1:20 \\ft Su ka kaluwasan te Nawumi ‘keupianan,’ piru ka kaluwasan te Mara ‘masakit se geyinawa.’\\f* (Backslashes are shown doubled here)
                gives
            <a title="Su ka kaluwasan te Nawumi &lsquo;keupianan,&rsquo; piru ka kaluwasan te Mara &lsquo;masakit se geyinawa.&rsquo;" href="#FNote0"><span class="FootnoteLinkSymbol"><sup>[fn]</sup></span></a>
            <note style="f" caller="+"><char style="fr" closed="false">2:23 </char><char style="ft">Te Hibruwanen: bayew egpekegsahid ka ngaran te “malitan” wey “lukes.”</char></note>
                plus
            <p id="FNote0" class="footnote"><a title="Go back up to 1:20 in the text" href="#C1V20"><span class="ChapterVerse">1:20 </span></a><a title="su" href="../../Lexicon/indexLSIM-45.htm#su1"><span class="WordLink">Su</span></a> <a title="ka" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ka</span></a> <a title="kaluwasan" href="../../Lexicon/indexLLO-67.htm#luwas2"><span class="WordLink">kaluwasan</span></a> <a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">te</span></a> <span class="NameWordLink">Nawumi</span> &lsquo;<a title="n. fortunate (upian)" href="../../Lexicon/Details/upian.htm"><span class="WordLink">keupianan</span></a>,&rsquo; <a title="conj. but" href="../../Lexicon/Details/piru.htm"><span class="WordLink">piru</span></a> <a title="ka" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ka</span></a> <a title="kaluwasan" href="../../Lexicon/indexLLO-67.htm#luwas2"><span class="WordLink">kaluwasan</span></a> <a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">te</span></a> <a title="mara" href="../../Lexicon/Details/mara.htm"><span class="WordLink">Mara</span></a> &lsquo;<a title="adj. painful (sakit)" href="../../Lexicon/Details/sakit.htm"><span class="WordLink">masakit</span></a> <a title="se" href="../../Lexicon/indexLSE-64.htm#se1"><span class="WordLink">se</span></a> <a title="n. breath" href="../../Lexicon/Details/geyinawa.htm"><span class="WordLink">geyinawa</span></a>.&rsquo;</p>
            <p id="FNote1" class="footnote"><a title="Go back up to 3:9 in the text" href="#C3V9"><span class="ChapterVerse">3:9 </span></a><a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">Te</span></a> <a title="prop_n. Hebrew language (Hibru)" href="../../Lexicon/Details/Hibru.htm"><span class="WordLink">Hibruwanen</span></a>: <a title="buni" href="../../Lexicon/Details/buni2.htm"><span class="WordLink">Bunbuni</span></a> <a title="pron. you(sg); by you(sg)" href="../../Lexicon/Details/nu.htm"><span class="WordLink">nu</span></a> <a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">te</span></a> <a title="kumbalè" href="../../Lexicon/Details/kumbal%C3%A8.htm"><span class="WordLink">kumbale</span></a> <a title="pron. you(sg); by you(sg)" href="../../Lexicon/Details/nu.htm"><span class="WordLink">nu</span></a> <a title="ka" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ka</span></a> <a title="suluhuanen" href="../../Lexicon/indexLSIM-45.htm#suluh%C3%B9"><span class="WordLink">suluhuanen</span></a> <a title="pron. you(sg); by you(sg)" href="../../Lexicon/Details/nu.htm"><span class="WordLink">nu</span></a>.</p>
            <p id="FNote2" class="footnote"><a title="Go back up to 4:11 in the text" href="#C4V11"><span class="ChapterVerse">4:11 </span></a><a title="ne" href="../../Lexicon/indexLN-90.htm#ne1a"><span class="WordLink">Kene</span></a> <a title="ne" href="../../Lexicon/indexLN-90.htm#ne1a"><span class="WordLink">ne</span></a> <a title="adj. clear" href="../../Lexicon/Details/klaru.htm"><span class="WordLink">klaru</span></a> <a title="diya" href="../../Lexicon/indexLD-80.htm#diyav"><span class="WordLink">diye</span></a> <a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">te</span></a> <a title="adj. true (lehet)" href="../../Lexicon/Details/lehet1.htm"><span class="WordLink">malehet</span></a> <a title="ne" href="../../Lexicon/indexLN-90.htm#ne1a"><span class="WordLink">ne</span></a> <a title="migpuun" href="../../Lexicon/Details/puun.htm"><span class="WordLink">migpuunan</span></a> <a title="ke" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ke</span></a> <a title="n. other" href="../../Lexicon/Details/lein.htm"><span class="WordLink">lein</span></a> <a title="e" href="../../Lexicon/indexLA-77.htm#a"><span class="WordLink">e</span></a> <a title="part. also" href="../../Lexicon/Details/degma.htm"><span class="WordLink">degma</span></a> <a title="ne" href="../../Lexicon/indexLN-90.htm#ne1a"><span class="WordLink">ne</span></a> <a title="n. place" href="../../Lexicon/Details/inged.htm"><span class="WordLink">inged</span></a> <a title="ka" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ka</span></a> <span class="NameWordLink">Iprata</span>. <a title="kahiyen" href="../../Lexicon/Details/kahi.htm"><span class="WordLink">Kahiyen</span></a> <a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">te</span></a> <a title="adj. other" href="../../Lexicon/Details/duma.htm"><span class="WordLink">duma</span></a> <a title="ne" href="../../Lexicon/indexLN-90.htm#ne1a"><span class="WordLink">ne</span></a> <a title="ka" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ka</span></a> <span class="NameWordLink">Iprata</span> <a title="dem. that" href="../../Lexicon/Details/iyan.htm"><span class="WordLink">iyan</span></a> <a title="ka" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ka</span></a> <a title="tapey" href="../../Lexicon/indexLT-96.htm#tapey1"><span class="WordLink">tapey</span></a> <a title="ne" href="../../Lexicon/indexLN-90.htm#ne1a"><span class="WordLink">ne</span></a> <a title="n. name" href="../../Lexicon/Details/ngaran.htm"><span class="WordLink">ngaran</span></a> <a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">te</span></a> <a title="See glossary entry for Bitlihim" href="../indexGlossary.htm#Bitlihim"><span class="WordLink">Bitlihim</span><span class="GlossaryLinkSymbol"><sup>[gl]</sup></span></a>.</p></div>
            """
            assert noteType in ('footnote','endnote',)
            markerList = usfm_markers_py.get_marker_list_from_text( rawFootnoteContents, include_initial_text=True )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"formatHTMLVerseText.processFootnote( {repr(rawFootnoteContents)}, {ourGlobals} ) found {markerList}" )
            if noteType == 'footnote':
                fnIndex = ourGlobals['nextFootnoteIndex']; ourGlobals['nextFootnoteIndex'] += 1
            elif noteType == 'endnote':
                fnIndex = ourGlobals['nextEndnoteIndex']; ourGlobals['nextEndnoteIndex'] += 1
            caller = origin = originCV = fnText = fnTitle = ''
            if markerList: # We found some internal footnote markers
                spanOpen = False
                for marker, ixBS, nextSignificantChar, fullMarkerText, context, ixEnd, txt in markerList:
                    if spanOpen and marker not in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # Character formatting can be inside the span
                        fnText += '</span>'; spanOpen = False
                    if marker is None:
                        #if txt not in '-+': # just a caller
                        caller = txt
                    elif marker == 'fr' and origin.strip(): # Later ones are sub-labels, e.g., b
                        fnText += txt
                        fnTitle += txt
                    elif marker == 'fr':
                        origin = txt
                        originCV = origin
                        if originCV and originCV[-1] in (':','.'): originCV = originCV[:-1]
                        originCV = originCV.strip()
                    elif marker in ('ft','fp'):
                        fnText += txt
                        fnTitle += txt
                    elif marker == 'fk':
                        fnText += f'<span class="{noteType}Keyword">' + txt
                        fnTitle += txt
                        spanOpen = True
                    elif marker == 'fq':
                        fnText += f'<span class="{noteType}TranslationQuotation">' + txt
                        fnTitle += txt
                        spanOpen = True
                    elif marker == 'fqa':
                        fnText += f'<span class="{noteType}AlternateTranslation">' + txt
                        fnTitle += txt
                        spanOpen = True
                    elif marker == 'fl':
                        fnText += f'<span class="{noteType}Label">' + txt
                        fnTitle += txt
                        spanOpen = True
                    elif marker in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers or marker == 'xt': # Character formatting (often nested, e.g., \\+em) or a cross-reference in the note
                        if marker == 'xt' and nextSignificantChar == ' ': # Runs until the next note marker, like \\ft
                            fnText += '<span class="crossReferenceTarget">' + txt
                            spanOpen = True
                        else: fnText += fullMarkerText + txt # Converted below
                        fnTitle += txt
                    else:
                        logger.error( f"formatHTMLVerseText.processNote didn't handle {BBB} {C}:{V} {noteType} marker: {marker}" )
                        fnText += txt
                        fnTitle += txt
                if spanOpen: fnText += '</span>'; spanOpen = False
                if '\\' in fnText: fnText = convertUSFMCharacterMarkersToHTML( fnText, BBB, C, V )
            else: # no internal markers found
                bits = rawFootnoteContents.split( ' ', 1 )
                if len(bits)==2: # assume the caller is the first bit
                    caller = bits[0]
                    if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag: assert len(caller) == 1 # Normally a +
                    fnText = fnTitle = bits[1]
                else: # no idea really what the format was
                    fnText = fnTitle = rawFootnoteContents

            idName = f"{'FNote' if noteType=='footnote' else 'ENote'}{fnIndex}"
            noteHTML5 = f'<a class="{noteType}LinkSymbol" title="{fnTitle}" href="#{idName}">[fn]</a>'

            endHTML5 = f'<p id="{idName}" class="{noteType}">'
            if originCV:
                endHTML5 += getNoteOriginHTML( f'{noteType}Origin', originCV, origin, C, V )
            endHTML5 += f'<span class="{noteType}Entry">{fnText}</span>'
            endHTML5 += '</p>'

            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "noteHTML5", BBB, noteHTML5 )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "endHTML5", endHTML5 )
            ourGlobals['footnoteHTML5' if noteType=='footnote' else 'endnoteHTML5'].append( endHTML5 )
            #if fnIndex > 2: assert False, "We want to stop here"

            return noteHTML5
        # end of __formatHTMLVerseText.processNote


        def processXRef( HTML5xref, ourGlobals ) -> str:
            """
            Return the HTML5 for the processed cross-reference (xref).
            It also accumulates HTML5 in ourGlobals for the end notes.

            NOTE: The parameter here already has the /x and /x* removed.

            \\x - \\xo 2:2: \\xt Lib 19:9-10; Diy 24:19.\\xt*\\x* (Backslashes are shown doubled here)
                gives
            <a title="Lib 19:9-10; Diy 24:19" href="#XRef0"><span class="XRefLinkSymbol"><sup>[xr]</sup></span></a>
            <a title="Lib 25:25" href="#XRef1"><span class="XRefLinkSymbol"><sup>[xr]</sup></span></a>
            <a title="Rut 2:20" href="#XRef2"><span class="XRefLinkSymbol"><sup>[xr]</sup></span></a>
                plus
            <p id="XRef0" class="XRef"><a title="Go back up to 2:2 in the text" href="#C2V2"><span class="ChapterVerse">2:2</span></a> <span class="VernacularCrossReference">Lib 19:9&#x2011;10</span>; <span class="VernacularCrossReference">Diy 24:19</span></p>
            """
            markerList = usfm_markers_py.get_marker_list_from_text( HTML5xref, include_initial_text=True )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'\nformatHTMLVerseText.processXRef( {repr(HTML5xref)}, {"…"} ) gives {markerList}' )
            xrefIndex = ourGlobals['nextXRefIndex']; ourGlobals['nextXRefIndex'] += 1
            caller = origin = originCV = xrefText = ''
            if markerList:
                for marker, ixBS, nextSignificantChar, fullMarkerText, context, ixEnd, txt in markerList:
                    if marker is None:
                        #if txt not in '-+': # just a caller
                        caller = txt
                    elif marker == 'xo' and originCV: # Later ones are sub-labels, e.g., b
                        xrefText += txt
                    elif marker == 'xo':
                        origin = txt
                        originCV = origin
                        originCV = originCV.strip()
                        if originCV and originCV[-1] in (':','.'): originCV = originCV[:-1]
                    elif marker == 'xt':
                        xrefText += txt
                    #elif marker == Should handle other internal markers here
                    else:
                        logger.error( f"formatHTMLVerseText.processXRef didn't handle {BBB} {C}:{V} xref marker: {marker}" )
                        xrefText += txt
            else: # there's no USFM markers at all in the xref — presumably a caller and then straight text
                if HTML5xref.startswith('+ ') or HTML5xref.startswith('- '):
                    caller = HTML5xref[0]
                    xrefText = HTML5xref[2:].strip()
                else: # don't really know what it is — assume it's all just text
                    xrefText = HTML5xref.strip()

            xrefHTML5 = f'<a class="xrefLinkSymbol" title="{xrefText}" href="#XRef{xrefIndex}">[xr]</a>'

            endHTML5 = f'<p id="XRef{xrefIndex}" class="xref">'
            if not origin: # we'll try to make one
                originCV = f"{C}:{V}"
            if originCV:
                endHTML5 += getNoteOriginHTML( 'xrefOrigin', originCV, originCV, C, V )
            endHTML5 += f'<span class="xrefEntry">{xrefText}</span>'
            endHTML5 += '</p>'

            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "xrefHTML5", BBB, xrefHTML5 )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "endHTML5", endHTML5 )
            ourGlobals['xrefHTML5'].append( endHTML5 )
            #if xrefIndex > 2: assert False, "We want to stop here"

            return xrefHTML5
        # end of __formatHTMLVerseText.processXRef


        def processFigure( HTML5figure, ourGlobals ) -> str:
            """
            Return the HTML5 for the processed figure:
                the picture with its caption if we have the file (and somewhere to put it),
                otherwise we just show any caption as a footnote.

            NOTE: The parameter here already has the /fig and /fig* removed.
            """
            if 'figures' in ourGlobals: # We're making webpages
                isPicture, figureText = ourGlobals['figures'].get( HTML5figure, (False,'') )
                if isPicture: return figureText
            else: figureText = ' '.join( getFigureFields( HTML5figure )[5].split() )
            if not figureText: return ''
            origin = f'\\fr {C}:{V} ' if C not in ('-1','0') and V not in ('-1','0') else ''
            return processNote( escapeNoteText( f'+ {origin}\\ft {figureText}' ), ourGlobals, 'footnote' )
        # end of __formatHTMLVerseText.processFigure


        adjText = text
        offset = 0
        for extra in extras or (): # do any footnotes and cross-references
            extraType, extraIndex, extraText, cleanExtraText = extra
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C}:{V} Text={extraIndex!r} eT={text}, eI={extraType}, eText={extraText!r}" )
            adjIndex = extraIndex - offset
            lenT = len( adjText )
            if adjIndex > lenT: # This can happen if we have verse/space/notes at end (and the space was deleted after the note was separated off)
                logger.warning( f"formatHTMLVerseText: Space before note at end of verse in {BBB} {C}:{V} has been lost" )
                # No need to adjust adjIndex because the code below still works
            elif adjIndex<0 or adjIndex>lenT: # The extras don't appear to fit correctly inside the text
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"formatHTMLVerseText: Extras don't fit inside verse at {BBB} {C}:{V}: eI={extraIndex} o={offset} len={len(text)} aI={adjIndex}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Verse={text!r}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Extras={extras!r}" )
            #assert 0 <= adjIndex <= len(verse)
            #adjText = checkText( extraText, checkLeftovers=False ) # do any general character formatting
            #if adjText!=extraText: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"processXRefsAndFootnotes: {extraType}@{extraIndex}-{offset}={adjIndex} {extraText!r} now {adjText!r}" )
            if extraType == 'fn':
                extra = processNote( escapeNoteText( extraText ), ourGlobals, 'footnote' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "fn got", extra )
            elif extraType == 'en':
                extra = processNote( escapeNoteText( extraText ), ourGlobals, 'endnote' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "en got", extra )
            elif extraType == 'xr':
                extra = processXRef( escapeNoteText( extraText ), ourGlobals )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "xr got", extra )
            elif extraType == 'fig':
                extra = processFigure( extraText, ourGlobals )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "fig got", extra )
            elif extraType == 'str':
                extra = ''
            elif extraType == 'sem':
                extra = ''
            elif extraType == 'vp':
                extra = f"\\vp {extraText}\\vp*" # Will be handled later
            elif extraType == 'ww':
                extra = '' # temp
            else:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                    dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"__formatHTMLVerseText.handleExtras: Unexpected {extraType=}" )
                extra = f"--UNKNOWN {extraType} EXTRA--"
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "was", verse )
            adjText = adjText[:adjIndex] + str(extra) + adjText[adjIndex:]
            offset -= len( extra )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "now", verse )
        return adjText
    # end of __formatHTMLVerseText.handleExtras


    # __formatHTMLVerseText main code
    text = handleExtras( hideAngleBrackets( givenText ), extras, ourGlobals )

    text = convertUSFMCharacterMarkersToHTML( text, BBB, C, V )

    if '\\' in text:
        logger.error( f"formatHTMLVerseText programming error: unprocessed code in {C!r} from {V!r} at {text} {givenText}:{BBB}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"formatHTMLVerseText: unprocessed backslash code in {C!r} from {V!r} at {text} {givenText}:{BBB}" )
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
    return showAngleBrackets( text )
# end of HTML5Bible.formatHTMLVerseText


def createHTML5Files( BibleObject, outputFolderpath:Path, controlDict:dict, defaultControlFolderpath:Path, validationSchema:str|None=None, humanReadable:bool=True ) -> tuple|bool:
    """
    Using settings from the given control file,
        converts the USFM information to UTF-8 HTML files.

    Called by BibleWriter.toHTML5 (which does the set-up).
    """
    WEBoutputFolder = os.path.join( outputFolderpath, 'Website/' )
    os.makedirs( WEBoutputFolder, exist_ok=True ) # So that the style file can be copied there

    # Copy across our css style files
    for filenamePart in ( 'BibleBook', ):
        filepath = os.path.join( defaultControlFolderpath, filenamePart+'.css' )
        try:
            shutil.copy( filepath, WEBoutputFolder ) # Copy it under its own name
            #shutil.copy( filepath, os.path.join( WEBoutputFolder, 'Bible.css" ) ) # Copy it also under the generic name
        except FileNotFoundError: logger.error( f"Unable to find CSS style file: {filepath}" )

    ignoredMarkers, unhandledMarkers = set(), set()

    # So that browsers choose suitable fonts, etc., and set out Hebrew and Arabic, etc., from the right
    htmlAttributes = []
    if languageCode := BibleObject.getMetadata().shortLanguageCode: htmlAttributes.append( ('lang',languageCode) )
    if BibleObject.getExportSetting( 'RightToLeft' ).lower() in ('true','1','yes','t','y'): htmlAttributes.append( ('dir','rtl') )


    def writeHeader( writerObject, myBBB:BookCode ) -> None:
        """
        Writes the HTML5 header to the HTML writerObject.
        MyBBB can be the book code or 'home' or 'about'.
        """
        writerObject.writeLineOpen( 'head' )
        writerObject.writeLineText( '<meta http-equiv="Content-Type" content="text/html;charset=utf-8">', noTextCheck=True )
        writerObject.writeLineText( '<link rel="stylesheet" type="text/css" href="BibleBook.css">', noTextCheck=True )
        if 'HTML5Title' in controlDict and controlDict['HTML5Title']:
            writerObject.writeLineOpenClose( 'title' , controlDict['HTML5Title'] )
        #if 'HTML5Subject' in controlDict and controlDict['HTML5Subject']: writerObject.writeLineOpenClose( 'subject', controlDict['HTML5Subject'] )
        #if 'HTML5Description' in controlDict and controlDict['HTML5Description']: writerObject.writeLineOpenClose( 'description', controlDict['HTML5Description'] )
        #if 'HTML5Publisher' in controlDict and controlDict['HTML5Publisher']: writerObject.writeLineOpenClose( 'publisher', controlDict['HTML5Publisher'] )
        #if 'HTML5Contributors' in controlDict and controlDict['HTML5Contributors']: writerObject.writeLineOpenClose( 'contributors', controlDict['HTML5Contributors'] )
        #if 'HTML5Identifier' in controlDict and controlDict['HTML5Identifier']: writerObject.writeLineOpenClose( 'identifier', controlDict['HTML5Identifier'] )
        #if 'HTML5Source' in controlDict and controlDict['HTML5Source']: writerObject.writeLineOpenClose( 'identifier', controlDict['HTML5Source'] )
        #if 'HTML5Coverage' in controlDict and controlDict['HTML5Coverage']: writerObject.writeLineOpenClose( 'coverage', controlDict['HTML5Coverage'] )
        #writerObject.writeLineOpenClose( 'format', 'HTML5 markup language' )
        #writerObject.writeLineOpenClose( 'date', datetime.now().date().isoformat() )
        #writerObject.writeLineOpenClose( 'creator', 'BibleWriter.py' )
        #writerObject.writeLineOpenClose( 'type', 'bible text' )
        #if 'HTML5Language' in controlDict and controlDict['HTML5Language']: writerObject.writeLineOpenClose( 'language', controlDict['HTML5Language'] )
        #if 'HTML5Rights' in controlDict and controlDict['HTML5Rights']: writerObject.writeLineOpenClose( 'rights', controlDict['HTML5Rights'] )
        writerObject.writeLineClose( 'head' )

        writerObject.writeLineOpen( 'body' )

        writerObject.writeLineOpen( 'header' )
        if myBBB == 'home': writerObject.writeLineOpenClose( 'p', 'Home', ('class','homeNonlink') )
        else: writerObject.writeLineOpenClose( 'a', 'Home', [('href','index.html'),('class','homeLink')] )
        if myBBB == 'about': writerObject.writeLineOpenClose( 'p', 'About', ('class','homeNonlink') )
        else: writerObject.writeLineOpenClose( 'a', 'About', [('href','about.html'),('class','aboutLink')] )
        writerObject.writeLineOpenClose( 'h1', BibleObject.name if BibleObject.name else 'Unknown', ('class','mainHeader') )
        bkList = BibleObject.getBookList()
        if myBBB  in bkList:
            ix = bkList.index( myBBB )
            if ix > 0:
                writerObject.writeLineOpenClose( 'a', 'Previous book', [('href',filenameDict[bkList[ix-1]]),('class','bookNav')] )
            # Some books don't have a 1:1, e.g., a preface or ESG, so then it's the first verse or chapter that we do have
            startC = startV = ''
            for entry in BibleObject.books[myBBB]._processedLines:
                if entry.getMarker()=='c' and not startC: startC = entry.getCleanText()
                elif entry.getMarker()=='v' and startC: startV = entry.getCleanText(); break
            if (anchor := getHTMLAnchor( startC, startV )): writerObject.writeLineOpenClose( 'a', 'Book start', [('href',f'#{anchor}'),('class','bookNav')] )
            if ix < len(bkList)-1:
                writerObject.writeLineOpenClose( 'a', 'Next book', [('href',filenameDict[bkList[ix+1]]),('class','bookNav')] )
        writerObject.writeLineClose( 'header' )

        # Create the nav bar for books
        writerObject.writeLineOpen( 'nav' )
        writerObject.writeLineOpen( 'ul' )
        for bkData in BibleObject:
            BBB = bkData.BBB
            bkName = bkData.getAssumedBookNames()[0]
            if BBB == myBBB:
                writerObject.writeLineText( f'<li class="bookNameEntry"><span class="currentBookName">{bkName}</span></li>', noTextCheck=True )
            else:
                writerObject.writeLineText( f'<li class="bookNameEntry"><a class="bookNameLink" href="{filenameDict[BBB]}">{bkName}</a></li>', noTextCheck=True )
        writerObject.writeLineClose( 'ul' )
        writerObject.writeLineClose( 'nav' )
    # end of createHTML5Files.writeHeader


    def writeEndNotes( writerObject, ourGlobals ) -> None:
        """
        Writes the HTML5 end notes (footnotes, endnotes, and cross-references) to the HTML writerObject.

        <div id="XRefs- Normal"><h2 class="XRefsHeading">Cross References</h2>
        <p id="XRef0" class="XRef"><a title="Go back up to 2:2 in the text" href="#C2V2"><span class="ChapterVerse">2:2</span></a> <span class="VernacularCrossReference">Lib 19:9&#x2011;10</span>; <span class="VernacularCrossReference">Diy 24:19</span></p>
        <p id="XRef1" class="XRef"><a title="Go back up to 2:20 in the text" href="#C2V20"><span class="ChapterVerse">2:20</span></a> <span class="VernacularCrossReference">Lib 25:25</span></p>
        <p id="XRef2" class="XRef"><a title="Go back up to 3:12 in the text" href="#C3V12"><span class="ChapterVerse">3:12</span></a> <a title="Go to Rut 2:20" href="RUT.htm#C2V20"><span class="VernacularCrossReference">Rut 2:20</span></a></p>
        <p id="XRef3" class="XRef"><a title="Go back up to 4:7 in the text" href="#C4V7"><span class="ChapterVerse">4:7</span></a> <span class="VernacularCrossReference">Diy 25:9</span></p>
        <p id="XRef4" class="XRef"><a title="Go back up to 4:10 in the text" href="#C4V10"><span class="ChapterVerse">4:10</span></a> <span class="VernacularCrossReference">Diy 25:5&#x2011;6</span></p>
        <p id="XRef5" class="XRef"><a title="Go back up to 4:11 in the text" href="#C4V11"><span class="ChapterVerse">4:11</span></a> <a title="Go to Hinisis 29:31" href="GEN.htm#C29V31"><span class="VernacularCrossReference">Hin 29:31</span></a></p>
        <p id="XRef6" class="XRef"><a title="Go back up to 4:12 in the text" href="#C4V12"><span class="ChapterVerse">4:12</span></a> <a title="Go to Hinisis 38:27" href="GEN.htm#C38V27"><span class="VernacularCrossReference">Hin 38:27&#x2011;30</span></a></p></div>
        <div id="FNotes"><h2 class="FootnotesHeading">Footnotes</h2>
        <p id="FNote0" class="Footnote"><a title="Go back up to 1:20 in the text" href="#C1V20"><span class="ChapterVerse">1:20 </span></a><a title="su" href="../../Lexicon/indexLSIM-45.htm#su1"><span class="WordLink">Su</span></a> <a title="ka" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ka</span></a> <a title="kaluwasan" href="../../Lexicon/indexLLO-67.htm#luwas2"><span class="WordLink">kaluwasan</span></a> <a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">te</span></a> <span class="NameWordLink">Nawumi</span> &lsquo;<a title="n. fortunate (upian)" href="../../Lexicon/Details/upian.htm"><span class="WordLink">keupianan</span></a>,&rsquo; <a title="conj. but" href="../../Lexicon/Details/piru.htm"><span class="WordLink">piru</span></a> <a title="ka" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ka</span></a> <a title="kaluwasan" href="../../Lexicon/indexLLO-67.htm#luwas2"><span class="WordLink">kaluwasan</span></a> <a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">te</span></a> <a title="mara" href="../../Lexicon/Details/mara.htm"><span class="WordLink">Mara</span></a> &lsquo;<a title="adj. painful (sakit)" href="../../Lexicon/Details/sakit.htm"><span class="WordLink">masakit</span></a> <a title="se" href="../../Lexicon/indexLSE-64.htm#se1"><span class="WordLink">se</span></a> <a title="n. breath" href="../../Lexicon/Details/geyinawa.htm"><span class="WordLink">geyinawa</span></a>.&rsquo;</p>
        <p id="FNote1" class="Footnote"><a title="Go back up to 3:9 in the text" href="#C3V9"><span class="ChapterVerse">3:9 </span></a><a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">Te</span></a> <a title="prop_n. Hebrew language (Hibru)" href="../../Lexicon/Details/Hibru.htm"><span class="WordLink">Hibruwanen</span></a>: <a title="buni" href="../../Lexicon/Details/buni2.htm"><span class="WordLink">Bunbuni</span></a> <a title="pron. you(sg); by you(sg)" href="../../Lexicon/Details/nu.htm"><span class="WordLink">nu</span></a> <a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">te</span></a> <a title="kumbalè" href="../../Lexicon/Details/kumbal%C3%A8.htm"><span class="WordLink">kumbale</span></a> <a title="pron. you(sg); by you(sg)" href="../../Lexicon/Details/nu.htm"><span class="WordLink">nu</span></a> <a title="ka" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ka</span></a> <a title="suluhuanen" href="../../Lexicon/indexLSIM-45.htm#suluh%C3%B9"><span class="WordLink">suluhuanen</span></a> <a title="pron. you(sg); by you(sg)" href="../../Lexicon/Details/nu.htm"><span class="WordLink">nu</span></a>.</p>
        <p id="FNote2" class="Footnote"><a title="Go back up to 4:11 in the text" href="#C4V11"><span class="ChapterVerse">4:11 </span></a><a title="ne" href="../../Lexicon/indexLN-90.htm#ne1a"><span class="WordLink">Kene</span></a> <a title="ne" href="../../Lexicon/indexLN-90.htm#ne1a"><span class="WordLink">ne</span></a> <a title="adj. clear" href="../../Lexicon/Details/klaru.htm"><span class="WordLink">klaru</span></a> <a title="diya" href="../../Lexicon/indexLD-80.htm#diyav"><span class="WordLink">diye</span></a> <a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">te</span></a> <a title="adj. true (lehet)" href="../../Lexicon/Details/lehet1.htm"><span class="WordLink">malehet</span></a> <a title="ne" href="../../Lexicon/indexLN-90.htm#ne1a"><span class="WordLink">ne</span></a> <a title="migpuun" href="../../Lexicon/Details/puun.htm"><span class="WordLink">migpuunan</span></a> <a title="ke" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ke</span></a> <a title="n. other" href="../../Lexicon/Details/lein.htm"><span class="WordLink">lein</span></a> <a title="e" href="../../Lexicon/indexLA-77.htm#a"><span class="WordLink">e</span></a> <a title="part. also" href="../../Lexicon/Details/degma.htm"><span class="WordLink">degma</span></a> <a title="ne" href="../../Lexicon/indexLN-90.htm#ne1a"><span class="WordLink">ne</span></a> <a title="n. place" href="../../Lexicon/Details/inged.htm"><span class="WordLink">inged</span></a> <a title="ka" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ka</span></a> <span class="NameWordLink">Iprata</span>. <a title="kahiyen" href="../../Lexicon/Details/kahi.htm"><span class="WordLink">Kahiyen</span></a> <a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">te</span></a> <a title="adj. other" href="../../Lexicon/Details/duma.htm"><span class="WordLink">duma</span></a> <a title="ne" href="../../Lexicon/indexLN-90.htm#ne1a"><span class="WordLink">ne</span></a> <a title="ka" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ka</span></a> <span class="NameWordLink">Iprata</span> <a title="dem. that" href="../../Lexicon/Details/iyan.htm"><span class="WordLink">iyan</span></a> <a title="ka" href="../../Lexicon/indexLK-87.htm#ka"><span class="WordLink">ka</span></a> <a title="tapey" href="../../Lexicon/indexLT-96.htm#tapey1"><span class="WordLink">tapey</span></a> <a title="ne" href="../../Lexicon/indexLN-90.htm#ne1a"><span class="WordLink">ne</span></a> <a title="n. name" href="../../Lexicon/Details/ngaran.htm"><span class="WordLink">ngaran</span></a> <a title="te" href="../../Lexicon/indexLT-96.htm#ta"><span class="WordLink">te</span></a> <a title="See glossary entry for Bitlihim" href="../indexGlossary.htm#Bitlihim"><span class="WordLink">Bitlihim</span><span class="GlossaryLinkSymbol"><sup>[gl]</sup></span></a>.</p></div>
        """
        if ourGlobals['footnoteHTML5'] or ourGlobals['endnoteHTML5'] or ourGlobals['xrefHTML5']:
            writerObject.writeLineOpen( 'div' ) # endNotes
            if ourGlobals['footnoteHTML5']:
                #writerObject.writeLineOpenSelfclose( 'hr' )
                writerObject.writeLineOpenClose( 'h3', 'Footnotes', ('class','footnotesHeader') )
                writerObject.writeLineOpen( 'div', ('class','footnoteLine') )
                for line in ourGlobals['footnoteHTML5']:
                    writerObject.writeLineText( line, noTextCheck=True )
                writerObject.writeLineClose( 'div' )
            if ourGlobals['endnoteHTML5']:
                #writerObject.writeLineOpenSelfclose( 'hr' )
                writerObject.writeLineOpenClose( 'h3', 'Endnotes', ('class','endnotesHeader') )
                writerObject.writeLineOpen( 'div', ('class','endnoteLine') )
                for line in ourGlobals['endnoteHTML5']:
                    writerObject.writeLineText( line, noTextCheck=True )
                writerObject.writeLineClose( 'div' )
            if ourGlobals['xrefHTML5']:
                #writerObject.writeLineOpenSelfclose( 'hr' )
                writerObject.writeLineOpenClose( 'h3', 'Cross References', ('class','xrefsHeader') )
                writerObject.writeLineOpen( 'div', ('class','xrefSection') )
                for line in ourGlobals['xrefHTML5']:
                    writerObject.writeLineText( line, noTextCheck=True )
                writerObject.writeLineClose( 'div' )
            writerObject.writeLineClose( 'div' ) # endNotes
    # end of createHTML5Files.writeEndNotes


    def writeFooter( writerObject ) -> None:
        """Writes the HTML5 footer to the HTML writerObject."""
        writerObject.writeLineOpen( 'footer' )
        writerObject.writeLineOpen( 'p', ('class','footerLine') )
        writerObject.writeLineOpen( 'a', ('href','http://www.w3.org/html/logo/') )
        writerObject.writeLineText( '<img src="http://www.w3.org/html/logo/badge/html5-badge-h-css3-semantics.png" width="165" height="64" alt="HTML5 Powered with CSS3 / Styling, and Semantics" title="HTML5 Powered with CSS3 / Styling, and Semantics">', noTextCheck=True )
        writerObject.writeLineClose( 'a' )
        writerObject.writeLineText( f'This page automatically created {datetime.today().strftime("%d-%b-%Y")} by {BW_PROGRAM_NAME} v{BW_PROGRAM_VERSION}' )
        writerObject.writeLineClose( 'p' )
        writerObject.writeLineClose( 'footer' )
        writerObject.writeLineClose( 'body' )
    # end of createHTML5Files.writeFooter


    def convertToPageReference( refTuple ) -> str|None:
        """
        Given a reference 4-tuple like ('LUK','15','18','')
            convert it to an HTML link.
        """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toHTML5.convertToPageReference( {refTuple} )" )
        assert refTuple and len(refTuple)==4
        assert refTuple[0] is None or ( refTuple[0] and len(refTuple[0])==3 ) #BBB
        if refTuple[0] in filenameDict:
            anchor = getHTMLAnchor( refTuple[1], refTuple[2] ) # Might be a whole chapter, e.g., Psalms 1–41
            return f'{filenameDict[refTuple[0]]}#{anchor}' if anchor else filenameDict[refTuple[0]]
        else: logger.error( f"toHTML5.convertToPageReference can't find book: {refTuple[0]!r}" )
    # end of createHTML5Files.convertToPageReference


    import threading
    xref_lock = threading.Lock()

    def createSectionCrossReference( givenRef:str, defaultBBB:BookCode|None=None ):
        with xref_lock:
            """
                Returns an HTML string for a section cross-reference.

                Must be able to handle things like:
                    (Mat. 19:9; Mar. 10:11-12; Luk. 16:18)
                    (Luk. 6:27-28,32-36)
                    (Luk. 16:13; 12:22-31)
                    (1 Kru. 11:1-9; 14:1-7)
                """
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toHTML5.createSectionCrossReference: {givenRef!r}" )
            adjRef = givenRef
            result = bracket = ''
            for bracketLeft,bracketRight in (('(',')'),('[',']'),):
                if adjRef and adjRef[0]==bracketLeft and adjRef[-1]==bracketRight:
                    result += bracketLeft
                    bracket = bracketRight
                    adjRef = adjRef[1:-1] # Remove the brackets
            lastBookText = None
            for j,originalRef in enumerate( adjRef.split( ';' ) ):
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", j, originalRef )
                if j: result += ';' # Restore the semicolons
                ref = originalRef.strip()
                if ref:
                    if j: # later section refs might not include the book name, e.g., Luk. 16:13; 12:22-31
                        letterCount = 0
                        for char in ref:
                            if char.isalpha(): letterCount += 1
                        if letterCount < 2: # Allows for something like 16:13a but assumes no single letter book abbrevs
                            if lastBookText: ref = f'{lastBookText} {ref}' # Prepend the last book name (the parser doesn't accept BBB codes like KI2)
                    bookTextMatch = SECTION_REF_BOOK_TEXT_RE.match( ref )
                    if bookTextMatch: lastBookText = bookTextMatch.group(1).rstrip()
                    with quietReferenceMessages(): analysis = BRL.getFirstReference( ref, f"section cross-reference {ref!r} from {givenRef!r}", defaultBBB=defaultBBB ) # defaultBBB is for a ref without a book name, e.g., \\mr 1:1–6:28
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "a", analysis )
                    link = convertToPageReference(analysis) if analysis else None
                    result += f'<a class="sectionCrossReferenceLink" href="{link}">{originalRef}</a>' if link else originalRef
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Returning {result + bracket!r}" )
            return result + bracket
    # end of createHTML5Files.createSectionCrossReference


    def writeHomePage() -> None:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "    Creating HTML5 home/index page…" )
        xw = MLWriter( 'index.html', WEBoutputFolder, 'HTML' )
        xw.setHumanReadable()
        xw.start( noAutoXML=True )
        xw.writeLineText( '<!DOCTYPE html>', noTextCheck=True )
        xw.writeLineOpen( 'html', htmlAttributes )
        writeHeader( xw, 'home' )
        writeFooter( xw )
        xw.writeLineClose( 'html' )
        xw.close()
    # end of createHTML5Files.writeHomePage


    def writeAboutPage() -> None:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "    Creating HTML5 about page…" )
        xw = MLWriter( 'about.html', WEBoutputFolder, 'HTML' )
        xw.setHumanReadable()
        xw.start( noAutoXML=True )
        xw.writeLineText( '<!DOCTYPE html>', noTextCheck=True )
        xw.writeLineOpen( 'html', htmlAttributes )
        writeHeader( xw, 'about' )
        for text in (BibleObject.getExportSetting( 'Description' ), BibleObject.getExportSetting( 'Copyright' )):
            if text: xw.writeLineOpenClose( 'p', BibleOrgSysGlobals.makeSafeXML( text ) )
        xw.writeLineOpenClose( 'p', 'These pages were created by the BibleWriter module of the Open Scriptures Bible Organisational System.' )
        writeFooter( xw )
        xw.writeLineClose( 'html' )
        xw.close()
    # end of createHTML5Files.writeAboutPage


    def writeHTML5Book( writerObject, BBB:BookCode, bkData, ourGlobals ) -> None:
        """
        Writes a book to the HTML5 writerObject.
        """

        def liveLocal( text ):
            """
            Return the line with live links to the local page.

            Replaces only the first reference.
            """
            text = showAngleBrackets( hideAngleBrackets( text ) ).replace( '\\ior ', '<span class="outlineReferenceRange">' ).replace( '\\ior*', '</span>' )
            match = re.search( '([1-9][0-9]{0,2}):([1-9][0-9]{0,2})', text )
            if match:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '0', repr(match.group(0)) )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '1', repr(match.group(1)) )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '2', repr(match.group(2)) )
                text = text.replace( match.group(0), f'<a class="CVReference" href="#C{match.group(1)}V{match.group(2)}">{match.group(0)}</a>' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(text) )
            return text
        # end of liveLocal


        writeHeader( writerObject, BBB )
        haveOpenSection = haveOpenParagraph = haveOpenListItem = haveOpenVerse = False
        haveOpenList = {}
        html5Globals['nextFootnoteIndex'] = html5Globals['nextEndnoteIndex'] = html5Globals['nextXRefIndex'] = 0
        html5Globals['footnoteHTML5'], html5Globals['endnoteHTML5'], html5Globals['xrefHTML5'] = [], [], []
        gotVP = None
        C, V = '-1', '-1' # So first/id line starts at -1:0

        # Links can be to any verse, so those that are only in a verse range (or only in parts like 4a and 4b) need an ID as well,
        #   but each ID can only be used once
        processedLines, usedIDs, idC = withPublishedVerseNumbers( bkData._processedLines ), set(), '-1'
        for processedBibleEntry in processedLines:
            if processedBibleEntry.getMarker() == 'c': idC = processedBibleEntry.getAdjustedText()
            elif processedBibleEntry.getMarker() == 'v': usedIDs.add( f'C{idC}V{processedBibleEntry.getAdjustedText()}' )

        for processedBibleEntry in processedLines: # Process internal Bible data lines
            marker, text, extras = processedBibleEntry.getMarker(), processedBibleEntry.getAdjustedText(), processedBibleEntry.getExtras()
            text, extras = removeMilestonesAndAttributes( text, extras )
            haveExtraFormatting = True if extras else False
            if text != processedBibleEntry.getCleanText(): haveExtraFormatting = True
            #if BBB=='MRK': vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "writeHTML5Book", marker, text )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toHTML5.writeHTML5Book: {BBB} {C}:{V} {marker}={repr(text)}" )
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker=='v=':
                continue # Just ignore added markers — not needed here
            if marker in USFM_PRECHAPTER_MARKERS:
                if BibleObject.doExtraChecking:
                    assert C=='-1' or marker=='rem' or marker.startswith('mte')
                if C in ('-1','0'): V = advancePrechapterV( V ) # (There can also be a rem line inside a chapter)

            # Markers usually only found in the introduction
            if marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('ie',): # Just ignore these lines
                ignoredMarkers.add( marker )
            elif marker in ('mt1','mt2','mt3','mt4', 'imt1','imt2','imt3','imt4',):
                if haveOpenParagraph:
                    logger.error( f"toHTML5: didn't expect {marker} field with paragraph still open at {BBB} {C}:{V}" )
                    writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                tClass = 'mainTitle' if marker in ('mt1','mt2','mt3','mt4',) else 'introductionMainTitle'
                if text or extras: writerObject.writeLineOpenClose( 'h1', formatHTMLVerseText( BBB, C, V, text, extras, ourGlobals ), ('class',tClass+marker[2]), noTextCheck=True ) # e.g., OET-LV Yō\\sup ʼēl\\sup*
            elif marker in ('is1','is2',):
                if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                #if not haveOpenParagraph:
                    #logger.warning( f"toHTML5: Have {marker} introduction section heading {text} outside a paragraph in {BBB}" )
                    #writerObject.writeLineOpen( 'p', ('class','unknownParagraph') ); haveOpenParagraph = True
                if text or extras: writerObject.writeLineOpenClose( 'h3', formatHTMLVerseText( BBB, C, V, text, extras, ourGlobals ), ('class','introductionSectionHeading'+marker[2]), noTextCheck=haveExtraFormatting )
            elif marker in ('ip','ipi','ipq','ipr', 'im','imi','imq', 'iq1','iq2','iq3', 'iex', ):
                if haveOpenParagraph:
                    logger.error( f"toHTML5: didn't expect {marker} field with paragraph still open at {BBB} {C}:{V}" )
                    writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                #if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                if not haveOpenSection:
                    writerObject.writeLineOpen( 'section', ('class','regularSection') ); haveOpenSection = True
                if text or extras:
                    writerObject.writeLineOpenClose( 'p', formatHTMLVerseText( BBB, C, V, text, extras, ourGlobals ), ('class',ipHTMLClassDict[marker]), noTextCheck=haveExtraFormatting )
                    #writerObject.writeLineText( formatHTMLVerseText( BBB, C, V, text, extras, ourGlobals ), noTextCheck=True )
            elif marker == 'iot':
                if haveOpenParagraph:
                    logger.error( f"toHTML5: didn't expect {marker} field with paragraph still open at {BBB} {C}:{V}" )
                    writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                #if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                if text: writerObject.writeLineOpenClose( 'h3', text, ('class','introductionOutlineTitle') )
            elif marker in ('io1','io2','io3','io4',):
                if BibleObject.doExtraChecking: assert not haveOpenParagraph
                #if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                if text: writerObject.writeLineOpenClose( 'p', liveLocal(text), ('class','introductionOutlineEntry'+marker[2]), noTextCheck=True )
            elif marker == 'ib':
                if BibleObject.doExtraChecking: assert not text and not extras
                writerObject.writeLineOpenClose( 'p', ' ', ('class','introductionBlankParagraph') )
            elif marker == 'periph':
                if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                if BibleOrgSysGlobals.debugFlag:
                    assert BBB in ('FRT','INT','BAK','OTH',)
                    assert text and not extras
                if text: writerObject.writeLineOpenClose( 'h2', liveLocal(text), ('class','peripheralContent'), noTextCheck=True ) # The title of the division, e.g., Preface
            elif marker in ('mte1','mte2', 'imte1','imte2',):
                if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                if text: writerObject.writeLineOpenClose( 'h1', text, ('class','endTitle'+marker[3]) )

            # Now markers in the main text
            elif marker == 'c':
                C, V = text, '0' # Verse IDs need this one, not any published chapter number
                haveChapterLabel = False
                if haveOpenVerse: writerObject.writeLineClose( 'span' ); haveOpenVerse = False
                if extras: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "toHTML5: have extras at c at",BBB,C)
                # What should we put in here — we don't need/want to display it, but it's a place to jump to
                writerObject.writeLineOpenClose( 'span', ' ', [('class','chapterStart'),('id','CS'+text)] )
            elif marker == 'cp': # ignore this for now… XXXXXXXXXXXXXXXXXXXXXXXXX
                ignoredMarkers.add( marker )
            elif marker == 'cl': # The label for this chapter (instead of the chapter number)
                if haveOpenVerse: writerObject.writeLineClose( 'span' ); haveOpenVerse = False
                if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                if text or extras:
                    writerObject.writeLineOpenClose( 'p', formatHTMLVerseText( BBB, C, V, text, extras, ourGlobals ), [('class','chapterLabel'),('id','CT'+C)], noTextCheck=True )
                    haveChapterLabel = True
            elif marker == 'c#':
                if haveChapterLabel: continue
                if extras: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "toHTML5: have extras at c# at",BBB,C)
                if not haveOpenParagraph:
                    #logger.warning( f"toHTML5: Have chapter number {text} outside a paragraph in {BBB} {C}:{V}" )
                    writerObject.writeLineOpen( 'p', ('class','unknownParagraph') ); haveOpenParagraph = True
                # Put verse 1 id here on the chapter number (since we don't output a v1 number)
                writerObject.writeLineOpenClose( 'span', text, [('class','chapterNumber'),('id','CT'+C)] )
                writerObject.writeLineOpenClose( 'span', '&nbsp;', ('class','chapterNumberPostspace') )
            elif marker == 'vp#': # This precedes a v field and has the verse number to be printed
                gotVP = text # Just remember it for now
            elif marker == 'v':
                if haveOpenVerse: writerObject.writeLineClose( 'span' ); haveOpenVerse = False
                V = text
                if gotVP: # this is the verse number to be published
                    text = gotVP
                    gotVP = None
                if not haveOpenParagraph:
                    logger.warning( f"toHTML5: Have verse number {text} outside a paragraph in {BBB} {C}:{V}" )
                writerObject.writeLineOpen( 'span', [('class','verse'),('id','C'+C+'V'+V)] ); haveOpenVerse = True
                for number in getVerseNumbersIn( V ):
                    if (verseID := f'C{C}V{number}') not in usedIDs:
                        usedIDs.add( verseID )
                        writerObject.writeLineOpenClose( 'span', '', ('id',verseID) )
                if text == '1': # Different treatment for verse 1
                    writerObject.writeLineOpenClose( 'span', ' ', ('class','verseOnePrespace') )
                    writerObject.writeLineOpenClose( 'span', text, ('class','verseOneNumber') )
                    writerObject.writeLineOpenClose( 'span', '&nbsp;', ('class','verseOnePostspace') )
                elif text: # not verse one and not blank
                    writerObject.writeLineOpenClose( 'span', ' ', ('class','verseNumberPrespace') )
                    writerObject.writeLineOpenClose( 'span', text, ('class','verseNumber') )
                    writerObject.writeLineOpenClose( 'span', '&nbsp;', ('class','verseNumberPostspace') )

            elif marker in ('ms1','ms2','ms3',):
                if haveOpenVerse: writerObject.writeLineClose( 'span' ); haveOpenVerse = False
                if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                if text: writerObject.writeLineOpenClose( 'h2', text, ('class','majorSectionHeading'+marker[2]) )
            elif marker in ('s1','s2','s3','s4',):
                if haveOpenVerse: writerObject.writeLineClose( 'span' ); haveOpenVerse = False
                if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                if marker == 's1':
                    if haveOpenSection: writerObject.writeLineClose( 'section' ); haveOpenSection = False
                    writerObject.writeLineOpen( 'section', ('class','regularSection') ); haveOpenSection = True
                if text or extras: writerObject.writeLineOpenClose( 'h3', formatHTMLVerseText( BBB, C, V, text, extras, ourGlobals ), ('class','sectionHeading'+marker[1]), noTextCheck=haveExtraFormatting )
            elif marker in ('r', 'sr', 'mr',):
                if BibleObject.doExtraChecking: assert not haveOpenVerse
                if haveOpenVerse: writerObject.writeLineClose( 'span' ); haveOpenVerse = False
                if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                if not haveOpenSection:
                    logger.warning( f"toHTML5: Have {marker} section reference {text} outside a section in {BBB} {C}:{V}" )
                    writerObject.writeLineOpen( 'section', ('class','regularSection') ); haveOpenSection = True

                if marker == 'r': rClass = 'sectionCrossReference'
                elif marker == 'sr': rClass = 'sectionReferenceRange'
                elif marker == 'mr': rClass = 'majorSectionReferenceRange'
                if text: writerObject.writeLineOpenClose( 'p', showAngleBrackets( createSectionCrossReference( hideAngleBrackets( text ), BBB ) ), ('class',rClass), noTextCheck=True )
            elif marker == 'd': # descriptive title or Hebrew subtitle
                if text or extras: writerObject.writeLineOpenClose( 'p', formatHTMLVerseText( BBB, C, V, text, extras, ourGlobals ), ('class','descriptiveTitle'), noTextCheck=haveExtraFormatting )
            elif marker == 'qa': # acrostic heading, e.g., in PSA 119
                if text or extras: writerObject.writeLineOpenClose( 'p', formatHTMLVerseText( BBB, C, V, text, extras, ourGlobals ), ('class','acrosticHeading'), noTextCheck=haveExtraFormatting )
            elif marker == 'cd': # chapter description
                if haveOpenVerse: writerObject.writeLineClose( 'span' ); haveOpenVerse = False
                if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                if text or extras: writerObject.writeLineOpenClose( 'p', formatHTMLVerseText( BBB, C, V, text, extras, ourGlobals ), ('class','chapterDescription'), noTextCheck=True )
            elif marker == 'sp': # speaker
                if text or extras: writerObject.writeLineOpenClose( 'p', formatHTMLVerseText( BBB, C, V, text, extras, ourGlobals ), ('class','speaker'), noTextCheck=True )
            elif marker in ('p','po','m','pmo','pm','pmc','pmr','pi1','pi2','pi3','mi1','mi2','mi3','cls','pc','pr','ph1','ph2','ph3','lit',) \
            or marker in ('q1','q2','q3','q4','qr','qc','qd','qm1','qm2','qm3',):
                if haveOpenListItem: writerObject.writeLineClose( 'span' ); haveOpenListItem = False
                if haveOpenList:
                    for lx in ('4','3','2','1',): # Close any open lists
                        if lx in haveOpenList and haveOpenList[lx]: writerObject.writeLineClose( 'p' ); del haveOpenList[lx]
                if haveOpenVerse: writerObject.writeLineClose( 'span' ); haveOpenVerse = False
                if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                writerObject.writeLineOpen( 'p', ('class',pqHTMLClassDict[marker]) ); haveOpenParagraph = True
                if text and BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
            elif marker in ('li1','li2','li3','li4','ili1','ili2'):
                if marker.startswith('li'): m, pClass, iClass = marker[2], 'list'+marker[2], 'listItem'+marker[2]
                else: m, pClass, iClass = marker[3], 'introductionList'+marker[3], 'introductionListItem'+marker[3]
                if not haveOpenList or m not in haveOpenList or not haveOpenList[m]:
                    writerObject.writeLineOpen( 'p', ('class',pClass) ); haveOpenList[m] = True
                if marker.startswith('li'):
                    if BibleObject.doExtraChecking: assert not text
                    writerObject.writeLineOpen( 'span', ('class',iClass) ); haveOpenListItem = True
                elif text: writerObject.writeLineOpenClose( 'span', formatHTMLVerseText( BBB, C, V, text, extras, ourGlobals ), ('class',iClass) )
            elif marker == 'b':
                if haveOpenVerse: writerObject.writeLineClose( 'span' ); haveOpenVerse = False
                if haveOpenParagraph: writerObject.writeLineClose( 'p' ); haveOpenParagraph = False
                if BibleObject.doExtraChecking: assert not text and not extras
                writerObject.writeLineOpenClose( 'p', ' ', ('class','blankParagraph') )

            # Character markers
            elif marker in ('v~','XXXp~',):
                #if BibleOrgSysGlobals.debugFlag and marker=='v~': assert haveOpenVerse
                if not haveOpenParagraph:
                    logger.warning( f"toHTML5: Have verse text {text} outside a paragraph in {BBB} {C}:{V}" )
                    writerObject.writeLineOpen( 'p', ('class','unknownParagraph') ); haveOpenParagraph = True
                if not haveOpenVerse:
                    writerObject.writeLineOpen( 'span', ('class','verse') ); haveOpenVerse = True
                if text or extras:
                    writerObject.writeLineOpenClose( 'span', formatHTMLVerseText( BBB, C, V, text, extras, ourGlobals ), ('class','verseText'), noTextCheck=True )

            elif marker in ('nb','cl¤','vp#',): # These are the markers that we can safely ignore for this export
                if BibleOrgSysGlobals.debugFlag and marker=='nb': assert not text and not extras
                ignoredMarkers.add( marker )
            else:
                if text:
                    logger.critical( f"toHTML5: {BibleObject.abbreviation} lost text in {marker} field in {BBB} {C}:{V} {text!r}" )
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                if extras:
                    logger.critical( f"toHTML5: {BibleObject.abbreviation} lost extras in {marker} field in {BBB} {C}:{V}" )
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                unhandledMarkers.add( marker )
            if extras and marker not in ('v~','XXXp~','s1','s2','s3','s4','d','qa','sp','cl','cd', 'ip','ipi','ipq','ipr', 'im','imi','imq', 'iq1','iq2','iq3', 'iex',):
                logger.critical( f"toHTML5: extras not handled for {marker} at {BBB} {C}:{V}" )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

        if haveOpenListItem: writerObject.writeLineClose( 'span' ); haveOpenListItem = False
        if haveOpenList:
            for lx in ('4','3','2','1',): # Close any open lists
                if lx in haveOpenList and haveOpenList[lx]: writerObject.writeLineClose( 'p' ); del haveOpenList[lx]
        if haveOpenVerse: writerObject.writeLineClose( 'span' )
        if haveOpenParagraph: writerObject.writeLineClose( 'p' )
        if haveOpenSection: writerObject.writeLineClose( 'section' )
        writeEndNotes( writerObject, ourGlobals )
        writeFooter( writerObject )
    # end of createHTML5Files.writeHTML5Book


    # Set-up our Bible reference system
    if 'PublicationCode' not in controlDict or controlDict['PublicationCode'] == 'GENERIC':
        BOS = BibleObject.genericBOS
        BRL = BibleObject.genericBRL
    else:
        BOS = BibleOrganisationalSystem( controlDict['PublicationCode'] )
        BRL = BibleReferenceList( BOS, BibleObject=None )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to HTML5 format…" )
    suffix = controlDict['HTML5Suffix'] if 'HTML5Suffix' in controlDict else 'html'
    filenameDict = {}
    for BBB in BibleObject.books: # Make a list of filenames
        try: filename = controlDict['HTML5OutputFilenameTemplate'].replace('__BOOKCODE__',BBB ).replace('__SUFFIX__',suffix)
        except KeyError: filename = BBB + '.html'
        filenameDict[BBB] = BibleOrgSysGlobals.makeSafeFilename( filename.replace( ' ', '_' ) )

    figureFinder = FigureFinder( BibleObject, 'toHTML5' )
    figures = { figureText:getFigureHTML( figureFinder.getFigure( figureText ) ) for figureText in getAllFigureTexts( BibleObject ) }
    figureFinder.copyFiles( os.path.join( WEBoutputFolder, 'images' ) )
    figureFinder.reportMissing()

    try:
        import bible_organisational_system
        if hasattr(bible_organisational_system, 'exportToHtml5'):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint('Normal', DEBUGGING_THIS_MODULE, "  toHTML5: Using Rust bible_organisational_system for parallel HTML5 export...")
            book_names_dict = {bkData.BBB: bkData.getAssumedBookNames()[0] for bkData in BibleObject}
            today_str = datetime.today().strftime("%d-%b-%Y")
            ignored, unhandled = bible_organisational_system.exportToHtml5(
                BibleObject.books,
                str(WEBoutputFolder),
                BibleObject.name if BibleObject.name else 'Unknown',
                BibleObject.getBookList(),
                book_names_dict,
                filenameDict,
                controlDict,
                BW_PROGRAM_NAME,
                BW_PROGRAM_VERSION,
                today_str,
                createSectionCrossReference,
                figures
            )
            ignoredMarkers.update(ignored)
            unhandledMarkers.update(unhandled)
            if htmlAttributes: # Rust writes a plain <html> element
                htmlElement = f"<html {' '.join( f'{name}=\"{value}\"' for name,value in htmlAttributes )}>"
                for filename in filenameDict.values():
                    filepath = os.path.join( WEBoutputFolder, filename )
                    if not os.path.isfile( filepath ): continue # e.g., if that book failed
                    with open( filepath, 'rt', encoding='utf-8', newline='' ) as htmlFile: htmlText = htmlFile.read()
                    with open( filepath, 'wt', encoding='utf-8', newline='' ) as htmlFile: htmlFile.write( htmlText.replace( '<html>', htmlElement, 1 ) )
            writeHomePage()
            writeAboutPage()
            if ignoredMarkers:
                logger.info( f"toHTML5: Ignored markers were {ignoredMarkers}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored toHTML5 markers were {ignoredMarkers}" )
            if unhandledMarkers:
                logger.warning( f"toHTML5: Unhandled markers were {unhandledMarkers}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toHTML5 markers were {unhandledMarkers}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping HTML5 files…" )
            zipWebsite( WEBoutputFolder, os.path.join( outputFolderpath, 'AllWebFiles.zip' ) )
            if validationSchema:
                last_bbb = list(BibleObject.books.keys())[-1]
                xw = MLWriter( filenameDict[last_bbb], WEBoutputFolder, 'HTML' )
                validationResult = xw.validate( validationSchema )
            if BibleOrgSysGlobals.maxProcesses > 1:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toHTML5 finished successfully." )
            if validationSchema: return validationResult
            return True
    except ImportError:
        pass

    html5Globals = { 'figures':figures }
    if 'HTML5Files' not in controlDict or controlDict['HTML5Files']=='byBook':
        for BBB,bookData in BibleObject.books.items(): # Now export the books
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Exporting {BBB} to HTML5 format…" )
            xw = MLWriter( filenameDict[BBB], WEBoutputFolder, 'HTML' )
            xw.setHumanReadable()
            xw.start( noAutoXML=True )
            xw.writeLineText( '<!DOCTYPE html>', noTextCheck=True )
            xw.writeLineOpen( 'html', htmlAttributes )
            if BibleOrgSysGlobals.debugFlag: writeHTML5Book( xw, BBB, bookData, html5Globals ) # Halts on errors
            else:
                try: writeHTML5Book( xw, BBB, bookData, html5Globals )
                except Exception as err:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE,
                        f'BibleWriter.toHTML5: Unexpected {err} with {BBB}: {traceback.format_exc()})' )
                    logger.error( f"toHTML5: Oops, creating {BBB} failed with {err}!" )
            xw.writeLineClose( 'html' )
            xw.close()
        writeHomePage()
        writeAboutPage()
    elif BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here" # not done yet

    if ignoredMarkers:
        logger.info( f"toHTML5: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored toHTML5 markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logger.warning( f"toHTML5: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toHTML5 markers were {unhandledMarkers}" )

    # Now create a zipped collection
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping HTML5 files…" )
    zipWebsite( WEBoutputFolder, os.path.join( outputFolderpath, 'AllWebFiles.zip' ) )

    if validationSchema: validationResult = xw.validate( validationSchema ) # Returns a 3-tuple: intCode, logString, errorLogString
    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toHTML5 finished successfully." )
    if validationSchema: return validationResult # Returns a 3-tuple: intCode, logString, errorLogString
    return True
# end of HTML5Bible.createHTML5Files
