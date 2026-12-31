# Wycliffe Zefania and Laodiceans

Reviewed 2026-10-30. Declare `Wycliffe-Zefania` for the Wycliffe Zefania import
used by OpenBibleData (OBD). The bundled `wycliffe-mapping.json` records the
source filename, SHA-256, witnesses, attribution, scope and complete definition.
Neither that source Bible nor an external repository is needed at runtime.

## Why OBD could not display the text

The Zefania file contains Laodiceans: `BIBLEBOOK bnumber="84"`, one chapter,
verses 1–20. BOS correctly loads it as `LAO`. OBD's native chapter page could
therefore show the book, but parallel pages start with `eng` navigation
addresses. Previously `eng` LAO had counts but no mapping to `BOSReference`.
Conversion stopped with `NO_MAPPING` before retrieving any Wycliffe text.

BOS now explicitly adopts reference addresses 1–20 for **its `eng` LAO
navigation convention**. This is a reviewed declaration, not a general rule
that matching counts prove equivalent numbering. The reference counts still
come from Copenhagen `vul`. Other additional books keep their existing gaps.

## Witness and boundaries

The numbered English rendering of the Latin epistle by
[Michael D. Marlowe alongside J. B. Lightfoot's critical Latin text](https://www.bible-researcher.com/laodiceans.html)
provides the convention: verse 15 lists qualities, 16 concerns retaining what
was heard, and 17 is the peace clause. Terence P. Noble's
[Wycliffe's Apocrypha (2013/2014)](https://www.ibiblio.org/tnoble/download/Wycliffe%2BKJV-Apocrypha-Noble.pdf),
printed pages 678–680, also prints this numbered rendering and credits Marlowe.
Use that numbered English column: the web page's Latin column lacks a separate
17 label and includes the peace clause in its displayed verse 16.

All 20 imported Wycliffe boundaries were compared with this convention. The
Zefania file ends verse 15 after the first quality and puts the remaining
qualities and retention instruction into verse 16. Its peace clause is 17.

| Imported Wycliffe | BOS reference / English navigation | Treatment |
| --- | --- | --- |
| 1–14 | 1–14 | Individual corresponding passages |
| 15–16 | 15–16 | Atomic two-verse group; individual boundaries differ |
| 17–20 | 17–20 | Individual corresponding passages |

Strict conversion of either 15 or 16 remains `partial`. Passage conversion can
expand to 15–16 and reports both the requested and complete source coverage.
OBD already supports displaying that complete passage with its combined-passage
label. Verse 17 stays separate. Verse 20 has a shorter Wycliffe reading about
the Colossian letter: the mapping identifies the corresponding passage, not
identical wording or a guarantee of equal textual content.

Some other Latin witnesses put a holy-kiss greeting at 17, with peace in 16;
see the [RIALTO Latin edition](https://www.rialto.unina.it/archivio/prorel/AdLaud/AdLaudlat-txt.htm).
That greeting is absent from this Wycliffe import. These rules do not map the
peace clause onto that greeting or certify all Latin editions merely because
they have 20 verses. `vul` retains its existing reference-native declaration;
a resource using those different Latin divisions needs its own reviewed profile.

## Scope and use

Outside LAO, the profile materializes OBD's previous `vul` definition including
BOS's reviewed supplement. It preserves the established Mark 8/9 boundary and
the explicit Tobit/Judith/Sirach restrictions. Version 2 (2027-01-01) corrects
Jonah 2 (which already has the reference's numbers) and Greek Daniel 5–6 along with
`vul`, and Jonah was checked in the Wycliffe text. This is **not** a new
collation of Wycliffe's entire Bible. Do not select this profile from a book
count or a translation name alone; check the recorded import evidence.

```python
bible.setVersificationSystem('Wycliffe-Zefania')
passage = bible.getMappedPassage('eng', [('LAO', '1', '15')], expandGroups=True)
# passage.mapping.source_references: LAO 1:15 and 1:16
# passage.portions: the complete native LAO 1:15 and 1:16
```

OBD must declare this profile for `Wycl` on both freshly loaded and cached Bible
objects. Its existing configuration step resets the declaration after loading
a pickle, so deleting the text cache is unnecessary. Regenerate the affected
pages to update existing HTML; changing BOS data cannot rewrite published pages.

The profile derives its baseline from Copenhagen data and retains
CC-BY-SA-4.0 with [the bundled attribution](../BibleOrgSys/DataFiles/VersificationMappings/README.md).
No comparison-edition Bible text is bundled. Tests use synthetic text with the
same split and load it through the actual Zefania reader.

```sh
python -m unittest Tests.test_WycliffeVersification
python -m BibleOrgSys.Reference.Converters.BibleVersificationMappingsConverter --check
```

The tests cover every navigation verse in both directions, strict rejection of
incomplete groups, retrieval after a cache round trip, invalid addresses,
unchanged mappings outside LAO, and continued explicit unsupported mappings.
