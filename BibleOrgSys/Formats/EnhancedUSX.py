# SPDX-License-Identifier: MPL-2.0
"""Adapt Paratext enhanced resources to USX, retaining their word links.

The input tree is changed only in memory. Each word group (wg) becomes an
ordinary word, with the links in user-defined attributes, for example,
    <wg target_links="00800100100036" lexical_links="SDBH:x:1">Bethlehem</wg>
becomes
    <char style="w" x-target-links="00800100100036" x-lexical-links="SDBH:x:1">Bethlehem</char>
so repeated surface words and many-to-many links remain distinguishable.
Use the getWords() and getWordLinks() functions of the loaded book to get them.
The links need companion files, so they're left out of ordinary exports.
"""
import re

import bos_books_codes_py
from BibleOrgSys.Reference.BookCode import BookCode


def getWordAttributes(attributes) -> dict[str,str]:
    """Convert the names of the links to user-defined ones, e.g., target_links to x-target-links."""
    return {f"x-{name.replace('_', '-')}": value.replace('"', "'").replace('|', ' ').replace('\\', '/').replace('*', '')
            for name, value in attributes.items()}


def normaliseEnhancedUSX(root, BBB:BookCode) -> bool:
    """Convert enhanced USX to ordinary USX. Returns False if it was already ordinary.

    Ordinary USX is left alone. Enhanced files use a book wrapper and may put
    the only verse address in pubnumber. Prefer sid when supplied: pubnumber
    can be a display label. Never guess an address from an ambiguous label.
    """
    wrappers = root.findall('usx_book')
    if not wrappers:
        return False
    if len(wrappers) != 1 or len(root) != 1:
        raise ValueError('Enhanced USX must contain exactly one usx_book')
    wrapper = wrappers[0]
    if bos_books_codes_py.usfm_abbrev_to_bos_book_code(wrapper.get('code', '')) != BBB:
        raise ValueError(f'Enhanced USX book identity does not match {BBB}')
    root[:] = list(wrapper)
    chapter, verse = '-1', '-1'

    def walk(element) -> None:
        nonlocal chapter, verse
        if element.tag == 'chapter':
            if 'eid' in element.attrib:
                return
            chapter = element.get('number')
            if chapter is None:
                raise ValueError(f'Missing enhanced USX chapter number in {BBB}')
            verse = '0'
        elif element.tag == 'verse':
            if 'eid' in element.attrib:
                return
            number = element.get('number')
            sid = element.get('sid')
            if sid:
                match = re.fullmatch(r'([A-Z0-9]{3}) (\d+):(.+)', sid)
                if not match or bos_books_codes_py.usfm_abbrev_to_bos_book_code(match[1]) != BBB \
                        or match[2] != chapter or (number is not None and number != match[3]):
                    raise ValueError(f'Conflicting enhanced USX verse address: {sid}')
                number = match[3]
            if number is None:
                number = element.get('pubnumber')
            if number and re.fullmatch(r'\d+(?:,\s*\d+)+', number):
                verses = [int(v) for v in number.split(',')]
                if verses == list(range(verses[0], verses[-1]+1)):
                    number = f'{verses[0]}-{verses[-1]}'
            if not number or not re.fullmatch(r'\d+[a-z]?(?:-\d+[a-z]?)?', number):
                raise ValueError(f'Unusable enhanced USX verse address at {BBB} {chapter}: {number!r}')
            element.set('number', number)
            verse = number
        if element.tag == 'wg':
            attributes = dict(element.attrib)
            # A word that translates words in more than one verse can have a group for each of them, i.e., a wg that only has another wg inside it
            while len(element) == 1 and element[0].tag == 'wg' and not (element.text or '').strip() and not (element[0].tail or '').strip():
                inner = element[0]
                for name, value in inner.attrib.items():
                    values = attributes[name].split(';') if name in attributes else []
                    attributes[name] = ';'.join(dict.fromkeys([*values, *value.split(';')]))
                element.text = inner.text
                element[:] = list(inner)
            element.tag = 'char'
            element.attrib.clear()
            element.set('style', 'w')
            for name, value in getWordAttributes(attributes).items():
                element.set(name, value)
        for child in element:
            walk(child)

    for element in root:
        walk(element)
    return True
