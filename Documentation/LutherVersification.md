# Luther 1545 verse mapping

`Bible(versification='Luther')` and `BibleVersificationSystem('Luther')` now use
the reviewed profile in
[`luther-mapping.json`](../BibleOrgSys/DataFiles/VersificationMappings/luther-mapping.json).
It covers the 66 books of the LUTH1545STR Zefania edition dated 2009-01-20,
used by OpenBibleData. The data records the source filename, checksum,
publication identity, verification notes, and reference version. No external
Bible files or network connection are needed at runtime.

This promotes the previously count-only BOS name to a conversion profile. The
old table had four chapter maxima which differ from this edition: NUM 25 has
18 verses, CH1 12 has 40, PSA 13 has 7, and REV 12 has 17. The old XML is retained
as historical source data; the runtime registry uses the reviewed profile.
Other Luther editions and the Apocrypha require separate verification rather
than being silently treated as this edition.

## Reference numbering and exceptions

The source generally uses the reference Hebrew/Greek numbering, including
numbered Psalm titles, four chapters in Joel, three in Malachi, Acts 19:40
containing the dismissal, and two greetings in 2 Corinthians 13:12. The existing
English-to-reference mappings handle those differences. Matthew 7:1 maps to
Luther Matthew 7:1 and retrieves the judgement saying.

The profile explicitly records these departures from reference numbering:

| Luther source | Reference | Content/boundary |
| --- | --- | --- |
| NUM 25:18 | NUM 25:18–19 | Plague transition belongs to the end of Luther 25:18. |
| KI2 15:38–39 | KI2 15:38 | Jotham's burial and Ahaz's succession are separately numbered. |
| CH1 12:4 | CH1 12:4–5 | Ishmaiah and the following names are combined; following numbers shift. |
| NEH 7:69–72 | NEH 7:68–71 | Camels/donkeys and contributions follow the extra horses/mules verse. |
| NEH 7:73; 8:1 | NEH 7:72; 8:1 | The seventh-month clause crosses the chapter boundary. |
| PSA 13:6–7 | PSA 13:6 | Trust/rejoicing and singing have separate numbers. |
| PHP 1:16; 1:17 | PHP 1:17; 1:16 | Selfish and loving preaching are reordered. |
| REV 13:1 | REV 12:18; 13:1 | Standing on the sand precedes the beast in the same Luther verse. |

Groups are indivisible at this mapping granularity. `getMappedPassage(...,
expandGroups=True)` retrieves their full coverage and retains the original
request for navigation. OBD displays its existing combined-passage labels.
BOS does not renumber or edit stored text, Strong's tags, or native word IDs.

NEH 7:68 lists horses/mules absent from the Hebrew reference text. This address
is valid for native retrieval but returns `unsupported` with
`NO_REFERENCE_COUNTERPART` for conversion through that reference. The same
restriction is applied to English 7:68: the previous implicit identity wrongly
selected the reference camels/donkeys verse. Both English and Luther 7:69 still
map correctly to reference 7:68. A future independently verified direct bridge
could align the English and Luther horses/mules verses.

## Evidence and verification

The source inventory was checked across all 66 books. Text boundaries were
compared against OET-LV and unfoldingWord Hebrew/Greek texts. The source's
Strong's tags are sometimes offset from the German words, so they were used
only to locate candidates, not to establish correspondence. The
[CrossWire Luther table](https://github.com/crosswire/jsword/blob/master/src/main/resources/org/crosswire/jsword/versification/Luther.properties)
corroborates the general tradition; its rules and differing edition counts were
not imported. The new BOS profile consists of independently recorded reference
facts and verification notes under CC0-1.0.

Supplement revision 3 also corrects English 2 Corinthians 13:12–14: verses
12–13 map together to reference 12, and verse 14 maps to reference 13. The source
texts and the STEPBible TVTMS table at commit
`4efdf91bbd0a45076ab5efab5d491ab2013fcad1` resolve the incomplete tests in the
older bundled Copenhagen sniffing row. Evidence is recorded in the supplement;
the raw upstream files remain unchanged.

Regression tests cover both mapping directions, whole groups and expansion,
native identifiers, unsupported passages, and OBD's actual page-generation
loop for Matthew 7:1 and Acts 19:40–41. Profile/evidence changes alter the
mapping-data revision hash, and compiled coverage is included under
`additionalProfiles` in the reproducible coverage report.
