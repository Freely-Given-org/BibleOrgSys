# SPDX-License-Identifier: MPL-2.0
"""Luther source boundaries, inverse mappings, and unchanged native entries."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from BibleOrgSys.Bible import Bible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Reference.BibleVersificationMappings import (
    MappingStatus, VersificationMappingEngine, get_default_mapping_engine,
)
from BibleOrgSys.Reference.BibleVersificationSystems import BibleVersificationSystem
from BibleOrgSys.Reference.Converters.BibleVersificationMappingsConverter import (
    VersificationDataError, load_bundle,
)


def ref(book, chapter, verse):
    return book, str(chapter), str(verse), None


class LutherMappings(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = get_default_mapping_engine()

    def test_public_bible_and_count_registry_select_the_profile(self) -> None:
        for factory in (lambda: Bible(versification='Luther'), lambda: BibleVersificationSystem('Luther')):
            bible = factory()
            self.assertEqual(bible.convertToVersification('eng','MAT',7,1),ref('MAT',7,1))
        system = BibleVersificationSystem('Luther')
        self.assertEqual(system.getNumVerses('PSA',13),7)
        self.assertEqual(system.getNumVerses('NUM',25),18)
        self.assertEqual(system.getNumVerses('CH1',12),40)
        self.assertEqual(system.getNumVerses('REV',12),17)

    def test_title_body_chapter_and_new_testament_numbering(self) -> None:
        for source, target in (
            (ref('MAT',7,1),ref('MAT',7,1)),
            (ref('PSA',3,0),ref('PSA',3,1)),
            (ref('PSA',3,1),ref('PSA',3,2)),
            (ref('GEN',31,55),ref('GEN',32,1)),
            (ref('MAL',4,1),ref('MAL',3,19)),
            (ref('CO2',13,14),ref('CO2',13,13)),
            (ref('PHP',1,16),ref('PHP',1,17)),
            (ref('PHP',1,17),ref('PHP',1,16)),
            (ref('CH1',12,40),ref('CH1',12,40)),
        ):
            with self.subTest(source=source):
                self.assertEqual(self.engine.convert('eng','Luther',[source]).require_single(),target)
                self.assertEqual(self.engine.convert('Luther','eng',[target]).require_single(),source)

    def test_complete_native_groups_round_trip_through_reference(self) -> None:
        groups = [
            ((ref('NUM',25,18),),(ref('NUM',25,18),ref('NUM',25,19))),
            ((ref('KI2',15,38),ref('KI2',15,39)),(ref('KI2',15,38),)),
            ((ref('CH1',12,4),),(ref('CH1',12,4),ref('CH1',12,5))),
            ((ref('CH1',12,5),),(ref('CH1',12,6),)),
            ((ref('NEH',7,69),),(ref('NEH',7,68),)),
            ((ref('NEH',7,73),ref('NEH',8,1)),(ref('NEH',7,72),ref('NEH',8,1))),
            ((ref('PSA',13,6),ref('PSA',13,7)),(ref('PSA',13,6),)),
            ((ref('REV',13,1),),(ref('REV',12,18),ref('REV',13,1))),
        ]
        for native, original in groups:
            with self.subTest(native=native):
                result = self.engine.convert('Luther','org',native)
                self.assertEqual(result.status,MappingStatus.EXACT)
                self.assertEqual(result.references,original)
                self.assertEqual(self.engine.convert('org','Luther',original).references,native)
                self.assertTrue(result.provenance)

    def test_acts_requests_expand_to_complete_english_passage(self) -> None:
        for verse in (40,41):
            self.assertEqual(self.engine.convert('eng','Luther',[ref('ACT',19,verse)]).status,MappingStatus.PARTIAL)
            result = self.engine.convert_passage('eng','Luther',[ref('ACT',19,verse)])
            self.assertEqual(result.requested_references,(ref('ACT',19,verse),))
            self.assertEqual(result.source_references,(ref('ACT',19,40),ref('ACT',19,41)))
            self.assertEqual(result.references,(ref('ACT',19,40),))

    def test_cross_chapter_and_psalm_groups_expand_without_losing_text(self) -> None:
        for requested, source, target in (
            (ref('NUM',26,1),(ref('NUM',25,18),ref('NUM',26,1)),(ref('NUM',25,18),ref('NUM',26,1))),
            (ref('NEH',8,1),(ref('NEH',7,73),ref('NEH',8,1)),(ref('NEH',7,73),ref('NEH',8,1))),
            (ref('PSA',13,5),(ref('PSA',13,5),ref('PSA',13,6)),(ref('PSA',13,6),ref('PSA',13,7))),
        ):
            with self.subTest(requested=requested):
                result = self.engine.convert_passage('eng','Luther',[requested])
                self.assertEqual(result.status,MappingStatus.EXACT)
                self.assertEqual(result.source_references,source)
                self.assertEqual(result.references,target)

    def test_corinthian_greetings_do_not_select_the_blessing(self) -> None:
        for verse in (12,13):
            result = self.engine.convert_passage('eng','Luther',[ref('CO2',13,verse)])
            self.assertEqual(result.source_references,(ref('CO2',13,12),ref('CO2',13,13)))
            self.assertEqual(result.references,(ref('CO2',13,12),))
        self.assertEqual(self.engine.convert('Luther','eng',[ref('CO2',13,13)]).require_single(),ref('CO2',13,14))

    def test_text_without_reference_counterpart_never_becomes_next_verse(self) -> None:
        for source in ('eng','Luther'):
            result = self.engine.convert_passage(source,'org',[ref('NEH',7,68)])
            self.assertEqual(result.status,MappingStatus.UNSUPPORTED)
            self.assertEqual(result.references,())
            self.assertEqual(result.diagnostics[0].code,'NO_REFERENCE_COUNTERPART')
            self.assertEqual(self.engine.convert(source,source,[ref('NEH',7,68)]).require_single(),ref('NEH',7,68))
            self.assertEqual(self.engine.convert('org',source,[ref('NEH',7,68)]).require_single(),ref('NEH',7,69))

    def test_unverified_apocrypha_has_no_invented_mapping(self) -> None:
        self.assertNotEqual(self.engine.convert('eng','Luther',[ref('TOB',1,1)]).status,MappingStatus.EXACT)

    def test_profile_evidence_versions_results_and_does_not_mutate_bundle(self) -> None:
        bundle = load_bundle()
        original = deepcopy(bundle)
        before = VersificationMappingEngine.from_bundled_data(bundle=bundle)
        self.assertEqual(bundle,original)
        bundle['additionalMappings'][0]['evidence']['review'] = 'Additional text verification.'
        after = VersificationMappingEngine.from_bundled_data(bundle=bundle)
        self.assertNotEqual(before.data_revision,after.data_revision)
        bundle['additionalMappings'][0]['referenceVersion'] = 'wrong'
        with self.assertRaises(VersificationDataError):
            VersificationMappingEngine.from_bundled_data(bundle=bundle)

    def test_retrieval_keeps_native_labels_and_word_identifiers(self) -> None:
        with TemporaryDirectory() as folder:
            Path(folder,'ACT.usfm').write_text('\\id ACT\n\\c 19\n\\p\n'
                '\\v 40 Speech¦123. Dismissal¦456.\n',encoding='utf-8')
            bible = USFMBible(folder,versification='Luther')
            bible.load()
            for verse in (40,41):
                result = bible.getMappedPassage('eng',[ref('ACT',19,verse)],expandGroups=True)
                self.assertTrue(result.mapping.is_expanded)
                self.assertEqual(result.native_references,(ref('ACT',19,40),))
                entries = result.portions[0].entries
                self.assertEqual([e.getCleanText() for e in entries if e.getMarker()=='v'],['40'])
                self.assertIn('Speech¦123. Dismissal¦456.',[e.getTextWithWordNumbers() for e in entries])


if __name__ == '__main__':
    unittest.main()
