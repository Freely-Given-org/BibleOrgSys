#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# USXXMLBibleBook.py
#
# Module handling USX Bible Book xml
#
# Copyright (C) 2012-2027 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module handling USX Bible book xml to parse and load as an internal Bible book.

CHANGELOG:
    2024-06-11 Fix bug with XML tail duplication after <char> field inside <note>
    2026-05-26 Handle Rust libraries
    2026-06-25 Better handling of NET XNL fields
    2026-10-25 Import enhanced Paratext USX while retaining word-group links
    2026-12-17 Handle lang and a-… attributes, milestones inside character fields, and USX 3.2 <list> elements
    2026-12-29 Keep the contents of peripheral divisions, reference targets, link text, study note types and categories,
                    alternate chapter numbers, published verse numbers, x-… attributes, and the attributes of figures
    2026-12-29 Handle verse numbers inside character fields, e.g., when the words of Jesus go on into the next verse
    2027-01-01 Allow for USX that was converted from USJ, and keep a single space after a milestone (e.g., between aligned words), reference, or figure
"""
import logging
import os
import re
from pathlib import Path
import sys
from xml.etree.ElementTree import Element, ElementTree, ParseError

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKeptAttribute, countNotKeptElement
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Formats.EnhancedUSX import normaliseEnhancedUSX
import bos_books_codes_py
import usfm_markers_py
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "USXXMLBibleBookHandler"
PROGRAM_NAME = "USX XML Bible book handler"
PROGRAM_VERSION = '0.40'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


# USX 3.1 verse sid and para vid attributes, e.g., 'MRK 1:1', 'MRK1:1-2', 'MRK 1:1,3' (maybe with RTL marks)
USX_VERSE_ID_RE = re.compile( r'(?P<BBB>[A-Z1-4]{3}) ?(?P<C>[^:\s]+):(?P<V>\S+)' )
# Char attributes that we save in the USFM3 |attrib="value" form
USX_CHAR_ATTRIBUTES = ('lemma','strong','srcloc','gloss','key','link-href','link-title','link-id','lang',) # Plus a-… attributes for \\ta and user-defined x-… ones

# The USX figure attributes, along with their USFM3 names
USX_FIGURE_ATTRIBUTES = { 'alt':'alt', 'desc':'alt', 'file':'src', 'src':'src', 'size':'size', 'loc':'loc', 'copy':'copy', 'ref':'ref' }


sortedNLMarkers = None


def getInlineTail( element:Element ) -> str:
    """
    Get the text after a milestone, etc., in the middle of a paragraph.

    A single space there is needed, e.g., the one between two aligned words: …</char><ms style="zaln-e"/> <ms style="zaln-s"…/><char…
        but if there's a newline, it's likely to be just the layout of the XML file.
    """
    tail = element.tail or ''
    if '\n' not in tail: return tail
    return '' if BibleOrgSysGlobals.isBlank( tail ) else re.sub( r'\s*\n\s*', ' ', tail )
# end of getInlineTail


def splitCharsAtVerses( parentElement:Element ) -> None:
    """
    If there's a verse number inside a character field, e.g., <char style="wj">Go. <verse number="10" style="v"/>Come.</char>
        then close the field before the verse number, and open it again after it (which is what USFM needs),
        i.e., <char style="wj">Go. </char><verse number="10" style="v"/><char style="wj">Come.</char>

    Otherwise the verse number would be lost, and the verse would be joined to the one before.
    """
    newChildren:list[Element] = []
    for element in parentElement:
        if len(element) and element.tag != 'note': splitCharsAtVerses( element ) # Any verse numbers in nested fields are now directly in this element
        if element.tag != 'char' or element.find( 'verse' ) is None:
            newChildren.append( element )
            continue
        def addPart( text:str|None, children:list[Element] ) -> None:
            """ Only makes a field if there's something to go in it """
            if children or (text and text.strip()):
                newPart = Element( 'char', element.attrib )
                newPart.text, newPart[:] = text, children
                newChildren.append( newPart )
            elif text: newChildren[-1].tail = text # Just a space after a verse number
        text, children, isFirst = element.text, [], True
        for child in element:
            if child.tag != 'verse':
                children.append( child )
                continue
            if isFirst and not children and not (text and text.strip()): pass # The verse number is at the start of the field
            else: addPart( text, children )
            text, children, isFirst = child.tail, [], False
            child.tail = None
            newChildren.append( child )
        addPart( text, children )
        newChildren[-1].tail = (newChildren[-1].tail or '') + (element.tail or '')
    parentElement[:] = newChildren
# end of splitCharsAtVerses


class USXXMLBibleBook( BibleBook ):
    """
    Class to load, validate, and manipulate a single Bible book in USX XML.
    """
    def __init__( self, containerBibleObject:Bible, BBB:BookCode ) -> None:
        """
        Create the USX Bible book object.
        """
        BibleBook.__init__( self, containerBibleObject, BBB ) # Initialise the base class
        self.objectNameString = 'USX XML Bible Book object'
        self.objectTypeString = 'USX'

        global sortedNLMarkers
        if sortedNLMarkers is None:
            sortedNLMarkers = sorted( usfm_markers_py.get_newline_markers_list('Combined'), key=len, reverse=True )
    # end of USXXMLBibleBook.__init__


    def load( self, filename:str, folder=None, encoding:str='utf-8', *, XMLTree:Element|None=None ) -> None:
        """
        Load a single source USX XML file and extract the information.

        If the file was in some other format (e.g., USJ) that's already been converted to USX,
            then XMLTree is the root element, and the file isn't read again here.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"load( {filename}, {folder}, {encoding} )" )

        C, V = '-1', '-1' # So first/id line starts at -1:0
        loadErrors:list[str] = []


        USFMAbbreviation = bos_books_codes_py.bos_book_code_to_usfm_abbrev( self.BBB ).upper()
        def checkMilestoneId( idName:str, idValue:str, expectedCV:str, location:str ) -> None:
            """
            Report any sid or eid attribute that doesn't match where we are, e.g., 'LEV 1:2' after a missing chapter marker.
                (The attribute isn't used for anything else.)
            """
            if idValue.replace( '\u200f', '' ) != f'{USFMAbbreviation} {expectedCV}'.replace( '\u200f', '' ):
                errorMsg = f"{idName} attribute ({idValue}) doesn't match {self.BBB} {expectedCV}"
                logging.error( f"KR62 {errorMsg} in {location}" )
                loadErrors.append( f"{errorMsg} in {location} (KR62)" )
                if BibleOrgSysGlobals.strictCheckingFlag: assert False, errorMsg
        # end of load.checkMilestoneId


        def loadChapterNumberField( chapterNumberElement, chapterNumberLocation:str ) -> None:
            """
            """
            nonlocal C, V
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, f"USXXMLBibleBook.loadChapterNumberField( {chapterNumberElement.tag}, {chapterNumberElement} @ {self.BBB} {C}:{V} )" )
            assert chapterNumberElement.tag == 'chapter'

            BibleOrgSysGlobals.checkXMLNoText( chapterNumberElement, chapterNumberLocation )
            BibleOrgSysGlobals.checkXMLNoTail( chapterNumberElement, chapterNumberLocation )
            BibleOrgSysGlobals.checkXMLNoSubelements( chapterNumberElement, chapterNumberLocation )

            if 'eid' in chapterNumberElement.keys():
                # It's a chapter end marker
                BibleOrgSysGlobals.checkXMLNoTail( chapterNumberElement, chapterNumberLocation )
                chapterEndId = None
                for attrib,value in chapterNumberElement.items():
                    if attrib=='eid':
                        chapterEndId = value
                        checkMilestoneId( 'eid', chapterEndId, C, chapterNumberLocation )
                    else:
                        logging.error( f"MG53 Unprocessed {attrib} attribute ({value}) in {chapterNumberLocation}" )
                        countNotKeptAttribute( chapterNumberElement, attrib )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

            else: # it's a chapter start marker
                V = '0'
                # Process the attributes
                C = chapterNumberElement.get('number', C)
                chapterStyle = altNumber = pubNumber = chapterStartId = None
                for attrib,value in chapterNumberElement.items():
                    if attrib=='number': C = value
                    elif attrib=='style': chapterStyle = value
                    elif attrib=='altnumber': altNumber = value
                    elif attrib=='pubnumber': pubNumber = value
                    elif attrib=='sid':
                        chapterStartId = value
                        checkMilestoneId( 'sid', chapterStartId, C, chapterNumberLocation )
                    else:
                        logging.error( f"MG52 Unprocessed {attrib} attribute ({value}) in {chapterNumberLocation}" )
                        countNotKeptAttribute( chapterNumberElement, attrib )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                if chapterStyle != 'c':
                    logging.warning( f"Unexpected style attribute ({chapterStyle}) in {chapterNumberLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                #if pubNumber: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.BBB, C, repr(pubNumber) ); assert False, "We want to stop here"
                self.addLine( 'c', f'{C} \\ca {altNumber}\\ca*' if altNumber else C )
                if pubNumber: self.addLine( 'cp', pubNumber )
        # end of load.loadChapterNumberField


        def loadVerseNumberField( verseNumberElement, verseNumberLocation ) -> None:
            """
            Load a verse field from the USX XML.

            Note that this is a milestone in USX (not a container).
                USX 3.0 adds a start ID field to the verse marker
                as well as adding a verse end milestone (with end ID)

            Has no return value -- updates the data fields directly.
            """
            nonlocal V
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, f"USXXMLBibleBook.loadVerseNumberField( {verseNumberElement.tag}, {verseNumberLocation} @ {self.BBB} {C}:{V} )" )
            assert verseNumberElement.tag == 'verse'

            BibleOrgSysGlobals.checkXMLNoText( verseNumberElement, verseNumberLocation )
            BibleOrgSysGlobals.checkXMLNoSubelements( verseNumberElement, verseNumberLocation )

            if 'eid' in verseNumberElement.keys():
                # It's a verse end marker
                BibleOrgSysGlobals.checkXMLNoTail( verseNumberElement, verseNumberLocation )
                verseEndId = None
                for attrib,value in verseNumberElement.items():
                    if attrib=='eid':
                        verseEndId = value
                        checkMilestoneId( 'eid', verseEndId, f'{C}:{V}', verseNumberLocation )
                    else:
                        logging.error( f"KR61 Unprocessed {attrib} attribute ({value}) in {verseNumberLocation}" )
                        countNotKeptAttribute( verseNumberElement, attrib )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

            else: # it's a verse start marker
                # Process the attributes first
                V = verseNumberElement.get('number', V)
                verseStyle = altNumber = pubNumber = verseStartId = None
                for attrib,value in verseNumberElement.items():
                    if attrib=='number': V = value
                    elif attrib=='style': verseStyle = value
                    elif attrib=='altnumber': altNumber = value
                    elif attrib=='pubnumber': pubNumber = value
                    elif attrib=='sid':
                        verseStartId = value
                        sidMatch = USX_VERSE_ID_RE.fullmatch( verseStartId )
                        if not sidMatch:
                            logging.warning( f"KR58 Unexpected sid attribute ({value}) in {verseNumberLocation}" )
                        else:
                            if 'number' not in verseNumberElement.attrib: # e.g., NRSV Tobit only has pubnumber
                                logging.warning( f"KR57 Missing number attribute (so using sid {value}) in {verseNumberLocation}" )
                                V = sidMatch['V'].replace( '\u200f', '' )
                            if (sidMatch['C'], sidMatch['V'].replace('\u200f','')) != (C, V):
                                logging.warning( f"KR59 sid attribute ({value}) doesn't match {C}:{V} in {verseNumberLocation}" )
                                if BibleOrgSysGlobals.strictCheckingFlag: assert False, f"sid {value} doesn't match {C}:{V}"
                    else:
                        logging.error( f"KR60 Unprocessed {attrib} attribute ({value}) in {verseNumberLocation}" )
                        countNotKeptAttribute( verseNumberElement, attrib )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                if verseStyle != 'v':
                    vLogger = logging.error if verseStyle else logging.critical
                    vLogger( f"Unexpected style attribute ({verseStyle}) in {verseNumberLocation}" )
                    if not verseStyle or BibleOrgSysGlobals.strictCheckingFlag \
                    or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here" # Bad verse style
                #if altNumber: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(verseStyle), repr(altNumber) ); assert False, "We want to stop here"
                altStuff = f' \\va {altNumber}\\va*' if altNumber else ''
                if pubNumber: altStuff += f' \\vp {pubNumber}\\vp*'
                self.addLine( verseStyle, V + altStuff + ' ' )
                # Now process the tail (if there's one) which is the verse text
                if verseNumberElement.tail:
                    vText = verseNumberElement.tail
                    if vText[0]=='\n': vText = vText.lstrip() # Paratext puts cross references on a new line
                    if vText:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(vText) )
                        self.appendToLastLine( vText )
        # end of load.loadVerseNumberField


        def getReferenceText( refElement, refLocation:str ) -> str:
            """
            Convert a USX reference element, e.g., <ref loc="MIC 6:8">6:8</ref>
                into a USFM3 field, e.g., \\ref 6:8|MIC 6:8\\ref*

            Doesn't include the tail.
            """
            BibleOrgSysGlobals.checkXMLNoSubelements( refElement, refLocation )
            refLoc = None
            for attrib,value in refElement.items():
                if attrib=='loc': refLoc = value
                elif attrib!='gen': # gen="true" just means that the element was generated from the text
                    logging.error( f"KF24 Unprocessed {attrib} attribute ({value}) in {refLocation}" )
                    countNotKeptAttribute( refElement, attrib )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            refText = re.sub( r'\s*\n\s*', ' ', refElement.text or '' )
            return f'\\ref {refText}|{refLoc}\\ref*' if refLoc and refText.strip() else refText
        # end of load.getReferenceText


        def getLinkText( linkElement, linkLocation:str ) -> str:
            """
            Convert a USX2 link element, e.g., <link style="jmp" display="click here" target="…"/>
                into a USFM3 field, e.g., \\jmp click here|link-href="…"\\jmp*

            Doesn't include the tail.
            """
            BibleOrgSysGlobals.checkXMLNoText( linkElement, linkLocation )
            BibleOrgSysGlobals.checkXMLNoSubelements( linkElement, linkLocation )
            linkDisplay = linkTarget = ''
            for attrib,value in linkElement.items():
                if attrib=='style': assert value in ('jmp',), f"{value=}"
                elif attrib=='display': linkDisplay = value # e.g., "click here"
                elif attrib=='target': linkTarget = value # e.g., some reference
                else:
                    logging.error( f"KW54 Unprocessed {attrib} attribute ({value}) in {linkLocation}" )
                    countNotKeptAttribute( linkElement, attrib )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            return f'\\jmp {linkDisplay}|link-href="{linkTarget}"\\jmp*' if linkDisplay and linkTarget else linkDisplay
        # end of load.getLinkText


        def getOptionalBreakText( breakElement, breakLocation:str ) -> str:
            """
            Convert a USX optional line break into the USFM form, i.e., //
                followed by the tail.
            """
            BibleOrgSysGlobals.checkXMLNoText( breakElement, breakLocation )
            BibleOrgSysGlobals.checkXMLNoAttributes( breakElement, breakLocation )
            BibleOrgSysGlobals.checkXMLNoSubelements( breakElement, breakLocation )
            return '//' + re.sub( r'\s*\n\s*', ' ', breakElement.tail or '' )
        # end of load.getOptionalBreakText


        def loadCharField( charElement, charLocation:str ) -> str:
            """
            Load a formatted / char field from the USX XML.

            Note that this can contain other nested fields.

            Results the result as a string (to be appended to whatever came before)
            """
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                fnPrint( DEBUGGING_THIS_MODULE, f"loadCharField( {charElement.tag=}, {charLocation=} @ {self.BBB}_{C}:{V} )" )
            assert charElement.tag == 'char'

            # Process the attributes first
            charStyle = charClosed = None
            charAttributes = [] # e.g., lemma, strong, gloss, key (USFM3 |attrib="value" form)
            for attrib,value in charElement.items():
                if attrib=='style':
                    charStyle = value # This is basically the USFM character marker name
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  charStyle", charStyle )
                    assert not usfm_markers_py.is_newline_marker( charStyle )
                elif attrib == 'closed': # 'true' or 'false'
                    assert value in ('true','false'), f"{value=}"
                    charClosed = value == 'true'
                elif attrib == 'strong': # USX has a colon before any letter, e.g., H1254:a (which we store as H1254a)
                    charAttributes.append( f'''strong="{re.sub( r'([HG][0-9]+):([a-z])', r'\1\2', value )}"''' )
                elif attrib in USX_CHAR_ATTRIBUTES or attrib.startswith( ('a-','x-') ):
                    charAttributes.append( f'{attrib}="{value}"' )
                else:
                    logging.error( f"QU52 Unprocessed {attrib} attribute ({value}) in {location}" )
                    countNotKeptAttribute( charElement, attrib )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            charText = '' if BibleOrgSysGlobals.isBlank( charElement.text) else charElement.text
            if '\n' in charText: charText = re.sub( r'\s*\n\s*', ' ', charText ) # e.g., pretty-printed USX
            charLine = f"\\{charStyle} {charText}"

            # Now process the subelements -- chars are one of the few multiply embedded fields in USX
            for subelement in charElement:
                sublocation = f'{subelement.tag} {location}'
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'{self.BBB} {C}:{V} {charElement.tag}' )
                if subelement.tag == 'char': # milestone (not a container)
                    # print( f"RECURSIVE {sublocation=} {subelement=}" )
                    charLine += loadCharField( subelement, sublocation ) # recursive call
                elif subelement.tag == 'ref':
                    charLine += getReferenceText( subelement, sublocation ) \
                                + getInlineTail( subelement )
                elif subelement.tag == 'note':
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "NOTE", BibleOrgSysGlobals.elementStr( subelement ) )
                    processedNoteField = loadNoteField( subelement, sublocation )
                    if BibleOrgSysGlobals.strictCheckingFlag:
                        assert '\n' not in processedNoteField
                        assert '\t' not in processedNoteField
                    charLine += processedNoteField
                elif subelement.tag == 'link': # Used to include extra resources
                    charLine += getLinkText( subelement, sublocation ) + (subelement.tail or '')
                elif subelement.tag == 'optbreak':
                    charLine += getOptionalBreakText( subelement, sublocation )
                elif subelement.tag == 'ms': # milestone, e.g., qt-s inside words of Jesus
                    charLine += getMilestoneText( subelement, sublocation ) + getInlineTail( subelement )
                else:
                    logging.error( f"BD23 Unprocessed {subelement.tag} subelement ({subelement.text.strip() if subelement.text else subelement.text}) after {self.BBB} {C}:{V} in {sublocation}" )
                    countNotKeptElement( subelement )
                    self.addPriorityError( 1, C, V, f"Unprocessed {subelement.tag} subelement" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                if BibleOrgSysGlobals.strictCheckingFlag:
                    assert '\n' not in charLine
                    assert '\t' not in charLine
            if charAttributes: charLine += '|' + ' '.join( charAttributes )
            if charClosed != False: # None or True
                # assert not charLine.endswith( ' ' )
                charLine += f'\\{charStyle}*'
            # A character field must be added to the previous field
            #if charElement.tail is not None: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " tail2", repr(charElement.tail) )
            charTail = ''
            if charElement.tail:
                charTail = charElement.tail
                if charTail[0]=='\n': charTail = charTail.lstrip() # Paratext puts footnote parts on new lines
                if charTail and charTail[-1] in ('\n','\t'): charTail = charTail.rstrip()
                if '\n' in charTail: charTail = re.sub( r'\s*\n\s*', ' ', charTail ) # e.g., followed by another element in pretty-printed USX
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "charLine", repr(charLine), "charStyle", repr(charStyle), "charTail", repr(charTail) )
            if BibleOrgSysGlobals.strictCheckingFlag:
                assert '\n' not in charLine
                assert '\n' not in charStyle
                assert '\n' not in charTail
            charLine = f'{charLine}{charTail}'
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, f"USX.loadCharField: {self.BBB}_{C}:{V} {charStyle=} {charLine=}" )
            assert '\n' not in charLine
            # assert ' \\bk*' not in charLine
            return charLine
        # end of load.loadCharField


        def loadNoteField( noteElement, noteLocation:str ) -> str:
            """
            Load a formatted / note field from the USX XML.

            Note that this can contain other nested fields.

            Results the result as a string (to be appended to whatever came before)
            """
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                fnPrint( DEBUGGING_THIS_MODULE, f"loadNoteField( {noteElement.tag}, {noteLocation} @ {self.workName} {self.BBB}_{C}:{V} )" )
            # dPrint( 'Never', DEBUGGING_THIS_MODULE, f"  {BibleOrgSysGlobals.elementStr( noteElement )=}" )
            assert noteElement.tag == 'note'

            # Process the attributes first
            noteStyle = noteCaller = noteCategory = None
            for attrib,value in noteElement.items():
                if attrib=='style':
                    noteStyle = value # This is basically the USFM marker name
                    assert noteStyle in ('x','f','fe', 'ex','ef','efe'), f"{noteStyle=}"
                elif attrib=='caller':
                    noteCaller = value # Usually hyphen or plus or a symbol to be used for the note
                elif attrib=='category':
                    noteCategory = value # For the extended notes in study Bibles
                else:
                    logging.error( f"CY38 Unprocessed {attrib} attribute ({value}) in {noteLocation}" )
                    countNotKeptAttribute( noteElement, attrib )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            #if noteCaller=='' and self.BBB=='NUM' and C=='10' and V=='36': noteCaller = '+' # Hack
            if BibleOrgSysGlobals.strictCheckingFlag: assert noteStyle and noteCaller # both compulsory
            if not noteCaller:
                logging.error( f"Missing {noteStyle} note caller in {self.workName} {self.BBB} {C}:{V}" )
                noteCaller = '+'
            assert noteStyle and noteCaller # both compulsory
            noteField = f'\\{noteStyle} {noteCaller} '
            if noteCategory: noteField += f'\\cat {noteCategory}\\cat*'
            if noteElement.text:
                noteText = noteElement.text.strip()
                noteField += noteText

            # Now process the subelements -- notes are one of the few multiply embedded fields in USX
            for subelement in noteElement:
                sublocation = subelement.tag + ' ' + noteLocation
                # dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Note subelement {self.BBB}_{C}:{V} {subelement.tag=} {noteField=}" )
                if subelement.tag == 'char': # milestone (not a container)
                    noteCharField = loadCharField( subelement, sublocation ) # Handles the tail
                    # dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  loadCharField() returned {noteCharField=}" )
                    noteField += noteCharField
                elif subelement.tag == 'unmatched': # Used to denote errors in the source text
                    BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, sublocation )
                    # Process the attributes first
                    unmmatchedMarker = None
                    for attrib,value in subelement.items():
                        if attrib=='marker':
                            unmmatchedMarker = value
                        else:
                            logging.error( f"NV21 Unprocessed {attrib} attribute ({value}) in {sublocation}" )
                            countNotKeptAttribute( subelement, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    self.addPriorityError( 2, C, V, f"Unmatched subelement for {repr(unmmatchedMarker)} in {sublocation}" if unmmatchedMarker else f"Unmatched subelement in {sublocation}" )
                    if not BibleOrgSysGlobals.isBlank( subelement.tail ): noteField += subelement.tail
                elif subelement.tag == 'ref':
                    noteField += getReferenceText( subelement, sublocation ) + (subelement.tail or '').rstrip( '\n\t' )
                elif subelement.tag == 'link': # Used to include extra resources
                    noteField += getLinkText( subelement, sublocation ) + (subelement.tail or '').rstrip( '\n\t' )
                elif subelement.tag == 'optbreak':
                    noteField += getOptionalBreakText( subelement, sublocation )
                else:
                    logging.error( f"Unprocessed {subelement.tag} subelement after {self.BBB} {C}:{V} in {sublocation}" )
                    countNotKeptElement( subelement )
                    self.addPriorityError( 1, C, V, f"Unprocessed {subelement.tag} subelement" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if not BibleOrgSysGlobals.isBlank( subelement.tail ): noteField += subelement.tail
                # dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Note subelement {self.BBB}_{C}:{V} {BibleOrgSysGlobals.isBlank( subelement.tail )=} {subelement.tail=} {noteField=}" )
                if self.doExtraChecking: assert '\n' not in noteField
            noteField += f'\\{noteStyle}*'

            if not noteElement.text and len(noteElement) == 0: # no subelements either
                logging.error( f"Note ({noteStyle}) has no text at {self.BBB} {C}:{V} {noteLocation} -- note will be ignored" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
            if self.doExtraChecking: assert '\n' not in noteField

            # Now process the left-overs (tail)
            if noteElement.tail:
                #if '\n' in noteElement.tail: assert False, "We want to stop here"
                noteTail = noteElement.tail
                if noteTail[0] in ('\n','\t'): noteTail = noteTail.lstrip() # Paratext puts multiple cross-references on new lines
                if noteTail and noteTail[-1] in ('\n','\t'): noteTail = noteTail.rstrip()
                if '\n' in noteTail: noteTail = re.sub( r'\s*\n\s*', ' ', noteTail )
                noteField += noteTail

            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, f"  loadNoteField returning noteField: {noteField!r}" )
            if self.doExtraChecking: assert '\n' not in noteField
            noteField = noteField.replace( ' \\f*', '\\f*' ) # TODO: WHY!!!
            return noteField.replace( '  ', ' ' ) # TODO: Why do we get doubled spaces before \\ft fields in footnotes and \\xt fields in cross-references?
        # end of load.loadNoteField


        def getMilestoneText( msElement, msLocation:str ) -> str:
            """
            Convert a USX milestone element, e.g., <ms style="qt-s" who="Pilate" />
                into a USFM3 milestone, e.g., \\qt-s |who="Pilate"\\*
            """
            BibleOrgSysGlobals.checkXMLNoText( msElement, msLocation )
            BibleOrgSysGlobals.checkXMLNoSubelements( msElement, msLocation )
            msStyle = msElement.get( 'style' )
            msAttributes = ' '.join( f'{attrib}="{value}"' for attrib,value in msElement.items() if attrib != 'style' )
            return f'\\{msStyle} |{msAttributes}\\*' if msAttributes else f'\\{msStyle}\\*'
        # end of load.getMilestoneText


        def loadParagraph( paragraphXML, paragraphlocation ) -> None:
            """
            Load a paragraph from the USX XML.
            In this context, paragraph means heading and intro lines,
                as well as paragraphs of verses.

            Uses (and updates) C,V information from the containing function.
            """
            nonlocal C, V
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USXXMLBibleBook.loadParagraph( {paragraphXML} {paragraphlocation} )" )

            # Process the attributes first
            paragraphStyle = paragraphXML.get('style')
            paragraphVerseId = None
            for attrib,value in paragraphXML.items():
                if attrib=='style': paragraphStyle = value # This is basically the USFM marker name
                elif attrib=='vid': # The verse that this paragraph continues
                    paragraphVerseId = value
                    vidMatch = USX_VERSE_ID_RE.fullmatch( paragraphVerseId )
                    if not vidMatch:
                        logging.warning( f"CH45 Unexpected vid attribute ({value}) in {paragraphlocation}" )
                    elif paragraphStyle and paragraphStyle.startswith(('s', 'ms', 'mt', 'imt', 'is', 'toc')):
                        # A heading can retain the preceding verse's vid even
                        # after a chapter milestone (e.g. NIV84+ 1CH 26).
                        pass
                    elif (vidMatch['C'], vidMatch['V'].replace('\u200f','')) != (C, V):
                        logging.warning( f"CH47 vid attribute ({value}) doesn't match {C}:{V} in {paragraphlocation}" )
                        if BibleOrgSysGlobals.strictCheckingFlag: assert False, f"vid {value} doesn't match {C}:{V}"
                elif attrib=='status' and value=='unknown': pass # The USX exporter already knew it was an unknown marker
                else:
                    logging.error( f"CH46 Unprocessed {attrib} attribute ({value}) in {paragraphlocation}" )
                    countNotKeptAttribute( paragraphXML, attrib )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

            # Now process the paragraph text (or write a paragraph marker anyway)
            paragraphText = paragraphXML.text if paragraphXML.text and paragraphXML.text.strip() else ''
            if version is None: paragraphText = paragraphText.rstrip() # Don't need to strip extra spaces in v2
            if '\n' in paragraphText: # e.g., in pretty-printed USX
                paragraphText = re.sub( r'\s*\n\s*', ' ', paragraphText ).lstrip()
                if len(paragraphXML) == 0: paragraphText = paragraphText.rstrip()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USXXMLBibleBook.load newLine: {paragraphStyle!r} {paragraphText!r}" )
            self.addLine( paragraphStyle, paragraphText )

            # Now process the paragraph subelements
            for element in paragraphXML:
                location = element.tag + ' ' + paragraphlocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USXXMLBibleBook.load {C}:{V} {location!r} in {element.tag}" )
                if element.tag == 'verse': # milestone (not a container in USX)
                    loadVerseNumberField( element, location )
                    #BibleOrgSysGlobals.checkXMLNoText( element, location )
                    #BibleOrgSysGlobals.checkXMLNoSubelements( element, location )
                    ## Process the attributes first
                    #verseStyle = altNumber = pubNumber = None
                    #for attrib,value in element.items():
                        #if attrib=='number': V = value
                        #elif attrib=='style': verseStyle = value
                        #elif attrib=='altnumber': altNumber = value
                        #elif attrib=='pubnumber': pubNumber = value # TODO: not used anywhere!
                        #else:
                            #logging.error( f"KR60 Unprocessed {attrib} attribute ({value}) in {location}" )
                            #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #if verseStyle != 'v':
                        #logging.error( f"Unexpected style attribute ({verseStyle}) in {location}" )
                        #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    ##if altNumber: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(verseStyle), repr(altNumber) ); assert False, "We want to stop here"
                    #altStuff = f' \\va {altNumber}\\va*' if altNumber else ''
                    #self.addLine( verseStyle, V + altStuff + ' ' )
                    ## Now process the tail (if there's one) which is the verse text
                    #if element.tail:
                        #vText = element.tail
                        #if vText[0]=='\n': vText = vText.lstrip() # Paratext puts cross references on a new line
                        #if vText:
                            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(vText) )
                            #self.appendToLastLine( vText )
                elif element.tag == 'char':
                    charLine = loadCharField( element, location )
                    self.appendToLastLine( charLine )
                elif element.tag == 'note':
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "NOTE", BibleOrgSysGlobals.elementStr( element ) )
                    processedNoteField = loadNoteField( element, location )
                    if BibleOrgSysGlobals.strictCheckingFlag: assert '\n' not in processedNoteField
                    self.appendToLastLine( processedNoteField )
                elif element.tag == 'link': # Used to include extra resources
                    if (linkText := getLinkText( element, location ) + re.sub( r'\s*\n\s*', ' ', element.tail or '' )): self.appendToLastLine( linkText )
                elif element.tag == 'unmatched': # Used to denote errors in the source text
                    BibleOrgSysGlobals.checkXMLNoText( element, location )
                    #BibleOrgSysGlobals.checkXMLNoAttributes( element, location ) # We ignore attributes!!! XXXXXXXXXX
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, location )
                    self.addPriorityError( 2, C, V, f"Unmatched element in {location}" )
                    if not BibleOrgSysGlobals.isBlank( element.tail ): self.appendToLastLine( element.tail )
                elif element.tag == 'optbreak':
                    self.appendToLastLine( getOptionalBreakText( element, location ) )
                elif element.tag == 'ms': # milestone, e.g., qt-s, qt-e, ts-s (USX 3)
                    self.appendToLastLine( getMilestoneText( element, location ) + getInlineTail( element ) )
                elif element.tag == 'ref': # In later USX versions
                    if (refText := getReferenceText( element, location ) + re.sub( r'\s*\n\s*', ' ', element.tail or '' )): self.appendToLastLine( refText )
                elif element.tag == 'figure':
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, location, 'FG11' )
                    # Save the attributes in the USFM3 form, e.g., \\fig Caption|alt="…" src="…" size="col" ref="1:9"\\fig*
                    figAttributes = []
                    for attrib,value in element.items():
                        if attrib=='style': assert value == 'fig', f"{value=}"
                        elif attrib in USX_FIGURE_ATTRIBUTES or attrib.startswith( ('link-','x-') ):
                            if value.strip(): figAttributes.append( f'{USX_FIGURE_ATTRIBUTES.get(attrib,attrib)}="{value.strip()}"' )
                        else:
                            logging.error( f"KW84 Unprocessed {attrib} attribute ({value}) in {location}" )
                            countNotKeptAttribute( element, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    figCaption = re.sub( r'\s*\n\s*', ' ', element.text or '' ).strip()
                    figLine = f"\\fig {figCaption}|{' '.join( figAttributes )}\\fig*"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "figLine", figLine )
                    self.appendToLastLine( figLine + getInlineTail( element ) )
                else:
                    logging.error( f"SW22 Unprocessed {element.tag} element after {self.BBB} {C}:{V} in {location}" )
                    countNotKeptElement( element )
                    self.addPriorityError( 1, C, V, f"Unprocessed {element.tag} element" )
                    for x in range(max(0,len(self)-10),len(self)): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, x, self._rawLines[x] )
                    if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag: assert False, "We want to stop here"
        # end of load.loadParagraph


        # Main code for load()
        #lastMarker = None
        if BibleOrgSysGlobals.verbosityLevel > 3:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  " + f"Loading {filename} from {folder}…" )
        else: vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"Loading {filename}…" )
        self.isOneChapterBook = bos_books_codes_py.is_single_chapter_book( self.BBB )
        self.sourceFilename = filename
        self.sourceFolder = folder
        self.sourceFilepath = os.path.join( folder, filename ) if folder else filename
        try: self.XMLTree = ElementTree().parse( self.sourceFilepath ) if XMLTree is None else XMLTree
        except ParseError as err:
            logging.critical( f"Loader parse error in xml file {filename}: {sys.exc_info()[0]} {err}" )
            loadErrors.append( f"Loader parse error in xml file {filename}: {sys.exc_info()[0]} {err}" )
            self.addPriorityError( 100, C, V, f"Loader parse error in xml file {filename}: {err}" )
            raise ValueError(f'Cannot parse USX source {self.sourceFilepath}: {err}') from err
        normaliseEnhancedUSX(self.XMLTree, self.BBB)
        if any( len(charElement) and charElement.find( './/verse' ) is not None for charElement in self.XMLTree.iter( 'char' ) ):
            splitCharsAtVerses( self.XMLTree )
        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
            assert self.XMLTree # Fail here if we didn't load anything at all

        # Find the main container
        if 'XMLTree' in self.__dict__ \
        and ( self.XMLTree.tag=='usx' or self.XMLTree.tag=='usfm' ): # Not sure why both are allowable
            treeLocation = f"USX ({self.XMLTree.tag}) file"
            BibleOrgSysGlobals.checkXMLNoText( self.XMLTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( self.XMLTree, treeLocation )

            # Process the attributes first
            self.schemaLocation = ''
            version = None
            for attrib,value in self.XMLTree.items():
                if attrib=='version': version = value
                else:
                    logging.error( f"DG84 Unprocessed {attrib} attribute ({value}) in {treeLocation}" )
                    countNotKeptAttribute( self.XMLTree, attrib )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            if version not in ( None, '2.0','2.5','2.6','3.0', '3.1','3.1.1','3.1.2','3.2' ):
                logging.critical( f"Not sure if we can handle v{version} USX files" )
                if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Parsing USX v{version} file for {self.workName} {self.BBB}…" )

            # Now process the data
            topElements = []
            for element in self.XMLTree:
                if element.tag == 'list': # USX 3.2 container, i.e., \\list-s\\* … \\list-e\\*
                    topElements += [Element( 'ms', {'style':'list-s'} ), *element, Element( 'ms', {'style':'list-e'} )]
                elif element.tag == 'periph': # USX 3 container for a peripheral division -- there's no end marker in USFM
                    topElements += [Element( 'periph', element.attrib ), *element]
                else: topElements.append( element )
            for element in topElements:
                location = element.tag + " " + treeLocation
                if element.tag == 'book': # milestone (not a container)
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, location )
                    BibleOrgSysGlobals.checkXMLNoTail( element, location )
                    # Process the attributes
                    idField = bookStyle = None
                    for attrib,value in element.items():
                        if attrib=='id' or attrib=='code':
                            idField = value # Should be USFM bookcode (not like BBB which is BibleOrgSys BBB bookcode)
                            #if idField != BBB:
                            #    logging.warning( f"Unexpected book code ({idField}) in {location}" )
                        elif attrib=='style':
                            bookStyle = value
                        else:
                            logging.error( f"MD12 Unprocessed {attrib} attribute ({value}) in {location}" )
                            countNotKeptAttribute( element, attrib )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if bookStyle != 'id':
                        logging.warning( f"Unexpected style attribute ({bookStyle}) in {location}" )
                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    idLine = idField
                    if element.text and element.text.strip(): idLine += ' ' + element.text
                    self.addLine( 'id', idLine )
                    if version and version.startswith( '3.' ) and version != '3.0' \
                    and not any( paraElement.get( 'style' )=='usfm' for paraElement in self.XMLTree.iter( 'para' ) ):
                        self.addLine( 'usfm', version ) # Don't lose it (3.0 is our default for USFM exports)
                elif element.tag == 'chapter': # milestone (not a container)
                    loadChapterNumberField( element, location )
                elif element.tag == 'verse': # milestone (not a container in USX)
                    loadVerseNumberField( element, location ) # Not in a paragraph!
                elif element.tag == 'char': # Enhanced Hebrew can have top-level word groups.
                    self.appendToLastLine(loadCharField(element, location))
                elif element.tag == 'para':
                    if C == '-1': V = str( int(V) + 1 ) # first/id line will be -1:0
                    BibleOrgSysGlobals.checkXMLNoTail( element, location )
                    USFMMarker = element.attrib['style'] # Get the USFM code for the paragraph style
                    validMarker = BibleOrgSysGlobals.fixInvalidMarkerLevel( USFMMarker, f"{self.workName} {self.BBB} {C}:{V}", loadErrors ) # e.g., ili3 (or ili2 if mission critical)
                    if validMarker != USFMMarker: # Also change it in the XML, because loadParagraph() reads the style again
                        element.attrib['style'] = USFMMarker = validMarker
                    if BibleOrgSysGlobals.isNewlineMarker( USFMMarker ): # Also accepts e.g., ili3
                        loadParagraph( element, location )
                    elif usfm_markers_py.is_internal_marker( USFMMarker ): # the line begins with an internal USFM Marker -- append it to the previous line
                        text = element.text
                        if text is None: text = ''
                        if BibleOrgSysGlobals.debugFlag:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{self.BBB} {C}:{V} Found '\\{USFMMarker}' internal USFM marker at beginning of line with text: {text!r}" )
                            #assert False, "We want to stop here" # Not checked yet
                        if text:
                            loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{USFMMarker}' internal USFM marker at beginning of line with text: {text!r}" )
                            logging.critical( f"Found '\\{USFMMarker}' internal USFM Marker after {self.BBB} {C}:{V} at beginning of line with text: {text!r}" )
                        else: # no text
                            loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{USFMMarker}' internal USFM Marker at beginning of line (with no text)" )
                            logging.critical( f"Found '\\{USFMMarker}' internal USFM Marker after {self.BBB} {C}:{V} at beginning of line (with no text)" )
                        self.addPriorityError( 97, C, V, f"Found \\{USFMMarker} internal USFM Marker on new line in file" )
                        #lastText += '' if lastText.endswith(' ') else ' ' # Not always good to add a space, but it's their fault!
                        #lastText =  '\\' + USFMMarker + ' ' + text
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{self.BBB} {C} {V} Now have {lastMarker}:{lastText!r}" )
                    else: # the line begins with an unknown USFM Marker
                        try: status = element.attrib['status']
                        except KeyError: status = None
                        text = element.text
                        if text:
                            loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{USFMMarker}' unknown USFM Marker at beginning of line with text: {text!r}" )
                            logging.error( f"Found '\\{USFMMarker}' unknown USFM Marker after {self.BBB} {C}:{V} at beginning of line with text: {text!r}" )
                        else: # no text
                            loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{USFMMarker}' unknown USFM Marker at beginning of line (with no text)" )
                            logging.error( f"Found '\\{USFMMarker}' unknown USFM Marker after {self.BBB} {C}:{V} at beginning of line (with no text)" )
                        self.addPriorityError( 100, C, V, f"Found \\{USFMMarker} unknown USFM Marker on new line in file" )
                        fixed = False
                        if not BibleOrgSysGlobals.missionCriticalFlag \
                        or any( verseElement.get('number') for verseElement in element.iter( 'verse' ) ): # Never drop verses, even in mission-critical mode
                            # Keep the unknown marker paragraph unchanged (including any verses, etc. inside it) unless it's clearly an error
                            BibleOrgSysGlobals.checkUnknownNewlineMarker( USFMMarker, f"{self.workName} {self.BBB} {C}:{V}" )
                            loadParagraph( element, location )
                            fixed = True
                        elif status == 'unknown': # USX exporter already knew it was a bad marker
                            pass # Just drop it completely (in mission-critical mode)
                        else: # In mission-critical mode, we try to fix it (which changes the data) or else drop it
                            if DEBUGGING_THIS_MODULE:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USX unknown marker={C!r} text={V!r} status={USFMMarker} @ {text} {status} {self.workName}:{self.BBB}" )
                            for tryMarker in sortedNLMarkers: # Try to do something intelligent here -- it might be just a missing space
                                if USFMMarker.startswith( tryMarker ): # Let's try changing it
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  tryMarker={tryMarker!r}" )
                                    loadErrors.append( f"{self.BBB} {C}:{V} Changed '\\{USFMMarker}' unknown USFM Marker to {text!r} at beginning of line: {tryMarker}" )
                                    logging.warning( f"Changed '\\{USFMMarker}' unknown USFM Marker to {text!r} after {tryMarker} {self.BBB}:{C} at beginning of line: {V}" )
                                    paragraphText = element.text if element.text and element.text.strip() else ''
                                    if version is None: paragraphText = element.text.rstrip() # Don't need to strip extra spaces in v2
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"USXXMLBibleBook.load newLine: {paragraphStyle!r} {paragraphText!r}" )
                                    self.addLine( tryMarker, paragraphText )
                                    fixed = True
                                    break
                        if not fixed: # Otherwise, don't bother processing this line -- it'll just cause more problems later on
                            self.addPriorityError( 100, C, V, f"Left out \\{USFMMarker} paragraph because it has an unknown USFM Marker" )
                            loadErrors.append( f"{self.BBB} {C}:{V} Ignoring '\\{USFMMarker}' unknown USFM Marker at beginning of line (with no text)" )
                            logging.critical( f"Ignoring '\\{USFMMarker}' unknown USFM Marker after {self.workName} {self.BBB} {C}:{V} at beginning of line (with no text)" )
                elif element.tag == 'periph': # e.g., <periph alt="Cover" id="cover"> (its contents follow in topElements)
                    for attrib,value in element.items():
                        if attrib not in ('alt','id'):
                            logging.error( f"PR51 Unprocessed {attrib} attribute ({value}) in {location}" )
                            countNotKeptAttribute( element, attrib )
                    periphText = element.get( 'alt', '' )
                    if element.get( 'id' ): periphText += f'|id="{element.get( "id" )}"'
                    self.addLine( 'periph', periphText )
                elif element.tag == 'table':
                    if C == '-1': V = str( int(V) + 1 ) # first/id line will be -1:0
                    for attrib,value in element.items():
                        if attrib != 'vid': # vid is just the verse that the table continues
                            logging.error( f"TT33 Unprocessed {attrib} attribute ({value}) in {location}" )
                            countNotKeptAttribute( element, attrib )
                    BibleOrgSysGlobals.checkXMLNoText( element, location, 'TT42' )
                    BibleOrgSysGlobals.checkXMLNoTail( element, location, 'TT88' )
                    for subelement in element:
                        sublocation = subelement.tag + " in " + location
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here1", sublocation )
                        BibleOrgSysGlobals.checkXMLNoText( subelement, sublocation, 'GR12' )
                        BibleOrgSysGlobals.checkXMLNoTail( subelement, sublocation, 'JG78' )
                        assert subelement.tag == 'row'
                        # Process the attribute
                        rowStyle = None
                        for attrib,value in subelement.items():
                            if attrib=='style': rowStyle = value
                            else:
                                logging.error( f"LK46 Unprocessed {attrib} attribute ({value}) in {sublocation}" )
                                countNotKeptAttribute( subelement, attrib )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        assert rowStyle == 'tr'
                        self.addLine( 'tr', '' ) # If a verse starts inside this row, then the rest of the row goes after the verse number (as for USFM)
                        for sub2element in subelement:
                            sub2location = sub2element.tag + " in " + sublocation
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  hereT {self.workName} {self.BBB} {C}:{V} {sub2location}" )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {BibleOrgSysGlobals.elementStr( sub2element )}" )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  tC = {tableCode}" )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2location, 'TY45' )
                            if sub2element.tag == 'cell':
                                # Process the cell attributes
                                cellStyle = alignMode = None
                                columnSpan = 1
                                for attrib,value in sub2element.items():
                                    if attrib=='style': cellStyle = value
                                    elif attrib=='align': alignMode = value
                                    elif attrib=='colspan': columnSpan = int( value )
                                    else:
                                        logging.error( f"LP16 Unprocessed {attrib} attribute ({value}) in {sub2location}" )
                                        countNotKeptAttribute( sub2element, attrib )
                                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "cS", cellStyle, "aM", alignMode )
                                if BibleOrgSysGlobals.strictCheckingFlag:
                                    assert cellStyle in ('th1','th2','th3','th4', 'thr1','thr2','thr3','thr4', 'tc1','tc2','tc3','tc4', 'tcr1','tcr2','tcr3','tcr4')
                                    assert alignMode in (None, 'start', 'end')
                                if columnSpan > 1 and cellStyle and cellStyle[-1].isdigit() and '-' not in cellStyle: # e.g., tc1 over two columns is \\tc1-2
                                    cellStyle += f"-{int(cellStyle.lstrip('thcr'))+columnSpan-1}"
                                cellSpace = '' if (self._rawLines[-1][1] or ' ')[-1]==' ' else ' ' # So the text of the cells isn't joined
                                self.appendToLastLine( f"{cellSpace}\\{cellStyle} {re.sub( r'\s*\n\s*', ' ', sub2element.text ) if not BibleOrgSysGlobals.isBlank(sub2element.text) else ''}" )
                                for sub3element in sub2element:
                                    sub3location = sub3element.tag + " in " + sub2location
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    here3", sub3location )
                                    if sub3element.tag == 'note':
                                        BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location, 'TY47' )
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "NOTE", BibleOrgSysGlobals.elementStr( sub3element ) )
                                        processedNoteField = loadNoteField( sub3element, sub3location )
                                        if BibleOrgSysGlobals.strictCheckingFlag: assert '\n' not in processedNoteField
                                        self.appendToLastLine( processedNoteField )
                                        #for sub4element in sub3element:
                                            #sub4location = sub4element.tag + " in " + sub3location
                                            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    here4", sub4location )
                                            #BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4location, 'TZ49' )
                                            #if sub4element.tag == 'char':
                                                #tableCode += loadCharField( sub4element, sub4location )
                                            #else:
                                                #logging.error( f"KA28 Unprocessed {sub3element.tag} sub4element after {self.BBB} {C}:{V} in {sub4location}" )
                                                #self.addPriorityError( 1, C, V, f"Unprocessed {sub4element.tag} sub4element" )
                                                #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        #if not BibleOrgSysGlobals.isBlank( sub3element.tail ):
                                            #tableCode += sub3element.tail
                                    elif sub3element.tag == 'verse': # Have a verse number inside a table
                                        BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3location, 'TY47' )
                                        loadVerseNumberField( sub3element, sub3location )
                                    elif sub3element.tag == 'char': # Have formatting inside a table
                                        self.appendToLastLine( loadCharField( sub3element, sub3location ) )
                                    elif sub3element.tag == 'ref':
                                        self.appendToLastLine( getReferenceText( sub3element, sub3location ) + (sub3element.tail or '') )
                                    else:
                                        logging.error( f"KA29 Unprocessed {sub3element.tag} sub3element after {self.BBB} {C}:{V} in {sub3location}" )
                                        countNotKeptElement( sub3element )
                                        self.addPriorityError( 1, C, V, f"Unprocessed {sub3element.tag} sub3element" )
                                        if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            elif sub2element.tag == 'verse':
                                loadVerseNumberField( sub2element, sub2location )
                            else:
                                logging.error( f"VA81 Unprocessed {sub2element.tag} sub2element after {self.BBB} {C}:{V} in {sub2location}" )
                                countNotKeptElement( sub2element )
                                self.addPriorityError( 1, C, V, f"Unprocessed {sub2element.tag} sub2element" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                elif element.tag == 'note':
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "NOTE", BibleOrgSysGlobals.elementStr( element ) )
                    processedNoteField = loadNoteField( element, location )
                    if BibleOrgSysGlobals.strictCheckingFlag: assert '\n' not in processedNoteField
                    # A note following a chapter must not turn its address into
                    # e.g. "119\\f" (ESV Psalms).
                    self.appendToLastLine( (' ' if V == '0' else '') + processedNoteField )
                elif element.tag == 'ms': # milestone between paragraphs (USX 3)
                    msStyle = element.get( 'style' )
                    if usfm_markers_py.is_newline_marker( msStyle ): # e.g., ts
                        self.addLine( msStyle, '' )
                    else: # Make sure that it's not joined onto a chapter or verse number, etc.
                        lastText = self._rawLines[-1][1]
                        self.appendToLastLine( (' ' if lastText and lastText[-1]!=' ' else '') + getMilestoneText( element, location ) )
                elif element.tag == 'sidebar': # USX 3 study Bible sidebar, i.e., \esb … \esbe
                    BibleOrgSysGlobals.checkXMLNoText( element, location )
                    for attrib,value in element.items():
                        if attrib not in ('style','category'):
                            logging.error( f"SB12 Unprocessed {attrib} attribute ({value}) in {location}" )
                            countNotKeptAttribute( element, attrib )
                    self.addLine( 'esb', '' )
                    if element.get( 'category' ): self.appendToLastLine( f"\\cat {element.get( 'category' )}\\cat*" )
                    for subelement in element:
                        sublocation = f'{subelement.tag} {location}'
                        if subelement.tag == 'para':
                            loadParagraph( subelement, sublocation )
                        elif subelement.tag == 'note':
                            self.appendToLastLine( loadNoteField( subelement, sublocation ) )
                        else:
                            logging.error( f"SB14 Unprocessed {subelement.tag} element in {sublocation}" )
                            countNotKeptElement( subelement )
                            self.addPriorityError( 1, C, V, f"Unprocessed {subelement.tag} element in sidebar" )
                    self.addLine( 'esbe', '' )
                else:
                    logging.error( f"DV60 Unprocessed {element.tag} element after {self.BBB} {C}:{V} in {location}" )
                    countNotKeptElement( element )
                    self.addPriorityError( 1, C, V, f"Unprocessed {element.tag} element" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"

        if loadErrors: self.checkResultsDictionary['Load Errors'] = loadErrors
        self.collectNotKeptCounts() # In case we're being run by another process
    # end of USXXMLBibleBook.load
# end of class USXXMLBibleBook



def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    from BibleOrgSys.InputOutput import USXFilenames, USFMFilenames
    from BibleOrgSys.Formats import USFMBibleBook

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    def getShortVersion( someString ):
        maxLen = 140
        if len(someString)<maxLen: return someString
        return someString[:int(maxLen/2)]+'…'+someString[-int(maxLen/2):]

    name, testFolder = "Matigsalug", Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/PT7.5 Exports/USX/MBTV/' ) # You can put your USX test folder here
    name2, testFolder2 = "Matigsalug", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/' ) # You can put your USFM test folder here (for comparing the USX with)
    if os.access( testFolder, os.R_OK ):
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Scanning USX  {name} from {testFolder}…" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Scanning USFM {name} from {testFolder2}…" )
        fileList = USXFilenames.USXFilenames( testFolder ).getConfirmedFilenameTuples()
        for BBB,filename in fileList:
            if BBB in (
                     'GEN',
                    'RUT', 'EST',
                    'DAN', 'JNA',
                    'MAT','MRK','LUK','JHN','ACT',
                    'ROM','CO1','CO2','GAL','EPH','PHP','COL','TH1','TH2','TI1','TI2','TIT','PHM',
                    'HEB','JAM','PE1','PE2','JN1','JN2','JN3','JDE','REV'
                    ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading USX {BBB} from {filename}…" )
                UxBB = USXXMLBibleBook( name, BBB )
                UxBB.load( filename, testFolder )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  ID is {UxBB.getField( 'id' )!r}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Header is {UxBB.getField( 'h' )!r}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Main titles are {UxBB.getField( 'mt1' )!r} and {UxBB.getField( 'mt2' )!r}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, UxBB )
                UxBB.validateMarkers()
                UxBBVersification = UxBB.getVersification()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, UxBBVersification )
                UxBBAddedUnits = UxBB.getAddedUnits()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, UxBBAddedUnits )
                UxBB.checkBook()
                UxBBErrors = UxBB.getCheckResults()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, UxBBErrors )
                break

                # # Test our USX code by comparing with the original USFM books
                # if os.access( testFolder2, os.R_OK ):
                #     fileList2 = USFMFilenames.USFMFilenames( testFolder2 ).getConfirmedFilenameTuples()
                #     found2 = False
                #     for BBB2,filename2 in fileList2:
                #         if BBB2 == BBB:
                #             found2 = True; break
                #     if found2:
                #         vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading USFM {BBB2} from {filename2}…" )
                #         UBB = USFMBibleBook.USFMBibleBook( name, BBB )
                #         UBB.load( filename2, testFolder2 )
                #         #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  ID is {UBB.getField( 'id' )!r}" )
                #         #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Header is {UBB.getField( 'h' )!r}" )
                #         #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Main titles are {UBB.getField( 'mt1' )!r} and {UBB.getField( 'mt2' )!r}" )
                #         vPrint( 'Info', DEBUGGING_THIS_MODULE, UBB )
                #         UBB.validateMarkers()

                #         # Now compare the USX and USFM projects
                #         if 0:
                #             vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nPRINTING COMPARISON" )
                #             ixFrom, ixTo = 8, 40
                #             if ixTo-ixFrom < 10:
                #                 vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"UsxBB[{ixFrom}-{ixTo}]" )
                #                 for ix in range( ixFrom, ixTo ): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {'   ' if UxBB._processedLines[ix]==UBB._processedLines[ix] else 'BAD'} {UxBB._processedLines[ix]}" )
                #                 vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"UsfBB[{ixFrom}-{ixTo}]" )
                #                 for ix in range( ixFrom, ixTo ): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {'   ' if UxBB._processedLines[ix]==UBB._processedLines[ix] else 'BAD'} {UBB._processedLines[ix]}" )
                #             else:
                #                 for ix in range( ixFrom, ixTo ):
                #                     vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"UsxBB[{ix}]: {'   ' if UxBB._processedLines[ix]==UBB._processedLines[ix] else 'BAD'} {UxBB._processedLines[ix]}" )
                #                     vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"UsfBB[{ix}]: {'   ' if UxBB._processedLines[ix]==UBB._processedLines[ix] else 'BAD'} {UBB._processedLines[ix]}" )
                #             vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "END COMPARISON\n" )

                #         mismatchCount = 0
                #         UxL, UL = len(UxBB), len(UBB)
                #         for i in range(0, max( UxL, UL ) ):
                #             if i<UxL and i<UL:
                #                 if UxBB._processedLines[i] != UBB._processedLines[i]:
                #                     if BibleOrgSysGlobals.verbosityLevel > 0:
                #                         vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{BBB} line {i} not equal: {UxBB._processedLines[i].getCleanText()}({UxBB._processedLines[i].getMarker()}) from {UBB._processedLines[i].getCleanText()}({UBB._processedLines[i].getMarker()})" )
                #                     if 1 and BibleOrgSysGlobals.verbosityLevel > 0:
                #                         vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "usx ", repr(UxBB._processedLines[i]) )
                #                         vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "usx ", i, len(UxBB._processedLines[i]), UxBB._processedLines[i].getMarker(), UxBB._processedLines[i].getOriginalText() )
                #                         vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "usfm", repr(UBB._processedLines[i]) )
                #                         vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "usfm", i, len(UBB._processedLines[i]), UBB._processedLines[i].getMarker() )
                #                     if UxBB._processedLines[i].getAdjustedText() != UBB._processedLines[i].getAdjustedText():
                #                         if BibleOrgSysGlobals.verbosityLevel > 0:
                #                             vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"   UsxBB[adj]: {getShortVersion( UxBB._processedLines[i].getAdjustedText() )!r}" )
                #                             vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"   UsfBB[adj]: {getShortVersion( UBB._processedLines[i].getAdjustedText() )!r}" )
                #                     if (UxBB._processedLines[i].getCleanText() or UBB._processedLines[i].getCleanText()) and UxBB._processedLines[i].getCleanText()!=UBB._processedLines[i].getCleanText():
                #                         if BibleOrgSysGlobals.verbosityLevel > 0:
                #                             vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"   UdsBB[clT]: {getShortVersion( UxBB._processedLines[i].getCleanText() )!r}" )
                #                             vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"   UsfBB[clT]: {getShortVersion( UBB._processedLines[i].getCleanText() )!r}" )
                #                     mismatchCount += 1
                #             else: # one has more lines
                #                 if BibleOrgSysGlobals.verbosityLevel > 0:
                #                     vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Linecount not equal: {i} from {UxL}" )
                #                 mismatchCount += 1
                #                 break
                #             if mismatchCount > 5 and BibleOrgSysGlobals.verbosityLevel > 0:
                #                 vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "…" ); break
                #         if mismatchCount == 0 and BibleOrgSysGlobals.verbosityLevel > 2:
                #             vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"All {UxL} processedLines matched!" )
                #     else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, USFM test folder doesn't contain the {BBB} book." )
                # else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, USFM test folder {testFolder2!r} doesn't exist on this computer." )
            else: vPrint( 'Info', DEBUGGING_THIS_MODULE, "*** Skipped USX/USFM compare on {}", BBB )
    else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, USX test folder {testFolder!r} doesn't exist on this computer." )
# end of USXXMLBibleBook.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    from BibleOrgSys.InputOutput import USXFilenames, USFMFilenames
    from BibleOrgSys.Formats import USFMBibleBook

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    def getShortVersion( someString ):
        maxLen = 140
        if someString is None or len(someString)<maxLen: return someString
        return someString[:int(maxLen/2)]+'…'+someString[-int(maxLen/2):]

    #name, testFolder = "Matigsalug", Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/PT7.3 Exports/USXExports/Projects/MBTV/' ) # You can put your USX test folder here
    #name, testFolder = "Matigsalug", Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/PT7.4 Exports/USX Exports/MBTV/' ) # You can put your USX test folder here
    name, testFolder = "Matigsalug", Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/Exports/USX/MBTV/' )
    # name, testFolder = "Matigsalug", Path( '/home/robert/BibleOrgSysData/BOSOutputFiles/BOS_USX3_Export/USX3Files/' )
    name2, testFolder2 = "Matigsalug", Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/My Paratext 8 Projects Latest/Exports/USX/MBTV/USFM.save/' )
    # name, testFolder = "Matigsalug", Path( '/mnt/SSDs/Work/VirtualBox_Shared_Folder/PT7.5 Exports/USX/MBTV/' ) # You can put your USX test folder here
    # name2, testFolder2 = "Matigsalug", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/' ) # You can put your USFM test folder here (for comparing the USX with)
    if os.access( testFolder, os.R_OK ):
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Scanning USX  {name} from {testFolder}…" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Scanning USFM {name} from {testFolder2}…" )
        fileList = USXFilenames.USXFilenames( testFolder ).getConfirmedFilenameTuples()
        for BBB,filename in fileList:
            if BBB in (
                    'GEN','EXO','LEV','NUM','DEU',
                    'JOS','JDG',
                    'RUT','SA1','SA2','KI1','KI2','CH1','CH2'
                    'EZR','NEH','EST',
                    'PSA','PRO','SNG',
                    'ISA','JER',
                    'DAN', 'JNA',
                    'MAT','MRK','LUK','JHN','ACT',
                    'ROM','CO1','CO2','GAL','EPH','PHP','COL','TH1','TH2','TI1','TI2','TIT','PHM',
                    'HEB','JAM','PE1','PE2','JN1','JN2','JN3','JDE','REV'
                    ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading USX {BBB} from {filename}…" )
                UxBB = USXXMLBibleBook( name, BBB )
                UxBB.load( filename, testFolder )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  ID is {UxBB.getField( 'id' )!r}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Header is {UxBB.getField( 'h' )!r}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Main titles are {UxBB.getField( 'mt1' )!r} and {UxBB.getField( 'mt2' )!r}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, UxBB )
                UxBB.validateMarkers()
                UxBBVersification = UxBB.getVersification()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, UxBBVersification )
                UxBBAddedUnits = UxBB.getAddedUnits()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, UxBBAddedUnits )
                UxBB.checkBook()
                UxBBErrors = UxBB.getCheckResults()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, UxBBErrors )

                # Test our USX code by comparing with the original USFM books
                if os.access( testFolder2, os.R_OK ):
                    fileList2 = USFMFilenames.USFMFilenames( testFolder2 ).getConfirmedFilenameTuples()
                    found2 = False
                    for BBB2,filename2 in fileList2:
                        if BBB2 == BBB:
                            found2 = True; break
                    if found2:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading USFM {BBB2} from {filename2}…" )
                        UBB = USFMBibleBook.USFMBibleBook( name, BBB )
                        UBB.load( filename2, testFolder2 )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  ID is {UBB.getField( 'id' )!r}" )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Header is {UBB.getField( 'h' )!r}" )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Main titles are {UBB.getField( 'mt1' )!r} and {UBB.getField( 'mt2' )!r}" )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, UBB )
                        UBB.validateMarkers()

                        if 0: # Display a given chunk of each book
                            ixFrom, ixTo = 400, 415 # Set the beginning and end ranges here
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nPRINTING COMPARISON" )
                            if ixTo-ixFrom < 10: # Only a few -- display USX block then USFM block
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"UsxBB[{ixFrom}-{ixTo}]" )
                                for ix in range( ixFrom, min( ixTo, len(UxBB._processedLines) ) ):
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {'   ' if UxBB._processedLines[ix]==UBB._processedLines[ix] else 'BAD'} {UxBB._processedLines[ix]}" )
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"UsfBB[{ixFrom}-{ixTo}]" )
                                for ix in range( ixFrom, min( ixTo, len(UBB._processedLines) ) ):
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {'   ' if UxBB._processedLines[ix]==UBB._processedLines[ix] else 'BAD'} {UBB._processedLines[ix]}" )
                            else: # Too many -- display USX then USFM lines interleaved
                                for ix in range( ixFrom, ixTo ):
                                    try:
                                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"UsxBB[{ix}]: {'   ' if UxBB._processedLines[ix]==UBB._processedLines[ix] else 'BAD'} {UxBB._processedLines[ix]}" )
                                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"UsfBB[{ix}]: {'   ' if UxBB._processedLines[ix]==UBB._processedLines[ix] else 'BAD'} {UBB._processedLines[ix]}" )
                                        if UxBB._processedLines[ix].extras:
                                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"UsxBB[{ix}]: {'   ' if UxBB._processedLines[ix].extras==UBB._processedLines[ix].extras else 'BAD'} {UxBB._processedLines[ix].extras}" )
                                        if UBB._processedLines[ix].extras:
                                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"UsfBB[{ix}]: {'   ' if UxBB._processedLines[ix].extras==UBB._processedLines[ix].extras else 'BAD'} {UBB._processedLines[ix].extras}" )
                                    except IndexError:
                                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"     [{ix}] Oops Usx has {len(UxBB._processedLines)} entries, Usfm has {len(UBB._processedLines)}." )
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "END COMPARISON\n" )

                        # Now compare the USX and USFM projects
                        mismatchCount = 0
                        UxL, UL = len(UxBB), len(UBB)
                        for i in range(0, max( UxL, UL ) ):
                            if i<UxL and i<UL:
                                if UxBB._processedLines[i] != UBB._processedLines[i]:
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{BBB} line {i} not equal:\n  USX  {UxBB._processedLines[i].getCleanText()}({UxBB._processedLines[i].getMarker()}) \n  USFM {UBB._processedLines[i].getCleanText()}({UBB._processedLines[i].getMarker()})" )
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "usx ", repr(UxBB._processedLines[i]) )
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "usx ", i, len(UxBB._processedLines[i]), UxBB._processedLines[i].getMarker(), UxBB._processedLines[i].getOriginalText() )
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "usfm", repr(UBB._processedLines[i]) )
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "usfm", i, len(UBB._processedLines[i]), UBB._processedLines[i].getMarker() )
                                    if UxBB._processedLines[i].getAdjustedText() != UBB._processedLines[i].getAdjustedText():
                                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"   UsxBB[adj]: {getShortVersion( UxBB._processedLines[i].getAdjustedText() )!r}" )
                                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"   UsfBB[adj]: {getShortVersion( UBB._processedLines[i].getAdjustedText() )!r}" )
                                    if (UxBB._processedLines[i].getCleanText() or UBB._processedLines[i].getCleanText()) and UxBB._processedLines[i].getCleanText()!=UBB._processedLines[i].getCleanText():
                                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"   UdsBB[clT]: {getShortVersion( UxBB._processedLines[i].getCleanText() )!r}" )
                                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"   UsfBB[clT]: {getShortVersion( UBB._processedLines[i].getCleanText() )!r}" )
                                    mismatchCount += 1
                            else: # one has more lines
                                if BibleOrgSysGlobals.verbosityLevel > 0:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Linecount not equal: {i} from {UxL}" )
                                mismatchCount += 1
                                break
                            if mismatchCount > 5 and BibleOrgSysGlobals.verbosityLevel > 0:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "…" ); break
                        if mismatchCount == 0 and BibleOrgSysGlobals.verbosityLevel > 2:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"All {UxL} processedLines matched!" )
                    else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, USFM test folder doesn't contain the {BBB} book." )
                else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, USFM test folder {testFolder2!r} doesn't exist on this computer." )
            else: vPrint( 'Never', DEBUGGING_THIS_MODULE, "*** Skipped USX/USFM compare on {}", BBB )
    else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, USX test folder {testFolder!r} doesn't exist on this computer." )
# end of USXXMLBibleBook.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( SHORT_PROGRAM_NAME, PROGRAM_VERSION )
# end of USXXMLBibleBook.py
