#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# BibleBrainOnline.py (was DBPOnline.py)
#
# Module handling online BibleBrain resources
#
# Copyright (C) 2013-2022 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
This module interfaces with the online Bible versions available
    from Faith Comes By Hearing (FCBH).

In this module, we use:
    DBP = Digital Bible Platform
    DAM = Digital Asset Management – the software system for users to administer the volumes contained in the DBP.
    DAM ID – the unique 10-character id by which an individual volume is identified.
        1-3: Language code, e.g., ENG
        4-6: Version code, e.g., ESV
        7: Collection
            "O" Old Testament – Contains one or more books of the Old Testament.
            "N" New Testament – Contains one or more books of the New Testament.
            "C" Complete – Contains books from both the Old and New Testament. (These volumes are used primarily for content downloads, and are not generally used by the actual reader applications).
            "S" Story – Contains content that is not organised by books and chapters.
            "P" Partial – Contains only partial content, such as a few chapters from one book of the Bible.
        8: Drama type
            "1" (Audio includes only spoken text)
            "2" (Audio includes spoken text, music, and sound effects)
        9-10: Media type
            ET – Electronic Text
            DA – Digital Audio
            DV – Digital Video
        Examples for the English KJV:
            ENGKJVC1DA – Complete (for download) non-drama audio
            ENGKJVC2DA – Complete (for download) drama audio
            ENGKJVO1DA – Old Testament non-drama audio
            ENGKJVO1ET – Old Testament non-drama text
            ENGKJVO2DA – Old Testament drama audio
            ENGKJVO2ET – Old Testament drama text
            ENGKJVN1DA – New Testament non-drama audio
            ENGKJVN1ET – New Testament non-drama text
            ENGKJVN2DA – New Testament drama audio
            ENGKJVN2ET – New Testament drama text

We currently use version 4 of the BibleBrain (2.13.1 as at Dec 2019).

More details are available from https://www.faithcomesbyhearing.com/bible-brain/api-reference.
"""
import os
import logging
import requests
import json
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Misc.singleton import singleton
from BibleOrgSys.Online.GenericOnlineBible import GenericOnlineBible
import bos_books_codes_py


LAST_MODIFIED_DATE = '2026-10-06' # by RJH
SHORT_PROGRAM_NAME = "BibleBrainPlatform"
PROGRAM_NAME = "FCBH Bible Brain Platform online handler"
PROGRAM_VERSION = '0.24'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


BIBLE_BRAIN_URL_BASE = 'https://4.dbt.io/'
BIBLE_BRAIN_VERSION = '4' # 2.13.1 as at Dec 2019 & Apr 2020
BIBLE_BRAIN_KEY_FILENAME = 'BibleBrainKey.txt'
KEY_SEARCH_FOLDERPATHS = (
                    BibleOrgSysGlobals.BOS_SETTINGS_FOLDERPATH,
                    BibleOrgSysGlobals.BOS_HOME_FOLDERPATH,
                    BibleOrgSysGlobals.BOS_DATAFILES_FOLDERPATH,
                    BibleOrgSysGlobals.findHomeFolderpath(),
                    Path( '.' ),
                    )



def getSecurityKey() -> str:
    """
    See if we can find the personal key code either in the current folder
        or in other potential folders.

    Returns the contents of the file.
    """
    for folderpath in KEY_SEARCH_FOLDERPATHS:
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 2:
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"Searching for BibleBrain key file in {folderpath} …" )
        keyFilepath = folderpath.joinpath( BIBLE_BRAIN_KEY_FILENAME )
        if keyFilepath.is_file():
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"getSecurityKey: found key file in {keyFilepath}" )
            with open( keyFilepath, 'rt', encoding='utf-8' ) as keyFile:
                return keyFile.read() # Our personal key
    raise FileNotFoundError( f"Cannot find key file {BIBLE_BRAIN_KEY_FILENAME}" )
# end of getSecurityKey



@singleton # Can only ever have one instance
class BibleBrainBibles:
    """
    Class to download and manipulate online Bible Brain text Bibles.

    """
    def __init__( self ) -> None:
        """
        Create the internal Bibles object.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "BibleBrainBibles.__init__()" )

        self.key = getSecurityKey() # Our personal key
        self.URLFixedData = f"?v={BIBLE_BRAIN_VERSION}&key={self.key}"

        # See if the site is online by making a small call to get the API version
        self.URLTest = 'api/apiversion'
        self.onlineVersion = None
        result = self.getOnlineData( self.URLTest )
        if result and 'Version' in result: self.onlineVersion = result['Version']

        self.languageList = self.versionList = self.volumeList = self.volumeNameDict = self.EnglishVolumeNameDict = None
    # end of BibleBrainBibles.__init__


    def getOnlineData( self, fieldREST, additionalParameters=None ):
        """
        Given a string, e.g., "api/apiversion"
            Does an HTTP GET to our site.
            Receives the JSON result (hopefully)
            Converts the JSON bytes to a JSON string
            Loads the JSON string into a Python container.
            Returns the container.

        Returns None if the data cannot be fetched.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"BibleBrainBibles.getOnlineData( {fieldREST!r} {additionalParameters!r} )" )

        requestString = f"{BIBLE_BRAIN_URL_BASE}{fieldREST}{self.URLFixedData}{'&'+additionalParameters if additionalParameters else ''}"
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Request string is", repr(requestString) )
        responseObject = requests.get( requestString )
        if responseObject.status_code != 200:
            #errorClass, exceptionInstance, traceback = sys.exc_info()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f'{errorClass!r}  {exceptionInstance!r}  {traceback!r}' )
            logging.error( f"BibleBrain URLError {responseObject.status_code} from {requestString}" )
            return None
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "HTTPResponseObject", HTTPResponseObject )
        contentType = responseObject.headers['Content-Type']
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"    contentType='{contentType}'" )
        if contentType == 'application/json':
            # responseJSON = HTTPResponseObject.read()
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "responseJSON", len(responseJSON), responseJSON )
            # responseJSONencoding = HTTPResponseObject.info().get_content_charset( 'utf-8' )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "responseJSONencoding", responseJSONencoding )
            # responseSTR = responseJSON.decode( responseJSONencoding )
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "responseSTR", len(responseSTR), repr(responseSTR) )
            return responseObject.json()
        else:
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'contentType', contentType )
            assert False, "We want to stop here" # Haven't had this contentType before
    # end of BibleBrainBibles.getOnlineData


    def getDAM( self, refNumber ):
        """
        DAM = Digital Asset Management – the software system for users to administer the volumes contained in the BibleBrain.
        DAM ID – the unique 10-character id by which an individual volume is identified.

        Returns the DAM ID which is typically something like: ENGNLVN2ET
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"BibleBrainBibles.getDAM( {refNumber} )" )

        gotDAM = self.volumeList[refNumber]['dam_id']
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
            vPrint( 'Never', DEBUGGING_THIS_MODULE, f"  got DAM='{gotDAM}'" )
        return gotDAM
    # end of BibleBrainBibles.getDAM


    def fetchAllLanguages( self ):
        """
        Download the language lists from FCBH.

        This can be quite slow.

        Populates self.languageList (1733 entries as of 2014-10)

        Each list entry is a dictionary, e.g.
            {'language_family_code': 'CTD', 'language_name': 'Zokam', 'language_iso_name': 'Tedim Chin',
                'english_name': 'Zokam', 'language_code': 'CTD', 'language_iso_2B': '', 'language_iso': 'ctd',
                'language_iso_1': '', 'language_iso_2T': ''}
            {'language_family_code': 'ZOS', 'language_name': 'Zoque de Francisco León',
                'language_iso_name': 'Francisco León Zoque', 'english_name': 'Zoque de Francisco Leon',
                'language_code': 'ZOS', 'language_iso_2B': '', 'language_iso': 'zos', 'language_iso_1': '',
                'language_iso_2T': ''}
            {'language_family_code': 'GND', 'language_name': 'Zulgo', 'language_iso_name': 'Zulgo-Gemzek',
                'english_name': 'Zulgo', 'language_code': 'GND', 'language_iso_2B': '', 'language_iso': 'gnd',
                'language_iso_1': '', 'language_iso_2T': ''}
            {'language_family_code': 'ZUN', 'language_name': 'Zuni', 'language_iso_name': 'Zuni',
                'english_name': 'Zuni', 'language_code': 'ZUN', 'language_iso_2B': 'zun', 'language_iso': 'zun',
                'language_iso_1': '', 'language_iso_2T': 'zun'}
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "BibleBrainBibles.fetchAllLanguages()" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "Downloading list of available languages from FCBH…" )

        if self.onlineVersion: # Get a list of available data sets
            self.languageList = self.getOnlineData( "library/language" ) # Get an alphabetically ordered list of dictionaries -- one for each language
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  languageList", len(self.languageList) )#, self.languageList )
        return self.languageList
    # end of BibleBrainBibles.fetchAllLanguages


    def fetchAllVersions( self ):
        """
        Download the version lists from FCBH.

        This can be quite slow.

        Populates self.versionList (323 entries as of 2014-10)

        Each list entry is a dictionary, e.g.
            {'version_name': '', 'version_code': 'ABB', 'english_name': ''}
            {'version_name': '', 'version_code': 'ABM', 'english_name': ''}
            {'version_name': '', 'version_code': 'ABS', 'english_name': ''}
            …
            {'version_name': 'Biblia de América', 'version_code': 'BDA', 'english_name': ' Biblia de America'}
            {'version_name': 'Hermanos Libres del Ecuador', 'version_code': 'HLE', 'english_name': ' Hermanos Libres del Ecuador'}
            {'version_name': '1545 Luther Bibel', 'version_code': 'L45', 'english_name': '1545 Luther Bibel'}
            …
            {'version_name': 'Yessan-Mayo Yamano Version', 'version_code': 'YYV', 'english_name': 'Yessan-Mayo Yamano Version'}
            {'version_name': 'Yessan-Mayo Yawu', 'version_code': 'YWV', 'english_name': 'Yessan-Mayo Yawu'}
            {'version_name': 'Ze Zoo Zersion', 'version_code': 'ZZQ', 'english_name': 'Ze Zoo Zersion'}
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "BibleBrainBibles.fetchAllVersions()" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "Downloading list of available versions from FCBH…" )

        if self.onlineVersion: # Get a list of available data sets
            self.versionList = self.getOnlineData( 'library/version' ) # Get an alphabetically ordered list of dictionaries -- one for each version
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  versionList", len(self.versionList) )#, self.versionList )
        return self.versionList
    # end of BibleBrainBibles.fetchAllVersions


    def fetchAllVolumes( self ):
        """
        Download the volume lists from FCBH.

        This can be quite slow.

        Populates self.volumeList (1637 entries as of 2014-10)

        Each list entry is a dictionary, e.g.
            {'language_iso_1': '', 'collection_name': 'New Testament', 'language_family_iso_2B': '',
                'created_on': '2011-00-00 00:00:00', 'sku': 'N1ZTQTBL', 'language_code': 'ZTQ', 'media_type': 'Non-Drama',
                'delivery': ['mobile', 'web', 'subsplash'], 'num_sample_audio': '0', 'language_family_iso_2T': '',
                'version_name': 'The Bible League', 'media': 'text', 'expiration': '0000-00-00',
                'language_family_english': 'Zapoteco de Quioquitani', 'version_english': 'The Bible League',
                'updated_on': '2014-09-12 22:28:08', 'language_family_name': 'Zapoteco de Quioquitani',
                'language_iso_2T': '', 'language_family_code': 'ZTQ', 'volume_name': '2000 Edition',
                'dbp_agreement': 'true', 'language_english': 'Zapoteco de Quioquitani', 'language_family_iso': 'ztq',
                'dam_id': 'ZTQTBLN1ET', 'font': {'platforms': {'android': True, 'ios': True, 'web': True}, 'id': '12',
                'files': {'zip': 'all.zip', 'ttf': 'font.ttf'}, 'name': 'Charis SIL',
                'base_url': 'http://cloud.faithcomesbyhearing.com/fonts/Charis_SIL'}, 'resolution': [],
                'audio_zip_path': 'ZTQTBLN1ET/ZTQTBLN1ET.zip', 'language_iso_2B': '', 'fcbh_id': 'ZTQTBLN1ET',
                'status': 'live', 'language_family_iso_1': '', 'language_iso_name': 'Quioquitani-Quierí Zapotec',
                'language_iso': 'ztq', 'language_name': 'Zapoteco de Quioquitani', 'right_to_left': 'false',
                'num_art': '0', 'version_code': 'TBL', 'collection_code': 'NT'}
            {'language_iso_1': '', 'collection_name': 'New Testament', 'language_family_iso_2B': '',
                'created_on': '2010-09-14 17:01:29', 'sku': 'N1ZTYTBL', 'language_code': 'ZTY', 'media_type': 'Non-Drama',
                'delivery': ['mobile', 'web', 'web_streaming', 'streaming_url', 'mp3_cd', 'digital_download', 'bible_stick', 'subsplash'],
                'num_sample_audio': '1', 'language_family_iso_2T': '', 'version_name': 'The Bible League', 'media': 'audio',
                'expiration': '0000-00-00', 'language_family_english': 'Zapoteco de Yatee',
                'version_english': 'The Bible League', 'updated_on': '2014-01-03 21:36:32',
                'language_family_name': 'Zapoteco de Yatee', 'language_iso_2T': '', 'language_family_code': 'ZTY',
                'volume_name': '2002 Edition', 'dbp_agreement': 'true', 'language_english': 'Zapoteco de Yatee',
                'language_family_iso': 'zty', 'dam_id': 'ZTYTBLN1DA', 'font': None, 'resolution': [],
                'audio_zip_path': 'ZTYTBLN1DA/ZTYTBLN1DA.zip', 'language_iso_2B': '', 'fcbh_id': 'ZTYTBLN1DA',
                'status': 'live', 'language_family_iso_1': '', 'language_iso_name': 'Yatee Zapotec', 'language_iso': 'zty',
                'language_name': 'Zapoteco de Yatee', 'right_to_left': 'false', 'num_art': '3', 'version_code': 'TBL',
                'collection_code': 'NT'}
            {'language_iso_1': '', 'collection_name': 'New Testament', 'language_family_iso_2B': '',
                'created_on': '2011-00-00 00:00:00', 'sku': 'N1ZTYTBL', 'language_code': 'ZTY', 'media_type': 'Non-Drama',
                'delivery': ['mobile', 'web', 'subsplash'], 'num_sample_audio': '0', 'language_family_iso_2T': '',
                'version_name': 'The Bible League', 'media': 'text', 'expiration': '0000-00-00',
                'language_family_english': 'Zapoteco de Yatee', 'version_english': 'The Bible League',
                'updated_on': '2014-09-12 22:28:08', 'language_family_name': 'Zapoteco de Yatee', 'language_iso_2T': '',
                'language_family_code': 'ZTY', 'volume_name': '2002 Edition', 'dbp_agreement': 'true',
                'language_english': 'Zapoteco de Yatee', 'language_family_iso': 'zty', 'dam_id': 'ZTYTBLN1ET',
                'font': {'platforms': {'android': True, 'ios': True, 'web': True}, 'id': '12',
                'files': {'zip': 'all.zip', 'ttf': 'font.ttf'}, 'name': 'Charis SIL',
                'base_url': 'http://cloud.faithcomesbyhearing.com/fonts/Charis_SIL'}, 'resolution': [],
                'audio_zip_path': 'ZTYTBLN1ET/ZTYTBLN1ET.zip', 'language_iso_2B': '', 'fcbh_id': 'ZTYTBLN1ET',
                'status': 'live', 'language_family_iso_1': '', 'language_iso_name': 'Yatee Zapotec', 'language_iso': 'zty',
                'language_name': 'Zapoteco de Yatee', 'right_to_left': 'false', 'num_art': '0', 'version_code': 'TBL',
                'collection_code': 'NT'}
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "BibleBrainBibles.fetchAllVolumes()" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "Downloading list of available volumes from FCBH…" )

        if self.onlineVersion: # Get a list of available data sets
            self.volumeList = self.getOnlineData( 'library/volume' ) # Get an alphabetically ordered list of dictionaries -- one for each volume
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
                dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  volumeList", len(self.volumeList) )#, self.volumeList )
        return self.volumeList
    # end of BibleBrainBibles.fetchAllVolumes


    def fetchAllTextVolumes( self ) -> dict:
        """
        Download the volume lists from FCBH if necessary. (This can be quite slow.)

        Populates self.volumeNameDict (847 entries as of 2014-10)

        Dictionary keys are version names, entries are a list of indexes to self.volumeList, e.g.
            'Popoloca San Juan Atzingo 1982 Edition' [1143]
            'Zokam 1994 Zokam International Version' [334]
            'ಕನ್ನಡ Easy-to-Read Version' [413]
            …
            'English 2001 English Standard' [393, 395]
            'English English Version for the Deaf' [396, 397]
            'English King James' [399, 401, 403, 405]
            'English 1995 Edition' [406, 407]
            'English 1986 New Life Version (Easy to Read)' [408]
            'English World English Bible' [410, 411]
            …
            'Español La Biblia de las Americas' [1302, 1303]
            'Mam, Northern 1993 Edition' [825, 826]
            'Русский 1876 Synodal Bible' [1246, 1247]
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "BibleBrainBibles.fetchAllTextVolumes()" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "Creating list of available text volumes from FCBH…" )

        if self.volumeList is None:
            self.fetchAllVolumes()

        self.volumeNameDict = {}
        if self.volumeList: # Create a list of resource types
            for j, volume in enumerate(self.volumeList):
                assert volume['language_name'] and volume['volume_name']
                ourName= f"{volume['language_name']} {volume['volume_name']}"
                assert volume['media'] and volume['delivery'] and volume['collection_code']
                if volume['media'] == 'text':
                    if 'web' in volume['delivery']:
                        #ourName= f"{volume['language_name']} {volume['volume_name']}"
                        if ourName in self.volumeNameDict:
                            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "\nAlready have", ourName )
                            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "New", j, volume )
                            #ix = self.volumeNameDict[ourName]
                            #oldVolume = self.volumeList[ix]
                            ##dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Old", ix, oldVolume )
                            #assert len(volume) == len(oldVolume)
                            #for someKey in volume:
                                #if volume[someKey] != oldVolume[someKey]:
                                    #if someKey not in ('dam_id','fcbh_id','sku','updated_on','collection_name',):
                                        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  ", someKey, volume[someKey], oldVolume[someKey] )
                            self.volumeNameDict[ourName].append( j )
                        else: self.volumeNameDict[ourName] = [j]
                    #else: vPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, repr(volume['language_name']), repr(volume['volume_name']) )
                    else: vPrint( 'Info', DEBUGGING_THIS_MODULE, "No web delivery in", repr(ourName), "only", volume['delivery'] )
                elif volume['media'] not in ('audio','video'): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "No text in", ourName, volume['media'] )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  volumeNameDict", len(self.volumeNameDict)) #, self.volumeNameDict )
        return self.volumeNameDict
    # end of BibleBrainBibles.fetchAllTextVolumes


    def fetchAllEnglishTextVolumes( self ) -> dict:
        """
        Download the volume lists from FCBH if necessary. (This can be quite slow.)

        Populates self.EnglishVolumeNameDict (847 entries as of 2014-10)

        Dictionary keys are version names, entries are a list of indexes to self.volumeList, e.g.
            'Popoloca San Juan Atzingo 1982 Edition' [1143]
            'Zokam 1994 Zokam International Version' [334]
            'ಕನ್ನಡ Easy-to-Read Version' [413]
            …
            'English 2001 English Standard' [393, 395]
            'English English Version for the Deaf' [396, 397]
            'English King James' [399, 401, 403, 405]
            'English 1995 Edition' [406, 407]
            'English 1986 New Life Version (Easy to Read)' [408]
            'English World English Bible' [410, 411]
            …
            'Español La Biblia de las Americas' [1302, 1303]
            'Mam, Northern 1993 Edition' [825, 826]
            'Русский 1876 Synodal Bible' [1246, 1247]
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, "BibleBrainBibles.fetchAllEnglishTextVolumes()" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, "Creating list of available English text volumes from FCBH…" )

        if self.volumeList is None:
            self.fetchAllVolumes()

        self.EnglishVolumeNameDict = {}
        if self.volumeList: # Create a list of resource types
            for j, volume in enumerate(self.volumeList):
                assert volume['language_family_code']
                if volume['language_family_code'] == 'ENG':
                    assert volume['volume_name']
                    ourName= f"{volume['version_code']}: {volume['volume_name']}"
                    #ourName = volume['volume_name']
                    assert volume['media'] and volume['delivery'] and volume['collection_code']
                    if volume['media'] == 'text':
                        if 'web' in volume['delivery']:
                            self.EnglishVolumeNameDict[ourName] = volume['dam_id'][:6] # Just remember the 6-character damRoot
                            #if ourName in self.EnglishVolumeNameDict: self.EnglishVolumeNameDict[ourName].append( j )
                            #else: self.EnglishVolumeNameDict[ourName] = [j]
                        else: vPrint( 'Info', DEBUGGING_THIS_MODULE, "No web delivery in", repr(ourName), "only", volume['delivery'] )
                    elif volume['media'] not in ('audio','video'): vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "No text in", ourName, volume['media'] )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.verbosityLevel >= 1:
            dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "EnglishVolumeNameDict", len(self.EnglishVolumeNameDict))#, self.EnglishVolumeNameDict )
        return self.EnglishVolumeNameDict
    # end of BibleBrainBibles.fetchAllEnglishTextVolumes


    def __str__( self ) -> str:
        """
        Create a string representation of the BibleBrainBibles object.
        """
        indent = 2
        result = "BibleBrain online Bibles object"
        if self.onlineVersion: result += ('\n' if result else '') + ' '*indent + f"Online version: {self.onlineVersion}"
        if self.languageList: result += ('\n' if result else '') + ' '*indent + f"Languages: {len(self.languageList)}"
        if self.versionList: result += ('\n' if result else '') + ' '*indent + f"Versions: {len(self.versionList)}"
        if self.volumeList: result += ('\n' if result else '') + ' '*indent + f"Volumes: {len(self.volumeList)}"
        if self.volumeNameDict: result += ('\n' if result else '') + ' '*indent + f"Displayable volumes: {len(self.volumeNameDict)}"
        return result
    # end of BibleBrainBibles.__str__


    def searchNames( self, searchText ) -> list[tuple]:
        """
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"BibleBrainBibles.searchNames( {searchText!r} )" )

        searchTextUC = searchText.upper()
        resultsList = []
        for name in self.volumeNameDict:
            if searchTextUC in name.upper():
                for refNumber in self.volumeNameDict[name]:
                    DAM = self.getDAM(refNumber)
                    if BibleOrgSysGlobals.debugFlag:
                        vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"DAM: {DAM}" )
                        if BibleOrgSysGlobals.debugFlag:
                            assert DAM.endswith('2ET') or DAM.endswith('1ET') # O2 (OT) or N2 (NT), plus ET for text
                    resultsList.append( (refNumber,DAM,) )
        return resultsList
    # end of BibleBrainBibles.searchNames
# end of class BibleBrainBibles



class BibleBrainBible( GenericOnlineBible ):
    """
    Class to download and manipulate an online BibleBrain Bible.

    Note that this Bible class is NOT based on the Bible class
        because it's so unlike most Bibles which are local.
    """
    def __init__( self, damRoot ) -> None:
        """
        Create the Digital Bible Platform Bible object.
            Accepts a 6-character code which is the initial part of the DAM:
                1-3: Language code, e.g., ENG
                4-6: Version code, e.g., ESV
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"BibleBrainBible.__init__( {damRoot!r} )" )
        if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.debugFlag or BibleOrgSysGlobals.strictCheckingFlag:
            assert damRoot and isinstance( damRoot, str ) and len(damRoot)==6

         # Setup and initialise the base class first
        GenericOnlineBible.__init__( self )

        self.damRoot = damRoot
        self.key = getSecurityKey() # Our personal key
        self.URLFixedData = f'?v={BIBLE_BRAIN_VERSION}&key={self.key}'

        # See if the site is online by making a small call to get the API version
        self.URLTest = 'api/apiversion'
        self.onlineVersion = None
        result = self.getOnlineData( self.URLTest )
        if result:
            if 'Version' in result: self.onlineVersion = result['Version']
        else:
            logging.critical( "BibleBrainBible.__init__: Digital Bible Platform appears to be offline" )
            raise ConnectionError( "Digital Bible Platform appears to be offline" ) # What should this really be?

        #self.bookList = None
        if self.onlineVersion: # Check that this particular resource is available by getting a list of books
            bookList = self.getOnlineData( "library/book", "dam_id="+self.damRoot ) # Get an ordered list of dictionaries -- one for each book
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 5:
                vPrint( 'Never', DEBUGGING_THIS_MODULE, "BibleBrainBible.__init__: bookList", len(bookList))#, bookList )

            #if 0:# Get all book codes and English names
                #bookCodeDictList = self.getOnlineData( "library/bookname", "language_code=ENG" )
                ## Not sure why it comes back as a dictionary in a one-element list
                #assert isinstance( bookCodeDictList, list ) and len(bookCodeDictList)==1
                #bookCodeDict = bookCodeDictList[0]
                #assert isinstance( bookCodeDict, dict )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "bookCodeDict", len(bookCodeDict), bookCodeDict )

        #self.books = {}
        if bookList: # Convert to a form that's easier for us to use later
            for bookDict in bookList:
                OSISCode = bookDict['book_id']
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "OSIS", OSISCode )
                try: BBB = bos_books_codes_py.osis_book_code_to_bos_book_code( OSISCode )
                except KeyError: BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code( OSISCode ) # Newer API uses USFM codes
                if isinstance( BBB, list ): BBB = BBB[0] # Take the first one if we get something like ['EZR','EZN']
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "BBB", BBB )
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, bookDict )
                self.books[BBB] = bookDict
            del bookList
    # end of BibleBrainBible.__init__


    def __str__( self ) -> str:
        """
        Create a string representation of the Bible object.
        """
        indent = 2
        result = "BibleBrain online Bible object"
        if self.onlineVersion: result += ('\n' if result else '') + ' '*indent + f"Online version: {self.onlineVersion}"
        result += ('\n' if result else '') + ' '*indent + f"DAM root: {self.damRoot}"
        if self.books: result += ('\n' if result else '') + ' '*indent + f"Books: {len(self.books)}"
        return result
    # end of BibleBrainBible.__str__


    def getOnlineData( self, fieldREST, additionalParameters=None ):
        """
        Given a string, e.g., "api/apiversion"
            Does an HTTP GET to our site.
            Receives the JSON result (hopefully)
            Converts the JSON bytes to a JSON string
            Loads the JSON string into a dictionary
            Returns the dictionary.
        Returns None if the data cannot be fetched.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"BibleBrainBible.getOnlineData( {fieldREST!r} {additionalParameters!r} )" )

        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
            vPrint( 'Info', DEBUGGING_THIS_MODULE, f"Requesting data from {BIBLE_BRAIN_URL_BASE} for {self.damRoot}…" )
        requestString = f"{BIBLE_BRAIN_URL_BASE}{fieldREST}{self.URLFixedData}{'&'+additionalParameters if additionalParameters else ''}"
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "Request string is", repr(requestString) )
        responseObject = requests.get( requestString )
        if responseObject.status_code != 200:
            if BibleOrgSysGlobals.debugFlag: logging.critical( f"BibleBrainBible.getOnlineData: {responseObject.status_code} error fetching {fieldREST=} {additionalParameters=}" )
            return None
        return responseObject.json()
    # end of BibleBrainBible.getOnlineData


    def getVerseDataList( self, key ) -> list | None:
        """
        Equivalent to the one in InternalBible, except we may have to fetch the data.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"BibleBrainBible.getVerseDataList( {key!r} ) for {self.damRoot!r}" )

        cachedResult = GenericOnlineBible.getCachedVerseDataList( self, key )
        if isinstance( cachedResult, list): return cachedResult

        BBB = key.getBBB()
        if BBB in self.books:
            info = self.books[BBB]
            rawData = self.getOnlineData( 'text/verse', f"dam_id={info['dam_id']+'2ET'}&book_id={info['book_id']}&chapter_id={key.getChapterNumber()}&verse_start={key.getVerseNumber()}" )
            resultList = []
            if isinstance( rawData, list ) and len(rawData)==1:
                rawDataDict = rawData[0]
                #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, len(rawDataDict), rawDataDict )
                assert len(rawDataDict)==8 and isinstance( rawDataDict, dict )
                resultList.append( ('p#','p#',rawDataDict['paragraph_number'],rawDataDict['paragraph_number'],[]) ) # Must be first for Biblelator
                if key.getVerseNumber()=='1': resultList.append( ('c#','c#',rawDataDict['chapter_id'],rawDataDict['chapter_id'],[]) )
                resultList.append( ('v','v',rawDataDict['verse_id'],rawDataDict['verse_id'],[]) )
                resultList.append( ('v~','v~',rawDataDict['verse_text'].strip(),rawDataDict['verse_text'].strip(),[]) )
                GenericOnlineBible.cacheVerse( self, key, resultList )
            return resultList
        else: # This version doesn't have this book
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 3:
                vPrint( 'Info', DEBUGGING_THIS_MODULE, f"  getVerseDataList: {BBB} not in {self.damRoot} {self.books.keys()}" )
    # end of BibleBrainBible.getVerseDataList


    #def getContextVerseData( self, key ):
        #"""
        #Given a BCV key, get the verse data.

        #(The Digital Bible Platform doesn't provide the context so an empty list is always returned.)
        #"""
        #if BibleOrgSysGlobals.debugFlag and DEBUGGING_THIS_MODULE:
            #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"BibleBrainBible.getContextVerseData( {key!r} ) for {self.damRoot!r}" )

        #return self.getVerseDataList( key ), [] # No context
    ## end of BibleBrainBible.getContextVerseData
# end of class BibleBrainBible



def briefDemo() -> None:
    """
    Demonstrate how some of the above classes can be used.
    """
    from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # Test the BibleBrainBibles class
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        myBibleBrainBibles = BibleBrainBibles()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, myBibleBrainBibles )
        #myBibleBrainBibles.load() # takes a minute
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, myBibleBrainBibles )

        if 0:
            myBibleBrainBibles.fetchAllLanguages()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nLanguage list ({len(myBibleBrainBibles.languageList)}):" )
            for j, lgDict in enumerate( myBibleBrainBibles.languageList ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'Lg', j, repr(lgDict) )

        if 0:
            myBibleBrainBibles.fetchAllVersions()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nVersion list ({len(myBibleBrainBibles.versionList)}):" )
            for j, verDict in enumerate( myBibleBrainBibles.versionList ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'Ver', j, repr(verDict) )

        if 0:
            myBibleBrainBibles.fetchAllVolumes()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nVolume list ({len(myBibleBrainBibles.volumeList)}):" )
            for j, volDict in enumerate( myBibleBrainBibles.volumeList ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' ', j, repr(volDict) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "393", myBibleBrainBibles.volumeList[393] )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "394", myBibleBrainBibles.volumeList[394] )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "395", myBibleBrainBibles.volumeList[395] )

        if 0:
            myBibleBrainBibles.fetchAllTextVolumes()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nVolume name dict ({len(myBibleBrainBibles.volumeNameDict)}):" )
            for j, someName in enumerate( myBibleBrainBibles.volumeNameDict ):
                #if 'English' in someName:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "English:", repr(someName), repr(myBibleBrainBibles.volumeNameDict[someName]) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, repr(someName), repr(myBibleBrainBibles.volumeNameDict[someName]) )
                #if 'English' in someName:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  English:", repr(someName), repr(myBibleBrainBibles.volumeNameDict[someName]) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "English search", myBibleBrainBibles.searchNames( "English" ) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "MS search", myBibleBrainBibles.searchNames( "Salug" ) )

        if 1:
            myBibleBrainBibles.fetchAllEnglishTextVolumes()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nEnglish volume name dict ({len(myBibleBrainBibles.EnglishVolumeNameDict)}):" )
            for j, someName in enumerate( myBibleBrainBibles.EnglishVolumeNameDict ):
                #if 'English' in someName:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "English:", repr(someName), repr(myBibleBrainBibles.EnglishVolumeNameDict[someName]) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {j}/ {someName!r} {myBibleBrainBibles.EnglishVolumeNameDict[someName]!r}" )
                #if 'English' in someName:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  English:", repr(someName), repr(myBibleBrainBibles.EnglishVolumeNameDict[someName]) )


    testRefs = ( ('GEN','1','1'), ('JER','33','3'), ('MAL','4','6'), ('MAT','1','1'), ('JHN','3','16'), ('JDE','1','14'), ('REV','22','21'), )

    if 1: # Test the BibleBrainBible class with the ESV
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        myBibleBrainBible1 = BibleBrainBible( 'ENGESV' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, myBibleBrainBible1 )
        for testRef in testRefs:
            verseKey = SimpleVerseKey( *testRef )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseKey )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", myBibleBrainBible1.getVerseDataList( verseKey ) )
         # Now test the BibleBrainBible class caching
        for testRef in testRefs:
            verseKey = SimpleVerseKey( *testRef )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseKey, "cached" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", myBibleBrainBible1.getVerseDataList( verseKey ) )


    if 1: # Test the BibleBrainBible class with the MS
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        myBibleBrainBible2 = BibleBrainBible( 'MBTWBT' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, myBibleBrainBible2 )
        for testRef in testRefs:
            verseKey = SimpleVerseKey( *testRef )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseKey )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", myBibleBrainBible2.getVerseDataList( verseKey ) )
# end of BibleBrainOnline.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    from BibleOrgSys.Reference.VerseReferences import SimpleVerseKey

    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    if 1: # Test the BibleBrainBibles class
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        myBibleBrainBibles = BibleBrainBibles()
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, myBibleBrainBibles )
        #myBibleBrainBibles.load() # takes a minute
        #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, myBibleBrainBibles )

        if 0:
            myBibleBrainBibles.fetchAllLanguages()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nLanguage list ({len(myBibleBrainBibles.languageList)}):" )
            for j, lgDict in enumerate( myBibleBrainBibles.languageList ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'Lg', j, repr(lgDict) )

        if 0:
            myBibleBrainBibles.fetchAllVersions()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nVersion list ({len(myBibleBrainBibles.versionList)}):" )
            for j, verDict in enumerate( myBibleBrainBibles.versionList ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, 'Ver', j, repr(verDict) )

        if 0:
            myBibleBrainBibles.fetchAllVolumes()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nVolume list ({len(myBibleBrainBibles.volumeList)}):" )
            for j, volDict in enumerate( myBibleBrainBibles.volumeList ):
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, ' ', j, repr(volDict) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "393", myBibleBrainBibles.volumeList[393] )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "394", myBibleBrainBibles.volumeList[394] )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "395", myBibleBrainBibles.volumeList[395] )

        if 0:
            myBibleBrainBibles.fetchAllTextVolumes()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nVolume name dict ({len(myBibleBrainBibles.volumeNameDict)}):" )
            for j, someName in enumerate( myBibleBrainBibles.volumeNameDict ):
                #if 'English' in someName:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "English:", repr(someName), repr(myBibleBrainBibles.volumeNameDict[someName]) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, j, repr(someName), repr(myBibleBrainBibles.volumeNameDict[someName]) )
                #if 'English' in someName:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  English:", repr(someName), repr(myBibleBrainBibles.volumeNameDict[someName]) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "English search", myBibleBrainBibles.searchNames( "English" ) )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, "MS search", myBibleBrainBibles.searchNames( "Salug" ) )

        if 1:
            myBibleBrainBibles.fetchAllEnglishTextVolumes()
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"\nEnglish volume name dict ({len(myBibleBrainBibles.EnglishVolumeNameDict)}):" )
            for j, someName in enumerate( myBibleBrainBibles.EnglishVolumeNameDict ):
                #if 'English' in someName:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "English:", repr(someName), repr(myBibleBrainBibles.EnglishVolumeNameDict[someName]) )
                if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, f"  {j}/ {someName!r} {myBibleBrainBibles.EnglishVolumeNameDict[someName]!r}" )
                #if 'English' in someName:
                    #dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "  English:", repr(someName), repr(myBibleBrainBibles.EnglishVolumeNameDict[someName]) )


    testRefs = ( ('GEN','1','1'), ('JER','33','3'), ('MAL','4','6'), ('MAT','1','1'), ('JHN','3','16'), ('JDE','1','14'), ('REV','22','21'), )

    if 1: # Test the BibleBrainBible class with the ESV
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        myBibleBrainBible1 = BibleBrainBible( 'ENGESV' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, myBibleBrainBible1 )
        for testRef in testRefs:
            verseKey = SimpleVerseKey( *testRef )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseKey )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", myBibleBrainBible1.getVerseDataList( verseKey ) )
         # Now test the BibleBrainBible class caching
        for testRef in testRefs:
            verseKey = SimpleVerseKey( *testRef )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseKey, "cached" )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", myBibleBrainBible1.getVerseDataList( verseKey ) )


    if 1: # Test the BibleBrainBible class with the MS
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, '' )
        myBibleBrainBible2 = BibleBrainBible( 'MBTWBT' )
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
            vPrint( 'Quiet', DEBUGGING_THIS_MODULE, myBibleBrainBible2 )
        for testRef in testRefs:
            verseKey = SimpleVerseKey( *testRef )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, verseKey )
            if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.verbosityLevel >= 1:
                vPrint( 'Quiet', DEBUGGING_THIS_MODULE, " ", myBibleBrainBible2.getVerseDataList( verseKey ) )
# end of BibleBrainOnline.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of BibleBrainOnline.py
