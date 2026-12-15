"""
Tests for the EPUB 3 export (createEpubBible in Formats/EpubBible.py).
"""
import unittest
import re
import shutil
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED
import xml.etree.ElementTree as ET

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible

XHTML = '{http://www.w3.org/1999/xhtml}'
OPF = '{http://www.idpf.org/2007/opf}'
DC = '{http://purl.org/dc/elements/1.1/}'

PSALMS_USFM = r"""\id PSA EPUB export test
\h Psalms
\toc1 The Book of Psalms
\toc2 Psalms
\mt2 The Book of
\mt1 Psalms
\ip The \bk Psalms\bk* are songs & prayers.
\c 1
\ms1 Book One
\s1 The two ways
\q1
\v 1 Blessed is the man < who walks,\f + \fr 1:1 \ft Or, \fq happy\fq* is the one.\f*
\q2 nor stand on the path,
\b
\q1
\v 2 but his delight is in \nd Yahweh\nd*’s law.\x - \xo 1:2 \xt Ps 119:1-2; Gen 1:1.\x*
\p
\v 3-4 He will be like a tree.
\v 5 \vp 5b\vp* Published.
\c 2
\cl Psalm 2
\d For the director.\f + \ft A title note.\f*
\q1
\v 1 Why do the \wj nations\wj* rage?
\v 2 The kings \w rise|strong="H3320"\w* up.
"""
EZRA_USFM = r"""\id EZR EPUB export test
\h Ezra
\mt1 Ezra
\cl Chapter
\c 1
\p
\v 1 The list:
\tr \th1 Day \th2 Name
\tr \tc1 \v 2 One \tcr2-3 Bob\f + \ft A table note\f*
\c 2
\ca 3\ca*
\cp B
\p
\v 1 More.
"""


class EPUBExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_EPUBExport', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '19PSATEST.SFM' ).write_text( PSALMS_USFM, encoding='utf-8' )
        sourceFolder.joinpath( '15EZRTEST.SFM' ).write_text( EZRA_USFM, encoding='utf-8' )
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()
        cls.controls = { 'EPUBTitle':'Test & Bible', 'EPUBLanguage':'en', 'EPUBOutputFilename':'Test.epub' }
        cls.result = cls.bible.toEPUB( cls.tempFolder.joinpath( 'out' ), dict(cls.controls) )
        with ZipFile( cls.tempFolder.joinpath( 'out', 'Test.epub' ) ) as zf:
            cls.infoList = zf.infolist()
            cls.files = { name:zf.read( name ).decode( 'utf-8' ) for name in zf.namelist() }
        cls.pages = { name[6:]:ET.fromstring( text ) for name,text in cls.files.items() if name.endswith( '.xhtml' ) }

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def getByClass( self, page:str, className:str ) -> list:
        return [element for element in self.pages[page].iter() if element.get( 'class' ) == className]

    def getText( self, element ) -> str:
        return ''.join( element.itertext() ).replace( ' ', ' ' )

    def test_container(self) -> None:
        self.assertIs( self.result, True )
        # The mimetype must be the first file, and not compressed
        self.assertEqual( (self.infoList[0].filename, self.infoList[0].compress_type), ('mimetype', ZIP_STORED) )
        self.assertEqual( self.files['mimetype'], 'application/epub+zip' )
        self.assertIn( 'full-path="OEBPS/content.opf"', self.files['META-INF/container.xml'] )

    def test_package(self) -> None:
        package = ET.fromstring( self.files['OEBPS/content.opf'] )
        self.assertEqual( package.find( f'.//{DC}title' ).text, 'Test & Bible' )
        self.assertEqual( package.find( f'.//{DC}language' ).text, 'en' )
        items = { item.get('id'):item.get('href') for item in package.iter( f'{OPF}item' ) }
        self.assertEqual( { f'OEBPS/{href}' for href in items.values() },
                          { name for name in self.files if name.startswith( 'OEBPS/' ) and name != 'OEBPS/content.opf' } )
        self.assertEqual( [items[itemref.get('idref')] for itemref in package.iter( f'{OPF}itemref' )],
                          ['title.xhtml', 'nav.xhtml', 'EZR.xhtml', 'PSA.xhtml'] )

    def test_links(self) -> None: # Every link must go to an id that exists and is unique
        allIDs = {}
        for name,page in self.pages.items():
            ids = [element.get('id') for element in page.iter() if element.get('id')]
            self.assertEqual( len(ids), len(set(ids)), name )
            allIDs[name] = set( ids )
        hrefs = [(name,link.get('href')) for name,page in self.pages.items() for link in page.iter( f'{XHTML}a' )]
        hrefs += [('toc.ncx',href) for href in re.findall( '<content src="([^"]+)"', self.files['OEBPS/toc.ncx'] )]
        self.assertGreater( len(hrefs), 10 )
        for name,href in hrefs:
            filename, _hash, fragment = href.partition( '#' )
            self.assertIn( filename or name, self.pages, href )
            if fragment: self.assertIn( fragment, allIDs[filename or name], href )

    def test_contentsPage(self) -> None:
        links = [(link.get('href'),link.text) for link in self.pages['nav.xhtml'].iter( f'{XHTML}a' )]
        self.assertEqual( links, [('EZR.xhtml','Ezra'), ('EZR.xhtml#C1','1'), ('EZR.xhtml#C2','B'),
                                  ('PSA.xhtml','Psalms'), ('PSA.xhtml#C1','1'), ('PSA.xhtml#C2','2')] )

    def test_paragraphs(self) -> None:
        self.assertEqual( self.pages['PSA.xhtml'].find( f'.//{XHTML}h1' ).text, 'Psalms' )
        self.assertEqual( self.getText( self.getByClass( 'PSA.xhtml', 'ip' )[0] ), 'The Psalms are songs & prayers.' )
        self.assertEqual( [self.getText( heading ) for heading in self.getByClass( 'PSA.xhtml', 's1' )], ['The two ways'] )
        self.assertEqual( [self.getText( paragraph ) for paragraph in self.getByClass( 'PSA.xhtml', 'q1' )],
                          ['1 1 Blessed is the man < who walks,a', '2 but his delight is in Yahweh’s law.†',
                           '1 Why do the nations rage? 2 The kings rise up.'] ) # \cl Psalm 2 replaces the chapter number
        self.assertEqual( self.getText( self.getByClass( 'PSA.xhtml', 'p' )[0] ), '3-4 He will be like a tree. 5b Published.' )
        self.assertEqual( self.getText( self.getByClass( 'PSA.xhtml', 'nd' )[0] ), 'Yahweh' )

    def test_verseIDs(self) -> None:
        self.assertEqual( [verse.get('id') for verse in self.getByClass( 'PSA.xhtml', 'v' )], ['C1V1','C1V2','C1V3','C1V5','C2V1','C2V2'] )

    def test_chapterLabels(self) -> None:
        self.assertEqual( [self.getText( label ) for label in self.getByClass( 'PSA.xhtml', 'cl' )], ['Psalm 2'] )
        self.assertEqual( [self.getText( label ) for label in self.getByClass( 'EZR.xhtml', 'cl' )], ['Chapter 1', 'Chapter B (3)'] )
        self.assertEqual( self.getByClass( 'EZR.xhtml', 'c' ), [] )

    def test_notes(self) -> None:
        notes = list( self.pages['PSA.xhtml'].iter( f'{XHTML}aside' ) )
        self.assertEqual( [self.getText( note ) for note in notes], ['1:1 Or, happy is the one.', '1:2 Ps 119:1-2; Gen 1:1.', 'a A title note.'] )
        self.assertEqual( notes[0].find( f'.//{XHTML}i' ).text, 'happy' )
        callers = self.getByClass( 'PSA.xhtml', 'note' )
        self.assertEqual( [(caller.text,caller.get('href')) for caller in callers], [('a','#n1'), ('†','#n2'), ('a','#n3')] ) # Letters restart each chapter

    def test_table(self) -> None:
        rows = [[(cell.tag[len(XHTML):],self.getText( cell ),cell.get('colspan')) for cell in row] for row in self.pages['EZR.xhtml'].iter( f'{XHTML}tr' )]
        self.assertEqual( rows, [[('th','Day',None), ('th','Name',None)], [('td','2 One',None), ('td','Boba','2')]] )

    def test_identifierIsStable(self) -> None: # so that e-readers recognise a new version of the same Bible
        self.assertTrue( self.bible.toEPUB( self.tempFolder.joinpath( 'out2' ), dict(self.controls) ) )
        with ZipFile( self.tempFolder.joinpath( 'out2', 'Test.epub' ) ) as zf: package2 = zf.read( 'OEBPS/content.opf' ).decode( 'utf-8' )
        def getIdentifier( package:str ) -> str: return ET.fromstring( package ).find( f'.//{DC}identifier' ).text
        self.assertTrue( getIdentifier( package2 ).startswith( 'urn:uuid:' ) )
        self.assertEqual( getIdentifier( package2 ), getIdentifier( self.files['OEBPS/content.opf'] ) )

    def test_rightToLeft(self) -> None:
        self.bible.toEPUB( self.tempFolder.joinpath( 'outRTL' ), { **self.controls, 'EPUBLanguage':'he' } )
        with ZipFile( self.tempFolder.joinpath( 'outRTL', 'Test.epub' ) ) as zf:
            self.assertIn( 'page-progression-direction="rtl"', zf.read( 'OEBPS/content.opf' ).decode( 'utf-8' ) )
            self.assertIn( 'dir="rtl"', zf.read( 'OEBPS/PSA.xhtml' ).decode( 'utf-8' ) )


if __name__ == '__main__':
    unittest.main()
