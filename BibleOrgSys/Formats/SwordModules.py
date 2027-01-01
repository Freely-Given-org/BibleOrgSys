#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# SwordModules.py
#
# Module handling Sword modules directly
#
# Copyright (C) 2012-2023 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module directly handling content modules produced for Crosswire Sword.
It does not use the Sword engine -- see SwordResources.py for that.
(The advantage of this module is that there are less installation complications.)

This code does not include a Sword module installer.
That is in SwordInstallManager.py
Alternatively, you can use a program like Xiphos to install the Sword modules on your system.
Also our Biblelator provides a SwordManager (GUI) that's a front end for SwordInstallManager.

Caching is not yet implemented.

This implementation is a prototype and intended for machines with large memory resources --
    bo optimizations have been attempted yet!

Contains four classes:
    1/ SwordModuleConfiguration
        Loads a .conf file
    2/ SwordModule
        Loads a Sword module
    3/ SwordBibleModule (based on a SwordModule and a Bible)
        Loads a Sword module that has Chapter/Verse divisions
    4/ SwordModules
        Loads all the .conf files it can find
        Then loads the collection of SwordModules and/or SwordBibleModules.

TODO: Do we want to replace 'replace' with something more helpful (e.g., 'backslashreplace' or 'namereplace') ???
TODO: I think this entire module is very messy and needs to be completely rewritten! ???
"""
import html
import os
import re
import getpass
import logging
import time
import multiprocessing
import struct, zlib
import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.NotKept import countNotKept
from BibleOrgSys.Bible import Bible, BibleBook
from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey
from BibleOrgSys.Online.SwordInstallManager import processConfLines, ALL_SWORD_CONF_FIELD_NAMES, \
                                    TECHNICAL_SWORD_CONF_FIELD_NAMES, DEFAULT_SWORD_CONF_ENCODING
from BibleOrgSys.Reference.BookCode import BookCode



LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "SwordModules"
PROGRAM_NAME = "Sword module handler"
PROGRAM_VERSION = '0.52'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False

SWORD_CONF_UTF8_RE = re.compile( rb'^[ \t]*Encoding[ \t]*=[ \t]*UTF-?8[ \t]*\r?$', re.IGNORECASE | re.MULTILINE )


# Folders where to try looking for modules
#   These should be the folders that contain mods.d and modules folders inside them
DEFAULT_SWORD_SEARCH_FOLDERS = ( '/usr/share/sword/',
                        os.path.join( os.path.expanduser('~'), '.sword/'),
                        f'C:\\Users\\{getpass.getuser()}\\AppData\\Roaming\\Sword\\',
                        f'C:\\Users\\{getpass.getuser()}\\AppData\\Local\\VirtualStore\\Program Files\\BPBible\\resources\\',
                        'C:\\Program Files\\BPBible\\resources\\', 'C:\\Program Files (x86)\\BPBible\\resources\\',
                        'TestData/', )
SwordSearchFolders = list( DEFAULT_SWORD_SEARCH_FOLDERS )


VERSIFIED_SWORD_MODULE_TYPES = ('RawText','RawText4','zText','zText4', 'RawCom','RawCom4','zCom','zCom4', 'RawFiles') # Those ending with 4 have 32-bit entry sizes
GENERIC_SWORD_MODULE_TYPE_NAMES = { 'RawText':'Biblical Texts', 'RawText4':'Biblical Texts', 'zText':'Biblical Texts', 'zText4':'Biblical Texts',
                'RawCom':'Commentaries', 'RawCom4':'Commentaries', 'zCom':'Commentaries', 'zCom4':'Commentaries',
                'RawLD':'Lexicons / Dictionaries', 'RawLD4':'Lexicons / Dictionaries', 'zLD':'Lexicons / Dictionaries',
                'RawGenBook':'Generic Books',
                'RawFiles':'Commentaries' }



class SwordModuleConfiguration:
    """
    A class that loads, processes, and stores a Sword .conf file.
    """
    def __init__( self, moduleAbbreviation, swordFolder ) -> None:
        """
        Create the config object.

        Looks in loadFolder (should be the sword folder that contains the mods.d and modules folders)
            and attempts to load moduleAbbreviation.conf.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModuleConfiguration.__init__( {swordFolder!r}, {moduleAbbreviation} )" )

        # Set our defaults
        self.abbreviation = moduleAbbreviation # a string like 'ylt'
        self.swordFolder = swordFolder
        self.encoding = DEFAULT_SWORD_CONF_ENCODING # seems to be the default

        # Things we'll fill up later when we load the data
        self.name = self.modType = self.modCategory = self.locked = None
        self.confDict = {}
    # end of SwordModuleConfiguration.__init__


    def loadConf( self ) -> None:
        """
        Load the Sword module conf file into a dictionary.

        Also sets:
            self.name (from […name…] entry)
            self.modType (from ModDrv entry)
            self.modCategory (from ModDrv, Category, Features entries)
            self.encoding (from Encoding entry)
            self.locked (from CipherKey)
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "SwordModuleConfiguration.loadConf()" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loading Sword config file for {self.abbreviation}…" )
        filename = self.abbreviation + '.conf'
        self.confPath = os.path.join( self.swordFolder, 'mods.d/', filename )
        self.confDict = {}
        #lastLine, lineCount, continuationFlag, result = None, 0, False, []
        if not os.path.exists( self.confPath) and filename.lower()!=filename: # Try a lower case
            logging.info( f"loadConf: Trying {filename.lower()!r} instead of {filename!r}" )
            self.confPath = os.path.join( self.swordFolder, 'mods.d/', filename.lower() )
        with open( self.confPath, 'rb' ) as myFile: confBytes = myFile.read()
        confEncoding = DEFAULT_SWORD_CONF_ENCODING
        if SWORD_CONF_UTF8_RE.search( confBytes ): # The Encoding field applies to the conf file as well as to the module
            try: confBytes.decode( 'utf-8' ); confEncoding = 'utf-8-sig'
            except UnicodeDecodeError: logging.warning( f"loadConf: {self.confPath} says that it's UTF-8 but it isn't" )
        with open( self.confPath, 'rt', encoding=confEncoding ) as myFile: # Automatically closes the file when done
            processConfLines( self.abbreviation, myFile, self.confDict )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.confDict )

        # Fix known module bugs or inconsistencies
        if 'BlockType' in self.confDict and self.confDict['BlockType'] == 'Book': # Fix an inconsistency (in at least the Clarke commentary)
            self.confDict['BlockType'] = 'BOOK'
        if 'ModDrv' in self.confDict:
            if self.confDict['ModDrv'] == 'ztext': # Fix an inconsistency (in at least the CzeB21 Bible)
                self.confDict['ModDrv'] = 'zText'
            elif self.confDict['ModDrv'] == 'zld': # Fix an inconsistency (in at least FreDAW dictionary)
                self.confDict['ModDrv'] = 'zLD'

        # Tidy things up
        if 'Name' in self.confDict: self.name = self.confDict['Name']
        else:
            logging.error( f"Missing '[…name…]' line at beginning of {self.abbreviation} conf file" )
            self.name = self.abbreviation
        if 'ModDrv' in self.confDict:
            self.modType = self.confDict['ModDrv']
            if self.modType in ('RawText','RawText4','zText','zText4',): self.modCategory = 'Bible' # versified
            elif self.modType in ('RawCom','RawCom4','zCom','zCom4',): self.modCategory = 'Commentary' # versified
            elif self.modType in ('RawLD','RawLD4','zLD',): self.modCategory = 'Dictionary'
            elif self.modType in ('RawGenBook','RawFiles',): self.modCategory = 'General'
            else: logging.warning( f"Unable to handle {self.modType!r} type of {self.abbreviation} Sword module" )
        else:
            logging.critical( f"Missing 'ModDrv=' line in {self.abbreviation} conf file" )
        if 'Encoding' in self.confDict:
            if self.confDict['Encoding'] != 'UTF-8': logging.warning( f"Unexpected {self.confDict['Encoding']!r} encoding for {self.abbreviation} Sword module" )
            self.encoding = 'utf-8' # override the default
            if self.abbreviation in ('ab','barnes','navelinked','dandettebiblen',): self.encoding = 'iso-8859-15' # Not sure how/why they got this wrong!

        # See if we have any new fields
        for key in self.confDict:
            if key not in ALL_SWORD_CONF_FIELD_NAMES:
                if BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"SwordModuleConfiguration.loadConf: Unexpected {self.abbreviation} {key!r} Sword conf key ({self.confDict[key]})" )
                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

        # See if we have to inform the user about anything
        if 'Font' in self.confDict and BibleOrgSysGlobals.debugFlag: logging.warning( f"This program does not load {self.confDict['Font']!r} font yet." )

        # Checked for locked modules
        if 'CipherKey' in self.confDict:
            if self.confDict['CipherKey']:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"SwordModuleConfiguration: {self.name} {self.modCategory} module is unlocked!" )
                self.locked = False
            else:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, f"SwordModuleConfiguration: {self.name} {self.modCategory} module is locked!" )
                self.locked = True

        # Check we got everything we should have
        assert self.name # but self.modCategory will still be None if it's a type of module that we can't handle
    # end of SwordModuleConfiguration.loadConf


    def __str__( self ) -> str:
        """
        This method returns the string representation of a Sword module configuration object.

        @return: the name of a Sword object formatted as a string
        @rtype: string
        """
        result = f"SwordModuleConfiguration for {self.abbreviation}"
        #if self.abbreviation: result += ('\n' if result else '') + "  " + "Abbreviation: " + self.abbreviation
        if self.swordFolder: result += ('\n' if result else '') + "  " + f"Folder: {self.swordFolder}"
        for key,value in self.confDict.items():
            adjKey = "LCSH (Library of Congress Subject Headings)" if key=="LCSH" else key
            if key == "History":
                result += ('\n' if result else '') + "      " + "History:"
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "value", repr(value) )
                if not isinstance( value, list ): value = [value]
                for something in value:
                    if isinstance( something, tuple ):
                        version, historyDescription = something
                        result += ('\n' if result else '') + f"        {version}: {historyDescription}"
                    else:
                        logging.error( f"SwordModuleConfiguration: Got a malformed History string: {something!r}" )
                        if DEBUGGING_THIS_MODULE and BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag: assert False, "We want to stop here"
            elif key not in TECHNICAL_SWORD_CONF_FIELD_NAMES or BibleOrgSysGlobals.verbosityLevel > 2: # Don't bother printing some of the technical keys
                result += ('\n' if result else '') + f"      {adjKey}: {value}"
        return result
    # end of SwordModuleConfiguration:__str__


    def get( self, fieldName ):
        """
        Return the value for fieldname (str) if it's in the configDict (loading from the Sword module .conf file).
        """
        # fnPrint( DEBUGGING_THIS_MODULE, f"SwordModuleConfiguration.get( {fieldName} )" )

        if fieldName in self.confDict: return self.confDict[fieldName]
    # end of SwordModuleConfiguration.get
# end of SwordModuleConfiguration



class SwordModule():
    """
    Class to load and manipulate a Sword module.
    """

    def __init__( self, loadedSwordModuleConfiguration ) -> None:
        """
        Create the Sword Module object.
        """
        # Stored the preloading configuration stuff
        self.SwordModuleConfiguration = loadedSwordModuleConfiguration
        #if BibleOrgSysGlobals.debugFlag:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.SwordModuleConfiguration.modCategory )
            #assert self.SwordModuleConfiguration.modCategory not in ('Bible','Commentary' ) # Fails for calls from subclass
        self.name = self.SwordModuleConfiguration.name

        # Memory tuning parameters
        self.inMemoryFlag = None # Load module parameter will set this to True or False
        self.autoMemoryMaxSize = 40000 # If module is less than this size (40K), we'll load it into memory (set to None to disable)

        # Things we'll fill up later when we load the data
        self.versifiedFlag = None # Set to true if we have book,chapter,verse structuring
        self.dataFilepath = None # Can be a string or a list of strings (indexed in self.swordIndex below)
        # For the following, key is BBB if versified, else it's an UPPER-CASE word or title
        self.swordIndex = {} # Used only if the inMemoryFlag is False
        self.cache = {} # Only used if the inMemoryFlag is False
        self.swordData = {} # Used only if the inMemoryFlag is True
        self.store = None # After load(), points to either self.swordIndex or self.swordData

        # Look how big our data is
        if self.autoMemoryMaxSize and not self.inMemoryFlag:
            if 'InstallSize' in self.SwordModuleConfiguration.confDict:
                installSize = int( self.SwordModuleConfiguration.confDict['InstallSize'] )
                if installSize <= self.autoMemoryMaxSize:
                    self.inMemoryFlag = True
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"    Autoloading small ({installSize}) module into memory" )
                else: vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    Module is too large ({installSize}) for autoloading into memory (>{self.autoMemoryMaxSize})" )
            else: vPrint( 'Verbose', DEBUGGING_THIS_MODULE, "    " + "Module not autoloaded into memory because no InstallSize specified" )
    # end of SwordModule.__init__


    def getName( self ):
        return self.SwordModuleConfiguration.name


    def loadRawLD( self ) -> None:
        """
        Load an uncompressed lexicon / dictionary type module.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "SwordModule.loadRawLD()" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading {self.SwordModuleConfiguration.modCategory} from {self.dataFolder}…" )
        assert self.SwordModuleConfiguration.modType in ('RawLD','RawLD4',)
        assert self.SwordModuleConfiguration.modCategory in ('Dictionary',)
        assert 'CompressType' not in self.SwordModuleConfiguration.confDict
        lengthsize = 4 if self.SwordModuleConfiguration.modType=='RawLD4' else 2
        # Load the index file
        ldData = []
        with open( os.path.join( self.dataFolder, self.filename+'.idx' ), 'rb') as indexFile:
            while True:
                binaryBlock = indexFile.read( 4+lengthsize) # Offset size is always 4
                if not binaryBlock: break # at the end of the file
                offset, length = struct.unpack( 'ii' if self.SwordModuleConfiguration.modType=='RawLD4' else 'ih', binaryBlock )
                ldData.append( (offset, length) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(ldData):,} {'map' if 'Category' in self.SwordModuleConfiguration.confDict and self.SwordModuleConfiguration.confDict['Category']=='Maps' else 'dictionary'} index entries read" )
        # Load the data file
        self.dataFilepath = os.path.join( self.dataFolder, self.filename+'.dat' )
        with open( self.dataFilepath, 'rt', encoding=self.SwordModuleConfiguration.encoding ) as textFile:
            for j, (offset, length) in enumerate(ldData):
                if length:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, offset, length )
                    textFile.seek( offset )
                    chunk = textFile.read( length )
                    chunks = chunk.split( '\n', 1 )
                    assert len(chunks) == 2
                    key, entry = chunks[0].strip().upper(), chunks[1].strip() # Remove unwanted trailing CR/LF chars and make keys UPPER CASE only
                    if key and key[-1]=='\\': key = key[:-1]
                    if self.SwordModuleConfiguration.abbreviation in ('greekhebrew','hebrewgreek','strongsgreek','strongsrealgreek','strongshebrew','strongsrealhebrew',):
                        if len(key)==5 and key.isdigit():
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "adjusting", key )
                            if self.SwordModuleConfiguration.abbreviation in ('greekhebrew','strongsgreek','strongsrealgreek',): key = 'G' + key
                            elif self.SwordModuleConfiguration.abbreviation in ('hebrewgreek','strongshebrew','strongsrealhebrew',): key = 'H' + key
                        elif BibleOrgSysGlobals.debugFlag: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "not adjusting", key )
                    if not self.inMemoryFlag: entry = (offset+chunk.index(entry),len(entry),) # Store the reference, not the actual information
                    if key in self.store: # we've encountered a duplicate
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"      Found duplicate {self.SwordModuleConfiguration.name!r} key in {key}" )
                        try: self.store[key].append( entry )
                        except AttributeError: self.store[key] = [self.store[key], entry ]
                    else: self.store[key] = entry # Most keys only occur once
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(self.store)} {'map' if 'Category' in self.SwordModuleConfiguration.confDict and self.SwordModuleConfiguration.confDict['Category']=='Maps' else 'dictionary'} entries read" )
        if 'Category' in self.SwordModuleConfiguration.confDict and self.SwordModuleConfiguration.confDict['Category']=='Maps':
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"We should really be storing these {self.SwordModuleConfiguration.name} maps somewhere else!" )
        self.expandLD()
    # end of SwordModule.loadRawLD


    def decompressChunk( self, compressedChunk ) -> bytes:
        """
        Decrypt if necessary, and then decompress (using zlib) a chunk of a work.
        """
        #if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "SwordModule.decompressChunk( … )" )


        # The following decryption code is adapted from sapphire.cpp -- the Saphire II stream cipher class.
        #    Dedicated to the Public Domain the author and inventor:
        #    (Michael Paul Johnson).  This code comes with no warranty. Use it at your own risk.
        #    Ported from the Pascal implementation of the Sapphire Stream Cipher 9 December 1994.
        #    Added hash pre- and post-processing 27 December 1994.
        #    Modified initialization to make index variables key dependent,
        #    made the output function more resistant to cryptanalysis, and renamed to Sapphire II 2 January 1995
        # Global decryption variables
        cards = bytearray( 256 )
        rotor = ratchet = avalanche = lastPlain = lastCipher = 0

        #def hashInit():
        #    nonlocal cards, rotor, ratchet, avalanche, lastPlain, lastCipher
        #    rotor, ratchet, avalanche, lastPlain, lastCipher = 1, 3, 5, 7, 11
        #    for j,k in zip( range(0,256), range(255,-1,-1) ): cards[j] = k # Start with cards all in inverse order
        ## end of hashInit

        def keyRand( limit, userKey, keySize, rsum, keyPos ):
            #assert 0 <= keySize < 256
            #assert 0 <= rsum < 256
            #assert 0 <= keyPos < keySize
            if not limit: return 0, rsum, keyPos # Avoid divide by zero error
            retryLimiter, mask = 0, 1
            while mask < limit:
                mask = (mask << 1) + 1
            while True:
                rsum = (cards[rsum] + userKey[keyPos]) & 0xFF
                keyPos += 1
                if keyPos >= keySize:
                    keyPos = 0 # Recycle the user key
                    rsum = (rsum + keySize) & 0xFF # key "aaaa" != key "aaaaaaaa"
                u = mask & rsum
                retryLimiter += 1
                if retryLimiter > 11: u %= limit # Prevent very rare long loops
                if u <= limit: break
            return u, rsum, keyPos
        # end of keyRand

        def initialize( key ) -> None:
            nonlocal cards, rotor, ratchet, avalanche, lastPlain, lastCipher
            # Key size may be up to 256 bytes.
            # Pass phrases may be used directly, with longer length compensating for the low entropy expected in such keys.
            # Alternatively, shorter keys hashed from a pass phrase or generated randomly may be used.
            # For random keys, lengths of from 4 to 16 bytes are recommended, depending on how secure you want this to be.
            if not key: hashInit(); return # If we have been given no key, assume the default hash setup
            cards = bytearray( range( 256 ) ) # Start with cards all in order -- one of each
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, len(cards), cards ); assert False, "We want to stop here"
            # Swap the card at each position with some other card
            keyPos = rsum = 0
            for j in range( 255, -1, -1 ):
                toSwap, rsum, keyPos = keyRand( j, key, len(key), rsum, keyPos )
                cards[j], cards[toSwap] = cards[toSwap], cards[j] # Note the j might equal toSwap
            # Initialise the indices and data dependencies
            #   Indices are set to different values instead of all zero to reduce what is
            #     known about the state of the cards when the first byte is emitted.
            rotor, ratchet, avalanche, lastPlain, lastCipher = cards[1], cards[3], cards[5], cards[7], cards[rsum]
        # end of initialize

        def decryptByte( thisByte ):
            nonlocal cards, rotor, ratchet, avalanche, lastPlain, lastCipher
            # Shuffle the deck a little more
            ratchet = (ratchet + cards[rotor]) & 0xFF
            rotor = (rotor + 1) & 0xFF
            swapTemp = cards[lastCipher]
            cards[lastCipher] = cards[ratchet]
            cards[ratchet] = cards[lastPlain]
            cards[lastPlain] = cards[rotor]
            cards[rotor] = swapTemp
            avalanche = (avalanche + cards[swapTemp]) & 0xFF
            # Output one byte from the state in such a way as to make it
            #   very hard to figure out which one you are looking at
            lastPlain = thisByte ^ cards[(cards[ratchet]+cards[rotor]) & 0xFF] \
                                 ^ cards[cards[(cards[lastPlain] + cards[lastCipher] + cards[avalanche]) & 0xFF]]
            #assert 0 <= lastPlain < 256
            lastCipher = thisByte
            return lastPlain
        # end of decryptByte

        def decryptBlock( thisBytes, keyStr ) -> bytearray:
            initialize( str.encode( keyStr ) )
            result = bytearray()
            for thisByte in thisBytes:
                result.append( decryptByte( thisByte ) )
            return result
        # end of decryptBlock

        if 'CipherKey' in self.SwordModuleConfiguration.confDict and self.SwordModuleConfiguration.confDict['CipherKey']:
            compressedChunk = decryptBlock( compressedChunk, self.SwordModuleConfiguration.confDict['CipherKey'] )
        return zlib.decompress( compressedChunk )
    # end of SwordModule.decompressChunk


    def loadCompressedLD( self ) -> None:
        """
        Load a compressed lexicon / dictionary type module.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "SwordModule.loadCompressedLD()" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading compressed {self.SwordModuleConfiguration.modCategory} from {self.dataFolder}…" )
        assert self.SwordModuleConfiguration.modType in ('zLD',)
        assert self.SwordModuleConfiguration.modCategory in ('Dictionary',)
        assert 'CompressType' in self.SwordModuleConfiguration.confDict
        count, idxData = 0, []
        filepath = os.path.join( self.dataFolder, self.filename+'.idx' )
        if os.path.isfile( filepath ):
            with open( filepath, 'rb') as indexFile:
                while True:
                    count += 1
                    binary8 = indexFile.read(8)
                    if not binary8: break # at the end of the file
                    offset, mixedEntryLength = struct.unpack( "II", binary8 )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, count, 'is', offset, mixedEntryLength )
                    idxData.append( (offset, mixedEntryLength) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(idxData)} {self.SwordModuleConfiguration.modCategory} index pointer entries read" )
        else:
            logging.critical( f"Oops, cannot find {filepath} for {self.SwordModuleConfiguration.name} module" )
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
            return
        if idxData:
            blankCount, LDIndex = 0, {}
            byteCount = 0
            #min1 = min2 = 9999999
            #max1 = max2 = 0
            with open( os.path.join( self.dataFolder, self.filename+'.dat' ), 'rb') as mixedIndexFile:
                for j, (offset, mixedEntryLength) in enumerate(idxData):
                    if mixedEntryLength:
                        mixedIndexFile.seek( offset )
                        mixedChunk = mixedIndexFile.read( mixedEntryLength )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, offset, mixedEntryLength, mixedChunk )
                        stringBit, binaryBit = mixedChunk[:-10], mixedChunk[-8:] # There's a variable length string, then a CRLF, then eight bytes of data
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, stringBit, binaryBit )
                        assert len(binaryBit) == 8
                        blockNumber, blockChunkNumber = struct.unpack( 'II', binaryBit )
                        indexString = stringBit.decode( self.SwordModuleConfiguration.encoding )
                        #if indexString[0]=='N': vPrint( 'Quiet', DEBUGGING_THIS_MODULE, indexString )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "'"+indexString+"'", blockNumber, blockChunkNumber )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "chunk is", "'"+chunk+"'" )
                        #if blockNumber==2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, blockNumber, blockChunkNumber )
                        #if j>50: assert False, "We want to stop here"
                        if indexString in LDIndex:
                            try: LDIndex[indexString].append( (blockNumber,blockChunkNumber,) ) # it's already a list
                            except AttributeError: LDIndex[indexString] = [LDIndex[indexString], (blockNumber,blockChunkNumber,)] # Start a new list with two entries
                        else: LDIndex[indexString] = (blockNumber,blockChunkNumber,)
                        #if blockNumber<min1: min1=blockNumber
                        #if blockNumber>max1: max1=blockNumber
                        #if blockChunkNumber<min2: min2=blockChunkNumber
                        #if blockChunkNumber>max2: max2=blockChunkNumber
                    else:
                        blankCount += 1
                        chunk = ''
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(LDIndex):,} {self.SwordModuleConfiguration.modCategory} index entries read{f' ({blankCount} were blank)' if blankCount else ''}" )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "    ", min1, max1, min2, max2 )
            assert blankCount == 0
            #for test in ("A","ABRAHAM","DAVID",):
            #    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, test, LDIndex[test] )
        if idxData and LDIndex:
            count, dataIndex = 0, []
            filepath = os.path.join( self.dataFolder, self.filename+'.zdx' )
            with open( filepath, 'rb') as indexFile:
                while True:
                    count += 1
                    binary8 = indexFile.read(8)
                    if not binary8: break # at the end of the file
                    offset, compressedLength = struct.unpack( "II", binary8 )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, count, 'is', offset, compressedLength )
                    dataIndex.append( (offset, compressedLength) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(dataIndex):,} {self.SwordModuleConfiguration.modCategory} block index entries read" )
        if idxData and LDIndex and dataIndex:
            blankCount, LDStuffList = 0, []
            byteCount = 0
            if self.inMemoryFlag:
                with open( os.path.join( self.dataFolder, self.filename+'.zdt' ), 'rb') as compressedTextFile:
                    for j, (offset, compressedLength) in enumerate(dataIndex):
                        strings = []
                        if compressedLength:
                            compressedTextFile.seek( offset )
                            compressedChunk = compressedTextFile.read( compressedLength )
                            byteCount += compressedLength
                            uncompressedChunk = self.decompressChunk( compressedChunk )
                            thisCount, = struct.unpack( 'I', uncompressedChunk[0:4])
                            ix = 4
                            for c in range(0, thisCount):
                                offset3, length3 = struct.unpack( 'II', uncompressedChunk[ix:ix+8] )
                                ix += 8
                                thisUncompressedChunk = uncompressedChunk[offset3:offset3+length3-1] # We don't want the NULL on the end
                                try:
                                    thisString = thisUncompressedChunk.decode( self.SwordModuleConfiguration.encoding )
                                except KeyError:
                                    for key, (blockNumber, blockChunkNumber) in LDIndex.items(): # By a slow loop, find the key which points to this entry
                                        if blockNumber==j and blockChunkNumber==c: thisKey = key; break
                                    logging.warning( f"Unable to properly decode {self.SwordModuleConfiguration.encoding} {self.SwordModuleConfiguration.name} {j} {c} chunk for {thisKey}" )
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  ", thisUncompressedChunk[:40] )
                                    thisString = thisUncompressedChunk.decode( self.SwordModuleConfiguration.encoding, 'replace' )
                                assert isinstance( thisString, str )
                                strings.append( thisString )
                        else:
                            blankCount += 1
                        LDStuffList.append( strings )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"    {len(LDStuffList)} compressed {self.SwordModuleConfiguration.modCategory} blocks read{f' ({blankCount} were blank)' if blankCount else ''}" )
                assert blankCount == 0
                # Now save the lexicon/dictionary data in an easily accessible format
                for key, value in LDIndex.items():
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"key='{key}' value={value}" )
                    if isinstance( value, list ): # This key has two entries
                        for j, (blockNumber, blockChunkNumber) in enumerate(value):
                            try:
                                chunk = LDStuffList[blockNumber][blockChunkNumber]
                            except IndexError:
                                logging.error( f"Compressed {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory} skipped non-existing chunk {blockNumber} / {len(LDStuffList)} for {key!r}" )
                                chunk = ''
                            adjKey = f'{key} ({j+1})' if key in self.swordData else key
                            if adjKey in self.swordData:
                                logging.critical( f"About to overwrite data in {self.SwordModuleConfiguration.name} for {adjKey}" )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, key, adjKey, '\n', self.swordData[key] if key in self.swordData else None, '\n', self.swordData[adjKey], '\n', chunk ); assert False, "We want to stop here"
                            assert isinstance( chunk, str )
                            self.swordData[adjKey] = chunk
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "   ", adjKey, "->", chunk )
                    else:
                        blockNumber, blockChunkNumber = value
                        #if blockNumber==311: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Converted blocknumber" ); blockNumber = 'what?' # Special code for isbe commentary
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, key, blockNumber, blockChunkNumber )
                        #if blockNumber>=len(LDStuffList): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Why is blockNumber {blockNumber} too big for {len(LDStuffList)}" )
                        #elif blockChunkNumber>=len(LDStuffList[blockNumber]): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Why is blockChunkNumber {blockChunkNumber} too big for {len(LDStuffList[blockNumber])}" )
                        try:
                            chunk = LDStuffList[blockNumber][blockChunkNumber]
                            assert isinstance( chunk, str )
                            adjKey = f'{key} ({j+1})' if key in self.swordData else key
                            if adjKey in self.swordData:
                                logging.critical( f"About to overwrite data in {self.SwordModuleConfiguration.name} for {adjKey}" )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, key, adjKey, '\n', self.swordData[key] if key in self.swordData else None, '\n', self.swordData[adjKey], '\n', chunk ); assert False, "We want to stop here"
                            self.swordData[adjKey] = chunk.strip()
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "   ", adjKey, "->", chunk )
                        except IndexError:
                            logging.error( f"Compressed {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory} skipped non-existing chunk {blockNumber} / {blockChunkNumber} for {key!r}" )
            else: # we're just loading the index, not the data
                self.dataFilepath = os.path.join( self.dataFolder, self.filename+'.zdt' )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nLDIndex", len(LDIndex), LDIndex )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\ndataIndex", len(dataIndex), dataIndex )
                for j, (key, value) in enumerate(LDIndex.items()):
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "jkv", j, key, value )
                    if isinstance( value, list ): # This key has two entries
                        for k, (blockNumber, blockChunkNumber) in enumerate(value):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "knc", k, blockNumber, blockChunkNumber )
                            try:
                                stuff = dataIndex[blockNumber]
                                entry = (stuff[0], stuff[1], blockNumber, blockChunkNumber,)
                                #try:
                                adjKey = f"{key} ({k+1})" if key in self.swordIndex else key
                                if adjKey in self.swordIndex:
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"About to overwrite data in {self.SwordModuleConfiguration.name} for {key}" )
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, key, adjKey, '\n', self.swordData[key] if key in self.swordData else None, '\n', self.swordData[adjKey], '\n', chunk ); assert False, "We want to stop here"
                                self.swordIndex[adjKey] = entry
                            except IndexError:
                                logging.error( f"YYCompressed {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory} skipped non-existing entry {blockNumber} / {blockChunkNumber} for {key!r}" )
                    else:
                        blockNumber, blockChunkNumber = value
                        #if self.SwordModuleConfiguration.abbreviation == 'invstrongsrealgreek': vPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.SwordModuleConfiguration.abbreviation, j, key, value, blockNumber, blockChunkNumber, len(dataIndex), len(LDIndex) )
                        try:
                            stuff = dataIndex[blockNumber]
                            entry = (stuff[0], stuff[1], blockNumber, blockChunkNumber,)
                            adjKey = f'{key} ({j+1})' if key in self.swordData else key
                            if adjKey in self.swordIndex:
                                logging.critical( f"About to overwrite data in {self.SwordModuleConfiguration.name} for {adjKey}" )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, key, adjKey, '\n', self.swordData[key] if key in self.swordData else None, '\n', self.swordData[adjKey], '\n', chunk ); assert False, "We want to stop here"
                            self.swordIndex[adjKey] = entry
                        except IndexError:
                            logging.error( f"Compressed {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory} skipped non-existing chunk {blockNumber} / {blockChunkNumber} for {key!r}" )
        self.expandLD()
    # end of SwordModule.loadCompressedLD


    def expandLD( self ) -> None:
        """
        Expand a lexicon / dictionary.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "SwordModule.expandLD()" )

        # Make cross-references
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Auto-adding cross-references for {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory}" )
        assert self.store
        newKeys = {}
        for key,data in self.store.items():
            if ';' in key:
                bits = key.split( ';' )
                for bit in bits:
                    newKey = bit.strip()
                    if newKey in self.store:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Went to add {newKey} (from {key!r}) but it was already there" )
                        pass
                    elif newKey in newKeys:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Went to add {newKey} (from {key!r}) but already added it" )
                        oldEntry = newKeys[newKey][:-13] # Remove the ' (auto-added)' bit from the end
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "'"+oldEntry+"'" )
                        newEntry = f"{oldEntry} or '{key!r}' (auto-added)" # Use a double single-quote '' so looks not too terrible but can be parsed again later
                        newKeys[newKey] = newEntry
                    else:
                        newKeys[newKey] = f"See '{key!r}' (auto-added)"
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Auto-added: {newKey} -> {newKeys[newKey]}" )
            elif ' ' in key or ',' in key or '-' in key:
                for j, char in enumerate(key):
                    if char in ( ' ,-' ): break
                #if j==0 or j==len(key)-1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "'"+key+"'", j )
                newKey = key[:j]
                if newKey in self.store:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Went to add {newKey} (from {key!r}) but it was already there" )
                    pass
                elif newKey in newKeys:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Went to add {newKey} (from {key!r}) but already added it" )
                    oldEntry = newKeys[newKey][:-13] # Remove the ' (auto-added)' bit from the end
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "'"+oldEntry+"'" )
                    newEntry = f"{oldEntry} or '{key!r}' (auto-added)"
                    newKeys[newKey] = newEntry
                else:
                    newKeys[newKey] = f"See '{key!r}' (auto-added)"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Auto-added: {newKey} -> {newKeys[newKey]}" )
        for key in newKeys:
            assert key not in self.store
            self.store[key] = newKeys[key] # Add the new keys
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"    {len(newKeys)} new cross-reference keys added to lexicon / dictionary" )
    # end of SwordModule.expandLD


    def loadRawGenBook( self ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "SwordModule.loadRawGenBook()" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading raw general book from {self.dataFolder}…" )
        assert 'CompressType' not in self.SwordModuleConfiguration.confDict
        count, gbIndexIndex = 0, []
        filepath = os.path.join( self.dataFolder, self.filename+'.idx' )
        if os.path.isfile( filepath ):
            with open( filepath, 'rb') as indexFile:
                while True:
                    count += 1
                    binary4 = indexFile.read(4)
                    if not binary4: break # at the end of the file
                    indexOffset, = struct.unpack( "I", binary4 )
                    gbIndexIndex.append( indexOffset )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(gbIndexIndex)} {self.SwordModuleConfiguration.name} genbook index pointer entries read" )
        else:
            logging.critical( f"Oops, cannot find {filepath} for {self.SwordModuleConfiguration.name} module" )
            return
        if gbIndexIndex:
            blankCount, gbIndex = 0, {}
            with open( os.path.join( self.dataFolder, self.filename+'.dat' ), 'rb') as dataFile:
                for j, indexOffset in enumerate(gbIndexIndex):
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, indexOffset )
                    dataFile.seek( indexOffset )
                    chunk = dataFile.read( 210 ) # 150 wasn't enough
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, chunk )
                    num1, num2, num3 = struct.unpack( "iii", chunk[:12] )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, num1, num2, num3 )
                    if j == 0:
                        assert num1 == -1
                        assert num3 == 4 # Not sure what this means
                    else:
                        if 'Category' in self.SwordModuleConfiguration.confDict and self.SwordModuleConfiguration.confDict['Category']=='Maps':
                            assert num1==0 or num1>=4 # Mostly 0, but else divisible by 4
                            assert num3==-1 or num3>=8 # Mostly -1, but else divisible by 4
                        else: # Not maps
                            assert num1==0 or num1>=4 or num1==-1 # 0 or divisible by 4 or -1
                            assert num3==-1 or num3>=8 # -1 or divisible by 4
                    ix = chunk[12:].find( b'\x00' )
                    something = chunk[12:12+ix]
                    endbit, num4, offset, length = b'', -1, -1, -1 # defaults that don't usually occur
                    if something != b'':
                        try:
                            indexString = something.decode( self.SwordModuleConfiguration.encoding )
                        except KeyError:
                            logging.warning( f"Unable to properly decode {self.SwordModuleConfiguration.encoding} {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory} chunk #{j} {offset}->{length}" )
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  ", uncompressedChunk[:40] )
                            indexString = something.decode( self.SwordModuleConfiguration.encoding, 'replace' )
                        #if len(indexString)>100: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, "indexString = ", indexString )
                        endbit = chunk[12+ix+1:12+ix+10+1]
                        assert len(endbit) == 10 # Can occur if the buffer length above is too short
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "endbit", endbit )
                        num4, = struct.unpack( "h", endbit[:2] )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, "num4 =", num4 )
                        if num4 == 8:
                            offset, length = struct.unpack( "ii", endbit[2:] )
                            #num4, offseta, offsetb, lengtha, lengthb = struct.unpack( "h Hh Hh", endbit ) # To get over a Python bug
                            #offset = offsetb*256 + offseta
                            #length = lengthb*256 + lengtha
                            assert offset >= 0
                            assert length >= 0
                        elif num4 == 0:
                            if BibleOrgSysGlobals.verbosityLevel > 0:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "What does num4==0 mean?" )
                            offset = length = None
                        else:
                            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, "num4 =", num4, "offset = ", offset, "length =", length )
                    else: indexString = ''
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, chunk, ix, endbit )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, "num1 =", num1, "num2 =", num2, "num3 =", num3, "'"+indexString+"'", "num4 =", num4, "offset =", offset, "length =", length ) # What do these other numbers mean?
                    if indexString: gbIndex[indexString] = (num1, num2, num3, num4, offset, length,) # ignore the first one
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(gbIndex):,} {self.SwordModuleConfiguration.name} genbook index entries read" )
            if gbIndex: # Load the data file
                if self.inMemoryFlag:
                    with open( os.path.join( self.dataFolder, self.filename+'.bdt' ), 'rt', encoding=self.SwordModuleConfiguration.encoding ) as textFile:
                        for j, key in enumerate(gbIndex):
                            num1, num2, num3, num4, offset, length = gbIndex[key]
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, key, num1, num2, num3, num4 ) # usually num1==0 for map, num1==1280 for others, num2 is div by 4, num3==-1 num4==8
                            if num4 == 8:
                                textFile.seek( offset )
                                entry = textFile.read( length ).strip()
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, entry )
                                if 0: # Save this processing for later
                                    if entry.startswith( key ): entry = entry[len(key):] # Remove the key since we've already got that
                                    entry = entry.lstrip() # Remove spurious CRLFs
                                    if entry.startswith( "<br />"): entry = entry[6:]
                                    entry = entry.strip() # Remove spurious CRLFs
                                    assert entry.startswith( '<img src="/' ) and entry.endswith( '"/>' )
                                    entry = entry[11:-3] # Should now be a relative filename
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, entry )
                                    filepath = os.path.join( self.dataFolder, entry )
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, filepath )
                                    assert os.path.isfile( filepath )
                                adjKey = key.upper()
                                if adjKey in self.swordData: # This is a duplicate
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                                        vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"      Found duplicate genbook {key!r} (from {self.SwordModuleConfiguration.name!r}) key in {adjKey}" )
                                    try: self.swordData[adjKey].append( entry )
                                    except KeyError: self.swordData[adjKey] = [self.swordData[adjKey], entry ]
                                else: self.swordData[adjKey] = entry # Most keys only occur once
                            elif BibleOrgSysGlobals.verbosityLevel > 0:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "What does num4==0 mean here?" )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(self.swordData)} genbook entries loaded" )
                else: # we just need to load the index
                    self.dataFilepath = os.path.join( self.dataFolder, self.filename+'.bdt' )
                    for j, key in enumerate(gbIndex):
                        num1, num2, num3, num4, offset, length = gbIndex[key]
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, key, num1, num2, num3, num4 ) # usually num1==0 for map, num1==1280 for others, num2 is div by 4, num3==-1 num4==8
                        entry = offset, length
                        if num4 == 8:
                            adjKey = key.upper()
                            if adjKey in self.swordIndex: # This is a duplicate
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"      Found duplicate genbook {key!r} (from {self.SwordModuleConfiguration.name!r}) key in {adjKey}" )
                                try: self.swordIndex[adjKey].append( entry )
                                except AttributeError: self.swordIndex[adjKey] = [self.swordIndex[adjKey], entry ]
                            else: self.swordIndex[adjKey] = entry # Most keys only occur once
                        else:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "What does num4==0 mean here?" )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 3:
                        dPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(self.swordIndex)} genbook index entries loaded" )
    # end of SwordModule.loadRawGenBook


    def createChapterOffsets( self, versificationString ) -> None:
        """
        Create a list of chapter offsets (organised by book) to allow direct access to the chapter information.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModule.createChapterOffsets( {versificationString} )" )

        # Now build an index for each book:
        #   0 is the work header
        #   1 is the first book intro
        #   2 is the first chapter header
        #   3 is the first verse in the first chapter, etc.
        #
        from BibleOrgSys.Formats.SwordVersifications import SWORD_VERSIFICATIONS
        if versificationString not in SWORD_VERSIFICATIONS:
            logging.critical( f"Unknown {self.SwordModuleConfiguration.abbreviation!r} versification scheme for {versificationString} -- using KJV" )
            versificationString = 'KJV'

        # Setup containers that we will fill
        self.bookVerseCounts:dict[str,tuple[int,...]] = {} # The number of verses in each chapter for each BBB
        self.OTIndex, self.NTIndex = [], []
        self.OTList, self.NTList = [], []
        for testamentBooks,testamentIndex,testamentList in zip( SWORD_VERSIFICATIONS[versificationString], (self.OTIndex,self.NTIndex), (self.OTList,self.NTList) ):
            testamentIndex += [('FRT','0','0'), ('FRT','0','0')] # Allow for headings of work and testament
            for swordBookCode,verseCounts in testamentBooks:
                BBB = bos_books_codes_py.osis_book_code_to_bos_book_code( swordBookCode )
                testamentList.append( BBB )
                self.bookVerseCounts[BBB] = verseCounts
                testamentIndex.append( (BBB,'0','0') ) # The book introduction
                for C,numVerses in enumerate( verseCounts, start=1 ):
                    testamentIndex += [(BBB,str(C),str(V)) for V in range( numVerses+1 )] # Verse 0 is the chapter heading
    # end of SwordModule.createChapterOffsets


    def loadVersifiedBibleData( self, requestedBBB:BookCode|None=None ) -> None:
        """
        Loads data from a Sword module that is structured into chapters and verses.

        Can load either one or all (if requestedBBB=None) books.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModule.loadVersifiedBibleData( {requestedBBB} ) with {self.inMemoryFlag}" )
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag:
            assert self.SwordModuleConfiguration.modType in VERSIFIED_SWORD_MODULE_TYPES
            assert self.SwordModuleConfiguration.modCategory in ('Bible','Commentary','General',)

        self.versifiedFlag = True
        #if 'Versification' in self.SwordModuleConfiguration.confDict and self.SwordModuleConfiguration.confDict['Versification']!='KJV':
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Versification:", self.SwordModuleConfiguration.confDict['Versification'] )
        self.createChapterOffsets( self.SwordModuleConfiguration.confDict['Versification'] if 'Versification' in self.SwordModuleConfiguration.confDict else 'KJV' )
        processTestaments = (('ot','OT',),('nt','NT',),)

        if requestedBBB:
            if requestedBBB not in self.bookVerseCounts:
                logging.critical( f"No data available for {self.SwordModuleConfiguration.name} book {requestedBBB}" )
                return
            processTestaments = (('ot','OT',),) if requestedBBB in self.OTList else (('nt','NT',),)

        if 'CompressType' in self.SwordModuleConfiguration.confDict:
            assert self.SwordModuleConfiguration.confDict['CompressType'] in ('ZIP',) # LZSS not tested yet with zlib
            if self.SwordModuleConfiguration.confDict['BlockType'] == 'BOOK':
                unit, letter = 'book', 'b'
            elif self.SwordModuleConfiguration.confDict['BlockType'] == 'CHAPTER':
                unit, letter = 'chapter', 'c'
                if self.SwordModuleConfiguration.abbreviation in ('byz','tr','whnu',): letter = 'b' # Seems like a module bug
            else:
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

            totalIdxCount = 0
            for testament,Testament in processTestaments: # load OT then NT files
                idxCount, bookData = 0, []
                bookIndexFilepath = os.path.join( self.dataFolder, f"{testament}.{letter}zs" )
                if os.path.isfile( bookIndexFilepath ):
                    with open( bookIndexFilepath, 'rb') as indexFile1: # These are book index entries
                        while True:
                            idxCount += 1
                            binary12 = indexFile1.read(12)
                            if not binary12: break # at the end of the file
                            blockOffset, compressedLength, uncompressedLength = struct.unpack( "III", binary12 )
                            #if count==1 and bookNum!=0:
                            #    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Seem to be lacking booknum zero for {self.SwordModuleConfiguration.name}" ) # This will mess up our indexing
                            #    vssData.append( (0, 0, 0) )
                            bookData.append( (blockOffset, compressedLength, uncompressedLength) )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(bookData):,} {Testament} {self.SwordModuleConfiguration.modCategory} book index entries read" )
                    #assert len(bookData) == 1+39
                    totalIdxCount += idxCount
                logging.info( f"No {Testament} data available for {self.SwordModuleConfiguration.name} module" )
                if bookData:
                    count, vssData = 0, []
                    entryFormat = '<III' if self.SwordModuleConfiguration.modType.endswith( '4' ) else '<IIH'
                    verseIndexFilepath = os.path.join( self.dataFolder, f"{testament}.{letter}zv" ) # These are verse index entries
                    minBN, maxBN = 99999, -1
                    with open( verseIndexFilepath, 'rb') as indexFile2:
                        while True:
                            count += 1
                            binaryBlock = indexFile2.read( struct.calcsize( entryFormat ) )
                            if not binaryBlock: break # at the end of the file
                            blockNumber, verseOffset, verseLength = struct.unpack( entryFormat, binaryBlock ) # Book block number sometimes starts at 0, 1 is usually Genesis for OT
                            if blockNumber < minBN: minBN = blockNumber
                            if blockNumber > maxBN: maxBN = blockNumber
                            vssData.append( (blockNumber, verseOffset, verseLength) )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(vssData):,} {Testament} {self.SwordModuleConfiguration.modCategory} verse index entries read" )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.SwordModuleConfiguration.abbreviation, testament, minBN, maxBN )
                    #self.SwordModuleConfiguration.confDict['MinimumBlockNumber'] = minBN
                    #self.SwordModuleConfiguration.confDict['MaximumBlockNumber'] = maxBN
                    assert minBN == 0
                    if 0 and self.SwordModuleConfiguration.confDict['BlockType'] == 'CHAPTER':
                        if self.SwordModuleConfiguration.abbreviation == 'barnes':
                            assert maxBN <= (0 if testament=='ot' else 259) # What is all this extra stuff???
                        elif self.SwordModuleConfiguration.abbreviation == 'calvincommentaries':
                            assert maxBN <= (795 if testament=='ot' else 438)
                        elif self.SwordModuleConfiguration.abbreviation == 'clarke':
                            assert maxBN <= (928 if testament=='ot' else 259)
                        elif self.SwordModuleConfiguration.abbreviation == 'dutkant':
                            assert maxBN <= (926 if testament=='ot' else 259)
                        elif self.SwordModuleConfiguration.abbreviation == 'gerelb1871':
                            assert maxBN <= (134864294 if testament=='ot' else 134864294) # Massive!!! I wonder if this is -1 or something???
                        elif self.SwordModuleConfiguration.abbreviation == 'jfb':
                            assert maxBN <= (968 if testament=='ot' else 282)
                        elif self.SwordModuleConfiguration.abbreviation == 'kd':
                            assert maxBN <= (54 if testament=='ot' else 27)
                        elif self.SwordModuleConfiguration.abbreviation == 'kretzmann':
                            assert maxBN <= (965 if testament=='ot' else 287)
                        elif self.SwordModuleConfiguration.abbreviation == 'luther':
                            assert maxBN <= (122 if testament=='ot' else 122)
                        elif self.SwordModuleConfiguration.abbreviation == 'lxx':
                            assert maxBN <= (928 if testament=='ot' else 0)
                        elif self.SwordModuleConfiguration.abbreviation == 'mhc':
                            assert maxBN <= (967 if testament=='ot' else 286)
                        elif self.SwordModuleConfiguration.abbreviation == 'netnotes':
                            assert maxBN <= (920 if testament=='ot' else 27)
                        elif self.SwordModuleConfiguration.abbreviation == 'netnotesfree':
                            assert maxBN <= (920 if testament=='ot' else 259)
                        elif self.SwordModuleConfiguration.abbreviation == 'rwp':
                            assert maxBN <= (286 if testament=='ot' else 286)
                        elif self.SwordModuleConfiguration.abbreviation == 'scofield':
                            assert maxBN <= (38 if testament=='ot' else 134546869)
                        elif self.SwordModuleConfiguration.abbreviation == 'tdavid':
                            assert maxBN <= (150 if testament=='ot' else 0)
                        elif self.SwordModuleConfiguration.abbreviation == 'vulgate_clem':
                            assert maxBN <= (44 if testament=='ot' else 26)
                    if vssData:
                        blankCount = 0
                        lastBBB = None
                        thisBookCVData = {}
                        filepath = os.path.join( self.dataFolder, f"{testament}.{letter}zz" )
                        if self.inMemoryFlag:
                            blockStuff = []
                            byteCount = 0
                            with open( filepath, 'rb') as compressedTextFile: # This is the compressed verse data (in book size chunks)
                                for j, (blockOffset, compressedLength, uncompressedLength) in enumerate(bookData):
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, Testament, j, blockOffset, compressedLength, uncompressedLength )
                                    if compressedLength:
                                        compressedTextFile.seek( blockOffset )
                                        compressedChunk = compressedTextFile.read( compressedLength )
                                        byteCount += compressedLength
                                        #try:
                                        uncompressedChunk = self.decompressChunk( compressedChunk )
                                        #except:
                                        #    logging.error( f"Unable to decompress {self.SwordModuleConfiguration.name} {Testament} {self.SwordModuleConfiguration.modCategory} {unit} chunk #{j} {compressedLength}->{uncompressedLength}" )
                                        #    uncompressedLength, uncompressedChunk = 0, b''
                                        assert len(uncompressedChunk) == uncompressedLength
                                        try:
                                            uncompressedChunk.decode( self.SwordModuleConfiguration.encoding ) # Just a check
                                            chunk = uncompressedChunk
                                            #if testament=='nt' and j>250: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n', j, chunk )
                                        except UnicodeDecodeError:
                                            logging.warning( f"Unable to properly decode {self.SwordModuleConfiguration.encoding} {self.SwordModuleConfiguration.name} {Testament} {self.SwordModuleConfiguration.modCategory} {unit} chunk #{j} {compressedLength}->{uncompressedLength}" )
                                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                                                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  ", uncompressedChunk[:40] )
                                            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                                            chunk = uncompressedChunk
                                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, self.SwordModuleConfiguration.name, self.SwordModuleConfiguration.encoding, chunk )
                                    else:
                                        blankCount += 1
                                        chunk = b''
                                    blockStuff.append( chunk )
                            assert blankCount == 0
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(blockStuff)} {Testament} {self.SwordModuleConfiguration.modCategory} book entries read{f' ({blankCount} were blank)' if blankCount else ''}" )
                            blankCount = 0
                            for k, (blockNumber,verseOffset,verseLength,) in enumerate(vssData):
                                ref = self.convertOTIndexToReference( k ) if testament=='ot' else self.convertNTIndexToReference( k )
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, k, verseOffset, verseLength, ref )
                                assert ref is not None
                                BBB, C, V = ref
                                if BBB != lastBBB: # we're on to a new book
                                    if thisBookCVData:
                                        self.swordData[lastBBB] = thisBookCVData
                                        thisBookCVData = {}
                                    lastBBB = BBB
                                if requestedBBB and BBB != requestedBBB: continue # Ignore other books
                                if verseLength:
                                    try: chunk = blockStuff[blockNumber][verseOffset:verseOffset+verseLength].decode( self.SwordModuleConfiguration.encoding, 'replace' )
                                    except IndexError:
                                        logging.error( f"Compressed {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory} {unit} skipped non-existing chunk {blockNumber} / {verseOffset} for {verseLength!r}" )
                                        chunk = ''
                                else:
                                    blankCount += 1
                                    chunk = ''
                                thisBookCVData[(C,V,)] = chunk.strip()
                            if thisBookCVData: self.swordData[BBB] = thisBookCVData # Save final entry
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(vssData)} {Testament} {self.SwordModuleConfiguration.modCategory} entries loaded{f' ({blankCount} were blank)' if blankCount else ''}" )
                        else: # we're just making an index
                            for k, (blockNumber,verseOffset,verseLength,) in enumerate(vssData):
                                ref = self.convertOTIndexToReference( k ) if testament=='ot' else self.convertNTIndexToReference( k )
                                #if k>8240: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, k, verseOffset, verseLength, ref ) # Rev 22:21 is k=8245
                                if ref is not None: # it's valid
                                    BBB, C, V = ref
                                    if BBB != lastBBB: # we're on to a new book
                                        if thisBookCVData:
                                            self.swordIndex[lastBBB] = (filepath,thisBookCVData,)
                                            thisBookCVData = {}
                                        lastBBB = BBB
                                    if requestedBBB and BBB != requestedBBB: continue # Ignore other books
                                    #thisBookCVData[(C,V,)] = (bookData[blockNumber][0],bookData[blockNumber][1],bookData[blockNumber][2],verseOffset,verseLength,)
                                    try:
                                        thisBookCVData[(C,V,)] = (bookData[blockNumber][0],bookData[blockNumber][1],bookData[blockNumber][2],verseOffset,verseLength,)
                                    except IndexError:
                                        logging.error( f"Ignored invalid CV info for {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory} {Testament} {BBB} {C}:{V}" )
                                else: logging.critical( f"Ignored invalid vss info for {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory} {Testament} {BBB} {C}:{V}" )
                            if thisBookCVData: self.swordIndex[BBB] = (filepath,thisBookCVData,) # Save final entry
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(vssData)} {Testament} {self.SwordModuleConfiguration.modCategory} index entries loaded" )
            if not totalIdxCount:
                logging.critical( f"No data available for compressed {self.SwordModuleConfiguration.name} module" )

        else: # module is not compressed
            entryFormat = '<II' if self.SwordModuleConfiguration.modType.endswith( '4' ) else '<IH'
            totalCount = 0
            for testament,Testament in processTestaments: # load OT then NT files
                vssCount, vssData = 0, []
                filepath = os.path.join( self.dataFolder, testament+'.vss' )
                if os.path.isfile( filepath ):
                    with open( filepath, 'rb') as indexFile: # This file contains offset,verseLength indexes into the main data file
                        while True:
                            vssCount += 1
                            binaryBlock = indexFile.read( struct.calcsize( entryFormat ) )
                            if not binaryBlock: break # at the end of the file
                            verseOffset, verseLength = struct.unpack( entryFormat, binaryBlock )
                            vssData.append( (verseOffset, verseLength) )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                        vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {len(vssData):,} {Testament} {self.SwordModuleConfiguration.modCategory} index entries read" )
                    totalCount += vssCount
                else:
                    logging.info( f"No {Testament} data available for {self.SwordModuleConfiguration.name} module" )
                if vssData:
                    blankCount = 0
                    thisBookCVData = {}
                    lastBBB = None
                    filepath = os.path.join( self.dataFolder, testament )
                    if self.inMemoryFlag:
                        with open( filepath, 'rb' ) as textFile: # Load all the Bible text into self.swordData
                            for j, (verseOffset, verseLength) in enumerate(vssData):
                                if verseLength:
                                    textFile.seek( verseOffset )
                                    chunk = textFile.read( verseLength ).decode( self.SwordModuleConfiguration.encoding, 'replace' )
                                else:
                                    blankCount += 1
                                    chunk = ''
                                ref = self.convertOTIndexToReference( j ) if testament=='ot' else self.convertNTIndexToReference( j )
                                if ref is None:
                                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "ref is None:", self.SwordModuleConfiguration.abbreviation, testament, j, verseOffset, verseLength )
                                    logging.error( f"Ignoring {Testament} entry" )
                                else:
                                    BBB, C, V = ref
                                    if BBB != lastBBB: # we're on to a new book
                                        if thisBookCVData:
                                            self.swordData[lastBBB] = thisBookCVData
                                            thisBookCVData = {}
                                        lastBBB = BBB
                                    if requestedBBB and BBB != requestedBBB: continue # Ignore other books
                                    thisBookCVData[(C,V,)] = chunk.strip()
                            if thisBookCVData: self.swordData[lastBBB] = thisBookCVData
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {j+1-blankCount} {Testament} {self.SwordModuleConfiguration.modCategory} entries loaded{f' ({blankCount} were blank)' if blankCount else ''}" )
                    else: # we're just making an index
                        for j, (verseOffset, verseLength,) in enumerate(vssData):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, verseOffset, verseLength )
                            ref = self.convertOTIndexToReference( j ) if testament=='ot' else self.convertNTIndexToReference( j )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, verseOffset, verseLength, ref )
                            if ref is None:
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "ref is None:", self.SwordModuleConfiguration.abbreviation, testament, j, verseOffset, verseLength )
                                logging.error( f"Ignoring {Testament} entry" )
                            else:
                                BBB, C, V = ref
                                if BBB != lastBBB: # we're on to a new book
                                    if thisBookCVData:
                                        self.swordIndex[lastBBB] = (filepath,thisBookCVData,)
                                        thisBookCVData = {}
                                    lastBBB = BBB
                                if requestedBBB and BBB != requestedBBB: continue # Ignore other books
                                thisBookCVData[(C,V,)] = (verseOffset,verseLength,)
                        if thisBookCVData: self.swordIndex[lastBBB] = (filepath,thisBookCVData,) # Save final entry
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"    {j+1} {Testament} {self.SwordModuleConfiguration.modCategory} index entries loaded" )
            if not totalCount:
                logging.critical( f"No data available for {self.SwordModuleConfiguration.name} module" )
    # end of SwordModule.loadVersifiedBibleData


    def loadBooks( self, inMemoryFlag:bool=False ) -> bool|None:
        """
        Load the Sword module index into memory (and possibly also the data)
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModule.loadBooks( {inMemoryFlag} )" )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n\nSwIndex", self.swordIndex )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n\nSwData", self.swordData )
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag:
            assert not self.swordIndex and not self.swordData # Shouldn't be loaded already

        self.inMemoryFlag = inMemoryFlag

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Loading {self.SwordModuleConfiguration.abbreviation!r} module…" )
        self.store = self.swordData if self.inMemoryFlag else self.swordIndex
        if self.SwordModuleConfiguration.locked:
            logging.critical( f"Program doesn't handle locked modules yet: {self.SwordModuleConfiguration.abbreviation}" )
            return
        if not self.SwordModuleConfiguration.modType: return # Assume an error of some sort is already given in loadConf()
        if BibleOrgSysGlobals.verbosityLevel > 2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Module name is {self.SwordModuleConfiguration.name}." )
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Module type is {self.SwordModuleConfiguration.modType}." )
            if 'Versification' in self.SwordModuleConfiguration.confDict: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Versification scheme is {self.SwordModuleConfiguration.confDict['Versification']}." )
            if BibleOrgSysGlobals.verbosityLevel > 3 or BibleOrgSysGlobals.debugFlag:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Category is {self.SwordModuleConfiguration.confDict['Category']}." if 'Category' in self.SwordModuleConfiguration.confDict else "    " + "No category." )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Feature is {self.SwordModuleConfiguration.confDict['Feature']}." if 'Feature' in self.SwordModuleConfiguration.confDict else "    " + "No feature." )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Module encoding is {self.SwordModuleConfiguration.encoding}." )

        self.dataFolder = os.path.normpath( os.path.join( self.SwordModuleConfiguration.swordFolder, self.SwordModuleConfiguration.confDict['DataPath'] ) )
        self.filename = ''
        if not os.path.isdir( self.dataFolder ):
            self.dataFolder = os.path.normpath( os.path.join( self.dataFolder, '../' ) ) # Seems that some modules put the filename here also
            ix = self.SwordModuleConfiguration.confDict['DataPath'].rfind( '/' )
            self.filename = self.SwordModuleConfiguration.confDict['DataPath'][ix+1:]
        if self.dataFolder[-1] not in ('/','\\',): self.dataFolder += os.sep # We like folder names to end with the separator character

        if self.SwordModuleConfiguration.modType in ('RawText','RawText4','RawFiles',): # it's an uncompressed Bible
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading uncompressed Bible from {self.dataFolder}…" )
            assert 'CompressType' not in self.SwordModuleConfiguration.confDict
            if 'BlockType' in self.SwordModuleConfiguration.confDict: assert self.SwordModuleConfiguration.confDict['BlockType'] in ('BOOK',)
            if self.SwordModuleConfiguration.modType!='RawFiles':
                try: assert self.SwordModuleConfiguration.confDict['SourceType'] in ('OSIS','ThML','Plain',)
                except KeyError: pass # Doesn't seem to matter if it's missing
            self.loadVersifiedBibleData()

        elif self.SwordModuleConfiguration.modType in ('zText','zText4',): # it's a compressed Bible
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading compressed Bible from {self.dataFolder}…" )
            assert 'CompressType' in self.SwordModuleConfiguration.confDict
            assert self.SwordModuleConfiguration.confDict['CompressType'] in ('ZIP',)
            assert self.SwordModuleConfiguration.confDict['BlockType'] in ('BOOK','CHAPTER',)
            if 'SourceType' in self.SwordModuleConfiguration.confDict: assert self.SwordModuleConfiguration.confDict['SourceType'] in ('OSIS','ThML','GBF','Plaintext',)
            self.loadVersifiedBibleData()

        elif self.SwordModuleConfiguration.modType in ('RawCom','RawCom4',): # it's an uncompressed commentary
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading uncompressed commentary from {self.dataFolder}…" )
            assert 'CompressType' not in self.SwordModuleConfiguration.confDict
            self.loadVersifiedBibleData()

        elif self.SwordModuleConfiguration.modType in ('zCom','zCom4',): # it's a compressed commentary
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading compressed commentary from {self.dataFolder}…" )
            assert 'CompressType' in self.SwordModuleConfiguration.confDict
            self.loadVersifiedBibleData()

        elif self.SwordModuleConfiguration.modType in ('RawLD','RawLD4',): # it's an uncompressed lexicon/dictionary
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading uncompressed dictionary from {self.dataFolder}…" )
            assert 'CompressType' not in self.SwordModuleConfiguration.confDict
            self.loadRawLD()

        elif self.SwordModuleConfiguration.modType == 'zLD': # it's a compressed lexicon/dictionary
            self.loadCompressedLD()

        elif self.SwordModuleConfiguration.modType == 'RawGenBook': # it's an uncompressed commentary
            self.loadRawGenBook()

        else:
            logging.critical( f"Unknown {self.SwordModuleConfiguration.modType!r} module type" )
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, self )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Index size: {BibleOrgSysGlobals.totalSize( self.swordIndex )}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Data size: {BibleOrgSysGlobals.totalSize( self.swordData )}" )

        if self.store: return True
    # end of SwordModule.loadBooks


    def loadBook( self, BBB:BookCode, inMemoryFlag:bool=False ) -> bool|None:
        """
        Load the Sword module index into memory (and possibly also the data)
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModule.loadBook( {BBB}, {inMemoryFlag} )" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n\nSwIndex", self.swordIndex )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\n\nSwData", self.swordData )
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag:
            assert not self.swordIndex and not self.swordData # Shouldn't be loaded already

        self.inMemoryFlag = inMemoryFlag

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Loading {BBB!r} book {self.SwordModuleConfiguration.abbreviation}…" )
        self.store = self.swordData if self.inMemoryFlag else self.swordIndex
        if self.SwordModuleConfiguration.locked:
            logging.critical( f"Program doesn't handle locked modules yet: {self.SwordModuleConfiguration.abbreviation}" )
            return
        if not self.SwordModuleConfiguration.modType: return # Assume an error of some sort is already given in loadConf()
        if BibleOrgSysGlobals.verbosityLevel > 2:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Module name is {self.SwordModuleConfiguration.name}." )
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Module type is {self.SwordModuleConfiguration.modType}." )
            if 'Versification' in self.SwordModuleConfiguration.confDict: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Versification scheme is {self.SwordModuleConfiguration.confDict['Versification']}." )
            if BibleOrgSysGlobals.verbosityLevel > 3 or BibleOrgSysGlobals.debugFlag:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Category is {self.SwordModuleConfiguration.confDict['Category']}." if 'Category' in self.SwordModuleConfiguration.confDict else "    " + "No category." )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Feature is {self.SwordModuleConfiguration.confDict['Feature']}." if 'Feature' in self.SwordModuleConfiguration.confDict else "    " + "No feature." )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Module encoding is {self.SwordModuleConfiguration.encoding}." )

        self.dataFolder = os.path.normpath( os.path.join( self.SwordModuleConfiguration.swordFolder, self.SwordModuleConfiguration.confDict['DataPath'] ) )
        self.filename = ''
        if not os.path.isdir( self.dataFolder ):
            self.dataFolder = os.path.normpath( os.path.join( self.dataFolder, '../' ) ) # Seems that some modules put the filename here also
            ix = self.SwordModuleConfiguration.confDict['DataPath'].rfind( '/' )
            self.filename = self.SwordModuleConfiguration.confDict['DataPath'][ix+1:]
        if self.dataFolder[-1] not in ('/','\\',): self.dataFolder += os.sep # We like folder names to end with the separator character

        if self.SwordModuleConfiguration.modType in ('RawText','RawText4','RawFiles',): # it's an uncompressed Bible
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading uncompressed Bible from {self.dataFolder}…" )
            assert 'CompressType' not in self.SwordModuleConfiguration.confDict
            if 'BlockType' in self.SwordModuleConfiguration.confDict: assert self.SwordModuleConfiguration.confDict['BlockType'] in ('BOOK',)
            if self.SwordModuleConfiguration.modType!='RawFiles':
                try: assert self.SwordModuleConfiguration.confDict['SourceType'] in ('OSIS','ThML','Plain',)
                except KeyError: pass # Doesn't seem to matter if it's missing
            self.loadVersifiedBibleData( BBB )

        elif self.SwordModuleConfiguration.modType in ('zText','zText4',): # it's a compressed Bible
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading compressed Bible from {self.dataFolder}…" )
            assert 'CompressType' in self.SwordModuleConfiguration.confDict
            assert self.SwordModuleConfiguration.confDict['CompressType'] in ('ZIP',)
            assert self.SwordModuleConfiguration.confDict['BlockType'] in ('BOOK','CHAPTER',)
            if 'SourceType' in self.SwordModuleConfiguration.confDict: assert self.SwordModuleConfiguration.confDict['SourceType'] in ('OSIS','ThML','GBF','Plaintext',)
            self.loadVersifiedBibleData( BBB )

        elif self.SwordModuleConfiguration.modType in ('RawCom','RawCom4',): # it's an uncompressed commentary
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading uncompressed commentary from {self.dataFolder}…" )
            assert 'CompressType' not in self.SwordModuleConfiguration.confDict
            self.loadVersifiedBibleData( BBB )

        elif self.SwordModuleConfiguration.modType in ('zCom','zCom4',): # it's a compressed commentary
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading compressed commentary from {self.dataFolder}…" )
            assert 'CompressType' in self.SwordModuleConfiguration.confDict
            self.loadVersifiedBibleData( BBB )

        elif self.SwordModuleConfiguration.modType in ('RawLD','RawLD4','zLD',): # it's a lexicon/dictionary
            logging.critical( "Lexicons/Dictionaries don't have Bible books!" )

        elif self.SwordModuleConfiguration.modType == 'RawGenBook': # it's an uncompressed commentary
            logging.critical( "Genbooks don't have Bible books!" )

        else:
            logging.critical( f"Unknown {self.SwordModuleConfiguration.modType!r} module type" )
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, self )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Index size: {BibleOrgSysGlobals.totalSize( self.swordIndex )}" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Data size: {BibleOrgSysGlobals.totalSize( self.swordData )}" )

        if self.store: return True
    # end of SwordModule.loadBook


    def __str__( self ) -> str:
        """
        This method returns the string representation of a Sword module object.

        @return: the name of a Sword object formatted as a string
        @rtype: string
        """
        result = f"SwordModule for {self.SwordModuleConfiguration.abbreviation}"
        #if self.SwordModuleConfiguration.abbreviation: result += ('\n' if result else '') + "  " + "Abbreviation: " + self.SwordModuleConfiguration.abbreviation
        if self.SwordModuleConfiguration.swordFolder: result += ('\n' if result else '') + "  " + f"Folder: {self.SwordModuleConfiguration.swordFolder}"
        result += ('\n' if result else '') + "  " + f"Loaded into memory: {self.inMemoryFlag}"
        for key,value in self.SwordModuleConfiguration.confDict.items():
            adjKey = "LCSH (Library of Congress Subject Headings)" if key=="LCSH" else key
            if key == "History":
                result += ('\n' if result else '') + "      " + "History:"
                if not isinstance( value, list ): value = [value]
                for version,historyDescription in value:
                    result += ('\n' if result else '') + f"        {version}: {historyDescription}"
            elif key not in TECHNICAL_SWORD_CONF_FIELD_NAMES or BibleOrgSysGlobals.verbosityLevel > 2: # Don't bother printing some of the technical keys
                result += ('\n' if result else '') + f"      {adjKey}: {value}"
        return result
    # end of SwordModule.__str__


    def getType( self ):
        return self.SwordModuleConfiguration.modType
    def getMarkup( self ):
        return self.SwordModuleConfiguration.confDict['SourceType']
    def getEncoding( self ):
        return self.SwordModuleConfiguration.encoding


    def getDescription( self ) -> str:
        """
        """
        return "XYZ!"
    # end of SwordModule.getDescription


    def convertOTIndexToReference( self, indexNumber ):
        """
        Given an OT index number, convert it to a BBB,C,V reference (no suffix field)

        Returns the 3-tuple or None.
        """
        try: return self.OTIndex[indexNumber]
        except IndexError:
            logging.critical( f"convertOTIndexToReference: No {indexNumber} indexNumber in OTIndex of length {len(self.OTIndex)}" )
    # end of SwordModule.convertOTIndexToReference


    def convertNTIndexToReference( self, indexNumber ):
        """
        Given an NT index number, convert it to a BBB,C,V reference (no suffix field)

        Returns the 3-tuple or None.
        """
        try: return self.NTIndex[indexNumber]
        except IndexError:
            logging.critical( f"convertNTIndexToReference: No {indexNumber} indexNumber in NTIndex of length {len(self.NTIndex)}" )
    # end of SwordModule.convertNTIndexToReference


    def getRawVersifiedData( self, reference ):
        """
        Returns the raw data for the given Bible reference.
        """
        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"SwordModule.getRawVersifiedData( {reference} )" )
            assert self.versifiedFlag
            assert self.SwordModuleConfiguration.modType in VERSIFIED_SWORD_MODULE_TYPES

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "getRawVersifiedData:", reference )
        if len(reference)==3: (BBB,c,v), s = reference, ''
        else: BBB,c,v, s = reference
        if self.inMemoryFlag: # it's easy -- we already have all the data
            try: return self.swordData[BBB][(c,v,)]
            except KeyError: return None
        elif BBB in self.swordIndex: # ok, we have to load the data from the file (or maybe from cache)
            try: filepath,indexData = self.swordIndex[BBB]
            except KeyError:
                logging.warning( f"Book {BBB} doesn't seem to be included in {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory}" )
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                return None # if the book isn't included in this module
            try: indexInfo = indexData[(c,v,)]
            except KeyError:
                logging.error( f"Reference {c}:{v} doesn't seem to exist in book {BBB} of {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory}" )
                return None
            if 'CompressType' in self.SwordModuleConfiguration.confDict:
                if self.SwordModuleConfiguration.confDict['BlockType'] == 'BOOK':
                    unit = "book"
                elif self.SwordModuleConfiguration.confDict['BlockType'] == 'CHAPTER':
                    unit = "chapter"
                else:
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, indexInfo )
                fileOffset, compressedLength, uncompressedLength, verseOffset, verseLength = indexInfo
                if compressedLength and verseLength:
                    if (BBB,fileOffset) in self.cache:
                        uncompressedChunk, cachedTime = self.cache[(BBB,fileOffset)]
                    else: # it's not cached
                        with open( filepath, 'rb') as compressedTextFile: # This is the compressed verse data (in book or chapter size chunks)
                            compressedTextFile.seek( fileOffset )
                            compressedChunk = compressedTextFile.read( compressedLength )
                        #try:
                        uncompressedChunk = self.decompressChunk( compressedChunk )
                        self.cache[(BBB,fileOffset)] = (uncompressedChunk,time.time(),)
                        #except:
                        #    logging.error( f"Unable to decompress {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory} chunk {compressedLength}->{uncompressedLength}" )
                        #    uncompressedLength, uncompressedChunk = 0, b''
                        #    assert False, "We want to stop here"
                    assert len(uncompressedChunk) == uncompressedLength
                    verseText = uncompressedChunk[verseOffset:verseOffset+verseLength].decode( self.SwordModuleConfiguration.encoding, 'replace' )
                    if '\ufffd' in verseText: logging.warning( f"Unable to properly decode {self.SwordModuleConfiguration.encoding} {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory} at {BBB} {c}:{v}" )
                    return verseText
                return ''
            else: # it's not compressed
                verseOffset, verseLength = indexInfo
                if verseLength:
                    with open( filepath, 'rb' ) as textFile:
                        textFile.seek( verseOffset )
                        verseText = textFile.read( verseLength ).decode( self.SwordModuleConfiguration.encoding, 'replace' )
                    return verseText
                else: return ''
    # end of SwordModule.getRawVersifiedData


    def getRawDictData( self, word ):
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModule.getRawDictData( {word} )" )

        if self.inMemoryFlag: # it's easy -- we already have all the data
            try: result = self.swordData[word]
            except KeyError: return None
            assert isinstance( result, str ) or isinstance( result, list )
            return result
        else: # we only have the index in memory
            try: indexInfo = self.swordIndex[word]
            except KeyError: return None
            if isinstance( indexInfo, str ) and indexInfo.endswith( ' (auto-added)' ): return indexInfo # This extra cross-referencing was added by us
            if 'CompressType' in self.SwordModuleConfiguration.confDict:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, indexInfo )
                fileOffset, compressedLength, blockNumber, blockChunkNumber = indexInfo
                if compressedLength:
                    if fileOffset in self.cache:
                        uncompressedChunk, cachedTime = self.cache[fileOffset]
                    else: # it's not cached
                        with open( self.dataFilepath, 'rb') as compressedTextFile: # This is the compressed data (in book size chunks)
                            compressedTextFile.seek( fileOffset )
                            compressedChunk = compressedTextFile.read( compressedLength )
                        uncompressedChunk = self.decompressChunk( compressedChunk )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, uncompressedChunk )
                        self.cache[fileOffset] = (uncompressedChunk,time.time(),)
                    thisCount, = struct.unpack( 'I', uncompressedChunk[0:4])
                    ix = 4
                    for c in range(0, thisCount):
                        offset3, length3 = struct.unpack( 'II', uncompressedChunk[ix:ix+8] )
                        ix += 8
                        thisUncompressedChunk = uncompressedChunk[offset3:offset3+length3-1] # We don't want the NULL on the end
                        try:
                            thisString = thisUncompressedChunk.decode( self.SwordModuleConfiguration.encoding )
                        except KeyError:
                            #for key, (fO, cL, blockNumber, blockChunkNumber) in self.swordIndex.items(): # By a slow loop, find the key which points to this entry
                            #    if blockNumber==j and blockChunkNumber==c: thisKey = key; break
                            logging.warning( f"Unable to properly decode {self.SwordModuleConfiguration.encoding} {self.SwordModuleConfiguration.name} chunk for {word}" )
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  ", thisUncompressedChunk[:40] )
                            thisString = thisUncompressedChunk.decode( self.SwordModuleConfiguration.encoding, 'replace' )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, c, ix, thisString )
                        if c == blockChunkNumber: break
                        # Spurious??? chunk = uncompressedChunk.decode( self.SwordModuleConfiguration.encoding, 'replace' )
                    assert isinstance( thisString, str )
                    return thisString.strip()
                return ''
            else: # it's not compressed
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, indexInfo )
                if isinstance( indexInfo, list ):
                    chunks = []
                    for offset, length in indexInfo:
                        if length:
                            with open( self.dataFilepath, 'rt', encoding=self.SwordModuleConfiguration.encoding ) as textFile:
                                textFile.seek( offset )
                                chunk = textFile.read( length )
                            assert isinstance( chunk, str )
                            chunks.append( chunk.strip() )
                    return chunks
                else:
                    offset, length = indexInfo
                    if length:
                        try:
                            with open( self.dataFilepath, 'rt', encoding=self.SwordModuleConfiguration.encoding ) as textFile:
                                textFile.seek( offset )
                                chunk = textFile.read( length )
                        except IOError:
                            logging.critical( f"Chunk read error for {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory} looking for {word!r}" )
                            if self.SwordModuleConfiguration.abbreviation=='zhhanzi': # my bug here somewhere??? XXXX
                                chunk = ''
                            else:
                                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
                        assert isinstance( chunk, str )
                        return chunk.strip()
                    else: return ''
    # end of SwordModule.getRawDictData


    #def XXXpreprocessRawGenBookEntry( self, key, rawEntry ):
        #assert False, "We want to stop here" # Not used coz should be part of filtering
        #def preprocessRawGenBookEntryHelper( key, rawEntry ):
            #entry = rawEntry
            #if entry.startswith( key ): entry = entry[len(key):] # Remove the key since we've already got that
            #entry = entry.lstrip() # Remove spurious CRLFs
            #if entry.startswith( "<br />"): entry = entry[6:]
            #entry = entry.strip() # Remove spurious CRLFs
            #if entry.startswith('<img src="/') and entry.endswith('"/>'):
                #entry = entry[11:-3] # Should now be a relative filename
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, entry )
                #filepath = os.path.join( self.dataFolder, entry )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, filepath )
                #assert os.path.isfile( filepath )
            #else: filepath = None
            #if entry!=rawEntry or filepath is not None:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nRaw entry in {self.SwordModuleConfiguration.abbreviation} for {key}: {rawEntry}" )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, filepath, entry )
                #assert False, "We want to stop here"
            #return entry, filepath
        ## end of SwordModule.preprocessRawGenBookEntryHelper

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nRaw entry in {self.SwordModuleConfiguration.abbreviation} for {key}: {rawEntry}" )
        #if isinstance( rawEntry, list ):
            #results = []
            #for entry in rawEntry:
                #results.append( preprocessRawGenBookEntryHelper( key, entry ) )
            #return results
        #else: return preprocessRawGenBookEntryHelper( key, rawEntry )
    ## end of SwordModule.preprocessRawGenBookEntry


    def filterToHTML( self, rawData, BBB:BookCode|None=None, C:str|None=None, V:str|None=None ):
        """
        Does preprocessing on the raw data from the module.

        Note: not all module types have BCV references.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModule.filterToHTML( {rawData} )" )

        #assert not self.versifiedFlag # for now
        if rawData is None: return None
        if isinstance( rawData, list ):
            results = []
            for rawEntry in rawData:
                results.append( self.filterToHTML( rawEntry ) ) # recursive call
            return results

        # This is where the real work is done
        elif isinstance( rawData, str ):
            data = rawData.strip()
            if 'SourceType' in self.SwordModuleConfiguration.confDict:
                if self.SwordModuleConfiguration.confDict['SourceType'] == 'ThML':
                    # What do we do here??? …… XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXxxxxxxxxxxxxxxxxxxxx
                    return data
                elif self.SwordModuleConfiguration.confDict['SourceType'] == 'OSIS':
                    # What do we do here??? …… XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXxxxxxxxxxxxxxxxxxxxx
                    return data
                elif self.SwordModuleConfiguration.confDict['SourceType'] == 'GBF':
                    # What do we do here??? …… XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXxxxxxxxxxxxxxxx
                    return data
                else:
                    logging.critical( f"Missing filterToHTML SourceType code for {self.SwordModuleConfiguration.confDict['SourceType']}" )
                    return data
            # else
            logging.critical( f"Missing SourceType field for filterToHTML for {self.name}" )
            return data

        else:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "filterToHTML rawData is ", rawData ) # unexpected data type
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
    # end of SwordModule.filterToHTML


    def filterToUSFM( self, rawData, BBB:BookCode, C:str, V ):
        """
        Does preprocessing on the raw data from the module.
        """
        from BibleOrgSys.Formats.SwordResources import filterOSISVerseLine, filterGBFVerseLine, filterTHMLVerseLine

        if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"SwordModule.filterToUSFM( {rawData} )" )
            assert self.versifiedFlag # only makes sense for versified data
            assert self.SwordModuleConfiguration.modCategory == 'Bible' # USFM doesn't really make sense for commentaries

        if rawData is None: return None
        if isinstance( rawData, list ):
            results = []
            for rawEntry in rawData:
                results.append( self.filterToUSFM( rawEntry ) ) # recursive call
            return results

        # This is where the real work is done
        elif isinstance( rawData, str ):
            data = rawData.strip()
            if 'SourceType' in self.SwordModuleConfiguration.confDict:
                if self.SwordModuleConfiguration.confDict['SourceType'] == 'OSIS':
                    ## What do we do here??? …… XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXxxxxxxxxxxxxxxxxxxxx
                    #return data
                    return filterOSISVerseLine( data, self.SwordModuleConfiguration.abbreviation, BBB, C, V )
                elif self.SwordModuleConfiguration.confDict['SourceType'] == 'GBF':
                    #if data: data = data.replace('<FI>','\\add ').replace('<Fi>','\\add*')
                    #if data: data = data.replace('<CM>','') # What is this?
                    ##if '<' in data: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{rawData!r} is now {data!r}" ); assert False, "We want to stop here"
                    #return data
                    return filterGBFVerseLine( data, self.SwordModuleConfiguration.abbreviation, BBB, C, V )
                elif self.SwordModuleConfiguration.confDict['SourceType'] == 'ThML':
                ##    #if data: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "ThML data is", data )
                    ## What do we do here??? … XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXxxxxxxxxxxxxxxxxxxxx
                    #return data
                    return filterTHMLVerseLine( data, self.SwordModuleConfiguration.abbreviation, BBB, C, V )
                elif self.SwordModuleConfiguration.confDict['SourceType'] in ('Plaintext','Plain',):
                    # Should be nothing to do here
                    return data
                else:
                    logging.critical( f"Missing filterToUSFM SourceType code for {self.SwordModuleConfiguration.confDict['SourceType']}" )
                    return data
            # else
            # We need to display less of these errors
            #logging.critical( f"Missing SourceType field for filterToUSFM for {self.name}" )
            return data

        else:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "filterToUSFM rawData is ", rawData ) # unexpected data type
            if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
    # end of SwordModule.filterToUSFM



    def test( self, testArray=None ) -> dict|None:
        """
        Temporary code (should be in test suite).

        Determines the type of module and tries to run an appropriate test.

        If the testArray is given, compares the results with those in the dictionary.
        """
        foundAny = False
        if testArray is None: ourTestArray = {}
        if self.versifiedFlag:
            assert self.SwordModuleConfiguration.modType in VERSIFIED_SWORD_MODULE_TYPES
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nTest Results:" )
            shortTest = (('GEN','1','1',''),('GEN','1','2',''),('GEN','1','3',''),('MAT','1','1',''),('JHN','3','16',''),('REV','1','1','', ),('REV','22','20','', ),('REV','22','21','', ),)
            longTest  = (('GEN','1','1',''),('GEN','1','2',''),('GEN','1','3',''),('PSA','1','1',''),('PSA','150','2',''),('DAN','1','1',''),('MAL','4','5',''),('MAL','4','6',''), \
                        ('SIR','1','1',''),
                        ('MAT','1','1',''),('MAT','1','2',''),('MAT','2','1',''),('MAT','3','1',''),('MAT','28','20',''), \
                        ('MRK','1','1',''),('MRK','1','2',''),('MRK','2','1',''),('MRK','16','20',''), \
                        ('JHN','1','1',''),('JHN','3','16',''), \
                        ('LUK','1','1',''),('ACT','1','1',''),('ROM','1','1',''),('TH1','1','1',''), \
                        ('PE1','1','1',''),('JN1','1','1',''),('JN2','1','1',''),('JN3','1','1',''),('JN3','1','14',''),('JDE','1','1',''), \
                        ('REV','1','1',''),('REV','1','2',''),('REV','1','3',''),('REV','22','1',''),('REV','22','20',''),('REV','22','21',''),('LAO','1','1',''),)
            #specificTest = (('REV','1','2',''),)
            specificTest = (('MAT','3','15',''),('MAT','3','16',''),('MAT','3','17',''),('MAT','4','1',''),('MAT','4','2',''),)
            ourFilter = self.filterToUSFM if self.SwordModuleConfiguration.modCategory=='Bible' else self.filterToHTML
            for ref in specificTest:
                if ref[:3] in self.OTIndex or ref[:3] in self.NTIndex: # Some versification systems don't contain all of the test references
                    BBB,c,v,s = ref
                    assert not s
                    result = ourFilter( self.getRawVersifiedData( ref ), BBB, c, v )
                    if result: foundAny = True
                    if (result and BibleOrgSysGlobals.verbosityLevel > 1) or BibleOrgSysGlobals.verbosityLevel > 2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{'\n' if result and len(result)>500 else ''}{self.SwordModuleConfiguration.name} {BBB} {c}:{v}={result}" )
                    if testArray is None: ourTestArray[ref] = result
                    elif result != testArray[ref]:
                        logging.error( f"test gave different result for {ref}:\n  was {testArray[ref]}\n  now {result}" )
                else: logging.warning( f"This BCV reference {ref} is not valid in the {self.SwordModuleConfiguration.confDict['Versification'] if 'Versification' in self.SwordModuleConfiguration.confDict else 'KJV'} versification system." )
            if not foundAny:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, len(self.store), sorted(self.store.keys()) )
                logging.warning( f"Couldn't find any relevant information in the {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory}" )
                if self.SwordModuleConfiguration.abbreviation in ('personal',): pass # Personal module can be empty
                else:
                    if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here"
        elif self.SwordModuleConfiguration.modType in ('RawLD','RawLD4','zLD','RawGenBook',):
            EnglishTestWords = ('ADAM','BAPTISM','BETHLEHEM','CAMEL','CONSUL','DAY','FAITH','GARDEN OF EDEN','GOLD','INSPIRE', \
                                'MAGGI','MOSES','NOAH','PALESTINE','REPENT','SABBATH','TARSHISH','UR','WOLF','ZUZIM', )
            # This next one has less usual words and foreign language words
            extraTestWords = ('1','1. BEGINNINGS','1. KAPITEL','50', \
                                'A','ABOUT','ABIDE_WITH_ME','AF','ARCHY','BANANA','BOOK I','CHAPTER 2','CONTENTS','DEN','DOCTOR','DOS','EIGHT','END', \
                                'FOR','GAN','GOAT','HE_LEADETH_ME','HERETICS','HIMMELFAHRT','I','INDEX','INTRODUCTION','KITAB','LLAMA','LONG', \
                                'MAP','MATA','NUN','ONION','PREFACE','RADAR','RIGNA','SERMON','SONNTAG','SOURCE','TABLE OF CONTENTS', \
                                'THE DEAD SEA','THESES','TILA','TITRE','UNA','V','VISA','WOMAN','YAHUDI','YARD','YEBO','YOD','ZOHAR','ZOPHAI', \
                                ':CE=O','鹅卵石', \
                                'مشر و سینا' )
            GreekTestWords = ('Α','ἈΑΡΏΝ','ἈΒΡΑΆΜ','ἌΦΕΝΟΣ','ΔΙΆΒΟΛΟΣ','ἸΑΚΏΒ','ὈΦΘΑΛΜΟΔΟΥΛΕΊΑ','ΣΥΝΤΕΛΈΩ','ΦΥΣΆΩ','ὨΤΊΟΝ','ὨΦΈΛΕΙΑ','ὨΦΕΛΈΩ','ὨΦΈΛΙΜΟΣ',)
            StrongsGreekNumbers = ('G00000','G00001','G01001','G02002','G03003','G04004','G05005','G05624','G06006',)
            GreekParsings = ('A-NSN','I-NPF','S-2DPM','V-ADS-3P','X-NSN',)
            HebrewTestWords = ('אב','אבגתא','זעם','כּמהם','מרעה','עריף','שׁמם','תּשׁעה','תּשׁעים','תּתּני',)
            StrongsHebrewNumbers = ('H00000','H00001','H01001','H02002','H03003','H04004','H05005','H06006','H07007','H08008','H08674','H09009',)
            StrongTest = ('G1234','H1234','ἌΣΤΟΡΓΟΣ','ΠΡΟΈΡΧΟΜΑΙ','צלוּלO','תּענית',)
            Dates = ('01.01','02.02','02.29','03.03','04.04','05.05','06.06','07.07','08.08','09.09','10.10','11.11','12.12','12.31',)
            testWords = EnglishTestWords # default
            if self.SwordModuleConfiguration.abbreviation == 'autenrieth': testWords = GreekTestWords
            elif self.SwordModuleConfiguration.abbreviation == 'greekhebrew': testWords = StrongsGreekNumbers
            elif self.SwordModuleConfiguration.abbreviation == 'hebrewgreek': testWords = StrongsHebrewNumbers
            elif self.SwordModuleConfiguration.abbreviation == 'liddellscott': testWords = GreekTestWords
            elif self.SwordModuleConfiguration.abbreviation == 'strong': testWords = StrongTest
            elif 'Feature' in self.SwordModuleConfiguration.confDict:
                if self.SwordModuleConfiguration.confDict['Feature']=='GreekDef':
                    testWords = GreekTestWords
                    if self.SwordModuleConfiguration.abbreviation in ('strongsgreek','strongsrealgreek',): testWords = StrongsGreekNumbers
                elif self.SwordModuleConfiguration.confDict['Feature']=='GreekParse': testWords = GreekParsings
                elif self.SwordModuleConfiguration.confDict['Feature']=='HebrewDef':
                    testWords = HebrewTestWords
                    if self.SwordModuleConfiguration.abbreviation in ('strongshebrew','strongsrealhebrew',): testWords = StrongsHebrewNumbers
                elif self.SwordModuleConfiguration.confDict['Feature']=='DailyDevotion': testWords = Dates
            for word in testWords:
                entry = self.filterToHTML( self.getRawDictData( word ) )
                if testArray is None: ourTestArray[word] = entry
                elif entry != testArray[word]:
                    logging.error( f"{self.SwordModuleConfiguration.name} test gave different result for {word}:\n  was {testArray[word]}\n  now {entry}" )
                if entry is None:
                    if BibleOrgSysGlobals.verbosityLevel>2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, no entry in {self.SwordModuleConfiguration.name} for {word!r}" )
                else:
                    foundAny = True
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, word, entry )
                    if isinstance( entry, list ):
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, word, stuff ); assert False, "We want to stop here"
                        if BibleOrgSysGlobals.verbosityLevel > 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{self.SwordModuleConfiguration.name} {word}:" )
                            for j,string in enumerate( entry ):
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{j+1}/ {word}: {string}" )
                    elif entry.endswith( ' (auto-added)' ): # It goes something like "See 'ARCHY (2)' or 'ARCHY (1)' (auto-added)"
                        bits = entry.split( "''" )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, len(bits), bits )
                        if BibleOrgSysGlobals.verbosityLevel > 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{word}:" )
                            count = 1
                            for i in range(1, len(bits), 2): # Display all the referred entries
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, i, bits[i] )
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{count}/ {bits[i]}: {self.store[bits[i]]}" )
                                count += 1
                    else: vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\n{word}: {entry}" )
            if not foundAny:
                for word in extraTestWords:
                    entry = self.filterToHTML( self.getRawDictData( word ) )
                    if testArray is None: ourTestArray[word] = entry
                    elif entry != testArray[word]:
                        logging.error( f"{self.SwordModuleConfiguration.name} test gave different result for {word}:\n  was {testArray[word]}\n  now {entry}" )
                    if entry is None:
                        if BibleOrgSysGlobals.verbosityLevel>2: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, no entry in {self.SwordModuleConfiguration.name} for {word!r}" )
                    else:
                        foundAny = True
                        #if self.SwordModuleConfiguration.modType=='RawGenBook': entry = self.preprocessRawGenBookEntry( word, entry )
                        if isinstance( entry, list ):
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, word, stuff ); assert False, "We want to stop here"
                            if BibleOrgSysGlobals.verbosityLevel > 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{self.SwordModuleConfiguration.name} {word}:" )
                                for j,string in enumerate( entry ):
                                    #if self.SwordModuleConfiguration.modType=='RawGenBook': filename, string = string # unpack the tuple for this case
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{j+1}/ {word}: {string}" )
                        elif isinstance( entry, str) and entry.endswith( ' (auto-added)' ): # It goes something like "See 'ARCHY (2)' or 'ARCHY (1)' (auto-added)"
                            bits = entry.split( "''" )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, len(bits), bits )
                            if BibleOrgSysGlobals.verbosityLevel > 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n{word}:" )
                                count = 1
                                for i in range(1, len(bits), 2): # Display all the referred entries
                                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, i, bits[i] )
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{count}/ {bits[i]}: {self.store[bits[i]]}" )
                                    count += 1
                        else: vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\n{word}: {entry}" )
            if not foundAny:
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                    vPrint( 'Info', DEBUGGING_THIS_MODULE, len(self.store), sorted(self.store.keys()) )
                logging.warning( f"Couldn't find any relevant information in the {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory}" )
                #assert False, "We want to stop here"
        else:
            logging.error( f"Don't know how to test {self.SwordModuleConfiguration.modType!r} module type" ); assert False, "We want to stop here"
        if testArray is None: return ourTestArray
    # end of SwordModule.test
# end of class SwordModule



BACKSLASH = '\\'
OSIS_TOKEN_RE = re.compile( r'<[^>]*>|[^<]+' )
OSIS_ATTRIBUTE_RE = re.compile( r'''([\w:]+)=(?:"([^"]*)"|'([^']*)')''' )
STRONGS_NUMBER_RE = re.compile( r'([GH])0*(\d+)' )
OSIS_CHARACTER_MARKERS = { 'transChange':'add', 'divineName':'nd', 'foreign':'tl', 'inscription':'sc', 'signed':'sig' }
OSIS_HI_MARKERS = { 'italic':'it', 'bold':'bd', 'emphasis':'em', 'small-caps':'sc', 'super':'sup', 'x-superscript':'sup', 'acrostic':'qac', 'underline':'em', 'normal':'no' }
OSIS_SEG_MARKERS = { 'keyword':'k', 'otPassage':'qt', 'x-selah':'qs', 'x-transChange':'add' }
OSIS_TITLE_MARKERS = { 'psalm':'d', 'acrostic':'qa', 'parallel':'r', 'scope':'sr', 'chapter':'cl' }
OSIS_WORD_ATTRIBUTES = { 'morph':'x-morph', 'type':'x-wType', 'src':'x-src', 'gloss':'x-gloss', 'xlit':'x-xlit' } # We also handle lemma and savlm
OPENING_MARKER_RE = re.compile( r' ?\\\+?[a-z]+\d? ' ) # e.g., '\\ft ' or '\\+nd '
OSIS_LINE_MARKER_RE = re.compile( r'(?:m|mi|nb|pc|pr|cls|pmo?|pmc|pmr|po|lit|pi\d?|ph\d?|q[rc]|qm\d?|b)' ) # The x- types used for paragraphs that aren't \\p

class OSISVerseImporter:
    """
    Adds the OSIS entries (one per verse) from a Sword module to a book, as USFM lines.

    One object must be used for the whole book, because red-letter text can cross verses.
    """
    def __init__( self, thisBook ) -> None:
        self.thisBook = thisBook
        self.inJesusWords = False
    # end of OSISVerseImporter.__init__


    def addEntry( self, rawVerse:str, C:str, V:str ) -> None:
        """
        V is '0' for a chapter heading (or C is also '0' for a book heading).
        """
        self.C, self.V = C, V
        self.needVerseNumber = V != '0'
        self.marker = None # The marker for the current line, or None if it's a continuation or not yet known
        self.pieces:list[str] = []
        self.openMarkers:list[str] = [] # USFM character markers
        self.elements:list[tuple[str,str,int]] = [] # (tag, closingAction, startIndex)
        self.divTypes:list[str] = []
        self.inNote = self.inTitle = self.afterTitle = False
        if self.inJesusWords: self.__openCharacterMarker( 'wj' )

        for token in OSIS_TOKEN_RE.findall( rawVerse ):
            if token[0] != '<': self.__addText( html.unescape( token ).replace( '\\', '' ) )
            elif token.startswith( '</' ): self.__closeElement( token[2:-1].strip() )
            elif token[1] not in '!?': self.__openElement( token )
        while self.elements: self.__closeElement( self.elements[-1][0] ) # Shouldn't be necessary for well-formed entries
        self.__finishLine()
    # end of OSISVerseImporter.addEntry


    def __addText( self, text:str ) -> None:
        """
        Any space at the start of the text has to go before the marker(s) that we've just added,
            e.g., '<rdg>the morning was</rdg> etc.' must give '\\fqa the morning was \\ft etc.'
            because a space after a marker is only part of the marker.
        """
        if text[:1].isspace() and text.strip():
            index = len( self.pieces )
            while index and OPENING_MARKER_RE.fullmatch( self.pieces[index-1] ): index -= 1
            if index < len(self.pieces): self.pieces[index] = ' ' + self.pieces[index].lstrip()
        self.pieces.append( text )
    # end of OSISVerseImporter.__addText


    def __openCharacterMarker( self, marker:str ) -> None:
        self.pieces.append( f"\\{'+' if self.openMarkers or self.inNote else ''}{marker} " )
        self.openMarkers.append( marker )

    def __closeCharacterMarker( self, attributes:str='' ) -> None:
        marker = self.openMarkers.pop()
        self.pieces.append( f"{attributes}\\{'+' if self.openMarkers or self.inNote else ''}{marker}*" )


    def __finishLine( self, nextMarker:str|None=None ) -> None:
        """
        Add what we have so far to the book, and get ready for a line with the next marker.
        """
        markersToReopen = self.openMarkers[:]
        while self.openMarkers: self.__closeCharacterMarker()
        text = ''.join( self.pieces )
        while True: # Remove character fields that ended up with nothing in them
            newText = re.sub( r'\\(\+?[a-z]+\d?) \s*\\\1\*', '', text )
            newText = re.sub( r'\\(\+?(?!str\b)[a-z]+\d?) ((?:\s*\\str [^\\]*\\str\*)+\s*)\\\1\*', r'\2', newText ) # Only has Strong's numbers without any words
            if newText == text: break
            text = newText
        text = ' '.join( text.split() )
        self.pieces = []

        isTitle = self.marker is not None and self.inTitle
        if text and self.needVerseNumber and not isTitle:
            if self.marker: self.__addLine( self.marker, '' )
            self.thisBook.addLine( 'v', f'{self.V} {text}' )
            self.needVerseNumber = False
        elif text: # The rest of a verse needs a new paragraph if it follows a heading
            self.__addLine( self.marker or ('ip' if self.V=='0' else 'p' if self.afterTitle else 'v~'), text )
        elif self.marker and not isTitle: self.__addLine( self.marker, '' )
        if text or nextMarker: self.afterTitle = isTitle and self.V!='0' and not self.needVerseNumber
        self.marker = nextMarker
        for marker in markersToReopen: self.__openCharacterMarker( marker )
    # end of OSISVerseImporter.__finishLine


    def __addLine( self, marker:str, text:str ) -> None:
        rawLines = self.thisBook._rawLines
        if not text and (marker=='ip' or rawLines and tuple(rawLines[-1]) == (marker,'')): return # Don't want it twice
        if text and rawLines and tuple(rawLines[-1]) == (marker,''): rawLines.pop()
        self.thisBook.addLine( marker, text )
    # end of OSISVerseImporter.__addLine


    def __openElement( self, token:str ) -> None:
        """
        Handle an opening or self-closing element.
        """
        isEmpty = token.endswith( '/>' )
        tag = token[1:].split( None, 1 )[0].rstrip( '/>' )
        attributes = { name:html.unescape( value1 or value2 ) for name,value1,value2 in OSIS_ATTRIBUTE_RE.findall( token ) }
        attributeType, subType = attributes.get( 'type', '' ), attributes.get( 'subType', '' )
        isEnd = 'eID' in attributes
        action = '' # What we need to do when it closes
        if not isEnd: self.__countNotKept( tag, attributes )

        if tag == 'note':
            if isEmpty or (attributeType!='crossReference' and attributeType.startswith( 'x-strongs' )):
                if not isEmpty: action = 'delete'
            else:
                isXref = attributeType == 'crossReference'
                self.pieces.append( '\\x - \\xt ' if isXref else '\\f + \\ft ' )
                self.inNote = 'x' if isXref else 'f'
                action = 'note'
        elif self.inNote:
            if tag == 'reference' and attributeType == 'source': action = 'source'
            elif tag in ('catchWord','q') and self.inNote == 'f' and not isEmpty: self.pieces.append( '\\fq ' ); action = 'ft'
            elif tag == 'rdg' and self.inNote == 'f' and not isEmpty: self.pieces.append( '\\fqa ' ); action = 'ft'
            elif tag == 'seg' and attributeType == 'x-label' and self.inNote == 'f': self.pieces.append( '\\fl ' ); action = 'ft'
            elif tag == 'hi' and attributeType in OSIS_HI_MARKERS and not isEmpty: self.__openCharacterMarker( OSIS_HI_MARKERS[attributeType] ); action = 'char'
            elif tag == 'divineName' and not isEmpty: self.__openCharacterMarker( 'nd' ); action = 'char'
            elif tag == 'reference' and attributeType == 'x-bookName' and not isEmpty: self.__openCharacterMarker( 'bk' ); action = 'char'
            elif tag in ('lb','p','l','div'): self.pieces.append( ' ' )
        elif tag == 'title' and not isEmpty:
            if attributes.get( 'canonical' ) == 'true' and self.C != '0' and not attributeType: marker = 'd'
            elif attributeType in OSIS_TITLE_MARKERS: marker = OSIS_TITLE_MARKERS[attributeType]
            else:
                level = attributes.get( 'level', '1' )
                if level not in ('1','2','3','4'): level = '1'
                divType = self.divTypes[-1] if self.divTypes else ''
                if attributeType == 'main' or (self.C=='0' and divType in ('','book')): marker = f'mt{level}'
                elif self.C == '0': marker = f'is{level}'
                elif divType == 'majorSection': marker = f'ms{level}'
                elif divType == 'subSection': marker = 's2'
                else: marker = f's{level}'
            action = f'title {self.marker or ""}' # So we can go back to what we had
            if ''.join( self.pieces ).strip(): self.__finishLine( marker )
            else: self.marker = marker
            self.inTitle = True
        elif tag == 'div' or (tag=='p' and not isEmpty) or (tag=='milestone' and attributeType in ('x-p','x-extra-p')) \
        or (tag=='lb' and attributeType=='x-begin-paragraph'):
            if tag == 'div' and attributeType not in ('x-p','paragraph'):
                if isEnd:
                    if self.divTypes and attributeType in ('',self.divTypes[-1]): self.divTypes.pop()
                elif subType != 'x-preverse':
                    self.divTypes.append( attributeType )
                    if attributeType == 'introduction' or self.marker is None: self.__finishLine()
            elif isEnd: self.__finishLine()
            else:
                paragraphType = (subType or (attributeType if tag=='p' else '')).removeprefix( 'x-' )
                self.__finishLine( paragraphType if OSIS_LINE_MARKER_RE.fullmatch( paragraphType ) else 'ip' if self.C=='0' else 'p' )
        elif tag == 'l':
            level = attributes.get( 'level', '1' )
            if isEnd: self.__finishLine()
            else:
                self.__finishLine( f"q{level if level in ('1','2','3','4') else '1'}" )
                if not isEmpty: action = 'line'
        elif tag == 'item' and not isEmpty:
            level = attributeType[-1:] if attributeType[-1:] in ('1','2','3','4') else '1'
            self.__finishLine( f"{'io' if self.C=='0' else 'li'}{level}" )
            action = 'line'
        elif tag == 'row' and not isEmpty: self.__finishLine( 'tr' ); self.columnNumber = 0; action = 'line'
        elif tag == 'cell' and not isEmpty:
            self.columnNumber = getattr( self, 'columnNumber', 0 ) + 1
            self.pieces.append( f"\\{'th' if attributes.get('role')=='label' else 'tc'}{self.columnNumber} " )
        elif tag == 'speaker' and not isEmpty: self.__finishLine( 'sp' ); self.inTitle = True; action = 'title '
        elif tag == 'q':
            if attributes.get( 'who' ) == 'Jesus':
                if attributes.get( 'marker' ) and not isEnd: self.pieces.append( attributes['marker'] )
                if isEnd or ('sID' not in attributes and isEmpty):
                    if 'wj' in self.openMarkers: self.__closeThrough( 'wj' )
                    self.inJesusWords = False
                elif 'wj' not in self.openMarkers:
                    self.__openCharacterMarker( 'wj' )
                    if isEmpty: self.inJesusWords = True
                    else: action = 'char'
                if attributes.get( 'marker' ) and isEnd: self.pieces.append( attributes['marker'] )
            elif attributes.get( 'marker' ): self.pieces.append( attributes['marker'] )
        elif tag == 'milestone':
            if attributeType == 'x-usfm-cp' and attributes.get( 'n' ): self.thisBook.addLine( 'cp', attributes['n'] )
            elif attributeType == 'cQuote' and attributes.get( 'marker' ): self.pieces.append( attributes['marker'] )
            elif attributeType == 'line': self.pieces.append( ' ' )
        elif tag == 'lb': self.pieces.append( ' ' )
        elif tag == 'w' and isEmpty: self.__addWordlessNumbers( attributes )
        elif isEmpty: pass # e.g., chapter and verse milestones
        elif tag in OSIS_CHARACTER_MARKERS: self.__openCharacterMarker( OSIS_CHARACTER_MARKERS[tag] ); action = 'char'
        elif tag == 'hi': self.__openCharacterMarker( OSIS_HI_MARKERS.get( attributeType, 'it' ) ); action = 'char'
        elif tag == 'seg' and attributeType in OSIS_SEG_MARKERS: self.__openCharacterMarker( OSIS_SEG_MARKERS[attributeType] ); action = 'char'
        elif tag == 'reference' and attributeType == 'x-bookName': self.__openCharacterMarker( 'bk' ); action = 'char'
        elif tag == 'w' and 'w' not in self.openMarkers:
            wordAttributes = self.__getWordAttributes( attributes )
            if wordAttributes:
                self.__openCharacterMarker( 'w' )
                action = f'word |{wordAttributes}'
                self.wordAttributes = attributes # In case it turns out not to have any words

        if not isEmpty: self.elements.append( (tag, action, len(self.pieces)) )
    # end of OSISVerseImporter.__openElement


    def __getStrongsNumbers( self, attributes:dict[str,str] ) -> list[str]:
        numbers:list[str] = []
        for bit in f"{attributes.get( 'lemma', '' )} {attributes.get( 'savlm', '' )}".split():
            if ':' in bit and not bit.lower().startswith( 'strong:' ): continue # It's a lemma
            for language,digits in STRONGS_NUMBER_RE.findall( bit ): numbers.append( f'{language}{digits}' )
        return numbers
    # end of OSISVerseImporter.__getStrongsNumbers


    def __getWordAttributes( self, attributes:dict[str,str] ) -> str:
        """
        Convert the attributes of a <w> element to the ones for a \\w field,
            e.g., strong="G3588" lemma="ο" x-morph="robinson:T-NSM"
        (See getOSISWordFields in SwordResources.py which does the same for the CrossWire library.)
        """
        result, lemmas = [], []
        numbers = self.__getStrongsNumbers( attributes )
        if numbers: result.append( ('strong', ','.join( numbers )) )
        for bit in f"{attributes.get( 'lemma', '' )} {attributes.get( 'savlm', '' )}".split():
            prefix, _colon, value = bit.rpartition( ':' ) # e.g., lemma.TR:ο
            if prefix.lower() == 'strong' or not prefix and STRONGS_NUMBER_RE.search( bit ): continue
            if value and value not in lemmas: lemmas.append( value )
        if lemmas: result.append( ('lemma', ' '.join( lemmas )) )
        for name,USFMName in OSIS_WORD_ATTRIBUTES.items():
            if attributes.get( name ): result.append( (USFMName, attributes[name]) )
        return ' '.join( f'''{name}="{re.sub( r'["|]', '', value ).replace( BACKSLASH, '' )}"''' for name,value in result )
    # end of OSISVerseImporter.__getWordAttributes


    def __addWordlessNumbers( self, attributes:dict[str,str] ) -> None:
        """
        The original language has a word here, but it hasn't been translated,
            e.g., <w lemma="strong:H0853" morph="strongMorph:TH8804"/>, so there's no word to attach the details to.
        """
        for number in self.__getStrongsNumbers( attributes ): self.pieces.append( f'\\str {number}\\str*' )
        if any( bit and not bit.lower().startswith( 'strong:' ) for bit in f"{attributes.get( 'lemma', '' )} {attributes.get( 'savlm', '' )}".split() ) \
        or any( attributes.get( name ) for name in OSIS_WORD_ATTRIBUTES ):
            countNotKept( 'word details other than the Strong’s number (for words that aren’t translated)' )
    # end of OSISVerseImporter.__addWordlessNumbers


    def __countNotKept( self, tag:str, attributes:dict[str,str] ) -> None:
        """
        Count the information from an opening tag that __openElement above isn't able to store.
        """
        attributeType = attributes.get( 'type', '' )
        if tag == 'w':
            if self.inNote:
                if attributes: countNotKept( 'details of words in notes' )
                return
            for name in attributes:
                if name not in ('lemma','savlm') and name not in OSIS_WORD_ATTRIBUTES: countNotKept( f'‘{name}’ attributes of ‘w’ elements' )
        elif tag == 'reference':
            if attributes.get( 'osisRef' ) and attributeType != 'source': countNotKept( 'targets of references' )
        elif tag == 'q':
            if attributes.get( 'who' ) not in (None,'','Jesus'): countNotKept( 'speakers of quotations' )
        elif tag == 'note':
            if attributeType.startswith( 'x-strongs' ): countNotKept( 'Strong’s markup notes' )
            elif attributeType not in ('','crossReference','footnote','explanation'): countNotKept( f'types of notes (‘{attributeType}’)' )
            if attributes.get( 'n' ): countNotKept( 'note callers' )
        elif tag == 'transChange':
            if attributeType not in ('','added'): countNotKept( f'types of translators’ changes (‘{attributeType}’)' )
        elif tag == 'hi':
            if attributeType not in OSIS_HI_MARKERS: countNotKept( f'types of highlighting (‘{attributeType}’)' )
        elif tag == 'seg':
            if attributeType not in OSIS_SEG_MARKERS and not (self.inNote and attributeType=='x-label'): countNotKept( f'types of segments (‘{attributeType}’)' )
        elif tag == 'abbr':
            if attributes.get( 'expansion' ): countNotKept( 'expansions of abbreviations' )
        elif tag == 'a':
            if attributes.get( 'href' ): countNotKept( 'web links' )
        elif tag == 'name': countNotKept( 'proper names (except for their text)' )
        elif tag == 'figure': countNotKept( 'pictures' )
    # end of OSISVerseImporter.__countNotKept


    def __closeThrough( self, marker:str ) -> None:
        """
        Close the character marker (and any others that were opened inside it).
        """
        while self.openMarkers and marker in self.openMarkers:
            self.__closeCharacterMarker()
    # end of OSISVerseImporter.__closeThrough


    def __closeElement( self, tag:str ) -> None:
        if not any( element[0]==tag for element in self.elements ): return # It wasn't opened in this entry
        while True:
            thisTag, action, startIndex = self.elements.pop()
            if action == 'note':
                self.pieces.append( f'\\{self.inNote}*' )
                self.inNote = False
            elif action == 'delete': del self.pieces[startIndex:]
            elif action == 'source': # Move the reference out of the text
                reference = ''.join( self.pieces[startIndex:] ).strip()
                del self.pieces[startIndex:]
                self.pieces[startIndex-1] = f'\\x - \\xo {reference} \\xt ' if self.inNote=='x' else f'\\f + \\fr {reference} \\ft '
            elif action == 'ft': self.pieces.append( '\\ft ' )
            elif action == 'char' and self.openMarkers: self.__closeCharacterMarker()
            elif action.startswith( 'word ' ) and self.openMarkers:
                lastIndex = next( (n for n in range( len(self.pieces)-1, -1, -1 ) if self.pieces[n].strip()), 0 ) # Ignore any trailing spaces
                if self.openMarkers[-1] != 'w' or self.pieces[lastIndex] not in ('\\w ','\\+w '): self.__closeCharacterMarker( action[5:] )
                else: # It doesn't have any words, e.g., <w lemma="strong:G5627"></w>
                    del self.pieces[lastIndex]
                    self.openMarkers.pop()
                    self.__addWordlessNumbers( self.wordAttributes )
            elif action == 'line': self.__finishLine()
            elif action.startswith( 'title ' ):
                self.__finishLine( action[6:] or None )
                self.inTitle = False
            if thisTag == tag: break
    # end of OSISVerseImporter.__closeElement
# end of class OSISVerseImporter



class SwordBibleModule( SwordModule, Bible ):
    """
    A Sword module for a Bible or commentary that has versification.
    """
    def __init__( self, loadedSwordModuleConfiguration ) -> None:
        """
        Create the Sword Module object.
        """
        assert loadedSwordModuleConfiguration.modCategory in ('Bible','Commentary',)

        # Initialise the SwordModule base class
        SwordModule.__init__( self, loadedSwordModuleConfiguration )
        self.objectNameString = 'SwordBibleModule object'
        self.objectTypeString = 'SwordBibleModule'

        # Initialise the InternalBible base class
        Bible.__init__( self )
        self.name = self.SwordModuleConfiguration.name
        self.sourceFolder = loadedSwordModuleConfiguration.swordFolder
    # end of SwordBibleModule.__init__


    def loadBooks( self, inMemoryFlag:bool=False ) -> bool|None:
        """
        Loads a versified Sword module indexes into memory
            and then reads the data and saves it all in our internal format.

        Dummy inMemoryFlag (unused) is to make the parameters identical to the SwordModule.loadBooks() routine.

        TODO: This should be faster if both the above actions were done together.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordBibleModule.loadBooks( ({inMemoryFlag}) )" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading Sword Bible module {self.SwordModuleConfiguration.abbreviation}…" )

        SwordModule.loadBooks( self, inMemoryFlag=False ) # Load the Sword module index
        return self.__loadStoredBooks()
    # end of SwordBibleModule.loadBooks


    def __loadStoredBooks( self ) -> bool|None:
        """
        Read the data for each book that we have the index for, and save it all in our internal format.
        """
        if not self.store:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Nothing loaded for {self.name}." )
            return None

        for BBB in self.store:
            if BBB=='FRT': # special case for the front matter
                result = self.filterToHTML( self.getRawVersifiedData( ('FRT','0','0') ) )
                if result: logging.warning( f"Didn't process FRT: {result!r}" )
                continue

            thisBook = BibleBook( self, BBB )
            thisBook.objectNameString = 'SwordBibleModule book object'
            thisBook.objectTypeString = self.objectTypeString
            thisBook.sourceFilepath = self.dataFilepath
            thisBook.isSingleChapterBook = bos_books_codes_py.is_single_chapter_book( BBB )
            thisBook.replaceAngleBracketsFlag = False
            thisBook.addLine( 'id', f"{bos_books_codes_py.bos_book_code_to_usfm_abbrev( BBB ).upper()} from {self.name} Sword module" )
            osisImporter, gotText = OSISVerseImporter( thisBook ), False
            introduction = self.getRawVersifiedData( (BBB,'0','0') )
            if introduction: self.__addVerse( introduction, osisImporter, BBB, '0', '0' )
            for intC,numVerses in enumerate( self.bookVerseCounts[BBB], start=1 ):
                C, addedC = str( intC ), False
                lastV = -1 # The last verse in a verse range
                for intV in range( numVerses+1 ):
                    if intV <= lastV: continue
                    V, lastV = str( intV ), intV
                    indexEntry = self.store[BBB][1].get( (C,V) )
                    if intV and indexEntry and indexEntry[-1]: # Verses in a range all point to the same text
                        while self.store[BBB][1].get( (C,str(lastV+1)) ) == indexEntry: lastV += 1
                        if lastV > intV: V = f'{intV}-{lastV}'
                    rawVerse = self.getRawVersifiedData( (BBB,C,str(intV)) )
                    if not rawVerse:
                        if intV!=0 and DEBUGGING_THIS_MODULE:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Why doesn't {self.name} have any text for {BBB} {C}:{intV}" )
                        continue
                    if not addedC:
                        thisBook.addLine( 'c', C )
                        addedC = True
                    self.__addVerse( rawVerse.replace( '\r', ' ' ).replace( '\n', ' ' ), osisImporter, BBB, C, V )
                    if intV > 0: gotText = True
            thisBook.collectNotKeptCounts()
            if gotText: self.books[BBB] = thisBook # Otherwise the module doesn't have this book
        del self.store # The original module information is no longer required
        self.cache = {}
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  Loaded {self.name}." )
        return True
    # end of SwordBibleModule.__loadStoredBooks


    def __addVerse( self, rawVerse:str, osisImporter:OSISVerseImporter, BBB:BookCode, C:str, V:str ) -> None:
        """
        Convert the raw data for one verse (V is '0' for the chapter heading), and add it to the book.
        """
        from BibleOrgSys.Formats.SwordResources import importGBFVerseLine, importTHMLVerseLine
        thisBook = osisImporter.thisBook

        if self.SwordModuleConfiguration.modCategory != 'Bible':
            if V != '0': thisBook.addLine( 'v', V )
            thisBook.addLine( 'v~' if V != '0' else 'p', self.filterToHTML( rawVerse ) )
            return

        sourceType = self.SwordModuleConfiguration.confDict.get( 'SourceType', '' )
        if sourceType == 'OSIS':
            osisImporter.addEntry( rawVerse, C, V )
            return
        importFunction = { 'GBF':importGBFVerseLine, 'ThML':importTHMLVerseLine }.get( sourceType )
        if importFunction and V != '0':
            numLines = len( thisBook._rawLines )
            try:
                importFunction( rawVerse, thisBook, self.SwordModuleConfiguration.abbreviation, BBB, C, V )
                return
            except (AssertionError, ValueError, IndexError) as err: # The filters are fussy about what they expect
                logging.error( f"Unable to interpret the formatting of {self.name} {BBB} {C}:{V}: {err!r}" )
                del thisBook._rawLines[numLines:]
        plainText = ' '.join( re.sub( r'<note\b.*?</note>|<title\b.*?</title>|<[^>]+>', '', rawVerse ).split() )
        if plainText and V != '0': thisBook.addLine( 'v', f'{V} {plainText}' )
    # end of SwordBibleModule.__addVerse


    def loadBook( self, BBB:BookCode ):
        """
        Loads a versified Sword module indexes into memory
            and then reads the data and saves it all in our internal format.

        TODO: This should be faster if both the above actions were done together.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordBibleModule.loadBook( ({BBB}) )" )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loading Sword Bible book {self.SwordModuleConfiguration.abbreviation} {BBB}…" )

        SwordModule.loadBook( self, BBB ) # Load the Sword module index
        return self.__loadStoredBooks()
    # end of SwordBibleModule.loadBook


    def __str__( self ) -> str:
        """
        This method returns the string representation of a Sword modules object.

        @return: the name of a Sword object formatted as a string
        @rtype: string
        """
        result = "SwordBibleModule object"
        result += '\n' + SwordModule.__str__( self )
        #from BibleOrgSys.Internals.InternalBible import __str__ as IB__str__
        #result += '\n' + IB__str__( self )
        return result
    # end of SwordBibleModule.__str__


    def test( self, testArray=None ) -> None:
        """
        Temporary code (should be in test suite).

        Determines the type of module and tries to run an appropriate test.

        If the testArray is given, compares the results with those in the dictionary.
        """
        foundAny = False
        if testArray is None: ourTestArray = {}
        assert self.versifiedFlag
        assert self.SwordModuleConfiguration.modType in VERSIFIED_SWORD_MODULE_TYPES
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nTest Results:" )
        shortTest = (('GEN','1','1',''),('GEN','1','2',''),('GEN','1','3',''),('MAT','1','1',''),('JHN','3','16',''),('REV','1','1','', ),('REV','22','20','', ),('REV','22','21','', ),)
        longTest  = (('GEN','1','1',''),('GEN','1','2',''),('GEN','1','3',''),('PSA','1','1',''),('DAN','1','1',''),('MAL','4','5',''),('MAL','4','6',''), \
                    ('SIR','1','1',''),
                    ('MAT','1','1',''),('MAT','1','2',''),('MAT','2','1',''),('MAT','3','1',''),('MAT','28','20',''), \
                    ('MRK','1','1',''),('MRK','1','2',''),('MRK','2','1',''),('MRK','16','20',''), \
                    ('JHN','1','1',''), \
                    ('LUK','1','1',''),('ACT','1','1',''),('ROM','1','1',''),('TH1','1','1',''), \
                    ('PE1','1','1',''),('JN1','1','1',''),('JN2','1','1',''),('JN3','1','1',''),('JN3','1','14',''),('JDE','1','1',''), \
                    ('REV','1','1',''),('REV','22','1',''),('REV','22','20',''),('REV','22','21',''),('LAO','1','1',''),)
        for ref in longTest:
            if ref[:3] in self.OTIndex or ref[:3] in self.NTIndex: # May not be true for some versification schemes
                BBB,c,v,s = ref
                assert not s
                vK = SimpleVerseKey( BBB, c, v, s )
                results = self.getContextVerseData( vK )
                if results:
                    result, context = results
                    if result:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, vK, "result is ", result )
                        foundAny = True
                else: result = context = None
                if (result and BibleOrgSysGlobals.verbosityLevel > 2) or BibleOrgSysGlobals.verbosityLevel > 3: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{self.SwordModuleConfiguration.name} {BBB} {c}:{v} {result}" )
                if result and BibleOrgSysGlobals.verbosityLevel > 1:
                    formattedResult = ''
                    for entry in result:
                        marker, cleanText, extras = entry.getMarker(), entry.getCleanText(), entry.getExtras()
                        if marker=='v' and cleanText==v: continue
                        if marker=='v~': formattedResult += cleanText.replace('<br />','\n')
                        else: formattedResult += f"{marker}: {cleanText}"
                        if extras: formattedResult += str(extras)
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{BBB} {c}:{v} {formattedResult}" )
                if testArray is None: ourTestArray[ref] = result
                elif result != testArray[ref]:
                    logging.error( f"{self.SwordModuleConfiguration.name} test gave different result for {ref}:\n  was {testArray[ref]}\n  now {result}" )
            else: logging.warning( f"This BCV reference {ref} is not valid in the {self.SwordModuleConfiguration.confDict['Versification'] if 'Versification' in self.SwordModuleConfiguration.confDict else 'KJV'} versification system." )
        if not foundAny:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, len(self.store), sorted(self.store.keys()) )
            logging.warning( f"Couldn't find any relevant information in the {self.SwordModuleConfiguration.name} {self.SwordModuleConfiguration.modCategory}" )
            if self.SwordModuleConfiguration.abbreviation in ('personal',): pass # Personal module can be empty
            elif BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE: assert False, "We want to stop here" # Why didn't we find any info in the module???
    # end of SwordBibleModule:test
# end of SwordBibleModule



#@singleton # Can only ever have one instance (but doesn't work for multiprocessing)
class SwordModules:
    """
    This class searches common places in the computer to find and load any Sword modules.
    """


    def __init__( self ) -> None: # This can't take other parameters for a singleton
        """
        Creates the object and then loads all the .conf files we can find.

        Doesn't load the actual modules.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "SwordModules.__init__()" )

        self.searchFolders = SwordSearchFolders
        self.inMemoryFlag = True

        # Go find them and load them all!
        self.__loadAllConfs()

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nindex", len(self.index), self.index )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\ncategories", len(self.categories), self.categories.keys(), self.categories )
        assert None not in self.categories
        assert len(self.categories) <= 4 # Expect Commentary, Dictionary, Bible, General
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nmodTypes", len(self.modTypes), self.modTypes )
        assert len(self.modTypes) <= 14 # Expect VERSIFIED_SWORD_MODULE_TYPES, RawLD, RawLD4, zLD, RawGenBook
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nlanguages", len(self.languages), self.languages.keys(), self.languages )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nfeatures", len(self.features), self.features.keys(), self.features )
    # end of SwordModules.__init__


    def augmentModules( self, newPath, someFlag ) -> None:
        """
        Adds another path to search for modules in.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModules.augmentModules( {newPath}, {someFlag} )" )
            #assert newPath not in self.searchFolders

        global SwordSearchFolders # Saved between object instances
        if newPath not in SwordSearchFolders:
            SwordSearchFolders.append( newPath )
        self.searchFolders = SwordSearchFolders # (now augmented)

        self.__loadAllConfs() # Reload them
    # end of SwordModules.augmentModules


    def __loadAllConfs( self ) -> None:
        """
        Load all the conf files that we can find.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "SwordModules.__loadAllConfs()" )

        # Things to fill later
        self.folders = [] # Folders where we actually found modules
        self.confs = {} # The SwordModuleConfiguration objects
        self.confKeys = {}
        self.modules = {} # The SwordModule objects
        self.index, self.categories, self.modTypes, self.languages, self.features = {}, {}, {}, {}, {}

        # Go find them and load them all!
        totalFolders = totalCount = 0
        for folder in self.searchFolders:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '  ' + f"__loadAllConfs: checking {folder}" )
            if os.path.isdir( folder ):
                loadCount = self.__loadConfs( folder ) # Also updates self.confs, self.confKeys, self.index, etc.
                if loadCount:
                    self.folders.append( (folder,loadCount,) )
                    totalCount += loadCount
                    totalFolders += 1
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, len(self.confs) ); assert False, "We want to stop here"
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loaded {totalCount} Sword .conf files from {totalFolders} different folders" )
    # end of SwordModules.__loadAllConfs


    def __loadConfs( self, loadFolder ) -> int:
        """
        Loads the .conf files for all the Sword modules that we can find.

        Called automatically by the __init__ routine.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModules.__loadConfs( {loadFolder} )" )

        count = 0
        for moduleConfFilename in sorted( os.listdir( os.path.join( loadFolder, 'mods.d/' ) ) ):
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'moduleConfFilename', repr(moduleConfFilename), repr(loadFolder) )
            if DEBUGGING_THIS_MODULE: assert moduleConfFilename.endswith( '.conf' ) # Should only be conf files in here
            if not moduleConfFilename.endswith( '.conf' ):
                #if BibleOrgSysGlobals.verbosityLevel > 1:
                logging.warning( f"SwordModules found unexpected file in conf folder: {moduleConfFilename!r}" )
                continue
            moduleRoughName = moduleConfFilename[:-5] # Remove the .conf from the name
            if moduleRoughName == 'globals': continue # Not a real module, so not wanted here
            #if moduleRoughName not in ('gerhfa2002','oxfordtr','personal','tagalog','tr',): continue # Used for testing specific modules
            count += 1
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"#{count}", end='' )
            swMC = SwordModuleConfiguration( moduleRoughName, loadFolder )
            swMC.loadConf()
            if swMC.modCategory is None: # We can't handle this type of module (but that mustn't stop us from loading the other ones)
                count -= 1
                continue
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, swMC )
            self.confs[moduleRoughName] = swMC
            self.confKeys[swMC.name] = moduleRoughName

            if moduleRoughName in self.index:
                logging.critical( f"SwordModules found a duplicate {moduleRoughName!r} module name -- ignored" )
            else: # Add to our indexes
                assert moduleRoughName not in self.index # Don't expect duplicates
                self.index[moduleRoughName] = moduleRoughName
                self.index[moduleRoughName.upper()] = moduleRoughName
                self.index[swMC.name] = moduleRoughName
                self.index[swMC.name.upper()] = moduleRoughName
                try: self.categories[swMC.modCategory].append( moduleRoughName ) # Append to the list
                except KeyError: self.categories[swMC.modCategory] = [ moduleRoughName ] # Start a list
                try: self.modTypes[swMC.modType].append( moduleRoughName ) # Append to the list
                except KeyError: self.modTypes[swMC.modType] = [ moduleRoughName ] # Start a list
                language = swMC.confDict['Lang'] if 'Lang' in swMC.confDict else None
                if language is not None: assert isinstance( language, str )
                #if language is not None: assert 2 <= len(language) <= 3
                try: self.languages[language].append( moduleRoughName ) # Append to the list
                except KeyError: self.languages[language] = [ moduleRoughName ] # Start a list
                features = swMC.confDict['Feature'] if 'Feature' in swMC.confDict else None
                if features is not None:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "features", repr(features) )
                    assert isinstance( features, str ) or isinstance( features, list )
                    if isinstance( features, str ): features = [features] # Make it a list of one
                    #or should we just have put the whole list in??? XXXXXXXXXXXXXXXXXXXXXX
                    assert isinstance( features, list )
                    for feature in features:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "feature", repr(feature) )
                        assert isinstance( feature, str )
                        try: self.features[feature].append( moduleRoughName ) # Append to the list
                        except KeyError: self.features[feature] = [ moduleRoughName ] # Start a list

        if count:
            if BibleOrgSysGlobals.verbosityLevel > 2 : vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{count} module configurations loaded from {loadFolder}" )
        else: vPrint( 'Info', DEBUGGING_THIS_MODULE, f"No module configurations found in {loadFolder}" )
        return count
    # end of SwordModules.__loadConfs


    def __str__( self ) -> str:
        """
        This method returns the string representation of a SwordModules object.

        @return: the name of a Sword object formatted as a string
        @rtype: string
        """
        result = "SwordModules object"
        if self.modules: result += ('\n' if result else '') + "  " + f"{len(self.modules)} modules loaded "
        if self.folders: result += ('\n' if result else '') + "  " + f"Loaded folders: {self.folders}"
        if BibleOrgSysGlobals.verbosityLevel > 1:
            if self.modules:
                result += ('\n' if result else '') + "    " + f"Loaded modules: {[module.name for module in self.modules.values()]}"
                if BibleOrgSysGlobals.verbosityLevel > 3:
                    for moduleRoughName,module in sorted(self.modules.items()):
                        result += f"\n{module}"
            elif self.confs:
                result += ('\n' if result else '') + "    " + f"Loaded module summaries: {[module.name for module in self.confs.values()]}"
                if BibleOrgSysGlobals.verbosityLevel > 3:
                    for moduleRoughName,module in sorted(self.confs.items()):
                        result += f"\n{module}"
        return result
    # end of __str__


    def getModules( self ) -> list[str]|None:
        """
        For Sword compatibility
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "SwordModules.getModules()" )

        if self.modules:
            assert False, "We want to stop here" # not written yet
        elif self.confs:
            result = []
            for moduleRoughName in sorted(self.confs.keys(), key=str.lower):
                swMC = self.confs[moduleRoughName]
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(swMC.modType) )
                result.append( moduleRoughName )
            return result
    # end of SwordModules.getModules


    def getAvailableModuleCodes( self, onlyModuleTypes=None ) -> list|None:
        """
        Module type is a list of strings for the type(s) of modules to include.

        Returns a list of available module codes.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModules.getAvailableModuleCodes( {onlyModuleTypes} )" )

        if self.modules:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "getAvailableModuleCodes: modules" )
            for j, (moduleRoughName,module) in enumerate( sorted(self.modules.items()) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  ", j, moduleRoughName )
            return [moduleRoughName for moduleRoughName,module in sorted(self.modules.items())]
        elif self.confs:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "getAvailableModuleCodes: confs" )
            #for j, (moduleRoughName,module) in enumerate( sorted(self.confs.items()) ):
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  ", j, moduleRoughName )
            result = []
            for moduleRoughName in sorted(self.confs.keys(), key=str.lower):
                swMC = self.confs[moduleRoughName]
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(swMC.modType) )
                if onlyModuleTypes is None or swMC.modType in onlyModuleTypes:
                    result.append( moduleRoughName )
            return result
            #return [moduleRoughName for moduleRoughName in sorted(self.confs.keys(), key=str.lower)]
    # end of SwordModules.getAvailableModuleCodes


    def getAvailableModuleCodeDuples( self, onlyModuleTypes=None ):
        """
        Module type is a list of strings for the type(s) of modules to include.

        Returns a list of 2-tuples (duples) containing module abbreviation and type
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModules.getAvailableModuleCodeDuples( {onlyModuleTypes} )" )

        if self.modules:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "getAvailableModuleCodeDuples--modules" )
            for j, (moduleRoughName,module) in enumerate( sorted(self.modules.items()) ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  ", j, moduleRoughName )
            for moduleRoughName,module in sorted(self.modules.items()):
                swMC = self.confs[moduleRoughName]
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(swMC.modType) )
                if onlyModuleTypes is None or swMC.modType in onlyModuleTypes:
                    result.append( (moduleRoughName,swMC.modType) )
            return result
            #return [moduleRoughName for moduleRoughName,module in sorted(self.modules.items())]
        elif self.confs:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "getAvailableModuleCodeDuples--confs" )
            #for j, (moduleRoughName,module) in enumerate( sorted(self.confs.items()) ):
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  ", j, moduleRoughName )
            result = []
            for moduleRoughName in sorted(self.confs.keys(), key=str.lower):
                swMC = self.confs[moduleRoughName]
                if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {moduleRoughName} {swMC.modType}" )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(swMC.modType), repr(GENERIC_SWORD_MODULE_TYPE_NAMES[swMC.modType]) )
                if onlyModuleTypes is None \
                or swMC.modType in onlyModuleTypes or GENERIC_SWORD_MODULE_TYPE_NAMES[swMC.modType] in onlyModuleTypes:
                    result.append( (moduleRoughName,swMC.modType) )
            return result
    # end of SwordModules.getAvailableModuleCodeDuples


    def getModule( self, moduleRoughName ) -> SwordModule:
        """
        For Sword compatibility
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModules.getModule( {moduleRoughName} )" )

        try: swMC = self.confs[moduleRoughName] # Get the correct conf object
        except KeyError: swMC = self.confs[moduleRoughName.lower()] # Get the correct conf object
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "SwordModules.loadModule: modCategory", repr(swMC.modCategory) )
        swM = SwordBibleModule( swMC ) if swMC.modCategory in ('Bible','Commentary',) else SwordModule( swMC )
        return swM
    # end of SwordModules.getModules


    def loadModule( self, moduleRoughName ):
        """
        Loads the requested module indexes or data into memory.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"SwordModules.loadModule( {moduleRoughName} )" )

        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, [key for key in self.confs.keys()] )
        try: swMC = self.confs[moduleRoughName] # Get the correct conf object
        except KeyError: swMC = self.confs[moduleRoughName.lower()] # Get the correct conf object
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "SwordModules.loadModule: modCategory", repr(swMC.modCategory) )
        swM = SwordBibleModule( swMC ) if swMC.modCategory in ('Bible','Commentary',) else SwordModule( swMC )
        result = swM.loadBooks( self.inMemoryFlag )
        return result, swM
    # end of SwordModules.loadModule


    def loadAllModules( self, inMemoryFlag:bool=False ) -> int:
        """
        Loads all the module indexes or data into memory.

        Used for testing/debugging only.
        """
        MAX_MODULES = 0 # Set to around 300 with 32GB RAM, or set to zero to load all modules without storing them

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"SwordModules.loadModule( {inMemoryFlag} )" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nSwordModules.loadAllModules()…" )
        self.inMemoryFlag = inMemoryFlag
        displayCount = loadCount = 0
        if BibleOrgSysGlobals.maxProcesses > 1: # Get our subprocesses ready and waiting for work
            parameters = [moduleRoughName for moduleRoughName in self.confs]
            BibleOrgSysGlobals.alreadyMultiprocessing = True
            with multiprocessing.Pool( processes=BibleOrgSysGlobals.maxProcesses ) as pool: # start worker processes
                results = pool.map( self.loadModule, parameters ) # have the pool do our loads
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, "SwordModules.loadAllModules: Have results from pool now" )
                assert len(results) == len(parameters)
                for j, theseResults in enumerate( results ):
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, j )
                    moduleRoughName = parameters[j]
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " SwordModules.loadAllModules:", j, moduleRoughName )
                    result, swM = theseResults
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", " SwordModules.loadAllModules:", j, moduleRoughName, result )
                    displayCount += 1
                    if result:
                        loadCount += 1
                        self.modules[moduleRoughName] = swM
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "SwordModules.loadAllModules: All done here1" )
            BibleOrgSysGlobals.alreadyMultiprocessing = False
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "SwordModules.loadAllModules: All done here2" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, "SwordModules.loadAllModules here", displayCount, loadCount )
        else: # Just single threaded
            for moduleRoughName, swMC in self.confs.items():
                #if moduleRoughName < 'p': continue # Used for starting load part way through
                #if moduleRoughName not in ('augustin',): continue # Used for testing specific modules
                #if moduleRoughName in ('2tgreek',): continue # Used for avoiding testing specific modules
                #if moduleRoughName > 'a': continue # Use for just testing the first few modules
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "SwordModules.loadAllModules", moduleRoughName )
                displayCount += 1
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nSwMod #{displayCount}" )
                if BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.verbosityLevel > 1: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"#{displayCount} again" )
                swM = SwordBibleModule( swMC ) if swMC.modCategory in ('Bible','Commentary',) else SwordModule( swMC )
                if swM.loadBooks( self.inMemoryFlag ):
                    loadCount += 1
                    if MAX_MODULES == 0: # Don't bother saving it so memory doesn't fill up
                        self.modules[moduleRoughName] = swM
                if MAX_MODULES > 0 and loadCount >= MAX_MODULES:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Break in loading modules after reaching {loadCount} (to prevent machine overload)" )
                    break

        if loadCount and BibleOrgSysGlobals.verbosityLevel > -1 : vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"{loadCount} modules loaded" )
        return loadCount
    # end of SwordModules.loadAllModules


    def testAll( self ) -> None:
        """
        Runs the module test function on each module.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nTesting {len(self.modules)} Sword modules…" )
        for j, moduleRoughName in enumerate( self.modules ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\n#{j+1} Testing {moduleRoughName} Sword module…" )
            swM = self.modules[moduleRoughName]
            if not swM.SwordModuleConfiguration.locked: swM.test()
    # end testAll
# end of SwordModules class



def briefDemo() -> None:
    """
    Sword Modules
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 0:
        startTime = time.time()

    if 1: # test one module dictionary twice -- loaded into memory, and just indexed
        swordFolder = os.path.join( os.path.expanduser('~'), '.sword/')
        moduleCode = 'webster1913'

        swMC = SwordModuleConfiguration( moduleCode, swordFolder )
        swMC.loadConf()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, swMC )

        swM = SwordModule( swMC )
        swM.loadBooks( inMemoryFlag=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, swM )
        if not swM.SwordModuleConfiguration.locked: swM.test()

        swM = SwordModule( swMC )
        swM.loadBooks( inMemoryFlag=False )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, swM )
        if not swM.SwordModuleConfiguration.locked: swM.test()

        del swM

    if 0: # test one (versified) Bible module twice -- loaded into memory, and just indexed
        swordFolder = os.path.join( os.path.expanduser('~'), '.sword/')
        moduleCode = '2tgreek'
        #moduleCode = "finbiblia"
        #moduleCode = "vulgate_hebps"
        #moduleCode = "ylt"

        swMC = SwordModuleConfiguration( moduleCode, swordFolder )
        swMC.loadConf()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, swMC )

        swM = SwordModule( swMC )
        swM.loadBooks( inMemoryFlag=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, swM )
        if not swM.SwordModuleConfiguration.locked: swM.test()

        swM = SwordModule( swMC )
        swM.loadBooks( inMemoryFlag=False )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, swM )
        if not swM.SwordModuleConfiguration.locked: swM.test()

        del swM

    if 0: # test one (versified) commentary module twice -- loaded into memory, and just indexed
        swordFolder = os.path.join( os.path.expanduser('~'), '.sword/')
        moduleCode = 'barnes'

        swMC = SwordModuleConfiguration( moduleCode, swordFolder )
        swMC.loadConf()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, swMC )

        if 1:
            swM = SwordModule( swMC )
            swM.loadBooks( inMemoryFlag=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, swM )
            if not swM.SwordModuleConfiguration.locked: swM.test()

        if 1:
            swM = SwordModule( swMC )
            swM.loadBooks( inMemoryFlag=False )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, swM )
            if not swM.SwordModuleConfiguration.locked: swM.test()

        del swM

    if 0: # test one imported Bible (or Bible commentary) module
        swordFolder = os.path.join( os.path.expanduser('~'), '.sword/')
        #moduleCode = '2tgreek'
        moduleCode = 'sahidicbible'
        #moduleCode = 'barnes'
        #moduleCode = 'finbiblia'
        #moduleCode = 'ylt'

        swMC = SwordModuleConfiguration( moduleCode, swordFolder )
        swMC.loadConf()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, swMC )

        swBM = SwordBibleModule( swMC )
        if not swBM.SwordModuleConfiguration.locked:
            swBM.loadBooks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, swBM )
            #swBM.discover()
            #swBM.check()
            swBM.test()

        del swBM

    if 0: # test lots of modules
        swMs = SwordModules()
        swMs.loadAllModules( inMemoryFlag = False )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f'\n\n{swMs}' )
        if BibleOrgSysGlobals.strictCheckingFlag: swMs.testAll()

    if 0 and BibleOrgSysGlobals.verbosityLevel > 0:
        endTime = time.time()
        elapsedTime = endTime - startTime
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Elapsed time was", elapsedTime )
# end of SwordModules.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 0:
        startTime = time.time()

    if 1: # test one module dictionary twice -- loaded into memory, and just indexed
        swordFolder = os.path.join( os.path.expanduser('~'), '.sword/')
        moduleCode = 'webster1913'

        swMC = SwordModuleConfiguration( moduleCode, swordFolder )
        swMC.loadConf()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, swMC )

        swM = SwordModule( swMC )
        swM.loadBooks( inMemoryFlag=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, swM )
        if not swM.SwordModuleConfiguration.locked: swM.test()

        swM = SwordModule( swMC )
        swM.loadBooks( inMemoryFlag=False )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, swM )
        if not swM.SwordModuleConfiguration.locked: swM.test()

        del swM

    if 0: # test one (versified) Bible module twice -- loaded into memory, and just indexed
        swordFolder = os.path.join( os.path.expanduser('~'), '.sword/')
        moduleCode = '2tgreek'
        #moduleCode = "finbiblia"
        #moduleCode = "vulgate_hebps"
        #moduleCode = "ylt"

        swMC = SwordModuleConfiguration( moduleCode, swordFolder )
        swMC.loadConf()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, swMC )

        swM = SwordModule( swMC )
        swM.loadBooks( inMemoryFlag=True )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, swM )
        if not swM.SwordModuleConfiguration.locked: swM.test()

        swM = SwordModule( swMC )
        swM.loadBooks( inMemoryFlag=False )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, swM )
        if not swM.SwordModuleConfiguration.locked: swM.test()

        del swM

    if 0: # test one (versified) commentary module twice -- loaded into memory, and just indexed
        swordFolder = os.path.join( os.path.expanduser('~'), '.sword/')
        moduleCode = 'barnes'

        swMC = SwordModuleConfiguration( moduleCode, swordFolder )
        swMC.loadConf()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, swMC )

        if 1:
            swM = SwordModule( swMC )
            swM.loadBooks( inMemoryFlag=True )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, swM )
            if not swM.SwordModuleConfiguration.locked: swM.test()

        if 1:
            swM = SwordModule( swMC )
            swM.loadBooks( inMemoryFlag=False )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, swM )
            if not swM.SwordModuleConfiguration.locked: swM.test()

        del swM

    if 0: # test one imported Bible (or Bible commentary) module
        swordFolder = os.path.join( os.path.expanduser('~'), '.sword/')
        #moduleCode = '2tgreek'
        moduleCode = 'sahidicbible'
        #moduleCode = 'barnes'
        #moduleCode = 'finbiblia'
        #moduleCode = 'ylt'

        swMC = SwordModuleConfiguration( moduleCode, swordFolder )
        swMC.loadConf()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, swMC )

        swBM = SwordBibleModule( swMC )
        if not swBM.SwordModuleConfiguration.locked:
            swBM.loadBooks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, swBM )
            #swBM.discover()
            #swBM.check()
            swBM.test()

        del swBM

    if 0: # test lots of modules
        swMs = SwordModules()
        swMs.loadAllModules( inMemoryFlag = False )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f'\n\n{swMs}' )
        if BibleOrgSysGlobals.strictCheckingFlag: swMs.testAll()

    if 0 and BibleOrgSysGlobals.verbosityLevel > 0:
        endTime = time.time()
        elapsedTime = endTime - startTime
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Elapsed time was", elapsedTime )
# end of SwordModules.fullDemo

if __name__ == '__main__':
    multiprocessing.freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of SwordModules.py
