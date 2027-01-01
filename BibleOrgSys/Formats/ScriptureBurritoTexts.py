#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# ScriptureBurritoTexts.py
#
# Module converting notes, commentaries, study questions, glosses, and other B/C/V texts from Scripture Burritos into USFM
#
# Copyright (C) 2027 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for converting the ingredients of a Scripture Burrito that aren't Bible text in USFM, USX, or USJ,
    but which do have some text for particular books, chapters, or verses.

Scripture Burrito doesn't specify the formats of these ingredients,
    so they're recognised by their structure, not by the flavor or the name of the burrito:
    1/ Tables (TSV, CSV, or a JSON list of objects) with a column of references,
            or else with columns for the chapter and the verse, e.g., notes, commentaries, and study questions
    2/ Markdown or plain text with a scope in the burrito metadata, e.g., book introductions or notes about a passage
    3/ JSON files with a gloss for each group of Hebrew or Greek words, i.e., juxtalinears

The texts are converted to ordinary USFM, so that everything else in BibleOrgSys can use them:
    SupportReference    m
    Quote               q1
    Occurrence          pi (only if it's more than 1, or negative)
    Note, Question      p (or s1, li1, etc. as appropriate)
    Response, etc.      mi (any other columns containing text)
    Picture             fig
    Gloss               words with unfoldingWord style alignments to the Hebrew or Greek words
Text about a whole book goes in the introduction, and text about a whole chapter goes before verse 1.
"""
from collections import Counter
import csv
import io
import json
import logging
from pathlib import PurePosixPath
import re
from typing import Callable, NamedTuple

import bos_books_codes_py


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = 'ScriptureBurritoTexts'
PROGRAM_NAME = 'Scripture Burrito B/C/V text converter'
PROGRAM_VERSION = '0.01'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'
DEBUGGING_THIS_MODULE = False


TABLE_SUFFIXES, TABLE_MIMES = ('.tsv','.csv'), ('text/tab-separated-values','text/csv')
TEXT_SUFFIXES, TEXT_MIMES = ('.md','.markdown','.txt'), ('text/markdown','text/md','text/plain')
PICTURE_SUFFIXES = ('.jpg','.jpeg','.png','.webp','.gif','.svg','.tif','.tiff')

# Column names are compared in lowercase without any spaces or punctuation (and including some common misspellings)
COLUMN_ROLES = {role:names for role,names in (
    ('reference', ('reference','references','ref','refs','cv','bcv','passage','versereference','verseref','scripturereference')),
    ('book', ('book','bookcode','bookid')),
    ('chapter', ('chapter','chap','c')),
    ('verse', ('verse','verses','vs','v')),
    ('id', ('id','noteid','guid','uuid')),
    ('tags', ('tag','tags','category','categories')),
    ('support', ('support','supportreference')),
    ('quote', ('quote','origquote','originalquote','glquote','supportquote')),
    ('occurrence', ('occurrence','occurrences','occurence','occurences')),
    )}

INTRO_MARKERS = { 'p':'ip', 'm':'im', 'mi':'imi', 'pi':'ipi', 'q1':'iq1', 's1':'is1', 's2':'is2', 'li1':'ili1', 'b':'ib' }

WHOLE_BOOK, WHOLE_CHAPTER = -1, 0 # Special chapter and verse numbers


class Passage(NamedTuple):
    """ C is WHOLE_BOOK for introductions, and V is WHOLE_CHAPTER for anything about a whole chapter """
    C:int
    V:int = WHOLE_CHAPTER
    suffix:str = '' # e.g., a in 5a
    endV:int = 0 # Zero if there's only one verse
    endSuffix:str = ''
    endC:int = 0 # Zero if the passage is all in the same chapter

    @property
    def verseLabel( self ) -> str:
        label = f'{self.V}{self.suffix}'
        return label if self.endC or not self.endV else f'{label}-{self.endV}{self.endSuffix}'

    @property
    def sortKey( self ) -> tuple:
        """ Notes about longer passages come before notes about their first verse """
        endC = self.endC or self.C
        return self.C, self.V, self.suffix, -endC, -(self.endV or self.V)
# end of Passage class


class BookText:
    """
    All of the texts for one book (which can come from several ingredients)
    """
    def __init__( self ) -> None:
        self.entries:list[tuple[Passage,list[tuple[str,str]]]] = [] # Each one has a list of (marker,text)
        self.loadErrors:list[str] = []
        self.notKeptCounts:Counter[str] = Counter()
        self.USFM = '' # Only for texts that can't be divided up, e.g., juxtalinears

    def toUSFM( self, usfmCode:str, name:str='' ) -> str:
        """
        Gives the entries in verse order.
            (Those for the same passage stay in their original order.)
        """
        if self.USFM: return self.USFM
        lines = [f'\\id {usfmCode} {name}'.rstrip(), '\\usfm 3.0', '\\ide UTF-8']
        lastC, lastLabel = WHOLE_BOOK, None
        for passage,fields in sorted( self.entries, key=lambda entry: entry[0].sortKey ): # It's a stable sort
            if passage.C == WHOLE_BOOK:
                lines += [f'\\{INTRO_MARKERS.get( marker, marker )} {text}'.rstrip() for marker,text in fields]
                continue
            if passage.C != lastC:
                lines.append( f'\\c {passage.C}' )
                lastC, lastLabel = passage.C, None
            if passage.endC: # We can't have a verse range across two chapters
                lines.append( f'\\sr {passage.C}:{passage.V}{passage.suffix}–{passage.endC}:{passage.endV}{passage.endSuffix}' if passage.endV else f'\\sr {passage.C}–{passage.endC}' )
            needsVerse = passage.V != WHOLE_CHAPTER and passage.verseLabel != lastLabel
            for marker,text in fields:
                if needsVerse and not marker.startswith( 's' ): # The verse number has to be inside a paragraph
                    lines += [f'\\{marker}', f'\\v {passage.verseLabel} {text}'.rstrip()]
                    needsVerse, lastLabel = False, passage.verseLabel
                else: lines.append( f'\\{marker} {text}'.rstrip() )
            if needsVerse: # There was only a heading
                lines += ['\\p', f'\\v {passage.verseLabel}']
                lastLabel = passage.verseLabel
        return '\n'.join( lines ) + '\n'
    # end of BookText.toUSFM
# end of BookText class


def decodeText( data:bytes ) -> str:
    """ Spreadsheet programs often save tables as UTF-16. """
    return data.decode( 'utf-16' if data[:2] in (b'\xff\xfe',b'\xfe\xff') else 'utf-8-sig' ).replace( '\r\n', '\n' ).replace( '\r', '\n' )
# end of decodeText


def getBBB( bookText:str ) -> str|None:
    """ Accepts USFM and OSIS codes, and English names and abbreviations. """
    bookText = bookText.strip( ' .' )
    if len( re.sub( r'[\W\d_]', '', bookText ) ) < 2: return None
    try:
        if (BBB := bos_books_codes_py.usfm_abbrev_to_bos_book_code( bookText.upper() )): return BBB
    except (KeyError,ValueError): pass
    return bos_books_codes_py.english_name_to_bos_book_code( bookText ) or None
# end of getBBB


def getBookFromFilename( name:str ) -> str|None:
    """ e.g., MRK from ingredients/MRK.tsv, tn_MRK.tsv, or 42-MRK.tsv """
    stem = PurePosixPath( name ).stem
    for bit in [stem] + re.split( r'[-_ .]', stem ):
        code = bit if len( bit ) == 3 else re.sub( r'^\d\d(?=[1-6A-Z][A-Z]{2}$)', '', bit )
        if re.fullmatch( r'[1-6A-Z][A-Z0-9]{2}', code ):
            try: return bos_books_codes_py.usfm_abbrev_to_bos_book_code( code )
            except (KeyError,ValueError): pass
    return None
# end of getBookFromFilename


VERSE_BIT = r'(\d+)([a-z]?)'
CHAPTER_VERSE_RE = re.compile( rf'(?:(\d+|front) ?[:.] ?)?(?:{VERSE_BIT}|(intro|front|headers))(?::00)?(?: ?- ?(?:(\d+) ?[:.] ?)?{VERSE_BIT})?' )
BOOK_BEFORE_REFERENCE_RE = re.compile( r'((?:[1-6] ?)?[^\W\d_][^\d:;,]*?)[ .]*(?=\d|front\b|$)' )

def parseReference( text:str, defaultBBB:str|None ) -> list[tuple[str|None,Passage]]:
    """
    Handles references like 1:2, 1:2-3, 1:2–2:3, 1:2,5-6, 1:2;3:4, MRK 1:2, Mark.1.2, front:intro, 1:intro, and 3 (for a chapter).

    Returns a list of (BBB,Passage), or else raises a ValueError.
    """
    results, BBB, C = [], defaultBBB, None
    text = re.sub( r'[‐‑–—−]', '-', ' '.join( text.split() ) )
    for bit in re.split( r'\s*[;,]\s*', text ):
        if not bit: continue
        if not re.match( r'front\b|intro\b', bit ) and (match := BOOK_BEFORE_REFERENCE_RE.match( bit )):
            BBB, C = getBBB( match[1] ), None
            if not BBB: raise ValueError( f'unknown book in reference {text!r}' )
            bit = bit[match.end():]
            if not bit: results.append( (BBB,Passage( WHOLE_BOOK )) ); continue
            if bit[0].isdigit() and (match := re.search( rf'-{BOOK_BEFORE_REFERENCE_RE.pattern}', bit )) and getBBB( match[1] ) == BBB:
                bit = f'{bit[:match.start()]}-{bit[match.end():]}' # e.g., Mark.1.2-Mark.1.3
        match = CHAPTER_VERSE_RE.fullmatch( bit )
        if not match: raise ValueError( f'unexpected reference {text!r}' )
        thisC, V, suffix, special, endC, endV, endSuffix = match.groups()
        if thisC == 'front' or special and not thisC and C is None:
            results.append( (BBB,Passage( WHOLE_BOOK )) ); continue
        if thisC is None and C is None: # It's either a chapter number, or a verse in a book with only one chapter
            if BBB and bos_books_codes_py.is_single_chapter_book( BBB ): thisC = '1'
            elif suffix or endSuffix: raise ValueError( f'unexpected reference {text!r}' )
            else:
                results.append( (BBB,Passage( int(V), WHOLE_CHAPTER, '', 0, '', int(endV) if endV and int(endV) > int(V) else 0 )) )
                continue
        if thisC: C = int( thisC )
        if special: results.append( (BBB,Passage( C )) ); continue
        endC, endV = int( endC or C ), int( endV or 0 )
        if endV and (endC,endV) < (C,int(V)): raise ValueError( f'backwards reference {text!r}' )
        if endC == C: endC = 0
        if not endC and endV == int(V) and suffix == endSuffix: endV, endSuffix = 0, ''
        results.append( (BBB,Passage( C, int(V), suffix, endV, endSuffix, endC )) )
    if not results: raise ValueError( 'no reference' )
    return results
# end of parseReference


def looksLikeReference( text:str ) -> bool:
    if len( text ) > 60 or not re.search( r'\d|^front\b', text ): return False
    try: return bool( parseReference( text, None ) )
    except ValueError: return False
# end of looksLikeReference


def convertMarkdownLine( text:str, notKeptCounts:Counter[str] ) -> str:
    """
    Convert the character formatting in one line of Markdown to USFM.
    """
    text = re.sub( r'\\([][*_#(){}.!+-])', lambda match: {'*':'\uE000','_':'\uE001','[':'\uE002',']':'\uE003'}.get( match[1], match[1] ), text ) # Escaped characters
    if '\\' in text: text = re.sub( r'(?<=\w)\\+(?=\w)', ' ', text ).replace( '\\', '' ) # They'd be taken for USFM markers
    text = text.replace( '~', '∼' ) # It's a non-break space in USFM

    def convertLink( match:re.Match ) -> str:
        linkText, target = match[1].strip(), match[2].strip()
        if re.match( r'https?:', target ) and not re.search( r'[|*]', linkText ):
            return f'\uE004{linkText or target}|link-href="{target}"\uE005'
        notKeptCounts['link targets'] += 1
        return linkText
    text = re.sub( r'\[([^][]*)\]\(([^()\s]*)\)', convertLink, text )

    def convertBold( match:re.Match ) -> str:
        inner = match[1] or match[2]
        if '|' in inner: return match[0] # It'd be taken for USFM attributes
        start, end = inner[:len(inner)-len(inner.lstrip())], inner[len(inner.rstrip()):]
        inner = re.sub( r'\*([^*]+)\*', r'\\+it \1\\+it*', inner.strip() )
        return f'{start}\\bd {inner}\\bd*{end}' if inner else match[0]
    text = re.sub( r'\*\*(?!\*)(.+?)(?<!\*)\*\*(?!\*)|(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)', convertBold, text )
    text = re.sub( r'(?<![\w*\\])\*(?=[^\s*])([^*|\\]*?[^\s*|\\])\*(?![\w*])|(?<![\w\\])_(?=[^\s_])([^_|\\]*?[^\s_|\\])_(?!\w)',
                    lambda match: f'\\it {match[1] or match[2]}\\it*', text )
    for code,char in (('\uE000','*'),('\uE001','_'),('\uE002','['),('\uE003',']'),('\uE004','\\jmp '),('\uE005','\\jmp*')): text = text.replace( code, char )
    return ' '.join( text.split( ' ' ) ).strip() # But don't change other kinds of spaces
# end of convertMarkdownLine


def convertMarkdown( text:str, marker:str, notKeptCounts:Counter[str], joinLines:bool=False ) -> list[tuple[str,str]]:
    """
    Convert Markdown to a list of (marker,text).

    The given marker is the one to use for ordinary paragraphs.
    With joinLines, only a blank line starts a new paragraph (like in a Markdown file).
    """
    results, canJoin = [], False
    for line in text.split( '\n' ):
        line = line.strip( ' \t' )
        if not line or re.fullmatch( r'([-*_]) *(\1 *){2,}', line ): canJoin = False; continue
        if (match := re.match( r'(#+) +(.*?)[ #]*$', line )):
            thisMarker, line, canJoin = 's1' if len( match[1] ) == 1 else 's2', match[2], False
        elif (match := re.match( r'[-*+•]\s+(.*)$', line )): thisMarker, line, canJoin = 'li1', match[1], joinLines
        elif (match := re.match( r'\d+[.)]\s+\S', line )): thisMarker, canJoin = 'li1', joinLines
        elif canJoin and results:
            results[-1] = (results[-1][0], f'{results[-1][1]} {line}'); continue
        else: thisMarker, canJoin = marker, joinLines
        results.append( (thisMarker,line) )
    return [(thisMarker,newLine) for thisMarker,line in results if (newLine := convertMarkdownLine( line, notKeptCounts ))]
# end of convertMarkdown


def readRows( text:str, delimiter:str ) -> list[list[str]]:
    """
    Most TSV files are never quoted (and might contain a quotation mark at the start of a field),
        but they are if they came from a spreadsheet and some of the fields contain a new line.
    """
    def readCSV() -> list[list[str]]: return [row for row in csv.reader( io.StringIO( text, newline='' ), delimiter=delimiter ) if any( row )]
    if delimiter != '\t': return readCSV()
    rows = [line.split( '\t' ) for line in text.split( '\n' ) if line.strip()]
    if len({len(row) for row in rows}) > 1 and '"' in text:
        try: quotedRows = readCSV()
        except csv.Error: return rows
        if len({len(row) for row in quotedRows}) == 1: return quotedRows
    return rows
# end of readRows


def getColumnRoles( header:list[str], rows:list[list[str]] ) -> dict[str,list[int]]|None:
    """
    Returns a dictionary with the column number(s) for each role, or None if there aren't any references.
    """
    roles:dict[str,list[int]] = {role:[] for role in (*COLUMN_ROLES,'text')}
    for columnNumber,columnName in enumerate( header ):
        columnName = re.sub( r'[\W_]', '', columnName.lower() )
        roles[next( (role for role,names in COLUMN_ROLES.items() if columnName in names), 'text' )].append( columnNumber )
    if not roles['reference'] and not roles['chapter']: # See if the first column without a proper name has references in it
        sampleRows = rows[:200]
        for columnNumber in roles['text']:
            values = [value for row in sampleRows if len(row) > columnNumber and (value := row[columnNumber].strip())]
            if len( values ) > len( sampleRows )/3 and sum( map( looksLikeReference, values ) ) >= len( values )*0.9:
                roles['reference'] = [columnNumber]; roles['text'].remove( columnNumber ); break
        else: return None
    if not roles['chapter']: # Then these probably contain the text of the verse, etc.
        roles['text'] = sorted( roles['text'] + roles['verse'] ); roles['verse'] = []
    return roles
# end of getColumnRoles


def convertTable( rows:list[list[str]], defaultBBB:str|None, name:str, getLinkedText:Callable[[str],tuple[str,str]|None] ) -> dict[str,BookText]:
    """
    Convert the rows of a table (including the one with the column names) to a BookText for each book.

    Returns an empty dictionary if the table doesn't have any B/C/V text.
    """
    if not rows: return {}
    header, rows = rows[0], rows[1:]
    if any( map( looksLikeReference, header ) ): header, rows = ['']*len(header), [header] + rows # There weren't any column names
    roles = getColumnRoles( header, rows )
    if roles is None: return {}

    books:dict[str,BookText] = {}
    generalErrors:list[str] = []
    generalCounts:Counter[str] = Counter()
    for rowNumber,row in enumerate( rows, start=2 ):
        def getFields( role:str ) -> list[str]: return [value for ix in roles[role] if ix < len(row) and (value := row[ix].strip())]
        texts, quotes, supports = getFields( 'text' ), getFields( 'quote' ), getFields( 'support' )
        if not texts and not quotes and not supports:
            generalCounts['rows without any text'] += 1
            continue
        reference = (getFields( 'reference' ) or [''])[0]
        if not reference and (chapter := getFields( 'chapter' )):
            reference = ':'.join( chapter[:1] + getFields( 'verse' )[:1] )
            if chapter[0] == 'front' or not chapter[0].isdigit(): reference = 'front:intro'
        try:
            rowBBB = defaultBBB
            if (bookField := getFields( 'book' )):
                rowBBB = getBBB( bookField[0] )
                if not rowBBB: raise ValueError( f'unknown book {bookField[0]!r}' )
            passages = parseReference( reference, rowBBB )
            if any( BBB is None for BBB,_passage in passages ): raise ValueError( f'no book for reference {reference!r}' )
        except ValueError as err:
            generalErrors.append( f"Ignored row {rowNumber} of {name}: {err}" )
            generalCounts['rows without a usable reference'] += 1
            continue
        if re.search( r'\d:\d+:00', reference ): generalErrors.append( f"Row {rowNumber} of {name}: reference {reference!r} looks like a time" )

        fields:list[tuple[str,str]] = []
        rowCounts:Counter[str] = Counter()
        fields += [('m',text) for support in supports if (text := convertMarkdownLine( support, rowCounts ))]
        fields += [('pi',occurrence) for occurrence in getFields( 'occurrence' ) if occurrence not in ('0','1')]
        fields += [('q1',text) for quote in quotes if (text := convertMarkdownLine( quote, rowCounts ))]
        for marker,text in zip( ['p'] + ['mi']*len(texts), texts ):
            if re.fullmatch( r'\.{0,2}/?[^\s/]+(?:/[^\s/]+)+', text ) and (linked := getLinkedText( text )) is not None:
                linkedText, pictureName = linked
                if pictureName:
                    caption = ' '.join( linkedText.replace( '\\', '' ).replace( '|', ' ' ).replace( '"', '' ).split() )
                    fields.append( (marker,f'\\fig {caption}|src="{pictureName}" size="col" ref="{reference}"\\fig*') )
                else: fields += convertMarkdown( linkedText, marker, rowCounts, joinLines=True )
            else: fields += convertMarkdown( text.replace( '\\n', '\n' ), marker, rowCounts )
        if not fields: continue
        if getFields( 'id' ): rowCounts['note IDs'] += 1
        if getFields( 'tags' ): rowCounts['note tags'] += 1

        for BBB,passage in passages: # The note is repeated if it's for more than one place
            books.setdefault( BBB, BookText() ).entries.append( (passage,fields) )
        books[passages[0][0]].notKeptCounts.update( rowCounts )
    if books: # Save the errors with the first book
        firstBook = books.get( defaultBBB ) or next( iter( books.values() ) )
        firstBook.loadErrors += generalErrors
        if generalCounts.pop( 'rows without any text', 0 ): logging.info( f"{name} has some rows without any text" ) # We didn't lose anything
        firstBook.notKeptCounts.update( generalCounts )
    return books
# end of convertTable


def convertScopedText( text:str, scope:dict, name:str ) -> dict[str,BookText]:
    """
    Convert Markdown or plain text that the burrito metadata gives a scope for, e.g., {'MRK':['1:1-8']}
    """
    if len( scope ) != 1:
        logging.warning( f"Ignored {name}, because it's about more than one book: {' '.join( scope )}" )
        return {}
    (code,selectors), = scope.items()
    BBB = getBBB( code )
    if not BBB: return {}
    passage = Passage( WHOLE_BOOK )
    if len( selectors ) == 1:
        try: passage = parseReference( selectors[0], BBB )[0][1]
        except ValueError as err: logging.error( f"{name}: {err}" )
    book = BookText()
    fields = convertMarkdown( text, 'p', book.notKeptCounts, joinLines=True )
    if not fields: return {}
    if passage.C == WHOLE_BOOK and len( selectors ) > 1: fields.insert( 0, ('p',f"({', '.join( selectors )})") )
    book.entries.append( (passage,fields) )
    return {BBB:book}
# end of convertScopedText


def isJuxtalinear( data ) -> bool:
    """ A list of sentences, each with a list of chunks, each with a gloss and a list of Hebrew or Greek words """
    try: return isinstance( data[0]['chunks'][0]['gloss'], str ) and isinstance( data[0]['chunks'][0]['source'], list )
    except (TypeError,KeyError,IndexError): return False
# end of isJuxtalinear


GLOSS_TOKEN_RE = re.compile( r"(\*)|([^\W_](?:[\w’'-]*[\w’'])?)|([^*\w]+|_)" )

def convertJuxtalinear( sentences:list[dict], BBB:str, name:str ) -> dict[str,BookText]:
    """
    Convert the glosses to USFM with unfoldingWord style alignments to the Hebrew or Greek words.

    Words inside asterisks are ones that the translators have added.
    """
    def asText( value ) -> str:
        """ The lemma, strong, and morph fields are lists. """
        return (','.join( map( str, value ) ) if isinstance( value, list ) else str( value or '' )).replace( '"', '' ).replace( '\\', '' )

    book = BookText()
    usfmCode = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()
    occurrences:Counter[tuple[str,str]] = Counter() # The number of times that each Hebrew or Greek word is in the verse
    verses:dict[tuple[int,int],list[tuple[list[dict],str]]] = {}
    CV = None
    for sentence in sentences:
        for chunk in sentence['chunks']:
            sourceWords, gloss = chunk.get( 'source' ) or [], ' '.join( (chunk.get( 'gloss' ) or '').split() ).replace( '\\', '' )
            for word in sourceWords: occurrences[word['cv'],word['content']] += 1
            if sourceWords:
                C, _, V = sourceWords[0]['cv'].partition( ':' )
                CV = max( CV or (0,0), (int(C),int(V)) ) # Keep the glosses in their own order if a phrase belongs to the verse before
            if not gloss: book.notKeptCounts['original language words without a translation'] += len( sourceWords ); continue
            if CV is None: book.loadErrors.append( f"Ignored gloss before the first verse of {name}: {gloss!r}" ); continue
            verses.setdefault( CV, [] ).append( (sourceWords,gloss) )
    if not verses: return {}

    lines = [f'\\id {usfmCode}', '\\usfm 3.0', '\\ide UTF-8']
    lastC = None
    for (C,V),chunks in verses.items():
        if C != lastC: lines += [f'\\c {C}', '\\p']; lastC = C
        glossOccurrences = Counter( match[2] for _sourceWords,gloss in chunks for match in GLOSS_TOKEN_RE.finditer( gloss ) if match[2] )
        glossCounts:Counter[str] = Counter()
        bits = []
        for sourceWords,gloss in chunks:
            starts = ''
            for word in sourceWords:
                crossReference = '' if word['cv'] == f'{C}:{V}' else f' x-ref="{word["cv"]}"'
                starts += ( f'\\zaln-s |x-strong="{asText( word.get( "strong" ) )}" x-lemma="{asText( word.get( "lemma" ) )}"'
                            f' x-morph="{asText( word.get( "morph" ) )}" x-occurrence="{word.get( "occurrence", 1 )}"'
                            f' x-occurrences="{max( word.get( "occurrences" ) or 0, occurrences[word["cv"],word["content"]] )}"'
                            f' x-content="{asText( word["content"] )}"{crossReference}\\*' )
            insideAdd, converted = False, ''
            hasPairs = gloss.count( '*' ) % 2 == 0
            for asterisk,glossWord,other in GLOSS_TOKEN_RE.findall( gloss ):
                if asterisk:
                    if hasPairs:
                        insideAdd = not insideAdd
                        converted += '\\add ' if insideAdd else '\\add*'
                    else: converted += '*'
                elif glossWord:
                    glossCounts[glossWord] += 1
                    marker = '+w' if insideAdd else 'w'
                    converted += f'\\{marker} {glossWord}|x-occurrence="{glossCounts[glossWord]}" x-occurrences="{glossOccurrences[glossWord]}"\\{marker}*'
                else: converted += other.replace( '|', ' ' )
            bits.append( f'{starts}{converted}' + '\\zaln-e\\*'*len( sourceWords ) )
        lines.append( f"\\v {V} {' '.join( bits )}" )
    book.USFM = '\n'.join( lines ) + '\n'
    return {BBB:book}
# end of convertJuxtalinear


def mightBeBCVText( name:str, descriptor:dict ) -> bool:
    """
    Could this ingredient have some B/C/V text in it?
        (This only looks at the metadata, so we don't have to read all of the pictures, etc.)
    """
    suffix = PurePosixPath( name ).suffix.lower()
    mimeType = descriptor.get( 'mimeType', '' ).split( ';', 1 )[0].strip().lower()
    if suffix in TABLE_SUFFIXES or mimeType in TABLE_MIMES: return True
    if suffix == '.json' or mimeType == 'application/json': return True
    return bool( descriptor.get( 'scope' ) ) and (suffix in TEXT_SUFFIXES or mimeType in TEXT_MIMES)
# end of mightBeBCVText


def convertBCVText( name:str, descriptor:dict, data:bytes, getLinkedText:Callable[[str],tuple[str,str]|None] ) -> dict[str,BookText]:
    """
    Convert an ingredient to a dictionary with a BookText for each book.

    Returns an empty dictionary if it doesn't have any B/C/V text that we recognise.

    getLinkedText is given the path from a field which only has a path in it.
        It returns (text,pictureFilename), or None if the path isn't for another ingredient.
    """
    suffix = PurePosixPath( name ).suffix.lower()
    mimeType = descriptor.get( 'mimeType', '' ).split( ';', 1 )[0].strip().lower()
    scope = descriptor.get( 'scope' )
    if not isinstance( scope, dict ): scope = {}
    defaultBBB = getBBB( next( iter( scope ) ) ) if len( scope ) == 1 else None
    if not defaultBBB: defaultBBB = getBookFromFilename( name )

    text = decodeText( data )
    if suffix in TABLE_SUFFIXES or mimeType in TABLE_MIMES:
        return convertTable( readRows( text, ',' if suffix == '.csv' or mimeType == 'text/csv' else '\t' ), defaultBBB, name, getLinkedText )
    if suffix == '.json' or mimeType == 'application/json':
        content = json.loads( text )
        if isinstance( content, dict ): # See if there's only one list in it
            lists = [value for value in content.values() if isinstance( value, list )]
            if len( lists ) != 1: return {}
            content = lists[0]
        if not isinstance( content, list ) or not content: return {}
        if isJuxtalinear( content ): return convertJuxtalinear( content, defaultBBB, name ) if defaultBBB else {}
        if not all( isinstance( row, dict ) for row in content ): return {}
        header = list( dict.fromkeys( key for row in content for key in row ) )
        if not any( re.sub( r'[\W_]', '', key.lower() ) in COLUMN_ROLES['reference'] + COLUMN_ROLES['chapter'] for key in header ): return {}
        if any( isinstance( value, (dict,list) ) for row in content for value in row.values() ):
            logging.warning( f"Ignored {name}, because it has nested fields" )
            return {}
        return convertTable( [header] + [['' if row.get( key ) is None else str( row[key] ).replace( '\n', '\\n' ) for key in header] for row in content],
                                defaultBBB, name, getLinkedText )
    return convertScopedText( text, scope, name ) if scope else {}
# end of convertBCVText

# end of ScriptureBurritoTexts.py
