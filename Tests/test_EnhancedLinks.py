# SPDX-License-Identifier: GPL-3.0-or-later
"""Words and links from enhanced Paratext resources: getWords(), getWordLinks(), and which exports keep them."""
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.PTX8Bible import PTX8Bible, PTX8BibleFileCheck


class EnhancedLinksTests(unittest.TestCase):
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

    def test_words_and_links(self) -> None:
        self.source('<chapter number="1" style="c"/><para style="p">'
            '<verse pubnumber="1" style="v"/><wg target_links="a" lexical_links="SDBH:x:1">Come</wg> <wg image_links="i">now</wg> '
            '<wg target_links="a">down</wg>, <wg target_links="b"><wg target_links="c;b" lexical_links="SDBH:y:2">both</wg></wg>.</para>')
        book = self.load().books['GEN']
        self.assertEqual([(w.C, w.V, w.text, w.targetIDs) for w in book.getWords()],
                         [('1','1','Come',['a']), ('1','1','now',[]), ('1','1','down',['a']), ('1','1','both',['b','c'])])
        self.assertEqual([w.attributes for w in book.getWords()],
                         [{'x-lexical-links':'SDBH:x:1'}, {'x-image-links':'i'}, {}, {'x-lexical-links':'SDBH:y:2'}])
        self.assertEqual([(link.origin, link.text, [s.sourceID for s in link.sourceWords]) for link in book.getWordLinks('1','1')],
                         [('wordID','Come & down',['a']), ('wordID','both',['b','c'])])

    def test_only_our_own_exports_keep_the_links(self) -> None:
        self.source('<chapter number="1" style="c"/><para style="p"><verse pubnumber="1" style="v"/>'
                    '<wg target_links="a;b" lexical_links="SDBH:x:1">Two</wg> words.</para>')
        bible = PTX8BibleFileCheck(self.folder, autoLoad=True, autoLoadBooks=True)
        for function, kept in (('toUSFM2',False), ('toUSFM3',False), ('toUSXXML',False), ('toUSX2XML',False), ('toOSISXML',False),
                               ('toHTML5',False), ('toBibleDoor',False), ('toESFM',True), ('toPseudoUSFM',True), ('toBOSBCV',True)):
            with self.subTest(function):
                output = self.folder / function
                getattr(bible, function)(output)
                text = '\n'.join(p.read_text(encoding='utf-8') for p in output.rglob('*')
                                 if p.is_file() and p.suffix not in ('.zip','.gz','.bz2','.gzip'))
                self.assertIn('Two', text)
                self.assertEqual('SDBH:x:1' in text, kept)
                self.assertEqual('-links' in text, kept)
        self.assertEqual(bible.books['GEN'].getWords()[0].targetIDs, ['a','b'])

    def test_verse_numbers_inside_words_of_Jesus(self) -> None:
        self.source('<chapter number="1" style="c"/><para style="p">'
            '<verse pubnumber="1" style="v"/><char style="wj"><wg target_links="a">Go</wg>. <verse pubnumber="2" style="v"/>'
            '<wg target_links="b">Come</wg>, <char style="nd">Lord <verse pubnumber="3" style="v"/>God</char>. <verse pubnumber="4" style="v"/> </char>Last.</para>')
        bible = self.load()
        self.assertEqual([self.text(bible, verse=verse) for verse in '1234'], ['Go.', 'Come, Lord', 'God.', 'Last.'])
        self.assertEqual([(w.V, w.text) for w in bible.books['GEN'].getWords()], [('1','Go'), ('2','Come')])
        text = ' '.join(e.getOriginalText() or '' for e in bible.books['GEN']._processedLines)
        self.assertEqual((text.count('\\wj '), text.count('\\wj*')), (3, 3))


if __name__ == '__main__':
    unittest.main()
