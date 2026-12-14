#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# USFM2Bible.py
#
# Module handling compilations of USFM2 Bible books
#
# Copyright (C) 2010-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Module for defining and manipulating complete or partial USFM2 Bibles,
    i.e., folders of USFM files where no file declares \\usfm 3.

The loading is done by USFMBible (using USFM2BibleBook for each book).

NOTE: If it has a .SSF file, then it should be considered a PTX7Bible.
    Or if it has a Settings.XML file, then it should be considered a PTX8Bible.

Restored in Dec 2026 after the original module was removed (May 2026)
    because there are still many USFM2 Bibles around.
"""
from pathlib import Path

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.BibleOrgSysGlobals import fnPrint, vPrint, dPrint
from BibleOrgSys.Formats.USFMBible import USFMBible, checkUSFMFolders
from BibleOrgSys.Formats.USFM2BibleBook import USFM2BibleBook


LAST_MODIFIED_DATE = '2026-12-14' # by RJH
SHORT_PROGRAM_NAME = "USFM2Bible"
PROGRAM_NAME = "USFM2 Bible handler"
PROGRAM_VERSION = '0.90'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'

DEBUGGING_THIS_MODULE = False



def USFM2BibleFileCheck( givenFolderName, strictCheck:bool=True, autoLoad:bool=False, autoLoadBooks:bool=False, discountSSF:bool=True ) -> 'bool | USFM2Bible | int | None':
    """
    Given a folder, search for USFM2 Bible files or folders in the folder and in the next level down.
    (Folders with a \\usfm 3 declaration are handled by USFMBibleFileCheck.)

    Returns False if an error is found.

    if autoLoad is false (default)
        returns None, or the number of Bibles found.

    if autoLoad is true and exactly one USFM2 Bible is found,
        returns the loaded USFM2Bible object.

    if discountSSF is set, finding a SSF file prevents a True result.
    """
    return checkUSFMFolders( 'USFM2BibleFileCheck', USFM2Bible, False,
                    givenFolderName, strictCheck, autoLoad, autoLoadBooks, discountSSF )
# end of USFM2BibleFileCheck



class USFM2Bible( USFMBible ):
    """
    Class to load and manipulate USFM2 Bibles.
    """
    bookClass = USFM2BibleBook # The class used to load each book

    def __init__( self, sourceFolder, givenName:str|None=None, givenAbbreviation:str|None=None, encoding:str|None=None, *, versification=None ) -> None:
        """
        Create the internal USFM2 Bible object.

        Note that sourceFolder can be None if we don't know that yet.
        """
        if (DEBUGGING_THIS_MODULE) or BibleOrgSysGlobals.debugFlag:
            fnPrint( DEBUGGING_THIS_MODULE, f"USFM2Bible.__init__( '{sourceFolder}', gN='{givenName}', gA='{givenAbbreviation}', e='{encoding}' )" )
        super().__init__( sourceFolder, givenName, givenAbbreviation, encoding, versification=versification )
        self.objectNameString = 'USFM2 Bible object'
        self.objectTypeString = 'USFM2'
    # end of USFM2Bible.__init__
# end of class USFM2Bible



def briefDemo() -> None:
    """
    Demonstrate reading and checking some Bible databases.
    """
    BibleOrgSysGlobals.introduceProgram( __name__, PROGRAM_NAME_VERSION, LAST_MODIFIED_DATE )

    testFolder = BibleOrgSysGlobals.BOS_TEST_DATA_FOLDERPATH.joinpath( 'USFM2AllMarkersProject/' )
    result1 = USFM2BibleFileCheck( testFolder )
    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"USFM2 TestA1 {result1}" )
    result2 = USFM2BibleFileCheck( testFolder, autoLoadBooks=True )
    vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"USFM2 TestA2 {result2}" )
# end of USFM2Bible.briefDemo

def fullDemo() -> None:
    """
    Full demo to check class is working
    """
    briefDemo()

    haiolaFolder = Path( '/srv/Bibles/USFM Bibles/Haiola USFM test versions/' )
    if haiolaFolder.is_dir():
        for testFolder in sorted( haiolaFolder.iterdir() )[:3]:
            result = USFM2BibleFileCheck( testFolder, autoLoadBooks=True )
            vPrint( 'Normal', DEBUGGING_THIS_MODULE, f"USFM2 Haiola {testFolder.name}: {result}" )
# end of USFM2Bible.fullDemo

if __name__ == '__main__':
    from multiprocessing import set_start_method, freeze_support
    set_start_method('fork') # The default was changed on POSIX systems from 'fork' to 'forkserver' in Python3.14
    freeze_support() # Multiprocessing support for frozen Windows executables

    # Configure basic set-up
    parser = BibleOrgSysGlobals.setup( SHORT_PROGRAM_NAME, PROGRAM_VERSION, LAST_MODIFIED_DATE )
    BibleOrgSysGlobals.addStandardOptionsAndProcess( parser, exportAvailable=True )

    fullDemo()

    BibleOrgSysGlobals.closedown( PROGRAM_NAME, PROGRAM_VERSION )
# end of USFM2Bible.py
