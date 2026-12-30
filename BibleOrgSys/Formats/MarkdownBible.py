#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# MarkdownBible.py
#
# Module exporting a Bible as Markdown files
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for exporting a Bible as (GFM) Markdown files.

    createMarkdownFiles( BibleObject, outputFolderpath:Path, forObsidian:bool=False )

With forObsidian, writes a folder of linked notes which can be copied into (or opened as) an Obsidian vault:
    WEB.md                      The index, with links to the books
    01 Genesis/Genesis.md       Any introduction, and links to the chapters
    01 Genesis/Genesis 1.md     One note for each chapter, with its footnotes and cross-references at the end
Each verse has its own (level 6) heading, so it can be linked to or embedded,
    e.g., [[Genesis 1#3]] or ![[Genesis 1#3]] (See https://help.obsidian.md/links)

The code was moved here from BibleWriter.py in December 2026.

CHANGELOG:
    2026-12-31 Escape any angle brackets in the text, e.g., <dust/dirt>, so that the words are displayed
"""
from pathlib import Path
import logging
import os
import re
import unicodedata
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint, dPrint
from BibleOrgSys.Internals.ExportFigures import FigureFinder
from BibleOrgSys.Internals.ExportHelpers import getPublishedChapterNumber
from BibleOrgSys.Internals.InlineMarkup import USFM_OPTIONAL_LINE_BREAK_RE, removeMilestonesAndAttributes, advancePrechapterV
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BookCode import BookCode
from bible_organisational_system import withPublishedVerseNumbers
import usfm_markers_py
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_PRECHAPTER_MARKERS


LAST_MODIFIED_DATE = '2026-12-31' # by Claude for RJH
SHORT_PROGRAM_NAME = "MarkdownBible"
PROGRAM_NAME = "Markdown Bible exporter"
PROGRAM_VERSION = '0.08'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


logger = logging.getLogger( SHORT_PROGRAM_NAME )


# Characters which might be taken as formatting (or as an Obsidian tag) if they're in the text,
#   are replaced by single private-use characters while we work on the text (so that the indexes of any notes are still correct)
MD_SPECIAL_CHARACTERS = '*_`~$#<>[]' # including [[ ]] which are used in some Greek texts but would be a link in Obsidian
MD_PROTECT_TABLE = { ord(char):0xE100+n for n,char in enumerate( MD_SPECIAL_CHARACTERS ) }
MD_RESTORE_TABLE = { 0xE100+n:f'&#{ord(char)};' for n,char in enumerate( MD_SPECIAL_CHARACTERS ) }
MD_EMPHASIS_PROTECT_TABLE = { ord(char):MD_PROTECT_TABLE[ord(char)] for char in '*_' }
USFM_CLOSING_MARKER_RE = re.compile( r'(\\\+?[a-z\d-]+\*)' )

def protectSpecialCharacters( text:str ) -> str:
    """
    Protect any special characters in the text except for the asterisks in USFM closing markers, e.g., \\nd*
    """
    return ''.join( bit if n%2 else bit.translate( MD_PROTECT_TABLE ) for n,bit in enumerate( USFM_CLOSING_MARKER_RE.split( text ) ) )
# end of MarkdownBible.protectSpecialCharacters

def protectEmphasisCharacters( text:str ) -> str:
    """
    Only protect any asterisks (except for the ones in USFM closing markers) and underscores in the text.
    """
    return ''.join( bit if n%2 else bit.translate( MD_EMPHASIS_PROTECT_TABLE ) for n,bit in enumerate( USFM_CLOSING_MARKER_RE.split( text ) ) )
# end of MarkdownBible.protectEmphasisCharacters

MD_ANGLE_BRACKETS_PROTECT_TABLE = { ord(char):MD_PROTECT_TABLE[ord(char)] for char in '<>' }
def protectAngleBrackets( text:str ) -> str:
    """
    Protect any angle brackets in the text, e.g., <dust/dirt>, because otherwise they're taken for an HTML tag and aren't displayed.
    """
    return text.translate( MD_ANGLE_BRACKETS_PROTECT_TABLE ) if '<' in text or '>' in text else text
# end of MarkdownBible.protectAngleBrackets


# Emphasis is marked with single private-use characters while we work on the text, and then converted by formatEmphasis
ITALIC_OPEN, ITALIC_CLOSE, BOLD_OPEN, BOLD_CLOSE = '\uE1F0', '\uE1F1', '\uE1F2', '\uE1F3'
EMPHASIS_CHARACTERS = ITALIC_OPEN + ITALIC_CLOSE + BOLD_OPEN + BOLD_CLOSE
EMPHASIS_RUN_RE = re.compile( f'[{EMPHASIS_CHARACTERS}]+' )
EMPHASIS_CODES = { ITALIC_OPEN:('*','<em>'), ITALIC_CLOSE:('*','</em>'), BOLD_OPEN:('**','<strong>'), BOLD_CLOSE:('**','</strong>') }
PROTECTED_ASTERISK, PROTECTED_UNDERSCORE = chr( MD_PROTECT_TABLE[ord('*')] ), chr( MD_PROTECT_TABLE[ord('_')] )
PROTECTED_LESS_THAN, PROTECTED_GREATER_THAN = chr( MD_PROTECT_TABLE[ord('<')] ), chr( MD_PROTECT_TABLE[ord('>')] )

def formatEmphasis( text:str ) -> str:
    """
    Convert our private-use emphasis characters to Markdown.

    Uses asterisks because underscores don't work next to letters or numbers.
    But even asterisks only work if they're next to the right sort of character, e.g., not in word*(added)*
        (See https://spec.commonmark.org/0.31.2/#emphasis-and-strong-emphasis), so uses HTML for the others.
    """
    if not EMPHASIS_RUN_RE.search( text ): return text

    # Remove any emphasis inside the same emphasis, and any unmatched characters
    pieces, depths = [], { ITALIC_OPEN:0, BOLD_OPEN:0 }
    for char in text:
        if char in depths:
            depths[char] += 1
            if depths[char] > 1: continue
        elif char in (ITALIC_CLOSE,BOLD_CLOSE):
            openChar = ITALIC_OPEN if char==ITALIC_CLOSE else BOLD_OPEN
            if depths[openChar] == 0: continue
            depths[openChar] -= 1
            if depths[openChar] > 0: continue
        pieces.append( char )
    text = ''.join( pieces )
    for openChar,closeChar in ((ITALIC_OPEN,ITALIC_CLOSE), (BOLD_OPEN,BOLD_CLOSE)):
        if depths[openChar]: text = f'{text.rstrip()}{closeChar}' # It was never closed

    # Move spaces outside the emphasis, remove any that's now empty, and join any that's adjacent
    lastText = None
    while text != lastText:
        lastText = text
        text = re.sub( f'([{ITALIC_OPEN}{BOLD_OPEN}]+)(\\s+)', r'\2\1', text )
        text = re.sub( f'(\\s+)([{ITALIC_CLOSE}{BOLD_CLOSE}]+)', r'\2\1', text )
        for openChar,closeChar in ((ITALIC_OPEN,ITALIC_CLOSE), (BOLD_OPEN,BOLD_CLOSE)):
            text = text.replace( openChar+closeChar, '' ).replace( closeChar+openChar, '' )

    # Find which ones can't use asterisks
    def isPunctuation( char:str ) -> bool: return unicodedata.category( char )[0] in 'PS' or unicodedata.category( char ) == 'Co' # including our protected characters
    runs = list( EMPHASIS_RUN_RE.finditer( text ) )
    runNumbers = { index:n for n,run in enumerate( runs ) for index in range( run.start(), run.end() ) }
    partners, openIndexes = {}, {}
    for index in runNumbers:
        char = text[index]
        if char in (ITALIC_OPEN,BOLD_OPEN): openIndexes[char] = index
        else:
            openIndex = openIndexes[ITALIC_OPEN if char==ITALIC_CLOSE else BOLD_OPEN]
            partners[index], partners[openIndex] = openIndex, index
    HTMLRuns = set()
    for n,run in enumerate( runs ):
        beforeChar, afterChar = text[run.start()-1:run.start()] or ' ', text[run.end():run.end()+1] or ' '
        isAllOpen, isAllClose = not run.group().strip( ITALIC_OPEN+BOLD_OPEN ), not run.group().strip( ITALIC_CLOSE+BOLD_CLOSE )
        if isAllClose: beforeChar, afterChar = afterChar, beforeChar # The rules are the mirror image
        if not (isAllOpen or isAllClose) \
        or isPunctuation( afterChar ) and not beforeChar.isspace() and not isPunctuation( beforeChar ):
            HTMLRuns.add( n )
    checkRuns = list( HTMLRuns )
    while checkRuns: # Both ends (and everything next to them) must be the same type
        run = runs[checkRuns.pop()]
        for index in range( run.start(), run.end() ):
            partnerRun = runNumbers[partners[index]]
            if partnerRun not in HTMLRuns: HTMLRuns.add( partnerRun ); checkRuns.append( partnerRun )

    return ''.join( EMPHASIS_CODES[char][1 if runNumbers[index] in HTMLRuns else 0] if index in runNumbers else char for index,char in enumerate( text ) )
# end of MarkdownBible.formatEmphasis


def escapeEmphasisCharacters( text:str ) -> str:
    """
    Escape any protected asterisks, underscores, and angle brackets,
        except for underscores inside a word which are always taken literally.
    """
    text = re.sub( f'(?<=[^\\W_]){PROTECTED_UNDERSCORE}+(?=[^\\W_])', lambda match: '_'*len(match.group()), text )
    return text.replace( PROTECTED_UNDERSCORE, r'\_' ).replace( PROTECTED_ASTERISK, r'\*' ) \
                .replace( PROTECTED_LESS_THAN, '&lt;' ).replace( PROTECTED_GREATER_THAN, '&gt;' )
# end of MarkdownBible.escapeEmphasisCharacters


def createMarkdownFiles( BibleObject, outputFolderpath:Path, forObsidian:bool=False ) -> bool:
    """
    Write the Bible data out into GFM markdown format.
        The format varies, depending on whether or not there are paragraph markers in the text.

    Called by BibleWriter.toMarkdown (which does the set-up).
    """
    ignoredMarkers = set()

    # USFM character markers (which can also be nested, e.g., \\+nd) and their Markdown (with some inline HTML)
    MD_CHARACTER_MARKERS = {
        # Special text
        'add':(ITALIC_OPEN,ITALIC_CLOSE), 'addpn':(ITALIC_OPEN,ITALIC_CLOSE), 'bk':(ITALIC_OPEN,ITALIC_CLOSE), 'dc':('',''), 'iqt':(ITALIC_OPEN,ITALIC_CLOSE), 'ior':('[',']'),
        'k':('',''), 'nd':('',''), 'ord':('<sup>','</sup>'), 'pn':('',''), 'png':('',''), 'qt':('',''), 'rq':('',''),
        'sig':('',''), 'sls':('',''), 'tl':(ITALIC_OPEN,ITALIC_CLOSE), 'wl':(ITALIC_OPEN,ITALIC_CLOSE), 'ta':('',''), 'pl':(BOLD_OPEN,BOLD_CLOSE), 'wj':('',''), 'qs':('',''), 'qac':('',''),
        'ca':('(',')'), 'va':('(',')'),
        'litl':('',''), 'lik':('',''), 'liv':('',''), 'liv1':('',''), 'liv2':('',''), 'liv3':('',''),
        # Character styling
        'bd':(BOLD_OPEN,BOLD_CLOSE), 'bdit':(BOLD_OPEN+ITALIC_OPEN,ITALIC_CLOSE+BOLD_CLOSE), 'it':(ITALIC_OPEN,ITALIC_CLOSE), 'em':(ITALIC_OPEN,ITALIC_CLOSE), 'no':('',''), 'sc':('',''), 'sup':('<sup>','</sup>'),
        # Words, links, and indexes (any attributes are removed first)
        'w':(ITALIC_OPEN,ITALIC_CLOSE), 'wg':('',''), 'wh':('',''), 'wa':('',''), 'rb':('',''), 'pro':('',''), 'jmp':('',''), 'ndx':('',''), 'xt':('',''),
        # Inside notes
        'fv':('',''), 'fp':(' ',''), 'fw':('',''), 'fdc':('',''), 'xq':(ITALIC_OPEN,ITALIC_CLOSE), 'xk':('',''), 'xta':('',''), 'xot':('',''), 'xnt':('',''), 'xdc':('',''),
        }
    MD_ATTRIBUTES_RE = re.compile( r'\|[^\\|]*(?=\\\+?(?:w|wg|wh|wa|rb|jmp|xt|ref)\*)' ) # e.g., the |strong="H1234" in \\w word|strong="H1234"\\w*
    MD_TABLE_CELL_RE = re.compile( r'\\t[hc]([rc]?)\d+(?:-\d+)? ?' ) # e.g., \\th1, \\tcr2, \\tc1-2
    MD_TABLE_CELL_SEPARATOR = '\x1f' # Followed by the cell alignment (l, c, or r)

    def __formatMarkdownCharacterMarkers( text:str ) -> str:
        """
        Convert any USFM character markers (including nested ones) to Markdown.
        """
        if not forObsidian and ('*' in text or '_' in text):
            text = protectEmphasisCharacters( text )
        if '\\' not in text and not EMPHASIS_RUN_RE.search( text ): return text if forObsidian else escapeEmphasisCharacters( text )
        text = MD_ATTRIBUTES_RE.sub( '', text )
        for marker,(openMD,closeMD) in MD_CHARACTER_MARKERS.items():
            if f'\\{marker}' in text or f'\\+{marker}' in text:
                text = text.replace( f'\\{marker} ', openMD ).replace( f'\\+{marker} ', openMD ) \
                            .replace( f'\\{marker}*', closeMD ).replace( f'\\+{marker}*', closeMD )
        text = formatEmphasis( text )
        return text if forObsidian else escapeEmphasisCharacters( text )
    # end of __formatMarkdownCharacterMarkers

    def __formatMarkdownVerseText( BBB:BookCode, C:str, V:str, givenText:str, extras ):
        """
        Format character codes within the text into Markdown
        """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"__formatMarkdownVerseText( {repr(givenText)}, {len(extras)}, {ourGlobals.keys()} )" )
        if BibleObject.doExtraChecking: assert givenText or extras

        def handleExtras( text, extras ):
            """
            Returns the MD text with footnotes and xrefs processed.
            It also accumulates MD in ourGlobals for the end notes.
            """
            def escapeAngleBrackets( noteText:str ) -> str:
                """ Otherwise something like <the> is taken for an HTML tag and isn't displayed. """
                if forObsidian: return protectSpecialCharacters( noteText )
                return protectEmphasisCharacters( noteText ).replace( '<', '&lt;' ).replace( '>', '&gt;' )
            # end of escapeAngleBrackets


            def getOrigin( originText:str ) -> str:
                """ Format a note origin (e.g., from \\fr 4:18 or \\xo 4:18:) for the start of the note. """
                originText = originText.strip()
                if originText and originText[-1] in (':','.'): originText = originText[:-1]
                return f'**{originText}** ' if originText else ''
            # end of getOrigin


            def processNote( rawFootnoteContents:str, noteType:str ) -> str:
                """
                Return the GFM footnote reference for the processed footnote or endnote,
                    e.g., [^fn1]
                and save the note (to be written at the end of the book), e.g.,
                    [^fn1]: **1:20** Su ka kaluwasan te Nawumi ‘keupianan.’

                NOTE: The first parameter here already has the /f or (/fe) and /f* (or /fe*) removed, e.g.,
                    + \\fr 1:20 \\ft Su ka kaluwasan te Nawumi ‘keupianan.’ (Backslashes are shown doubled here)
                """
                assert noteType in ('footnote','endnote',)
                markerList = usfm_markers_py.get_marker_list_from_text( rawFootnoteContents, include_initial_text=True )
                origin = fnText = closeMD = ''
                if markerList: # We found some internal footnote markers
                    for marker, ixBS, nextSignificantChar, fullMarkerText, context, ixEnd, txt in markerList:
                        if marker is None: # just a caller
                            pass
                        elif marker == 'fr':
                            origin = txt
                        elif marker in ('ft','fk','fq','fqa','fl'): # These continue until the next one
                            if closeMD: # Close the previous keyword or quotation (before any trailing space)
                                stripped = fnText.rstrip()
                                fnText = stripped + closeMD + fnText[len(stripped):]
                            openMD, closeMD = {'fk':(BOLD_OPEN,BOLD_CLOSE), 'fq':(ITALIC_OPEN,ITALIC_CLOSE), 'fqa':(ITALIC_OPEN,ITALIC_CLOSE), 'fl':(BOLD_OPEN,BOLD_CLOSE)}.get( marker, ('','') )
                            if txt.strip(): fnText += openMD + txt
                            else: fnText += txt; closeMD = ''
                        elif marker in MD_CHARACTER_MARKERS:
                            fnText += MD_CHARACTER_MARKERS[marker][1 if fullMarkerText.endswith('*') else 0] + txt
                        else:
                            logger.error( f"formatMarkdownVerseText.processNote didn't handle {BBB} {C}:{V} {noteType} marker: {marker}" )
                            fnText += txt
                    if closeMD: fnText = fnText.rstrip() + closeMD
                else: # no internal markers found
                    bits = rawFootnoteContents.split( ' ', 1 )
                    fnText = bits[1] if len(bits)==2 else rawFootnoteContents # assume the caller is the first bit
                fnText = formatEmphasis( ' '.join( fnText.split() ) )
                if not forObsidian: fnText = escapeEmphasisCharacters( fnText )
                if not fnText: return '' # Nothing to show

                noteIndexKey = 'nextFootnoteIndex' if noteType=='footnote' else 'nextEndnoteIndex'
                ourGlobals[noteIndexKey] += 1
                label = f"{'fn' if noteType=='footnote' else 'en'}{ourGlobals[noteIndexKey]}"
                ourGlobals['noteDefinitions'].append( f"[^{label}]: {getOrigin( origin )}{fnText}" )
                return f'[^{label}]'
            # end of __formatMarkdownVerseText.processNote


            def processXRef( MDxref:str ) -> str:
                """
                Return the GFM footnote reference for the processed cross-reference (xref),
                    e.g., [^xr1]
                and save the note (to be written at the end of the book), e.g.,
                    [^xr1]: **2:2** Lib 19:9-10; Diy 24:19.

                NOTE: The parameter here already has the /x and /x* removed, e.g.,
                    - \\xo 2:2: \\xt Lib 19:9-10; Diy 24:19.\\xt* (Backslashes are shown doubled here)
                """
                markerList = usfm_markers_py.get_marker_list_from_text( MDxref, include_initial_text=True )
                origin = xrefText = ''
                if markerList:
                    for marker, ixBS, nextSignificantChar, fullMarkerText, context, ixEnd, txt in markerList:
                        if marker is None: # just a caller
                            pass
                        elif marker == 'xo':
                            if origin: xrefText += txt # Later ones are sub-labels
                            else: origin = txt
                        elif marker == 'xt':
                            xrefText += txt
                        elif marker in MD_CHARACTER_MARKERS:
                            xrefText += MD_CHARACTER_MARKERS[marker][1 if fullMarkerText.endswith('*') else 0] + txt
                        else:
                            logger.error( f"formatMarkdownVerseText.processXRef didn't handle {BBB} {C}:{V} xref marker: {marker}" )
                            xrefText += txt
                else: # there's no USFM markers at all in the xref — presumably a caller and then straight text
                    if MDxref.startswith('+ ') or MDxref.startswith('- '):
                        xrefText = MDxref[2:]
                    else: # don't really know what it is — assume it's all just text
                        xrefText = MDxref
                xrefText = formatEmphasis( ' '.join( xrefText.split() ) )
                if not forObsidian: xrefText = escapeEmphasisCharacters( xrefText )
                if not xrefText: return '' # Nothing to show

                ourGlobals['nextXRefIndex'] += 1
                label = f"xr{ourGlobals['nextXRefIndex']}"
                ourGlobals['noteDefinitions'].append( f"[^{label}]: {getOrigin( origin or f'{C}:{V}' )}{xrefText}" )
                return f'[^{label}]'
            # end of __formatMarkdownVerseText.processXRef


            def processFigure( MDfigure ) -> str:
                """
                Return the MD for the processed figure:
                    the picture with its caption if we have the file (or if it's on the web),
                    otherwise we just show any caption as a footnote.

                NOTE: The parameter here already has the /fig and /fig* removed.
                """
                figure = figureFinder.getFigure( MDfigure )
                if figure.filepath:
                    address = f'images/{figure.outputFilename}'
                elif re.match( r'https?://', figure.source, re.IGNORECASE ):
                    address = re.sub( r'[\s()<>\\]', lambda match: f'%{ord(match.group()):02X}', figure.source )
                else: return processNote( escapeAngleBrackets( figure.getUSFMNote( C, V ) ), 'footnote' ) if figure.caption else ''
                if forObsidian and figure.filepath: pictureMD = f'![[{figure.outputFilename}]]' # Obsidian finds it by its name
                else:
                    description = figure.alternativeText.replace( '[', '(' ).replace( ']', ')' )
                    pictureMD = f'![{escapeAngleBrackets( description )}]({address})'
                caption = escapeAngleBrackets( figure.captionLine )
                return f' {pictureMD} {ITALIC_OPEN}{caption}{ITALIC_CLOSE} ' if caption else f' {pictureMD} '
            # end of __formatMarkdownVerseText.processFigure


            adjText = text
            if extras:
                offset = 0
                for extra in extras or (): # do any footnotes and cross-references
                    extraType, extraIndex, extraText, cleanExtraText = extra
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C}:{V} Text={extraIndex!r} eT={text}, eI={extraType}, eText={extraText!r}" )
                    adjIndex = extraIndex - offset
                    lenT = len( adjText )
                    if adjIndex > lenT: # This can happen if we have verse/space/notes at end (and the space was deleted after the note was separated off)
                        logger.warning( f"formatMarkdownVerseText: Space before note at end of verse in {BBB} {C}:{V} has been lost" )
                        # No need to adjust adjIndex because the code below still works
                    elif adjIndex<0 or adjIndex>lenT: # The extras don't appear to fit correctly inside the text
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"formatMarkdownVerseText: Extras don't fit inside verse at {BBB} {C}:{V}: eI={extraIndex} o={offset} len={len(text)} aI={adjIndex}" )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Verse={text!r}" )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Extras={extras!r}" )
                    #assert 0 <= adjIndex <= len(verse)
                    #adjText = checkText( extraText, checkLeftovers=False ) # do any general character formatting
                    #if adjText!=extraText: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"processXRefsAndFootnotes: {extraType}@{extraIndex}-{offset}={adjIndex} {extraText!r} now {adjText!r}" )
                    if extraType == 'fn':
                        extra = processNote( escapeAngleBrackets( extraText ), 'footnote' )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "fn got", extra )
                    elif extraType == 'en':
                        extra = processNote( escapeAngleBrackets( extraText ), 'endnote' )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "en got", extra )
                    elif extraType == 'xr':
                        extra = processXRef( escapeAngleBrackets( extraText ) )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "xr got", extra )
                    elif extraType == 'fig':
                        extra = processFigure( extraText )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "fig got", extra )
                    elif extraType == 'str':
                        extra = ''
                    elif extraType == 'sem':
                        extra = ''
                    elif extraType == 'vp':
                        extra = '' # Already handled by withPublishedVerseNumbers
                    elif extraType == 'ww':
                        extra = '' # temp
                    else:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"__formatMarkdownVerseText.handleExtras: Unexpected {extraType=}" )
                        extra = f"--UNKNOWN {extraType} EXTRA--"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "was", verse )
                    if extra:
                        adjText = adjText[:adjIndex] + str(extra) + adjText[adjIndex:]
                        offset -= len( extra )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "now", verse )
            return adjText
        # end of __formatMarkdownVerseText.handleExtras


        # __formatMarkdownVerseText main code
        text = handleExtras( givenText if forObsidian else protectAngleBrackets( givenText ), extras )
        if '//' in text: text = USFM_OPTIONAL_LINE_BREAK_RE.sub( ' ', text )

        text = __formatMarkdownCharacterMarkers( text )
        text = MD_TABLE_CELL_RE.sub( lambda match: MD_TABLE_CELL_SEPARATOR + (match.group(1) or 'l'), text ) # Split up by __formatTableRow

        checkText = re.sub( r'</?(?:sup|em|strong)>|\\(?=[*_])', '', text )
        if '\\' in checkText or '<' in checkText or '>' in checkText:
            logger.error( f"formatMarkdownVerseText programming error: unprocessed code in {C!r} from {V!r} at {text} {givenText}:{BBB}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"formatMarkdownVerseText: unprocessed code in {C!r} from {V!r} at {text} {givenText}:{BBB}" )
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
        return text
    # end of __formatMarkdownVerseText


    def __formatTableRow( BBB:BookCode, C:str, V:str, entries, entryIndex:int, isHeader:bool, protectText:bool=False ) -> tuple[str,str,int]:
        """
        Make a GFM table row from the tr entry at the index, including any verses that start inside the row, e.g., \\tr \\tc1 \\v 7 One \\tc2 Two.

        A verse after the last row (without a paragraph marker) isn't part of the table,
            so we only include verses if there's an empty cell for them, or if there's another cell or row after them.

        Returns the row (plus the line under it if it's the header), the last verse number, and the index of the entry after the row.
        """
        def getText( entry ) -> str:
            adjText, extras = removeMilestonesAndAttributes( entry.getAdjustedText() or '', entry.getExtras() )
            return __formatMarkdownVerseText( BBB, C, V, protectSpecialCharacters( adjText ) if protectText else adjText, extras )
        # end of __formatTableRow.getText

        verseEntries = []
        rowText = entries[entryIndex].getAdjustedText() or ''
        includeVerses = re.search( MD_TABLE_CELL_RE.pattern + r'\s*$', rowText ) is not None
        nextIndex = entryIndex + 1
        for laterIndex in range( entryIndex+1, len(entries) ):
            entry = entries[laterIndex]
            marker = entry.getMarker()
            if marker.startswith( '¬' ) or marker == 'v=': continue
            if marker == 'tr': includeVerses = True
            if marker not in ('vp#','v','v~'): break
            if marker == 'v~' and MD_TABLE_CELL_RE.search( entry.getAdjustedText() or '' ): includeVerses = True
            verseEntries.append( entry )
            nextIndex = laterIndex + 1

        formattedText = getText( entries[entryIndex] )
        if includeVerses:
            publishedNumber = None
            for entry in verseEntries:
                marker = entry.getMarker()
                if marker == 'vp#': publishedNumber = entry.getAdjustedText()
                elif marker == 'v':
                    V = entry.getAdjustedText().strip()
                    formattedText += f' {publishedNumber or V} '
                    publishedNumber = None
                else: formattedText += getText( entry )
        else: nextIndex = entryIndex + 1

        firstText, *cells = formattedText.split( MD_TABLE_CELL_SEPARATOR ) # Each cell starts with its alignment letter
        if firstText.strip(): # e.g., from \\tr \\v 7 \\tc1 One
            if cells: cells[0] = f'{cells[0][:1]}{firstText} {cells[0][1:]}'
            else: cells = [f'l{firstText}']
        row = f"| {' | '.join( re.sub( ' {2,}', ' ', cell[1:] ).strip().replace( '|', '\\|' ) for cell in cells )} |"
        if isHeader: row += f"\n|{'|'.join( {'r':' ---: ','c':' :---: '}.get( cell[:1], ' --- ' ) for cell in cells )}|"
        return row, V, nextIndex
    # end of __formatTableRow


    def writeObsidianBook( BBB:BookCode, bookObject, bookName:str, bookFolderpath:Path ) -> list[str]:
        """
        Write a note for each chapter of the book, plus one for the book itself with any introduction.

        Returns the list of the chapter numbers.
        """
        nonlocal ourGlobals
        def resetGlobals() -> None:
            nonlocal ourGlobals
            ourGlobals = { 'nextFootnoteIndex':0, 'nextEndnoteIndex':0, 'nextXRefIndex':0, 'noteDefinitions':[] }
        # end of resetGlobals

        resetGlobals()
        notes:list[tuple[str,str]] = [] # Chapter number (or empty for the introduction) and contents
        C, V = '', '0'
        text = '' # for the current note
        gotVP, inTable = None, False

        def finishNote() -> None:
            nonlocal text
            if ourGlobals['noteDefinitions']: text = f"{text.rstrip()}\n\n{'\n'.join( ourGlobals['noteDefinitions'] )}"
            notes.append( (C, text.strip()) )
            text = ''
            resetGlobals()
        # end of finishNote

        entries, nextIndex = withPublishedVerseNumbers( bookObject._processedLines ), 0
        for entryIndex,entry in enumerate( entries ):
            if entryIndex < nextIndex: continue # It's already been included in a table row
            marker, adjText, extras = entry.getMarker(), entry.getAdjustedText() or '', entry.getExtras()
            if marker.startswith( '¬' ) or marker in BOS_CUSTOM_NESTING_MARKERS or marker in ('c#','c~','v=','cl¤'): continue
            adjText, extras = removeMilestonesAndAttributes( adjText, extras )
            if inTable and marker != 'tr': text += '\n\n'; inTable = False

            if marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('ie','mt1','mt2','mt3','mt4'): # We use the book name for the title
                ignoredMarkers.add( marker )
            elif marker == 'c':
                finishNote()
                C, V = adjText.strip(), '0'
            elif marker == 'vp#': gotVP = adjText # This precedes a v field and has the verse number to be printed
            elif marker == 'v':
                V = adjText.strip()
                text = f'{text.rstrip()}\n\n###### {gotVP or V}\n'
                gotVP = None
            elif marker == 'tr': # Make a table (using the first row as the header)
                row, V, nextIndex = __formatTableRow( BBB, C, V, entries, entryIndex, isHeader=not inTable, protectText=True )
                text = f"{text.rstrip()}{'' if inTable else chr(10)}\n{row}"
                inTable = True
            else:
                formattedText = __formatMarkdownVerseText( BBB, C, V, protectSpecialCharacters( adjText ), extras ).strip() if adjText or extras else ''
                if marker == 'periph': # The title of a peripheral division, e.g., Preface
                    if formattedText: text = f'{text.rstrip()}\n\n## {formattedText}\n\n'
                elif re.fullmatch( r'(?:ms|s|is|imt|imte|mte)\d?', marker ):
                    if formattedText: # Verses are level six
                        level = min( 5, int( marker[-1] if marker[-1].isdigit() else 1 ) + (1 if marker.startswith( ('ms','im','mt') ) else 2) )
                        text = f"{text.rstrip()}\n\n{'#'*level} {formattedText}\n\n"
                elif marker in ('d','r','sr','mr','sp','qa','cd'): # Psalm titles, etc.
                    if formattedText: text = f'{text.rstrip()}\n\n*{formattedText}*\n\n'
                else:
                    if marker not in ('v~','p~'): # A new paragraph or line, but nothing's needed straight after a heading
                        isNewLine = re.fullmatch( r'q\d?|qm\d?|li\d?|ili\d?|io\d?|qr|qc|qd', marker )
                        if not re.search( r'(?:^|\n)#+ [^\n]*\n*$', text ): text = text.rstrip() + ('\n' if isNewLine else '\n\n')
                    if formattedText: text += ('' if not text or text[-1].isspace() else ' ') + formattedText
        finishNote()

        chapterNumbers = [chapterNumber for chapterNumber,_text in notes[1:]]
        introduction = notes[0][1]
        chapterLinks = ' '.join( f'[[{bookName} {chapterNumber}|{chapterNumber}]]' for chapterNumber in chapterNumbers )
        notes[0] = ('', '\n\n'.join( part for part in (chapterLinks,introduction) if part ))
        for n,(chapterNumber,noteText) in enumerate( notes ):
            noteName = f'{bookName} {chapterNumber}'.strip()
            if n > 0:
                links = [f'[[{bookName}]]']
                if n > 1: links.insert( 0, f'[[{bookName} {chapterNumbers[n-2]}|←]]' )
                if n < len(chapterNumbers): links.append( f'[[{bookName} {chapterNumbers[n]}|→]]' )
                noteText = f"{' '.join( links )}\n\n{noteText}"
            with open( bookFolderpath.joinpath( f'{noteName}.md' ), 'wt', encoding='utf-8' ) as myFile:
                myFile.write( f'# {noteName}\n\n{noteText}\n'.translate( MD_RESTORE_TABLE ) )
        return chapterNumbers
    # end of writeObsidianBook


    def writeObsidianNotes() -> None:
        """
        Write all the books, and then the index note.
        """
        def getNoteName( name:str ) -> str:
            """ Remove any characters that aren't allowed in file names or in Obsidian links. """
            return ' '.join( re.sub( r'[\\/:*?"<>|#^\[\]]', ' ', name ).split() ).strip( '. ' )
        # end of getNoteName

        BibleName = getNoteName( BibleObject.abbreviation or BibleObject.getAName() or '' ) or 'Bible'
        usedNames = { BibleName.lower() }
        bookLinks = []
        for bookNumber,(BBB,bookObject) in enumerate( BibleObject.books.items(), start=1 ):
            # Use the short name if there is one, e.g., Genesis rather than The First Book of Moses…
            bookName = next( filter( None, map( getNoteName, (bookObject.getField( 'toc2' ) or '', bookObject.getField( 'h' ) or '', *bookObject.getAssumedBookNames()) ) ), str( BBB ) )
            if bookName.lower() in usedNames: bookName = f'{bookName} ({BBB})' # e.g., for a second version of Daniel
            usedNames.add( bookName.lower() )
            bookFolderpath = Path( outputFolderpath ).joinpath( f'{bookNumber:02} {bookName}' ) # So they sort in the right order
            bookFolderpath.mkdir( exist_ok=True )
            writeObsidianBook( BBB, bookObject, bookName, bookFolderpath )
            bookLinks.append( f'- [[{bookName}]]\n' )
        with open( Path( outputFolderpath ).joinpath( f'{BibleName}.md' ), 'wt', encoding='utf-8' ) as myFile:
            myFile.write( f"# {BibleObject.getAName() or BibleName}\n\n{''.join( bookLinks )}" )
    # end of writeObsidianNotes


    # First determine our format
    verseByVerse = True

    # Write the formatted text files
    ourGlobals = {}
    figureFinder = FigureFinder( BibleObject, 'toMarkdown' )
    if forObsidian: writeObsidianNotes()
    for BBB,bookObject in ({} if forObsidian else BibleObject.books).items():
        internalBibleBookData = withPublishedVerseNumbers( bookObject._processedLines )

        filename = f"BOS-BibleWriter-{BBB}.md"
        filepath = os.path.join( outputFolderpath, BibleOrgSysGlobals.makeSafeFilename( filename ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, '  toMarkdown: ' + f"Writing {filepath!r}…" )
        ourGlobals = {}
        ourGlobals['nextFootnoteIndex'] = ourGlobals['nextEndnoteIndex'] = ourGlobals['nextXRefIndex'] = 0
        ourGlobals['noteDefinitions'] = [] # GFM footnotes for the end of the book
        C, V = '-1', '-1' # So first/id line starts at -1:0
        textBuffer = heldTitle = '' # heldTitle is from a \d line between verses
        with open( filepath, 'wt', encoding='utf-8' ) as myFile:
            gotVP = None
            inTable, nextIndex = False, 0
            for entryIndex,entry in enumerate( internalBibleBookData ):
                if entryIndex < nextIndex: continue # It's already been included in a table row
                marker, adjText, extras = entry.getMarker(), entry.getAdjustedText(), entry.getExtras()
                adjText, extras = removeMilestonesAndAttributes( adjText, extras )
                if marker.startswith( '¬' ) or marker in BOS_CUSTOM_NESTING_MARKERS or marker in ('c#','v='):
                    continue # Ignore our added markers (and the repeated chapter and verse numbers)
                if inTable and marker != 'tr': # A blank line ends the table
                    myFile.write( '\n' ); inTable = False
                if marker in USFM_PRECHAPTER_MARKERS:
                    if BibleObject.doExtraChecking:
                        assert C=='-1' or marker=='rem' or marker.startswith('mte')
                    V = advancePrechapterV( V )

                if marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('ie',): # Just ignore these lines
                    ignoredMarkers.add( marker )
                elif marker in ('mt1','mt2','mt3','mt4', 'imt1','imt2','imt3','imt4',):
                    if textBuffer: myFile.write( f"{textBuffer}" ); textBuffer = ''
                    level = int( marker[-1] )
                    if (formattedText := __formatMarkdownVerseText( BBB, C, V, adjText, extras ).strip() if adjText or extras else ''):
                        myFile.write( f"\n{'#'*level} {formattedText}\n" )
                elif marker in ('mte1','mte2', 'imte1','imte2',):
                    if textBuffer: myFile.write( f"{textBuffer}" ); textBuffer = ''
                    level = int( marker[-1] )
                    if (formattedText := __formatMarkdownVerseText( BBB, C, V, adjText, extras ).strip() if adjText or extras else ''):
                        myFile.write( f"\n{'#'*level} {formattedText}\n\n" )
                elif marker == 'periph': # The title of a peripheral division, e.g., Preface
                    if textBuffer: myFile.write( f"{textBuffer}\n" ); textBuffer = ''
                    if adjText: myFile.write( f"\n## {__formatMarkdownCharacterMarkers( protectAngleBrackets( adjText ) )}\n" )
                elif marker in ('s1','s2','s3','s4', 'is1','is2', 'ms1','ms2','ms3', ):
                    if textBuffer: myFile.write( f"{textBuffer}" ); textBuffer = ''
                    level = int( marker[-1] ) + 2 # so s1 becomes header #3
                    if (formattedText := __formatMarkdownVerseText( BBB, C, V, adjText, extras ).strip() if adjText or extras else ''):
                        myFile.write( f"\n{'#'*level} {formattedText}\n" )
                elif marker == 'c':
                    C, V = adjText, '0'
                    if heldTitle: textBuffer += (' ' if textBuffer else '') + heldTitle; heldTitle = '' # There was no following verse
                    if textBuffer: myFile.write( f"{textBuffer}" ); textBuffer = ''
                    myFile.write( f"\n\nChapter {getPublishedChapterNumber( internalBibleBookData, entryIndex ) or adjText}" )
                elif marker == 'vp#': # This precedes a v field and has the verse number to be printed
                    gotVP = adjText # Just remember it for now
                elif marker == 'v':
                    V = adjText
                    if gotVP: # this is the verse number to be published
                        adjText = gotVP
                        gotVP = None
                    if textBuffer: myFile.write( f"{textBuffer}" ); textBuffer = ''
                    if heldTitle: myFile.write( f"\n\n{heldTitle}\n" ); heldTitle = ''
                    myFile.write( f"\n{adjText} " )
                elif marker in ('p','cp'): # Drop out these fields (The published chapter number was already written with the chapter)
                    ignoredMarkers.add( marker )
                elif marker == 'tr': # Make a GFM table (using the first row as the header)
                    if textBuffer: myFile.write( f"{textBuffer}" ); textBuffer = ''
                    row, V, nextIndex = __formatTableRow( BBB, C, V, internalBibleBookData, entryIndex, isHeader=not inTable )
                    myFile.write( f"{'' if inTable else chr(10)}\n{row}" )
                    inTable = True
                elif adjText or extras: # Some verses only have a footnote, e.g., ACT 8:37
                    formattedText = __formatMarkdownVerseText( BBB, C, V, adjText, extras ).strip()
                    if marker == 'd' and V != '0' and formattedText and not heldTitle: # e.g., the letter headings in some versions of Psalm 119
                        heldTitle = formattedText # which belong to the next verse (if there is one)
                        continue
                    if heldTitle: textBuffer += (' ' if textBuffer else '') + heldTitle; heldTitle = '' # It was in the middle of a verse
                    if formattedText: textBuffer += ('' if textBuffer and not adjText.strip() else ' ' if textBuffer else '\n\n' if V=='0' and C!='-1' else '') + formattedText # Don't run a Psalm title into the chapter number
            if heldTitle: textBuffer += (' ' if textBuffer else '') + heldTitle # e.g., at the end of Habakkuk
            if textBuffer: myFile.write( f"{textBuffer}\n" ) # Write the last bit
            if ourGlobals['noteDefinitions']: # Write the footnotes, endnotes, and cross-references
                myFile.write( f"\n{''.join( f'{noteDefinition}{chr(10)}' for noteDefinition in ourGlobals['noteDefinitions'] )}" )

                #if verseByVerse:
                    #myFile.write( "{} ({}): {!r} {!r} {}\n" \
                        #.format( entry.getMarker(), entry.getOriginalMarker(), entry.getAdjustedText(), entry.getCleanText(), entry.getExtras() ) )

    if ignoredMarkers:
        logger.info( f"toMarkdown: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored toMarkdown markers were {ignoredMarkers}" )

    figureFinder.copyFiles( Path( outputFolderpath ).joinpath( 'images' ) )
    figureFinder.reportMissing()

    # Now create a zipped collection
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping markdown files…" )
    zf = zipfile.ZipFile( os.path.join( outputFolderpath, 'AllMarkdownFiles.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
    for filepath in sorted( Path( outputFolderpath ).rglob( '*.md' ) ):
        zf.write( filepath, filepath.relative_to( outputFolderpath ) ) # Save in the archive without the path to the output folder
    for figure in figureFinder.foundFigures: zf.write( figure.filepath, f'images/{figure.outputFilename}' )
    zf.close()

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toMarkdown finished successfully." )
    return True
# end of MarkdownBible.createMarkdownFiles
