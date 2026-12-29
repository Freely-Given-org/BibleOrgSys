#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# JSONBible.py
#
# Module exporting a Bible as a set of BOS JSON files
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for exporting a Bible as BOS JSON files:
    one BBB.json file for each book (its processed lines and its chapter/verse index),
    then BibleInfo.json (the Bible metadata),
    and BibleVersion.json (the format version and what made it),
    plus a zipped copy of all of them for downloading.

This holds the same data as the minimal (dataLevel=1) pickled Bible,
    but in a form that other programs can read.
It's a simple interim format until the BibleJSON formats
    (https://github.com/Freely-Given-org/BibleJSON) are designed.

A book file looks like:
    { "BBB": "MAT", "workName": "…", "sourceFilename": "…",
      "processedLines": [ { "marker": "v~", "originalMarker": "v", "text": "…", "cleanText": "…", "originalText": "…",
                            "extras": [ { "type": "fn", "index": 56, "text": "…", "cleanText": "…" } ] }, … ],
      "CVIndex": [ [ "1", "1", 12, 2, ["chapters","c","p"] ], … ] }
    where originalMarker, cleanText and originalText are only given if they differ from marker and text,
    and extras only if there are any,
    and each CVIndex entry is [ C, V, entryIndex, entryCount, context ] with entryIndex into processedLines.

If the Bible has unfoldingWord alignments, the book file also has:
      "sourceWords": [ { "x-strong": "H7225", "x-content": "רֵאשִׁ֖ית", … }, … ],
      "wordLinks": [ [ [ [ 25, 0, 2 ], [ 25, 7, 16 ] ], [ 0 ] ], … ]
    where each link is [ words, indexes into sourceWords ],
    and each word is [ entryIndex, start, end ] with entryIndex into processedLines, and start and end being character indexes into its cleanText.

    createBOSJSONBible( BibleObject, outputFolder, sourceURL=None, licenceString=None, zipOnly=False )
"""
from datetime import datetime
from pathlib import Path
import os
import json
import logging
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint


LAST_MODIFIED_DATE = '2026-12-17' # by Claude for RJH
SHORT_PROGRAM_NAME = "JSONBible"
PROGRAM_NAME = "BOS JSON Bible exporter"
PROGRAM_VERSION = '0.01'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


BOS_JSON_BIBLE_FORMAT_VERSION = 1 # Must be incremented if the file layout changes

# The following are all case sensitive
ZIPPED_JSON_FILENAME_END = f'.BOSJSONBible.{BOS_JSON_BIBLE_FORMAT_VERSION}.zip' # This is what the filename must END WITH
VERSION_FILENAME = 'BibleVersion.json' # Contains the format version number
INFO_FILENAME = 'BibleInfo.json' # Contains the Bible metadata
BOOK_FILENAME = '{}.json' # Each book is stored in a separate BBB.json file

BIBLE_INFO_ATTRIBUTES = ( 'abbreviation','givenName','shortName','name', 'description','version',
                            'sourceFolder','sourceFilename','sourceFilepath' )
BOOK_INFO_ATTRIBUTES = ( 'workName', 'sourceFolder','sourceFilename','sourceFilepath' )


def _entryDict( entry ) -> dict:
    """
    Return a JSON-ready dict for one processed line (InternalBibleEntry).
    """
    marker, text = entry.marker, entry.adjustedText
    result = { 'marker': marker }
    if entry.originalMarker and entry.originalMarker != marker: result['originalMarker'] = entry.originalMarker
    result['text'] = text
    if entry.cleanText != text: result['cleanText'] = entry.cleanText
    if entry.original_text != text: result['originalText'] = entry.original_text
    if entry.extras:
        result['extras'] = [ { 'type':extra.myType, 'index':extra.index, 'text':extra.noteText, 'cleanText':extra.cleanNoteText }
                                for extra in entry.extras ]
    return result
# end of JSONBible._entryDict


def _bookDict( BBB:str, bookObject ) -> dict:
    """
    Return a JSON-ready dict for one Bible book.
    """
    result:dict = { 'BBB': BBB }
    for attributeName in BOOK_INFO_ATTRIBUTES:
        value = getattr( bookObject, attributeName, None )
        if value is not None: result[attributeName] = str(value) if isinstance( value, Path ) else value
    processedLines = bookObject._processedLines
    result['processedLines'] = [ _entryDict( processedLines[j] ) for j in range( len(processedLines) ) ]
    CVIndex = getattr( bookObject, '_CVIndex', None )
    result['CVIndex'] = [ [ C, V, indexEntry.entryIndex, indexEntry.entryCount, indexEntry.getContextList() ]
                            for (C,V),indexEntry in CVIndex.items() ] if CVIndex is not None else []
    if getattr( bookObject, '_wordLinks', None ):
        sourceWordIndexes:dict[tuple,int] = {}
        wordLinks = []
        for link in bookObject.getWordLinks():
            words = [ [word.entryIndex, *word.span] for word in link.words if word.span ]
            if words: wordLinks.append( [ words, [ sourceWordIndexes.setdefault( tuple( sourceWord.attributes.items() ), len(sourceWordIndexes) )
                                                    for sourceWord in link.sourceWords ] ] )
        result['sourceWords'] = [ dict( attributes ) for attributes in sourceWordIndexes ]
        result['wordLinks'] = wordLinks
    return result
# end of JSONBible._bookDict


def createBOSJSONBible( BibleObject, outputFolder:Path, sourceURL:str|None=None, licenceString:str|None=None,
                        zipOnly:bool=False ) -> bool:
    """
    Saves each Bible book as a BBB.json file,
        then the Bible metadata,
        and a version info file,
        plus a zipped version of everything for downloading.

    Returns True if successful.
    """
    fnPrint( DEBUGGING_THIS_MODULE, f"createBOSJSONBible( {BibleObject.getAName()}, {outputFolder}, {sourceURL}, {licenceString}, {zipOnly} )" )
    outputFolder = Path( outputFolder )
    if not os.access( outputFolder, os.F_OK ): os.makedirs( outputFolder ) # Make the empty folder if there wasn't already one there

    createdFilenames = [] # Keep track so we know what to zip (and possibly to delete again later)
    def writeJSON( filename:str, data, compact:bool=False ) -> None:
        with open( outputFolder.joinpath( filename ), 'wt', encoding='utf-8' ) as jsonOutputFile:
            if compact: json.dump( data, jsonOutputFile, ensure_ascii=False, separators=(',',':') ) # Book files can be large
            else: json.dump( data, jsonOutputFile, ensure_ascii=False, indent=1 )
        createdFilenames.append( filename )

    # First save the individual books
    try:
        for BBB,bookObject in BibleObject.books.items():
            if not getattr( bookObject, '_processedFlag', True ):
                logging.warning( f"createBOSJSONBible: Skipping unprocessed {BBB} book" )
                continue
            writeJSON( BOOK_FILENAME.format( BBB ), _bookDict( BBB, bookObject ), compact=True )

        # Now save the Bible metadata
        info = {}
        for attributeName in BIBLE_INFO_ATTRIBUTES:
            value = getattr( BibleObject, attributeName, None )
            if value is not None: info[attributeName] = str(value) if isinstance( value, Path ) else value
        genericBOS = getattr( BibleObject, 'genericBOS', None )
        if genericBOS is not None: info['genericBOS'] = genericBOS.getOrganisationalSystemName()
        writeJSON( INFO_FILENAME, info )

        # Now save the version info
        from BibleOrgSys.BibleWriter import PROGRAM_NAME_VERSION as BWProgVersion
        writeJSON( VERSION_FILENAME, { 'format': 'BOSJSONBible', 'formatVersion': BOS_JSON_BIBLE_FORMAT_VERSION,
                        'createdBy': f'{PROGRAM_NAME_VERSION} with {BWProgVersion}', 'created': datetime.now().isoformat(' '),
                        'BibleName': BibleObject.getAName(), 'bookList': BibleObject.getBookList(),
                        'sourceURL': sourceURL, 'licence': licenceString } )
    except (TypeError, ValueError, AttributeError) as err:
        logging.critical( f"createBOSJSONBible: Unable to write JSON for {BibleObject.getAName()}: {type(err).__name__}: {err}" )
        return False

    # Now create a zipped version of the entire folder
    zipFilename = BibleOrgSysGlobals.makeSafeFilename( BibleObject.getAName( abbrevFirst=True ) + ZIPPED_JSON_FILENAME_END )
    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Zipping {len(createdFilenames)} JSON files…" )
    with zipfile.ZipFile( outputFolder.joinpath( zipFilename ), 'w', compression=zipfile.ZIP_DEFLATED ) as zf:
        for filename in createdFilenames:
            filepath = outputFolder.joinpath( filename )
            zf.write( filepath, filename )
            if zipOnly: os.remove( filepath )

    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  JSONBible.createBOSJSONBible saved {len(createdFilenames)-2} books." )
    return True
# end of JSONBible.createBOSJSONBible
