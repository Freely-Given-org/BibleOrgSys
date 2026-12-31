#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Package a folder of publication USFM files without rewriting their bytes.

Run with ``python -m BibleOrgSys.Apps.Bible2ScriptureBurrito --help``.
"""
import argparse
import json
from pathlib import Path

import bos_books_codes_py

from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.USFMBible import USFMBible
from BibleOrgSys.Formats.ScriptureBurritoBible import _text_books


def run(argv=None) -> Path:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='Folder containing publication .usfm/.sfm files')
    parser.add_argument('--metadata', required=True, type=Path, help='Native SB metadata template JSON')
    parser.add_argument('--output', required=True, type=Path, help='Output folder for the ZIP')
    parser.add_argument('--filename', help='ZIP filename, e.g. OET-LV-SB.zip')
    parser.add_argument('--revision', help='Override the project revision in identification.primary')
    parser.add_argument('--timestamp', help='Override the primary revision timestamp (ISO 8601)')
    parser.add_argument('--extra-ingredients', type=Path,
                        help='JSON mapping archive paths to descriptors with source paths relative to this JSON')
    parser.add_argument('--schema', type=Path, help='Local upstream metadata.schema.json (requires jsonschema)')
    parser.add_argument('--schema-version', choices=('1.0.0', '1.0.0-rc2'),
                        help='Export schema version (default: template version or 1.0.0)')
    args = parser.parse_args(argv)
    BibleOrgSysGlobals.preloadCommonData()
    BibleOrgSysGlobals.maxProcesses = 1
    metadata = json.loads(args.metadata.read_text(encoding='utf-8-sig'))
    if args.revision or args.timestamp:
        for identifiers in metadata.get('identification', {}).get('primary', {}).values():
            for details in identifiers.values():
                if args.revision: details['revision'] = args.revision
                if args.timestamp: details['timestamp'] = args.timestamp
    sources = {}
    for path in sorted(args.input.iterdir()):
        if not path.is_file() or path.suffix.lower() not in ('.sfm', '.usfm'): continue
        books = _text_books(path.read_bytes(), 'USFM')
        if len(books) != 1:
            parser.error(f'Expected one book per publication file: {path}')
        BBB = bos_books_codes_py.usfm_abbrev_to_bos_book_code(books[0][0])
        if BBB in sources: parser.error(f'Duplicate book {BBB}: {path}')
        sources[BBB] = path
    if not sources: parser.error(f'No publication USFM files in {args.input}')
    bible = USFMBible(args.input)
    # Read the book identities from content, not from nonstandard OET filenames.
    bible.preload()
    for BBB, path in sources.items():
        bible.loadBook(BBB, path.name)
    bible.doPostLoadProcessing()
    extras = None
    if args.extra_ingredients:
        extras = json.loads(args.extra_ingredients.read_text(encoding='utf-8-sig'))
        for descriptor in extras.values():
            descriptor['source'] = args.extra_ingredients.parent / descriptor['source']
    output = bible.toScriptureBurrito(args.output, metadata, sourceFiles=sources,
        extraIngredients=extras, filename=args.filename, validationSchema=args.schema, schemaVersion=args.schema_version)
    print(output)
    return output


if __name__ == '__main__':
    run()
