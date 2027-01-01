"""
Tests for the links from notes back to the text, for combined notes which have labels like a and b, and for notes and verses after psalm titles,
    in several different exports.
"""
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.HTML5Bible import formatHTMLVerseText, getHTMLAnchor, getVerseNumbersIn
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Internals.InlineMarkup import getNoteSubLabel


HEADER = '\\id {0}\n\\usfm 3.0\n\\h {1}\n\\toc1 {1}\n\\toc2 {1}\n\\toc3 {2}\n\\mt1 {1}\n'
GENESIS = HEADER.format( 'GEN', 'Genesis', 'Gen' ) + '\\ip Intro.\\f + \\ft Intro note.\\f*\n\\c 49\n\\s1 Blessings\n\\p\n' \
    '\\v 30 Cave.\\f + \\fr 49.30 \\ft Full stop.\\f*\n' \
    '\\rem A remark\n\\s1 Tomb\\f + \\fr 49:31 \\ft Heading.\\f*\n\\p\n\\v 31 Buried.\\x + \\xo 49:31: a \\xt Gen 49:30; \\xo b \\xt Gen 49:32.\\x*\n' \
    '\\v 32-33 Bought.\\f + \\fr 49:32a \\ft Range.\\f*\n'
PSALMS = HEADER.format( 'PSA', 'Psalms', 'Psa' ) + '\\c 3\n\\s1 Safe\n\\d A psalm of David.\\f + \\fr 3:0 \\ft Title note.\\f*\n\\v 1 Lord, how many.\n\\q1\n\\v 2 Many say.\n' \
    '\\c 4\n\\d\n\\v 1 For the director.\n\\q1\n\\v 2 Answer me.\n'


LUKE = HEADER.format( 'LUK', 'Luke', 'Luk' ) + '\\io1 The start \\ior 1:2\\ior*\n\\c 1\n\\p\n\\v 1-3 Many.\n\\v 3 Again.\n\\v 4a So.\n\\v 4b That.\n\\v 5,7 Zechariah.\n' \
    '\\c 2\n\\s1 Parallel\n\\r (Luke 1:2; Luke 1:4; Luke 1:7)\n\\p\n\\v 1 Decree.\n'


class NoteLinksAndLabelsTests( unittest.TestCase ):

    @classmethod
    def setUpClass( cls ) -> None:
        BibleOrgSysGlobals.setup( 'test_NoteLinksAndLabels', '0.1' )
        BibleOrgSysGlobals.preloadCommonData()
        cls.folder = Path( tempfile.mkdtemp() )
        source = cls.folder.joinpath( 'source' )
        source.mkdir()
        source.joinpath( '01GENTEST.SFM' ).write_text( GENESIS, encoding='utf-8' )
        source.joinpath( '19PSATEST.SFM' ).write_text( PSALMS, encoding='utf-8' )
        source.joinpath( '42LUKTEST.SFM' ).write_text( LUKE, encoding='utf-8' )
        cls.bible = USFMBible( source, givenName='Test', givenAbbreviation='TEST' )
        cls.bible.load()

    @classmethod
    def tearDownClass( cls ) -> None:
        shutil.rmtree( cls.folder )

    def export( self, functionName:str, pattern:str ) -> str:
        outputFolder = self.folder.joinpath( functionName )
        if not outputFolder.exists(): getattr( self.bible, functionName )( outputFolder )
        return next( outputFolder.glob( pattern ) ).read_text( encoding='utf-8' )

    def checkHTMLLinks( self, html:str ) -> None:
        ids = re.findall( r' id="([^"]+)"', html )
        for target in re.findall( r'href="#([^"]*)"', html ): self.assertIn( target, ids )

    def test_HTML( self ) -> None:
        genesis, psalms = self.export( 'toHTML5', '**/*GEN.html' ), self.export( 'toHTML5', '**/*PSA.html' )
        self.checkHTMLLinks( genesis ); self.checkHTMLLinks( psalms )
        for expected in ('href="#C49V30">49.30', 'href="#C49V31">49:31: a', 'href="#C49V30">49:31 <', 'href="#C49V32-33">49:32a', 'href="#C49V30" class="bookNav">Book start'): self.assertIn( expected, genesis )
        self.assertRegex( genesis, r'49:31: a *</a>.*49:30.*; b .*49:32' )
        self.assertIn( 'href="#CS3">3:0', psalms )

    def test_HTML_anchors( self ) -> None:
        for C,V,expected in (('-1','4',None), ('0','1',None), ('3','0','CS3'), ('3','','CS3'), ('3','16','C3V16'), ('3','16-17','C3V16-17'), ('۴۲','','CS42'), ('۳','۱۶','C3V16')):
            self.assertEqual( getHTMLAnchor( C, V ), expected )

    def test_verses_in_ranges( self ) -> None:
        """ Links can be to any verse, even if it's only in a range or only in parts """
        for V,expected in (('5',[]), ('50-51',[50,51]), ('4a',[4]), ('2b-4a',[2,3,4]), ('5,7',[5,7]), ('1-2,4',[1,2,4]), ('9-3',[9]), ('',[]), ('x',[])):
            self.assertEqual( getVerseNumbersIn( V ), expected )

        def check( html:str ) -> None:
            ids = re.findall( r' id="(C[0-9]+V[^"]+)"', html )
            self.assertEqual( ids, ['C1V1-3','C1V1','C1V2', 'C1V3', 'C1V4a','C1V4', 'C1V4b', 'C1V5,7','C1V5','C1V7', 'C2V1'] ) # No duplicates
            self.assertIn( '<span id="C1V2"></span>', html )
            targets = re.findall( r'href="[^"#]*#(C1V[0-9]+)"', html )
            for target in ('C1V2','C1V4','C1V7'): self.assertIn( target, targets )
            self.checkHTMLLinks( html )
        check( self.export( 'toHTML5', '**/*LUK.html' ) )
        pythonFolder = self.folder.joinpath( 'PythonHTML5' )
        with patch.dict( 'sys.modules', { 'bible_organisational_system':None } ): # So then it has to use the Python code
            self.bible.toHTML5( pythonFolder )
        check( next( pythonFolder.glob( '**/*LUK.html' ) ).read_text( encoding='utf-8' ) )

    def test_Python_HTML( self ) -> None:
        """ The BibleDoor export, etc. use the Python version """
        entry = next( entry for entry in self.bible.books['GEN']._processedLines if 'Buried' in entry.getAdjustedText() )
        ourGlobals = { 'nextFootnoteIndex':0, 'footnoteHTML5':[], 'nextEndnoteIndex':0, 'endnoteHTML5':[], 'nextXRefIndex':0, 'xrefHTML5':[] }
        formatHTMLVerseText( 'GEN', '49', '31', entry.getAdjustedText(), entry.getExtras(), ourGlobals )
        self.assertRegex( ''.join( ourGlobals['xrefHTML5'] ), r'href="#C49V31">49:31: a *</a> .*Gen 49:30; b .*Gen 49:32' )

    def test_labels( self ) -> None:
        self.assertEqual( getNoteSubLabel( '+ \\xo 1:1 \\xt Gen 2:2.', '1:1 ', True ).strip(), '' )
        self.assertRegex( self.export( 'toZefaniaXML', '*.xml' ), r'>a (<[^>]+>)*Gen 49:30; (<[^>]+>)*b (<[^>]+>)*Gen 49:32' )
        self.assertRegex( self.export( 'toHaggaiXML', '*.xml' ), r'>a (<[^>]+>)*Gen 49:30; (<[^>]+>)*b (<[^>]+>)*Gen 49:32' )
        self.assertRegex( self.export( 'toYET', '*.yet' ), r'(?m)^xref\t1\t49\t31\t1\ta (@<[^>]*>)?Gen 49:30(@/)?; b (@<[^>]*>)?Gen 49:32' )
        self.export( 'toMarkdown', '**/*.md' )
        folder = self.folder.joinpath( 'epub' )
        self.bible.toEPUB( folder )
        with ZipFile( next( folder.glob( '**/*.epub' ) ) ) as zipFile:
            text = ''.join( zipFile.read( name ).decode( 'utf-8' ) for name in zipFile.namelist() if name.endswith( 'html' ) )
        self.assertRegex( text, r'49:31: a(.(?!</li>|</aside>))*49:30(.(?!</li>|</aside>))*; b .*49:32' )

    def test_psalm_title_notes_in_YET( self ) -> None:
        text = self.export( 'toYET', '*.yet' )
        self.assertIn( 'footnote\t19\t3\t1\t1\tTitle note.', text )
        self.assertRegex( text, r'(?m)^verse\t19\t3\t1\t(@@)?(@.)*@<f1@>@/ ?(@.)?Lord, how many' )

    def test_verses_after_psalm_titles( self ) -> None:
        """ They need their own paragraph, unless the title is in the verse itself """
        usx = self.export( 'toUSXXML', '**/*PSA.usx' )
        self.assertRegex( usx, r'(?s)<para style="d">A psalm of David\.<note.*?</note>\s*</para>\s*<para style="[a-z]+">\s*<verse number="1"[^>]*/>\s*Lord' )
        self.assertRegex( usx, r'<para style="d">\s*<verse number="1"[^>]*/>\s*For the director' )
        usfx = self.export( 'toUSFXXML', '**/*.xml' )
        self.assertRegex( usfx, r'(?s)A psalm of David\.<f .*?</f>\s*</[a-z]+>\s*<p[^>]*>\s*<v id="1"[^>]*/>\s*Lord' )
        usj = self.export( 'toUSJ', '**/*PSA.usj' )
        title = usj[usj.index( 'A psalm of David' ):]
        self.assertIn( '"para"', title[:title.index( 'Lord, how many' )] )
# end of NoteLinksAndLabelsTests


if __name__ == '__main__':
    unittest.main()
