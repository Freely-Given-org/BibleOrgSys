#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later
#
# ExportNotKept.py
#
# Module for counting the information in a loaded Bible that each export can't keep
#
# License: See gpl-3.0.txt
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with this program.  If not, see <http://www.gnu.org/licenses/>.

"""
Tells the user what each export of a loaded Bible can't keep, e.g., 'USFM2: 12 glosses, 3 links'.

NOT_KEPT_BY_EXPORT says which exports lose each kind of information.
    It was made by exporting small samples, and Tests/test_ExportNotKept.py checks it in the same way.
    (An export is considered to keep something if it can still be seen or found in the exported files.
        For example, added words are kept by formats that can only put brackets around them.)

Then we only have to count each kind of information in the loaded Bible.

(What importers can't keep is in NotKept.py.)
"""
from collections import Counter
import re

from BibleOrgSys.Internals.ExportFigures import FigureFinder, getAllFigureTexts
from BibleOrgSys.Internals.NotKept import notKeptSummary


# The BibleWriter function and the name that we show to the user
#   toODF and toPhotoBible aren't here because they need other programs, so our test can't check them
#   makeLists and toPickleObject aren't here because they're not exports of the text
EXPORT_NAMES = {
    'toPickledBible':'Pickled Bible',
    'toBOSJSONBible':'BOS JSON',
    'toBOSBCV':'BCV',
    'toPseudoUSFM':'Pseudo-USFM',
    'toUSFM2':'USFM2',
    'toUSFM3':'USFM3',
    'toESFM':'ESFM',
    'toText':'Plain text',
    'toVPL':'Verse per line',
    'toSPB':'SoftProjector',
    'toMarkdown':'Markdown',
    'toHTML5':'HTML5',
    'toEPUB':'EPUB',
    'toBibleDoor':'BibleDoor',
    'toEasyWorshipBible':'EasyWorship',
    'toUSX2XML':'USX2',
    'toUSXXML':'USX3',
    'toUSJ':'USJ',
    'toUSFXXML':'USFX',
    'toOSISXML':'OSIS',
    'toZefaniaXML':'Zefania',
    'toHaggaiXML':'Haggai',
    'toOpenSongXML':'OpenSong',
    'toRoundtripXML':'Roundtrip XML',
    'toBebliaXML':'Beblia',
    'toBibleQuote':'BibleQuote',
    'toSwordModule':'Sword',
    'totheWord':'theWord',
    'toMySword':'MySword',
    'toESword':'e-Sword',
    'toMyBible':'MyBible',
    'toSwordSearcher':'SwordSearcher',
    'toDrupalBible':'Drupal',
    'toAccordance':'Accordance',
    'toYET':'YET',
    'toOnlineBible':'Online Bible',
    'toTeX':'TeX',
    }

# The exports that don't keep each kind of information
#   (If you improve an exporter, then Tests/test_ExportNotKept.py tells you what to change here)
NOT_KEPT_BY_EXPORT = {
    'Strong’s numbers': ('toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toEasyWorshipBible','toUSX2XML','toOpenSongXML',
        'toRoundtripXML','toBebliaXML','toBibleQuote','toESword','toSwordSearcher','toDrupalBible','toAccordance','toYET','toTeX',),
    'lemmas': ('toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toEasyWorshipBible','toUSX2XML','toZefaniaXML','toHaggaiXML',
        'toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','totheWord','toMySword','toESword','toMyBible','toSwordSearcher',
        'toDrupalBible','toAccordance','toYET','toOnlineBible','toTeX',),
    'morphology codes': ('toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toEasyWorshipBible','toUSX2XML','toOSISXML',
        'toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordModule','totheWord','toMySword',
        'toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible','toTeX',),
    'other information about words': ('toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toEasyWorshipBible','toUSX2XML','toUSFXXML',
        'toOSISXML','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordModule','totheWord',
        'toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible','toTeX',),
    'links to Enhanced Resources': ('toUSFM2','toUSFM3','toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toBibleDoor','toEasyWorshipBible',
        'toUSX2XML','toUSXXML','toUSJ','toUSFXXML','toOSISXML','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordModule','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',
        'toTeX',),
    'word alignments': ('toBOSBCV','toPseudoUSFM','toUSFM2','toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toBibleDoor',
        'toEasyWorshipBible','toUSX2XML','toUSFXXML','toOSISXML','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML',
        'toBibleQuote','toSwordModule','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET',
        'toOnlineBible','toTeX',),
    'glosses': ('toUSFM2','toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toBibleDoor','toEasyWorshipBible','toUSX2XML','toUSFXXML',
        'toOSISXML','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordModule','totheWord',
        'toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible','toTeX',),
    'links': ('toUSFM2','toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toBibleDoor','toEasyWorshipBible','toUSX2XML','toUSFXXML',
        'toOSISXML','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordModule','totheWord',
        'toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible','toTeX',),
    'reference links': ('toUSFM2','toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toBibleDoor','toEasyWorshipBible','toUSX2XML',
        'toUSFXXML','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','totheWord','toMySword','toESword',
        'toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible','toTeX',),
    'speakers of quotations': ('toUSFM2','toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toBibleDoor','toEasyWorshipBible','toUSX2XML',
        'toUSFXXML','toOSISXML','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordModule',
        'totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible','toTeX',),
    'footnotes': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordSearcher',
        'toDrupalBible','toAccordance',),
    'endnotes': ('toText','toVPL','toSPB','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML',
        'toBibleQuote','toSwordSearcher','toDrupalBible','toAccordance',),
    'study notes': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordSearcher',
        'toDrupalBible','toAccordance',),
    'cross-references': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toMyBible',
        'toSwordSearcher','toDrupalBible','toAccordance',),
    'categories of notes': ('toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toEasyWorshipBible','toUSX2XML','toUSFXXML','toOSISXML',
        'toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordModule','totheWord','toMySword',
        'toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible','toTeX',),
    'pictures': ('toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toEasyWorshipBible','toUSX2XML','toZefaniaXML','toHaggaiXML',
        'toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordModule','totheWord','toMySword','toESword','toMyBible',
        'toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible','toTeX',),
    'published verse numbers': ('toVPL','toSPB','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML',
        'toBibleQuote','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',),
    'alternate verse numbers': ('toEasyWorshipBible','toOpenSongXML','toSwordSearcher',),
    'published chapter numbers': ('toVPL','toSPB','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML',
        'toBibleQuote','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',),
    'alternate chapter numbers': ('toVPL','toSPB','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML',
        'toBibleQuote','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',),
    'chapter labels': ('toVPL','toSPB','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML',
        'toBibleQuote','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',),
    'chapter descriptions': ('toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',),
    'section headings': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordSearcher','toDrupalBible','toAccordance',),
    'references under headings': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordSearcher','toDrupalBible','toAccordance',),
    'ranges under headings': ('toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordSearcher',
        'toDrupalBible','toAccordance',),
    'psalm titles': ('toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordSearcher',
        'toDrupalBible',),
    'speaker headings': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordSearcher','toDrupalBible','toAccordance',),
    'acrostic headings': ('toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordSearcher',
        'toDrupalBible','toAccordance',),
    'remarks': ('toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toEasyWorshipBible','toOSISXML','toZefaniaXML','toHaggaiXML',
        'toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordModule','totheWord','toMySword','toESword','toMyBible',
        'toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible','toTeX',),
    'introduction lines': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','totheWord',
        'toMySword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',),
    'secondary titles': ('toVPL','toSPB','toEasyWorshipBible','toZefaniaXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',),
    'short book names': ('toText','toVPL','toSPB','toMarkdown','toHTML5','toOSISXML','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML',
        'toBebliaXML','toBibleQuote','toSwordModule','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance',
        'toTeX',),
    'book abbreviations': ('toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toEasyWorshipBible','toOSISXML','toZefaniaXML','toHaggaiXML',
        'toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordModule','totheWord','toMySword','toESword','toMyBible',
        'toSwordSearcher','toDrupalBible','toAccordance','toOnlineBible','toTeX',),
    'paragraph breaks': ('toText','toSPB','toMarkdown','toEasyWorshipBible','toZefaniaXML','toOpenSongXML','toRoundtripXML','toBebliaXML',
        'toBibleQuote','toSwordSearcher','toDrupalBible','toOnlineBible',),
    'indented paragraphs': ('toText','toVPL','toSPB','toMarkdown','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML',
        'toBebliaXML','toBibleQuote','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toOnlineBible',),
    'blank lines': ('toText','toVPL','toSPB','toMarkdown','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML',
        'toBebliaXML','toBibleQuote','toSwordModule','totheWord','toMySword','toESword','toSwordSearcher','toDrupalBible','toAccordance',
        'toOnlineBible',),
    'poetry lines': ('toText','toSPB','toMarkdown','toEasyWorshipBible','toZefaniaXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toMyBible','toSwordSearcher','toDrupalBible','toOnlineBible',),
    'indented poetry lines': ('toText','toVPL','toSPB','toMarkdown','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML',
        'toRoundtripXML','toBebliaXML','toBibleQuote','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toOnlineBible',),
    'list items': ('toText','toSPB','toMarkdown','toEasyWorshipBible','toZefaniaXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordSearcher','toDrupalBible','toOnlineBible',),
    'table rows': ('toText','toVPL','toSPB','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordSearcher','toDrupalBible',
        'toOnlineBible',),
    'sidebars': ('toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML',
        'toRoundtripXML','toBebliaXML','toBibleQuote','toSwordModule','totheWord','toMySword','toESword','toMyBible','toSwordSearcher',
        'toDrupalBible','toAccordance','toYET','toOnlineBible','toTeX',),
    'words of Jesus': ('toText','toSPB','toMarkdown','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toESword',
        'toSwordSearcher','toDrupalBible','toOnlineBible',),
    'names of God': ('toText','toVPL','toSPB','toMarkdown','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toMyBible','toSwordSearcher','toDrupalBible','toYET',),
    'added words': ('toText','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordSearcher',),
    'Old Testament quotations': ('toText','toVPL','toSPB','toMarkdown','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML',
        'toBibleQuote','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',),
    'titles of books': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordSearcher','toDrupalBible',),
    'transliterated words': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordSearcher','toDrupalBible',),
    'selahs': ('toText','toVPL','toSPB','toMarkdown','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML',
        'toBebliaXML','toBibleQuote','toSwordSearcher','toDrupalBible',),
    'proper names': ('toText','toVPL','toSPB','toMarkdown','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML',
        'toBebliaXML','toBibleQuote','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',
        'toTeX',),
    'geographic names': ('toText','toVPL','toSPB','toMarkdown','toEPUB','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML',
        'toRoundtripXML','toBebliaXML','toBibleQuote','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET',
        'toOnlineBible','toTeX',),
    'keywords': ('toText','toVPL','toSPB','toMarkdown','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',),
    'word list entries': ('toText','toVPL','toSPB','toMarkdown','toEPUB','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML',
        'toRoundtripXML','toBebliaXML','toBibleQuote','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET',
        'toOnlineBible','toTeX',),
    'secondary language sources': ('toText','toVPL','toSPB','toMarkdown','toEPUB','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML',
        'toRoundtripXML','toBebliaXML','toBibleQuote','toSwordSearcher','toDrupalBible','toTeX',),
    'inline quotation references': ('toText','toVPL','toSPB','toMarkdown','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML',
        'toRoundtripXML','toBebliaXML','toBibleQuote','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible','toTeX',),
    'bold words': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordSearcher',
        'toDrupalBible',),
    'italic words': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toSwordSearcher',),
    'emphasised words': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordSearcher','toDrupalBible',),
    'small capitals': ('toText','toVPL','toSPB','toMarkdown','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toMyBible','toSwordSearcher','toDrupalBible','toYET','toOnlineBible',),
    'superscripts': ('toText','toVPL','toSPB','toEasyWorshipBible','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote','toMyBible',
        'toSwordSearcher','toDrupalBible','toYET','toOnlineBible',),
    'custom markers': ('toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toEasyWorshipBible','toZefaniaXML','toHaggaiXML','toOpenSongXML',
        'toRoundtripXML','toBebliaXML','toBibleQuote','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance',
        'toYET','toOnlineBible','toTeX',),
    'ESFM word numbers': ('toUSFM2','toUSFM3','toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toBibleDoor','toEasyWorshipBible',
        'toUSX2XML','toUSXXML','toUSJ','toUSFXXML','toOSISXML','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordModule','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',
        'toTeX',),
    'kinds of added words': ('toUSFM2','toUSFM3','toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toBibleDoor','toEasyWorshipBible',
        'toUSX2XML','toUSXXML','toUSJ','toUSFXXML','toOSISXML','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordModule','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',
        'toTeX',),
    'kinds of parallel lines': ('toUSFM2','toUSFM3','toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toBibleDoor','toEasyWorshipBible',
        'toUSX2XML','toUSXXML','toUSJ','toUSFXXML','toOSISXML','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordModule','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',
        'toTeX',),
    'alternative headings': ('toUSFM2','toUSFM3','toText','toVPL','toSPB','toMarkdown','toHTML5','toEPUB','toBibleDoor','toEasyWorshipBible',
        'toUSX2XML','toUSXXML','toUSJ','toUSFXXML','toOSISXML','toZefaniaXML','toHaggaiXML','toOpenSongXML','toRoundtripXML','toBebliaXML','toBibleQuote',
        'toSwordModule','totheWord','toMySword','toESword','toMyBible','toSwordSearcher','toDrupalBible','toAccordance','toYET','toOnlineBible',
        'toTeX',),
    }

EXPORTS_WITH_PICTURE_FILES = ('toMarkdown','toHTML5','toEPUB',) # These do keep the pictures if their files were supplied with the source text

LINE_DESCRIPTIONS = {
    's':'section headings', 's1':'section headings', 's2':'section headings', 's3':'section headings', 's4':'section headings',
        'ms':'section headings', 'ms1':'section headings', 'ms2':'section headings', 'ms3':'section headings',
    'r':'references under headings', 'mr':'ranges under headings', 'sr':'ranges under headings',
    'd':'psalm titles', 'sp':'speaker headings', 'qa':'acrostic headings', 'rem':'remarks',
    'mt2':'secondary titles', 'mt3':'secondary titles', 'mt4':'secondary titles', 'toc2':'short book names', 'toc3':'book abbreviations',
    'cl':'chapter labels', 'cd':'chapter descriptions',
    'p':'paragraph breaks', 'm':'paragraph breaks', 'nb':'paragraph breaks',
    'pi':'indented paragraphs', 'pi1':'indented paragraphs', 'pi2':'indented paragraphs', 'pi3':'indented paragraphs', 'mi':'indented paragraphs',
    'b':'blank lines',
    'q':'poetry lines', 'q1':'poetry lines', 'qr':'poetry lines', 'qc':'poetry lines', 'qd':'poetry lines', 'qm':'poetry lines', 'qm1':'poetry lines',
    'q2':'indented poetry lines', 'q3':'indented poetry lines', 'q4':'indented poetry lines', 'qm2':'indented poetry lines', 'qm3':'indented poetry lines',
    'li':'list items', 'li1':'list items', 'li2':'list items', 'li3':'list items', 'li4':'list items',
        'lim':'list items', 'lim1':'list items', 'lim2':'list items', 'lim3':'list items',
    'tr':'table rows', 'esb':'sidebars',
    }
CHARACTER_DESCRIPTIONS = { # The ones inside the lines
    'f':'footnotes', 'fe':'endnotes', 'ef':'study notes', 'x':'cross-references', 'ex':'cross-references', 'cat':'categories of notes', 'fig':'pictures',
    'vp':'published verse numbers', 'va':'alternate verse numbers', 'ca':'alternate chapter numbers', 'ref':'reference links',
    'wj':'words of Jesus', 'nd':'names of God', 'add':'added words', 'qt':'Old Testament quotations', 'bk':'titles of books', 'tl':'transliterated words',
    'qs':'selahs', 'pn':'proper names', 'png':'geographic names', 'k':'keywords', 'wg':'word list entries', 'wh':'word list entries', 'wa':'word list entries',
    'sls':'secondary language sources', 'rq':'inline quotation references',
    'bd':'bold words', 'it':'italic words', 'em':'emphasised words', 'sc':'small capitals', 'sup':'superscripts',
    }
WORD_ALIGNMENT_ATTRIBUTES = ('x-occurrence','x-occurrences') # They have no meaning without the unfoldingWord alignments (which are counted separately)
WORD_ATTRIBUTE_DESCRIPTIONS = { 'strong':'Strong’s numbers', 'lemma':'lemmas', 'x-morph':'morphology codes',
    **{ f'x-{name}-links':'links to Enhanced Resources' for name in ('target','lexical','image','map','textual','thematic') } } # See companion_links.rs

OPENING_MARKER_REGEX = re.compile( r'\\\+?([a-z]+)[ \n]' )
WORD_REGEX = re.compile( r'\\\+?w [^\\|]*\|([^\\]*)\\\+?w\*' )
WORD_ATTRIBUTE_REGEX = re.compile( r'([\w-]+)="[^"]' ) # Ignores empty ones
GLOSS_REGEX = re.compile( r'\\\+?rb [^\\|]*\|[^\\]' )
LINK_REGEX = re.compile( r'\blink-href="[^"]|\\\+?jmp [^\\|]*\|[^\\="]*\\' )
SPEAKER_REGEX = re.compile( r'\\qt[1-5]?-s [^\\]*\bwho="[^"]' )
CUSTOM_MARKER_REGEX = re.compile( r'\\\+?z[a-z0-9]*[ \n]' ) # e.g., \\z1 or \\zuntr DOM\\zuntr* (but not milestones like \\zaln-s)
ESFM_WORD_NUMBER_REGEX = re.compile( '¦[1-9]' )


def countInformation( bookObject ) -> Counter[str]:
    """
    Count each kind of information (the ones in NOT_KEPT_BY_EXPORT) in the book.
    """
    if not bookObject._processedFlag: bookObject.processLines()

    counts:Counter[str] = Counter()
    texts, C = [], None
    for entry in bookObject._processedLines:
        marker, text = entry.getMarker(), entry.getOriginalText()
        if marker[0] == '¬': continue
        if marker == 'c': C = text
        elif marker == 'c#': # This is the chapter number that gets displayed
            if text != C: counts['published chapter numbers'] += 1
        elif marker in LINE_DESCRIPTIONS: counts[LINE_DESCRIPTIONS[marker]] += 1
        elif marker[0]=='i' and marker not in ('id','ide','ie','ib','intro','ilist'): counts['introduction lines'] += 1
        if text and ('\\' in text or '¦' in text): texts.append( text )

    allText = '\n'.join( texts )
    for marker,count in Counter( OPENING_MARKER_REGEX.findall( allText ) ).items():
        if marker in CHARACTER_DESCRIPTIONS: counts[CHARACTER_DESCRIPTIONS[marker]] += count
    for attributes in WORD_REGEX.findall( allText ):
        names = WORD_ATTRIBUTE_REGEX.findall( attributes )
        if not names and '=' not in attributes and attributes.strip(): names = ['lemma'] # It's the default one
        for name in names:
            if name not in WORD_ALIGNMENT_ATTRIBUTES: counts[WORD_ATTRIBUTE_DESCRIPTIONS.get( name, 'other information about words' )] += 1
    for description,regex in ( ('glosses',GLOSS_REGEX), ('links',LINK_REGEX), ('speakers of quotations',SPEAKER_REGEX), ('ESFM word numbers',ESFM_WORD_NUMBER_REGEX), ('custom markers',CUSTOM_MARKER_REGEX) ):
        counts[description] += len( regex.findall( allText ) )
    counts['word alignments'] += len( bookObject._wordLinks or () )
    if bookObject.getAnnotations().isESFM:
        counts['alternative headings'] += sum( entry.getMarker().startswith( 'zalt' ) for entry in bookObject._processedLines )
        for span in bookObject.getSpans():
            if span.kind == 'parallelism': counts['kinds of parallel lines'] += 1
            elif span.kind == 'added' and (span.subtype or span.isUncertain): counts['kinds of added words'] += 1
    return +counts # Removes any zeroes
# end of ExportNotKept.countInformation


def countBibleInformation( bibleObject, givenBookList=None ) -> Counter[str]:
    """
    Count each kind of information in the loaded books.
    """
    counts:Counter[str] = Counter()
    for BBB,bookObject in bibleObject.books.items():
        if givenBookList is None or BBB in givenBookList: counts.update( countInformation( bookObject ) )
    return counts
# end of ExportNotKept.countBibleInformation


def countPicturesWithFiles( bibleObject, givenBookList=None ) -> int:
    """
    Count the pictures in the loaded books that we have the files for.
    """
    figureFinder = FigureFinder( bibleObject, 'ExportNotKept' )
    return sum( figureFinder.getFigure( figureText ).filepath is not None for figureText in getAllFigureTexts( bibleObject, givenBookList ) )
# end of ExportNotKept.countPicturesWithFiles


def getExportNotKeptCounts( bibleObject, methodName:str, informationCounts:Counter[str]|None=None, givenBookList=None ) -> dict[str,int]:
    """
    Returns what the given export (e.g., 'toUSFM2') of this Bible can't keep, e.g., {'glosses':12, 'links':3}.

    If you want several exports, it's faster to give the result from countBibleInformation.
    """
    if methodName not in EXPORT_NAMES: raise ValueError( f"There's no information about what {methodName!r} doesn't keep" )
    if informationCounts is None: informationCounts = countBibleInformation( bibleObject, givenBookList )
    if methodName in EXPORTS_WITH_PICTURE_FILES and informationCounts['pictures']:
        informationCounts = +( informationCounts - Counter( { 'pictures':countPicturesWithFiles( bibleObject, givenBookList ) } ) )
    if methodName == 'toText': # It keeps these ones in books without verses, e.g., glossaries
        verselessBooks = [bookObject for BBB,bookObject in bibleObject.books.items() if (givenBookList is None or BBB in givenBookList) \
                            and not any( entry.getMarker()=='v' for entry in bookObject._processedLines )]
        for bookObject in verselessBooks:
            keptCounts = countInformation( bookObject )
            informationCounts = +( informationCounts - Counter( { description:keptCounts[description] for description in ('introduction lines','section headings','paragraph breaks','list items') } ) )
    return { description:count for description,count in informationCounts.items() if methodName in NOT_KEPT_BY_EXPORT[description] }
# end of ExportNotKept.getExportNotKeptCounts


def getExportsNotKeptLines( bibleObject, givenBookList=None, *, omittedExports:tuple[str,...]=() ) -> list[str]:
    """
    Returns lines like "USFM2 '12 glosses, 3 links'" for the exports that can't keep everything.

    (That's the format that's needed for the names ending with 'Lines' in the check results.)

    omittedExports is for the names of any export methods that won't be used, e.g., ('toUSFM2',).
    """
    informationCounts = countBibleInformation( bibleObject, givenBookList )
    resultLines = []
    for methodName,exportName in EXPORT_NAMES.items():
        if methodName in omittedExports: continue
        if (summary := notKeptSummary( getExportNotKeptCounts( bibleObject, methodName, informationCounts, givenBookList ) )):
            resultLines.append( f"{exportName} '{summary.removeprefix( 'Not kept: ' )}'" )
    return resultLines
# end of ExportNotKept.getExportsNotKeptLines

# end of ExportNotKept.py
