#!/usr/bin/env -S uv run
"""
Tests for loading BibleQuote modules (Formats/BibleQuoteBible.py) in the styles found in real modules
    from https://github.com/BibleQuote/BibleQuote-Modules.
"""
import shutil
import tempfile
import unittest
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.BibleQuoteBible import BibleQuoteBible, _makeSignRE, _parseChapterHeading, _convertStrongsNumbers, _convertHtmlText


def makeIni( books, chapterSign='<h4>', verseSign='<p>', strongs='N', extra='' ) -> str:
    text = f'BibleName = Test Bible\nBibleShortName = TST\nBible = Y\nStrongNumbers = {strongs}\nDefaultEncoding = utf-8\n' \
            f'ChapterString = Глава\nChapterStringPs = Псалом\nChapterSign = {chapterSign}\nVerseSign = {verseSign}\n{extra}BookQty = {len(books)}\n'
    for pathname,fullName,shortName,chapterQty in books:
        text += f'\nPathName = {pathname}\nFullName = {fullName}\nShortName = {shortName}\nChapterQty = {chapterQty}\n'
    return text


class BibleQuoteBibleTestCase( unittest.TestCase ):
    def setUp( self ) -> None:
        BibleOrgSysGlobals.setup( 'test_BibleQuoteBible', '0.1' )
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.addCleanup( shutil.rmtree, self.tempFolder )

    def load( self, ini:str, files:dict ) -> BibleQuoteBible:
        self.tempFolder.joinpath( 'bibleqt.ini' ).write_text( ini, encoding='utf-8' )
        for name,text in files.items(): self.tempFolder.joinpath( name ).write_text( text, encoding='utf-8' )
        bible = BibleQuoteBible( self.tempFolder )
        bible.load()
        return bible

    def loadLines( self, ini:str, files:dict, BBB:str ) -> list:
        """ Collect the lines as they're added """
        from BibleOrgSys.Bible import BibleBook
        lines, addLine = [], BibleBook.addLine
        def collectLine( book, marker, text ):
            if book.BBB == BBB: lines.append( f'{marker} {text}'.rstrip() )
            return addLine( book, marker, text )
        BibleBook.addLine = collectLine
        try: self.bible = self.load( ini, files )
        finally: BibleBook.addLine = addLine
        return [line for line in lines if line.split()[0] not in ('id','h','toc1','toc3')]

    def test_signs( self ) -> None:
        self.assertTrue( _makeSignRE( '<h4>' ).match( '<H4 class="x">' ) )
        self.assertTrue( _makeSignRE( '<P align=center>' ).match( '<p align="center">' ) )
        self.assertFalse( _makeSignRE( '<P align=center>' ).match( '<P>' ) )
        self.assertFalse( _makeSignRE( '<P>' ).match( '<P align=center>' ) )
        self.assertFalse( _makeSignRE( '<p>' ).match( '<pre>' ) )
        self.assertFalse( _makeSignRE( '<p>' ).match( '<p/>' ) )

    def test_chapterHeadings( self ) -> None:
        self.assertEqual( _parseChapterHeading( '1', None, 'Genesis', () ), (1,'','') )
        self.assertEqual( _parseChapterHeading( 'Genesis 3', 2, 'Genesis', () ), (3,'','') )
        self.assertEqual( _parseChapterHeading( '1 Samuel 1', None, '1 Samuel', () ), (1,'','') )
        self.assertEqual( _parseChapterHeading( '1 Samuel 2', 1, '1 Samuel', () ), (2,'','') )
        self.assertEqual( _parseChapterHeading( 'Псалом 3', 2, 'Псалтирь', ('Глава','Псалом') ), (3,'','') )
        self.assertEqual( _parseChapterHeading( 'The Flood 7', 6, 'Genesis', () ), (7,'The Flood 7','') )
        self.assertEqual( _parseChapterHeading( '1. Зача́ло 1.', None, 'Ѿ і҆ѡа́нна', () ), (1,'','Зача́ло 1.') )
        self.assertEqual( _parseChapterHeading( 'Prologue', None, 'Sirach', () ), (1,'Prologue','') )

    def test_StrongsNumbers( self ) -> None:
        self.assertEqual( _convertStrongsNumbers( 'GEN', '<p>1 In the beginning H7225 God H430 created H1254 H853 it.' ),
                            '<p>1 In the beginning<WH7225> God<WH430> created<WH1254><WH853> it.' )
        self.assertEqual( _convertStrongsNumbers( 'GEN', '<p>1 In the beginning 07225 God 0430 created 01254 0853 it.' ),
                            '<p>1 In the beginning<WH7225> God<WH430> created<WH1254><WH853> it.' )
        self.assertEqual( _convertStrongsNumbers( 'ISA', '<p>2 the judge 08199, and the prophet H5030' ), '<p>2 the judge<WH8199>, and the prophet<WH5030>' ) # A mixture
        self.assertEqual( _convertStrongsNumbers( 'MAT', 'И G2532Он said G2036 5656.' ), 'И<WG2532> Он said<WG2036><WTG5656>.' )
        self.assertEqual( _convertStrongsNumbers( 'MAT', '<p><sup>1</sup> The book 976 of Jesus 2424' ), '<p><sup>1</sup> The book<WG976> of Jesus<WG2424>' )
        self.assertEqual( _convertHtmlText( 'MAT', "said<WG2036>, <font color='darkred'>I am<WG1510> <i>he</i>,</font> and<WG2532>" ),
                            '\\w said|strong="G2036"\\w*, \\wj I \\+w am|strong="G1510"\\+w* \\+it he\\+it*,\\wj* \\w and|strong="G2532"\\w*' )

    def test_markup( self ) -> None:
        self.assertEqual( _convertHtmlText( 'GEN', 'a <i>b</i> <b>c <i>d</i></b> x<sup>2</sup> &lt;e&gt;' ), 'a \\it b\\it* \\bd c \\+it d\\+it*\\bd* x\\sup 2\\sup* <e>' )
        self.assertEqual( _convertHtmlText( 'GEN', '<b>one<br>two</b>' ), '\\bd one\\bd*\\NL*m \\bd two\\bd*' ) # Can't go over line breaks
        self.assertEqual( _convertHtmlText( 'GEN', 'see <a href="go tst 2 15 1">Exodus</a>' ), 'see \\jmp Exodus|link-href="go tst 2 15 1"\\jmp*' )

    def test_verses( self ) -> None:
        lines = self.loadLines( makeIni( [('01_genesis.htm','Genesis','Ge. Gen.',2)] ), { '01_genesis.htm':
            '<title>Genesis</title>\n<h4>Genesis 1</h4>\n<p>1 First.\n<p>2-3 A <i>bridge</i>.<p>A new line,<br>and another.</p><p/>"\n<p>4 bread and wine <and oil> more.\n<h4>Genesis 2</h4>\n<p>1 Last.' }, 'GEN' )
        self.assertEqual( lines, ['c 1', 'p', 'v 1 First.', 'v 2-3 A \\it bridge\\it*.', 'm', 'v~ A new line,', 'm', 'v~ and another.', 'v~ "',
                                    'p', 'v 4 bread and wine <and oil> more.', 'c 2', 'p', 'v 1 Last.'] )

    def test_psalmTitles( self ) -> None:
        lines = self.loadLines( makeIni( [('19.htm','Псалтирь','Пс. Ps.',2)] ), { '19.htm':
            '<HTML><BODY>\n<HR WIDTH=100%><h4>Псалом 1</h4>\n Псалом Давида.\n<p>1 Блажен муж\n<HR WIDTH=100%><h4>Псалом 2</h4>\n<p>1 Зачем\n</BODY></HTML>' }, 'PSA' )
        self.assertEqual( lines, ['c 1', 'd Псалом Давида.', 'p', 'v 1 Блажен муж', 'c 2', 'p', 'v 1 Зачем'] )
        self.assertEqual( self.bible.getNotKeptCounts(), {'horizontal lines':2} )

    def test_otherSigns( self ) -> None: # As in the Slavonic Bible
        lines = self.loadLines( makeIni( [('22-ps.htm','Ѱалти́рь','Пс. Ps.',1)], chapterSign='<P align=center>', verseSign='<P>' ), { '22-ps.htm':
            '<BODY>Ѱалти́рь. \n<P align=center>1 \n<P>Ѱало́мъ, 1. <BR><BR><A href="verse 1">1</A> Бл҃же́нъ \nмꙋ́жъ\n<P>2 но\n<P align=center>2 \n<P>1 Вскꙋ́ю' }, 'PSA' )
        self.assertEqual( lines, ['mt1 Ѱалти́рь.', 'c 1', 'd Ѱало́мъ, 1.', 'p', 'v 1 Бл҃же́нъ мꙋ́жъ', 'v 2 но', 'c 2', 'p', 'v 1 Вскꙋ́ю'] )
        lines = self.loadLines( makeIni( [('66.htm','Одкриттє','Rev.',2)], chapterSign='<hr>' ), { '66.htm': # As in the Ukrainian Bible
            "<hr>\n\nОдкриттє 1\n\n<p>1 Одкриттє\n<hr>\n\nОдкриттє 2\n\n<p>1 Ангелу" }, 'REV' )
        self.assertEqual( lines, ['c 1', 'p', 'v 1 Одкриттє', 'c 2', 'p', 'v 1 Ангелу'] )

    def test_wordsOfJesus( self ) -> None:
        text = "<h4>1</h4><p><sup>1</sup> He said, <font color='darkred'>Come.\n<p><sup>2</sup> Now,</font> he said.\n<p>40 days"
        lines = self.loadLines( makeIni( [('m.htm','Matthew','Mt.',1)] ), { 'm.htm':text }, 'MAT' )
        self.assertEqual( lines, ['c 1', 'p', 'v 1 He said, \\wj Come.\\wj*', 'v 2 \\wj Now,\\wj* he said.', 'm', 'v~ 40 days'] ) # 40 isn't a verse number
        lines = self.loadLines( makeIni( [('m.htm','Genesis','Ge.',1)] ), { 'm.htm':text }, 'GEN' )
        self.assertEqual( lines[2], 'v 1 He said, Come.' )
        self.assertIn( 'text colours', self.bible.getNotKeptCounts() )

    def test_books( self ) -> None: # The number in the filename must not be used to guess the book when there are other books
        text = '<h4>1</h4><p>1 Text'
        bible = self.load( makeIni( [('09-1car.htm','а҃ ца́рствъ','1Цар. 1Sa.',1), ('17-2ezd.htm','в҃ е҆́здры','2Ездр. 2Ездр',1), ('18-tov.htm','Тѡві́т','Тов. Тов',1),
                                        ('47-1mak.htm','а҃ маккаве́й','1Макк. 1Мак',1), ('19-zzz.htm','Ззз','Ззз',1), ('66_revelation.htm','Revelation','Rev',1)] ),
                            { name:text for name in ('09-1car.htm','17-2ezd.htm','18-tov.htm','47-1mak.htm','19-zzz.htm','66_revelations.htm') } )
        self.assertEqual( set( bible.books ), {'SA1','GES','TOB','MA1','REV'} )
        self.assertEqual( bible.getNotKeptCounts(), {'unknown books':1} )
        self.assertIn( 'SA1=1Цар. 1Sa.', bible.suppliedMetadata['BibleQuote']['BookAbbreviations'] )

    def test_badHeading( self ) -> None: # Closed with <h4> instead of </h4>
        lines = self.loadLines( makeIni( [('i.htm','Isaiah','Is.',2)] ), { 'i.htm':'<h4>Isaiah 1</h4>\n<p>1 One\n<h4>Isaiah 2<h4>\n<p>1 Two\n<h4>Isaiah 3</h4>\n<p>1 Three' }, 'ISA' )
        self.assertEqual( lines, ['c 1', 'p', 'v 1 One', 'c 2', 'p', 'v 1 Two', 'c 3', 'p', 'v 1 Three'] )

    def test_prologue( self ) -> None:
        lines = self.loadLines( makeIni( [('s.htm','Сирах','Сир.',2)] ), { 's.htm':'<h4>Предисловие</h4><p>1 Многое\n<h4>1</h4><p>1 Всякая' }, 'SIR' )
        self.assertEqual( lines, ['is1 Предисловие', 'ip 1 Многое', 'c 1', 'p', 'v 1 Всякая'] )


if __name__ == '__main__':
    unittest.main()
