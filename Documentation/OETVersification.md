# OET source profiles (updated 2026-10-29)

`OET-RV` is an explicit BOS profile for 81 scripture books: the 66-book core
and the 15 Deuterocanonical/Apocryphal books present in the ReadersVersion
folder on 2026-10-29. `OET-LV` defines the 66-book core plus native addresses for
the 14 Brenton DC drafts and the Swete PSS and ODE drafts (82 books).
Version 3 enables the verified DC correspondences below; PSS/ODE cross-system
alignment remains unsupported. Both profiles record native
source coordinates, not a preferred navigation system. Load a
Bible with `versification='OET-RV'` or `versification='OET-LV'`, and use
`getMappedPassage(source_profile, references, expandGroups=True)` to retrieve
complete corresponding passages. Entries and word identifiers stay native.

The RV OT uses the reviewed standard English mappings (including the BOS
supplement). The LV OT uses original numbering. RV Acts 19 separates verses
40–41; LV combines them at 40. Both OET editions keep Philippians 1:16–17 in
KJV order, combine both greetings in 2 Corinthians 13:12, put the blessing
at 13:13, and retain 3 John 1:15 and Revelation 12:18. Consequently neither
edition's full Bible should be declared merely `eng` or `org`.

The core source profiles were checked against OET ESFM and cleaned USFM on
2026-10-22. RV profile version 2 added its DC review; LV version 2 added the PSS/ODE
native inventory. Both version 3 profiles add the shared DC mapping review. A source
revision changing verse boundaries requires a corresponding profile revision;
matching chapter counts alone does not prove the ordering of text.

The generic KJV profile now also maps the 39-book OT. It uses Copenhagen's
standard English OT mappings with the reviewed BOS supplement, including
many-to-one groups, cross-chapter boundaries, and unnumbered Psalm titles.
TVTMS corroborates the standard English OT numbering. Its 80 historical book
count tables remain unchanged; Apocrypha conversion remains unsupported.
See each profile's evidence and `DataFiles/VersificationMappings/source-manifest.json`
for provenance and attribution (Copenhagen data: CC BY-SA 4.0).

An original Psalm title can map to KJV verse zero, which is an explicit title
coordinate. Theographic omits these records. The OET metadata adapter treats
only those absent title records as empty metadata, and raises for missing
numbered keys. All 23,213 numbered original OT addresses were checked against
the local Theographic dataset. Book-code normalization is a separate operation:
Ezekiel remains BOS `EZE`, with compatibility for legacy Theographic `EZK` keys.

For a reviewed source verse with no reference counterpart (currently English
Nehemiah 7:68), strict passage retrieval still raises. A renderer can explicitly
request `getMappedPassage(..., allowAbsent=True)`: supported portions are
returned with **PARTIAL** status, preserved diagnostics, and
`absent_source_references`. It must display that absence. Unknown mappings,
ambiguous mappings, and missing native text continue to raise. This option does
not claim equivalence or fabricate a verse for the omitted content.

## ReadersVersion DC inventory

The earlier RV definition explicitly listed only 66 books. It therefore rejected
DC addresses before attempting a mapping, even when the ESFM loader had found
the books. Version 2 supplies the observed chapter maxima for all 15 additional
books. `FRT` and `INT` remain front matter, not scripture mapping books.

| BOS code (filename suffix) | USFM `\id` | Book | Chapters |
| --- | --- | --- | ---: |
| `BAR` | `BAR` | Baruch, including Letter of Jeremiah in chapter 6 | 6 |
| `DNG` | `DAG` | Expanded Greek Daniel, including Susanna and Bel | 14 |
| `GES` | `1ES` | 1 Esdras | 9 |
| `LES` | `2ES` | 2 Esdras | 16 |
| `ESG` | `ESG` | Greek Esther with integrated additions | 10 |
| `JDT` | `JDT` | Judith | 16 |
| `MA1`–`MA4` | `1MA`–`4MA` | 1–4 Maccabees | 16, 15, 7, 18 |
| `MAN` | `MAN` | Prayer of Manasseh | 1 |
| `PS2` | `PS2` | Psalm 151 | 1 |
| `SIR` | `SIR` | Sirach | 51 |
| `TOB` | `TOB` | Tobit | 14 |
| `WIS` | `WIS` | Wisdom | 19 |

The existing local ESFM loader resolves these filename/USFM aliases; callers
use canonical BOS codes. `DNG` is distinct from the RV's existing `DAN`.
Baruch 6 maps to reference `LJE`, but there is no separate RV `LJE` source book.
The native inventory has 6,968 valid numbered addresses: 6,971 positions within
the chapter maxima, less the deliberately missing `ESG 4:6`, `9:5`, and `9:30`.
Missing labels are invalid; they do not fall back to a neighbouring verse.

## Verified DC passage boundaries

The profile retains the core OT/NT definitions and adds independent DC
relations. These examples illustrate why merely extending counts or copying
the generic `eng` profile would be insufficient:

| OET-RV passage | `org` / BOS reference passage | Boundary |
| --- | --- | --- |
| `BAR 3:34` | `BAR 3:34–35` | Stars shining and answering |
| `BAR 6:50–51` | `LJE 1:50` | Two RV verses form one Letter verse |
| `BAR 6:73` | `LJE 1:72` | The reference Letter has 72 verses |
| `JDT 16:1` | `JDT 15:14` | Song introduction crosses chapters |
| `JDT 16:8` | `JDT 16:7–8` | Attire occupies two reference verses |
| `MA4 7:25; 8:1` | `MA4 8:2` | Tyrant summons the prisoners |
| `MA4 8:28–29` | `MA4 8:29` | Stored RV verse bridge |
| `GES 2:30` | `GES 2:25–26` | Builders stopped until Darius |
| `GES 5:58–60` | `GES 5:56–57` | Appointment, building and worship overlap |
| `GES 5:73` | `GES 5:70–71` | Opposition and delay |
| `GES 8:93–94` | `GES 8:90` | Oath and its qualification |
| `SIR 35:18` | `SIR 35:19–21` | Judgement on oppressors |
| `SIR 41:18–21` | `SIR 41:18–23` | Clauses cross several verse boundaries |
| `TOB 5:22` | `TOB 5:23` | End of the mother's weeping |
| `TOB 11:1–2` | `TOB 10:14; 11:1–2` | Departure and Raphael's question |
| `WIS 17:9–10` | `WIS 17:9` | Fear and refusal to look at the air |

Each split/merge is an atomic group: requesting only part returns `PARTIAL`
under strict conversion. `convert_passage()` or Bible retrieval with
`expandGroups=True` explicitly expands to the whole corresponding passage.
Even a two-verse-to-two-verse group can be atomic when a sentence crosses their
boundary; positional matching would incorrectly promise a single-verse match.
One-to-one shifts and intervening identities remain individually accessible.

For example, with an RV Bible declared at load time:

```python
from BibleOrgSys.Formats.ESFMBible import ESFMBible

rv = ESFMBible(readers_version_folder, versification='OET-RV')
rv.preload()
passage = rv.getMappedPassage('org', [('LJE', 1, 50)], expandGroups=True)
assert passage.native_references == (
    ('BAR', '6', '50', None), ('BAR', '6', '51', None))
```

This loads both native RV verses. Stored text, word identifiers and chapter
context remain native. The profile does not make textual variants between
Greek witnesses identical; it records the reviewed passage addresses.

## Explicit limits

All inventoried books support native/same-system address validation. Version 3
narrows the earlier whole-book restrictions; these bridges remain unresolved:

* **`ESG` additions**: RV `1:1`, `3:13`, `4:17–47`, `5:1–2`, `8:12`,
  and `10:3–14` (LV whole aggregates `1:1`, `3:13`, `4:17`, `5:1–2`,
  `8:12`, `10:3`) still need a verified reference segment convention. The
  ordinary intervals now map explicitly. Missing native labels remain excluded.
* **`DNG 1–12`**: the reference's provisional composite remains blocked. Its
  overlap with Hebrew `DAN` cannot be guessed without creating duplicate reverse
  candidates. Chapters **13 and 14 now map to `SUS 1:1–64` and `BEL 1:1–42`**
  in both OET profiles; this does not unblock unreviewed generic `lxx` bridges.
* **`TOB 13:6–10`**: the reviewed Greek witness has a lacuna at verses 8–10,
  and restored English witnesses use different numbering. These five native RV
  addresses have no declared mapping pending verification of a complete
  reference alignment. They are **unknown**, not declared absent. Other
  reviewed portions of Tobit 13 are available.

`SIR 20:32` and `23:28` have RV verse markers containing only editorial omission
notes. The corresponding reference chapters end at 31 and 27. These labels are
valid for native access but explicitly report `NO_REFERENCE_COUNTERPART`
when converting out of RV. There is no next-verse substitute.
`allowAbsent=True` can handle these declared absences; it cannot suppress the
unknown bridges above.

The RV stores `MA4 8:28–29` as one verse bridge and several Sirach omissions as
range markers (`11:15–16`, `16:15–16`, `19:18–19`, `22:9–10`, `26:19–27`). The
source inventory records these without assuming every stored range contains a
semantic merge. Sirach's prologue remains introductory material.

## Evidence and maintenance

[`oet-rv-mapping.json`](../BibleOrgSys/DataFiles/VersificationMappings/oet-rv-mapping.json)
bundles the actual definitions, SHA-256 hashes of all 15 inspected RV files,
the Greek boundary witnesses and WEBBE custom-VRS witness, the stored-label
inventory, the original reviewed exceptional relations, the additional version 3
ordinary ESG / SUS / BEL bridges, and unresolved reasons.
The source-file paths are portable evidence labels, not files read at runtime.
Neither the OET repository nor the local Bible resources are dependencies.

The RV DC headers attribute their base text to the public-domain World English
Bible British Edition, courtesy of eBible.org. Copenhagen Alliance data remains
attributed under CC BY-SA 4.0 in the bundled source manifest and license. The
new address review uses the same data license; no Bible text is copied into the
profile. The pinned Copenhagen snapshot and `BOSReference` version `1-draft`
remain unchanged. The actual reference has `GES 2:26`, `GES 5:71`, and
`LJE 1:72`; alternative Greek columns in sniffing rules are not interchangeable
with this reference.

Run the offline regression suite with the project's Python environment:

```sh
python -m unittest Tests.test_OETVersification Tests.test_OETDeuterocanonicalVersification
python -m BibleOrgSys.Reference.Converters.BibleVersificationMappingsConverter --check
```

Tests validate every native DC address and round-trip all 6,489 supported
RV-to-reference addresses with explicit group expansion. Independent boundary examples,
partial-group checks, exclusions, unknown-versus-absent diagnostics, and
synthetic ESFM loading tests cover alias normalization, chapter crossings and
stored verse bridges. The tests need no external text checkout. If source
numbering changes, review the affected text, update the profile version and
evidence, adjust the independent expectations, and regenerate the coverage and
sniffing reports.

## LiteralVersion PSS and ODE inventory

The `derivedTexts/auto_edited_DC_ESFM/` folder now contains `OET-LV_PSS.ESFM`
and `OET-LV_ODE.ESFM`. They need entries in the **LV source profile**, even
though the BOS book catalogue and `BOSReference` already recognise both books.
They have no corresponding RV files. `PSS` means Psalms of Solomon; `ODE`
(USFM `ODA`) means Biblical Odes, not Odes of Solomon or Psalm 151.

LV profile version 2 records these native inventories:

| Book | Chapters | Native stored labels | Mapping status |
| --- | ---: | ---: | --- |
| `PSS` | 18 | 332 | Native access supported; reference alignment unverified |
| `ODE` | 14 | 275 | Native access supported; reference alignment unverified |

The draft source is Swete, *The Old Testament in Greek*, volume III (1905),
transcribed by Open Greek and Latin / First1KGreek, Harvard College Library and
Digital Divide Data, under CC BY-SA 4.0. The bundled profile records the pinned
upstream XML commit, URLs and hashes, the two ESFM hashes, and the OET assembly
documentation/script hashes. Only address definitions and evidence are copied;
no external checkout, XML, word table or Bible text is a BOS runtime dependency.
This inventory does not certify the automatic lexical translation or source OCR.

Matching a book identity does not establish verse equivalence. Reference PSS
has 293 numbered verses, while this Swete draft has 332. ODE changes the chapter
arrangement and preserves source labels and local line ordinals. In particular:

* ODE 4 contains source songs `iva` and `ivb`, encoded as `1a`–`9a` followed
  by `9b`–`20b`. The profile declares exactly those suffixes. They distinguish
  the two source songs; they are not asserted subdivisions of reference verses.
* ODE's chapter maxima are `19,43,10,20,10,19,20,15,45,88,55,32,79,47`.
  These are address bounds, not numbers of stored entries. Missing labels are
  explicitly excluded, including `7:15` and `13:74` and the initial gaps in
  song extracts. For example, chapter 12 starts at verse label 29.
* ODE 10 retains the source order `68,71,72,69,70,73`. Native passage requests
  can preserve that order by supplying an explicit ordered list of references.
* ODE 14 has 47 local XML poetry-line ordinals, not conventional verses.
  They must not be matched positionally to the reference's 46-verse chapter.

Load these files with `versification='OET-LV'`. Native/same-system retrieval
accepts all 607 stored labels and preserves their word identifiers:

```python
lv = ESFMBible(lv_dc_folder, versification='OET-LV')
lv.preload()
first_song = lv.getMappedPassage('OET-LV', [('ODE', 4, 9, 'a')])
second_song = lv.getMappedPassage('OET-LV', [('ODE', 4, 9, 'b')])
```

Use explicit suffixes to select these songs separately. Under BOS's existing
native retrieval semantics, an unsuffixed `ODE 4:9` request includes both stored
entries, and `native_references` records the actual `9a` and `9b` labels.

Both books are explicitly restricted through `unsupportedBooks`; they have no
`identityBooks` entries. Even an apparently matching `1:1` cannot silently gain
a reference mapping. Conversion in either direction reports
`UNSUPPORTED_BOOK_MAPPING`, not `NO_REFERENCE_COUNTERPART`.
`allowAbsent=True` cannot suppress an unverified alignment. The 14 Brenton LV DC
drafts have their own version 3 review below; their definitions preserve the
LV labels and differ from the RV profile.

`Tests.test_OETLVAdditionalBooks` checks all 607 native labels, excluded gaps,
suffix validation, both blocked mapping directions, and offline ESFM fixtures
for `ODA`/`ODE` normalization, native word IDs and the reordered sequence. Run:

```sh
python -m unittest Tests.test_OETLVAdditionalBooks Tests.test_OETVersification
```

## Shared RV/LV DC passages (profile version 3)

The previous LV profile registered only the core and Swete PSS/ODE. Consequently
RV DC references could not retrieve LV DC passages even though both folders
contained the books. The LV profile now inventories all 14 shared DC files and
bundles their own reference-directed mappings. BOS's existing conversion and
passage retrieval APIs perform both legs through `BOSReference`; the profiles
have no runtime inheritance or direct RV-to-LV shortcut.

The Brenton Greek source archive is public domain, supplied by eBible.org
(`grcbrent_usfm.zip`, source files dated 2026-04-08). The LV word table retains
its Greek words and source references, making boundary checks possible despite
the automatic English glosses. Evidence records the archive hash, all 14 ESFM
hashes, assembly script and manifest hashes, reference witness hashes and
reviewed atomic groups. Only addresses and evidence are bundled. Neither OET,
eBible, the word table nor local Greek resources are runtime/test dependencies.
Copenhagen data remains credited under CC BY-SA 4.0 in the source manifest.

These examples are complete passages. Requesting only part of an atomic group
returns `PARTIAL` unless the caller explicitly enables expansion.

| RV passage | LV passage | Reason |
| --- | --- | --- |
| `BAR 6:1` | `BAR 6:1–2` | Letter heading and first sentence are separate LV entries |
| `BAR 4:17–18` | `BAR 4:17` | Different prayer divisions |
| `SIR 30:25` | `SIR 33:12` | Cheerful-heart saying is transposed |
| `SIR 31:1` | `SIR 34:1` | Riches section is in a different LV chapter |
| `SIR 33:16–18; 36:11` | `SIR 30:25–26; 33:11; 36:16` | LV 36:16 joins clauses from two reference chapters |
| `SIR 6:1–2` | whole `SIR 6:2` (`2a` and `2b`) | Both Greek entries must be retrieved |
| `SIR 7:16–17` | whole `SIR 7:16–17` | Wrath/punishment clauses are attached differently |
| `SIR 30:11–13` | whole `SIR 30:11–13` | LV 13a/b contain clauses numbered 11/12 in RV |
| `MA4 8:27–29` | `MA4 8:27` | Includes the text in RV's stored 28–29 bridge |
| `MA4 10:3–4` | whole `MA4 10:3` (`3` and `3a`) | Lettered entry is not a missing verse |
| `MA4 11:6–8` | whole `MA4 11:6` (`6`, `6a`, `6b`) | Three stored speech clauses |
| `TOB 4:7–18` | whole `TOB 4:7` | Base 7 plus eleven lettered entries |
| `TOB 10:7` | `TOB 10:7–8` | Departure request is a separate LV verse |
| `TOB 10:12` | `TOB 10:13` | Numbering after that split |
| `DNG 13:64` | `DNG 13:64` | Explicit bridge through reference SUS 1:64 |

Sirach's chapter changes are not a single offset: LV 31 corresponds to reference
34; LV 32 to reference 35; LV 34 to reference 31; LV 35 to reference 32.
Other sections cross the LV 30/33/36 boundaries. The short second clause of
LV 36:16 must not cause its first clause to disappear from a mapped passage.
Several equal-size groups also need expansion because the internal clause
boundary differs. A positional zip would lose text from one side of a request.

```python
lv = ESFMBible(lv_dc_folder, versification='OET-LV')
lv.preload()
passage = lv.getMappedPassage('OET-RV', [('SIR', 6, 1)], expandGroups=True)
assert passage.native_references == (
    ('SIR', '6', '2', 'a'), ('SIR', '6', '2', 'b'))
```

An unsuffixed LV address means the complete stored verse aggregate, including
all its lettered entries. `native_references` reports the exact entries fetched,
and their word identifiers are unchanged. Suffixes are declared precisely for
native access; independent cross-system requests for individual suffixes remain
unsupported unless explicitly mapped. A whole aggregate is never silently
replaced by its first stored line. Set `expandGroups=True` when displaying the
whole corresponding passage, and display the expanded source range to readers.

The source inventories and mapping regression tests cover all 14 shared books.
The 2026-10-29 real-file retrieval audit also checked every supported numbered
RV request: **5,511 requests loaded LV text successfully**, and every returned
native label existed in the LV ESFM inventory. Offline fixtures verify lettered
entries, split/merge text, native word IDs, aliases, and chapter transpositions.

Remaining gaps are intentional and visible:

* RV `LES` (2 Esdras) has no LV source file. The LV profile does not claim one.
* The unresolved Esther additions, Daniel 1–12 and Tobit 13:6–10 are listed
  above. Counts and apparent RV/LV agreement cannot settle a missing reference
  convention. They return `NO_MAPPING`, not an invented identity.
* Some RV Sirach markers have no native LV entry, e.g. `1:5`, `11:15–16`,
  `22:7–8`, and `26:19–27`. They remain unsupported instead of selecting an
  adjacent verse. `SIR 20:32` and `23:28` retain their previously reviewed
  `NO_REFERENCE_COUNTERPART` diagnostics.
* PSS and ODE retain their separately documented Swete restrictions and have no
  RV source files. `allowAbsent=True` does not suppress unverified alignments.

To reproduce the offline checks and generated reports:

```sh
python -m unittest Tests.test_OETLVDcMappings Tests.test_OETVersification \
    Tests.test_OETDeuterocanonicalVersification Tests.test_OETLVAdditionalBooks
python -m BibleOrgSys.Reference.Converters.BibleVersificationMappingsConverter --check
```

When source numbering changes, review the affected text, update the relevant
profile and its evidence/version, update independent boundary expectations, and
regenerate coverage reports. Never rebuild the LV profile by copying RV counts.


## Latin Laodiceans (profile version 4, 2026-10-30)

Both OET profiles now include LAO: one chapter, twenty verses. The RV inventory
is 82 books and the LV inventory 83. Earlier DC restrictions remain unchanged.
The RV adapts M. R. James (1924); the LV uses Lightfoot's Latin (1875). These
are the actual OET files, not a generic Vulgate profile inferred from counts.

The twenty passage boundaries were compared against the OET files, Lightfoot,
James, and the numbered English witness used by BOS's existing LAO navigation
convention. Each OET verse has an explicit individual mapping to reference
LAO 1:1–20, giving bidirectional RV/LV/English navigation. In particular:

- Verse 15 contains the complete list of qualities and the instruction to act.
- Verse 16 contains the instruction to retain what was heard and received.
- Verse 17 contains the promise of peace. The OET LV importer explicitly splits
  this clause from Lightfoot's printed verse 16; its source references are 16a/16b.
- Verses 18–20 contain the greeting, grace blessing, and reciprocal reading.

Wycliffe-Zefania still requires its reviewed atomic 15–16 group when compared
with either OET version. The shared count of twenty is not evidence that other
Latin witnesses have the same divisions: no holy-kiss greeting is substituted
for OET 17. Word alignment and textual identity are outside this address review.

Each profile's `evidence.laodiceansReview` records the source hashes, URLs,
boundaries, and limitations. Tests in `Tests/test_OETLaodiceans.py` verify every
address, reverse mapping, invalid boundary, and the Wycliffe grouping offline.


## Psalm 151 title (RV profile version 5, 2026-12-08)

The RV `PS2` file has a `\d` title before verse 1, so `OET-RV` now declares
`PS2 1:0`, matching the LXX-derived BOS reference title. Plain-text exports
therefore keep the title at its own address instead of dropping it. The LV has
no `PS2` file and its profile is unchanged.
