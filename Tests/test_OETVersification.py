# SPDX-License-Identifier: MPL-2.0
"""2026-10-22: reviewed KJV OT and explicit OET source profiles."""
import unittest
from BibleOrgSys.BibleOrgSysGlobals import BOOKLIST_OT39,BOOKLIST_NT27
from BibleOrgSys.Reference.BibleVersificationMappings import get_default_mapping_engine,MappingStatus
from BibleOrgSys.Reference.BibleVersificationSystems import BibleVersificationSystem


def ref(b,c,v):return b,str(c),str(v),None


class OETMappings(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:cls.engine=get_default_mapping_engine()

    def test_ot_kjv_agrees_with_reviewed_english_passages_and_round_trips(self) -> None:
        original=BibleVersificationSystem('org')
        for book in BOOKLIST_OT39:
            for c in range(1,original.getNumChapters(book)+1):
                for v in range(1,original.getNumVerses(book,c)+1):
                    requested=(ref(book,c,v),)
                    kjv=self.engine.convert_passage('org','KJV',requested)
                    eng=self.engine.convert_passage('org','eng',requested)
                    self.assertEqual(kjv.status,MappingStatus.EXACT,(requested,kjv))
                    self.assertEqual(kjv.references,eng.references,requested)
                    inverse=self.engine.convert('KJV','org',kjv.references)
                    self.assertEqual(inverse.references,kjv.source_references,requested)

    def test_titles_and_cross_chapter_groups(self) -> None:
        for source,expected in [(ref('PSA',3,1),(ref('PSA',3,0),)),
                (ref('PSA',51,2),(ref('PSA',51,0),)),
                (ref('MAL',3,19),(ref('MAL',4,1),)),
                (ref('NUM',25,19),(ref('NUM',26,1),))]:
            m=self.engine.convert_passage('OET-LV','OET-RV',[source])
            self.assertEqual(m.status,MappingStatus.EXACT)
            self.assertEqual(m.references,expected)
        m=self.engine.convert_passage('OET-RV','OET-LV',[ref('PSA',51,0)])
        self.assertEqual(m.references,(ref('PSA',51,1),ref('PSA',51,2)))

    def test_actual_oet_nt_boundaries(self) -> None:
        for rv,lv in [(ref('PHP',1,16),(ref('PHP',1,16),)),
                      (ref('CO2',13,13),(ref('CO2',13,13),)),
                      (ref('ACT',19,41),(ref('ACT',19,40),)),
                      (ref('JN3',1,15),(ref('JN3',1,15),)),
                      (ref('REV',12,18),(ref('REV',12,18),))]:
            result=self.engine.convert_passage('OET-RV','OET-LV',[rv])
            self.assertEqual(result.status,MappingStatus.EXACT)
            self.assertEqual(result.references,lv)
        self.assertEqual(self.engine.convert('OET-RV','org',[ref('PHP',1,16)]).require_single(),ref('PHP',1,17))
        core = set(BOOKLIST_OT39+BOOKLIST_NT27)
        self.assertEqual(set(BibleVersificationSystem('OET-LV')), core | {'LAO','PSS','ODE','BAR','DNG','GES','ESG','JDT','MA1','MA2','MA3','MA4','MAN','PS2','SIR','TOB','WIS'})
        self.assertTrue(core < set(BibleVersificationSystem('OET-RV')))
        self.assertEqual(self.engine.convert('OET-RV','org',[ref('TOB',1,1)]).status,MappingStatus.EXACT)
        self.assertEqual(self.engine.convert('OET-LV','org',[ref('TOB',1,1)]).status,MappingStatus.EXACT)


if __name__=='__main__':unittest.main()
