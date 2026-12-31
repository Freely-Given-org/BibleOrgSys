# SPDX-FileCopyrightText: © 2027 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests for the NRSV and NRS89 mapping profiles.

They only differ in 2 Corinthians 13, where NRSV has 14 verses and NRS89 (like the published 1989 NRSV and STEPBible) has 13.
"""
import json
from pathlib import Path
import tempfile
import unittest

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Internals.ExportVersificationMapper import ExportVersificationMapper
from BibleOrgSys.Reference.BibleOrganisationalSystems import BibleOrganisationalSystem
from BibleOrgSys.Reference.BibleVersificationMappings import MappingStatus, get_default_mapping_engine
from BibleOrgSys.Reference.BibleVersificationSystems import BibleVersificationSystem


def ref( BBB, C, V ): return BBB, str(C), str(V), None


class NRSVVersificationTests( unittest.TestCase ):
    @classmethod
    def setUpClass( cls ) -> None:
        BibleOrgSysGlobals.verbosityLevel = 0
        cls.engine = get_default_mapping_engine()
        cls.profiles = { profile['name']:profile for profile in json.loads(
                BibleOrgSysGlobals.BOS_DATAFILES_FOLDERPATH.joinpath( 'VersificationMappings/', 'nrsv-mappings.json' ).read_text( encoding='utf-8' ) )['profiles'] }

    def test_counts( self ) -> None:
        """ Everything except 2 Corinthians 13 (in the 66 books) is the same as eng, and all the older books are still there. """
        eng = self.engine.get_legacy_tables( 'eng' )['CV']
        for name, lastVerse in (('NRSV','14'), ('NRS89','13')):
            with self.subTest( name=name ):
                CV = self.engine.get_legacy_tables( name )['CV']
                self.assertEqual( len( CV ), 83 )
                core = self.profiles[name]['definition']['identityBooks']
                self.assertEqual( len( core ), 66 )
                self.assertEqual( CV['CO2']['13'], lastVerse )
                self.assertEqual( [(BBB,C) for BBB in core for C in eng[BBB] if CV[BBB][C] != eng[BBB][C]], [] if name=='NRSV' else [('CO2','13')] )
                self.assertEqual( BibleVersificationSystem( name ).getNumVerses( 'CO2', '13' ), int(lastVerse) )
        NRS89 = self.engine.get_legacy_tables( 'NRS89' )
        self.assertEqual( (NRS89['CV']['MAN']['1'], NRS89['CV']['PAZ']['1']), ('15','68') ) # Not chapter 0
        self.assertEqual( len( NRS89['omitted']['LES'] ), 103 )

    def test_to_and_from_KJV( self ) -> None:
        for name in ('NRSV','NRS89'):
            for native, KJV in ( ([ref('GEN',1,1)], [ref('GEN',1,1)]), ([ref('MAL',4,1)], [ref('MAL',4,1)]), ([ref('PSA',51,1)], [ref('PSA',51,1)]),
                                 ([ref('PHP',1,16)], [ref('PHP',1,17)]), ([ref('PHP',1,17)], [ref('PHP',1,16)]), # KJV has these the other way around
                                 ([ref('JN3',1,14),ref('JN3',1,15)], [ref('JN3',1,14)]), ([ref('REV',12,18),ref('REV',13,1)], [ref('REV',13,1)]) ):
                with self.subTest( name=name, native=native ):
                    self.assertEqual( self.engine.convert( name, 'KJV', native ).references, tuple(KJV) )
                    self.assertEqual( self.engine.convert( 'KJV', name, KJV ).references, tuple(native) )

    def test_second_Corinthians_13( self ) -> None:
        greetings = [ref('CO2',13,12), ref('CO2',13,13)]
        self.assertEqual( self.engine.convert( 'NRSV', 'KJV', [ref('CO2',13,14)] ).require_single(), ref('CO2',13,14) )
        self.assertEqual( self.engine.convert( 'NRSV', 'KJV', greetings ).references, tuple(greetings) )
        self.assertEqual( self.engine.convert( 'NRSV', 'KJV', greetings[:1] ).status, MappingStatus.PARTIAL ) # The reference has them in one verse (same for eng)
        self.assertEqual( self.engine.convert( 'NRS89', 'KJV', greetings[:1] ).references, tuple(greetings) )
        self.assertEqual( self.engine.convert( 'NRS89', 'KJV', greetings[1:] ).require_single(), ref('CO2',13,14) )
        self.assertEqual( self.engine.convert( 'KJV', 'NRS89', [ref('CO2',13,14)] ).require_single(), ref('CO2',13,13) )
        self.assertEqual( self.engine.convert( 'NRS89', 'KJV', [ref('CO2',13,14)] ).status, MappingStatus.INVALID )
        self.assertEqual( self.engine.convert( 'NRSV', 'NRS89', [ref('CO2',13,14)] ).require_single(), ref('CO2',13,13) )

    def test_not_available( self ) -> None:
        """ Don't guess. """
        for name in ('NRSV','NRS89'):
            for reference in (ref('NEH',7,68), ref('TOB',1,1), ref('SIR',1,1)):
                with self.subTest( name=name, reference=reference ):
                    result = self.engine.convert( name, 'KJV', [reference] )
                    self.assertEqual( (result.status,result.references), (MappingStatus.UNSUPPORTED,()) )

    def test_export( self ) -> None:
        """ The blessing must go into the last KJV verse. """
        for name, numVerses, expected in ( ('NRS89', 13, {11:'Word13x11.', 12:'Word13x12.', 13:'', 14:'Word13x13.'}),
                                           ('NRSV', 14, {11:'Word13x11.', 12:'Word13x12.', 13:'Word13x13.', 14:'Word13x14.'}) ):
            with self.subTest( name=name ), tempfile.TemporaryDirectory() as tempFolder:
                lines = ['\\id 2CO Test', '\\h 2 Corinthians', '\\mt1 2 Corinthians']
                for C in range( 1, 14 ): lines += [f'\\c {C}', '\\p'] + [f'\\v {V} Word{C}x{V}.' for V in range( 1, numVerses+1 if C==13 else 3 )]
                Path( tempFolder ).joinpath( '48-2CO.usfm' ).write_text( '\n'.join( lines ) + '\n', encoding='utf-8' )
                bible = USFMBible( tempFolder, 'Test', versification=name )
                bible.loadBooks()
                mapper = ExportVersificationMapper( bible, 'KJV', 'test' )
                self.assertTrue( mapper.active )
                getVerseData = mapper.getBookVerseDataFunction( 'CO2', BibleOrganisationalSystem( 'GENERIC-KJB-66-ENG' ).getNumVersesList( 'CO2' ) )
                self.assertEqual( { V: ' '.join( entry.getCleanText() or '' for entry in (getVerseData( 13, V ) or []) if entry.getMarker() == 'v~' )
                                            for V in expected }, expected )


if __name__ == '__main__':
    unittest.main()
