#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# HebrewWLCBible.py
#
# Module handling Open Scriptures Hebrew WLC.
#
# Copyright (C) 2011-2022 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module handling the Hebrew WLC OSIS files from Open Scriptures.
"""
from pathlib import Path
import os.path
import logging
import pickle

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.OriginalLanguages import Hebrew
from bible_organisational_system import InternalBibleEntry, InternalBibleExtra, parseWordAttributes
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible
from BibleOrgSys.Formats.PickledBible import PickledBible, ZIPPED_PICKLE_FILENAME_END



LAST_MODIFIED_DATE = '2026-10-06' # by RJH
SHORT_PROGRAM_NAME = "HebrewWLCBibleHandler"
PROGRAM_NAME = "Hebrew WLC format handler"
PROGRAM_VERSION = '0.26'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


INPUT_RESOURCES_FOLDERPATH = Path( '/mnt/SSDs/Programming/WebDevelopment/OpenScriptures/' )

DEFAULT_OSIS_WLC_FILEPATH = INPUT_RESOURCES_FOLDERPATH.joinpath( 'morphhb/wlc/' )
DEFAULT_ZIPPED_PICKLED_WLC_FILEPATH = BibleOrgSysGlobals.DEFAULT_WRITEABLE_DOWNLOADED_RESOURCES_FOLDERPATH.joinpath( f'WLC{ZIPPED_PICKLE_FILENAME_END}' )

DEFAULT_GLOSSING_DICT_FILEPATH = BibleOrgSysGlobals.DEFAULT_WRITEABLE_DATAFILES_FOLDERPATH.joinpath( 'ManuallyEditedFiles/', 'WLCHebrewGlosses.pickle' )
DEFAULT_GLOSSING_EXPORT_FILEPATH = BibleOrgSysGlobals.DEFAULT_WRITEABLE_DERIVED_DATAFILES_FOLDERPATH.joinpath( 'WLCHebrewGlosses.txt' )
DEFAULT_GENERIC_GLOSSING_REVERSE_EXPORT_FILEPATH = BibleOrgSysGlobals.DEFAULT_WRITEABLE_DERIVED_DATAFILES_FOLDERPATH.joinpath( 'WLCHebrewGenericGlossesReversed.txt' )

ORIGINAL_MORPHEME_BREAK_CHAR = '/'
OUR_MORPHEME_BREAK_CHAR = '='

PART_OF_SPEECH_ABBREVIATION_DICT = { 'A':"Aj", 'C':"Cn", 'D':"Av",
             'N':"N", 'P':"Pn", 'R':"Pr",
             'S':"S", 'T':"Pa", 'V':"V" }
PART_OF_SPEECH_NAME_DICT = { 'A':"adjective", 'C':"conjunction", 'D':"adverb",
             'N':"noun", 'P':"pronoun", 'R':"preposition",
             'S':"suffix", 'T':"particle", 'V':"verb" }
# Next one doesn't include verbs
PART_OF_SPEECH_TYPE_DICT = { 'Aa':"adjective", 'Ac':"cardinal number", 'Ag':"gentillic", 'Ao':"ordinal number",
                  'C':"conjunction", 'D':"adverb",
                  'Nc':"common noun", 'Ng':"gentillic noun", 'Np':"proper name",
                  'Pd':"demonstrative pronoun", 'Pf':"indefinite pronoun", 'Pi':"interrogative pronoun",
                            'Pp':"personal pronoun", 'Pr':"relative pronoun",
                  'R':"preposition", 'Rd':"definite article", # (Preposition type is optional)
                  'Sd':"directional he suffix", 'Sh':"paragogic he suffix",
                            'Sn':"paragogic nun suffix", 'Sp':"pronominal suffix",
                  'Ta':"affirmation particle", 'Td':"definite article", 'Te':"exhortation particle",
                            'Ti':"interrogative particle", 'Tj':"interjection particle",
                            'Tm':"demonstrative particle", 'Tn':"negative particle",
                            'To':"direct object marker", 'Tr':"relative particle" }
HEBREW_VERB_STEMS = { 'q':'qal', 'N':'niphal', 'p':'piel', 'P':'pual', 'h':'hiphil', 'H':'hophal', 't':'hithpael',
                      'o':'polel', 'O':'polal', 'r':'hithpolel', 'm':'poel', 'M':'poal', 'k':'palel', 'K':'pulal',
                      'Q':'qal passive', 'l':'pilpel', 'L':'polpal', 'f':'hithpalpel', 'D':'nithpael', 'j':'pealal',
                      'i':'pilel', 'u':'hothpaal', 'c':'tiphil', 'v':'hishtaphel', 'w':'nithpalel', 'y':'nithpoel',
                      'z':'hithpoel' }
ARAMAIC_VERB_STEMS = { 'q':'peal', 'Q':'peil', 'u':'hithpeel', 'p':'pael', 'P':'ithpaal', 'M':'hithpaal',
                       'a':'aphel', 'h':'haphel', 's':'saphel', 'e':'shaphel', 'H':'hophal', 'i':'ithpeel',
                       't':'hishtaphel', 'v':'ishtaphel', 'w':'hithaphel', 'o':'polel', 'z':'ithpoel',
                       'r':'hithpolel', 'f':'hithpalpel', 'b':'hephal', 'c':'tiphel', 'm':'poel',
                       'l':'palpel', 'L':'ithpalpel', 'O':'ithpolel', 'G':'ittaphal' }
VERB_CONJUGATION_TYPES = { 'p':'perfect (qatal)', 'q':'sequential perfect (weqatal)',
                           'i':'imperfect (yiqtol)', 'w':'sequential imperfect (wayyiqtol)',
                           'h':"cohortative", 'j':"jussive", 'v':"imperative", 'r':'participle active',
                           's':"participle passive", 'a':"infinitive absolute", 'c':"infinitive construct" }
PERSON_NAMES = { '1':"1st-person", '2':"2nd-person", '3':"3rd-person" }
GENDER_NAMES = { 'b':"both(mf)", 'c':"common(mf)", 'f':"feminine", 'm':"masculine" } # b is for nouns, c is for verbs
NUMBER_NAMES = { 'd':"dual", 'p':"plural", 's':"singular" }
STATE_NAMES = { 'a':"absolute", 'c':"construct", 'd':"determined" }


class HebrewWLCBibleAddon():
    """
    Class for handling a Hebrew WLC object (which may contain one or more Bible books)

    This class doesn't deal at all with XML, only with Python dictionaries, etc.

    Note: BBB is used in this class to represent the three-character referenceAbbreviation.
    """
    def __init__( self ) -> None:
        """
        Create an empty object.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "HebrewWLCBibleAddon.__init__()" )

        self.glossingDict, self.haveGlossingDictChanges, self.loadedGlossEntryCount = None, False, 0
    # end of HebrewWLCBibleAddon.__init__


    def getVerseDictList( self, verseDataEntry, ref ) -> list:
        """
        Given a verseDataEntry (an InternalBibleEntry)
            return the text as a list of dictionaries (one for each word).

        e.g., {'word': 'הַ/מַּיִם', 'strong': 'd/4325', 'morph': 'HTd/Ncmpa', 'cantillationLevel': '0.1.1.0'}
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"getVerseDictList( {verseDataEntry}, {ref} )" )
        assert isinstance( verseDataEntry, InternalBibleEntry )

        def handleExtra( thisExtra ) -> dict|None:
            """
            Checks an extra to see if it's a ww extra (word attributes).

            If so, returns wwDict with word attributes.
            Otherwise, returns None.
            """
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
                fnPrint( DEBUGGING_THIS_MODULE, f"handleExtra( {thisExtra} )" )

            if thisExtra.getType() == 'ww':
                wwField = thisExtra.getText()
                wwDict = parseWordAttributes( wwField )
                if 'morph' in wwDict and wwDict['morph'].startswith( 'OSHM:' ): # Open Scriptures Hebrew Morphology
                    wwDict['morph'] = wwDict['morph'][5:]
                #if 'morph' in wwDict and wwDict['morph'].startswith( 'H' ): # H for Hebrew, A for Aramaic
                    #wwDict['morph'] = wwDict['morph'][1:]
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                    vPrint( 'Never', DEBUGGING_THIS_MODULE, "wwDict", wwDict )
                return wwDict
            else:
                logging.warning( f"WLC ignoring {thisExtra.getType()} extra {thisExtra.getText()} at {ref} for {token}" )
        # end of getVerseDictList handleExtra

        # Start of getVerseDictList main code
        marker, originalMarker = verseDataEntry.getMarker(), verseDataEntry.getOriginalMarker()
        adjText = verseDataEntry.getAdjustedText()
        lineExtras = verseDataEntry.getExtras()
        if DEBUGGING_THIS_MODULE:
            for extra in lineExtras:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f" {extra}" )
                ix = extra.getIndex()
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"   {adjText[0 if ix<6 else ix-6:ix+1]}" )

        BBB,C,V = ref.getBCV()

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, "adjText", repr(adjText) )
        resultList = []
        ix = ixAdd = 0
        punctuation = ''
        for j,token in enumerate( adjText.split() ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, "token", j, repr(token) )
            ix += len(token)
            if token != '\\w': # ignore these:
                if token.endswith( '\\w*' ): token = token[:-3]
                elif token.endswith( '\\w' ):
                    token = token[:-2] # e.g., 'עַל\\w*־\\w'
                    ixAdd = 2
                    ix -= 2
                if '\\w*' in token: # e.g., 'הָ/אָֽרֶץ\\w*׃'
                    token, punctuation = token.split( '\\w*', 1 )
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                        vPrint( 'Never', DEBUGGING_THIS_MODULE, "t,p", repr(token), repr(punctuation) )
                    #ixAdd += len( punctuation )
                    ix -= len( punctuation )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                    vPrint( 'Never', DEBUGGING_THIS_MODULE, ix, "token", repr(token) )
                something = lineExtras.checkForIndex( ix ) if lineExtras else None # Could be moved lower if we remove assert after debugging
                wwDict = None
                if isinstance( something, InternalBibleExtra ):
                    wwDict = handleExtra( something )
                    #dPrint( 'Never', DEBUGGING_THIS_MODULE, "extra", something )
                    #if something.getType() == 'ww':
                        #wwField = something.getText()
                        #wwDict = parseWordAttributes( 'WLC', BBB, C, V, wwField, errorList=None )
                        #if 'morph' in wwDict and wwDict['morph'].startswith( 'OSHM:' ):
                            #wwDict['morph'] = wwDict['morph'][5:]
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, "wwDict", wwDict )
                    #else:
                        #logging.error( f"Ignoring {something.getType()} extra {something.getText()} at {ref} for {token}" )
                elif isinstance( something, list ):
                    #logging.critical( "Doesn't handle list of extras yet" )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "something", something )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"getVerseDictList( {verseDataEntry}, {ref} )" )
                    for something2 in something:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "something2", something2 )
                        if isinstance( something2, InternalBibleExtra ):
                            result = handleExtra( something2 )
                            if result: wwDict = result
                        else: assert False, "We want to stop here" # Programming error -- what's this???
                elif something is not None:
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "HERE", something )
                    assert False, "We want to stop here" # Programming error -- what's this???
                resultList.append( wwDict if wwDict else {'word':token} )
                if punctuation:
                    ix += len( punctuation )
                    something = lineExtras.checkForIndex( ix ) # Could be moved lower if we remove assert after debugging
                    if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                        vPrint( 'Never', DEBUGGING_THIS_MODULE, "have punctuation", repr(punctuation), something )
                    resultList.append( {'word':punctuation} )
                    punctuation = ''
            #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"{j+1}/{count} ix={ix} token={token!r} lemma={lemma!r}" )
            ix += ixAdd + 1 # for space between words
            ixAdd = 0

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"getVerseDictList returning: {resultList}" )
        return resultList
    # end of HebrewWLCBibleAddon.getVerseDictList


    def expandMorphologyAbbreviations( self, morphAbbrev ):
        """
        Return a longer string with the morphology abbreviation(s) converted to something more readable.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"HebrewWLCBibleAddon.expandMorphologyAbbreviations( {morphAbbrev} )" )
        if not morphAbbrev: return ''

        if morphAbbrev.startswith( 'OSHM:' ): morphAbbrev = morphAbbrev[5:] # Open Scriptures Hebrew Morphology
        assert morphAbbrev[0] in 'HA' # Hebrew or Aramaic
        lgCode, morphAbbrev = morphAbbrev[0], morphAbbrev[1:]

        def handleRemainder( remainder ):
            resultString = ''
            if remainder:
                for p in PERSON_NAMES:
                    if remainder[0] == p:
                        resultString += ' ' + PERSON_NAMES[p]
                        remainder = remainder[1:]
                        break
            if remainder:
                for g in GENDER_NAMES:
                    if remainder[0] == g:
                        resultString += ' ' + GENDER_NAMES[g]
                        remainder = remainder[1:]
                        break
            if remainder:
                for n in NUMBER_NAMES.keys():
                    if remainder[0] == n:
                        resultString += ' ' + NUMBER_NAMES[n]
                        remainder = remainder[1:]
                        break
            if remainder:
                for s in STATE_NAMES.keys():
                    if remainder[0] == s:
                        resultString += ' ' + STATE_NAMES[s]
                        remainder = remainder[1:]
                        break
            if remainder:
                resultString += ' <<<' + remainder + '>>>'
                if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.strictCheckingFlag: assert False, "We want to stop here"
            return resultString
        # end of expandMorphologyAbbreviations.handleRemainder

        resultString = ''
        for bit in morphAbbrev.split( '/' ):
            if resultString: resultString += ' / '
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bit", bit )
            assert bit[0] in 'ACDNPRSTV'
            if bit[0] == 'V': # most complex
                resultString += HEBREW_VERB_STEMS[bit[1]] if lgCode=='H' else ARAMAIC_VERB_STEMS[bit[1]]
                resultString += ' ' + "verb"
                resultString += ' ' + VERB_CONJUGATION_TYPES[bit[2]].replace( ' ', '_' )
                resultString += handleRemainder( bit[3:] )
            elif len(bit) > 2: # More complex
                resultString += PART_OF_SPEECH_TYPE_DICT[bit[:2]].replace( ' ', '_' )
                resultString += handleRemainder( bit[2:] )
            else: resultString += PART_OF_SPEECH_TYPE_DICT[bit].replace( ' ', '_' )
        return resultString
    # end of HebrewWLCBibleAddon.expandMorphologyAbbreviations


#####################################################################################################################
#
# Functions for normalising Hebrew words
#
    def removeMorphemeBreaks( self, text=None ):
        """
        Return the text with morpheme break marks removed.
        """
        if text is None:
            self.currentText = self.currentText.replace('=', '') if self.currentText else self.currentText
            return self.currentText
        # else we were passed a text string
        return text.replace('=', '')
    # end of HebrewWLCBibleAddon.removeMorphemeBreaks

    def removeCantillationMarks( self, text=None, removeMetegOrSiluq:bool=False ):
        """
        Return the text with cantillation marks removed.
        """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"removeCantillationMarks( {removeMetegOrSiluq!r}, {text} )" )

        if text is None:
            # Recursive call
            self.currentText = self.removeCantillationMarks( self.currentText, removeMetegOrSiluq ) if self.currentText else self.currentText
            return self.currentText

        # else we were passed a text string
        h = Hebrew.Hebrew( text )
        return h.removeCantillationMarks( removeMetegOrSiluq=removeMetegOrSiluq )
    # end of HebrewWLCBibleAddon.removeCantillationMarks

    def removeVowelPointing( self, text=None, removeMetegOrSiluq:bool=False ):
        """
        Return the text with cantillation marks removed.
        """
        if text is None:
            # Recursive call
            self.currentText = self.removeVowelPointing( self.currentText ) if self.currentText else self.currentText
            return self.currentText
        # else we were passed a text string
        h = Hebrew.Hebrew( text )
        return h.removeVowelPointing( None, removeMetegOrSiluq )
    # end of HebrewWLCBibleAddon.removeVowelPointing


#####################################################################################################################
#
# Functions for handling our glossing dictionary
#
    def _checkLoadedDict( self ) -> None:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "_checkLoadedDict()" )
        if BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.strictCheckingFlag:
            assert self.glossingDict

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Checking {self.loadedGlossEntryCount:,} loaded Hebrew gloss entries for consistency…" )
        for word,(genericGloss,genericReferencesList,specificReferencesDict) in self.glossingDict.copy().items(): # Use a copy because we can modify it
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, repr(word), repr(genericGloss), genericReferencesList )
            assert isinstance( word, str ) and word
            assert isinstance( genericGloss, str ) and genericGloss
            assert isinstance( genericReferencesList, list )
            if ' ' in word or ORIGINAL_MORPHEME_BREAK_CHAR in word:
                logging.critical( f"Removing invalid Hebrew (normalized) word: {word!r}" )
                del self.glossingDict[word]
                self.haveGlossingDictChanges = True
                continue
            if ' ' in genericGloss:
                logging.critical( f"Removing {word!r} word with invalid generic gloss: {genericGloss!r}" )
                del self.glossingDict[word]
                self.haveGlossingDictChanges = True
                continue
            if genericReferencesList:
                for reference in genericReferencesList:
                    assert isinstance( reference, tuple )
                    assert len(reference) == 4 # BBB,C,V,wordNumber (starting with 1)
                    for part in reference:
                        assert isinstance( part, str ) # We don't use INTs for references
                    assert genericReferencesList.count( reference ) == 1 # Don't allow multiples
            else: # the genericReferencesList is empty!
                logging.critical( f"Removing {word!r} = {genericGloss!r} entry with no references" )
                del self.glossingDict[word]
                self.haveGlossingDictChanges = True
                continue
            #self.glossingDict[word] = (genericGloss,genericReferencesList,{})
            #self.haveGlossingDictChanges = True; continue
            for reference,specificGloss in specificReferencesDict.items():
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                    dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  specificReferencesDict '{word}' genGl='{genericGloss}' {reference} specGl='{specificGloss}'" )
                assert isinstance( reference, tuple )
                assert len(reference) == 4 # BBB,C,V,wordNumber (starting with 1)
                for part in reference:
                    assert isinstance( part, str ) # We don't use INTs for references
                assert reference in genericReferencesList
                assert isinstance( specificGloss, str ) and specificGloss
                assert ' ' not in specificGloss
                #assert ORIGINAL_MORPHEME_BREAK_CHAR not in specificGloss
                #assert OUR_MORPHEME_BREAK_CHAR not in specificGloss
                assert specificGloss != genericGloss # Just leave it blank if they're the same
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  "+"Finished checking Hebrew glosses" )
    # end of HebrewWLCBibleAddon._checkLoadedDict



    def loadGlossingDict( self, glossingDictFilepath=None ) -> None:
        """
        """
        self.glossingDictFilepath = glossingDictFilepath
        if glossingDictFilepath is None:
            self.glossingDictFilepath = DEFAULT_GLOSSING_DICT_FILEPATH

        # Read our glossing data from the pickle file
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Loading Hebrew glossing dictionary from '{self.glossingDictFilepath}'…" )
        with open( self.glossingDictFilepath, 'rb' ) as pickleFile:
            self.glossingDict = pickle.load( pickleFile )
            # It's a dictionary with (pointed and parsed) Hebrew keys and 2-tuple entries
            #   Hebrew keys have morphological breaks separated by =
            #   3-tuple entries consist of a generic gloss,
            #      (with generic gloss alternatives separated by /)
            #   followed by a list of currently known/parsed references
            #   followed by the dictionary of specific glosses
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"glossingDict: {self.glossingDict}" )
        self.loadedGlossEntryCount = len( self.glossingDict )
        self.haveGlossingDictChanges = False
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  "+f"{self.loadedGlossEntryCount:,} Hebrew gloss entries read." )

        if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag or DEBUGGING_THIS_MODULE:
            self._checkLoadedDict()
            if self.haveGlossingDictChanges: self.saveAnyChangedGlosses( exportAlso=True )
    # end of HebrewWLCBibleAddon.loadGlossingDict


    def saveAnyChangedGlosses( self, exportAlso:bool=False ) -> None:
        """
        Save the glossing dictionary to a pickle file.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "saveAnyChangedGlosses()" )

        if self.haveGlossingDictChanges:
            BibleOrgSysGlobals.backupAnyExistingFile( self.glossingDictFilepath, numBackups=9 )
            if BibleOrgSysGlobals.verbosityLevel > 2 or DEBUGGING_THIS_MODULE:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Saving Hebrew glossing dictionary ({self.loadedGlossEntryCount}->{len(self.glossingDict)} entries) to '{self.glossingDictFilepath}'…" )
            elif BibleOrgSysGlobals.verbosityLevel > 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Saving Hebrew glossing dictionary ({self.loadedGlossEntryCount}->{len(self.glossingDict)} entries)…" )
            with open( self.glossingDictFilepath, 'wb' ) as pickleFile:
                pickle.dump( self.glossingDict, pickleFile )

            if exportAlso: self.exportGlossingDictionary()
    # end of HebrewWLCBibleAddon.saveAnyChangedGlosses


    def importGlossingDictionary( self, glossingDictImportFilepath=None, overrideFlag:bool=False ) -> None:
        """
        Import the glossing dictionary from (an exported or handcrafted) text file.

        NOTE: Usually we use the much faster loadGlossingDict (load pickle) function above.

        The overrideFlag lets you override an already-loaded glossing dictionary.

        It's a dictionary with (pointed and parsed) Hebrew keys and 2-tuple entries
          Hebrew keys have morphological breaks separated by =
          3-tuple entries consist of a generic gloss,
             (with generic gloss alternatives separated by /)
          followed by a list of currently known/parsed references
          and a dictionary of specific references
        i.e., word:(genericGloss,genericReferencesList,specificReferencesDict)
        """
        import ast
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "importGlossingDictionary()" )
        if glossingDictImportFilepath is None: glossingDictImportFilepath = DEFAULT_GLOSSING_EXPORT_FILEPATH

        if self.haveGlossingDictChanges:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Import disallowed because you already have glossing changes!" )
        elif self.glossingDict and not overrideFlag:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Import disallowed because you have already loaded the glossing dictionary" )
        else:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Importing glossing dictionary from '{glossingDictImportFilepath}'…" )
            lineCount = 0
            newDict = {}
            with open( glossingDictImportFilepath, 'rt', encoding='utf=8' ) as importFile:
                for line in importFile:
                    lineCount += 1
                    if lineCount==1 and line[0]==BibleOrgSysGlobals.BOM:
                        logging.info( f"importGlossingDictionary: Detected UTF-16 Byte Order Marker in {glossingDictImportFilepath}" )
                        line = line[1:] # Remove the UTF-8 Byte Order Marker
                    if line[-1]=='\n': line=line[:-1] # Removing trailing newline character
                    if not line: continue # Just discard blank lines
                    bits = line.split( '  ' )
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bits", bits )
                    if len(bits) == 4:
                        referencesText, specificReferencesDictText, genericGloss, word = bits
                        if not referencesText or not specificReferencesDictText or not genericGloss or not word:
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  Empty field error" )
                        elif ' ' in genericGloss \
                        or genericGloss.count(OUR_MORPHEME_BREAK_CHAR)!=word.count(OUR_MORPHEME_BREAK_CHAR):
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Bad generic gloss field error: {genericGloss!r} for {word!r}" )
                        genericReferencesList = ast.literal_eval( referencesText )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "references", repr(referencesText), repr(genericReferencesList) )
                        assert isinstance( genericReferencesList, list )
                        specificReferencesDict = ast.literal_eval( specificReferencesDictText )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "references", repr(referencesText), repr(genericReferencesList) )
                        assert isinstance( specificReferencesDict, dict )
                        newDict[word] = (genericGloss,genericReferencesList,specificReferencesDict)
                    else:
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Ignored '{line}' line at {lineCount} ({len(bits)} bits)" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loaded {len(newDict):,} entries." )
            if len(newDict) > self.loadedGlossEntryCount-10: # Seems to have been successful
                if len(newDict) != self.loadedGlossEntryCount: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Went from {self.loadedGlossEntryCount} to {len(newDict)} entries!" )
                self.glossingDict = newDict # Replace the dictionary with the upgraded one
                if BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag or DEBUGGING_THIS_MODULE:
                    self._checkLoadedDict()
    # end of HebrewWLCBibleAddon.importGlossingDictionary


    def exportGlossingDictionary( self, glossingDictExportFilepath=None ) -> None:
        """
        Export the glossing dictionary to a text file
            plus a reversed text file (without the references).

        Also does a few checks while exporting.
            (These can be fixed and then the file can be imported.)
        """
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "exportGlossingDictionary()" )
        if glossingDictExportFilepath is None:
            glossingDictExportFilepath = DEFAULT_GLOSSING_EXPORT_FILEPATH
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Exporting glossing dictionary ({len(self.glossingDict):,} entries) to '{glossingDictExportFilepath}'…" )

        if not os.path.isdir( BibleOrgSysGlobals.DEFAULT_WRITEABLE_DERIVED_DATAFILES_FOLDERPATH ):
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Creating folder {BibleOrgSysGlobals.DEFAULT_WRITEABLE_DERIVED_DATAFILES_FOLDERPATH}…")
            os.mkdir( BibleOrgSysGlobals.DEFAULT_WRITEABLE_DERIVED_DATAFILES_FOLDERPATH )

        BibleOrgSysGlobals.backupAnyExistingFile( glossingDictExportFilepath, numBackups=5 )
        with open( glossingDictExportFilepath, 'wt', encoding='utf-8' ) as exportFile:
            for word,(genericGloss,genericReferencesList,specificReferencesDict) in self.glossingDict.items():
                if ' ' in word or '/' in word:
                    logging.error( f"Word {word!r} has illegal characters" )
                if ' ' in genericGloss:
                    logging.error( f"Generic gloss {genericGloss!r} for {word!r} has illegal characters" )
                if word.count('=') != genericGloss.count('='):
                    logging.error( f"Generic gloss {genericGloss!r} and word {word!r} has different numbers of morphemes" )
                if not genericReferencesList:
                    logging.error( f"Generic gloss {genericGloss!r} for {word!r} has no references" )
                exportFile.write( f'{genericReferencesList}  {specificReferencesDict}  {genericGloss}  {word}\n' ) # Works best in editors with English on the left, Hebrew on the right

        if self.glossingDict:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Exporting reverse glossing dictionary ({len(self.glossingDict):,} entries) to '{DEFAULT_GENERIC_GLOSSING_REVERSE_EXPORT_FILEPATH}'…" )
            BibleOrgSysGlobals.backupAnyExistingFile( DEFAULT_GENERIC_GLOSSING_REVERSE_EXPORT_FILEPATH, 5 )
            doneGlosses = []
            with open( DEFAULT_GENERIC_GLOSSING_REVERSE_EXPORT_FILEPATH, 'wt', encoding='utf-8' ) as exportFile:
                for word,(genericGloss,genericReferencesList,specificReferencesDict) in sorted( self.glossingDict.items(), key=lambda theTuple: theTuple[1][0].lower() ):
                    if genericGloss in doneGlosses:
                        logging.warning( f"Generic gloss {genericGloss!r} has already appeared: currently for word {word!r}" )
                    exportFile.write( f'{genericGloss}  {word}\n' ) # Works best in editors with English on the left, Hebrew on the right
                    doneGlosses.append( genericGloss )
    # end of HebrewWLCBibleAddon.exportGlossingDictionary


    def setNewGenericGloss( self, normalizedHebrewWord, genericGloss, ref ) -> None:
        """
        Check a new gloss and add it to the glossing dictionary.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"setNewGenericGloss( {genericGloss!r}, {ref!r}, {normalizedHebrewWord} )" )
        assert isinstance( normalizedHebrewWord, str ) and normalizedHebrewWord
        assert ' ' not in normalizedHebrewWord
        assert ORIGINAL_MORPHEME_BREAK_CHAR not in normalizedHebrewWord # Should already be converted to OUR_MORPHEME_BREAK_CHAR
        #assert normalizedHebrewWord not in self.glossingDict
        assert isinstance( genericGloss, str ) and genericGloss
        assert ' ' not in genericGloss
        assert isinstance( ref, tuple ) and len(ref)==4 # BBB,C,V plus word# (starting with 1)

        if normalizedHebrewWord in self.glossingDict: # it's an update
            (prevGenericGloss,prevRefList,prevSpecificGlossDict) = self.glossingDict[normalizedHebrewWord]
            if genericGloss!=prevGenericGloss:
                if BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Updating generic gloss for {normalizedHebrewWord!r} from {prevGenericGloss!r} to {genericGloss!r}" )
                prevGenericGloss = genericGloss
            if ref not in prevRefList:
                if BibleOrgSysGlobals.verbosityLevel > 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Adding {ref} for generic gloss {prevGenericGloss!r} for {normalizedHebrewWord!r}" )
                prevRefList.append( ref )
            self.glossingDict[normalizedHebrewWord] = (prevGenericGloss,prevRefList,prevSpecificGlossDict)
        else: # it's a new entry
            self.glossingDict[normalizedHebrewWord] = (genericGloss,[ref],{})
        self.haveGlossingDictChanges = True
    # end of HebrewWLCBibleAddon.setNewGenericGloss


    def setNewSpecificGloss( self, normalizedHebrewWord, specificGloss, ref ) -> None:
        """
        Check a new gloss and add it to the glossing dictionary.

        There must already be an entry for this Hebrew word (with a generic gloss).
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"setNewSpecificGloss( {specificGloss!r}, {ref!r}, {normalizedHebrewWord} )" )
        assert isinstance( normalizedHebrewWord, str ) and normalizedHebrewWord
        assert ' ' not in normalizedHebrewWord
        assert ORIGINAL_MORPHEME_BREAK_CHAR not in normalizedHebrewWord # Should already be converted to OUR_MORPHEME_BREAK_CHAR
        genericGloss,genericReferencesList,specificReferencesDict = self.glossingDict[normalizedHebrewWord]
        assert isinstance( genericGloss, str ) and genericGloss
        assert isinstance( ref, tuple ) and len(ref)==4 # BBB,C,V plus word# (starting with 1)
        assert ref in genericReferencesList
        #assert ref not in specificReferencesDict
        assert isinstance( specificGloss, str )
        assert ' ' not in specificGloss

        if ref in specificReferencesDict: # it must be an update
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Updating specific gloss for {normalizedHebrewWord!r} at {ref} from {specificReferencesDict[ref]!r} to {specificGloss!r}" )
            specificReferencesDict[ref] = specificGloss
        else: # it's a new entry
            specificReferencesDict[ref] = specificGloss
        self.glossingDict[normalizedHebrewWord] = (genericGloss,genericReferencesList,specificReferencesDict)
        self.haveGlossingDictChanges = True
    # end of HebrewWLCBibleAddon.setNewSpecificGloss


    def addNewGenericGlossingReference( self, normalizedHebrewWord, ref ) -> None:
        """
        Add a new ref to the glossing dictionary if it's not already there.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"addNewGenericGlossingReference( {ref!r}, {normalizedHebrewWord} )" )
        assert isinstance( normalizedHebrewWord, str )
        assert ' ' not in normalizedHebrewWord
        assert '/' not in normalizedHebrewWord # Should already be converted to =
        assert normalizedHebrewWord in self.glossingDict
        assert isinstance( ref, tuple ) and len(ref)==4 # BBB,C,V plus word# (starting with 1)

        (genericGloss,genericReferencesList,specificReferencesDict) = self.glossingDict[normalizedHebrewWord]
        assert ref not in genericReferencesList
        if ref not in genericReferencesList:
            genericReferencesList.append( ref )
            self.glossingDict[normalizedHebrewWord] = (genericGloss,genericReferencesList,specificReferencesDict)
            self.haveGlossingDictChanges = True
    # end of HebrewWLCBibleAddon.addNewGenericGlossingReference


    def updateGenericGlossingReferences( self ) -> None:
        """
        Go through the entire WLC and check for words that we already have a gloss for
            and update the reference fields.
        """
        from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Updating references for WLC generic glosses…" )

        self.loadBooks()
        numRefsAdded = 0
        for BBB,bookObject in self.books.items(): # These don't seem to be in order!
            # The following few lines show a way to iterate through all verses
            #   (assuming all chapters are full of verses -- not sure how it handles bridged verses)
            C = V = 1
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, BBB )
            while True:
                currentVerseKey = SimpleVerseKey( BBB, C, V )
                try: verseDataList, context = self.getContextVerseData( currentVerseKey )
                except KeyError:
                    C, V = C+1, 1
                    currentVerseKey = SimpleVerseKey( BBB, C, V )
                    try: verseDataList, context = self.getContextVerseData( currentVerseKey )
                    except KeyError: break # start next book
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "context", context )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "verseDataList", verseDataList )
                for verseDataEntry in verseDataList:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "verseDataEntry", verseDataEntry )
                    assert isinstance( verseDataEntry, InternalBibleEntry )
                    marker, cleanText, extras = verseDataEntry.getMarker(), verseDataEntry.getCleanText(), verseDataEntry.getExtras()
                    adjustedText, original_text = verseDataEntry.getAdjustedText(), verseDataEntry.getOriginalText()
                    if marker in ('v~','XXXp~'):
                        verseDictList = self.getVerseDictList( verseDataEntry, currentVerseKey )
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, currentVerseKey.getShortText(), "verseDictList", verseDictList )
                        for j,verseDict in enumerate( verseDictList ): # each verseDict represents one word or token
                            fullRefTuple = (BBB,str(C),str(V),str(j+1))
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, fullRefTuple, verseDict )
                            word = verseDict['word']
                            normalizedHebrewWord =  self.removeCantillationMarks( word, removeMetegOrSiluq=True ) \
                                        .replace( ORIGINAL_MORPHEME_BREAK_CHAR, OUR_MORPHEME_BREAK_CHAR )
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '  ', len(word), repr(word), len(normalizedHebrewWord), repr(normalizedHebrewWord) )
                            genericGloss,genericReferencesList,specificReferencesDict = self.glossingDict[normalizedHebrewWord] \
                                                    if normalizedHebrewWord in self.glossingDict else ('',[],{})
                            #if genericGloss: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, fullRefTuple, repr(genericGloss) )
                            if genericGloss and genericGloss not in '־׃ספ-' and fullRefTuple not in genericReferencesList:
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Adding {fullRefTuple}" )
                                self.addNewGenericGlossingReference( normalizedHebrewWord, fullRefTuple )
                                numRefsAdded += 1
                V = V + 1
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {numRefsAdded:,} new references added ({len(self.glossingDict):,} words in dict)" )
    # end of HebrewWLCBibleAddon.updateGenericGlossingReferences
# end of HebrewWLCBibleAddon class



class OSISHebrewWLCBible( OSISXMLBible, HebrewWLCBibleAddon ):
    """
    Class for handling a Hebrew WLC (OSIS XML) object (which may contain one or more Bible books)
    """
    def __init__( self, OSISXMLFileOrFilepath=None ) -> None:
        """
        Create an empty object.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"OSISHebrewWLCBible.__init__( {OSISXMLFileOrFilepath} )" )

        if not OSISXMLFileOrFilepath: OSISXMLFileOrFilepath = DEFAULT_OSIS_WLC_FILEPATH
        OSISXMLBible.__init__( self, OSISXMLFileOrFilepath, givenName='Westminster Leningrad Codex', givenAbbreviation='WLC' )
        HebrewWLCBibleAddon.__init__( self )
    # end of OSISHebrewWLCBible.__init__
# end of OSISHebrewWLCBible class



class PickledHebrewWLCBible( PickledBible, HebrewWLCBibleAddon ):
    """
    Class for handling a pickled Hebrew WLC object (which may contain one or more Bible books)

    This class doesn't deal at all with XML, only with Python dictionaries, etc.
    """
    def __init__( self, zippedPickleFilepath=None ) -> None:
        """
        Create an empty object.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"PickledHebrewWLCBible.__init__( {zippedPickleFilepath} )" )

        if not zippedPickleFilepath: zippedPickleFilepath = DEFAULT_ZIPPED_PICKLED_WLC_FILEPATH
        if not os.path.exists( zippedPickleFilepath ):
            logging.critical( f"PickledHebrewWLCBible: filepath doesn't exist: {zippedPickleFilepath}" )
            return
        PickledBible.__init__( self, zippedPickleFilepath )
        HebrewWLCBibleAddon.__init__( self )
        # end of PickledHebrewWLCBible.__init__
# end of PickledHebrewWLCBible class



def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey
    from bible_organisational_system import InternalBibleEntryList, InternalBibleEntry

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    # Demonstrate the Hebrew WLC class
    standardTestReferences = ('GEN', '1', '1'), ('SA1','1','1'), ('DAN', '1', '5')

    if 1: # Test one book
        #testFile = BibleOrgSysGlobals.BADBAD_PARALLEL_RESOURCES_BASE_FOLDERPATH.joinpath( 'morphhb/wlc/Ruth.xml' ) # Hebrew Ruth
        testFile = BibleOrgSysGlobals.BADBAD_PARALLEL_RESOURCES_BASE_FOLDERPATH.joinpath( 'morphhb/wlc/Dan.xml' ) # Hebrew Daniel
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nA/ Demonstrating the Hebrew WLC class (one book only)…" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, testFile )
        wlc = OSISHebrewWLCBible( testFile )
        wlc.load() # Load and process the XML book
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, str(wlc)+'\n' ) # Just print a summary

        for testReference in standardTestReferences:
            testKey = SimpleVerseKey( testReference[0], testReference[1], testReference[2] )
            verseDataList = wlc.getVerseDataList( testKey )
            if verseDataList is not None: assert isinstance( verseDataList, InternalBibleEntryList )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, testKey )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "VDL", str(verseDataList)+'\n' )
            verseText = wlc.getVerseText( testKey )
            wlc.currentText = verseText
            if BibleOrgSysGlobals.verbosityLevel > 0:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "These all display left-to-right in the terminal unfortunately  :-(" )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseText )
            verseText = wlc.removeMorphemeBreaks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without morpheme breaks" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, verseText )
            verseText = wlc.removeCantillationMarks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without cantillation marks" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, verseText )
            consonantalVerseText = wlc.removeVowelPointing()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without vowel pointing" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, str(consonantalVerseText)+'\n' )
            break

    if 1: # Load all books and test
        testFolder = DEFAULT_OSIS_WLC_FILEPATH # Hebrew
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nB/ Demonstrating the Hebrew WLC class (whole Bible)…" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, testFolder )
        wlc = OSISHebrewWLCBible( testFolder )
        wlc.loadBooks() # Load and process the XML files
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, str(wlc)+'\n' ) # Just print a summary

        for testReference in standardTestReferences:
            testKey = SimpleVerseKey( testReference[0], testReference[1], testReference[2] )
            verseDataList = wlc.getVerseDataList( testKey )
            if verseDataList is not None: assert isinstance( verseDataList, InternalBibleEntryList )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, testKey )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"VDL {verseDataList}\n" )
            verseText = wlc.getVerseText( testKey )
            wlc.currentText = verseText
            if BibleOrgSysGlobals.verbosityLevel > 0:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "These all display left-to-right in the terminal unfortunately  :-(" )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseText )
            verseText = wlc.removeMorphemeBreaks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without morpheme breaks" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, verseText )
            verseText = wlc.removeCantillationMarks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without cantillation marks" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, verseText )
            consonantalVerseText = wlc.removeVowelPointing()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without vowel pointing" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, str(consonantalVerseText)+'\n' )
            # Check code for expanding morphological abbreviations
            if verseDataList is not None:
                for verseDataEntry in verseDataList:
                    assert isinstance( verseDataEntry, InternalBibleEntry )
                    marker = verseDataEntry.getMarker()
                    if marker in ('v~','XXXp~'):
                        verseDictList = wlc.getVerseDictList( verseDataEntry, testKey )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "verseDictList", verseDictList )
                        for j, verseDict in enumerate( verseDictList ):
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "verseDict", verseDict ) # for one word
                            #word = verseDict['word']
                            if 'morph' in verseDict:
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {wlc.expandMorphologyAbbreviations( verseDict['morph'] )}" )
            break

    if 1: # Load books as we test
        testFolder = DEFAULT_OSIS_WLC_FILEPATH # Hebrew
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nC/ Demonstrating the Hebrew WLC class (load on the go)…" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, testFolder )
        wlc = OSISHebrewWLCBible( testFolder )
        #wlc.load() # Load and process the XML
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, str(wlc)+'\n' ) # Just print a summary

        for testReference in standardTestReferences:
            testKey = SimpleVerseKey( testReference[0], testReference[1], testReference[2] )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, testKey )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"VD {wlc.getVerseDataList( testKey )}\n" )
            verseText = wlc.getVerseText( testKey )
            wlc.currentText = verseText
            if BibleOrgSysGlobals.verbosityLevel > 0:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "These all display left-to-right in the terminal unfortunately  :-(" )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseText )
            verseText = wlc.removeMorphemeBreaks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without morpheme breaks" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, verseText )
            verseText = wlc.removeCantillationMarks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without cantillation marks" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, verseText )
            consonantalVerseText = wlc.removeVowelPointing()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without vowel pointing" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, str(consonantalVerseText)+'\n' )
            break

    if 1: # Test some of the glossing functions
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nD/ Demonstrating the Hebrew WLC glossing functions…" )
        wlc = OSISHebrewWLCBible( DEFAULT_OSIS_WLC_FILEPATH )
        wlc.loadGlossingDict()
        wlc.exportGlossingDictionary()
        wlc.saveAnyChangedGlosses()
        wlc.importGlossingDictionary()
        wlc.importGlossingDictionary( overrideFlag=True )

    if 1: # Test some of the glossing functions
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nE/ Adding new references to glossing dict…" )
        wlc = OSISHebrewWLCBible()
        wlc.loadGlossingDict()
        wlc.updateGenericGlossingReferences()
        wlc.saveAnyChangedGlosses( exportAlso = True )

    if 1: # Test some of the glossing functions
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nF/ Demonstrating the Hebrew WLC glossing functions…" )
        if not os.path.exists( DEFAULT_ZIPPED_PICKLED_WLC_FILEPATH ):
            logging.critical( f"HebrewWLCBible.demoF: filepath doesn't exist: {DEFAULT_ZIPPED_PICKLED_WLC_FILEPATH}" )
        else:
            wlc = PickledHebrewWLCBible( DEFAULT_ZIPPED_PICKLED_WLC_FILEPATH )
            wlc.loadGlossingDict()
            wlc.exportGlossingDictionary()
            wlc.saveAnyChangedGlosses()
            wlc.importGlossingDictionary()
            wlc.importGlossingDictionary( overrideFlag=True )

    if 1: # Test some of the glossing functions
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nG/ Adding new references to glossing dict…" )
        if not os.path.exists( DEFAULT_ZIPPED_PICKLED_WLC_FILEPATH ):
            logging.critical( f"HebrewWLCBible.demoG: filepath doesn't exist: {DEFAULT_ZIPPED_PICKLED_WLC_FILEPATH}" )
        else:
            wlc = PickledHebrewWLCBible()
            wlc.loadGlossingDict()
            wlc.updateGenericGlossingReferences()
            wlc.saveAnyChangedGlosses( exportAlso = True )
# end of HebrewWLCBible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey
    from bible_organisational_system import InternalBibleEntryList, InternalBibleEntry

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    # Demonstrate the Hebrew WLC class
    standardTestReferences = ('GEN', '1', '1'), ('SA1','1','1'), ('DAN', '1', '5')

    if 1: # Test one book
        #testFile = BibleOrgSysGlobals.BADBAD_PARALLEL_RESOURCES_BASE_FOLDERPATH.joinpath( 'morphhb/wlc/Ruth.xml' ) # Hebrew Ruth
        testFile = BibleOrgSysGlobals.BADBAD_PARALLEL_RESOURCES_BASE_FOLDERPATH.joinpath( 'morphhb/wlc/Dan.xml' ) # Hebrew Daniel
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nA/ Demonstrating the Hebrew WLC class (one book only)…" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, testFile )
        wlc = OSISHebrewWLCBible( testFile )
        wlc.load() # Load and process the XML book
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, str(wlc)+'\n' ) # Just print a summary

        for testReference in standardTestReferences:
            testKey = SimpleVerseKey( testReference[0], testReference[1], testReference[2] )
            verseDataList = wlc.getVerseDataList( testKey )
            if verseDataList is not None: assert isinstance( verseDataList, InternalBibleEntryList )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, testKey )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "VDL", str(verseDataList)+'\n' )
            verseText = wlc.getVerseText( testKey )
            wlc.currentText = verseText
            if BibleOrgSysGlobals.verbosityLevel > 0:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "These all display left-to-right in the terminal unfortunately  :-(" )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseText )
            verseText = wlc.removeMorphemeBreaks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without morpheme breaks" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, verseText )
            verseText = wlc.removeCantillationMarks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without cantillation marks" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, verseText )
            consonantalVerseText = wlc.removeVowelPointing()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without vowel pointing" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, str(consonantalVerseText)+'\n' )

    if 1: # Load all books and test
        testFolder = DEFAULT_OSIS_WLC_FILEPATH # Hebrew
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nB/ Demonstrating the Hebrew WLC class (whole Bible)…" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, testFolder )
        wlc = OSISHebrewWLCBible( testFolder )
        wlc.loadBooks() # Load and process the XML files
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, str(wlc)+'\n' ) # Just print a summary

        for testReference in standardTestReferences:
            testKey = SimpleVerseKey( testReference[0], testReference[1], testReference[2] )
            verseDataList = wlc.getVerseDataList( testKey )
            if verseDataList is not None: assert isinstance( verseDataList, InternalBibleEntryList )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, testKey )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"VDL {verseDataList}\n" )
            verseText = wlc.getVerseText( testKey )
            wlc.currentText = verseText
            if BibleOrgSysGlobals.verbosityLevel > 0:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "These all display left-to-right in the terminal unfortunately  :-(" )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseText )
            verseText = wlc.removeMorphemeBreaks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without morpheme breaks" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, verseText )
            verseText = wlc.removeCantillationMarks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without cantillation marks" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, verseText )
            consonantalVerseText = wlc.removeVowelPointing()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without vowel pointing" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, str(consonantalVerseText)+'\n' )
            # Check code for expanding morphological abbreviations
            if verseDataList is not None:
                for verseDataEntry in verseDataList:
                    assert isinstance( verseDataEntry, InternalBibleEntry )
                    marker = verseDataEntry.getMarker()
                    if marker in ('v~','XXXp~'):
                        verseDictList = wlc.getVerseDictList( verseDataEntry, testKey )
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "verseDictList", verseDictList )
                        for j, verseDict in enumerate( verseDictList ):
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "verseDict", verseDict ) # for one word
                            #word = verseDict['word']
                            if 'morph' in verseDict:
                                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {wlc.expandMorphologyAbbreviations( verseDict['morph'] )}" )

    if 1: # Load books as we test
        testFolder = DEFAULT_OSIS_WLC_FILEPATH # Hebrew
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nC/ Demonstrating the Hebrew WLC class (load on the go)…" )
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, testFolder )
        wlc = OSISHebrewWLCBible( testFolder )
        #wlc.load() # Load and process the XML
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, str(wlc)+'\n' ) # Just print a summary

        for testReference in standardTestReferences:
            testKey = SimpleVerseKey( testReference[0], testReference[1], testReference[2] )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, testKey )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"VD {wlc.getVerseDataList( testKey )}\n" )
            verseText = wlc.getVerseText( testKey )
            wlc.currentText = verseText
            if BibleOrgSysGlobals.verbosityLevel > 0:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "These all display left-to-right in the terminal unfortunately  :-(" )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseText )
            verseText = wlc.removeMorphemeBreaks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without morpheme breaks" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, verseText )
            verseText = wlc.removeCantillationMarks()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without cantillation marks" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, verseText )
            consonantalVerseText = wlc.removeVowelPointing()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, "Without vowel pointing" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                vPrint( 'Normal', DEBUGGING_THIS_MODULE, str(consonantalVerseText)+'\n' )

    if 1: # Test some of the glossing functions
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nD/ Demonstrating the Hebrew WLC glossing functions…" )
        wlc = OSISHebrewWLCBible( DEFAULT_OSIS_WLC_FILEPATH )
        wlc.loadGlossingDict()
        wlc.exportGlossingDictionary()
        wlc.saveAnyChangedGlosses()
        wlc.importGlossingDictionary()
        wlc.importGlossingDictionary( overrideFlag=True )

    if 1: # Test some of the glossing functions
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nE/ Adding new references to glossing dict…" )
        wlc = OSISHebrewWLCBible()
        wlc.loadGlossingDict()
        wlc.updateGenericGlossingReferences()
        wlc.saveAnyChangedGlosses( exportAlso = True )

    if 1: # Test some of the glossing functions
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nF/ Demonstrating the Hebrew WLC glossing functions…" )
        if not os.path.exists( DEFAULT_ZIPPED_PICKLED_WLC_FILEPATH ):
            logging.critical( f"HebrewWLCBible.demoF: filepath doesn't exist: {DEFAULT_ZIPPED_PICKLED_WLC_FILEPATH}" )
        else:
            wlc = PickledHebrewWLCBible( DEFAULT_ZIPPED_PICKLED_WLC_FILEPATH )
            wlc.loadGlossingDict()
            wlc.exportGlossingDictionary()
            wlc.saveAnyChangedGlosses()
            wlc.importGlossingDictionary()
            wlc.importGlossingDictionary( overrideFlag=True )

    if 1: # Test some of the glossing functions
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nG/ Adding new references to glossing dict…" )
        if not os.path.exists( DEFAULT_ZIPPED_PICKLED_WLC_FILEPATH ):
            logging.critical( f"HebrewWLCBible.demoG: filepath doesn't exist: {DEFAULT_ZIPPED_PICKLED_WLC_FILEPATH}" )
        else:
            wlc = PickledHebrewWLCBible()
            wlc.loadGlossingDict()
            wlc.updateGenericGlossingReferences()
            wlc.saveAnyChangedGlosses( exportAlso = True )
# end of HebrewWLCBible.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=False )

    if 0: # Update the glossing dictionary from the text file
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nUpdating Hebrew WLC glossing dictionary from text file…" )
        wlc = OSISHebrewWLCBible( DEFAULT_OSIS_WLC_FILEPATH )
        wlc.glossingDictFilepath = DEFAULT_GLOSSING_DICT_FILEPATH
        wlc.importGlossingDictionary() # That we've edited in a text editor
        #wlc.exportGlossingDictionary()
        wlc.haveGlossingDictChanges = True
        wlc.saveAnyChangedGlosses()
    else: # normally
        fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of HebrewWLCBible.py
