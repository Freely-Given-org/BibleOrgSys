# SPDX-License-Identifier: MPL-2.0
"""2026-10-30: explicit OET Latin/JAMES LAO passage boundaries, not count inference."""
import unittest
from BibleOrgSys.Reference.BibleVersificationMappings import get_default_mapping_engine, MappingStatus
from BibleOrgSys.Reference.BibleVersificationSystems import BibleVersificationSystem
from BibleOrgSys.Reference.Converters.BibleVersificationMappingsConverter import load_bundle


def ref(v) -> tuple[str, str, str, None]:
    return ('LAO', '1', str(v), None)


class OETLaodiceansMappings(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = get_default_mapping_engine()

    def test_both_native_inventories_are_one_chapter_of_twenty(self) -> None:
        for version, count in [('OET-RV', 82), ('OET-LV', 83)]:
            system = BibleVersificationSystem(version)
            self.assertEqual(len(set(system)), count)
            self.assertEqual(system.getNumChapters('LAO'), 1)
            self.assertEqual(system.getNumVerses('LAO', 1), 20)
            for invalid in [('LAO','2','1',None),ref(21)]:
                self.assertEqual(self.engine.convert(version,version,[invalid]).status,MappingStatus.INVALID)

    def test_all_twenty_reference_and_cross_oet_addresses_are_individually_exact(self) -> None:
        for source in ('OET-RV','OET-LV','eng','BOSReference'):
            for target in ('OET-RV','OET-LV','eng','BOSReference'):
                for verse in range(1,21):
                    with self.subTest(source=source,target=target,verse=verse):
                        result = self.engine.convert(source,target,[ref(verse)])
                        self.assertEqual(result.status,MappingStatus.EXACT)
                        self.assertEqual(result.references,(ref(verse),))
                        self.assertFalse(result.is_expanded)

    def test_wycliffe_quality_list_boundary_remains_an_atomic_group(self) -> None:
        for oet in ('OET-RV','OET-LV'):
            for source,target in [(oet,'Wycliffe-Zefania'),('Wycliffe-Zefania',oet)]:
                for verse in (15,16):
                    self.assertEqual(self.engine.convert(source,target,[ref(verse)]).status,MappingStatus.PARTIAL)
                    expanded=self.engine.convert_passage(source,target,[ref(verse)])
                    self.assertEqual(expanded.references,(ref(15),ref(16)))
                    self.assertEqual(expanded.source_references,(ref(15),ref(16)))
                self.assertEqual(self.engine.convert(source,target,[ref(17)]).references,(ref(17),))

    def test_review_is_bundled_and_explicit_about_the_peace_boundary(self) -> None:
        for profile in load_bundle()['additionalMappings']:
            if profile['name'] not in ('OET-RV','OET-LV'): continue
            self.assertEqual(profile['version'],{'OET-RV':'5','OET-LV':'4'}[profile['name']])
            review=profile['evidence']['laodiceansReview']
            self.assertEqual(review['sourceFiles'][0]['chapterMaxima'],[20])
            self.assertEqual(review['sourceFiles'][0]['storedLabelCount'],20)
            self.assertIn('Lightfoot',review['boundaryConvention']['17'])
            for item in review['sourceFiles']+review['assemblyWitnesses']:
                self.assertFalse(item['path'].startswith('/'))
                self.assertRegex(item['sha256'],r'^[0-9a-f]{64}$')
            self.assertNotIn('LAO',profile['definition']['identityBooks'])
            self.assertEqual(profile['definition']['mappedVerses']['LAO 1:1-20'],'LAO 1:1-20')


if __name__ == '__main__':
    unittest.main()
