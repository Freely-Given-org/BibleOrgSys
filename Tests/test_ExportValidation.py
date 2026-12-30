"""
Tests for validating the XML exports against their schemas, plus the PhotoBible export.
"""
import os
import unittest
import shutil
import tempfile
import zipfile
from pathlib import Path
from unittest import mock

from BibleOrgSys import BibleOrgSysGlobals, BibleWriter
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USXXMLBible import USXXMLBible, getUSXStrongsNumbers


SOURCE_USFM = '\\id RUT - Test\n\\usfm 3.0\n\\ide UTF-8\n\\h Ruth\n\\toc1 Ruth\n\\toc2 Ruth\n\\toc3 Rut\n\\mt1 Ruth\n\\c 1\n\\p\n' \
    '\\v 1 \\w In|strong="H1254a,H853"\\w* the \\w days|strong="H3117"\\w*.\n\\v 2 Second verse.\n\\c 2\n\\p\n\\v 1 Another chapter.\n'


class ExportValidationTestCase(unittest.TestCase):

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_ExportValidation', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.addCleanup( shutil.rmtree, self.tempFolder )
        self.addCleanup( os.chdir, os.getcwd() )

    def load(self, USFM:str=SOURCE_USFM) -> USFMBible:
        sourceFolder = self.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '08RUTTEST.SFM' ).write_text( USFM, encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        return bible

    def test_strongsNumbers(self) -> None:
        for given, expected in ( ('H1','H0001'), ('H0430','H0430'), ('G00110','G00110'), ('H1254a,H853','H1254:a,H0853'), ('H1254:a','H1254:a'),
                                ('H1254A H853','H1254:a,H0853'), ('b:H7225','b:H7225'), ('','') ):
            with self.subTest( given=given ): self.assertEqual( getUSXStrongsNumbers( given ), expected )

    @unittest.skipUnless( Path( '/usr/bin/xmllint' ).exists(), 'xmllint is not installed' )
    def test_validFromAnyFolder(self) -> None:
        bible = self.load()
        os.chdir( self.tempFolder ) # The schemas must still be found
        for functionName in ('toUSXXML','toUSFXXML'):
            with self.subTest( functionName=functionName ):
                result = getattr( bible, functionName )( self.tempFolder.joinpath( functionName ) )
                self.assertIsInstance( result, tuple ) # so it was validated
                self.assertEqual( result[0], 0, result )

    def test_USXStrongsRoundTrip(self) -> None:
        self.load().toUSXXML( self.tempFolder.joinpath( 'usx' ) )
        USXFilepath = next( self.tempFolder.joinpath( 'usx' ).glob( '**/*.usx' ) )
        self.assertIn( 'strong="H1254:a,H0853"', USXFilepath.read_text( encoding='utf-8-sig' ) )
        bible = USXXMLBible( USXFilepath.parent, givenAbbreviation='TEST' )
        bible.load()
        bible.toUSFM3( self.tempFolder.joinpath( 'usfm' ) )
        USFM = ''.join( filepath.read_text( encoding='utf-8-sig', errors='replace' ) for filepath in self.tempFolder.joinpath( 'usfm' ).rglob( '*' ) if filepath.is_file() and filepath.suffix != '.zip' )
        self.assertIn( 'strong="H1254a,H0853"', USFM )

    @unittest.skipUnless( Path( '/usr/bin/xmllint' ).exists(), 'xmllint is not installed' )
    def test_USXCrossReferenceInsideCharacterField(self) -> None:
        bible = self.load( SOURCE_USFM.replace( 'Second verse.', '\\wj Words\\x - \\xo 1:2 \\xt Exo 1:1.\\x* here\\wj*.' ) )
        result = bible.toUSXXML( self.tempFolder.joinpath( 'usx' ) )
        self.assertEqual( result[0], 0, result )

    @unittest.skipUnless( Path( '/usr/bin/xmllint' ).exists(), 'xmllint is not installed' )
    def test_USXVersionAndPeripheralDivisions(self) -> None:
        """ The USFM version goes in the usx element, and there can't be any headers before a periph. """
        for name, USFM in ( ('ordinary', SOURCE_USFM.replace( '\\usfm 3.0', '\\usfm 3.1' )),
                            ('periph', '\\id FRT\n\\usfm 3.1\n\\ide UTF-8\n\\periph Preface|id="preface"\n\\mt1 Title\n\\p Text.\n') ):
            with self.subTest( name=name ):
                sourceFolder = self.tempFolder.joinpath( name )
                sourceFolder.mkdir()
                sourceFolder.joinpath( f"{'FRT' if name=='periph' else '08RUT'}TEST.SFM" ).write_text( USFM, encoding='utf-8' )
                bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
                bible.load()
                outputFolder = self.tempFolder.joinpath( f'{name}USX' )
                result = bible.toUSXXML( outputFolder )
                self.assertEqual( result[0], 0, result )
                USXFilepath = next( outputFolder.glob( '**/*.usx' ) )
                USX = USXFilepath.read_text( encoding='utf-8-sig' )
                self.assertIn( '<usx version="3.1">', USX )
                self.assertNotIn( 'style="usfm"', USX )
                self.assertEqual( 'style="ide"' in USX, name != 'periph' )
                bible2 = USXXMLBible( USXFilepath.parent, givenAbbreviation='TEST' )
                bible2.load()
                self.assertEqual( [entry.getAdjustedText() for bookObject in bible2.books.values() for entry in bookObject._processedLines if entry.getMarker()=='usfm'], ['3.1'] )

    def test_missingSchema(self) -> None:
        with self.assertLogs( 'BibleWriter', level='WARNING' ):
            self.assertIsNone( BibleWriter.getDefaultSchemaFilepath( 'NoSuchSchema.xsd' ) )

    @unittest.skipUnless( Path( '/usr/bin/convert' ).exists(), 'ImageMagick is not installed' )
    def test_PhotoBible(self) -> None:
        bible = self.load()
        results = []
        for maxProcesses in (1, 4):
            outputFolder = self.tempFolder.joinpath( f'photo{maxProcesses}' )
            with mock.patch.object( BibleOrgSysGlobals, 'maxProcesses', maxProcesses ), self.assertNoLogs( 'PhotoBible', level='CRITICAL' ):
                self.assertTrue( bible.toPhotoBible( outputFolder ) )
            results.append( { str( filepath.relative_to( outputFolder ) ):filepath.read_bytes() for filepath in outputFolder.rglob( '*.jpg' ) } )
            with zipfile.ZipFile( outputFolder.joinpath( 'AllPhotoBible.zip' ) ) as zf: # The pages must be finished before they're zipped
                self.assertEqual( sorted( zf.read( name ) for name in zf.namelist() ), sorted( results[-1].values() ) )
        self.assertGreaterEqual( len(results[0]), 2 )
        self.assertEqual( results[0], results[1] )
# end of ExportValidationTestCase


if __name__ == '__main__':
    unittest.main()
