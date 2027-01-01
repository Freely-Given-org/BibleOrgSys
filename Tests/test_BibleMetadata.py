#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Test the standard record of the information about a Bible, which should be the same no matter which format it came from.
"""
from copy import deepcopy
from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.append( str( Path( __file__ ).resolve().parent.parent ) )
from BibleOrgSys.Bible import Bible
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.ZefaniaXMLBible import ZefaniaXMLBible


OSIS = '''<?xml version="1.0" encoding="UTF-8"?>
<osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace"><osisText osisIDWork="Main" osisRefWork="Bible" xml:lang="he">
<header><revisionDesc resp="x"><date>2020.01.02</date><p>First release</p></revisionDesc>
<work osisWork="Lexicon"><title>A Lexicon</title><language type="IETF">en</language></work>
<work osisWork="Main"><title>Main Title</title><title type="sub">Other Title</title><contributor role="edt">Person One</contributor>
<contributor role="trl">Person Two</contributor><creator role="aut">Person One</creator><date event="original">2019-12-31</date><publisher>A &amp; B</publisher>
<identifier type="URL">https://x.org</identifier><rights type="x-copyright">Some rights</rights><refSystem>Bible.MT</refSystem></work></header>
<div type="book" osisID="Gen"><chapter osisID="Gen.1"><p><verse osisID="Gen.1.1">בראשית ברא אלהים</verse></p></chapter></div></osisText></osis>'''

ZEFANIA = '''<?xml version="1.0" encoding="UTF-8"?>
<XMLBIBLE biblename="Short Name" type="x-bible"><INFORMATION><title>Zef Title</title><creator>Some Creator</creator><publisher>Zef Publisher</publisher>
<date>2009-01-22</date><identifier>ZT</identifier><language>GER</language><rights>Free</rights></INFORMATION>
<BIBLEBOOK bnumber="1" bname="Genesis" bsname="Gen"><CHAPTER cnumber="1"><VERS vnumber="1">Am Anfang</VERS></CHAPTER></BIBLEBOOK></XMLBIBLE>'''

MANIFEST = '''dublin_core:
  contributor: ['Person One', 'Person Two']
  creator: 'Some Group'
  identifier: 'abc'
  issued: 2026-12-08
  language: {direction: 'rtl', identifier: 'ar', title: 'Arabic'}
  publisher: 'Some Group'
  relation: ['en/tw', 'hbo/uhb?v=3.0.0']
  rights: 'CC BY-SA 4.0'
  source: [{identifier: 'asv', language: 'en', version: '1901'}]
  title: 'A Bible'
  version: '93'
projects: [{identifier: 'gen', versification: 'ufw', path: './01-GEN.usfm'}, {identifier: 'exo', versification: 'ufw', path: './02-EXO.usfm'}]
'''


def valuesOf( values ) -> list[tuple[str,str]]: return [(item.value,item.role) for item in values]


class BibleMetadataTestCase( unittest.TestCase ):
    def makeFolder( self, **files:str ) -> Path:
        temporary = tempfile.TemporaryDirectory(); self.addCleanup( temporary.cleanup )
        for name,text in files.items(): Path( temporary.name, name.replace( '__', '.' ) ).write_text( text, encoding='utf-8' )
        return Path( temporary.name )

    def test_replacingSettings( self ) -> None:
        """ There's only a warning if the value changes, or if the names only differ by case. """
        bible = Bible()
        bible.settingsDict = { 'Abbreviation':'AVD', 'language':'Arabic' }
        with self.assertNoLogs( level='WARNING' ): bible._saveSetting( 'Abbreviation', 'AVD', 'File' )
        with self.assertLogs( level='WARNING' ) as logs:
            bible._saveSetting( 'Abbreviation', 'ABC', 'File' )
            bible._saveSetting( 'Language', 'Urdu', 'File' )
        self.assertEqual( [record.getMessage() for record in logs.records],
            ["About to replace Abbreviation='AVD' from File metadata file with 'ABC'",
             "About to copy Language='Urdu' from File metadata file even though already have 'language' (different case)='Arabic'"] )
        self.assertEqual( bible.settingsDict, { 'Abbreviation':'ABC', 'language':'Arabic', 'Language':'Urdu' } )

    def makeRecord( self, supplied:dict, *, settings:dict|None=None ):
        bible = Bible()
        bible.objectNameString, bible.objectTypeString = 'Test Bible object', 'Test'
        bible.name = bible.abbreviation = None
        bible.suppliedMetadata, bible.settingsDict = supplied, settings or {}
        original = deepcopy( supplied )
        record = bible.getMetadata()
        self.assertEqual( bible.suppliedMetadata, original ) # The raw information isn't changed
        json.dumps( record.toDict() ) # It's all just strings
        return record

    def test_OSIS( self ) -> None:
        bible = OSISXMLBible( self.makeFolder( Test__xml=OSIS ), 'Test' ); bible.load()
        record = bible.getMetadata()
        self.assertEqual( valuesOf( record.names )[:2], [('Main Title',''),('Other Title','subtitle')] )
        self.assertEqual( valuesOf( record.contributors ), [('Person One','editor'),('Person Two','translator'),('Person One','author'),('A & B','publisher')] )
        self.assertEqual( record.contributors[0].origin, 'OSIS: contributor' )
        self.assertEqual( valuesOf( record.dates ), [('2019-12-31','original')] )
        self.assertEqual( valuesOf( record.identifiers ), [('https://x.org','URL')] )
        self.assertEqual( (record.languageCode,record.scriptDirection), ('he','RTL') )
        self.assertIn( ('MT',''), valuesOf( record.versifications ) )
        self.assertEqual( [(source.title,source.identifier,source.language,source.role) for source in record.sources], [('A Lexicon','Lexicon','en','related')] )
        self.assertIn( ('2020.01.02 First release','revision history'), valuesOf( record.descriptions ) )
        self.assertEqual( bible.getSetting( 'Title' ), 'Other Title' ) # That hasn't changed

    def test_Zefania( self ) -> None:
        folder = self.makeFolder( Test__xml=ZEFANIA )
        bible = ZefaniaXMLBible( folder, 'Test.xml' ); bible.load()
        record = bible.getMetadata()
        self.assertEqual( record.name, 'Zef Title' )
        self.assertEqual( valuesOf( record.contributors ), [('Some Creator','creator'),('Zef Publisher','publisher')] )
        self.assertEqual( (record.languageNames[0].value,record.scriptDirection,record.rights[0].value), ('GER','LTR','Free') )

    def test_unfoldingWord_manifest_beside_USFM_files( self ) -> None:
        folder = self.makeFolder( manifest__yaml=MANIFEST, **{ '01-GEN__usfm':'\\id GEN\n\\h Genesis\n\\mt1 Genesis\n\\c 1\n\\p\n\\v 1 In the beginning\n' } )
        bible = USFMBible( folder, 'Test' ); bible.preload(); bible.loadBooks()
        record = bible.getMetadata()
        self.assertEqual( (record.name,record.abbreviation,record.version,record.languageCode,record.languageName,record.scriptDirection), ('A Bible','ABC','93','ar','Arabic','RTL') )
        self.assertEqual( record.getContributors( 'contributor' ), ['Person One','Person Two'] )
        self.assertEqual( record.getContributors( 'publisher' ), ['Some Group'] )
        self.assertEqual( valuesOf( record.dates ), [('2026-12-08','published')] )
        self.assertEqual( [licence.value for licence in record.licences], ['CC BY-SA 4.0'] )
        self.assertEqual( [(source.identifier,source.language,source.version,source.role) for source in record.sources],
                            [('asv','en','1901','source'),('tw','en','','related'),('uhb','hbo','3.0.0','related')] )
        self.assertEqual( list( bible.suppliedMetadata ), ['uW'] ) # All of the manifest is saved with the Bible
        self.assertEqual( bible.suppliedMetadata['uW']['Manifest']['dublin_core']['identifier'], 'abc' )
        self.assertEqual( (bible.name,bible.settingsDict), ('Test',{}) ) # So nothing else is affected

    def test_DBL( self ) -> None:
        record = self.makeRecord( { 'DBL':{ 'identification':{ 'name':'English Name', 'nameLocal':'Local Name', 'abbreviation':'ABC', 'dateCompleted':'2004-01-01' },
            'language':{ 'iso':'msy', 'name':'Aruamu', 'script':'Latin', 'scriptCode':'Latn', 'scriptDirection':'LTR' },
            'agencies':{ 'RightsHolders':{ '1':{ 'uid':'1', 'name':'Holder' } }, 'Contributors':{ '1':{ 'uid':'1', 'name':'Helper', 'content':'true', 'qa':'false', 'publication':'true' } }, 'publisher':['Pub',None] },
            'copyright':{ 'statement-plain':'© 2004' }, 'systemIds':[{ 'Type':'tms', 'id':'123' }] } } )
        self.assertEqual( valuesOf( record.names ), [('English Name',''),('Local Name','local')] )
        self.assertEqual( (record.languageCode,record.script,record.scriptDirection), ('msy','Latn','LTR') )
        self.assertEqual( valuesOf( record.contributors ), [('Holder','rights holder'),('Helper','content, publication'),('Pub','publisher')] )
        self.assertEqual( valuesOf( record.identifiers ), [('123','tms')] )
        self.assertEqual( str( record.rights[0] ), '© 2004' )

    def test_Scripture_Burrito( self ) -> None:
        record = self.makeRecord( { 'SB':{ 'meta':{ 'defaultLocale':'fr', 'dateCreated':'2020-06-22' }, 'identification':{ 'name':{ 'en':'Name', 'fr':'Nom' }, 'primary':{ 'dbl':{ 'abc':{ 'revision':'6' } } } },
            'languages':[{ 'tag':'fr', 'name':{ 'en':'French' }, 'scriptDirection':'ltr' }], 'agencies':[{ 'id':'x', 'name':{ 'en':'Agency' }, 'roles':['rightsHolder','publication'] }],
            'copyright':{ 'shortStatements':[{ 'statement':'© Us', 'lang':'en' }], 'licenses':[{ 'url':'https://x.org/licence' }] },
            'relationships':[{ 'relationType':'source', 'flavor':'textTranslation', 'id':'dbl::123', 'revision':'2' }], 'ingredients':{} } } )
        self.assertEqual( [(name.value,name.language) for name in record.names], [('Nom','fr'),('Name','en')] )
        self.assertEqual( (record.languageCode,record.languageName,record.scriptDirection,record.version), ('fr','French','LTR','6') )
        self.assertEqual( valuesOf( record.contributors ), [('Agency','rights holder'),('Agency','publication')] )
        self.assertEqual( [licence.value for licence in record.licences], ['https://x.org/licence'] )
        self.assertEqual( [(source.identifier,source.version,source.role) for source in record.sources], [('dbl::123','2','source')] )

    def test_other_formats( self ) -> None:
        record = self.makeRecord( { 'PTX8':{ 'Settings':{ 'Name':'XYZ', 'FullName':'A Project', 'LanguageIsoCode':'en:::', 'Language':'English', 'Versification':'4', 'Copyright':None },
                                                'Languages':{ 'en':{ 'layout':{ 'orientation':{ 'characterOrder':'left-to-right' } } } } } } )
        self.assertEqual( [name.value for name in record.names], ['A Project','XYZ'] )
        self.assertEqual( (record.languageCode,record.languageName,record.scriptDirection), ('en','English','LTR') )
        self.assertIn( ('4',''), valuesOf( record.versifications ) )

        record = self.makeRecord( { 'MySword':{ 'Description':'A Module', 'Abbreviation':'AM', 'RightToLeft':1, 'Version':'1.0', 'VersionDate':'2011-05-18', 'OT':True } }, settings={ 'Description':'A Module' } )
        self.assertEqual( (record.name,record.abbreviation,record.scriptDirection,record.description), ('A Module','AM','RTL','') )
        self.assertEqual( valuesOf( record.dates ), [('2011-05-18','version')] )

        record = self.makeRecord( { 'MyBible':{ 'description':'Module', 'language':'ru', 'russian_numbering':'true', 'right_to_left':'false' } } )
        self.assertEqual( (record.name,record.languageCode,record.versification,record.scriptDirection), ('Module','ru','Russian','LTR') )

    def test_information_from_the_user_comes_first( self ) -> None:
        record = self.makeRecord( { 'theWord':{ 'description':'Module Name', 'publish.date':'2001', 'short.title':'MN' }, 'File':{ 'FullName':'User Name', 'Copyright':'User ©' } } )
        self.assertEqual( [(name.value,name.origin) for name in record.names], [('User Name','File: FullName'),('Module Name','theWord: description'),('MN','theWord: short.title')] )
        self.assertEqual( valuesOf( record.dates ), [('2001','published')] )

    def test_nothing_known( self ) -> None:
        record = self.makeRecord( None )
        self.assertEqual( (record.name,record.versification,record.toDict(),str( record )), ('','',{},'') )


if __name__ == '__main__':
    unittest.main()
