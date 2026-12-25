#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# MalformedXML.py
#
# Module for loading what we can from a Bible XML file that isn't well-formed
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
An XML parser stops at the first error, so one mistyped tag can lose an entire Bible.
The function here finds the books which are well-formed, so that only the malformed ones have to be left out.

NOTE: This never tries to correct the XML, so a book is either exactly as it was in the file, or it's left out (and reported).
"""
import re
import xml.parsers.expat
from pathlib import Path


XML_DECLARATION_RE = re.compile( r'^\ufeff?\s*<\?xml\b[^>]*\?>' )
XML_ENCODING_RE = re.compile( rb'''^(?:\xef\xbb\xbf)?\s*<\?xml\b[^>]*?\bencoding\s*=\s*["']([A-Za-z0-9._-]+)["']''' )


def _getOpenTags( xmlStart:str ) -> list[tuple[str,str]]:
    """
    Parse the beginning of an XML document (up to the first book)
        and return the (name, complete opening tag) for each element that's still open.

    Raises ExpatError if this part is malformed.
    """
    openTags = []
    xmlBytes = xmlStart.encode( 'utf-8' )
    def startElement( name:str, _attributes ) -> None:
        start = parser.CurrentByteIndex
        end = start
        quoteChar = None # Because attribute values are allowed to contain >
        while quoteChar or xmlBytes[end:end+1] != b'>':
            char = xmlBytes[end:end+1]
            if quoteChar:
                if char == quoteChar: quoteChar = None
            elif char in (b'"',b"'"): quoteChar = char
            end += 1
        openTags.append( (name, xmlBytes[start:end+1].decode( 'utf-8' )) )
    def endElement( _name:str ) -> None: openTags.pop()

    parser = xml.parsers.expat.ParserCreate( 'utf-8' )
    parser.StartElementHandler, parser.EndElementHandler = startElement, endElement
    parser.Parse( xmlBytes, False )
    return openTags
# end of MalformedXML._getOpenTags


def keepWellFormedBooks( filepath, bookStartPattern:str ) -> tuple[str|None,list[str]]:
    """
    Given the path of an XML file that isn't well-formed,
        and a regular expression which matches the opening tag of a book, e.g., r'<BIBLEBOOK\\b[^>]*>',
        return a well-formed XML document (without an XML declaration) containing only the books that are well-formed,
            and a list of the problems (including which books were left out).

    The document is None if there are no well-formed books (or if the mistake is before the first book).
    """
    filepath = Path( filepath )
    xmlBytes = filepath.read_bytes()
    match = XML_ENCODING_RE.match( xmlBytes )
    encoding = match.group(1).decode( 'ascii' ) if match else 'utf-8'
    try: xmlText = xmlBytes.decode( 'utf-8-sig' if encoding.lower() in ('utf-8','utf8') else encoding )
    except (LookupError, UnicodeDecodeError) as err:
        return None, [f"Unable to decode {filepath.name}: {err}"]

    starts = list( re.finditer( bookStartPattern, xmlText ) )
    if not starts: return None, [f"No books found in malformed XML file {filepath.name}"]
    beginning = XML_DECLARATION_RE.sub( lambda match: '\n'*match.group(0).count( '\n' ), xmlText[:starts[0].start()], count=1 )
    try: openTags = _getOpenTags( beginning )
    except xml.parsers.expat.ExpatError as err:
        return None, [f"Malformed XML before the first book in {filepath.name}: {err}"]
    containerStart = ''.join( openTag for _name,openTag in openTags ) # So that any namespace prefixes are declared
    containerEnd = ''.join( f'</{name}>' for name,_openTag in reversed( openTags ) )

    books, problems = [], []
    for j,start in enumerate( starts ):
        limit = starts[j+1].start() if j+1 < len(starts) else len(xmlText)
        startLineNumber = xmlText.count( '\n', 0, start.start() ) + 1
        # The book finishes at the closing tag that matches its opening tag (books can contain other elements with the same name)
        tagName = re.match( r'<([^\s/>]+)', start.group(0) ).group(1)
        depth, end = 0, None
        for tag in re.finditer( rf'<(/?){re.escape(tagName)}(?=[\s/>])[^>]*?(/?)>', xmlText[start.start():limit] ):
            if tag.group(1): depth -= 1
            elif not tag.group(2): depth += 1
            if depth <= 0: end = start.start() + tag.end(); break
        reason = None
        if end is None: reason = f"no matching </{tagName}>"
        else:
            bookText = xmlText[start.start():end]
            containerLine = containerStart.replace( '\r', ' ' ).replace( '\n', ' ' ) # All on one line to keep the line numbers simple
            try: xml.parsers.expat.ParserCreate( 'utf-8' ).Parse( f'{containerLine}\n{bookText}{containerEnd}'.encode( 'utf-8' ), True )
            except xml.parsers.expat.ExpatError as err:
                reason = f"{xml.parsers.expat.ErrorString( err.code )} at line {startLineNumber + err.lineno - 2}"
        if reason: problems.append( f"Left out malformed book {start.group(0)} starting at line {startLineNumber} of {filepath.name}: {reason}" )
        else: books.append( bookText )
    if not books: return None, problems
    if not problems: problems.append( f"Ignored malformed XML outside of the books in {filepath.name}" )
    return f"{beginning}{chr(10).join( books )}{containerEnd}", problems
# end of MalformedXML.keepWellFormedBooks

# end of MalformedXML.py
