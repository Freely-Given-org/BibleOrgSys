# SPDX-License-Identifier: MPL-2.0
"""2026-10-30: Wycliffe's imported Laodiceans and English navigation.

Offline synthetic Zefania fixture: no OBD checkout or source Bible required.
The two clauses deliberately straddle the imported 15/16 boundary.
"""
from copy import deepcopy
from pathlib import Path
import pickle
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Bible import Bible
from BibleOrgSys.Formats.ZefaniaXMLBible import ZefaniaXMLBible
from BibleOrgSys.Reference.BibleVersificationMappings import (
    MappingStatus, PartialMappingError, get_default_mapping_engine,
)
from BibleOrgSys.Reference.BibleVersificationSystems import BibleVersificationSystem


def ref(verse):
    return 'LAO', '1', str(verse), None


class WycliffeMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = get_default_mapping_engine()

    def test_every_navigation_address_maps_to_the_reference_and_back(self) -> None:
        for verse in range(1, 21):
            for source, target in (('eng', 'BOSReference'), ('BOSReference', 'eng')):
                with self.subTest(verse=verse, source=source):
                    self.assertEqual(self.engine.convert(source, target, [ref(verse)]).require_single(), ref(verse))

    def test_complete_wycliffe_groups_round_trip_for_every_verse(self) -> None:
        for verse in range(1, 21):
            for other in ('eng', 'BOSReference'):
                for source, target in ((other, 'Wycliffe-Zefania'), ('Wycliffe-Zefania', other)):
                    with self.subTest(verse=verse, source=source, target=target):
                        result = self.engine.convert_passage(source, target, [ref(verse)])
                        expected = (ref(15), ref(16)) if verse in (15, 16) else (ref(verse),)
                        self.assertEqual(result.status, MappingStatus.EXACT)
                        self.assertEqual(result.references, expected)
                        self.assertEqual(result.source_references, expected)
                        self.assertEqual(result.is_expanded, verse in (15, 16))
                        reverse = self.engine.convert(target, source, result.references)
                        self.assertEqual(reverse.references, expected)
                        self.assertEqual(reverse.status, MappingStatus.EXACT)

    def test_strict_singleton_never_claims_a_split_clause_is_a_whole_verse(self) -> None:
        for source, target in (('eng', 'Wycliffe-Zefania'), ('Wycliffe-Zefania', 'eng')):
            for verse in (15, 16):
                result = self.engine.convert(source, target, [ref(verse)])
                self.assertEqual(result.status, MappingStatus.PARTIAL)
                self.assertFalse(result.references)
                with self.assertRaises(PartialMappingError):
                    result.require_single()

    def test_no_invented_titles_suffixes_chapters_or_extra_verses(self) -> None:
        for system in ('eng', 'Wycliffe-Zefania'):
            for address in (ref(0), ref(21), ('LAO', '2', '1', None), ('LAO', '1', '15', 'a')):
                with self.subTest(system=system, address=address):
                    result = self.engine.convert(system, 'BOSReference', [address])
                    expected = MappingStatus.UNSUPPORTED if address[2] == '0' or address[3] else MappingStatus.INVALID
                    self.assertEqual(result.status, expected)
                    self.assertFalse(result.references)
        self.assertEqual(BibleVersificationSystem('Wycliffe-Zefania').getNumVerses('LAO', 1), 20)

    def test_other_books_preserve_obds_previous_vulgate_declaration_and_gaps(self) -> None:
        # The profile's materialized baseline must not silently diverge from vul.
        native = deepcopy(self.engine._definitions['Wycliffe-Zefania'])
        baseline = deepcopy(self.engine._definitions['vul'])
        for definition in (native, baseline):
            definition['identityBooks'].pop('LAO', None)
            definition['mappedVerses'] = {s:t for s,t in definition['mappedVerses'].items()
                                          if not s.startswith('LAO ')}
            definition['groupMappings'] = [g for g in definition.get('groupMappings', [])
                                            if not isinstance(g['source'],str) or not g['source'].startswith('LAO ')]
        self.assertEqual(native, baseline)
        self.assertEqual(self.engine.convert('eng', 'Wycliffe-Zefania', [('MRK',9,2)]).require_single(),
                         ('MRK','9','1',None))
        for source, target, address in (('eng','Wycliffe-Zefania',('TOB',1,1)),
                                       ('Wycliffe-Zefania','eng',('SIR',1,1)),
                                       ('eng','org',ref(1)),
                                       ('vul','BOSReference',('EZ6',1,1))):
            with self.subTest(source=source, address=address):
                self.assertEqual(self.engine.convert(source,target,[address]).status,MappingStatus.UNSUPPORTED)
        self.assertEqual(self.engine.convert('org','eng',[ref(1)]).status,MappingStatus.INVALID)


class WycliffeLoadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.preloadCommonData()

    def test_zefania_book_84_retrieves_all_twenty_verses(self) -> None:
        with TemporaryDirectory() as folder, patch.object(BibleOrgSysGlobals,'verbosityLevel',0):
            path = Path(folder, 'wycliffe-fixture.xml')
            words = {v:f'Fixture-{v}.' for v in range(1,21)}
            words.update({15:'Qualities begin.',16:'Qualities finish. Retain the teaching.',17:'Peace follows.'})
            path.write_text('<XMLBIBLE biblename="Synthetic Wycliffe fixture">'
                '<BIBLEBOOK bnumber="84" bname="Epistle to the Laodiceans" bsname="EpLao">'
                '<CHAPTER cnumber="1">' + ''.join(f'<VERS vnumber="{v}">{words[v]}</VERS>'
                for v in range(1,21)) + '</CHAPTER></BIBLEBOOK></XMLBIBLE>', encoding='utf-8')
            bible = ZefaniaXMLBible(path, 'Synthetic Wycliffe fixture', 'Wycl')
            bible.setVersificationSystem('vul')
            bible.load()
            self.assertIn('LAO', bible)
            bible.setVersificationSystem('Wycliffe-Zefania')
            for verse in range(1,21):
                with self.subTest(verse=verse):
                    passage = bible.getMappedPassage('eng', [ref(verse)], expandGroups=True)
                    self.assertEqual(passage.mapping.status, MappingStatus.EXACT)
                    text = ' '.join(e.getCleanText() for p in passage.portions for e in p.entries)
                    expected = (15,16) if verse in (15,16) else (verse,)
                    self.assertEqual(tuple(p.reference for p in passage.portions),
                                     tuple(('LAO','1',str(v)) for v in expected))
                    for v in expected:
                        self.assertIn(words[v], text)
                    if verse in (15,16):
                        self.assertNotIn(words[17], text)
                        self.assertTrue(passage.mapping.is_expanded)

    def test_cached_old_declaration_can_be_refreshed(self) -> None:
        bible = pickle.loads(pickle.dumps(Bible(versification='vul')))
        bible.setVersificationSystem('Wycliffe-Zefania')
        result = bible.convertFromReferenceVersification('LAO',1,15,detailed=True)
        self.assertEqual(result.status, MappingStatus.PARTIAL)
        self.assertEqual(bible.convertFromReferenceVersification('LAO',1,17),ref(17))


if __name__ == '__main__':
    unittest.main()
