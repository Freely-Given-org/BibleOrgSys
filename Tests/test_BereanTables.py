#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MPL-2.0
"""
Tests for loading Berean (BSB/MSB) translation tables without the OET-LV word tables.

CHANGELOG:
    2026-12-30 Created
    2026-12-30 Test the Strong's numbers of words that are translated together with a nearby word
"""
from pathlib import Path
import tempfile
import unittest

from BibleOrgSys.Formats.BereanTables import convertBereanTables, getBereanTableBooks, isBereanTableHeader
from BibleOrgSys.Formats.CSVBible import CSVBible, CSVBibleFileCheck
from BibleOrgSys.UnknownBible import UnknownBible


BSB_COLUMNS = ['Heb Sort','Greek Sort','BSB Sort','Verse','Language','WLC / Nestle Base TR RP WH NE NA SBL','WLC / Nestle Base {TR}','Translit',
    'Parsing','Parsing','Str Heb','Str Grk','VerseId','Hdg','Crossref','Par','Space','begQ',' BSB version ','pnc','endQ','footnotes','End text']
MSB_COLUMNS = ['Greek Sort','MSB Sort','MT Word','MT','Translit','MT Strongs','MT Parse','Type','Language','Vs MT','Verse',
    'Hdg','Crossref','Par','“','MSB','Pnc','”','Footnotes','End text']

def makeTable( columns:list[str], rows:list[dict[str,str]] ) -> str:
    for row in rows: assert all( name in columns for name in row ), row
    return '\ufeff' + '\n'.join( '\t'.join( fields ) for fields in [columns] + [[row.get( name, '' ) for name in columns] for row in rows] ) + '\n'

def BSB( text:str, ref:str='', heb:str='', grk:str='', **others ) -> dict[str,str]:
    return { ' BSB version ':text, 'VerseId':ref, 'Str Heb':heb, 'Str Grk':grk, **{name.replace( '_', ' ' ):value for name,value in others.items()} }

OT_ROWS = [
    BSB( ' In the beginning ', 'Genesis 1:1', '7225', Hdg='<p class=|hdg|>The Creation', Par='<p class=|reg|>',
            Crossref='<br /><span class=|cross|>(<a href =|../john/1.htm|>John 1:1–5</a>; <a href =|../hebrews/11.htm|>Hebrews 11:1–3</a>)</span>' ),
    BSB( ' God ', heb='430' ), BSB( ' - ', heb='853' ), BSB( ' created ', heb='1254', pnc='.' ), BSB( '' ),
    BSB( ' [It] was ', 'Genesis 1:2', '1961', Par='<p class=|reg|>' ), BSB( ' good ', heb='2896', pnc=',', footnotes='Or <i>f&#299;ne</i>' ),
    BSB( ' {and} so on <p class=|indent2|>with more ', heb='3651', pnc='.' ) ]
NT_ROWS = [
    BSB( ' Jesus ', 'Matthew 3:15', grk='2424', Par='<p class=|reg|>' ), BSB( ' replied ', grk='611', pnc=',' ),
    BSB( ' Let it be ', grk='863', Par='<span class=|red|>', begQ='“', pnc='.', endQ='”</span>' ),
    BSB( '', 'Matthew 17:21' ), # Omitted verse
    BSB( ' They gathered ', 'Matthew 17:22', grk='1996', Par='<p class=|reg|>' ) ]
MSB_NT_ROWS = [ {'Verse':'Matthew 1:1', 'MT':'Βίβλος', 'MT Strongs':'976', 'Par':'<p class=|reg|>', 'MSB':' [This is the] record ', 'Pnc':'.' } ]


class BereanTablesTestCase(unittest.TestCase):

    def setUp( self ) -> None:
        temporaryFolder = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryFolder.cleanup )
        self.folder = Path( temporaryFolder.name )

    def write( self, filename:str, columns:list[str], rows:list[dict[str,str]] ) -> Path:
        filepath = self.folder / filename
        filepath.parent.mkdir( exist_ok=True )
        filepath.write_text( makeTable( columns, rows ), encoding='utf-8' )
        return filepath

    def test_conversion( self ) -> None:
        filepath = self.write( 'bsb_tables.tsv', BSB_COLUMNS, OT_ROWS + NT_ROWS )
        self.assertTrue( isBereanTableHeader( filepath.read_text( encoding='utf-8' ).split( '\n' )[0] ) )
        self.assertEqual( getBereanTableBooks( filepath ), ['GEN','MAT'] )
        books = { BBB:lines for BBB,lines,_notKept in convertBereanTables( [filepath], 'Test' ) }
        self.assertEqual( books['GEN'][0], ('id','GEN - Test') )
        self.assertEqual( books['GEN'][7:], [ ('c','1'), ('s1','The Creation'), ('r','(John 1:1–5; Hebrews 11:1–3)'), ('m',''),
            ('v','1 \\w In the beginning|strong="H7225"\\w* \\w God|strong="H430"\\w* \\w created|strong="H1254"\\w*.'),
            ('b',''), ('m',''),
            ('v','2 \\add It\\add* \\w was|strong="H1961"\\w* \\w good|strong="H2896"\\w*,\\f + \\fr 1:2 \\ft Or \\+it fīne\\+it*\\f* \\add and\\add* \\w so on|strong="H3651"\\w*'),
            ('q2','\\w with more|strong="H3651"\\w*.') ] )
        self.assertIn( ('v','15 \\w Jesus|strong="G2424"\\w* \\w replied|strong="G611"\\w*, \\wj “\\+w Let it be|strong="G863"\\+w*.”\\wj*'), books['MAT'] )
        self.assertIn( ('v','21 '), books['MAT'] )
        self.assertEqual( [BBB for BBB,_lines,_notKept in convertBereanTables( [filepath], 'Test', ['MAT'] )], ['MAT'] )

    def test_psalm_titles( self ) -> None:
        """ Psalm titles come before verse 1, but the paragraph with the same style in Zechariah 12:1 is part of the verse """
        def getRows( book:str ) -> list[dict[str,str]]:
            return [ BSB( ' The burden ', f'{book} 3:1', '4853', Par='<p class=|pshdg|>', pnc='.', footnotes='Or oracle' ), BSB( ' [Thus] declares ', heb='5002', Par='<p class=|reg|>', pnc=':' ) ]
        filepath = self.write( 'bsb_tables.tsv', BSB_COLUMNS, getRows( 'Psalm' ) + getRows( 'Zechariah' ) )
        books = { BBB:lines for BBB,lines,_notKept in convertBereanTables( [filepath], 'Test' ) }
        self.assertEqual( books['PSA'][8:], [ ('d','\\w The burden|strong="H4853"\\w*.\\f + \\fr 3:0 \\ft Or oracle\\f*'), ('b',''), ('m',''),
            ('v','1 \\add Thus\\add* \\w declares|strong="H5002"\\w*:') ] )
        self.assertEqual( books['ZEC'][8:], [ ('d',''), ('v','1 \\w The burden|strong="H4853"\\w*.\\f + \\fr 3:1 \\ft Or oracle\\f*'), ('b',''),
            ('m','\\add Thus\\add* \\w declares|strong="H5002"\\w*:') ] )

    def test_words_translated_together( self ) -> None:
        """ '. . .' means that the word was translated together with the previous word, and 'vvv' is with the next word """
        filepath = self.write( 'bsb_tables.tsv', BSB_COLUMNS, [
            BSB( ' the Israelites ', 'Genesis 1:1', '1', Par='<p class=|reg|>' ), BSB( ' - ', heb='2' ), BSB( ' . . . ', heb='3' ), BSB( ' . . . ', heb='4', pnc=',' ),
            BSB( ' vvv ', heb='5' ), BSB( ' . . . ', heb='6' ), BSB( ' vvv ', heb='7' ), BSB( ' - ', heb='8' ), BSB( ' did not [ever] go ', heb='9' ),
            BSB( ' [with them] ', heb='10' ), BSB( ' . . . ', heb='11' ), BSB( '', heb='12' ), BSB( ' vvv him ', heb='13', pnc='.' ),
            BSB( ' vvv ', 'Genesis 1:2', '14' ), BSB( ' [He ', heb='15' ), BSB( ' said] ', heb='16' ), BSB( ' yes ', heb='17' ), BSB( ' vvv ', heb='18' ), BSB( '' ),
            BSB( ' . . . ', 'Genesis 1:3', '19' ), BSB( ' Next ', heb='20' ) ] )
        (_BBB,lines,notKept), = convertBereanTables( [filepath], 'Test' )
        self.assertEqual( lines[-3:], [
            ('v','1 \\w the Israelites|strong="H1,H3,H4"\\w*, \\w did not|strong="H9,H5,H6,H7"\\w* \\add ever\\add* \\w go|strong="H9,H5,H6,H7"\\w* \\add with them\\add* \\w him|strong="H13"\\w*.'),
            ('v','2 \\add He said\\add* \\w yes|strong="H17"\\w*'),
            ('v','3 \\w Next|strong="H20"\\w*') ] )
        self.assertEqual( notKept, {"Strong's numbers of untranslated words":7, "Strong's numbers of added words":3} )

    def test_nothing_is_dropped_when_linked_to_word_tables( self ) -> None:
        for testament,columnCount,refs in (('OT',19,('GEN_1:1w1',)), ('NT',12,('MAT_3:15w1','MAT_3:15w2'))):
            rows = [[ref,word] + ['x']*(columnCount-2) for ref,word in zip( refs, ('ιησους','ειπεν') )]
            (self.folder / f'OET-LV_{testament}_word_table.tsv').write_text( '\n'.join( '\t'.join( row ) for row in [['Ref']+['x']*(columnCount-1)] + rows ), encoding='utf-8' )
        original = 'WLC / Nestle Base TR RP WH NE NA SBL'
        words = [ {**row, 'Greek Sort':str(n), original:word} for n,(row,word) in enumerate( zip( NT_ROWS, ('ιησους','ἄλλος','ειπεν','','συ') ), start=1 ) ]
        words[2]['End text'] = '[’’]'
        filepath = self.write( 'bsb_tables.tsv', BSB_COLUMNS, words )
        bible = CSVBible( filepath, 'Test', 'BSB', encoding='utf-8' )
        with self.assertLogs( level='WARNING' ): bible.loadBooks()
        bible.toESFM( self.folder / 'exported' )
        exported = next( (self.folder / 'exported').glob( '*.ESFM' ) ).read_text( encoding='utf-8' )
        for text in ('WORDTABLE OET-LV_NT_word_table.tsv', 'Jesus¦1', '|strong="G611"', '\\wj “Let¦2 it¦2 be¦2.”\\wj*', '\\add ’’\\add*', '\\v 21'): self.assertIn( text, exported )

    def test_mistakes_are_logged_without_losing_words( self ) -> None:
        filepath = self.write( 'bsb_tables.tsv', BSB_COLUMNS, [
            BSB( ' [Unclosed ', 'Genesis 1:1', '1' ), BSB( ' next] ', 'Genesis 1:2', '2', Par='<p class=|strange|>', footnotes='<i>bad' ),
            BSB( ' lost ', 'Rubbish 1:1', '3' ), BSB( ' <b>bold ', 'Exodus 1:1', '4', Par='<p class=|reg|>' ) ] )
        with self.assertLogs( level='ERROR' ) as logs: books = { BBB:lines for BBB,lines,_notKept in convertBereanTables( [filepath], 'Test' ) }
        self.assertEqual( list( books ), ['GEN','EXO'] )
        text = ' '.join( text for _marker,text in books['GEN'] + books['EXO'] )
        for word in ('Unclosed','next','bold'): self.assertIn( word, text )
        for problem in ('without a paragraph','unclosed bracket','extra closing bracket','strange','unclosed italics','Rubbish','<b>'):
            self.assertTrue( any( problem in message for message in logs.output ), problem )

    def test_discovery_and_export( self ) -> None:
        for filename in ('bsb_tables.tsv','subfolder/bsb_tables.tsv'):
            with self.subTest( filename=filename ):
                filepath = self.write( filename, BSB_COLUMNS, OT_ROWS + NT_ROWS )
                self.assertEqual( CSVBibleFileCheck( str(self.folder) ), 1 )
                bible = UnknownBible( str(self.folder) ).search( strictCheck=True, autoLoadAlways=True, autoLoadBooks=True )
                self.assertIsInstance( bible, CSVBible )
                self.assertEqual( (bible.name,bible.abbreviation,list( bible.books )), ('Berean Standard Bible','BSB',['GEN','MAT']) )
                outputFolder = self.folder / 'exported'
                bible.toUSFM3( outputFolder )
                exported = next( outputFolder.glob( '*MAT*.usfm' ) ).read_text( encoding='utf-8' )
                self.assertIn( '\\wj “\\+w Let it be|strong="G863"\\+w*.”\\wj*', exported )
                for item in outputFolder.iterdir(): item.unlink()
                outputFolder.rmdir()
                filepath.unlink()

    def test_MSB_has_two_tables( self ) -> None:
        self.write( 'msb_nt_tables.tsv', MSB_COLUMNS, MSB_NT_ROWS )
        self.write( 'z_tables.OT.tsv', BSB_COLUMNS, OT_ROWS ) # Sorts after the NT
        bible = CSVBibleFileCheck( str(self.folder), autoLoad=True, autoLoadBooks=True )
        self.assertEqual( (bible.abbreviation,list( bible.books )), ('MSB',['GEN','MAT']) )

    def test_repeated_books_are_two_Bibles( self ) -> None:
        self.write( 'msb_nt_tables.tsv', MSB_COLUMNS, MSB_NT_ROWS )
        self.write( 'bsb_tables.tsv', BSB_COLUMNS, OT_ROWS + NT_ROWS )
        self.assertEqual( CSVBibleFileCheck( str(self.folder), autoLoad=True, autoLoadBooks=True ), 2 )

    def test_new_line_inside_a_table_entry_with_word_tables( self ) -> None:
        """ This is the other Berean loader, which is used when we're given the actual filepath (and which needs the OET-LV word tables) """
        for testament,columnCount,ref in (('OT',19,'GEN_1:1w1'), ('NT',12,'MAT_1:1w1')):
            (self.folder / f'OET-LV_{testament}_word_table.tsv').write_text( 'Ref' + '\tx'*(columnCount-1) + f'\n{ref}' + '\tx'*(columnCount-1) + '\n', encoding='utf-8' )
        original = 'WLC / Nestle Base TR RP WH NE NA SBL'
        filepath = self.write( 'bsb_tables.tsv', BSB_COLUMNS, [
            {**BSB( ' Lud ', '1 Chronicles 1:17', Par='<p class=|list1|>', pnc=',' ), 'Heb Sort':'1', original:'a'},
            {**BSB( ' and Aram. <p class=|list2|>[The sons of Aram:] ' ), 'Heb Sort':'2', original:'b'}, {**BSB( ' Uz ', pnc='.' ), 'Heb Sort':'3', original:'c'},
            {**BSB( '' ), 'Heb Sort':'4'}, {**BSB( ' Next ', '1 Chronicles 1:18', Par='<p class=|reg|>', pnc='.' ), 'Heb Sort':'5', original:'d'} ] )
        bible = CSVBible( filepath, 'Test', 'BSB', encoding='utf-8' )
        bible.loadBooks()
        bible.toUSFM3( self.folder / 'exported' )
        exported = next( (self.folder / 'exported').glob( '*.usfm' ) ).read_text( encoding='utf-8' )
        self.assertRegex( exported, r'\\li1 *\n\\v 17 Lud, and Aram\. *\n\\li2 \\add The sons of Aram:\\add\* Uz\. *\n' )

    def test_no_abbreviation( self ) -> None:
        (self.folder / 'test.csv').write_text( 'Book,Chapter,Verse,Scripture\n1,1,1,In the beginning\n', encoding='utf-8' )
        self.assertEqual( CSVBible( str(self.folder), 'test' ).sourceFilename, 'test.csv' )
        CSVBible( str(self.folder), 'missing' ) # Used to crash without an abbreviation
# end of BereanTablesTestCase class


if __name__ == '__main__':
    unittest.main()
