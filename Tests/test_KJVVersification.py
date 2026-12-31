# SPDX-License-Identifier: MPL-2.0
"""2026-10-21: KJV/VLT NT boundaries, complete groups, and native word identifiers."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Bible import Bible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Reference.BibleVersificationMappings import MappingStatus, get_default_mapping_engine
from BibleOrgSys.Reference.BibleVersificationSystems import BibleVersificationSystem


def ref(book, chapter, verse):
    return book, str(chapter), str(verse), None


class KJVNewTestamentMappings(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = get_default_mapping_engine()

    def test_public_api_and_all_legacy_counts_are_preserved(self) -> None:
        for factory in (Bible, BibleVersificationSystem):
            kjv = factory(versification='KJV') if factory is Bible else factory('KJV')
            self.assertEqual(kjv.convertToVersification('org','MAT',7,1),ref('MAT',7,1))
        legacy = json.loads((BibleOrgSysGlobals.BOS_DERIVED_DATAFILES_FOLDERPATH /
                            'BibleVersificationSystems_Tables.json').read_text())['KJV']
        self.assertEqual(self.engine.get_legacy_tables('KJV'),legacy)
        self.assertEqual(BibleVersificationSystem('KJV').getNumVerses('JN3',1),14)
        self.assertEqual(BibleVersificationSystem('KJV').getNumVerses('REV',12),17)
        self.assertEqual(BibleVersificationSystem('VLT').getNumVerses('JN3',1),15)

    def test_complete_groups_and_blessing_in_both_directions(self) -> None:
        for kjv, original in (
            ((ref('ACT',19,40),ref('ACT',19,41)),(ref('ACT',19,40),)),
            ((ref('CO2',13,12),ref('CO2',13,13)),(ref('CO2',13,12),)),
            ((ref('CO2',13,14),),(ref('CO2',13,13),)),
            ((ref('JN3',1,14),),(ref('JN3',1,14),ref('JN3',1,15))),
            ((ref('REV',13,1),),(ref('REV',12,18),ref('REV',13,1))),
        ):
            with self.subTest(kjv=kjv):
                for profile in ('org','VLT'):
                    result = self.engine.convert('KJV',profile,kjv)
                    self.assertEqual(result.status,MappingStatus.EXACT)
                    self.assertEqual(result.references,original)
                    self.assertTrue(result.provenance)
                    self.assertEqual(self.engine.convert(profile,'KJV',original).references,kjv)

    def test_strict_partial_groups_expand_only_when_requested(self) -> None:
        for source,target,requested,expanded,destination in (
            ('VLT','KJV',ref('JN3',1,15),(ref('JN3',1,14),ref('JN3',1,15)),(ref('JN3',1,14),)),
            ('VLT','KJV',ref('REV',12,18),(ref('REV',12,18),ref('REV',13,1)),(ref('REV',13,1),)),
            ('KJV','VLT',ref('ACT',19,41),(ref('ACT',19,40),ref('ACT',19,41)),(ref('ACT',19,40),)),
        ):
            with self.subTest(requested=requested):
                self.assertEqual(self.engine.convert(source,target,[requested]).status,MappingStatus.PARTIAL)
                result = self.engine.convert_passage(source,target,[requested])
                self.assertEqual(result.status,MappingStatus.EXACT)
                self.assertEqual(result.source_references,expanded)
                self.assertEqual(result.requested_references,(requested,))
                self.assertEqual(result.references,destination)

    def test_vlt_and_kjv_philippians_order_differs_from_org(self) -> None:
        for verse,original in ((16,17),(17,16)):
            native = ref('PHP',1,verse)
            for profile in ('KJV','VLT'):
                self.assertEqual(self.engine.convert(profile,'org',[native]).require_single(),ref('PHP',1,original))
                self.assertEqual(self.engine.convert('org',profile,[ref('PHP',1,original)]).require_single(),native)
            self.assertEqual(self.engine.convert('VLT','KJV',[native]).require_single(),native)

    def test_unreviewed_apocrypha_is_not_an_english_alias(self) -> None:
        for source,target in (('KJV','org'),('org','KJV'),('KJV','eng')):
            result = self.engine.convert(source,target,[ref('TOB',1,1)])
            self.assertEqual(result.status,MappingStatus.UNSUPPORTED)
            self.assertEqual(result.references,())
        self.assertEqual(self.engine.convert('KJV','KJV',[ref('GEN',1,1)]).require_single(),ref('GEN',1,1))

    def test_every_native_nt_address_has_a_complete_round_trip(self) -> None:
        nt = BibleVersificationSystem('VLT')
        for source,target in (('VLT','KJV'),('KJV','VLT')):
            counts = BibleVersificationSystem(source)
            for book in nt:
                for chapter in range(1,counts.getNumChapters(book)+1):
                    for verse in range(1,counts.getNumVerses(book,chapter)+1):
                        requested = ref(book,chapter,verse)
                        result = self.engine.convert_passage(source,target,[requested])
                        self.assertEqual(result.status,MappingStatus.EXACT,(source,requested,result))
                        inverse = self.engine.convert(target,source,result.references)
                        self.assertEqual(inverse.status,MappingStatus.EXACT,(source,requested,inverse))
                        self.assertEqual(inverse.references,result.source_references)

    def test_combined_text_retrieval_preserves_native_ids(self) -> None:
        with TemporaryDirectory() as folder:
            Path(folder,'JN3.usfm').write_text('\\id 3JN\n\\c 1\n\\p\n'
                + ''.join(f'\\v {v} Earlier verse.\n' for v in range(1,14))
                + '\\v 14 See¦123. Greetings¦456.\n',encoding='utf-8')
            kjv = USFMBible(folder,versification='KJV')
            kjv.load()
            passage = kjv.getMappedPassage('VLT',[ref('JN3',1,15)],expandGroups=True)
            self.assertEqual(passage.native_references,(ref('JN3',1,14),))
            self.assertEqual(passage.mapping.requested_references,(ref('JN3',1,15),))
            self.assertIn('See¦123. Greetings¦456.',[e.getTextWithWordNumbers() for e in passage.portions[0].entries])


if __name__ == '__main__':
    unittest.main()
