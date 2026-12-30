#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# ESFMBibleBook.py
#
# Module handling the ESFM markers for Bible books
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating ESFM Bible books.

See https://GitHub.com/Freely-Given-org/ESFM for more info on ESFM.
        \\id 1JN - Matigsalug Translation v1.0.17
        \\usfm 3.0
        \\ide UTF-8
        \\rem ESFM v0.7 JN1
        \\rem WORKDATA Matigsalug.txt
        \\rem FILEDATA Matigsalug.JN1.txt
        \\rem WORDTABLE Matigsalug.words.tsv
        \\h 1 Huwan
        \\toc1 1 Huwan
        \\toc2 1 Huwan
        \\toc3 1Huw
        \\mt2 Ka an-anayan ne sulat ni
        \\mt1 Huwan

NOTE: We've started adding coding for the ESFM v0.6 spec,
    but not yet removed the old code
    (which may or may not still be needed and may or may not still work).

CHANGELOG:
    2026-04-12 Allow for an online folder to be used
    2026-05-11 Switched to usfm_markers_py
    2026-12-18 Only log note markers at the start of a line in strict mode, but still record them as load errors
    2026-12-29 Allow for alternative lines, e.g., \\zalts1
    2026-12-30 Give the correct verse in load messages (it was often the following verse)
"""
import os
from pathlib import Path
import logging

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.InputOutput.ESFMFile import ESFMFile
from BibleOrgSys.Bible import Bible, BibleBook
import usfm_markers_py
from BibleOrgSys.Internals.InlineMarkup import VERSE_CHARACTER_MARKER_RE
from BibleOrgSys.Internals.InternalBibleBook import getLineCV
from BibleOrgSys.Internals.NotKept import countNotKept
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "ESFMBibleBook"
PROGRAM_NAME = "ESFM Bible book handler"
PROGRAM_VERSION = '0.57'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


ESFM_SEMANTIC_TAGS = 'AGLOPQTS' # S is put last coz it must be the last tag if there are multiple tags
ESFM_STRONGS_TAGS = 'HG'


sortedNLMarkers = None


class ESFMBibleBook( BibleBook ):
    """
    Class to load and manipulate a single ESFM file / book.
    """

    def __init__( self, containerBibleObject:Bible, BBB:BookCode ) -> None:
        """
        Create the ESFM Bible book object.
        """
        BibleBook.__init__( self, containerBibleObject, BBB ) # Initialise the base class
        self.objectNameString = 'ESFM Bible Book object'
        self.objectTypeString = 'ESFM'

        global sortedNLMarkers
        if sortedNLMarkers is None:
            sortedNLMarkers = sorted( usfm_markers_py.get_newline_markers_list('Combined'), key=len, reverse=True )

        self.ESFMWorkDataFilename = self.ESFMFileDataFilename = self.ESFMWordTableFilename = None
    # end of __init__


    def load( self, filename, folder=None ) -> None:
        """
        Load the ESFM Bible book from a file.

        Tries to combine physical lines into logical lines,
            i.e., so that all lines begin with a ESFM paragraph marker.

        Uses the addLine function of the base class to save the lines.

        Note: the base class later on will try to break apart lines with a paragraph marker in the middle --
                we don't need to worry about doing that here.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"ESFMBibleBook.load( {filename}, {folder} )" )


        def oldESFMPreprocessing( BBB:BookCode, C:str, V:str, marker, original_text ):
            """
            Converts ESFM tagging to pseudo-USFM codes for easier handling later on.

            Parameters:
                BBB, C, V parameters are just for use in error messages
                original_text is the text line from the file

            Returns:
                A string replacement to use instead of original_text

            Converts:
                XXX=PYYYY to \\dic PXXX=YYY\\dic*
                    e.g., "{the three lepers}=PMat6Lepers" to "the three lepers\\dic Pthe_three_lepers=Mat6lepers\\dic*"
                i.e, braces and equal signs are removed from the text
                    and the information is placed in a \\dic field.

            Note: This DOESN'T remove the underline/underscore characters used to join translated words
                which were one word in the original, e.g., went_down
            """
            if len(original_text)>5: # Don't display for "blank" lines (like '\\v 10 ')
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                    fnPrint( DEBUGGING_THIS_MODULE, f"ESFMBibleBook.oldESFMPreprocessing( {BBB} {C}:{V}, {marker}, '{original_text}' )" )


            def saveWord( BBB:BookCode, C:str, V:str, word ) -> None:
                """
                """
                # fnPrint( DEBUGGING_THIS_MODULE, f"ESFMBibleBook.saveWord( {BBB}, {C}:{V}, '{word}' )" )
                assert word and ' ' not in word
            # end of saveWord

            def saveSemanticTag( BBB:BookCode, C:str, V:str, word, tag ) -> str:
                """
                Fills the semantic dictionary with keys:
                    'Tag errors': contains a list of 4-tuples (BBB,C,V,errorWord)
                    'Missing': contains a dictionary
                    'A' 'G' 'L' 'O' 'P' 'Q' entries each containing a dictionary
                        where the key is the name (e.g., 'Jonah')
                        and the entry is a list of 4-tuples (BBB,C,V,actualWord)

                Returns a character SFM field to be inserted into the line
                    (for better compatibility with the software chain).
                """
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                    fnPrint( DEBUGGING_THIS_MODULE, f"ESFMBibleBook.saveSemanticTag( {BBB} {C}:{V}, '{word}', '{tag}' )" )
                assert word and ' ' not in word
                assert tag and tag[0]=='=' and len(tag)>=2
                tagMarker, tagContent = tag[1], tag[2:]

                thisDict = self.containerBibleObject.semanticDict
                if tagMarker not in ESFM_SEMANTIC_TAGS:
                    loadErrors.append( f"{self.BBB} {C}:{V} unknown ESFM {tagMarker!r} tag content {tagContent!r}" )
                    logging.error( f"ESFM tagging error in {BBB} {C}:{V}: unknown {tagMarker!r} tag in {tag!r}" )
                    self.addPriorityError( 15, C, V, "Unknown ESFM semantic tag" )
                    if 'Tag errors' not in thisDict: thisDict['Tag errors'] = []
                    thisDict['Tag errors'].append( (BBB,C,V,tag[1:]) )
                if not tagContent: tagContent = word

                # Now look in the semantic database
                if tagMarker in thisDict \
                and tagContent in thisDict[tagMarker]:
                    thisDict[tagMarker][tagContent].append( (BBB,C,V,word) )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Now have {tagMarker}:{tagContent}={thisDict[tagMarker][tagContent]}" )
                else: # couldn't find it
                    loadErrors.append( f"{self.BBB} {C}:{V} unknown ESFM {tagMarker!r} tag content {tagContent!r}" )
                    logging.error( f"ESFM tagging error in {BBB} {C}:{V}: unknown {tagMarker!r} tag content {tagContent!r}" )
                    self.addPriorityError( 15, C, V, "Unknown ESFM semantic tag" )
                    if 'Missing' not in thisDict: thisDict['Missing'] = {}
                    if tagMarker not in thisDict['Missing']: thisDict['Missing'][tagMarker] = {}
                    if tagContent not in thisDict['Missing'][tagMarker]: thisDict['Missing'][tagMarker][tagContent] = []
                    thisDict['Missing'][tagMarker][tagContent].append( (BBB,C,V) if word==tagContent else (BBB,C,V,word) )

                if word==tagContent:
                    return f"\\sem {tagMarker} {word}\\sem*"
                return f"\\sem {tagMarker} {word}={tagContent}\\sem*"
            # end of saveSemanticTag


            def saveStrongsTag( BBB:BookCode, C:str, V:str, word, tag ) -> str:
                """
                Returns a character SFM field to be inserted into the line
                    (for better compatibility with the software chain).
                """
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                    fnPrint( DEBUGGING_THIS_MODULE, f"ESFMBibleBook.saveStrongsTag( {BBB}, {C}:{V}, '{word}', '{tag}' )" )
                assert word and ' ' not in word
                assert tag and tag[0]=='=' and tag[1]=='S' and len(tag)>=3
                tagMarker, tagContent = tag[2], tag[3:]

                thisDict = self.containerBibleObject.StrongsDict
                if tagMarker not in ESFM_STRONGS_TAGS:
                    loadErrors.append( f"{self.BBB} {C}:{V} unknown ESFM {tagMarker!r} tag content {tagContent!r}" )
                    logging.error( f"ESFM tagging error in {BBB} {C}:{V}: unknown {tagMarker!r} tag in {tag!r}" )
                    self.addPriorityError( 10, C, V, "Unknown ESFM Strong's tag" )
                    if 'Tag errors' not in thisDict: thisDict['Tag errors'] = []
                    thisDict['Tag errors'].append( (BBB,C,V,tag[1:]) )
                if not tagContent: tagContent = word

                # Now look in the Strongs database
                if tagMarker in thisDict \
                and tagContent in thisDict[tagMarker]:
                    thisEntry = thisDict[tagMarker][tagContent]
                    if isinstance( thisEntry, str ):
                        thisDict[tagMarker][tagContent] = [thisEntry] # Convert from a string to a list with the string as the first list item
                    thisDict[tagMarker][tagContent].append( (BBB,C,V,word) )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", tagMarker, tagContent, thisEntry )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Now have {tagMarker}:{tagContent}={thisDict[tagMarker][tagContent]}" )
                else: # couldn't find it
                    loadErrors.append( f"{self.BBB} {C}:{V} unknown ESFM {tagMarker!r} tag content {tagContent!r}" )
                    logging.error( f"ESFM tagging error in {BBB} {C}:{V}: unknown {tagMarker!r} tag content {tagContent!r}" )
                    self.addPriorityError( 10, C, V, "Unknown ESFM Strong's tag" )
                    if 'Missing' not in thisDict: thisDict['Missing'] = {}
                    if tagMarker not in thisDict['Missing']: thisDict['Missing'][tagMarker] = {}
                    if tagContent not in thisDict['Missing'][tagMarker]: thisDict['Missing'][tagMarker][tagContent] = []
                    thisDict['Missing'][tagMarker][tagContent].append( (BBB,C,V) if word==tagContent else (BBB,C,V,word) )

                return f"\\str {tagMarker} {tagContent}={word}\\str*"
            # end of saveStrongsTag


            # Main code for oldESFMPreprocessing
            # Analyse and collect all ESFM tags and special characters,
            #    and put the results into USFM type character fields
            bracedGroupFlag = underlineGroupFlag = startsWithUnderline = False
            word = underlineGroup = bracedGroupText = tagText = ''
            # The tag is the bit starting with =, e.g., '=PJonah'
            hangingUnderlineCount = 0 # Count of unclosed '…_ ' sequences
            lastChar = ''
            #textLen = len( original_text )
            resultText = ''
            firstWordFlag = True
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'oldESFMPreprocessing {BBB} {C}:{V}' )
            for j, originalChar in enumerate( original_text ):
                char = originalChar
                #nextChar = original_text[j+1] if j<textLen-1 else ''

                #if '{'  in original_text or '_' in original_text or '=' in original_text:
                #if C=='4' and V=='11':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  oldESFMPreprocessing {}={!r} lc={!r} uGF={} hUC={} uL={!r} bGF={} bG={!r} tg={!r} \n    oT={!r} \n    rT={!r}" \
                    #.format( j, originalChar, lastChar, underlineGroupFlag, hangingUnderlineCount, underlineGroup, bracedGroupFlag, bracedGroup, tag, original_text, resultText ) )

                # Handle hanging underlines, e.g., 'and_ ' or ' _then' or 'and_ they_ _were_ _not _ashamed'
                if char == ' ':
                    if lastChar == '_':
                        hangingUnderlineCount += 1
                        assert hangingUnderlineCount < 3
                        #assert resultText[-1] == ' '
                        #resultText = resultText[:-1] # Remove the space from the underline otherwise we'll get two spaces
                    if lastChar != '_' and (not underlineGroupFlag) and hangingUnderlineCount!=0:
                        #if underlineGroup: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"underlineGroup was: {underlineGroup!r}" )
                        underlineGroup = ''
                #if lastChar == ' ':
                    #startsWithUnderline =  char == '_'
                    #if char == ' ': hangingUnderlineCount += 1
                elif char == '_':
                    if lastChar == ' ':
                        hangingUnderlineCount -= 1
                        if hangingUnderlineCount < 0:
                            loadErrors.append( f"{self.BBB} {C}:{V} missing first part of ESFM underline group at position {j}" )
                            logging.error( f"ESFM underlining error at {j} in {BBB} {C}:{V}" )
                            self.addPriorityError( 10, C, V, "Missing first part of ESFM underline group" )
                            hangingUnderlineCount = 0 # recover

                if bracedGroupFlag:
                    if char == '}': bracedGroupFlag = False
                    else: bracedGroupText += '_' if char==' ' else char

                # Handle formation of output string but with tagged text converted into internal SFM fields
                #     e.g., 'And_ Elohim=G=SH430 _said=SH559:'
                #   becomes 'And_ Elohim\sem G Elohim\sem*\str H 430=Elohim\str* _said\str H 559=said\str*:'
                if tagText:
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert tagText[0] == '='
                    if char in ' _=' or char in BibleOrgSysGlobals.ALL_WORD_PUNCT_CHARS: # Note: A forward slash is permitted
                        if underlineGroupFlag:
                            underlineGroup += word
                            if char == '_': underlineGroup += char
                            else: underlineGroupFlag = False
                        if len(tagText) > 1:
                            if tagText[1]=='S':
                                resultText += saveStrongsTag( BBB, C, V, underlineGroup if underlineGroup else word, tagText )
                                underlineGroup = ''
                                underlineGroupFlag = hangingUnderlineFlag = False
                            elif bracedGroupText or word:
                                resultText += saveSemanticTag( BBB, C, V, bracedGroupText if bracedGroupText else word, tagText )
                            else: # WEB Luke 16:7 contains a footnote: \f + \ft 100 cors = about 2,110 liters or 600 bushels.\f*
                                logging.critical( f"Something funny with special symbol {V!r} at {char} {BBB}:{C}" )
                                if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                            if char == '_':
                                if not underlineGroupFlag: # it's just starting now
                                    underlineGroup += word + char
                                    underlineGroupFlag = True
                                char = ' ' # to go into resultText
                            elif char != '=': underlineGroupFlag = False
                            if char == '=': tagText = char # Started a new consecutive tag
                            else:
                                if word:
                                    saveWord( BBB, C, V, word )
                                    firstWordFlag = False
                                word = bracedGroupText = tagText = ''
                                if char!='}': resultText += char
                        else:
                            loadErrors.append( f"{self.BBB} {C}:{V} unexpected short ESFM tag at {j}={originalChar!r} in {original_text!r}" )
                            logging.error( f"ESFM tagging error in {BBB} {C}:{V}: unexpected short tag at {j}={originalChar!r} in {original_text!r}" )
                            self.addPriorityError( 21, C, V, "Unexpected ESFM short tag" )
                    else: # still in tag
                        tagText += char
                else: # not in tag
                    if char == '=':
                        assert not tagText
                        tagText = char
                    else: # still not in tag
                        if char == '{':
                            if (lastChar and lastChar!=' ') or tagText or bracedGroupFlag or bracedGroupText:
                                loadErrors.append( f"{self.BBB} {C}:{V} unexpected ESFM opening brace at {j}={originalChar!r} in {original_text!r}" )
                                logging.error( f"ESFM tagging error in {BBB} {C}:{V}: unexpected opening brace at {j}={originalChar!r} in {original_text!r}" )
                                self.addPriorityError( 20, C, V, "Unexpected ESFM opening brace" )
                            bracedGroupFlag = True
                            char = '' # nothing to go into resultText
                        elif char in ' _' or char in BibleOrgSysGlobals.DASH_CHARS:
                            if underlineGroupFlag:
                                underlineGroup += word
                                if char == '_':
                                    underlineGroup += char
                                    #char = ' ' # to go into resultText
                                else: underlineGroupFlag = False
                            elif char == ' ':
                                underlineGroupFlag = False
                                if startsWithUnderline:
                                    underlineGroup += word
                                    startsWithUnderline = False
                            elif char == '_':
                                if hangingUnderlineCount > 0:
                                    #char = '' # nothing to go into resultText
                                    #hangingUnderlineCount -= 1# underlineGroupFlag will be set instead below
                                    pass
                                else: # not hanging underline
                                    underlineGroup += word + char
                                    #char = ' ' # to go into resultText
                                underlineGroupFlag = True
                            if word:
                                if marker == 'v' and not firstWordFlag:
                                    saveWord( BBB, C, V, word )
                                firstWordFlag = False
                            word = ''
                        elif char!='}': word += char
                        if char!='}': resultText += char
                lastChar = originalChar

            #else: # TEMP: just remove all ESFM tags and special characters
                #inTag = False
                #for char in original_text:
                    #if inTag:
                        #if char in ' _' or char in BibleOrgSysGlobals.ALL_WORD_PUNCT_CHARS: # Note: A forward slash is permitted
                            #inTag = False
                            #resultText += char
                    #else: # not in tag
                        #if char == '=': inTag = True; continue
                        #resultText += char
                #resultText = resultText.replace('{','').replace('}','').replace('_(',' ').replace(')_',' ').replace('_',' ')

            if DEBUGGING_THIS_MODULE and resultText != original_text:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"from: {original_text!r}" )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f" got: {resultText!r}" )
                #assert original_text.count('_') == resultText.count('_') Not necessarily true
            elif BibleOrgSysGlobals.strictCheckingFlag or (BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE) \
            and ('{'  in original_text or '}' in original_text or '=' in original_text):
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "original:", repr(original_text) )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "returned:", repr(resultText) )

            return resultText
        # end of ESFMBibleBook.load.oldESFMPreprocessing


        def doAddLine( originalMarker, original_text ) -> None:
            """
            Check for newLine markers within the line (if so, break the line)
                and save the information in our database.

            Also checks for matching underlines.

            Also convert ~ to a proper non-break space.

            NOTE: We're always a line behind, so we have our own C and V here (for the messages).
            """
            nonlocal lineC, lineV
            C, V = lineC, lineV = getLineCV( originalMarker, original_text, lineC, lineV )
            #if (DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.verbosityLevel > 1) \
                #and (originalMarker not in ('c','v') or len(original_text)>5): # Don't display for "blank" lines (like '\v 10 ')
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ESFM doAddLine( {originalMarker!r}, {original_text!r} )" )
            # dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"ESFM doAddLine( {originalMarker=}, {original_text=} )" )

            marker, text = usfm_markers_py.to_standard_marker( originalMarker ) or originalMarker, original_text.replace( '~', ' ' )
            sourceMarker = originalMarker # What we save, even though it's not valid ESFM if it's unnumbered
            if marker != originalMarker:
                loadErrors.append( f"{self.BBB} {C}:{V} ESFM doesn't allow unnumbered marker \\{originalMarker}: {original_text!r}" )
                logging.error( f"ESFM doesn't allow the unnumbered marker after {self.BBB} {C}:{V} in \\{originalMarker}: {original_text!r}" )
                self.addPriorityError( 90, C, V, "ESFM doesn't allow unnumbered markers" )

            if '\\' in text: # Check markers inside the lines
                markerList = usfm_markers_py.get_marker_list_from_text( text )
                ix = 0
                for insideMarker, iMIndex, nextSignificantChar, fullMarker, characterContext, endIndex, markerField in markerList: # check paragraph markers
                    if insideMarker == '\\': # it's a free-standing backspace
                        loadErrors.append( f"{self.BBB} {C}:{V} Improper free-standing backspace character within line in \\{marker}: {text!r}" )
                        logging.error( f"Improper free-standing backspace character within line after {self.BBB} {C}:{V} in \\{marker}: {text!r}" ) # Only log the first error in the line
                        self.addPriorityError( 100, C, V, "Improper free-standing backspace character inside a line" )
                    elif text.startswith( '\\*', iMIndex+1+len(insideMarker) ): pass # A self-closed milestone (e.g., \\ts\\*) can be inside a line
                    elif usfm_markers_py.is_newline_marker(insideMarker): # Need to split the line for everything else to work properly
                        if ix==0:
                            loadErrors.append( f"{self.BBB} {C}:{V} NewLine marker {marker!r} shouldn't appear within line in \\{insideMarker}: {text!r}" )
                            logging.error( f"NewLine marker {marker!r} shouldn't appear within line after {insideMarker} {self.BBB}:{C} in \\{V}: {text!r}" ) # Only log the first error in the line
                            self.addPriorityError( 96, C, V, f"NewLine marker \\{insideMarker} shouldn't be inside a line" )
                        thisText = text[ix:iMIndex].rstrip()
                        self.addLine( sourceMarker, thisText )
                        ix = iMIndex + 1 + len(insideMarker) + len(nextSignificantChar) # Get the start of the next text -- the 1 is for the backslash
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Did a split from {originalMarker}:{original_text!r} to {marker}:{thisText!r} leaving {insideMarker}:{text[ix:]!r}" )
                        sourceMarker = insideMarker # setup for the next line
                        C, V = lineC, lineV = getLineCV( insideMarker, text[ix:], lineC, lineV )
                        marker = usfm_markers_py.to_standard_marker( insideMarker ) or insideMarker
                        if marker != insideMarker:
                            loadErrors.append( f"{self.BBB} {C}:{V} ESFM doesn't allow unnumbered marker within line \\{insideMarker}: {original_text!r}" )
                            logging.error( f"ESFM doesn't allow the unnumbered marker within line after {self.BBB} {C}:{V} in \\{insideMarker}: {original_text!r}" )
                            self.addPriorityError( 90, C, V, "ESFM doesn't allow unnumbered markers" )

                if ix != 0: # We must have separated multiple lines
                    text = text[ix:] # Get the final bit of the line

            if '_' in text:
                # Should this code be somewhere more general, e.g., in InternalBibleBook.py ???
                textWithoutMarkers = VERSE_CHARACTER_MARKER_RE.sub( '', text ) # The space after a marker isn't in the text, e.g., talantons\\add _of_silver\\add*
                leftCount, rightCount = textWithoutMarkers.count( '_ ' ), textWithoutMarkers.count( ' _' )
                if leftCount > rightCount:
                    loadErrors.append( f"{self.BBB} {C}:{V} Too many '_ ' sequences in {marker} text: {text}" )
                    logging.warning( f"Too many '_ ' sequences in {marker} line after {self.BBB} {C}:{V} at beginning of line with text: {text!r}" )
                elif leftCount < rightCount:
                    loadErrors.append( f"{self.BBB} {C}:{V} Too many ' _' sequences in {marker} text: {text}" )
                    logging.warning( f"Too many ' _' sequences in {marker} line after {self.BBB} {C}:{V} at beginning of line with text: {text!r}" )

            self.addLine( sourceMarker, text ) # Call the function in the base class to save the line (or the remainder of the line if we split it above)
        # end of ESFMBibleBook.doAddLine


        # Main code for ESFMBibleBook.load
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"Loading {filename}…" )
        #self.BBB = BBB
        #self.isSingleChapterBook = bos_books_codes_py.is_single_chapter_book( BBB )
        self.sourceFilename = filename
        self.sourceFolder = folder
        self.sourceFilepath = os.path.join( folder, filename ) if folder else filename
        originalBook = ESFMFile()
        originalBook.read( self.sourceFilepath )

        # Do some important cleaning up before we save the data
        C, V = '-1', '-1' # So first/id line starts at -1:0
        lineC, lineV = C, V # For doAddLine, which is always a line behind
        lastMarker = lastText = ''
        loadErrors:list[str] = []
        for marker,original_text in originalBook.lines: # Always process a line behind in case we have to combine lines
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"After {self.BBB} {C}:{V} \\{marker} {original_text!r}" )
            if not marker:
                logging.critical( f"After {self.BBB} {C}:{V} \\{marker} {original_text!r}" )
                if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                continue
            marker = BibleOrgSysGlobals.fixInvalidMarkerLevel( marker, f"{self.workName} {self.BBB} {C}:{V}", loadErrors ) # e.g., ili3 (or ili2 if mission critical)
            marker, original_text = BibleOrgSysGlobals.fixMissingChapterVerseSpace( marker, original_text, f"{self.workName} {self.BBB} {C}:{V}", loadErrors ) # e.g., \v24

            # Keep track of where we are for more helpful error messages
            if marker=='c' and original_text: C, V = original_text.split()[0], '0'
            elif marker=='v' and original_text:
                V = original_text.split()[0]
                if C == '-1': C = '1' # Some single chapter books don't have an explicit chapter 1 marker
            elif C == '-1' and marker not in ('headers','intro'): V = str( int(V) + 1 )
            elif marker=='restore': continue # Ignore these lines completely

            # Now load the actual Bible book data
            text = original_text
            # Disabled 2023-03-13
            # if marker in OFTEN_IGNORED_USFM_HEADER_MARKERS:
            #     text = original_text
            # else:
            #     text = oldESFMPreprocessing( self.BBB, C, V, marker, original_text ) # Convert ESFM encoding to pseudo-USFM
            if BibleOrgSysGlobals.isNewlineMarker( marker ) or BibleOrgSysGlobals.isAlternativeMarker( marker ): # Also accepts e.g., ili3 and zalts1
                if lastMarker: doAddLine( lastMarker, lastText )
                lastMarker, lastText = marker, text
            elif usfm_markers_py.is_internal_marker( marker ) \
            or (marker and marker.endswith('*') and usfm_markers_py.is_internal_marker( marker[:-1] ) ): # the line begins with an internal marker -- append it to the previous line
                if text:
                    loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{marker}' internal marker at beginning of line with text: {text!r}" )
                    logging.warning( f"Found '\\{marker}' internal marker after {self.BBB} {C}:{V} at beginning of line with text: {text!r}" )
                else: # no text
                    loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{marker}' internal marker at beginning of line (with no text)" )
                    logging.warning( f"Found '\\{marker}' internal marker after {self.BBB} {C}:{V} at beginning of line (with no text)" )
                self.addPriorityError( 27, C, V, f"Found \\{marker} internal marker on new line in file" )
                if not lastText.endswith(' '): lastText += ' ' # Not always good to add a space, but it's their fault!
                lastText +=  '\\' + marker + ' ' + text
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                    vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"{self.BBB} {C} {V} Appended {marker}:{lastMarker!r} to get combined line {text}:{lastText!r}" )
            elif usfm_markers_py.is_note_marker( marker ) \
            or marker and marker.endswith('*') and usfm_markers_py.is_note_marker( marker[:-1] ): # the line begins with a note marker -- append it to the previous line
                if text:
                    loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{marker}' note marker at beginning of line with text: {text!r}" )
                    if BibleOrgSysGlobals.strictCheckingFlag: # Common in uW files, so only log it when strict
                        logging.warning( f"Found '\\{marker}' note marker after {self.BBB} {C}:{V} at beginning of line with text: {text!r}" )
                else: # no text
                    loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{marker}' note marker at beginning of line (with no text)" )
                    if BibleOrgSysGlobals.strictCheckingFlag: # Common in uW files, so only log it when strict
                        logging.warning( f"Found '\\{marker}' note marker after {self.BBB} {C}:{V} at beginning of line (with no text)" )
                self.addPriorityError( 26, C, V, f"Found \\{marker} note marker on new line in file" )
                if not lastText.endswith(' ') and marker!='f': lastText += ' ' # Not always good to add a space, but it's their fault! Don't do it for footnotes, though.
                lastText +=  '\\' + marker + ' ' + text
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                    vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"{self.BBB} {C} {V} Appended {marker}:{lastMarker!r} to get combined line {text}:{lastText!r}" )
            else: # the line begins with an unknown marker (ESFM doesn't allow other custom markers)
                if text:
                    loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{marker}' unknown marker at beginning of line with text: {text!r}" )
                    logging.error( f"Found '\\{marker}' unknown marker after {self.BBB} {C}:{V} at beginning of line with text: {text!r}" )
                else: # no text
                    loadErrors.append( f"{self.BBB} {C}:{V} Found '\\{marker}' unknown marker at beginning of line (with no text)" )
                    logging.error( f"Found '\\{marker}' unknown marker after {self.BBB} {C}:{V} at beginning of line (with no text)" )
                self.addPriorityError( 100, C, V, f"Found \\{marker} unknown marker on new line in file" )
                if not BibleOrgSysGlobals.missionCriticalFlag: # Keep the unknown marker line unchanged (unless it's clearly an error)
                    BibleOrgSysGlobals.checkUnknownNewlineMarker( marker, f"{self.workName} {self.BBB} {C}:{V}" )
                    if lastMarker: doAddLine( lastMarker, lastText )
                    lastMarker, lastText = marker, text
                    continue
                # In mission-critical mode, we try to fix it (which changes the data) or else drop it
                for tryMarker in sortedNLMarkers: # Try to do something intelligent here -- it might be just a missing space
                    if marker.startswith( tryMarker ): # Let's try changing it
                        if lastMarker: doAddLine( lastMarker, lastText )
                        lastMarker, lastText = tryMarker, marker[len(tryMarker):] + ' ' + text
                        loadErrors.append( f"{self.BBB} {C}:{V} Changed '\\{marker}' unknown marker to {text!r} at beginning of line: {tryMarker}" )
                        logging.warning( f"Changed '\\{marker}' unknown marker to {text!r} after {tryMarker} {self.BBB}:{C} at beginning of line: {V}" )
                        break
                else: # No newline marker matched the start of this unknown marker, so drop this line -- it'll just cause more problems later on
                    loadErrors.append( f"{self.BBB} {C}:{V} Dropped bad ESFM line with {marker=} {text=}" )
                    logging.critical( f"Dropped bad '{self.workName}' ESFM line at {self.BBB} {C}:{V} with {marker=} {text=}" )
                    countNotKept( 'badly formed lines' )
        if lastMarker: doAddLine( lastMarker, lastText ) # Process the final line

        if not originalBook.lines: # There were no lines!!!
            loadErrors.append( f"{self.BBB} This ESFM file was totally empty: {self.sourceFilename}" )
            logging.error( f"ESFM file for {self.BBB} was totally empty: {self.sourceFilename}" )
            lastMarker, lastText = 'rem', 'This (ESFM) file was completely empty' # Save something since we had a file at least

        if loadErrors: self.checkResultsDictionary['Load Errors'] = loadErrors
        if 0 and BibleOrgSysGlobals.debugFlag and self.BBB=='JNA':
            for name,thisDict in  ( ('SEM',self.containerBibleObject.semanticDict), ('STR',self.containerBibleObject.StrongsDict) ):
                if 'Tag errors' in thisDict:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{name} Tag errors: {thisDict['Tag errors']}" )
                if 'Missing' in thisDict:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{name} Missing: {thisDict['Missing']}" )
                if thisDict == self.containerBibleObject.semanticDict:
                    for tag in ESFM_SEMANTIC_TAGS:
                        if tag in thisDict:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{name} Found {tag}: {thisDict[tag]}" )
                elif thisDict == self.containerBibleObject.StrongsDict:
                    for tag in ESFM_STRONGS_TAGS:
                        for num in thisDict[tag]:
                            if isinstance( thisDict[tag][num], list ):
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{name} Found {tag} {num}: {thisDict[tag][num]}" )
            assert False, "We want to stop here"
        #if debugging: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, self._rawLines ); assert False, "We want to stop here"

        self.lookForAuxiliaryFilenames()
        self.collectNotKeptCounts() # In case we're being run by another process
    # end of ESFMBibleBook.load


    def lookForAuxiliaryFilenames( self ) -> None:
        """
        Looks into the loaded ESFM book for WORKDATA, FILEDATA, and/or WORDTABLE auxiliary filenames.
            \\id 1JN - Matigsalug Translation v1.0.17
            \\usfm 3.0
            \\ide UTF-8
            \\rem ESFM v0.7 JN1
            \\rem WORKDATA Matigsalug.txt
            \\rem FILEDATA Matigsalug.JN1.txt
            \\rem WORDTABLE Matigsalug.words.tsv
            \\h 1 Huwan

        If it finds some, and if that particular filename is not yet already listed,
            loads any unique filename into a dict with the value set to None.
        Also checks that the referred file does actually exist.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"ESFMBibleBook.lookForAuxiliaryFilenames( {self.BBB} )" )
        for marker,rest in self._rawLines[:10]: # Should be within the first seven lines
            if marker != 'rem': continue
            if rest.startswith( 'WORKDATA ' ):
                filePart = rest[9:]
                # assert filePart.rstrip().endswith( '.txt' )
                assert filePart.endswith( '.txt' )
                if self.ESFMWorkDataFilename is None:
                    self.ESFMWorkDataFilename = filePart
                    if isinstance( self.sourceFolder, str ) and self.sourceFolder.startswith( 'https://' ): # then it's an online source
                        pass
                    else: # it's on the local filesystem
                        filepath = os.path.join( self.sourceFolder, filePart )
                        if not os.path.isfile( filepath ):
                            logging.critical( f"ESFMBibleBook.lookForAuxiliaryFilenames didn't find the WORK DATA file at {filepath}")
                else:
                    logging.critical( f"ESFMBibleBook.lookForAuxiliaryFilenames didn't expect MULTIPLE WORK DATA file lines: {self.BBB} has '{self.ESFMWorkDataFilename}' and now got '{filePart}'")
            elif rest.startswith( 'FILEDATA ' ):
                filePart = rest[9:]
                # assert filePart.rstrip().endswith( '.txt' )
                assert filePart.endswith( '.txt' )
                if self.ESFMFileDataFilename is None:
                    self.ESFMFileDataFilename = filePart
                    if isinstance( self.sourceFolder, str ) and self.sourceFolder.startswith( 'https://' ): # then it's an online source
                        pass
                    else: # it's on the local filesystem
                        filepath = os.path.join( self.sourceFolder, filePart )
                        if not os.path.isfile( filepath ):
                            logging.critical( f"ESFMBibleBook.lookForAuxiliaryFilenames didn't find the FILE DATA file at {filepath}")
                else:
                    logging.critical( f"ESFMBibleBook.lookForAuxiliaryFilenames didn't expect MULTIPLE FILE DATA file lines: {self.BBB} has '{self.ESFMFileDataFilename}' and now got '{filePart}'")
            if rest.startswith( 'WORDTABLE ' ):
                filePart = rest[10:]
                # assert filePart.rstrip().endswith( '.tsv' )
                assert filePart.endswith( '.tsv' )
                if self.ESFMWordTableFilename is None:
                    self.ESFMWordTableFilename = filePart
                    if isinstance( self.sourceFolder, str ) and self.sourceFolder.startswith( 'https://' ): # then it's an online source
                        pass
                    else: # it's on the local filesystem
                        filepath = os.path.join( self.sourceFolder, filePart )
                        if not os.path.isfile( filepath ):
                            logging.critical( f"ESFMBibleBook.lookForAuxiliaryFilenames didn't find the WORD TABLE file at {filepath}")
                else:
                    logging.critical( f"ESFMBibleBook.lookForAuxiliaryFilenames didn't expect MULTIPLE WORD TABLE file lines: {self.BBB} has '{self.ESFMWordTableFilename}' and now got '{filePart}'")
    # end of ESFMBibleBook.load.lookForAuxiliaryFilenames
# end of class ESFMBibleBook



def briefDemo() -> None:
    """
    Demonstrate reading and processing some ESFM Bible databases.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    def demoFile( name, filename, folder, BBB:BookCode ) -> None:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {BBB} from {filename}{f' from {folder}' if BibleOrgSysGlobals.verbosityLevel > 2 else ''}…" )
        EBB = ESFMBibleBook( name, BBB )
        EBB.load( filename, folder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  ID is {EBB.getField( 'id' )!r}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Header is {EBB.getField( 'h' )!r}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Main titles are {EBB.getField( 'mt1' )!r} and {EBB.getField( 'mt2' )!r}" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, EBB )
        EBB.validateMarkers()
        EBBVersification = EBB.getVersification()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, EBBVersification )
        UBBAddedUnits = EBB.getAddedUnits()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, UBBAddedUnits )
        discoveryDict = EBB._discover()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "discoveryDict", discoveryDict )
        EBB.checkBook()
        EBErrors = EBB.getCheckResults()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, EBErrors )
    # end of fullDemoFile


    from BibleOrgSys.InputOutput import USFMFilenames

    if 1: # Test individual files
        #name, testFolder, filename, BBB = "WEB", Path( '/srv/Bibles/English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/'), "06-JOS.usfm", "JOS" # You can put your test file here
        #name, testFolder, filename, BBB = "WEB", Path( '/srv/Bibles/English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/'), "44-SIR.usfm", "SIR" # You can put your test file here
        #name, testFolder, filename, BBB = "Matigsalug", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT102SA.SCP", "SA2" # You can put your test file here
        #name, testFolder, filename, BBB = "Matigsalug", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT15EZR.SCP", "EZR" # You can put your test file here
        name, testFolder, filename, BBB = "Matigsalug", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT41MAT.SCP", "MAT" # You can put your test file here
        #name, testFolder, filename, BBB = "Matigsalug", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT67REV.SCP", "REV" # You can put your test file here
        if os.access( testFolder, os.R_OK ):
            demoFile( name, filename, testFolder, BBB )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' doesn't exist on this computer." )

    if 0: # Test a whole folder full of files
        name, testFolder = "Matigsalug", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/' ) # You can put your test folder here
        #name, testFolder = "WEB", Path( '/srv/Bibles/English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/' ) # You can put your test folder here
        if os.access( testFolder, os.R_OK ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Scanning {name} from {testFolder}…" )
            fileList = USFMFilenames.USFMFilenames( testFolder ).getMaximumPossibleFilenameTuples()
            for BBB,filename in fileList:
                demoFile( name, filename, testFolder, BBB )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' doesn't exist on this computer." )
# end of ESFMBibleBook.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    def demoFile( name, filename, folder, BBB:BookCode ) -> None:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Loading {BBB} from {filename}{f' from {folder}' if BibleOrgSysGlobals.verbosityLevel > 2 else ''}…" )
        EBB = ESFMBibleBook( name, BBB )
        EBB.load( filename, folder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  ID is {EBB.getField( 'id' )!r}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Header is {EBB.getField( 'h' )!r}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Main titles are {EBB.getField( 'mt1' )!r} and {EBB.getField( 'mt2' )!r}" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, EBB )
        EBB.validateMarkers()
        EBBVersification = EBB.getVersification()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, EBBVersification )
        UBBAddedUnits = EBB.getAddedUnits()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, UBBAddedUnits )
        discoveryDict = EBB._discover()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "discoveryDict", discoveryDict )
        EBB.checkBook()
        EBErrors = EBB.getCheckResults()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, EBErrors )
    # end of fullDemoFile


    from BibleOrgSys.InputOutput import USFMFilenames

    if 1: # Test individual files
        #name, testFolder, filename, BBB = "WEB", Path( '/srv/Bibles/English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/'), "06-JOS.usfm", "JOS" # You can put your test file here
        #name, testFolder, filename, BBB = "WEB", Path( '/srv/Bibles/English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/'), "44-SIR.usfm", "SIR" # You can put your test file here
        #name, testFolder, filename, BBB = "Matigsalug", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT102SA.SCP", "SA2" # You can put your test file here
        #name, testFolder, filename, BBB = "Matigsalug", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT15EZR.SCP", "EZR" # You can put your test file here
        name, testFolder, filename, BBB = "Matigsalug", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT41MAT.SCP", "MAT" # You can put your test file here
        #name, testFolder, filename, BBB = "Matigsalug", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/'), "MBT67REV.SCP", "REV" # You can put your test file here
        if os.access( testFolder, os.R_OK ):
            demoFile( name, filename, testFolder, BBB )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' doesn't exist on this computer." )

    if 1: # Test a whole folder full of files
        name, testFolder = "Matigsalug", Path( '/mnt/HDs/Matigsalug/Bible/MBTV/' ) # You can put your test folder here
        #name, testFolder = "WEB", Path( '/srv/Bibles/English translations/WEB (World English Bible)/2012-06-23 eng-web_usfm/' ) # You can put your test folder here
        if os.access( testFolder, os.R_OK ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Scanning {name} from {testFolder}…" )
            fileList = USFMFilenames.USFMFilenames( testFolder ).getMaximumPossibleFilenameTuples()
            for BBB,filename in fileList:
                demoFile( name, filename, testFolder, BBB )
        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test folder '{testFolder}' doesn't exist on this computer." )
# end of ESFMBibleBook.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of ESFMBibleBook.py
