# SPDX-License-Identifier: MPL-2.0
"""Reviewed resource boundaries must work in both mapping directions."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from BibleOrgSys.Reference.BibleVersificationMappings import get_default_mapping_engine, MappingStatus
from BibleOrgSys.Reference.ParatextResourceMappings import validateResourceVersification


class ResourceVersificationTests(unittest.TestCase):
    def test_reviewed_boundaries_round_trip_as_complete_groups(self) -> None:
        engine = get_default_mapping_engine()
        cases = (
            ('CSB', [('CO2','13','12')], [('CO2','13','12')]),
            ('NRS89+', [('CO2','13','13')], [('CO2','13','13')]),
            ('CEVUS06', [('CO2','13','13')], [('CO2','13','13')]),
            ('NLT', [('CO2','13','12'),('CO2','13','13')], [('CO2','13','12')]),
            ('NIV11', [('REV','13','1')], [('REV','12','18'),('REV','13','1')]),
            ('ESV16UK+', [('REV','12','17')], [('REV','12','17'),('REV','12','18')]),
            ('NKJV', [('PHP','1','16')], [('PHP','1','17')]),
            ('NKJV', [('JN3','1','14')], [('JN3','1','14'),('JN3','1','15')]),
            ('MSG', [('CH2','35','26'), *[('CH2','36',str(v)) for v in (1,2,3)]],
                    [('CH2','35','26'), ('CH2','35','27'), *[('CH2','36',str(v)) for v in (1,2,3)]]),
        )
        for name, source, target in cases:
            name = 'Resource-' + name
            with self.subTest(name=name, source=source):
                forward = engine.convert_passage(name, 'BOSReference', source)
                self.assertEqual(forward.status, MappingStatus.EXACT, forward.diagnostics)
                self.assertEqual(set(forward.references), {(*r,None) for r in target})
                reverse = engine.convert_passage('BOSReference', name, target)
                self.assertEqual(reverse.status, MappingStatus.EXACT, reverse.diagnostics)
                self.assertEqual(set(reverse.references), {(*r,None) for r in source})

    def test_omissions_and_alternative_ending_do_not_get_identity_mappings(self) -> None:
        engine = get_default_mapping_engine()
        for profile, reference in (('ESV16UK+',('MAT','17','21')),
                                   ('CEVUS06',('MRK','16','21')),
                                   ('NRS89+',('CO2','13','14')),
                                   ('NKJV',('TOB','1','1'))):
            result = engine.convert('Resource-'+profile, 'BOSReference', [reference])
            self.assertNotEqual(result.status, MappingStatus.EXACT)
            self.assertFalse(result.references)

    def test_resource_evidence_checks_changes_even_when_a_pickle_exists(self) -> None:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder/'Settings.xml').write_text('<ScriptureText><Versification>4</Versification></ScriptureText>')
            vrs = folder/'custom.vrs'
            vrs.write_text('REV 12:17\n')
            evidence = {'paratextVersification':'4', 'vrsFiles':{'custom.vrs':hashlib.sha256(vrs.read_bytes()).hexdigest()}}
            with patch('BibleOrgSys.Reference.ParatextResourceMappings._profiles', return_value={'TEST':{'evidence':evidence}}):
                self.assertEqual(validateResourceVersification(folder, 'TEST'), 'TEST')
                vrs.write_text('REV 12:18\n')
                with self.assertRaisesRegex(ValueError, 'has changed'):
                    validateResourceVersification(folder, 'TEST')
