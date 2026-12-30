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

Real modules vary a lot, e.g.,
  - ChapterSign can also be <hr> or <P align=center> (with the chapter number in the text after it),
        and the heading can include the book name, e.g., <h4>Genesis 1</h4> or <h4>Псалом 3</h4>
  - VerseSign is also used for the lines inside a verse, e.g., in poetry
  - Psalm titles can be between the chapter heading and the first verse
  - Strong's numbers (if StrongNumbers = Y) are in the text after the words, e.g., beginning H7225 or beginning 07225
  - Words of Jesus can be coloured, e.g., <font color='darkred'>
  - Some have words in angle brackets which are part of the text, e.g., хлеб и вино <и елей> умножились

The loader converts the markup to USFM, and anything that USFM doesn't have a place for is counted (see Internals/NotKept.py).

See sample modules at https://github.com/BibleQuote/BibleQuote-Modules
"""

LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "BibleQuoteBible"
PROGRAM_NAME = "BibleQuote Bible format handler"
PROGRAM_VERSION = '0.03'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


import difflib
import logging
import os
import re
from pathlib import Path
from html import unescape

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Internals.NotKept import countNotKept, removeAndCount
import bos_books_codes_py
from BibleOrgSys.Formats.BebliaXMLBible import getPlainVerses
from BibleOrgSys.Formats.theWordBible import convertTheWordWordTags, nestCharacterMarkers


FILENAME_ENDINGS_TO_IGNORE = ('.ZIP.GO', '.ZIP.DATA',) # Must be UPPERCASE
EXTENSION_TO_IGNORE = ( 'ASC', 'BAK', 'BAK2', 'BAK3', 'BAK4', 'BBLX', 'BC', 'CCT', 'CSS', 'DOC', 'DTS',
                    'ESFM', 'JAR', 'LDS', 'LOG', 'MYBIBLE', 'NT','NTX', 'ODT', 'ONT','ONTX', 'OSIS', 'OT','OTX', 'PDB',
                    'SAV', 'SAVE', 'STY', 'SSF', 'USFM', 'USFX', 'USX', 'VRS', 'YET', 'XML', 'ZIP', ) # Must be UPPERCASE and NOT begin with a dot


HTML_TAG_NAMES = 'a|abbr|acronym|address|b|base|basefont|big|blockquote|body|br|caption|center|cite|code|col|colgroup|dd|del|dfn|div|dl|dt|em|font|h[1-6]|head|hr|html|i|img|ins|' \
                'kbd|li|link|meta|nobr|ol|p|pre|q|rtl|s|samp|script|small|span|strike|strong|style|sub|sup|table|tbody|td|tfoot|th|thead|title|tr|tt|u|ul|var|W[GHT][^<>]*'
HTML_CHARACTER_MARKERS = { 'i':'it', 'em':'em', 'b':'bd', 'strong':'bd', 'u':'ul', 'small':'sc', 'sup':'sup' }
WORDS_OF_JESUS_COLOURS = ('red','darkred','maroon','crimson','purple','#ff0000','#8b0000','#800000','#800080','#c00000','#cc0000','#990000') # Only in the New Testament
ESCAPED_VERSE_SIGN = '\x01' # For a verse number that isn't after the usual verse sign
VERSE_NUMBER_RE = re.compile( r'\s*(?P<open>(?:<(?:sup|b|strong|small|font|span|i)\b[^<>]*>\s*)*)(?P<number>\d{1,3}[a-z]?(?:\s?[-–—]\s?\d{1,3}[a-z]?)?)(?=\s|<|$|[.):])'
                                r'(?P<close>(?:\s*</(?:sup|b|strong|small|font|span|i)\s*>)*)(?:[.):](?=\s|<|$))?', re.IGNORECASE )
# These are only given in Russian in modules with the deuterocanonical books (In Russian, 1 Ezra is Ezra)
RUSSIAN_DEUTEROCANON_NAMES = { '2ездр':'GES', '2езд':'GES', '2ез':'GES', '3ездр':'LES', '3езд':'LES', '3ез':'LES',
        '1макк':'MA1', '1мак':'MA1', '2макк':'MA2', '2мак':'MA2', '3макк':'MA3', '3мак':'MA3', '4макк':'MA4', '4мак':'MA4',
        'тов':'TOB', 'товит':'TOB', 'иудиф':'JDT', 'иудифь':'JDT', 'вар':'BAR', 'варух':'BAR', 'посл.иер':'LJE', 'посл.иерем':'LJE',
        'прем.сол':'WIS', 'премудр':'WIS', 'премудрость':'WIS', 'сир':'SIR', 'сирах':'SIR' }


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
            for k,value in self.iniMeta.items():
                if value and k!='books' and not k.startswith( '_' ):
                    bq[k] = value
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

        abbreviations = []
        for bookMeta in books:
            BBB = self.__loadBook( bookMeta, encoding, chapterSign, verseSign )
            if BBB and bookMeta.get('ShortName'): abbreviations.append( f"{BBB}={bookMeta['ShortName']}" )
        if abbreviations: self.suppliedMetadata['BibleQuote']['BookAbbreviations'] = '; '.join( abbreviations ) # All the ones that a user could type

        # self.applySuppliedMetadata( 'BibleQuote' )  # 'BibleQuote' not a known generic metadata type
        self.doPostLoadProcessing()
    # end of BibleQuoteBible.load


    def __findBookCode( self, bookMeta:dict ) -> str|None:
        """
        Work out which book it is from the full name, the abbreviations (which can be in several languages),
            or else from the filename, e.g., 01_genesis.htm.
        """
        def tryName( name:str ) -> str|None:
            for nameTry in (name, name.title()):
                try: BBB = bos_books_codes_py.english_name_to_bos_book_code( nameTry )
                except Exception: BBB = None
                if BBB: return BBB
            return None

        fullName = bookMeta.get( 'FullName', '' ).strip()
        if fullName and (BBB := tryName( fullName )): return BBB
        shortNames = [token for token in bookMeta.get( 'ShortName', '' ).replace( ',', ' ' ).split()]
        for token in shortNames: # Check these first, because an English lookup could wrongly match part of the name
            if (BBB := RUSSIAN_DEUTEROCANON_NAMES.get( token.rstrip( '.' ).lower() )): return BBB
        for token in shortNames:
            token = token.rstrip( '.' )
            if len(token) >= 2 and (BBB := tryName( token )): return BBB
        if (match := re.match( r'(\d+)[_\-\s]*(.*)$', Path( bookMeta['PathName'] ).stem )):
            if (BBB := tryName( match.group(2).replace( '_', ' ' ).replace( '-', ' ' ).strip() )): return BBB
            bookList = [entry['PathName'] for entry in self.iniMeta['books']]
            if len(bookList) == 66 and bookList.index( bookMeta['PathName'] )+1 == int( match.group(1) ): # Other canons would have different numbering
                try: return bos_books_codes_py.get_bos_book_code_from_reference_number( int( match.group(1) ) )
                except Exception: return None
        return None
    # end of BibleQuoteBible.__findBookCode


    def __loadBook( self, bookMeta:dict, encoding:str, chapterSign:str, verseSign:str ) -> str|None:
        """
        Load the HTML file for one book.

        Returns the BOS book code, or None if the book couldn't be loaded.
        """
        pathname, fullName = bookMeta.get( 'PathName' ), bookMeta.get( 'FullName', '' ).strip()
        if not pathname: return None
        bookFilepath = self.sourceFolder.joinpath( pathname )
        if not os.access( bookFilepath, os.R_OK ): # Try for a case-insensitive match
            for name in os.listdir( self.sourceFolder ):
                if name.lower() == pathname.lower(): bookFilepath = self.sourceFolder.joinpath( name ); break
            else: # Maybe the name is slightly wrong, e.g., 66_revelation.htm instead of 66_revelations.htm
                listedNames = [entry['PathName'].lower() for entry in self.iniMeta['books']]
                candidates = [name for name in os.listdir( self.sourceFolder ) if name.lower() not in listedNames and name.lower().endswith( ('.htm','.html') )
                                and difflib.SequenceMatcher( None, name.lower(), pathname.lower() ).ratio() > 0.9]
                if len(candidates) == 1:
                    logging.warning( f"BibleQuoteBible: Using {candidates[0]!r} because there's no {pathname!r} in {self.sourceFolder}" )
                    bookFilepath = self.sourceFolder.joinpath( candidates[0] )
            if not os.access( bookFilepath, os.R_OK ):
                logging.error( f"BibleQuoteBible: missing book file {pathname!r} in {self.sourceFolder}" )
                countNotKept( 'missing book files' )
                return None

        BBB = self.__findBookCode( bookMeta )
        if not BBB:
            logging.error( f"BibleQuoteBible: Unable to map book {fullName!r} ({pathname}) to a BOS book code; skipping" )
            countNotKept( 'unknown books' )
            return None
        if BBB in self.books:
            logging.error( f"BibleQuoteBible: Already have a {BBB} book so can't load {fullName!r} ({pathname}); skipping" )
            countNotKept( 'books that seem to be the same as another book' )
            return None

        try: raw = bookFilepath.read_bytes()
        except OSError as err:
            logging.error( f"BibleQuoteBible: Unable to read {bookFilepath}: {err}" )
            countNotKept( 'unreadable book files' )
            return None
        for enc in (encoding, 'utf-8', 'cp1251', 'cp1252'):
            try: text = raw.decode( enc ); break
            except (UnicodeDecodeError, LookupError): continue
        else: text = raw.decode( 'latin-1' )
        text = text.lstrip( BibleOrgSysGlobals.BOM ).replace( '\r\n', '\n' ).replace( '\r', '\n' )

        thisBook = BibleBook( self, BBB )
        thisBook.objectNameString = 'BibleQuote Bible Book object'
        thisBook.objectTypeString = 'BibleQuote'
        thisBook.addLine( 'id', f'{bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()} - {self.name}' )
        if fullName:
            thisBook.addLine( 'h', fullName )
            thisBook.addLine( 'toc1', fullName )
        if (shortNames := bookMeta.get( 'ShortName', '' ).split()): thisBook.addLine( 'toc3', shortNames[0].rstrip( '.' ) )

        # Remove the parts of the file which aren't text
        text = removeAndCount( re.compile( r'<!--.*?-->', re.DOTALL ), text, 'comments' )
        text = re.sub( r'<!DOCTYPE[^>]*>|</?(?:html|head|body|meta|link)\b[^>]*>|<style\b.*?</style>|<script\b.*?</script>', '', text, flags=re.IGNORECASE|re.DOTALL )
        def keepTitle( match ) -> str: # Usually the title is just the book name again
            title = ' '.join( unescape( match.group(1) ).split() )
            return '' if _simplify( title ) == _simplify( fullName ) else f'<p>{match.group(1)}</p>'
        text = re.sub( r'<title\b[^>]*>(.*?)</title>', keepTitle, text, flags=re.IGNORECASE|re.DOTALL )
        text = re.sub( r'<(?!/?(?:' + HTML_TAG_NAMES + r')\b[^<>]*>)([^<>]*)>', r'&lt;\1&gt;', text, flags=re.IGNORECASE ) # Not HTML tags, so must be part of the text
        text = re.sub( r'<a\s+href="?verse (\d+)"?>\s*\1\s*</a>', f'{ESCAPED_VERSE_SIGN}\\1 ', text, flags=re.IGNORECASE ) # The first verse of the psalms in the Slavonic Bible
        if self.iniMeta.get( 'StrongNumbers', '' ).upper().startswith( 'Y' ): text = _convertStrongsNumbers( BBB, text )

        # Divide into chapters, and then into verses (or lines within verses)
        chapterRE, verseRE = _makeSignRE( chapterSign ), _makeSignRE( verseSign )
        chapterTag = re.match( r'<?\s*(\w*)', chapterSign ).group(1) or 'h4'
        text = re.sub( rf'({chapterRE.pattern}[^<>\n]*\d[^<>\n]*){chapterRE.pattern}(?=[ \t]*\n)', rf'\1</{chapterTag}>', text, flags=re.IGNORECASE ) # Fix <h4>Isaiah 2<h4>
        preamble, *chapters = chapterRE.split( text )
        if not chapters and re.search( r'\d', preamble ): preamble, chapters = '', [f'1\n{preamble}'] # e.g., a one-chapter book
        self.__addPreamble( thisBook, verseRE, preamble )
        headingRE = re.compile( rf'((?:(?!</{chapterTag}\b|<(?:p|br|h\d|hr|div)\b|{ESCAPED_VERSE_SIGN}).)*)(?:</{chapterTag}\s*>)?', re.IGNORECASE|re.DOTALL )
        if len(chapters) > 1 and not re.search( r'\d', headingRE.match( chapters[0] ).group(1) ) \
        and re.search( r'\b0*1\b', _toPlainText( headingRE.match( chapters[1] ).group(1) ) ): # e.g., the prologue to Sirach
            match = headingRE.match( chapters[0] )
            if (heading := _toPlainText( match.group(1) )): thisBook.addLine( 'is1', heading )
            self.__addPreamble( thisBook, verseRE, chapters.pop( 0 )[match.end():], 'ip' )

        state = { 'V':None, 'openFont':False, 'supNumbers':bool( re.search( verseRE.pattern + r'\s*<sup\b[^>]*>\s*\d', text, re.IGNORECASE ) ), 'haveVerses':False, 'pending':[] }
        C = None
        for ix,chapterText in enumerate( chapters ):
            # The chapter heading goes up to the end tag (or else to the next block)
            match = headingRE.match( chapterText )
            if not chapterText[match.end():].strip() and ix+1 < len(chapters) \
            and _toPlainText( headingRE.match( chapters[ix+1] ).group(1) ) == _toPlainText( match.group(1) ): continue # An empty chapter heading which is then repeated
            C, label, extra = _parseChapterHeading( match.group(1), C, fullName, (self.iniMeta.get( 'ChapterString', '' ), self.iniMeta.get( 'ChapterStringPs', '' )) )
            thisBook.addLine( 'c', str(C) )
            if label: thisBook.addLine( 'cl', _toPlainText( label ) )
            state['V'] = None
            state['pending'] = [('p','')]
            pieces = re.split( f'({verseRE.pattern}|{ESCAPED_VERSE_SIGN})', (extra+'\n' if extra else '') + chapterText[match.end():], flags=re.IGNORECASE )
            self.__addText( thisBook, BBB, state, '', pieces[0] )
            for sign,piece in zip( pieces[1::2], pieces[2::2] ):
                self.__addText( thisBook, BBB, state, sign, piece )

        if not state['haveVerses']:
            logging.error( f"BibleQuoteBible: No verses found in {bookFilepath} ({fullName})" )
            countNotKept( 'books without any verses' )
            return None
        if str(bookMeta.get( 'ChapterQty', '' )).isdigit() and int(bookMeta['ChapterQty']) != len(chapters):
            logging.warning( f"BibleQuoteBible: Expected {bookMeta['ChapterQty']} chapters in {BBB} but found {len(chapters)}" )
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  BibleQuote loading {BBB} ({fullName})…" )
        self.stashBook( thisBook )
        return BBB
    # end of BibleQuoteBible.__loadBook


    def __addPreamble( self, thisBook, verseRE, preamble:str, marker:str='' ) -> None:
        """
        Add any titles or introduction before the first chapter.
        """
        haveTitle = False
        for piece in re.split( verseRE.pattern + r'|</?(?:p|br|h\d|div)\b[^>]*>', preamble, flags=re.IGNORECASE ):
            for ix,line in enumerate( _convertHtmlText( thisBook.BBB, piece ).split( '\\NL*' ) ):
                if ix: line = line.partition( ' ' )[2]
                if not line.strip(): continue
                if marker or len(line) > 100: thisBook.addLine( 'ip', line.strip() )
                else:
                    thisBook.addLine( 'mt2' if haveTitle else 'mt1', line.strip() )
                    haveTitle = True
    # end of BibleQuoteBible.__addPreamble


    def __addText( self, thisBook, BBB:str, state:dict, sign:str, text:str ) -> None:
        """
        Add the text for one verse (or for one line in a verse, or for the text before the first verse).
        """
        def addPending() -> None:
            for marker,contents in state['pending']: thisBook.addLine( marker, contents )
            state['pending'] = []

        verseNumber = None
        if sign:
            match = VERSE_NUMBER_RE.match( text )
            if match and (sign == ESCAPED_VERSE_SIGN or not state['supNumbers'] or '<sup' in match.group('open').lower()):
                openTags, closeTags = re.findall( r'<(\w+)', match.group('open') ), re.findall( r'</(\w+)', match.group('close') )
                if len(closeTags) <= len(openTags) and (closeTags or not openTags or re.match( r'\s', text[match.end('number'):] )):
                    # Any tags that aren't closed again straight after the number are for the text
                    keep = re.findall( r'<[^<>]*>', match.group('open') )[:len(openTags)-len(closeTags)]
                    verseNumber = match.group('number').replace( '–', '-' ).replace( '—', '-' ).replace( ' ', '' )
                    verseNumber = re.sub( r'(?<![0-9])0+(?=[0-9])', '', verseNumber )
                    text = ''.join( keep ) + text[match.end():]

        wasOpen = state['openFont']
        firstFontTag = re.search( r'<(/?)font\b', text, re.IGNORECASE )
        if wasOpen and firstFontTag and firstFontTag.group(1): text = wasOpen + text # The words of Jesus continue from the previous verse
        fontTags = re.findall( r'</?font\b[^>]*>', text, re.IGNORECASE )
        state['openFont'] = fontTags[-1] if fontTags and not fontTags[-1].startswith( '</' ) else ''

        first, *others = _convertHtmlText( BBB, text ).split( '\\NL*' )
        first = first.strip()
        if verseNumber: # It's a new verse
            addPending()
            thisBook.addLine( 'v', f'{verseNumber} {first}' )
            state['V'], state['haveVerses'] = verseNumber, True
        elif state['V'] is None: # It's before the first verse
            if first:
                if BBB == 'PSA' or len(first) <= 100:
                    thisBook.addLine( 'd' if BBB=='PSA' else 's1', first )
                else: # e.g., the prologue to Sirach
                    addPending()
                    thisBook.addLine( 'v~', first )
                    state['pending'] = [('p','')]
        elif first: # It's a new line in the same verse
            if not re.search( r'\w', first ): # but just the closing quote marks, etc.
                others.insert( 0, f'm {first}' )
            else:
                state['pending'] = state['pending'] or [('m','')]
                addPending()
                thisBook.addLine( 'v~', first )
        for other in others:
            marker, _space, contents = other.partition( ' ' )
            contents = contents.strip()
            if state['V'] is None and contents: # Still before the first verse
                thisBook.addLine( 'd' if BBB=='PSA' else marker if marker=='s1' else 'ip' if len(contents)>100 else 's1', contents )
            elif marker == 's1' and contents:
                thisBook.addLine( 's1', contents )
                state['pending'] = [('p','')]
            elif contents:
                if not re.search( r'\w', contents ): # Just punctuation, so don't start a new line for it
                    thisBook.addLine( 'v~', contents )
                    if marker == 'p': state['pending'] = [('p','')]
                else:
                    state['pending'] = [(marker,'')] if marker=='p' or not state['pending'] else state['pending']
                    addPending()
                    thisBook.addLine( 'v~', contents )
            elif marker == 'p' and state['V'] is not None: state['pending'] = [('p','')] # For whatever comes next
    # end of BibleQuoteBible.__addText
# end of BibleQuoteBible class


def _simplify( name:str ) -> str:
    """ For comparing names """
    return re.sub( r'[\W_]+', '', name ).lower()


def _toPlainText( html:str ) -> str:
    return ' '.join( unescape( re.sub( r'<[^<>]*>', '', html ) ).split() )


def _makeSignRE( sign:str ) -> re.Pattern:
    """
    Make a regular expression for finding the ChapterSign or VerseSign from the ini file, e.g., <h4>, <P align=center>, or p.

    If the sign has attributes, e.g., <P align=center>, then only tags with those match it.
    If it has none, tags with alignments don't match it.
    """
    tagName, attributes = re.match( r'<?\s*(\w*)\s*([^>]*)', sign ).groups()
    attributes = [re.escape( attribute.replace( '"', '' ).replace( "'", '' ) ) for attribute in attributes.split()]
    if attributes: return re.compile( rf'<\s*{tagName}\b' + ''.join( rf'(?=[^>]*{attribute.replace( "=", "=[^a-z0-9]?" )})' for attribute in attributes ) + r'[^>]*>', re.IGNORECASE )
    return re.compile( rf'<\s*{tagName}\b(?![^>]*\balign=)(?!\s*/)[^>]*(?<!/)>', re.IGNORECASE )
# end of _makeSignRE


def _parseChapterHeading( heading:str, previousC:int|None, fullName:str, chapterStrings:tuple ) -> tuple[int,str,str]:
    """
    Get the chapter number out of a chapter heading, e.g., '1', 'Genesis 1', 'Псалом 3', or '1. Зача́ло 1.'

    Returns the chapter number, any label (if it's not just the name of the book), and any extra text that follows the number.
    """
    plain = _toPlainText( heading )
    expectedC = 1 if previousC is None else previousC+1
    numbers = [int(number) for number in re.findall( r'\d+', plain )]
    if not numbers: return expectedC, plain, ''
    if expectedC in numbers: C = expectedC
    elif previousC is None and 0 in numbers: C = 0
    else:
        C = numbers[-1] if numbers[-1] > (previousC or 0) else numbers[0]
        logging.warning( f"BibleQuoteBible: Expected {fullName} chapter {expectedC} but found {plain!r}" )
    if (match := re.fullmatch( rf'(.*?)\s*\b0*{C}\W*', plain )):
        label = match.group(1)
        if not label or _simplify( label ) in [_simplify( name ) for name in (fullName, *chapterStrings)]: return C, '', ''
        if not label[0].isdigit(): return C, plain, ''
    if (match := re.match( rf'0*{C}\b(?![-–]\w)[.:]?\s*(.*)$', plain )): return C, '', match.group(1)
    return C, plain, ''
# end of _parseChapterHeading


def _convertStrongsNumbers( BBB:str, text:str ) -> str:
    """
    Change the Strong's numbers in the text, e.g., beginning H7225 God H430 (or older modules have beginning 07225 God 0430)
        into theWord tags after the words, e.g., beginning<WH7225> God<WH430>
    """
    if re.search( r'\s[GH]\d{1,5}\b', text ):
        text = re.sub( r'(?:^|\s+|(?<=>))([GH])0*(\d{1,5}(?:[a-z]\b)?)(?!\d)(\w?)', # The next word can be right against the number, e.g., G2532Он
                        lambda m: f'<W{m.group(1)}{m.group(2)}>' + (f' {m.group(3)}' if m.group(3) else ''), text )
        text = re.sub( r'(<W([GH])\d+[a-z]?>)\s+(8[678]\d\d|5[6-9]\d\d)\b', r'\1<WT\2\3>', text ) # Online Bible codes for verb forms, e.g., said H559 8799
        return re.sub( r'\s+0(\d{1,5})\b(?![.,:-]?\d)', r'<WH\1>', text ) # Some modules missed changing some of the older ones
    isOT = bos_books_codes_py.is_old_testament_nr( BBB )
    def convertNumber( match ) -> str:
        if match.group('verse'): return match.group( 0 ) # It's the verse number
        number = match.group('number')
        return f"<W{'H' if isOT or number.startswith( '0' ) else 'G'}{number.lstrip( '0' ) or '0'}>"
    return re.sub( r'(?P<verse><[^<>]*>\s*\d+\b)|(?<=[^\s>\d])(?:\s+)(?P<number>\d{1,5})\b(?![.,:-]?\d)|(?<=\d)\s+(?P<number2>\d{1,5})\b',
                    lambda m: f"<W{'H' if isOT or m.group('number2').startswith( '0' ) else 'G'}{m.group('number2').lstrip( '0' ) or '0'}>" if m.group('number2') else convertNumber( m ), text )
# end of _convertStrongsNumbers


def _convertHtmlText( BBB:str, html:str ) -> str:
    """
    Convert a piece of BibleQuote HTML to USFM.

    New lines are marked with \\NL* followed by the paragraph (or heading) marker.
    """
    if not html.strip(): return ''
    if '<W' in html: html = convertTheWordWordTags( html )
    result, openMarkers = [], [] # openMarkers has (HTML tag name, USFM marker or '')
    def closeAll() -> None:
        for _tagName,marker in reversed( openMarkers ):
            if marker: result.append( f'\\{marker}*' )
    def newLine( marker:str ) -> None: # Character formatting can't go over line breaks
        closeAll()
        result.append( f'\\NL*{marker} ' )
        for _tagName,marker in openMarkers:
            if marker: result.append( f'\\{marker} ' )

    linkTargets = []
    for piece in re.split( r'(<[^<>]*>)', html ):
        if not piece.startswith( '<' ) or not piece.endswith( '>' ):
            result.append( re.sub( r'\s+', ' ', unescape( piece ).replace( '\xa0', ' ' ) ) )
            continue
        slash, tagName, attributes = re.match( r'<\s*(/?)\s*([A-Za-z0-9]*)([^>]*)>', piece ).groups()
        tagName = tagName.lower()
        if tagName == 'br': newLine( 'm' )
        elif tagName in ('p','div'):
            if attributes.strip().startswith( '/' ): newLine( 'p' ) # <p/> is a blank line
            elif not slash: newLine( 'm' )
            elif result and result[-1].strip(): newLine( 'm' )
        elif re.fullmatch( 'h[1-6]', tagName ): newLine( 'm' if slash else 's1' )
        elif tagName in ('tr','li'):
            if not slash: newLine( 'm' )
        elif tagName in ('td','th'): result.append( ' ' )
        elif tagName == 'img':
            source = re.search( r'''src\s*=\s*["']?([^"'\s>]+)''', attributes, re.IGNORECASE )
            if source: result.append( f'\\fig |src="{source.group(1)}"\\fig*' )
        elif slash:
            for ix in range( len(openMarkers)-1, -1, -1 ):
                if openMarkers[ix][0] == tagName:
                    marker = openMarkers.pop( ix )[1]
                    if marker == 'jmp': result.append( f'|link-href="{linkTargets.pop()}"\\jmp*' if linkTargets else '\\jmp*' )
                    elif marker: result.append( f'\\{marker}*' )
                    break
        elif tagName in HTML_CHARACTER_MARKERS:
            openMarkers.append( (tagName,HTML_CHARACTER_MARKERS[tagName]) )
            result.append( f'\\{HTML_CHARACTER_MARKERS[tagName]} ' )
        elif tagName == 'font':
            colour = re.search( r'''color\s*=\s*["']?([^"'\s>]+)''', attributes, re.IGNORECASE )
            marker = 'wj' if colour and colour.group(1).lower() in WORDS_OF_JESUS_COLOURS and bos_books_codes_py.is_new_testament_nr( BBB ) else ''
            if marker: result.append( f'\\{marker} ' )
            elif colour: countNotKept( 'text colours' )
            if re.search( r'(face|size)\s*=', attributes, re.IGNORECASE ): countNotKept( 'font names and sizes' )
            openMarkers.append( (tagName,marker) )
        elif tagName == 'a':
            target = re.search( r"""href\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", attributes, re.IGNORECASE )
            if target:
                linkTargets.append( next( group for group in target.groups() if group is not None ).replace( '"', '' ) )
                openMarkers.append( (tagName,'jmp') )
                result.append( '\\jmp ' )
        elif tagName == 'hr': countNotKept( 'horizontal lines' )
        else:
            countNotKept( f'‘{tagName}’ tags' )
            openMarkers.append( (tagName,'') )
    closeAll()
    text = ''.join( result )
    for _repeat in range( 3 ): text = re.sub( r'\\(\w+) (\s*)\\\1\*', r'\2', text ) # Remove empty fields
    text = re.sub( r'(\\(?!NL)\w+) \s+', r'\1 ', re.sub( r'  +', ' ', text ) )
    text = re.sub( r'\s+((?:\\\w+\*)+)(?=\s*(?:\\NL|$))', r'\1', text ) # No spaces before closing markers at the end of lines
    return nestCharacterMarkers( text ) if text.count( '\\' ) > 2 else text
# end of _convertHtmlText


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
    copyrightText = ' '.join( (copyrightText or BibleObject.getExportSetting( 'Copyright' )).split() ) # On one line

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
        chapters = getPlainVerses( BBB, bookObject )
        if not chapters: continue # e.g., front matter or a glossary
        bookEntries.append((refNum, BBB, englishName, filename, chapters))
    bookEntries.sort(key=lambda x: (x[0] if isinstance(x[0],int) else 999, x[2]))

    # Write ini
    iniPath = outputFolderpath.joinpath('bibleqt.ini')
    with open(iniPath, 'wt', encoding='utf-8') as ini:
        ini.write(f"BibleName = {bibleName}\n")
        ini.write(f"BibleShortName = {bibleShortName}\n")
        ini.write(f"Copyright = {copyrightText}\n\n")
        ini.write("Bible = Y\n")
        for fieldName,isIncluded in ( ('OldTestament',bos_books_codes_py.is_old_testament_nr), ('NewTestament',bos_books_codes_py.is_new_testament_nr),
                                        ('Apocrypha',bos_books_codes_py.is_deuterocanon_nr) ):
            ini.write( f"{fieldName} = {'Y' if any( isIncluded( bookEntry[1] ) for bookEntry in bookEntries ) else 'N'}\n" )
        ini.write("StrongNumbers = N\n\n")
        ini.write("DefaultEncoding = utf-8\n\n")
        ini.write("ChapterSign = <h4>\n")
        ini.write("VerseSign = <p>\n\n")
        ini.write(f"BookQty = {len(bookEntries)}\n\n")
        for refNum, BBB, englishName, filename, chapters in bookEntries:
            ini.write(f"PathName = {filename}\n")
            ini.write(f"FullName = {englishName}\n")
            short = englishName[:3]
            ini.write(f"ShortName = {short}. {short} {englishName}\n")
            ini.write(f"ChapterQty = {len(chapters)}\n\n")

    # Write book files
    for refNum, BBB, englishName, filename, chapters in bookEntries:
        outPath = outputFolderpath.joinpath(filename)
        with open(outPath, 'wt', encoding='utf-8') as outf:
            for C,verses in chapters:
                outf.write( f"<h4>{C}</h4>\n" )
                for V,text in verses:
                    outf.write( f"<p><sup>{re.match( r'[0-9]+', V ).group()}</sup> {_escHtml( text )}\n" ) # Verse ranges just use the first number

    # Write a simple index page for browsing the module as a website
    indexPath = outputFolderpath.joinpath('index.html')
    with open(indexPath, 'wt', encoding='utf-8') as idx:
        idx.write(f'<!DOCTYPE html>\n<html lang="{BibleObject.getMetadata().shortLanguageCode or "und"}">\n<head>\n')
        idx.write(f'  <meta charset="utf-8" />\n  <title>{_escHtml(bibleName)}</title>\n')
        idx.write('  <meta name="viewport" content="width=device-width, initial-scale=1" />\n')
        idx.write('  <style>body{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;line-height:1.5}h1{margin-bottom:.2rem}ul{columns:16rem;column-gap:2rem}li{margin:.2rem 0}</style>\n')
        idx.write('</head>\n<body>\n')
        idx.write(f'  <h1>{_escHtml(bibleName)}</h1>\n')
        if copyrightText:
            idx.write(f'  <p><small>{_escHtml(copyrightText)}</small></p>\n')
        idx.write('  <p>BibleQuote module files (also includes <code>bibleqt.ini</code>).</p>\n')
        idx.write('  <ul>\n')
        for refNum, BBB, englishName, filename, chapters in bookEntries:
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
