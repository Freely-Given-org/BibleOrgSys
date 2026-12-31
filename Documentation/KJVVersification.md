# KJV and VLT v3 mappings

Added 2026-10-21. The bundled `KJV` conversion profile covers the New Testament
numbering represented by the KJV text in Theographic Bible Data. Its complete
NT address inventory matches BOS's historical KJV table. All **80 legacy book
counts are preserved**. Updated 2026-10-22: the 39-book OT now uses the reviewed
standard English mappings; Apocrypha conversion remains unsupported. See
[the OT and OET profile notes](OETVersification.md). Counts alone do not establish correspondence.

The separate `VLT` profile describes the 167,161-row VLT v3 input word table
used by OET's `add_tags_to_NT_word_table.py`. Its 7,957 native verse addresses
match `org` counts, but its text puts PHP 1:16-17 in **KJV order**. Thus it is not
an alias for `org`. This profile is NT-only and does not declare a numbering
system for the OET Old Testament or for every edition of the SR-GNT.

Both profiles are data in `DataFiles/VersificationMappings/`. They record their
scope, source checksums, verification notes, reference version, and independent
evidence. BOS's existing generic engine composes them through `BOSReference`;
there are no special-case verse substitutions in the tagging script.

## Verified differences from reference numbering

| KJV address | BOS reference address | Content |
| --- | --- | --- |
| ACT 19:40–41 | ACT 19:40 | Speech and dismissal |
| CO2 13:12–13 | CO2 13:12 | Two greetings |
| CO2 13:14 | CO2 13:13 | Blessing |
| PHP 1:16 | PHP 1:17 | Selfish preaching |
| PHP 1:17 | PHP 1:16 | Loving preaching |
| JN3 1:14 | JN3 1:14–15 | Seeing/speaking and final greetings |
| REV 13:1 | REV 12:18; 13:1 | Standing on the sand and seeing the beast |

VLT follows the reference divisions in this table except for the same PHP
reordering as KJV. Consequently VLT PHP 1:16 maps to KJV PHP 1:16, while `org`
PHP 1:16 maps to KJV PHP 1:17. Textual variants such as I/he in REV 12:18/13:1
are retained; mapping verse boundaries does not harmonise wording.

## Complete passages and native identifiers

Strict conversion of VLT JN3 1:15 to KJV reports `partial`: KJV 1:14 contains
both native 1:14 and 1:15. Opting into complete-group expansion returns KJV
1:14, records both source verses, and retains 1:15 as the requested reference.
REV 12:18 similarly expands across the chapter boundary. No invented target
suffixes or exact word boundaries are claimed.

```python
from BibleOrgSys.Reference.BibleVersificationMappings import get_default_mapping_engine

engine = get_default_mapping_engine()
passage = engine.convert_passage('VLT', 'KJV', [('JN3', 1, 15)])
assert passage.references == (('JN3', '1', '14', None),)
assert passage.requested_references == (('JN3', '1', '15', None),)
assert passage.source_references == (('JN3', '1', '14', None), ('JN3', '1', '15', None))
```

The OET tagging script combines distinct people, places, events, years, and
timelines from all mapped JSON entries. Where a target verse cannot be split,
its verse-level annotations apply to the source parts. It retains existing
name matching and selected-word filters. Missing mappings or mapped JSON keys
stop processing with the source reference, profiles, and dataset in the error;
the script cannot silently save an incompletely tagged table. It never renumbers
word references, reorders rows, or changes any non-tag column.

The data includes checksums of local Theographic and VLT witnesses. Boundary
checks are corroborated by STEPBible.org / Tyndale House Cambridge's
[TVTMS dataset](https://github.com/STEPBible/STEPBible-Data/tree/4efdf91bbd0a45076ab5efab5d491ab2013fcad1),
licensed CC BY 4.0. The profile notes record independently checked reference
facts, not copied Bible text. No external datasets or network access are needed
to load these mappings. Profile changes affect BOS's mapping revision hash and
the reproducible coverage report.
