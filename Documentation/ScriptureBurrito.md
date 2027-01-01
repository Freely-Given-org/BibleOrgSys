# Scripture Burrito in BOS

Checked on 2026-10-27 against the `scripture-burrito` historical tags, including
the fetched `v1.0.0` tag and `upstream/develop` at `6ed32cc` (2026-10-16), the
local `sb_minimalFlavorExamples`, and the published and working-draft docs.
The fetches updated Git references without changing the fork’s working files.

## Compatibility and the review findings

The old reader only recognized `metadata.json` plus an `ingredients/` directory.
It treated every ingredient as a one-book text file, only recognized two MIME
strings, assumed an English name and a mandatory abbreviation, flattened deeply
nested metadata with assertions, and called an unimported book-code converter.
Its USX delegation used container attributes and a multiprocessing calling
convention that this class did not provide. It also mutated the supplied
metadata with an internal `Filetype` field.

The replacement reads a directory or ZIP, with these metadata adaptations:

| SB generation | Reader handling |
| --- | --- |
| 0.1 beta / 0.1.0 | `metadata.xml` with `burritoMetadata`, or the documented JSON representation; `schemaVersion`, `scopeOrRole`, old `text/x-burrito-sfm` / `text/x-burrito-usx` MIME types |
| 0.2 / 0.2 beta.2 | JSON, old `variant`, `defaultLanguage`, `systemId` fields preserved |
| 0.3 alpha / 0.3.0 / 0.3.1 | JSON, `category`, revised identifiers and arbitrary nested metadata preserved |
| 1.0 beta1 / rc1 / rc2 / 1.0 | JSON, optional/missing localized abbreviation, `defaultLocale`, rc2 `format` field |
| Current development / prospective 2.0 | Same text metadata structure; USJ (`application/json`, `role=text`), new ingredient properties and wrapper containers |
| Unrecognized future version | Warn and attempt compatible text ingredients; unknown metadata retained; unknown USJ node types fail explicitly |

This is **text support** (see below for notes, commentaries, etc.), not audio,
video, print, Braille or alignment playback. Their metadata can be inspected with
`preload()`, but `loadBooks()` reports that no supported text is present. The minimal upstream flavor
examples contain `text.txt` placeholders, not actual USFM/USX books; they are
metadata compatibility tests, not evidence that Bible text was loaded.

USFM, USX and USJ may coexist; generic `application/xml` USX is supported.
Ingredient paths need not be under `ingredients/`. Ancillary files (styles,
license, locale, versification, images, etc.) do not become Bible books. Book
identity comes from the text, and any declared ingredient book codes must agree.
Multi-book USFM/USX/USJ files are split at book boundaries for BOS's book loaders.
USJ is adapted to USX, retaining element attributes, nested inline text and notes,
and then uses the existing BOS USX parser.

Where several formats represent the same book, the default preference is USFM;
`preferredFormat='USX'` or `'USJ'` changes this. Conflicting same-format editions
or different scopes for the same book raise an error instead of silently
replacing a book. Such bundles need ingredient selection or fragment merging
before loading. This release does not merge fragmented editions of a book.

Files for unknown book codes, e.g., `ZZZ`, are logged and skipped, unless the burrito
declares that book in its `currentScope`. An `Abbreviation` submitted in a separate
metadata file is used instead of the one in the burrito (with a logged warning).

## Notes, commentaries, and other B/C/V texts

If a burrito has no Bible text, then `ScriptureBurritoTexts.py` looks for any other texts
with book/chapter/verse references. Scripture Burrito doesn't specify the format of these,
so they're recognised by their structure, not by the flavor:

| Ingredient | What's needed | Examples |
| --- | --- | --- |
| TSV, CSV, or a JSON list of objects | A reference column, or chapter and verse columns (columns without proper names are checked to see if they contain references) | Notes, commentaries, study questions |
| Markdown or plain text | A `scope` in the metadata with a book, chapter, or passage | Book introductions, notes about a passage |
| JSON list of sentences containing chunks | `gloss` and `source` fields | Juxtalinears |

The book comes from the reference, a book column, the ingredient's scope, or else the filename.
References can be like `1:2`, `1:2-3`, `1:2–2:3`, `1:2,5;3:4`, `MRK 1:2`, `Mark.1.2`, `front:intro`, and `1:intro`.
A note for several separate places is repeated at each one, and notes are sorted into verse order.

Everything is stored as ordinary USFM: `m` for support references, `q1` for quotes,
`pi` for occurrences (only if it's not 0 or 1), `p` for notes and questions, and `mi` for responses and any other columns.
Markdown bold, italics, headings, lists, and web links are converted to USFM.
A cell with the path of another ingredient loads the text from there, or makes a `fig` field for a picture.
Juxtalinears have unfoldingWord style alignments to the Hebrew or Greek words, with added words (in asterisks) in `add` fields.
Note IDs and tags aren't kept (but they're counted).

Like with any Bible, looking up a verse finds the entry for exactly that verse if there is one,
or else the first passage containing it.

**Limits:** accepting an SB metadata version does not implement every feature of
future USFM/USX versions. The existing USX parser still emits a warning for USX
3.1; the tested 3.1/USJ structure, inline styling and notes load, but that is not
complete USFM 3.1 conformance. No implementation can guarantee compatibility
with unpublished breaking changes. The writer deliberately does not claim
conformance to the changing 2.0 draft.

References:

- [Published 1.0.0 specification](https://docs.burrito.bible/en/v1.0.0/)
- [Upstream releases](https://github.com/bible-technology/scripture-burrito/releases)
- [Working-draft structure](https://docs.burrito.bible/en/develop/introduction/structure.html)
- [Working-draft text flavor](https://docs.burrito.bible/en/develop/flavors/scripture_text_flavor.html)
- [USJ/USX mapping](https://docs.usfm.bible/usfm/3.1.1/syntax.html)

The live development documentation has inconsistent version labels: its
structural specification says 2.0.0, while its current schema still requires
1.0.0. The GitHub Releases listing also omits the published `v1.0.0` tag.
The writer defaults to the actual **tagged 1.0.0 specification** and optionally
exports rc2; neither the mutable development branch nor the release listing
is used to choose output conformance. Pin the schema used for each release.

## Read and export

```python
from BibleOrgSys import BibleOrgSysGlobals
from BibleOrgSys.Formats.ScriptureBurritoBible import ScriptureBurritoBible

BibleOrgSysGlobals.preloadCommonData()
bible = ScriptureBurritoBible('OET-LV-SB.zip', verifyIntegrity=True)
bible.load()
print(bible.suppliedMetadata['SB'])  # original JSON metadata, including unknown fields
```

`verifyIntegrity=True` checks declared byte sizes and supported hashes for all
ingredients. It is opt-in because some old example bundles contain dummy hashes.
ZIP contents are read without extraction; absolute paths, traversal, duplicate
ZIP member names and folder symlinks escaping the bundle are rejected. A ZIP
may have the metadata at its root or inside one enclosing directory.

`ScriptureBurritoBibleFileCheck()` also searches one directory level down.
`UnknownBible` recognizes a directly supplied SB directory or ZIP before loose
USFM/USX detection, including layouts the current Rust detector does not know.

Development wrappers (`format="scripture burrito wrapper"`) can contain several
related burritos. The file checker follows their `contents.burritos[*].path`
entries in directories and ZIPs, returns the number of supported text burritos,
and auto-loads only when there is one. Select one explicitly with
`ScriptureBurritoBible(wrapper_path, burritoPath="editions/literal")`.
A wrapper with both OET editions remains two Bibles, not a merged text.
This writer produces separate edition ZIPs, not a wrapper.

All loaded BOS Bibles now inherit:

```python
archive = bible.toScriptureBurrito(
    outputFolderpath='exports',
    metadataDict='my-publication.metadata.json',
    filename='my-bible-SB.zip',
    validationSchema='/path/to/scripture-burrito/schema/metadata.schema.json',
)
```

The return value is the ZIP `Path`. The default text output uses BOS's existing
USFM3 exporter. Publication metadata is explicit: `doAllExports()` does not
invent rights, identifiers or confidentiality. The ZIP is built in a temporary
folder and replaces its destination only after success; it contains
`metadata.json` at the root plus exactly the listed ingredients.

To package existing publication files without any textual changes, pass
`sourceFiles={'GEN': Path(...), 'JN2': Path(...), ...}`. Keys are **BOS book
codes**, while SB scopes use uppercase **USFM book codes**. The mapping must
match the loaded Bible's books. Files may be USFM or USX. Original bytes are
preserved, including original verse numbering. The optional `extraIngredients`
argument maps archive paths to dictionaries with `source`, `mimeType` and
optional `role`, `lang`, or `scope`.

The writer always computes:

- `format`, `meta.version=1.0.0` by default, source category, UTC build time and generator;
- `ingredients`, file sizes, MD5 and SHA3-256 checksums;
- `type.flavorType.currentScope` and each text ingredient's scope from actual
  chapter/verse markers (not an assumed 66-book target).

Scope is coverage, **not a statement that translation or checking is complete**.
Ranges reflect present verse markers, including placeholders if the source has
them. SB 1.0 cannot describe verse zero or suffixes such as `3a`; those chapters
use the broader chapter selector while preserving the text unchanged. Supported
front/back matter uses a role and does not enter Scripture scope.

Supplied metadata is copied, not mutated. A normalizer claim such as NFC is
checked against the output rather than silently rewriting publication files.
The required-field checks catch common mistakes, but full upstream validation
requires `validationSchema` and the optional `jsonschema` package. References
are resolved from the local schema directory without network requests.

## OET metadata to maintain

Start with the supplied files in `Documentation/ScriptureBurrito/`:

- `OET-LV.metadata.json` and `OET-RV.metadata.json`;
- `OET-COPYRIGHT.txt` and `OET-extra-ingredients.json`;
- `oet-scripture-burrito.mk` (a makefile include example).

Keep one stable project ID per edition (`x-oet::OET-LV` and `x-oet::OET-RV`),
with OET's own declared identifier authority. These are local project IDs, not
claims that the editions are registered with DBL or Paratext. Do not generate a
new project UUID on every build. Supply a different **revision** for each
published snapshot, e.g. `0.48.78-g<commit>`, and an ISO 8601 timestamp for that
revision. The supplied templates intentionally have `UNSET` revision/timestamp;
the command-line options fill them, or replace them in the JSON. An unset
timestamp fails the build.

Review these publication decisions before releasing:

| Metadata | OET starting value / maintenance |
| --- | --- |
| `meta.defaultLocale` | `en` (language of metadata) |
| `identification.name`, `abbreviation` | Separate full names and OET-LV / OET-RV |
| `identification.description` | Clearly labels a draft and the cleaned-USFM content |
| `identification.primary` | Stable edition ID, actual release revision and timestamp |
| `languages` | BCP-47 `en`, localized English name |
| `confidential` | `false` for these public downloads |
| `agencies` | Freely-Given.org with rightsHolder/content/publication roles |
| `copyright.licenses` | CC BY-SA 4.0 URL plus the bundled attribution file |
| `flavor.projectType`, `translationType`, `audience` | `standard`, `newTranslation`, `common` |
| `flavor.usfmVersion` | `3.0` for the present cleaned-USFM converter |

OET's [licence page](https://openenglishtranslation.bible/About/Licence/) and
repository README currently specify **CC BY-SA 4.0**, not public domain.
The supplied attribution uses the site's 2010–2026 copyright statement; update
the years when appropriate. Keep notices about source texts and contributors
as required by the publication. SB does not infer rights from the text.

**1.0/rc2 detail:** the actual copyright schema uses `oneOf`, so including both
`licenses` and `shortStatements` fails validation even though later draft prose
says “at least one”. These templates use only `licenses`, with the explanatory
copyright statement as an ingredient. Do not add `shortStatements` alongside it.

For older consumers, pass `schemaVersion="1.0.0-rc2"` to the API or
`--schema-version 1.0.0-rc2` to the command, using a matching validator schema.

The SB schema version, the OET publication revision and the USFM version are
three separate version numbers. `meta.dateCreated` is the ZIP build time;
`identification.primary...timestamp` identifies the content revision.

## OET build integration

The current `scripts/makefile` already produces:

- `../exportedFiles/cleanedUSFM/LiteralVersion/`
- `../exportedFiles/cleanedUSFM/ReadersVersion/`

Use those outputs from `convert_OET-LV-RV_ESFM_to_USFM.py`. Do not label raw ESFM
with word-number links and custom markup as ordinary interoperable USFM. BOS's
packaging command uses the `\\id` line rather than assuming OET's filenames use
BOS codes, loads the files through BOS, and packages their original bytes.

Copy the four metadata/attribution files above into `scripts/sb/`. Preserve an
unmodified snapshot of the tagged schema (run these from OET's `scripts/`):

```sh
mkdir -p sb/spec-1.0.0
git -C /mnt/SSDs/Programming/ExternalPrograms/scripture-burrito archive v1.0.0 schema | tar -x -C sb/spec-1.0.0
```

The tag was fetched during this review; another checkout may need
`git fetch upstream tag v1.0.0` first. Do not copy the old checkout's working
`schema/` directory: it still describes rc2. Include the makefile fragment
**after** the existing definition of `USFM_sentinel`:

```make
include ../../BibleOrgSys/Documentation/ScriptureBurrito/oet-scripture-burrito.mk
ALL: scripture-burrito
```

From the OET `scripts/` directory:

```sh
make scripture-burrito SB_revision=0.48.78-gYOURCOMMIT \
  SB_timestamp=2026-10-27T00:00:00Z
```

Use your actual release revision/time. The default revision comes from
`git describe --always --dirty`; a public release should identify the exact
clean content revision. The example uses the OET project's existing `UVrun`
and its editable BOS dependency, adding `jsonschema` with `--with`. Dependencies
include the cleaned-USFM sentinel, existing text files, metadata, writer code
and schema files. Packaging is deliberately repeated when requested, so a
metadata-only revision override also produces a fresh ZIP. It does not rerun
text conversion when that sentinel is already current.

The inputs must be the intended current publication files. The OET converter
may leave old files in an output directory if source books have been removed;
refresh that directory when changing the release's book selection. The
packager does not decide editorial inclusion from the translation name.

Result:

```text
exportedFiles/ScriptureBurrito/OET-LV-SB.zip
exportedFiles/ScriptureBurrito/OET-RV-SB.zip
```

The fragment uses the pinned `sb/spec-1.0.0/schema/metadata.schema.json`.
Override `SB_schema` for a different location. For rc2 output, set both
`SB_version=1.0.0-rc2` and `SB_schema` to an rc2 schema. The writer rejects
requests to label output as 2.0 without implementing/validating that version.

For versioned public filenames, set the command's `--filename` and corresponding
make target, or copy the successful archives to release-specific download paths.
Add those files to the website's existing download deployment and link to both
editions on Resources/Downloads, labelled **draft, cleaned USFM, Scripture Burrito
1.0.0**, with revision and date. Building the packages does not deploy them.

In the current Astro website checkout, a concrete destination is
`public/ScriptureBurrito/OET-LV-SB.zip` and `public/ScriptureBurrito/OET-RV-SB.zip`.
Add links `/ScriptureBurrito/OET-LV-SB.zip` and `/ScriptureBurrito/OET-RV-SB.zip`
in `src/pages/Resources/Downloads.astro`, alongside the existing Paratext links.
Use the website's normal formatting, lint, build and deployment workflow.

## Versification and other optional ingredients

The current working draft recommends a Copenhagen Alliance `versification.json`
(`role=versification`, `mimeType=application/json`) and an LDML locale file
(`role=localedata`, `mimeType=application/xml`). These are useful interoperability
metadata but are not required by the published 1.0.0 schema used here.

OET-LV and OET-RV have different numbering. Keep their publication numbering;
provide a separately reviewed versification ingredient for each edition. BOS's
internal mapping/profile JSON is not automatically an SB/Copenhagen
versification file: do not simply rename it. The adjacent
`versification-specification` checkout is the reference for that conversion.
Until that export exists, omit the ingredient rather than falsely claiming KJV
or another standard system. The reader retains the ingredient metadata but does
not automatically install it as a BOS versification profile.

To add a ready, reviewed file, extend `OET-extra-ingredients.json` (or maintain
separate LV/RV copies):

```json
{
  "ingredients/versification.json": {
    "source": "OET-LV.versification.json",
    "mimeType": "application/json",
    "role": "versification"
  }
}
```

Merge that entry with the existing copyright entry. `source` paths are relative
to the extra-ingredients JSON file. Add extra source files as make prerequisites.
Include any referenced illustrations/styles/fonts similarly if they are needed
by the text; packaging does not discover or grant rights for external assets.

## Validation performed

`Tests/test_ScriptureBurritoBible.py` tests historical metadata, nested/optional
fields, XML 0.1, generic XML USX, USJ, inline notes, mixed and multi-book text,
conflicting editions, archive layouts, unsafe paths, integrity failures,
writer round trips, exact publication bytes, wrapper containers, the CLI and
`UnknownBible`. Both 1.0.0 and rc2 output are covered.
It also tests notes in various tables, scoped Markdown, pictures, juxtalinears,
unknown book codes, and metadata with wrong paths or scopes.

```sh
python -m unittest Tests.test_ScriptureBurritoBible
```

Optional integration checks use existing repositories, without fetching them:

```sh
SB_UPSTREAM_ROOT=/path/to/scripture-burrito \
SB_MINIMAL_ROOT=/path/to/sb_minimalFlavorExamples \
SB_SCHEMA=/path/to/tagged-1.0.0/schema/metadata.schema.json \
SB_RC2_SCHEMA=/path/to/rc2/schema/metadata.schema.json \
python -m unittest Tests.test_ScriptureBurritoBible
```

Install `jsonschema` into that Python environment for schema checks. Historical
metadata tests read every local tag, HEAD and available remote develop branches,
retain their metadata, and substitute small real text ingredients because
upstream examples reference unshipped files.

Local OET smoke builds on 2026-10-27 successfully validated against the checked
1.0.0 schema and included 66 LV books and 78 RV books. Every packaged Scripture
file was compared byte-for-byte with the existing cleaned-USFM source. These
are checks of the current local exports, not a statement that those drafts are
editorially complete or that the website has been updated.

All 26 SB test methods passed with the optional schema/history/minimal-example
checks enabled. The makefile fragment built both ZIPs, and both were read back
with integrity verification. A broader 46-test filename/EnhancedUSX regression
run had nine filename-discovery failures; an isolated rerun with the original
SB/BibleWriter/UnknownBible code produced the same nine failures.
