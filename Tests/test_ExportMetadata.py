#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Test that what we know about a Bible (e.g., its language, copyright, and text direction) gets into the exports.
"""
from pathlib import Path
from zipfile import ZipFile
import sqlite3
import sys
import tempfile
import unittest

sys.path.append( str( Path( __file__ ).resolve().parent.parent ) )
from BibleOrgSys import BibleWriter
from BibleOrgSys.Formats.SwordBible import addMetadataToSwordConf, getSwordDistributionLicence
from BibleOrgSys.Formats.USFMBible import USFMBible

BASE_FOLDERPATH = Path( __file__ ).resolve().parent.parent
FRENCH = ( r'''\id GEN
\h Genèse
\toc1 Genèse
\mt1 LA GENÈSE
\c 1
\p
\v 1 Au commencement, Dieu créa les cieux et la terre.
''', '''Abbreviation=TST
WorkName=Bible d’essai
About=A French test Bible.
Source=https://example.org/fr
CopyrightNotice=Copyright © 2025 A & B
Licence=Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)
LanguageName=French
ISOLanguageCode=fra
''' )
HEBREW = ( r'''\id GEN
\h Genesis
\mt1 Genesis
\c 1
\p
\v 1 בראשית ברא אלהים את השמים ואת הארץ׃
''', '''Abbreviation=TST
WorkName=Test Hebrew
Licence=Public Domain
LanguageName=Ancient Hebrew
ISOLanguageCode=hbo
''' )


class ExportMetadataTestCase( unittest.TestCase ):
    def setUp( self ) -> None:
        temporary = tempfile.TemporaryDirectory(); self.addCleanup( temporary.cleanup )
        self.folder = Path( temporary.name )
        oldFolderpath = BibleWriter.defaultControlFolderpath
        BibleWriter.setDefaultControlFolderpath( BASE_FOLDERPATH.joinpath( 'ControlFiles/' ) )
        self.addCleanup( BibleWriter.setDefaultControlFolderpath, oldFolderpath )

    def loadBible( self, USFM:str, metadata:str|None ) -> USFMBible:
        sourceFolder = self.folder.joinpath( 'source' ); sourceFolder.mkdir()
        sourceFolder.joinpath( '01-GEN.usfm' ).write_text( USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TST' )
        bible.load()
        if metadata:
            self.folder.joinpath( 'metadata.txt' ).write_text( metadata, encoding='utf-8' )
            bible.loadMetadataTextFile( self.folder.joinpath( 'metadata.txt' ) )
        return bible

    def export( self, bible, functionName:str, pattern:str ) -> Path:
        outputFolder = self.folder.joinpath( functionName ); outputFolder.mkdir()
        getattr( bible, functionName )( outputFolder )
        return next( path for path in sorted( outputFolder.rglob( pattern ) ) if path.is_file() )

    def readRow( self, filepath:Path, table:str ) -> dict:
        connection = sqlite3.connect( filepath ); self.addCleanup( connection.close )
        cursor = connection.execute( f'SELECT * FROM {table}' )
        if table == 'info': return dict( cursor.fetchall() )
        return dict( zip( [column[0] for column in cursor.description], cursor.fetchone() ) )

    def test_xml_exports( self ) -> None:
        bible = self.loadBible( *FRENCH )
        rights = 'Copyright © 2025 A &amp; B. Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)'
        OSIS = self.export( bible, 'toOSISXML', '*.xml' ).read_text( encoding='utf-8' )
        for text in ('xml:lang="fr"','<language type="IETF">fr</language>',f'<rights>{rights}</rights>','<source>https://example.org/fr</source>','<description>A French test Bible.</description>'):
            self.assertIn( text, OSIS )
        for functionName in ('toZefaniaXML','toHaggaiXML'):
            text = self.export( bible, functionName, '*.xml' ).read_text( encoding='utf-8' )
            for expected in ('<language>fr</language>',f'<rights>{rights}</rights>','<source>https://example.org/fr</source>'): self.assertIn( expected, text, functionName )
            self.assertNotIn( '__', text, functionName )

    def test_osis_header_is_valid( self ) -> None:
        result = self.loadBible( *FRENCH ).toOSISXML( self.folder.joinpath( 'OSIS' ), validationSchema=str( BASE_FOLDERPATH.joinpath( 'ExternalSchemas/osisCore.2.1.1.xsd' ) ) )
        self.assertEqual( result[0], 0, result )

    def test_french_modules( self ) -> None:
        bible = self.loadBible( *FRENCH )
        comments = 'A French test Bible. Copyright © 2025 A & B. Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0).'
        details = self.readRow( self.export( bible, 'toMySword', '*.mybible' ), 'Details' )
        self.assertEqual( (details['Language'], details['RightToLeft'], details['Description'], details['Comments']), ('fra', 0, 'A French test Bible.', comments) )
        info = self.readRow( self.export( bible, 'toMyBible', '*.SQLite3' ), 'info' )
        self.assertEqual( (info['language'], info['language_iso639-2b'], info['right_to_left'], info['detailed_info']), ('fr', 'fra', 'false', comments.replace( '&', '&amp;' )) )
        self.assertEqual( self.readRow( self.export( bible, 'toESword', '*.bblx' ), 'Details' )['Comments'], comments )
        self.assertIn( f'about={comments}', self.export( bible, 'totheWord', '*.ot' ).read_text( encoding='utf-8-sig' ) )
        self.assertIn( 'info\tlocale\tfr\n', self.export( bible, 'toYET', '*.yet' ).read_text( encoding='utf-8' ) )
        ini = self.export( bible, 'toBibleQuote', '*.ini' ).read_text( encoding='utf-8' )
        for text in ('Copyright = Copyright © 2025 A & B.','OldTestament = Y','NewTestament = N','Apocrypha = N'): self.assertIn( text, ini )
        with ZipFile( self.export( bible, 'toEPUB', '*.epub' ) ) as zf: package = zf.read( 'OEBPS/content.opf' ).decode( 'utf-8' )
        for text in ('<dc:language>fr</dc:language>','<dc:rights>Copyright © 2025 A &amp; B.','<dc:description>A French test Bible.<'): self.assertIn( text, package )

    def test_hebrew_is_right_to_left( self ) -> None:
        bible = self.loadBible( *HEBREW )
        self.assertEqual( self.readRow( self.export( bible, 'toMySword', '*.mybible' ), 'Details' )['RightToLeft'], 1 )
        self.assertEqual( self.readRow( self.export( bible, 'toESword', '*.bblx' ), 'Details' )['RightToLeft'], 1 )
        info = self.readRow( self.export( bible, 'toMyBible', '*.SQLite3' ), 'info' )
        self.assertEqual( (info['language'], info['right_to_left']), ('hbo', 'true') )
        self.assertIn( 'r2l=1', self.export( bible, 'totheWord', '*.ot' ).read_text( encoding='utf-8-sig' ) )
        self.assertIn( '<html lang="hbo" dir="rtl">', self.export( bible, 'toHTML5', 'about.html' ).read_text( encoding='utf-8' ) )

    def test_sword_conf( self ) -> None:
        sample = BASE_FOLDERPATH.joinpath( 'ControlFiles/SwordProject.conf' ).read_text( encoding='utf-8' )
        confText = addMetadataToSwordConf( sample, self.loadBible( *FRENCH ) )
        for text in ('Lang=fr','Direction=LtoR','Description=Bible d’essai','DistributionLicense=Creative Commons: BY-SA 4.0','TextSource=https://example.org/fr','Abbreviation=TST'):
            self.assertIn( f'{text}\n', confText )
        for text in ('2020','CopyrightHolder','CopyrightDate','ShortCopyright'): self.assertNotIn( text, confText )
        self.assertEqual( confText.count( '\nCopyright=' ), 1 )

    def test_language_without_control_files( self ) -> None:
        BibleWriter.setDefaultControlFolderpath( self.folder.joinpath( 'None/' ) )
        bible = self.loadBible( *FRENCH )
        self.assertIn( 'xml:lang="fr"', self.export( bible, 'toOSISXML', '*GEN*' ).read_text( encoding='utf-8' ) )
        self.assertIn( '<html lang="fr">', self.export( bible, 'toBibleQuote', 'index.html' ).read_text( encoding='utf-8' ) )
        self.assertIn( '<html lang="fr">', self.export( bible, 'toHTML5', 'GEN.html' ).read_text( encoding='utf-8' ) ) # A book page

    def test_metadata_file_warnings( self ) -> None:
        with self.assertNoLogs( level='WARNING' ):
            bible = self.loadBible( FRENCH[0], 'Source=https://example.org/details.php?id=fr\nAbout=A French \\\ntest Bible.\n' )
        self.assertEqual( bible.settingsDict['About'], 'A French test Bible.' )

    def test_nothing_known( self ) -> None:
        bible = self.loadBible( FRENCH[0], None )
        OSIS = self.export( bible, 'toOSISXML', '*.xml' ).read_text( encoding='utf-8' )
        self.assertIn( 'xml:lang="und"', OSIS )
        self.assertNotIn( '<rights>', OSIS )
        confText = addMetadataToSwordConf( '[x]\nAbout=Copyright © 2020\nCopyright=Copyright © 2020\nLang=__LANGUAGE__\n', bible )
        self.assertNotIn( '2020', confText )
        self.assertIn( 'Lang=__LANGUAGE__\n', confText ) # Left for the caller

    def test_licences( self ) -> None:
        for text,expected in ( ('Public Domain','Public Domain'), ('Creative Commons Attribution Share-Alike license 4.0.','Creative Commons: BY-SA 4.0'),
                                ('This translation is made available to you under the terms of the Creative Commons Attribution-No Derivatives license 4.0.','Creative Commons: BY-ND 4.0'),
                                ('Creative Commons Attribution-NonCommercial-NoDerivatives 4.0 International (CC BY-NC-ND 4.0)','Creative Commons: BY-NC-ND 4.0'),
                                ('CC BY 4.0','Creative Commons: BY 4.0'), ('Creative Commons CC0 Public Domain.','Creative Commons: CC0'),
                                ('© 2020 Someone','Copyrighted'), ('','Copyrighted'), ('Copyright © 2020 Someone. Not in the public domain','Copyrighted') ):
            with self.subTest( text=text ): self.assertEqual( getSwordDistributionLicence( text ), expected )
# end of ExportMetadataTestCase

if __name__ == '__main__':
    unittest.main()
