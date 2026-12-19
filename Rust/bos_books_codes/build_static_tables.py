#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# build_static_tables.py
#
# Script taking BibleBooksCodes TSV data table
#       and formatting it into static declarations in a Rust include file.
#
# Copyright (C) 2025-2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Script taking BibleBooksCodes TSV data table
       and formatting it into static declarations in a Rust include file.

CHANGELOG:
    2025-10-21 Allow insertChar in tidyBBB function
    2026-05-03 Sort the field names with optional values output (so don't cause extra diffs)
    2026-05-07 Add code to handle the full range of required lookups for BibleOrgSys
"""
from pathlib import Path
from csv import DictReader
import logging


VERSION_STR = 'v0.3.1'
TSV_SOURCE = Path( 'BibleBooksCodes_Tables.tsv' )
EXPECTED_TSV_HEADER = "originalLanguageCode\tbookName\tbookNameEnglishGuide\tBOSReferenceAbbreviation\tBOSReferenceNumber\tBOSSequenceNumber\texpectedChapters\tshortAbbreviation\tSBLAbbreviation\tOSISAbbreviation\tSwordAbbreviation\tCCELNumber\tUSFMAbbreviation\tUSFMNumber\tUSXNumber\tUnboundCode\tBibleditNumber\tLogosNumber\tLogosAbbreviation\tNETBibleAbbreviation\tDrupalBibleAbbreviation\tBibleWorksAbbreviation\tByzantineAbbreviation\tpossibleAlternativeAbbreviations\tpossibleAlternativeBooksCodes\tconsistsOfBooks\ttypicalSection\ttypicalSubsection\tallEnglishDerivedAbbreviations"
NUM_EXPECTED_TSV_COLUMNS = 29
RUST_SOURCE = Path( 'lib.src.rs' )
RUST_OUTPUT = Path( 'src/lib.rs' )
SUMMARY_TEXT_OUTPUT = Path( 'results_summary.txt' )


if __name__ == '__main__':
    summary_text = f"bos_books_codes build_static_tables.py {VERSION_STR}"
    print( summary_text )

    with open( TSV_SOURCE, 'rt', encoding='utf-8' ) as tsv_file:
        tsv_lines = tsv_file.readlines()
    text = f"Loaded {len(tsv_lines):,} tsv lines."
    print( text ); summary_text = f'{summary_text}\n{text}'

    # Remove any BOM
    if tsv_lines[0].startswith("\ufeff"):
        print("  Handling Byte Order Marker (BOM) at start of tsv file…")
        tsv_lines[0] = tsv_lines[0][1:]

    # Get the headers before we start
    tsv_header_line = tsv_lines[0].strip()
    assert tsv_header_line == EXPECTED_TSV_HEADER, f"{tsv_header_line=}"
    tsv_column_headers = [header for header in tsv_header_line.split('\t')]
    print( f"Column headers: ({len(tsv_column_headers)}): {tsv_column_headers}")
    assert len(tsv_column_headers) == NUM_EXPECTED_TSV_COLUMNS, len(tsv_column_headers)


    # Read, check the number of columns, and summarise row contents all in one go
    field_names_with_optional_values = set()
    fullArrayEntries, refAbbrevEntries, englishNameEntries = [], [], [] # Only for values that are compulsory on every line and unique
    usfmDictEntries, osisDictEntries, drupalDictEntries, unboundDictEntries = {}, {}, {}, {} # These ones are more complex because if there may be duplicate entries
    shortAbbrevDictEntries, sblAbbrevDictEntries, netAbbrevDictEntries, swordDictEntries = {}, {}, {}, {}
    osisAbbrevEntries, usfmAbbrevEntries = [], []
    swordOnlyEntries = [] # (SwordAbbreviation, n) for books without an OSIS abbreviation
    usfmTriples, usxTriples, bibleditTriples = [], [], []
    sequenceEntries = [] # (sequence_number, BBB)

    for n, row in enumerate( DictReader(tsv_lines, delimiter='\t') ):
        if len(row) != NUM_EXPECTED_TSV_COLUMNS:
            logging.critical(f"Line {n} has {len(row)} columns instead of {NUM_EXPECTED_TSV_COLUMNS}!!!")
        for field_name in row:
            if not row[field_name]:
                field_names_with_optional_values.add( field_name )

        if row['expectedChapters']:
            assert row['expectedChapters'].count( ',' ) <= 1 # i.e., maximum of two numbers
            expected_num_chapters = f"{'OptionalNumberOrTwoNumbers::TwoNumbers(['+row['expectedChapters']+'])' if ',' in row['expectedChapters'] else 'OptionalNumberOrTwoNumbers::Number('+row['expectedChapters']+')'}"
        else:
            expected_num_chapters = 'OptionalNumberOrTwoNumbers::None'

        fullArrayEntries.append( f'''    BibleBooksCodesArrayEntry {{
        original_language_code: "{row['originalLanguageCode']}",
        original_language_book_name: "{row['bookName']}",
        book_name_English_guide: "{row['bookNameEnglishGuide']}",
        BOS_book_code: "{row['BOSReferenceAbbreviation']}",
        BOS_reference_number: {row['BOSReferenceNumber']},
        BOS_sequence_number: {row['BOSSequenceNumber']},
        expected_num_chapters: {expected_num_chapters},
        short_abbreviation: {'Some("'+row['shortAbbreviation']+'")' if row['shortAbbreviation'] else 'None'},
        SBL_abbreviation: {'Some("'+row['SBLAbbreviation']+'")' if row['SBLAbbreviation'] else 'None'},
        OSIS_abbreviation: {'Some("'+row['OSISAbbreviation']+'")' if row['OSISAbbreviation'] else 'None'},
        Sword_abbreviation: {'Some("'+row['SwordAbbreviation']+'")' if row['SwordAbbreviation'] else 'None'},
        CCEL_number_str: {'Some("'+row['CCELNumber']+'")' if row['CCELNumber'] else 'None'},
        USFM_abbreviation: {'Some("'+row['USFMAbbreviation']+'")' if row['USFMAbbreviation'] else 'None'},
        USFM_number_str: {'Some("'+row['USFMNumber']+'")' if row['USFMNumber'] else 'None'},
        USX_number_str: {'Some("'+row['USXNumber']+'")' if row['USXNumber'] else 'None'},
        Unbound_Code: {'Some("'+row['UnboundCode']+'")' if row['UnboundCode'] else 'None'},
        Bibledit_number_str: {'Some("'+row['BibleditNumber']+'")' if row['BibleditNumber'] else 'None'},
        Logos_number_str: {'Some("'+row['LogosNumber']+'")' if row['LogosNumber'] else 'None'},
        Logos_abbreviation: {'Some("'+row['LogosAbbreviation']+'")' if row['LogosAbbreviation'] else 'None'},
        NET_Bible_abbreviation: {'Some("'+row['NETBibleAbbreviation']+'")' if row['NETBibleAbbreviation'] else 'None'},
        Drupal_Bible_abbreviation: {'Some("'+row['DrupalBibleAbbreviation']+'")' if row['DrupalBibleAbbreviation'] else 'None'},
        Bible_Works_abbreviation: {'Some("'+row['BibleWorksAbbreviation']+'")' if row['BibleWorksAbbreviation'] else 'None'},
        Byzantine_abbreviation: {'Some("'+row['ByzantineAbbreviation']+'")' if row['ByzantineAbbreviation'] else 'None'},
        possible_alternative_abbreviations: &[{','.join([f'"{abbrev}"' for abbrev in row['possibleAlternativeAbbreviations'].split(',')])}],
        possible_alternative_books_codes: &{f'''[{','.join([f'"{abbrev}"' for abbrev in row['possibleAlternativeBooksCodes'].split(',')])}]''' if row['possibleAlternativeBooksCodes'] else '[]'},
        consists_of_books_codes: {'Some("'+row['consistsOfBooks']+'")' if row['consistsOfBooks'] else 'None'},
        typical_section: {'Some("'+row['typicalSection']+'")' if row['typicalSection'] else 'None'},
        typical_subsection: {'Some("'+row['typicalSubsection']+'")' if row['typicalSubsection'] else 'None'},
        all_English_derived_abbreviations: "{row['allEnglishDerivedAbbreviations']}",
    }},''' )

        assert row['BOSReferenceAbbreviation'] not in refAbbrevEntries
        refAbbrevEntries.append( f'"{row['BOSReferenceAbbreviation']}"' )
        sequenceEntries.append( (int(row['BOSSequenceNumber']), row['BOSReferenceAbbreviation']) )

        for englishName in row['allEnglishDerivedAbbreviations'].split( ',' ):
            englishNameEntries.append( f'"{englishName}"=>{n}' )
        
        if row['OSISAbbreviation']:
            if f'"{row['OSISAbbreviation']}"' not in osisDictEntries:
                osisDictEntries[f'"{row['OSISAbbreviation']}"'] = f'=>{n},'
                osisAbbrevEntries.append( f'"{row['OSISAbbreviation']}"' )
        elif row['SwordAbbreviation']: # Sword book codes are OSIS IDs (e.g., EpLao for LAO)
            swordOnlyEntries.append( (row['SwordAbbreviation'], n) )
        
        if row['USFMAbbreviation']:
            if f'"{row['USFMAbbreviation']}"' not in usfmDictEntries:
                usfmDictEntries[f'"{row['USFMAbbreviation']}"'] = f'=>{n},'
                usfmAbbrevEntries.append( f'"{row['USFMAbbreviation']}"' )
            
            if row['USFMNumber']:
                usfmTriples.append( f'("{row['USFMAbbreviation']}", "{row['USFMNumber']}", "{row['BOSReferenceAbbreviation']}")' )
            if row['USXNumber']:
                usxTriples.append( f'("{row['USFMAbbreviation']}", "{row['USXNumber']}", "{row['BOSReferenceAbbreviation']}")' )
            if row['BibleditNumber']:
                bibleditTriples.append( f'("{row['USFMAbbreviation']}", "{row['BibleditNumber']}", "{row['BOSReferenceAbbreviation']}")' )

        if row['DrupalBibleAbbreviation']:
            if f'"{row['DrupalBibleAbbreviation']}"' not in drupalDictEntries:
                drupalDictEntries[f'"{row['DrupalBibleAbbreviation']}"'] = f'=>{n},'
        if row['UnboundCode']:
            if f'"{row['UnboundCode']}"' not in unboundDictEntries:
                unboundDictEntries[f'"{row['UnboundCode']}"'] = f'=>{n},'
        if row['shortAbbreviation']:
            if f'"{row['shortAbbreviation'].upper()}"' not in shortAbbrevDictEntries:
                shortAbbrevDictEntries[f'"{row['shortAbbreviation'].upper()}"'] = f'=>{n},'
        if row['SBLAbbreviation']:
            if f'"{row['SBLAbbreviation'].upper()}"' not in sblAbbrevDictEntries:
                sblAbbrevDictEntries[f'"{row['SBLAbbreviation'].upper()}"'] = f'=>{n},'
        if row['NETBibleAbbreviation']:
            if f'"{row['NETBibleAbbreviation'].upper()}"' not in netAbbrevDictEntries:
                netAbbrevDictEntries[f'"{row['NETBibleAbbreviation'].upper()}"'] = f'=>{n},'
        if row['SwordAbbreviation']:
            if f'"{row['SwordAbbreviation'].upper()}"' not in swordDictEntries:
                swordDictEntries[f'"{row['SwordAbbreviation'].upper()}"'] = f'=>{n},'

    # Now that we have all the real OSIS abbreviations, add the Sword ones for books that don't have one
    #   (but never in place of a real OSIS abbreviation)
    for swordAbbreviation, n in swordOnlyEntries:
        if f'"{swordAbbreviation}"' not in osisDictEntries:
            osisDictEntries[f'"{swordAbbreviation}"'] = f'=>{n},'
            osisAbbrevEntries.append( f'"{swordAbbreviation}"' )

    # Pre-sort sequence list
    sequenceEntries.sort()
    sortedSequenceBBBs = [f'"{bbb}"' for _, bbb in sequenceEntries]

    # The following field names should have 'Option' below (because they don't exist for every code)
    sorted_field_names_with_optional_values = sorted( field_names_with_optional_values )
    text = f"{sorted_field_names_with_optional_values=}"
    summary_text = f'{summary_text}\n{text}'

    static_rust_structs_str = f'''
/// The number of chapters that a book is expected to have.
#[derive(Debug)]
pub enum OptionalNumberOrTwoNumbers {{
    Number(u16),
    /// The number varies between Biblical traditions, e.g., 150 or 151 Psalms.
    TwoNumbers([u16; 2]),
    /// Not a book with chapters, e.g., front matter.
    None,
}}

/// Everything that's known about one book. Get one with [`get_full_entry`].
///
/// Fields are `None` (or empty) if that system doesn't have a code for the book.
#[derive(Debug)]
pub struct BibleBooksCodesArrayEntry<'a> {{
    pub original_language_code: &'a str,
    pub original_language_book_name: &'a str,
    /// English name(s) separated by ` / `, with the most common one first.
    pub book_name_English_guide: &'a str,
    pub BOS_book_code: &'a str,
    pub BOS_reference_number: u16,
    /// Position in a default print order.
    pub BOS_sequence_number: u16,
    pub expected_num_chapters: OptionalNumberOrTwoNumbers,
    pub short_abbreviation: Option<&'a str>,
    pub SBL_abbreviation: Option<&'a str>,
    pub OSIS_abbreviation: Option<&'a str>,
    pub Sword_abbreviation: Option<&'a str>,
    pub CCEL_number_str: Option<&'a str>,
    pub USFM_abbreviation: Option<&'a str>,
    pub USFM_number_str: Option<&'a str>,
    pub USX_number_str: Option<&'a str>,
    pub Unbound_Code: Option<&'a str>,
    pub Bibledit_number_str: Option<&'a str>,
    pub Logos_number_str: Option<&'a str>,
    pub Logos_abbreviation: Option<&'a str>,
    pub NET_Bible_abbreviation: Option<&'a str>,
    pub Drupal_Bible_abbreviation: Option<&'a str>,
    pub Bible_Works_abbreviation: Option<&'a str>,
    pub Byzantine_abbreviation: Option<&'a str>,
    pub possible_alternative_abbreviations: &'static [&'static str],
    pub possible_alternative_books_codes: &'static [&'static str],
    /// Comma-separated BOS codes, e.g., `SA1,SA2` for `SAM`.
    pub consists_of_books_codes: Option<&'a str>,
    pub typical_section: Option<&'a str>,
    pub typical_subsection: Option<&'a str>,
    pub all_English_derived_abbreviations: &'a str,
}}

/// The complete table, with one entry for each BOS book code.
pub static BIBLE_BOOKS_CODES_ARRAY: [BibleBooksCodesArrayEntry; {len(tsv_lines)-1}] = [
    {'\n'.join(fullArrayEntries)}
];

/// All the BOS book codes.
pub static ALL_REFERENCE_ABBREVIATIONS: &[&'static str] = &[{','.join(refAbbrevEntries)}];
/// All the OSIS book codes.
pub static ALL_OSIS_ABBREVIATIONS: &[&'static str] = &[{','.join(osisAbbrevEntries)}];
/// All the USFM book codes (in title case, e.g., `1Co`).
pub static ALL_USFM_ABBREVIATIONS: &[&'static str] = &[{','.join(usfmAbbrevEntries)}];
/// All the BOS book codes in a default print order.
pub static BOS_SEQUENCE_LIST: &[&'static str] = &[{','.join(sortedSequenceBBBs)}];

/// USFM code, USFM number, and BOS code for each book, e.g., `("Gen", "01", "GEN")`.
pub static USFM_CODE_NUMBER_TRIPLES: &[(&'static str, &'static str, &'static str)] = &[{','.join(usfmTriples)}];
/// USFM code, USX number, and BOS code for each book, e.g., `("Gen", "001", "GEN")`.
pub static USX_CODE_NUMBER_TRIPLES: &[(&'static str, &'static str, &'static str)] = &[{','.join(usxTriples)}];
/// USFM code, Bibledit number, and BOS code for each book, e.g., `("Gen", "1", "GEN")`.
pub static BIBLEDIT_CODE_NUMBER_TRIPLES: &[(&'static str, &'static str, &'static str)] = &[{','.join(bibleditTriples)}];

// NOTE: The following perfect_hash_function maps contain the array index of the entry in the above BIBLE_BOOKS_CODES_ARRAY
static REFERENCE_ABBREVIATION_MAP: phf::Map<&'static str, usize> = phf_map! {{ {','.join([f'{v}=>{i}' for i,v in enumerate(refAbbrevEntries)])} }};
static USFM_ABBREVIATION_MAP: phf::Map<&'static str, usize> = phf_map! {{ {' '.join([f'{k}{v}' for k,v in usfmDictEntries.items()])} }};
static UPPERCASE_USFM_ABBREVIATION_MAP: phf::Map<&'static str, usize> = phf_map! {{ {' '.join([f'{k.upper()}{v}' for k,v in usfmDictEntries.items()])} }};
static OSIS_ABBREVIATION_MAP: phf::Map<&'static str, usize> = phf_map! {{ {' '.join([f'{k}{v}' for k,v in osisDictEntries.items()])} }};
static SWORD_ABBREVIATION_MAP: phf::Map<&'static str, usize> = phf_map! {{ {' '.join([f'{k}{v}' for k,v in swordDictEntries.items()])} }};
static DRUPAL_BIBLE_ABBREVIATION_MAP: phf::Map<&'static str, usize> = phf_map! {{ {' '.join([f'{k}{v}' for k,v in drupalDictEntries.items()])} }};
static UNBOUND_CODE_MAP: phf::Map<&'static str, usize> = phf_map! {{ {' '.join([f'{k}{v}' for k,v in unboundDictEntries.items()])} }};
static SHORT_ABBREVIATION_MAP: phf::Map<&'static str, usize> = phf_map! {{ {' '.join([f'{k}{v}' for k,v in shortAbbrevDictEntries.items()])} }};
static SBL_ABBREVIATION_MAP: phf::Map<&'static str, usize> = phf_map! {{ {' '.join([f'{k}{v}' for k,v in sblAbbrevDictEntries.items()])} }};
static NET_BIBLE_ABBREVIATION_MAP: phf::Map<&'static str, usize> = phf_map! {{ {' '.join([f'{k}{v}' for k,v in netAbbrevDictEntries.items()])} }};
static ENGLISH_NAME_MAP: phf::Map<&'static str, usize> = phf_map! {{ {', '.join(englishNameEntries)} }};
'''


    summary_text = f'{summary_text}\nWrote {len(fullArrayEntries):,} full array entries to BIBLE_BOOKS_CODES_ARRAY'
    summary_text = f'{summary_text}\nWrote {len(refAbbrevEntries):,} entries to REFERENCE_ABBREVIATION_ARRAY and/or REFERENCE_ABBREVIATION_MAP'
    summary_text = f'{summary_text}\nWrote {len(usfmDictEntries):,} entries to USFM_ABBREVIATION_MAP and UPPERCASE_USFM_ABBREVIATION_MAP'
    summary_text = f'{summary_text}\nWrote {len(osisDictEntries):,} entries to OSIS_ABBREVIATION_MAP'
    summary_text = f'{summary_text}\nWrote {len(drupalDictEntries):,} entries to DRUPAL_BIBLE_ABBREVIATION_MAP'
    summary_text = f'{summary_text}\nWrote {len(unboundDictEntries):,} entries to UNBOUND_CODE_MAP'
    summary_text = f'{summary_text}\nWrote {len(shortAbbrevDictEntries):,} entries to SHORT_ABBREVIATION_MAP'
    summary_text = f'{summary_text}\nWrote {len(sblAbbrevDictEntries):,} entries to SBL_ABBREVIATION_MAP'
    summary_text = f'{summary_text}\nWrote {len(netAbbrevDictEntries):,} entries to NET_BIBLE_ABBREVIATION_MAP'
    summary_text = f'{summary_text}\nWrote {len(swordDictEntries):,} entries to SWORD_ABBREVIATION_MAP'
    summary_text = f'{summary_text}\nWrote {len(englishNameEntries):,} entries to ENGLISH_NAME_MAP'

    with open( RUST_SOURCE, 'rt', encoding='utf-8' ) as source_file:
        rust_text = source_file.read()

    rust_text = ( rust_text
                 .replace( '//WARNINGS_GO_HERE', f'''// WARNING: DO NOT EDIT THIS FILE!!!
//   This file was created by build_static_tables.py {VERSION_STR} invoked by build.rs
//      which added in the static data structures.
//   To change the functions in this library,
//      edit lib.src.rs in https://github.com/Freely-Given-org/BibleOrgSys/tree/main/Rust/bos_books_codes''' )
                 .replace( '//STATIC_STRUCTS_GO_HERE', f'''
// THESE VARIOUS STATIC ARRAYS AND HASHMAPS WERE CREATED AUTOMATICALLY BY build_static_tables.py
//   from the data in BibleBooksCodes_Tables.tsv (see https://github.com/Freely-Given-org/BibleOrgSys/tree/main/Rust/bos_books_codes)
{static_rust_structs_str}
''' )
                 )

    with open( RUST_OUTPUT, 'wt', encoding='utf-8' ) as rust_output_file:
        rust_output_file.write( rust_text )

    text = f"build_static_tables.py {VERSION_STR} SUCCESSFUL! $" # The $ currently indicates success to the Rust script (in build.rs)
    print( text ); summary_text = f'{summary_text}\n{text}'

    # Write a summary output results file in our own folder, so we have a build record that we can refer back to
    with open( SUMMARY_TEXT_OUTPUT, 'wt', encoding='utf-8' ) as text_output_file:
        text_output_file.write( f'{summary_text}\n' )
# end of build_static_tables.py
