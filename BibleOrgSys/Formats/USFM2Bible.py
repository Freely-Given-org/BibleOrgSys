#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# USFM2Bible.py
#
# Module handling compilations of USFM2 Bible books
#
# Copyright (C) 2010-2027 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating complete or partial USFM2 Bibles,
    i.e., folders of USFM files where no file declares \\usfm 3.

The loading is done by USFMBible (using USFM2BibleBook for each book).

NOTE: If it has a .SSF file, then it should be considered a PTX7Bible.
    Or if it has a Settings.XML file, then it should be considered a PTX8Bible.

Restored in Dec 2026 after the original module was removed (May 2026)
    because there are still many USFM2 Bibles around.
"""
from pathlib import Path
import logging
import os
import re
import tarfile
import zipfile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Formats.USFMBible import USFMBible, checkUSFMFolders
from BibleOrgSys.Formats.USFM2BibleBook import USFM2BibleBook
from BibleOrgSys.BibleWriter import PROGRAM_VERSION as BW_PROGRAM_VERSION
from BibleOrgSys.Internals.InlineMarkup import getFigureFields, removeMilestonesAndAttributes, getSourceMarker
from BibleOrgSys.Internals.InternalBibleBook import BOS_CUSTOM_NESTING_MARKERS
from BibleOrgSys.Misc.NoisyReplaceFunctions import noisyRegExDeleteAll
import bos_books_codes_py
import usfm_markers_py


LAST_MODIFIED_DATE = '2026-12-30' # by Claude for RJH
SHORT_PROGRAM_NAME = "USFM2Bible"
PROGRAM_NAME = "USFM2 Bible handler"
PROGRAM_VERSION = '0.93'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False

logger = logging.getLogger( SHORT_PROGRAM_NAME )



def USFM2BibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False, discountSSF:bool=True ) -> 'bool | USFM2Bible | int | None':
    """
    Given a folder, search for USFM2 Bible files or folders in the folder and in the next level down.
    (Folders with a \\usfm 3 declaration are handled by USFMBibleFileCheck.)

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one USFM2 Bible is found,
        returns the loaded USFM2Bible object.

    if discountSSF is set, finding a SSF file prevents a True result.
    """
    return checkUSFMFolders( 'USFM2BibleFileCheck', USFM2Bible, False,
                    givenFolderName, strictCheck, autoLoad, autoLoadBooks, discountSSF )
# end of USFM2BibleFileCheck



class USFM2Bible( USFMBible ):
    """
    Class to load and manipulate USFM2 Bibles.
    """
    bookClass = USFM2BibleBook # The class used to load each book

    def __init__( self, sourceFolder, givenName:str|None=None, givenAbbreviation:str|None=None, encoding:str|None=None, *, versification=None ) -> None:
        """
        Create the internal USFM2 Bible object.

        Note that sourceFolder can be None if we don't know that yet.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USFM2Bible.__init__( '{sourceFolder}', gN='{givenName}', gA='{givenAbbreviation}', e='{encoding}' )" )
        super().__init__( sourceFolder, givenName, givenAbbreviation, encoding, versification=versification )
        self.objectNameString = 'USFM2 Bible object'
        self.objectTypeString = 'USFM2'
    # end of USFM2Bible.__init__
# end of class USFM2Bible



USFM3_CHARACTER_MARKER_RE = re.compile( r'\\(\+?)(wl|pl|ta|rb|jmp|ref)( |\*)' ) # Not in USFM2
USFM_FIGURE_RE = re.compile( r'\\fig (.*?)\\fig\*' )


def createUSFM2Files( BibleObject, outputFolderpath:Path, removeVerseBridges:bool=False ) -> bool:
    """
    Adjust the pseudo USFM and write the USFM2 files.

    NOTE: We use utf-8 encoding and Windows \r\n line endings for writing USFM files.

    Called by BibleWriter.toUSFM2 (which does the set-up).
    """
    includeEmptyVersesFlag = True

    #if not controlDict: controlDict = {}; ControlFiles.readControlFile( 'ControlFiles', "To_XXX_controls.txt", controlDict )
    #assert controlDict and isinstance( controlDict, dict )

    ignoredMarkers = set()

    # Adjust the extracted outputs
    for BBB,bookObject in BibleObject.books.items():
        internalBibleBookData = bookObject._processedLines
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\ninternalBibleBookData", internalBibleBookData[:50] ); assert False, "We want to stop here"
        USFMAbbreviation = bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB )
        USFMNumber = bos_books_codes_py.bos_book_code_to_usfm_num_str( BBB )

        if includeEmptyVersesFlag:
            try:
                verseList = BibleObject.genericBOS.getNumVersesList( BBB )
                numC, numV = len(verseList), verseList[0]
            except KeyError:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSFM2: {BibleObject.getAName()} {BibleObject.genericBOS.getOrganisationalSystemName()} has no verse data for {BBB}" )
                if BibleObject.doExtraChecking:
                    assert BBB in ('FRT','BAK','GLS','XXA','XXB','XXC','XXD','XXE','XXF')
                numC = numV = 0

        bookUSFM = ''
        # Prepend any important missing (header/title) fields
        if internalBibleBookData.contains( 'id', 1 ) is None:
            bookUSFM += f'\\id {USFMAbbreviation.upper()} — BibleOrgSys USFM2 export v{BW_PROGRAM_VERSION}'
            if internalBibleBookData.contains( 'h', 8 ) is None:
                try:
                    h = BibleObject.suppliedMetadata['File'][BBB+'ShortName']
                    if h: bookUSFM += f'\n\\h {h}'
                except (KeyError,TypeError): pass # ok, we've got nothing to add
            if internalBibleBookData.contains( 'mt1', 12 ) is None:
                try:
                    mt = BibleObject.suppliedMetadata['File'][BBB+'LongName']
                    if mt: bookUSFM += f'\n\\mt1 {mt}'
                except (KeyError,TypeError): pass # ok, we've got nothing to add
        inField = None
        vBridgeStartInt = vBridgeEndInt = None # For printing missing (bridged) verse numbers
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Adjusting USFM2 output…" )
        for processedBibleEntry in internalBibleBookData:
            pseudoMarker, fullText = processedBibleEntry.getMarker(), processedBibleEntry.getFullText()
            fullText, _ = removeMilestonesAndAttributes( fullText, keepCustomMarkers=True ) # USFM2 doesn't have them
            if '\\fig ' in fullText: fullText = USFM_FIGURE_RE.sub( lambda match: f"\\fig {'|'.join( getFigureFields( match.group(1) ) )}\\fig*", fullText )
            fullText = USFM3_CHARACTER_MARKER_RE.sub( lambda match: f'\\{match.group(1)}tl{match.group(3)}' if match.group(2)=='wl' else '', fullText ) # or these either
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, pseudoMarker, repr(fullText) )
            #if (not bookUSFM) and pseudoMarker!='id': # We need to create an initial id line
                #bookUSFM += f'\\id {USFMAbbreviation.upper()} — BibleOrgSys USFM2 export v{BW_PROGRAM_VERSION}'
            if '¬' in pseudoMarker or pseudoMarker in BOS_CUSTOM_NESTING_MARKERS or pseudoMarker=='v=' \
            or (pseudoMarker=='iot' and processedBibleEntry.isAdded()):
                continue # Just ignore added markers — not needed here
            if pseudoMarker in ('c#','vp#',):
                ignoredMarkers.add( pseudoMarker )
                continue
            #fullText = cleanText # (temp)
            #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"toUSFM: pseudoMarker = {pseudoMarker!r} fullText = {fullText!r}" )
            if removeVerseBridges and pseudoMarker in ('v','c',):
                if vBridgeStartInt and vBridgeEndInt:
                    for vNum in range( vBridgeStartInt+1, vBridgeEndInt+1 ): # Fill in missing verse numbers
                        bookUSFM += f'\n\\v {vNum}'
                vBridgeStartInt = vBridgeEndInt = None

            if pseudoMarker in ('v','f','fr','x','xo',): # These fields should always end with a space but the processing will have removed them
                #if BibleObject.doExtraChecking: assert fullText
                if pseudoMarker=='v' and removeVerseBridges:
                    vString = fullText
                    for bridgeChar in ('-', '–', '—'): # hyphen, endash, emdash
                        ix = vString.find( bridgeChar )
                        if ix != -1:
                            fullText = vString[:ix] # Remove verse bridges
                            vEnd = vString[ix+1:]
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB, repr(fullText), repr(vEnd) )
                            try: vBridgeStartInt, vBridgeEndInt = int( fullText ), int( vEnd )
                            except ValueError:
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSFM2: bridge doesn't seem to be integers in {BBB} {vString!r}" )
                                vBridgeStartInt = vBridgeEndInt = None # One of them isn't an integer
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' ', BBB, repr(vBridgeStartInt), repr(vBridgeEndInt) )
                            break
                if fullText and fullText[-1]!=' ': fullText += ' ' # Append a space since it didn't have one
            elif pseudoMarker[-1]=='~' or usfm_markers_py.is_newline_marker(pseudoMarker): # Have a continuation field
                if inField is not None:
                    bookUSFM += f'\\{inField}*' # Do a close marker for footnotes and cross-references
                    inField = None

            if pseudoMarker[-1] == '~':
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"psMarker ends with squiggle: {pseudoMarker!r}={fullText!r}" )
                if BibleObject.doExtraChecking: assert pseudoMarker[:-1] in ('v','p','c')
                bookUSFM += (' ' if bookUSFM and bookUSFM[-1]!=' ' else '') + fullText
            else: # not a continuation marker
                adjValue = fullText
                #if pseudoMarker in ('it','bk','ca','nd',): # Character markers to be closed — had to remove ft and xt from this list for complex footnotes with f fr fq ft fq ft f*
                if pseudoMarker in BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers: # Character markers to be closed
                    #if (bookUSFM[-2]=='\\' or bookUSFM[-3]=='\\') and bookUSFM[-1]!=' ':
                    if bookUSFM[-1] != ' ':
                        bookUSFM += ' ' # Separate markers by a space e.g., \p\bk Revelation
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"toUSFM2: Added space to {bookUSFM[-2]!r} before {pseudoMarker!r}" )
                    adjValue += f'\\{pseudoMarker}*' # Do a close marker
                elif pseudoMarker in ('f','x',): inField = pseudoMarker # Remember these so we can close them later
                elif pseudoMarker in ('fr','fq','ft','xo',): bookUSFM += ' ' # These go on the same line just separated by spaces and don't get closed
                elif bookUSFM: bookUSFM += '\n' # paragraph markers go on a new line
                outputMarker = getSourceMarker( processedBibleEntry ) # e.g., s that was processed as s1
                if outputMarker == 'mi1': outputMarker = 'mi' # Same meaning, but mi only became numberable in USFM 3.1
                if not fullText: bookUSFM += f'\\{outputMarker}'
                else: bookUSFM += f'\\{outputMarker} {adjValue}'
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, pseudoMarker, bookUSFM[-200:] )

        # Adjust the bookUSFM output
        bookUSFM = noisyRegExDeleteAll( bookUSFM, '\\\\str .+?\\\\str\\*' )
        if BibleObject.doExtraChecking:
            assert '\\str' not in bookUSFM
            assert '&quot;' not in bookUSFM
            assert '&amp;' not in bookUSFM
            assert '&lt;' not in bookUSFM and '&gt;' not in bookUSFM

        # Write the bookUSFM output
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nUSFM", bookUSFM[:3000] )
        filename = f"{USFMNumber or ''}{USFMAbbreviation.upper()}BibleWriter.usfm" # This seems to be the undocumented standard filename format even though it's so ugly with digits running into each other, e.g., 102SA…
        #if not os.path.exists( USFMOutputFolder ): os.makedirs( USFMOutputFolder )
        filepath = os.path.join( outputFolderpath, BibleOrgSysGlobals.makeSafeFilename( filename ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f'  toUSFM2: Writing {filepath!r}…' )
        with open( filepath, 'wt', newline='\r\n', encoding='utf-8' ) as myFile: # Use Windows newline endings for bookUSFM
            myFile.write( bookUSFM )

    if ignoredMarkers:
        logger.info( f"toUSFM: Ignored markers were {ignoredMarkers}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  WARNING: Ignored toUSFM2 markers were {ignoredMarkers}" )

    # Now create a zipped collection
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  Zipping USFM2 files…" )
    zf = zipfile.ZipFile( os.path.join( outputFolderpath, 'AllUSFM2Files.zip' ), 'w', compression=zipfile.ZIP_DEFLATED )
    for filename in os.listdir( outputFolderpath ):
        if not filename.endswith( '.zip' ):
            filepath = os.path.join( outputFolderpath, filename )
            zf.write( filepath, filename ) # Save in the archive without the path
    zf.close()
    # Now create the gzipped file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  GZipping USFM2 files…" )
    tar = tarfile.open( os.path.join( outputFolderpath, 'AllUSFM2Files.gzip' ), 'w:gz' )
    for filename in os.listdir( outputFolderpath ):
        if filename.endswith( '.usfm' ):
            filepath = os.path.join( outputFolderpath, filename )
            tar.add( filepath, arcname=filename, recursive=False )
    tar.close()
    # Now create the bz2 file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
        vPrint( 'Info', DEBUGGING_THIS_MODULE, "  BZipping USFM2 files…" )
    tar = tarfile.open( os.path.join( outputFolderpath, 'AllUSFM2Files.bz2' ), 'w:bz2' )
    for filename in os.listdir( outputFolderpath ):
        if filename.endswith( '.usfm' ):
            filepath = os.path.join( outputFolderpath, filename )
            tar.add( filepath, arcname=filename, recursive=False )
    tar.close()

    if BibleOrgSysGlobals.maxProcesses > 1:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BibleWriter.toUSFM2 finished successfully." )
    return True
# end of USFM2Bible.createUSFM2Files


def briefDemo() -> None:
    """
    Demonstrate reading and checking some Bible databases.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/' )
    result1 = USFM2BibleFileCheck( testFolder )
    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"USFM2 TestA1 {result1}" )
    result2 = USFM2BibleFileCheck( testFolder, autoLoadBooks=True )
    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"USFM2 TestA2 {result2}" )
# end of USFM2Bible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    briefDemo()

    haiolaFolder = Path( '/srv/Bibles/USFM Bibles/Haiola USFM test versions/' )
    if haiolaFolder.is_dir():
        for testFolder in sorted( haiolaFolder.iterdir() )[:3]:
            result = USFM2BibleFileCheck( testFolder, autoLoadBooks=True )
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"USFM2 Haiola {testFolder.name}: {result}" )
# end of USFM2Bible.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of USFM2Bible.py
