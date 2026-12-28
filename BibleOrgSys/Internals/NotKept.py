#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: © 2026 Robert Hunt <Freely.Given.org+BOS@gmail.com>
# SPDX-License-Identifier: GPL-3.0-or-later
#
# NotKept.py
#
# Module for counting the information in the source files that isn't kept when a Bible is loaded or exported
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
Counts the information that isn't kept when a Bible is loaded or exported, e.g., {'word IDs': 306785}.

An importer that can't store something should call one of:
    countNotKept( 'word IDs' )
    countNotKeptAttribute( element, 'lang' ) for an XML attribute
    countNotKeptElement( element ) for a whole XML element
    line = removeAndCount( '<l=.+?>', line, 'lemmas' ) for tags inside a line of text
    line = removeAndCountTags( line ) for any other tags

The descriptions are shown to users, so they should say what was in their file
    in words that they'd recognise, and be plural.

The counts wait here until InternalBible or InternalBibleBook collects them:
    whatever is counted before a book object is created belongs to the Bible, e.g., the file header, and
    whatever is counted before a book is stashed belongs to that book.
(They can't just stay here, because books are often loaded by other processes.)

This module mustn't import any other BibleOrgSys modules, because BibleOrgSysGlobals uses it.
"""
from collections import Counter
import re


MAX_DESCRIPTION_LENGTH = 80

_waitingCounts:Counter[str] = Counter()


def tidyDescription( description:str ) -> str:
    """
    The descriptions can contain values from the user's files, and they get displayed on web pages.
    """
    description = ' '.join( description.translate( { ord('<'):' ', ord('>'):' ', ord('&'):' ' } ).split() )
    return description if len(description) <= MAX_DESCRIPTION_LENGTH else f'{description[:MAX_DESCRIPTION_LENGTH-1]}…'
# end of NotKept.tidyDescription


def countNotKept( description:str, count:int=1 ) -> None:
    """
    The description should be plural, e.g., 'word IDs'.
    """
    if count: _waitingCounts[tidyDescription( description )] += count
# end of NotKept.countNotKept


def plainXMLName( name ) -> str:
    """
    Remove any namespace, e.g., '{http://www.w3.org/XML/1998/namespace}lang' gives 'lang'.
    """
    return name.rsplit( '}', 1 )[-1] if isinstance( name, str ) else 'comment' # ElementTree uses a function as the tag of a comment
# end of NotKept.plainXMLName


def countNotKeptAttribute( element, attributeName:str ) -> None:
    """
    Count an XML attribute that wasn't loaded.
    """
    if element.get( attributeName ) == '': return # There was no information in it
    countNotKept( f"‘{plainXMLName( attributeName )}’ attributes of ‘{plainXMLName( element.tag )}’ elements" )
# end of NotKept.countNotKeptAttribute


def countNotKeptElement( element ) -> None:
    """
    Count an XML element that wasn't loaded.
    """
    if not isinstance( element.tag, str ): return # It's only a comment
    countNotKept( f"‘{plainXMLName( element.tag )}’ elements" )
# end of NotKept.countNotKeptElement


def removeAndCount( pattern:str|re.Pattern, text:str, description:str ) -> str:
    """
    Remove everything that matches the regular expression, and count how many there were.

    Returns the remaining text.
    """
    text, count = re.subn( pattern, '', text )
    countNotKept( description, count )
    return text
# end of NotKept.removeAndCount


def removeAndCountTags( text:str ) -> str:
    """
    Remove everything in angle brackets (after the tags that we can handle have been converted), and count each kind.

    Returns the remaining text.
    """
    for tag in re.findall( '<([^>]+)>', text ):
        if not tag.startswith( '/' ): # Only count the opening tags
            name = re.match( '[A-Za-z]*', tag ).group()
            countNotKept( f'‘{name}’ tags' if name else 'unknown tags' )
    return re.sub( '<[^>]+>', '', text )
# end of NotKept.removeAndCountTags


def takeNotKeptCounts() -> Counter[str]:
    """
    Returns the counts that are waiting, and starts again.
    """
    counts = Counter( _waitingCounts )
    _waitingCounts.clear()
    return counts
# end of NotKept.takeNotKeptCounts


def sortNotKeptCounts( counts ) -> dict[str,int]:
    """
    Put the highest counts first.
    """
    return dict( sorted( counts.items(), key=lambda item: (-item[1],item[0]) ) )
# end of NotKept.sortNotKeptCounts


def notKeptSummary( counts, maxDescriptions:int|None=None ) -> str:
    """
    Returns something like 'Not kept: 306,785 word IDs, 1,260 types of readings'
        or an empty string if everything was kept.
    """
    if not counts: return ''
    entries = [f'{count:,} {description}' for description,count in sortNotKeptCounts( counts ).items()]
    if maxDescriptions and len(entries) > maxDescriptions:
        numMore = len(entries) - maxDescriptions
        entries = entries[:maxDescriptions] + [f"and {numMore} other kind{'' if numMore==1 else 's'} of information"]
    return f"Not kept: {', '.join( entries )}"
# end of NotKept.notKeptSummary

# end of NotKept.py
