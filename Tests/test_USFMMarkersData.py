# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# test_USFMMarkersData.py
#
# Module testing the USFM markers table and the Rust source made from it
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Checks that USFM3Markers_Tables.tsv (the master list of USFM markers) is valid,
    and that the Rust source and the installed usfm_markers_py package are up to date with it.

The columns are described in Rust/usfm_markers/DEVELOPING.md.
"""
import csv
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import usfm_markers_py


LAST_MODIFIED_DATE = '2026-12-17' # by Claude for RJH

RUST_FOLDERPATH = Path( __file__ ).resolve().parents[1].joinpath( 'Rust/usfm_markers/' )
TSV_FILENAME = 'USFM3Markers_Tables.tsv'

YES_NO = ( 'Yes', 'No' )
ALLOWED_VALUES = {
    'compulsory': YES_NO,
    'level': ( 'Newline', 'Internal', 'Note' ),
    'nests': YES_NO,
    'hasContent': ( 'Always', 'Sometimes', 'Never' ),
    'printed': YES_NO,
    'closed': ( 'No', 'Always', 'Optional', 'Self' ),
    'occursIn': ( 'Header', 'Introduction', 'Text', 'Text, Poetry', 'Canonical Text', 'Numbering', 'Acrostic verse', 'Table row',
                    'Footnote', 'Cross-reference', 'Front and back matter' ),
    'deprecated': YES_NO,
    }
COLUMN_NAMES = [ 'nameEnglish', 'marker', 'compulsory', 'level', 'highestNumberSuffix', 'nests', 'hasContent',
                    'printed', 'closed', 'occursIn', 'versionAdded', 'deprecated', 'description' ]

with open( RUST_FOLDERPATH.joinpath( TSV_FILENAME ), 'rt', encoding='utf-8', newline='' ) as tsvFile:
    reader = csv.DictReader( tsvFile, delimiter='\t' )
    ROWS = list( reader )
    HEADER = reader.fieldnames


def numberedMarkers( row ) -> list[str]:
    """ Returns the numbered forms of the marker, e.g., q1, q2, … or qt1-s, qt2-s, … """
    if row['highestNumberSuffix'] == 'None': return []
    stem, hyphen, ending = row['marker'].partition( '-' )
    return [f'{stem}{n}{hyphen}{ending}' for n in range( 1, int(row['highestNumberSuffix'])+1 )]


def test_table_shape() -> None:
    assert HEADER == COLUMN_NAMES
    assert len( ROWS ) > 150
    for row in ROWS:
        assert None not in row and None not in row.values(), f"Wrong number of columns: {row}"


@pytest.mark.parametrize( 'row', ROWS, ids=lambda row: row['marker'] )
def test_row_values( row ) -> None:
    # The Rust build treats anything except 'Yes' as 'No', so it wouldn't notice a typo
    assert { name:row[name] for name,values in ALLOWED_VALUES.items() if row[name] not in values } == {}
    assert re.fullmatch( '[a-z]+[0-9]?(-[se])?', row['marker'] )
    assert re.fullmatch( 'None|[1-9][0-9]?', row['highestNumberSuffix'] )
    assert re.fullmatch( r'([1-9]\.[0-9]{1,2}(\.[1-9])?)?', row['versionAdded'] ) # Blank if it's not known
    for name in ('nameEnglish', 'description'): assert row[name] == row[name].strip()
    assert row['nameEnglish']


def test_markers_are_unique() -> None:
    allMarkers = [marker for row in ROWS for marker in [row['marker']] + numberedMarkers( row )]
    assert sorted( allMarkers ) == sorted( set( allMarkers ) )


def test_Rust_source_is_up_to_date( tmp_path ) -> None:
    for filename in ('build_static_tables.py', 'lib.src.rs', TSV_FILENAME):
        shutil.copy( RUST_FOLDERPATH.joinpath( filename ), tmp_path )
    tmp_path.joinpath( 'src/' ).mkdir()
    subprocess.run( [sys.executable, 'build_static_tables.py'], cwd=tmp_path, check=True, capture_output=True )
    assert tmp_path.joinpath( 'src/lib.rs' ).read_text( encoding='utf-8' ) \
        == RUST_FOLDERPATH.joinpath( 'src/lib.rs' ).read_text( encoding='utf-8' ), "src/lib.rs is out of date: run cargo build"


@pytest.mark.parametrize( 'row', ROWS, ids=lambda row: row['marker'] )
def test_compiled_markers_match_table( row ) -> None:
    """ Checks the installed Rust extension, not just its source files. """
    marker = row['marker']
    for thisMarker in [marker] + numberedMarkers( row ): assert usfm_markers_py.is_valid_marker( thisMarker )
    assert usfm_markers_py.get_marker_english_name( marker ) == row['nameEnglish']
    assert usfm_markers_py.is_compulsory_marker( marker ) == (row['compulsory'] == 'Yes')
    assert usfm_markers_py.is_deprecated_marker( marker ) == (row['deprecated'] == 'Yes')
    assert usfm_markers_py.is_printed( marker ) == (row['printed'] == 'Yes')
    assert usfm_markers_py.get_marker_content_type( marker ) == row['hasContent'][0]
    assert usfm_markers_py.get_marker_closure_type( marker ) == row['closed'][0]
    assert usfm_markers_py.get_marker_version_added( marker ) == (row['versionAdded'] or None)


def test_all_newline_markers() -> None:
    expected = [marker for row in ROWS if row['level']=='Newline' for marker in [row['marker']] + numberedMarkers( row )]
    assert usfm_markers_py.USFM_ALL_NEWLINE_MARKERS == expected
    assert usfm_markers_py.USFM_ALL_MARKERS == expected # The old name still works
# end of test_USFMMarkersData.py
