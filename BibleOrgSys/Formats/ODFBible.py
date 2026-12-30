#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# ODFBible.py
#
# Module exporting a Bible as ODF (.odt) files
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for exporting a Bible as Open Document Format (.odt) files,
    by controlling LibreOffice or OpenOffice through its UNO interface.

    createODFFiles( BibleObject, outputFolderpath:Path, defaultControlFolderpath:Path )

The code was moved here from BibleWriter.py in December 2026.
"""
from datetime import datetime
from pathlib import Path
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import traceback
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import vPrint, dPrint
from BibleOrgSys.Internals.ExportFigures import Figure, FigureFinder
from BibleOrgSys.Internals.InlineMarkup import removeMilestonesAndAttributes, replaceTableCellMarkers, advancePrechapterV
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS, InternalBibleExtraList
from BibleOrgSys.Reference.BookCode import BookCode
from bible_organisational_system import withPublishedVerseNumbers
import usfm_markers_py
from usfm_markers_py import OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_PRECHAPTER_MARKERS


LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "ODFBible"
PROGRAM_NAME = "ODF Bible exporter"
PROGRAM_VERSION = '0.03'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


logger = logging.getLogger( SHORT_PROGRAM_NAME )


ODF_JMP_RE = re.compile( r'\\jmp ([^\\|]*)\|([^\\]*)\\jmp\*' ) # e.g., \\jmp Song 25|link-href="https://…"\\jmp*
ODF_LINK_SEPARATOR = '\x1f' # So that the link target isn't removed with the other attributes
ODF_MANUAL_LINE_BREAK_RE = re.compile( r'(?<!:)//' ) # USFM manual line break (but not the // in a URL like https://)
ODF_SUPERSCRIPT_MARKERS = ('sup','ord') # Our ODF template has no superscript character style, so we format these directly
ODF_SUPERSCRIPT_ESCAPEMENT, ODF_SUPERSCRIPT_HEIGHT = 33, 58 # The usual LibreOffice superscript (raised 33%, at 58% size)

def insertODFSuperscript( text, textCursor, superscriptText:str ) -> None:
    """
    Insert the text as superscript at the cursor (in the main text or a note),
        leaving the cursor ready for normal text again.
    """
    if not superscriptText: return
    text.insertString( textCursor, superscriptText, False )
    textCursor.goLeft( len(superscriptText), True ) # Select the text that we just inserted
    textCursor.setPropertyValue( 'CharEscapement', ODF_SUPERSCRIPT_ESCAPEMENT )
    textCursor.setPropertyValue( 'CharEscapementHeight', ODF_SUPERSCRIPT_HEIGHT )
    textCursor.collapseToEnd()
    textCursor.setPropertyToDefault( 'CharEscapement' ) # So following text isn't superscript
    textCursor.setPropertyToDefault( 'CharEscapementHeight' ) #  (but without direct formatting that would stop footnote callers being raised)
# end of insertODFSuperscript

ODF_BIBLE_TEXT_NAME = 'BOSBibleText' # Used for the bookmark (which gets removed), and then for the section and its style
ODF_BIBLE_TEXT_BOOKMARK_RE = re.compile( rf'<text:bookmark(?:-start|-end)? text:name="{ODF_BIBLE_TEXT_NAME}"/>' )
ODF_PARAGRAPH_START_RE = re.compile( r'<text:[ph][ >]' )
ODF_MAX_PICTURE_WIDTH, ODF_MAX_PICTURE_HEIGHT = 7_500, 15_000 # In hundredths of a millimetre (so it fits into one column)
ODF_SECONDS_BETWEEN_PARTIAL_SAVES = 60 # Every save makes LibreOffice lay out the whole document again, so we don't want too many of them
DEFAULT_OPENOFFICE_PORT = 2002
ODF_CONNECTION_TIMEOUT_SECONDS = 60 # LibreOffice usually starts within a second or two, but can be much slower on a busy system
# Timeouts (Linux) for each book, in case LibreOffice locks up:
#   at least the minimum, but longer for longer books
ODF_TIMEOUT_MINIMUM_SECONDS = 200
ODF_TIMEOUT_LINES_PER_SECOND = 50 # BSB PSA ran at ~270 lines/s (LibreOffice 26.2, Dec 2026)
ODF_TIMEOUT_CHARACTERS_PER_SECOND = 150 # OET-LV JER (314K characters) took ~540s, i.e., ~580 characters/s, and PSA (341K) was even slower
                                        #   so timed out at 500 characters/s (LibreOffice 26.2, Dec 2026)


def killLibreOfficeServiceManager() -> None:
    """
    Doesn't work in Windows.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "Killing LibreOffice ServiceManager…" )

    p = subprocess.Popen(['ps', 'xa'], stdout=subprocess.PIPE) # NOTE: Linux-only code!!!
    out, err = p.communicate()
    for lineBytes in out.splitlines():
        line = bytes.decode( lineBytes )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "line", repr(line) )
        if 'libreoffice' in line and "ServiceManager" in line:
            pid = int( line.split(None, 1)[0] )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "pid", pid )
            if BibleOrgSysGlobals.verbosityLevel > 1: logger.info( f"  Killing {line!r}" )
            try: os.kill( pid, signal.SIGKILL )
            except PermissionError: # it must belong to another user
                logger.error( "Don't have permission to kill LibreOffice ServiceManager" )
# end of killLibreOfficeServiceManager


def addODFColumnSection( filepath:Path|str, numColumns:int=2 ) -> bool:
    """
    Put everything in a saved ODF text file from the paragraph containing our bookmark onwards
        into a section with the given number of columns (and remove the bookmark).

    We don't ask LibreOffice to do this while we're creating the document,
        because LibreOffice 26.2 can crash (SIGSEGV in SwFrame::SetInfFlags or SwFrame::ImplFindTabFrame
            called from SwFootnoteBossFrame) when it lays out footnotes inside a section,
        e.g., LXX2012 JOL and twelve books of the VULC with two columns, and VULC NUM even with only one column.
    It doesn't help to add the columns after the text, because then it crashes on different books instead, e.g., KJV NAH.

    The columns on the last page aren't balanced, because otherwise more of the files crash LibreOffice when they're opened,
        and it can take several times as long to open them, and not even display all of the text, e.g., OET-LV KI1 and JOB.

    The file is only replaced once the new one is complete.

    Returns True if the file was changed.
    """
    columnGap = 0.1181 # inches = 3mm
    styleXML = f'<style:style style:name="{ODF_BIBLE_TEXT_NAME}" style:family="section"><style:section-properties text:dont-balance-text-columns="true" style:editable="false">' \
                f'<style:columns fo:column-count="{numColumns}" fo:column-gap="{columnGap}in">'
    for n in range( numColumns ): # The gap is shared between the columns on each side of it
        startIndent, endIndent = (columnGap/2 if n else 0), (columnGap/2 if n<numColumns-1 else 0)
        styleXML += f'<style:column style:rel-width="{65535//numColumns}*" fo:start-indent="{startIndent:.4f}in" fo:end-indent="{endIndent:.4f}in"/>'
    styleXML += '</style:columns></style:section-properties></style:style>'

    def addSection( contentXML:str ) -> str|None:
        """ Returns None if we can't do it """
        bookmarkMatch = ODF_BIBLE_TEXT_BOOKMARK_RE.search( contentXML )
        if not bookmarkMatch: return None
        paragraphMatch = None
        for paragraphMatch in ODF_PARAGRAPH_START_RE.finditer( contentXML, 0, bookmarkMatch.start() ): pass # Find the last one
        endIndex = contentXML.rfind( '</office:text>' )
        if not paragraphMatch or endIndex == -1: return None
        startIndex = paragraphMatch.start()
        head = contentXML[:startIndex]
        if '<office:automatic-styles/>' in head:
            head = head.replace( '<office:automatic-styles/>', f'<office:automatic-styles>{styleXML}</office:automatic-styles>', 1 )
        elif '</office:automatic-styles>' in head:
            head = head.replace( '</office:automatic-styles>', f'{styleXML}</office:automatic-styles>', 1 )
        else: return None
        return f'{head}<text:section text:style-name="{ODF_BIBLE_TEXT_NAME}" text:name="{ODF_BIBLE_TEXT_NAME}">' \
                f'{ODF_BIBLE_TEXT_BOOKMARK_RE.sub( "", contentXML[startIndex:endIndex] )}</text:section>{contentXML[endIndex:]}'
    # end of addODFColumnSection.addSection

    temporaryFilepath = f'{filepath}.tmp'
    changed = False
    try:
        with zipfile.ZipFile( filepath ) as inputZip, zipfile.ZipFile( temporaryFilepath, 'w' ) as outputZip:
            for zipInfo in inputZip.infolist(): # Keeps the order and compression, because mimetype must be first and not compressed
                contents = inputZip.read( zipInfo )
                if zipInfo.filename == 'content.xml':
                    newText = addSection( contents.decode( 'utf-8' ) )
                    if newText is not None: contents, changed = newText.encode( 'utf-8' ), True
                outputZip.writestr( zipInfo, contents )
        if changed:
            shutil.copymode( filepath, temporaryFilepath )
            os.replace( temporaryFilepath, filepath )
    finally:
        if os.path.exists( temporaryFilepath ): os.remove( temporaryFilepath )
    return changed
# end of addODFColumnSection


def createODFFiles( BibleObject, outputFolderpath:Path, defaultControlFolderpath:Path ) -> bool:
    """
    Write the internal Bible format out into Open Document Format (ODF)
        suitable for opening in LibreOffice or OpenOffice.

    This function hasn't been tested in Windows
        and probably won't work.

    Called by BibleWriter.toODF (which does the set-up).
    """
    import uno
    from com.sun.star.lang import IllegalArgumentException
    from time import sleep, monotonic

    os.chmod( outputFolderpath, 0o777 ) # Allow all users to write to this folder (ServiceManager might run as a different user)

    weStartedLibreOffice = False
    startWithTemplate = True # Start with template (all styles already built) or just a blank document (much slower)

    ODF_PARAGRAPH_BREAK = uno.getConstantByName( "com.sun.star.text.ControlCharacter.PARAGRAPH_BREAK" )
    ODF_LINE_BREAK = uno.getConstantByName( "com.sun.star.text.ControlCharacter.LINE_BREAK" )
    ODF_RIGHT_TO_LEFT = uno.getConstantByName( "com.sun.star.text.WritingMode2.RL_TB" )
    #ODF_HARD_HYPHEN = uno.getConstantByName( "com.sun.star.text.ControlCharacter.HARD_HYPHEN" )
    #ODF_SOFT_HYPHEN = uno.getConstantByName( "com.sun.star.text.ControlCharacter.SOFT_HYPHEN" )
    #ODF_HARD_SPACE = uno.getConstantByName( "com.sun.star.text.ControlCharacter.HARD_SPACE" )
    #ODF_APPEND_PARAGRAPH = uno.getConstantByName( "com.sun.star.text.ControlCharacter.APPEND_PARAGRAPH" )

    def isServiceManagerRunning() -> bool:
        """
        Checks to see if the LibreOffice ServiceManager is in the list of running tasks
        """
        for pid in os.listdir('/proc'):
            try:
                procInfoBytes = open(os.path.join('/proc', pid, 'cmdline'), 'rb').read()
                if b'StarOffice.ServiceManager' in procInfoBytes: return True
            except IOError: # proc has already terminated
                continue
        return False
    # end of isServiceManagerRunning

    def startLibreOfficeServiceManager() -> None:
        """
        """
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.verbosityLevel > 2:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "Starting LibreOffice ServiceManager…" )
        # Start LibreOffice
        #       Either: /usr/bin/libreoffice --accept="socket,host=localhost,port=2002;urp;StarOffice.ServiceManager"
        #       Or: /usr/bin/libreoffice --accept="socket,host=localhost,port=2002;urp;StarOffice.ServiceManager" --norestore --nologo --headless
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
            os.system( f'/usr/bin/libreoffice --accept="socket,host=localhost,port={DEFAULT_OPENOFFICE_PORT};urp;StarOffice.ServiceManager" &' )
        else: # run LibreOffice headless
            os.system( f'/usr/bin/libreoffice --accept="socket,host=localhost,port={DEFAULT_OPENOFFICE_PORT};urp;StarOffice.ServiceManager" --norestore --nologo --headless &' )
        weStartedLibreOffice = True
        if 0:
            parameters = ['/usr/bin/libreoffice', f'--accept="socket,host=localhost,port={DEFAULT_OPENOFFICE_PORT};urp;StarOffice.ServiceManager"','--norestore','--nologo','--headless']
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Parameters", repr(parameters) )
            myProcess = subprocess.Popen( parameters, stdout=subprocess.PIPE, stderr=subprocess.PIPE )
            sleep( 5 ) # Wait
            #programOutputBytes, programErrorOutputBytes = myProcess.communicate()
            #returnCode = myProcess.returncode
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "returnCode", returnCode )
            # Why does this give:
            #   context = resolver.resolve("uno:socket,host=localhost,port=2002;urp;StarOffice.ComponentContext")
            #   BibleWriter.NoConnectException: Connector : couldn't connect to socket (Success)
        sleep( 1 ) # Wait a second to get sure that LibreOffice has time to start up
    # end of startLibreOfficeServiceManager

    def connectToLibreOffice():
        """
        Returns the LibreOffice component context.

        LibreOffice can take a while to start accepting connections on a busy system,
            so keep trying, and then restart it once before giving up.
        """
        localContext = uno.getComponentContext()
        urlResolver = localContext.ServiceManager.createInstanceWithContext( "com.sun.star.bridge.UnoUrlResolver", localContext )
        for attemptNumber in (1,2):
            giveUpTime = monotonic() + ODF_CONNECTION_TIMEOUT_SECONDS
            while True:
                try: return urlResolver.resolve( f"uno:socket,host=localhost,port={DEFAULT_OPENOFFICE_PORT};urp;StarOffice.ComponentContext" )
                except Exception as err: # Usually NoConnectException (which can't be imported until uno is running)
                    if monotonic() < giveUpTime: sleep( 0.5 ); continue
                    if attemptNumber == 2: raise
                    logger.warning( f"toODF: Restarting LibreOffice because we couldn't connect to it after {ODF_CONNECTION_TIMEOUT_SECONDS}s: {type(err).__name__} {err}" )
                    break
            killLibreOfficeServiceManager()
            startLibreOfficeServiceManager()
    # end of connectToLibreOffice

    # NOTE: 'Standard' is the programmatic (API) name of the default character style
    #   (the UI name 'Default Style' was rejected with IllegalArgumentException by LibreOffice 26.2)
    DEFAULT_ODF_CHARACTER_STYLE_NAME = 'Standard'

    restartLOSMForEachBook = True # Restart LibreOffice ServiceManager for each book
    #   We restart for each book coz sometimes it seems to lock-up and then lots of books don't get created
    if not restartLOSMForEachBook:
        if isServiceManagerRunning(): killLibreOfficeServiceManager() # Seems safer to always do this
        #assert not isServiceManagerRunning() # could be running in another user
        startLibreOfficeServiceManager()
        weStartedLibreOffice = True

        # Set-up LibreOffice
        componentContext = connectToLibreOffice()
        serviceManager = componentContext.ServiceManager
        frameDesktop = serviceManager.createInstanceWithContext( "com.sun.star.frame.Desktop", componentContext )
        #model = frameDesktop.getCurrentComponent()

        # Locate our empty template file (with all the styles there already) that we'll start from
        templateFilepath = os.path.join( os.getcwd(), defaultControlFolderpath, "BibleBook.ott" )
        sourceURL = f"file://{templateFilepath}" if startWithTemplate else "private:factory/swriter"

    ignoredMarkers, unhandledMarkers = set(), set()
    figureFinder = FigureFinder( BibleObject, 'toODF' )

    titleODFStyleDict = {'imt1':'Introduction Major Title 1', 'imt2':'Introduction Major Title 2', 'imt3':'Introduction Major Title 3', 'imt4':'Introduction Major Title 4',
                      'imte1':'Introduction Major Title at Ending 1','imte2':'Introduction Major Title at Ending 2',
                      'mt1':'Major Title 1','mt2':'Major Title 2', 'mt3':'Major Title 3', 'mt4':'Major Title 4',
                      'mte1':'Major Title at Ending 1','mte2':'Major Title at Ending 2', }
    ipODFStyleDict = {'ip':'Introduction Paragraph', 'ipi':'Introduction Paragraph Indented', 'ipr':'Introduction Right Aligned Paragraph',
                    'im':'Introduction Flush Left Paragraph', 'imi':'Introduction Indented Flush Left Paragraph',
                    'iex':'Introduction Explanation', 'iot':'Introduction Outline Title',
                    'io1':'Introduction Outline Entry 1', 'io2':'Introduction Outline Entry 2', 'io3':'Introduction Outline Entry 3', 'io4':'Introduction Outline Entry 4',
                    'iq1':'Introduction Poetry Paragraph 1','iq2':'Introduction Poetry Paragraph 2','iq3':'Introduction Poetry Paragraph 3',
                    'ipq':'Introduction Quote Paragraph', 'imq':'Introduction Flush Left Quote Paragraph', }

    pqODFStyleDict = {'p':'Prose Paragraph', 'm':'Flush Left Paragraph',
                    'pmo':'Embedded Opening Paragraph', 'pm':'Embedded Paragraph', 'pmc':'Embedded Closing Paragraph',
                    'pmr':'Embedded Refrain Paragraph',
                    'pi1':'Indented Prose Paragraph 1','pi2':'Indented Prose Paragraph 2','pi3':'Indented Prose Paragraph 3',
                    'mi1':'Indented Flush Left Paragraph', 'cls':'Closure Paragraph',
                    'pc':'Centered Prose Paragraph', 'pr':'Right Aligned Prose Paragraph',
                    'ph1':'Hanging Prose Paragraph 1','ph2':'Hanging Prose Paragraph 2','ph3':'Hanging Prose Paragraph 3',

                    'q1':'Poetry Paragraph 1','q2':'Poetry Paragraph 2','q3':'Poetry Paragraph 3','q4':'Poetry Paragraph 4',
                    'qr':'Right Aligned Poetry Paragraph', 'qc':'Centered Poetry Paragraph',
                    'qm1':'Embedded Poetry Paragraph 1','qm2':'Embedded Poetry Paragraph 2','qm3':'Embedded Poetry Paragraph 3'}

    miscODFStyleDict = {'d':'Descriptive Title', 'sp':'Speaker Identification', 'cl':'Chapter Label', }

    charODFStyleDict = {'bk':'Book Name', 'ior':'Introduction Outline Reference',
                        'add':'Added Words', 'nd':'Divine Name', 'wj':'Words of Jesus', 'sig':'Author Signature',
                        'rq':'Inline Quotation Reference', 'qs':'Selah Text', 'tl':'Italic Text', 'wl':'Italic Text', 'pl':'Bold Text',
                        'w':'Wordlist Entry', 'iqt':'Introduction Quoted Text',
                        'em':'Emphasis Text', 'bd':'Bold Text', 'it':'Italic Text', 'bdit':'Bold Italic Text', 'sc':'Small Caps Text', }


    def setupStyles( styleFamilies ) -> None:
        """
        Defines new styles that are not in the template (yet).

        Or it can create our hierarchical styles from scratch if startWithTemplate is not set
            (but we don't know how to make superscripts or how to put custom fields into the running header).

        But if everything is going well/normally, this function does absolutely nothing.
        """
        if 0: # This is how we add new styles to the existing template
            paragraphStyles = styleFamilies.getByName('ParagraphStyles')
            CENTER_PARAGRAPH = uno.Enum( 'com.sun.star.style.ParagraphAdjust', 'CENTER' )
            RIGHT_PARAGRAPH = uno.Enum( 'com.sun.star.style.ParagraphAdjust', 'RIGHT' )

            #style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            #style.setParentStyle( 'Bible Heading' )
            #style.setPropertyValue( 'CharHeight', 20 )
            #style.setPropertyValue( 'CharWeight', 150 ) # bold
            #style.setPropertyValue( 'ParaAdjust', CENTER_PARAGRAPH )
            #style.setPropertyValue( 'ParaKeepTogether', True )
            #paragraphStyles.insertByName( 'Major Title', style ) # Base style only

            #style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            #style.setParentStyle( 'Bible Paragraph' )
            #style.setPropertyValue( 'ParaKeepTogether', True )
            #paragraphStyles.insertByName( 'Temp Rubbish', style )

            characterStyles = styleFamilies.getByName( 'CharacterStyles' )
            ITALIC_TEXT_POSTURE = uno.Enum( 'com.sun.star.awt.FontSlant', 'ITALIC' )

            #style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            #style.setPropertyValue( 'CharBackColor', 0x00E0E0E0 ) # alpha/R/G/B = light gray
            #characterStyles.insertByName( 'Wordlist Entry', style )

            #style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            #style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            #characterStyles.insertByName( 'Introduction Quoted Text', style )

            #style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            #style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            #characterStyles.insertByName( 'Alternative Chapter Number', style )

            #style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            #style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            #characterStyles.insertByName( 'Alternative Verse Number', style )


        if not startWithTemplate: # Create initial styles (not required or allowed if we use the template)

            ## PAGE STYLES
            #pageStyles = styleFamilies.getByName( 'PageStyles' )
            #pageStyles = styleFamilies.getByName( 'PageStyles' )
            #defaultPageStyle = pageStyles.getByName( 'Default Style' )
            #defaultPageStyle.setPropertyValue( 'HeaderIsOn', True )
            #defaultPageStyle.setPropertyValue( 'FooterIsOn', True )

            #leftPageStyle = pageStyles.getByName( 'Left Page' )
            #rightPageStyle= pageStyles.getByName( 'Right Page' )
            #leftPageStyle.setPropertyValue( 'HeaderIsOn', True )
            #rightPageStyle.setPropertyValue( 'HeaderIsOn', True )
            #leftPageStyle.setPropertyValue( 'FooterIsOn', True )
            #rightPageStyle.setPropertyValue( 'FooterIsOn', True )
            #leftPageStyle = pageStyles.getByName( 'Left Page' )
            #leftPageStyle.FollowStyle = ( 'Right Page' )
            #rightPageStyle= pageStyles.getByName( 'Right Page' )
            #rightPageStyle.FollowStyle = ( 'Left Page' )
            #headerTextRight = rightPageStyle.getPropertyValue( 'HeaderTextRight' )
            #headerTextLeft = leftPageStyle.getPropertyValue( 'HeaderTextLeft' )
            #headerCursorRight = headerTextRight.createTextCursor()
            #headerCursorLeft = headerTextLeft.createTextCursor()

            #PN = doc.createInstance('com.sun.star.text.textfield.PageNumber')
            #PC = doc.createInstance('com.sun.star.text.textfield.PageCount')
            #PN.NumberingType=4
            #PN.SubType='CURRENT'
            #PC.NumberingType=4
            #Logo_OO=doc.createInstance( 'com.sun.star.text.TextGraphicObject' )
            #Logo_OO.AnchorType = 'AT_PARAGRAPH'
            #Logo_OO.GraphicURL = 'file:///home/beranger/Documents/FE_Rapport/logo_OO.png'
            #Logo_OO.HoriOrient=3
            #Logo_OO.SurroundAnchorOnly = False

            #headerTextRight.insertString(headerCursorRight,"Un truc à inclure dans le header Right", False)
            #headerTextLeft.insertString(headerCursorLeft,"Un truc à inclure dans le header left", False)

            #FooterTextRight.insertTextContent(FooterCursorRight, Logo_OO, False )

            #FooterTextLeft.insertTextContent(FooterCursorLeft,PN, False)
            #FooterTextLeft.insertString(FooterCursorLeft,'/', False)
            #FooterTextLeft.insertTextContent(FooterCursorLeft,PC, False)


            # PARAGRAPH STYLES
            paragraphStyles = styleFamilies.getByName('ParagraphStyles')
            CENTER_PARAGRAPH = uno.Enum( 'com.sun.star.style.ParagraphAdjust', 'CENTER' )
            RIGHT_PARAGRAPH = uno.Enum( 'com.sun.star.style.ParagraphAdjust', 'RIGHT' )

            # Main base paragraph styles
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            paragraphStyles.insertByName( 'Bible Paragraph', style ) # Main base style only

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Heading' )
            style.setPropertyValue( 'CharWeight', 150 ) # bold
            style.setPropertyValue( 'ParaAdjust', CENTER_PARAGRAPH )
            style.setPropertyValue( 'ParaKeepTogether', True )
            paragraphStyles.insertByName( 'Bible Heading', style ) # Main base style only

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Header' )
            paragraphStyles.insertByName( 'BibleHeader', style ) # Main base style only

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Footer' )
            paragraphStyles.insertByName( 'BibleFooter', style ) # Main base style only

            # Other base paragraph styles
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Bible Paragraph' )
            paragraphStyles.insertByName( 'Prose Paragraph', style ) # Base and actual style

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Bible Paragraph' )
            paragraphStyles.insertByName( 'Poetry Paragraph', style ) # Base style only

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Bible Paragraph' )
            paragraphStyles.insertByName( 'Introduction Paragraph', style ) # Base and actual style

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Bible Paragraph' )
            paragraphStyles.insertByName( 'Introduction Poetry Paragraph', style ) # Base style only

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Bible Heading' )
            style.setPropertyValue( 'CharHeight', 20 )
            paragraphStyles.insertByName( 'Major Title', style ) # Base style only

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Bible Heading' )
            style.setPropertyValue( 'CharHeight', 20 )
            paragraphStyles.insertByName( 'Introduction Major Title', style ) # Base style only

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Bible Heading' )
            paragraphStyles.insertByName( 'Major Section Heading', style ) # Base style only

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Bible Heading' )
            paragraphStyles.insertByName( 'Section Heading', style ) # Base style only

            # Title paragraph styles
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Major Title' )
            paragraphStyles.insertByName( 'Major Title 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Major Title' )
            style.setPropertyValue( 'CharDiffHeight', -2 )
            paragraphStyles.insertByName( 'Major Title 2', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Major Title' )
            style.setPropertyValue( 'CharDiffHeight', -2 )
            paragraphStyles.insertByName( 'Major Title 3', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Major Title' )
            style.setPropertyValue( 'CharDiffHeight', -1 )
            paragraphStyles.insertByName( 'Major Title 4', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Major Title' )
            paragraphStyles.insertByName( 'Major Title at Ending', style ) # Base style only
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Major Title at Ending' )
            paragraphStyles.insertByName( 'Major Title at Ending 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Major Title at Ending' )
            style.setPropertyValue( 'CharDiffHeight', -2 )
            paragraphStyles.insertByName( 'Major Title at Ending 2', style )

            # Section heading paragraph styles
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Major Section Heading' )
            paragraphStyles.insertByName( 'Major Section Heading 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Major Section Heading' )
            paragraphStyles.insertByName( 'Major Section Heading 2', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Major Section Heading' )
            paragraphStyles.insertByName( 'Major Section Heading 3', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Section Heading' )
            paragraphStyles.insertByName( 'Section Heading 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Section Heading' )
            paragraphStyles.insertByName( 'Section Heading 2', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Section Heading' )
            paragraphStyles.insertByName( 'Section Heading 3', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Section Heading' )
            paragraphStyles.insertByName( 'Section Heading 4', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Section Heading' )
            paragraphStyles.insertByName( 'Acrostic Heading', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Bible Paragraph' )
            style.setPropertyValue( 'ParaAdjust', CENTER_PARAGRAPH )
            style.setPropertyValue( 'ParaKeepTogether', True )
            paragraphStyles.insertByName( 'Section CrossReference', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Bible Paragraph' )
            style.setPropertyValue( 'ParaAdjust', CENTER_PARAGRAPH )
            paragraphStyles.insertByName( 'Section Reference Range', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Bible Paragraph' )
            style.setPropertyValue( 'ParaAdjust', CENTER_PARAGRAPH )
            paragraphStyles.insertByName( 'Major Section Reference Range', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'Descriptive Title', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'Speaker Identification', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Section Heading' )
            paragraphStyles.insertByName( 'Chapter Label', style )

            # Prose paragraph styles
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'Flush Left Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'Embedded Opening Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'Embedded Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'Embedded Closing Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'Embedded Refrain Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'Indented Prose Paragraph', style ) # Base style only
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Indented Prose Paragraph' )
            paragraphStyles.insertByName( 'Indented Prose Paragraph 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Indented Prose Paragraph' )
            paragraphStyles.insertByName( 'Indented Prose Paragraph 2', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Indented Prose Paragraph' )
            paragraphStyles.insertByName( 'Indented Prose Paragraph 3', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'Indented Flush Left Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            style.setPropertyValue( 'ParaAdjust', CENTER_PARAGRAPH )
            paragraphStyles.insertByName( 'Centered Prose Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            style.setPropertyValue( 'ParaAdjust', RIGHT_PARAGRAPH )
            paragraphStyles.insertByName( 'Right Aligned Prose Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'Hanging Prose Paragraph', style ) # Base style only
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Hanging Prose Paragraph' )
            paragraphStyles.insertByName( 'Hanging Prose Paragraph 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Hanging Prose Paragraph' )
            paragraphStyles.insertByName( 'Hanging Prose Paragraph 2', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Hanging Prose Paragraph' )
            paragraphStyles.insertByName( 'Hanging Prose Paragraph 3', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'Blank Line Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'Closure Paragraph', style )

            # Poetry paragraph styles
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Poetry Paragraph' )
            paragraphStyles.insertByName( 'Poetry Paragraph 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Poetry Paragraph' )
            paragraphStyles.insertByName( 'Poetry Paragraph 2', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Poetry Paragraph' )
            paragraphStyles.insertByName( 'Poetry Paragraph 3', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Poetry Paragraph' )
            paragraphStyles.insertByName( 'Poetry Paragraph 4', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Poetry Paragraph' )
            style.setPropertyValue( 'ParaAdjust', RIGHT_PARAGRAPH )
            paragraphStyles.insertByName( 'Right Aligned Poetry Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Poetry Paragraph' )
            style.setPropertyValue( 'ParaAdjust', CENTER_PARAGRAPH )
            paragraphStyles.insertByName( 'Centered Poetry Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Poetry Paragraph' )
            paragraphStyles.insertByName( 'Embedded Poetry Paragraph', style ) # Base style only
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Embedded Poetry Paragraph' )
            paragraphStyles.insertByName( 'Embedded Poetry Paragraph 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Embedded Poetry Paragraph' )
            paragraphStyles.insertByName( 'Embedded Poetry Paragraph 2', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Embedded Poetry Paragraph' )
            paragraphStyles.insertByName( 'Embedded Poetry Paragraph 3', style )

            # List styles
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Prose Paragraph' )
            paragraphStyles.insertByName( 'List Item', style ) #Base style only
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'List Item' )
            paragraphStyles.insertByName( 'List Item 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'List Item' )
            paragraphStyles.insertByName( 'List Item 2', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'List Item' )
            paragraphStyles.insertByName( 'List Item 3', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'List Item' )
            paragraphStyles.insertByName( 'List Item 4', style )

            # Note styles
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Footnote' )
            paragraphStyles.insertByName( 'Bible Footnote', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Endnote' )
            paragraphStyles.insertByName( 'Bible Endnote', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Footnote' )
            paragraphStyles.insertByName( 'Verse Cross Reference', style )

            # Introduction styles
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Major Title' )
            paragraphStyles.insertByName( 'Introduction Major Title 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Major Title' )
            style.setPropertyValue( 'CharDiffHeight', -2 )
            paragraphStyles.insertByName( 'Introduction Major Title 2', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Major Title' )
            style.setPropertyValue( 'CharDiffHeight', -2 )
            paragraphStyles.insertByName( 'Introduction Major Title 3', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Major Title' )
            style.setPropertyValue( 'CharDiffHeight', -1 )
            paragraphStyles.insertByName( 'Introduction Major Title 4', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Major Title' )
            paragraphStyles.insertByName( 'Introduction Major Title at Ending', style ) # Base style only
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Major Title at Ending' )
            paragraphStyles.insertByName( 'Introduction Major Title at Ending 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Major Title at Ending' )
            style.setPropertyValue( 'CharDiffHeight', -2 )
            paragraphStyles.insertByName( 'Introduction Major Title at Ending 2', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Bible Heading' )
            paragraphStyles.insertByName( 'Introduction Section Heading', style ) # Base style only
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Section Heading' )
            paragraphStyles.insertByName( 'Introduction Section Heading 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Section Heading' )
            paragraphStyles.insertByName( 'Introduction Section Heading 2', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Paragraph' )
            paragraphStyles.insertByName( 'Introduction Paragraph Indented', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Paragraph' )
            paragraphStyles.insertByName( 'Introduction Flush Left Paragraph', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Paragraph' )
            paragraphStyles.insertByName( 'Introduction Indented Flush Left Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Poetry Paragraph' )
            paragraphStyles.insertByName( 'Introduction Poetry Paragraph 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Poetry Paragraph' )
            paragraphStyles.insertByName( 'Introduction Poetry Paragraph 2', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Poetry Paragraph' )
            paragraphStyles.insertByName( 'Introduction Poetry Paragraph 3', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Paragraph' )
            paragraphStyles.insertByName( 'Introduction Quote Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Paragraph' )
            paragraphStyles.insertByName( 'Introduction Flush Left Quote Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Paragraph' )
            paragraphStyles.insertByName( 'Introduction Right Aligned Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Paragraph' )
            paragraphStyles.insertByName( 'Introduction Explanation', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Paragraph' )
            paragraphStyles.insertByName( 'Introduction Blank Line Paragraph', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Paragraph' )
            style.setPropertyValue( 'CharWeight', 150 ) # bold
            style.setPropertyValue( 'ParaKeepTogether', True )
            paragraphStyles.insertByName( 'Introduction Outline Title', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Paragraph' )
            paragraphStyles.insertByName( 'Introduction Outline Entry', style ) # Base style only
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Outline Entry' )
            paragraphStyles.insertByName( 'Introduction Outline Entry 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Outline Entry' )
            paragraphStyles.insertByName( 'Introduction Outline Entry 2', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Outline Entry' )
            paragraphStyles.insertByName( 'Introduction Outline Entry 3', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Outline Entry' )
            paragraphStyles.insertByName( 'Introduction Outline Entry 4', style )

            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction Paragraph' )
            paragraphStyles.insertByName( 'Introduction List Item', style ) #Base style only
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction List Item' )
            paragraphStyles.insertByName( 'Introduction List Item 1', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction List Item' )
            paragraphStyles.insertByName( 'Introduction List Item 2', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction List Item' )
            paragraphStyles.insertByName( 'Introduction List Item 3', style )
            style = document.createInstance( 'com.sun.star.style.ParagraphStyle' )
            style.setParentStyle( 'Introduction List Item' )
            paragraphStyles.insertByName( 'Introduction List Item 4', style )


            # CHARACTER STYLES
            characterStyles = styleFamilies.getByName('CharacterStyles')
            ITALIC_TEXT_POSTURE = uno.Enum( 'com.sun.star.awt.FontSlant', 'ITALIC' )

            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue( 'CharHeight', 16 )
            style.setPropertyValue( 'CharWeight', 150 ) # bold
            style.setPropertyValue( 'CharColor', 0x00000080 ) # alpha/R/G/B = navy blue
            characterStyles.insertByName( 'Chapter Number', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Chapter Number Postspace', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Verse Number Prespace', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Verse Number', style )
            style.setPropertyValue( 'CharColor', 0x00808000 ) # alpha/R/G/B = olive
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Verse Number Postspace', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Verse Text', style )

            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Book Name', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Introduction Outline Reference', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Added Words', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Divine Name', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Words of Jesus', style )

            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Inline Quotation Reference', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Author Signature', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Selah Text', style )

            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Keyword Text', style ) # in Bible text
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Main Entry Keyword', style ) # in glossary

            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue( 'CharBackColor', 0x00E0E0E0 ) # alpha/R/G/B = light gray
            characterStyles.insertByName( 'Wordlist Entry', style )

            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Introduction Quoted Text', style )

            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Alternative Chapter Number', style )

            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Alternative Verse Number', style )

            # Footnotes
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue( 'CharWeight', 150 ) # bold
            style.setPropertyValue( 'CharBackColor', 0x00FFFF00 ) # alpha/R/G/B = yellow
            characterStyles.insertByName( 'Footnote Origin', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Footnote Keyword', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Footnote Quotation', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Footnote Alternate Translation', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Footnote Label', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Footnote Paragraph', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Footnote Verse Number', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Footnote Text', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Footnote Deuterocanonical', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Footnote Mark', style )

            # Cross references
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue( 'CharWeight', 150 ) # bold
            style.setPropertyValue( 'CharBackColor', 0x0000FF00 ) # alpha/R/G/B = green
            characterStyles.insertByName( 'Cross Reference Origin', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Cross Reference Keyword', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Cross Reference Quotation', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Cross Reference Target', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setParentStyle( 'Cross Reference Target' )
            characterStyles.insertByName( 'Cross Reference OT Target', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setParentStyle( 'Cross Reference Target' )
            characterStyles.insertByName( 'Cross Reference NT Target', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setParentStyle( 'Cross Reference Target' )
            characterStyles.insertByName( 'Cross Reference Deuterocanon Target', style )

            # "Hard" formatting
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Emphasis Text', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue( 'CharWeight', 150 ) # bold
            characterStyles.insertByName( 'Bold Text', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Italic Text', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            style.setPropertyValue('CharWeight', 150) # bold
            style.setPropertyValue('CharPosture', ITALIC_TEXT_POSTURE )
            characterStyles.insertByName( 'Bold Italic Text', style )
            style = document.createInstance( 'com.sun.star.style.CharacterStyle' )
            characterStyles.insertByName( 'Small Caps Text', style )

        ## Setup PAGE STYLES
        #pageStyles = styleFamilies.getByName( 'PageStyles' )
        #defaultPageStyle = pageStyles.getByName( 'Default Style' )
        #defaultPageStyle.setPropertyValue( 'HeaderIsOn', True )
        #defaultPageStyle.setPropertyValue( 'FooterIsOn', True )

        #headerTextRight = rightPageStyle.getPropertyValue( 'HeaderTextRight' )
        #headerTextLeft = leftPageStyle.getPropertyValue( 'HeaderTextLeft' )
        #headerCursorRight = headerTextRight.createTextCursor()
        #headerCursorLeft = headerTextLeft.createTextCursor()
    # end of createODFFiles.setupStyles


    def insertODFPicture( figure:Figure, document, textCursor ) -> None:
        """
        Put the picture itself (not just a link to the file) into the document, like a big character in the line.
        """
        from com.sun.star.awt import Size
        from com.sun.star.beans import PropertyValue
        graphicProvider = serviceManager.createInstanceWithContext( 'com.sun.star.graphic.GraphicProvider', componentContext )
        URLProperty = PropertyValue()
        URLProperty.Name, URLProperty.Value = 'URL', uno.systemPathToFileUrl( str( figure.filepath ) )
        graphic = graphicProvider.queryGraphic( (URLProperty,) )
        if graphic is None: raise ValueError( "LibreOffice couldn't read the picture" )
        width, height = graphic.SizePixel.Width * 26.46, graphic.SizePixel.Height * 26.46 # In hundredths of a millimetre at the usual 96 pixels per inch
        if not width or not height: raise ValueError( "the picture has no size" )
        scale = min( 1, ODF_MAX_PICTURE_WIDTH/width, ODF_MAX_PICTURE_HEIGHT/height )
        pictureObject = document.createInstance( 'com.sun.star.text.TextGraphicObject' )
        pictureObject.setPropertyValue( 'AnchorType', uno.Enum( 'com.sun.star.text.TextContentAnchorType', 'AS_CHARACTER' ) )
        pictureObject.setPropertyValue( 'Graphic', graphic )
        size = Size(); size.Width, size.Height = max( 1, round( width*scale ) ), max( 1, round( height*scale ) )
        document.Text.insertTextContent( textCursor, pictureObject, False )
        pictureObject.setSize( size )
        pictureObject.setPropertyValue( 'Title', figure.alternativeText )
    # end of createODFFiles.insertODFPicture


    def insertFormattedODFText( BBB:BookCode, C:str, V:str, givenText:str, extras:InternalBibleExtraList, document, textCursor, defaultCharacterStyleName ) -> None:
        """
        Format character codes within the text into ODF
        """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"insertFormattedODFText( {repr(givenText)}, {len(extras)}, {ourGlobals.keys()} )" )
        if BibleObject.doExtraChecking: assert givenText or extras

        def handleExtras( text, extras ) -> None:
            """
            Returns the MD text with footnotes and xrefs processed.
            It also accumulates MD in ourGlobals for the end notes.
            """
            def liveCV( CV ):
                """
                Given a CV text (in the same book), make it live
                    e.g., given 1:3 return #C1V3
                        given 17:4-9 return #C17V4
                        given 1:1-3:19 return #C1V1
                """
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"formatODFVerseText.liveCV( {repr(CV)} )" )
                if len(CV) < 3: return ''
                if CV and CV[-1]==':': CV = CV[:-1]

                result = 'C' + CV.strip().replace( ':', 'V')
                for bridgeChar in ('-', '–', '—'): # hyphen, endash, emdash
                    ix = result.find( bridgeChar )
                    if ix != -1: result = result[:ix] # Remove verse bridges
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " returns", result )
                if BibleOrgSysGlobals.debugFlag and (result.count('C')>1 or result.count('V')>1): assert False, "We want to stop here"
                return '#' + result
            # end of insertFormattedODFText.liveCV


        def processNote( noteType, rawFootnoteContents, document, textCursor ) -> None:
            """
            Inserts the footnote or endnote into the ODF document.

            NOTE: The first parameter here already has the /f or (/fe) and /f* (or /fe*) removed.

            \\f + \\fr 1:20 \\ft Su ka kaluwasan te Nawumi ‘keupianan,’ piru ka kaluwasan te Mara ‘masakit se geyinawa.’\\f* (Backslashes are shown doubled here)
            """
            assert noteType in ('fn','en',)
            markerList = usfm_markers_py.get_marker_list_from_text( rawFootnoteContents, include_initial_text=True )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"formatODFVerseText.processFootnote( {repr(rawFootnoteContents)}, {ourGlobals} ) found {markerList}" )
            note = document.createInstance( "com.sun.star.text.Footnote" if noteType=='fn' else "com.sun.star.text.Endnote" )
            document.Text.insertTextContent( textCursor, note, False )
            noteCursor = note.Text.createTextCursor()
            noteCursor.setPropertyValue( 'ParaStyleName', "Bible Footnote" if noteType=='fn' else "Bible Endnote" )

            noteStyleDict = { 'fr':'Footnote Origin', 'fk':'Footnote Keyword', 'fq':'Footnote Quotation',
                            'fqa':'Footnote Alternate Translation', 'fl':'Footnote Label',
                            'fp':'Footnote Paragraph', 'fv':'Footnote Verse Number',
                            'ft':'Footnote Text', 'fdc':'Footnote Deuterocanonical',
                            'fm':'Footnote Mark' }

            def getNoteStyle( noteMarker:str|None ) -> str:
                """ Get the character style for a marker inside a note (which can be character formatting like \\+em) """
                return noteStyleDict.get( noteMarker ) or charODFStyleDict.get( noteMarker ) \
                    or ('Cross Reference Target' if noteMarker=='xt' else 'Footnote Text')

            caller = origin = originCV = fnText = fnTitle = '' # Probably no longer needed
            if markerList: # We found some internal footnote markers
                for marker, ixBS, nextSignificantChar, fullMarkerText, context, ixEnd, txt in markerList:
                    if marker is None:
                        #if txt not in '-+': # just a caller
                        caller = txt
                        continue
                    if nextSignificantChar == '-': # closing a nested character marker, so go back to the enclosing style
                        noteStyle = getNoteStyle( context[-1] if context else None )
                    else:
                        noteStyle = getNoteStyle( marker )
                        if marker not in noteStyleDict and marker not in charODFStyleDict and marker != 'xt' and marker not in ODF_SUPERSCRIPT_MARKERS:
                            if marker in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers or marker.startswith('z'):
                                unhandledMarkers.add( f"{marker} (char style in note)" )
                            else: logger.error( f"formatODFVerseText.processNote didn't handle {BBB} {C}:{V} {noteType} marker: {marker} (but kept the text)" )
                    noteCursor.setPropertyValue( "CharStyleName", noteStyle )
                    if marker in ODF_SUPERSCRIPT_MARKERS and nextSignificantChar != '-':
                        insertODFSuperscript( note, noteCursor, txt.split( '|', 1 )[0] )
                    else: note.insertString( noteCursor, txt.split( '|', 1 )[0] if '|' in txt and marker not in noteStyleDict else txt,  False )
            else: # no internal markers found
                noteCursor.setPropertyValue( "CharStyleName", "Footnote Text" )
                bits = rawFootnoteContents.split( ' ', 1 )
                if len(bits)==2: # assume the caller is the first bit
                    caller = bits[0]
                    if BibleObject.doExtraChecking: assert len(caller) == 1 # Normally a +
                    note.insertString( noteCursor, bits[1],  False )
                else: # no idea really what the format was
                    note.insertString( noteCursor, rawFootnoteContents,  False )
        # end of insertFormattedODFText.processNote


        def processCrossReference( rawXRef, document, textCursor ) -> None:
            """
            Inserts the cross-reference into the ODF document as a footnote.

            NOTE: The parameter here already has the /x and /x* removed.

            \\x - \\xo 2:2: \\xt Lib 19:9-10; Diy 24:19.\\xt*\\x* (Backslashes are shown doubled here)
            """
            markerList = usfm_markers_py.get_marker_list_from_text( rawXRef, include_initial_text=True )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'\nformatODFVerseText.processCrossReference( {repr(rawXRef)}, {"…"} ) gives {markerList}' )

            xrefNote = document.createInstance( "com.sun.star.text.Footnote" )
            document.Text.insertTextContent( textCursor, xrefNote, False )
            noteCursor = xrefNote.Text.createTextCursor()
            noteCursor.setPropertyValue( 'ParaStyleName', "Verse Cross Reference" )

            xrefStyleDict = { 'xo':'Cross Reference Origin', 'xk':'Cross Reference Keyword',
                             'xq':'Cross Reference Quotation', 'xt':'Cross Reference Target',
                             'xot':'Cross Reference OT Target', 'xnt':'Cross Reference NT Target',
                             'xdc':'Cross Reference Deuterocanon Target' }

            caller = origin = originCV = xrefText = '' # Probably no longer needed
            if markerList:
                for marker, ixBS, nextSignificantChar, fullMarkerText, context, ixEnd, txt in markerList:
                    if marker is None:
                        #if txt not in '-+': # just a caller
                        caller = txt
                    elif marker in xrefStyleDict:
                        noteCursor.setPropertyValue( "CharStyleName", xrefStyleDict[marker] )
                        xrefNote.insertString( noteCursor, txt,  False )
                    else:
                        logger.error( f"formatODFVerseText.processCrossReference didn't handle {BBB} {C}:{V} xref marker: {marker}" )
            else: # there's no USFM markers at all in the xref —  presumably a caller and then straight text
                if rawXRef.startswith('+ ') or rawXRef.startswith('- '):
                    caller = rawXRef[0]
                    xrefText = rawXRef[2:].strip()
                else: # don't really know what it is — assume it's all just text
                    xrefText = rawXRef.strip()
                noteCursor.setPropertyValue( "CharStyleName", "Footnote Text" )
                xrefNote.insertString( noteCursor, xrefText,  False )
        # end of insertFormattedODFText.processCrossReference


        def processFigure( extraText, document, textCursor ) -> None:
            """
            Inserts the figure into the ODF document:
                the picture with its caption if we have the file,
                otherwise we just insert any caption as a footnote.

            NOTE: The parameter here already has the /fig and /fig* removed.
            """
            figure = figureFinder.getFigure( extraText )
            if figure.filepath:
                try: insertODFPicture( figure, document, textCursor )
                except Exception as err: # e.g., LibreOffice can't read the file
                    logger.error( f"toODF: Couldn't insert {figure.source!r} at {BBB} {C}:{V}: {type(err).__name__} {err}" )
                else:
                    if figure.captionLine:
                        document.Text.insertControlCharacter( textCursor, ODF_LINE_BREAK, False )
                        textCursor.setPropertyValue( "CharStyleName", 'Italic Text' )
                        document.Text.insertString( textCursor, figure.captionLine, False )
                        textCursor.setPropertyValue( "CharStyleName", defaultCharacterStyleName )
                    document.Text.insertControlCharacter( textCursor, ODF_LINE_BREAK, False )
                    return
            if figure.caption: processNote( 'fn', figure.getUSFMNote( C, V ), document, textCursor )
        # end of insertFormattedODFText.processFigure


        def handleTextSubsegment( textSegment ) -> None:
            """
            Insert a text segment, complete with the correct character styles if any.
            """
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter.toODF.handleTextSubsegment( {repr(textSegment)} ) for {BBB} {C}:{V}" )
            markerList = usfm_markers_py.get_marker_list_from_text( textSegment, include_initial_text=True )
            if markerList: # we found character formatting within the text
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, C, V, f"toODF.insertFormattedODFText: {repr(textSegment)} found {markerList}" )
                for marker, ixBS, nextSignificantChar, fullMarkerText, context, ixEnd, txt in markerList:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "loop", marker, ixBS, repr(nextSignificantChar), repr(fullMarkerText), context, ixEnd, repr(txt) )
                    if marker in charODFStyleDict and nextSignificantChar in (' ','+'): # it's an opening marker
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toODF: 3dc1", BBB, C, V, charODFStyleDict[marker], repr(txt) )
                        textCursor.setPropertyValue( "CharStyleName", charODFStyleDict[marker] )
                        document.Text.insertString( textCursor, txt, 0 )
                    elif marker == 'k' and nextSignificantChar in (' ','+'):
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toODF: 3dc2", BBB, C, V, repr(txt) )
                        textCursor.setPropertyValue( "CharStyleName", 'Main Entry Keyword' if BBB in ('GLS',) else 'Keyword Text' )
                        document.Text.insertString( textCursor, txt, 0 )
                    elif marker in charODFStyleDict and nextSignificantChar=='-': # it's a closing nesting marker
                        # NOTE: The context can be empty if the opening markers were before a note,
                        #   because the text is split into segments at the notes (as in OET-RV PHM)
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toODF: 3dc3", BBB, C, V, charODFStyleDict[marker], repr(txt) )
                        textCursor.setPropertyValue( "CharStyleName", charODFStyleDict.get( context[0], defaultCharacterStyleName ) if context else defaultCharacterStyleName )
                        document.Text.insertString( textCursor, txt, 0 )
                    elif marker is None or (marker in ('no','ta') and nextSignificantChar==' ') or not context:
                        # Normal text
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toODF: 3dc4", BBB, C, V, defaultCharacterStyleName, repr(txt) )
                        textCursor.setPropertyValue( "CharStyleName", defaultCharacterStyleName )
                        document.Text.insertString( textCursor, txt, 0 )
                    elif marker in ('ca','va',) and nextSignificantChar in (' ','+'): # it's an opening marker
                        csn = 'Alternative Chapter Number' if marker=='ca' else 'Alternative Verse Number'
                        try: textCursor.setPropertyValue( "CharStyleName", csn )
                        except IllegalArgumentException:
                            logger.critical( f"toODF: {csn!r} character style doesn't seem to exist" )
                        document.Text.insertString( textCursor, '('+txt+')', 0 )
                    elif marker in charODFStyleDict and not nextSignificantChar: # it's at the end of a line
                        assert not txt
                        logger.warning( f"toODF: ignored blank {marker} field at end of line in {BBB} {C}:{V}" )
                    elif marker == 'jmp' and nextSignificantChar in (' ','+'): # a link, e.g., \jmp Song 25|link-href="https://…"\jmp*
                        linkText, linkTarget = txt.split( ODF_LINK_SEPARATOR, 1 ) if ODF_LINK_SEPARATOR in txt else (txt, '')
                        textCursor.setPropertyValue( "CharStyleName", defaultCharacterStyleName )
                        if '://' in linkTarget: # Only external links (not internal ones like #GEN 1:1)
                            document.Text.insertString( textCursor, linkText, 0 )
                            textCursor.goLeft( len(linkText), True ) # Select the text that we just inserted
                            textCursor.setPropertyValue( "HyperLinkURL", linkTarget )
                            textCursor.collapseToEnd()
                        else: document.Text.insertString( textCursor, linkText, 0 )
                    elif marker in ODF_SUPERSCRIPT_MARKERS and nextSignificantChar in (' ','+'): # e.g., OET-LV Yō\sup ʼēl\sup*
                        textCursor.setPropertyValue( "CharStyleName", defaultCharacterStyleName )
                        insertODFSuperscript( document.Text, textCursor, txt.split( ODF_LINK_SEPARATOR, 1 )[0] )
                    elif marker in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers or (marker and marker.startswith('z')):
                        # Other character markers (e.g., \wh) that we don't have a style for: keep the text
                        textCursor.setPropertyValue( "CharStyleName", charODFStyleDict.get( context[-1], defaultCharacterStyleName ) if nextSignificantChar=='-' and context else defaultCharacterStyleName )
                        document.Text.insertString( textCursor, txt.split( ODF_LINK_SEPARATOR, 1 )[0], 0 )
                        if marker not in ODF_SUPERSCRIPT_MARKERS: # (closing superscript markers come here too)
                            unhandledMarkers.add( f"{marker} (char style)" )
                    else:
                        logger.critical( f"toODF: {BibleObject.abbreviation} lost text in {marker} field in {BBB} {C}:{V} {textSegment!r}" )
                        unhandledMarkers.add( f"{marker} (char)" )
                        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
            elif textSegment: # No character formatting here
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BibleWriter.toODF: 3dc5", BBB, C, V, repr(textSegment) )
                document.Text.insertString( textCursor, textSegment, 0 )
        # end of insertFormattedODFText.handleTextSubsegment

        def handleTextSegment( textSegment ) -> None:
            """
            Insert a text segment, complete with the correct character styles if any.
            """
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter.toODF.handleTextSegment( {repr(textSegment)} ) for {BBB} {C}:{V}" )
            if '//' in textSegment and ODF_MANUAL_LINE_BREAK_RE.search( textSegment ): # indicates a manual new line marker (but not in a URL like https://)
                subsegments = ODF_MANUAL_LINE_BREAK_RE.split( textSegment )
                for j,subsegment in enumerate( subsegments ):
                    if j: document.Text.insertControlCharacter( textCursor, ODF_LINE_BREAK, False )
                    handleTextSubsegment( subsegment )
            else: # no manual line breaks
                handleTextSubsegment( textSegment )
        # end of insertFormattedODFText.handleTextSegment

        # insertFormattedODFText main code
        if extras:
            haveUsefulExtras = False
            for extra in extras: # find any footnotes and cross-references
                extraType, extraIndex, extraText, cleanExtraText = extra
                # We don't care about str and vp fields here
                if extraType in ('fn','en','xr','fig',): haveUsefulExtras = True; break
            if haveUsefulExtras:
                lastIndex = 0
                for extra in extras: # find any footnotes and cross-references
                    extraType, extraIndex, extraText, cleanExtraText = extra
                    handleTextSegment( givenText[lastIndex:extraIndex] )
                    if extraType in ('fn','en',): processNote( extraType, extraText, document, textCursor )
                    elif extraType == 'xr': processCrossReference( extraText, document, textCursor )
                    elif extraType == 'fig': processFigure( extraText, document, textCursor )
                    elif extraType == 'str': pass # don't know how to encode this yet
                    elif extraType == 'sem': pass # don't know how to encode this yet
                    elif extraType == 'vp': pass # already handled by withPublishedVerseNumbers
                    elif extraType == 'ww': pass # don't know how to encode this yet
                    else:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toODF.insertFormattedODFText: Unexpected {extraType=}" )
                        handleTextSubsegment( f"--UNKNOWN {extraType} EXTRA--" )
                    lastIndex = extraIndex
                handleTextSegment( givenText[lastIndex:] )
            else: # no useful extras like footnotes, etc.
                handleTextSegment( givenText )
        else: # no extras at all like footnotes, etc.
            handleTextSegment( givenText )
    # end of createODFFiles.insertFormattedODFText


    # createODFBook saves the document at some of the chapter marks, so if LibreOffice locks up (or crashes)
    #   we're left with a partial (but loadable) file -- this records how far it got
    odfBookProgress = {}

    def addODFColumns( BBB:BookCode, filepath:str ) -> None:
        """
        Put the Bible text into two columns (after LibreOffice has finished with the file).

        If it fails, we still have a good file, but with only one column.
        """
        if not odfBookProgress.get( 'needsColumns' ): return # There weren't any chapters
        try:
            if not addODFColumnSection( filepath ):
                logger.error( f"toODF: Couldn't find the start of the {BBB} text to put it into two columns" )
        except (OSError, zipfile.BadZipFile, UnicodeDecodeError) as err:
            logger.error( f"toODF: Couldn't put {BBB} into two columns: {type(err).__name__} {err}" )
    # end of createODFFiles.addODFColumns


    def keepPartialODFFile( BBB:BookCode ) -> None:
        """
        Called after createODFBook failed or timed out.

        If a partial ODF file was saved, rename it to make it clear that it's incomplete,
            and remove any LibreOffice lock file.
        """
        filepath = odfBookProgress.get( 'filepath' )
        if not filepath or odfBookProgress.get( 'finished' ): return
        folderpath, filename = os.path.split( filepath )
        lockFilepath = os.path.join( folderpath, f'.~lock.{filename}#' )
        if os.path.exists( lockFilepath ):
            try: os.remove( lockFilepath )
            except OSError as err: logger.error( f"toODF: Couldn't remove {lockFilepath}: {err}" )
        savedThroughC = odfBookProgress.get( 'savedThroughC' )
        if savedThroughC is None or not os.path.exists( filepath ): return # Nothing was saved by this run
        if savedThroughC != '-1': addODFColumns( BBB, filepath )
        partialFilepath = f'{filepath[:-4]}.PARTIAL.odt' if filepath.endswith( '.odt' ) else f'{filepath}.PARTIAL'
        try:
            os.replace( filepath, partialFilepath )
            logger.warning( f"toODF: Kept partial {BBB} file (introduction only)" if savedThroughC=='-1' \
                else f"toODF: Kept partial {BBB} file (up to the end of chapter {savedThroughC}) as {os.path.basename(partialFilepath)}" )
        except OSError as err: logger.error( f"toODF: Couldn't rename partial {BBB} file {filepath}: {err}" )
    # end of createODFFiles.keepPartialODFFile


    def isMostlyRightToLeft( internalBibleBookData ) -> bool:
        """
        Returns True if most of the letters in the (first part of the) verse text are right-to-left ones (e.g., Hebrew or Arabic)
        """
        import unicodedata
        numRTL = numLTR = 0
        for entry in internalBibleBookData:
            if entry.getMarker() not in ('v~','p~'): continue
            for char in entry.getCleanText():
                direction = unicodedata.bidirectional( char )
                if direction in ('R','AL'): numRTL += 1
                elif direction == 'L': numLTR += 1
            if numRTL + numLTR > 5_000: break # That's enough to decide
        return numRTL > numLTR
    # end of createODFFiles.isMostlyRightToLeft

    def createODFBook( bookNum, BBB:BookCode, bookObject ) -> bool:
        """
        Returns a True/False result
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Creating ODF file for {BBB}…" )
        if BibleOrgSysGlobals.verbosityLevel > 1: # Very basic progress bar
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB}-{datetime.now().strftime('%H:%M')}…", end='', flush=True )
        internalBibleBookData = withPublishedVerseNumbers( bookObject._processedLines )

        # Create the blank document
        filename = f"{bookNum:02}-{BBB}_BOS-BibleWriter.odt"
        filepath = os.path.join( os.getcwd(), outputFolderpath, BibleOrgSysGlobals.makeSafeFilename( filename ) )
        odfBookProgress.clear(); odfBookProgress['filepath'] = filepath
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"Creating {filename!r}…" )
        document = frameDesktop.loadComponentFromURL( sourceURL, "_blank", 0, () )
        try: documentText = document.Text
        except AttributeError: # no Text? = no blank/outline ODF text available
            logger.critical( f"toODF: Cannot access blank ODF document for {BBB}" )
            return False # can't do anything here
        # Without these, LibreOffice gets slower and slower as the document grows,
        #   and locks up on big books, e.g., BSB Psalms (LibreOffice 26.2, Dec 2026)
        document.lockControllers() # Don't update any views while we insert text
        document.UndoManager.lock() # Don't keep undo information for every insertion
        initialTextCursor = documentText.createTextCursor()
        textCursor = initialTextCursor

        styleFamilies = document.StyleFamilies
        setupStyles( styleFamilies )
        if isMostlyRightToLeft( internalBibleBookData ):
            # Make the paragraphs (and pages) right-to-left
            #   (Hebrew text with footnotes in left-to-right paragraphs can send LibreOffice 26.2 into an endless layout loop,
            #       e.g., UHB JOS 1-12 and HOS 1-7)
            for styleFamilyName in ('ParagraphStyles','PageStyles'):
                styleFamily = styleFamilies.getByName( styleFamilyName )
                for styleName in styleFamily.getElementNames():
                    try: styleFamily.getByName( styleName ).setPropertyValue( 'WritingMode', ODF_RIGHT_TO_LEFT )
                    except Exception as err:
                        logger.warning( f"toODF: Couldn't make {styleFamilyName} {styleName!r} right-to-left: {type(err).__name__} {err}" )

        #pageStyles = styleFamilies.getByName( "PageStyles" )
        #defaultPageStyle = pageStyles.getByName( 'Default Style' )
        #headerText = defaultPageStyle.getPropertyValue( "HeaderText" )
        #headerCursor = headerText.createTextCursor()
        runningHeaderField = None
        if startWithTemplate:
            try: runningHeaderField = document.TextFieldMasters.getByName( "com.sun.star.text.FieldMaster.User.BookHeader" )
            except IllegalArgumentException: logger.critical( "toODF: Can't set up running header user text field" )
        else: logger.critical( "toODF: Don't know how to set up running header user text field programmatically yet" )

        lastSaveTime = monotonic()
        firstEverParagraphFlag = True
        def insertODFParagraph( BBB:BookCode, C:str, V:str, paragraphStyleName, text, extras:InternalBibleExtraList, document, textCursor, defaultCharacterStyleName ) -> None:
            """
            Given some text and the paragraph stylename (and the default character stylename)
                start a new paragraph and insert the text.
            """
            nonlocal firstEverParagraphFlag
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toODF.insertODFParagraph( {BBB} {C}:{V}, {repr(paragraphStyleName)}, {repr(text)} …)" )
            if not firstEverParagraphFlag: # Don't want a blank paragraph at the start of the document
                document.Text.insertControlCharacter( textCursor, ODF_PARAGRAPH_BREAK, False )
            try: textCursor.setPropertyValue( 'ParaStyleName', paragraphStyleName )
            except IllegalArgumentException:
                logger.critical( f"toODF: {paragraphStyleName!r} paragraph style doesn't seem to exist" )
            if adjText or extras:
                insertFormattedODFText( BBB, C, V, text, extras, document, textCursor, defaultCharacterStyleName )
            firstEverParagraphFlag = False
        # end of insertODFParagraph


        # Main code for createODFBook
        try: headerField = bookObject.longTOCName
        except AttributeError: headerField = bookObject.assumedBookName
        startingNewParagraphFlag = True
        inTextParagraph = False
        lastMarker = gotVP = gotChapterText = None
        C, V = '-1', '-1' # So first/id line starts at -1:0
        for entry in internalBibleBookData:
            marker, adjText, extras = entry.getMarker(), entry.getAdjustedText(), entry.getExtras()
            if adjText and '\\jmp ' in adjText: # Keep the link targets (which would otherwise be removed with the other attributes)
                def keepLinkTarget( match:re.Match ) -> str:
                    attributes = match.group(2)
                    if '=' in attributes:
                        hrefMatch = re.search( r'link-href="([^"]+)"', attributes )
                        target = hrefMatch.group(1) if hrefMatch else ''
                    else: target = attributes.strip().strip('"') # The default attribute is link-href
                    return f'\\jmp {match.group(1)}{ODF_LINK_SEPARATOR+target if target else ""}\\jmp*'
                adjText = ODF_JMP_RE.sub( keepLinkTarget, adjText )
            adjText, extras = removeMilestonesAndAttributes( adjText, extras )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "toODF:", bookNum, BBB, C, V, marker, repr(adjText) )
            if '¬' in marker or marker in BOS_CUSTOM_NESTING_MARKERS or marker=='v=':
                continue # Just ignore added markers — not needed here
            if marker in USFM_PRECHAPTER_MARKERS:
                if BibleObject.doExtraChecking:
                    assert C=='-1' or marker=='rem' or marker.startswith('mte')
                V = advancePrechapterV( V )

            if marker in OFTEN_IGNORED_USFM_HEADER_MARKERS or marker in ('ie',): # Just ignore these lines
                ignoredMarkers.add( marker )
            elif marker == 'c':
                if C == '-1' or monotonic() - lastSaveTime > ODF_SECONDS_BETWEEN_PARTIAL_SAVES:
                    document.storeAsURL( f'file://{filepath}', () ) # Save a partial copy of the file in case LibreOffice locks up later
                    odfBookProgress['savedThroughC'] = C # The previous chapter ('-1' means only the introduction)
                    lastSaveTime = monotonic()
                if C == '-1' and runningHeaderField:
                    runningHeaderField.setPropertyValue( 'Content', headerField )
                C, V = adjText, '0'
                if C == '1': # It's the beginning of the actual Bible text — which will go into a two-column section
                    #document.storeAsURL( f'file://{filepath}', () ) # Save a preliminary copy of the file

                    if not firstEverParagraphFlag: # leave a space between the introduction and the chapter text
                        documentText.insertControlCharacter( textCursor, ODF_PARAGRAPH_BREAK, False )
                        textCursor.setPropertyValue( 'ParaStyleName', 'Blank Line Paragraph' )
                        documentText.insertControlCharacter( textCursor, ODF_PARAGRAPH_BREAK, False )

                    # Mark where the Bible text starts
                    # NOTE: LibreOffice can crash if we make a (two-column) section here, so that's done after the file is saved
                    bookmark = document.createInstance( 'com.sun.star.text.Bookmark' )
                    bookmark.setName( ODF_BIBLE_TEXT_NAME )
                    documentText.insertTextContent( textCursor, bookmark, False )
                    odfBookProgress['needsColumns'] = True

                    startingNewParagraphFlag = firstEverParagraphFlag = True
                # Put in our running header — WHY DOESN'T THIS WORK PROPERLY IN LIBREOFFICE???
                #runningHeaderField.setPropertyValue( "Content", f"{headerField} {C}" )
            elif marker == 'c#':
                if not inTextParagraph: # Not all translations have paragraph markers
                    documentText.insertControlCharacter( textCursor, ODF_PARAGRAPH_BREAK, False )
                    textCursor.setPropertyValue( 'ParaStyleName', "Prose Paragraph" )
                    inTextParagraph = startingNewParagraphFlag = True
                textCursor.setPropertyValue( "CharStyleName", "Chapter Number" )
                documentText.insertString( textCursor, C, False )
                textCursor.setPropertyValue( "CharStyleName", "Chapter Number Postspace" )
                documentText.insertString( textCursor, " ", False )
                if gotChapterText: # e.g., an alternate chapter number like \ca 4\ca* (UHB JOL 3)
                    insertFormattedODFText( BBB, C, V, *gotChapterText, document, textCursor, DEFAULT_ODF_CHARACTER_STYLE_NAME )
                    documentText.insertString( textCursor, " ", False )
                    gotChapterText = None
                textCursor.setPropertyValue( "CharStyleName", "Verse Text" )
            elif marker == 'c~': # Text after the chapter number, e.g., \ca 4\ca* -- put it after the printed chapter number (at c#)
                if adjText or extras: gotChapterText = (adjText, extras)
            elif marker == 'vp#': # This precedes a v field and has the verse number to be printed
                gotVP = adjText # Just remember it for now
            elif marker == 'v':
                V = adjText
                if gotVP: # this is the verse number to be published
                    adjText = gotVP
                    gotVP = None
                if not inTextParagraph: # Not all translations have paragraph markers
                #if lastMarker == 's1': # hack for OEB which has some empty s fields immediately followed by v fields
                    documentText.insertControlCharacter( textCursor, ODF_PARAGRAPH_BREAK, False )
                    textCursor.setPropertyValue( 'ParaStyleName', 'Prose Paragraph' )
                    inTextParagraph = startingNewParagraphFlag = True
                if V != '1':
                    if not startingNewParagraphFlag:
                        textCursor.setPropertyValue( 'CharStyleName', 'Verse Number Prespace' )
                        documentText.insertString( textCursor, ' ', False )
                    textCursor.setPropertyValue( 'CharStyleName', 'Verse Number' )
                    documentText.insertString( textCursor, adjText, False )
                    textCursor.setPropertyValue( 'CharStyleName', 'Verse Number Postspace' )
                    documentText.insertString( textCursor, ' ', False )
                    textCursor.setPropertyValue( 'CharStyleName', 'Verse Text' )
                    startingNewParagraphFlag = False

            elif marker in titleODFStyleDict:
                styleName = titleODFStyleDict[marker]
                insertODFParagraph( BBB, C, V, styleName, adjText, extras, document, textCursor, DEFAULT_ODF_CHARACTER_STYLE_NAME )
            elif marker in ('ms1','ms2','ms3','periph'): # The title of a peripheral division (e.g., Preface) is a major heading
                styleName = f"Major Section Heading {1 if marker=='periph' else marker[-1]}"
                insertODFParagraph( BBB, C, V, styleName, adjText, extras, document, textCursor, DEFAULT_ODF_CHARACTER_STYLE_NAME ) # Not the paragraph style name, which isn't a character style
                inTextParagraph = False
            elif marker in ipODFStyleDict:
                styleName = ipODFStyleDict[marker]
                insertODFParagraph( BBB, C, V, styleName, adjText, extras, document, textCursor, DEFAULT_ODF_CHARACTER_STYLE_NAME )
            elif marker in ('s1','s2','s3','s4', 'is1','is2', 'qa'):
                if adjText or extras: #OEB has blank s fields
                    if marker=='qa': styleName = 'Acrostic Heading'
                    else:
                        styleName = 'Introduction ' if marker[0]=='i' else ''
                        styleName += f'Section Heading {marker[-1]}'
                    insertODFParagraph( BBB, C, V, styleName, adjText, extras, document, textCursor, DEFAULT_ODF_CHARACTER_STYLE_NAME ) # Not the paragraph style name, which isn't a character style
                inTextParagraph = False
            elif marker in ('r','sr','mr',):
                if marker == 'r': styleName = 'Section CrossReference'
                elif marker == 'sr': styleName = 'Section Reference Range'
                elif marker == 'mr': styleName = 'Major Section Reference Range'
                insertODFParagraph( BBB, C, V, styleName, adjText, extras, document, textCursor, DEFAULT_ODF_CHARACTER_STYLE_NAME )
                inTextParagraph = False
            elif marker in miscODFStyleDict: # things like d, sp, cl that have text
                styleName = miscODFStyleDict[marker]
                insertODFParagraph( BBB, C, V, styleName, adjText, extras, document, textCursor, DEFAULT_ODF_CHARACTER_STYLE_NAME )
                inTextParagraph = False
            elif marker in pqODFStyleDict: # things like p, q1 that don't have text
                startingNewParagraphFlag = True
                styleName = pqODFStyleDict[marker]
                insertODFParagraph( BBB, C, V, styleName, adjText, extras, document, textCursor, DEFAULT_ODF_CHARACTER_STYLE_NAME )
                inTextParagraph = True
            elif marker in ('li1','li2','li3','li4', 'ili1','ili2'):
                styleName = "Introduction " if marker[0]=='i' else ""
                styleName += f"List Item {marker[-1]}"
                insertODFParagraph( BBB, C, V, styleName, adjText, extras, document, textCursor, DEFAULT_ODF_CHARACTER_STYLE_NAME )
            elif marker == 'tr': # Put each table row in its own paragraph with tabs between the cells (and a space, in case the text ends right at a tab stop)
                # (Verses can start inside a cell, and LibreOffice can be fragile, so we don't try to make real tables)
                inIntroduction = C == '-1'
                if '\\t' in adjText: adjText, extras = replaceTableCellMarkers( adjText, extras, ' \t' )
                insertODFParagraph( BBB, C, V, 'Introduction Flush Left Paragraph' if inIntroduction else 'Flush Left Paragraph',
                                                adjText, extras, document, textCursor, DEFAULT_ODF_CHARACTER_STYLE_NAME )
                startingNewParagraphFlag = not adjText or adjText[-1]=='\t' # A following verse number doesn't need a space before it
                inTextParagraph = not inIntroduction
            elif marker in ('v~','XXXp~',):
                if BibleObject.doExtraChecking: assert inTextParagraph
                if '\\t' in adjText: # The rest of the cells if the verse started inside a table row
                    adjText, extras = replaceTableCellMarkers( adjText, extras, ' \t', startsRow=False )
                if adjText or extras:
                    insertFormattedODFText( BBB, C, V, adjText, extras, document, textCursor, DEFAULT_ODF_CHARACTER_STYLE_NAME )
                startingNewParagraphFlag = False
            elif marker in ( 'b', 'ib', ):
                if BibleObject.doExtraChecking: assert not adjText and not extras
                documentText.insertControlCharacter( textCursor, ODF_PARAGRAPH_BREAK, False )
                textCursor.setPropertyValue( 'ParaStyleName', 'Blank Line Paragraph' if marker=='b' else 'Introduction Blank Line Paragraph' )
            elif marker == 'nb': # no-break with previous paragraph — I don't think we have to do anything here
                if BibleObject.doExtraChecking: assert not adjText and not extras
                ignoredMarkers.add( marker )
            elif marker in ('cp',): # We can safely ignore these markers for the ODF export
                ignoredMarkers.add( marker )
            else:
                if adjText:
                    logger.error( f"toODF: {BibleObject.abbreviation} lost text in {marker} field in {BBB} {C}:{V} {adjText!r}" )
                    #if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                if extras:
                    logger.error( f"toODF: {BibleObject.abbreviation} lost extras in {marker} field in {BBB} {C}:{V}" )
                    #if BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                unhandledMarkers.add( marker )
            lastMarker = marker

        # Save the created document
        document.UndoManager.unlock()
        document.unlockControllers()
        document.storeAsURL( f'file://{filepath}', () )
        odfBookProgress['finished'] = True
        document.dispose() # Close the document (even though it might be a headless server anyway)
        addODFColumns( BBB, filepath )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"Finished {BBB}" )
        return True
    # end of createODFFiles.createODFBook


    # Main code (continued) for toODF()
    # Create and save the ODF files
    createCount = 0
    failedBooks, numConsecutiveConnectionFailures = [], 0
    for j, (BBB,bookObject) in enumerate( BibleObject.books.items() ):
        #if createODFBook( j, BBB, bookObject ):
            #createCount += 1

        if restartLOSMForEachBook:
            if isServiceManagerRunning(): killLibreOfficeServiceManager() # Seems safer to always do this
            #assert not isServiceManagerRunning() # could be running in another user
            startLibreOfficeServiceManager()
            weStartedLibreOffice = True

            # Set-up LibreOffice
            try:
                componentContext = connectToLibreOffice()
                serviceManager = componentContext.ServiceManager
                frameDesktop = serviceManager.createInstanceWithContext( "com.sun.star.frame.Desktop", componentContext )
            except Exception as err: # Don't let this one book stop all of the others
                failedBooks.append( BBB )
                numConsecutiveConnectionFailures += 1
                logger.critical( f"BibleWriter.toODF: Oops, couldn't connect to LibreOffice for {BBB}: {type(err).__name__} {err}" )
                killLibreOfficeServiceManager()
                if numConsecutiveConnectionFailures >= 2: # It's not going to work
                    logger.critical( "BibleWriter.toODF: Aborting because we can't connect to LibreOffice" )
                    failedBooks.extend( list( BibleObject.books )[j+1:] )
                    break
                continue
            numConsecutiveConnectionFailures = 0
            #model = frameDesktop.getCurrentComponent()

            # Locate our empty template file (with all the styles there already) that we'll start from
            templateFilepath = os.path.join( os.getcwd(), defaultControlFolderpath, "BibleBook.ott" )
            sourceURL = f"file://{templateFilepath}" if startWithTemplate else "private:factory/swriter"

        if BibleOrgSysGlobals.alreadyMultiprocessing or 'win' in sys.platform: # SIGALRM doesn't work
            try:
                if createODFBook( j, BBB, bookObject ):
                    createCount += 1
            except Exception as err:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE,
                        f'BibleWriter.toODF: Unexpected {err} with {BBB}: {traceback.format_exc()})' )
                failedBooks.append( BBB )
                logger.error( f"toODF: Oops, creating {BBB} failed with {err}!" )
                killLibreOfficeServiceManager()
                keepPartialODFFile( BBB )
                break
        else: # *nix system hopefully
            if 0: # Signal doesn't time out when LOSM locks up :-(
                timeoutSeconds = max( 20, len(bookObject._processedLines)//40 ) # But depends on footnotes, etc. as well
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Timeout for {BBB} is {timeoutSeconds}s" )
                class ODFTimeoutException( Exception ): pass
                def TimeoutHandler( signum, frame ) -> None:
                    logger.critical( f"createODFBook( {BBB} ) went too long!" )
                    raise ODFTimeoutException( f"ODF writer timed out on {BBB}" )
                # end of TimeoutHandler
                signal.signal( signal.SIGALRM, TimeoutHandler )
                signal.alarm( timeoutSeconds )
                try:
                    if createODFBook( j, BBB, bookObject ):
                        createCount += 1
                    signal.alarm( 0 ) # Disable timeout
                except ODFTimeoutException as err:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter.toODF {BBB} Timeout error:", sys.exc_info()[0], err)
                    failedBooks.append( BBB )
                    logger.critical( f"BibleWriter.toODF: Oops, {BBB} timed out. {'Aborting!' if not restartLOSMForEachBook else 'Continuing with remaining books.'}" )
                    killLibreOfficeServiceManager() # Shut down the locked-up  process
                    keepPartialODFFile( BBB )
                    if not restartLOSMForEachBook: break # No real point in continuing with locked-up system
            else: # try something else # NOTE: Linux-only code!!!
                # NOTE: This shell script is looked for in the current working directory,
                #   then in the BibleOrgSys folder (above this module's folder)
                timeoutFilepath = None
                for possibleTimeoutFilepath in ( Path( 'BOS_LOSM_Timeout.sh' ).resolve(),
                                                 Path( __file__ ).resolve().parent.parent.parent.joinpath( 'BOS_LOSM_Timeout.sh' ) ):
                    if possibleTimeoutFilepath.is_file() and os.access( possibleTimeoutFilepath, os.X_OK ):
                        timeoutFilepath = possibleTimeoutFilepath; break
                else:
                    logger.warning( "toODF: Can't find BOS_LOSM_Timeout.sh so there's no timeout if LibreOffice locks up" )
                if timeoutFilepath:
                    # Books with long verses (like the OET-LV) take longer than their number of lines suggests
                    numCharacters = sum( len(entry.getAdjustedText() or '') + sum( len(extra.getText()) for extra in (entry.getExtras() or []) )
                                            for entry in bookObject._processedLines )
                    timeoutSeconds = max( ODF_TIMEOUT_MINIMUM_SECONDS, len(bookObject._processedLines) // ODF_TIMEOUT_LINES_PER_SECOND,
                                            numCharacters // ODF_TIMEOUT_CHARACTERS_PER_SECOND )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  toODF: Timeout for {BBB} ({len(bookObject._processedLines):,} lines, {numCharacters:,} characters) is {timeoutSeconds}s" )
                    # Waits for the timeout then kills (in its own process group so that we can stop its sleep as well)
                    proc = subprocess.Popen( [str(timeoutFilepath), str(timeoutSeconds)], start_new_session=True )
                    try:
                        if createODFBook( j, BBB, bookObject ):
                            createCount += 1
                    except KeyboardInterrupt:
                        killLibreOfficeServiceManager() # Shut down the locked-up  process
                        raise KeyboardInterrupt
                    except Exception as err: # BibleWriter.DisposedException (where does BibleWriter.com.sun.star.lang.DisposedException come from???)
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWriter.toODF {BBB} error: {type(err).__name__} {err}" )
                        failedBooks.append( BBB )
                        logger.critical( f"BibleWriter.toODF: Oops, {BBB} failed (or timed out) with {type(err).__name__} {err}. {'Aborting!' if not restartLOSMForEachBook else 'Continuing with remaining books.'}" )
                        killLibreOfficeServiceManager() # Shut down the locked-up  process
                        keepPartialODFFile( BBB )
                        if not restartLOSMForEachBook: break # No real point in continuing with locked-up system
                    finally: # Always stop the timeout (else it might kill the LO ServiceManager while it's doing a later book)
                        try: os.killpg( proc.pid, signal.SIGTERM )
                        except ProcessLookupError: pass # It had already finished
                        proc.wait()
                else:
                    if createODFBook( j, BBB, bookObject ):
                        createCount += 1

    if weStartedLibreOffice and not BibleOrgSysGlobals.debugFlag: # Now kill our LibreOffice server
        killLibreOfficeServiceManager()

    figureFinder.reportMissing()
    if ignoredMarkers:
        logger.info( f"toODF: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Ignored toODF markers were {ignoredMarkers}" )
    if unhandledMarkers:
        logger.warning( f"toODF: Unhandled markers were {unhandledMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "  " + f"WARNING: Unhandled toODF markers were {unhandledMarkers}" )

    # Now create a zipped collection
    if createCount > 0:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping ODF files…" )
        zf = zipfile.ZipFile( os.path.join( outputFolderpath, 'AllODFFiles.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
        for filename in os.listdir( outputFolderpath ):
            if not filename.endswith( '.zip' ):
                filepath = os.path.join( outputFolderpath, filename )
                zf.write( filepath, filename ) # Save in the archive without the path
        zf.close()

        if failedBooks:
            msg = f"  BibleWriter.toODF finished with {createCount} file(s) but {len(failedBooks)} book(s) failed: {' '.join(failedBooks)} ({datetime.now().strftime('%H:%M')})"
            logger.error( msg )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, msg )
            return False
        msg = f"  BibleWriter.toODF finished successfully ({createCount} files) at {datetime.now().strftime('%H:%M')}"
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1 or BibleOrgSysGlobals.maxProcesses > 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, msg )
        return True
    # else
    logger.critical( f"BibleWriter.toODF produced no files! (failed books: {' '.join(failedBooks) if failedBooks else 'none'})" )
    return False
# end of ODFBible.createODFFiles
