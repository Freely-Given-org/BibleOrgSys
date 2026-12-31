#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later
#
# test_PhotoBibleExport.py
#
# Test the export of JPEG pages for camera phones

"""
Tests for toPhotoBible and Formats/PhotoBible.py.
"""
import sys
import unittest
from unittest import mock
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

sys.path.append( os.path.abspath( os.path.join( os.path.dirname(__file__), '../' ) ) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats import PhotoBible
from BibleOrgSys.Formats.USFMBible import USFMBible


CONTROL_FOLDER = Path( __file__ ).resolve().parent.parent.joinpath( 'ControlFiles' )
HAVE_IMAGEMAGICK = os.path.exists( PhotoBible.CONVERT_PROGRAM )
HAVE_PANGO = HAVE_IMAGEMAGICK and 'pango' in PhotoBible.runProgram( [PhotoBible.CONVERT_PROGRAM,'-version'] )
HEBREW = 'בְּרֵאשִׁ֖ית בָּרָ֣א אֱלֹהִ֑ים אֵ֥ת הַשָּׁמַ֖יִם וְאֵ֥ת הָאָֽרֶץ'


@unittest.skipUnless( HAVE_IMAGEMAGICK, "ImageMagick isn't installed" )
class PhotoBibleExportTestCase(unittest.TestCase):

    def setUp(self) -> None:
        BibleOrgSysGlobals.setup( 'test_PhotoBibleExport', '0.1' )
        self.tempFolder = Path( tempfile.mkdtemp() )
        self.addCleanup( shutil.rmtree, self.tempFolder )

    def export( self, text:str, bookName:str='Ruth', fontname:str|None=None ) -> tuple[list[list[str]],list[Path]]:
        """ Returns the ImageMagick commands for the pages, and the paths to the pages. """
        sourceFolder = self.tempFolder.joinpath( 'source' )
        sourceFolder.mkdir()
        sourceFolder.joinpath( '08RUTTEST.SFM' ).write_text( f'\\id RUT\n\\h {bookName}\n\\toc2 {bookName}\n\\mt1 {bookName}\n\\c 1\n\\p\n\\v 1 {text}\n', encoding='utf-8' )
        bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
        bible.load()
        if fontname: bible.settingsDict['PBTextFont'] = bible.settingsDict['PBHeadingFont'] = fontname
        outputFolder = self.tempFolder.joinpath( 'out' )
        outputFolder.mkdir()
        commands, realPopen = [], subprocess.Popen
        def recordPopen( parameters, *args, **kwargs ):
            if any( str(parameter).endswith( '.jpg' ) for parameter in parameters ): commands.append( [str(parameter) for parameter in parameters] )
            return realPopen( parameters, *args, **kwargs )
        with mock.patch.object( PhotoBible.subprocess, 'Popen', recordPopen ):
            self.assertTrue( PhotoBible.createPhotoBible( bible, outputFolder, CONTROL_FOLDER ) )
        pages = sorted( outputFolder.rglob( '*.jpg' ) )
        self.assertTrue( pages )
        self.assertEqual( len(commands), len(pages) )
        return commands, pages

    def countDarkPixels( self, page:Path, crop:str ) -> int:
        """ Count how many pixels have text in that part of the page. """
        output = PhotoBible.runProgram( [PhotoBible.CONVERT_PROGRAM,str(page),'-crop',crop,'+repage','-colorspace','Gray','-threshold','50%','-format','%[fx:round((1-mean)*w*h)]','info:'] )
        return int( float( output ) )

    def test_escapes(self) -> None:
        self.assertEqual( PhotoBible.escapeForDraw( 'a "b" \\ \'c\' 5%' ), '"a \\"b\\" \\\\ \'c\' 5%"' )
        self.assertEqual( PhotoBible.escapeForPango( '<a> & 5% \\' ), '&amp;lt;a&amp;gt; &amp;amp; 5%% \\\\' )

    def test_clusters(self) -> None:
        self.assertEqual( PhotoBible.splitIntoClusters( 'क्षत्रिय' ), ['क्ष','त्रि','य'] )
        self.assertEqual( PhotoBible.splitIntoClusters( 'கொடி' ), ['கொ','டி'] )
        self.assertEqual( PhotoBible.splitIntoClusters( 'พระเจ้า' ), ['พ','ระ','เจ้า'] )
        self.assertEqual( PhotoBible.splitIntoClusters( '「道」。' ), ['「道」。'] )

    def test_plainText(self) -> None:
        """ Including invisible characters (which used to be shown as codes). """
        for text in ('a\u2060b x\u00a0y z\u202fq r\u00ads t\u200bu v\u200dw', '5% & <tag> it\'s "ok"'):
            with self.subTest( text=text ):
                shutil.rmtree( self.tempFolder ); self.tempFolder.mkdir()
                commands, _pages = self.export( text )
                allCommands = ' '.join( ' '.join( command ) for command in commands )
                self.assertNotIn( 'pango:', allCommands )
                self.assertNotRegex( allCommands, r'\\[xu]' )
                self.assertNotRegex( allCommands, '[\u00a0\u00ad\u200b\u200d\u202f\u2060]' )
                if text[0] == 'a': self.assertIn( '¹ab x y z q rs tu vw"', allCommands )
                else: self.assertIn( '¹5% & <tag> it\'s \\"ok\\""', allCommands )

    @unittest.skipUnless( HAVE_PANGO and 'Ezra-SIL' in PhotoBible.getImageMagickFonts(), "Needs Pango and the Ezra SIL font" )
    def test_Hebrew(self) -> None:
        with self.assertNoLogs( PhotoBible.logger, level='ERROR' ): commands, pages = self.export( HEBREW.replace( 'רָ֣א', 'רָ֣\u2060א' ), 'רות' )
        markup = commands[-1][commands[-1].index( '-size' )+2]
        self.assertIn( 'font_family="Ezra SIL,', markup )
        self.assertIn( '\u200f', markup ) # Lines go from right to left
        self.assertNotIn( '\u2060', markup )
        self.assertGreater( self.countDarkPixels( pages[-1], '60x24+178+0' ), 20 ) # The heading is on the right
        self.assertEqual( self.countDarkPixels( pages[-1], '60x24+0+0' ), 0 )
        self.assertGreater( self.countDarkPixels( pages[-1], '240x48+0+30' ), 200 )

    @unittest.skipUnless( HAVE_PANGO, "ImageMagick doesn't have Pango" )
    def test_Devanagari(self) -> None:
        _commands, pages = self.export( 'क्षत्रिय हिन्दी '*12, 'रूत' )
        self.assertGreater( self.countDarkPixels( pages[-1], '100x24+0+0' ), 20 )
        self.assertGreater( self.countDarkPixels( pages[-1], '240x100+0+30' ), 400 )

    @unittest.skipUnless( HAVE_PANGO, "ImageMagick doesn't have Pango" )
    def test_longWords(self) -> None:
        """ Very long words must be split without losing or adding anything. """
        text = 'யோவான்ஸ்நானனின்பிரசங்கம்'*30
        commands, pages = self.export( text, 'ரூத்' )
        self.assertGreater( len(pages), 2 )
        lines = [line for command in commands for line in command[command.index( '-size' )+2].split( '\u200e' )[3:]] # Leave out the space and the heading at the top of each page
        self.assertIn( text, ''.join( line.split( '\\n</span>' )[0].split( '\n</span>' )[0] for line in lines ) )

    @unittest.skipUnless( HAVE_PANGO, "ImageMagick doesn't have Pango" )
    def test_splitWords(self) -> None:
        """ Words that fit on a line of their own aren't split, and verse numbers stay with the next word. """
        words = 'வைத்து ஜெபம்செய்யும்படிக்கு அவர்களை அவரிடத்தில் கொண்டுவந்தார்கள் கொண்டுவந்தவர்களைச் சீடர்கள் அதட்டினார்கள்'.split()
        commands, _pages = self.export( ' '.join( words*3 ) + ''.join( f'\n\\v {v} {word}' for v,word in enumerate( words, start=2 ) ), 'ரூத்' )
        lines = [line.split( '\\n</span>' )[0].split( '\n</span>' )[0].strip() for command in commands for line in command[command.index( '-size' )+2].split( '\u200e' )[3:]]
        foundWords = [word.lstrip( '⁰¹²³⁴⁵⁶⁷⁸⁹' ) for line in lines for word in line.split()]
        for word in words:
            if word != 'கொண்டுவந்தவர்களைச்': self.assertEqual( foundWords.count( word ), 4, word ) # That one is wider than the page
        self.assertEqual( ''.join( foundWords ), 'ரூத்' + ''.join( words*4 ) ) # After the heading
        for line in lines: self.assertNotRegex( line, '[⁰¹²³⁴⁵⁶⁷⁸⁹]$' )

    @unittest.skipUnless( 'Gentium-Plus' in (PhotoBible.getImageMagickFonts() if HAVE_IMAGEMAGICK else ()), "Needs the Gentium Plus font" )
    def test_Greek(self) -> None:
        commands, _pages = self.export( 'ἀγαπητέ, πιστὸν ποιεῖς ὃ ἐὰν ἐργάσῃ', 'Ῥούθ' )
        self.assertIn( 'Gentium-Plus', commands[-1] )
        self.assertNotIn( 'Charis-SIL', commands[-1] )
        self.assertNotIn( 'pango:', ' '.join( commands[-1] ) )

    def test_givenFont(self) -> None:
        commands, _pages = self.export( 'Plain text.', fontname='DejaVu-Sans' )
        self.assertIn( 'DejaVu-Sans', commands[-1] )
        self.assertNotIn( 'Charis-SIL', commands[-1] )

    def test_MatthewZip(self) -> None:
        """ The zip file of just Matthew needs its pages, no matter what the book abbreviation is. """
        for toc3 in ('','\\toc3 Mat\n','\\toc3 Mt\n','\\toc3 மத்\n'):
            with self.subTest( toc3=toc3 ):
                folder = Path( tempfile.mkdtemp( dir=self.tempFolder ) )
                sourceFolder, outputFolder = folder.joinpath( 'source' ), folder.joinpath( 'out' )
                sourceFolder.mkdir(); outputFolder.mkdir()
                for filename,code,extra in (('41MATTEST.SFM','MAT',toc3),('42MRKTEST.SFM','MRK','')):
                    sourceFolder.joinpath( filename ).write_text( f'\\id {code}\n\\h Book\n{extra}\\mt1 Book\n\\c 1\n\\p\n\\v 1 Some text.\n', encoding='utf-8' )
                bible = USFMBible( sourceFolder, givenAbbreviation='TEST' )
                bible.load()
                self.assertTrue( PhotoBible.createPhotoBible( bible, outputFolder, CONTROL_FOLDER ) )
                pages = sorted( str( page.relative_to( outputFolder ) ) for page in outputFolder.glob( 'NT/40-*/**/*.jpg' ) )
                self.assertTrue( pages )
                with zipfile.ZipFile( outputFolder.joinpath( 'MatthewPhotoBible.zip' ) ) as zipFile: self.assertEqual( sorted( zipFile.namelist() ), pages )
# end of PhotoBibleExportTestCase


if __name__ == '__main__':
    unittest.main()
