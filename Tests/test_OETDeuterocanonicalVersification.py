# SPDX-License-Identifier: MPL-2.0
"""OET-RV DC regression tests, reviewed 2026-10-29.

Expected counts and passage boundaries are independent, fixed expectations from
the reviewed ESFM inventory. No OET checkout, Bible resource collection or
network access is needed. Small synthetic ESFM fixtures exercise native loading
and retrieval as well as the mapping engine.
"""
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.ESFMBible import ESFMBible
from BibleOrgSys.Reference.BibleVersificationMappings import (
    MappingStatus, UnsupportedMappingError, VerseRef, get_default_mapping_engine,
)
from BibleOrgSys.Reference.BibleVersificationSystems import BibleVersificationSystem
from BibleOrgSys.Reference.Converters.BibleVersificationMappingsConverter import load_bundle


DC_COUNTS = {
    'BAR': [22,35,37,37,9,73],
    'DNG': [21,49,97,37,31,28,28,27,27,21,45,13,64,42],
    'GES': [58,30,24,63,73,34,15,96,55],
    'LES': [40,48,36,52,56,59,140,63,47,59,46,51,58,48,63,78],
    'ESG': [22,23,15,47,14,14,10,17,32,14],
    'JDT': [16,28,10,15,24,21,32,36,14,23,23,20,20,19,13,25],
    'MA1': [64,70,60,61,68,63,50,32,73,89,74,53,53,49,41,24],
    'MA2': [36,32,40,50,27,31,42,36,29,38,38,45,26,46,39],
    'MA3': [29,33,30,21,51,41,23],
    'MA4': [35,24,21,26,38,35,25,29,32,21,27,20,27,20,32,25,24,24],
    'MAN': [15], 'PS2': [7],
    'SIR': [30,18,31,31,15,37,36,19,18,31,34,18,26,27,20,30,32,33,30,32,
            28,27,28,34,26,29,30,26,28,25,31,24,33,26,20,26,31,34,35,30,
            24,25,33,23,26,20,25,25,16,29,30],
    'TOB': [22,14,17,21,22,17,18,21,6,12,19,22,18,15],
    'WIS': [16,24,19,20,23,25,30,21,18,21,26,27,19,31,19,29,21,25,22],
}


def refs(book, chapter, first, last=None) -> tuple[tuple, ...]:
    return tuple((book,str(chapter),str(v),None) for v in range(first,(last or first)+1))


class OETDeuterocanonicalMappings(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = get_default_mapping_engine()
        cls.profile = next(p for p in load_bundle()['additionalMappings'] if p['name']=='OET-RV')

    def test_all_fifteen_books_have_the_observed_native_counts(self) -> None:
        system = BibleVersificationSystem('OET-RV')
        self.assertEqual(set(system),set(BibleOrgSysGlobals.BOOKLIST_OT39
            +BibleOrgSysGlobals.BOOKLIST_NT27)|set(DC_COUNTS)|{'LAO'})
        self.assertEqual(len(set(system)),82)
        for book,counts in DC_COUNTS.items():
            with self.subTest(book=book):
                self.assertEqual(system.getNumChapters(book),len(counts))
                self.assertEqual([system.getNumVerses(book,c) for c in range(1,len(counts)+1)],counts)
        self.assertEqual(set(DC_COUNTS)-set(BibleVersificationSystem('OET-LV')),{'LES'})

    def test_verified_passages_in_both_directions(self) -> None:
        # These expectations explicitly distinguish the actual RV from the
        # generic English columns in the Copenhagen sniffing rules.
        cases = [
            (refs('BAR',3,34),refs('BAR',3,34,35)),
            (refs('BAR',3,37),refs('BAR',3,38)),
            (refs('BAR',6,50,51),refs('LJE',1,50)),
            (refs('BAR',6,73),refs('LJE',1,72)),
            (refs('JDT',16,1),refs('JDT',15,14)),
            (refs('JDT',16,7),refs('JDT',16,6)),
            (refs('JDT',16,8),refs('JDT',16,7,8)),
            (refs('JDT',16,9),refs('JDT',16,9)),
            (refs('MA4',7,24),refs('MA4',8,1)),
            (refs('MA4',7,25)+refs('MA4',8,1),refs('MA4',8,2)),
            (refs('MA4',8,2),refs('MA4',8,3)),
            (refs('MA4',8,28,29),refs('MA4',8,29)),
            (refs('MA4',12,14,15),refs('MA4',12,14)),
            (refs('MA4',12,20),refs('MA4',12,19)),
            (refs('WIS',17,9,10),refs('WIS',17,9)),
            (refs('WIS',17,21),refs('WIS',17,20)),
            (refs('GES',1,10),refs('GES',1,10,11)),
            (refs('GES',1,12,14),refs('GES',1,13,14)),
            (refs('GES',1,58),refs('GES',1,55)),
            (refs('GES',2,13),refs('GES',2,9,10)),
            (refs('GES',2,28,29),refs('GES',2,23,24)),
            (refs('GES',2,30),refs('GES',2,25,26)),
            (refs('GES',5,58,60),refs('GES',5,56,57)),
            (refs('GES',5,73),refs('GES',5,70,71)),
            (refs('GES',6,8,9),refs('GES',6,8)),
            (refs('GES',8,92),refs('GES',8,89)),
            (refs('GES',8,93,94),refs('GES',8,90)),
            (refs('GES',8,96),refs('GES',8,92)),
            (refs('SIR',35,4,5),refs('SIR',35,4)),
            (refs('SIR',35,12),refs('SIR',35,11,12)),
            (refs('SIR',35,18),refs('SIR',35,19,21)),
            (refs('SIR',35,20),refs('SIR',35,24)),
            (refs('SIR',36,1,2),refs('SIR',36,1)),
            (refs('SIR',36,17),refs('SIR',36,16,17)),
            (refs('SIR',36,26),refs('SIR',36,26,27)),
            (refs('SIR',41,18,21),refs('SIR',41,18,23)),
            (refs('SIR',41,22),refs('SIR',41,24,25)),
            (refs('SIR',41,24),refs('SIR',41,27)),
            (refs('TOB',5,8),refs('TOB',5,8,9)),
            (refs('TOB',5,22),refs('TOB',5,23)),
            (refs('TOB',6,5),refs('TOB',6,5,6)),
            (refs('TOB',6,10,12),refs('TOB',6,11,13)),
            (refs('TOB',6,16,17),refs('TOB',6,17,19)),
            (refs('TOB',7,8),refs('TOB',7,7,9)),
            (refs('TOB',7,18),refs('TOB',7,17)),
            (refs('TOB',10,12),refs('TOB',10,12,13)),
            (refs('TOB',11,1,2),refs('TOB',10,14)+refs('TOB',11,1,2)),
            (refs('TOB',13,11),refs('TOB',13,13)),
            (refs('TOB',13,13,15),refs('TOB',13,15,16)),
            (refs('TOB',13,16,17),refs('TOB',13,17)),
            (refs('TOB',13,18),refs('TOB',13,18)),
            (refs('LES',7,140),refs('LES',7,140)),
            (refs('PS2',1,7),refs('PS2',1,7)),
        ]
        for native,original in cases:
            for source,target,left,right in [('OET-RV','org',native,original),
                    ('org','OET-RV',original,native)]:
                with self.subTest(source=source,reference=left):
                    result = self.engine.convert(source,target,left)
                    self.assertEqual(result.status,MappingStatus.EXACT,result)
                    self.assertEqual(result.references,right)

    def test_incomplete_groups_stay_partial_until_explicit_expansion(self) -> None:
        for source,target,part,complete,mapped in [
                ('OET-RV','org',refs('MA4',7,25),refs('MA4',7,25)+refs('MA4',8,1),refs('MA4',8,2)),
                ('OET-RV','org',refs('GES',5,58),refs('GES',5,58,60),refs('GES',5,56,57)),
                ('org','OET-RV',refs('SIR',41,20),refs('SIR',41,18,23),refs('SIR',41,18,21)),
                ('OET-RV','org',refs('TOB',7,11),refs('TOB',7,11,12),refs('TOB',7,11,12))]:
            with self.subTest(source=source,reference=part):
                strict = self.engine.convert(source,target,part)
                self.assertEqual(strict.status,MappingStatus.PARTIAL)
                expanded = self.engine.convert_passage(source,target,part)
                self.assertEqual(expanded.status,MappingStatus.EXACT)
                self.assertEqual(expanded.source_references,complete)
                self.assertEqual(expanded.references,mapped)

    def test_exhaustive_native_validation_and_supported_round_trips(self) -> None:
        excluded = {('ESG',4,6),('ESG',9,5),('ESG',9,30)}
        checked = 0
        for book,counts in DC_COUNTS.items():
            for chapter,count in enumerate(counts,1):
                for verse in range(1,count+1):
                    requested = refs(book,chapter,verse)
                    native = self.engine.convert('OET-RV','OET-RV',requested)
                    if (book,chapter,verse) in excluded:
                        self.assertEqual(native.status,MappingStatus.UNSUPPORTED)
                        self.assertIn('EXCLUDED_VERSE',{d.code for d in native.diagnostics})
                        continue
                    self.assertEqual(native.status,MappingStatus.EXACT,(requested,native))
                    self.assertEqual(native.references,requested)
                    mapped = self.engine.convert_passage('OET-RV','org',requested)
                    pending = (book=='DNG' and chapter<=12 or book=='ESG' and (
                        (chapter,verse) in {(1,1),(3,13),(5,1),(5,2),(8,12)}
                        or chapter==4 and verse>=17 or chapter==10 and verse>=3)
                        or book=='TOB' and chapter==13 and 6<=verse<=10)
                    absent = book=='SIR' and (chapter,verse) in ((20,32),(23,28))
                    if pending or absent:
                        self.assertEqual(mapped.status,MappingStatus.UNSUPPORTED,(requested,mapped))
                        codes = {d.code for d in mapped.diagnostics}
                        self.assertEqual('NO_REFERENCE_COUNTERPART' in codes,absent)
                        continue
                    self.assertEqual(mapped.status,MappingStatus.EXACT,(requested,mapped))
                    inverse = self.engine.convert('org','OET-RV',mapped.references)
                    self.assertEqual(inverse.status,MappingStatus.EXACT,(requested,inverse))
                    self.assertEqual(inverse.references,mapped.source_references,requested)
                    checked += 1
        self.assertEqual(checked,6489)

    def test_unreviewed_book_and_tobit_bridges_cannot_be_reversed(self) -> None:
        for requested in [refs('ESG',1,1),refs('DNG',3,1),refs('TOB',13,8)]:
            result = self.engine.convert('BOSReference','OET-RV',requested)
            self.assertEqual(result.status,MappingStatus.UNSUPPORTED,result)
        # Adding expanded Daniel must not make existing DAN return two RV books.
        self.assertEqual(self.engine.convert('org','OET-RV',refs('DAN',1,1)).require_single(),
                         refs('DAN',1,1)[0])

    def test_psalm_151_title_is_a_declared_native_address(self) -> None:
        # The RV PS2 file has a \d title before verse 1, as the LXX reference does.
        title = VerseRef('PS2','1','0')
        self.assertIn('PS2 1:0',self.profile['definition']['verseZeroReferences'])
        for target in ('OET-RV','org'):
            result = self.engine.convert('OET-RV',target,[title])
            self.assertFalse([d.code for d in result.diagnostics if d.code=='UNDECLARED_TITLE'])
            self.assertEqual(result.references,(title,))

    def test_provenance_and_source_storage_are_bundled_without_source_dependency(self) -> None:
        review = self.profile['evidence']['deuterocanonicalReview']
        self.assertEqual(review['date'],'2026-10-29')
        self.assertEqual({item['bosBook'] for item in review['sourceFiles']},set(DC_COUNTS))
        for item in review['sourceFiles']+review['referenceWitnesses']:
            self.assertFalse(Path(item['path']).is_absolute())
            self.assertRegex(item['sha256'],r'^[0-9a-f]{64}$')
        stored = {b for item in review['sourceFiles'] for b in item['storedVerseBridges']}
        self.assertEqual(stored,{'MA4 8:28-29','SIR 11:15-16','SIR 16:15-16',
            'SIR 19:18-19','SIR 22:9-10','SIR 26:19-27'})
        self.assertEqual(self.profile['version'],'5')
        self.assertEqual(self.profile['referenceVersion'],'1-draft')
        self.assertNotIn('/srv/',json.dumps(review))


class OETDeuterocanonicalLoading(unittest.TestCase):
    def setUp(self) -> None:
        temporary = TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        for name,value in [('maxProcesses',1),('verbosityLevel',0)]:
            p = patch.object(BibleOrgSysGlobals,name,value);p.start();self.addCleanup(p.stop)
        logging.disable(logging.CRITICAL);self.addCleanup(logging.disable,logging.NOTSET)
        # BOS-code filenames and USFM IDs; text is synthetic.
        fixtures = {
            'GES': ('1ES','\\c 2\n\\p\n\\v 30 Last-verse¦30.\n'),
            'LES': ('2ES','\\c 7\n\\p\n\\v 140 Long-chapter¦140.\n'),
            'DNG': ('DAG','\\c 14\n\\p\n\\v 42 Native-Daniel¦42.\n'),
            'ESG': ('ESG','\\c 4\n\\p\n\\v 47 Native-Esther¦47.\n'),
            'BAR': ('BAR','\\c 6\n\\p\n\\v 50 First-half¦50.\n\\v 51 Second-half¦51.\n'),
            'MA4': ('4MA','\\c 7\n\\p\n\\v 25 Before-boundary¦25.\n\\c 8\n\\p\n'
                    '\\v 1 After-boundary¦1.\n\\v 28-29 Stored-bridge¦28.\n'),
            'TOB': ('TOB','\\c 13\n\\p\n\\v 8 Unverified-numbering¦8.\n'),
        }
        for filename,(book,body) in fixtures.items():
            (self.folder/f'OET-RV_{filename}.ESFM').write_text(f'\\id {book}\n\\h {book}\n{body}',encoding='utf-8')
        self.bible = ESFMBible(self.folder,versification='OET-RV')
        self.bible.preload()

    @staticmethod
    def text(passage):
        return ' '.join(e.getOriginalText() for p in passage.portions for e in p.entries
                        if e.getMarker()=='v~')

    def test_loader_resolves_dc_and_native_addition_books(self) -> None:
        for book,chapter,verse in [('GES',2,30),('LES',7,140),('DNG',14,42),('ESG',4,47),('TOB',13,8)]:
            with self.subTest(book=book):
                result = self.bible.getMappedPassage('OET-RV',refs(book,chapter,verse))
                self.assertEqual(result.mapping.status,MappingStatus.EXACT)
                self.assertEqual(result.native_references,refs(book,chapter,verse))
                self.assertIn('¦',self.text(result))

    def test_mapped_loading_keeps_both_sides_of_merges_and_cross_chapter_text(self) -> None:
        for requested,expected,words in [
            (refs('LJE',1,50),refs('BAR',6,50,51),('First-half','Second-half')),
            (refs('MA4',8,2),refs('MA4',7,25)+refs('MA4',8,1),('Before-boundary','After-boundary')),
            (refs('MA4',8,29),refs('MA4',8,28,29),('Stored-bridge',))]:
            with self.subTest(requested=requested):
                result = self.bible.getMappedPassage('org',requested,expandGroups=True)
                self.assertEqual(result.mapping.status,MappingStatus.EXACT)
                self.assertEqual(result.native_references,expected)
                for word in words:self.assertEqual(self.text(result).count(word),1)

    def test_allow_absent_does_not_hide_unknown_reference_bridges(self) -> None:
        for requested in [refs('ESG',1,1),refs('DNG',3,1),refs('TOB',13,8)]:
            with self.subTest(requested=requested),self.assertRaises(UnsupportedMappingError):
                self.bible.getMappedPassage('BOSReference',requested,allowAbsent=True)


if __name__=='__main__':unittest.main()
