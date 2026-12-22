#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# BibleQuoteBible.py
#
# Module handling BibleQuote Bible modules (bibleqt.ini + per-book HTML/HTM files)
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading BibleQuote Bible modules.

A BibleQuote Bible module is a folder (often distributed as a .zip) containing:
  - bibleqt.ini  (module metadata and book list)
  - one HTML/HTM file per book

The ini is a flat key=value file. Common keys include:
  BibleName, BibleShortName, Copyright, DefaultEncoding,
  ChapterSign (e.g. <h4>), VerseSign (e.g. <p>), BookQty,
  then repeated per-book blocks: PathName, FullName, ShortName, ChapterQty.

Book HTML is typically fragment HTML, e.g.
  <h4>1</h4>
  <p><sup>1</sup> In the beginning...</p>   (or: <p>1 In the beginning...)
  <p><sup>2</sup> ...</p>

See sample modules at https://github.com/BibleQuote/BibleQuote-Modules
"""

LAST_MODIFIED_DATE = '2026-12-22' # by RJH
SHORT_PROGRAM_NAME = "BibleQuoteBible"
PROGRAM_NAME = "BibleQuote Bible format handler"
PROGRAM_VERSION = '0.01'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


import logging
import os
import re
from pathlib import Path
from html import unescape

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible, BibleBook
import bos_books_codes_py


FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA',) # Must be UPPERCASE
EXTENSION_TO_IGNORE = ( 'ASC', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'BBLX', 'BC', 'CCT', 'CSS', 'DOC', 'DTS',
                    'ESFM', 'JAR', 'LDS', 'LOG', 'MYBIBLE', 'NT','NTX', 'ODT', 'ONT','ONTX', 'OSIS', 'OT','OTX', 'PDB',
                    'SAV', 'SAVE', 'STY', 'SSF', 'USFM', 'USFX', 'USX', 'VRS', 'YET', 'XML', 'ZIP', ) # Must be UPPERCASE and NOT begin with a dot


def _findBibleQtIni( folderpath:Path|str ) -> Path|None:
    """Return the path to bibleqt.ini (case-insensitive) in folderpath, or None."""
    folderpath = Path( folderpath )
    try:
        for name in os.listdir( folderpath ):
            if name.lower() == 'bibleqt.ini':
                return folderpath.joinpath( name )
    except (PermissionError, FileNotFoundError, NotADirectoryError):
        return None
    return None


def _parseBibleQtIni( iniFilepath:Path ) -> dict:
    """
    Parse a BibleQuote bibleqt.ini file into a dict with metadata and a 'books' list.
    """
    # Try declared encoding later? For now read as bytes and decode best-effort.
    raw = iniFilepath.read_bytes()
    # Strip BOM
    if raw.startswith(b'\xef\xbb\xbf'):
        text = raw.decode('utf-8-sig', errors='replace')
        defaultEncoding = 'utf-8'
    else:
        # Try utf-8 first, then cp1251 (common for Russian modules), then latin-1
        text = None
        for enc in ('utf-8','cp1251','cp1252','latin-1'):
            try:
                text = raw.decode(enc)
                defaultEncoding = enc
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw.decode('latin-1', errors='replace')
            defaultEncoding = 'latin-1'

    meta = {'_encoding': defaultEncoding, 'books': []}
    # First pass: gather key/value pairs in order (ini may repeat PathName/FullName/ShortName/ChapterQty)
    lines = text.replace('\r\n','\n').replace('\r','\n').split('\n')
    # Honour DefaultEncoding from file if present
    for line in lines:
        if '=' in line:
            k,v = line.split('=',1)
            if k.strip().lower() == 'defaultencoding' and v.strip():
                enc = v.strip()
                if enc.lower() != defaultEncoding.lower():
                    try:
                        text2 = raw.lstrip(b'\xef\xbb\xbf').decode(enc, errors='replace')
                        text = text2
                        defaultEncoding = enc
                        lines = text.replace('\r\n','\n').replace('\r','\n').split('\n')
                        meta['_encoding'] = defaultEncoding
                    except Exception:
                        pass
                break

    currentBook = None
    for line in lines:
        line = line.strip()
        if not line or line.startswith(';') or line.startswith('#'):
            continue
        if '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        value = value.strip()
        kl = key.lower()
        if kl == 'pathname':
            # Start a new book block
            if currentBook and currentBook.get('PathName'):
                meta['books'].append(currentBook)
            currentBook = {'PathName': value}
        elif kl in ('fullname','shortname','chapterqty') and currentBook is not None:
            currentBook[key] = value
        elif kl == 'pathname': # handled above
            pass
        else:
            # Global/meta key (keep first occurrence)
            if key not in meta:
                meta[key] = value
            # Some modules put book fields before PathName? unlikely; ignore
    if currentBook and currentBook.get('PathName'):
        meta['books'].append(currentBook)
    return meta


def BibleQuoteBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ):
    """
    Given a folder, search for BibleQuote Bible module folders/files.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number found.

    if autoLoad is true and exactly one BibleQuote Bible is found,
        returns the loaded BibleQuoteBible object.
    """
    fnPrint( DEBUGGING_THIS_MODULE, f"BibleQuoteBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"BibleQuoteBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"BibleQuoteBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    foundFolders, foundFiles = [], []

    def lookForBibleQuoteBible( folderpath ):
        iniPath = _findBibleQtIni( folderpath )
        if iniPath is None:
            return False
        if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
            # Confirm it looks like a Bible module (has Bible=Y and/or PathName/BookQty)
            try:
                meta = _parseBibleQtIni( iniPath )
            except Exception:
                return False
            isBible = str(meta.get('Bible','')).upper().startswith('Y') or meta.get('BookQty') or meta.get('books')
            if not isBible:
                return False
        foundFiles.append( str(folderpath) )
        return True

    # Check the given folder itself
    lookForBibleQuoteBible( givenFolderName )

    # Also check one level down (a common case: zip contains a single module folder)
    if not foundFiles:
        for something in os.listdir( givenFolderName ):
            somepath = os.path.join( givenFolderName, something )
            if os.path.isdir( somepath ):
                if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS: continue
                if lookForBibleQuoteBible( somepath ):
                    foundFolders.append( something )

    if foundFolders and len(foundFiles) == 1:
        # found inside a single subfolder
        pass

    if len( foundFiles ) == 1:
        if autoLoad or autoLoadBooks:
            uB = BibleQuoteBible( foundFiles[0], givenName=os.path.basename(foundFiles[0]) )
            if autoLoadBooks: uB.load()
            return uB
        return 1
    elif len( foundFiles ) > 1:
        if autoLoad or autoLoadBooks:
            if BibleOrgSysGlobals.verbosityLevel > 1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Found multiple '{len(foundFiles)}' {PROGRAM_NAME} modules in '{givenFolderName}' -- choosing first one!" )
            uB = BibleQuoteBible( foundFiles[0], givenName=os.path.basename(foundFiles[0]) )
            if autoLoadBooks: uB.load()
            return uB
        return len( foundFiles )
    return None
# end of BibleQuoteBibleFileCheck


class BibleQuoteBible( Bible ):
    """
    Class for reading, validating, and converting BibleQuote Bible modules.
    """
    def __init__( self, sourceFolder, givenName=None, encoding:str|None=None ) -> None:
        fnPrint( DEBUGGING_THIS_MODULE, f"BibleQuoteBible.__init__( {sourceFolder!r}, {givenName!r}, {encoding!r} )" )

        Bible.__init__( self )
        self.objectNameString = 'BibleQuote Bible object'
        self.objectTypeString = 'BibleQuote'

        self.sourceFolder = Path( sourceFolder )
        self.givenName = givenName or self.sourceFolder.name
        self.iniFilepath = _findBibleQtIni( self.sourceFolder )
        self.sourceFilepath = str(self.iniFilepath) if self.iniFilepath else str(self.sourceFolder)
        self.encoding = encoding

        self.name = self.givenName
        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['BibleQuote'] = {}

        self.iniMeta = {}
        if self.iniFilepath and os.access( self.iniFilepath, os.R_OK ):
            try:
                self.iniMeta = _parseBibleQtIni( self.iniFilepath )
            except Exception as err:
                logging.critical( f"BibleQuoteBible: Unable to parse {self.iniFilepath}: {err}" )
            # apply metadata
            bq = self.suppliedMetadata['BibleQuote']
            for k in ('BibleName','BibleShortName','Copyright','ModuleName','ModuleAuthor','ModuleVersion','DefaultEncoding','ChapterSign','VerseSign','Language','StrongNumbers'):
                if self.iniMeta.get(k):
                    bq[k] = self.iniMeta[k]
            if bq.get('BibleName'):
                self.name = bq['BibleName']
            elif bq.get('ModuleName'):
                self.name = bq['ModuleName']
            if not self.encoding:
                self.encoding = self.iniMeta.get('DefaultEncoding') or self.iniMeta.get('_encoding') or 'utf-8'
        else:
            logging.critical( f"BibleQuoteBible: No readable bibleqt.ini in {self.sourceFolder}" )

        self.doPostLoadProcessing()
    # end of BibleQuoteBible.__init__


    def load( self ) -> None:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading BibleQuote Bible from {self.sourceFolder}…" )

        if self.suppliedMetadata is None: self.suppliedMetadata = {}
        self.suppliedMetadata['BibleQuote'] = self.suppliedMetadata.get('BibleQuote', {})

        if not self.iniMeta:
            if self.iniFilepath:
                self.iniMeta = _parseBibleQtIni( self.iniFilepath )
            else:
                logging.error( "BibleQuoteBible.load: no ini metadata" )
                return

        books = self.iniMeta.get('books', [])
        if not books:
            logging.error( f"BibleQuoteBible.load: no books listed in {self.iniFilepath}" )
            return

        encoding = self.encoding or self.iniMeta.get('DefaultEncoding') or self.iniMeta.get('_encoding') or 'utf-8'
        chapterSign = (self.iniMeta.get('ChapterSign') or '<h4>').strip()
        verseSign = (self.iniMeta.get('VerseSign') or '<p>').strip()

        for bookMeta in books:
            self.__loadBook( bookMeta, encoding, chapterSign, verseSign )

        # self.applySuppliedMetadata( 'BibleQuote' )  # 'BibleQuote' not a known generic metadata type
        self.doPostLoadProcessing()
    # end of BibleQuoteBible.load


    def __loadBook( self, bookMeta:dict, encoding:str, chapterSign:str, verseSign:str ) -> None:
        pathname = bookMeta.get('PathName')
        if not pathname:
            return
        bookFilepath = self.sourceFolder.joinpath( pathname )
        if not os.access( bookFilepath, os.R_OK ):
            # Try case-insensitive match
            target = pathname.lower()
            found = None
            try:
                for name in os.listdir(self.sourceFolder):
                    if name.lower() == target:
                        found = self.sourceFolder.joinpath(name); break
            except Exception:
                pass
            if found: bookFilepath = found
            else:
                logging.warning( f"BibleQuoteBible: missing book file {pathname!r} in {self.sourceFolder}" )
                return

        fullName = bookMeta.get('FullName','')
        shortName = bookMeta.get('ShortName','')

        # Map to BOS BBB via name / filename
        BBB = None
        # 1) try full name
        for candidate in (fullName,):
            if not candidate: continue
            for nameTry in (candidate, candidate.strip(), candidate.strip().title()):
                try:
                    BBB = bos_books_codes_py.english_name_to_bos_book_code( nameTry )
                except Exception:
                    BBB = None
                if BBB: break
            if BBB: break
        # 2) try first short name token
        if not BBB and shortName:
            for token in shortName.replace('.', ' ').replace(',', ' ').split():
                token = token.strip()
                if not token or len(token) < 2: continue
                for nameTry in (token, token.title()):
                    try:
                        BBB = bos_books_codes_py.english_name_to_bos_book_code( nameTry )
                    except Exception:
                        BBB = None
                    if BBB: break
                if BBB: break
        # 3) try filename stem (common "01_genesis" / "66_revelations" pattern)
        if not BBB:
            stem = Path(pathname).stem
            m = re.match(r'^(\d+)[_\-\s]*(.+)$', stem)
            if m:
                refNum = int(m.group(1))
                namePart = m.group(2).replace('_',' ').replace('-',' ').strip()
                for nameTry in (namePart, namePart.title()):
                    try:
                        BBB = bos_books_codes_py.english_name_to_bos_book_code( nameTry )
                    except Exception:
                        BBB = None
                    if BBB: break
                if not BBB:
                    try:
                        BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( refNum )
                    except Exception:
                        BBB = None
        if not BBB:
            logging.warning( f"BibleQuoteBible: Unable to map book {fullName!r} ({pathname}) to a BOS book code; skipping" )
            return

        # Read file
        try:
            raw = bookFilepath.read_bytes()
        except Exception as err:
            logging.error( f"BibleQuoteBible: Unable to read {bookFilepath}: {err}" )
            return
        # decode
        text = None
        for enc in (encoding, 'utf-8-sig','utf-8','cp1251','cp1252','latin-1'):
            if not enc: continue
            try:
                text = raw.decode(enc)
                break
            except Exception:
                continue
        if text is None:
            text = raw.decode('latin-1', errors='replace')
        text = text.replace('\r\n','\n').replace('\r','\n')

        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'BibleQuote Bible Book object'
        thisBook.objectTypeString = 'BibleQuote'

        C = V = None
        haveVerses = False
        # Determine chapter/verse tag names (e.g. h4, p)
        chapTag = re.sub(r'[<>\s/]','', chapterSign).lower() or 'h4'
        verseTag = re.sub(r'[<>\s/]','', verseSign).lower() or 'p'

        # Parse line-ish: split by tags we care about
        # Strategy: find chapter markers and verse markers
        # Chapter: <h4>n</h4> or <h4>n
        chapRe = re.compile(r'<\s*'+re.escape(chapTag)+r'[^>]*>\s*(\d+)\s*(?:<\s*/\s*'+re.escape(chapTag)+r'\s*>)?', re.IGNORECASE)
        # Verse: <p>... until next <p> or <h4> or end. We'll iterate through markers.
        # Build a token stream of (kind, number, content)
        # Simpler: scan for chapter and verse markers
        # Use a combined regex
        tokenRe = re.compile(
            r'(<\s*'+re.escape(chapTag)+r'[^>]*>\s*\d+\s*(?:<\s*/\s*'+re.escape(chapTag)+r'\s*>)?)'
            r'|(<\s*'+re.escape(verseTag)+r'[^>]*>)',
            re.IGNORECASE)

        # We'll walk the text by verse markers
        # First, split into chunks by verseSign occurrences and chapterSign occurrences
        # A pragmatic approach:
        # - find all chapter headings
        # - find all verse starts
        # But easier: iterate over lines/tags
        # Replace <br> with space, strip other tags inside verses
        # Walk sequentially
        pos = 0
        # collect segments: (type, chapNum/None, verseNum/None, text)
        segments = []
        # find chapter markers positions
        markers = [] # (pos, 'c', num, endpos) or (pos, 'v', None, endpos)
        for m in chapRe.finditer(text):
            markers.append((m.start(), 'c', m.group(1), m.end()))
        verseStartRe = re.compile(r'<\s*'+re.escape(verseTag)+r'[^>]*>', re.IGNORECASE)
        for m in verseStartRe.finditer(text):
            markers.append((m.start(), 'v', None, m.end()))
        markers.sort(key=lambda x: (x[0], 0 if x[1]=='c' else 1))

        for i, (mpos, kind, num, endpos) in enumerate(markers):
            nextPos = markers[i+1][0] if i+1 < len(markers) else len(text)
            content = text[endpos:nextPos]
            if kind == 'c':
                C = str(int(num))
                V = None
                thisBook.addLine('c', C)
            elif kind == 'v':
                if C is None:
                    C = '1'
                    thisBook.addLine('c', C)
                vText = content
                # extract verse number: leading <sup>n</sup> or leading digits
                vTextStripped = vText.lstrip()
                vnum = None
                supm = re.match(r'<\s*sup\s*[^>]*>\s*(\d+)\s*(?:[-–]\s*(\d+)\s*)?<\s*/\s*sup\s*>', vTextStripped, re.IGNORECASE)
                if supm:
                    vnum = supm.group(1)
                    vTextStripped = vTextStripped[supm.end():]
                else:
                    dm = re.match(r'(\d+)(?:[-–](\d+))?\s+', vTextStripped)
                    if dm:
                        vnum = dm.group(1)
                        vTextStripped = vTextStripped[dm.end():]
                if vnum is None:
                    # Maybe a continuation paragraph without a number; append to previous verse
                    cleaned = _cleanHtmlText(vTextStripped)
                    if cleaned and V is not None:
                        # append to last verse line
                        # simple approach: add as same verse continuation (p~)
                        thisBook.addLine('p~', cleaned)
                    continue
                V = str(int(vnum))
                cleaned = _cleanHtmlText(vTextStripped)
                thisBook.addLine('v', V + ' ' + cleaned)
                haveVerses = True

        if haveVerses:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  BibleQuote loading {BBB} ({fullName})…" )
            self.stashBook( thisBook )
        else:
            logging.warning( f"BibleQuoteBible: No verses found in {bookFilepath} ({fullName})" )
    # end of BibleQuoteBible.__loadBook
# end of BibleQuoteBible class


def _cleanHtmlText( s:str ) -> str:
    """Convert simple BibleQuote HTML fragment to plain text."""
    if not s:
        return ''
    # remove comments
    s = re.sub(r'<!--.*?-->', '', s, flags=re.DOTALL)
    # line breaks
    s = re.sub(r'<\s*br\s*/?\s*>', ' ', s, flags=re.IGNORECASE)
    # drop tags
    s = re.sub(r'<[^>]+>', '', s)
    s = unescape(s)
    # normalise whitespace
    s = s.replace('\xa0', ' ')
    s = re.sub(r'\s+', ' ', s).strip()
    return s


def createBibleQuoteModule( BibleObject, outputFolderpath:Path|str|None=None, controlDict:dict|None=None ) -> bool:
    """
    Export the BibleObject as a BibleQuote module (bibleqt.ini + per-book HTM files).
    """
    fnPrint( DEBUGGING_THIS_MODULE, f"createBibleQuoteModule( {BibleObject}, {outputFolderpath}, {controlDict} )" )

    if not BibleObject.books:
        logging.error( "BibleQuote export: no books to export" )
        return False

    if outputFolderpath is None:
        outputFolderpath = BibleOrgSysGlobals.DEFAULT_WRITEABLE_OUTPUT_FOLDERPATH.joinpath( 'BOS_BibleQuote_Export/' )
    if isinstance( outputFolderpath, str ): outputFolderpath = Path( outputFolderpath )
    if not os.access( outputFolderpath, os.F_OK ):
        os.makedirs( outputFolderpath )

    try: name = BibleObject.abbreviation or BibleObject.getAName() or 'Bible'
    except Exception: name = 'Bible'
    safeName = BibleOrgSysGlobals.makeSafeFilename( name )

    bibleName = str(BibleObject.getAName() or name)
    bibleShortName = str(BibleObject.abbreviation or name)[:20]
    copyrightText = ''
    if hasattr(BibleObject,'suppliedMetadata') and BibleObject.suppliedMetadata:
        for metaKey in ('BibleQuote','Generic'):
            meta = BibleObject.suppliedMetadata.get(metaKey, {}) or {}
            copyrightText = copyrightText or str(meta.get('Copyright') or meta.get('copyright') or '')

    # Collect books in order
    bookEntries = []
    for BBB, bookObject in BibleObject.books.items():
        try:
            refNum = bos_books_codes_py.get_reference_number( BBB )
        except Exception:
            refNum = 999
        try:
            englishName = bos_books_codes_py.get_english_name_nr( BBB )
        except Exception:
            englishName = BBB
        # filename
        if isinstance(refNum,int) and 1 <= refNum <= 66:
            filename = f"{refNum:02}_{englishName.lower().replace(' ','')}.htm"
        else:
            filename = f"{BibleOrgSysGlobals.makeSafeFilename(englishName)}.htm"
        # chapter count
        chapCount = 0
        for entry in bookObject._processedLines:
            if entry.getMarker() == 'c':
                chapCount += 1
        bookEntries.append((refNum, BBB, englishName, filename, chapCount, bookObject))
    bookEntries.sort(key=lambda x: (x[0] if isinstance(x[0],int) else 999, x[2]))

    # Write ini
    iniPath = outputFolderpath.joinpath('bibleqt.ini')
    with open(iniPath, 'wt', encoding='utf-8') as ini:
        ini.write(f"BibleName = {bibleName}\n")
        ini.write(f"BibleShortName = {bibleShortName}\n")
        ini.write(f"Copyright = {copyrightText}\n\n")
        ini.write("Bible = Y\n")
        ini.write("OldTestament = Y\n")
        ini.write("NewTestament = Y\n")
        ini.write("Apocrypha = N\n")
        ini.write("StrongNumbers = N\n\n")
        ini.write("DefaultEncoding = utf-8\n\n")
        ini.write("ChapterSign = <h4>\n")
        ini.write("VerseSign = <p>\n\n")
        ini.write(f"BookQty = {len(bookEntries)}\n\n")
        for refNum, BBB, englishName, filename, chapCount, bookObject in bookEntries:
            ini.write(f"PathName = {filename}\n")
            ini.write(f"FullName = {englishName}\n")
            short = englishName[:3]
            ini.write(f"ShortName = {short}. {short} {englishName}\n")
            ini.write(f"ChapterQty = {chapCount}\n\n")

    # Write book files
    for refNum, BBB, englishName, filename, chapCount, bookObject in bookEntries:
        outPath = outputFolderpath.joinpath(filename)
        with open(outPath, 'wt', encoding='utf-8') as outf:
            currentC = None
            currentV = None
            verseParts = []
            def flushVerse():
                nonlocal currentV, verseParts
                if currentC is not None and currentV is not None:
                    text = ' '.join(verseParts).strip()
                    outf.write(f"<p><sup>{currentV}</sup> { _escHtml(text) }\n")
                currentV = None
                verseParts = []
            for entry in bookObject._processedLines:
                marker = entry.getMarker()
                text = entry.getAdjustedText()
                if marker.startswith('¬'):
                    continue
                if marker == 'c':
                    flushVerse()
                    cStr = str(text).strip().split()[0] if text else '1'
                    try: currentC = int(cStr)
                    except ValueError:
                        digits = ''.join(ch for ch in cStr if ch.isdigit())
                        currentC = int(digits) if digits else (currentC or 0) + 1
                    outf.write(f"<h4>{currentC}</h4>\n")
                    currentV = None
                elif marker == 'v':
                    flushVerse()
                    vStr = str(text).strip().split()[0] if text else '1'
                    vStr = vStr.split('-')[0].split(',')[0]
                    digits = ''.join(ch for ch in vStr if ch.isdigit())
                    currentV = int(digits) if digits else 1
                    rest = str(text).strip()
                    parts = rest.split(None, 1)
                    verseParts = [parts[1]] if len(parts) > 1 else []
                elif marker in ('p','q','q1','q2','q3','m','pi','pi1','pi2','li','li1','nb','b'):
                    if currentV is not None and verseParts:
                        verseParts.append(' ')
                elif marker in ('s1','s2','s','r','d','mt','mt1','mt2','ms','mr','toc1','toc2','toc3','id','h','rem','c#','cl','vp'):
                    pass
                elif marker in ('v~','p~'):
                    if currentV is not None and text:
                        t = str(text).strip()
                        if t:
                            if verseParts: verseParts.append(' ')
                            verseParts.append(t)
                else:
                    if currentV is not None and text:
                        t = str(text).strip()
                        if t:
                            if verseParts: verseParts.append(' ')
                            verseParts.append(t)
            flushVerse()

    # Write a simple index page for browsing the module as a website
    indexPath = outputFolderpath.joinpath('index.html')
    with open(indexPath, 'wt', encoding='utf-8') as idx:
        idx.write('<!DOCTYPE html>\n<html lang="en">\n<head>\n')
        idx.write(f'  <meta charset="utf-8" />\n  <title>{_escHtml(bibleName)}</title>\n')
        idx.write('  <meta name="viewport" content="width=device-width, initial-scale=1" />\n')
        idx.write('  <style>body{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;line-height:1.5}h1{margin-bottom:.2rem}ul{columns:16rem;column-gap:2rem}li{margin:.2rem 0}</style>\n')
        idx.write('</head>\n<body>\n')
        idx.write(f'  <h1>{_escHtml(bibleName)}</h1>\n')
        if copyrightText:
            idx.write(f'  <p><small>{_escHtml(copyrightText)}</small></p>\n')
        idx.write('  <p>BibleQuote module files (also includes <code>bibleqt.ini</code>).</p>\n')
        idx.write('  <ul>\n')
        for refNum, BBB, englishName, filename, chapCount, bookObject in bookEntries:
            idx.write(f'    <li><a href="{_escHtml(filename)}">{_escHtml(englishName)}</a></li>\n')
        idx.write('  </ul>\n</body>\n</html>\n')

    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  BibleQuote export finished: {outputFolderpath}" )
    return True
# end of createBibleQuoteModule


def _escHtml( s:str ) -> str:
    return str(s).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')


def briefDemo() -> None:
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )
    testFolders = (
        BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'BibleQuoteTest/' ),
    )
    for testFolder in testFolders:
        if os.access( testFolder, os.R_OK ):
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nBibleQuote modules in {testFolder}/ :" )
            result = BibleQuoteBibleFileCheck( testFolder, autoLoadBooks=True )
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  BibleQuote check result: {result}" )
    BibleOrgSysGlobals.closedown( SHORT_PROGRAM_NAME, PROGRAM_VERSION )

if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support()
    briefDemo()
