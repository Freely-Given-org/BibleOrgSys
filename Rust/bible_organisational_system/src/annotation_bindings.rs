//! Python bindings for the words of a book and their Strong's numbers.

use std::sync::Arc;
use bos_internals::annotations::{BookAnnotations, WordAttributes};
use bos_internals::strongs::{Strongs, StrongsNumber};
use pyo3::exceptions::PyValueError;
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

/// A word with attributes, e.g., a lemma or a Strong's number.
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

    /// All the attributes (except for the word ID) exactly as they were in the source
    #[getter]
    fn attributes<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let dict = PyDict::new(py);
        for (name, value) in self.attributes.iter() { dict.set_item(name, value)?; }
        Ok(dict)
    }

    fn __repr__(&self) -> String {
        let attributes: Vec<String> = self.attributes.iter().map(|(name, value)| format!("{name}=\"{value}\"")).collect();
        format!("BibleWord({}:{} {} {})", self.chapter, self.verse, self.text, attributes.join(" "))
    }
}

/// Information about the words in a book, which is worked out from its entries.
#[pyclass(name = "BookAnnotations", module = "bible_organisational_system", frozen, skip_from_py_object)]
#[derive(Debug, Clone)]
pub struct PyBookAnnotations {
    inner: BookAnnotations,
}

#[pymethods]
impl PyBookAnnotations {
    #[new]
    #[pyo3(signature = (entries, bos_book_code))]
    fn new(py: Python<'_>, entries: &PyInternalBibleEntryList, bos_book_code: &str) -> Self {
        let entries = &entries.inner;
        Self { inner: py.detach(|| BookAnnotations::new(entries, bos_book_code)) }
    }

    /// The number of words
    fn __len__(&self) -> usize { self.inner.words().len() }

    /// The number of different sets of attributes (as each one is only stored once)
    #[getter(numAttributeSets)]
    fn num_attribute_sets(&self) -> usize { self.inner.attribute_sets().len() }

    /// Gets the words in the book, or in a chapter, or in a verse. (The entries must be the ones that this was made from.)
    #[pyo3(name = "getWords", signature = (entries, chapter = None, verse = None))]
    fn get_words(&self, entries: &PyInternalBibleEntryList, chapter: Option<&str>, verse: Option<&str>) -> Vec<PyBibleWord> {
        let make_word = |index: usize| {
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
                attributes: self.inner.attributes(word).clone(),
                default_language: self.inner.default_language(),
            }
        };
        match chapter {
            None => (0..self.inner.words().len()).map(make_word).collect(),
            Some(chapter) => self.inner.word_indexes(chapter, verse).into_iter().map(make_word).collect(),
        }
    }
}
