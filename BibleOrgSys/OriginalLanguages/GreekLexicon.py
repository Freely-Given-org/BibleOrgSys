#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# GreekLexicon.py
#
# Module handling the Greek lexicon
#
# Copyright (C) 2014-2025 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module handling the Greek lexicon.

    This class is the one for users to
        access the Strongs lexical entries
        via various keys and in various formats.
"""
from pathlib import Path
import os.path
import sys
import logging

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint


LAST_MODIFIED_DATE = '2026-10-06' # by RJH
SHORT_PROGRAM_NAME = "GreekLexicon"
PROGRAM_NAME = "Greek Lexicon handler"
PROGRAM_VERSION = '0.19'
PROGRAM_NAME_VERSION = f'{PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False



class GreekLexicon:
    """
    Class for handling an Greek Lexicon

    This class doesn't deal at all with XML, only with Python dictionaries, etc.
    """
    def __init__( self, XMLFolder=None, preload:bool=False ) -> None:
        """
        Constructor: expects the filepath of the source XML file.
        Loads (and crudely validates the XML file) into an element tree.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"GreekLexicon.__init__( {XMLFolder} )" )
        self.XMLFolder = XMLFolder
        self.StrongsEntries = None
        if preload: self.load()
    # end of GreekLexicon.__init__


    def load( self ) -> None:
        """
        Load the pickle file if it's there,
            Otherwise use the converter to load the XML (slower).
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "GreekLexicon.load()" )
        assert self.StrongsEntries is None

        standardPickleFilepath = BibleOrgSysGlobals.BOS_DISTRIBUTED_FILES_FOLDERPATH.joinpath( 'GreekLexicon_Strongs_Table.1.pickle' )
        if standardPickleFilepath.is_file():
            import pickle
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Loading pickle file {standardPickleFilepath}…" )
            with open( standardPickleFilepath, 'rb') as pickleFile:
                self.StrongsEntries = pickle.load( pickleFile ) # The protocol version used is detected automatically, so we do not have to specify it
        else: # Load the original XML
            from BibleOrgSys.OriginalLanguages.Converters.GreekLexiconConverter import GreekStrongsFileConverter
            gStr = GreekStrongsFileConverter() # Create the empty object
            gStr.loadAndValidate( self.XMLFolder ) # Load the XML
            self.StrongsEntries = gStr.importDataToPython()
    # end of GreekLexicon.load


    def __str__( self ) -> str:
        """
        This method returns the string representation of the GreekLexicon object.

        @return: the name of the object formatted as a string
        @rtype: string
        """
        result = "Greek Strongs Lexicon object"
        #if self.title: result += ('\n' if result else '') + self.title
        #if self.version: result += ('\n' if result else '') + f"Version: {self.version} "
        #if self.date: result += ('\n' if result else '') + f"Date: {self.date}"
        if self.StrongsEntries is not None:
            result += ('\n' if result else '') + "  " + f"Number of Strong's Greek entries = {len(self.StrongsEntries):,}"
        return result
    # end of GreekLexicon.__str__


    def getStrongsEntryData( self, key:str ) -> str|None:
        """
        The key is a Greek Strong's number (string) like 'G1979'.

        Returns an entry for the given key.
            This is a dictionary containing fields, e.g., ['usage'] = 'company, going, walk, way.'

        Returns None if the key is not found.
        """
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag:
            assert key and key[0]=='G' and key[1:].isdigit()

        keyDigits = key[1:]
        if self.StrongsEntries is None: self.load()
        if keyDigits in self.StrongsEntries:
            return self.StrongsEntries[keyDigits]
    # end of GreekLexicon.getStrongsEntryData


    def getStrongsEntryField( self, key, fieldName ):
        """
        The key is a Greek Strong's number (string) like 'G1979'.
        The fieldName is a name (string) like 'usage'.

        Returns a string for the given key and fieldName names.
        Returns None if the key or fieldName is not found.
        """
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag:
            assert key and key[0]=='G' and key[1:].isdigit()
        keyDigits = key[1:]
        if self.StrongsEntries is None: self.load()
        if keyDigits in self.StrongsEntries:
            #for f,d in self.StrongsEntries[keyDigits]:
                #if f==fieldName: return d
            if fieldName in self.StrongsEntries[keyDigits]: return self.StrongsEntries[keyDigits][fieldName]
    # end of GreekLexicon.getStrongsEntryField


    def getStrongsEntryHTML( self, key:str ) -> str|None:
        """
        The key is a Greek Strong's number (string) like 'G1979'.

        Returns an HTML li entry for the given key.
        Returns None if the key is not found.

        e.g., for G1, returns:
            <li value="1" id="nt:1">
            <span class="originalWord" title="{A}" xml:lang="grk">Α</span>
                of Hebrew origin; the first letter of the alphabet; figuratively, only (from its use as a numeral) the first:
                --Alpha. Often used (usually <translit="án" unicode="ἄν" BETA="A)/N">,
                before a vowel) also in composition (as a contraction from <span class="StrongsRef">G427</span> )
                in the sense of privation; so, in many words, beginning with this letter;
                occasionally in the sense of union (as a contraction of <span class="StrongsRef">G260</span> ).
            </li>
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"GreekLexicon.getStrongsEntryHTML( {key} )" )
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag:
            assert key and key[0]=='G' and key[1:].isdigit()
        keyDigits = key[1:].lstrip( '0' ) # Remove leading zeroes
        if self.StrongsEntries is None: self.load()
        if keyDigits in self.StrongsEntries:
            entry = self.StrongsEntries[keyDigits]
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  GreekLexicon.getStrongsEntryHTML got entry: {entry}" )
            wordEntry = '{}'.format( entry['Entry'].replace('<StrongsRef>','<span class="StrongsRef">').replace('</StrongsRef>','</span>').replace('<def>','<span class="def">').replace('</def>','</span>') ) \
                        if 'Entry' in entry else ''
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  GreekLexicon.getStrongsEntryHTML created wordEntry: {wordEntry}" )
            try: wordString = entry["word"]
            except KeyError:
                logger = logging.warning if entry['Entry']=='Not Used' else logging.critical
                logger( f"GreekLexicon.getStrongsEntryHTML( {key} ) found no 'word' entry in {entry=}" )
                wordString = f'{key} IS NOT USED' if entry['Entry']=='Not Used' else 'OOPS'
            html = f'<span class="GreekWord" title="{keyDigits}" xml:lang="grk">{wordString[0]} ({wordString[1]})</span> {wordEntry}'
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
                vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"  GreekLexicon.getStrongsEntryHTML about to return: {html=}" )
            return html
    # end of GreekLexicon.getStrongsEntryHTML
# end of GreekLexicon class



def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = Path( '/mnt/SSDs/Programming/ExternalPrograms/morphgnt/strongs-dictionary-xml/' ) # Greek lexicon folder

    # Demonstrate the Greek Lexicon class
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nDemonstrating the Greek Lexicon class…" )
    hl = GreekLexicon( testFolder ) # Load and process the XML
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, hl ) # Just print a summary
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
    for strongsKey in ('G1','G123','G165','G1732','G1979','G2011','G5624','G5625',): # Last one is invalid
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n' + strongsKey )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " Data:", hl.getStrongsEntryData( strongsKey ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " Pronunciation:", hl.getStrongsEntryField( strongsKey, 'pronunciation' ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " HTML:", hl.getStrongsEntryHTML( strongsKey ) )
        break
# end of GreekLexicon.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = Path( '/mnt/SSDs/Programming/ExternalPrograms/morphgnt/strongs-dictionary-xml/' ) # Greek lexicon folder

    # demonstrate the Greek Lexicon class
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
        vPrint( 'Normal', DEBUGGING_THIS_MODULE, "\nDemonstrating the Greek Lexicon class…" )
    hl = GreekLexicon( testFolder ) # Load and process the XML
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, hl ) # Just print a summary
    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
    for strongsKey in ('G1','G123','G165','G1732','G1979','G2011','G5624','G5625',): # Last one is invalid
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n' + strongsKey )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " Data:", hl.getStrongsEntryData( strongsKey ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " Pronunciation:", hl.getStrongsEntryField( strongsKey, 'pronunciation' ) )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " HTML:", hl.getStrongsEntryHTML( strongsKey ) )
# end of GreekLexicon.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of GreekLexicon.py
