//! Python bindings for the words of a book, their Strong's numbers, and their links to original language words,
//!     and for the added words, parallel lines, references, speakers, pictures, and notes.

use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::{Arc, OnceLock};
use bos_internals::annotations::{BookAnnotations, Reading, SpanKind, WordAttributes};
use bos_internals::companion_links;
use bos_internals::esfm;
use bos_internals::notes::{self, Place};
use bos_internals::strongs::{Strongs, StrongsNumber};
use bos_internals::word_links::{PlacedLinks, Run, WordLinks};
use bos_internals::word_tables::{chapter_verse, Morpheme, TableWord, WordTable};
use pyo3::exceptions::{PyIndexError, PyOSError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::cv_index_bindings::PyInternalBibleEntryList;

/// A Strong's number that can be compared, no matter how it was spelt in the source, e.g., `c/1254 a` and `H1254A` are both H1254a.
#[pyclass(name = "StrongsNumber", module = "bible_organisational_system", frozen, eq, hash, ord, skip_from_py_object)]
#[derive(Debug, Clone, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct PyStrongsNumber {
    inner: StrongsNumber,
}

#[pymethods]
impl PyStrongsNumber {
    /// 'H' (Hebrew), 'A' (Aramaic) or 'G' (Greek), or an empty string if it's unknown
    #[getter]
    fn language(&self) -> String { self.inner.language.to_string().trim().to_string() }

    #[getter]
    fn number(&self) -> u16 { self.inner.number }

    /// The letter that distinguishes words with the same number, e.g., 'a' for H1254a, or an empty string
    #[getter]
    fn letter(&self) -> &str { &self.inner.letter }

    /// Do they have the same number, ignoring any letters?
    #[pyo3(name = "isSameNumber")]
    fn is_same_number(&self, other: &Self) -> bool { self.inner.is_same_number(&other.inner) }

    fn __str__(&self) -> String { self.inner.to_string() }
    fn __repr__(&self) -> String { format!("StrongsNumber({})", self.inner) }
}

fn py_numbers(strongs: Strongs) -> Vec<PyStrongsNumber> {
    strongs.numbers.into_iter().map(|inner| PyStrongsNumber { inner }).collect()
}

fn language_char(default_language: &str) -> PyResult<char> {
    match default_language {
        "" => Ok(' '),
        "H" | "G" | "A" => Ok(default_language.chars().next().unwrap()),
        _ => Err(PyValueError::new_err(format!("The default language should be 'H', 'G', 'A', or '', not {default_language:?}"))),
    }
}

/// Gets the numbers from any kind of Strong's attribute, e.g., 'H1254a', 'c:b:H3605', 'c/1254 a', or 'G3756,G3361'.
///
/// The default language is for numbers that don't have a letter in front.
#[pyfunction]
#[pyo3(name = "parseStrongsNumbers", signature = (value, default_language = ""))]
pub fn py_parse_strongs_numbers(value: &str, default_language: &str) -> PyResult<Vec<PyStrongsNumber>> {
    Ok(py_numbers(Strongs::parse(value, language_char(default_language)?)))
}

/// A word with attributes, e.g., a lemma or a Strong's number, or with an ESFM word number.
///
/// If a Strong's number was by itself after a word (e.g., from MyBible), it's the word straight before the number (even if it's for a phrase),
///     or if there wasn't one, the text is empty because the original word wasn't translated.
#[pyclass(name = "BibleWord", module = "bible_organisational_system", frozen, skip_from_py_object)]
#[derive(Debug, Clone)]
pub struct PyBibleWord {
    /// The word's index in the book (which is its identity within the book)
    #[pyo3(get)]
    index: usize,
    #[pyo3(get, name = "C")]
    chapter: String,
    #[pyo3(get, name = "V")]
    verse: String,
    /// The word itself, without any formatting
    #[pyo3(get)]
    text: String,
    /// The index of its line in the entries of the book
    #[pyo3(get, name = "entryIndex")]
    entry_index: usize,
    /// If the word is in a footnote or cross-reference, the index of the note in the extras of the entry (otherwise None)
    #[pyo3(get, name = "noteIndex")]
    note_index: Option<usize>,
    /// Where the word is in the clean text (or in the clean text of the note), or None if we couldn't work it out
    #[pyo3(get)]
    span: Option<(usize, usize)>,
    /// The word ID from the source, e.g., '01xeN' (or None)
    #[pyo3(get, name = "sourceID")]
    source_id: Option<String>,
    /// The ESFM word numbers, i.e., the rows of the word table, e.g., [25551,25552] for 'Israelis¦25551+25552' (or an empty list)
    #[pyo3(get, name = "tableRows")]
    table_rows: Vec<u32>,
    /// What joins the word to the next one in ESFM: '_' (another word from the same original word), '=' or '÷' (another morpheme),
    ///     or an empty string
    #[pyo3(get)]
    joiner: String,
    /// The IDs of the original language words in an Enhanced Resource, e.g., ['00800100100036'] (or an empty list)
    #[pyo3(get, name = "targetIDs")]
    target_ids: Vec<String>,
    /// 'ketiv' (what's written) or 'qere' (what's read instead) for words in a Hebrew text with two forms, otherwise an empty string
    #[pyo3(get)]
    reading: &'static str,
    attributes: Arc<WordAttributes>,
    default_language: char,
}

#[pymethods]
impl PyBibleWord {
    #[getter]
    fn lemma(&self) -> Option<&str> { self.attributes.lemma() }
    #[getter]
    fn gloss(&self) -> Option<&str> { self.attributes.gloss() }
    #[getter(sourcePosition)]
    fn source_position(&self) -> Option<&str> { self.attributes.source_position() }

    /// The Strong's attribute exactly as it was in the source, e.g., 'c/1254 a' (or None)
    #[getter(rawStrongs)]
    fn raw_strongs(&self) -> Option<&str> { self.attributes.raw_strongs() }
    /// A list of StrongsNumber, which usually only has one
    #[getter(strongsNumbers)]
    fn strongs_numbers(&self) -> Vec<PyStrongsNumber> { py_numbers(self.attributes.strongs(self.default_language)) }
    /// The Hebrew prefixes that are given with the Strong's number, e.g., ['c','b']
    #[getter]
    fn prefixes(&self) -> Vec<String> { self.attributes.strongs(self.default_language).prefixes.iter().map(|prefix| prefix.to_string()).collect() }

    #[getter]
    fn morphology(&self) -> Option<&str> { self.attributes.morphology().map(|(_, code)| code) }
    /// e.g., 'OSHM', 'robinson', or 'uW' (or an empty string if we can't tell)
    #[getter(morphologyScheme)]
    fn morphology_scheme(&self) -> &str { self.attributes.morphology().map_or("", |(scheme, _)| scheme) }

    /// The parts of a Hebrew or Aramaic word, but only if the source shows them (and there's more than one)
    #[getter]
    fn morphemes(&self) -> Vec<PySourceMorpheme> { morphemes_of(&self.attributes, &self.text) }

    /// All the attributes (except for the word ID and the target IDs) exactly as they were in the source
    #[getter]
    fn attributes<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        attributes_dict(py, &self.attributes)
    }

    fn __repr__(&self) -> String {
        let mut attributes: Vec<String> = self.attributes.iter().map(|(name, value)| format!("{name}=\"{value}\"")).collect();
        if !self.table_rows.is_empty() { attributes.push(self.table_rows.iter().map(u32::to_string).collect::<Vec<_>>().join("+")); }
        if !self.target_ids.is_empty() { attributes.push(self.target_ids.join("+")); }
        format!("BibleWord({}:{} {} {})", self.chapter, self.verse, self.text, attributes.join(" "))
    }
}

/// The links from the words of a book to original language words, e.g., from unfoldingWord alignments.
///
/// This is only what was in the source. Use the getWordLinks function of the book to get the words.
#[pyclass(name = "WordLinks", module = "bible_organisational_system", frozen, eq, skip_from_py_object)]
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PyWordLinks {
    inner: Arc<WordLinks>,
}

type WordLinksState = (Vec<String>, Vec<Vec<u32>>, Vec<[u32; 4]>);

#[pymethods]
impl PyWordLinks {
    /// Only for loading saved links (see getState)
    #[new]
    fn new(sources: Vec<String>, links: Vec<Vec<u32>>, runs: Vec<[u32; 4]>) -> PyResult<Self> {
        if links.iter().flatten().any(|source| *source as usize >= sources.len())
        || runs.iter().any(|[link, first, last, _]| *link as usize >= links.len() || first > last) {
            return Err(PyValueError::new_err("The word links have invalid indexes"));
        }
        let sources = sources.into_iter().map(String::into_boxed_str).collect();
        let runs = runs.into_iter().map(|[link, first, last, hash]| Run { link, first, last, hash }).collect();
        Ok(Self { inner: Arc::new(WordLinks { sources, links, runs }) })
    }

    fn __getnewargs__(&self) -> WordLinksState {
        (self.inner.sources.iter().map(|source| source.to_string()).collect(), self.inner.links.clone(),
         self.inner.runs.iter().map(|run| [run.link, run.first, run.last, run.hash]).collect())
    }

    /// Returns everything as basic Python types, ready to be saved: the attributes of the source words, the source words of each link,
    ///     and (link, first word, last word, hash of the words) for each run of words.
    #[pyo3(name = "getState")]
    fn get_state(&self) -> WordLinksState { self.__getnewargs__() }

    /// Finds the links in (marker,text) lines that still have the alignment milestones in them
    #[staticmethod]
    #[pyo3(name = "fromLines")]
    fn from_lines(py: Python<'_>, lines: Vec<(Option<String>, Option<String>)>) -> Self {
        py.detach(|| Self { inner: Arc::new(WordLinks::from_lines(lines.iter().map(|(marker, text)| (marker.as_deref().unwrap_or(""), text.as_deref().unwrap_or(""))))) })
    }

    /// The number of links
    fn __len__(&self) -> usize { self.inner.links.len() }
    fn __repr__(&self) -> String { format!("WordLinks({} links)", self.inner.links.len()) }
}

/// Part of an original language word, e.g., a Hebrew prefix
#[pyclass(name = "SourceMorpheme", module = "bible_organisational_system", frozen, skip_from_py_object)]
#[derive(Debug, Clone)]
pub struct PySourceMorpheme {
    inner: Morpheme,
}

fn morphemes_of(attributes: &WordAttributes, word: &str) -> Vec<PySourceMorpheme> {
    attributes.morphemes(word).into_iter().map(|inner| PySourceMorpheme { inner }).collect()
}

fn some(value: &str) -> Option<&str> { (!value.is_empty()).then_some(value) }

#[pymethods]
impl PySourceMorpheme {
    #[getter]
    fn text(&self) -> Option<&str> { some(&self.inner.text) }
    #[getter]
    fn lemma(&self) -> Option<&str> { some(&self.inner.lemma) }
    #[getter]
    fn gloss(&self) -> Option<&str> { some(&self.inner.gloss) }
    /// A Strong's number, or a letter for a prefix, e.g., 'b'
    #[getter(rawStrongs)]
    fn raw_strongs(&self) -> Option<&str> { some(&self.inner.strongs) }
    /// Without the language at the front, e.g., 'Ncfsa'
    #[getter]
    fn morphology(&self) -> Option<&str> { some(&self.inner.morphology) }
    /// e.g., '01xeNa'
    #[getter(sourceID)]
    fn source_id(&self) -> Option<&str> { some(&self.inner.source_id) }

    fn __repr__(&self) -> String { format!("SourceMorpheme({} {} {})", self.inner.text, self.inner.strongs, self.inner.morphology) }
}

/// A TSV file with a row for each original language word, which ESFM word numbers refer to.
///
/// It isn't loaded until something is needed from it.
#[pyclass(name = "WordTable", module = "bible_organisational_system", frozen, skip_from_py_object)]
#[derive(Debug, Clone)]
pub struct PyWordTable {
    inner: Arc<WordTable>,
}

#[pymethods]
impl PyWordTable {
    #[new]
    fn new(filepath: PathBuf) -> Self { Self { inner: Arc::new(WordTable::new(filepath)) } }
    fn __getnewargs__(&self) -> (PathBuf,) { (self.inner.path().to_path_buf(),) }

    #[getter]
    fn filepath(&self) -> PathBuf { self.inner.path().to_path_buf() }
    #[getter(isLoaded)]
    fn is_loaded(&self) -> bool { self.inner.is_loaded() }
    #[getter(columnNames)]
    fn column_names(&self, py: Python<'_>) -> PyResult<Vec<String>> { py.detach(|| self.inner.column_names().map(<[String]>::to_vec)).map_err(PyOSError::new_err) }

    /// The number of rows (without the column names), so it's also the number of the last row
    fn __len__(&self, py: Python<'_>) -> PyResult<usize> { py.detach(|| self.inner.num_rows()).map_err(PyOSError::new_err) }

    /// Gets the word from a row, where row 1 is the first one after the column names (like the word numbers in ESFM files).
    #[pyo3(name = "getWord")]
    fn get_word(&self, py: Python<'_>, row: u32) -> PyResult<PySourceWord> {
        let word = PySourceWord::from_table(Some(self.inner.clone()), row, ' ');
        match word.table_word(py)? {
            None => Err(PyIndexError::new_err(format!("There's no row {row} in {}", self.inner.path().display()))),
            Some(_) => Ok(word),
        }
    }

    fn __repr__(&self) -> String { format!("WordTable({})", self.inner.path().display()) }
}

/// A word in the original language that has been linked to
///
/// It either comes from an unfoldingWord alignment, or from a row of a word table
///     (but if the word table couldn't be found, then nothing is known except for the number of the row),
///     or from an Enhanced Resource (and then only the sourceID is known).
#[pyclass(name = "SourceWord", module = "bible_organisational_system", frozen, skip_from_py_object)]
#[derive(Debug, Clone)]
pub struct PySourceWord {
    attributes: Arc<WordAttributes>, // Empty if it comes from a word table
    default_language: char,
    row: Option<u32>,
    table: Option<Arc<WordTable>>,
    table_word: OnceLock<Option<Arc<TableWord>>>,
    id: Option<String>, // Only for Enhanced Resources
}

impl PySourceWord {
    fn from_attributes(attributes: Arc<WordAttributes>, default_language: char) -> Self {
        Self { attributes, default_language, row: None, table: None, table_word: OnceLock::new(), id: None }
    }

    fn from_id(id: &str, default_language: char) -> Self { Self { id: Some(id.to_string()), ..Self::from_attributes(Arc::default(), default_language) } }

    fn from_table(table: Option<Arc<WordTable>>, row: u32, default_language: char) -> Self {
        Self { attributes: Arc::default(), default_language, row: Some(row), table, table_word: OnceLock::new(), id: None }
    }

    /// The table gets loaded here if it wasn't already
    fn table_word(&self, py: Python<'_>) -> PyResult<Option<&TableWord>> {
        let (Some(row), Some(table)) = (self.row, &self.table) else { return Ok(None); };
        if self.table_word.get().is_none() {
            let word = py.detach(|| table.word(row)).map_err(PyOSError::new_err)?;
            let _ = self.table_word.set(word.map(Arc::new));
        }
        Ok(self.table_word.get().and_then(Option::as_deref))
    }

    fn strongs(&self, py: Python<'_>) -> PyResult<Strongs> {
        Ok(self.table_word(py)?.map_or_else(|| self.attributes.strongs(self.default_language), |word| word.strongs.clone()))
    }
}

#[pymethods]
impl PySourceWord {
    /// The Hebrew, Aramaic, or Greek word itself (or None)
    #[getter]
    fn text(&self, py: Python<'_>) -> PyResult<Option<&str>> { Ok(self.table_word(py)?.map_or_else(|| self.attributes.content(), |word| some(&word.text))) }
    /// Which one it is, if the word is more than once in the verse (starting from one), but None if it's from a word table
    #[getter]
    fn occurrence(&self) -> Option<u16> { self.attributes.occurrence() }
    /// How many times the word is in the verse, but None if it's from a word table
    #[getter]
    fn occurrences(&self) -> Option<u16> { self.attributes.occurrences() }
    /// The chapter and verse that it's in, e.g., '1:3', but this is usually None for alignments because it's only needed for verse ranges
    #[getter]
    fn reference(&self, py: Python<'_>) -> PyResult<Option<&str>> { Ok(self.table_word(py)?.map_or_else(|| self.attributes.reference(), |word| chapter_verse(&word.position))) }

    /// The number of the row in the word table (or None if it's not from a word table)
    #[getter(tableRow)]
    fn table_row(&self) -> Option<u32> { self.row }
    /// The place in the original text, e.g., 'GEN_1:1w1' (or None)
    #[getter(sourcePosition)]
    fn source_position(&self, py: Python<'_>) -> PyResult<Option<&str>> { Ok(self.table_word(py)?.map_or_else(|| self.attributes.source_position(), |word| some(&word.position))) }
    /// The ID of the original word, e.g., '01xeN', or '00800100100036' in an Enhanced Resource (or None)
    #[getter(sourceID)]
    fn source_id(&self, py: Python<'_>) -> PyResult<Option<&str>> { Ok(self.table_word(py)?.map_or(self.id.as_deref(), |word| some(&word.source_id))) }

    #[getter]
    fn lemma(&self, py: Python<'_>) -> PyResult<Option<&str>> { Ok(self.table_word(py)?.map_or_else(|| self.attributes.lemma(), |word| some(&word.lemma))) }
    #[getter]
    fn gloss(&self, py: Python<'_>) -> PyResult<Option<&str>> { Ok(self.table_word(py)?.map_or_else(|| self.attributes.gloss(), |word| some(&word.gloss))) }
    /// The Strong's attribute exactly as it was in the source, e.g., 'c:H1961' (or None)
    #[getter(rawStrongs)]
    fn raw_strongs(&self, py: Python<'_>) -> PyResult<Option<&str>> { Ok(self.table_word(py)?.map_or_else(|| self.attributes.raw_strongs(), |word| some(&word.raw_strongs))) }
    #[getter(strongsNumbers)]
    fn strongs_numbers(&self, py: Python<'_>) -> PyResult<Vec<PyStrongsNumber>> { Ok(py_numbers(self.strongs(py)?)) }
    #[getter]
    fn prefixes(&self, py: Python<'_>) -> PyResult<Vec<String>> { Ok(self.strongs(py)?.prefixes.iter().map(|prefix| prefix.to_string()).collect()) }
    #[getter]
    fn morphology(&self, py: Python<'_>) -> PyResult<Option<&str>> { Ok(self.table_word(py)?.map_or_else(|| self.attributes.morphology().map(|(_, code)| code), |word| some(&word.morphology))) }
    /// e.g., 'OSHM', 'CNTR', or 'uW' (or an empty string if we can't tell)
    #[getter(morphologyScheme)]
    fn morphology_scheme(&self, py: Python<'_>) -> PyResult<&str> { Ok(self.table_word(py)?.map_or_else(|| self.attributes.morphology().map_or("", |(scheme, _)| scheme), |word| word.morphology_scheme)) }

    /// The parts of a Hebrew or Aramaic word, but only if the source shows them
    #[getter]
    fn morphemes(&self, py: Python<'_>) -> PyResult<Vec<PySourceMorpheme>> {
        Ok(self.table_word(py)?.map_or_else(|| morphemes_of(&self.attributes, self.attributes.content().unwrap_or("")), |word| word.morphemes.iter().map(|inner| PySourceMorpheme { inner: inner.clone() }).collect()))
    }
    /// The role from the word table (or None), e.g., 'S' for subject (Hebrew), or 'N' for noun (Greek)
    #[getter]
    fn role(&self, py: Python<'_>) -> PyResult<Option<&str>> { Ok(self.table_word(py)?.and_then(|word| some(&word.role))) }
    /// The tags from the word table, e.g., [('P','Abraham'),('Y','26')]
    ///
    /// In the OET tables, P is for people, L for locations, G for groups, E for events, T for topics, Y for years (negative ones are BC),
    ///     R for the row that a pronoun refers to, and F for a row that refers to this one.
    #[getter]
    fn tags(&self, py: Python<'_>) -> PyResult<Vec<(char, String)>> { Ok(self.table_word(py)?.map_or_else(Vec::new, |word| word.tags.clone())) }

    /// All the attributes (or the columns of the word table) exactly as they were in the source
    #[getter]
    fn attributes<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let Some(word) = self.table_word(py)? else { return attributes_dict(py, &self.attributes); };
        let dict = PyDict::new(py);
        for (name, value) in &word.columns { dict.set_item(name, value)?; }
        Ok(dict)
    }

    /// (This doesn't load the word table.)
    fn __repr__(&self) -> String {
        let parts = match (self.row, self.table_word.get()) {
            (Some(row), Some(Some(word))) => [format!("{row}"), word.text.clone(), word.raw_strongs.clone()].join(" "),
            (Some(row), _) => format!("{row}"),
            _ if self.id.is_some() => self.id.clone().unwrap_or_default(),
            _ => [self.attributes.content().unwrap_or(""), self.attributes.raw_strongs().unwrap_or("")].join(" "),
        };
        format!("SourceWord({})", parts.trim())
    }
}

/// Part of a line (or for a speech, it can be several lines) that has something to say about it, e.g., some added words, or a reference.
#[pyclass(name = "TextSpan", module = "bible_organisational_system", frozen, skip_from_py_object)]
#[derive(Debug, Clone)]
pub struct PyTextSpan {
    /// 'added' (from `\add` fields), 'parallelism' (only from ESFM), 'section' (a letter in a Hebrew text that shows a section break),
    ///     'reference' (to somewhere in the Bible, but only if the source says exactly where), 'link' (to anything else, e.g., a web page),
    ///     'speech' (the words of a speaker), or 'picture' (the place where one goes).
    #[pyo3(get)]
    kind: &'static str,
    /// This is an empty string if we don't know, e.g., only ESFM says why something was added.
    ///
    /// For 'added': 'reworded', 'traditionalName', 'changedNumber', 'referent' (used instead of a pronoun), 'pronoun' (used instead of a referent),
    ///     'impliedInfo', 'owner', 'elidedInfo', 'changedPerson', 'updatedMeasure', 'negated', 'directObject', 'article', or 'copula'.
    /// For 'parallelism': 'synonymous', 'antithetic', 'synthetic', or 'swappedClauses'.
    /// For 'section': 'open' (פ, petuhah), 'closed' (ס, setumah), or 'invertedNun' (׆).
    /// For 'speech': 'wordsOfJesus' if they're marked with `\wj`.
    #[pyo3(get)]
    subtype: &'static str,
    /// Did the translators mark it as less certain?
    #[pyo3(get, name = "isUncertain")]
    is_uncertain: bool,
    #[pyo3(get, name = "C")]
    chapter: String,
    #[pyo3(get, name = "V")]
    verse: String,
    /// The text without any ESFM codes (or for a picture, its caption)
    #[pyo3(get)]
    text: String,
    /// What a reference (e.g., 'MIC 6:8-9') or link (e.g., a web address) refers to, or an empty string for anything else
    #[pyo3(get)]
    target: String,
    /// The speaker (or an empty string if it's not a speech, or if it isn't known)
    #[pyo3(get)]
    who: String,
    /// The index of its line in the entries of the book
    #[pyo3(get, name = "entryIndex")]
    entry_index: usize,
    /// The index of the line where it ends (which is the same as entryIndex for everything except for longer speeches)
    #[pyo3(get, name = "endEntryIndex")]
    end_entry_index: usize,
    /// If it's inside a footnote, etc., this is the index of the note in the extras of the entry (otherwise None)
    #[pyo3(get, name = "noteIndex")]
    note_index: Option<usize>,
    /// Where it is in the clean text of the line or note (not including the code at the start of added words).
    ///     If it's in several lines, the second number is for the last line.
    #[pyo3(get)]
    span: (usize, usize),
    attributes: Option<Box<WordAttributes>>,
}

#[pymethods]
impl PyTextSpan {
    fn __repr__(&self) -> String {
        let subtype = format!("{}{}", if self.is_uncertain { "?" } else { "" }, self.subtype);
        let value = if self.target.is_empty() { &self.who } else { &self.target };
        format!("TextSpan({}:{} {}{}{subtype} {:?}{}{value})", self.chapter, self.verse, self.kind, if subtype.is_empty() { "" } else { " " }, self.text, if value.is_empty() { "" } else { " → " })
    }

    /// The first and last verses of a reference (which are often the same), as (BBB,C,V) where V is an empty string for a whole chapter.
    ///
    /// Returns None if it's not a reference, or if we don't understand its target.
    #[getter(targetRange)]
    fn target_range(&self) -> Option<(PyPlace, PyPlace)> {
        if self.kind == "reference" { py_parse_reference_target(&self.target) } else { None }
    }

    /// For pictures (with the USFM 3 names, e.g., 'src', 'size', 'loc', 'copy', and 'ref') and speeches. It's empty for anything else.
    #[getter]
    fn attributes<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        self.attributes.as_deref().map_or_else(|| Ok(PyDict::new(py)), |attributes| attributes_dict(py, attributes))
    }
}

type PyPlace = (&'static str, String, String);

/// Returns the first and last verses of a USFM or USX target, e.g., `MIC 6:8-9` gives (('MIC','6','8'),('MIC','6','9')).
///     The verse is an empty string for a whole chapter. Returns None if we don't understand it.
#[pyfunction]
#[pyo3(name = "parseReferenceTarget")]
pub fn py_parse_reference_target(target: &str) -> Option<(PyPlace, PyPlace)> {
    let owned = |(bbb, c, v): Place| (bbb, c.to_string(), v.to_string());
    notes::parse_target(target).map(|(start, end)| (owned(start), owned(end)))
}

/// A footnote, endnote, or cross-reference
#[pyclass(name = "BibleNote", module = "bible_organisational_system", frozen, skip_from_py_object)]
#[derive(Debug, Clone)]
pub struct PyBibleNote {
    inner: notes::Note,
    #[pyo3(get, name = "C")]
    chapter: String,
    #[pyo3(get, name = "V")]
    verse: String,
    /// Where the note goes in the clean text of the line (or None if we can't tell)
    #[pyo3(get)]
    position: Option<usize>,
    /// Any references or links that have a target
    #[pyo3(get)]
    references: Vec<PyTextSpan>,
}

#[pymethods]
impl PyBibleNote {
    /// 'f' (footnote), 'fe' (endnote), or 'x' (cross-reference), or for study notes: 'ef', 'efe', or 'ex'
    #[getter]
    fn marker(&self) -> &'static str { self.inner.marker }

    /// e.g., '+', '-', or 'a'
    #[getter]
    fn caller(&self) -> &str { &self.inner.caller }

    /// The category of a study note, e.g., 'People' (or an empty string)
    #[getter]
    fn category(&self) -> &str { &self.inner.category }

    /// The verse that the note says it's about, e.g., '1:3' (or an empty string)
    #[getter]
    fn origin(&self) -> &str { &self.inner.origin }

    /// The marker and the text of each part (except for the origin and the category), e.g., [('fk','truth:'),('ft','See')]
    #[getter]
    fn parts(&self) -> Vec<(String, String)> { self.inner.parts.iter().map(|(marker, text)| (marker.to_string(), text.clone())).collect() }

    /// All the parts together, without any formatting
    #[getter]
    fn text(&self) -> &str { &self.inner.text }

    /// The index of its line in the entries of the book
    #[getter(entryIndex)]
    fn entry_index(&self) -> usize { self.inner.entry_index }

    /// The index of the note in the extras of the entry
    #[getter(noteIndex)]
    fn note_index(&self) -> usize { self.inner.note_index }

    fn __repr__(&self) -> String { format!("BibleNote({}:{} {} {:?})", self.chapter, self.verse, self.inner.marker, self.inner.text) }
}

const SPAN_KINDS: [(SpanKind, &str); 7] = [
    (SpanKind::Added, "added"), (SpanKind::Parallelism, "parallelism"), (SpanKind::Section, "section"), (SpanKind::Reference, "reference"),
    (SpanKind::Link, "link"), (SpanKind::Speech, "speech"), (SpanKind::Picture, "picture"),
];

/// Removes the ESFM codes (word numbers, and the characters for the kinds of added words and parallel lines) from the USFM of one line.
#[pyfunction]
#[pyo3(name = "removeESFMCodes")]
pub fn py_remove_esfm_codes(text: &str) -> String { esfm::remove_codes(text) }

/// Returns a copy of the entries for ordinary exports, i.e., without anything that needs a word table to make sense of it:
///     no ESFM codes or control lines (like `\rem WORDTABLE`), and no links from Enhanced Resources.
///
/// Returns None if there wasn't anything like that.
#[pyfunction]
#[pyo3(name = "getEntriesWithoutTableLinks")]
pub fn py_get_entries_without_table_links(py: Python<'_>, entries: &PyInternalBibleEntryList) -> Option<PyInternalBibleEntryList> {
    let entries = &entries.inner;
    py.detach(|| companion_links::entries_without_table_links(entries)).map(|inner| PyInternalBibleEntryList { inner })
}

/// Some words that translate some original language words.
#[pyclass(name = "WordLink", module = "bible_organisational_system", frozen, skip_from_py_object)]
#[derive(Debug, Clone)]
pub struct PyWordLink {
    /// The link's index in the book
    #[pyo3(get)]
    index: usize,
    /// 'alignment' (unfoldingWord), 'wordTable' (ESFM word numbers), or 'wordID' (Enhanced Resources)
    #[pyo3(get)]
    origin: &'static str,
    /// The words in this book (which might be separated by other words, or be in more than one line)
    #[pyo3(get)]
    words: Vec<PyBibleWord>,
    /// The words along with any punctuation between them, but with ' & ' wherever they're separated by other words, e.g., 'sent & away'
    #[pyo3(get)]
    text: String,
    /// The original language words
    #[pyo3(get, name = "sourceWords")]
    source_words: Vec<PySourceWord>,
}

#[pymethods]
impl PyWordLink {
    fn __repr__(&self) -> String {
        let words: Vec<&str> = self.words.iter().map(|word| word.text.as_str()).collect();
        let sources: Vec<String> = self.source_words.iter().map(|word| word.attributes.content().map_or_else(|| word.row.map(|row| row.to_string()).or_else(|| word.id.clone()).unwrap_or("?".to_string()), str::to_string)).collect();
        let place = self.words.first().map_or(String::new(), |word| format!("{}:{} ", word.chapter, word.verse));
        format!("WordLink({place}{} = {})", words.join(" "), sources.join(" "))
    }
}

fn attributes_dict<'py>(py: Python<'py>, attributes: &WordAttributes) -> PyResult<Bound<'py, PyDict>> {
    let dict = PyDict::new(py);
    for (name, value) in attributes.iter() { dict.set_item(name, value)?; }
    Ok(dict)
}

/// Information about the words in a book, which is worked out from its entries.
#[pyclass(name = "BookAnnotations", module = "bible_organisational_system", frozen, skip_from_py_object)]
#[derive(Debug, Clone)]
pub struct PyBookAnnotations {
    inner: BookAnnotations,
    links: Option<Arc<WordLinks>>,
    word_table: OnceLock<Arc<WordTable>>, // Only for ESFM
    placed_links: OnceLock<PlacedLinks>, // Only made when needed
}

impl PyBookAnnotations {
    fn make_word(&self, index: usize, entries: &PyInternalBibleEntryList) -> PyBibleWord {
        let word = &self.inner.words()[index];
        let (chapter, verse) = self.inner.chapter_verse(word.entry_index());
        PyBibleWord {
            index,
            chapter: chapter.to_string(),
            verse: verse.to_string(),
            text: self.inner.word_text(index, &entries.inner),
            entry_index: word.entry_index(),
            note_index: word.note_index(),
            span: word.span(),
            source_id: self.inner.source_id(index).map(str::to_string),
            table_rows: self.inner.row_groups().of_word(index).to_vec(),
            joiner: self.inner.joiner(index).map_or(String::new(), String::from),
            target_ids: self.inner.target_groups().of_word(index).iter().map(|id| id.to_string()).collect(),
            reading: match self.inner.reading(index) { None => "", Some(Reading::Ketiv) => "ketiv", Some(Reading::Qere) => "qere" },
            attributes: self.inner.attributes(word).clone(),
            default_language: self.inner.default_language(),
        }
    }

    fn make_span(&self, index: usize, entries: &PyInternalBibleEntryList) -> PyTextSpan {
        let span = &self.inner.spans()[index];
        let (chapter, verse) = self.inner.chapter_verse(span.entry_index());
        let value_if = |is_wanted: bool| span.value.as_deref().filter(|_| is_wanted).unwrap_or("").to_string();
        PyTextSpan {
            kind: SPAN_KINDS.iter().find(|(kind, _)| *kind == span.kind).unwrap().1,
            subtype: span.subtype,
            is_uncertain: span.is_uncertain,
            chapter: chapter.to_string(),
            verse: verse.to_string(),
            text: self.inner.span_text(span, &entries.inner),
            target: value_if(matches!(span.kind, SpanKind::Reference | SpanKind::Link)),
            who: value_if(span.kind == SpanKind::Speech),
            entry_index: span.entry_index(),
            end_entry_index: span.end_entry_index(),
            note_index: span.note_index(),
            span: span.span(),
            attributes: span.attributes.clone(),
        }
    }

    fn make_link(&self, index: usize, origin: &'static str, words: &[usize], source_words: Vec<PySourceWord>, entries: &PyInternalBibleEntryList) -> PyWordLink {
        PyWordLink {
            index, origin, source_words,
            words: words.iter().map(|word| self.make_word(*word, entries)).collect(),
            text: self.inner.phrase(words, &entries.inner),
        }
    }

    fn links(&self, entries: &PyInternalBibleEntryList) -> Option<(&WordLinks, &PlacedLinks)> {
        let links = self.links.as_deref()?;
        Some((links, self.placed_links.get_or_init(|| PlacedLinks::new(links, &self.inner, &entries.inner))))
    }
}

/// The number of the word in the line, the milestones to go before it, and the ones to go after it
type Milestones = Vec<(usize, String, String)>;

/// (All the functions need the entries that this was made from.)
#[pymethods]
impl PyBookAnnotations {
    #[new]
    #[pyo3(signature = (entries, bos_book_code, word_links = None))]
    fn new(py: Python<'_>, entries: &PyInternalBibleEntryList, bos_book_code: &str, word_links: Option<&PyWordLinks>) -> Self {
        let (entries, links) = (&entries.inner, word_links.map(|links| links.inner.clone()));
        Self { inner: py.detach(|| BookAnnotations::new(entries, bos_book_code)), links, word_table: OnceLock::new(), placed_links: OnceLock::new() }
    }

    /// Does the book have an ESFM header?
    #[getter(isESFM)]
    fn is_esfm(&self) -> bool { self.inner.is_esfm() }

    /// The name of the file that the ESFM word numbers refer to (or None)
    #[getter(wordTableFilename)]
    fn word_table_filename(&self) -> Option<&str> { self.inner.word_table_filename() }

    #[getter(hasWordTable)]
    fn has_word_table(&self) -> bool { self.word_table.get().is_some() }

    /// Sets the word table for the ESFM word numbers. (This can only be done once.)
    #[pyo3(name = "setWordTable")]
    fn set_word_table(&self, word_table: &PyWordTable) -> PyResult<()> {
        self.word_table.set(word_table.inner.clone()).map_err(|_| PyValueError::new_err("There's already a word table"))
    }

    /// The number of words
    fn __len__(&self) -> usize { self.inner.words().len() }

    /// The number of different sets of attributes (as each one is only stored once)
    #[getter(numAttributeSets)]
    fn num_attribute_sets(&self) -> usize { self.inner.attribute_sets().len() }

    /// Gets the words in the book, or in a chapter, or in a verse.
    #[pyo3(name = "getWords", signature = (entries, chapter = None, verse = None))]
    fn get_words(&self, entries: &PyInternalBibleEntryList, chapter: Option<&str>, verse: Option<&str>) -> Vec<PyBibleWord> {
        match chapter {
            None => (0..self.inner.words().len()).map(|index| self.make_word(index, entries)).collect(),
            Some(chapter) => self.inner.word_indexes(chapter, verse).into_iter().map(|index| self.make_word(index, entries)).collect(),
        }
    }

    /// Gets the links in the book, or in a chapter, or in a verse.
    #[pyo3(name = "getWordLinks", signature = (entries, chapter = None, verse = None))]
    fn get_word_links(&self, entries: &PyInternalBibleEntryList, chapter: Option<&str>, verse: Option<&str>) -> Vec<PyWordLink> {
        let words = chapter.map(|chapter| self.inner.word_indexes(chapter, verse));
        let mut result = Vec::new();
        if let Some((links, placed)) = self.links(entries) {
            let indexes = words.as_ref().map_or_else(|| (0..links.links.len()).collect(), |words| placed.links_of_words(words));
            result.extend(indexes.into_iter().map(|index| {
                let source_words = links.links[index].iter().map(|source| {
                    PySourceWord::from_attributes(Arc::new(WordAttributes::parse(&links.sources[*source as usize])), self.inner.default_language())
                }).collect();
                self.make_link(index, "alignment", &placed.word_indexes(index), source_words, entries)
            }));
        }

        let mut first_index = self.links.as_ref().map_or(0, |links| links.links.len());
        let rows = self.inner.row_groups();
        let indexes = words.as_ref().map_or_else(|| (0..rows.len()).collect(), |words| rows.of_words(words));
        result.extend(indexes.into_iter().map(|index| {
            let (rows, words) = rows.get(index);
            let source_words = rows.iter().map(|row| PySourceWord::from_table(self.word_table.get().cloned(), *row, self.inner.default_language())).collect();
            self.make_link(first_index + index, "wordTable", &words.iter().map(|word| *word as usize).collect::<Vec<_>>(), source_words, entries)
        }));

        first_index += rows.len();
        let targets = self.inner.target_groups();
        let indexes = words.as_ref().map_or_else(|| (0..targets.len()).collect(), |words| targets.of_words(words));
        result.extend(indexes.into_iter().map(|index| {
            let (ids, words) = targets.get(index);
            let source_words = ids.iter().map(|id| PySourceWord::from_id(id, self.inner.default_language())).collect();
            self.make_link(first_index + index, "wordID", &words.iter().map(|word| *word as usize).collect::<Vec<_>>(), source_words, entries)
        }));
        result
    }

    /// Gets the added words, parallel lines, Hebrew section letters, references, links, speeches, and pictures
    ///     (or only one kind of them) in the book, or in a chapter, or in a verse.
    #[pyo3(name = "getSpans", signature = (entries, chapter = None, verse = None, kind = None))]
    fn get_spans(&self, entries: &PyInternalBibleEntryList, chapter: Option<&str>, verse: Option<&str>, kind: Option<&str>) -> PyResult<Vec<PyTextSpan>> {
        let kind = kind.map(|kind| SPAN_KINDS.iter().find(|(_, name)| *name == kind).map(|(kind, _)| *kind).ok_or_else(|| PyValueError::new_err(format!("Unknown kind of span: {kind:?}")))).transpose()?;
        let indexes = chapter.map_or_else(|| (0..self.inner.spans().len()).collect(), |chapter| self.inner.span_indexes(chapter, verse));
        Ok(indexes.into_iter().filter(|index| kind.is_none_or(|kind| self.inner.spans()[*index].kind == kind)).map(|index| self.make_span(index, entries)).collect())
    }

    /// Gets the footnotes, endnotes, and cross-references in the book, or in a chapter, or in a verse.
    #[pyo3(name = "getNotes", signature = (entries, chapter = None, verse = None))]
    fn get_notes(&self, entries: &PyInternalBibleEntryList, chapter: Option<&str>, verse: Option<&str>) -> Vec<PyBibleNote> {
        let ranges = chapter.map_or_else(|| vec![(0, usize::MAX)], |chapter| self.inner.entry_ranges(chapter, verse).map(|(first, next)| (first as usize, next as usize)).collect());
        ranges.into_iter().flat_map(|(first, next)| notes::notes(&entries.inner, first, next)).map(|mut note| {
            if self.inner.is_esfm() {
                for text in note.parts.iter_mut().map(|(_, text)| text).chain([&mut note.text]) { *text = esfm::remove_word_numbers(text).into_owned(); }
            }
            let (chapter, verse) = self.inner.chapter_verse(note.entry_index);
            PyBibleNote {
                chapter: chapter.to_string(),
                verse: verse.to_string(),
                position: notes::position(&entries.inner, &note),
                references: self.inner.spans_of_note(note.entry_index, note.note_index).map(|index| self.make_span(index, entries)).collect(),
                inner: note,
            }
        }).collect()
    }

    /// The number of runs of linked words that we couldn't find in the book (which should be zero)
    #[pyo3(name = "getNumLostLinks")]
    fn get_num_lost_links(&self, entries: &PyInternalBibleEntryList) -> usize {
        self.links(entries).map_or(0, |(links, placed)| links.runs.len() - placed.num_runs())
    }

    /// Gets the USFM of each line that has linked words, with the alignment milestones back in it, by the index of the line.
    ///
    /// Also returns the indexes of any lines where that wasn't possible.
    #[pyo3(name = "getAlignedTexts")]
    fn get_aligned_texts(&self, py: Python<'_>, entries: &PyInternalBibleEntryList) -> (HashMap<usize, String>, Vec<usize>) {
        py.detach(|| self.links(entries).map_or_else(Default::default, |(links, placed)| {
            let (texts, failed) = placed.full_texts(links, &self.inner, &entries.inner);
            (texts.into_iter().map(|(index, text)| (index, text.trim().to_string())).collect(), failed)
        }))
    }

    /// Gets the alignment milestones for each line that needs them, by the index of the line.
    #[pyo3(name = "getAlignmentMilestones")]
    fn get_alignment_milestones(&self, py: Python<'_>, entries: &PyInternalBibleEntryList) -> HashMap<usize, Milestones> {
        py.detach(|| self.links(entries).map_or_else(Default::default, |(links, placed)| placed.milestones(links, &self.inner, &[]).into_iter().collect()))
    }
}
