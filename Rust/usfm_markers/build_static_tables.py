#!/usr/bin/env -S uv run
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MPL-2.0
#
# build_static_tables.py
#
# Script taking USFM3Markers TSV data table
#       and formatting it into static declarations in a Rust include file.
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Script taking USFM3Markers TSV data table
       and formatting it into static declarations in a Rust include file.
"""
from pathlib import Path
from csv import DictReader
import logging


VERSION_STR = 'v0.1.2'
TSV_SOURCE = Path( 'USFM3Markers_Tables.tsv' )
RUST_SOURCE = Path( 'lib.src.rs' )
RUST_OUTPUT = Path( 'src/lib.rs' )

if __name__ == '__main__':
    print( f"usfm_markers build_static_tables.py {VERSION_STR}" )

    if not TSV_SOURCE.exists():
        print(f"Error: {TSV_SOURCE} not found")
        exit(1)

    with open( TSV_SOURCE, 'rt', encoding='utf-8' ) as tsv_file:
        tsv_lines = tsv_file.readlines()
    print( f"Loaded {len(tsv_lines):,} tsv lines." )

    fullArrayEntries = []
    markerDictEntries = {}
    newlineMarkers = []

    for n, row in enumerate( DictReader(tsv_lines, delimiter='\t') ):
        marker = row['marker']
        
        compulsory = 'true' if row['compulsory'] == 'Yes' else 'false'
        nests = 'true' if row['nests'] == 'Yes' else 'false'
        printed = 'true' if row['printed'] == 'Yes' else 'false'
        version_added = f'Some("{row["versionAdded"]}")' if row['versionAdded'] else 'None'
        deprecated = 'true' if row['deprecated'] == 'Yes' else 'false'
        
        highest_suffix_val = row['highestNumberSuffix']
        highest_suffix = 'None' if highest_suffix_val == 'None' else f"Some({highest_suffix_val})"
        
        level = row['level'] # Newline, Internal, Note
        has_content = row['hasContent'] # Sometimes, Always, Never
        closed_val = row['closed']
        closed = 'SelfMarker' if closed_val == 'Self' else closed_val
        
        description_raw = row['description'].replace('\\', '\\\\').replace('"', '\\"').replace('\n', ' ')
        description = f'Some("{description_raw}")' if description_raw else 'None'
        name_english = row['nameEnglish'].replace('\\', '\\\\').replace('"', '\\"')
        occurs_in = row['occursIn'].replace('\\', '\\\\').replace('"', '\\"')

        fullArrayEntries.append( f'''    USFMMarkerArrayEntry {{
        name_english: "{name_english}",
        marker: "{marker}",
        compulsory: {compulsory},
        level: USFMMarkerLevel::{level},
        highest_number_suffix: {highest_suffix},
        nests: {nests},
        has_content: USFMMarkerContent::{has_content},
        printed: {printed},
        closed: USFMMarkerClosed::{closed},
        occurs_in: "{occurs_in}",
        version_added: {version_added},
        deprecated: {deprecated},
        description: {description},
        }},''' )
        
        markerDictEntries[f'"{marker}"'] = f'=>{n},'
        if level == 'Newline': newlineMarkers.append( marker )
        if highest_suffix_val != 'None':
            for i in range(1, int(highest_suffix_val) + 1):
                # Milestones put the number before the -s/-e, e.g., qt1-s
                numbered = f"{marker[:-2]}{i}{marker[-2:]}" if marker.endswith(('-s','-e')) else f"{marker}{i}"
                markerDictEntries[f'"{numbered}"'] = f'=>{n},'
                if level == 'Newline': newlineMarkers.append( numbered )

    static_rust_structs_str = f'''
/// Where a marker occurs in a line.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum USFMMarkerLevel {{
    /// Starts a new line (a 'paragraph' marker in USFM 3).
    Newline,
    /// Occurs within a line (a 'character' marker in USFM 3).
    Internal,
    /// Belongs to footnotes, cross-references, figures, etc.
    Note,
}}

/// Whether a marker is followed by text on the same line.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum USFMMarkerContent {{
    Sometimes,
    Always,
    Never,
}}

/// Whether a marker has a closing marker, e.g., `\\nd*`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum USFMMarkerClosed {{
    Always,
    Optional,
    No,
    /// A milestone, which ends with `\\*`.
    SelfMarker,
}}

/// Everything that's known about one marker.
#[derive(Debug)]
pub struct USFMMarkerArrayEntry<'a> {{
    pub name_english: &'a str,
    /// The marker without its backslash or number, e.g., `q` for `\\q2`.
    pub marker: &'a str,
    pub compulsory: bool,
    pub level: USFMMarkerLevel,
    /// The highest number that can follow the marker, e.g., 4 for `q`.
    pub highest_number_suffix: Option<u8>,
    /// Whether it can occur inside other character markers.
    pub nests: bool,
    pub has_content: USFMMarkerContent,
    pub printed: bool,
    pub closed: USFMMarkerClosed,
    pub occurs_in: &'a str,
    /// The USFM version that added the marker, if that's known.
    pub version_added: Option<&'a str>,
    pub deprecated: bool,
    pub description: Option<&'a str>,
}}

/// The complete table. Numbered markers (e.g., `q1` and `q2`) share one entry.
pub static USFM_MARKER_ARRAY: [USFMMarkerArrayEntry; {len(fullArrayEntries)}] = [
    {'\n'.join(fullArrayEntries)}
];

/// Every marker that starts a new line, including `c`, `v`, and both forms of numbered markers, e.g., `q` and `q1`.
///
/// Character and note markers aren't included. See [`USFM_MARKER_ARRAY`] for every marker.
pub static USFM_ALL_NEWLINE_MARKERS: &[&str] = &[
    {',\n    '.join( ', '.join( f'"{m}"' for m in newlineMarkers[i:i+10] ) for i in range( 0, len(newlineMarkers), 10 ) )}
];

static USFM_MARKER_MAP: phf::Map<&'static str, usize> = phf_map! {{ {' '.join([f'{k}{v}' for k,v in markerDictEntries.items()])} }};
'''

    if not RUST_SOURCE.exists():
        print(f"Error: {RUST_SOURCE} not found")
        exit(1)

    with open( RUST_SOURCE, 'rt', encoding='utf-8' ) as source_file:
        rust_text = source_file.read()

    rust_text = ( rust_text
                 .replace( '//WARNINGS_GO_HERE', f'''// WARNING: DO NOT EDIT THIS FILE!!!
//   This file was created by build_static_tables.py {VERSION_STR}
//   To change the functions in this library, edit lib.src.rs in https://github.com/Freely-Given-org/BibleOrgSys/tree/main/Rust/usfm_markers''' )
                 .replace( '//STATIC_STRUCTS_GO_HERE', f'''
{static_rust_structs_str}
''' )
                 )

    RUST_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with open( RUST_OUTPUT, 'wt', encoding='utf-8' ) as rust_output_file:
        rust_output_file.write( rust_text )

    print( "build_static_tables.py SUCCESSFUL!" )
