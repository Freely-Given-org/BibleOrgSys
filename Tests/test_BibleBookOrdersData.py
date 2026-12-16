# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# test_BibleBookOrdersData.py
#
# Module testing the book orders XML files and the tables derived from them
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Checks that each XML file is valid (against its own DTD, the Relax NG schema, and the BOS book codes),
    and that the derived files are up to date with the XML.
"""
import pickle
import shutil
import subprocess

import bos_books_codes_py
import pytest
import rnc2rng
from lxml import etree

from BibleOrgSys.BibleOrgSysGlobals import BOS_DATAFILES_FOLDERPATH, BOS_DERIVED_DATAFILES_FOLDERPATH
from BibleOrgSys.Reference.Converters.BibleBookOrdersConverter import BibleBookOrdersConverter


LAST_MODIFIED_DATE = '2026-12-17' # by Claude for RJH

SOURCE_XML_FOLDERPATH = BOS_DATAFILES_FOLDERPATH.joinpath( 'BookOrders/' )
XML_FILEPATHS = sorted( SOURCE_XML_FOLDERPATH.glob( 'BibleBookOrder_*.xml' ) )
assert XML_FILEPATHS
UPDATE_MESSAGE = "is out of date: run 'uv run python -m BibleOrgSys.Reference.Converters.BibleBookOrdersConverter --export'," \
                    " then copy the new files into BibleOrgSys/DataFiles/DerivedFiles/"


@pytest.fixture( scope='module' )
def relaxNG() -> etree.RelaxNG:
    """ The .rnc schema, converted to .rng for lxml. """
    schema = rnc2rng.dumps( rnc2rng.load( str( SOURCE_XML_FOLDERPATH.joinpath( 'BibleBookOrder.rnc' ) ) ) )
    return etree.RelaxNG( etree.fromstring( schema.encode( 'utf-8' ) ) )


@pytest.mark.parametrize( 'filepath', XML_FILEPATHS, ids=lambda filepath: filepath.stem )
def test_XML_is_valid( filepath, relaxNG ) -> None:
    tree = etree.parse( filepath, etree.XMLParser( dtd_validation=True ) ) # Raises an exception if it doesn't match its DTD
    assert relaxNG.validate( tree ), relaxNG.error_log


@pytest.mark.parametrize( 'filepath', XML_FILEPATHS, ids=lambda filepath: filepath.stem )
def test_XML_books( filepath ) -> None:
    books = etree.parse( filepath ).getroot().findall( 'book' )
    assert [int( book.get('id') ) for book in books] == list( range( 1, len(books)+1 ) ) # Numbered 1..n
    codes = [book.text for book in books]
    assert [code for code in codes if not bos_books_codes_py.is_valid_bos_book_code( code )] == []
    assert sorted( codes ) == sorted( set( codes ) ) # No duplicates


def test_derived_files_are_up_to_date( tmp_path ) -> None:
    converter = BibleBookOrdersConverter().loadSystems()
    converter.pickle( tmp_path.joinpath( 'BibleBookOrders_Tables.pickle' ) )
    converter.exportDataToPython( tmp_path.joinpath( 'BibleBookOrders_Tables.py' ) )
    converter.exportDataToJSON( tmp_path.joinpath( 'BibleBookOrders_Tables.json' ) )
    converter.exportDataToC( tmp_path.joinpath( 'BibleBookOrders_Tables' ) )

    for extension in ('py', 'json', 'c', 'h'):
        filename = f'BibleBookOrders_Tables.{extension}'
        assert tmp_path.joinpath( filename ).read_text( encoding='utf-8' ) \
            == BOS_DERIVED_DATAFILES_FOLDERPATH.joinpath( filename ).read_text( encoding='utf-8' ), f"{filename} {UPDATE_MESSAGE}"

    def loadPickles( folderpath ) -> list: # Compare the contents, because the bytes can vary with the Python version
        with open( folderpath.joinpath( 'BibleBookOrders_Tables.pickle' ), 'rb' ) as pickleFile:
            return [pickle.load( pickleFile ), pickle.load( pickleFile )]
    assert loadPickles( tmp_path ) == loadPickles( BOS_DERIVED_DATAFILES_FOLDERPATH ), f"BibleBookOrders_Tables.pickle {UPDATE_MESSAGE}"


@pytest.mark.skipif( shutil.which( 'cc' ) is None, reason="needs a C compiler" )
def test_C_tables_compile( tmp_path ) -> None:
    subprocess.run( ['cc', '-w', '-c', BOS_DERIVED_DATAFILES_FOLDERPATH.joinpath( 'BibleBookOrders_Tables.c' ), '-o', tmp_path.joinpath( 'tables.o' )], check=True )
# end of test_BibleBookOrdersData.py
