# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: MPL-2.0
"""
Tests for things that are lost or displayed badly in the formats that are made for reading:
    lettered verses, explanatory text inside chapters, psalm titles, long book names,
    angle brackets in the text, and the slashes between the parts of Hebrew words.
Plus the matching parts of the USX and OSIS exports.
"""
import logging
from pathlib import Path
import sqlite3
import tempfile
import unittest
import unittest.mock
from xml.etree import ElementTree

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.BibleDoorBible import createBibleDoorCHTMLFiles
from BibleOrgSys.Formats.ESFMBible import ESFMBible
from BibleOrgSys.Formats.HTML5Bible import formatHTMLVerseText
from BibleOrgSys.Formats.OSISXMLBible import convertUSFMCharacterMarkersToOSIS
from BibleOrgSys.Formats.TeXBible import TEX_CYRILLIC_BREAK_RE, TEX_WORD_BREAK_RE, getTeXHeaderName
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.USXXMLBible import nestUSX3NoteChars
from BibleOrgSys.Internals.ExportHelpers import getBibleForReading


class ExportForReadingTests( unittest.TestCase ):
    @classmethod
    def setUpClass( cls ) -> None:
        BibleOrgSysGlobals.setup( 'test_ExportForReading', '0.1' )

    def setUp( self ) -> None:
        temporaryFolder = tempfile.TemporaryDirectory()
        self.addCleanup( temporaryFolder.cleanup )
        self.folderpath = Path( temporaryFolder.name )

    def loadBible( self, **books ) -> USFMBible:
        sourceFolder = self.folderpath.joinpath( 'source' ); sourceFolder.mkdir()
        for number,(name,text) in enumerate( books.items(), start=1 ):
            sourceFolder.joinpath( f'{number:02}{name}.usfm' ).write_text( f'\\id {name} Test\n\\h {name}\n\\mt1 {name}\n{text}', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        return bible

    def getSQLVerses( self, bible, exportName:str, pattern:str, query:str ) -> dict:
        outputFolder = self.folderpath.joinpath( exportName )
        getattr( bible, exportName )( outputFolder )
        connection = sqlite3.connect( next( outputFolder.glob( pattern ) ) )
        self.addCleanup( connection.close )
        return { (B,C,V):text for B,C,V,text in connection.execute( query ) }

    def test_lettered_verses( self ) -> None:
        KI1 = '\\c 1\n\\p\n' + ''.join( f'\\v {text}\n' for text in ('1 One.','1a Onea.','1b Oneb.','2-3 Two.','4a Foura.','4b Fourb.','5b-6 Five.','7-8a Seven.','8b Eightb.','53 End.','53a Enda.') )
        bible = self.loadBible( **{'1KI':KI1 + '\\c 2\n\\ms1 Major\n\\p\n\\v 1-2 Bridge.\n\\v 3a Before.\n\\v 3 Three.\n'} )
        words = ('One.','Onea.','Oneb.','Two.','Foura.','Fourb.','Five.','Seven.','Eightb.','End.','Enda.','Bridge.','Before.','Three.')
        for exportName, pattern, query in (
                ('toMyBible','**/*.SQLite3','SELECT * FROM verses'),
                ('toMySword','**/*.mybible','SELECT * FROM Bible'), ):
            with self.subTest( exportName=exportName ):
                verses = self.getSQLVerses( bible, exportName, pattern, query )
                allText = ' '.join( text for text in verses.values() if text )
                self.assertEqual( [word for word in words if word not in allText], [] )
                texts = { (C,V):text or '' for (_B,C,V),text in verses.items() }
                self.assertLess( texts[(1,1)].index( 'One.' ), texts[(1,1)].index( 'Onea.' ) )
                self.assertLess( texts[(1,1)].index( 'Onea.' ), texts[(1,1)].index( 'Oneb.' ) )
                self.assertIn( '(1b)', texts[(1,1)] )
                self.assertIn( 'Fourb.', texts[(1,4)] )
                self.assertIn( 'Enda.', texts[(1,53)] )
                self.assertLess( texts[(2,3)].index( 'Before.' ), texts[(2,3)].index( 'Three.' ) ) # Keeps the source order
                for word in ('Onea.','Oneb.','Fourb.','Eightb.','Enda.','Before.'): self.assertEqual( allText.count( word ), 1, word )
                self.assertIn( 'Major', texts[(2,1)] )

    def test_explanatory_text( self ) -> None:
        bible = self.loadBible( GEN='\\c 1\n\\p\n\\v 1 One.\n\\b\n\\iex (Verses 2-4 are \\bd not\\bd* done.)\n\\b\n\\p\n\\v 5 Five.\n' )
        for exportName, pattern, query in ( ('toMyBible','**/*.SQLite3','SELECT * FROM verses'), ('toMySword','**/*.mybible','SELECT * FROM Bible'), ):
            with self.subTest( exportName=exportName ), self.assertNoLogs( level=logging.ERROR ):
                allText = ' '.join( text for text in self.getSQLVerses( bible, exportName, pattern, query ).values() if text )
                self.assertEqual( allText.count( '(Verses 2-4 are' ), 1 )

    def test_psalm_titles_in_plain_text( self ) -> None:
        bible = self.loadBible( PSA='\\c 3\n\\s1 Heading\n\\d A Psalm\\f + \\ft Note\\f* of  David.\n\\q1\n\\v 1 LORD, how\n\\q2 many!\n\\v 2 Two.\n\\d For the choir.\n\\c 4\n\\p\n\\v 1 Next.\n' )
        outputFolder = self.folderpath.joinpath( 'text' )
        bible.toText( outputFolder )
        text = outputFolder.joinpath( 'BOS-BibleWriter-PSA.txt' ).read_text( encoding='utf-8-sig' )
        self.assertIn( 'Chapter 3\nA Psalm of David.\n1 LORD, how many!\n2 Two.\nFor the choir.\n\nChapter 4\n1 Next.', text )
        self.assertNotIn( 'Heading', text )

    def test_TeX_names_and_breaks( self ) -> None:
        longName = 'The First Book of Moses, Commonly Called Genesis'
        self.assertEqual( getTeXHeaderName( [longName,'Genesis'] ), 'Genesis' )
        self.assertEqual( getTeXHeaderName( ['Genesis',longName] ), 'Genesis' )
        self.assertEqual( getTeXHeaderName( [longName] ), 'The First Book of Moses, Commonly Called…' )
        self.assertEqual( TEX_CYRILLIC_BREAK_RE.sub( '-', 'четвертовластника' ), 'чет-вер-тов-ластника' )
        self.assertEqual( TEX_WORD_BREAK_RE.sub( r'\g<0>|', 'by÷faith_in ÷ x' ), 'by÷|faith_|in ÷ x' )
        bible = self.loadBible( GEN=f'\\toc1 {longName}\n\\c 1\n\\p\n\\v 1 безрассудному\n' )
        outputFolder = self.folderpath.joinpath( 'tex' )
        with unittest.mock.patch( 'BibleOrgSys.Formats.TeXBible.shutil.which', return_value=None ): bible.toTeX( str(outputFolder) )
        text = next( outputFolder.glob( '00-GEN*.tex' ) ).read_text( encoding='utf-8' )
        self.assertIn( f'\\BibleBook[{{Gen}}]{{{longName}}}', text )
        self.assertIn( 'без\\BibleHyphenBreak{}рас\\BibleHyphenBreak{}суд\\BibleHyphenBreak{}ному', text )

    def test_angle_brackets( self ) -> None:
        """ Browsers don't display something like <dust/dirt> if it's not escaped """
        sourceFolder = self.folderpath.joinpath( 'source' ); sourceFolder.mkdir()
        sourceFolder.joinpath( 'GEN.ESFM' ).write_text( '\\id GEN Test\n\\usfm 3.0\n\\h Genesis\n\\mt1 Title <t1>\n\\io1 Outline <t2> \\ior 1:2\\ior*\n\\c 1\n\\ms1 Major <t3>\n\\s1 Section <t4>\n\\r (Exo 1:1 <t5>)\n\\p\n'
                    '\\v 1 Some <t6>\\f + \\fr 1:1 \\ft Note <t7>\\f* \\add more <t8>\\add* 5 < 6\\f + \\ft Last\\f*.\n\\tr \\th1 Head <t9>\n\\tr \\tc1 Cell\n\\sp Speaker <t0>\n\\q1\n\\v 2 Two\n', encoding='utf-8' )
        bible = ESFMBible( sourceFolder, givenAbbreviation='TEST' ) # The other loaders can change them to quote marks
        bible.load()
        bible.toHTML5( self.folderpath.joinpath( 'html' ) ); bible.toMarkdown( self.folderpath.joinpath( 'md' ) )
        createBibleDoorCHTMLFiles( bible, self.folderpath.joinpath( 'bd' ) )
        HTMLText = next( self.folderpath.joinpath( 'html' ).glob( '**/*GEN*.html' ) ).read_text( encoding='utf-8' )
        markdownText = next( self.folderpath.joinpath( 'md' ).glob( '**/*GEN*.md' ) ).read_text( encoding='utf-8' )
        BibleDoorText = ''.join( path.read_text( encoding='utf-8' ) for path in self.folderpath.joinpath( 'bd', 'BySection.1.CHTML' ).glob( '*.chtml' ) )
        for name,text in (('HTML5',HTMLText), ('Markdown',markdownText), ('BibleDoor',BibleDoorText)):
            for n in range( 10 ):
                with self.subTest( name=name, n=n ):
                    self.assertNotIn( f'<t{n}>', text )
                    if name != 'BibleDoor' or n != 2: self.assertIn( f'&lt;t{n}&gt;', text )
            self.assertIn( '5 &lt; 6', text )
            self.assertNotRegex( text, '[\x02\x03\ue100-\ue1ff]' ) # Our temporary characters
        self.assertRegex( markdownText, r'Some &lt;t6&gt;\[\^\w+\] \*more &lt;t8&gt;\* 5 &lt; 6\[\^\w+\]\.' ) # The notes are still in the right places
        self.assertEqual( formatHTMLVerseText( 'GEN', '1', '1', '<a> \\nd b\\nd*', None, {} ), '&lt;a&gt; <span class="divineName">b</span>' )

    def test_Hebrew_word_parts( self ) -> None:
        bible = self.loadBible( GEN='\\c 1\n\\p\n\\v 1 בְּ/רֵאשִׁ֖ית בָּרָ֣א\\f + \\ft Or ב/ר\\f* הַ/שָּׁמַ֖יִם\\x - \\xt Exo 1:1\\x* and/or.\n',
                                EXO='\\c 1\n\\p\n\\v 1 The and/or\\f + \\ft ו/יד\\f* end.\n' )
        oldEntry = next( entry for entry in bible.books['GEN']._processedLines if entry.getMarker()=='v~' )
        newBible = getBibleForReading( bible )
        self.assertIs( newBible.books['EXO'], bible.books['EXO'] ) # Only has a slash in a note
        newEntry = next( entry for entry in newBible.books['GEN']._processedLines if entry.getMarker()=='v~' )
        self.assertIn( '/', oldEntry.getCleanText().split( ' ' )[0] ) # The given Bible isn't changed
        self.assertEqual( newEntry.getCleanText(), 'בְּרֵאשִׁ֖ית בָּרָ֣א הַשָּׁמַ֖יִם and/or.' )
        for old,new in zip( oldEntry.getExtras(), newEntry.getExtras(), strict=True ): # Notes are still after the same words
            self.assertEqual( oldEntry.getAdjustedText()[:old.getIndex()].replace( '/', '' ), newEntry.getAdjustedText()[:new.getIndex()] )
        self.assertIn( 'בר', newEntry.getExtras()[0].getText() )
        bible.toUSFM3( self.folderpath.joinpath( 'usfm' ) ); bible.toMarkdown( self.folderpath.joinpath( 'md' ) )
        self.assertIn( 'בְּ/רֵאשִׁ֖ית', next( self.folderpath.joinpath( 'usfm' ).glob( '**/*GEN*' ) ).read_text( encoding='utf-8-sig' ) )
        self.assertIn( 'בְּרֵאשִׁ֖ית', ''.join( path.read_text( encoding='utf-8-sig' ) for path in self.folderpath.joinpath( 'md' ).glob( '**/*.md' ) ) )

    def test_USX3_footnotes( self ) -> None:
        def note( contents:str ) -> str: return f'<note caller="+" style="f">{contents}</note>'
        fr, ft, xt = '<char style="fr" closed="false">1:2 </char>', '<char style="ft" closed="false">', '<char style="xt">3:4</char>'
        for given, expected in (
                (f'{fr}{ft}See </char>{xt}{ft}.</char>', f'{fr}{ft}See {xt}.</char>'),
                (f'{fr}{xt}', f'{fr}{ft}{xt}</char>'),
                (f'{fr}<char style="fqa">or </char>{xt}{ft} end</char>', f'{fr}<char style="fqa">or </char>{ft}{xt} end</char>'),
                (f'{ft}a <char style="em">b</char></char><char style="fqa">c</char>', None),
                ('<char style="zz">custom</char>', None), ):
            self.assertEqual( nestUSX3NoteChars( note( given ) ), note( given if expected is None else expected ) )
        bible = self.loadBible( ACT='\\c 8\n\\p\n\\v 36 Baptised?\\f + \\fr 8:36 \\ft One \\fv 37\\fv*\\ft  He said. Two \\+fv 38\\+fv*\\ft  Philip.\\f*\n' )
        bible.toUSXXML( self.folderpath.joinpath( 'usx' ) )
        self.assertIn( f'{ft}One <char style="fv">37</char> He said. Two <char style="fv">38</char></char>{ft} Philip.</char></note>',
                       next( self.folderpath.joinpath( 'usx' ).glob( '**/*.usx' ) ).read_text( encoding='utf-8' ) )

    def test_chapter_labels( self ) -> None:
        bible = self.loadBible( SNG='\\c 1\n\\cl Chapter One\n\\k Bride\\k*\n\\s1 Head\n\\p\n\\v 1 One\\f + \\fr 1:1 \\ft First. \\fp Second.\\f*.\n\\c 2\n\\p\n\\v 1 Two.\n' )
        with self.assertNoLogs( 'HTML5Bible', level=logging.ERROR ), self.assertNoLogs( 'BibleDoorBible', level=logging.CRITICAL ):
            bible.toHTML5( self.folderpath.joinpath( 'html' ) ); createBibleDoorCHTMLFiles( bible, self.folderpath.joinpath( 'bd' ) )
            with unittest.mock.patch( 'BibleOrgSys.Formats.TeXBible.shutil.which', return_value=None ): bible.toTeX( self.folderpath.joinpath( 'tex' ) )
        bible.toMarkdown( self.folderpath.joinpath( 'md' ) )
        HTMLText = next( self.folderpath.joinpath( 'html' ).glob( '**/*SNG*.html' ) ).read_text( encoding='utf-8' )
        self.assertIn( '<p class="chapterLabel" id="CT1">Chapter One <span class="keyword">Bride</span></p>', HTMLText )
        self.assertNotIn( '<span class="chapterNumber" id="CT1">', HTMLText ); self.assertIn( '<span class="chapterNumber" id="CT2">2</span>', HTMLText )
        BibleDoorText = ''.join( path.read_text( encoding='utf-8' ) for path in self.folderpath.joinpath( 'bd', 'BySection.1.CHTML' ).glob( '*.chtml' ) )
        self.assertNotIn( '\\', BibleDoorText ); self.assertIn( 'Bride', BibleDoorText ); self.assertIn( 'First. Second.', BibleDoorText )
        TeXText = next( self.folderpath.joinpath( 'tex' ).glob( '*SNG*.tex' ) ).read_text( encoding='utf-8' )
        self.assertIn( '\\BibleChapterLabel{1}{Chapter One \\BibleCharacterStyleKW{Bride}}', TeXText )
        self.assertNotIn( '\\chapterNumber{1}', TeXText ); self.assertIn( '\\chapterNumber{2}', TeXText )
        self.assertIn( 'Chapter One', next( self.folderpath.joinpath( 'md' ).glob( '**/*SNG*.md' ) ).read_text( encoding='utf-8' ) )

    def test_USX_alternate_numbers( self ) -> None:
        """ USX 3.1 only allows alternate numbers as attributes of chapters and verses """
        bible = self.loadBible( JON='\\c 1\n\\p\n\\v 16 Sixteen. \\ca 2\\ca*\n\\v 17\n\\va 1\\va* Seventeen.\n\\v 18\n\\c 2\n\\ca 3\\ca*\n\\d \\va 1\\va* Title\n\\p\n\\v 1\n\\va 2\\va* Text \\va 3\\va* more. \\ca 4\\ca*\n\\p\n\\va 1\\va* End.\n\\v 2\n\\va 4:2\\va* Last \\ca 5\\ca*\n' )
        with self.assertNoLogs( 'USXXMLBibleHandler', level=logging.WARNING ): bible.toUSXXML( self.folderpath.joinpath( 'usx' ) )
        text = next( self.folderpath.joinpath( 'usx' ).glob( '**/*.usx' ) ).read_text( encoding='utf-8' )
        for field in ( '<verse number="17" style="v" altnumber="2:1" ', '<chapter number="2" style="c" altnumber="3" ', '<para style="d"><char style="vp">(1)</char> Title', '<verse number="1" style="v" altnumber="2" ',
                       'Text <char style="vp">(3)</char> more.', '<char style="vp">(4:1)</char> End.', '<verse number="2" style="v" altnumber="4:2" ', 'Last <char style="vp">(5)</char>', '<verse number="18" ' ):
            self.assertIn( field, text )
        self.assertNotRegex( text, r'style="[cv]a"|\\' )

    def test_USX2_angle_brackets( self ) -> None:
        bible = self.loadBible( GEN='\\c 1\n\\s1 Head <a/b> & c\n\\p\n\\v 1 The <dust/dirt> \\add 5 < 6\\add*\\f + \\fr 1:1 \\ft Or <x>\\f* & more \\f + \\ft Two\\f*end.\n' )
        bible.toUSX2XML( self.folderpath.joinpath( 'usx2' ) )
        root = ElementTree.fromstring( next( self.folderpath.joinpath( 'usx2' ).glob( '**/*.usx' ) ).read_text( encoding='utf-8-sig' ) )
        text = ' '.join( ''.join( root.itertext() ).split() )
        for field in ( 'Head <a/b> & c', 'The <dust/dirt> 5 < 6', 'Or <x> & more Twoend.' ): self.assertIn( field, text )

    def test_OSIS( self ) -> None:
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\tl \\+wj Talitha\\+wj*\\tl* x' ), '<q who="Jesus" marker=""><foreign>Talitha</foreign></q> x' )
        self.assertEqual( convertUSFMCharacterMarkersToOSIS( '\\tl a \\+wj b\\+wj*\\tl*' ), '<foreign>a <seg type="x-wj">b</seg></foreign>' )
        bible = self.loadBible( GEN='\\c 1\n\\p\n\\v 1 One.\n\\v 1a Onea.\n\\r (Exo 1)\n\\iex (Not \\bd yet\\bd*.)\n\\p\n\\v 2 Two.\n\\li2 Deep\n\\li1 Shallow\n\\li2 Deep\n\\p\n\\v 3 Three.\n' )
        with self.assertNoLogs( level=logging.ERROR ): bible.toOSISXML( self.folderpath.joinpath( 'osis' ) )
        text = '\n'.join( path.read_text( encoding='utf-8' ) for path in self.folderpath.joinpath( 'osis' ).glob( '**/*.xml' ) )
        self.assertIn( 'osisID="Gen.1.1a"', text )
        self.assertIn( 'x-iex', text )
        openTags = []
        for line in text.splitlines(): # Every item must be directly inside a list
            line = line.strip()
            if line.startswith( '<item' ): self.assertEqual( openTags[-1], 'list', line )
            if line.startswith( '<list' ): openTags.append( 'list' )
            elif line.startswith( '<item' ) and '</item>' not in line: openTags.append( 'item' )
            if line.endswith( ('</list>','</item>') ) and not (line.startswith( '<item' ) and '</item>' in line): openTags.pop()
# end of class ExportForReadingTests


if __name__ == '__main__':
    unittest.main()
