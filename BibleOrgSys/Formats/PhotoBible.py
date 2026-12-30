#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# PhotoBible.py
#
# Module exporting a Bible as JPEG images
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for exporting a Bible as small JPEG (photo) files for viewing on basic camera phones.

Needs the ImageMagick convert program.

    createPhotoBible( BibleObject, outputFolderpath:Path, defaultControlFolderpath:Path )

The code was moved here from BibleWriter.py in December 2026.
"""
from datetime import datetime
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
import logging
import os
import shutil
import subprocess
import sys
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint
from BibleOrgSys.Internals.InlineMarkup import advancePrechapterV
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BookCode import BookCode
import bos_books_codes_py
from bible_organisational_system import withPublishedVerseNumbers
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_ALL_INTRODUCTION_MARKERS, USFM_PRECHAPTER_MARKERS


LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "PhotoBible"
PROGRAM_NAME = "PhotoBible exporter"
PROGRAM_VERSION = '0.03'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


logger = logging.getLogger( SHORT_PROGRAM_NAME )


MAX_RENDERING_THREADS = 8 # Each one runs ImageMagick on one page (and other exports are often running at the same time)


def createPhotoBible( BibleObject, outputFolderpath:Path, defaultControlFolderpath:Path ) -> bool:
    """
    Write the internal Bible format out into small JPEG (photo) files
        that can be downloaded into a cheap (non-Java) camera phone.
    The folders have to be numbered to also sort in a sensible order and be easily navigable.

    The current format is 320x240 pixels.
        I need to see a page showing 26-32 characters per line and 13-14 lines per page

    Although this code could be made to handle different fonts,
        ImageMagick convert is unable to handle complex scripts.  :(

    Called by BibleWriter.toPhotoBible (which does the set-up).
    """
    import unicodedata

    ignoredMarkers, unhandledMarkers = set(), set()

    # First determine our frame and line sizes
    pixelWidth, pixelHeight = 240, 320
    pixelWidthManualSetting = BibleObject.getSetting( 'PBPixelWidth' )
    if pixelWidthManualSetting: pixelWidth = int( pixelWidthManualSetting )
    pixelHeightManualSetting = BibleObject.getSetting( 'PBPixelHeight' )
    if pixelHeightManualSetting: pixelWidth = int( pixelHeightManualSetting )
    assert 240 <= pixelWidth <= 1080
    assert 320 <= pixelHeight <= 1920
    #blankFilepath = os.path.join( defaultControlFolderpath, "blank-240x320.jpg" )
    # Used: convert -fill khaki1 -draw 'rectangle 0,0 240,24' blank-240x320.jpg.jpg yblank-240x320.jpg
    #       Available colors are at http://www.imagemagick.org/script/color.php
    if (pixelWidth, pixelHeight) == (240, 320):
        blankFilepath = os.path.join( defaultControlFolderpath, "yblank-240x320.jpg" )
    else:
        logger.critical( f"toPhotoBible needs a blank jpg file for {pixelWidth}x{pixelHeight} image" )
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
        return False
    leftPadding = 1
    defaultFontSize, defaultLeadingRatio = 20, 1.2
    defaultLineSize = int( defaultLeadingRatio * defaultFontSize )
    maxLineCharacters, maxLines = 23, 12 # Reduced from 26 to 23 for SIL fonts
    maxLineCharactersManualSetting = BibleObject.getSetting( 'PBMaxChars' )
    if maxLineCharactersManualSetting: maxLineCharacters = int( maxLineCharactersManualSetting )
    maxLinesManualSetting = BibleObject.getSetting( 'PBMaxLines' )
    if maxLinesManualSetting: maxLines = int( maxLinesManualSetting )
    assert 20 <= maxLineCharacters <= 40
    assert 10 <= maxLines <= 20
    maxBooknameLetters = 12 # For the header line — the chapter number is appended to this
    maxDown = pixelHeight-1 - defaultLineSize - 3 # Be sure to leave one blank line at the bottom
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"toPhotoBible -> {pixelWidth}x{pixelHeight} pixel JPEG frames" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  {maxLineCharacters} chars per line with {defaultFontSize} fontsize and {leftPadding} pixel(s) left padding" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  {maxLines} lines with {defaultLeadingRatio} leading -> {defaultLineSize} pixels" )

    # Now determine our fonts
    # Use "identify -list font" or "convert -list font" to see all fonts on the system (use the Font field, not the family field)
    # We need to choose fonts that can handle special characters well
    #if sys.platform.startswith( 'win' ):
        #defaultTextFontname, defaultHeadingFontname = "Times-New-Roman", "Liberation-Sans-Bold"
    #else:
        #defaultTextFontname, defaultHeadingFontname = "Times-New-Roman-Regular", "FreeSans-Bold"
    defaultTextFontname = BibleObject.getSetting( 'PBTextFont' )
    if not defaultTextFontname: defaultTextFontname = 'Charis-SIL'
    defaultHeadingFontname = BibleObject.getSetting( 'PBHeadingFont' )
    if not defaultHeadingFontname: defaultHeadingFontname = 'Andika'

    topLineColor = 'opaque'
    defaultMainHeadingFontcolor, defaultSectionHeadingFontcolor, defaultSectionCrossReferenceFontcolor = 'indigo', 'red1', 'royalBlue'
    #defaultVerseNumberFontcolor = 'DarkOrange1'
    namingFormat = 'Short' # 'Short' or 'Long' — affects folder and filenames
    colorVerseNumbersFlag = False
    #digitSpace = chr(8199) # '\u2007'
    verseDigitSubstitutions = { '0':'⁰', '1':'¹', '2':'²', '3':'³', '4':'⁴', '5':'⁵', '6':'⁶', '7':'⁷', '8':'⁸', '9':'⁹', }
    verseDigitSubstitutions |= dict( zip( 'abcdefgh', 'ᵃᵇᶜᵈᵉᶠᵍʰ' ) ) # For partial and published verse numbers, e.g., 4b


    def renderCommands( commandList, jpegFilepath ):
        """
        Given a list of commands, apply them to a new copy of the blank JPEG file.

        This is run in a separate thread, so mustn't use any of the variables that change from page to page.

        Returns an errorcode.
        """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"renderCommands: {commandList} on {jpegFilepath}" )

        shutil.copy( blankFilepath, jpegFilepath ) # Copy it under its own name

        # Run the script on our data
        if sys.platform.startswith( 'win' ): parameters = [ 'imconvert.exe' ]
        else: parameters = ['/usr/bin/timeout', '10s', '/usr/bin/convert' ]
        parameters.extend( commandList )
        parameters.append( jpegFilepath ) # input file
        parameters.append( jpegFilepath ) # output file
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Parameters", repr(parameters) )
        myProcess = subprocess.Popen( parameters, stdout=subprocess.PIPE, stderr=subprocess.PIPE )
        programOutputBytes, programErrorOutputBytes = myProcess.communicate()
        returnCode = myProcess.returncode

        # Process the output
        if programOutputBytes:
            programOutputString = programOutputBytes.decode( encoding='utf-8', errors='replace' )
            logger.critical( "renderCommands: " + programOutputString )
            #with open( os.path.join( outputFolderpath, 'UncompressedScriptOutput.txt" ), 'wt', encoding='utf-8' ) as myFile: myFile.write( programOutputString )
        if programErrorOutputBytes:
            programErrorOutputString = programErrorOutputBytes.decode( encoding='utf-8', errors='replace' )
            logger.critical( "renderE: " + programErrorOutputString )
            #with open( os.path.join( outputFolderpath, 'UncompressedScriptErrorOutput.txt" ), 'wt', encoding='utf-8' ) as myFile: myFile.write( programErrorOutputString )

        if returnCode: # e.g., 124 if it timed out (which doesn't give any message)
            logger.critical( f"toPhotoBible: failed to render {jpegFilepath} (error code {returnCode})" )
        return returnCode
    # end of createPhotoBible.renderCommands


    renderingFutures:dict[str,Future] = {} # Filepaths and the (perhaps unfinished) rendering of each page
    def queueRendering( commandList, jpegFilepath:str ) -> None:
        """
        Render the page in another thread, because ImageMagick is much slower than composing the page.
        """
        if jpegFilepath in renderingFutures: renderingFutures[jpegFilepath].result() # Don't write the same file from two threads
        renderingFutures[jpegFilepath] = renderingExecutor.submit( renderCommands, commandList, jpegFilepath )
    # end of createPhotoBible.queueRendering


    lastFontcolor = lastFontsize = lastFontname = None # We keep track of these to avoid unnecessary duplicates
    def renderLine( across, down, text, fontsize, fontname, fontcolor ) -> list:
        """
        Returns a list of commands to render the given text in a line.
        Tries to avoid including superfluous font and other commands.

            convert -pointsize 36 -fill red -draw 'text 10,10 "Happy Birthday - You old so and so" ' test.jpg test1.jpg
        """
        nonlocal lastFontcolor, lastFontsize, lastFontname
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"renderLine( {across}, {down}, {repr(text)}, {jpegFilepath}, {fontsize}, {fontcolor}, {leading} )" )
        #fc = f" -fill {fontcolor}" if fontcolor is not None else ''

        # Prepare the commands to render this line of text on the page
        commands = []
        if fontname != lastFontname:
            commands.append( '-font' ); commands.append( fontname )
            lastFontname = fontname
        if fontsize != lastFontsize:
            commands.append( '-pointsize' ); commands.append( str(fontsize) )
            lastFontsize = fontsize
        if fontcolor != lastFontcolor:
            commands.append( '-fill' ); commands.append( fontcolor )
            lastFontcolor = fontcolor
        commands.append( '-draw' )
        commands.append( f'text {across},{down} {text!r}' )
        return commands
    # end of createPhotoBible.renderLine


    #def renderVerseNumbers( givenAcross, down, vnInfo, fontsize, fontname, fontcolor ):
        #"""
        #Failed experiment. A space is narrower than a digit. The Unicode digitSpace doesn't work in ImageMagick.

        #Overprint the verse numbers (in a different colour) onto a line
            #where spaces have been left in the first text pass.
        #"""
        #vnLineBuffer = ''
        #vnCommands = []
        #for posn,vn in vnInfo:
            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, posn, repr(vn) )
            #vnLineBuffer += ' ' * (posn - len(vnLineBuffer) ) + vn # Space is too narrow
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(vnLineBuffer), vnInfo )

            #across = givenAcross + posn * fontsize * 3 / 10
            #vnCommands.extend( renderLine( across, down, vn, fontsize, fontname, fontcolor ) )
        #return vnCommands
    ## end of createPhotoBible.renderVerseNumbers


    def renderPage( BBB:BookCode, C:str, bookName, text, jpegFilepath, fontsize=None ):
        """
        Composes the lines of the page
            and then queues them to be written across the top of a copy of the background image.

        Returns any left-over text.

        I need to see a page showing 26-32 characters per line and 13-14 lines per page
        """
        nonlocal lastFontcolor, lastFontsize, lastFontname
        lastFontcolor = lastFontsize = lastFontname = None # So we're sure to get the initial commands in the stream

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nrenderPage( {BBB}, {C}, {repr(bookName)}, {repr(text)}, {jpegFilepath}, {fontsize} )" )
        if fontsize is None: fontsize = defaultFontSize
        leading = int( defaultLeadingRatio * fontsize )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Leading is {leading} for {fontsize}" )
        across, down = leftPadding, leading - 2

        # Write the heading
        heading = f"{bookName}{'' if C=='-1' else ' '+C}"
        totalCommands = renderLine( across, down, heading, fontsize, defaultHeadingFontname, topLineColor )
        down += leading
        outputLineCount = 1

        # Clean up by removing any leading and trailing new lines
        if text and text[0]=='\n': text = text[1:]
        if text and text[-1]=='\n': text = text[:-1]

        indenter, extraLineIndent = '', 0
        textLineCount = textWordCount = 0
        lastLine = False
        lines = text.split('\n')
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Have lines:", len(lines) )
        for originalLine in lines:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, textLineCount, "line", repr(originalLine) )
            line = originalLine
            fontcolor = 'opaque' # gives black as default

            # extraLineIndent is used for indented text
            indenter, extraLineIndent = '', 0
            if '_I1_' in line: indenter, extraLineIndent = '_I1_', 1; line = line.replace( '_I1_', '', 1 )
            elif '_I2_' in line: indenter, extraLineIndent = '_I2_', 2; line = line.replace( '_I2_', '', 1 )
            elif '_I3_' in line: indenter, extraLineIndent = '_I3_', 3; line = line.replace( '_I3_', '', 1 )
            elif '_I4_' in line: indenter, extraLineIndent = '_I4_', 4; line = line.replace( '_I4_', '', 1 )
            if BibleOrgSysGlobals.debugFlag: # Should only be one
                assert '_I1_' not in line and '_I2_' not in line and '_I3_' not in line and '_I4_' not in line

            #verseNumberList = [] # Contains a list of 2-tuples indicating where verse numbers should go

            if down >= maxDown - leading \
            or outputLineCount == maxLines - 1:
                lastLine = True
            if down >= maxDown: break # We're finished
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, textLineCount, outputLineCount, down, maxDown, lastLine, repr(line) )

            isMainHeading = isSectionHeading = isSectionCrossReference = False
            if line.startswith('HhH'):
                if lastLine:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, "Don't start main heading on last line", repr(line) )
                    break # Don't print headings on the last line
                line = line[3:] # Remove the heading marker
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Got main heading:", BBB, C, repr(line) )
                isMainHeading = True
                fontcolor = defaultMainHeadingFontcolor
            elif line.startswith('SsS'):
                if lastLine:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, "Don't start section heading on last line", repr(line) )
                    break # Don't print headings on the last line
                line = line[3:] # Remove the SsS heading marker
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Got section heading:", BBB, C, repr(line) )
                isSectionHeading = True
                fontcolor = defaultSectionHeadingFontcolor
            elif line.startswith('RrR'):
                line = line[3:] # Remove the RrR heading marker
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Got section cross-reference:", BBB, C, repr(line) )
                isSectionCrossReference = True
                fontcolor = defaultSectionCrossReferenceFontcolor

            textLineCount += 1
            textWordCount = 0
            lineBuffer = ' ' * extraLineIndent # Handle indented paragraphs
            #isVerseNumber = False
            words = [] # Just in case the line is blank
            if line:
                verseNumberLast = False
                words = line.split(' ')
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, textWordCount, "words", words )
                for w,originalWord in enumerate( words ):
                    word = originalWord.replace( ' ', ' ' ) # Put back normal spaces (now that the split has been done)

                    isVerseNumber = False
                    vix = word.find( 'VvV' )
                    if vix != -1: # This must be a verse number (perhaps preceded by some spaces)
                        isVerseNumber = True # this word is the verse number
                        word = word[:vix]+word[vix+3:]
                        for digit,newDigit in verseDigitSubstitutions.items():
                            word = word.replace( digit, newDigit )
                    #assert 'VvV' not in word

                    if down >= maxDown - leading \
                    or outputLineCount == maxLines - 1: lastLine = True
                    if down >= maxDown: break # We're finished
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '     ', textLineCount, outputLineCount, down, maxDown, lastLine, textWordCount, repr(word) )

                    # Allow for some letter-width variations
                    #   a bigger offset value will allow less to be added to the line
                    # NOTE: verse numbers start with VvV
                    #       and we don't want the last line to end with a verse number
                    offset = 1
                    potentialString = lineBuffer + word
                    potentialStringLower =  potentialString.lower()
                    capsCount = combiningCount = 0
                    for letter in potentialString:
                        if unicodedata.combining(letter): combiningCount += 1
                        elif letter.isupper(): capsCount += 1

                    offset += (potentialStringLower.count('m') + potentialStringLower.count('w') \
                                + potentialStringLower.count('ɖ') + potentialStringLower.count('—') + capsCount ) / 3
                    offset -= (potentialStringLower.count(' ') + potentialStringLower.count('i') \
                                + potentialString.count('l') + potentialString.count('t') ) / 4 + combiningCount
                    #if offset != 1:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Adjusted offset to", offset, "from", repr(potentialString) )

                    potentialLength = len(lineBuffer) + len(word) + offset
                    if lastLine and isVerseNumber: # We would have to include the next word also
                        if BibleObject.doExtraChecking: assert w < len(words)-1
                        potentialLength += len(words[w+1]) + 1
                        for letter in words[w+1]:
                            if unicodedata.combining(letter): potentialLength -= 1
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Adjusted pL for", BBB, C, repr(word), repr(words[w+1]) )
                    if potentialLength  >= maxLineCharacters:
                        # Print this line as we've already got it coz it would be too long if we added the word
                        totalCommands.extend( renderLine( across, down, lineBuffer, fontsize, defaultTextFontname, fontcolor ) )
                        #if verseNumberList:
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(lineBuffer) )
                            #totalCommands.extend( renderVerseNumbers( across, down, verseNumberList, fontsize, defaultTextFontname, defaultVerseNumberFontcolor ) )
                            #verseNumberList = []
                        down += leading
                        outputLineCount += 1
                        lineBuffer = ' ' * extraLineIndent # Handle indented paragraphs
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, outputLineCount, maxLines, outputLineCount>=maxLines )
                        if outputLineCount >= maxLines: break
                        if down >= maxDown: break # We're finished

                    # Add the word to the line (with preceding space as necessary)
                    space = '' if verseNumberLast else ' ' # Use a narrow space after verse numbers (didn't work so use nothing)
                    lineBuffer += (space if lineBuffer.lstrip() else '')
                    #if isVerseNumber and colorVerseNumbersFlag:
                        #verseNumberList.append( (len(lineBuffer),word,) )
                        #lineBuffer += ' ' * int( 1.6 * len(word) ) # Just put spaces in for place holders for the present
                    #else: lineBuffer += word
                    lineBuffer += word
                    textWordCount += 1
                    verseNumberLast = isVerseNumber

                # Words in this source text line are all processed
                if lineBuffer.lstrip(): # do the last line
                    totalCommands.extend( renderLine( across, down, lineBuffer, fontsize, defaultTextFontname, fontcolor ) )
                    #if verseNumberList:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(lineBuffer) )
                        #totalCommands.extend( renderVerseNumbers( across, down, verseNumberList, fontsize, defaultTextFontname, defaultVerseNumberFontcolor ) )
                        #verseNumberList = []
                    down += leading
                    outputLineCount += 1
            elif textLineCount!=1: # it's a blank line (but not the first line on the page)
                down += defaultFontSize / 3 # Leave a blank 1/3 line
                outputLineCount += 0.4
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, outputLineCount, maxLines, outputLineCount>=maxLines )
            if outputLineCount >= maxLines: break

        # Now render all those commands at once
        queueRendering( totalCommands, jpegFilepath ) # Do all the rendering at once

        # Find the left-over text
        leftoverText = ''
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "textWordCount was", textWordCount, len(words) )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "textLineCount was", textLineCount, len(lines) )
        leftoverText += ' '.join( words[textWordCount:] )
        if textLineCount < len(lines):
            leftoverText += '\n' + '\n'.join( lines[textLineCount:] )


        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "leftoverText was", repr(leftoverText) )
        return indenter+leftoverText if leftoverText else ''
    # end of createPhotoBible.renderPage


    def renderChapterText( BBB:BookCode, BBBnum, bookName, bookAbbrev, C:str, intC, maxChapters, numVerses, text, bookFolderName, fontsize=None ) -> int:
        """
        Creates as many JPEG image files as needed to display the chapter
            and puts them in an appropriate (created) folder.
        """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nrenderChapterText( {BBB}, {C}, {repr(text)}, {jpegFoldername}, {fontsize}, {fontcolor}, {leading} )" )

        #intC = int( C )
        if namingFormat == 'Short':
            if maxChapters < 10: chapterFoldernameTemplate = '{:01}-{}/'
            elif maxChapters < 100: chapterFoldernameTemplate = '{:02}-{}/'
            else: chapterFoldernameTemplate = '{:03}-{}/'
            chapterFolderName = chapterFoldernameTemplate.format( intC, bookAbbrev )
            filenameTemplate = '{:02}.jpg' if numVerses < 80 else '{:03}.jpg' # Might go over 99 pages for the chapter
        elif namingFormat == 'Long':
            if BBBnum < 100:
                if maxChapters < 10:
                    chapterFoldernameTemplate, filenameTemplate = '{:02}-{:01}-{}/', '{:02}-{:01}-{:02}-{}.jpg'
                elif maxChapters < 100:
                    chapterFoldernameTemplate, filenameTemplate = '{:02}-{:02}-{}/', '{:02}-{:02}-{:02}-{}.jpg'
                else:
                    chapterFoldernameTemplate, filenameTemplate = '{:02}-{:03}-{}/', '{:02}-{:03}-{:02}-{}.jpg'
            else: # not normally expected
                if maxChapters < 10:
                    chapterFoldernameTemplate, filenameTemplate = '{:03}-{:01}-{}/', '{:03}-{:01}-{:02}-{}.jpg'
                elif maxChapters < 100:
                    chapterFoldernameTemplate, filenameTemplate = '{:03}-{:02}-{}/', '{:03}-{:02}-{:02}-{}.jpg'
                else:
                    chapterFoldernameTemplate, filenameTemplate = '{:03}-{:03}-{}/', '{:03}-{:03}-{:02}-{}.jpg'
            chapterFolderName = chapterFoldernameTemplate.format( bos_books_codes_py.get_reference_number( BBB ), intC, BBB )
            if numVerses > 80: filenameTemplate = filenameTemplate.replace( '{:02}-{}', '{:03}-{}' )
        else: assert False, "We want to stop here"

        chapterFolderpath = os.path.join( bookFolderName, chapterFolderName )
        if not os.access( chapterFolderpath, os.F_OK ): os.makedirs( chapterFolderpath ) # Make the empty folder if there wasn't already one there

        pagesWritten = 0
        leftoverText = text
        while leftoverText:
            if namingFormat == 'Short':
                jpegOutputFilepath = os.path.join( chapterFolderpath, filenameTemplate.format( pagesWritten ) )
            elif namingFormat == 'Long':
                jpegOutputFilepath = os.path.join( chapterFolderpath, filenameTemplate.format( BBBnum, intC, pagesWritten, BBB ) )
            leftoverText = renderPage( BBB, C, bookName, leftoverText, jpegOutputFilepath )
            pagesWritten += 1
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE and BBB not in ('FRT','GLS',) and pagesWritten>99 and numVerses<65: assert False, "We want to stop here" # Template is probably bad

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "pagesWritten were", pagesWritten )
        return pagesWritten
    # end of createPhotoBible.renderChapterText


    # This is the main code of toPhotoBible
    # Write the JPG files in the appropriate folders
    with ThreadPoolExecutor( max_workers=max( 1, min( MAX_RENDERING_THREADS, BibleOrgSysGlobals.maxProcesses ) ) ) as renderingExecutor: # Waits for all the pages at the end
        for BBB,bookObject in BibleObject.books.items(): # BBB is our three-character book code
            if BibleOrgSysGlobals.verbosityLevel > 2: # More than usual coz this is slower than most exports
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"toPhotoBible: processing {BibleObject.abbreviation} {BBB}…" )

            internalBibleBookData = withPublishedVerseNumbers( bookObject._processedLines )

            # Find a suitable bookname
            #bookName = BibleObject.getAssumedBookName( BBB )
            for bookName in (BibleObject.getAssumedBookName(BBB), BibleObject.getLongTOCName(BBB), BibleObject.getShortTOCName(BBB), BibleObject.getBooknameAbbreviation(BBB), ):
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Tried bookName:", repr(bookName) )
                if bookName is not None and len(bookName)<=maxBooknameLetters: break
            bookAbbrev = BibleObject.getBooknameAbbreviation( BBB )
            bookAbbrev = BBB if not bookAbbrev else BibleOrgSysGlobals.makeSafeFilename( bookAbbrev.replace( ' ', '' ) )

            BBBnum = bos_books_codes_py.get_reference_number( BBB )
            maxChapters = bos_books_codes_py.get_max_chapters( BBB )

            # Find a suitable folder name and make the necessary folder(s)
            if bos_books_codes_py.is_old_testament_nr( BBB ):
                subfolderName = 'OT/'
            elif bos_books_codes_py.is_new_testament_nr( BBB ):
                subfolderName = 'NT/'
            else:
                subfolderName = 'Other/'
            if BBBnum < 100: bookFolderName = f'{BBBnum:02}-{bookAbbrev}/'
            else: bookFolderName = f'{BBBnum:03}-{bookAbbrev}/' # Should rarely happen
            bookFolderpath = os.path.join( outputFolderpath, subfolderName, bookFolderName )
            if not os.access( bookFolderpath, os.F_OK ): os.makedirs( bookFolderpath ) # Make the empty folder if there wasn't already one there

            # First of all, get the text (by chapter) into textBuffer
            C, V = '-1', '-1' # So first/id line starts at -1:0
            intC, numVerses = -1, 0
            lastMarker = gotVP = None
            textBuffer = ''
            for entry in internalBibleBookData:
                marker, cleanText = entry.getMarker(), entry.getCleanText() # Clean text completely ignores formatting and footnotes, cross-references, etc.
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, marker, repr(cleanText) )
                if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker=='v=':
                    continue # Just ignore added markers — not needed here
                if marker in USFM_PRECHAPTER_MARKERS:
                    if BibleObject.doExtraChecking:
                        assert C=='-1' or marker=='rem' or marker.startswith('mte')
                    V = advancePrechapterV( V )

                if marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('ie',): # Just ignore these lines
                    ignoredMarkers.add( marker )
                elif marker in ('mt1','mt2','mt3','mt4','mte1','mte2',
                                'imt1','imt2','imt3','imt4', 'imte1','imte2', 'periph',): # Simple headings
                    #if textBuffer: textBuffer += '\n'
                    textBuffer += '\n\nHhH' + cleanText + '\n'
                elif marker in ('s1','s2','s3','s4', 'is1','is2', 'ms1','ms2','ms3', 'sr',): # Simple headings
                    #if textBuffer: textBuffer += '\n'
                    textBuffer += '\n\nSsS' + cleanText + '\n'
                elif marker in USFM_ALL_INTRODUCTION_MARKERS: # Drop the introduction
                    ignoredMarkers.add( marker )

                elif marker in ('c','cp',): # cp should follow (and thus override) c
                    if textBuffer: renderChapterText( BBB, BBBnum, bookName, bookAbbrev, C, intC, maxChapters, numVerses, textBuffer, bookFolderpath ); textBuffer = ''
                    C, V = cleanText, '0'
                    if marker == 'c':
                        try: intC = int( C ) # But cp text might not be an integer
                        except ValueError: logger.critical( f"toPhotoBible: will overwrite chapter {intC} of {BBB} (couldn't process {C!r})" )
                    numVerses = 0
                elif marker == 'cl': # specific chapter label
                    textBuffer += '\n' + cleanText
                elif marker in ('c#',): # These are the markers that we can safely ignore for this export
                    ignoredMarkers.add( marker )
                elif marker == 'vp#': # This precedes a v field and has the verse number to be printed
                    gotVP = cleanText # Just remember it for now
                elif marker == 'v':
                    V = cleanText
                    if gotVP: # this is a replacement verse number for publishing
                        cleanText = gotVP
                        gotVP = None
                    textBuffer += (' ' if textBuffer and textBuffer[-1]!='\n' else '') + 'VvV' + cleanText + ' '
                    numVerses += 1

                elif marker in ('d','qa','sp','cd', 'lit',):
                    #assert cleanText or extras
                    textBuffer += '\n' + cleanText
                elif marker in ('r','sr','mr',):
                    #numSpaces = ( maxLineCharacters - len(cleanText) ) // 2
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, len(cleanText), "numSpaces:", numSpaces, repr(cleanText) )
                    #textBuffer += '\n' + ' '*numSpaces + cleanText # Roughly centred
                    if lastMarker not in ('s1','s2','s3','s4',): textBuffer += '\n' # Section headings already have one at the end
                    textBuffer += 'RrR' + ' '*((maxLineCharacters+1-len(cleanText))//2) + cleanText + '\n' # Roughly centred
                elif marker in ('p', 'pi1','pi2','pi3', 'po','pr','pm','pmo','pmc','pmr','cls',
                                'q1','q2','q3','q4', 'qr','qc','qd','qm1','qm2','qm3','qm4', 'm','mi1','mi2','mi3','im','imi', 'ph1','ph2','ph3','pc',
                                'li1','li2','li3','li4', 'ip','ipi', 'ili1','ili2', 'iex',):
                    # Just put it on a new line
                    textBuffer += '\n'
                    if marker not in ('m','pmo','pmc','mi1','mi2','mi3','im','imi','ph1','ph2','ph3',): textBuffer += '  ' # Non-break spaces won't be lost later
                    if marker in ('li1','li2','li3','li4', 'ili1','ili2'): textBuffer += '• '
                    if marker in ('ipi','pi1','pm','pmo','pmc','pmr','q1','qm1','ph1','mi1','imi','li1','ili1',): textBuffer += '_I1_'
                    elif marker in ('pi2','q2','qm2','ph2','mi2','li2','ili2',): textBuffer += '_I2_'
                    elif marker in ('pi3','q3','qm3','ph3','mi3','li3'): textBuffer += '_I3_'
                    elif marker in ('q4','qm4','li4'): textBuffer += '_I4_'
                    #if marker == 'q2': textBuffer += ' '
                    #elif marker == 'q3': textBuffer += '  '
                    if marker in ('ip','ipi','ili1','ili2'): textBuffer += cleanText
                    elif BibleOrgSysGlobals.debugFlag: assert not cleanText
                elif marker == 'tr':
                    #assert cleanText or extras
                    textBuffer += '\n' + cleanText
                elif marker in ('v~','XXXp~',):
                    #assert cleanText or extras
                    textBuffer += cleanText
                elif marker in ('b','nb','ib',):
                    if BibleObject.doExtraChecking: assert not cleanText
                    textBuffer += '\n'
                    textBuffer += '\n'
                else:
                    if cleanText:
                        logger.error( f"toPhotoBible: {BibleObject.abbreviation} lost text in {marker} field in {BBB} {C}:{V} {cleanText!r}" )
                        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                    unhandledMarkers.add( marker )
                #if extras and marker not in ('v~','XXXp~',):
                    #logger.critical( f"toPhotoBible: extras not handled for {marker} at {BBB} {C}:{V}" )
                    #if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                lastMarker = marker
            if textBuffer: renderChapterText( BBB, BBBnum, bookName, bookAbbrev, C, intC, maxChapters, numVerses, textBuffer, bookFolderpath ) # Write the last bit

                    #if verseByVerse:
                        #myFile.write( "{} ({}): {!r} {!r} {}\n" \
                            #.format( entry.getMarker(), entry.getOriginalMarker(), entry.getAdjustedText(), entry.getCleanText(), entry.getExtras() ) )
    for future in renderingFutures.values(): future.result() # Raises any exception that happened in the thread

    if ignoredMarkers:
        logger.info( f"toPhotoBible: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored toPhotoBible markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logger.warning( f"toPhotoBible: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toPhotoBible markers were {unhandledMarkers}" )

    # Now create some zipped collections (for easier downloads)
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping PhotoBible files…" )
    for subset in ('OT','NT','Other','All'):
        loadFolder = outputFolderpath if subset=='All' else os.path.join( outputFolderpath, subset+'/' )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(subset), "Load folder =", repr(loadFolder) )
        if os.path.exists( loadFolder ):
            zf = zipfile.ZipFile( os.path.join( outputFolderpath, subset+'PhotoBible.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
            for root, dirs, files in os.walk( loadFolder ):
                for filename in files:
                    if not filename.endswith( '.zip' ):
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(loadFolder), repr(root), repr(dirs), repr(files) )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(os.path.relpath(os.path.join(root, filename))), repr(os.path.join(loadFolder, '..')) )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, os.path.join(root,filename), os.path.relpath(os.path.join(root, filename), os.path.join(loadFolder, '..')) ) # Save in the archive without the path
                        #  Save in the archive without the path —
                        #   parameters are filename to compress, archive name (relative path) to save as
                        zf.write( os.path.join(root,filename), os.path.relpath(os.path.join(root, filename), os.path.join(loadFolder, '..')) ) # Save in the archive without the path
                        #zf.write( filepath, filename ) # Save in the archive without the path
            zf.close()
    #if BibleObject.abbreviation in ('MBTV','WEB','OEB',): # Do a special zip file of just Matthew as a test download
    if 'MAT' in BibleObject: # Do a zip file of just Matthew as a smaller download for testers
        zf = zipfile.ZipFile( os.path.join( outputFolderpath, 'MatthewPhotoBible.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
        loadFolder = os.path.join( outputFolderpath, 'NT/' )
        for root, dirs, files in os.walk( loadFolder ):
            for filename in files:
                if '40-Mat' in root and not filename.endswith( '.zip' ): #  Save in the archive without the path —
                    #   parameters are filename to compress, archive name (relative path) to save as
                    zf.write( os.path.join(root,filename), os.path.relpath(os.path.join(root, filename), os.path.join(loadFolder, '..')) ) # Save in the archive without the path
        zf.close()

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  BibleWriter.toPhotoBible finished successfully at {datetime.now().strftime('%H:%M')}" )
    return True
# end of PhotoBible.createPhotoBible
