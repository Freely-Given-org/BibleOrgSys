#!/usr/bin/env -S uv run
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests for loading the STEPBible tagged Hebrew and Greek texts in Formats/STEPBible.py.

The few sample lines here are from (or adapted from) data created by www.STEPBible.org
    based on work at Tyndale House Cambridge (CC BY 4.0). See https://STEPBible.github.io/STEPBible-Data
"""
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.STEPBible import STEPBible, STEPBibleFileCheck, convertHebrewWord, getPlainStrongs, makeWordField
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.UnknownBible import UnknownBible


def makeHebrew( reference:str, hebrew:str, gloss:str, strongs:str, morphology:str, lemma:str='', variants:str='', transliteration:str='translit', meaning:str='meaning' ) -> str:
    root = re.search( r'\{(.*?)\}', strongs )
    expanded = f'{{{root.group(1)}={lemma}={meaning}}}' if root else ''
    return '\t'.join( (reference,hebrew,transliteration,gloss,strongs,morphology,variants,'','','','',expanded,'','','','','') )

def makeGreek( reference:str, greek:str, gloss:str, strongs:str, lemma:str, editions:str, variants:str='', transliteration:str='translit', submeaning:str='' ) -> str:
    return '\t'.join( (reference,f'{greek} ({transliteration})',gloss,strongs,f'{lemma}=meaning',editions,variants,'','',submeaning,'','','','','','','') )

ALL = 'NA28+NA27+Tyn+SBL+WH+Treg+TR+Byz'
HEBREW_LINES = [ 'TAHOT Gen-Deu - Translators Amalgamated Hebrew OT - STEPBible.org CC BY.txt', '',
    'Ref: Eng (+Heb)#Heb.words\tExplanations (ie Jos.21.36-37)',
    '# Gen.1.1\tbe.re.Shit (בְּרֵאשִׁ֖ית)', '#_Translation\tin/ beginning', 'Eng (Heb) Ref & Type\tHebrew',
    makeHebrew( 'Gen.1.1#01=L', 'בְּ/רֵאשִׁ֖ית', 'in/ beginning', 'H9003/{H7225G}', 'HR/Ncfsa', 'רֵאשִׁית', '', 'be./re.Shit', ': beginning»first:1_beginning' ),
    makeHebrew( 'Gen.1.1#02=L', 'אֶת\\־', '<obj.>', '{H0853}\\H9014', 'HTo', 'אֵת' ),
    makeHebrew( 'Gen.1.1#03=X', 'שָׂדֶה', 'field', '{H7704}', 'HNcmsa', 'שָׂדֶה' ),
    makeHebrew( 'Gen.1.1#04=Q(K)', 'אָהֳלֽ/וֹ\\׃\\ \\פ', 'tent/ his', '{H0168G}/H9023\\H9016\\ \\H9017', 'HNcmsc/Sp3ms', 'אֹ֫הֶל',
                    'K= \'o.ho.Lo/h (אָהֳלֹ/ה\\׃) "tent/ his" (H0168G/H9023\\H9016=HNcbsc/Sp3ms)' ),
    makeHebrew( 'Gen.1.2(2.1)#01=L', 'יוֹם', 'day', '{H3117}', 'HNcmsa', 'יוֹם' ),
    makeHebrew( 'Gen.1.2(2.1)#02=Q(K)', '', '', '', '', '', 'K= \'im (אִם) "if" (H0518A=HC)' ),
    makeHebrew( 'Gen.1.2(2.1)#03=L', 'יוֹם\\׃\\ \\ס', 'day', '{H3117}', 'HNcmsa', 'יוֹם' ),
    makeHebrew( 'Gen.1.3(2.2)#01=L', 'יוֹם', 'day', '{H3117}', 'HNcmsa', 'יוֹם' ),
    makeHebrew( 'Psa.3.0(3.1)#01=L', 'מִזְמ֥וֹר', 'a psalm', '{H4210}', 'HNcmsa', 'מִזְמוֹר' ),
    makeHebrew( 'Psa.3.1(3.2)#01=L', 'יְ֭הוָה', 'O Yahweh', '{H3068G}', 'HNpt', 'יהוה' ) ]
GREEK_LINES = [ 'TAGNT Mat-Jhn - Translators Amalgamated Greek NT -  STEPBible.org CC BY 4.0',
    makeGreek( 'Mat.1.1#01=NKO', 'Βίβλος', '[The] book', 'G0976=N-NSF', 'βίβλος', ALL ),
    makeGreek( 'Mat.1.1#02=NKO', 'Δαυὶδ,', 'of David,', 'G2424G=N-GSM-P', 'Δαυείδ, Δαυίδ', ALL.replace( 'TR', 'TR»2' ), '', 'Dauid', 'David»David|David@Rut.4.17' ),
    makeGreek( 'Mat.1.1#03=N(k)O', 'ὡσεὶ', 'about', 'G5616=ADV', 'ὡσεί', 'NA28+NA27', 'ὡς (t=hōs) like - G5613=PRT in: TR+Byz ¦ ὅ τι (o=ho ti) which - G3739=R-ASN + G5100=X-NSN in: WH' ),
    makeGreek( 'Mat.1.1#04=k', 'τὸν', '<the>', 'G3588=T-ASM', 'ὁ', 'TR+Byz' ),
    makeGreek( 'Mat.1.1#05=k', 'λόγον', 'word', 'G3056=N-ASM', 'λόγος', 'TR+Byz' ),
    makeGreek( 'Mat.1.1#06=NKO', 'εἶπεν.¶', 'he said.', 'G3004=V-2AAI-3S', 'λέγω', ALL ),
    makeGreek( 'Mat.1.1#07=NKO', 'παρ᾽', 'from', 'G3844=PREP', 'παρά', ALL ),
    makeGreek( 'Mat.1.2[1.3]#01=K', 'ἀμήν.', 'Amen.', 'G0281=INJ-HEB', 'ἀμήν', 'TR' ) ]


class STEPBibleTestCase(unittest.TestCase):

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_STEPBible', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.addCleanup( shutil.rmtree, self.tempFolder )
        self.sourceFolder = self.tempFolder.joinpath( 'source' )
        self.sourceFolder.mkdir()
        self.sourceFolder.joinpath( 'TAHOT Gen-Psa - Hebrew.txt' ).write_text( '\n'.join( HEBREW_LINES )+'\n', encoding='utf-8' )
        self.sourceFolder.joinpath( 'TAGNT Mat - Greek.txt' ).write_text( '\n'.join( GREEK_LINES )+'\n', encoding='utf-8-sig' )

    def getLines(self, bible, BBB:str) -> list[tuple[str,str]]:
        """ With the word fields simplified. """
        return [(entry.getMarker(),re.sub( r'\\\+?w ([^|\\]+)\|[^\\]*\\\+?w\*', r'\1', entry.getFullText() )) for entry in bible.books[BBB]._processedLines
                    if not entry.getMarker().startswith( '¬' ) and entry.getMarker() not in ('id','h','toc2','mt1','headers','chapters','v=','c#')]

    def test_load(self) -> None:
        bible = STEPBibleFileCheck( self.sourceFolder, autoLoadBooks=True )
        self.assertEqual( list( bible.books ), ['GEN','PSA','MAT'] )
        self.assertNotIn( 'Load Errors', bible.checkResultsDictionary )
        self.assertEqual( bible.getVersificationSystemName(), 'NRSV' )
        self.assertEqual( self.getLines( bible, 'GEN' ), [ ('c','1'), ('p',''),
            ('v','1'), ('v~','בְּרֵאשִׁ֖ית אֶת־\\add שָׂדֶה\\add* אָהֳלֽוֹ׃\\f + \\ft Ketiv: אָהֳלֹה׃ “tent his”\\f*'),
            ('p',''), ('v','2'), ('v~','\\va 2:1\\va* יוֹם\\f + \\ft Ketiv: אִם “if”\\f* יוֹם׃'),
            ('m',''), ('v','3'), ('v~','\\va 2:2\\va* יוֹם') ] )
        self.assertEqual( self.getLines( bible, 'PSA' ), [ ('c','3'), ('d','מִזְמ֥וֹר'), ('p',''), ('v','1'), ('v~','\\va 2\\va* יְ֭הוָה') ] )
        self.assertEqual( self.getLines( bible, 'MAT' ), [ ('c','1'), ('p',''),
            ('v','1'), ('v~','Βίβλος Δαυὶδ, ὡσεὶ\\f + \\ft TR+Byz: ὡς “like”; WH: ὅ τι “which”\\f*\\f + \\ft TR+Byz add: τὸν λόγον “<the> word”\\f* εἶπεν.'),
            ('p',''), ('v~','παρ᾽'), ('v','2'), ('v~','\\f + \\ft TR add: ἀμήν “Amen”\\f*') ] )

    def test_attributes(self) -> None:
        text = ' '.join( entry.getFullText() for BBB,book in STEPBibleFileCheck( self.sourceFolder, autoLoadBooks=True ) .books.items() for entry in book._processedLines )
        for expected in ( '\\w בְּרֵאשִׁ֖ית|lemma="רֵאשִׁית" strong="H7225" x-dstrong="H9003/H7225G" x-morph="HR/Ncfsa" x-gloss="in/ beginning" x-xlit="be./re.Shit" x-submeaning=": beginning»first:1_beginning" x-morphemes="בְּ/רֵאשִׁ֖ית"\\w*',
                          '\\w אֶת|lemma="אֵת" strong="H853" x-morph="HTo" x-gloss="<obj.>" x-xlit="translit" x-submeaning="meaning"\\w*־',
                          '\\w Βίβλος|lemma="βίβλος" strong="G976" x-morph="N-NSF" x-gloss="[The] book" x-xlit="translit"\\w*',
                          'x-gloss="of David," x-xlit="Dauid" x-submeaning="David»David:David@Rut.4.17"\\w*' ):
            with self.subTest( expected=expected ): self.assertIn( expected, text )

    def test_variantAttributes(self) -> None:
        """ The details have to be for the word that's in the requested edition. """
        bible = STEPBible( self.sourceFolder, GreekEdition='TR' )
        bible.load()
        text = ' '.join( entry.getFullText() for entry in bible.books['MAT']._processedLines )
        self.assertIn( '\\w ὡς|strong="G5613" x-morph="PRT" x-gloss="like" x-xlit="hōs"\\w*', text )

    def test_notKept(self) -> None:
        counts = STEPBibleFileCheck( self.sourceFolder, autoLoadBooks=True ).books['MAT'].notKeptCounts
        self.assertIn( 'dictionary meanings', str(counts) )
        self.assertIn( 'details of words that are only in other editions', str(counts) )
        self.assertNotIn( 'transliterations', str(counts) )

    def test_words(self) -> None:
        book = STEPBibleFileCheck( self.sourceFolder, autoLoadBooks=True ).books['GEN']
        first, second = book.getWords( 1, 1 )[:2]
        self.assertEqual( [(part.text,part.rawStrongs,part.morphology,part.gloss) for part in first.morphemes],
                            [('בְּ','H9003','R','in'), ('רֵאשִׁ֖ית','H7225G','Ncfsa','beginning')] )
        self.assertEqual( second.morphemes, [] ) # It only has one part

    def test_options(self) -> None:
        """ Use the Hebrew numbers and a different Greek edition. """
        bible = STEPBible( self.sourceFolder, GreekEdition='TR', useHebrewNumbers=True )
        bible.load()
        self.assertEqual( bible.getVersificationSystemName(), 'Original' )
        self.assertEqual( [entry for entry in self.getLines( bible, 'GEN' ) if entry[0] in ('c','v')], [('c','1'),('v','1'),('c','2'),('v','1'),('v','2')] )
        self.assertEqual( self.getLines( bible, 'PSA' ), [ ('c','3'), ('p',''), ('v','1'), ('v~','מִזְמ֥וֹר'), ('v','2'), ('v~','יְ֭הוָה') ] )
        self.assertEqual( self.getLines( bible, 'MAT' )[3], ('v~','Βίβλος Δαυὶδ, ὡς\\f + \\ft NA28+NA27: ὡσεὶ “about”; WH: ὅ τι “which”\\f* τὸν λόγον εἶπεν.') )
        self.assertEqual( self.getLines( bible, 'MAT' )[-1], ('v~','ἀμήν.') )
        self.assertRaises( ValueError, STEPBible, self.sourceFolder, GreekEdition='KJV' )

    def test_fileCheck(self) -> None:
        self.assertEqual( STEPBibleFileCheck( self.sourceFolder ), 1 )
        self.assertEqual( STEPBibleFileCheck( self.tempFolder ), 1 ) # One level down
        self.assertEqual( UnknownBible( self.sourceFolder ).search(), 'STEP Bible' )
        self.assertEqual( len( UnknownBible( self.sourceFolder ).search( autoLoadBooks=True ).books ), 3 )
        otherFolder = self.tempFolder.joinpath( 'source', 'other' )
        otherFolder.mkdir()
        otherFolder.joinpath( 'TAHOT notes.txt' ).write_text( 'Something else' )
        self.assertIsNone( STEPBibleFileCheck( otherFolder ) )

    def test_badLines(self) -> None:
        filepath = self.sourceFolder.joinpath( 'TAGNT Mat - Greek.txt' )
        filepath.write_text( '\n'.join( GREEK_LINES + ['Mat.1.3#01=NKO\tshort', makeGreek( 'Xyz.1.1#01=NKO', 'α', 'a', 'G0001=N', 'α', ALL ),
                                    makeGreek( 'Mat.1.4#01=NKO', 'α', 'a', 'G0001=N', 'α', ALL, 'rubbish' )] ), encoding='utf-8' )
        bible = STEPBibleFileCheck( self.sourceFolder, autoLoadBooks=True )
        self.assertEqual( len( bible.checkResultsDictionary['Load Errors'] ), 3 )

    def test_helpers(self) -> None:
        self.assertEqual( getPlainStrongs( 'H9003,H0430G,H5971A' ), 'H430,H5971' )
        self.assertEqual( getPlainStrongs( 'G6084' ), 'G6084' )
        self.assertEqual( makeWordField( 'a', { 'x':'b|"c\\', 'y':'' } ), '\\w a|x="b\'\'c"\\w*' )
        fields = makeHebrew( 'Gen.14.17#09=LBH(A)', 'כְּדָרְ\\־לָעֹ֔מֶר', 'Kedor-laomer', '{H3540}\\H9014', 'HNpm', 'כְּדׇרְלָעֹמֶר' ).split( '\t' )
        self.assertTrue( convertHebrewWord( fields, 'LBH(A)', [] )[0].startswith( '\\w כְּדָרְ־לָעֹ֔מֶר|' ) )

    def test_notesInXML(self) -> None:
        """ Special XML characters in notes used to give bad USX and USFX. """
        folder = self.tempFolder.joinpath( 'usfm' )
        folder.mkdir()
        folder.joinpath( 'JHN.usfm' ).write_text( '\\id JHN\n\\h John\n\\mt1 John\n\\c 1\n\\p\n\\v 1 One\\f + \\fr 1:1 \\ft Some add <the> & more\\f* two\\x - \\xo 1:1 \\xt A & B\\x*.\n' )
        bible = USFMBible( folder, givenAbbreviation='TEST' )
        bible.load()
        for name,function in ( ('usx',bible.toUSXXML), ('usfx',bible.toUSFXXML) ):
            with self.subTest( name=name ):
                outputFolder = self.tempFolder.joinpath( name )
                function( outputFolder )
                filepaths = [filepath for filepath in outputFolder.rglob( '*' ) if filepath.suffix in ('.usx','.xml')]
                self.assertTrue( filepaths )
                text = ''.join( ''.join( ElementTree.parse( filepath ).getroot().itertext() ) for filepath in filepaths )
                self.assertIn( 'Some add <the> & more', text )
                self.assertIn( 'A & B', text )

    def test_notesInHTML(self) -> None:
        """ Something like <the> in a note used to be taken for a tag and so not be displayed. """
        folder = self.tempFolder.joinpath( 'usfm' )
        folder.mkdir()
        folder.joinpath( 'JHN.usfm' ).write_text( '\\id JHN\n\\h John\n\\mt1 John\n\\c 1\n\\p\n\\v 1 One\\f + \\fr 1:1 \\ft Some "add" <the> & more\\f* two.\n' )
        bible = USFMBible( folder, givenAbbreviation='TEST' )
        bible.load()
        for name,function,suffix,expected in (
                ('html',bible.toHTML5,'.html','Some &quot;add&quot; &lt;the&gt; &amp; more'),
                ('md',bible.toMarkdown,'.md','Some "add" &lt;the&gt; & more'),
                ('mybible',bible.toMyBible,'.SQLite3','<n>Some "add" &lt;the&gt; & more</n>') ):
            with self.subTest( name=name ):
                outputFolder = self.tempFolder.joinpath( name )
                function( outputFolder )
                contents = b''.join( filepath.read_bytes() for filepath in outputFolder.rglob( '*'+suffix ) )
                self.assertIn( expected.encode(), contents )
                self.assertNotIn( b'<the>', contents )


if __name__ == '__main__':
    unittest.main()
