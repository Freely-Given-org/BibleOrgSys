"""
Tests for ESFM word numbers, word tables, kinds of added words, and parallel lines.
"""
import logging
import re
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.ESFMBible import ESFMBible
from BibleOrgSys.Formats.PickledBible import PickledBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Internals.ExportHelpers import getBibleWithoutTableLinks
from BibleOrgSys.Internals.InternalBibleBook import InternalBibleBook
from bible_organisational_system import WordTable, removeESFMCodes


HEADER = '\\id RUT - Test\n\\usfm 3.1\n\\ide UTF-8\n\\rem ESFM v0.7 RUT\n\\rem WORDTABLE X_OT_word_table.tsv\n\\h Ruth\n\\toc1 Ruth\n\\toc2 Ruth\n\\toc3 Ruth\n\\mt1 Ruth\n'
TEXT = '''\\c 1
\\zalts1 Another heading; A third one
\\p
\\v 1 In¦1 the \\add ≈early days¦1\\add*, men¦2+3 \\add !(Men¦2+3)\\add* went¦4\\f + \\ft Or, \\+it left¦4\\+it*\\f* away¦4 to \\nd Yahweh¦5\\nd*.
\\v 2 ⇔ They¦4 \\add ?@Boaz\\add* \\add really\\add* said:
\\q1 ≈“Go¦4”
'''
TABLE = '''Ref\tRowType\tMorphemeRowList\tLemmaRowList\tStrongs\tMorphology\tWord\tMorphemeGlosses\tWordGloss\tRole\tTags
RUT_1:1w1\t\t1,2\t1,2\tb,3117\tR,Ncmpc\tבִּ,ימֵי֙\tin,days_of\tin=the_days_of\tS\tY-1322
RUT_1:1w2\t\t3\t3\t376\tNcmsa\tאִ֜ישׁ\t\ta_man\tS\tPElimelech;Y-1322
RUT_1:1w3\t\t4\t\t853\tTo\tאֶת\t\t\\untr DOM\\untr*\tO\t
RUT_1:2w1\t\t5,6\t4,5\tc,3212\tC,Vqw3ms\tוַ,יֵּ֨לֶךְ\tand,went\tand=he/it_went\tV\t
RUT_1:2w2\t\t7\t6\t3068\tNp\tיְהוָ֛ה\t\t\\nd YHWH\\nd*\tO\tPGod
'''
MORPHEMES = 'Ref\tOSHBid\nRUT_1:1w1a\t08Nvka\nRUT_1:1w1b\t08Nvkb\nRUT_1:1w2\t08abc\nRUT_1:1w3\t08abd\nRUT_1:2w1a\t08abea\nRUT_1:2w1b\t08abeb\nRUT_1:2w2\t08abf\n'
LEMMAS = '\ufeffLemma\tGlosses\nבְּ\tin\nיוֹם\tday\nאִישׁ\tman\nוְ\tand\nהלך\tgo\nיְהוָה\tYHWH\n'


class ESFMWordsTestCase(unittest.TestCase):

    def setUp( self ) -> None:
        BibleOrgSysGlobals.setup( 'test_ESFMWords', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        temporaryDirectory = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryDirectory.cleanup )
        self.folder = Path( temporaryDirectory.name )
        self.source = self.folder.joinpath( 'source' )
        self.source.mkdir()
        self.source.joinpath( 'X_RUT.ESFM' ).write_text( HEADER + TEXT, encoding='utf-8' )
        for name,text in (('word',TABLE),('morpheme',MORPHEMES),('lemma',LEMMAS)):
            self.source.joinpath( f'X_OT_{name}_table.tsv' ).write_text( text, encoding='utf-8' )

    def load( self, folder:Path|None=None ) -> ESFMBible:
        bible = ESFMBible( folder or self.source, givenName='Test', givenAbbreviation='TST' )
        bible.loadBooks()
        return bible

    def test_text_with_word_numbers( self ) -> None:
        """ This is what programs that need the numbers in the text should use """
        book = self.load().books['RUT']
        texts = [entry.getTextWithWordNumbers() for entry in book._processedLines if entry.getMarker() == 'v~']
        self.assertIn( 'men¦2+3', texts[0] )
        self.assertIn( 'Yahweh¦5', texts[0] )
        self.assertNotIn( '\\', texts[0] ) # No formatting
        self.assertNotIn( 'Or,', texts[0] ) # No notes
        self.assertEqual( texts[-1], '≈“Go¦4”' )
        self.assertIn( 'Or, left¦4', [extra.getTextWithWordNumbers() for entry in book._processedLines for extra in entry.getExtras() or []][0] )

    def describe( self, book:InternalBibleBook ) -> tuple[list,list,list]:
        """ Everything that we get from the ESFM codes """
        return ( [(word.C,word.V,word.text,word.tableRows,word.span,word.noteIndex) for word in book.getWords()],
                 [([word.text for word in link.words],[source.text for source in link.sourceWords]) for link in book.getWordLinks()],
                 [(span.V,span.kind,span.subtype,span.isUncertain,span.text,span.span) for span in book.getSpans()] )


    def test_words( self ) -> None:
        book = self.load().books['RUT']
        self.assertEqual( [(word.V,word.text,word.tableRows) for word in book.getWords()],
            [('1','In',[1]),('1','days',[1]),('1','men',[2,3]),('1','Men',[2,3]),('1','went',[4]),('1','away',[4]),('1','Yahweh',[5]),('1','left',[4]),('2','They',[4]),('2','Go',[4])] )
        for word in book.getWords():
            entry = book._processedLines[word.entryIndex]
            text = entry.getCleanText() if word.noteIndex is None else entry.getExtras()[word.noteIndex].cleanNoteText
            self.assertEqual( text[word.span[0]:word.span[1]], word.text )
        self.assertNotIn( '¦', ' '.join( entry.getCleanText() + ' '.join( extra.getCleanText() for extra in entry.getExtras() or [] ) for entry in book._processedLines ) )
        self.assertIn( 'men¦2+3', ' '.join( entry.getOriginalText() for entry in book._processedLines ) )


    def test_links( self ) -> None:
        bible = self.load()
        book = bible.books['RUT']
        links = book.getWordLinks( 1, 2 )
        self.assertEqual( [(link.origin,[word.text for word in link.words],[source.tableRow for source in link.sourceWords]) for link in links],
                            [('wordTable',['went','away','left','They','Go'],[4])] ) # Some of them are in verse 1
        table = bible.getWordTable( 'X_OT_word_table.tsv' )
        self.assertFalse( table.isLoaded )
        source = links[0].sourceWords[0]
        self.assertEqual( (source.text,source.lemma,source.gloss,source.rawStrongs,[str(number) for number in source.strongsNumbers],source.prefixes),
                            ('וַיֵּ֨לֶךְ','הלך','and=he/it_went','c,3212',['H3212'],['c']) )
        self.assertEqual( (source.morphology,source.morphologyScheme,source.reference,source.sourcePosition,source.sourceID,source.role), ('HC/Vqw3ms','OSHM','1:2','RUT_1:2w1','08abe','V') )
        self.assertEqual( [(morpheme.text,morpheme.lemma,morpheme.gloss,morpheme.rawStrongs,morpheme.morphology,morpheme.sourceID) for morpheme in source.morphemes],
                            [('וַ','וְ','and','c','C','08abea'),('יֵּ֨לֶךְ','הלך','went','3212','Vqw3ms','08abeb')] )
        self.assertTrue( table.isLoaded )

        men = book.getWordLinks( 1, 1 )[1]
        self.assertEqual( [(source.text,source.gloss,source.tags) for source in men.sourceWords], [('אִ֜ישׁ','a_man',[('P','Elimelech'),('Y','-1322')]),('אֶת','DOM',[])] )
        self.assertEqual( (len( table ), table.columnNames[0], table.getWord( 5 ).attributes['WordGloss']), (5,'Ref','\\nd YHWH\\nd*') )
        with self.assertRaises( IndexError ): table.getWord( 6 )
        with self.assertRaises( OSError ): len( WordTable( self.source.joinpath( 'missing.tsv' ) ) )


    def test_missing_table( self ) -> None:
        for filepath in self.source.glob( '*.tsv' ): filepath.unlink()
        bible = self.load()
        self.assertIsNone( bible.getWordTable( 'X_OT_word_table.tsv' ) )
        source = bible.books['RUT'].getWordLinks( 1, 1 )[1].sourceWords[1]
        self.assertEqual( (source.tableRow,source.text,source.lemma,source.strongsNumbers,source.morphemes), (3,None,None,[],[]) )


    def test_spans( self ) -> None:
        book = self.load().books['RUT']
        self.assertEqual( [(span.V,span.kind,span.subtype,span.isUncertain,span.text) for span in book.getSpans( 1 )],
            [('1','added','reworded',False,'early days'), ('1','added','traditionalName',False,'(Men)'),
             ('2','parallelism','swappedClauses',False,'They ?@Boaz really said:'), ('2','added','referent',True,'Boaz'), ('2','added','',False,'really'),
             ('2','parallelism','synonymous',False,'“Go”')] )
        self.assertEqual( len( book.getSpans( 1, 1 ) ), 2 )

        # The same characters don't mean anything special in USFM
        folder = self.folder.joinpath( 'usfm' )
        folder.mkdir()
        folder.joinpath( '08-RUT.usfm' ).write_text( '\\id RUT\n\\h Ruth\n\\mt1 Ruth\n\\c 1\n\\p\n\\v 1 One \\add *two\\add* three¦3.\n', encoding='utf-8' )
        bible = USFMBible( folder, givenName='Test', givenAbbreviation='TST' )
        bible.load()
        book = bible.books['RUT']
        self.assertEqual( [(span.kind,span.subtype,span.text) for span in book.getSpans()], [('added','','*two')] )
        self.assertEqual( book.getWords(), [] )
        self.assertIs( getBibleWithoutTableLinks( bible ), bible )


    def test_saved_formats( self ) -> None:
        bible = self.load()
        expected = self.describe( bible.books['RUT'] )

        bible.toESFM( self.folder.joinpath( 'esfm' ) )
        exported = next( self.folder.joinpath( 'esfm' ).glob( '*.ESFM' ) )
        self.assertEqual( exported.read_text( encoding='utf-8-sig' ), HEADER + TEXT )
        for filepath in self.source.glob( '*.tsv' ): exported.with_name( filepath.name ).write_bytes( filepath.read_bytes() )
        self.assertEqual( self.describe( self.load( exported.parent ).books['RUT'] ), expected )

        bible.toPickledBible( self.folder.joinpath( 'pickle' ) )
        pickled = PickledBible( next( self.folder.joinpath( 'pickle' ).glob( '*.zip' ) ) )
        pickled.preload()
        pickled.loadBooks()
        self.assertEqual( self.describe( pickled.books['RUT'] ), expected )

        filepath = str( self.folder.joinpath( 'RUT.BOSBible' ) )
        self.assertTrue( bible.books['RUT'].saveFast( filepath ) )
        book = InternalBibleBook( bible, 'RUT' )
        self.assertTrue( book.loadFast( filepath ) )
        self.assertEqual( self.describe( book ), expected )


    def test_other_exports( self ) -> None:
        bible = self.load()
        for functionName in ('toText','toVPL','toMarkdown','toHTML5','toOSISXML','toUSFXXML','toUSFM2','toUSFM3','toUSX2XML','toUSXXML'):
            folder = self.folder.joinpath( functionName )
            getattr( bible, functionName )( folder )
            texts = '\n'.join( filepath.read_text( encoding='utf-8-sig' ) for filepath in folder.rglob( '*' ) if filepath.suffix in ('.txt','.md','.html','.xml','.usfm','.usx') )
            text = re.sub( r'\s+', ' ', re.sub( '<[^>]*>', '', texts ) )
            text = re.sub( r'\\\+?w ([^|\\]*)\|[^\\]*\\\+?w\*', r'\1', text ) # The words have their Strong's numbers in USFM3
            with self.subTest( functionName=functionName ):
                self.assertIn( 'early days', text )
                self.assertIn( 'Boaz', text )
                self.assertNotRegex( texts, '¦|≈|⇔|@Boaz|![(]Men|WORDTABLE|ESFM v|zalt|Another heading' )
        self.assertEqual( self.describe( bible.books['RUT'] ), self.describe( self.load().books['RUT'] ) ) # The Bible itself hasn't changed

    def test_added_codes_in_notes( self ) -> None:
        """ e.g., $ means an updated measure, but it looks like money if it's left in a footnote """
        self.source.joinpath( 'X_RUT.ESFM' ).write_text( HEADER + '\\c 1\n\\p\n\\v 1 Five¦1 bags\\f + \\fr 1:1 \\ft Maybe \\add $24 kilograms\\add* or \\+add ?≈even more\\+add*.\\f* here.\n', encoding='utf-8' )
        bible = self.load()
        for functionName in ('toMarkdown','toHTML5','toOSISXML','toUSFXXML','toUSFM2','toUSFM3','toUSX2XML','toUSXXML'):
            folder = self.folder.joinpath( functionName )
            getattr( bible, functionName )( folder )
            texts = '\n'.join( filepath.read_text( encoding='utf-8-sig' ) for filepath in folder.rglob( '*' ) if filepath.suffix in ('.md','.html','.xml','.usfm','.usx') )
            with self.subTest( functionName=functionName ):
                self.assertIn( '24 kilograms', texts )
                self.assertIn( 'even more', texts )
                self.assertNotRegex( texts, r'\$24|[?≈]+even' )
        entries = getBibleWithoutTableLinks( bible ).books['RUT']._processedLines
        extras = [extra for entry in entries for extra in (entry.getExtras() or ())]
        self.assertEqual( [extra.getCleanText() for extra in extras], ['+ \\fr 1:1 Maybe 24 kilograms or even more.'] )

    def test_alternative_lines( self ) -> None:
        """ Lines like \\zalts1 are kept, and aren't errors, but other unknown markers still are """
        with self.assertNoLogs( level=logging.ERROR ): bible = self.load()
        book = bible.books['RUT']
        self.assertEqual( [entry.getCleanText() for entry in book._processedLines if entry.getMarker()=='zalts1'], ['Another heading; A third one'] )
        self.assertNotIn( 'Load Errors', book.checkResultsDictionary )
        book.checkBook()
        self.assertNotIn( 'zalt', str( book.checkResultsDictionary ) )
        remarkFolder = self.folder.joinpath( 'remark' ) # They're nested like remarks are
        remarkFolder.mkdir()
        remarkFolder.joinpath( 'X_RUT.ESFM' ).write_text( (HEADER + TEXT).replace( 'zalts1', 'rem' ), encoding='utf-8' )
        markers = [entry.getMarker() for entry in self.load( remarkFolder ).books['RUT']._processedLines]
        self.assertEqual( [entry.getMarker().replace( 'zalts1', 'rem' ) for entry in book._processedLines], markers )

        exportFolder = self.folder.joinpath( 'ESFM' )
        bible.toESFM( exportFolder )
        self.assertIn( '\\zalts1 Another heading; A third one\n', '\n'.join( filepath.read_text( encoding='utf-8-sig' ) for filepath in exportFolder.rglob( '*.ESFM' ) ) )

        self.source.joinpath( 'X_RUT.ESFM' ).write_text( (HEADER + TEXT).replace( 'zalts1', 'zaltnd' ), encoding='utf-8' )
        with self.assertLogs( level=logging.ERROR ): self.assertIn( 'Load Errors', self.load().books['RUT'].checkResultsDictionary )

    def test_remove_codes( self ) -> None:
        self.assertEqual( removeESFMCodes( '≈ and¦5 \\add ?≈a man¦2+3\\add* at 5+6' ), 'and \\add a man\\add* at 5+6' )


if __name__ == '__main__':
    BibleOrgSysGlobals.verbosityLevel = 0
    unittest.main()
