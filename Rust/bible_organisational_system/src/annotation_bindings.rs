//! Python bindings for the words of a book, their Strong's numbers, and their links to original language words.

use std::collections::HashMap;
use std::sync::{Arc, OnceLock};
use bos_internals::annotations::{BookAnnotations, WordAttributes};
use bos_internals::strongs::{Strongs, StrongsNumber};
use bos_internals::word_links::{PlacedLinks, Run, WordLinks};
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
        attributes_dict(py, &self.attributes)
    }

    fn __repr__(&self) -> String {
        let attributes: Vec<String> = self.attributes.iter().map(|(name, value)| format!("{name}=\"{value}\"")).collect();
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

/// A word in the original language that has been linked to
#[pyclass(name = "SourceWord", module = "bible_organisational_system", frozen, skip_from_py_object)]
#[derive(Debug, Clone)]
pub struct PySourceWord {
    attributes: Arc<WordAttributes>,
    default_language: char,
}

#[pymethods]
impl PySourceWord {
    /// The Hebrew, Aramaic, or Greek word itself (or None)
    #[getter]
    fn text(&self) -> Option<&str> { self.attributes.content() }
    /// Which one it is, if the word is more than once in the verse (starting from one)
    #[getter]
    fn occurrence(&self) -> Option<u16> { self.attributes.occurrence() }
    /// How many times the word is in the verse
    #[getter]
    fn occurrences(&self) -> Option<u16> { self.attributes.occurrences() }
    /// The chapter and verse that it's in, e.g., '1:3', but this is usually None because it's only needed for verse ranges
    #[getter]
    fn reference(&self) -> Option<&str> { self.attributes.reference() }

    #[getter]
    fn lemma(&self) -> Option<&str> { self.attributes.lemma() }
    /// The Strong's attribute exactly as it was in the source, e.g., 'c:H1961' (or None)
    #[getter(rawStrongs)]
    fn raw_strongs(&self) -> Option<&str> { self.attributes.raw_strongs() }
    #[getter(strongsNumbers)]
    fn strongs_numbers(&self) -> Vec<PyStrongsNumber> { py_numbers(self.attributes.strongs(self.default_language)) }
    #[getter]
    fn prefixes(&self) -> Vec<String> { self.attributes.strongs(self.default_language).prefixes.iter().map(|prefix| prefix.to_string()).collect() }
    #[getter]
    fn morphology(&self) -> Option<&str> { self.attributes.morphology().map(|(_, code)| code) }
    #[getter(morphologyScheme)]
    fn morphology_scheme(&self) -> &str { self.attributes.morphology().map_or("", |(scheme, _)| scheme) }

    /// All the attributes exactly as they were in the source
    #[getter]
    fn attributes<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> { attributes_dict(py, &self.attributes) }

    fn __repr__(&self) -> String {
        format!("SourceWord({} {})", self.attributes.content().unwrap_or(""), self.attributes.raw_strongs().unwrap_or("")).replace(" )", ")")
    }
}

/// Some words that translate some original language words.
#[pyclass(name = "WordLink", module = "bible_organisational_system", frozen, skip_from_py_object)]
#[derive(Debug, Clone)]
pub struct PyWordLink {
    /// The link's index in the book
    #[pyo3(get)]
    index: usize,
    /// The words in this book (which might be separated by other words, or be in more than one line)
    #[pyo3(get)]
    words: Vec<PyBibleWord>,
    /// The original language words
    #[pyo3(get, name = "sourceWords")]
    source_words: Vec<PySourceWord>,
}

#[pymethods]
impl PyWordLink {
    fn __repr__(&self) -> String {
        let words: Vec<&str> = self.words.iter().map(|word| word.text.as_str()).collect();
        let sources: Vec<&str> = self.source_words.iter().map(|word| word.attributes.content().unwrap_or("?")).collect();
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
            attributes: self.inner.attributes(word).clone(),
            default_language: self.inner.default_language(),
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
        Self { inner: py.detach(|| BookAnnotations::new(entries, bos_book_code)), links, placed_links: OnceLock::new() }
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
        let Some((links, placed)) = self.links(entries) else { return Vec::new(); };
        let indexes = chapter.map_or_else(|| (0..links.links.len()).collect(), |chapter| placed.links_of_words(&self.inner.word_indexes(chapter, verse)));
        indexes.into_iter().map(|index| PyWordLink {
            index,
            words: placed.word_indexes(index).into_iter().map(|word| self.make_word(word, entries)).collect(),
            source_words: links.links[index].iter().map(|source| PySourceWord {
                attributes: Arc::new(WordAttributes::parse(&links.sources[*source as usize])),
                default_language: self.inner.default_language(),
            }).collect(),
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
