#!/usr/bin/env python3
"""
Tests that the processes started by doAllExports use the settings of the main process.

Since Python 3.14, new processes on Linux start with the default settings ('forkserver'),
    e.g., PhotoBible pages were rendered one at a time because maxProcesses was back to 1.
"""
import multiprocessing
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert( 0, str( Path(__file__).resolve().parent.parent ) )
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys import BibleWriter


def readSettings( _dummy=None ) -> tuple:
    """
    Runs in a new process.
    """
    return ( BibleOrgSysGlobals.maxProcesses, BibleOrgSysGlobals.verbosityLevel, BibleOrgSysGlobals.missionCriticalFlag,
             BibleOrgSysGlobals.strictCheckingFlag, bool(BibleOrgSysGlobals.USFMAllExpandedCharacterMarkers),
             str(BibleWriter.defaultControlFolderpath), BibleOrgSysGlobals.alreadyMultiprocessing )


class FakeBible:
    """
    Saves the settings instead of doing the ODF export.
    """
    def __init__( self, result:bool ) -> None:
        self.result = result
    def _tryODFExport( self, outputFolderpath ) -> bool:
        Path( outputFolderpath ).joinpath( 'settings.txt' ).write_text( repr( readSettings() ), encoding='utf-8' )
        return self.result


class ExportWorkerSettingsTests( unittest.TestCase ):
    def setUp( self ) -> None:
        self.savedSettings = BibleOrgSysGlobals.getWorkerSettings()
        self.context = multiprocessing.get_context( 'forkserver' if 'forkserver' in multiprocessing.get_all_start_methods() else 'spawn' )
        BibleOrgSysGlobals.preloadCommonData()
        BibleOrgSysGlobals.setVerbosity( 0 )
        BibleOrgSysGlobals.setMissionCriticalFlag()
        BibleOrgSysGlobals.maxProcesses = 7
        self.workerSettings = BibleOrgSysGlobals.getWorkerSettings()
        self.controlFolderpath = Path( 'SomeControlFiles/' )

    def tearDown( self ) -> None:
        BibleOrgSysGlobals.setWorkerSettings( self.savedSettings, isPoolWorker=False )

    def test_pool_workers( self ) -> None:
        with self.context.Pool( 1, initializer=BibleWriter._setUpExportProcess, initargs=(self.workerSettings, self.controlFolderpath) ) as pool:
            settings = pool.map( readSettings, [None] )[0]
        self.assertEqual( settings, (7, 0, True, False, True, 'SomeControlFiles', True) )

    def test_ODF_process( self ) -> None:
        for result in (True, False):
            with self.subTest( result=result ), TemporaryDirectory() as folderpath:
                process = self.context.Process( target=BibleWriter._runODFExportProcess,
                                                args=(FakeBible( result ), folderpath, self.workerSettings, self.controlFolderpath) )
                process.start(); process.join()
                self.assertEqual( process.exitcode, 0 if result else 1 )
                # alreadyMultiprocessing must be False else toODF doesn't use its timeouts
                self.assertEqual( Path( folderpath ).joinpath( 'settings.txt' ).read_text( encoding='utf-8' ),
                                    repr( (7, 0, True, False, True, 'SomeControlFiles', False) ) )


if __name__ == '__main__':
    unittest.main()
