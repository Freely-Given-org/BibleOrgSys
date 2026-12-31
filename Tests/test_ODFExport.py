#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later
#
# test_ODFExport.py
#
# Test how toODF starts and stops LibreOffice, and that it notices any files that weren't written

"""
Tests for Formats/ODFBible.py

Most of these are skipped if LibreOffice and its Python module (uno) aren't installed.
"""
import sys
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
from tempfile import TemporaryDirectory
import time
import zipfile

BOS_FOLDERPATH = Path( __file__ ).resolve().parent.parent
sys.path.append( str(BOS_FOLDERPATH) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats import ODFBible
from BibleOrgSys.Formats.USFMBible import USFMBible

SYSTEM_PACKAGES = '/usr/lib/python3/dist-packages' # Where Linux puts uno (but virtual environments don't look there)
try: import uno
except ImportError:
    sys.path.append( SYSTEM_PACKAGES )
    try: import uno
    except ImportError: uno = None
HAVE_LIBREOFFICE = uno is not None and os.name == 'posix' and bool( shutil.which( 'libreoffice' ) or shutil.which( 'soffice' ) )

SOURCES = { '64-2JN.SFM':'\\id 2JN\n\\h 2 John\n\\mt1 2 John\n\\c 1\n\\p\n\\v 1 The elder writes\\f + \\ft Or: sends\\f* this.\n',
            '65-3JN.SFM':'\\id 3JN\n\\h 3 John\n\\mt1 3 John\n\\ip See (\\xt \\ref 1 John 4:8|1JN 4:8\\ref*\\xt*) first.\n\\c 1\n\\cd About Gaius\n\\p\n\\v 1 To dear Gaius.\n' }

EXPORT_PROGRAM = """
import sys; sys.path[:0] = [sys.argv[1]]; sys.path.append( sys.argv[2] )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible
if __name__ == '__main__':
    BibleOrgSysGlobals.setup( 'test_ODFExport', '0.1' )
    bible = USFMBible( sys.argv[3], givenAbbreviation='TEST' ); bible.load()
    sys.exit( 0 if bible.toODF( sys.argv[4] ) else 1 )
"""

START_PROGRAM = """
import sys, time; sys.path[:0] = [sys.argv[1]]; sys.path.append( sys.argv[2] )
from BibleOrgSys.Formats.ODFBible import LibreOfficeServer
with LibreOfficeServer() as server:
    server.start( 100 )
    print( server.process.pid, server.pipeName, server.profileFolderpath, flush=True )
    time.sleep( 100 )
"""


def isGroupRunning( processGroup:int ) -> bool:
    try: os.killpg( processGroup, 0 )
    except ProcessLookupError: return False
    return True


class CheckODFFileTestCase(unittest.TestCase):

    def test_checkODFFile(self) -> None:
        with TemporaryDirectory() as folder:
            filepath = Path( folder ).joinpath( 'test.odt' )
            with self.assertRaisesRegex( OSError, "didn't write" ): ODFBible.checkODFFile( filepath, None )
            filepath.write_bytes( b'' )
            with self.assertRaisesRegex( OSError, 'bad file' ): ODFBible.checkODFFile( filepath, None )
            with zipfile.ZipFile( filepath, 'w' ) as zf: zf.writestr( 'content.xml', '<a/>' )
            ODFBible.checkODFFile( filepath, None )
            with self.assertRaisesRegex( OSError, "didn't replace" ): ODFBible.checkODFFile( filepath, filepath.stat().st_mtime_ns )


@unittest.skipUnless( HAVE_LIBREOFFICE, "LibreOffice isn't installed" )
class ODFExportTestCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        BibleOrgSysGlobals.setup( 'test_ODFExport', '0.1' )
        cls.tempFolder = TemporaryDirectory()
        cls.folder = Path( cls.tempFolder.name )
        cls.sourceFolder = cls.folder.joinpath( 'source' )
        cls.sourceFolder.mkdir()
        for filename,text in SOURCES.items(): cls.sourceFolder.joinpath( filename ).write_text( text, encoding='utf-8' )
        cls.bible = USFMBible( cls.sourceFolder, givenAbbreviation='TEST' )
        cls.bible.load()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tempFolder.cleanup()

    def waitUntilStopped( self, processGroup:int ) -> None:
        giveUpTime = time.monotonic() + 10
        while isGroupRunning( processGroup ) and time.monotonic() < giveUpTime: time.sleep( 0.05 )
        self.assertFalse( isGroupRunning( processGroup ) )

    def checkFiles( self, outputFolder:Path ) -> None:
        self.assertEqual( sorted( path.name for path in outputFolder.iterdir() ),
                            ['00-JN2_BOS-BibleWriter.odt','01-JN3_BOS-BibleWriter.odt','AllODFFiles.zip'] )
        with zipfile.ZipFile( outputFolder.joinpath( '01-JN3_BOS-BibleWriter.odt' ) ) as zf:
            content = re.sub( '</?text:span[^>]*>', '', zf.read( 'content.xml' ).decode() )
        self.assertIn( 'To dear Gaius.', content )
        self.assertIn( 'See (1 John 4:8) first.', content )
        self.assertRegex( content, '<text:p text:style-name="Descriptive_20_Title">About Gaius</text:p>' )

    def test_severalAtOnce(self) -> None:
        """ They mustn't stop each other (or anyone else's LibreOffice), and folder names can have special characters """
        with subprocess.Popen( ['sh','-c','sleep 100; :','libreoffice StarOffice.ServiceManager'] ) as otherProcess: # It looks like the ones that we used to stop
            try:
                outputFolders = [self.folder.joinpath( f'Output #{n} 50%20é' ) for n in range( 3 )]
                def export( outputFolder:Path ) -> int:
                    return subprocess.run( [sys.executable, '-c', EXPORT_PROGRAM, str(BOS_FOLDERPATH), SYSTEM_PACKAGES, str(self.sourceFolder), str(outputFolder)],
                                            stdout=subprocess.DEVNULL, timeout=100 ).returncode
                with ThreadPoolExecutor() as executor: self.assertEqual( list( executor.map( export, outputFolders ) ), [0,0,0] )
                for outputFolder in outputFolders: self.checkFiles( outputFolder )
                self.assertIsNone( otherProcess.poll() )
            finally: otherProcess.kill()

    def test_fileNotWritten(self) -> None:
        """ We used to say that it was successful """
        realCheck = ODFBible.checkODFFile
        def removeThenCheck( filepath, oldModificationTime ) -> None:
            if 'JN2' in str(filepath): os.remove( filepath )
            realCheck( filepath, oldModificationTime )
        outputFolder = self.folder.joinpath( 'notWritten' )
        with patch.object( ODFBible, 'checkODFFile', removeThenCheck ), self.assertLogs( level='ERROR' ) as logs:
            self.assertFalse( self.bible.toODF( outputFolder ) )
        self.assertIn( "JN2 failed with FileNotFoundError LibreOffice didn't write", '\n'.join( logs.output ) )
        self.assertIn( 'finished with 1 file(s) but 1 book(s) failed: JN2', '\n'.join( logs.output ) )
        self.assertTrue( outputFolder.joinpath( '01-JN3_BOS-BibleWriter.odt' ).is_file() )

    def test_timeout(self) -> None:
        """ If LibreOffice locks up, it gets stopped, and then we can start it again """
        with ODFBible.LibreOfficeServer() as server:
            desktop = server.start( 100 )
            processGroup, pipeName = server.process.pid, server.pipeName
            server.timer.cancel()
            os.killpg( processGroup, signal.SIGSTOP )
            server.timer = ODFBible.Timer( 0.5, server._timeout, (server.process,) )
            server.timer.start()
            with self.assertRaises( Exception ): desktop.loadComponentFromURL( 'private:factory/swriter', '_blank', 0, () )
            self.assertTrue( server.timedOut )
            document = server.start( 100 ).loadComponentFromURL( 'private:factory/swriter', '_blank', 0, () )
            self.assertFalse( server.timedOut )
            self.waitUntilStopped( processGroup )
            document.dispose()
            processGroup = server.process.pid
            server.stop()
            self.waitUntilStopped( processGroup )
        self.assertFalse( server.profileFolderpath.exists() )
        self.assertFalse( list( Path( '/tmp' ).glob( f'OSL_PIPE_*{pipeName}' ) ) )

    def test_weGetKilled(self) -> None:
        """ LibreOffice mustn't keep running if our program gets killed """
        with subprocess.Popen( [sys.executable, '-c', START_PROGRAM, str(BOS_FOLDERPATH), SYSTEM_PACKAGES], stdout=subprocess.PIPE, text=True ) as program:
            processGroup, pipeName, profileFolder = program.stdout.readline().split( None, 2 )
            self.assertTrue( isGroupRunning( int(processGroup) ) )
            program.kill()
        self.waitUntilStopped( int(processGroup) )
        profileFolderpath = Path( profileFolder.strip() )
        self.assertTrue( profileFolderpath.name.startswith( 'BOS_LibreOffice_' ) )
        shutil.rmtree( profileFolderpath )
        Path( f'/tmp/OSL_PIPE_{os.getuid()}_{pipeName}' ).unlink( missing_ok=True )

    def test_programMissing(self) -> None:
        with patch.object( ODFBible.shutil, 'which', lambda _name: None ), self.assertLogs( level='CRITICAL' ) as logs:
            self.assertFalse( self.bible.toODF( self.folder.joinpath( 'missing' ) ) )
        self.assertIn( "Can't find the LibreOffice program", '\n'.join( logs.output ) )


if __name__ == '__main__':
    unittest.main()
