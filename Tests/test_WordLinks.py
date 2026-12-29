"""
Tests for the links from words to original language words, i.e., unfoldingWord alignments.
"""
import json
import re
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.ESFMBible import ESFMBible
from BibleOrgSys.Formats.PickledBible import PickledBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USXXMLBible import USXXMLBible
from BibleOrgSys.Internals.InternalBible import InternalBible


END = '\\zaln-e\\*'
TOKEN_RE = re.compile( r'\\zaln-s \|.*?\\\*|\\zaln-e\\\*|\\\+?w [^|]*|\\v \d+' )

def start( word:str, strongs:str='H1' ) -> str:
    return f'\\zaln-s |x-strong="{strongs}" x-lemma="{word}L" x-morph="He,C:Vqw3ms" x-occurrence="1" x-occurrences="2" x-content="{word}"\\*'

def w( word:str ) -> str:
    return f'\\w {word}|x-occurrence="1" x-occurrences="1"\\w*'

VERSES = f'''\\v 1 {start("A","c:H1961")}{w("Now")}
{w("it")}{END}, “{start("B")}{w("sent")}{END}
{w("him")}\\f + \\fr 1:1 \\ft Or \\+w her|lemma="she"\\+w*\\f*
{start("B")}{w("away")}{END}
\\q1 {start("C")}{start("D & <E>")}{w("the")}
\\q2 \\nd {w("Lord")}\\nd*{END}{END}.”
\\v 2-3 {start("A","c:H1961")}{w("Then")}{END} {w("they")}'''

EXPECTED = [('1','1',['Now','it'],['A']), ('1','1',['sent','away'],['B']), ('1','1',['the','Lord'],['C','D & <E>']), ('1','2-3',['Then'],['A'])]


class WordLinksTestCase(unittest.TestCase):

    def setUp( self ) -> None:
        BibleOrgSysGlobals.setup( 'test_WordLinks', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        temporaryDirectory = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryDirectory.cleanup )
        self.folder = Path( temporaryDirectory.name )

    def load( self, verses:str, abbreviation:str='TST' ) -> USFMBible:
        folder = self.folder.joinpath( f'source{len( list( self.folder.iterdir() ) )}' )
        folder.mkdir()
        folder.joinpath( '08-RUT.usfm' ).write_text( f'\\id RUT\n\\usfm 3.0\n\\h Ruth\n\\mt1 Ruth\n\\c 1\n\\p\n{verses}\n', encoding='utf-8' )
        bible = USFMBible( folder, givenName='Test', givenAbbreviation=abbreviation )
        bible.load()
        return bible

    def export( self, bible, functionName:str ) -> Path:
        folder = self.folder.joinpath( functionName )
        getattr( bible, functionName )( folder )
        return folder

    def getLinks( self, bible ) -> list[tuple[str,str,list[str],list[str]]]:
        return [(link.words[0].C, link.words[0].V, [word.text for word in link.words], [word.text for word in link.sourceWords])
                    for link in bible.books['RUT'].getWordLinks()]

    def test_getWordLinks(self) -> None:
        bible = self.load( VERSES )
        self.assertEqual( self.getLinks( bible ), EXPECTED )
        book = bible.books['RUT']
        self.assertEqual( [link.index for link in book.getWordLinks( 1, 1 )], [0,1,2] )
        self.assertEqual( [link.index for link in book.getWordLinks( 1, 3 )], [3] )
        self.assertEqual( book.getWordLinks( 2 ), [] )
        source = book.getWordLinks()[0].sourceWords[0]
        self.assertEqual( (source.lemma,source.rawStrongs,source.prefixes,source.morphology,source.morphologyScheme,source.occurrence,source.occurrences,source.reference),
                            ('AL','c:H1961',['c'],'He,C:Vqw3ms','uW',1,2,None) )
        self.assertEqual( [str( number ) for number in source.strongsNumbers], ['H1961'] )
        self.assertNotIn( 'zaln', ''.join( entry.getOriginalText() or '' for entry in book._processedLines ) )

    def test_noLinks(self) -> None:
        bible = self.load( f'\\v 1 {w("One")}' )
        self.assertIsNone( bible.books['RUT']._wordLinks )
        self.assertEqual( bible.books['RUT'].getWordLinks(), [] )

    def test_exports(self) -> None:
        bible = self.load( VERSES )
        folder = self.export( bible, 'toUSFM3' )
        text = next( folder.glob( '*RUT*.usfm' ) ).read_text( encoding='utf-8' )
        self.assertEqual( TOKEN_RE.findall( text.replace( '\\+w', '\\w' ) ), TOKEN_RE.findall( VERSES.replace( '\\+w', '\\w' ) ) )

        for functionName,loadClass in (('toUSFM3',USFMBible), ('toESFM',ESFMBible), ('toUSXXML',USXXMLBible), ('toPickledBible',PickledBible)):
            with self.subTest( functionName ):
                folder = self.export( bible, functionName )
                newBible = loadClass( folder.joinpath( 'USX3Files' ) if functionName=='toUSXXML' else folder )
                newBible.load()
                self.assertEqual( self.getLinks( newBible ), EXPECTED )
                self.assertEqual( [link.sourceWords[0].attributes for link in newBible.books['RUT'].getWordLinks()],
                                    [link.sourceWords[0].attributes for link in bible.books['RUT'].getWordLinks()] )
                self.assertNotIn( 'zaln', ''.join( entry.getOriginalText() or '' for entry in newBible.books['RUT']._processedLines ) )

        data = json.loads( self.export( bible, 'toBOSJSONBible' ).joinpath( 'RUT.json' ).read_text( encoding='utf-8' ) )
        lines, sourceWords = data['processedLines'], data['sourceWords']
        self.assertEqual( [([lines[index].get( 'cleanText', lines[index]['text'] )[start:end] for index,start,end in words], [sourceWords[index]['x-content'] for index in sources])
                                for words,sources in data['wordLinks']], [(words,sources) for _C,_V,words,sources in EXPECTED] )

        self.assertNotIn( 'zaln', next( self.export( bible, 'toUSFM2' ).glob( '*RUT*.usfm' ) ).read_text( encoding='utf-8' ) )

    def test_fastFormat(self) -> None:
        for verses,expected in ((VERSES,EXPECTED), (f'\\v 1 {w("One")}',[])): # The second one mustn't still have the links from the first one
            self.load( verses ).pickleFast( self.folder.joinpath( 'fast' ) )
            newBible = InternalBible.unpickleFast( next( self.folder.joinpath( 'fast' ).glob( '*.BOSBible' ) ) )
            newBible.loadBook( 'RUT' )
            self.assertEqual( self.getLinks( newBible ), expected )

    def test_longVerse(self) -> None:
        """ A long verse can be all in one line (which our own exports do) """
        words = [f'word{chr(97+n//26)}{chr(97+n%26)}' for n in range( 120 )]
        bible = self.load( '\\v 1 ' + ' '.join( f'{start( word.upper() )}{w( word )}{END}' for word in words ) )
        self.assertEqual( self.getLinks( bible ), [('1','1',[word],[word.upper()]) for word in words] )

    def test_addedWordsAcrossVerses(self) -> None:
        """ e.g., ULT JER 48:37 -- the verse number isn't part of the added words """
        bible = self.load( f'\\v 1 {{{w("one")}\n\\v 2 {w("two")}}} {w("three")}', abbreviation='ULT' )
        entries = bible.books['RUT']._processedLines
        self.assertEqual( [entry.getCleanText() for entry in entries if entry.getMarker()=='v'], ['1','2'] )
        self.assertIn( '\\add \\w two|x-occurrence="1" x-occurrences="1"\\w*\\add* \\w three', ''.join( entry.getOriginalText() or '' for entry in entries ) )


if __name__ == '__main__':
    unittest.main()
