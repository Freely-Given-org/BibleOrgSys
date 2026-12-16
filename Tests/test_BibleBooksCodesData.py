# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# test_BibleBooksCodesData.py
#
# Module testing the Bible books codes XML file and the tables derived from it
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Checks that BibleBooksCodes.xml is valid, and that everything made from it is up to date:
    BibleBooksCodes.xml -> DerivedFiles (JSON, pickle, TSV) -> TSV in Rust/bos_books_codes -> src/lib.rs
"""
import pickle
import shutil
import subprocess
import sys
from pathlib import Path

import bos_books_codes_py
import pytest
import rnc2rng
from lxml import etree

from BibleOrgSys.BibleOrgSysGlobals import BOS_DATAFILES_FOLDERPATH, BOS_DERIVED_DATAFILES_FOLDERPATH
from BibleOrgSys.Reference.Converters.BibleBooksCodesConverter import BibleBooksCodesConverter


LAST_MODIFIED_DATE = '2026-12-17' # by Claude for RJH

XML_FILEPATH = BOS_DATAFILES_FOLDERPATH.joinpath( 'BibleBooksCodes.xml' )
RUST_FOLDERPATH = Path( __file__ ).resolve().parents[1].joinpath( 'Rust/bos_books_codes/' )
UPDATE_MESSAGE = "is out of date: see the instructions at the top of BibleBooksCodesConverter.py"


@pytest.fixture( scope='module' )
def converter() -> BibleBooksCodesConverter:
    return BibleBooksCodesConverter().loadAndValidate()


def test_XML_is_valid() -> None:
    schema = rnc2rng.dumps( rnc2rng.load( str( XML_FILEPATH.with_suffix( '.rnc' ) ) ) )
    relaxNG = etree.RelaxNG( etree.fromstring( schema.encode( 'utf-8' ) ) )
    tree = etree.parse( XML_FILEPATH, etree.XMLParser( dtd_validation=True ) ) # Raises an exception if it doesn't match its DTD
    assert relaxNG.validate( tree ), relaxNG.error_log


@pytest.mark.parametrize( 'extension', ('json', 'tsv') )
def test_derived_text_files_are_up_to_date( converter, tmp_path, extension ) -> None:
    filename = f'BibleBooksCodes_Tables.{extension}'
    exportFunction = { 'json':converter.exportDataToJSON, 'tsv':converter.exportDataToTSV }[extension]
    exportFunction( tmp_path.joinpath( filename ) )
    assert tmp_path.joinpath( filename ).read_text( encoding='utf-8' ) \
        == BOS_DERIVED_DATAFILES_FOLDERPATH.joinpath( filename ).read_text( encoding='utf-8' ), f"{filename} {UPDATE_MESSAGE}"


def test_derived_pickle_is_up_to_date( converter ) -> None:
    with open( BOS_DERIVED_DATAFILES_FOLDERPATH.joinpath( 'BibleBooksCodes_Tables.pickle' ), 'rb' ) as pickleFile:
        assert pickle.load( pickleFile ) == converter.importDataToPython(), f"BibleBooksCodes_Tables.pickle {UPDATE_MESSAGE}"


def test_Rust_TSV_is_up_to_date() -> None:
    filename = 'BibleBooksCodes_Tables.tsv'
    assert RUST_FOLDERPATH.joinpath( filename ).read_bytes() \
        == BOS_DERIVED_DATAFILES_FOLDERPATH.joinpath( filename ).read_bytes(), f"Rust/bos_books_codes/{filename} {UPDATE_MESSAGE}"


def test_Rust_source_is_up_to_date( tmp_path ) -> None:
    for filename in ('build_static_tables.py', 'lib.src.rs', 'BibleBooksCodes_Tables.tsv'):
        shutil.copy( RUST_FOLDERPATH.joinpath( filename ), tmp_path )
    tmp_path.joinpath( 'src/' ).mkdir()
    subprocess.run( [sys.executable, 'build_static_tables.py'], cwd=tmp_path, check=True, capture_output=True )
    assert tmp_path.joinpath( 'src/lib.rs' ).read_text( encoding='utf-8' ) \
        == RUST_FOLDERPATH.joinpath( 'src/lib.rs' ).read_text( encoding='utf-8' ), "src/lib.rs is out of date: run cargo build"


def test_compiled_codes_match_XML( converter ) -> None:
    """ Checks the installed Rust extension, not just its source files. """
    assert sorted( bos_books_codes_py.get_all_bos_book_codes() ) == sorted( converter.importDataToPython()['referenceAbbreviationDict'] )
# end of test_BibleBooksCodesData.py
