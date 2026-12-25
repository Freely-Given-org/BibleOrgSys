#!/usr/bin/env -S uv run
# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MPL-2.0
#
# SwordVersificationsConverter.py
#
# Module reading CrossWire Sword's canon*.h versification headers to produce a Python data table
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Reads the book lists and verse counts of the versifications
    that are compiled into the CrossWire Sword library (from its include/canon*.h files)
    and writes them to BibleOrgSys/Formats/SwordVersifications.py
    so that BOS can write Sword modules with those versifications.

Sword front-ends only know the versifications compiled into them
    (an unknown Versification= name in a module conf file is treated as KJV),
    so we can't make our own.

Usage: SwordVersificationsConverter.py [SwordSourceFolder]
    (the default is /mnt/SSDs/Programming/ExternalPrograms/Crosswire/sword)
"""
from pathlib import Path
import re
import sys


LAST_MODIFIED_DATE = '2026-12-20' # by Claude for RJH
PROGRAM_NAME = "Sword versifications converter"
PROGRAM_VERSION = '0.02'

WANTED_VERSIFICATIONS = ('KJV', 'KJVA', 'NRSV', 'NRSVA', # KJV-style numbering first (in order of preference)
                         'MT', 'Leningrad', 'German', 'Luther', # Hebrew Old Testament numbering (MT and Leningrad have no NT, Leningrad has the Hebrew book order)
                         'Catholic', 'Catholic2', 'Vulg', 'LXX', 'Orthodox', 'Synodal', 'SynodalProt', 'Calvin', 'DarbyFr', 'Segond' )
OUTPUT_FILEPATH = Path( __file__ ).parents[2].joinpath( 'Formats', 'SwordVersifications.py' )


def readSwordVersifications( swordFolderpath:Path ) -> dict[str,tuple[list,list]]:
    """
    Returns a dictionary with versification names as keys
        and (OT,NT) tuples as values, where each testament is a list of (SwordBookCode, verseCountsList).
    """
    books:dict[str,list[tuple[str,int]]] = {}
    verseCounts:dict[str,list[int]] = {}
    for filepath in sorted( swordFolderpath.joinpath( 'include' ).glob( 'canon*.h' ) ):
        text = filepath.read_text( encoding='latin-1' )
        for match in re.finditer( r'struct\s+sbook\s+(\w+)\[\]\s*=\s*\{(.*?)\};', text, re.S ):
            books[match.group(1)] = [(code,int(numChapters)) for code,numChapters in
                re.findall( r'\{\s*"[^"]*"\s*,\s*"([^"]*)"\s*,\s*"[^"]*"\s*,\s*(\d+)\s*\}', match.group(2) ) if code]
        for match in re.finditer( r'int\s+(vm\w*)\[\]\s*=\s*\{(.*?)\};', text, re.S ):
            verseCounts[match.group(1)] = [int(n) for n in re.findall( r'\d+', re.sub( r'//.*', '', match.group(2) ) )]

    versifications = {}
    managerText = swordFolderpath.joinpath( 'src', 'mgr', 'versificationmgr.cpp' ).read_text( encoding='latin-1' )
    for name,otName,ntName,vmName in re.findall( r'registerVersificationSystem\("(\w+)",\s*(\w+),\s*(\w+),\s*(\w+)', managerText ):
        counts, position, testaments = verseCounts[vmName], 0, []
        for booksName in (otName,ntName):
            testament = []
            for code,numChapters in books[booksName]:
                testament.append( (code, counts[position:position+numChapters]) )
                position += numChapters
            testaments.append( testament )
        assert position == len(counts), f"{name} has {len(counts)} verse counts but its books need {position}"
        versifications[name] = tuple( testaments )
    return versifications
# end of readSwordVersifications


def main() -> None:
    swordFolderpath = Path( sys.argv[1] if len(sys.argv) > 1 else '/mnt/SSDs/Programming/ExternalPrograms/Crosswire/sword' )
    versifications = readSwordVersifications( swordFolderpath )
    lines = ['# -*- coding: utf-8 -*-',
             '# SPDX-License-Identifier: MPL-2.0',
             '#',
             '# SwordVersifications.py',
             '#',
             f'# THIS FILE WAS MADE AUTOMATICALLY BY BibleOrgSys/Reference/Converters/SwordVersificationsConverter.py v{PROGRAM_VERSION}',
             '#   from the book lists and verse counts in the CrossWire Sword library include/canon*.h files — DON\'T EDIT IT',
             '"""',
             'The versifications (compiled into Sword) that the Sword module writer can use.',
             '',
             'Each is (OT, NT), where each testament is a tuple of (SwordBookCode, (numVersesInChapter1, …)) in Sword\'s order.',
             '"""',
             '',
             f'SWORD_VERSIFICATION_NAMES = {WANTED_VERSIFICATIONS!r} # In order of preference',
             '',
             'SWORD_VERSIFICATIONS:dict[str,tuple[tuple[tuple[str,tuple[int,...]],...],tuple[tuple[str,tuple[int,...]],...]]] = {']
    for name in WANTED_VERSIFICATIONS:
        lines.append( f'    {name!r}: (' )
        for testament in versifications[name]:
            lines.append( '        (' )
            for code,counts in testament:
                lines.append( f'            ({code!r}, ({",".join(str(n) for n in counts)},)),' )
            lines.append( '        ),' )
        lines.append( '    ),' )
    lines.append( '}' )
    OUTPUT_FILEPATH.write_text( '\n'.join( lines ) + '\n', encoding='utf-8' )
    print( f"Wrote {', '.join(WANTED_VERSIFICATIONS)} versifications to {OUTPUT_FILEPATH}" )
# end of main

if __name__ == '__main__':
    main()
# end of SwordVersificationsConverter.py
