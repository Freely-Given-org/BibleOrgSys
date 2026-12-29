# SPDX-License-Identifier: MPL-2.0
"""Enhanced Paratext resources: real imports, link retention, and diagnostics."""
import logging
from pathlib import Path
import pickle
from tempfile import TemporaryDirectory
import unittest

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.PTX8Bible import PTX8Bible, PTX8BibleFileCheck
from BibleOrgSys.Formats.USXXMLBible import USXXMLBible


class EnhancedUSXTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.preloadCommonData()

    def setUp(self) -> None:
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        (self.folder / 'Settings.xml').write_text(
            '<ScriptureText><Name>TEST+</Name><FullName>Test</FullName>'
            '<Encoding>65001</Encoding><Versification>4</Versification></ScriptureText>')

    def source(self, body, *, enhanced:bool=True, book:str='GEN') -> Path:
        wrapper = f'<usx_book code="{book}" style="id">' if enhanced else ''
        end = '</usx_book>' if enhanced else ''
        path = self.folder / f'{book}.usx'
        path.write_text(f'<usx version="2.6">{wrapper}<book code="{book}" style="id"/>'
                        f'{body}{end}</usx>', encoding='utf-8')
        return path

    def load(self, loader=PTX8Bible, book:str='GEN'):
        bible = loader(str(self.folder))
        bible.preload()
        bible.loadBook(book)
        return bible

    def text(self, bible, chapter:str='1', verse:str='1'):
        entries, _ = bible.getContextVerseData(('GEN',chapter,verse))
        return ' '.join(e.getCleanText() for e in entries if e.getMarker() in ('v~','p~','vw','d'))

    def test_word_groups_keep_punctuation_multiple_targets_and_note_context(self) -> None:
        path = self.source('<chapter number="1" style="c"/><para style="p">'
            '<verse pubnumber="1" style="v"/><wg target_links="a;b" lexical_links="SDBH:x:1">In</wg> '
            '<char style="nd"><wg target_links="c">God</wg></char>, '
            '<wg target_links="d">we</wg> <wg target_links="e">trust</wg>.'
            '<note style="f" caller="+"><char style="ft"><wg target_links="note">Note</wg></char></note>'
            '</para>')
        original = path.read_bytes()
        bible = self.load()
        self.assertEqual(self.text(bible), 'In God, we trust.')
        groups = bible.books['GEN'].enhancedWordGroups[('1','1')]
        self.assertEqual([g['text'] for g in groups], ['In','God','we','trust','Note'])
        self.assertEqual(groups[0]['attributes'], {'target_links':'a;b','lexical_links':'SDBH:x:1'})
        self.assertEqual(groups[-1]['context'], 'note')
        restored = pickle.loads(pickle.dumps(bible))
        self.assertEqual(restored.books['GEN'].enhancedWordGroups, bible.books['GEN'].enhancedWordGroups)
        self.assertEqual(path.read_bytes(), original)

    def test_note_after_chapter_does_not_hide_the_chapter_from_iteration(self) -> None:
        self.source('<chapter number="5" style="c"/>'
                    '<note style="f" caller="+"><char style="ft">Chapter note.</char></note>'
                    '<para style="p"><verse pubnumber="1" style="v"/>Body.</para>')
        bible = self.load()
        self.assertEqual(bible.getNumVerses('GEN','5'), 1)
        self.assertEqual(self.text(bible, '5', '1'), 'Body.')

    def test_top_level_hebrew_groups_and_chapter_end_milestones(self) -> None:
        self.source('<chapter number="1" style="c" sid="GEN 1"/>'
                    '<verse pubnumber="1" style="v" sid="GEN 1:1"/>'
                    '<wg target_links="a">בְּ</wg><wg target_links="b">רֵאשִׁית</wg> '
                    '<wg target_links="c">אֱלֹהִים</wg>.'
                    '<verse eid="GEN 1:1"/><chapter eid="GEN 1"/>')
        bible = self.load(USXXMLBible)
        self.assertEqual(self.text(bible), 'בְּרֵאשִׁית אֱלֹהִים.')
        self.assertEqual(len(bible.books['GEN'].enhancedWordGroups[('1','1')]), 3)

    def test_sid_supplies_native_address_when_pubnumber_is_a_display_label(self) -> None:
        self.source('<chapter number="7" style="c"/><para style="p">'
                    '<verse pubnumber="36 [106]" style="v" sid="GEN 7:106"/>'
                    '<wg target_links="a">Text</wg>.</para>')
        bible = self.load()
        self.assertEqual(self.text(bible,'7','106'), 'Text.')
        self.assertIn(('7','106'), bible.books['GEN'].enhancedWordGroups)

    def test_bridge_labels_are_preserved(self) -> None:
        self.source('<chapter number="1" style="c"/><para style="p">'
                    '<verse pubnumber="1-2" style="v"/><wg target_links="a;b">Both</wg>.</para>')
        bible = self.load()
        self.assertEqual(self.text(bible,verse='2'), 'Both.')
        self.assertIn(('1','1-2'), bible.books['GEN'].enhancedWordGroups)

    def test_consecutive_comma_bridge_and_heading_with_previous_chapter_vid(self) -> None:
        self.source('<chapter number="2" style="c"/><para style="s1" vid="GEN 1:31">Heading</para>'
                    '<para style="p"><verse pubnumber="7,8" style="v"/>'
                    '<wg target_links="a;b">Combined</wg>.</para>')
        bible = self.load()
        self.assertEqual(self.text(bible,'2','8'), 'Combined.')
        self.assertIn(('2','7-8'), bible.books['GEN'].enhancedWordGroups)

    def test_ambiguous_or_conflicting_addresses_fail_instead_of_reusing_previous_verse(self) -> None:
        for attrs in ('pubnumber="36 [106]"', 'pubnumber="1,3"', 'number="2" sid="GEN 1:1"'):
            with self.subTest(attrs=attrs):
                self.source(f'<chapter number="1" style="c"/><para style="p">'
                            f'<verse {attrs} style="v"/><wg target_links="a">Text</wg>.</para>')
                with self.assertRaises(ValueError): self.load()

    def test_malformed_xml_reports_the_source_filename(self) -> None:
        path = self.source('<chapter number="1" style="c"/><para style="p">'
                           '<verse pubnumber="1" pubnumber="2" style="v"/>Text.</para>')
        with self.assertRaisesRegex(ValueError, 'Cannot parse USX source .*GEN.usx.*duplicate attribute'):
            self.load()

    def test_paratext_detection_and_worker_loading(self) -> None:
        self.source('<chapter number="1" style="c"/><para style="p">'
                    '<verse pubnumber="1" style="v"/><wg target_links="a">Text</wg>.</para>')
        bible = PTX8BibleFileCheck(self.folder, autoLoad=True)
        self.assertIsInstance(bible, PTX8Bible)
        book = pickle.loads(pickle.dumps(bible._loadBookMP(('GEN','GEN.usx'))))
        self.assertEqual(book.enhancedWordGroups[('1','1')][0]['attributes']['target_links'], 'a')

    def test_ordinary_usx_still_loads_and_custom_versification_is_not_guessed(self) -> None:
        self.source('<chapter number="1" style="c"/><para style="p">'
                    '<verse number="1" style="v"/>Ordinary text.</para>', enhanced=False)
        (self.folder/'custom.vrs').write_text('GEN 1:2\n')
        bible = self.load()
        self.assertEqual(self.text(bible), 'Ordinary text.')
        self.assertIsNone(bible.books['GEN'].enhancedWordGroups)
        self.assertIsNone(bible.getVersificationSystemName())


if __name__ == '__main__':
    unittest.main()
