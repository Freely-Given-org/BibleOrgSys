#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later
#
# test_ExportFigures.py
#
# Test that figures (pictures) are included in the exports

"""
Tests for Internals/ExportFigures.py and for the exporters that use it
    (except for ODF because it needs LibreOffice).
"""
import sys
import unittest
import os
from pathlib import Path
import shutil
import tempfile
import xml.etree.ElementTree as ET
import zipfile

sys.path.append( os.path.abspath( os.path.join( os.path.dirname(__file__), '../' ) ) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.EpubBible import EpubBible
from BibleOrgSys.Formats.OSISXMLBible import OSISXMLBible
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Internals.ExportFigures import FigureFinder
from BibleOrgSys.Internals.ExportNotKept import getExportNotKeptCounts


PNG = bytes.fromhex( '89504e470d0a1a0a0000000d494844520000000100000001080600000 01f15c4890000000d49444154789c63f8cf c0f01f0005000 1ff56c7 2f0d0000000049454e44ae426082'.replace( ' ', '' ) )
JPG = b'\xff\xd8\xff\xe0 pretend picture'
SOURCE_USFM = '\\id MRK\n\\h Mark\n\\toc1 Mark\n\\mt1 Mark\n\\mt2 \\fig |src="logos/Our_logo.png" size="span" alt="Our logo"\\fig*\n' \
    '\\mt3 \\fig |src="logos/lost.png" size="span" alt="Lost logo"\\fig*\n\\c 1\n\\p\n' \
    '\\v 1 Found \\fig John & Jesus|src="CN0001.tif" size="col" copy="© A <Painter>" ref="1:1"\\fig* text.\n' \
    '\\v 2 Missing \\fig Missing caption|src="missing.jpg" size="col" ref="1:2"\\fig* text.\n' \
    '\\v 3 Secret \\fig Secret caption|src="../secret.png" size="col" ref="1:3"\\fig* text.\n' \
    '\\v 4 Fake \\fig Fake caption|src="fake.png" size="col" ref="1:4"\\fig* text.\n' \
    '\\q1\n\\v 5 Poetry \\fig |logos/Our_logo.png|col|||Poetry caption|1:5\\fig* line.\n' \
    '\\p\n\\v 6 \\wj Words \\fig Words caption|src="missing2.jpg" size="col" ref="1:6"\\fig* here.\\wj*\n'


class ExportFiguresTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_ExportFigures', '0.1' )
        cls.tempFolder = Path( tempfile.mkdtemp() )
        sourceFolder = cls.tempFolder.joinpath( 'source' )
        sourceFolder.joinpath( 'logos' ).mkdir( parents=True )
        sourceFolder.joinpath( 'Figures' ).mkdir()
        sourceFolder.joinpath( '42MRKTEST.SFM' ).write_text( SOURCE_USFM, encoding='utf-8' )
        sourceFolder.joinpath( 'logos/Our_logo.png' ).write_bytes( PNG )
        sourceFolder.joinpath( 'Figures/cn0001.JPG' ).write_bytes( JPG ) # The text has a TIF
        sourceFolder.joinpath( 'fake.png' ).write_text( '<html><script>alert(1)</script></html>' )
        cls.tempFolder.joinpath( 'secret.png' ).write_bytes( PNG ) # Outside of the source folder
        cls.sourceFolder = sourceFolder
        cls.bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree( cls.tempFolder )

    def export( self, methodName:str, missingCount:int=5, **kwargs ) -> Path:
        outputFolder = self.tempFolder.joinpath( methodName + ''.join( kwargs ) )
        with self.assertLogs( level='WARNING' ) as logs: self.assertTrue( getattr( self.bible, methodName )( outputFolder, **kwargs ) )
        missingLines = [line for line in logs.output if "Couldn't find the files for" in line]
        self.assertEqual( len(missingLines), 1 )
        self.assertIn( f'for {missingCount} pictures', missingLines[0] )
        self.assertFalse( [line for line in logs.output if line.startswith( ('CRITICAL','ERROR') ) and 'figure' in line.lower()] )
        return outputFolder

    def checkPictures( self, files:dict[str,bytes], prefix:str='' ) -> None:
        self.assertEqual( { name:contents for name,contents in files.items() if name.endswith( ('.png','.jpg','.JPG') ) },
                            { f'{prefix}images/Our-logo.png':PNG, f'{prefix}images/cn0001.jpg':JPG } )

    def readZip( self, zipFilepath:Path ) -> dict[str,bytes]:
        with zipfile.ZipFile( zipFilepath ) as zf: return { name:zf.read( name ) for name in zf.namelist() }

    def test_finder(self) -> None:
        finder = FigureFinder( self.bible, 'test' )
        def getFile( src:str ): return finder.getFigure( f'Caption|src="{src}" size="col" ref="1:1"' ).filepath
        logoFilepath = self.sourceFolder.resolve().joinpath( 'logos/Our_logo.png' )
        for src in ('logos/Our_logo.png','logos\\Our_logo.png','our_logo.PNG','our_logo.tif','/some/where/Our_logo.png'):
            self.assertEqual( getFile( src ), logoFilepath, src )
        for src in ('../secret.png', str( self.tempFolder.joinpath( 'secret.png' ) ), 'fake.png', '42MRKTEST.SFM', '/etc/passwd', '', '.', 'logos'):
            self.assertIsNone( getFile( src ), src )
        self.sourceFolder.joinpath( 'link.png' ).symlink_to( self.tempFolder.joinpath( 'secret.png' ) )
        try: self.assertIsNone( getFile( 'link.png' ) )
        finally: self.sourceFolder.joinpath( 'link.png' ).unlink()
        figure = finder.getFigure( 'Of \\+nd God\\+nd* here|src="x.jpg" size="col" copy="© Me" ref="1:1"' )
        self.assertEqual( (figure.captionLine,figure.alternativeText), ('Of God here (© Me)','Of God here') )
        self.assertEqual( (figure.getUSFMNote( '1', '2' ),figure.getUSFMNote( '-1', '7' )), ('+ \\fr 1:2 \\ft Of God here','+ \\ft Of God here') )

    def test_HTML5(self) -> None:
        outputFolder = self.export( 'toHTML5' )
        website = outputFolder.joinpath( 'Website' )
        self.checkPictures( { path.relative_to( website ).as_posix():path.read_bytes() for path in website.rglob( '*' ) if path.is_file() } )
        self.checkPictures( self.readZip( outputFolder.joinpath( 'AllWebFiles.zip' ) ) )
        html = next( path for path in website.glob( '*.html' ) if 'MRK' in path.name ).read_text( encoding='utf-8' )
        self.assertIn( 'Found <span class="figure"><img src="images/cn0001.jpg" alt="John &amp; Jesus"><span class="figureCaption">John &amp; Jesus (© A &lt;Painter&gt;)</span></span> text.', html )
        self.assertIn( '<h1 class="mainTitle2"><span class="figure"><img src="images/Our-logo.png" alt="Our logo"></span></h1>', html )
        self.assertNotIn( 'mainTitle3', html )
        self.assertRegex( html, r'Missing <a class="footnoteLinkSymbol" title="Missing caption"' )
        self.assertRegex( html, r'>1:2 </a> <span class="footnoteEntry">Missing caption<' )
        self.assertNotIn( 'secret.png', html )

    def test_Markdown(self) -> None:
        outputFolder = self.export( 'toMarkdown' )
        files = self.readZip( outputFolder.joinpath( 'AllMarkdownFiles.zip' ) )
        self.checkPictures( files )
        self.assertTrue( outputFolder.joinpath( 'images/cn0001.jpg' ).is_file() )
        text = files['BOS-BibleWriter-MRK.md'].decode()
        self.assertIn( '![John & Jesus](images/cn0001.jpg) *John & Jesus (© A &lt;Painter&gt;)*', text )
        self.assertIn( '\n## ![Our logo](images/Our-logo.png)\n', text )
        self.assertNotIn( '\n### ', text )
        self.assertIn( '**1:2** Missing caption', text )

    def test_Obsidian(self) -> None:
        outputFolder = self.export( 'toMarkdown', 4, forObsidian=True )
        files = self.readZip( outputFolder.joinpath( 'AllMarkdownFiles.zip' ) )
        self.checkPictures( files )
        self.assertIn( '![[cn0001.jpg]] *John & Jesus', next( contents for name,contents in files.items() if name.endswith( 'Mark 1.md' ) ).decode() )

    def test_EPUB(self) -> None:
        outputFolder = self.export( 'toEPUB' )
        files = self.readZip( next( outputFolder.glob( '*.epub' ) ) )
        self.checkPictures( files, 'OEBPS/' )
        page = files['OEBPS/MRK.xhtml'].decode()
        ET.fromstring( files['OEBPS/MRK.xhtml'] )
        self.assertIn( '<img src="images/cn0001.jpg" alt="John &amp; Jesus"/><span class="caption">John &amp; Jesus (© A &lt;Painter&gt;)</span>', page )
        self.assertIn( '</a> Missing caption</p></aside>', page )
        self.assertIn( 'href="images/Our-logo.png" media-type="image/png"', files['OEBPS/content.opf'].decode() )
        self.assertIn( 'href="images/cn0001.jpg" media-type="image/jpeg"', files['OEBPS/content.opf'].decode() )

    def test_OSIS(self) -> None:
        schema = Path( __file__ ).resolve().parent.parent.joinpath( 'ExternalSchemas/osisCore.2.1.1-cw1.xsd' )
        outputFolder = self.tempFolder.joinpath( 'OSIS' )
        result = self.bible.toOSISXML( outputFolder, validationSchema=str(schema) )
        if shutil.which( 'xmllint' ): self.assertEqual( result[0], 0, result )
        text = ''.join( path.read_text( encoding='utf-8' ) for path in sorted( outputFolder.glob( '*.xml' ) ) )
        self.assertIn( '<figure src="CN0001.tif" size="col" rights="© A &lt;Painter&gt;"><caption>John &amp; Jesus</caption><reference>1:1</reference></figure>', text )
        self.assertIn( '<figure src="logos/Our_logo.png" alt="Our logo" size="span"></figure>', text )
        self.assertIn( '<figure src="missing.jpg"', text ) # We only use the names
        self.assertIn( '1:5 </reference>Poetry caption</note>', text ) # Figures aren't allowed inside <l>
        self.assertIn( '1:6 </reference>Words caption</note>', text ) # or inside <q>

    def getLines( self, bible ) -> list[tuple[str,str]]:
        """ Load the Bible (without getting any errors), and return its lines """
        with self.assertNoLogs( level='ERROR' ): bible.load()
        return [(entry.getMarker(),entry.getOriginalText().strip()) for entry in bible['MRK']._processedLines if entry.getOriginalText()]

    def test_reloadOSIS(self) -> None:
        outputFolder = self.tempFolder.joinpath( 'OSISReload' )
        self.bible.toOSISXML( outputFolder )
        lines = self.getLines( OSISXMLBible( next( outputFolder.glob( '*.xml' ) ) ) )
        self.assertIn( ('mt2', '\\fig |alt="Our logo" src="logos/Our_logo.png" size="span"\\fig*'), lines )
        self.assertIn( ('v~', 'Found \\fig John & Jesus|src="CN0001.tif" size="col" copy="© A <Painter>" ref="1:1"\\fig* text.'), lines )

    def test_reloadEPUB(self) -> None:
        outputFolder = self.export( 'toEPUB', 5 )
        lines = self.getLines( EpubBible( outputFolder, next( outputFolder.glob( '*.epub' ) ).name ) )
        self.assertIn( ('v~', 'Found \\fig John & Jesus (© A <Painter>)|src="cn0001.jpg"\\fig* text.'), lines )
        self.assertIn( ('v~', 'Poetry \\fig Poetry caption|src="Our-logo.png"\\fig* line.'), lines )
        self.assertTrue( any( text == '\\fig |alt="Our logo" src="Our-logo.png"\\fig*' for _marker,text in lines ) )

    def test_notKept(self) -> None:
        self.assertEqual( getExportNotKeptCounts( self.bible, 'toHTML5' )['pictures'], 5 )
        self.assertEqual( getExportNotKeptCounts( self.bible, 'toText' )['pictures'], 8 )
        self.assertNotIn( 'pictures', getExportNotKeptCounts( self.bible, 'toOSISXML' ) )
# end of ExportFiguresTestCase


if __name__ == '__main__':
    unittest.main()
