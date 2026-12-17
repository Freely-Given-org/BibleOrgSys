#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# EpubBible.py
#
# Module handling EPub Bible files
#
# Copyright (C) 2025 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading eBible.org EPub Bible (zipped XML) files,
    and writing EPUB 3 Bibles (called by BibleWriter.toEPUB) --
    see Open Container Format (OCF) spec at https://www.w3.org/TR/epub/.

OEBPS = Open eBook Publication Structure

Filenames usually end with .epub and are zip files.
"""
import logging
import os.path
from pathlib import Path
import re
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED
import xml.etree.ElementTree as ET
import multiprocessing

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Internals.InlineMarkup import removeMilestonesAndAttributes
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
import bos_books_codes_py
from BibleOrgSys.Reference.BookCode import BookCode
from BibleOrgSys.Formats.OSISXMLBible import OSIS_NOTE_ELEMENTS, OSIS_NOTE_WRAPPERS, OSIS_NOTE_MARKER_RE
from BibleOrgSys.Formats.ZefaniaXMLBible import escapeXMLText, convertUSFMCharacterMarkersToZefania, ZEFANIA_NOTE_PLACEHOLDER
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_BIBLE_PARAGRAPH_MARKERS


LAST_MODIFIED_DATE = '2026-12-17' # by Claude for RJH
SHORT_PROGRAM_NAME = "EpubBible"
PROGRAM_NAME = "EPub Bible format handler"
PROGRAM_VERSION = '0.11'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


FILENAME_ENDING = '.EPUB' # Must be UPPERCASE



def EpubBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | EpubBible | int | None':
    """
    Given a folder, search for EPub Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one EPub Bible is found,
        returns the loaded EpubBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"EpubBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"EpubBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"EpubBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" EpubBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles = [], []
    numFound = foundFileCount = 0
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                continue # don't visit these directories
            foundFolders.append( something )
        elif os.path.isfile( somepath ):
            somethingUpper = something.upper()
            if somethingUpper.endswith( FILENAME_ENDING ):
                foundFiles.append( something )
                numFound += 1
    #if foundFileCount >= len(compulsoryFiles):
        #numFound = 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "EpubBibleFileCheck got", numFound, givenFolderName )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            oB = EpubBible( givenFolderName, foundFiles[0] )
            if autoLoadBooks: oB.load() # Load and process the file
            return oB
        return numFound
    elif foundFileCount and BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    Looked hopeful but no actual files found" )

    # Look one level down
    numFound = 0
    foundProjects = []
    numFound = foundFileCount = 0
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"EpubBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    EpubBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    if somethingUpper.endswith( FILENAME_ENDING ):
                        foundProjects.append( (tryFolderName,something) )
                        numFound += 1
        except PermissionError: pass # can't read folder, e.g., system folder
        #if foundFileCount >= len(compulsoryFiles):
            #foundProjects.append( tryFolderName )
            #numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "EpubBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            oB = EpubBible( foundProjects[0][0], foundProjects[0][1] )
            if autoLoadBooks: oB.load() # Load and process the file
            return oB
        return numFound
# end of EpubBibleFileCheck



# Writing EPUB 3 (see https://www.w3.org/TR/epub-33/)
EPUB_XHTML_TAGS = ('span','i','b','em','sup')
# USFM character markers to (tag, openString, closeString) -- other markers just keep their text
EPUB_STYLES:dict[str,tuple[str,str,str]] = {
    **{ marker:('i',f'<i class="{marker}">','</i>') for marker in ('add','addpn','it','sig','tl','wl','bk','qt','iqt','rq','qs','dc') },
    **{ marker:('b',f'<b class="{marker}">','</b>') for marker in ('bd','k','pl') },
    **{ marker:('span',f'<span class="{marker}">','</span>') for marker in ('bdit','sc','nd','wj','no','pn','qac','ior','lik','liv','liv1','liv2','liv3','litl') },
    'em':('em','<em>','</em>'),
    'ca':('span','<span class="ca">(',')</span>'), 'va':('span','<span class="va">(',')</span>'),
    }
EPUB_MARKUP:dict = { # For convertUSFMCharacterMarkersToZefania
    'word':'', # We have no use for Strong's numbers, etc., so word markers just keep their text
    'superscript':('sup','<sup>','</sup>'),
    'styles':EPUB_STYLES,
    'allowed':{ context:EPUB_XHTML_TAGS for context in ('TEXT','NOTE')+EPUB_XHTML_TAGS },
    }
EPUB_NOTE_STYLES:dict[str,tuple[str,str]] = { # Inside footnotes and cross-references
    'fq':('<i>','</i>'), 'fqa':('<i>','</i>'), 'xq':('<i>','</i>'), 'fk':('<b>','</b>'), 'xk':('<b>','</b>'), 'fl':('<b>','</b>'),
    'fv':('<sup>','</sup>'), 'fm':('<sup>','</sup>'), 'fp':('<br/>',''), }
EPUB_TABLE_CELL_RE = re.compile( r'\\t([hc])([rc]?)(\d+)(?:-(\d+))? ?' ) # e.g., \th1 \tcr2 \tc3-4
EPUB_HEADING_RE = re.compile( r'(ms|is|s)(\d?)' )
EPUB_HEADING_LEVELS = { 'ms':2, 'is':3, 's':3 } # For level one, e.g., \s2 is then h4
EPUB_RTL_LANGUAGES = { 'ar','arb','arc','ckb','dv','div','fa','fas','pes','he','heb','hbo','ps','pus','sd','snd','syc','syr','ug','uig','ur','urd','yi','yid' }
EPUB_NAMESPACE_UUID = uuid.uuid5( uuid.NAMESPACE_URL, 'https://Freely-Given.org/Software/BibleOrganisationalSystem/EPUB' )
EPUB_CSS = """/* Stylesheet for EPUB Bibles created by the Bible Organisational System (BOS) */
body { margin: 0 3%; line-height: 1.4; }
h1, h2, h3, h4, h5, h6 { text-align: center; line-height: 1.2; page-break-after: avoid; break-after: avoid; }
h1 { font-size: 1.7em; margin: 0.5em 0 1em; }
h2 { font-size: 1.35em; margin: 1.5em 0 0.4em; }
h3 { font-size: 1.1em; margin: 1.2em 0 0.4em; }
h4, h5, h6 { font-size: 1em; font-style: italic; margin: 1em 0 0.3em; }
p { margin: 0; text-indent: 0; }
p.p, p.pmo, p.pm, p.pmc, p.ip { text-indent: 1.2em; }
p.pmo, p.pm, p.pmc, p.pmr { margin-left: 1.5em; margin-right: 1.5em; }
p.pi1, p.mi, p.mi1, p.ipi, p.imi, p.ipq, p.imq { margin-left: 1.5em; }
p.pi2, p.mi2 { margin-left: 3em; }
p.pi3, p.mi3 { margin-left: 4.5em; }
p.pi1, p.pi2, p.pi3, p.ipi, p.ipq { text-indent: 1.2em; }
p.ph1, p.li1, p.ili1, p.io1 { margin-left: 2.4em; text-indent: -1.2em; }
p.ph2, p.li2, p.ili2, p.io2 { margin-left: 3.6em; text-indent: -1.2em; }
p.ph3, p.li3, p.io3 { margin-left: 4.8em; text-indent: -1.2em; }
p.li4, p.io4 { margin-left: 6em; text-indent: -1.2em; }
p.q1, p.iq1 { margin-left: 3em; text-indent: -2em; }
p.q2, p.iq2 { margin-left: 4em; text-indent: -2em; }
p.q3, p.iq3 { margin-left: 5em; text-indent: -2em; }
p.q4 { margin-left: 6em; text-indent: -2em; }
p.qm1 { margin-left: 4em; text-indent: -2em; }
p.qm2 { margin-left: 5em; text-indent: -2em; }
p.qm3 { margin-left: 6em; text-indent: -2em; }
p.pc, p.qc, p.ipc, p.cl, p.cd, p.r, p.mr, p.sr, p.mt, p.imt, p.mte { text-align: center; }
p.pr, p.pmr, p.qr, p.ipr, p.cls { text-align: right; }
p.mt { font-size: 1.2em; }
p.imt, p.iot, p.mte { font-weight: bold; margin: 1em 0 0.4em; }
p.cl { font-size: 1.3em; font-weight: bold; margin: 1.2em 0 0.4em; }
p.d, p.qd, p.r, p.mr, p.sr, p.cd { font-style: italic; margin-bottom: 0.5em; }
p.sp, p.qa { font-style: italic; margin-top: 0.7em; }
div.b { height: 0.8em; }
table { border-collapse: collapse; margin: 0.6em 0; }
th, td { text-align: start; vertical-align: top; padding: 0.1em 0.6em 0.1em 0; }
.right { text-align: end; }
.center { text-align: center; }
span.c { font-size: 1.6em; font-weight: bold; }
sup { font-size: 0.7em; line-height: 0; }
sup.v { font-weight: bold; }
a.note { font-size: 0.7em; line-height: 0; vertical-align: super; text-decoration: none; }
span.nd, span.sc { font-variant: small-caps; }
span.bdit { font-weight: bold; font-style: italic; }
span.no { font-weight: normal; font-style: normal; }
span.wj { color: #a00000; }
i.qs { margin-left: 1em; }
section.notes { margin-top: 2em; border-top: 1px solid; font-size: 0.9em; }
aside { margin: 0.4em 0; }
nav ol { list-style: none; padding-left: 0; }
nav ol ol { margin: 0.2em 0 0.8em 1em; }
nav ol ol li { display: inline-block; min-width: 2.2em; }
section.title { text-align: center; margin-top: 20%; }
section.title p { margin-top: 1em; }
"""


def createEpubBible( BibleObject, outputFolderpath:Path, controlDict:dict ) -> bool:
    """
    Write the Bible object (with _processedLines) as an EPUB 3 file (with an NCX for older EPUB 2 readers)
        using the settings in the controlDict.
    Called by BibleWriter.toEPUB (which does the set-up).

    Each book becomes one XHTML file, with an id on each chapter (C3) and verse (C3V16) number.
    Footnotes and cross-references go at the end of each book, marked so that e-readers can show them as pop-ups.
    The contents page lists each book with its chapters.

    If the control file doesn't have them, the title, language, publisher and rights
        come from the Bible object and its metadata.

    Returns True if all of the books were written successfully.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Exporting to EPUB format…" )
    ignoredMarkers, unhandledMarkers = set(), set()
    lostCounts:dict[str,int] = defaultdict( int ) # Things that we can't include, e.g., figures (because we don't have the images)

    def getMetadata( controlName:str, *settingsNames:str ) -> str:
        """ Get the value from the control file, else from the Bible's own metadata. """
        for value in (controlDict.get( controlName ), *(BibleObject.settingsDict.get( name ) for name in settingsNames)):
            if value and str( value ).strip(): return str( value ).strip()
        return ''
    # end of createEpubBible.getMetadata

    def escape( text:str, escapeQuotes:bool=False ) -> str:
        """ XML-escape the text, removing any control characters that aren't allowed in XML. """
        return escapeXMLText( re.sub( r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', '', text ), escapeQuotes )
    # end of createEpubBible.escape

    title = getMetadata( 'EPUBTitle' ) or BibleObject.getAName() or 'Bible'
    language = getMetadata( 'EPUBLanguage', 'ISOLanguageCode' ).replace( '_', '-' )
    if not re.fullmatch( r'[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*', language ):
        logging.warning( f"toEPUB: No valid language code (got {language!r}) so using 'und' (undetermined) -- can be set with EPUBLanguage in the control file" )
        language = 'und'
    direction = 'rtl' if language.split( '-' )[0].lower() in EPUB_RTL_LANGUAGES else 'ltr'
    publisher = getMetadata( 'EPUBPublisher', 'Publisher' )
    rights = getMetadata( 'EPUBRights', 'Rights', 'Copyright' )
    # The default identifier stays the same each time, so that e-readers recognise an updated version of the same Bible
    identifier = getMetadata( 'EPUBIdentifier' ) or uuid.uuid5( EPUB_NAMESPACE_UUID, f'{BibleObject.abbreviation}|{title}|{language}' ).urn

    def makeXHTMLPage( pageTitle:str, body:str ) -> str:
        return f'''<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="{language}" xml:lang="{language}" dir="{direction}">
<head>
<title>{escape(pageTitle)}</title>
<link rel="stylesheet" type="text/css" href="style.css"/>
</head>
<body>
{body}
</body>
</html>
'''
    # end of createEpubBible.makeXHTMLPage

    def convertNote( USFMnote:str, location:str ) -> tuple[str,str,str]:
        """
        Convert the contents of a footnote or cross-reference
            (already without the \\f or \\x and the closing marker).

        Returns the caller, the origin (from \\fr or \\xo), and the XHTML for the note.
        """
        parts = OSIS_NOTE_MARKER_RE.split( convertUSFMCharacterMarkersToZefania( escape( USFMnote ), 'NOTE', EPUB_MARKUP ) ) # [caller, plus, marker, star, text, …]
        caller, _space, leadingText = parts[0].lstrip().partition( ' ' ) # The note text might follow the caller directly (without \\ft)
        if len(caller) > 2 and not caller.startswith( '&' ): # It must be part of the text
            caller, leadingText = '+', parts[0].strip()+' '
        origin:list[str] = []
        note:list[str] = [leadingText]
        openStack:list[tuple[str,str,bool]] = [] # (USFMMarker, closeString, isWrapper)

        def closeTo( stackLength:int ) -> None:
            while len(openStack) > stackLength: note.append( openStack.pop()[1] )

        for ix in range( 1, len(parts), 4 ):
            plus, marker, star, noteText = parts[ix:ix+4]
            if star: # A closing marker -- close it (and anything inside it) if it's open
                for stackIndex in range( len(openStack)-1, -1, -1 ):
                    if openStack[stackIndex][0] == marker: closeTo( stackIndex ); break
                note.append( noteText )
                continue
            if not plus: # Close the previous note content marker (but not any wrapper marker like \\fdc or \\xot)
                for stackIndex in range( len(openStack)-1, -1, -1 ):
                    if openStack[stackIndex][2]: closeTo( stackIndex+1 ); break
                else: closeTo( 0 )
            if marker in ('fr','xo'):
                origin.append( noteText )
                openStack.append( (marker, '', False) )
                continue
            if marker == 'xt': noteText = noteText.split( '|', 1 )[0] # Drop any USFM attributes, e.g., link-href
            openString, closeString = EPUB_NOTE_STYLES.get( marker, ('','') )
            if marker not in EPUB_NOTE_STYLES and marker not in OSIS_NOTE_ELEMENTS and marker not in OSIS_NOTE_WRAPPERS and marker != 'xt':
                logging.error( f"toEPUB: Unexpected {marker!r} marker in note at {location} (keeping its text): {USFMnote!r}" )
            openStack.append( (marker, closeString, marker in OSIS_NOTE_WRAPPERS) )
            note.append( openString + noteText )
        closeTo( 0 )
        noteHTML, originHTML = tidy( ''.join( note ) ), tidy( ''.join( origin ) )
        try: ET.fromstring( f'<p>{noteHTML}</p>' ); ET.fromstring( f'<p>{originHTML}</p>' )
        except ET.ParseError: # Badly-nested markers in the source, so just keep the text
            logging.error( f"toEPUB: Removed badly-nested formatting from note at {location}: {USFMnote!r}" )
            noteHTML, originHTML = re.sub( '<[^>]*>', '', noteHTML ), re.sub( '<[^>]*>', '', originHTML )
        return caller, originHTML, noteHTML
    # end of createEpubBible.convertNote

    def tidy( html:str ) -> str:
        """ Remove anything left over from the USFM or ESFM. """
        html = re.sub( r'¦\d+', '', html ) # ESFM word numbers
        html = re.sub( r'\s*(?<!:)//\s*', ' ', html ) # USFM optional line breaks (but not in a URL)
        return html.replace( '\\', '' ).strip()
    # end of createEpubBible.tidy

    def getBookTitle( BBB:BookCode, bkData ) -> str:
        """ Get a short book name for the contents page. """
        names = {}
        for entry in bkData._processedLines:
            marker = entry.getMarker()
            if marker == 'c': break
            if marker in ('toc1','toc2','h','mt1') and entry.getCleanText().strip(): names.setdefault( marker, entry.getCleanText().strip() )
        for marker in ('toc2','h','toc1','mt1'):
            if marker in names: return tidy( names[marker] )
        return bkData.getAssumedBookNames()[0]
    # end of createEpubBible.getBookTitle

    def convertBook( BBB:BookCode, bkData, bookTitle:str ) -> tuple[str,list[tuple[str,str]]]:
        """
        Returns the XHTML body for the book, and a list of (chapter id, displayed chapter number) for the contents page.
        """
        output:list[str] = [] # The finished blocks
        notes:list[str] = [] # The finished footnotes and cross-references
        chapters:list[tuple[str,str]] = []
        usedIDs:set[str] = set()
        C, V = '-1', '0'
        chapterLabel = '' # From \\cl before the first chapter
        chapterHasLabel = False
        pendingChapterNumber = alternateNumber = '' # Waiting for the next paragraph
        pendingVerse = '' # Waiting for the verse text (because the published verse number is in its extras)
        blockClass:str|None = None # The paragraph that's open (if any)
        pieces:list[str] = [] # The contents of the open paragraph (or of the open table cell)
        rows:list[list[tuple[str,list[str]]]] = [] # The open table (if any) as rows of (cellOpenString, pieces)
        noteCount = chapterNoteCount = 0

        def makeID( wantedID:str ) -> str:
            """ Returns an id attribute (or nothing if it's already used, e.g., for a duplicated verse number). """
            if wantedID in usedIDs: return ''
            usedIDs.add( wantedID )
            return f' id="{wantedID}"'

        def closeBlock() -> None:
            """ Finish any open paragraph or table. """
            nonlocal blockClass, pieces, rows
            flushVerseNumber()
            if rows:
                rowsHTML = []
                for row in rows:
                    cells = ''.join( f'{cellOpen}{"".join(cellPieces).strip()}</{cellOpen[1:3]}>' for cellOpen,cellPieces in row
                                                                                if cellPieces or cellOpen != '<td>' )
                    if cells: rowsHTML.append( f'<tr>{cells}</tr>' )
                if rowsHTML: output.append( f'<table>\n{chr(10).join(rowsHTML)}\n</table>' )
            elif blockClass is not None:
                contents = ''.join( pieces ).strip()
                if contents: output.append( f'<p class="{blockClass}">{contents}</p>' )
            blockClass, pieces, rows = None, [], []

        def addPiece( html:str ) -> None:
            """ Add to the open paragraph or table cell, opening a paragraph if necessary. """
            nonlocal blockClass, pendingChapterNumber
            if not html: return
            if blockClass is None and not rows: blockClass = 'm'
            if pendingChapterNumber and not rows: # The number goes at the start of the first paragraph
                pieces.append( f'<span class="c">{escape(pendingChapterNumber)}</span>{alternateNumber}\u00a0' )
                pendingChapterNumber = ''
            elif pieces and not pieces[-1][-1:].isspace(): pieces.append( ' ' )
            pieces.append( html )

        def flushVerseNumber( publishedNumber:str='' ) -> None:
            nonlocal pendingVerse
            if not pendingVerse: return
            verseNumber, pendingVerse = pendingVerse, ''
            idMatch = re.match( r'\d+[a-z]?', verseNumber ) # Use the first verse of any verse bridge
            addPiece( f'<sup class="v"{makeID(f"C{C}V{idMatch.group()}") if idMatch else ""}>{escape(publishedNumber or verseNumber)}</sup>\u00a0' )

        def makeNote( noteType:str, USFMnote:str ) -> str:
            """ Save the note, and return the XHTML for its caller. """
            nonlocal noteCount, chapterNoteCount
            caller, origin, noteHTML = convertNote( USFMnote, f'{BBB} {C}:{V}' )
            if not noteHTML: return '' # e.g., an empty cross-reference (only a caller) in the source
            noteCount += 1
            if noteType == 'xref': caller = '†' if caller in ('','+','-') else caller
            elif caller in ('','+','-'):
                number, caller = chapterNoteCount, ''
                while number >= 0: caller, number = chr( ord('a') + number%26 ) + caller, number//26 - 1 # a…z, aa, ab…
                chapterNoteCount += 1
            if not origin: origin = f'{C}:{V}' if C not in ('-1','0') and V != '0' else caller
            notes.append( f'<aside epub:type="footnote" role="doc-footnote" id="n{noteCount}"><p><a href="#r{noteCount}">{origin}</a> {noteHTML}</p></aside>' )
            return f'<a class="note" epub:type="noteref" role="doc-noteref" href="#n{noteCount}" id="r{noteCount}">{caller}</a>'

        def makeHTML( text:str, extras:list[tuple[str,int,str]] ) -> str:
            """ Convert BOS text with its footnotes, etc. """
            bits:list[str] = []
            callers:list[str] = []
            ix = 0
            for extraType,extraIndex,extraText in extras:
                if extraType in ('fn','en','ef'): caller = makeNote( 'footnote', extraText )
                elif extraType in ('xr','ex'): caller = makeNote( 'xref', extraText )
                elif extraType == 'fig': lostCounts['figure'] += 1; continue # We don't have the image
                elif extraType in ('vp','ww','str','sem'): continue # Nothing needed here
                else:
                    logging.error( f"toEPUB: Unexpected {extraType!r} extra at {BBB} {C}:{V}" )
                    lostCounts[f'{extraType} extra'] += 1
                    continue
                extraIndex = min( max( extraIndex, ix ), len(text) )
                bits.append( escape( text[ix:extraIndex] ) + ZEFANIA_NOTE_PLACEHOLDER )
                callers.append( caller )
                ix = extraIndex
            bits.append( escape( text[ix:] ) )
            html = tidy( convertUSFMCharacterMarkersToZefania( ''.join( bits ), 'TEXT', EPUB_MARKUP ) )
            for caller in callers: html = html.replace( ZEFANIA_NOTE_PLACEHOLDER, caller, 1 )
            return re.sub( r'<(i|b|em|sup|span)(?: class="[^"]*")?></\1>', '', html ) # Empty elements can be left beside a note
        # end of makeHTML

        def addText( text:str, extras:list[tuple[str,int,str]] ) -> None:
            """ Add the text to the open paragraph, or to the open table row (starting a new cell at each cell marker). """
            nonlocal pieces
            if not rows: addPiece( makeHTML( text, extras ) ); return
            def addSlice( start:int, end:int, isLast:bool ) -> None:
                cellExtras = [(extraType,extraIndex-start,extraText) for extraType,extraIndex,extraText in extras
                                                                    if start <= extraIndex and (isLast or extraIndex < end)]
                addPiece( makeHTML( text[start:end], cellExtras ) )
            ix = 0
            for match in EPUB_TABLE_CELL_RE.finditer( text ):
                addSlice( ix, match.start(), isLast=False )
                kind, alignment, firstColumn, lastColumn = match.groups()
                attributes = { 'r':' class="right"', 'c':' class="center"', '':'' }[alignment]
                if lastColumn and int(lastColumn) > int(firstColumn): attributes += f' colspan="{int(lastColumn)-int(firstColumn)+1}"'
                pieces = []
                rows[-1].append( (f'<t{"h" if kind=="h" else "d"}{attributes}>', pieces) )
                ix = match.end()
            addSlice( ix, len(text), isLast=True )
        # end of addText

        def writeBlock( tag:str, className:str, text:str, extras:list[tuple[str,int,str]] ) -> None:
            """ Write a complete heading or paragraph. """
            closeBlock()
            html = makeHTML( text, extras )
            if html: output.append( f'<{tag} class="{className}">{html}</{tag}>' )

        haveTitle = False
        entries = list( bkData._processedLines )
        for entryIndex,entry in enumerate( entries ): # Process internal Bible data lines
            marker = entry.getMarker()
            text, extras = removeMilestonesAndAttributes( entry.getAdjustedText(), entry.getExtras() )
            extras = [(extra.getType(),extra.getIndex(),extra.getText()) for extra in (extras or ())]
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker == 'v=':
                continue # Just ignore added markers — not needed here
            headingMatch = EPUB_HEADING_RE.fullmatch( marker )

            if marker == 'c':
                closeBlock()
                C, V, chapterNoteCount = text.strip(), '0', 0
                chapterID = f'C{re.sub("[^A-Za-z0-9]","",C)}'
                # Look ahead for the published chapter number (from \\cp) and any alternate number (from \\ca)
                displayNumber, alternateNumber, ownLabel = C, '', False
                for laterEntry in entries[entryIndex+1:]:
                    laterMarker = laterEntry.getMarker()
                    if laterMarker in ('c','v'): break
                    if laterMarker == 'c#': displayNumber = laterEntry.getAdjustedText().strip() or C
                    elif laterMarker == 'cl': ownLabel = True
                    elif laterMarker == 'c~': alternateNumber = makeHTML( removeMilestonesAndAttributes( laterEntry.getAdjustedText() )[0], [] )
                if alternateNumber: alternateNumber = f' {alternateNumber}'
                idAttribute = makeID( chapterID )
                if idAttribute:
                    output.append( f'<div class="chapter"{idAttribute}></div>' ) # Before any headings, so that links to the chapter include them
                    chapters.append( (chapterID,displayNumber) )
                pendingChapterNumber, chapterHasLabel = '', False
                if chapterLabel and not ownLabel:
                    output.append( f'<p class="cl">{makeHTML(chapterLabel,[])} {escape(displayNumber)}{alternateNumber}</p>' )
                    chapterHasLabel = True
            elif marker == 'c~': pass # Already handled above
            elif marker == 'cl¤': chapterLabel = text
            elif marker == 'cl': # The complete label for this chapter only
                writeBlock( 'p', 'cl', text, extras ); chapterHasLabel = True
            elif marker == 'c#': # The chapter number to display
                if not chapterHasLabel: pendingChapterNumber = text.strip()
            elif marker == 'v':
                flushVerseNumber() # In case the last verse had no text
                pendingVerse = V = text.strip()
            elif marker in ('v~','p~'):
                flushVerseNumber( next( (extraText for extraType,_index,extraText in extras if extraType=='vp'), '' ) )
                addText( text, extras )
            elif marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('cp','ca','va','vp#','pb','ie') or marker.startswith( 'toc' ):
                ignoredMarkers.add( marker )

            elif marker in ('mt','mt1') and not haveTitle:
                writeBlock( 'h1', 'mt1', text, extras ); haveTitle = True
            elif re.fullmatch( r'(mt|imt|mte|imte)\d?', marker ):
                writeBlock( 'p', {'mt':'mt','imt':'imt'}.get( marker.rstrip( '1234' ), 'mte' ), text, extras )
            elif marker == 'periph':
                writeBlock( 'h2', 'periph', text.split( '|', 1 )[0], extras )
            elif headingMatch:
                level = EPUB_HEADING_LEVELS[headingMatch.group(1)] + int( headingMatch.group(2) or 1 ) - 1
                writeBlock( f'h{min(level,6)}', marker, text, extras )
            elif marker in ('r','mr','sr','d','sp','qa','cd','iot','iex'):
                writeBlock( 'p', marker, text, extras )
            elif marker in ('b','ib') or re.fullmatch( r'sd\d?', marker ):
                closeBlock()
                output.append( '<div class="b"></div>' )
            elif marker == 'nb': pass # The same paragraph continues
            elif marker == 'tr': # A table row
                if not rows: closeBlock()
                else: flushVerseNumber()
                pieces = []
                rows.append( [('<td>',pieces)] ) # For anything before the first cell marker
                addText( text, extras )
            else: # A paragraph
                closeBlock()
                if marker not in USFM_BIBLE_PARAGRAPH_MARKERS and not re.fullmatch( r'(p|q|m|i|l|c)[a-z]*\d?', marker ):
                    unhandledMarkers.add( marker ) # but keep any text as a separate paragraph
                blockClass = re.sub( '[^a-z0-9]', '', marker.lower() ) or 'p'
                if blockClass in ('q','pi','ph','li','qm','io','ili','iq'): blockClass += '1'
                if text or extras: addText( text, extras )
        closeBlock()

        if not haveTitle: output.insert( 0, f'<h1 class="mt1">{escape(bookTitle)}</h1>' )
        body = '<section class="book">\n{}\n</section>'.format( '\n'.join( output ) )
        if notes: body += '\n<section class="notes" epub:type="footnotes">\n{}\n</section>'.format( '\n'.join( notes ) )
        return body, chapters
    # end of createEpubBible.convertBook

    # Convert the books
    bookEntries:list[tuple[str,str,str,list[tuple[str,str]]]] = [] # (itemID, filename, title, chapters)
    files:dict[str,str] = {} # The XHTML pages
    failedBooks:list[str] = []
    for BBB,bkData in BibleObject.books.items():
        bookTitle = getBookTitle( BBB, bkData )
        body, chapters = convertBook( BBB, bkData, bookTitle )
        page = makeXHTMLPage( bookTitle, body )
        try: ET.fromstring( page.encode( 'utf-8' ) )
        except ET.ParseError as err: # One bad page can stop an e-reader from opening the whole Bible
            logging.critical( f"toEPUB: {BBB} left out because its XHTML isn't valid: {err}" )
            failedBooks.append( BBB )
            continue
        try: itemID = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).lower()
        except Exception: itemID = str( BBB ).lower() # Not a USFM book
        if not itemID or any( itemID.lstrip('x') == entry[0].lstrip('x') for entry in bookEntries ): itemID = str( BBB ).lower()
        if not itemID[0].isalpha(): itemID = f'x{itemID}' # XML IDs can't start with a digit, e.g., 1sa (and our loader expects the x)
        filename = f'{BBB}.xhtml'
        files[filename] = page
        bookEntries.append( (itemID, filename, bookTitle, chapters) )
    if not bookEntries:
        logging.critical( "toEPUB: No books to write" )
        return False

    # Now the title page and contents pages
    now = datetime.now( timezone.utc )
    titlePageParts = [f'<h1>{escape(title)}</h1>'] + [f'<p>{escape(line)}</p>' for line in (publisher, rights) if line] \
                        + [f'<p>Created {datetime.now().day} {datetime.now():%B %Y} by the Bible Organisational System</p>']
    files['title.xhtml'] = makeXHTMLPage( title, '<section class="title" epub:type="titlepage">\n{}\n</section>'.format( '\n'.join( titlePageParts ) ) )
    navLines, ncxLines, playOrder = [], [], 0
    for itemID,filename,bookTitle,chapters in bookEntries:
        if len(chapters) < 2: chapters = []
        chapterList = '\n<ol>{}</ol>'.format( ''.join( f'<li><a href="{filename}#{chapterID}">{escape(number)}</a></li>' for chapterID,number in chapters ) ) if chapters else ''
        navLines.append( f'<li><a href="{filename}">{escape(bookTitle)}</a>{chapterList}</li>' )
        playOrder += 1
        ncxLines.append( f'<navPoint id="{itemID}" playOrder="{playOrder}"><navLabel><text>{escape(bookTitle)}</text></navLabel><content src="{filename}"/>' )
        for chapterID,number in chapters:
            playOrder += 1
            ncxLines.append( f'<navPoint id="{itemID}-{chapterID}" playOrder="{playOrder}"><navLabel><text>{escape(number)}</text></navLabel><content src="{filename}#{chapterID}"/></navPoint>' )
        ncxLines.append( '</navPoint>' )
    files['nav.xhtml'] = makeXHTMLPage( title, '<nav epub:type="toc" role="doc-toc" id="toc">\n<h1>{}</h1>\n<ol>\n{}\n</ol>\n</nav>'.format( escape(title), '\n'.join( navLines ) ) )
    ncx = f'''<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1" xml:lang="{language}">
<head>
<meta name="dtb:uid" content="{escape(identifier,escapeQuotes=True)}"/>
<meta name="dtb:depth" content="{2 if any(len(entry[3])>1 for entry in bookEntries) else 1}"/>
<meta name="dtb:totalPageCount" content="0"/>
<meta name="dtb:maxPageNumber" content="0"/>
</head>
<docTitle><text>{escape(title)}</text></docTitle>
<navMap>
{chr(10).join(ncxLines)}
</navMap>
</ncx>
'''

    metadataLines = [f'<dc:identifier id="uid">{escape(identifier)}</dc:identifier>', f'<dc:title>{escape(title)}</dc:title>', f'<dc:language>{language}</dc:language>']
    for tag,value in ( ('publisher',publisher), ('rights',rights), ('contributor',getMetadata( 'EPUBContributors' )), ('source',getMetadata( 'EPUBSource' )),
                        ('description',getMetadata( 'EPUBDescription' )), ('subject',getMetadata( 'EPUBSubject' )) ):
        if value: metadataLines.append( f'<dc:{tag}>{escape(value)}</dc:{tag}>' )
    metadataLines.append( f'<meta property="dcterms:modified">{now:%Y-%m-%dT%H:%M:%SZ}</meta>' )
    manifestLines = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
                        '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
                        '<item id="css" href="style.css" media-type="text/css"/>',
                        '<item id="titlepage" href="title.xhtml" media-type="application/xhtml+xml"/>'] \
                    + [f'<item id="{itemID}" href="{filename}" media-type="application/xhtml+xml"/>' for itemID,filename,_title,_chapters in bookEntries]
    spineLines = [f'<itemref idref="{itemID}"/>' for itemID in ['titlepage','nav']+[entry[0] for entry in bookEntries]]
    package = f'''<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid" xml:lang="{language}" dir="{direction}">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
{chr(10).join(metadataLines)}
</metadata>
<manifest>
{chr(10).join(manifestLines)}
</manifest>
<spine toc="ncx" page-progression-direction="{direction}">
{chr(10).join(spineLines)}
</spine>
</package>
'''
    container = '''<?xml version="1.0" encoding="utf-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles>
<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
</rootfiles>
</container>
'''

    filename = getMetadata( 'EPUBOutputFilename' ) or f'{title}.epub'
    filename = BibleOrgSysGlobals.makeSafeFilename( filename.replace( ' ', '_' ) )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Writing {filename}…" )
    with ZipFile( Path( outputFolderpath ).joinpath( filename ), 'w', compression=ZIP_DEFLATED ) as zf:
        zf.writestr( 'mimetype', 'application/epub+zip', compress_type=ZIP_STORED ) # Must be first, and not compressed
        zf.writestr( 'META-INF/container.xml', container )
        zf.writestr( 'OEBPS/content.opf', package )
        zf.writestr( 'OEBPS/toc.ncx', ncx )
        zf.writestr( 'OEBPS/style.css', EPUB_CSS )
        for pageFilename,page in files.items(): zf.writestr( f'OEBPS/{pageFilename}', page )

    if ignoredMarkers:
        logging.info( f"toEPUB: Ignored markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logging.warning( f"toEPUB: Unhandled markers (treated as ordinary paragraphs) were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  WARNING: Unhandled toEPUB markers were {unhandledMarkers}" )
    if lostCounts:
        logging.warning( f"toEPUB: Couldn't include {dict(lostCounts)}" )
    if BibleOrgSysGlobals.verbosityLevel > 0 and BibleOrgSysGlobals.maxProcesses > 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  BibleWriter.toEPUB finished {'with errors' if failedBooks else 'successfully'}." )
    return not failedBooks
# end of createEpubBible



BOS = None

class EpubBible( Bible ):
    """
    Class for reading, validating, and converting EpubBible files.

    KJV OT has 23,145 verses = 5A69 in 39 = 27 books
        NT has  7,957 verses = 1F15 in 27 = 1B books
        Total  31,102 verses = 797E in 66 = 42 books
    """
    def __init__( self, sourceFolder, sourceFilename ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"EpubBible.__init__( {sourceFolder}, {sourceFilename} )" )
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'EPub Bible object'
        self.objectTypeString = 'EWB'

        # Now we can set our object variables
        self.sourceFolder, self.sourceFilename = sourceFolder, sourceFilename
        self.sourceFilepath =  os.path.join( self.sourceFolder, self.sourceFilename )

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( f"EpubBible: File {self.sourceFilepath!r} is unreadable" )

        global BOS
        if BOS is None: BOS = BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' )

        assert FILENAME_ENDING in self.sourceFilename.upper()
        self.abbreviation = os.path.splitext( self.sourceFilename)[0] # Remove file extension
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.sourceFilename, self.abbreviation )

        self.preloaded = False
    # end of EpubBible.__init__


    def preload( self ) -> None:
        """
        Load the compressed data file and import book objects.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "EpubBible.preload()" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nLoading {self.sourceFilepath}…" )

        self.inputZipfile = ZipFile( self.sourceFilepath )
        zipFileNameList = self.inputZipfile.namelist()
        # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got filelist ({len(zipFileNameList)}) {zipFileNameList} from {self.sourceFilepath}" )

        assert 'mimetype' in zipFileNameList
        mimetypeStr = self.inputZipfile.read( 'mimetype' ).decode( 'utf-8' )
        # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got mimetype ({len(mimetypeStr)}) {mimetypeStr=}" )
        assert mimetypeStr == 'application/epub+zip'

        metafileList = [f for f in zipFileNameList if f.startswith( 'META-INF/' )]
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
            dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got metafile list ({len(metafileList)}) {metafileList}" )
        assert 'META-INF/container.xml' in metafileList
        containerXML = self.inputZipfile.read( 'META-INF/container.xml' ).decode( 'utf-8' )
        # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got container XML ({len(containerXML)}) {containerXML}" )
        ixStart = containerXML.index( '<rootfile full-path="' )
        ixEnd = containerXML.index( '"', ixStart+21+1 )
        rootFilepath = containerXML[ixStart+21:ixEnd]
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
            dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got {rootFilepath=}" )
        # assert rootFilepath.endswith( 'content.opf' )
        assert rootFilepath == 'OEBPS/content.opf' # OEBPS = Open eBook Publication Structure

        contentOPF = self.inputZipfile.read( rootFilepath ).decode( 'utf-8' )
        # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got content OPF XML ({len(contentOPF)}) {contentOPF}" )
        contentTree = ET.fromstring( contentOPF )
        # XMLNameSpace = "{http://www.idpf.org/2007/opf}"
        location = 'ePub contents'
        manifestDict = {}
        spineEntries = []
        for element in contentTree:
            # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got element {element.tag} ({len(element)}) {element}" )
            # tag = element.tag[len(XMLNameSpace):]
            BibleOrgSysGlobals.checkXMLNoText( element, location, '5g78' )
            BibleOrgSysGlobals.checkXMLNoTail( element, location, 'al1d' )
            location = f'{location}-{element.tag}'
            if element.tag.endswith( '}metadata' ):
                BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'ks01' )
                for subelement in element:
                    sublocation = f'{location}-metadata'
                    # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got metadata element {subelement.tag} ({len(subelement)}) {subelement}" )
                    if subelement.tag.endswith( '}title' ):
                        # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got spine subelement {subelement.tag} ({len(subelement)}) {subelement}" )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'cdb2' )
                        # BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '9s2d' ) # id=title
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 'kxs1' )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                            dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Title = {subelement.text}" )
                    elif subelement.tag.endswith( '}language' ):
                        # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got spine subelement {subelement.tag} ({len(subelement)}) {subelement}" )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'dkv3' )
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, 'kk32' )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 'll23' )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                            dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Language = {subelement.text}" )
                    elif subelement.tag.endswith( '}identifier' ):
                        # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got spine subelement {subelement.tag} ({len(subelement)}) {subelement}" )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'z02l' )
                        # BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, 'las0' ) # id=uid
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 'ks10' )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                            dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Identifier = {subelement.text}" )
                    elif subelement.tag.endswith( '}rights' ):
                        # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got spine subelement {subelement.tag} ({len(subelement)}) {subelement}" )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'z02l' )
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, 'las0' )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 'ks10' )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                            dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Rights = {subelement.text}" )
                    elif subelement.tag.endswith( '}meta' ):
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                            dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got spine subelement {subelement.tag} ({len(subelement)}) {subelement}" )
                        BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation, 'ls02' )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'kas1' )
                        # BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, 'kas4' )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 'kgf0' )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                            dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Rights = {subelement.text}" )
                    else: raise ValueError( f"Unexpected EPub content metadata frame: {subelement.tag}" )
            elif element.tag.endswith( '}manifest' ): # gives a unordered list of books
                BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'j3jd' )
                for subelement in element:
                    sublocation = f'{location}-manifest'
                    # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got manifest element {subelement.tag} ({len(subelement)}) {subelement}" )
                    if subelement.tag.endswith( '}item' ):
                        # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got spine subelement {subelement.tag} ({len(subelement)}) {subelement}" )
                        BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation, 'xv3d' )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'kjs2' )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 'ks2f' )
                        href = itemID = mediaType = None
                        for attrib,value in subelement.items():
                            if attrib=='href': href = value
                            elif attrib=="id": itemID = value
                            elif attrib=="media-type": mediaType = value
                            else: logging.warning( f"Unprocessed '{attrib}' attribute ({value}) in content subelement" )
                        manifestDict[itemID] = href
                    else: raise ValueError( f"Unexpected EPub content manifest frame: {subelement.tag}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                    dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Got manifest entries ({len(manifestDict)}) {manifestDict}" )
            elif element.tag.endswith( '}spine' ): # tells us the book order
                toc = None
                for attrib,value in element.items():
                    if attrib=='toc': toc = value
                    else: logging.warning( f"Unprocessed '{attrib}' attribute ({value}) in spine element" )
                assert toc == 'ncx'
                for subelement in element:
                    sublocation = f'{location}-spine'
                    # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got spine element {subelement.tag} ({len(subelement)}) {subelement}" )
                    if subelement.tag.endswith( '}itemref' ):
                        # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got spine subelement {subelement.tag} ({len(subelement)}) {subelement}" )
                        BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation, '5w78' )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'alpd' )
                        BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation, 'g2jd' )
                        idref = linear = None
                        for attrib,value in subelement.items():
                            if attrib=='idref': idref = value
                            elif attrib=="linear": linear = value
                            else: logging.warning( f"Unprocessed '{attrib}' attribute ({value}) in spine subelement" )
                        assert idref in manifestDict
                        spineEntries.append( (idref,linear) )
                    else: raise ValueError( f"Unexpected EPub content spine frame: {subelement.tag}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                    dPrint( 'Info', DEBUGGING_THIS_MODULE, f"Got spine entries ({len(spineEntries)}) {spineEntries}" )
            else: raise ValueError( f"Unexpected EPub content frame: {element.tag}" )

        self.ePubBookDict = {(idref[1:] if idref[0]=='x' and len(idref)==4 else idref):manifestDict[idref] for idref,_linear in spineEntries}
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
            dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got ePubBookDict entries ({len(self.ePubBookDict)}) {self.ePubBookDict}" )
        self.preloaded = True
    # end of EpubBible.preload

    NAME_SPACE = '{http://www.w3.org/1999/xhtml}'
    def loadBook( self, BBB:BookCode ) -> None:
        """
        Load the requested book out of the zipped container.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"EpubBible.loadBook( {BBB} )" )
        if not self.preloaded: self.preload()

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {BBB}…" )
        UUU = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB )
        uuu = UUU.lower()
        bookFilename = self.ePubBookDict[uuu]
        bookXMLContent = self.inputZipfile.read( f'OEBPS/{bookFilename}' ).decode( 'utf-8' )
        # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Got {BBB} XML ({len(bookXMLContent)}) {bookXMLContent}" )
        bookTree = ET.fromstring( bookXMLContent )

        # Firstly, we have to get the footnotes (if any) from the end of the file
        notes = {}
        for body in bookTree.findall( '{http://www.w3.org/1999/xhtml}body' ):
            # print( f"Got {BBB} {body=}" )
            for div1 in body.findall( '{http://www.w3.org/1999/xhtml}div' ):
                # print( f" Got {BBB} {div1=}" )
                for div2 in div1.findall( '{http://www.w3.org/1999/xhtml}div' ):
                    # print( f"  Got {BBB} {div2=}" )
                    for aside in div2.findall( '{http://www.w3.org/1999/xhtml}aside' ):
                        print( f"   Got {BBB} {aside=}" )
                        asideType = asideID = None
                        for attrib,value in aside.items():
                            if attrib=='id': asideID = value
                            elif attrib=='{http://www.idpf.org/2007/ops}type': asideType = value
                            else: logging.warning( f"Unprocessed '{attrib}' attribute ({value}) in aside" )
                        assert asideType == 'footnote'
                        asideStr = BibleOrgSysGlobals.elementStr(aside)
                        print( f"{asideStr=}" )
                        ft = asideStr.split( "'ft' Text='", 1 )[-1]
                        ft = ft.replace( "',SubSubElement '{http://www.w3.org/1999/xhtml}span': Attribs: class='fqa' Text='", '\\fqa ' ) \
                               .replace( "',SubSubElement '{http://www.w3.org/1999/xhtml}span': Attribs: class='ft' Text='", '\\ft ' ) \
                               .replace( "' Tail='\\n\\n'", '' ).replace( "' Tail='\\n'", '' )
                        assert 'Sub' not in ft and 'Attribs' not in ft and 'Text=' not in ft
                        print( f"{ft=}" )
                        assert asideID not in notes
                        notes[asideID] = ft

        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'ePub Bible Book object'
        thisBook.objectTypeString = 'ePub'

        # loadErrors:list[str] = []
        location = f'{BBB} book contents'
        lastC = None
        for element in bookTree:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"loadBook got element {element.tag} ({len(element)})" )
            elementTag = element.tag[len(self.NAME_SPACE):]
            location = f'{location}-{elementTag}'
            BibleOrgSysGlobals.checkXMLNoText( element, location, 'bf03' )
            BibleOrgSysGlobals.checkXMLNoTail( element, location, 'zf23' )
            BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'm4d2' )
            if elementTag == 'head':
                pass # Don't need any of this yet
            elif elementTag == 'body':
                BibleOrgSysGlobals.checkXMLNoText( element, location, 'k874' )
                BibleOrgSysGlobals.checkXMLNoTail( element, location, 'dj69' )
                BibleOrgSysGlobals.checkXMLNoAttributes( element, location, 'j8jf' )
                for subelement in element:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                        dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"loadBook got subelement {subelement.tag} ({len(subelement)})" )
                    subelementTag = subelement.tag[len(self.NAME_SPACE):]
                    sublocation = f'{location}-{subelementTag}'
                    BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation, '4gfd' )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, '65hg' )
                    if subelementTag == 'ul':
                        BibleOrgSysGlobals.checkXMLNoAttributes( subelement, sublocation, '7hf4' )
                        pass
                    elif subelementTag == 'div':
                        divClass = None
                        for attrib,value in subelement.items():
                            if attrib=='class': divClass = value
                            # elif attrib=="id": itemID = value
                            # elif attrib=="media-type": mediaType = value
                            else: logging.warning( f"Unprocessed '{attrib}' attribute ({value}) in div subelement" )
                        for sub2element in subelement:
                            # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"loadBook got sub2element {sub2element.tag} ({len(sub2element)})" )
                            sub2elementTag = sub2element.tag[len(self.NAME_SPACE):]
                            sub2location = f'{sublocation}-{sub2elementTag}'
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location, '2hdf' )
                            # BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2location, '0d92' )
                            if sub2elementTag == 'div':
                                div2Class = div2ID = None
                                for attrib,value in sub2element.items():
                                    if attrib=='class': div2Class = value
                                    elif attrib=='div2ID': div2ID = value
                                    else: logging.warning( f"Unprocessed '{attrib}' attribute ({value}) in div2 subelement" )
                                if div2Class in ('mt','mt1','mt2'):
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location, '6d42' )
                                    thisBook.addLine( div2Class, sub2element.text.rstrip() )
                                elif div2Class == 'b':
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2location, 'kh85' )
                                    assert sub2element.text == ' \xa0 ', f"{sub2element.text=}" # NBSP
                                    thisBook.addLine( 'b', '' )
                                elif div2Class in ('p','q','q1','q2'):
                                    # BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2location, 'bbde' )
                                    text = sub2element.text.rstrip( '\n' ) if sub2element.text else ''
                                    thisBook.addLine( div2Class, text )
                                    for sub3element in sub2element:
                                        # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"loadBook got sub3element {sub3element.tag} ({len(sub3element)})" )
                                        sub3elementTag = sub3element.tag[len(self.NAME_SPACE):]
                                        sub3location = f'{sub2location}-{sub3elementTag}'
                                        # BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location, 'jk84' )
                                        # BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location, '4dk7' )
                                        # BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sublocation, 'sf92' )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location, 'sfg6' )
                                        tail = sub3element.tail.rstrip( '\n' ) if sub3element.tail else ''
                                        if sub3elementTag == 'span': # Contains the verse number
                                            # BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location, 'mhj9' )
                                            # BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location, 'mnb2' )
                                            # BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sublocation, 'mw9w' )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location, 'ad20' )
                                            spanClass = spanID = None
                                            for attrib,value in sub3element.items():
                                                if attrib=='class': spanClass = value
                                                elif attrib=="id": spanID = value
                                                # elif attrib=="media-type": mediaType = value
                                                else: logging.warning( f"Unprocessed '{attrib}' attribute ({value}) in p-span sub3element" )
                                            if spanClass == 'verse':
                                                # print( f"{spanClass=} {spanID=}" )
                                                C, V = spanID[2:].split( '_' )
                                                c, v = int(C), int(V)
                                                # print( f"{BBB} {C}:{V}" )
                                                if C != lastC:
                                                    thisBook.addLine( 'c', C )
                                                    lastC = C
                                                thisBook.addLine( 'v', f'{V} {tail}')
                                            elif spanClass == 'add':
                                                assert spanID is None
                                                thisBook.appendToLastLine( f'\\add {sub3element.text}\\add*{tail}')
                                            else: raise ValueError( f"Unknown EPub {BBB} div2-p-span frame: {sub3elementTag} {spanClass=} {spanID=}" )
                                        elif sub3elementTag == 'div': # When a paragraph crosses a chapter boundary
                                            # BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location, 'mhj9' )
                                            BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location, 'mnb2' )
                                            # BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sublocation, 'mw9w' )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location, 'ad20' )
                                            divClass = divID = None
                                            for attrib,value in sub3element.items():
                                                if attrib=='class': divClass = value
                                                elif attrib=="id": divID = value
                                                else: logging.warning( f"Unprocessed '{attrib}' attribute ({value}) in p-div sub3element" )
                                            if divClass == 'psalmlabel':
                                                # print( f"{spanClass=} {spanID=}" )
                                                C, V = divID[2:].split( '_' )
                                                assert V == '0'
                                                c, v = int(C), int(V)
                                                # print( f"{BBB} {C}:{V}" )
                                                if C != lastC:
                                                    thisBook.addLine( 'c', C )
                                                    lastC = C
                                            else: raise ValueError( f"Unknown EPub {BBB} div2-p-span frame: {sub3elementTag} {spanClass=} {spanID=}" )
                                        elif sub3elementTag == 'a': # Used for footnotes
                                            # BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location, 'mhj9' )
                                            BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location, 'mnb2' )
                                            # BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sublocation, 'mw9w' )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location, 'ad20' )
                                            aHref = aType = aClass = None
                                            for attrib,value in sub3element.items():
                                                if attrib=='href': aHref = value
                                                elif attrib=='{http://www.idpf.org/2007/ops}type': aType = value
                                                elif attrib=='class': aClass = value
                                                else: logging.warning( f"Unprocessed '{attrib}' attribute ({value}) in p-div sub3element" )
                                            aKey = aHref[1:]
                                            if aClass == 'noteref':
                                                thisBook.appendToLastLine( '\\f + \\fr {C}:{V} \\ft {notes[aKey]}\\f*' )
                                            else: raise ValueError( f"Unknown EPub {BBB} div2-p-span frame: {sub3elementTag} {spanClass=} {spanID=}" )
                                        else: raise ValueError( f"Unexpected EPub {BBB} div2-p frame: {sub3elementTag}" )
                                else:
                                    # print( f"{div2Class=}" )
                                    # BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2location, '6df2' ) # Ignore the verse number
                                    for sub3element in sub2element:
                                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 2:
                                            dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"loadBook got sub3element {sub3element.tag} ({len(sub3element)})" )
                                        sub3elementTag = sub3element.tag[len(self.NAME_SPACE):]
                                        sub3location = f'{sub2location}-{sub3elementTag}'
                                        # BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location, '4dk7' )
                                        if sub3elementTag == 'span':
                                            BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location, '9glk' )
                                            BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3location, 'af7k' )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location, 'f25g' )
                                            spanClass = None
                                            for attrib,value in subelement.items():
                                                if attrib=='class': spanClass = value
                                                # elif attrib=="id": itemID = value
                                                # elif attrib=="media-type": mediaType = value
                                                else: logging.warning( f"Unprocessed '{attrib}' attribute ({value}) in span sub3element" )
                                        elif sub3elementTag == 'hr':
                                            BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location, '8dk3' )
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sublocation, 'lp85' )
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3location, '98d3' )
                                            pass # Ignore
                                        elif sub3elementTag == 'aside':
                                            BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location, '8dk4' )
                                            pass # Already processed above
                                        else: raise ValueError( f"Unexpected EPub {BBB} div2 frame: {sub3elementTag}" )
                            else: raise ValueError( f"Unexpected EPub {BBB} div frame: {sub2elementTag}" )
                    else: raise ValueError( f"Unexpected EPub {BBB} body frame: {subelementTag}" )
            else: raise ValueError( f"Unexpected EPub {BBB} book frame: {elementTag}" )
        self.stashBook( thisBook )
    # end of EpubBible.load


    def load( self ) -> None:
        """
        Load all the books out of the zipped container.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "EpubBible.load()" )
        if not self.preloaded: self.preload()

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading ePub books from {self.sourceFilepath}…" )
        loadErrors:list[str] = []

        for idref,_bookPath in self.ePubBookDict.items():
            # dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"{idref=} {_bookPath=}" )
            if len(idref)==3:
                BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( idref.upper() )
                self.loadBook( BBB )
    # end of EpubBible.load
# end of EpubBible class



def testEPub( TEWBfilename ):
    # Crudely demonstrate the EPub Bible class
    from BibleOrgSys.Reference import VerseReferences
    BiblesFolderpath = Path( '/srv/Bibles/' )
    #testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'EpubBible/' )
    testFolder = BiblesFolderpath.joinpath( 'EPub Bibles/' )
    testFolder = BiblesFolderpath.joinpath( 'EPub Bibles/Haiola EPub3 versions/' )

    #TEWBfolder = os.path.join( testFolder, TEWBfilename+'/' )
    TEWBfolder = testFolder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Demonstrating the EPub Bible class…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder is {TEWBfolder!r} {TEWBfilename!r}" )
    ePub = EpubBible( TEWBfolder, TEWBfilename )
    keep = ePub.load() # Load and process the file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, ePub ) # Just print a summary
    if BibleOrgSysGlobals.strictCheckingFlag:
        ePub.check()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, UsfmB.books['GEN']._processedLines[0:40] )
        ewbErrors = ePub.getCheckResults()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, ewbErrors )
    if BibleOrgSysGlobals.commandLineArguments.export:
        ##ewb.toDrupalBible()
        ePub.doAllExports( wantPhotoBible=False, wantODFs=False, wantPDFs=False )
    for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                        ('OT','DAN','1','21'),
                        ('OT','ZEC','2','6'),('OT','ZEC','2','7'), # Bridged in MBTV and GNT
                        ('NT','MAT','3','5'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                        ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
        (t, b, c, v) = reference
        if t=='OT' and len(ePub)==27: continue # Don't bother with OT references if it's only a NT
        if t=='NT' and len(ePub)==39: continue # Don't bother with NT references if it's only a OT
        if t=='DC' and len(ePub)<=66: continue # Don't bother with DC references if it's too small
        svk = VerseReferences.SimpleVerseKey( b, c, v )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ewb.getVerseDataList( reference ) )
        shortText = svk.getShortText()
        try:
            verseText = ePub.getVerseText( svk )
            fullVerseText = ePub.getVerseText( svk, fullTextFlag=True )
        except KeyError:
            verseText = fullVerseText = "Verse not available!"
        if BibleOrgSysGlobals.verbosityLevel > 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, reference, shortText, verseText )
            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'  {fullVerseText}' )
    return keep
# end of testEPub


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    BiblesFolderpath = Path( '/srv/Bibles/' )
    testFolder = BiblesFolderpath.joinpath( 'EPub Bibles/Haiola EPub3 versions/' )


# end of EpubBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    BiblesFolderpath = Path( '/srv/Bibles/' )
    testFolder = BiblesFolderpath.joinpath( 'EPub Bibles/Haiola EPub3 versions/' )


    if 0: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = EpubBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "EPub TestA1", result1 )
        result2 = EpubBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "EPub TestA2", result2 )
        result3 = EpubBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "EPub TestA3", result3 )

        #testSubfolder = os.path.join( testFolder, 'AV/' )
        #result3 = EpubBibleFileCheck( testSubfolder )
        #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "EPub TestB1", result3 )
        #result4 = EpubBibleFileCheck( testSubfolder, autoLoad=True )
        #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "EPub TestB2", result4 )
        #result5 = EpubBibleFileCheck( testSubfolder, autoLoadBooks=True )
        #dPrint( 'Normal', DEBUGGING_THIS_MODULE, "EPub TestB3", result5 )

    if 1: # specified module
        singleModule = 'eng-asv.epub'
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nEPub C/ Trying {singleModule}" )
        #myTestFolder = os.path.join( testFolder, singleModule+'/' )
        #testFilepath = os.path.join( testFolder, singleModule+'/', singleModule+'_utf8.txt' )
        testEPub( singleModule )

    if 0: # specified modules
        allModulesKeepDict = {}
        one = ( 'asv.ewb', )
        good = ( 'alb.ewb','amp.ewb','asv.ewb','bbe.ewb','cei.ewb','darby.ewb',
                'dn1933.ewb','dnb1930.ewb','drv.ewb',
                'esv.ewb','esv.ewb_0','esv.ewb_2',
                'fn1938.ewb', 'hcv.ewb','kar.ewb','kjv.ewb',
                'lsg.ewb','luth1545.ewb', 'maori.ewb', 'mbtv.ewb',
                'nasb.ewb','niv.ewb','nkjv.ewb', 'sv1917.ewb', 'TB.ewb',
                'vul.ewb', 'wb.ewb', 'ylt.ewb' )
        nonEnglish = (  )
        bad = ( 'aa.ewb','gkm.ewb','gnt.ewb','hcsb.ewb','msg.ewb','rsv.ewb' )
        allModules = good + bad
        for j, testFilename in enumerate( good ): # Choose one of the above: good, nonEnglish, bad, allModules
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nEPub D{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            allModulesKeepDict[testFilename] = testEPub( testFilename )
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE and len(allModulesKeepDict)>1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n\nCollected data blocks from all {len(allModulesKeepDict)} processed versions:" )
            # Print the various binary blocks together by block number
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, allModulesKeepDict['alb.ewb'].keys() )
            #for blockName in ('introBlock','moduleNameBlock','byte84','workNameBlock','workName','bookDataStartIndex','block0080','endBytes'):
            for blockName in allModulesKeepDict['alb.ewb'].keys():
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
                for moduleFilename,stuff in allModulesKeepDict.items():
                    if blockName in stuff:
                        index,result = stuff[blockName]
                        if blockName == 'introBlock': # Nice and consistent (32-bytes)
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockName, index, len(result), hexlify(result), result, moduleFilename, )
                            assert index == 0
                            assert result == b'EPub Bible Text\x1a\x02<\x00\x00\x00\xe0\x00\x00\x00'
                        elif blockName == 'moduleNameBlock':
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockName, index, len(result), hexlify(result), result, moduleFilename, )
                        elif blockName == 'byte84': # revision number or something ???
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockName, index, result, moduleFilename, )
                        #elif blockName in ('bookInfoBlock-1','bookInfoBlock-66'):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockName, index, len(result), hexlify(result), result, moduleFilename, )
                        elif blockName == 'workNameBlock':
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockName, index, len(result), hexlify(result), result, moduleFilename, )
                        elif blockName == 'length3':
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockName, index, result, moduleFilename, )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, result )
                            assert 26 <= result <= 32
                        elif blockName == 'workName':
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockName, index, len(result), result, moduleFilename )
                            assert index == 14876
                        elif blockName == 'workNameAppendage': # Nice and consistent (4-bytes)
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockName, index, len(result), hexlify(result), result, moduleFilename, )
                            assert len(result) == 6
                            assert result[:4] == b'QK\x03\x04'
                            assert result[4] < 16 # Length of uncompressed work name
                            assert result[5:] == b'\x00'
                        elif blockName == 'block0080': # Nice and consistent (4-bytes)
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockName, index, len(result), hexlify(result), result, moduleFilename, )
                            assert result == b'\x00\x00\x08\x00'
                        elif blockName == 'bookDataStartIndex':
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockName, index, result, moduleFilename, )
                            assert 14902 <= result <= 14908
                        elif blockName == 'endBytes': # Nice and consistent (16-bytes)
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockName, index, len(result), hexlify(result), result, moduleFilename, )
                            assert result == b'\x18:\x00\x00\x00\x00\x00\x00ezwBible' # b'183a000000000000657a774269626c65'
                        elif not blockName.startswith( 'bookInfoBlock-' ) \
                        and not blockName.startswith( 'bookExtra-' ):
                            # Shouldn't get here
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockName, index, len(result), hexlify(result), result, moduleFilename, )
                            if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"


    if 0: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [folderName for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( testEPub, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nEPub E{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testEPub( someFolder )
# end of EpubBible.fullDemo

if __name__ == '__main__':
    multiprocessing.set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of EpubBible.py
