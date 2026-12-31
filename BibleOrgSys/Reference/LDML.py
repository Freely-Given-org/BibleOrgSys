#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# LDML.py
#
# Module handling Unicode LOCALE DATA MARKUP LANGUAGE (XML) files
#
# Copyright (C) 2017-2023 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module handling / reading Unicode LDML XML files.
    LDML = Locale Data Markup Language (see http://unicode.org/reports/tr35/tr35-4.html)

The XML data file is loaded into a Python dictionary and made available in
    that form.

This module (and most of the Bible Organisational System / BOS modules that
    load XML files) do it quite manually and quite pedantically. Although
    this makes what could be simple code quite long, it does allow us to
    be alerted if/when the file format (which we have no control over) is
    modified or extended.

Note that this module is not developed from the specification above,
    but rather from loading a large range of actual data files.

Like all of the BOS file-loading modules, this code aims to be quite
    fault-tolerant, except when the strictCheckingFlag is set,
    in which case it should assert False, "We want to stop here" on any errors.

The module is tested on LDML files from the SIL NRSI SLDR Github repository
    at https://github.com/silnrsi/sldr

CLDR stands for Common Locale Data Repository.

NOTE: This preliminary module currently parses a range of XML files
        but does not yet store the parsed data in many cases.
"""

import sys
import os
from pathlib import Path
import logging
# import multiprocessing
from xml.etree.ElementTree import ElementTree

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint


LAST_MODIFIED_DATE = '2026-12-31' # by Claude for RJH
SHORT_PROGRAM_NAME = "LDML_Handler"
PROGRAM_NAME = "Unicode LOCALE DATA MARKUP LANGUAGE handler"
PROGRAM_VERSION = '0.14'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


DRAFT_VALUES = ( 'provisional', 'contributed', 'unconfirmed', 'approved',
                'proposed', # 'proposed' is not in the Unicode standard but does occur in SIL sldr files
                'generated', 'suspect' ) # Seems new ??? TODO: Check it out



def getFlagFromAttribute( attributeName, attributeValue ):
    """
    Get a 'true' or 'false' string and convert to True/False.
    """
    if attributeValue == 'true': return True
    if attributeValue == 'false': return False
    logging.error( f"Unexpected {attributeName} attribute value of {attributeValue}" )
    return attributeValue
# end of getFlagFromAttribute

def getFlagFromText( subelement ):
    """
    Get a 'true' or 'false' string and convert to True/False.
    """
    if subelement.text == 'true': return True
    if subelement.text == 'false': return False
    logging.error( f"Unexpected {subelement.tag} text value of {subelement.text}" )
    return subelement.text
# end of getFlagFromText



class LDMLFile:
    """
    A class to load and validate the XML Unicode LOCALE DATA MARKUP LANGUAGE files.
    """
    def __init__( self, givenFolderName, givenFilename ) -> None:
        """
        """
        assert givenFolderName
        assert givenFilename
        assert givenFilename.endswith( '.ldml' ) or givenFilename.endswith( '.xml' )

        self.givenFolderName, self.givenFilename = givenFolderName, givenFilename
        self.filepath = os.path.join( givenFolderName, givenFilename )
        if givenFilename.endswith( '.ldml' ): removeLength = 5
        elif givenFilename.endswith( '.xml' ): removeLength = 4
        else: removeLength = 0
        self.languageCode = givenFilename[:-removeLength] # Remove the dot and the file-extension
    # end of LDMLFile.__init__


    def load( self ) -> dict:
        """
        Load the something.ldml file (which is an LDML file) and parse it into the dictionary PTXLanguages.

        LDML = Locale Data Markup Language (see http://unicode.org/reports/tr35/tr35-4.html)
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "load()" )

        SIL_URN_Prefix = '{urn://www.sil.org/ldml/0.1}'
        lenSILURNPrefix = len( SIL_URN_Prefix )
        def removeSILPrefix( someText ):
            """
            Remove the SIL URN which might be prefixed to the element tag.
            """
            if someText and someText.startswith( SIL_URN_Prefix ): return someText[lenSILURNPrefix:]
            return someText
        # end of removeSILPrefix


        def loadIdentity( element, elementLocation, identity ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'version':
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    number = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereV6", attrib, value )
                        if attrib=='number': number = value
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert subelement.tag not in identity
                    identity[subelement.tag] = number
                elif subelement.tag == 'generation':
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    date = None
                    for attrib,value in subelement.items():
                        if attrib=='date': date = value
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert subelement.tag not in identity
                    identity[subelement.tag] = date
                elif subelement.tag in ('language','territory'):
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    lgType = lgCode = lgName = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereLorT6", attrib, value )
                        if attrib=='type': lgType = value
                        elif attrib=='code': lgCode = value
                        elif attrib=='name': lgName = value
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if subelement.tag in identity: logging.critical("Losing lang/terr data here")
                    identity[subelement.tag] = lgType, lgCode, lgName
                elif subelement.tag == 'script':
                    #BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    # TODO: Losing text here
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    sName = sCode = sType = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereS6", attrib, value )
                        if attrib=='name': sName = value; assert sName in ('Latin','Arabic')
                        elif attrib=='code': sCode = value; assert sCode in ('Latn','Arab')
                        elif attrib=='type': sType = value # assert sType in ('Latn','Ethi','Cans','Deva') # Why in type??? Mistake???
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if subelement.tag in identity: logging.critical("Losing script data here")
                    identity[subelement.tag] = (sName,sCode)
                elif subelement.tag == 'variant':
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    vType = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereV6", attrib, value )
                        if attrib=='type': vType = value; assert vType in ('POSIX','VALENCIA','x-Lati-BF','x-Susu-002','x-kala')
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert subelement.tag not in identity
                    identity[subelement.tag] = vType
                elif subelement.tag == 'special':
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation}…" )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        windowsLCID = draft = source = sDefaultRegion = None
                        for attrib,value in sub2element.items():
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereSP", attrib, value )
                            if attrib=='windowsLCID': windowsLCID = value
                            elif attrib=='draft': draft = value; assert draft in DRAFT_VALUES
                            elif attrib=='source': source = value
                            elif attrib=='defaultRegion': sDefaultRegion = value
                            elif attrib=='uid': sUID = value; assert sUID=='dbl'
                            elif attrib=='usage': sUsage = value; assert sUsage=='unused'
                            elif attrib=='alt': sAlt = value; assert sAlt=='proposed-dbl'
                            else:
                                logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        assert subelement.tag not in identity
                        identity[subelement.tag] = {'tag':sub2element.tag,'windowsLCID':windowsLCID,'draft':draft,'source':source}
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            return identity
        # end of loadIdentity


        def loadContacts( element, elementLocation, contacts ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'contact':
                    cName = cEmail = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereC1", attrib, value )
                        if attrib=='name': cName = value
                        elif attrib=='email': cEmail = value
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert cName not in contacts
                    contacts[cName] = cEmail
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            return contacts
        # end of loadContacts


        def loadComments( element, elementLocation, comments ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'entry':
                    cDate = cName = cComment = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereC2", attrib, value )
                        if attrib=='date': cDate = value
                        elif attrib=='name': cName = value
                        elif attrib=='comment': cComment = value
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert cDate not in comments # Note: comment date might not be unique ???
                    comments[cDate] = (cName,cComment)
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            return comments
        # end of loadComments


        def loadStatus( element, elementLocation, status ):
            """
            Returns the updated dictionary.
            """
            sValue = None
            for attrib,value in element.items():
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereSt2", attrib, value )
                if attrib=='value': sValue = value
                else:
                    logging.error( f"Unprocessed {elementLocation!r} attribute ({attrib}) in {value}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            assert element.tag not in status
            status[element.tag] = sValue
            return status
        # end of loadStatus


        def loadCharacters( element, elementLocation, characters ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    ProcessingCharacters {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'exemplarCharacters':
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    ecType = ecDraft = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'ECattrib', attrib, repr(value) )
                        # TODO: Check if 'numbers' is an error
                        if attrib=='type': ecType = value; assert ecType in ('auxiliary','index','digits','punctuation','numbers')
                        elif attrib=='draft': ecDraft = value; assert ecDraft in DRAFT_VALUES
                        elif attrib=='alt': ecAlt = value; assert ecAlt=='proposed-dbl'
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if subelement.tag not in characters:
                        characters[subelement.tag] = []
                    characters[subelement.tag].append( (ecType,subelement.text) )
                elif subelement.tag == 'ellipsis':
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    eType = eDraft = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'attribE2', attrib, repr(value) )
                        if attrib=='type': eType = value; assert eType in ('initial','medial','final','word-initial','word-medial','word-final')
                        elif attrib=='draft': eDraft = value; assert eDraft in DRAFT_VALUES
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if subelement.tag not in characters:
                        characters[subelement.tag] = []
                    characters[subelement.tag].append( (eType,subelement.text) )
                elif subelement.tag == 'special':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    assert subelement.tag not in characters
                    characters[subelement.tag] = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation}…" )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        secType = None
                        for attrib,value in sub2element.items():
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "heref7", attrib, value )
                            if attrib=='type': secType = value
                            elif attrib=='draft': secDraft = value; assert secDraft in DRAFT_VALUES
                            else:
                                logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if sub2element.tag not in characters[subelement.tag]:
                            characters[subelement.tag][sub2element.tag] = []
                        characters[subelement.tag][sub2element.tag].append( (secType,sub2element.text) )
                elif subelement.tag == 'moreInformation':
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    miDraft = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                        if attrib=='draft': miDraft = value; assert miDraft in DRAFT_VALUES
                        else:
                            logging.error( f"Unprocessed {su2elementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert subelement.tag not in characters
                    characters[subelement.tag] = subelement.text
                elif subelement.tag == 'parseLenients':
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    # TODO: Write this
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            return characters
        # end of loadCharacters


        def loadDelimiters( element, elementLocation, delimiters ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag in ('quotationStart','quotationEnd','alternateQuotationStart','alternateQuotationEnd'):
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    qDraft = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here9", attrib, value )
                        if attrib=='draft': qDraft = value; assert qDraft in DRAFT_VALUES
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert subelement.tag not in delimiters
                    delimiters[subelement.tag] = subelement.text
                elif subelement.tag == 'special':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    assert subelement.tag not in delimiters
                    delimiters[subelement.tag] = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        adjusted2Tag = removeSILPrefix( sub2element.tag )
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation}…" )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if adjusted2Tag not in delimiters:
                            delimiters[subelement.tag][adjusted2Tag] = {}
                        paraContinueType = None
                        for attrib,value in sub2element.items():
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here9", attrib, value )
                            if attrib=='paraContinueType': paraContinueType = value
                            else:
                                logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        for sub3element in sub2element:
                            sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                            adjusted3Tag = removeSILPrefix( sub3element.tag )
                            #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation}…" )
                            #BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation, "ABC" )
                            BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                            openA = close = level = paraClose = pattern = context = qContinue = qType = None
                            for attrib,value in sub3element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, attrib, value )
                                if attrib=='open': openA = value
                                elif attrib=='close': close = value
                                elif attrib=='level':
                                    level = value
                                    if DEBUGGING_THIS_MODULE: assert level in '123'
                                elif attrib=='paraClose':
                                    paraClose = value
                                    if DEBUGGING_THIS_MODULE: assert paraClose in ('false',)
                                elif attrib=='pattern': pattern = value
                                elif attrib=='context':
                                    context = value
                                    if DEBUGGING_THIS_MODULE: assert context in ('medial','final')
                                elif attrib=='continue':
                                    qContinue = value
                                elif attrib=='type':
                                    qType = value
                                else:
                                    logging.error( f"DS Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            if adjusted3Tag not in delimiters[subelement.tag][adjusted2Tag]:
                                delimiters[subelement.tag][adjusted2Tag][adjusted3Tag] = []
                            delimiters[subelement.tag][adjusted2Tag][adjusted3Tag] \
                                    .append( (openA,close,level,paraClose,pattern,context,paraContinueType,qContinue,qType,sub3element.text) )
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, '\n', element.tag, LDMLData[element.tag] )
            return delimiters
        # end of loadDelimiters


        def loadLayout( element, elementLocation, layout ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'orientation':
                    assert subelement.tag not in layout
                    layout[subelement.tag] = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation}…" )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        if sub2element.tag == 'orientation':
                            oLines = oCharacters = None
                            for attrib,value in sub2element.items():
                                if attrib=='lines': oLines = value; assert oLines in ('left-to-right',)
                                elif attrib=='characters': oCharacters = value; assert oCharacters in ('top-to-bottom',)
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        elif sub2element.tag in ('characterOrder','lineOrder','characters','lines'):
                            BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2elementLocation )
                            pass # Save data XXXXXXXXXXXXXXXXXXX
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        assert sub2element.tag not in layout[subelement.tag]
                        layout[subelement.tag][sub2element.tag] = sub2element.text
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
            return layout
        # end of loadLayout


        def loadNumbers( element, elementLocation, numbers ):
            """
            Returns the updated dictionary.
            """
            currencies = {}
            percentFormats = {}
            decimalFormats = {}
            miscPatterns = {}
            otherNumberingSystems = {}
            scientificFormats = {}
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'defaultNumberingSystem':
                    dnsDraft = None
                    for attrib,value in subelement.items():
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here dns1", attrib, value )
                        if attrib=='draft': dnsDraft = value; assert dnsDraft in DRAFT_VALUES
                        elif attrib=='alt': dnsAlt = value; assert dnsAlt=='latn'
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if subelement.tag in numbers:logging.critical("Losing defaultNumberingSystem data here")
                    numbers[subelement.tag]  = subelement.text
                elif subelement.tag == 'numberingSystem': # Only in Paratext8 files
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    nID = digits = nType = None
                    for attrib,value in subelement.items():
                        if attrib=='id': nID = value
                        elif attrib=='digits': digits = value
                        elif attrib=='type': nType = value
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert subelement.tag not in numbers
                    numbers[subelement.tag] = (nID,digits,nType)
                elif subelement.tag == 'symbols':
                    symbols = {}
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    numberSystem = None
                    for attrib,value in subelement.items():
                        if attrib=='numberSystem': numberSystem = value
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if numberSystem not in symbols:
                        symbols[numberSystem] = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation} ({sub2element.tag.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        sAlt = sDraft = sSource = sPath = None
                        for attrib,value in sub2element.items():
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here dn2", attrib, value )
                            if attrib=='alt': sAlt = value; assert sAlt in ('variant',)
                            elif attrib=='draft': sDraft = value; assert sDraft in DRAFT_VALUES
                            elif attrib=='source': sSource = value; assert sSource in ('locale',)
                            elif attrib=='path': sPath = value # This is a relative path
                            else:
                                logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if sub2element.tag not in symbols[numberSystem]:
                            symbols[numberSystem][sub2element.tag] = sub2element.text
                    if symbols:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "symbols", symbols, subelement.tag )
                        #assert subelement.tag not in numbers # losing data here XXXXXXXXXXXXXXXXXXXXXXX
                        if subelement.tag in numbers: logging.critical( f"Losing data here for {subelement.tag!r} numbers field" )
                        numbers[subelement.tag] = symbols
                elif subelement.tag == 'currencyFormats':
                    currencyFormats = {}
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    numberSystem = None
                    for attrib,value in subelement.items():
                        if attrib=='numberSystem': numberSystem = value
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if numberSystem not in currencyFormats:
                        currencyFormats[numberSystem] = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation} ({sub2element.tag.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        #if sub2element.tag not in currencyFormats[numberSystem]:
                            #currencyFormats[numberSystem][sub2element.tag] = sub2element.text
                        if sub2element.tag == 'currencyFormatLength':
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                            cflType = alt = None
                            for attrib,value in sub2element.items():
                                if attrib=='type': cflType = value; assert cflType in ('short',)
                                #elif attrib=='alt': alt = value
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'currencyFormat':
                                    draft = cfType = alt = None
                                    for attrib,value in sub3element.items():
                                        if attrib=='type': cfType = value
                                        #elif attrib=='alt': alt = value
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingCF {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'pattern':
                                            pType = pCount = pDraft = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here CF-T7", attrib, value )
                                                if attrib=='type': pType = value # assert pType in ('1000','10000')
                                                elif attrib=='count': pCount = value; assert pCount in ('zero','one','two','other','few','many')
                                                elif attrib=='draft': pDraft = value; assert pDraft in DRAFT_VALUES
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            pass # Save text XXXXX
                                        elif sub4element.tag == 'alias':
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                            aSource = aPath = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA39", attrib, value )
                                                if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                elif attrib=='path': aPath = value # aPath is a relative path
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        elif sub2element.tag == 'unitPattern':
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            upCount = upDraft = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here UP7", attrib, value )
                                if attrib=='count': upCount = value; assert upCount in ('zero','one','two','other','few','many')
                                elif attrib=='draft': upDraft = value; assert upDraft in DRAFT_VALUES
                                #elif attrib=='alt': alt = value
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            pass # Save text XXXXXXXXXXXXXXXXXXXXXX
                        elif sub2element.tag == 'currencySpacing':
                            BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            #upCount = upDraft = None
                            #for attrib,value in sub2element.items():
                                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here UP7", attrib, value )
                                #if attrib=='count': upCount = value; assert upCount in ('zero','one','two','other','few','many')
                                #elif attrib=='draft': upDraft = value; assert upDraft in DRAFT_VALUES
                                ##elif attrib=='alt': alt = value
                                #else:
                                    #logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        ProcessingCS {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag in ('beforeCurrency','afterCurrency'):
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                    #draft = cfType = alt = None
                                    #for attrib,value in sub3element.items():
                                        #if attrib=='type': cfType = value
                                        ##elif attrib=='alt': alt = value
                                        #else:
                                            #logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingBfC {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag in ('currencyMatch','surroundingMatch','insertBetween'):
                                            #pType = pCount = pDraft = None
                                            #for attrib,value in sub4element.items():
                                                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here CF-T7", attrib, value )
                                                #if attrib=='type': pType = value # assert pType in ('1000','10000')
                                                #elif attrib=='count': pCount = value; assert pCount in ('zero','one','two','other','few','many')
                                                #elif attrib=='draft': pDraft = value; assert pDraft in DRAFT_VALUES
                                                #else:
                                                    #logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            pass # Save text XXXXX
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'alias':
                                    BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                    aPath = aSource = None
                                    for attrib,value in sub3element.items():
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here A36", attrib, value )
                                        if attrib=='path': aPath = value # This is a relative path
                                        elif attrib=='source': aSource = value; assert aSource in ('locale',)
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                            pass # Save text XXXXXXXXXXXXXXXXXXXXXX
                        elif sub2element.tag == 'alias':
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            aPath = aSource = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here A40", attrib, value )
                                if attrib=='path': aPath = value # This is a relative path
                                elif attrib=='source': aSource = value; assert aSource in ('locale',)
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    if currencyFormats:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "currencyFormats", currencyFormats )
                        #assert subelement.tag not in numbers # losing data here XXXXXXXXXXXXXXXXXXXXXXX
                        if subelement.tag in numbers: logging.critical( f"Losing data here for {subelement.tag!r} currencyFormats field" )
                        numbers[subelement.tag] = currencyFormats
                elif subelement.tag == 'currencies':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'currency':
                            cuType = None
                            for attrib,value in sub2element.items():
                                if attrib=='type': cuType = value
                                #elif attrib=='alt': alt = value
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #assert cuType not in currencies # XXXXXXXXXXXXXX losing some info here
                            if cuType in currencies: logging.critical( f"Losing data here for {cuType!r} currencies field" )
                            currencies[cuType] = {}
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                displayNames = []
                                symbols = []
                                if sub3element.tag == 'displayName':
                                    dnCount = dnDraft = None
                                    for attrib,value in sub3element.items():
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here dn2", attrib, value )
                                        if attrib=='count': dnCount = value
                                        elif attrib=='draft': dnDraft = value; assert dnDraft in DRAFT_VALUES
                                        #elif attrib=='alt': alt = value
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    displayNames.append( (dnCount,sub3element.text) )
                                elif sub3element.tag == 'symbol':
                                    sDraft = sAlt = None
                                    for attrib,value in sub3element.items():
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here S2", attrib, value )
                                        if attrib=='draft': sDraft = value; assert sDraft in DRAFT_VALUES
                                        elif attrib=='alt': sAlt = value; assert sAlt in ('variant','narrow','formal')
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    symbols.append( sub3element.text )
                                elif sub3element.tag in ('pattern','decimal','group'):
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                    symbols.append( sub3element.text )
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                            if displayNames:
                                assert 'displayNames' not in currencies[cuType]
                                currencies[cuType]['displayNames']= displayNames
                            if symbols:
                                assert 'symbols' not in currencies[cuType]
                                currencies[cuType]['symbols']= symbols
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    if currencies:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "currencies", currencies )
                        assert subelement.tag not in numbers
                        numbers[subelement.tag] = currencies

                elif subelement.tag == 'percentFormats':
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    numberSystem = None
                    for attrib,value in subelement.items():
                        if attrib=='numberSystem': numberSystem = value
                        #elif attrib=='alt': alt = value
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'percentFormat':
                            BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2elementLocation )
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                displayNames = []
                                symbols = []
                                if sub3element.tag == 'displayName':
                                    dnCount = None
                                    for attrib,value in sub3element.items():
                                        if attrib=='count': dnCount = value
                                        #elif attrib=='alt': alt = value
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    displayNames.append( (dnCount,sub3element.text) )
                                elif sub3element.tag == 'symbol':
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                    symbols.append( sub3element.text )
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                            if displayNames:
                                assert 'displayNames' not in percentFormats[cuType]
                                percentFormats[cuType]['displayNames']= displayNames
                            if symbols:
                                assert 'symbols' not in percentFormats[cuType]
                                percentFormats[cuType]['symbols']= symbols
                        elif sub2element.tag == 'percentFormatLength':
                            BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2elementLocation )
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'percentFormat':
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          Processing {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'pattern':
                                            pDraft = None
                                            for attrib,value in sub4element.items():
                                                if attrib=='draft': pDraft = value; assert pDraft in DRAFT_VALUES
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            pass # Save text XXXXX
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        elif sub2element.tag == 'alias':
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            aPath = aSource = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here A35", attrib, value )
                                if attrib=='path': aPath = value # This is a relative path
                                elif attrib=='source': aSource = value; assert aSource in ('locale',)
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    if percentFormats:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "percentFormats", percentFormats )
                        assert subelement.tag not in numbers
                        numbers[subelement.tag] = percentFormats

                elif subelement.tag == 'minimumGroupingDigits':
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    mgdDraft = None
                    for attrib,value in subelement.items():
                        if attrib=='draft': mgdDraft = value; assert mgdDraft in DRAFT_VALUES
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    pass # save text XXXXXXXXXXXXXXXXXXX

                elif subelement.tag == 'decimalFormats':
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    numberSystem = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereDF1", attrib, value )
                        if attrib=='numberSystem': numberSystem = value # assert numberSystem in ('latn','arab','arabext','fullwide')
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'decimalFormatLength':
                            dflType = None
                            for attrib,value in sub2element.items():
                                if attrib=='type': dflType = value
                                #elif attrib=='alt': alt = value
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'decimalFormat':
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          Processing {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'pattern':
                                            pType = pCount = pDraft = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here DF-T7", attrib, value )
                                                if attrib=='type': pType = value # assert pType in ('1000','10000')
                                                elif attrib=='count': pCount = value; assert pCount in ('zero','one','two','other','few','many')
                                                elif attrib=='draft': pDraft = value; assert pDraft in DRAFT_VALUES
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            pass # Save text XXXXX
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'xdecimalFormatLength':
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          Processing {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'xpattern':
                                            pType = pCount = pDraft = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here DF-T7", attrib, value )
                                                if attrib=='xtype': pType = value # assert pType in ('1000','10000')
                                                elif attrib=='xcount': pCount = value; assert pCount in ('zero','one','two','other','few','many')
                                                elif attrib=='xdraft': pDraft = value; assert pDraft in DRAFT_VALUES
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            pass # Save text XXXXX
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'alias':
                                    BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                    aPath = aSource = None
                                    for attrib,value in sub3element.items():
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here A31", attrib, value )
                                        if attrib=='path': aPath = value # This is a relative path
                                        elif attrib=='source': aSource = value; assert aSource in ('locale',)
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        elif sub2element.tag == 'alias':
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            aPath = aSource = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here A30", attrib, value )
                                if attrib=='path': aPath = value # This is a relative path
                                elif attrib=='source': aSource = value; assert aSource in ('locale',)
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    if decimalFormats:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "decimalFormats", decimalFormats )
                        assert subelement.tag not in numbers
                        numbers[subelement.tag] = decimalFormats

                elif subelement.tag == 'miscPatterns':
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    numberSystem = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereMP1", attrib, value )
                        if attrib=='numberSystem': numberSystem = value # assert numberSystem in ('latn','arab','arabext','fullwide')
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert numberSystem
                    miscPatterns = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'pattern':
                            pType = pDraft = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereMPp8", attrib, value )
                                if attrib=='type': pType = value; assert pType in ('atLeast','atMost','range','approximately')
                                elif attrib=='draft': pDraft = value; assert pDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            assert pType not in miscPatterns
                            miscPatterns[pType] = sub2element.text
                        elif sub2element.tag == 'alias':
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            aPath = aSource = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here A41", attrib, value )
                                if attrib=='path': aPath = value # This is a relative path
                                elif attrib=='source': aSource = value; assert aSource in ('locale',)
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    if miscPatterns:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "miscPatterns", miscPatterns )
                        if subelement.tag not in numbers:
                            numbers[subelement.tag] = {}
                        assert numberSystem not in numbers[subelement.tag]
                        numbers[subelement.tag][numberSystem] = miscPatterns

                elif subelement.tag == 'otherNumberingSystems':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag in ('traditional','native','finance'):
                            onsDraft = None
                            for attrib,value in sub2element.items():
                                if attrib=='draft': onsDraft = value; assert onsDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            assert sub2element.tag not in otherNumberingSystems
                            otherNumberingSystems[sub2element.tag] = sub2element.text
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    if otherNumberingSystems:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "otherNumberingSystems", otherNumberingSystems )
                        assert subelement.tag not in numbers
                        numbers[subelement.tag] = otherNumberingSystems

                elif subelement.tag == 'scientificFormats':
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    numberSystem = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereSF1", attrib, value )
                        if attrib=='numberSystem': numberSystem = value # assert numberSystem in ('latn','arab','arabext','fullwide')
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            if BibleOrgSysGlobals.strictCheckingFlag: assert numberSystem # Fails in r/root.xml
                    scientificFormats = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'scientificFormatLength':
                            BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2elementLocation )
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'scientificFormat':
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          Processing {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'pattern':
                                            pType = pCount = pDraft = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here SF-T7", attrib, value )
                                                if attrib=='type': pType = value # assert pType in ('1000','10000')
                                                elif attrib=='count': pCount = value; assert pCount in ('zero','one','two','other','few','many')
                                                elif attrib=='draft': pDraft = value; assert pDraft in DRAFT_VALUES
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            pass # Save text XXXXX
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                            assert sub2element.tag not in scientificFormats
                            scientificFormats[sub2element.tag] = sub2element.text
                        elif sub2element.tag == 'alias':
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            aPath = aSource = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here A34", attrib, value )
                                if attrib=='path': aPath = value # This is a relative path
                                elif attrib=='source': aSource = value; assert aSource in ('locale',)
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    if scientificFormats:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "scientificFormats", scientificFormats )
                        if subelement.tag not in numbers:
                            numbers[subelement.tag] = {}
                        assert numberSystem not in numbers[subelement.tag]
                        numbers[subelement.tag][numberSystem] = scientificFormats

                elif subelement.tag == 'minimalPairs':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    # TODO: Write this

                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return numbers
        # end of loadNumbers


        def loadNumberingSystems( element, elementLocation, numberingSystems ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing NumberingSystems {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'numberingSystem':
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    nsID = nsType = nsDigits = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereNS1", attrib, value )
                        if attrib=='id': nsID = value
                        elif attrib=='type': nsType = value; assert nsType in ('numeric',)
                        elif attrib=='digits': nsDigits = value
                        #elif attrib=='xdraft': cDraft = value; assert cDraft in DRAFT_VALUES
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert nsID
                    assert nsID not in numberingSystems
                    numberingSystems[nsID]  = subelement.text
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return numberingSystems
        # end of loadNumberingSystems


        def loadCollations( element, elementLocation, collations ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'defaultCollation':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    assert subelement.tag not in collations
                    collations[subelement.tag]  = subelement.text
                elif subelement.tag == 'collation':
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    if subelement.tag not in collations: collations[subelement.tag] = {} # There can be several collation types
                    cType = cReferences = cDraft = cAlt = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereC5", attrib, value )
                        if attrib=='type': cType = value # assert cType in ('standard','compat','search','traditional','digits-after','eor','phonebook','pinyin')
                        elif attrib=='references': cReferences = value # Contains a URL
                        elif attrib=='alt': cAlt = value; assert cAlt in ('short','proposed')
                        elif attrib=='draft': cDraft = value; assert cDraft in DRAFT_VALUES
                        elif attrib==SIL_URN_Prefix+'modified': cModified = value; assert cModified in ('true',)
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    if cType in collations[subelement.tag]: cType = f"{cType}-{cAlt or cDraft or len(collations[subelement.tag])+1}" # e.g., standard-proposed
                    assert cType not in collations[subelement.tag]
                    collations[subelement.tag][cType] = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation}…" )
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2elementLocation, "DGD561" )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.text and sub2element.text.strip(): # The sorting rules, i.e., <cr> has ICU rules, and Paratext also saves a simple list of letters
                            assert not len(sub2element)
                            collations[subelement.tag][cType][sub2element.tag] = sub2element.text
                            continue
                        if sub2element.tag not in collations[subelement.tag][cType]:
                            collations[subelement.tag][cType][sub2element.tag] = {}
                        for sub3element in sub2element:
                            sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                            #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation}…" )
                            BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation, "DSD354" )
                            BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                            if sub3element.tag not in collations[subelement.tag][cType][sub2element.tag]:
                                collations[subelement.tag][cType][sub2element.tag][sub3element.tag] = []
                            collations[subelement.tag][cType][sub2element.tag][sub3element.tag].append( sub3element.text )
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return collations
        # end of loadCollations


        def loadLocateDisplayNames( element, elementLocation, localeDisplayNames ):
            """
            Returns the updated dictionary.
            """
            languages = {}
            territories = {}
            keys = {}
            types = {}
            scripts = {}
            variants = {}
            codePatterns = {}
            measurementSystems = {}
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #if 1 or DEBUGGING_THIS_MODULE: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    Processing2 '{subelementLocation}' ({subelement.text.strip()})…" )
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'languages':
                    languages = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      ProcessingLgs3a {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'language':
                            lDraft = lType = lAlt = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here Lg7", attrib, value )
                                if attrib=='draft': lDraft = value; assert lDraft in DRAFT_VALUES
                                elif attrib=='type': lType = value
                                elif attrib=='alt': lAlt = value; assert lAlt in ('short','long','variant','secondary','menu')
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #assert lType not in languages # XXXXXXXXXXXXXX losing some info here
                            if lType in languages: logging.critical( f"Losing data here for {lType!r} languages field" )
                            languages[lType] = (lType,sub2element.text,lDraft)
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    if languages:
                        assert subelement.tag not in localeDisplayNames
                        localeDisplayNames[subelement.tag] = languages
                elif subelement.tag == 'territories':
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing3b {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'territory':
                            tDraft = tType = tAlt = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereT8", attrib, value )
                                if attrib=='draft': tDraft = value; assert tDraft in DRAFT_VALUES
                                elif attrib=='type': tType = value
                                elif attrib=='alt': tAlt = value; assert tAlt in ('short','variant')
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #assert tType not in territories # Losing info here XXXXXXXXXXXXXXXXXXXXXXX
                            if tType in territories: logging.critical( f"Losing data here for {tType!r} territories field" )
                            territories[tType] = (tType,sub2element.text,tDraft,tAlt)
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                elif subelement.tag == 'keys':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing3k {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'key':
                            kType = kDraft = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereK8", attrib, value )
                                if attrib=='type': kType = value
                                elif attrib=='draft': kDraft = value; assert kDraft in DRAFT_VALUES
                                #elif attrib=='alt': alt = value
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            assert kType not in territories
                            territories[kType] = (kType,sub2element.text,kDraft)
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                elif subelement.tag == 'types':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing3t {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'type':
                            tKey = kType = kAlt = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereT8", attrib, value )
                                if attrib=='key': tKey = value # assert tKey in ('colNormalization','cf','numbers','d0','m0','collation','lw','calendar','kr','kv')
                                elif attrib=='type': kType = value
                                elif attrib=='alt': kAlt = value; assert kAlt in ('short',)#'variant','stand-alone')
                                elif attrib=='draft': kDraft = value; assert kDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #assert kType not in types # losing data here XXXXXXXXXXXXXXXXXXXXXXX
                            if kType in types: logging.critical( f"Losing data here for {kType!r} types field" )
                            types[kType] = {'type':kType,'key':tKey,'value':sub2element.text}
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                elif subelement.tag == 'scripts':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing3scr {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'script':
                            sType = sAlt = sDraft = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereS8", attrib, value )
                                if attrib=='type': sType = value
                                elif attrib=='alt': sAlt = value; assert sAlt in ('short','variant','stand-alone','secondary')
                                elif attrib=='draft': sDraft = value; assert sDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #assert sType not in scripts # XXXXXXXXXXXxx losing some info here
                            if sType in scripts: logging.critical( f"Losing data here for {sType!r} scripts field" )
                            scripts[sType] = {'type':sType,'value':sub2element.text}
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                elif subelement.tag == 'variants':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      ProcessingV3 {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'variant':
                            vType = vAlt = vDraft = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereV8", attrib, value )
                                if attrib=='type': vType = value
                                elif attrib=='alt': vAlt = value; assert vAlt in ('short','secondary')
                                elif attrib=='draft': vDraft = value; assert vDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #assert vType not in variants # XXXXXXXXXXXxx losing some info here
                            if vType in variants: logging.critical( f"Losing data here for {vType!r} variants field" )
                            variants[vType] = {'type':vType,'value':sub2element.text}
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                elif subelement.tag == 'codePatterns':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      ProcessingCP6 {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'codePattern':
                            cpType = cpDraft = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCP8", attrib, value )
                                if attrib=='type': cpType = value; assert cpType in ('language','script','territory')
                                elif attrib=='draft': cpDraft = value; assert cpDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            assert cpType not in codePatterns
                            codePatterns[cpType] = {'type':cpType,'value':sub2element.text}
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                elif subelement.tag == 'measurementSystemNames':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      ProcessingMSN6 {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'measurementSystemName':
                            msnType = msnDraft = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereMSN8", attrib, value )
                                if attrib=='type': msnType = value # assert msnType in ('UK','US','metric')
                                elif attrib=='draft': msnDraft = value; assert msnDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            assert msnType not in measurementSystems
                            measurementSystems[msnType] = {'type':msnType,'value':sub2element.text}
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                elif subelement.tag == 'localeDisplayPattern':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      ProcessingLDP6 {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag in ('localeSeparator','localeKeyTypePattern','localePattern'):
                            lDraft = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereL888", attrib, value )
                                if attrib=='draft': lDraft = value; assert lDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            pass # Not being saved yet XXXXXXXXXXXXXXXXXXX
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                elif subelement.tag == 'special':
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        if 1 or DEBUGGING_THIS_MODULE: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"      ProcessingLDP7 {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        continue
# TODO: Write this
                        if sub2element.tag in ('names',):
                            lDraft = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereL888", attrib, value )
                                if attrib=='draft': lDraft = value; assert lDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            pass # Not being saved yet XXXXXXXXXXXXXXXXXXX
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            if territories:
                assert 'territories' not in localeDisplayNames
                localeDisplayNames['territories'] = territories
            if keys:
                assert 'keys' not in localeDisplayNames
                localeDisplayNames['keys'] = keys
            if types:
                assert 'types' not in localeDisplayNames
                localeDisplayNames['types'] = types
            if scripts:
                assert 'scripts' not in localeDisplayNames
                localeDisplayNames['scripts'] = scripts
            if variants:
                assert 'variants' not in localeDisplayNames
                localeDisplayNames['variants'] = variants
            if codePatterns:
                assert 'codePatterns' not in localeDisplayNames
                localeDisplayNames['codePatterns'] = codePatterns
            return localeDisplayNames
        # end of loadLocateDisplayNames


        def loadDates( element, elementLocation, dates ):
            """
            Returns the updated dictionary.
            """
            dCalendars = {}
            fields = {}
            timeZoneNames = {}
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing2 {subelementLocation} ({subelement.text.strip()})…" )
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'calendars':
                    dCalendar = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing3a {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'calendar':
                            cType = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                if attrib=='type': cType = value
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            dateTimeFormats = {}
                            dayPeriods = {}
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        ProcessingD-C {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'dateTimeFormats':
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingDTF4 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'intervalFormats':
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4elementLocation )
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingD5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'intervalFormatFallback':
                                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub5element, sub5elementLocation )
                                                    draft = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                        if attrib=='draft': draft = value; assert draft in DRAFT_VALUES
                                                        #if attrib=='type': cType = value
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    pass # Save text XXXXXXXXXXXXXXX
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoAttributes( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoText( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        if 1: pass
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} sub6element in {sub6element.tag}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                elif sub5element.tag == 'intervalFormatItem':
                                                    BibleOrgSysGlobals.checkXMLNoText( sub5element, sub5elementLocation )
                                                    ifiID = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                        if attrib=='id': ifiID = value
                                                        #if attrib=='type': cType = value
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    pass # Save text XXXXXXXXXXXXXXX
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        if 1: pass
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} sub6element in {sub6element.tag}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} sub5element in {sub5element.tag}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                            dateTimeFormats[sub4element.tag] = sub4element.text
                                        elif sub4element.tag == 'availableFormats':
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4elementLocation )
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingAF5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'dateFormatItem':
                                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub5element, sub5elementLocation )
                                                    dfiID = dfiDraft = dfiCount = dfiAlt = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereDFI7", attrib, value )
                                                        if attrib=='id': dfiID = value # Things like MMMMd yyyyM
                                                        elif attrib=='draft': dfiDraft = value; assert dfiDraft in DRAFT_VALUES
                                                        elif attrib=='count': dfiCount = value # Things like one, other+
                                                        elif attrib=='alt': dfiAlt = value; assert dfiAlt in ('variant',)
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    pass # Save text XXXXXXXXXXXXXXX
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} sub5element in {sub5element.tag}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                        elif sub4element.tag == 'dateTimeFormatLength':
                                            dtflType = dtflDraft = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                if attrib=='type': dtflType = value
                                                elif attrib=='draft': dtflDraft = value; assert dtflDraft in DRAFT_VALUES
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        elif sub4element.tag == 'appendItems':
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4elementLocation )
                                            BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4elementLocation )
                                            BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingAF5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'appendItem':
                                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub5element, sub5elementLocation )
                                                    aiRequest = aiDraft = dfiCount = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereAI7", attrib, value )
                                                        if attrib=='request': aiRequest = value; assert aiRequest in ('Era','Year','Quarter','Month','Week','Timezone','Day-Of-Week','Day','Hour','Minute','Second')
                                                        elif attrib=='draft': aiDraft = value; assert aiDraft in DRAFT_VALUES
                                                        #elif attrib=='xcount': dfiCount = value # Things like one, other+
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    pass # Save text XXXXXXXXXXXXXXX
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} sub5element in {sub5element.tag}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                        elif sub4element.tag == 'alias':
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                            aSource = aPath = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA14", attrib, value )
                                                if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                elif attrib=='path': aPath = value # aPath is a relative path
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'dateFormats':
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingDF4 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'intervalFormats':
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingD5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'intervalFormatFallback':
                                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub5element, sub5elementLocation )
                                                    draft = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                        if attrib=='draft': draft = value; assert draft in DRAFT_VALUES
                                                        #if attrib=='type': cType = value
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    pass # Save text XXXXXXXXXXXXXXX
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoAttributes( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoText( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        if 1: pass
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} sub6element in {sub6element.tag}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                elif sub5element.tag == 'intervalFormatItem':
                                                    BibleOrgSysGlobals.checkXMLNoText( sub5element, sub5elementLocation )
                                                    ifiID = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                        if attrib=='id': ifiID = value
                                                        #if attrib=='type': cType = value
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    pass # Save text XXXXXXXXXXXXXXX
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        if 1: pass
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} sub6element in {sub6element.tag}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} sub5element in {sub5element.tag}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                            dateTimeFormats[sub4element.tag] = sub4element.text
                                        elif sub4element.tag == 'dateFormatLength':
                                            BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4elementLocation )
                                            BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                            dflType = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                #if attrib=='id': ifiID = value
                                                if attrib=='type': dflType = value
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingD5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoAttributes( sub5element, sub5elementLocation )
                                                BibleOrgSysGlobals.checkXMLNoText( sub5element, sub5elementLocation )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'dateFormat':
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        if sub6element.tag == 'pattern':
                                                            pDraft = pAlt = pNumbers = None
                                                            for attrib,value in sub6element.items():
                                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereP37", attrib, value )
                                                                if attrib=='draft': pDraft = value; assert pDraft in DRAFT_VALUES
                                                                elif attrib=='alt': pAlt = value; assert pAlt in ('variant',)
                                                                elif attrib=='numbers': pNumbers = value; assert pNumbers in ('M=romanlow','hebr','hanidec','d=hanidays','y=jpanyear')
                                                                else:
                                                                    logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                            pass # Save text xxxxxxxxxxxxxxx
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} sub6element in {sub6element.tag}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} sub5element in {sub5element.tag}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                        elif sub4element.tag == 'alias':
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                            aSource = aPath = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA12", attrib, value )
                                                if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                elif attrib=='path': aPath = value # aPath is a relative path
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} sub4element in {sub4element.tag}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'dayPeriods':
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingDP1 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'dayPeriodContext':
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingD5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'dayPeriodWidth':
                                                    dpwType = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                        if attrib=='type': dpwType = value
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    pass # Save text XXXXXXXXXXXXXXX
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        dpwType = dpwDraft = dpwAlt = dpwSource = dpwPath = None
                                                        for attrib,value in sub6element.items():
                                                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereDPW7", attrib, value )
                                                            if attrib=='type': dpwType = value; assert dpwType in ('am','pm','morning1','morning2','afternoon1','afternoon2','noon','evening1','evening2','night1','night2','midnight')
                                                            elif attrib=='alt': dpwAlt = value; assert dpwAlt in ('variant',)
                                                            elif attrib=='draft': dpwDraft = value; assert dpwDraft in DRAFT_VALUES
                                                            elif attrib=='source': dpwSource = value; assert dpwSource in ('locale',)
                                                            elif attrib=='path': dpwPath = value # This is a relative path
                                                            else:
                                                                logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                        pass # Save text field XXXXXXXXXXXXXX
                                                        if 1: pass
                                                        else:
                                                            logging.error( f"Unprocessed {sub6element.tag!r} sub6element ({sub6element.text.strip() if sub6element.text else sub6element.text}) in {sub5elementLocation}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                elif sub5element.tag == 'intervalFormatItem':
                                                    BibleOrgSysGlobals.checkXMLNoText( sub5element, sub5elementLocation )
                                                    ifiID = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                        if attrib=='id': ifiID = value
                                                        #if attrib=='type': cType = value
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    pass # Save text XXXXXXXXXXXXXXX
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        if 1: pass
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} sub6element in {sub6element.tag}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub5element.tag!r} sub5element ({sub5element.text.strip() if sub5element.text else sub5element.text}) in {sub4elementLocation}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                            dayPeriods[sub4element.tag] = sub4element.text
                                        elif sub4element.tag == 'alias':
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                            aSource = aPath = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA10", attrib, value )
                                                if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                elif attrib=='path': aPath = value # aPath is a relative path
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'months':
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingMn1 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'monthContext':
                                            mcType = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                if attrib=='type': mcType = value
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingD5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoText( sub5element, sub5elementLocation )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'monthWidth':
                                                    mwType = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                        if attrib=='type': mwType = value
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        if sub6element.tag == 'month':
                                                            mType = mDraft = mYearType = None
                                                            for attrib,value in sub6element.items():
                                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                                if attrib=='type': mType = value
                                                                elif attrib=='yeartype': mYearType = value; assert mYearType in ('leap',)
                                                                elif attrib=='draft': mDraft = value; assert mDraft in DRAFT_VALUES
                                                                else:
                                                                    logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                            pass # Save text field XXXXXXXXXXXXXX
                                                        elif sub6element.tag == 'alias':
                                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                            aSource = aPath = aType = None
                                                            for attrib,value in sub4element.items():
                                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA15", attrib, value )
                                                                if attrib=='xsource': aSource = value; assert aSource in ('locale',)
                                                                elif attrib=='xpath': aPath = value # aPath is a relative path
                                                                elif attrib=='type': aType = value; assert aType in ('format','stand-alone')
                                                                else:
                                                                    logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                        else:
                                                            logging.error( f"Unprocessed {sub6element.tag!r} sub6element ({sub6element.text.strip() if sub6element.text else sub6element.text}) in {sub5elementLocation}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub5element.tag!r} sub5element ({sub5element.text.strip() if sub5element.text else sub5element.text}) in {sub4elementLocation}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                        elif sub4element.tag == 'alias':
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                            aSource = aPath = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA7", attrib, value )
                                                if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                elif attrib=='path': aPath = value # aPath is a relative path
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'monthPatterns':
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingMP4 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'monthPatternContext':
                                            mpcType = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereMPC7", attrib, value )
                                                if attrib=='type': mpcType = value; assert mpcType in ('format','numeric','stand-alone')
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingD5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoText( sub5element, sub5elementLocation )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'monthPatternWidth':
                                                    mpwType = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereMPW7", attrib, value )
                                                        if attrib=='type': mpwType = value; assert mpwType in ('abbreviated','narrow','wide','all')
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    pass # Save text XXXXXXXXXXXXXXX
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingMPW6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        if sub6element.tag == 'monthPattern':
                                                            mpType = mpDraft = None
                                                            for attrib,value in sub6element.items():
                                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereMP7", attrib, value )
                                                                if attrib=='type': mpType = value; assert mpType in ('leap',)
                                                                elif attrib=='draft': mpDraft = value; assert mpDraft in DRAFT_VALUES
                                                                else:
                                                                    logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                            pass
                                                        elif sub6element.tag == 'alias':
                                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                            aSource = aPath = aType = None
                                                            for attrib,value in sub4element.items():
                                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA16", attrib, value )
                                                                if attrib=='xsource': aSource = value; assert aSource in ('locale',)
                                                                elif attrib=='xpath': aPath = value # aPath is a relative path
                                                                elif attrib=='type': aType = value; assert aType in ('format','stand-alone')
                                                                else:
                                                                    logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} sub6element in {sub6element.tag}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} sub5element in {sub5element.tag}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                            dateTimeFormats[sub4element.tag] = sub4element.text
                                        elif sub4element.tag == 'alias':
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                            aSource = aPath = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA19", attrib, value )
                                                if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                elif attrib=='path': aPath = value # aPath is a relative path
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} sub4element in {sub4element.tag}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'days':
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingDays1 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'dayContext':
                                            dcType = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                if attrib=='type': dcType = value
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingD5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoText( sub5element, sub5elementLocation )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'dayWidth':
                                                    dwType = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                        if attrib=='type': dwType = value
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        if sub6element.tag == 'day':
                                                            mType = mDraft = None
                                                            for attrib,value in sub6element.items():
                                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                                if attrib=='type': mType = value
                                                                elif attrib=='draft': mDraft = value; assert mDraft in DRAFT_VALUES
                                                                else:
                                                                    logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                            pass # Save text field XXXXXXXXXXXXXX
                                                        elif sub6element.tag == 'alias':
                                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                            aSource = aPath = aType = None
                                                            for attrib,value in sub4element.items():
                                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA21", attrib, value )
                                                                if attrib=='xsource': aSource = value; assert aSource in ('locale',)
                                                                elif attrib=='xpath': aPath = value # aPath is a relative path
                                                                elif attrib=='type': aType = value; assert aType in ('format','stand-alone')
                                                                else:
                                                                    logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                        else:
                                                            logging.error( f"Unprocessed {sub6element.tag!r} sub6element ({sub6element.text.strip() if sub6element.text else sub6element.text}) in {sub5elementLocation}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub5element.tag!r} sub5element ({sub5element.text.strip() if sub5element.text else sub5element.text}) in {sub4elementLocation}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                        elif sub4element.tag == 'alias':
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                            aSource = aPath = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA8", attrib, value )
                                                if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                elif attrib=='path': aPath = value # aPath is a relative path
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'timeFormats':
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingTF1 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'timeFormatLength':
                                            tflType = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                                if attrib=='type': tflType = value
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingD5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoAttributes( sub5element, sub5elementLocation )
                                                BibleOrgSysGlobals.checkXMLNoText( sub5element, sub5elementLocation )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'timeFormat':
                                                    #tfDraft = None
                                                    #for attrib,value in sub5element.items():
                                                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereTF7", attrib, value )
                                                        #if attrib=='xdraft': tfDraft = value; assert tfDraft in DRAFT_VALUES
                                                        #else:
                                                            #logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        if sub6element.tag == 'pattern':
                                                            pAlt = pDraft = None
                                                            for attrib,value in sub6element.items():
                                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereTFp7", attrib, value )
                                                                if attrib=='alt': pAlt = value; assert pAlt in ('variant',)
                                                                elif attrib=='draft': pDraft = value; assert pDraft in DRAFT_VALUES
                                                                else:
                                                                    logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                            pass # Save text field XXXXXXXXXXXXXX
                                                        else:
                                                            logging.error( f"Unprocessed {sub6element.tag!r} sub6element ({sub6element.text.strip() if sub6element.text else sub6element.text}) in {sub5elementLocation}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub5element.tag!r} sub5element ({sub5element.text.strip() if sub5element.text else sub5element.text}) in {sub4elementLocation}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                        elif sub4element.tag == 'alias':
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                            aSource = aPath = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA13", attrib, value )
                                                if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                elif attrib=='path': aPath = value # aPath is a relative path
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'cyclicNameSets':
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingCNS1 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'cyclicNameSet':
                                            cnsType = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "herecns7", attrib, value )
                                                if attrib=='type': cnsType = value; assert cnsType in ('zodiacs','dayParts','days','solarTerms','years','months')
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingD5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoText( sub5element, sub5elementLocation )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'cyclicNameContext':
                                                    cncType = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "herecnc7", attrib, value )
                                                        if attrib=='type': cncType = value; assert cncType in ('format',)
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoText( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        if sub6element.tag == 'cyclicNameWidth':
                                                            cnwType = None
                                                            for attrib,value in sub6element.items():
                                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "herecnw7", attrib, value )
                                                                if attrib=='type': cnwType = value; assert cnwType in ('abbreviated','narrow','wide')
                                                                else:
                                                                    logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                            for sub7element in sub6element:
                                                                sub7elementLocation = sub7element.tag + ' in ' + sub6elementLocation
                                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                                BibleOrgSysGlobals.checkXMLNoSubelements( sub7element, sub7elementLocation )
                                                                BibleOrgSysGlobals.checkXMLNoTail( sub7element, sub7elementLocation )
                                                                if sub7element.tag == 'cyclicName':
                                                                    cnType = None
                                                                    for attrib,value in sub6element.items():
                                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCN7", attrib, value )
                                                                        if attrib=='type': cnType = value; assert cnType in ('1','abbreviated','narrow','wide')
                                                                        else:
                                                                            logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                                    pass # Save text field XXXXXXXXXXXXXX
                                                                elif sub7element.tag == 'alias':
                                                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub7element, sub7elementLocation )
                                                                    aSource = aPath = aType = None
                                                                    for attrib,value in sub4element.items():
                                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA17", attrib, value )
                                                                        if attrib=='xsource': aSource = value; assert aSource in ('locale',)
                                                                        elif attrib=='xpath': aPath = value # aPath is a relative path
                                                                        elif attrib=='type': aType = value; assert aType in ('dayParts','solarTerms','years','zodiacs')
                                                                        else:
                                                                            logging.error( f"Unprocessed {sub7elementLocation!r} attribute ({attrib}) in {value}" )
                                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                                else:
                                                                    logging.error( f"Unprocessed {sub7element.tag!r} sub7element ({sub7element.text.strip() if sub7element.text else sub7element.text}) in {sub6elementLocation}" )
                                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                        else:
                                                            logging.error( f"Unprocessed {sub6element.tag!r} sub6element ({sub6element.text.strip() if sub6element.text else sub6element.text}) in {sub5elementLocation}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                elif sub5element.tag == 'alias':
                                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub5element, sub5elementLocation )
                                                    aSource = aPath = aType = None
                                                    for attrib,value in sub4element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA18", attrib, value )
                                                        if attrib=='xsource': aSource = value; assert aSource in ('locale',)
                                                        elif attrib=='xpath': aPath = value # aPath is a relative path
                                                        elif attrib=='type': aType = value; assert aType in ('days','months')
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub5element.tag!r} sub5element ({sub5element.text.strip() if sub5element.text else sub5element.text}) in {sub4elementLocation}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                        elif sub4element.tag == 'alias':
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                            aSource = aPath = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA20", attrib, value )
                                                if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                elif attrib=='path': aPath = value # aPath is a relative path
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'eras':
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingE1 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'eraAbbr':
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4elementLocation )
                                            #cnsType = None
                                            #for attrib,value in sub4element.items():
                                                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereEA7", attrib, value )
                                                #if attrib=='xtype': cnsType = value; assert cnsType in ('zodiacs',)
                                                #else:
                                                    #logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingEA5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoSubelements( sub5element, sub5elementLocation )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'era':
                                                    eDraft = eType = eAlt = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereE7", attrib, value )
                                                        if attrib=='type': eType = value # assert eType in ('0','1','10','100','101')
                                                        elif attrib=='draft': eDraft = value; assert eDraft in DRAFT_VALUES
                                                        elif attrib=='alt': eAlt = value; assert eAlt in ('variant',)
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    pass # save Text XXXXXXXXXXXXXXXXXXXXXXXXXXX
                                                else:
                                                    logging.error( f"Unprocessed {sub5element.tag!r} sub5element ({sub5element.text.strip() if sub5element.text else sub5element.text}) in {sub4elementLocation}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                        elif sub4element.tag == 'eraNames':
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4elementLocation )
                                            #cnsType = None
                                            #for attrib,value in sub4element.items():
                                                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereEA7", attrib, value )
                                                #if attrib=='xtype': cnsType = value; assert cnsType in ('zodiacs',)
                                                #else:
                                                    #logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingEN5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoSubelements( sub5element, sub5elementLocation )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'era':
                                                    eDraft = eType = eAlt = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereE8", attrib, value )
                                                        if attrib=='type': eType = value # assert eType in ('0','1','10','100','101')
                                                        elif attrib=='alt': eAlt = value; assert eAlt in ('variant',)
                                                        elif attrib=='draft': eDraft = value; assert eDraft in DRAFT_VALUES
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    pass # save Text XXXXXXXXXXXXXXXXXXXXXXXXXXX
                                                elif sub5element.tag == 'alias':
                                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub5element, sub5elementLocation )
                                                    aSource = aPath = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA11", attrib, value )
                                                        if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                        elif attrib=='path': aPath = value # aPath is a relative path
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub5element.tag!r} sub5element ({sub5element.text.strip() if sub5element.text else sub5element.text}) in {sub4elementLocation}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                        elif sub4element.tag == 'eraNarrow':
                                            BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4elementLocation )
                                            #cnsType = None
                                            #for attrib,value in sub4element.items():
                                                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereEA7", attrib, value )
                                                #if attrib=='xtype': cnsType = value; assert cnsType in ('zodiacs',)
                                                #else:
                                                    #logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingEN6 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoSubelements( sub5element, sub5elementLocation )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'era':
                                                    eDraft = eType = eAlt = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereE8", attrib, value )
                                                        if attrib=='type': eType = value # assert eType in ('0','1','10','100','101')
                                                        elif attrib=='draft': eDraft = value; assert eDraft in DRAFT_VALUES
                                                        elif attrib=='alt': eAlt = value; assert eAlt in ('variant',)
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    pass # save Text XXXXXXXXXXXXXXXXXXXXXXXXXXX
                                                elif sub5element.tag == 'alias':
                                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub5element, sub5elementLocation )
                                                    aSource = aPath = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA12", attrib, value )
                                                        if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                        elif attrib=='path': aPath = value # aPath is a relative path
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub5element.tag!r} sub5element ({sub5element.text.strip() if sub5element.text else sub5element.text}) in {sub4elementLocation}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                        elif sub4element.tag == 'alias':
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                            aSource = aPath = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA23", attrib, value )
                                                if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                elif attrib=='path': aPath = value # aPath is a relative path
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'quarters':
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingE1 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoText( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'quarterContext':
                                            qcType = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereQC7", attrib, value )
                                                if attrib=='type': qcType = value; assert qcType in ('format','stand-alone')
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            for sub5element in sub4element:
                                                sub5elementLocation = sub5element.tag + ' in ' + sub4elementLocation
                                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"            ProcessingEA5 {sub5elementLocation} ({sub5element.text.strip()})…" )
                                                BibleOrgSysGlobals.checkXMLNoTail( sub5element, sub5elementLocation )
                                                if sub5element.tag == 'quarterWidth':
                                                    eDraft = qwType = None
                                                    for attrib,value in sub5element.items():
                                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereQW7", attrib, value )
                                                        if attrib=='type': qwType = value; assert qwType in ('abbreviated','narrow','wide')
                                                        #elif attrib=='xdraft': eDraft = value; assert eDraft in DRAFT_VALUES
                                                        else:
                                                            logging.error( f"Unprocessed {sub5elementLocation!r} attribute ({attrib}) in {value}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                    for sub6element in sub5element:
                                                        sub6elementLocation = sub6element.tag + ' in ' + sub5elementLocation
                                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"              ProcessingD6 {sub6elementLocation} ({sub6element.text.strip()})…" )
                                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                        BibleOrgSysGlobals.checkXMLNoTail( sub6element, sub6elementLocation )
                                                        if sub6element.tag == 'quarter':
                                                            qType = qDraft = None
                                                            for attrib,value in sub6element.items():
                                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereQ7", attrib, value )
                                                                if attrib=='type': qType = value; assert qType in ('1','2','3','4')
                                                                elif attrib=='draft': qDraft = value; assert qDraft in DRAFT_VALUES
                                                                else:
                                                                    logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                            pass # Save text field XXXXXXXXXXXXXX
                                                        elif sub6element.tag == 'alias':
                                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub6element, sub6elementLocation )
                                                            aSource = aPath = aType = None
                                                            for attrib,value in sub4element.items():
                                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA22", attrib, value )
                                                                if attrib=='xsource': aSource = value; assert aSource in ('locale',)
                                                                elif attrib=='xpath': aPath = value # aPath is a relative path
                                                                elif attrib=='type': aType = value; assert aType in ('format','stand-alone')
                                                                else:
                                                                    logging.error( f"Unprocessed {sub6elementLocation!r} attribute ({attrib}) in {value}" )
                                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                                        else:
                                                            logging.error( f"Unprocessed {sub6element.tag!r} sub6element ({sub6element.text.strip() if sub6element.text else sub6element.text}) in {sub5elementLocation}" )
                                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                                else:
                                                    logging.error( f"Unprocessed {sub5element.tag!r} sub5element ({sub5element.text.strip() if sub5element.text else sub5element.text}) in {sub4elementLocation}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                        elif sub4element.tag == 'alias':
                                            BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                            aSource = aPath = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereA9", attrib, value )
                                                if attrib=='source': aSource = value; assert aSource in ('locale',)
                                                elif attrib=='path': aPath = value # aPath is a relative path
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        else:
                                            logging.error( f"Unprocessed {sub4element.tag!r} sub4element ({sub4element.text.strip() if sub4element.text else sub4element.text}) in {sub3elementLocation}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    if dateTimeFormats:
                        assert 'dateTimeFormats' not in dCalendar
                        dCalendar['dateTimeFormats'] = dateTimeFormats
                    if dayPeriods:
                        assert 'dayPeriods' not in dCalendar
                        dCalendar['dayPeriods'] = dayPeriods
                    assert cType not in dCalendars
                    dCalendars[cType] = dCalendar
                    if dCalendars:
                        assert subelement.tag not in dates
                        dates[subelement.tag] = dCalendars
                elif subelement.tag == 'fields':
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing3b {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'field':
                            draft = fType = alt = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereF8", attrib, value )
                                if attrib=='type': fType = value # assert fType in ('day','day-narrow','day-short','dayperiod','era','fri','fri-narrow','fri-short','hour',…)
                                #elif attrib=='alt': alt = value
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation}…" )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'displayName':
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                    draft = dnType = dnAlt = None
                                    for attrib,value in sub3element.items():
                                        if attrib=='draft': draft = value; assert draft in DRAFT_VALUES
                                        elif attrib=='alt': dnAlt = value; assert dnAlt in ('variant',)
                                        #elif attrib=='type': dnType = value
                                        #elif attrib=='alt': alt = value
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                elif sub3element.tag == 'relativeTime':
                                    BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                    rtType = alt = None
                                    for attrib,value in sub3element.items():
                                        if attrib=='type': rtType = value
                                        #elif attrib=='alt': alt = value
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          ProcessingRT4 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag == 'relativeTimePattern':
                                            rtpCount = rtpDraft = None
                                            for attrib,value in sub4element.items():
                                                if attrib=='count': rtpCount = value
                                                elif attrib=='draft': rtpDraft = value; assert rtpDraft in DRAFT_VALUES
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            pass # save Text XXXXXXXXXXXXXXXXXXX
                                elif sub3element.tag == 'alias':
                                    BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                    aPath = aSource = None
                                    for attrib,value in sub3element.items():
                                        if attrib=='path': aPath = value
                                        elif attrib=='source': aSource = value; assert aSource in ('locale',)
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                elif sub3element.tag == 'relative':
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                    rType = rDraft = None
                                    for attrib,value in sub3element.items():
                                        if attrib=='type': rType = value
                                        elif attrib=='draft': rDraft = value; assert rDraft in DRAFT_VALUES
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    pass # save Text XXXXXXXXXXXXXXXXXXX
                                elif sub3element.tag == 'relativePeriod':
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                    rpDraft = None
                                    for attrib,value in sub3element.items():
                                        if attrib=='draft': rpDraft = value
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    pass # save Text XXXXXXXXXXXXXXXXXXX
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                            #assert fType not in fields # losing data here XXXXXXXXXXXXXXXXXXXXXXX
                            if fType in fields: logging.critical( f"Losing data here for {fType!r} fields field" )
                            fields[fType] = (fType,sub2element.text,draft,alt)
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    if fields:
                        assert subelement.tag not in dates
                        dates[subelement.tag] = fields
                elif subelement.tag == 'timeZoneNames':
                    metazones = {}
                    regionFormats = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing3g {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        metazones = {}
                        if sub2element.tag == 'metazone':
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                            mzType = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here58", attrib, value )
                                if attrib=='type': mzType = value
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            metazone = {}
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing8 {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'short':
                                    #draft = None
                                    #for attrib,value in sub3element.items():
                                        #if attrib=='xdraft': draft = value; assert draft in DRAFT_VALUES
                                        #else:
                                            #logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    if sub3element.tag not in metazone:
                                        metazone[sub3element.tag] = {}
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          Processing9 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        draft = None
                                        for attrib,value in sub4element.items():
                                            if attrib=='draft': draft = value; assert draft in DRAFT_VALUES
                                            else:
                                                logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        if sub4element.tag in ('generic','standard','daylight'):
                                            metazone[sub3element.tag][sub4element.tag] = sub4element.text
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} sub4element in {sub4element.tag}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'long':
                                    #draft = None
                                    #for attrib,value in sub3element.items():
                                        #if attrib=='xdraft': draft = value; assert draft in DRAFT_VALUES
                                        #else:
                                            #logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    if sub3element.tag not in metazone:
                                        metazone[sub3element.tag] = {}
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          Processing9 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        draft = None
                                        for attrib,value in sub4element.items():
                                            if attrib=='draft': draft = value; assert draft in DRAFT_VALUES
                                            else:
                                                logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                        if sub4element.tag in ('generic','standard','daylight'):
                                            metazone[sub3element.tag][sub4element.tag] = sub4element.text
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} sub4element in {sub4element.tag}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                            if metazone:
                                assert mzType not in metazones
                                metazones[mzType] = metazone
                        elif sub2element.tag == 'zone':
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                            zType = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here58", attrib, value )
                                if attrib=='type': zType = value
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            zone = {}
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing8 {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'short':
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                    if sub3element.tag not in zone:
                                        zone[sub3element.tag] = {}
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          Processing9 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag in ('generic','standard','daylight'):
                                            sDraft = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereEC58", attrib, value )
                                                if attrib=='draft': sDraft = value; assert sDraft in DRAFT_VALUES
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            zone[sub3element.tag][sub4element.tag] = sub4element.text
                                        #elif sub4element.tag == 'standard':
                                            #zone[sub3element.tag][sub4element.tag] = sub4element.text
                                        #elif sub4element.tag == 'daylight':
                                            #zone[sub3element.tag][sub4element.tag] = sub4element.text
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} sub4element in {sub4element.tag}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'long':
                                    BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                    if sub3element.tag not in zone:
                                        zone[sub3element.tag] = {}
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          Processing9 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag in ('generic','standard','daylight'):
                                            lDraft = None
                                            for attrib,value in sub4element.items():
                                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereEC58", attrib, value )
                                                if attrib=='draft': lDraft = value; assert lDraft in DRAFT_VALUES
                                                else:
                                                    logging.error( f"Unprocessed {sub4elementLocation!r} attribute ({attrib}) in {value}" )
                                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            zone[sub3element.tag][sub4element.tag] = sub4element.text
                                        #elif sub4element.tag == 'standard':
                                            #zone[sub3element.tag][sub4element.tag] = sub4element.text
                                        #elif sub4element.tag == 'daylight':
                                            #zone[sub3element.tag][sub4element.tag] = sub4element.text
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} sub4element in {sub4element.tag}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                elif sub3element.tag == 'exemplarCity':
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                    ecAlt = eCDraft = None
                                    for attrib,value in sub3element.items():
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereEC58", attrib, value )
                                        if attrib=='alt': ecAlt = value; assert ecAlt in ('secondary','formal')
                                        elif attrib=='draft': eCDraft = value; assert eCDraft in DRAFT_VALUES
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    #assert sub3element.tag not in zone # losing data here XXXXXXXXXXXXXXXXXXXXXXX
                                    if sub3element.tag in zone: logging.critical( f"Losing data here for {sub3element.tag!r} zone field" )
                                    zone[sub3element.tag] = sub3element.text
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        elif sub2element.tag == 'regionFormat':
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            rfType = rfDraft = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereRF58", attrib, value )
                                if attrib=='type': rfType = value; assert rfType in ('daylight','standard')
                                elif attrib=='draft': rfDraft = value; assert rfDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            regionFormats[rfType] = sub2element.text
                        elif sub2element.tag in ('hourFormat','gmtFormat','gmtZeroFormat','fallbackFormat'):
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            fDraft = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here7", attrib, value )
                                if attrib=='draft': fDraft = value; assert fDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            pass # XXXXXXXXXXX not being saved
                        #elif sub2element.tag == 'gmtFormat':
                            #BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2elementLocation )
                            #BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                            #BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            #pass # XXXXXXXXXXX not being saved
                        #elif sub2element.tag == 'gmtZeroFormat':
                            #BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2elementLocation )
                            #BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                            #BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            #pass # XXXXXXXXXXX not being saved
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    if timeZoneNames:
                        assert subelement.tag not in dates
                        dates[subelement.tag] = timeZoneNames
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return dates
        # end of loadDates


        def loadUnits( element, elementLocation, units ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'unitLength':
                    ulLong = ulType = None
                    for attrib,value in subelement.items():
                        if attrib=='long': ulLong = value
                        #elif attrib=='digits': digits = value
                        elif attrib=='type': ulType = value
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'unit':
                            uType = None
                            for attrib,value in subelement.items():
                                #if attrib=='long': ulLong = value
                                #elif attrib=='digits': digits = value
                                if attrib=='type': uType = value
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'displayName':
                                    dnDraft = None
                                    for attrib,value in sub3element.items():
                                        if attrib=='draft': dnDraft = value; assert dnDraft in DRAFT_VALUES
                                        #elif attrib=='alt': alt = value
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    pass # Save text XXXXXXXXXXXXX
                                elif sub3element.tag == 'unitPattern':
                                    upCount = upDraft = None
                                    for attrib,value in sub3element.items():
                                        if attrib=='count': upCount = value
                                        elif attrib=='draft': upDraft = value; assert upDraft in DRAFT_VALUES
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    pass # Save text XXXXXXXXXXXXX
                                elif sub3element.tag == 'perUnitPattern':
                                    pupDraft = None
                                    for attrib,value in sub3element.items():
                                        if attrib=='draft': pupDraft = value; assert pupDraft in DRAFT_VALUES
                                        #elif attrib=='alt': alt = value
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    pass # Save text XXXXXXXXXXXXX
                                elif sub3element.tag == 'alias':
                                    BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                    BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                    aPath = aSource = None
                                    for attrib,value in sub3element.items():
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here A43", attrib, value )
                                        if attrib=='path': aPath = value # This is a relative path
                                        elif attrib=='source': aSource = value; assert aSource in ('locale',)
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        elif sub2element.tag == 'compoundUnit':
                            cuType = None
                            for attrib,value in subelement.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCU6", attrib, value )
                                if attrib=='type': cuType = value; assert cuType in ('long','short','narrow')
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'compoundUnitPattern':
                                    cupCount = cupDraft = None
                                    for attrib,value in sub3element.items():
                                        #if attrib=='xcount': cupCount = value
                                        if attrib=='draft': cupDraft = value; assert cupDraft in DRAFT_VALUES
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    pass # Save text XXXXXXXXXXXXX
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        elif sub2element.tag == 'coordinateUnit':
                            cuType = None
                            for attrib,value in subelement.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCooU6", attrib, value )
                                #if attrib=='long': ulLong = value
                                #elif attrib=='digits': digits = value
                                if attrib=='type': cuType = value; assert cuType in ('long','short','narrow')
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'coordinateUnitPattern':
                                    cupType = cupDraft = None
                                    for attrib,value in sub3element.items():
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCUP7", attrib, value )
                                        if attrib=='type': cupType = value; assert cupType in ('east','north','west','south')
                                        elif attrib=='draft': cupDraft = value; assert cupDraft in DRAFT_VALUES
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    pass # Save text XXXXXXXXXXXXX
                                elif sub3element.tag == 'displayName':
                                    # TODO: Write this
                                    pass
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        elif sub2element.tag == 'alias':
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            aPath = aSource = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here A42", attrib, value )
                                if attrib=='path': aPath = value # This is a relative path
                                elif attrib=='source': aSource = value; assert aSource in ('locale',)
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    #assert subelement.tag not in units
                    #units[subelement.tag] = (nID,digits,nType)
                elif subelement.tag == 'durationUnit':
                    duType = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereDU7", attrib, value )
                        if attrib=='type': duType = value; assert duType in ('hm','hms','ms')
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'durationUnitPattern':
                            dupType = None
                            for attrib,value in subelement.items():
                                #if attrib=='long': ulLong = value
                                #elif attrib=='digits': digits = value
                                if attrib=='type': dupType = value
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            pass # save TEXT xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    #assert subelement.tag not in units
                    #units[subelement.tag] = (nID,digits,nType)
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return units
        # end of loadUnits


        def loadCharacterLabels( element, elementLocation, characterLabels ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'characterLabel':
                    clType = clDraft = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCI7", attrib, value )
                        if attrib=='type': clType = value # assert clType in ('animal','arrows','body','flag') …
                        elif attrib=='draft': clDraft = value; assert clDraft in DRAFT_VALUES
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "clType", clType )
                    assert clType not in characterLabels
                    characterLabels[clType] = subelement.text
                elif subelement.tag == 'characterLabelPattern':
                    clpType = clpCount = clpDraft = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCLP7", attrib, value )
                        if attrib=='type': clpType = value # assert clpType in ('all','compatibility','enclosed','extended') …
                        elif attrib=='count': clpCount = value; assert clpCount in ('zero','one','two','other','few','many')
                        elif attrib=='draft': clpDraft = value; assert clpDraft in DRAFT_VALUES
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "clpType", clpType )
                    if 'characterLabelPatterns' not in characterLabels: characterLabels['characterLabelPatterns'] = {}
                    if clpType in characterLabels['characterLabelPatterns']:
                        logging.critical( "Losing clpCount data here" )
                    characterLabels['characterLabelPatterns'][clpType] = subelement.text
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return characterLabels
        # end of loadCharacterLabels


        def loadListPatterns( element, elementLocation, listPatterns ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'listPattern':
                    lpType = None
                    for attrib,value in subelement.items():
                        #if attrib=='long': ulLong = value
                        #elif attrib=='digits': digits = value
                        if attrib=='type': lpType = value
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'listPatternPart':
                            lppDraft = lppType = None
                            for attrib,value in sub2element.items():
                                if attrib=='type': lppType = value
                                elif attrib=='draft': lppDraft = value; assert lppDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            pass # Save Text XXXXX
                            #for sub3element in sub2element:
                                #sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                ##dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                #BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                #BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                #BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                #BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                        elif sub2element.tag == 'alias':
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            aPath = aSource = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "here A44", attrib, value )
                                if attrib=='path': aPath = value # This is a relative path
                                elif attrib=='source': aSource = value; assert aSource in ('locale',)
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    assert lpType not in listPatterns
                    listPatterns[lpType] = subelement.text
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return listPatterns
        # end of loadListPatterns


        def loadContextTransforms( element, elementLocation, contextTransforms ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'contextTransformUsage':
                    ctuType = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCI7", attrib, value )
                        #if attrib=='long': ulLong = value
                        #elif attrib=='digits': digits = value
                        if attrib=='type': ctuType = value
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation} ({sub2element.text.strip()})…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'contextTransform':
                            ctType = ctDraft = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCT8", attrib, value )
                                if attrib=='type': ctType = value
                                elif attrib=='draft': ctDraft = value; assert ctDraft in DRAFT_VALUES
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            pass # Save Text XXXXX
                            #for sub3element in sub2element:
                                #sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                ##dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                #BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                #BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                #BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                #BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                    assert ctuType not in contextTransforms
                    contextTransforms[ctuType] = subelement.text
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return contextTransforms
        # end of loadContextTransforms


        def loadPlurals( element, elementLocation, plurals ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    ProcessingPlurals {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'pluralRule':
                    prCount = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "herePR7", attrib, value )
                        if attrib=='count': prCount = value; assert prCount in ('one',)
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert prCount not in plurals
                    plurals[prCount] = subelement.text
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return plurals
        # end of loadPlurals


        def loadSegmentations( element, elementLocation, segmentations ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    ProcessingSegmentations {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                if subelement.tag == 'segmentation':
                    segType = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereS1", attrib, value )
                        if attrib=='type':
                            segType = value
                            if BibleOrgSysGlobals.strictCheckingFlag:
                                assert segType in ('SentenceBreak','WordBreak','LineBreak','GraphemeClusterBreak')
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                    assert segType not in segmentations
                    segmentations[segType] = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation}…" )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'suppressions':
                            supType = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCI7", attrib, value )
                                if attrib=='type': supType = value; assert supType in ('standard',)
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            assert supType
                            if sub2element.tag not in segmentations[segType]:
                                segmentations[segType][sub2element.tag] = []
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'suppression':
                                    segmentations[segType][sub2element.tag].append( sub3element.text )
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                            #metadata[adjustedTag][sub2element.tag].append( (ciType,ciOverride) )
                        elif sub2element.tag == 'variables':
                            BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2elementLocation )
                            #supType = None
                            #for attrib,value in sub2element.items():
                                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCI7", attrib, value )
                                #if attrib=='type': supType = value; assert supType in ('standard',)
                                #else:
                                    #logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #assert supType
                            if sub2element.tag not in segmentations:
                                segmentations[sub2element.tag] = []
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'variable':
                                    vID = None
                                    for attrib,value in sub3element.items():
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereVv9", attrib, value )
                                        if attrib=='id':
                                            vID = value
                                            if BibleOrgSysGlobals.strictCheckingFlag:
                                                assert vID[0] == '$'
                                                #assert vID in ('$STerm','$MidLetter','$MidNum','$MidNumLet','$BA','$CR','$HH','$ID','$Hiragana','$Ideographic','$Control','$E_Base','$E_Base_GAZ','$E_Modifier')
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    segmentations[sub2element.tag].append( sub3element.text )
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        elif sub2element.tag == 'segmentRules':
                            BibleOrgSysGlobals.checkXMLNoAttributes( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                            BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                            #supType = None
                            #for attrib,value in sub2element.items():
                                ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCI7", attrib, value )
                                #if attrib=='type': supType = value; assert supType in ('standard',)
                                #else:
                                    #logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #assert supType
                            if sub2element.tag not in segmentations:
                                segmentations[sub2element.tag] = []
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag == 'rule':
                                    rID = None
                                    for attrib,value in sub3element.items():
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereSRr9", attrib, value )
                                        if attrib=='id':
                                            rID = value
                                            #if BibleOrgSysGlobals.strictCheckingFlag:
                                                #assert rID in ('10','13.3','13.4','20.09','21.01')
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    segmentations[sub2element.tag].append( sub3element.text )
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return segmentations
        # end of loadSegmentations


        def loadMetadata( element, elementLocation, metadata ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                assert subelement.tag not in metadata
                if subelement.tag == 'casingData':
                    adjustedTag = removeSILPrefix( subelement.tag )
                    metadata[adjustedTag] = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation}…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag == 'casingItem':
                            ciType = ciOverride = ciForceError = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCI7", attrib, value )
                                #if attrib=='name': erName = value
                                #elif attrib=='size': erSize = value
                                if attrib=='type': ciType = value # assert ciType in ('language','month_narrow','calendar_field','currencyName_count','era_abbr','era_name','era_narrow','key','keyValue')
                                elif attrib=='override': ciOverride = value; assert ciOverride in ('true',)
                                elif attrib=='forceError': ciForceError = value; assert ciForceError in ('true',)
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            assert ciType
                            if sub2element.tag not in metadata[adjustedTag]:
                                metadata[adjustedTag][sub2element.tag] = []
                            metadata[adjustedTag][sub2element.tag].append( (ciType,ciOverride) )
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return metadata
        # end of loadMetadata


        def loadPosix( element, elementLocation, posix ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    Processing {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                assert subelement.tag not in posix
                if subelement.tag == 'messages':
                    assert subelement.tag not in posix
                    posix[subelement.tag] = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      Processing {sub2elementLocation}…" )
                        BibleOrgSysGlobals.checkXMLNoSubelements( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        mDraft = None
                        for attrib,value in sub2element.items():
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "hereCT8", attrib, value )
                            if attrib=='draft': mDraft = value; assert mDraft in DRAFT_VALUES
                            else:
                                logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                        if sub2element.tag in ('yesstr','nostr'):
                            assert sub2element.tag not in posix[subelement.tag]
                            posix[subelement.tag][sub2element.tag] = sub2element.text
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return posix
        # end of loadPosix


        def loadSpecial( element, elementLocation, special ):
            """
            Returns the updated dictionary.
            """
            for subelement in element:
                subelementLocation = subelement.tag + ' in ' + elementLocation
                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"    ProcessingSpecial {subelementLocation}…" )
                BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                assert subelement.tag not in special
                if subelement.tag.endswith( 'external-resources' ):
                    BibleOrgSysGlobals.checkXMLNoAttributes( subelement, subelementLocation )
                    adjustedTag = removeSILPrefix( subelement.tag )
                    special[adjustedTag] = {}
                    fonts = {}
                    for sub2element in subelement:
                        sub2elementLocation = sub2element.tag + ' in ' + subelementLocation
                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"      ProcessingER1 {sub2elementLocation}…" )
                        BibleOrgSysGlobals.checkXMLNoText( sub2element, sub2elementLocation )
                        BibleOrgSysGlobals.checkXMLNoTail( sub2element, sub2elementLocation )
                        if sub2element.tag.endswith( 'font' ):
                            fName = fSize = fIsGraphite = fTypes = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "        hereF1", attrib, repr(value) )
                                if attrib=='name': fName = value # assert fName in ('Times New Roman','Cambria')
                                elif attrib=='size': fSize = value # assert fSize in ('1.4',)
                                elif attrib=='isGraphite': fIsGraphite = value; assert fIsGraphite in ('true',)
                                elif attrib=='types': fTypes = value; assert fTypes in ('default',)
                                elif attrib=='alt': fAlt = value; assert fAlt in ('proposed-dbl',)
                                elif attrib=='draft': fDraft = value; assert fDraft in DRAFT_VALUES
                                elif attrib=='engines': fEngines = value; assert fEngines in ('ot gr','gr ot')
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            assert fName
                            assert fName not in fonts
                            fonts[fName] = sub2element.text
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag.endswith( 'url' ):
                                    #fName = isGraphite = None
                                    #for attrib,value in sub3element.items():
                                        ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "        hereF5", attrib, value )
                                        #if attrib=='name': fName = value
                                        #elif attrib=='isGraphite': isGraphite = value
                                        #else:
                                            #logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            #if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                            fonts[fName+'_url'] = sub3element.text
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        elif sub2element.tag.endswith( 'fontrole' ):
                            frName = frSize = frType = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "        hereLS5", attrib, value )
                                if attrib=='name': frName = value
                                elif attrib=='size': frSize = value
                                elif attrib=='type': frType = value; assert frType in ('default','hunspell')
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #assert erName
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoText( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag.endswith( 'font' ):
                                    fName = isGraphite = None
                                    for attrib,value in sub3element.items():
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "        hereF5", attrib, value )
                                        if attrib=='name': fName = value
                                        elif attrib=='isGraphite': isGraphite = value
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} attribute ({attrib}) in {value}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                                    assert fName
                                    assert fName not in fonts
                                    fonts[fName] = {}
                                    for sub4element in sub3element:
                                        sub4elementLocation = sub4element.tag + ' in ' + sub3elementLocation
                                        #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"          Processing9 {sub4elementLocation} ({sub4element.text.strip() if sub4element.text else sub4element.text})…" )
                                        BibleOrgSysGlobals.checkXMLNoAttributes( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoSubelements( sub4element, sub4elementLocation )
                                        BibleOrgSysGlobals.checkXMLNoTail( sub4element, sub4elementLocation )
                                        if sub4element.tag.endswith( 'url' ):
                                            fonts[fName][sub4element.tag] = sub4element.text
                                        else:
                                            logging.error( f"Unprocessed {sub3elementLocation!r} sub4element in {sub4element.tag}" )
                                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        elif sub2element.tag.endswith( 'kbd' ):
                            keyboard = {}
                            kbdName = kbdSize = kbdType = kbdID = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "        hereKBD7", attrib, value )
                                if attrib=='name': kbdName = value
                                elif attrib=='size': kbdSize = value
                                elif attrib=='type': kbdType = value; assert kbdType in ('kmp','hunspell','kmn')
                                elif attrib=='id': kbdID = value # assert kbdID in ('mywine',)
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #assert erName
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag.endswith( 'url' ):
                                    keyboard['url'] = sub3element.text
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        elif sub2element.tag.endswith( 'spell-checking' ):
                            spellChecker = {}
                            scName = scSize = scType = scID = None
                            for attrib,value in sub2element.items():
                                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "        hereSC8", attrib, value )
                                if attrib=='xname': scName = value
                                elif attrib=='xsize': scSize = value
                                elif attrib=='type': scType = value; assert scType in ('xkmp','hunspell')
                                elif attrib=='xid': scID = value
                                else:
                                    logging.error( f"Unprocessed {sub2elementLocation!r} attribute ({attrib}) in {value}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                            #assert erName
                            for sub3element in sub2element:
                                sub3elementLocation = sub3element.tag + ' in ' + sub2elementLocation
                                #dPrint( 'Never', DEBUGGING_THIS_MODULE, f"        Processing {sub3elementLocation} ({sub3element.text.strip()})…" )
                                BibleOrgSysGlobals.checkXMLNoAttributes( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoSubelements( sub3element, sub3elementLocation )
                                BibleOrgSysGlobals.checkXMLNoTail( sub3element, sub3elementLocation )
                                if sub3element.tag.endswith( 'url' ):
                                    spellChecker['url'] = sub3element.text
                                else:
                                    logging.error( f"Unprocessed {sub3element.tag!r} sub3element ({sub3element.text.strip() if sub3element.text else sub3element.text}) in {sub2elementLocation}" )
                                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        else:
                            logging.error( f"Unprocessed {sub2element.tag!r} sub2element ({sub2element.text.strip() if sub2element.text else sub2element.text}) in {subelementLocation}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
                        # Save our data
                        pass # It's being lost!
                        #if sub2element.tag not in special[adjustedTag]:
                            #special[adjustedTag][sub2element.tag] = []
                        #special[adjustedTag][sub2element.tag].append( (erType,erName,erSize) )
                elif subelement.tag.endswith( 'identity' ):
                    BibleOrgSysGlobals.checkXMLNoText( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoSubelements( subelement, subelementLocation )
                    BibleOrgSysGlobals.checkXMLNoTail( subelement, subelementLocation )
                    adjustedTag = removeSILPrefix( subelement.tag )
                    special[adjustedTag] = {}
                    iDefaultRegion = None
                    for attrib,value in subelement.items():
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "        hereF1", attrib, value )
                        if attrib=='defaultRegion': iDefaultRegion = value; assert iDefaultRegion in ('ET',)
                        #elif attrib=='size': fSize = value # assert fSize in ('1.4',)
                        #elif attrib=='type': erType = value; assert erType in ('default','hunspell')
                        else:
                            logging.error( f"Unprocessed {subelementLocation!r} attribute ({attrib}) in {value}" )
                            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag and BibleOrgSysGlobals.errorOnXMLWarning: assert False, "We want to stop here"
                else:
                    logging.error( f"Unprocessed {subelement.tag!r} subelement ({subelement.text.strip() if subelement.text else subelement.text}) in {elementLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
            return special
        # end of loadSpecial


        # Main code for LDMLFile.load()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 4:
            vPrint( 'Verbose', DEBUGGING_THIS_MODULE, f"    Loading LOCALE DATA MARKUP LANGUAGE (LDML) file from {self.filepath}…" )

        LDMLData = {}

        languageTree = ElementTree().parse( self.filepath )
        assert len( languageTree ) # Fail here if we didn't load anything at all

        # Find the main container
        if languageTree.tag=='ldml':
            treeLocation = f"PTX8 {languageTree.tag} file for {self.languageCode!r}"
            BibleOrgSysGlobals.checkXMLNoAttributes( languageTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoText( languageTree, treeLocation )
            BibleOrgSysGlobals.checkXMLNoTail( languageTree, treeLocation )

            identity = {}
            contacts = {}
            comments = {}
            status = {}
            characters = {}
            delimiters = {}
            layout = {}
            numbers = {}
            numberingSystems = {}
            collations = {}
            localeDisplayNames = {}
            dates = {}
            units = {}
            characterLabels = {}
            listPatterns = {}
            contextTransforms = {}
            plurals = {}
            segmentations = {}
            metadata = {}
            posix = {}
            special = {}

            # Now process the actual entries
            for element in languageTree:
                elementLocation = element.tag + ' in ' + treeLocation
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  Processing1 {elementLocation} ({element.text.strip() if element.text else element.text})…" )
                if element.tag == 'status':
                    BibleOrgSysGlobals.checkXMLNoSubelements( element, elementLocation )
                else:
                    BibleOrgSysGlobals.checkXMLNoAttributes( element, elementLocation )
                BibleOrgSysGlobals.checkXMLNoText( element, elementLocation )
                BibleOrgSysGlobals.checkXMLNoTail( element, elementLocation )
                if element.tag != 'special': # XXXXXXXXXXXXX temp for guk_Latn
                    assert element.tag not in LDMLData # Each one can only occur onces

                if element.tag == 'identity':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        identity = loadIdentity( element, elementLocation, identity )
                    else:
                        try: identity = loadIdentity( element, elementLocation, identity )
                        except Exception as err: logging.error( f'LDML.load.loadIdentity failed with {sys.exc_info()[0]} {err}' )
                    if identity:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "identity", identity )
                        LDMLData[element.tag] = identity
                elif element.tag == 'contacts':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        contacts = loadContacts( element, elementLocation, contacts )
                    else:
                        try: contacts = loadContacts( element, elementLocation, contacts )
                        except Exception as err: logging.error( f'LDML.load.loadContacts failed with {sys.exc_info()[0]} {err}' )
                    if contacts:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "contacts", contacts )
                        LDMLData[element.tag] = contacts
                elif element.tag == 'comments':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        comments = loadComments( element, elementLocation, comments )
                    else:
                        try: comments = loadComments( element, elementLocation, comments )
                        except Exception as err: logging.error( f'LDML.load.loadComments failed with {sys.exc_info()[0]} {err}' )
                    if comments:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "comments", comments )
                        LDMLData[element.tag] = comments
                elif element.tag == 'status':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        status = loadStatus( element, elementLocation, status )
                    else:
                        try: status = loadStatus( element, elementLocation, status )
                        except Exception as err: logging.error( f'LDML.load.loadStatus failed with {sys.exc_info()[0]} {err}' )
                    if status:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "status", status )
                        LDMLData[element.tag] = status
                elif element.tag == 'characters':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        characters = loadCharacters( element, elementLocation, characters )
                    else:
                        try: characters = loadCharacters( element, elementLocation, characters )
                        except Exception as err: logging.error( f'LDML.load.loadCharacters failed with {sys.exc_info()[0]} {err}' )
                    if characters:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "characters", characters )
                        LDMLData[element.tag] = characters
                elif element.tag == 'delimiters':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        delimiters = loadDelimiters( element, elementLocation, delimiters )
                    else:
                        try: delimiters = loadDelimiters( element, elementLocation, delimiters )
                        except Exception as err: logging.error( f'LDML.load.loadDelimiters failed with {sys.exc_info()[0]} {err}' )
                    if delimiters:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "delimiters", delimiters )
                        LDMLData[element.tag] = delimiters
                elif element.tag == 'layout':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        layout = loadLayout( element, elementLocation, layout )
                    else:
                        try: layout = loadLayout( element, elementLocation, layout )
                        except Exception as err: logging.error( f'LDML.load.loadLayout failed with {sys.exc_info()[0]} {err}' )
                    if layout:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "layout", layout )
                        LDMLData[element.tag] = layout
                elif element.tag == 'numbers':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        numbers = loadNumbers( element, elementLocation, numbers )
                    else:
                        try: numbers = loadNumbers( element, elementLocation, numbers )
                        except Exception as err: logging.error( f'LDML.load.loadNumbers failed with {sys.exc_info()[0]} {err}' )
                    if numbers:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "numbers", numbers )
                        LDMLData[element.tag] = numbers
                elif element.tag == 'numberingSystems':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        numberingSystems = loadNumberingSystems( element, elementLocation, numberingSystems )
                    else:
                        try: numberingSystems = loadNumberingSystems( element, elementLocation, numberingSystems )
                        except Exception as err: logging.error( f'LDML.load.loadNumbers failed with {sys.exc_info()[0]} {err}' )
                    if numberingSystems:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "numberingSystems", numberingSystems )
                        LDMLData[element.tag] = numberingSystems
                elif element.tag == 'collations':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        collations = loadCollations( element, elementLocation, collations )
                    else:
                        try: collations = loadCollations( element, elementLocation, collations )
                        except Exception as err: logging.error( f'LDML.load.loadCollations failed with {sys.exc_info()[0]} {err}' )
                    if collations:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "collations", collations )
                        LDMLData[element.tag] = collations
                elif element.tag == 'localeDisplayNames':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        localeDisplayNames = loadLocateDisplayNames( element, elementLocation, localeDisplayNames )
                    else:
                        try: localeDisplayNames = loadLocateDisplayNames( element, elementLocation, localeDisplayNames )
                        except Exception as err: logging.error( f'LDML.load.loadLocateDisplayNames failed with {sys.exc_info()[0]} {err}' )
                    if localeDisplayNames:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "localeDisplayNames", localeDisplayNames )
                        LDMLData[element.tag] = localeDisplayNames
                elif element.tag == 'dates':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        dates = loadDates( element, elementLocation, dates )
                    else:
                        try: dates = loadDates( element, elementLocation, dates )
                        except Exception as err: logging.error( f'LDML.load.loadDates failed with {sys.exc_info()[0]} {err}' )
                    if dates:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "dates", dates )
                        LDMLData[element.tag] = dates
                elif element.tag == 'units':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        units = loadUnits( element, elementLocation, units )
                    else:
                        try: units = loadUnits( element, elementLocation, units )
                        except Exception as err: logging.error( f'LDML.load.loadUnits failed with {sys.exc_info()[0]} {err}' )
                    if units:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "units", units )
                        LDMLData[element.tag] = units
                elif element.tag == 'characterLabels':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        characterLabels = loadCharacterLabels( element, elementLocation, characterLabels )
                    else:
                        try: characterLabels = loadCharacterLabels( element, elementLocation, characterLabels )
                        except Exception as err: logging.error( f'LDML.load.loadCharacterLabels failed with {sys.exc_info()[0]} {err}' )
                    if characterLabels:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "characterLabels", characterLabels )
                        LDMLData[element.tag] = characterLabels
                elif element.tag == 'listPatterns':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        listPatterns = loadListPatterns( element, elementLocation, listPatterns )
                    else:
                        try: listPatterns = loadListPatterns( element, elementLocation, listPatterns )
                        except Exception as err: logging.error( f'LDML.load.loadListPatterns failed with {sys.exc_info()[0]} {err}' )
                    if listPatterns:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "listPatterns", listPatterns )
                        LDMLData[element.tag] = listPatterns
                elif element.tag == 'contextTransforms':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        contextTransforms = loadContextTransforms( element, elementLocation, contextTransforms )
                    else:
                        try: contextTransforms = loadContextTransforms( element, elementLocation, contextTransforms )
                        except Exception as err: logging.error( f'LDML.load.loadContextTransforms failed with {sys.exc_info()[0]} {err}' )
                    if contextTransforms:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "contextTransforms", contextTransforms )
                        LDMLData[element.tag] = contextTransforms
                elif element.tag == 'plurals':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        plurals = loadPlurals( element, elementLocation, plurals )
                    else:
                        try: plurals = loadPlurals( element, elementLocation, plurals )
                        except Exception as err: logging.error( f'LDML.load.loadPlurals failed with {sys.exc_info()[0]} {err}' )
                    if plurals:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "plurals", plurals )
                        LDMLData[element.tag] = plurals
                elif element.tag == 'segmentations':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        segmentations = loadSegmentations( element, elementLocation, segmentations )
                    else:
                        try: segmentations = loadSegmentations( element, elementLocation, segmentations )
                        except Exception as err: logging.error( f'LDML.load.loadSegmentations failed with {sys.exc_info()[0]} {err}' )
                    if segmentations:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "segmentations", segmentations )
                        LDMLData[element.tag] = segmentations
                elif element.tag == 'metadata':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        metadata = loadMetadata( element, elementLocation, metadata )
                    else:
                        try: metadata = loadMetadata( element, elementLocation, metadata )
                        except Exception as err: logging.error( f'LDML.load.loadMetadata failed with {sys.exc_info()[0]} {err}' )
                    if metadata:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "metadata", metadata )
                        LDMLData[element.tag] = metadata
                elif element.tag == 'posix':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        posix = loadPosix( element, elementLocation, posix )
                    else:
                        try: posix = loadPosix( element, elementLocation, posix )
                        except Exception as err: logging.error( f'LDML.load.loadPosix failed with {sys.exc_info()[0]} {err}' )
                    if posix:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "posix", posix )
                        LDMLData[element.tag] = posix
                elif element.tag == 'special':
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag or DEBUGGING_THIS_MODULE:
                        special = loadSpecial( element, elementLocation, special )
                    else:
                        try: special = loadSpecial( element, elementLocation, special )
                        except Exception as err: logging.error( f'LDML.load.loadSpecial failed with {sys.exc_info()[0]} {err}' )
                    if special:
                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "special", special )
                        LDMLData[element.tag] = special
                elif element.tag == 'typographicNames':
                    continue # TODO: Write this
                else:
                    logging.error( f"Unprocessed {element.tag!r} element ({element.text.strip() if element.text else element.text}) in {treeLocation}" )
                    if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"
        else:
            logging.critical( f"Unrecognised PTX8 {self.languageCode} language settings tag: {languageTree.tag}" )
            if BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag: assert False, "We want to stop here"

        if BibleOrgSysGlobals.verbosityLevel > 3:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n\nLDML data for {self.languageCode} ({len(LDMLData)}):" )
            for key in LDMLData:
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n      {key}: ({len(LDMLData[key])}) {LDMLData[key]}" )
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n      {key} ({len(LDMLData[key])}):" )
                for key2 in LDMLData[key]:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"        {key2} ({len(LDMLData[key][key2])}): {LDMLData[key][key2]!r}" )
        elif DEBUGGING_THIS_MODULE:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'\nLDMLData for {self.languageCode} ({len(LDMLData)}): {LDMLData}' )
        return LDMLData
    # end of LDML.load
# end of class LDMLFile



def briefDemo() -> None:
    """
    Demonstrate reading and checking some LDML files.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    mainTestFolder = Path( '/mnt/SSDs/Programming/ExternalPrograms/SIL_NRSI/sldr/sldr/' )
    if 1: # test load all SIL LDML files (cloned from GitHub)
        for something in sorted( os.listdir( mainTestFolder ) ):
            somepath = os.path.join( mainTestFolder, something )
            if os.path.isdir( somepath ):
                if BibleOrgSysGlobals.verbosityLevel > 0:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\n\nA: Looking for files in folder: {somepath}" )

                for something2 in sorted( os.listdir( somepath ) ):
                    if something2 in ( 'blo_Latn.xml', 'blt_Latn.xml', 'blt_Tavt.xml', ):
                        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Skipping {something2}" )
                        continue # bad XML
                    somepath2 = os.path.join( somepath, something2 )
                    if os.path.isfile( somepath2 ):
                        if BibleOrgSysGlobals.verbosityLevel > 0:
                            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nFound {somepath2}" )

                        if os.access( somepath2, os.R_OK ):
                            thisLDMLfile = LDMLFile( somepath, something2 )
                            LDMLdict = thisLDMLfile.load()
                            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
                                vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"  Loaded {something2} and got:\n  {LDMLdict}" )
                            #if BibleOrgSysGlobals.strictCheckingFlag: thisLDMLfile.check()
                        else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"Sorry, test file '{somepath2}' is not readable on this computer." )
        #dPrint( 'Normal', DEBUGGING_THIS_MODULE, f"\nPTX8 B/ Trying single module in {testFolder}" )
        #thisLDMLfile = LDMLFile( testFolder )
        #thisLDMLfile.load()
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "thisLDMLfile )


def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    briefDemo()
# end of fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of LDML.py
