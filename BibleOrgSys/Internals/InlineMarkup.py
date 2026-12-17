#!/usr/bin/env -S uv run
# -\*- coding: utf-8 -\*-
# SPDX-License-Identifier: MPL-2.0
#
# InlineMarkup.py
#
# Module for handling USFM milestones and attributes inside lines of Bible text
#
# Copyright (C) 2026 Robert Hunt
# Author: Robert Hunt <Freely.Given.org+BOS@gmail.com>
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""
Functions for handling USFM3 milestones, e.g., \\qt-s |who="Pilate"\\* or \\vid|MRK 4:26\\*,
    and attributes, e.g., the |lang="ro" in \\wl word|lang="ro"\\wl*
    inside lines of Bible text.

These are kept in the full and adjusted texts of InternalBibleEntry (so that they can be exported again),
    but they're not part of the text that people read, so most exports need to remove them
    with removeMilestonesAndAttributes( text, extras ) -> (text, extras), which is in the Rust code (inline_markup.rs).
(They're not in the clean text.)
"""
import re

from bible_organisational_system import removeMilestonesAndAttributes # Also used from here by other modules


LAST_MODIFIED_DATE = '2026-12-17' # by Claude for RJH
SHORT_PROGRAM_NAME = "InlineMarkup"
PROGRAM_NAME = "USFM inline markup functions"
PROGRAM_VERSION = '0.10'
PROGRAM_NAME_VERSION = f'{SHORT_PROGRAM_NAME} v{PROGRAM_VERSION}'


# Any self-closed milestone, including unfoldingWord \\ts\\* and custom \\z…\\* ones. The groups are the marker and any attributes.
USFM_MILESTONE_RE = re.compile( r'\\([a-z][a-z0-9-]*)\s*(?:\|([^\\]*))?\\\*' )

# The name of the attribute if only a value is given, e.g., \\vid|MRK 4:26\\*
DEFAULT_ATTRIBUTE_NAMES = {
    'w':'lemma', 'rb':'gloss', 'k':'key', 'tl':'lang', 'wl':'lang', 'jmp':'link-href', 'xt':'link-href', 'ref':'loc',
    'vid':'ref', 'ts-s':'sid', 'ts-e':'eid', 't-s':'sid', 't-e':'eid',
    **{ f'qt{n}-s':'who' for n in ('','1','2','3','4','5') }, **{ f'qt{n}-e':'eid' for n in ('','1','2','3','4','5') },
    }


def parseAttributes( marker:str, attributeString:str|None ) -> list[tuple[str,str]]:
    """
    Convert a USFM attribute string, e.g., h="Mark" ref="MRK 4:26" or just MRK 4:26 (for the default attribute),
        into a list of (name,value) pairs.

    Also works if the quote marks have already been escaped (for XML).
    """
    attributeString = ( attributeString or '' ).strip()
    if not attributeString: return []
    attributes = re.findall( r'([A-Za-z][\w:-]*)\s*=\s*(?:"|&quot;)(.*?)(?:"|&quot;)', attributeString )
    if not attributes and marker in DEFAULT_ATTRIBUTE_NAMES: attributes = [(DEFAULT_ATTRIBUTE_NAMES[marker],attributeString)]
    return attributes
# end of parseAttributes
