# SPDX-License-Identifier: MPL-2.0
"""2026-10-22: BibleTags Greek NT has mixed original/English divisions."""
import unittest
from BibleOrgSys.Reference.BibleVersificationMappings import MappingStatus,get_default_mapping_engine
from BibleOrgSys.Reference.BibleVersificationSystems import BibleVersificationSystem


def ref(book,chapter,verse): return book,str(chapter),str(verse),None

class BibleTagsMappings(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None: cls.engine=get_default_mapping_engine()

    def test_acts_split_but_corinthians_original_boundaries(self) -> None:
        self.assertEqual(self.engine.convert('org','BibleTagsNT',[ref('ACT',19,40)]).references,
                         (ref('ACT',19,40),ref('ACT',19,41)))
        for verse in (12,13):
            self.assertEqual(self.engine.convert('org','BibleTagsNT',[ref('CO2',13,verse)]).require_single(),ref('CO2',13,verse))
        self.assertEqual(self.engine.convert('BibleTagsNT','eng',[ref('CO2',13,12)]).references,
                         (ref('CO2',13,12),ref('CO2',13,13)))
        self.assertEqual(self.engine.convert('BibleTagsNT','eng',[ref('CO2',13,13)]).require_single(),ref('CO2',13,14))

    def test_partial_acts_group_expands_explicitly(self) -> None:
        request=ref('ACT',19,41)
        self.assertEqual(self.engine.convert('BibleTagsNT','org',[request]).status,MappingStatus.PARTIAL)
        result=self.engine.convert_passage('BibleTagsNT','org',[request])
        self.assertEqual(result.status,MappingStatus.EXACT)
        self.assertEqual(result.references,(ref('ACT',19,40),))
        self.assertEqual(result.source_references,(ref('ACT',19,40),ref('ACT',19,41)))

    def test_other_verified_boundaries_and_scope(self) -> None:
        for native in (ref('PHP',1,16),ref('PHP',1,17),ref('JN3',1,15),ref('REV',12,18)):
            self.assertEqual(self.engine.convert('BibleTagsNT','org',[native]).require_single(),native)
        self.assertNotIn('GEN', BibleVersificationSystem('BibleTagsNT'))

    def test_every_native_nt_address_round_trips(self) -> None:
        counts=BibleVersificationSystem('BibleTagsNT');total=0
        for book in counts:
            for chapter in range(1,counts.getNumChapters(book)+1):
                for verse in range(1,counts.getNumVerses(book,chapter)+1):
                    native=ref(book,chapter,verse);total+=1
                    forward=self.engine.convert_passage('BibleTagsNT','org',[native])
                    self.assertEqual(forward.status,MappingStatus.EXACT,(native,forward))
                    backward=self.engine.convert('org','BibleTagsNT',forward.references)
                    self.assertEqual(backward.status,MappingStatus.EXACT)
                    self.assertEqual(backward.references,forward.source_references)
        self.assertEqual(total,7958)

if __name__=='__main__': unittest.main()
