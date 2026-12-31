#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later
#
# CompanionFiles.py
#
# Module for reading the extra files that come with Bibles from some websites

"""
Bibles from https://eBible.org (or that were made by Haiola) are usually USFM or USFX files,
    but there are other files beside them that say what language they're in, who owns the copyright, etc.
Every download has copr.htm (a web page), and USFX ones also have several XML files.

loadHaiolaFiles() reads whichever ones it finds, and importers save the result in bible.suppliedMetadata['Haiola'].

loadUnboundDetails() and loadUnboundMappings() are for the files that come with Bibles from the Unbound Bible.

(The manifest.yaml files from Door43 are handled in BibleMetadata.py.)
"""
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import ElementTree, ParseError
import logging
import re

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
import bos_books_codes_py


LAST_MODIFIED_DATE = '2026-12-31' # by Claude for RJH
SHORT_PROGRAM_NAME = "CompanionFiles"
PROGRAM_NAME = "Companion files loader"
PROGRAM_VERSION = '0.10'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


COPYRIGHT_PAGE_FILENAME = 'copr.htm'

INVISIBLE_CHARACTERS_RE = re.compile( '[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]' ) # These can even be in the middle of a link
ISO_LANGUAGE_CODE_RE = re.compile( r'[a-z]{3}' )
LANGUAGE_LINK_RE = re.compile( r'ethnologue\.org/(?:language/|show_language\.asp\?code=)([a-z]{3})\b' )
CREATIVE_COMMONS_RE = re.compile( r'https?://(?:www\.)?creativecommons\.org/(licenses|publicdomain)/([a-z-]+)(?:/(\d\.\d)(?:/([a-z]{2,3})\b)?)?', re.IGNORECASE )
PAGE_FIELD_RE = re.compile( r'(Language|Dialect|Dialect \(if applicable\)|Language in English|Translation by|Contributor): *(.*)' )
SENTENCE_RE = re.compile( r'.+?[.!?](?= |$)|.+$' )
RIGHTS_WORDS_RE = re.compile( r'public domain|copyright|©', re.IGNORECASE )



class _LinesExtractor( HTMLParser ):
    """
    Gets the lines of text (and the links in them) from the body of a web page.

    Each entry in self.lines is [tag of the paragraph or heading, paragraph number, text, list of links].
    """
    def __init__( self ) -> None:
        super().__init__( convert_charrefs=True )
        self.title, self.languageTag, self.keywords = '', '', ''
        self.lines:list[list[Any]] = [['',0,'',[]]]
        self.inTitle = False

    def handle_starttag( self, tag, attrs ) -> None:
        attributes = dict( attrs )
        if tag == 'html': self.languageTag = attributes.get( 'lang' ) or ''
        elif tag == 'meta' and attributes.get( 'name' ) == 'keywords': self.keywords = attributes.get( 'content' ) or ''
        elif tag == 'title': self.inTitle = True
        elif tag == 'a' and attributes.get( 'href' ): self.lines[-1][3].append( attributes['href'] )
        elif tag == 'br': self.lines.append( [self.lines[-1][0], self.lines[-1][1], '', []] ) # Still in the same paragraph
        elif tag in ('p','div','ul','li','center','h1','h2','h3','h4'):
            self.lines.append( [attributes.get( 'class' ) or tag, self.lines[-1][1]+1, '', []] )

    def handle_endtag( self, tag ) -> None:
        if tag == 'title': self.inTitle = False
        elif tag in ('p','div','ul','li','center','h1','h2','h3','h4'): self.lines.append( ['', self.lines[-1][1]+1, '', []] )

    def handle_data( self, data ) -> None:
        if self.inTitle: self.title += data
        else: self.lines[-1][2] += data
# end of class _LinesExtractor


def getCreativeCommonsName( link:str ) -> str:
    """
    Returns something like 'CC BY-SA 4.0' or 'CC BY 3.0 BR' from a link to a Creative Commons licence, or else an empty string.
    """
    match = CREATIVE_COMMONS_RE.search( link )
    if not match: return ''
    kind, licence, version, country = match.groups()
    if kind.lower() == 'publicdomain': licence = { 'zero':'CC0', 'mark':'Public Domain Mark' }.get( licence.lower(), licence.upper() )
    else: licence = f'CC {licence.upper()}'
    return ' '.join( part for part in (licence, version, country and country.upper()) if part )
# end of CompanionFiles.getCreativeCommonsName


def parseCopyrightPage( html:str ) -> dict[str,Any]:
    """
    Get the information out of the copyright page that comes with Bibles from eBible.org or Haiola, e.g.,
        {'Title':'Синодальный перевод', 'Descriptions':['Synodal Translation of the Holy Bible in Russian'], 'Copyright':'Public Domain',
            'ISOLanguageCode':'rus', 'LanguageName':'русский', 'EnglishLanguageName':'Russian', 'Date':'2022-11-25', … }
        Anything else that it says is put into 'Text' (as a list of paragraphs).

    Returns an empty dictionary if it's some other kind of page.
    """
    if 'haiola' not in ( lowerHTML := html.lower() ) and 'ebible.org' not in lowerHTML: return {}
    page = _LinesExtractor()
    page.feed( html ); page.close()

    lines = [(tag, paragraphNumber, ' '.join( INVISIBLE_CHARACTERS_RE.sub( '', text ).split() ), links) for tag,paragraphNumber,text,links in page.lines]
    # Only use the main part of the page, i.e., from the first heading down to the acknowledgement of Haiola
    start = next( (n for n,line in enumerate( lines ) if line[0]!='toc' and line[0]!='tnav' and line[2] and line[0] not in ('main','li','')), len(lines) )
    end = next( (n for n,line in enumerate( lines ) if n>=start and line[0]=='fine'), len(lines) )

    title = ' '.join( page.title.split() )
    results:dict[str,Any] = { 'Title':title }
    for tag,_paragraphNumber,_text,links in lines[:start]:
        if tag == 'toc':
            for link in links:
                if (match := re.fullmatch( r'https?://ebible\.org/([\w-]+)/?', link, re.IGNORECASE )): results['eBibleID'] = match[1]
    keywords = ' '.join( page.keywords.split() ).removeprefix( title ).lstrip( ', ' ).split( ',' ) # The title might have commas in it
    if ISO_LANGUAGE_CODE_RE.fullmatch( keywords[0] ): results['ISOLanguageCode'] = keywords[0]
    if page.languageTag: results['LanguageTag'] = page.languageTag

    descriptions, texts, listField, listParagraph = [], [], '', -1
    for tag,paragraphNumber,text,links in lines[start:end]:
        if not text or text == title or tag == 'h1': continue
        for link in links:
            if (match := LANGUAGE_LINK_RE.search( link )): results['ISOLanguageCode'] = match[1]
        if 'Licence' not in results and (match := CREATIVE_COMMONS_RE.search( ' '.join( [INVISIBLE_CHARACTERS_RE.sub( '', link ) for link in links] + [text] ) )):
            results['Licence'] = match[0]
        if tag == 'h2': descriptions.append( text )
        elif (match := PAGE_FIELD_RE.fullmatch( text )):
            fieldName, value = match.groups()
            listField = ''
            if fieldName == 'Language':
                nameMatch = re.fullmatch( r'(.+?) \(([^()]+)\)', value )
                if nameMatch: results['LanguageName'], results['EnglishLanguageName'] = nameMatch.groups()
                elif value.startswith( '(' ): results['EnglishLanguageName'] = value.strip( '()' )
                elif value: results['LanguageName'] = value
            elif fieldName == 'Language in English':
                if value: results['EnglishLanguageName'] = value
            elif fieldName.startswith( 'Dialect' ):
                if value: results['Dialect'] = value
            else: # There might be several of these, and they might be on the following lines
                listField, listParagraph = { 'Translation by':'Translators', 'Contributor':'Contributors' }[fieldName], paragraphNumber
                if value: results.setdefault( listField, [] ).append( value ); listField = ''
        elif listField and paragraphNumber == listParagraph: results.setdefault( listField, [] ).append( text )
        elif 'Copyright' not in results and re.match( r'(copyright )?©|copyright |public domain$', text, re.IGNORECASE ):
            results['Copyright'] = text[0].upper() + text[1:]
            if links and 'wikipedia.org' not in links[0]: results['CopyrightURL'] = links[0]
        elif re.fullmatch( r'\d{4}-\d\d-\d\d', text ): results['Date'] = text
        elif text == 'Updates' or text.lower() == 'ebible.org': pass # They're just links
        elif text not in texts: texts.append( text )
    if descriptions: results['Descriptions'] = descriptions
    if texts: results['Text'] = texts
    if 'Copyright' not in results: # Then use the first sentence that tells us something, e.g., The World English Bible is in the Public Domain.
        for text in texts:
            if (sentence := next( (sentence for sentence in SENTENCE_RE.findall( text ) if RIGHTS_WORDS_RE.search( sentence )), '' )):
                if not re.search( r'[^\W\d_]{3}', re.sub( 'copyright', '', sentence, flags=re.IGNORECASE ) ): sentence = text # It was only something like © 2018.
                results['Copyright'] = sentence.strip()[0].upper() + sentence.strip()[1:]; break
    return results
# end of CompanionFiles.parseCopyrightPage


def _loadBookNames( tree ) -> dict[str,dict[str,str]]:
    """ From BookNames.xml, e.g., {'GEN':{'abbr':'Gn', 'short':'Gênesis', 'long':'Gênesis'}, …} """
    results = {}
    for element in tree.iter( 'book' ):
        try: BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( element.get( 'code', '' ) )
        except KeyError: BBB = element.get( 'code', '' )
        results[str( BBB )] = { name:value.strip() for name,value in element.items() if name!='code' and value.strip() }
    return results
# end of CompanionFiles._loadBookNames


def _loadParameters( tree ) -> dict[str,Any]:
    """ From something-VernacularParms.xml (or something-VernacularAdditional.xml), e.g., {'title':'Bíblia Livre', 'langName':'Português', 'textDir':'ltr', …} """
    results:dict[str,Any] = {}
    def addField( fieldName:str, element ) -> None:
        text = ( element.text or '' ).strip()
        if not text: return
        if fieldName in results and results[fieldName] != text: fieldName += ' (2)'
        results[fieldName] = text
    for element in tree:
        if element.tag == 'dcMeta':
            for subelement in element: addField( subelement.tag.replace( '{','' ).split( '}' )[0], subelement ) # They look like {title}dc
        elif element.tag == 'scriptureBook':
            try: BBB = str( bos_books_codes_py.usfm_abbrev_to_bos_book_code( element.get( 'ubsAbbreviation', '' ) ) )
            except KeyError: BBB = element.get( 'ubsAbbreviation', '' )
            if element.text and element.text.strip(): results.setdefault( 'BookNames', {} ).setdefault( BBB, {} )[element.get( 'parm', '' )] = element.text.strip()
        else: addField( element.tag, element )
    return results
# end of CompanionFiles._loadParameters


def loadHaiolaFiles( folder ) -> tuple[dict[str,dict[str,Any]],list[str]]:
    """
    Load any information files in this folder that came from eBible.org or Haiola.

    Returns a dictionary, which might have any of these entries:
            CopyrightPage   from copr.htm
            DBLMetadata     from something_metadata.xml (which has the same format as the Digital Bible Library uses)
            Parameters      from something-VernacularParms.xml
            Additional      from something-VernacularAdditional.xml
            BookNames       from BookNames.xml
        and a list of the names of the files that we used.
    """
    fnPrint( DEBUGGING_THIS_MODULE, f"loadHaiolaFiles( {folder} )" )
    results, usedFilenames = {}, []
    if not folder or not Path( folder ).is_dir(): return results, usedFilenames
    for filepath in sorted( Path( folder ).iterdir() ):
        lowerName = filepath.name.lower()
        try:
            if lowerName == COPYRIGHT_PAGE_FILENAME:
                name, information = 'CopyrightPage', parseCopyrightPage( filepath.read_text( encoding='utf-8-sig' ) )
            elif lowerName == 'booknames.xml' or lowerName.endswith( ('-vernacularparms.xml','-vernacularadditional.xml','metadata.xml') ):
                tree = ElementTree().parse( filepath )
                if tree.tag == 'BookNames': name, information = 'BookNames', _loadBookNames( tree )
                elif tree.tag == 'vernacularParms': name, information = 'Parameters', _loadParameters( tree )
                elif tree.tag == 'vernacularParmsMiscellaneous': name, information = 'Additional', _loadParameters( tree )
                elif tree.tag == 'DBLMetadata':
                    from BibleOrgSys.Formats.DBLBible import loadDBLMetadataFile
                    name, information = 'DBLMetadata', loadDBLMetadataFile( filepath )
                else: continue
            else: continue
        except (OSError,UnicodeError,ParseError,AssertionError,KeyError) as err: # The Bible itself is still fine
            logging.error( f"CompanionFiles: Unable to use {filepath}: {err!r}" )
            continue
        if information:
            results[name] = information
            usedFilenames.append( filepath.name )
    return results, usedFilenames
# end of CompanionFiles.loadHaiolaFiles


def loadUnboundDetails( filepath ) -> dict[str,str]:
    """
    Load the short web page that comes with each Bible from the Unbound Bible (at Biola University),
        e.g., albanian.html comes with albanian_utf8.txt.

    Returns a dictionary with DetailedInfo and (if it says anything about that) Copyright.
    """
    if not Path( filepath ).is_file(): return {}
    page = _LinesExtractor()
    try: page.feed( Path( filepath ).read_text( encoding='utf-8-sig' ) ); page.close()
    except (OSError,UnicodeError) as err:
        logging.error( f"CompanionFiles: Unable to use {filepath}: {err!r}" )
        return {}
    texts = [text for line in page.lines if (text := ' '.join( line[2].split() ))]
    results = {}
    if len(texts) > 1: results['DetailedInfo'] = ' '.join( text if text[-1] in '.,;:!?' else f'{text}.' for text in texts[1:] ) # The first one is the name
    if (rights := [text for text in texts if RIGHTS_WORDS_RE.search( text )]): results['Copyright'] = ' '.join( rights )
    return results
# end of CompanionFiles.loadUnboundDetails


def loadUnboundMappings( filepath ) -> list[dict[str,Any]]:
    """
    Load the list of verses which have a different number in the NRSV (with Apocrypha),
        e.g., [{'NRSVA':('CO2','13','13'), 'ThisBible':('CO2','13','14',''), 'Omitted':False}, …] where the last part is for any part of a verse.

    There can be several entries for the same verse if verses were split or combined.
    """
    if not Path( filepath ).is_file(): return []
    def getBookCode( unboundCode:str ) -> str:
        try: return str( bos_books_codes_py.unbound_code_to_bos_book_code( unboundCode ) )
        except KeyError: return unboundCode
    results = []
    try: lines = Path( filepath ).read_text( encoding='utf-8-sig' ).splitlines()
    except (OSError,UnicodeError) as err:
        logging.error( f"CompanionFiles: Unable to use {filepath}: {err!r}" )
        return []
    for line in lines:
        if not line or line[0] == '#': continue
        bits = line.split( '\t' )
        if len(bits) != 8: logging.error( f"CompanionFiles: Unexpected line in {filepath}: {line!r}" ); continue
        results.append( { 'NRSVA':(getBookCode( bits[0] ),bits[1],bits[2]) if bits[0] else None, 'ThisBible':(getBookCode( bits[3] ),bits[4],bits[5],bits[6]) if bits[3] else None, 'Omitted':bits[7]=='1' } )
    return results
# end of CompanionFiles.loadUnboundMappings



def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    page = '''<html lang="ru"><head><title>Синодальный перевод</title><meta name="keywords" content="Синодальный перевод, rus, Holy Bible" /></head><body>
<h1>Синодальный перевод</h1><h2>Synodal Translation</h2><p><a href='http://en.wikipedia.org/wiki/Public_domain'>Public Domain</a><br />
Language: <a href='http://www.ethnologue.org/language/rus'>русский (Russian)</a></p><div class="fine">HTML generated with Haiola</div></body></html>'''
    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, parseCopyrightPage( page ) )
# end of CompanionFiles.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    briefDemo()
# end of CompanionFiles.fullDemo

if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of CompanionFiles.py
