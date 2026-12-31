#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later
#
# BibleMetadata.py
#
# Module for a standard record of the information about a Bible

"""
Each importer puts what its files say about the Bible into bible.suppliedMetadata[TYPE], and all of the formats have different names for things.

makeBibleMetadata() puts that information into a BibleMetadata record, which is the same for every format.
    Every value says where it came from, and if there are several values (e.g., contributors), they're all there.

(The information in bible.suppliedMetadata isn't changed, so anything that isn't in the record is still available there.)
"""
from dataclasses import dataclass, field, fields, asdict
from pathlib import Path
from typing import Any, NamedTuple
import html
import logging
import re
import unicodedata

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Internals.CompanionFiles import getCreativeCommonsName


LAST_MODIFIED_DATE = '2027-01-01' # by Claude for RJH
SHORT_PROGRAM_NAME = "BibleMetadata"
PROGRAM_NAME = "Bible Metadata record"
PROGRAM_VERSION = '0.13'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False


MANIFEST_FILENAME = 'manifest.yaml' # From Door43, i.e., unfoldingWord



class MetadataValue( NamedTuple ):
    """
    origin is the type of the supplied metadata, along with the name of the field, e.g., 'OSIS: contributor'.
    role depends on the kind of information, e.g., 'translator' for a contributor, or 'published' for a date (or it's an empty string if we don't know).
    language is only given if the source says which language the value is in.
    """
    value: str
    origin: str
    role: str = ''
    language: str = ''

    def __str__( self ) -> str: return self.value
# end of class MetadataValue


@dataclass( frozen=True )
class SourceWork:
    """
    Another work that this Bible was made from (or that it refers to, e.g., a lexicon).
    """
    title: str = ''
    identifier: str = ''
    language: str = ''
    version: str = ''
    role: str = 'source' # or 'related'
    origin: str = ''
# end of class SourceWork


@dataclass
class BibleMetadata:
    """
    Each list has the best value first.
    """
    names: list[MetadataValue] = field( default_factory=list ) # The role can be 'short', 'local', 'subtitle', or 'project'
    abbreviations: list[MetadataValue] = field( default_factory=list ) # The role can be 'local'
    descriptions: list[MetadataValue] = field( default_factory=list ) # The role can be 'comments'
    versions: list[MetadataValue] = field( default_factory=list )
    languageCodes: list[MetadataValue] = field( default_factory=list ) # e.g., 'en' or 'eng' (We don't change them, because the length can be important)
    languageNames: list[MetadataValue] = field( default_factory=list ) # The role can be 'local'
    scripts: list[MetadataValue] = field( default_factory=list ) # e.g., 'Latn' or 'Latin'
    scriptDirections: list[MetadataValue] = field( default_factory=list ) # Always 'LTR' or 'RTL'
    versifications: list[MetadataValue] = field( default_factory=list ) # The BOS name comes first if we know it, then what's in the source, e.g., '4' in Paratext
    rights: list[MetadataValue] = field( default_factory=list ) # Copyright statements, etc.
    licences: list[MetadataValue] = field( default_factory=list ) # Names or links
    contributors: list[MetadataValue] = field( default_factory=list ) # The role can be 'creator', 'publisher', 'translator', 'rights holder', etc.
    dates: list[MetadataValue] = field( default_factory=list ) # The role can be 'published', 'completed', 'version', 'modified', etc.
    identifiers: list[MetadataValue] = field( default_factory=list ) # The role is the kind of identifier, e.g., 'DBL', 'paratext', or 'URL'
    sources: list[SourceWork] = field( default_factory=list )

    @staticmethod
    def _first( values:list[MetadataValue] ) -> str: return values[0].value if values else ''

    @property
    def name( self ) -> str: return self._first( self.names )
    @property
    def abbreviation( self ) -> str: return self._first( self.abbreviations )
    @property
    def description( self ) -> str: return self._first( self.descriptions )
    @property
    def version( self ) -> str: return self._first( self.versions )
    @property
    def languageCode( self ) -> str: return self._first( self.languageCodes )
    @property
    def languageName( self ) -> str: return self._first( self.languageNames )
    @property
    def script( self ) -> str: return self._first( self.scripts )
    @property
    def scriptDirection( self ) -> str: return self._first( self.scriptDirections )
    @property
    def versification( self ) -> str: return self._first( self.versifications )

    @property
    def shortLanguageCode( self ) -> str:
        """
        Returns the shortest code for the language, e.g., 'fr' for French, but 'mbt' for Matigsalug.
            (That's what's wanted for xml:lang, etc.)
        """
        code, hyphen, theRest = self.languageCode.replace( '_', '-' ).partition( '-' )
        if len(code)==3 and code.isalpha():
            from BibleOrgSys.Reference.ISO_639_3_Languages import ISO_639_3_Languages
            isoLanguages = ISO_639_3_Languages().loadData()
            if isoLanguages.isValidLanguageCode( code.lower() ): code = isoLanguages.getPart1Code( code.lower() ) or code.lower()
        return f'{code}{hyphen}{theRest}'

    @property
    def rightsStatement( self ) -> str:
        """
        Returns the copyright notice(s) followed by the licence, e.g., 'Copyright © 2020 Someone. Creative Commons Attribution 4.0'.
        """
        statements:list[str] = []
        plainRights = [rights.value for rights in self.rights if rights.role not in ('short','html')]
        if not plainRights: plainRights = [' '.join( html.unescape( re.sub( r'<[^>]*>', ' ', rights.value ) ).split() ) for rights in self.rights if rights.role=='html']
        for value in plainRights + [licence.value for licence in self.licences]:
            if value and not any( value.rstrip( '.' ) in statement for statement in statements ): statements.append( value )
        return ' '.join( statement if n==len(statements) or statement[-1] in '.!?' else f'{statement}.' for n,statement in enumerate( statements, start=1 ) )

    def getSetting( self, settingName:str ) -> str:
        """
        Returns the value for one of the names that our exporters use for settings, or an empty string if we don't know it.
        """
        if settingName in ('Copyright','Rights'): return self.rightsStatement
        if settingName == 'Description': return self.description
        if settingName == 'Comments': # Everything that a reader might want to know
            return ' '.join( text if text[-1] in '.!?' else f'{text}.' for text in (self.description,self.rightsStatement) if text )
        if settingName == 'RightToLeft': return { 'RTL':'true', 'LTR':'false' }.get( self.scriptDirection, '' )
        if settingName == 'Language': return self.shortLanguageCode
        if settingName == 'ISOLanguageCode': return self.languageCode
        if settingName == 'LanguageName': return self.languageName
        if settingName == 'Version': return self.version
        if settingName == 'Source': return next( (source.title for source in self.sources if source.role=='source' and source.title), '' )
        if settingName in ('Author','Creator','Publisher'):
            people = self.getContributors( settingName.lower() )
            if not people and settingName == 'Author': people = self.getContributors( 'translator' )
            return '; '.join( people )
        raise ValueError( f"BibleMetadata.getSetting: Unknown setting name {settingName!r}" )
    # end of BibleMetadata.getSetting

    def getContributors( self, role:str ) -> list[str]:
        """ e.g., getContributors( 'publisher' ) """
        return [contributor.value for contributor in self.contributors if contributor.role==role]

    def toDict( self ) -> dict[str,list[dict[str,str]]]:
        """ Only has what we know, e.g., for a JSON file """
        def tidy( item ) -> dict[str,str]:
            itemDict = item._asdict() if isinstance( item, MetadataValue ) else asdict( item )
            return { key:value for key,value in itemDict.items() if value }
        return { f.name:[tidy( item ) for item in getattr( self, f.name )] for f in fields( self ) if getattr( self, f.name ) }

    def __str__( self ) -> str:
        lines = []
        for f in fields( self ):
            for item in getattr( self, f.name ):
                value = item.value if isinstance( item, MetadataValue ) else ' '.join( text for text in (item.title,item.identifier,item.version) if text )
                details = ', '.join( text for text in (item.role,item.language) if text )
                lines.append( f"{f.name}: {value}{f' ({details})' if details else ''} [{item.origin}]" )
        return '\n'.join( lines )
# end of class BibleMetadata


# What we know about field names (after removing any case and punctuation), which works for most of the formats
#   The values are the names of the lists above, and the role
KNOWN_FIELDS:dict[str,tuple[str,str]] = {
    'fullname':('names',''), 'title':('names',''), 'worktitle':('names',''), 'workname':('names',''), 'name':('names',''), 'biblename':('names',''),
        'longname':('names',''), 'translation':('names',''), 'projectname':('names','project'), 'shortname':('names','short'), 'shorttitle':('names','short'),
        'bibleshortname':('names','short'),
    'abbreviation':('abbreviations',''), 'workabbreviation':('abbreviations',''), 'abbr':('abbreviations',''),
    'description':('descriptions',''), 'workdescription':('descriptions',''), 'detailedinfo':('descriptions','comments'), 'comments':('descriptions','comments'), 'about':('descriptions','comments'),
        'note':('descriptions','comments'), 'information':('descriptions','comments'),
    'version':('versions',''), 'revision':('versions','revision'),
    'language':('language',''), 'languagename':('languageNames',''), 'lang':('language',''), 'lgid':('language',''),
        'isolanguagecode':('languageCodes',''), 'languageisocode':('languageCodes',''), 'languagecode':('languageCodes',''), 'languageiso6392b':('languageCodes',''),
    'script':('scripts',''),
    'righttoleft':('rightToLeft',''), 'lefttoright':('leftToRight',''), 'r2l':('rightToLeft',''), 'direction':('scriptDirections',''), 'scriptdirection':('scriptDirections',''),
    'versification':('versifications',''), 'versificationsystem':('versifications',''),
    'copyrightnotice':('rights',''), 'copyright':('rights',''), 'copyrightlong':('rights',''), 'copyrightshort':('rights','short'), 'rights':('rights',''),
    'licence':('licences',''), 'license':('licences',''),
    'creator':('contributors','creator'), 'author':('contributors','author'), 'translator':('contributors','translator'), 'editor':('contributors','editor'),
        'publisher':('contributors','publisher'), 'contributor':('contributors','contributor'), 'contributors':('contributors','contributor'),
    'date':('dates',''), 'publishdate':('dates','published'), 'yearlong':('dates','published'), 'yearshort':('dates','published'), 'year':('dates','published'),
        'copyrightdate':('dates','copyright'), 'versiondate':('dates','version'), 'creationdate':('dates','created'),
    'identifier':('identifiers',''), 'guid':('identifiers','GUID'), 'paratextregistryid':('identifiers','Paratext registry'), 'url':('identifiers','URL'),
    'source':('sources',''),
    }

# These are only used in the header of OSIS files, where the roles use the MARC codes
MARC_ROLES = { 'aut':'author', 'edt':'editor', 'trl':'translator', 'pbl':'publisher', 'cre':'creator', 'ctb':'contributor', 'own':'owner', 'cph':'rights holder',
                'ill':'illustrator', 'com':'compiler', 'mrk':'markup editor', 'enc':'encoder', 'spn':'sponsor', 'bkp':'producer', 'aqt':'author of quotations',
                'fnd':'funder', 'prg':'programmer', 'prt':'printer', 'rev':'reviewer', 'red':'redactor', 'res':'researcher', 'tyg':'typographer', 'trc':'transcriber' }

LANGUAGE_CODE_REGEX = re.compile( r'[a-z]{2,3}(?:-[A-Za-z0-9]+)*' )
FALSE_VALUES = ('','0','false','no','f','n','none')
PLACEHOLDER_VALUES = ('none','not available','unknown','n/a')


class _MetadataCollector:
    """
    Fills in a BibleMetadata record, starting with the best sources.
    """
    def __init__( self ) -> None:
        self.record = BibleMetadata()


    def add( self, listName:str, value:Any, origin:str, role:str='', language:str='' ) -> None:
        """
        Add a value if it's not empty, and we didn't already have it.
        """
        if isinstance( value, dict ): # The same information in several languages
            for valueLanguage,text in value.items(): self.add( listName, text, origin, role, valueLanguage )
            return
        if isinstance( value, (list,tuple) ):
            for item in value: self.add( listName, item, origin, role, language )
            return
        if value is None or isinstance( value, bool ) and listName not in ('rightToLeft','leftToRight'): return
        value = str( value ).strip()
        if not value or value.lower() in PLACEHOLDER_VALUES: return

        if listName in ('rightToLeft','leftToRight'):
            isTrue = value.lower() not in FALSE_VALUES
            listName, value = 'scriptDirections', 'RTL' if isTrue == (listName=='rightToLeft') else 'LTR'
        elif listName == 'scriptDirections':
            lowerValue = value.lower()
            if lowerValue in ('rtl','rtol','right-to-left','r'): value = 'RTL'
            elif lowerValue in ('ltr','ltor','left-to-right','l'): value = 'LTR'
            else: return
        elif listName in ('language','languageCodes'):
            code = value.strip( ':' ).split( ':' )[0] # Paratext has things like en:::
            if listName == 'languageCodes' or LANGUAGE_CODE_REGEX.fullmatch( code ): listName, value = 'languageCodes', code
            else: listName = 'languageNames'
            if not value: return
        elif listName == 'sources':
            if not any( source.title==value for source in self.record.sources ): self.record.sources.append( SourceWork( title=value, origin=origin ) )
            return

        elif listName == 'descriptions' and any( name.value==value for name in self.record.names ): return # It doesn't tell us anything more

        values = getattr( self.record, listName )
        rolesMatter = listName in ('contributors','dates') # The same person can have more than one role
        if not any( other.value==value and (other.role==role or not rolesMatter) for other in values ):
            values.append( MetadataValue( value, origin, role, language ) )
    # end of _MetadataCollector.add


    def addKnownFields( self, supplied:dict[str,Any], origin:str, exceptFor:tuple[str,...]=() ) -> None:
        """
        Add the fields that have names which we know.
        """
        found = []
        for fieldName,value in supplied.items():
            simpleName = re.sub( r'[^a-z0-9]', '', str( fieldName ).lower() )
            if simpleName in KNOWN_FIELDS and simpleName not in exceptFor and not isinstance( value, dict ):
                found.append( (simpleName,fieldName,value) )
        # Use the order from our own table, so that the best names, etc., come first
        order = { simpleName:n for n,simpleName in enumerate( KNOWN_FIELDS ) }
        for simpleName,fieldName,value in sorted( found, key=lambda item: order[item[0]] ):
            listName, role = KNOWN_FIELDS[simpleName]
            self.add( listName, value, f'{origin}: {fieldName}', role )
    # end of _MetadataCollector.addKnownFields


    def addDBL( self, supplied:dict[str,Any], sourceName:str='DBL' ) -> None:
        """ From the metadata.xml file of a Digital Bible Library bundle """
        identification = supplied.get( 'identification' ) or {}
        def origin( name:str ) -> str: return f'{sourceName}: {name}'
        for fieldName,listName,role in ( ('name','names',''), ('nameLocal','names','local'), ('abbreviation','abbreviations',''), ('abbreviationLocal','abbreviations','local'),
                                        ('description','descriptions',''), ('descriptionLocal','descriptions','local'), ('dateCompleted','dates','completed') ):
            self.add( listName, identification.get( fieldName ), origin( fieldName ), role )
        language = supplied.get( 'language' ) or {}
        for fieldName,listName,role in ( ('iso','languageCodes',''), ('name','languageNames',''), ('nameLocal','languageNames','local'),
                                        ('scriptCode','scripts',''), ('script','scripts',''), ('scriptDirection','scriptDirections','') ):
            self.add( listName, language.get( fieldName ), origin( f'language {fieldName}' ), role )
        for agencyName,agencies in (supplied.get( 'agencies' ) or {}).items():
            if agencyName in ('RightsHolders','Contributors'):
                for agency in agencies.values():
                    role = 'rights holder'
                    if agencyName == 'Contributors': # e.g., content, publication, management, finance, and qa are true or false
                        role = ', '.join( key for key,value in agency.items() if value=='true' ) or 'contributor'
                    self.add( 'contributors', agency.get( 'name' ), origin( agencyName ), role )
            elif agencyName == 'rightsAdmin': self.add( 'contributors', agencies.get( 'name' ), origin( agencyName ), 'rights administrator' )
            else: self.add( 'contributors', agencies, origin( agencyName ), 'partner' if agencyName=='etenPartner' else agencyName )
        for fieldName,text in (supplied.get( 'copyright' ) or {}).items():
            self.add( 'rights', text, origin( fieldName ), 'html' if fieldName.endswith( '-xhtml' ) else '' )
        archiveStatus = supplied.get( 'archiveStatus' ) or {}
        for fieldName,role in ( ('dateArchived','archived'), ('dateUpdated','modified') ): self.add( 'dates', archiveStatus.get( fieldName ), origin( fieldName ), role )
        licence = supplied.get( 'License' ) or {}
        self.add( 'licences', licence.get( 'Id' ), origin( 'licence id' ) )
        for fieldName,role in ( ('dateLicense','licensed'), ('dateLicenseExpiry','licence expires') ): self.add( 'dates', licence.get( fieldName ), origin( fieldName ), role )
        self.add( 'contributors', (supplied.get( 'contact' ) or {}).get( 'rightsHolder' ), origin( 'contact' ), 'rights holder' )
        self.add( 'identifiers', (supplied.get( 'DBLMetadata' ) or {}).get( 'id' ), origin( 'DBLMetadata id' ), 'DBL' )
        for systemId in supplied.get( 'systemIds' ) or ():
            self.add( 'identifiers', systemId.get( 'id' ), origin( 'systemId' ), systemId.get( 'Type', '' ) )
    # end of _MetadataCollector.addDBL


    def addHaiola( self, supplied:dict[str,Any] ) -> None:
        """
        From the files that come with Bibles from eBible.org.

        The information in these files is about the website's edition,
            so it's only used for whatever we didn't already find out from the user or from the Bible itself.
        """
        page = supplied.get( 'CopyrightPage' ) or {}
        extras = _MetadataCollector()
        def origin( name:str ) -> str: return f'eBible.org: {name}'
        extras.add( 'names', page.get( 'Title' ), origin( 'Title' ) )
        extras.add( 'descriptions', page.get( 'Descriptions' ), origin( 'Descriptions' ) )
        extras.add( 'languageCodes', page.get( 'ISOLanguageCode' ), origin( 'ISOLanguageCode' ) )
        extras.add( 'languageNames', page.get( 'EnglishLanguageName' ), origin( 'EnglishLanguageName' ) )
        extras.add( 'languageNames', page.get( 'LanguageName' ), origin( 'LanguageName' ), 'local' if 'EnglishLanguageName' in page else '' )
        extras.add( 'rights', page.get( 'Copyright' ), origin( 'Copyright' ) )
        if (licenceLink := page.get( 'Licence' )): extras.add( 'licences', f'{getCreativeCommonsName( licenceLink )} ({licenceLink})', origin( 'Licence' ) )
        extras.add( 'contributors', page.get( 'Translators' ), origin( 'Translators' ), 'translator' )
        extras.add( 'contributors', [name for name in page.get( 'Contributors' ) or () if name.lower()!='public domain'], origin( 'Contributors' ), 'contributor' )
        extras.add( 'dates', page.get( 'Date' ), origin( 'Date' ), 'modified' )
        extras.add( 'identifiers', page.get( 'eBibleID' ), origin( 'eBibleID' ), 'eBible.org' )
        self.fillGaps( extras.record )

        if (DBLMetadata := supplied.get( 'DBLMetadata' )):
            extras = _MetadataCollector()
            extras.addDBL( DBLMetadata, 'eBible.org metadata' )
            self.fillGaps( extras.record )

        parameters, additional = supplied.get( 'Parameters' ) or {}, supplied.get( 'Additional' ) or {}
        extras = _MetadataCollector()
        def origin( name:str ) -> str: return f'Haiola: {name}'
        for fieldName,listName,role in ( ('title','names',''), ('description','descriptions',''), ('iso','languageCodes',''), ('langName','languageNames','local'), ('textDir','scriptDirections',''),
                                        ('rights','rights',''), ('creator','contributors','creator'), ('contributor','contributors','contributor'), ('publisher','contributors','publisher'),
                                        ('date','dates','modified'), ('identifier','identifiers','') ):
            extras.add( listName, parameters.get( fieldName ), origin( fieldName ), role )
        extras.add( 'rights', additional.get( 'copyright' ), origin( 'copyright' ) )
        self.fillGaps( extras.record )
    # end of _MetadataCollector.addHaiola


    def fillGaps( self, otherRecord:BibleMetadata ) -> None:
        """
        Use the other record for any kinds of information that we don't have any of yet.
        """
        alreadyHaveRights = bool( self.record.rights or self.record.licences ) # These belong together
        for f in fields( self.record ):
            values = getattr( self.record, f.name )
            if not ( alreadyHaveRights if f.name in ('rights','licences') else values ): values.extend( getattr( otherRecord, f.name ) )
    # end of _MetadataCollector.fillGaps


    def addScriptureBurrito( self, supplied:dict[str,Any] ) -> None:
        """ From a metadata.json file """
        def origin( name:str ) -> str: return f'SB: {name}'
        def localized( value:Any ) -> Any:
            if not isinstance( value, dict ): return value
            return dict( sorted( value.items(), key=lambda item: item[0]!=locale ) ) # Put the default language first
        meta = supplied.get( 'meta' ) or {}
        locale = meta.get( 'defaultLocale', meta.get( 'defaultLanguage', 'en' ) )
        identification = supplied.get( 'identification' ) or {}
        for fieldName,listName in ( ('name','names'), ('abbreviation','abbreviations'), ('description','descriptions') ):
            self.add( listName, localized( identification.get( fieldName ) ), origin( fieldName ) )
        for role in ('primary','upstream'):
            for authority,ids in (identification.get( role ) or {}).items():
                if isinstance( ids, dict ):
                    for identifier,details in ids.items():
                        self.add( 'identifiers', identifier, origin( f'{role} identification' ), authority )
                        if isinstance( details, dict ): self.add( 'versions', details.get( 'revision' ), origin( f'{role} revision' ), 'revision' )
        self.add( 'dates', meta.get( 'dateCreated' ), origin( 'dateCreated' ), 'metadata' )
        for language in supplied.get( 'languages' ) or ():
            self.add( 'languageCodes', language.get( 'tag', language.get( 'bcp47' ) ), origin( 'language' ) )
            self.add( 'languageNames', localized( language.get( 'name' ) ), origin( 'language' ) )
            self.add( 'scriptDirections', language.get( 'scriptDirection' ), origin( 'language' ) )
        for agency in supplied.get( 'agencies' ) or ():
            name = localized( agency.get( 'name' ) )
            if isinstance( name, dict ): name = next( iter( name.values() ), None )
            for role in agency.get( 'roles' ) or ('contributor',):
                self.add( 'contributors', name, origin( 'agencies' ), { 'rightsHolder':'rights holder', 'rightsAdmin':'rights administrator' }.get( role, role ) )
        copyrightDict = supplied.get( 'copyright' ) or {}
        if copyrightDict.get( 'publicDomain' ): self.add( 'rights', 'Public Domain', origin( 'publicDomain' ) )
        self.add( 'rights', localized( copyrightDict.get( 'fullStatementPlain' ) ), origin( 'fullStatementPlain' ) )
        self.add( 'rights', localized( copyrightDict.get( 'fullStatementRich' ) ), origin( 'fullStatementRich' ), 'html' )
        for statement in copyrightDict.get( 'shortStatements' ) or ():
            self.add( 'rights', statement.get( 'statement' ), origin( 'shortStatements' ), 'short', statement.get( 'lang', '' ) )
        for licence in copyrightDict.get( 'licenses' ) or ():
            self.add( 'licences', licence.get( 'url' ) or licence.get( 'ingredient' ), origin( 'licenses' ) )
        for relationship in supplied.get( 'relationships' ) or ():
            isSource = relationship.get( 'relationType' ) == 'source'
            self.record.sources.append( SourceWork( identifier=str( relationship.get( 'id', '' ) ), version=str( relationship.get( 'revision', '' ) ),
                                                    role='source' if isSource else 'related', origin=origin( 'relationships' ) ) )
    # end of _MetadataCollector.addScriptureBurrito


    def addManifest( self, manifest:dict[str,Any] ) -> None:
        """ From the manifest.yaml file of an unfoldingWord (Door43) resource container """
        core = manifest.get( 'dublin_core' ) or {}
        def origin( name:str ) -> str: return f'uW: {name}'
        self.add( 'names', core.get( 'title' ), origin( 'title' ) )
        self.add( 'abbreviations', str( core.get( 'identifier' ) or '' ).upper(), origin( 'identifier' ) )
        self.add( 'descriptions', core.get( 'description' ), origin( 'description' ) )
        self.add( 'versions', core.get( 'version' ), origin( 'version' ) )
        language = core.get( 'language' ) or {}
        self.add( 'languageCodes', language.get( 'identifier' ), origin( 'language' ) )
        self.add( 'languageNames', language.get( 'title' ), origin( 'language' ) )
        self.add( 'scriptDirections', language.get( 'direction' ), origin( 'language' ) )
        for project in manifest.get( 'projects' ) or (): self.add( 'versifications', project.get( 'versification' ), origin( 'projects' ) )
        self.add( 'licences', core.get( 'rights' ), origin( 'rights' ) )
        for role in ('creator','publisher','contributor'): self.add( 'contributors', core.get( role ), origin( role ), role )
        for fieldName,role in ( ('issued','published'), ('modified','modified') ): self.add( 'dates', core.get( fieldName ), origin( fieldName ), role )
        for source in core.get( 'source' ) or ():
            self.record.sources.append( SourceWork( identifier=str( source.get( 'identifier', '' ) ), language=str( source.get( 'language', '' ) ),
                                                    version=str( source.get( 'version', '' ) ), origin=origin( 'source' ) ) )
        for relation in core.get( 'relation' ) or ():
            languageCode, _slash, identifier = str( relation ).partition( '/' ) # e.g., hbo/uhb?v=3.0.0
            identifier, _query, version = identifier.partition( '?v=' )
            self.record.sources.append( SourceWork( identifier=identifier, language=languageCode, version=version, role='related', origin=origin( 'relation' ) ) )
    # end of _MetadataCollector.addManifest


    def addSword( self, supplied:dict[str,Any] ) -> None:
        """
        From the .conf file of a Sword module.

        Many of the fields can also have a translation, e.g., Description_fr.
        """
        for fieldName,listName,role in ( ('Description','names',''), ('Name','abbreviations',''), ('Abbreviation','abbreviations',''), ('About','descriptions',''),
                                        ('DistributionNotes','descriptions','comments'), ('CopyrightNotes','descriptions','comments'),
                                        ('Lang','languageCodes',''), ('Direction','scriptDirections',''), ('Version','versions',''), ('Versification','versifications',''),
                                        ('Copyright','rights',''), ('ShortCopyright','rights','short'), ('DistributionLicense','licences',''),
                                        ('CopyrightHolder','contributors','rights holder'), ('CopyrightDate','dates','copyright'), ('SwordVersionDate','dates','version'),
                                        ('TextSource','sources','') ):
            for name,value in sorted( supplied.items(), key=lambda item: '_' in item[0] ): # Put the translations last
                baseName, _underline, language = name.partition( '_' )
                if baseName != fieldName or not isinstance( value, (str,list) ): continue
                for text in [value] if isinstance( value, str ) else value: # These are RTF (but only \\par and \\qc are common)
                    self.add( listName, ' '.join( re.sub( r'\\(?:pard|par|qc)\b', ' ', str( text ) ).split() ), f'Sword: {name}', role, language )
    # end of _MetadataCollector.addSword


    def addOSISHeader( self, headerFields:list[dict[str,Any]] ) -> None:
        """ From all of the fields in the header of an OSIS file (where the work which is this Bible comes first) """
        bibleWork = next( (headerField['work'] for headerField in headerFields if headerField['work']), '' )
        otherWorks:dict[str,dict[str,str]] = {}
        for headerField in headerFields:
            tag, text, attributes = headerField['tag'], headerField['text'], headerField['attributes']
            origin, kind = f'OSIS: {tag}', attributes.get( 'type', '' ).removeprefix( 'x-' )
            if tag == 'osisText': self.add( 'languageCodes', attributes.get( 'xml:lang', attributes.get( 'lang' ) ), origin )
            elif not headerField['work']:
                if tag == 'revisionDesc': self.add( 'descriptions', text, origin, 'revision history' )
            elif headerField['work'] != bibleWork: otherWorks.setdefault( headerField['work'], {} ).setdefault( tag, text )
            elif tag == 'title': self.add( 'names', text, origin, { 'sub':'subtitle' }.get( kind, kind if kind!='main' else '' ) )
            elif tag in ('creator','contributor','publisher'):
                role = attributes.get( 'role', '' )
                self.add( 'contributors', text, origin, MARC_ROLES.get( role, role or tag ) )
            elif tag == 'date': self.add( 'dates', text, origin, { 'eversion':'electronic version' }.get( event := attributes.get( 'event', kind ), event ) )
            elif tag == 'identifier': self.add( 'identifiers', text, origin, kind )
            elif tag == 'refSystem':
                if text.startswith( 'Bible.' ): self.add( 'versifications', text.removeprefix( 'Bible.' ), origin )
            elif tag == 'description': self.add( 'descriptions', text, origin, kind )
            elif tag == 'rights': self.add( 'rights', text, origin, kind )
            elif tag in ('language','version','source'): self.add( *{ 'language':('language',text), 'version':('versions',text), 'source':('sources',text) }[tag], origin )
        for name,work in otherWorks.items():
            self.record.sources.append( SourceWork( title=work.get( 'title', '' ), identifier=name, language=work.get( 'language', '' ), version=work.get( 'version', '' ),
                                                    role='related', origin='OSIS: work' ) )
    # end of _MetadataCollector.addOSISHeader
# end of class _MetadataCollector


def _getTextDirection( bible ) -> str:
    """
    Returns RTL or LTR from the letters in the first few verses, or an empty string if there aren't any books loaded.
    """
    counts = { 'RTL':0, 'LTR':0 }
    for bookObject in bible.books.values():
        for entry in getattr( bookObject, '_processedLines', () ):
            if entry.getMarker() != 'v~': continue
            for char in entry.getCleanText():
                direction = unicodedata.bidirectional( char )
                if direction in ('R','AL'): counts['RTL'] += 1
                elif direction == 'L': counts['LTR'] += 1
            if sum( counts.values() ) > 500: break
        if any( counts.values() ): return max( counts, key=lambda key: counts[key] )
    return ''
# end of BibleMetadata._getTextDirection


def loadManifest( folder ) -> dict[str,Any]:
    """
    Bibles from unfoldingWord are ordinary USFM files, but they have a manifest.yaml file with them.

    Returns an empty dictionary if there isn't one (or it's some other kind of manifest).
    """
    if not folder: return {}
    manifestFilepath = Path( folder, MANIFEST_FILENAME )
    if not manifestFilepath.is_file(): return {}
    import yaml
    try: manifest = yaml.safe_load( manifestFilepath.read_text( encoding='utf-8' ) )
    except (OSError,UnicodeError,yaml.YAMLError) as err:
        logging.error( f"BibleMetadata: Unable to use {manifestFilepath}: {err}" )
        return {}
    return manifest if isinstance( manifest, dict ) and isinstance( manifest.get( 'dublin_core' ), dict ) else {}
# end of BibleMetadata.loadManifest


def makeBibleMetadata( bible ) -> BibleMetadata:
    """
    Make a record from everything that the importer found out about this Bible.

    Any information that the user supplied in a separate file comes first,
        then what's in the Bible files themselves,
        then what's in any files that came with it from eBible.org.
    """
    fnPrint( DEBUGGING_THIS_MODULE, "makeBibleMetadata( … )" )
    collector = _MetadataCollector()
    supplied = bible.suppliedMetadata or {}
    collector.add( 'versifications', bible.getVersificationSystemName(), 'BOS: versification' )

    if 'File' in supplied: collector.addKnownFields( supplied['File'], 'File' )
    for metadataType,information in supplied.items():
        if metadataType in ('File','Project','SBXML','OSISOtherWorks','Haiola','UnboundVersification') or not isinstance( information, dict ): continue
        if metadataType == 'DBL': collector.addDBL( information )
        elif metadataType == 'SB': collector.addScriptureBurrito( information )
        elif metadataType == 'uW': collector.addManifest( information.get( 'Manifest' ) or {} )
        elif metadataType in ('PTX7','PTX8'):
            collector.addKnownFields( information.get( 'SSF' if metadataType=='PTX7' else 'Settings' ) or {}, metadataType )
            for languageDict in (information.get( 'Languages' ) or {}).values(): # From any LDML files
                try: collector.add( 'scriptDirections', languageDict['layout']['orientation']['characterOrder'], f'{metadataType}: LDML' )
                except (KeyError,TypeError): pass # Not every file has it
        elif metadataType == 'Sword': collector.addSword( information )
        elif metadataType == 'OSISHeader': collector.addOSISHeader( information.get( 'Fields' ) or [] )
        elif metadataType == 'OSIS':
            if 'OSISHeader' not in supplied: collector.addKnownFields( information, 'OSIS' )
        elif metadataType in ('MyBible','theWord'): # Their description is the name
            description = information.get( 'description' )
            collector.add( 'names', description, f'{metadataType}: description' )
            if str( information.get( 'russian_numbering' ) ).lower() == 'true': collector.add( 'versifications', 'Russian', 'MyBible: russian_numbering' )
            collector.addKnownFields( information, metadataType, ('description',) )
        elif metadataType in ('MySword','e-Sword-Bible','e-Sword-Commentary'): # Same here
            collector.add( 'names', information.get( 'Description' ), f'{metadataType}: Description' )
            collector.addKnownFields( information, metadataType, ('description',) )
        else: collector.addKnownFields( information, metadataType )
    if 'uW' not in supplied: collector.addManifest( loadManifest( getattr( bible, 'sourceFolder', None ) ) ) # The USFM importer has already saved it
    if 'Project' in supplied: collector.add( 'names', supplied['Project'].get( 'ProjectName' ), 'Project: ProjectName', 'project' )

    # Zefania and Haggai have these as attributes of the Bible itself
    if bible.objectTypeString in ('Zefania','Haggai'):
        collector.addKnownFields( { name:value for name in ('title','creator','description','publisher','contributors','date','identifier','source','language','rights','version')
                                        if isinstance( value := getattr( bible, name, None ), str ) }, bible.objectTypeString )
    # Some importers put information straight into here
    collector.addKnownFields( bible.settingsDict, 'settings' )
    collector.addHaiola( supplied.get( 'Haiola' ) or {} ) # Only for what we still don't know

    # The importers can also set these, but they might just come from the name of the file or folder
    collector.add( 'names', bible.name, 'BOS: name' )
    collector.add( 'abbreviations', bible.abbreviation, 'BOS: abbreviation' )
    if not collector.record.scriptDirections: collector.add( 'scriptDirections', _getTextDirection( bible ), 'BOS: text' )
    return collector.record
# end of BibleMetadata.makeBibleMetadata



def briefDemo() -> None:
    """
    Main program to handle command line parameters and then run what they want.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    from BibleOrgSys.Formats.USFMBible import USFMBible
    testBible = USFMBible( BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFMTest1/' ), 'USFM Test' )
    testBible.load()
    vPrint( 'Quiet', DEBUGGING_THIS_MODULE, testBible.getMetadata() )
# end of BibleMetadata.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    briefDemo()
# end of BibleMetadata.fullDemo

if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic Bible Organisational System (BOS) set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of BibleMetadata.py
