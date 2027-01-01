"""
Tests that Strong's numbers are exported even if they're not in the attributes of the words in the source,
    i.e., if they come from an ESFM word table, from unfoldingWord alignments, or from numbers by themselves (e.g., from MyBible modules).
"""
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.ESFMBible import ESFMBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USFXXMLBible import USFXXMLBible
from BibleOrgSys.Internals.ExportStrongs import getBibleWithStrongsNumbers


HEADER = '\\id RUT - Test\n\\usfm 3.0\n\\ide UTF-8\n\\h Ruth\n\\toc1 Ruth\n\\toc2 Ruth\n\\toc3 Ruth\n\\mt1 Ruth\n\\c 1\n\\p\n'
ESFM_HEADER = HEADER.replace( '\\h ', '\\rem ESFM v0.7 RUT\n\\rem WORDTABLE X_OT_word_table.tsv\n\\h ' )
ESFM_TEXT = '\\v 1 In¦1 the¦1 \\add ≈early days¦1\\add*, big men¦2+3\\f + \\ft Or, people¦2\\f* went¦4 to \\nd Yahweh¦5\\nd*¦5 the¦6 end.\n'
TABLE = 'Ref\tMorphemeRowList\tStrongs\tWord\nRUT_1:1w1\t\tb,3117\tx\nRUT_1:1w2\t\t1254 a\tx\nRUT_1:1w3\t\t853\tx\nRUT_1:1w4\t\tc,3212\tx\nRUT_1:1w5\t\t3068\tx\nRUT_1:1w6\t\t\tx\n'

def w( word:str, attributes:str='' ) -> str: return f'\\w {word}|{attributes}x-occurrence="1" x-occurrences="1"\\w*'
def aligned( number:str, words:str ) -> str: return f'\\zaln-s |x-strong="{number}" x-lemma="x" x-occurrence="1" x-occurrences="1" x-content="x"\\*{words}\\zaln-e\\*'


class ExportStrongsTestCase( unittest.TestCase ):

    def setUp( self ) -> None:
        BibleOrgSysGlobals.setup( 'test_ExportStrongs', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        temporaryDirectory = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryDirectory.cleanup )
        self.folder = Path( temporaryDirectory.name )

    def load( self, text:str, isESFM:bool=False ):
        source = self.folder.joinpath( 'source' )
        source.mkdir()
        source.joinpath( 'X_RUT.ESFM' if isESFM else '08-RUT.usfm' ).write_text( (ESFM_HEADER if isESFM else HEADER) + text, encoding='utf-8' )
        if isESFM: source.joinpath( 'X_OT_word_table.tsv' ).write_text( TABLE, encoding='utf-8' )
        bible = (ESFMBible if isESFM else USFMBible)( source, givenName='Test', givenAbbreviation='TST' )
        bible.loadBooks()
        return bible

    def export( self, bible, functionName:str, suffix:str ) -> str:
        folder = self.folder.joinpath( functionName )
        folder.mkdir()
        getattr( bible, functionName )( folder )
        filepath = next( folder.rglob( f'*{suffix}' ) )
        if suffix != '.SQLite3': return filepath.read_text( encoding='utf-8-sig' )
        connection = sqlite3.connect( filepath )
        self.addCleanup( connection.close )
        return '\n'.join( text for (text,) in connection.execute( 'SELECT text FROM verses' ) )

    def checkConsistent( self, bible ) -> None:
        """ The attributes have to be straight after the right words """
        for bookObject in bible.books.values():
            for entry in bookObject._processedLines:
                for extra in entry.getExtras() or []:
                    if extra.getType() == 'ww': self.assertTrue( entry.getAdjustedText()[:extra.getIndex()].endswith( extra.getText().partition( '|' )[0] ) )
            for word in bookObject.getWords():
                if word.noteIndex is None: self.assertEqual( bookObject._processedLines[word.entryIndex].getCleanText()[slice( *word.span )], word.text )


    def test_word_table( self ) -> None:
        bible = self.load( ESFM_TEXT, isESFM=True )
        self.checkConsistent( getBibleWithStrongsNumbers( bible ) )
        expected = '\\v 1 \\w In the|strong="H3117"\\w* \\add early \\+w days|strong="H3117"\\+w*\\add*, big \\w men|strong="H1254a,H853"\\w*\\f + \\ft Or, people\\f* ' \
                    '\\w went|strong="H3212"\\w* to \\nd \\+w Yahweh|strong="H3068"\\+w*\\nd* the end.'
        self.assertIn( expected, self.export( bible, 'toUSFM3', '.usfm' ) )
        self.assertIn( '<char style="w" strong="H3212">went</char>', self.export( bible, 'toUSXXML', '.usx' ) )
        self.assertIn( '<w lemma="strong:H3212">went</w>', self.export( bible, 'toOSISXML', '.xml' ) )
        self.assertIn( '<w s="H3117">In the</w> <add>early <w s="H3117">days</w></add>, big <w s="H1254a,H853">men</w><f ', self.export( bible, 'toUSFXXML', '.xml' ) )
        self.assertIn( 'went<WH3212>', self.export( bible, 'totheWord', '.ot' ) )
        self.assertIn( 'went<S>3212</S>', self.export( bible, 'toMyBible', '.SQLite3' ) )

        ESFM = self.export( bible, 'toESFM', '.ESFM' ) # It already has the word numbers
        self.assertEqual( ESFM, ESFM_HEADER + ESFM_TEXT )
        self.assertEqual( len( bible.books['RUT'].getWords() ), 9 ) # The Bible itself hasn't changed


    def test_note_inside_phrase( self ) -> None:
        bible = self.load( '\\v 1 In¦1 the¦1\\f + \\ft Or, those\\f* days¦1.\n', isESFM=True )
        self.checkConsistent( getBibleWithStrongsNumbers( bible ) )
        self.assertIn( '\\w In the|strong="H3117"\\w*\\f + \\ft Or, those\\f* \\w days|strong="H3117"\\w*.', self.export( bible, 'toUSFM3', '.usfm' ) )


    def test_custom_markers( self ) -> None:
        """ Standalone ones, e.g., \\z1 aren't fields that other fields can be nested in """
        bible = self.load( '\\v 1 \\z1 In¦1 the¦1 \\z1hilite days¦1\\z1hilite* went¦4 \\add to Yahweh¦5\\add*.\n', isESFM=True )
        self.checkConsistent( getBibleWithStrongsNumbers( bible ) )
        self.assertIn( '\\z1 \\w In the|strong="H3117"\\w* \\z1hilite \\+w days|strong="H3117"\\+w*\\z1hilite* \\w went|strong="H3212"\\w* \\add to \\+w Yahweh|strong="H3068"\\+w*\\add*.',
                        self.export( bible, 'toUSFM3', '.usfm' ) )
        haggai = self.export( bible, 'toHaggaiXML', '.xml' )
        self.assertIn( '<GRAM str="3212">went</GRAM>', haggai )
        self.assertNotIn( '\\', haggai )


    def test_missing_word_table( self ) -> None:
        bible = self.load( ESFM_TEXT, isESFM=True )
        self.folder.joinpath( 'source', 'X_OT_word_table.tsv' ).unlink()
        self.assertIs( getBibleWithStrongsNumbers( bible ), bible )


    def test_alignments( self ) -> None:
        text = '\\v 1 ' + aligned( 'b:H3117', f"{w('In')} {w('the')} {w('days')}" ) + ', ' + aligned( 'H1254a', aligned( 'H0853', w('men') ) ) \
                    + ' ' + aligned( 'H3212', w('went','strong="H1" ') ) + ' ' + w('away') + '.\n'
        bible = self.load( text )
        self.checkConsistent( getBibleWithStrongsNumbers( bible ) )
        self.assertIn( '<w s="H3117">In the days</w>, <w s="H1254a,H853">men</w> <w s="H1">went</w> away.', self.export( bible, 'toUSFXXML', '.xml' ) )
        self.assertIn( '<w lemma="strong:H3117">In the days</w>, ', self.export( bible, 'toOSISXML', '.xml' ) )
        self.assertIn( 'In the days<WH3117>, men<WH1254><WH853> went<WH1> away.', self.export( bible, 'totheWord', '.ot' ) )
        self.assertIn( 'In the days<S>3117</S>, men<S>1254</S><S>853</S> went<S>1</S> away.', self.export( bible, 'toMyBible', '.SQLite3' ) )
        self.assertIn( text.strip(), self.export( bible, 'toUSFM3', '.usfm' ) ) # These have the numbers in the alignments


    def test_bare_numbers( self ) -> None:
        """ In MyBible modules, etc. """
        bible = self.load( '\\v 1 \\str 853\\str* In days,\\str 3117\\str* \\nd God\\nd*\\str 430\\str* made\\str 1254\\str* \\str 853\\str* a\\f + \\ft Or one\\f* \\str 9\\str* heaven\\str 8064\\str*.\n' )
        self.checkConsistent( getBibleWithStrongsNumbers( bible ) )
        expected = 'In \\w days|strong="H3117"\\w*, \\nd \\+w God|strong="H430"\\+w*\\nd* \\w made|strong="H1254,H853"\\w* a\\f + \\ft Or one\\f*  \\w heaven|strong="H8064"\\w*.'
        self.assertIn( expected, self.export( bible, 'toUSFM3', '.usfm' ) )
        self.assertIn( expected[:60], self.export( bible, 'toESFM', '.ESFM' ) )
        self.assertIn( 'made<WH1254><WH853> a', self.export( bible, 'totheWord', '.ot' ) )

    def test_untranslated_words( self ) -> None:
        """ In KJV modules, etc., the numbers by themselves are for words that aren't translated """
        bible = self.load( '\\v 1 \\str H853\\str* \\w In|strong="H3117"\\w*\\str H1961\\str* \\w days|lemma="x"\\w*, \\str H5921\\str*\\w God|strong="H430"\\w*\\f + \\ft Or one\\f* \\str H9\\str* unnumbered \\str H1254\\str* words.\n' )
        self.checkConsistent( getBibleWithStrongsNumbers( bible ) )
        expected = '\\w In|strong="H853,H3117,H1961"\\w* \\w days|lemma="x"\\w*, \\w God|strong="H5921,H430,H9"\\w*\\f + \\ft Or one\\f*'
        self.assertIn( expected, self.export( bible, 'toUSFM3', '.usfm' ) )
        myBible = self.export( bible, 'toMyBible', '.SQLite3' )
        self.assertNotIn( '<S>H', myBible )
        for number in ('853','3117','1961','5921','430','9','1254'): self.assertIn( f'<S>{number}</S>', myBible )

    def test_small_caps_in_MyBible( self ) -> None:
        """ Moving the numbers onto the words mustn't stop LORD from being shown in small capitals """
        bible = self.load( '\\v 1 The LORD\\str 3068\\str* made\\str 1254\\str*.\n' )
        self.assertIn( 'The <font size=-1>LORD</font><S>3068</S> made<S>1254</S>.', self.export( bible, 'toMyBible', '.SQLite3' ) )


    def test_numbers_in_notes( self ) -> None:
        """ They aren't exported, but they mustn't stop the export """
        bible = self.load( '\\v 1 In days\\str 3117\\str*\\f + \\ft Or a\\str 9\\str* year\\f* evening\\str 6153\\str* \\str 6153\\str*.\n' )
        self.assertIn( 'evening|strong="H6153,H6153"', self.export( bible, 'toUSFM3', '.usfm' ) )

    def test_formatted_words( self ) -> None:
        bible = self.load( '\\v 1 \\wj Now \\+nd \\+w God|strong="H430"\\+w*\\+nd* \\+w made|strong="H1254,H853"\\+w* it.\\wj*\n' )
        WJ = '<STYLE id="cl:wordsOfJesus">'
        self.assertIn( f'{WJ}Now </STYLE><GRAM str="430">{WJ}<STYLE fs="divineName">God</STYLE></STYLE></GRAM>{WJ} </STYLE><GRAM str="1254 853">{WJ}made</STYLE></GRAM>{WJ} it.</STYLE>',
                        self.export( bible, 'toHaggaiXML', '.xml' ) )
        self.assertIn( '<gr str="1254 853">made</gr>', self.export( bible, 'toZefaniaXML', '.xml' ) )

    def test_spaced_numbers( self ) -> None:
        """ Some modules always have a space before the numbers """
        bible = self.load( '\\v 1 In days \\str 3117\\str*, God \\str 430\\str* made \\str 1254\\str* \\str 8804\\str* heaven \\str 8064\\str*.\n' )
        newBible = getBibleWithStrongsNumbers( bible )
        self.checkConsistent( newBible )
        self.assertIn( 'In days, God made heaven.', [entry.getCleanText() for entry in newBible.books['RUT']._processedLines] )
        self.assertIn( 'In \\w days|strong="H3117"\\w*, \\w God|strong="H430"\\w* \\w made|strong="H1254,H8804"\\w* \\w heaven|strong="H8064"\\w*.',
                        self.export( bible, 'toUSFM3', '.usfm' ) )


    def test_USFX_round_trip( self ) -> None:
        text = '\\v 1 The \\w words|lemma="a &amp; b" strong="H1697" x-morph="Ncmpc"\\w* of \\pn \\+w Boaz|strong="H1162"\\+w*\\pn*.'.replace( '&amp;', '&' )
        USFX = self.export( self.load( text + '\n' ), 'toUSFXXML', '.xml' )
        self.assertIn( '<w l="a &amp; b" s="H1697" m="Ncmpc">words</w>', USFX )
        filepath = next( self.folder.joinpath( 'toUSFXXML' ).glob( '*.xml' ) )
        reloaded = USFXXMLBible( filepath.parent, filepath.name )
        reloaded.load()
        self.assertEqual( [(word.text,word.lemma,word.rawStrongs,word.morphology) for word in reloaded.books['RUT'].getWords()], [('words','a & b','H1697','Ncmpc'), ('Boaz',None,'H1162',None)] )


    def test_unchanged( self ) -> None:
        for text in ( '\\v 1 No numbers.\n', '\\v 1 \\w One|strong="H259"\\w* number.\n' ):
            with self.subTest( text ):
                bible = self.load( text )
                self.assertIs( getBibleWithStrongsNumbers( bible ), bible )
                self.folder.joinpath( 'source' ).rename( self.folder.joinpath( f'old{len(text)}' ) )


if __name__ == '__main__':
    BibleOrgSysGlobals.verbosityLevel = 0
    unittest.main()
