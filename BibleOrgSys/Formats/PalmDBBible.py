#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# PalmDBBible.py
#
# Module handling PDB Bible files
#
# Copyright (C) 2013-2020 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module reading and loading PalmDB Bible files.

See documentation of the format here:
    http://yohan.es/bible-pdb/bible-plus-pdb-format/
e.g.,

    …

Limitations:
    …
"""
from pathlib import Path
import logging
import os
import struct
import multiprocessing
from binascii import hexlify
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.BookCode import BookCode


LAST_MODIFIED_DATE = '2026-10-06' # by RJH
SHORT_PROGRAM_NAME = "PDBBible"
PROGRAM_NAME = "PDB Bible format handler"
PROGRAM_VERSION = '0.67'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


filenameEndingsToAccept = ('.PDB',) # Must be UPPERCASE



def PalmDBBibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False ) -> 'bool | PalmDBBible | int | None':
    """
    Given a folder, search for PDB Bible files or folders in the folder and in the next level down.

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one PDB Bible is found,
        returns the loaded PalmDBBible object.
    """
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
        fnPrint( DEBUGGING_THIS_MODULE, f"PalmDBBibleFileCheck( {givenFolderName}, {strictCheck}, {autoLoad}, {autoLoadBooks} )" )
    if BibleOrgSysGlobals.debugFlag: assert givenFolderName and isinstance( givenFolderName, (str,Path) )
    if BibleOrgSysGlobals.debugFlag: assert autoLoad in (True,False,)

    # Check that the given folder is readable
    if not os.access( givenFolderName, os.R_OK ):
        logging.critical( f"PalmDBBibleFileCheck: Given {givenFolderName!r} folder is unreadable" )
        return False
    if not os.path.isdir( givenFolderName ):
        logging.critical( f"PalmDBBibleFileCheck: Given {givenFolderName!r} path is not a folder" )
        return False

    # Find all the files and folders in this folder
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
        vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f" PalmDBBibleFileCheck: Looking for files in given {givenFolderName}" )
    foundFolders, foundFiles = [], []
    for something in os.listdir( givenFolderName ):
        somepath = os.path.join( givenFolderName, something )
        if os.path.isdir( somepath ):
            if something in BibleOrgSysGlobals.COMMONLY_IGNORED_FOLDERS:
                continue # don't visit these directories
            foundFolders.append( something )
        elif os.path.isfile( somepath ):
            somethingUpper = something.upper()
            somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
            if somethingUpperExt in filenameEndingsToAccept:
                foundFiles.append( something )

    # See if there's an PalmDBBible project here in this given folder
    numFound = 0
    lastFilenameFound = None
    for thisFilename in sorted( foundFiles ):
        if thisFilename.endswith( '.PDB' ):
            #if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                #firstLine = BibleOrgSysGlobals.peekIntoFile( thisFilename, givenFolderName )
                #if not firstLine.startswith( "info\t"):
                    #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"PalmDBBible (unexpected) first line was {thisFilename!r} in {firstLine}" )
                    #continue
            lastFilenameFound = thisFilename
            numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "PalmDBBibleFileCheck got", numFound, givenFolderName, lastFilenameFound )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            uB = PalmDBBible( givenFolderName, lastFilenameFound[:-4] ) # Remove the end of the actual filename ".PDB"
            if autoLoadBooks: uB.load() # Load and process the file
            return uB
        return numFound

    # Look one level down
    numFound = 0
    foundProjects = []
    for thisFolderName in sorted( foundFolders ):
        tryFolderName = os.path.join( givenFolderName, thisFolderName+'/' )
        if not os.access( tryFolderName, os.R_OK ): # The subfolder is not readable
            logging.warning( f"PalmDBBibleFileCheck: {tryFolderName!r} subfolder is unreadable" )
            continue
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    PalmDBBibleFileCheck: Looking for files in {tryFolderName}" )
        foundSubfolders, foundSubfiles = [], []
        try:
            for something in os.listdir( tryFolderName ):
                somepath = os.path.join( givenFolderName, thisFolderName, something )
                if os.path.isdir( somepath ): foundSubfolders.append( something )
                elif os.path.isfile( somepath ):
                    somethingUpper = something.upper()
                    somethingUpperProper, somethingUpperExt = os.path.splitext( somethingUpper )
                    if somethingUpperExt in filenameEndingsToAccept:
                        foundSubfiles.append( something )
        except PermissionError: pass # can't read folder, e.g., system folder

        # See if there's an PalmDBBible project here in this folder
        for thisFilename in sorted( foundSubfiles ):
            if thisFilename.endswith( '.PDB' ):
                #if strictCheck or BibleOrgSysGlobals.strictCheckingFlag:
                    #firstLine = BibleOrgSysGlobals.peekIntoFile( thisFilename, tryFolderName )
                    #if not firstLine.startswith( "info\t"):
                        #dPrint( 'Info', DEBUGGING_THIS_MODULE, f"PalmDBBible (unexpected) first line was {thisFilename!r} in {firstLine}" ); assert False, "We want to stop here"
                        #continue
                foundProjects.append( (tryFolderName, thisFilename,) )
                lastFilenameFound = thisFilename
                numFound += 1
    if numFound:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "PalmDBBibleFileCheck foundProjects", numFound, foundProjects )
        if numFound == 1 and (autoLoad or autoLoadBooks):
            if BibleOrgSysGlobals.debugFlag: assert len(foundProjects) == 1
            uB = PalmDBBible( foundProjects[0][0], foundProjects[0][1][:-4] ) # Remove the end of the actual filename ".PDB"
            if autoLoadBooks: uB.load() # Load and process the file
            return uB
        return numFound
# end of PalmDBBibleFileCheck



class PalmDBBible( Bible ):
    """
    Class for reading, validating, and converting PalmDBBible files.
    """
    def __init__( self, sourceFolder, givenName, encoding:str='utf-8' ) -> None:
        """
        Constructor: just sets up the Bible object.
        """
         # Setup and initialise the base class first
        Bible.__init__( self )
        self.objectNameString = 'PDB Bible object'
        self.objectTypeString = 'PDB'

        # Now we can set our object variables
        self.sourceFolder, self.givenName, self.encoding = sourceFolder, givenName, encoding
        self.sourceFilepath =  os.path.join( self.sourceFolder, self.givenName+'.PDB' )
        if not os.access( self.sourceFilepath, os.R_OK ):
            self.sourceFilepath =  os.path.join( self.sourceFolder, self.givenName+'.pdb' )

        # Do a preliminary check on the readability of our file
        if not os.access( self.sourceFilepath, os.R_OK ):
            logging.critical( f"PalmDBBible: File {self.sourceFilepath!r} is unreadable" )

        self.name = self.givenName
        #if self.name is None:
            #pass
    # end of PalmDBBible.__init__


    def load( self ) -> None:
        """
        Load a single source file and load book elements.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading {self.sourceFilepath}…" )
        loadErrors:list[str] = []
        mainDBIndex = []


        def readRecord( recordNumber, thisFile ):
            """
            Uses mainDBIndex to read in the specified PalmDB record.
                dataOffset gives the file offset from the beginning of the file.
            """
            if BibleOrgSysGlobals.debugFlag:
                if DEBUGGING_THIS_MODULE:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"readRecord( {recordNumber}, {thisFile} )" )
                assert recordNumber < len(mainDBIndex)
            dataOffset, recordLength, recordAttributes, id0, id1, id2 = mainDBIndex[recordNumber]
            #recordLength = 99999 if recordNumber==len(mainDBIndex)-1 else (mainDBIndex[recordNumber+1][0] - dataOffset)
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f" dataOffset={dataOffset} recordLength={recordLength}" )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f" recordAttributes={recordAttributes} id0={id0} id1={id1} id2={id2}" )
            thisFile.seek( dataOffset )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Reading {recordLength} bytes from record {recordNumber} at offset {dataOffset}" )
            binaryInfo = thisFile.read( recordLength )
            if recordNumber < len(mainDBIndex)-1: assert len(binaryInfo) == recordLength
            return binaryInfo
        # end of readRecord

        characterReplacements = ( ( '\xe2\x80\x94', '—' ), ( '\xe2\x80\x96', 'WWW' ),
                                  ( '\xe2\x80\x98', '’' ), ( '\xe2\x80\x99', '’' ),
                                  ( '\xe2\x80\x9c', '“' ), ( '\xe2\x80\x9d', '”' ),
                                  ( 'Ã\x83Æ\x92Ã\x82Â¡', 'á' ), ( 'Ã\x83Æ\x92Ã\x82Â©', 'é' ), ( 'Ã\x83Æ\x92Ã\x82Â\xad', 'í' ), )
        def getBinaryString( binary, numBytes ) -> str:
            """
            Gets bytes out of the binary and converts them to characters.
            Stops when numBytes is reached, or a NULL is encountered.

            Returns the string.
            """
            #if BibleOrgSysGlobals.debugFlag:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"getBinaryString( {hexlify(binary)}={binary}, {numBytes} )" )
            if len(binary) < numBytes: assert False, "We want to stop here" # Too few bytes provided
            binary = binary[:numBytes]
            if DEBUGGING_THIS_MODULE:
                for someInt in binary:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(someInt) )
                    if someInt == 0xe2:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"getBinaryString( {hexlify(binary)}={binary}, {numBytes} ) found e2" )
            result = ''
            errorFlag = False
            for j, value in enumerate( binary ):
                if j>=numBytes or value==0: break
                if value > 0x7F:
                    if DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"getBinaryString( {hexlify(binary)}={binary}, {numBytes} ) found non-ascii" )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{j} Got non-ASCII character {value:02x}->{chr(value)!r}" )
                    errorFlag = True
                result += chr( value )
            if errorFlag:
                if DEBUGGING_THIS_MODULE:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{ord('“'):04x}" ) # ”
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Got1 invalid string {result!r}" )
                result = result.replace( '\x97', '—' )
                if numBytes == 1:
                    if result == '\x92': result = '’'
                    #elif result == '\x97': result = '—'
                elif numBytes >= 3:
                    bits = binary[1:3]
                    if DEBUGGING_THIS_MODULE:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"bits {bits!r}" )
                        bitInt, = struct.unpack( ">H", bits )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"bitInt {bitInt:04x}" )
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "try", repr(bits.decode(encoding='latin-1')) )
                    for byteSeries, replacement in characterReplacements:
                        ix =  result.find( byteSeries )
                        if DEBUGGING_THIS_MODULE and ix != -1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"found {byteSeries}" )
                        result = result.replace( byteSeries, replacement )
                    #if   result.startswith( '\xe2\x80\x94' ): result = 'XXX' + result[3:]
                    #elif result.startswith( '\xe2\x80\x98' ): result = 'YYY' + result[3:]
                    #elif result.startswith( '\xe2\x80\x99' ): result = 'ZZZ' + result[3:]
                    #elif result.startswith( '\xe2\x80\x9c' ): result = 'PPP' + result[3:]
                    #elif result.startswith( '\xe2\x80\x9d' ): result = 'QQQ' + result[3:]
                    #else: assert False, "We want to stop here"
                    if DEBUGGING_THIS_MODULE:
                        if '\xe2' in result: assert False, "We want to stop here"
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Got2 invalid string {result!r}" )
            return result
        # end of getBinaryString


        def getFileString( thisFile, numBytes ):
            """
            Used for reading the PalmDB header information from the file.
            """
            #if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"getFileString( {thisFile}, {numBytes} )" )
            return getBinaryString( thisFile.read( numBytes ), numBytes )
        # end of getFileString


        words = []
        def loadWordlists() -> None:
            """
            """
            nonlocal words
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                fnPrint( DEBUGGING_THIS_MODULE, "loadWordlists()" )

            # Now read the word index info
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Loading word index info…" )
            binary = readRecord( wordIndexIndex, myFile )
            byteOffset = 0
            totalIndicesCount, = struct.unpack( ">H",  binary[byteOffset:byteOffset+2] ); byteOffset += 2
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " totalIndicesCount =",totalIndicesCount )
            wordIndexMetadata = []
            expectedWords = 0
            for n in range( totalIndicesCount ):
                wordLength, numFixedLengthWords, compressedFlag, ignored = struct.unpack( ">HHBB",  binary[byteOffset:byteOffset+6] ); byteOffset += 6
                if BibleOrgSysGlobals.verbosityLevel > 3:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"   {n:2}: wordLength={wordLength} numFixedLengthWords={numFixedLengthWords} compressedFlag={compressedFlag}" )
                wordIndexMetadata.append( (wordLength, numFixedLengthWords, compressedFlag) )
                expectedWords += numFixedLengthWords
            assert byteOffset == len(binary)
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, " expectedWords =", expectedWords )
            #if BibleOrgSysGlobals.debugFlag:
                #assert False, "We want to stop here"

            # Now read in the word lists
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "\nLoading word lists…" )
            #binary = readRecord( wordIndexIndex+1, myFile )
            recordOffset = byteOffset = 0
            binary = b''
            numRegularWords = numCompressedWords = 0
            wordCountIndexes = {}
            for wordLength, numFixedLengthWords, compressedFlag in wordIndexMetadata:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"   Got {len(words)} {len(words):04x}" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    Loading wordLength={wordLength} numFixedLengthWords={numFixedLengthWords} compressedFlag={compressedFlag}…" )
                wordStart = wordCountIndexes[wordLength] = len(words) # Remember where certain lengths of words start
                #else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, wordCountIndexes )
                for n in range( numFixedLengthWords ):
                    numRemainingBufferBytes = len(binary) - byteOffset
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Got {numRemainingBufferBytes} bytes available in buffer" )
                    if numRemainingBufferBytes < wordLength: # Need to continue to the next record
                        #binary += myFile.read( 256 ) # These records are assumed here to be contiguous
                        binary += readRecord( wordIndexIndex+recordOffset+1, myFile )
                        recordOffset += 1
                    if not compressedFlag:
                        # We have a pointer to an array of characters
                        #if len(binary)-byteOffset < wordLength: # Need to continue to the next record
                            #binary += myFile.read( 256 )
                        wordBytes = binary[byteOffset:byteOffset+wordLength]; byteOffset += wordLength
                        word = getBinaryString( wordBytes, wordLength )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"@{len(words):04x}={len(words)} {wordLength} {word!r}" )
                        if word == '\t': word = '    '
                        elif word == '\n': word = '<NEWLINE>'
                        elif '\\' in repr(word):
                            if word[0] == '\\': word = '«' + word[1:] # Not sure what this should mean or should be???
                            if word[-1] == '\\': word = word[:-1] + '»' # Not sure what this should mean or should be???
                            ok = False
                            for stuff in ( '\'', '\x0eb\x0e', '\x0ei\x0e', '\x0en\x0e', '\x0er\x0e', ):
                                if '\\' not in repr(word.replace( stuff, '' )): ok = True
                            if not ok:
                                logging.warning( f"PalmDBBible: Found unexpected slash in dictionary word {word!r} @ {len(words):04x}={len(words)} from {hexlify(wordBytes)}" )
                                loadErrors.append( f"PalmDBBible: Found unexpected slash in dictionary word {word!r} @ {len(words):04x}={len(words)}" )
                                #thisBook.addPriorityError( 20, C, V, f"Found unexpected slash in dictionary word {word!r} @ {len(words):04x}={len(words)}" )
                                if DEBUGGING_THIS_MODULE:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"      Found unexpected slash in dictionary word {word!r} @ {len(words):04x}={len(words)}" )
                                    assert False, "We want to stop here"
                        words.append( word )
                        numRegularWords += 1
                    else: # it's a compressed word
                        # We have pointers to smaller words
                        assert wordLength == 4 # But this is the number of bytes, not the number of word characters!
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                            vPrint( 'Never', DEBUGGING_THIS_MODULE, "compressed", byteOffset, hexlify(binary[byteOffset:byteOffset+4]) )
                        ix1,ix2 = struct.unpack( ">HH",  binary[byteOffset:byteOffset+4] ); byteOffset += 4
                        if   ix1 == 0xFFFF: word1 = '<BOOK>'
                        elif ix1 == 0xFFFE: word1 = '<CHAPTER>'
                        elif ix1 == 0xFFFD: word1 = '<DESC>'
                        elif ix1 == 0xFFFC: word1 = '<VERSE>'
                        else: word1 = words[ix1-1]
                        if   ix2 == 0xFFFF: word2 = '<BOOK>'
                        elif ix2 == 0xFFFE: word2 = '<CHAPTER>'
                        elif ix2 == 0xFFFD: word2 = '<DESC>'
                        elif ix2 == 0xFFFC: word2 = '<VERSE>'
                        else: word2 = words[ix2-1]
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"@{len(words):04x}={len(words)} word1={word1!r} word2={word2!r}" )
                        word = word1 + separatorCharacter + word2
                        if 0:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f' ix1={ix1:04x}={ix1}' )
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'   word1={word1!r}' )
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f' ix2={ix2:04x}={ix2}' )
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'   word2={word2!r}' )
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Assembled word={word!r}" )
                        words.append( word )
                        numCompressedWords += 1
                if DEBUGGING_THIS_MODULE:
                    numLoaded = len(words) - wordStart
                    wordDisplay = words[wordStart:] if numLoaded < 10 else repr(words[wordStart])+'..'+repr(words[-1])
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"      Loaded {numLoaded} {wordLength}-char words (now have {len(words)}={len(words):04x} total): {wordDisplay}" )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'xyz', byteOffset, len(binary) )
            assert byteOffset == len(binary)
        # end of loadWordlists


        remainder14count = remainder14bits = 0
        def get14( binary16 ):
            """
            Get the next 14-bits from the 16 binary bits supplied
                plus any remainder from the last call.
            """
            nonlocal remainder14count, remainder14bits
            #if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"get14( {hexlify(binary16)} ) {remainder14count} {remainder14bits:04x}" )
            if binary16: next16, = struct.unpack( ">H", binary16 )
            else:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                    vPrint( 'Never', DEBUGGING_THIS_MODULE, "Added error zero bits (should only be at the end of a book)" )
                next16 = 0
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"next16 {next16:04x} {next16}" )
            if remainder14count == 0:
                result = next16 >> 2
                remainder14count = 2
                remainder14bits = (next16 & 0x0003) << 12
                bytesUsed = 2
            elif remainder14count == 2:
                result = (next16 >> 4) | remainder14bits
                remainder14count = 4
                remainder14bits = (next16 & 0x000F) << 10
                bytesUsed = 2
            elif remainder14count == 4:
                result = (next16 >> 6) | remainder14bits
                remainder14count = 6
                remainder14bits = (next16 & 0x003F) << 8
                bytesUsed = 2
            elif remainder14count == 6:
                result = (next16 >> 8) | remainder14bits
                remainder14count = 8
                remainder14bits = (next16 & 0x00FF) << 6
                bytesUsed = 2
            elif remainder14count == 8:
                result = (next16 >> 10) | remainder14bits
                remainder14count = 10
                remainder14bits = (next16 & 0x03FF) << 4
                bytesUsed = 2
            elif remainder14count == 10:
                result = (next16 >> 12) | remainder14bits
                remainder14count = 12
                remainder14bits = (next16 & 0x0FFF) << 2
                bytesUsed = 2
            elif remainder14count == 12:
                result = (next16 >> 14) | remainder14bits
                remainder14count = 14
                remainder14bits = next16 & 0x03FFF
                bytesUsed = 2
            elif remainder14count == 14:
                result = remainder14bits
                remainder14count = 0
                bytesUsed = 0
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f" returning {result:04x}={result}, {bytesUsed} ({remainder14count})" )
            return result, bytesUsed
        # end of get14


        hadP = False
        def saveSegment( BBB:BookCode, C:str, V:str, verseText ) -> None:
            """
            Used to save the verse data into the global thisBook.
            """
            nonlocal hadP
            if BibleOrgSysGlobals.debugFlag:
                if DEBUGGING_THIS_MODULE:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"saveSegment( {BBB} {C}:{V}, {verseText!r} )" )
                assert verseText
                if 'SQ' in verseText or 'AAA' in verseText or 'XXX' in verseText or 'WWW' in verseText:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "What's this here for:", repr(verseText) )
                    if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

            adjText = verseText.strip().replace( ' .', '.' ).replace( ' ,', ',' ) \
                                       .replace( ' :', ':' ).replace( ' ;', ';' ).replace( ' ?', '?' ) \
                                       .replace( '[ ', '[' ).replace( ' ]', ']' ) \
                                       .replace( ' ”', '”' ).replace( ' ’', '’' )
            for fChar, fSFM in ( ('i','add'), ('r','wj'), ('b','b'), ('n','i'), ):
                inside = False
                while '\x0e'+fChar+'\x0e' in adjText:
                    adjText = adjText.replace( '\x0e'+fChar+'\x0e', '\\'+fSFM+'*' if inside else '\\'+fSFM, 1 )
                    inside = not inside
                if '\x0en\x0e' not in verseText: # WHY ???
                    assert not inside # Would be uneven number of matches
                adjText = adjText.replace( ' \\'+fSFM+'*', '\\'+fSFM+'*' ) # Remove unwanted spaces before closing field
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  adjText1={adjText!r}" )
            if '\x0en\x0e' not in adjText: # WHY ???
                assert '\x0e' not in adjText
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  adjText2={adjText1!r}" )
            if '\\x' in repr(adjText):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "What's this slash here for:", repr(adjText) )
                if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
            #adjText1 = adjText

            # Put footnotes in properly
            while '{' in adjText and '}' in adjText: # assume it's a footnote
                ixStart = adjText.index( '{' )
                ixEnd = adjText.index( '}' )
                assert ixEnd > ixStart
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Replacing footnote from {ixStart}-{ixEnd} in {adjText!r}" )
                adjText = adjText[:ixStart].rstrip() + f'\\f + \\ft {adjText[ixStart+1:ixEnd].strip()}\\f*' + adjText[ixEnd+1:]
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Now have: {adjText!r}" )

            # Split verse data into separate logical fields where necessary
            adjText = adjText.replace( '<NEWLINE>', '\\m ' )
            if adjText.startswith( '<BOOK>' ):
                assert C == 0
                adjText = adjText[6:].lstrip()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                    vPrint( 'Never', DEBUGGING_THIS_MODULE, f"  adjText BOOK={adjText!r}" )
                thisBook.addLine( 'mt', adjText ); adjText = ''
            elif adjText.startswith( '<CHAPTER>' ):
                assert C > 0
                adjText = adjText[9:].lstrip()
                thisBook.addLine( 'c', str(C) )
                thisBook.addLine( 's', adjText ); adjText = ''
                thisBook.addLine( 'p', '' ); hadP = True
            elif adjText.startswith( '<VERSE>' ):
                assert C > 0
                adjText = adjText[7:].lstrip()
            elif adjText.startswith( '<DESC>' ):
                adjText = adjText[6:].lstrip()
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                    vPrint( 'Never', DEBUGGING_THIS_MODULE, f"  adjText DESC={adjText!r}" )
                marker = 'ip' if C==0 else 's'
                thisBook.addLine( marker, adjText ); adjText = ''
                if marker == 's': thisBook.addLine( 'p', '' ); hadP = True
            if adjText:
                if not hadP:
                    thisBook.addLine( 'p', '' ); hadP = True
                #if adjText != adjText1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  adjText3={adjText!r}" )
                thisBook.addLine( 'v', f'{V} {adjText}' )
        # end of saveSegment


        # main code for load()
        with open( self.sourceFilepath, 'rb' ) as myFile: # Automatically closes the file when done
            # Read the PalmDB header info
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Loading PalmDB header info…" )
            name = getFileString( myFile, 32 )
            binary4 = myFile.read( 4 )
            attributes, version = struct.unpack( ">hh", binary4 )
            binary12 = myFile.read( 12 )
            creationDate, lastModificationDate, lastBackupDate = struct.unpack( ">III", binary12 )
            binary12 = myFile.read( 12 )
            modificationNumber, appInfoID, sortInfoID = struct.unpack( ">III", binary12 )
            appType = getFileString( myFile, 4 )
            creator = getFileString( myFile, 4 )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  name = {name!r} appType = {appType!r} creator = {creator!r}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  attributes={attributes} version={version}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  creationDate={creationDate} lastModificationDate={lastModificationDate} lastBackupDate={lastBackupDate}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  modificationNumber={modificationNumber} appInfoID={appInfoID} sortInfoID={sortInfoID}" )
            binary4 = myFile.read( 4 )
            uniqueIDseed = struct.unpack( ">I", binary4 )
            binary6 = myFile.read( 6 )
            nextRecordListID, numDBRecords = struct.unpack( ">IH", binary6 )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  uniqueIDseed={uniqueIDseed} nextRecordListID={nextRecordListID} numDBRecords={numDBRecords}" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "  numDBRecords =", numDBRecords )
            tmpIndex = []
            for n in range( numDBRecords ):
                binary8 = myFile.read( 8 )
                dataOffset, recordAttributes, id0, id1, id2 = struct.unpack( ">IBBBB", binary8 )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '', dataOffset, recordAttributes, id0, id1, id2 )
                assert recordAttributes + id0 + id1 + id2 == 0
                tmpIndex.append( (dataOffset, recordAttributes, id0, id1, id2) )
            for recordNumber in range( len(tmpIndex) ):
                dataOffset, recordAttributes, id0, id1, id2 = tmpIndex[recordNumber]
                recordLength = 4096 if recordNumber==len(tmpIndex)-1 else (tmpIndex[recordNumber+1][0] - dataOffset)
                mainDBIndex.append( (dataOffset, recordLength, recordAttributes, id0, id1, id2) )
            if 0:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {myFile.tell()} DB header bytes read" )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
                for recordNumber in range( len(mainDBIndex) ):
                    dataOffset, recordLength, recordAttributes, id0, id1, id2 = mainDBIndex[recordNumber]
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Record {recordNumber} @ {dataOffset} len={recordLength} attribs={recordAttributes} {id0} {id1} {id2}" )
                    #assert recordLength <= 4096
                    if 0:
                        recordBytes = readRecord( recordNumber, myFile )
                        if recordNumber < 8 or recordLength < 200:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    {hexlify(recordBytes)}\n    {recordBytes}" )
                        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    {hexlify(recordBytes)}" )
            #if BibleOrgSysGlobals.debugFlag:
                #assert False, "We want to stop here"

            # Now read the first record of actual Bible data which is the Bible header info
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "\nLoading Bible header info…" )
            binary = readRecord( 0, myFile )
            byteOffset = 0
            versionName = getBinaryString( binary, 16 ); byteOffset += 16
            versionInfo = getBinaryString( binary[byteOffset:], 128 ); byteOffset += 128
            separatorCharacter = getBinaryString( binary[byteOffset:], 1 ); byteOffset += 1
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, repr(versionName), repr(versionInfo), repr(separatorCharacter) )
            assert separatorCharacter == ' '
            versionAttribute, wordIndexIndex, numWordListRecords, numBooks = struct.unpack( ">BHHH",  binary[byteOffset:byteOffset+7] ); byteOffset += 7
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  versionAttribute =",versionAttribute )
            copyProtectedFlag = versionAttribute & 1
            byteShiftedFlag = not versionAttribute & 2
            RTLFlag = versionAttribute & 4
            if BibleOrgSysGlobals.verbosityLevel > 1:
                if copyProtectedFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " Copy protected!" ); assert False, "We want to stop here"
                else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " Not copy protected." )
                if byteShiftedFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  BYTE SHIFTED! # See http://en.wikipedia.org/wiki/Shift_JIS for Japanese" )
                else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " Not byte shifted." )
                if RTLFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " Right-aligned (RTL languages)!" ); assert False, "We want to stop here"
                else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " Left-aligned (LTR languages)." )
                if BibleOrgSysGlobals.verbosityLevel > 3:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  wordIndexIndex={wordIndexIndex} numWordListRecords={numWordListRecords} numBooks={numBooks}" )
            bookIndexMetadata = []
            for n in range(  0, numBooks ):
                bookNumber, bookRecordLocation, numBookRecords = struct.unpack( ">HHH",  binary[byteOffset:byteOffset+6] ); byteOffset += 6
                shortName = getBinaryString( binary[byteOffset:], 8 ); byteOffset += 8
                longName = getBinaryString( binary[byteOffset:], 32 ); byteOffset += 32
                if BibleOrgSysGlobals.verbosityLevel > 3:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'    Book {n+1:2}: {shortName!r} {longName!r} bkNum={bookNumber} loc={bookRecordLocation} numBookRecords={numBookRecords}' )
                bookIndexMetadata.append( (shortName, longName, bookNumber, bookRecordLocation, numBookRecords) )
            assert byteOffset == len(binary)
            #if BibleOrgSysGlobals.debugFlag:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bookIndexMetadata", len(bookIndexMetadata), bookIndexMetadata )
                #assert False, "We want to stop here"

            # Now load the word lists
            loadWordlists()
            numWords = len(words)
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 5:
                dPrint( 'Never', DEBUGGING_THIS_MODULE, "numWords =", numWords )
            #if BibleOrgSysGlobals.debugFlag:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "words", numWords, words[:200], words[-80:] )
                #assert False, "We want to stop here"

            # Now read in the Bible book chapter/verse data
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Loading Bible book chapter/verse lists…" )
            ## There seems to be no absolute standard for these :-(
            #convertSNtoBBB = {'GE':'GEN', 'EX':'EXO', 'DTN':'DEU', '1SAM':'SA1', '2SAM':'SA2', '1SA':'SA1', '2SA':'SA2', '1KI':'KI1', '2KI':'KI2',
                            #'1CHR':'CH1', '2CHR':'CH2', '1CH':'CH1', '2CH':'CH2', 'PS':'PSA', 'PRV':'PRO', 'SONG':'SNG', 'EZK':'EZE', 'JOEL':'JOL',
                            #'AM':'AMO', 'NAM':'NAH', 'OBD':'OBA', 'JON':'JNA', 'MI':'MIC',
                            #'MT':'MAT', 'MK':'MRK', 'LK':'LUK', 'JOHN':'JHN', '1COR':'CO1', '2COR':'CO2', '1CO':'CO1', '2CO':'CO2',
                            #'PHIL':'PHP', '1THESS':'TH1', '2THESS':'TH2', '1TH':'TH1', '2TH':'TH2', '1TIM':'TI1', '2TIM':'TI2', '1TI':'TI1', '2TI':'TI2',
                            #'JAS':'JAM', 'PHLM':'PHM', '1PET':'PE1', '2PET':'PE2', '1PE':'PE1', '2PE':'PE2', '1JO':'JN1', '2JO':'JN2', '3JO':'JN3', '1JN':'JN1', '2JN':'JN2', '3JN':'JN3',
                            #'JUDE':'JDE', 'JUD':'JDE', }
            #convertBNtoBBB = {10:'GEN', 20:'EXO', 30:'LEV', 40:'NUM', 50:'DEU', '1SAM':'SA1', '2SAM':'SA2', '1SA':'SA1', '2SA':'SA2', '1KI':'KI1', '2KI':'KI2',
                            #'1CHR':'CH1', '2CHR':'CH2', '1CH':'CH1', '2CH':'CH2', 'PS':'PSA', 'PRV':'PRO', 'SONG':'SNG', 'EZK':'EZE', 'JOEL':'JOL',
                            #'AM':'AMO', 'NAM':'NAH', 'OBD':'OBA', 'JON':'JNA', 'MI':'MIC',
                            #'MT':'MAT', 'MK':'MRK', 'LK':'LUK', 'JOHN':'JHN', '1COR':'CO1', '2COR':'CO2', '1CO':'CO1', '2CO':'CO2',
                            #'PHIL':'PHP', '1THESS':'TH1', '2THESS':'TH2', '1TH':'TH1', '2TH':'TH2', '1TIM':'TI1', '2TIM':'TI2', '1TI':'TI1', '2TI':'TI2',
                            #'JAS':'JAM', 'PHLM':'PHM', '1PET':'PE1', '2PET':'PE2', '1PE':'PE1', '2PE':'PE2', '1JO':'JN1', '2JO':'JN2', '3JO':'JN3', '1JN':'JN1', '2JN':'JN2', '3JN':'JN3',
                            #'JUDE':'JDE', 'JUD':'JDE', }
            for shortName, longName, bookNumber, bookRecordLocation, numBookRecords in bookIndexMetadata:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"\n{bookRecordLocation!r} {numBookRecords!r} bookNumber={shortName} bookRecordLocation={longName} numBookRecords={bookNumber}" )
                #myFile.seek( mainDBIndex[bookRecordLocation] )
                #binary = myFile.read( 102400 )
                # Read the header record
                binary = readRecord( bookRecordLocation, myFile )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, binary )
                byteOffset = 0
                numChapters, = struct.unpack( ">H",  binary[byteOffset:byteOffset+2] ); byteOffset += 2
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, longName, "numChapters", numChapters )
                accumulatedVersesList = []
                for c in range( numChapters ):
                    accumulatedVerses, = struct.unpack( ">H",  binary[byteOffset:byteOffset+2] ); byteOffset += 2
                    accumulatedVersesList.append( accumulatedVerses )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, c+1, accumulatedVerses, "accumulatedVerses" )
                accumulatedTokensPerChapterList = []
                for c in range( numChapters ):
                    accumulatedTokensPerChapter, = struct.unpack( ">I",  binary[byteOffset:byteOffset+4] ); byteOffset += 4
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, c+1, accumulatedTokensPerChapter, "accumulatedTokensPerChapter" )
                    accumulatedTokensPerChapterList.append( accumulatedTokensPerChapter )
                accumulatedTokensPerVerseList = []
                totalAccumulatedVerses = 0
                for n in range( accumulatedVerses ):
                    accumulatedTokensPerVerse, = struct.unpack( ">H",  binary[byteOffset:byteOffset+2] ); byteOffset += 2
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, n+1, accumulatedTokensPerVerse, "accumulatedTokensPerVerse" )
                    accumulatedTokensPerVerseList.append( accumulatedTokensPerVerse )
                    totalAccumulatedVerses += accumulatedTokensPerVerse
                if DEBUGGING_THIS_MODULE:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "accumulatedVerses", len(accumulatedVersesList), accumulatedVersesList )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "accumulatedTokensPerChapter", len(accumulatedTokensPerChapterList), accumulatedTokensPerChapterList )
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "accumulatedTokensPerVerse", len(accumulatedTokensPerVerseList), accumulatedTokensPerVerseList )
                assert len(accumulatedTokensPerVerseList) == accumulatedVerses
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Acc V & T", totalAccumulatedVerses, accumulatedTokensPerChapter )
                assert byteOffset == len(binary)

                # Find total characters
                #totalCharacters = 0
                #for accumulatedVerses in accumulatedVersesList:
                    #totalCharacters += accumulatedTokensPerVerseList[accumulatedVerses]
                totalCharacters = accumulatedTokensPerChapterList[-1] + accumulatedTokensPerVerseList[-1]
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "totalCharacters", totalCharacters )

                # Read the Bible word data records
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"\nReading {totalCharacters}{' byte-shifted' if byteShiftedFlag else ''} Bible words for {name} {shortName}/{longName}…" )
                BBB = None
                if bookNumber % 10 == 0:
                    if bookNumber <= 160:
                        BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( bookNumber / 10 )
                    elif bookNumber == 170: BBB = 'TOB'
                    elif bookNumber == 180: BBB = 'JDT'
                    elif bookNumber == 190: BBB = 'EST'
                    elif 220 <= bookNumber <= 260:
                        BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( (bookNumber-40) / 10 )
                    elif 290 <= bookNumber <= 310:
                        BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( (bookNumber-60) / 10 )
                    elif bookNumber == 320: BBB = 'BAR'
                    elif 330 <= bookNumber <= 730:
                        BBB = bos_books_codes_py.get_bos_book_code_from_reference_number( (bookNumber-70) / 10 )
                elif bookNumber == 315: BBB = 'LJE'
                #BBB = convertBNtoBBB[bookNumber]
                #shortNameUpper = shortName.upper()
                #BBB = convertSNtoBBB[shortNameUpper] if shortNameUpper in convertSNtoBBB else shortNameUpper
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f" Loading {name} {BBB}…" )
                #if self.name == 'kjv' and BBB=='GAL': continue
                thisBook = BibleBook( self, BBB )
                thisBook.objectNameString = 'Palm Bible Book object'
                thisBook.objectTypeString = 'Palm'
                #thisBook.addLine( 'id', BBB ) # Would need to be USFM code not BBB!
                thisBook.addLine( 'h', longName )
                thisBook.addLine( 'toc1', longName )
                thisBook.addLine( 'toc1', longName )
                thisBook.addLine( 'toc3', shortName )
                hadP = False

                C = V = 0
                nextRecordNumber = bookRecordLocation+1
                accumulatedVerseCount = verseCount = recordCount = 0
                remainder14count = remainder14bits = 0
                byteOffset = 0
                binary = b''
                verse = ''
                for j in range( totalCharacters ):
                    #if BBB=='EXO' and V==3: assert False, "We want to stop here"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.name )
                    #if (name == 'kjv' and BBB=='GAL' and V>5) \
                    #or (name == 'kjv' and BBB=='TI2' and V>24) \
                    #or (name in ('hcsba','i_tb','AYT','i_bis',) and BBB=='GAL' and V>24):
                        #logging.error( f"PalmDBBible: Aborted book {BBB} at {C}:{V} because of formatting issue" )
                        #loadErrors.append( f"PalmDBBible: Aborted book {BBB} at {C}:{V} because of formatting issue" )
                        #thisBook.addPriorityError( 50, C, V, "Aborted load because of decoding issue" )
                        #break # WHY does it fail???
                    if byteOffset+1 >= len(binary) + int(remainder14count/8) \
                    and bookRecordLocation+recordCount+1 < len(mainDBIndex): # Need to continue to the next record
                        #binary += myFile.read( 256 ) # These records are assumed here to be contiguous
                        binary += readRecord( bookRecordLocation+recordCount+1, myFile )
                        recordCount += 1
                        if DEBUGGING_THIS_MODULE:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Record {recordCount}/{numBookRecords}" )
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleWords {byteOffset}/{len(binary)}={hexlify(binary[byteOffset:byteOffset+32])}…" )
                        #byteOffset = 0
                        #if j==0:
                            #assert binary[byteOffset:byteOffset+2] == b'\xFF\xFF'
                            #byteOffset = 2
                    if byteShiftedFlag:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "offset", byteOffset, hexlify(binary[byteOffset:byteOffset+4]) )
                        ix, bytesUsed = get14( binary[byteOffset:byteOffset+2] )
                        byteOffset += bytesUsed
                        if ix >= 0x3FF0: ix = ix | 0xC000 # To get it into the original range
                    else: ix, = struct.unpack( ">H",  binary[byteOffset:byteOffset+2] ); byteOffset += 2
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                        vPrint( 'Never', DEBUGGING_THIS_MODULE, f"  here bO was {byteOffset-2} ix={ix:04x}={ix}" )
                    if ix > len(words):
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Got HUGE ix {ix:04x} {ix}/{len(words)}" )
                        #ix = ix | 0xC000 # To get it into the original range
                        #assert 0xFFFC <= ix <= 0xFFFF
                        if   ix == 0xFFFF: word = '<BOOK>'
                        elif ix == 0xFFFE: word = '<CHAPTER>'
                        elif ix == 0xFFFD: word = '<DESC>'
                        elif ix == 0xFFFC: word = '<VERSE>'
                        #elif ix == 0xFFF4: word = '<44444>'
                        else:
                            if DEBUGGING_THIS_MODULE:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n\n\nGot HUGE ix {ix:04x} {ix}/{len(words)} @ {byteOffset}/{len(binary)}" )
                            word = '<UNKNOWN>'
                            if DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                            #if C==0: C = 1
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C}:{V} tC={j} vC={verseCount} acc={accumulatedTokensPerVerseList[verseCount]} {verse!r}" )
                    else:
                        if ix == 0: word = ''
                        else: word = words[ix-1]
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                        vPrint( 'Never', DEBUGGING_THIS_MODULE, f"  {BBB} {C}:{V} {'compressed ' if ix>numWords else ''}word={word!r}" )
                    for wordBit in word.split(): # Handle each part of combined words separately to ensure correct handling of each part
                        if wordBit.startswith( '<BOOK>' ):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n<BOOK>" )
                            #if not word.startswith( '<BOOK>' ): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(verse), '+', repr(word) ); assert False, "We want to stop here"
                            if verse: saveSegment( BBB, C, V, verse ); verse = ''
                            C = V = 0
                        elif wordBit.startswith( '<CHAPTER>' ):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n<CHAPTER>" )
                            #if not word.startswith( '<CHAPTER>' ): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(verse), '+', repr(word) ); assert False, "We want to stop here"
                            if verse: saveSegment( BBB, C, V, verse ); verse = ''
                            accumulatedVerseCount += verseCount
                            verseCount = 0
                            C += 1; V = 0
                        elif wordBit.startswith( '<DESC>' ):
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                                vPrint( 'Never', DEBUGGING_THIS_MODULE, "\n<DESC>" )
                            #if not word.startswith( '<DESC>' ): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(verse), '+', repr(word) ); assert False, "We want to stop here"
                            if verse: saveSegment( BBB, C, V, verse ); verse = ''
                        elif wordBit.startswith( '<VERSE>' ):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n<VERSE>" )
                            #if not word.startswith( '<VERSE>' ): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(verse), '+', repr(word) ); assert False, "We want to stop here"
                            if C==0: C = 1; vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Correct C to one!" )
                            if verse: saveSegment( BBB, C, V, verse ); verse = ''
                            if V==0: V = 1
                        elif wordBit.startswith( '<UNKNOWN>' ):
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                                vPrint( 'Never', DEBUGGING_THIS_MODULE, "\n<UNKNOWN>" )
                            if verse: saveSegment( BBB, C, V, verse ); verse = ''
                        verse += wordBit + separatorCharacter
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(word), repr(verse) )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {C}:{V} tC={j} vC={verseCount} acc={accumulatedTokensPerVerseList[verseCount]} {word!r}" )
                    maxCount = accumulatedTokensPerVerseList[verseCount+accumulatedVerseCount]
                    if C > 1: maxCount += accumulatedTokensPerChapterList[C-1]
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"cC={accumulatedVerseCount} vC={verseCount} mC={maxCount}" )
                    if j+1 >= maxCount:
                        if verse: saveSegment( BBB, C, V, verse ); verse = ''
                        verseCount += 1
                        V += 1
                    if 'throne of God and of the Lamb . In the midst of the street' in verse:
                        if BibleOrgSysGlobals.verbosityLevel > 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Handle Rev 22:1-2 special case in KJV", repr(verse) )
                        logging.warning( "PalmDBBible: Handled special verse-split case for Rev 22:1-2" )
                        loadErrors.append( "PalmDBBible: Handled special verse-split case for Rev 22:1-2" )
                        thisBook.addPriorityError( 10, C, V, "Handled special verse-split case for Rev 22:1-2" )
                        bits = verse.split( '.', 1 )
                        saveSegment( BBB, C, V, bits[0]+'.' )
                        verse = bits[1]
                        #verseCount += 1
                        V += 1
                    #tokenCount += 1
                    #if len(verse)>200: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(verse) ); assert False, "We want to stop here"
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "verse", repr(verse[:100]) )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Done", byteOffset, len(binary) )
                #assert byteOffset == len(binary)
                self.stashBook( thisBook )
            #if BibleOrgSysGlobals.debugFlag:
                #assert False, "We want to stop here"

        if loadErrors:
            self.checkResultsDictionary['Load Errors'] = loadErrors

        self.doPostLoadProcessing()
    # end of PalmDBBible.load
# end of PalmDBBible class



def testPB( TUBfilename ) -> None:
    # Crudely demonstrate the PDB Bible class
    from BibleOrgSys.Reference import VerseReferences
    #TUBfolder = Path( '/srv/Bibles/PalmBiblePlus/' ) # Must be the same as below
    TUBfolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PDBTest/' )

    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Demonstrating the PDB Bible class…" )
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Test folder is {TUBfolder!r} {TUBfilename!r}" )
    ub = PalmDBBible( TUBfolder, TUBfilename )
    ub.load() # Load and process the file
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, ub ) # Just print a summary
    for reference in ( ('OT','GEN','1','1'), ('OT','GEN','1','3'), ('OT','PSA','3','0'), ('OT','PSA','3','1'), \
                        ('OT','DAN','1','21'),
                        ('NT','MAT','3','5'), ('NT','MAT','27','46'), ('NT','JDE','1','4'), ('NT','REV','22','21'), \
                        ('DC','BAR','1','1'), ('DC','MA1','1','1'), ('DC','MA2','1','1',), ):
        (t, b, c, v) = reference
        if t=='OT' and len(ub)==27: continue # Don't bother with OT references if it's only a NT
        if t=='NT' and len(ub)==39: continue # Don't bother with NT references if it's only a OT
        if t=='DC' and len(ub)<=66: continue # Don't bother with DC references if it's too small
        svk = VerseReferences.SimpleVerseKey( b, c, v )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, svk, ob.getVerseDataList( reference ) )
        shortText = svk.getShortText()
        try:
            verseText = ub.getVerseText( svk )
        except KeyError:
            verseText = "Verse not available!"
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, reference, shortText, verseText )
# end of testPB


def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    #testFolder = Path( '/srv/Bibles/PalmBiblePlus/' )
    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PDBTest/' )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = PalmDBBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PDB TestA1", result1 )
        result2 = PalmDBBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PDB TestA2", result2 )
        result3 = PalmDBBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PDB TestA3", result3 )


    if 1: # specified modules
        single = ( 'HCSB', )
        good = ( 'kjv', 'HCSB', 'CEVUK', 'test', '1974_TB', '2013_AYT', '1985_BIS', 'web', )
        nonEnglish = (  )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: single, good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPDB B{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            testPB( testFilename )
            break


    if 0: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [folderName for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( testPB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPDB C{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testPB( someFolder )
# end of PalmDBBible.briefDemo


def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    #testFolder = Path( '/srv/Bibles/PalmBiblePlus/' )
    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'PDBTest/' )

    if 1: # demo the file checking code -- first with the whole folder and then with only one folder
        result1 = PalmDBBibleFileCheck( testFolder )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PDB TestA1", result1 )
        result2 = PalmDBBibleFileCheck( testFolder, autoLoad=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PDB TestA2", result2 )
        result3 = PalmDBBibleFileCheck( testFolder, autoLoadBooks=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "PDB TestA3", result3 )


    if 1: # specified modules
        single = ( 'HCSB', )
        good = ( 'kjv', 'HCSB', 'CEVUK', 'test', '1974_TB', '2013_AYT', '1985_BIS', 'web', )
        nonEnglish = (  )
        bad = ( )
        for j, testFilename in enumerate( good ): # Choose one of the above: single, good, nonEnglish, bad
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPDB B{j+1}/ Trying {testFilename}" )
            #myTestFolder = os.path.join( testFolder, testFilename+'/' )
            #testFilepath = os.path.join( testFolder, testFilename+'/', testFilename+'_utf8.txt' )
            testPB( testFilename )


    if 0: # all discovered modules in the test folder
        foundFolders, foundFiles = [], []
        for something in os.listdir( testFolder ):
            somepath = os.path.join( testFolder, something )
            if os.path.isdir( somepath ): foundFolders.append( something )
            elif os.path.isfile( somepath ): foundFiles.append( something )

        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTrying all {len(foundFolders)} discovered modules…" )
            parameters = [folderName for folderName in sorted(foundFolders)]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( testPB, parameters ) # have the pool do our loads
                assert len(results) == len(parameters) # Results (all None) are actually irrelevant to us here
            BibleOrgSysGlobals.alreadyMultiprocessing = False
        else: # Just single threaded
            for j, someFolder in enumerate( sorted( foundFolders ) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPDB C{j+1}/ Trying {someFolder}" )
                #myTestFolder = os.path.join( testFolder, someFolder+'/' )
                testPB( someFolder )
# end of PalmDBBible.fullDemo

if __name__ == '__main__':
    multiprocessing.set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of PalmDBBible.py
