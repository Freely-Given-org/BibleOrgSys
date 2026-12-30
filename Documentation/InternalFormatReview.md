# What the BOS internal format loses, and how to extend it

Review done 29-12-2026 against BOS 0.16.5 and the 55 public Bible Drop Box (BDB) demos.
The sections below describe BOS 0.16.5 as reviewed. Most of [section A](#a-fix-now-no-redesign) has been fixed since then (see [Progress](#progress)). So has F, along with version numbers in saved files, the first two parts of B ([step 3](#step-3-words-attributes-and-strongs-numbers-29-12-2026) and [step 4](#step-4-links-to-original-language-words-29-12-2026)), most of D ([step 5](#step-5-esfm-words-word-tables-and-added-words-29-12-2026)), and the other word stores ([step 6](#step-6-the-other-word-stores-29-12-2026)), and most of C, and E ([step 7](#step-7-notes-references-speakers-pictures-and-metadata-29-12-2026)).

## Progress

### Fixed 29-12-2026

| Item | Now |
|---|---|
| A1 | USX `<periph>` contents, `\ef`, `\efe` and `\ex` notes, and theWord web links are loaded |
| A2 | `\va`, `\ca`, `\cat`, `\ref` targets, spanned-cell suffixes and `//` no longer get into the clean text. Text exports that show alternate verse numbers put them in brackets |
| A3 | OSIS metadata comes from the work named in `osisIDWork`. The other works are in `suppliedMetadata['OSISOtherWorks']` |
| A4 | WLC word IDs are kept as `x-id`, and words in readings keep their attributes |
| A5 | `pubnumber`, `altnumber`, `<ref loc>`, `osisRef` (in the text), `tgt`, note `category`, figure attributes, `rmac` and Robinson morphology are converted to USFM 3 markers and attributes |
| A6 | Sword words are `\w` with attributes. Strong's numbers with no text of their own are still `\str` |
| A7 | USFM3, ESFM and USX exports logged a warning that alignments were left out, until step 4 added them |
| `\vp` | The HTML5, BibleDoor, plain text, ODF and PhotoBible exports show published verse numbers again. In these and in the EPUB, Markdown and TeX exports, a number at the start of a verse replaces the verse number, and one in the middle is shown in brackets (except in PhotoBible) |
| D | `toEPUB` removes all of `¦25551+25552`, and DC word tables are found |

The regression tests are in [test_PreservedInformation.py](../Tests/test_PreservedInformation.py) and [test_PublishedVerseNumbers.py](../Tests/test_PublishedVerseNumbers.py).

### Step 2: what isn't kept (29-12-2026)

- **Importers.** They count what they can't store, for each book and for the file header. The counts are in the check results under `Loading`, which the BDB results page already knows how to show. `getNotKeptSummary()` gives one line, e.g., *Not kept: 418,537 lemmas, 2,032 targets of references*. See [NotKept.py](../BibleOrgSys/Internals/NotKept.py).
- **Exporters.** The check results also have a line for each export that can't keep everything, under `Exporting`, e.g., *USFM2: 12 glosses, 3 links*. `getExportNotKeptSummary('toUSFM2')` gives one of them. See [ExportNotKept.py](../BibleOrgSys/Internals/ExportNotKept.py), which has a table of 62 kinds of information and the exports that lose them. The table was measured from real exports, and [test_ExportNotKept.py](../Tests/test_ExportNotKept.py) measures it again, so it fails if an exporter changes. ODF and PhotoBible aren't in the table, because they need other programs.
- **Saved files.** Pickled Bibles now have a version number, and so can their Rust parts. Older files still load, and files from a later format give a clear error.

Measuring the exports also found some faults. These have been fixed:

- `\cp` published chapter numbers were lost by most exports, because loading only kept the number to display. The line is now kept, and USFM2, USFM3, ESFM, USX, USFX, OSIS, plain text and Markdown exports all have the number. OSIS files are read the same way, i.e., from the `n` attribute of `<chapter>`. HTML5 verse links use the real chapter number again.
- `\ts\*` in the middle of a verse split the verse, so VPL and Drupal lost the rest of it. Self-closed milestones can now be anywhere in a line.
- `toMyBible` failed on OSIS Bibles with a work called `Strong` in the header, e.g., the WLC (since 0.17.0).
- In `\w one\w* \w two|strong="…"\w*`, the attributes were attached to both words.

These haven't been fixed:

- Text from `\esb` sidebars is joined to the verse before it in the plain text, VPL, Drupal and SwordSearcher exports.
- `\ts\*` translation section markers at the start of a line are removed when USFM is loaded.

### Step 3: words, attributes and Strong's numbers (29-12-2026)

`book.getWords()`, `getWords( C )` and `getWords( C, V )` return the words that have attributes. Each one has its text, its place in the clean text, its reference, and its source ID, lemma, gloss, morphology (with its scheme) and Strong's numbers. `attributes` has everything exactly as it was in the source.

```python
for word in bible.books['RUT'].getWords( 1, 1 ):
    print( word.text, word.span, word.lemma, word.strongsNumbers, word.morphologyScheme, word.sourceID )
```

- **Strong's numbers can be compared.** `c/1254 a`, `c:H1254a`, `c,1254 a` and `H9002/H1254A` all give the same `StrongsNumber`. `isSameNumber()` ignores the letters. Numbers without a language get it from the testament, so the WLC's numbers are now in the theWord, MySword and MyBible exports, and OSIS exports have the `H`.
- **Words in footnotes are included**, e.g., the 966 words of the readings in the UHB notes. Their attributes used to be only in the original text.
- **Nothing has to be saved or converted.** The words are worked out from the entries the first time that they're asked for (0.9 seconds or less for the whole UHB, including checking every word), so saved files haven't changed.
- **Places are checked, not guessed.** If a word can't be placed exactly, `span` is None. In all of the UHB, UGNT and ULT, and WLC Genesis, Jeremiah and Ruth (1.28 million words), every word was placed, and all were in the right place.

The code is in [annotations.rs](../Rust/bos-internals/src/annotations.rs) and [strongs.rs](../Rust/bos-internals/src/strongs.rs), with tests in [test_Words.py](../Tests/test_Words.py).

What's different from the design in B, or not done yet:

- The existing `ww` extras are still there, and the words are made from them, rather than the other way around. So there's no memory saving yet. That can come once the exporters use the new layer (step 6).
- Only words from `\w` fields were included. Step 5 added ESFM word numbers, and step 6 added bare Strong's numbers and morpheme parts.

### Step 4: links to original language words (29-12-2026)

`book.getWordLinks()`, `getWordLinks( C )` and `getWordLinks( C, V )` return the unfoldingWord alignments. Each link has the `words` from step 3 and the `sourceWords` they translate. Any number of words can be linked to any number of source words, and they can be separated, like *sent* and *away* in *sent him away*.

```python
for link in bible.books['RUT'].getWordLinks( 1, 1 ):
    print( [word.text for word in link.words], [(source.text, source.lemma, source.strongsNumbers) for source in link.sourceWords] )
```

- **The alignments are exported again**, in USFM3, ESFM, USX, Pickled Bibles, BOS JSON and the fast `.BOSBible` format. The ESFM and USX loaders read them too.
- **Tested on whole Bibles.** ULT, UST, HI-IRV and TA-IRV were exported and loaded again in all six formats, and all 1,226,568 links were the same (1,524,636 `\zaln-s` markers, because nested ones make a single link). ULT Ruth has the same 1,248. In USFM3, the order of all the milestones and words was also the same as in the source, except in UST 2 Samuel 23:8, where one alignment starts in the middle of another. BOS treats that as a single link.
- **The wrong words are never linked.** Each link has a check of its words. If they can't be found, the link is left out and an export logs an error. That didn't happen in any of these Bibles.
- **Saved files still work both ways.** Earlier versions of BOS can load the new files, but without the links.
- Loading the first eight books of the ULT takes 9% longer and 11% more memory. Aligned USFM3 exports are nearly three times as big.

The code is in [word_links.rs](../Rust/bos-internals/src/word_links.rs), with tests in [test_WordLinks.py](../Tests/test_WordLinks.py).

The round trips also found some faults. These have been fixed:

- If a long verse was all in one line (which BOS exports always do), the USFM loader ignored any alignments after about the 49th.
- In the ULT and UST, if a verse had more closing braces than opening ones, the extra `\add` went in front of the verse number, e.g., `\v \add 37` in ULT Jeremiah 48:37.
- `PickledBible.loadBooks()` didn't load Bibles with only one or two books.
- Words couldn't be placed if there was an empty character field at the start of the line (36 words in HI-IRV Luke 12:33, and 30 in Matthew).

What's different from the design in B, or not done yet:

- Links don't have a type, status or confidence. (Step 5 added their origin.)
- Source words aren't looked up in the UHB or UGNT yet. They do have the word and its occurrence number, which is enough to find it.
- `book.uWalignments` was still there until step 6.

### Step 5: ESFM words, word tables and added words (29-12-2026)

ESFM word numbers now give the same kind of words and links as `\w` fields and unfoldingWord alignments. `getCleanText()` doesn't have the `¦N` any more (since 0.24.0), either for entries or for notes. Programs that need the numbers in the text should use `getTextWithWordNumbers()`.

```python
book = bible.books['GEN']
for link in book.getWordLinks( 4, 16 ): # e.g., Nod¦1621+1623
    print( [word.text for word in link.words], [(source.text, source.lemma, source.strongsNumbers, source.tags) for source in link.sourceWords] )
for span in book.getSpans( 12, 5 ): # e.g., \add !(Canaan)\add*
    print( span.kind, span.subtype, span.isUncertain, span.text )
```

- **Words:** `getWords()` includes the words with numbers. Each one has `tableRows` (e.g., `[1621,1623]`) and `joiner` (the `_`, `=` or `÷` that joins it to the next word in the OET-LV).
- **Links:** each different number (or list of numbers) makes one link, with all the words in the book that have it. `link.origin` is `wordTable`, or `alignment` for unfoldingWord.
- **Source words** have the same fields as in step 4, plus `gloss`, `role`, `tags` (people, places, events, years, etc.), `sourceID` (the OSHB ID) and `morphemes`. These come from the word table's columns, which are recognised by name. The Hebrew morphemes also use the morpheme and lemma tables if they're in the same folder.
- **Word tables aren't loaded** until something is needed from one. Then all Bibles share the same copy. `bible.getWordTable( filename )` also gives direct access. If the file isn't there, only the row numbers are known.
- **Spans:** `getSpans()` returns the `\add` fields with why each one was added, and the lines that are marked as parallel to the one before. For other formats it returns the `\add` fields without a subtype.
- **Only ESFM exports have the codes now** (and BOS's own formats). USFM, USX, Scripture Burrito, plain text, HTML, OSIS and all the others used to have `in¦123781 the¦123781 time¦123781` and `!(Israel)` in them. (EPUB already left the numbers out.) They also leave out the `\rem ESFM` and `\rem WORDTABLE` lines, and alternative headings like `\zalts1` (which are loaded like remarks). The export report counts what was left out.

Tested on the whole OET:

| | Readers' Version | Literal Version |
|---|---:|---:|
| Word numbers (all found) | 476,786 | 1,031,768 |
| Links | 338,656 | 566,958 |
| `\add` fields | 71,372 | 33,256 |

- Every number leads to a row for the right book.
- ESFM → BOS → ESFM gives the same files, except for a byte order mark at the start and `\mi` written as `\mi1` (32 lines in five books of the Readers' Version). `toESFM` now keeps the source's `\usfm` version number.
- WLC Ruth joins to the OET OT word table through the OSHB IDs. 1,294 of its 1,306 words match, and they all have the same text, Strong's number, prefixes and morphology code. The other 12 seem to be marginal (qere) readings, which are only notes in the word table.
- Exports from sources that aren't ESFM haven't changed.

The code is in [esfm.rs](../Rust/bos-internals/src/esfm.rs), [word_tables.rs](../Rust/bos-internals/src/word_tables.rs) and [annotations.rs](../Rust/bos-internals/src/annotations.rs), with tests in [test_ESFMWords.py](../Tests/test_ESFMWords.py).

What's different from the design in D, or not done yet:

- People and events don't have their own spans, because `source.tags` already leads to them from any linked word.
- The codes only mean something if the file has a `\rem ESFM` line, because `*` or `+` could be ordinary text in USFM.
- `\add` fields inside footnotes aren't in `getSpans()`.
- The `Nesting` column is only in `source.attributes`.
- `WORKDATA` and `FILEDATA` files still aren't loaded, and the disabled `=P…` and `=SH…` tags haven't been removed.
- Links don't have a status or confidence. The word tables have columns for that (`Probability`, `GlossStatus`), which are in `source.attributes`.
- The clean text still has the characters that say why words were added (e.g., `≈`), and the ones at the start of parallel lines. Only the word numbers have gone.

### Step 6: the other word stores (29-12-2026)

`getWords()`, `getWordLinks()` and `getSpans()` now cover every format that has information about words. There aren't any new functions to learn, only more in the results:

| Source | Now |
|---|---|
| MyBible, and Sword or Pierce numbers without a word (`\str`) | The number belongs to the word just before it. If there isn't one (e.g., an untranslated article), the word's `text` is empty |
| WLC and UHB variant readings | `word.reading` is `ketiv` or `qere`. The WLC marks them itself. In the UHB they come from notes that start with `Q` or `K` |
| WLC and UHB section letters | `getSpans()` returns them as `section`, with the subtype `open` (פ), `closed` (ס) or `invertedNun` (׆) |
| WLC, UHB, STEP and unfoldingWord morphemes | `word.morphemes` (or `sourceWord.morphemes`) has the text, Strong's number, morphology and gloss of each part, but only if there's more than one |
| Enhanced Resources (Paratext) | `word.targetIDs` has the IDs of the original language words, and the lexical, image and other links are in `word.attributes`. `getWordLinks()` returns links with the origin `wordID` |

The old stores:

- **`book.uWalignments` has gone.** `book.getUWalignments()` makes the same kind of list from the links, and the alignment analysis uses it. The old code stopped with an error in 10 of the 18 groups of books that I tried from ULT, UST and HI-IRV. The new code did every book. The other differences are corrections to the old list: some phrases included the word before, and some alignments had the previous verse's number. Phrases also don't include the punctuation after them now, so the analysis no longer counts *God* and *God,* separately.
- **`book.enhancedWordGroups` is worked out from the words**, so scripts that use it still work. It no longer has `xmlPath`, or words whose links are all empty (about 30 to 40 words each in the KJV+, NIV84+ and NRS89+).
- **`ww` and `str` extras are still in the entries**, because that's how the words are saved. Only `getWords()` needs to read them now.
- **Enhanced Resource links are saved** in Pickled Bibles and the fast format. They're also in BCV, Pseudo-USFM and ESFM exports, but not in USFM, USX or any other export, because they mean nothing without Paratext's word tables.

Tested on real files:

| | Words | Found |
|---|---:|---|
| WLC | 306,785 | 1,258 ketiv, 1,278 qere, 1,981 closed and 1,181 open sections, 146,751 words with morphemes |
| UHB | 306,482 | 938 ketiv, 943 qere, 1,981 closed and 1,181 open sections, 145,944 words with morphemes |
| Nine Enhanced Resources | 3.6 million | 2.8 million links. Apart from the empty links above, and the nested groups below, they're the same as in the old store |

- Exports of the UHB, ULT Ruth, a USX Bible and the OET-RV haven't changed. WLC exports have `x-wType="x-qere"` on the qere words, like the `x-ketiv` that the source has.
- All 1,226,568 unfoldingWord links are still the same after exporting and loading again.
- The whole ESV16UK+ takes 3.9 seconds to load instead of 2.7, but uses 236 MB instead of 402 MB.

This also found some faults, which have been fixed:

- In USX, a verse number inside a character field was dropped, along with any unlinked words straight after it, so that verse was joined to the one before. In the BSB+, 859 verses and 86 words were lost this way, all in the words of Jesus. (There was an *Unprocessed verse subelement* error in the log.)
- In Enhanced Resources, some words have one group of links inside another (e.g., 383 in the RSV52+). They were loaded as `\w \w In\w*\w*`. Now it's one word with all of the links.

The code is in [companion_links.rs](../Rust/bos-internals/src/companion_links.rs), [annotations.rs](../Rust/bos-internals/src/annotations.rs) and [EnhancedUSX.py](../BibleOrgSys/Formats/EnhancedUSX.py), with tests in [test_Words.py](../Tests/test_Words.py) and [test_EnhancedLinks.py](../Tests/test_EnhancedLinks.py).

Not done:

- The UHB doesn't say exactly which words a note is about, so BOS takes the words before the note that have no vowels. The numbers of ketiv and qere words match in 831 of the 843 verses. Most of the others really are different (e.g., Ruth 3:12, where two words are read as one), but where the note has a whole phrase, only part of the ketiv might be marked (e.g., 2 Samuel 19:40).
- STEP's ketiv readings are still only text in footnotes, and its edition differences in spelling and word order aren't kept.
- The source words of Enhanced Resources only have an ID. BOS doesn't load the word tables from `BHS` and `GNT`.

### Step 7: notes, references, speakers, pictures and metadata (29-12-2026)

**Formatting, notes and references (C).** `getNotes()` is new, and `getSpans()` has four more kinds:

```python
for note in book.getNotes( 1, 1 ): # A chapter and verse are optional
    print( note.marker, note.caller, note.origin, note.text ) # f + 1:1 truth: See Gen 1:2 or fact.
    print( note.parts ) # [('fk', 'truth:'), ('ft', 'See'), ('xt', 'Gen 1:2'), …]
    print( [reference.targetRange for reference in note.references] )
for speech in book.getSpans( kind='speech' ):
    print( speech.C, speech.V, speech.who, speech.text ) # 1 1 Pilate “What is truth?”
```

- **Notes** have their marker, caller, category, origin reference and parts, along with their place in the clean text. Study notes (`\ef`, `\efe` and `\ex`) keep their own markers. The clean text of a note (`getCleanText()`) only keeps the `\fr` or `\xo` in front of the origin reference.
- **`reference`** is text with a target, from `\ref`, `\xt …|…` or `\jmp`, including inside notes. `targetRange` gives the first and last verses, e.g., `(('MIC','6','8'), ('MIC','6','9'))`.
- **`link`** is a `\jmp` to anything else, e.g., a web page.
- **`speech`** has the speaker's name from `\qt-s`, and can go on for several lines. `\wj` gives the subtype `wordsOfJesus`, with each line separate.
- **`picture`** has the place, caption and details of each `\fig`, with the USFM 3 names for both styles.
- **OSIS files** now keep the targets of references inside notes when they're loaded, and OSIS exports write all the targets. For example, the export of Jonah from the Russian CARS Bible went from no `osisRef` targets to 63.

**Metadata (E).** `bible.getMetadata()` returns the same record for every format. It has names, abbreviations, descriptions, versions, languages, script, direction, versification, rights, licences, contributors with roles, dates, identifiers and source works. See [BibleMetadata.py](../BibleOrgSys/Internals/BibleMetadata.py).

```python
metadata = bible.getMetadata()
print( metadata.name, metadata.languageCode, metadata.scriptDirection ) # The best values
print( metadata.getContributors( 'translator' ) )
print( metadata.contributors[0].origin ) # e.g., OSIS: contributor
```

- Each value has its origin. Information that the user supplied in a separate file comes first.
- `suppliedMetadata`, `settingsDict` and `getSetting()` work as before.
- OSIS headers are now kept in full, in `suppliedMetadata['OSISHeader']`. Before, only the last contributor, date, etc. was kept, without its role.
- DBL system IDs are now kept.
- The `manifest.yaml` file beside unfoldingWord USFM files is used, e.g., the ULT's contributors, licence and source texts.
- If the source doesn't give the script direction, it's worked out from the text.

Tested on real files:

| | References with targets | Notes |
|---|---:|---:|
| Russian CARS Bible (OSIS) | 36,671 | 19,981 |
| Tagalog 1978 Bible (OSIS) | 30,147 | 27,577 |
| Kapingamarangi USX (Mark and Ruth) | 374 | 117 |

- Finding all of the references and notes in a whole Bible takes less than 0.2 seconds.
- Exports of UHB, ULT, OET-RV and USX samples haven't changed, except for the extra targets in OSIS. The OSIS samples I exported are still valid.
- I looked at the metadata records from 16 real files in 15 formats.

Not done:

- `\xt` references without a target (e.g., `\xt Gen 1:2`) stay as the text of the note. Reading them needs the book names of that language.
- `\sp` lines aren't speeches, because USFM doesn't say where the speech ends.
- `<q who>` for speakers other than Jesus isn't loaded. In the OSIS files here, the only other value is `unknown`.
- `\ts` and `\s5` markers are still removed on loading, and are counted as not kept.
- Comments that cover more than one chapter (e-Sword commentaries), theWord variants, `<sync>` and Scripture Burrito audio aren't loaded.
- The people in Paratext's project user list aren't in the metadata record, because that list is about permissions, not credit.
- No export uses the new metadata record yet.

### Still to do from A and D

- Exports that need the ordinary verse number for references (e.g., VPL, Accordance, Zefania and Drupal) leave out `\vp` published verse numbers.
- Exports other than USFM, ESFM, USX3 and OSIS drop the reference targets, and the OSIS export doesn't write `x-morph`.
- `livenESFMWordLinks` links only to the first of several word numbers. That's what the ESFM spec says to do for a single hyperlink, so there's nothing to fix. Use `getWordLinks()` to get all of them.
- `\va` and `\ca` stay in the text, rather than becoming extras.

### Decisions made

1. `getCleanText()` loses `¦N`, after the OET scripts have moved to a new accessor. (Both are done. The scripts use `getTextWithWordNumbers()`.)
2. The word is the basic unit, with optional morpheme parts.
3. Word tables are loaded only when something asks for a linked word.

### Strong's numbers in exports (29-12-2026)

Exporters now put Strong's numbers onto the words when BOS gets them from an ESFM word table, unfoldingWord alignments, or bare `\str` numbers. Before that, only numbers already in `\w` attributes were exported as attributes.
Consecutive words from the same source word share one field, e.g., `\w in the days of|strong="H3117"\w*`. Numbers in notes aren't handled yet.
The code is in [ExportStrongs.py](../BibleOrgSys/Internals/ExportStrongs.py), with tests in [test_ExportStrongs.py](../Tests/test_ExportStrongs.py).

## Summary

1. **BOS keeps text and USFM formatting well. It keeps information *about words* poorly.** There's no way to say "these characters are word 17, and it links to these source words". So at least five separate stores have grown up, none of which knows about the others.
2. **The biggest loss in the demos is alignment.** The unfoldingWord-style demos contain 1,524,535 `\zaln-s` alignments. BOS reads them into a side list, and none appear in the USFM3, ESFM or USX exports.
3. **Yes, much more of ESFM can be internalised.** Word numbers, word tables and typed `\add` spans all map onto structures that other formats need too. The OET is the best test case, but the design shouldn't be ESFM-specific.
4. **Main recommendation:** add a *stand-off annotation layer* beside the existing entries, i.e., typed spans, words with IDs, and link groups. Leave `InternalBibleEntry` as it is.
5. Some of the losses are ordinary bugs that can be fixed now, without any redesign (see [Fix now](#a-fix-now-no-redesign)).

How to read the evidence:

- **Confirmed**: I loaded a demo or a small test file, or looked in the published demo exports.
- **Code**: read in the importer, but not run.

## How BOS stores things now

Each line is an `InternalBibleEntry` ([entry.rs](../Rust/bos-internals/src/entry.rs)) with a marker, the original text, the adjusted text (notes removed), the clean text, and *extras*. An `InternalBibleExtra` is a type, one character index, and two strings.

That gives four structural limits:

| Limit | Effect |
|---|---|
| An extra has a position but no length | A Strong's number or a semantic tag can't say which words it covers |
| Attributes are an unparsed string, e.g., `word\|lemma="…" strong="…"` | Every user has to parse it again |
| There are only eight extra types: `fn en xr fig str sem ww vp` | Links, alignments, variants, media and speakers have nowhere to go |
| Words have no identity | Nothing outside the line can point to a word |

It's also expensive. In UHB Genesis the adjusted text is 0.39 MB, but the `ww` strings are 1.49 MB, stored twice (`note_text` and `clean_note_text`), and are in `original_text` as well. Only 10,850 of the 20,612 strings are distinct.

### The five word stores

(This is how it was in 0.16.5. See [step 6](#step-6-the-other-word-stores-29-12-2026).)

| Store | Used for | Problem |
|---|---|---|
| `ww` extras | USFM/USX/USFX `\w`, OSIS, STEP, theWord, Zefania | Strings only |
| `str` extras | Sword modules, MyBible | A point, not a word |
| `book.uWalignments` | `\zaln-s` | List of (C, V, string, string). Not connected to the text, and never exported |
| Inline `¦N` plus raw TSV rows | ESFM | Left in all three text levels, including clean text |
| `book.enhancedWordGroups` | Enhanced USX | Its docstring says text offsets are deliberately not inferred |

### One Strong's number, many spellings

| Source | How it's stored |
|---|---|
| WLC (OSIS) | `c/1961`, `1121 a`, `m/1035+` |
| UHB | `c:H7925`, `H3837a` |
| OET word table | `c,1254 a` |
| STEP | `H7225` plus `x-dstrong="H9003/H7225G"` |
| OET-RV (USFM) | `G2532` |

These don't compare as equal. `getStrongsNumbers` returns an empty prefix for the WLC ones, and drops the letter suffixes (`H3837a` → H3837).

## What gets lost

### Seen in the demos

| Demo | Lost or wrong | Status |
|---|---|---|
| ULT, UST, HI-IRV, TA-IRV | All 1,524,535 alignments (`x-strong`, `x-lemma`, `x-morph`, `x-content`). The leftover `x-occurrence` attributes are exported 2.7 million times, though they mean little without the alignments | Confirmed |
| UHB | 2,039 `\va` numbers leak into the clean text. The verse-per-line export has `GEN 32:1 ¶ 2 וְיַעֲקֹב…`, where the `2` is the Hebrew verse number | Confirmed |
| WLC | All 306,785 OSHB word IDs (`id="01xeN"`). They're the same IDs as `OSHBid` in the OET morpheme table, so this drops a ready-made link between the two | Confirmed |
| WLC | Lemma and morphology of qere words (1,260 variant notes). Ketiv/qere becomes an ordinary footnote | Confirmed |
| WLC | Segment types: the characters are kept, but not that 1,981 samekhs and 1,181 pes are paragraph divisions | Confirmed |
| WLC | Metadata is wrong, not just missing. The header describes five works, and `parse_header` in [osis.rs](../Rust/bos-internals/src/osis.rs) merges them with the last one winning. So the publisher becomes "Hunt & Eaton" (from the Strong's dictionary) and one contributor remains out of dozens | Confirmed |
| OET-RV, OET-LV | They're submitted as USFM that was exported "with some loss of features". They still name a word table that isn't in the zip | Confirmed |
| DBY, GLW, UHB | Words inside footnotes lose their Strong's numbers and lemmas (2,870 words in DBY and GLW alone). They're only left in `original_text` | Confirmed |

### USFM and USX

Some of these are already in [USFM3Compliance.md](USFM3Compliance.md).

| Feature | What happens | Status |
|---|---|---|
| `\ef`, `\ex` study notes | Not extracted, so the whole note appears in the verse text | Confirmed |
| `\cat` | The category appears as clean text | Confirmed |
| `\tc1-2`, `\thc2-3` | Leaves `-2` or `-3` in the clean text | Confirmed |
| `//` | Stays in the clean text | Confirmed |
| Note text | Clean note text still contains `\fr`, `\fq`, `\xo` | Confirmed |
| USX `<ref loc>` | The text is kept, but the target is dropped | Confirmed |
| USX `pubnumber`, `altnumber` | Dropped | Confirmed |
| USX note `category`, figure `alt` and `link-href`, table `vid`, `x-…` attributes | Dropped | Confirmed |
| USX `<periph>` | The whole division is dropped, *including its text* | Confirmed |
| USX table cell `align`; formatting inside a cell | Dropped, but `align` only repeats what `\tcr` says; may be put in the wrong place | Code |
| USFX `<ref tgt>` | Dropped | Code |

### Other formats

| Format | Lost | Status |
|---|---|---|
| Sword modules | The word that a Strong's number belongs to; Robinson morphology; Greek lemma; gloss, source position and ketiv/qere type. All titles become `\s1` | Code |
| OSIS | `<reference osisRef>` targets, `<q who>` for everyone but Jesus, note IDs, `<abbr expansion>`. `hi super` becomes `\ord` | Code |
| theWord, MySword, e-Sword Bibles | Second variants (`<V2…>`), alternatives (`<AF>`, `<AU>`), lemmas (`<l=…>`), media links, and web links *including their text* | Code |
| Zefania, Haggai | `rmac` (Greek morphology) in `<gr>`. Zefania exports only the first of several Strong's numbers | Code |
| STEP | Kept well as `\w` attributes, but edition differences in spelling and word order aren't | Code |
| Commentaries (e-Sword, Tyndale notes) | A comment on a range that crosses chapters is kept only at its first verse | Code |
| LEB | `<cite title>` reference targets | Code |
| Scripture Burrito | Metadata is kept in full, but audio, alignment and versification files aren't loaded | Code |
| ESFM | See [below](#esfm-in-particular) | Confirmed |

I only skimmed the LEB, STEP, Tyndale, e-Sword commentary and Scripture Burrito importers, and didn't check the metadata handling of DBL and Paratext 8, or the uW notes, OBS, YET, Online Bible, Accordance, EasyWorship and VerseView importers.

## Recommendations

### A. Fix now (no redesign)

In priority order:

1. **Stop dropping or misplacing text.** Load USX `<periph>` contents, extract `\ef` and `\ex` like `\f` and `\x`, and keep theWord's link text.
2. **Clean the clean text.** Remove `\va…\va*`, `\ca`, `\cat…\cat*`, spanned-cell suffixes and `//`. The line to change is `MARKER_RE` in [processing.rs](../Rust/bos-internals/src/processing.rs). `\va` and `\ca` should become extras like `vp`.
3. **Fix OSIS metadata.** Choose the work that the `osisText` names in `osisIDWork`, and keep the others separately.
4. **Keep the WLC word IDs** as `x-id` on `\w`, in both the Rust and Python parsers. Give words in readings their attributes too.
5. **Convert, rather than drop, what USFM 3 can already hold:**
   - `pubnumber` → `\vp`, `altnumber` → `\ca` or `\va`
   - `<ref loc>`, `osisRef`, `tgt` → `\ref text|loc\ref*`
   - note `category` → `\cat`
   - figures in USFM 3 style, with `alt`
   - `rmac` and Robinson morphology → `x-morph`
6. **Write Sword words as `\w` with attributes**, not as a bare `\str`. The word boundaries are in the module already.
7. **Export the alignments.** Until B is done, at least say in the BDB results that they were left out.

### B. Add an annotation layer

Put a new object on each book, beside the entry list. Existing entries, extras and exporters keep working, so formats can move across one at a time.

```text
BookAnnotations
  words : [Word]      id, entry number, start, end, attributes#
  spans : [Span]      kind, entry number, start, end, attributes#
  ranges: [Range]     kind, first word or verse, last word or verse, attributes#
  links : [LinkGroup] target word ids, source word keys, type, status, confidence, origin

Bible
  wordResources       word tables and lexicons, shared by all books
  attributes          each distinct attribute set stored once; # above is an index to it
```

Design choices I'd make:

- **Offsets are characters in the clean text.** Adjusted text still has markers in it, so its offsets move when the formatting changes.
- **Link groups join word IDs, not text.** That handles many-to-many, discontiguous (`is_sending_ him _forth`) and cross-verse links in one structure. The current `uWalignments` has to join separated words with ` & `.
- **A source word key is (resource, ID)**, e.g., (`OSHB`, `01xeN`), (`OET-LV_NT_word_table.tsv`, 21767), or for unfoldingWord (`UHB RUT 1:1`, word, occurrence). Resolve it only when asked, since the source text may not be loaded.
- **Link groups carry status and origin** (human, automatic, imported). Automatic links shouldn't look the same as checked ones.
- **Word attributes are typed fields** for lemma, Strong's, morphology (with its scheme, e.g., OSHM, Robinson, uW), gloss and source position, plus a map for anything unknown, so nothing is dropped silently.
- **Strong's is a structure**: language, number, suffix, prefixes, extended form, and the raw original. So `c/1961` becomes prefix `c` + H1961, and `1121 a` becomes H1121a. Compare the first three and export the raw form where round-tripping matters.
- **Version the saved format.** Pickled Bibles need a version number before the first new field goes in. (`createPickledBible` and `.bin` files already had one.)

It should save memory too. For UHB Genesis, 20,612 words at about 20 bytes each plus 0.83 MB of distinct strings is roughly 1.2 MB, against 3 MB of `ww` strings now. That's an estimate from string sizes only.

Then derive the old views from it: `ww` extras for current exporters, `\w`, `\zaln-s`, OSIS `<w>` and Zefania `<gr>` for exports. The other four stores can then go.

### C. Formatting, notes and references

These all become `spans` or `ranges` with a `kind`:

| Kind | Fed by | Notes |
|---|---|---|
| `reference` | `\ref`, `\xt`, `\jmp`, `<ref loc>`, `osisRef`, commentary links | Store a parsed target as well as the visible text |
| `added` | `\add`, `<i>`, `transChange` | With a subtype and an *unsure* flag (see D) |
| `speaker` | `\qt-s who`, OSIS `<q who>`, `\sp`, `\wj` | `\wj` is just one speaker |
| `reading` | Ketiv/qere, theWord `<V2>`, OSIS `<rdg>`, STEP editions | Text, witnesses, type, and its own words |
| `division` | Samekh, pe, `\ts`, `\s5` | Don't leave these as text only |
| `comment` | Commentary and study notes | A range, so it can cross chapters |
| `media` | `\fig`, `<sync>`, Scripture Burrito audio | Source, alt text, copyright, timing |

Give notes structured parts as well: caller, category, origin reference, and a list of (marker, text). That replaces "clean" note text with markers still in it.

Keep paragraph styles as they are. The USFM line model works well for them.

### D. ESFM in particular

ESFM's features are more general than they look: each has a counterpart in another format. So parse them on loading, and write them back on export.

| ESFM | Now | Internalise as |
|---|---|---|
| `word¦123`, `word¦123+124` | Left in every text level | `words` plus a link group to the word table |
| `\rem WORDTABLE` files | Raw TSV rows, split again on each use | A `wordResource` with typed columns |
| `Strongs`, `Morphology`, lemma, `MorphemeRowList` columns | Read by each OET script separately | The same typed attributes as `\w` |
| `Role`, `Nesting`, `Tags` columns, e.g., people and events | Not used by BOS | `semantic` spans |
| `\add` prefix characters | Left in the clean text, e.g., `Yisrael !(Israel)` | `added` spans with a subtype |
| `_ = ÷ /` joiners in the OET-LV | Left in the text | Structure inside the link group's gloss |
| Line-start `≈ ^ → ⇔` | Left in the text | Line-level parallelism or reordering flags |
| `\rem WORKDATA`, `FILEDATA` | Names recorded, contents never loaded | Load them, or drop them from the spec |
| `=P…` and `=SH…` semantic and Strong's tags | Disabled since March 2023, so `sem` extras are never made | Retire them in favour of word links and spans |

The `\add` subtypes (names from OpenBibleData's `html_customisations.rs`, counts from the OET-RV ESFM files):

| Char | Meaning | Count | Char | Meaning | Count |
|---|---|---:|---|---|---:|
| `≈` | reworded | 30,410 | `≡` | elided info | 544 |
| `!` | traditional name | 8,854 | `?` | less certain (can combine, e.g., `?≈`) | 340 |
| `#` | changed number | 2,844 | `%` | changed person | 264 |
| `@` | referent for pronoun | 2,524 | `$` | updated measure | 245 |
| `*` | pronoun for referent | 1,304 | `^` | negated | 192 |
| `>` | implied info | 1,198 | `<` | direct object | 176 |
| `&` | 'owner' | 1,073 | `+` `=` | article, copula | mainly OET-LV |

These record *why* the translators changed something. I know of no other format in BDB that does that. The OET demos have already lost it before BOS sees them.

**One caution:** don't just strip `¦N` from the clean text. OET scripts used to read the numbers from `getCleanText()`, including `createOETInterlinearPages.py` and `check_OET-RV_vocab_use.py`, and 58 Python files mention `¦`. Do it in this order:

1. (Done in step 5) Add the parsed words and a `getWords()` accessor, leaving the text alone.
2. (Done) Move the OET scripts to `entry.getTextWithWordNumbers()`. They work on lists of entries from verse ranges and mapped passages, so it suits them better than `getWords()`.
3. (Done for `¦N`) Then remove `¦N` and the `\add` characters from the clean text, but keep them in the original text. The positions from `getWords()`, `getSpans()` and `getNotes()` are places in the new clean text. Bibles that were saved by older versions are changed when they're loaded.

Small ESFM faults to fix along the way:

- `livenESFMWordLinks` uses only the first number of `¦25551+25552`.
- `EpubBible.py` removes `¦\d+`, which leaves `+25552` behind.
- `toESFM` writes "v0.5" and no word links, while the spec is at v0.7. (I've since found that the "v0.5" is deliberate.)
- `loadESFMWordFile` relies on `_OT_` or `_NT_` in the filename if there's no single source folder, so a DC table wouldn't be found.

### E. Metadata

`settingsDict`, `suppliedMetadata[type]` and one-off attributes such as Zefania's `self.creator` overlap. `getSetting()` returns the first match from any of them, so you can't tell where a value came from.

Use one typed record: names, abbreviation, language, script direction, versification, rights and licence, a list of contributors with roles, dates, identifiers, and a list of *source works*. Each value notes its origin. Keep the raw supplied metadata unchanged beside it, as the Scripture Burrito importer already does. That importer's structure is a good model for the whole thing.

### F. Report what wasn't kept

Many importers already log "Unprocessed…", but WLC's error log alone is 25 MB, so users won't find them there. Have each importer count what it drops, by feature, and show it on the BDB results page, e.g.:

> Not kept: 306,785 word IDs, 1,260 variant readings' word details.

Do the same for exporters. It's cheap, and it will show which gaps matter most.

## Suggested order

| Step | Work | Size | Why then |
|---|---|---|---|
| 1 (done) | A1–A5 | Small | Wrong output today |
| 2 (done) | F, and a version number in saved files | Small | Measures the rest, and makes later changes safe |
| 3 (done) | B: words, attributes and Strong's, fed by `\w` | Large | Everything else depends on it |
| 4 (done) | B: link groups, fed by `\zaln-s` and exported again | Medium | Biggest measured loss, and easy to check by round trip |
| 5 (done) | D: ESFM words, tables, then `\add` subtypes | Medium | Second source for the same structures |
| 6 (done) | A6, WLC, STEP, Enhanced USX moved to the new layer | Medium | Removes the old stores |
| 7 (done, except for the parts listed above) | C and E | Medium | Independent of each other |

Useful tests for steps 3 to 5:

- ULT Ruth: load, export to USFM3, and get the same 1,248 alignments.
- OET-RV Ruth and Mark: ESFM → BOS → ESFM with no differences.
- WLC Ruth joined to the OET OT word table through the OSHB IDs.

After step 5, submit the real ESFM files *and* their word tables for the OET demos. The current demos can't show any of this.

## Decisions for you

All three were agreed on 29-12-2026.

1. **Enriched clean text:** is it all right for `getCleanText()` to lose `¦N` eventually? I'd say yes, after the scripts have moved.
2. **Morphemes or words:** Hebrew sources link at morpheme level (`c/1961`), Greek at word level. I'd make the word the unit, with optional morpheme parts inside it.
3. **Loading word tables:** the OET tables total about 110 MB. I'd load them only when something asks for a linked word.
