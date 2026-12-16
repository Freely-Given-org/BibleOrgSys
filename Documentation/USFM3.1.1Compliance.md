# USFM/USX 3.1.1 compliance

Checked 15-12-2026 against:

- the [USFM 3.1.1 release notes](https://docs.usfm.bible/usfm/3.1.1/release-notes.html), which include the 3.1 summary of updates;
- the USX 3.1.1 grammar (`grammar/usx.rnc` at tag `3.1.1` in the `usfm-bible/tcdocs` repository).

Every paragraph, character, note, milestone and cell style that the grammar lists is now a valid marker in `Rust/usfm_markers/USFM3Markers_Tables.tsv`, and each has the right type (paragraph, character or note).

`Rust/usfm_markers/lib.src.rs` has a test for the new markers (`test_usfm_3_1_1_markers`).

The table's `versionAdded` column gives the USFM version that added each marker. `doCheckUSFMVersion` in `InternalBibleBook.py` uses it to warn about markers that are newer than the file's `\usfm` version.

Status key: ✅ supported, ⚠️ partly supported (see notes), ❌ not supported.

## 3.1.1 changes

| Change | Status | Notes |
|---|---|---|
| New paragraph type `ipc` (introduction centred paragraph, corresponds to `pc`) | ✅ | In the marker table and in the introduction marker lists (so it opens the `intro` nesting block). HTML5 class: `introductionCenteredParagraph`. |
| `p1`, `p2` moved to PeriphPara | ✅ | Added as peripheral-only paragraph markers ("Front and back matter"). |
| Fix `optbreak` | ⚠️ | USX `<optbreak/>` loads as `//`. USFM `//` is kept as literal text: it isn't interpreted, and no exporter turns it into an optional break. |
| Paragraph type `lit` allowed in book introductions | ✅ | `lit` is a body paragraph, so its text goes into a `v~` entry. In an introduction, the next introduction paragraph or `ie` now closes it (`¬lit`). Test: `test_usfm311_lit_and_ipc_in_introduction` in nesting.rs. |
| Book codes must contain at least one letter | ⚠️ | BOS only loads books whose USFM code it knows (`bos_books_codes`), and all of those contain a letter. "Any 3-letter book code" (from 3.1) isn't supported: unknown codes aren't loaded. |
| `markers.ext` `\category` may contain multiple entries | n/a | BOS doesn't read Paratext stylesheet extension files. |

## 3.1 changes

| Change | Status | Notes |
|---|---|---|
| BookTitles optional | ✅ | BOS never required titles. |
| BOM allowed | ✅ | The USFM loader strips a UTF-8 BOM, and the XML parser handles it for USX. |
| `sts` in book headers | ✅ | |
| Para `@vid` extended syntax (optional space after the book code, verse ranges and lists, RTL marks) | ✅ | The USX loader parses `vid` (and verse `sid`) leniently. A mismatch with the current C:V is now a warning (an assert only in strict mode) instead of always crashing. A verse with no `number` attribute (e.g. NRSV Tobit, which only has `pubnumber`) takes its number from `sid`. |
| `mi#` has 3 indent levels | ✅ | `mi1`–`mi3` are valid. **Decision:** `mi` stays the standard form of level 1 (`to_standard_marker('mi1') == 'mi'`, unlike `q`→`q1` and `pi`→`pi1`). Otherwise all 10,000+ existing `\mi` lines would be exported as `\mi1`, which software before USFM 3.1 rejects. `mi2` and `mi3` are paragraphs (with end markers) and are handled wherever `mi` is (HTML5, OSIS, PhotoBible). |
| All character markers must be closed explicitly, except the note-internal ones (`f…`, `fr`, `fq`, `ft`, `x…`, `xo`, `xt`) | ✅ | Unclosed character markers from older USFM are still accepted. |
| Note content must be inside a note structural element | ✅ | No change needed. |
| The `+` nested-marker prefix is deprecated but still supported | ✅ | Still parsed. |
| `fv` is a character style that needs explicit closing | ⚠️ | `\fv …\fv*` loads correctly. The table still marks `fv` closure as *optional*, so older unclosed `\fv` doesn't raise warnings. |
| `ref` added for Scripture references | ⚠️ | `\ref text|loc\ref*` is now a valid character marker and is kept in USFM text. The USX loader keeps the `<ref>` text but drops `loc`, as before. |
| `@link-href` on `xt`, `xt` outside cross-references, and the `jmp` `link-` prefix are deprecated | ✅ | Still accepted. Kept as `|link-href="…"` (USX). |
| `@key` attribute on `k` | ✅ | USFM `\k …|key="…"\k*` is kept. USX `<char>` attributes (`key`, `lemma`, `strong`, `srcloc`, `gloss`, `link-*`) are now kept in USFM 3 `|attr="value"` form instead of being logged as errors and dropped. |
| `@sid`/`@eid` only where specified (`qt`, `ts`) | ✅ | USX `<ms>` milestones (e.g. `qt-s`, `qt-e`, `ts-s`) are now loaded as USFM milestones (`\qt-s |who="…"\*`). Before, they were dropped together with the text that followed them. `qt1`–`qt5` are valid (numbered as `qt1-s`, not `qt-s1`). |
| `\` escapes for `\ ' " | ~ /` | ❌ | Not interpreted. `\~` currently loads as `\` plus a no-break space, and `\\`, `\/` and `\|` stay as raw backslash sequences. None of the 85,609 USFM files in /srv/Bibles use them (checked 15-12-2026). |
| Whitespace rules formalised | ⚠️ | USX line breaks inside `<char>` text (e.g. pretty-printed files such as unfoldingWord ULT) now become a single space instead of asserting. BOS doesn't otherwise apply the 3.1 whitespace rules. |

## Marker table changes made to match the USX 3.1.1 grammar

- Endnote is `fe` (the table had `e`). `ef` (study note) and the new `efe` (study endnote) are note markers. BOS doesn't extract their content into extras the way it does for `f`, `fe` and `x`.
- Added:
  - paragraphs: `ipc`, `p1`, `p2`, `k1`, `k2`;
  - sidebar end: `esbe`;
  - character markers: `ref`, `efm`;
  - generic milestones: `t-s`, `t-e`;
  - deprecated, but in the grammar: `h1`–`h3` and `addpn`.
- New numbered levels:
  - `mi` → 3;
  - `liv` → 5;
  - table cells `th`/`thr`/`tc`/`tcr` → 12;
  - new centred cells `thc`/`tcc` → 12;
  - `qt-s`/`qt-e` → 5.
- `pr` is no longer marked deprecated (USFM 3.0 restored it). `jmp` is no longer deprecated, since only its `link-` prefix is. The `ph#` markers remain deprecated.
- Marker lists:
  - `po`, `qc`, `qd`, `lit` and `mi#` added to the Bible paragraph lists;
  - `ipc` added to the introduction lists;
  - `qc` removed from the section heading list (it's a centred poetry paragraph).
- `usfm_markers` is now 0.4.0.

## Decisions where BOS differs from the USX grammar

- `d` (descriptive title) is in the grammar's VersePara list. BOS treats it as heading-like: it closes the open paragraph, but its text stays on the `d` line. This keeps Psalm titles and the Psalm 119 acrostic headings out of verse text.
- `qa` (acrostic heading) is in OtherPara. BOS treats it as a heading.
- Unknown paragraph markers are kept (with a warning) in normal and strict modes. Only mission-critical mode guesses a replacement marker or drops the line.

## Known limitations (not 3.1.1 specific)

- Sidebars (`esb` … `esbe`, and USX `<sidebar>`) load, but aren't nested. A section heading inside a sidebar stays open after `esbe`.
- Tables (`tr`) aren't nested.
- USX files with invalid XML (e.g. NRSV 2 Esdras, which has a duplicate attribute) can't be loaded.
