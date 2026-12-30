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

ImageMagick can draw text in two ways, and we choose one for each chapter:
    1/ -draw is for scripts like Latin, Greek, and Cyrillic, where each letter just goes after the one before it.
        Any letters that aren't in the font are silently left out, so we have to check for that.
    2/ pango: is for scripts that are written from right to left (e.g., Hebrew) or that need the letters to be shaped (e.g., Hindi),
        and for any characters that aren't in our usual font (because Pango finds another font that has them).

The code was moved here from BibleWriter.py in December 2026.

CHANGELOG:
    2026-12-31 Only split words that are too long for a line of their own
    2026-12-30 Use Pango for complex scripts and missing characters, choose the default fonts from the script, and don't show invisible characters as codes
"""
from collections import Counter
from datetime import datetime
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
import logging
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint
from BibleOrgSys.Formats.TeXBible import TEX_SCRIPT_FONTS
from BibleOrgSys.Internals.InlineMarkup import advancePrechapterV
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Reference.BookCode import BookCode
import bos_books_codes_py
from bible_organisational_system import withPublishedVerseNumbers
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_ALL_INTRODUCTION_MARKERS, USFM_PRECHAPTER_MARKERS


LAST_MODIFIED_DATE = '2026-12-31' # by Claude for RJH
SHORT_PROGRAM_NAME = "PhotoBible"
PROGRAM_NAME = "PhotoBible exporter"
PROGRAM_VERSION = '0.05'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


logger = logging.getLogger( SHORT_PROGRAM_NAME )


MAX_RENDERING_THREADS = 8 # Each one runs ImageMagick on one page (and other exports are often running at the same time)
CONVERT_PROGRAM = 'imconvert.exe' if sys.platform.startswith( 'win' ) else '/usr/bin/convert'

DEFAULT_TEXT_FONTNAME, DEFAULT_HEADING_FONTNAME = 'Charis-SIL', 'Andika' # These are ImageMagick font names (not font family names)
DEFAULT_GREEK_FONTNAME = 'Gentium-Plus' # because the ones above don't have the accented letters

# Font families for each script in order of preference (sans-serif ones are clearer on a small screen)
SCRIPT_FONT_FAMILIES = { 'Hebrew': ('Ezra SIL','Noto Serif Hebrew','Noto Sans Hebrew','FreeSerif') } \
                        | { scriptName:tuple( sorted( fontFamilies, key=lambda fontFamily: 'Sans' not in fontFamily ) )
                                for scriptName,(_characters,_options,fontFamilies) in TEX_SCRIPT_FONTS.items() }
SCRIPT_RES = { 'Hebrew': re.compile( '[\u0590-\u05ff\ufb1d-\ufb4f]' ), 'Greek': re.compile( '[\u0370-\u03ff\u1f00-\u1fff]' ) } \
                        | { scriptName:re.compile( f'[{characters}]' ) for scriptName,(characters,_options,_fontFamilies) in TEX_SCRIPT_FONTS.items() }
RIGHT_TO_LEFT_SCRIPTS = ('Hebrew','Arabic','Syriac')
UNSPACED_SCRIPTS_RE = re.compile( '|'.join( SCRIPT_RES[scriptName].pattern for scriptName in ('Thai','Lao','Khmer','Myanmar','Tibetan','CJK') ) ) # They don't have spaces between words
SIMPLE_SCRIPTS = ('Greek','Georgian','Armenian','Ethiopic','Hangul','CJK','Symbol') # Only need Pango if our font doesn't have the characters

LINE_JOINER = '\x1f' # At the start of a 'word' that continues the one before it, i.e., has no space before it
NEVER_START_LINE = 'ะาำๅๆฯະາຳໆຯ、。，．：；！？）」』》〉】〕…' # Thai and Lao vowels that go after their letter, and Chinese and Japanese punctuation
NEVER_END_LINE = 'เแโใไເແໂໃໄ（「『《〈【〔' # Thai and Lao vowels that go before their letter, and opening punctuation
INVISIBLE_CHARACTERS_RE = re.compile( '[\x00-\x09\x0b-\x1f\x7f-\x9f\u00ad\u200e\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff]' ) # including soft hyphens, word joiners, and direction marks
SHAPING_CHARACTERS_RE = re.compile( '[\u034f\u061c\u200c\u200d\ufe00-\ufe0f]' ) # Invisible, but they change how the letters around them are shown


def runProgram( parameters:list[str] ) -> str:
    """ Returns the output (or an empty string if it fails). """
    try: return subprocess.run( parameters, capture_output=True, timeout=60 ).stdout.decode( encoding='utf-8', errors='replace' )
    except (OSError, subprocess.TimeoutExpired) as err:
        logger.warning( f"toPhotoBible: Couldn't run {parameters[0]}: {err}" )
        return ''
# end of PhotoBible.runProgram


def getImageMagickFonts() -> dict[str,tuple[str,str]]:
    """
    Returns the family name and the filepath for each ImageMagick font name, e.g., 'Ezra-SIL' gives ('Ezra SIL','/usr/share/…/SILEOT.ttf')
    """
    return { name:(family.split( ',' )[0].strip(),filepath.strip())
                for name,family,filepath in re.findall( r'^\s*Font: (\S+)\n\s*family: (.*)\n(?:(?!\s*Font: ).*\n)*?\s*glyphs: (.*)$', runProgram( [CONVERT_PROGRAM,'-list','font'] ), re.MULTILINE ) }
# end of PhotoBible.getImageMagickFonts


def getMissingCharacters( characters:set[str], fontFilepath:str ) -> set[str]:
    """
    Returns the ones that aren't in the font (or none of them if we can't find out).
    """
    ranges = [tuple( int( value, 16 ) for value in bit.split( '-' ) ) for bit in runProgram( ['fc-query','--index=0','--format=%{charset}',fontFilepath] ).split()] if fontFilepath else []
    if not ranges: return set()
    return { char for char in characters if not char.isspace() and not any( bit[0] <= ord(char) <= bit[-1] for bit in ranges ) }
# end of PhotoBible.getMissingCharacters


def escapeForDraw( text:str ) -> str:
    """ Put the text in quotes for the ImageMagick -draw option. """
    return '"' + text.replace( '\\', '\\\\' ).replace( '"', '\\"' ) + '"'
# end of PhotoBible.escapeForDraw


def escapeForPango( text:str ) -> str:
    """ Escape the text for Pango markup inside an ImageMagick option (which also changes &amp; to & etc., and has % and \\ codes). """
    return text.replace( '&', '&amp;amp;' ).replace( '<', '&amp;lt;' ).replace( '>', '&amp;gt;' ).replace( '\\', '\\\\' ).replace( '%', '%%' )
# end of PhotoBible.escapeForPango


def splitIntoClusters( text:str ) -> list[str]:
    """
    Split the text into the smallest pieces that can be on separate lines,
        i.e., letters with any marks that go with them (including other letters that they're joined to by a virama in most Indian scripts).
    """
    clusters:list[str] = []
    for char in text:
        if clusters and ( unicodedata.category( char )[0] == 'M' or SHAPING_CHARACTERS_RE.match( char ) or char in NEVER_START_LINE or clusters[-1][-1] in NEVER_END_LINE
                    or ( clusters[-1][-1] in '\u200c\u200d' or unicodedata.combining( clusters[-1][-1] ) == 9 and clusters[-1][-1] != '\u0bcd' ) and char.isalpha() ): # Tamil has very few conjuncts
            clusters[-1] += char
        else: clusters.append( char )
    return clusters
# end of PhotoBible.splitIntoClusters


def createPhotoBible( BibleObject, outputFolderpath:Path, defaultControlFolderpath:Path ) -> bool:
    """
    Write the internal Bible format out into small JPEG (photo) files
        that can be downloaded into a cheap (non-Java) camera phone.
    The folders have to be numbered to also sort in a sensible order and be easily navigable.

    The current format is 320x240 pixels.
        I need to see a page showing 26-32 characters per line and 13-14 lines per page

    The fonts are chosen from the script of the text (but can be set with PBTextFont and PBHeadingFont).

    Called by BibleWriter.toPhotoBible (which does the set-up).
    """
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
    allCharacters:Counter[str] = Counter()
    for BBB,bookObject in BibleObject.books.items():
        allCharacters.update( BibleObject.getAssumedBookName( BBB ) or '' )
        for entry in bookObject._processedLines: allCharacters.update( entry.getCleanText() or '' )
    allCharacters = Counter( { char:count for char,count in allCharacters.items() if not INVISIBLE_CHARACTERS_RE.match( char ) and not SHAPING_CHARACTERS_RE.match( char ) and char != '\u200b' } )
    scriptCounts = Counter( { scriptName:sum( count for char,count in allCharacters.items() if char.isalpha() and scriptRE.match( char ) ) for scriptName,scriptRE in SCRIPT_RES.items() } )
    mainScript, mainScriptCount = scriptCounts.most_common( 1 )[0]
    if mainScriptCount <= sum( count for char,count in allCharacters.items() if char.isalpha() ) / 2: mainScript = 'Latin' # or Cyrillic, etc.
    isRightToLeft = mainScript in RIGHT_TO_LEFT_SCRIPTS

    availableFonts = getImageMagickFonts()
    defaultTextFontname, defaultHeadingFontname = BibleObject.getSetting( 'PBTextFont' ), BibleObject.getSetting( 'PBHeadingFont' )
    for fontname in (defaultTextFontname,defaultHeadingFontname):
        if fontname and availableFonts and fontname not in availableFonts: logger.warning( f"toPhotoBible: ImageMagick doesn't have the {fontname!r} font" )
    useGreekFont = mainScript == 'Greek' and DEFAULT_GREEK_FONTNAME in availableFonts
    pangoFamilies, pangoHeadingFamilies = [], [] # Pango uses the first one that has the character
    for fontname,families in ((defaultTextFontname,pangoFamilies), (defaultHeadingFontname,pangoHeadingFamilies)):
        if fontname: families.append( availableFonts[fontname][0] if fontname in availableFonts else fontname.replace( '-', ' ' ) )
    if not defaultTextFontname: defaultTextFontname = DEFAULT_GREEK_FONTNAME if useGreekFont else DEFAULT_TEXT_FONTNAME
    if not defaultHeadingFontname: defaultHeadingFontname = DEFAULT_GREEK_FONTNAME if useGreekFont else DEFAULT_HEADING_FONTNAME

    # See if there's any characters that can't just be drawn one after the other with those fonts
    pangoCharacters = { char for char in allCharacters if any( scriptRE.match( char ) for scriptName,scriptRE in SCRIPT_RES.items() if scriptName not in SIMPLE_SCRIPTS ) }
    for fontname in (defaultTextFontname,defaultHeadingFontname):
        pangoCharacters |= getMissingCharacters( set( allCharacters ) - pangoCharacters, availableFonts[fontname][1] if fontname in availableFonts else '' )
    if pangoCharacters:
        if 'pango' not in runProgram( [CONVERT_PROGRAM,'-version'] ):
            logger.error( f"toPhotoBible: {len(pangoCharacters):,} different characters will be missing or wrong because ImageMagick doesn't have Pango: {''.join( sorted( pangoCharacters )[:50] )}" )
            pangoCharacters = set()
        elif shutil.which( 'fc-list' ) and (lostCharacters := [char for char in sorted( pangoCharacters )[:500] if not runProgram( ['fc-list',f':charset={ord(char):x}','family'] )]):
            logger.error( f"toPhotoBible: No installed font has {len(lostCharacters):,} of the characters: {' '.join( f'{char} (U+{ord(char):04X})' for char in lostCharacters[:50] )}" )
    installedFamilies = { family for family,_filepath in availableFonts.values() }
    scriptFamilies = [family for scriptName,count in scriptCounts.most_common() if count for family in SCRIPT_FONT_FAMILIES.get( scriptName, () ) if family in installedFamilies]
    usualFamilies = [availableFonts[fontname][0] for fontname in (defaultTextFontname,defaultHeadingFontname) if fontname in availableFonts]
    pangoFamilies.extend( scriptFamilies + usualFamilies if mainScript not in ('Latin','Greek') else usualFamilies[:1] + scriptFamilies )
    pangoHeadingFamilies.extend( pangoFamilies if mainScript not in ('Latin','Greek') else usualFamilies[1:] + scriptFamilies )

    topLineColor = 'opaque'
    defaultMainHeadingFontcolor, defaultSectionHeadingFontcolor, defaultSectionCrossReferenceFontcolor = 'indigo', 'red1', 'royalBlue'
    #defaultVerseNumberFontcolor = 'DarkOrange1'
    namingFormat = 'Short' # 'Short' or 'Long' — affects folder and filenames
    colorVerseNumbersFlag = False
    #digitSpace = chr(8199) # '\u2007'
    verseDigitSubstitutions = { '0':'⁰', '1':'¹', '2':'²', '3':'³', '4':'⁴', '5':'⁵', '6':'⁶', '7':'⁷', '8':'⁸', '9':'⁹', }
    verseDigitSubstitutions |= dict( zip( 'abcdefgh', 'ᵃᵇᶜᵈᵉᶠᵍʰ' ) ) # For partial and published verse numbers, e.g., 4b


    # Pango lines are measured (because some letters and marks are much wider than others)
    PANGO_COLORS = { 'opaque':'#000000', 'indigo':'#4B0082', 'red1':'#FF0000', 'royalBlue':'#4169E1' } # Same as the ImageMagick names
    maxPangoWidth = pixelWidth - 2*leftPadding
    PANGO_DENSITY = 96 # At this density ImageMagick doesn't rescale the width that we give it
    def getPangoSize( pixels:float ) -> int: return round( pixels * 72 / PANGO_DENSITY * 1024 ) # Font sizes are in 1024ths of a point (but line heights are in 1024ths of a pixel)
    def getPangoFont( families:list[str] ) -> str: return escapeForPango( ','.join( dict.fromkeys( families ) ) ).replace( '"', '' )

    def measureClusters( clusters:list[str] ) -> dict[str,float]:
        """
        Get the average width of each one from ten of them together (but Arabic letters are often wider when they're not joined to others).
        """
        parameters = [CONVERT_PROGRAM, '-density',str(PANGO_DENSITY)]
        for cluster in clusters:
            for text in (cluster*10,cluster): parameters.append( f'pango:<span font_family="{getPangoFont(pangoFamilies)}" size="{getPangoSize(defaultFontSize)}">\u200e{escapeForPango(text)}</span>' )
        widths = runProgram( parameters + ['-format','%w\n','info:'] ).split()
        if len(widths) != 2 * len(clusters): return {}
        return { cluster:max( int(widths[2*n])/10, int(widths[2*n+1]) if SCRIPT_RES['Arabic'].match( cluster ) or SCRIPT_RES['Syriac'].match( cluster ) else 0 ) for n,cluster in enumerate( clusters ) }
    # end of createPhotoBible.measureClusters

    clusterWidths:dict[str,float] = {}
    def getPangoWidth( text:str ) -> float:
        """ Returns the approximate width of the text in pixels. """
        return sum( clusterWidths.get( cluster, defaultFontSize*0.6 ) for cluster in splitIntoClusters( text ) )
    # end of createPhotoBible.getPangoWidth

    if pangoCharacters:
        allWords = { word for bookObject in BibleObject.books.values() for entry in bookObject._processedLines for word in (entry.getCleanText() or '').split() }
        allClusters = sorted( { cluster for word in allWords for cluster in splitIntoClusters( INVISIBLE_CHARACTERS_RE.sub( '', word ) ) } | set( '• 0123456789' ) | set( '⁰¹²³⁴⁵⁶⁷⁸⁹ᵃᵇᶜᵈᵉᶠᵍʰ' ) )
        with ThreadPoolExecutor( max_workers=max( 1, min( MAX_RENDERING_THREADS, BibleOrgSysGlobals.maxProcesses ) ) ) as measuringExecutor:
            for someWidths in measuringExecutor.map( measureClusters, [allClusters[n:n+50] for n in range( 0, len(allClusters), 50 )] ): clusterWidths |= someWidths
        clusterWidths.setdefault( ' ', defaultFontSize/4 )


    def renderCommands( commandList, jpegFilepath ):
        """
        Given a list of commands, apply them to a new copy of the blank JPEG file.

        This is run in a separate thread, so mustn't use any of the variables that change from page to page.

        Returns an errorcode.
        """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"renderCommands: {commandList} on {jpegFilepath}" )

        shutil.copy( blankFilepath, jpegFilepath ) # Copy it under its own name

        # Run the script on our data
        parameters = [CONVERT_PROGRAM] if sys.platform.startswith( 'win' ) else ['/usr/bin/timeout', '10s', CONVERT_PROGRAM]
        if commandList[-1] == '-composite': parameters.append( jpegFilepath ); parameters.extend( commandList ) # Put our image on top of the input file
        else: parameters.extend( commandList ); parameters.append( jpegFilepath ) # input file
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
        commands.append( f'text {across},{down} {escapeForDraw( text )}' )
        return commands
    # end of createPhotoBible.renderLine


    def renderPangoLines( pangoLines:list[tuple[str,str,list[str],float]] ) -> list:
        """
        Returns a list of commands to render all the lines of the page (with their colours, font families, and heights in pixels).

        Pango aligns the lines to the left or the right, depending on the direction mark at the start of each one.
        """
        directionMark = '\u200f' if isRightToLeft else '\u200e'
        markup = ''.join( f'<span font_family="{getPangoFont(families)}" size="{getPangoSize( defaultFontSize if lineText else 1 )}" line_height="{round( height*1024 )}" foreground="{PANGO_COLORS[color]}">'
                            f'{directionMark}{escapeForPango( lineText )}\n</span>' for lineText,color,families,height in pangoLines )
        return ['(', '-background','none', '-density',str(PANGO_DENSITY), '-size',f'{maxPangoWidth}x', f'pango:<span>{markup}</span>', ')', '-geometry',f'+{leftPadding}+0', '-composite']
    # end of createPhotoBible.renderPangoLines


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


    chapterUsesPango = False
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
        pangoLines:list[tuple[str,str,list[str],float]] = []
        totalCommands = []
        if chapterUsesPango:
            pangoLines.append( ('',topLineColor,pangoFamilies,3) ) # Leaves space for any marks above the heading, e.g., Hindi vowel signs
            pangoLines.append( (heading,topLineColor,pangoHeadingFamilies,leading) )
        else: totalCommands = renderLine( across, down, heading, fontsize, defaultHeadingFontname, topLineColor )
        def addLine( lineText:str ) -> None:
            if chapterUsesPango: pangoLines.append( (lineText,fontcolor,pangoFamilies,leading) )
            else: totalCommands.extend( renderLine( across, down, lineText, fontsize, defaultTextFontname, fontcolor ) )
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
                verseNumberLast, verseNumberWidth = False, 0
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
                    joinsLastWord = word.startswith( LINE_JOINER )
                    if joinsLastWord: word = word[1:]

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
                    isTooLong = potentialLength >= maxLineCharacters
                    if chapterUsesPango:
                        lineWidth = getPangoWidth( lineBuffer ) + (0 if verseNumberLast or joinsLastWord or not lineBuffer.lstrip() else clusterWidths[' '])
                        wordWidth = getPangoWidth( word )
                        widthLeft = maxPangoWidth - lineWidth
                        if wordWidth > widthLeft and ( wordWidth > maxPangoWidth - verseNumberWidth or wordWidth > maxPangoWidth/3 and UNSPACED_SCRIPTS_RE.search( word ) ):
                            # Split up a very long word
                            spaceLeft = widthLeft if widthLeft > maxPangoWidth/3 else maxPangoWidth # on the next line
                            clusters, n, wordWidth = splitIntoClusters( word ), 0, 0
                            while n < len(clusters)-1 and (n == 0 or wordWidth + getPangoWidth( clusters[n] ) <= spaceLeft):
                                wordWidth += getPangoWidth( clusters[n] ); n += 1
                            word, restOfWord = ''.join( clusters[:n] ), ''.join( clusters[n:] )
                            if restOfWord: words[w:w+1] = [f"{LINE_JOINER if joinsLastWord else ''}{word}", f'{LINE_JOINER}{restOfWord}'] # We'll come to the rest next
                        isTooLong = lineBuffer.strip() and lineWidth + wordWidth > maxPangoWidth
                        if isVerseNumber and w < len(words)-1: # Keep the verse number with (at least some of) the next word
                            nextWidth = getPangoWidth( words[w+1].removeprefix( LINE_JOINER ) )
                            if wordWidth + nextWidth > maxPangoWidth or UNSPACED_SCRIPTS_RE.search( words[w+1] ): nextWidth = min( nextWidth, maxPangoWidth/3 ) # It can be split
                            isTooLong = isTooLong or lineWidth + wordWidth + nextWidth > maxPangoWidth
                        verseNumberWidth = wordWidth if isVerseNumber else 0 # Any verse number has to stay on the same line as the word after it
                    if isTooLong:
                        # Print this line as we've already got it coz it would be too long if we added the word
                        addLine( lineBuffer )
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
                    space = '' if verseNumberLast or joinsLastWord else ' ' # Use a narrow space after verse numbers (didn't work so use nothing)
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
                    addLine( lineBuffer )
                    #if verseNumberList:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(lineBuffer) )
                        #totalCommands.extend( renderVerseNumbers( across, down, verseNumberList, fontsize, defaultTextFontname, defaultVerseNumberFontcolor ) )
                        #verseNumberList = []
                    down += leading
                    outputLineCount += 1
            elif textLineCount!=1: # it's a blank line (but not the first line on the page)
                down += defaultFontSize / 3 # Leave a blank 1/3 line
                if chapterUsesPango: pangoLines.append( ('',topLineColor,pangoFamilies,defaultFontSize/3) )
                outputLineCount += 0.4
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, outputLineCount, maxLines, outputLineCount>=maxLines )
            if outputLineCount >= maxLines: break

        # Now render all those commands at once
        queueRendering( renderPangoLines( pangoLines ) if chapterUsesPango else totalCommands, jpegFilepath ) # Do all the rendering at once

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

        nonlocal chapterUsesPango
        chapterUsesPango = any( char in pangoCharacters for char in set( text ) | set( bookName or '' ) )

        # Don't try to show invisible characters
        text = INVISIBLE_CHARACTERS_RE.sub( '', text ).replace( '\u202f', '\u00a0' ) # Non-break spaces get changed to ordinary ones later
        if chapterUsesPango: text = text.replace( '\u200b', f' {LINE_JOINER}' ) # Zero-width spaces show where words can be split
        else: text = SHAPING_CHARACTERS_RE.sub( '', text ).replace( '\u200b', '' )
        bookName = INVISIBLE_CHARACTERS_RE.sub( '', bookName or '' ).replace( '\u202f', ' ' ).replace( '\u00a0', ' ' ).replace( '\u200b', '' )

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
