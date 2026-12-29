//! Python bindings for section index types.
//!
//! Provides backward-compatible APIs matching the Python classes:
//! - `InternalBibleBookSectionIndexEntry` — a single section entry
//! - `InternalBibleBookSectionIndex` — the section index collection

use pyo3::exceptions::{PyIndexError, PyKeyError, PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use bos_internals::{ChapterVerse, InternalBibleBookSectionIndex, SectionIndexEntry, verbosity_println};
use indexmap::IndexMap;
use rayon::prelude::*;

use crate::cv_index_bindings::PyInternalBibleEntryList;

/// A section index entry for a Bible book.
///
/// Each entry represents a section boundary and contains:
/// - endC, endV: End chapter and verse (inclusive)
/// - startIx, endIx: Start and end entry indices
/// - reasonMarker: The marker that started this section (e.g., "s1", "c")
/// - sectionName: The section heading text
/// - contextList: Context markers active at this point
#[pyclass(
    name = "InternalBibleBookSectionIndexEntry",
    module = "bible_organisational_system",
    from_py_object
)]
#[derive(Clone)]
pub struct PySectionIndexEntry {
    pub(crate) inner: SectionIndexEntry,
}

#[pymethods]
#[allow(non_snake_case)]
impl PySectionIndexEntry {
    /// Create a new section index entry.
    ///
    /// Args:
    ///     endC: End chapter number string
    ///     endV: End verse number string
    ///     startIx: Start entry index
    ///     entryCount: Number of entries in the section
    ///     reasonMarker: Marker that started this section
    ///     sectionName: Section heading text
    ///     contextList: Optional list of context markers
    #[new]
    #[pyo3(signature = (end_c, end_v, start_ix, entry_count, reason_marker, section_name, context_list=None))]
    fn new(
        end_c: &str,
        end_v: &str,
        start_ix: u32,
        entry_count: u16,
        reason_marker: &str,
        section_name: &str,
        context_list: Option<Vec<String>>,
    ) -> Self {
        let ctx = context_list.unwrap_or_default().into_iter().map(|s| s.into()).collect();
        Self {
            inner: SectionIndexEntry::new(end_c, end_v, start_ix, entry_count, reason_marker, section_name, ctx),
        }
    }

    fn __getnewargs__(&self) -> (String, String, u32, u16, String, String, Option<Vec<String>>) {
        (
            self.inner.end_chapter_num_str().to_string(),
            self.inner.end_verse_num_str().to_string(),
            self.inner.start_index() as u32,
            self.inner.entry_count() as u16,
            self.inner.reason_marker().to_string(),
            self.inner.section_name().to_string(),
            Some(self.inner.context().iter().map(|s| s.to_string()).collect()),
        )
    }

    // --- Properties (matching Python attribute access) ---

    #[getter]
    fn endC(&self) -> &str {
        self.inner.end_chapter_num_str()
    }

    #[getter]
    fn endV(&self) -> &str {
        self.inner.end_verse_num_str()
    }

    #[getter]
    fn startIx(&self) -> u32 {
        self.inner.start_index() as u32
    }

    #[getter]
    fn endIx(&self) -> usize {
        self.inner.start_index() + self.inner.entry_count() - 1
    }

    #[getter]
    fn reasonMarker(&self) -> &str {
        self.inner.reason_marker()
    }

    #[getter]
    fn sectionName(&self) -> &str {
        self.inner.section_name()
    }

    #[getter]
    fn contextList(&self) -> Vec<String> {
        self.inner.context().iter().map(|s| s.to_string()).collect()
    }

    // --- camelCase getter methods (Python backward compat) ---

    /// Get end chapter and verse as (str, str) tuple.
    fn getEndCV(&self) -> (String, String) {
        (
            self.inner.end_chapter_num_str().to_string(),
            self.inner.end_verse_num_str().to_string(),
        )
    }

    /// Get start entry index.
    fn getStartIndex(&self) -> usize {
        self.inner.start_index()
    }

    /// Get end entry index (inclusive).
    fn getEndIndex(&self) -> usize {
        self.inner.start_index() + self.inner.entry_count() - 1
    }

    /// Get entry count (endIx + 1 - startIx).
    fn getEntryCount(&self) -> usize {
        self.inner.entry_count()
    }

    /// Get context markers list.
    fn getContextList(&self) -> Vec<String> {
        self.inner.context().iter().map(|s| s.to_string()).collect()
    }

    /// Get section name and reason marker as (str, str) tuple.
    fn getSectionNameReason(&self) -> (String, String) {
        let (name, reason) = self.inner.section_name_reason();
        (name.to_string(), reason.to_string())
    }

    // --- Standard Python methods ---

    fn __len__(&self) -> usize {
        7
    }

    fn __getitem__(&self, py: Python<'_>, key_index: isize) -> PyResult<Py<PyAny>> {
        match key_index {
            0 => Ok(self.inner.end_chapter_num_str().into_pyobject(py)?.into_any().unbind()),
            1 => Ok(self.inner.end_verse_num_str().into_pyobject(py)?.into_any().unbind()),
            2 => Ok(self.inner.start_index().into_pyobject(py)?.into_any().unbind()),
            3 => Ok(self.inner.entry_count().into_pyobject(py)?.into_any().unbind()),
            4 => Ok(self.inner.reason_marker().into_pyobject(py)?.into_any().unbind()),
            5 => Ok(self.inner.section_name().into_pyobject(py)?.into_any().unbind()),
            6 => {
                let ctx: Vec<String> = self.inner.context().iter().map(|s| s.to_string()).collect();
                Ok(ctx.into_pyobject(py)?.into_any().unbind())
            }
            _ => Err(PyIndexError::new_err("Index out of range")),
        }
    }

    fn __repr__(&self) -> String {
        format!(
            "InternalBibleBookSectionIndexEntry object: (inclusive) endCV={}:{} ix={}\u{2013}{} (cnt={}) {}='{}'{}",
            self.inner.end_chapter_num_str(),
            self.inner.end_verse_num_str(),
            self.inner.start_index(),
            self.inner.entry_count(),
            self.inner.end_index(),
            self.inner.reason_marker(),
            self.inner.section_name(),
            if self.inner.context().is_empty() {
                String::new()
            } else {
                let ctx: Vec<String> = self.inner.context().iter().map(|s| s.to_string()).collect();
                format!(" ctxt={:?}", ctx)
            }
        )
    }

    fn __str__(&self) -> String {
        self.__repr__()
    }
}

impl From<SectionIndexEntry> for PySectionIndexEntry {
    fn from(inner: SectionIndexEntry) -> Self {
        Self { inner }
    }
}

impl From<&SectionIndexEntry> for PySectionIndexEntry {
    fn from(inner: &SectionIndexEntry) -> Self {
        Self { inner: inner.clone() }
    }
}

/// Section index for a Bible book.
///
/// Maps section starting points (C:V) to section entries.
/// Accepts (str, str) tuples for keys.
#[pyclass(name = "InternalBibleBookSectionIndex", module = "bible_organisational_system")]
pub struct PyInternalBibleBookSectionIndex {
    pub(crate) inner: InternalBibleBookSectionIndex,
}


#[pymethods]
#[allow(non_snake_case)]
impl PyInternalBibleBookSectionIndex {
    /// Create a new empty section index.
    #[new]
    fn new(work_name: &str, bos_book_code: &str) -> Self {
        Self {
            inner: InternalBibleBookSectionIndex::new(work_name, bos_book_code),
        }
    }

    // Pickle needs args for _new_ before it can call _setstate_
    fn __getnewargs__(&self) -> (String, String) {
        (
            self.inner.work_name().to_string(),
            self.inner.bos_book_code().to_string(),
        )
    }

    // === Properties ===

    #[getter(workName)]
    fn work_name(&self) -> &str {
        self.inner.work_name()
    }

    #[getter(BBB)]
    fn bbb(&self) -> &str {
        self.inner.bos_book_code()
    }

    #[getter(_indexedFlag)]
    fn indexed_flag(&self) -> bool {
        self.inner.is_indexed()
    }

    #[getter(givenBibleEntries)]
    fn given_bible_entries(&self) -> PyInternalBibleEntryList {
        PyInternalBibleEntryList::from(self.inner.entries().clone())
    }

    // === Python protocol methods ===

    fn __len__(&self) -> usize {
        self.inner.len()
    }

    fn __contains__(&self, key: (String, String)) -> bool {
        let cv = ChapterVerse::new(&key.0, &key.1);
        self.inner.contains(&cv)
    }

    fn __getitem__(&self, key: (String, String)) -> PyResult<PySectionIndexEntry> {
        let cv = ChapterVerse::new(&key.0, &key.1);
        self.inner
            .get_index_entry(&cv)
            .map(PySectionIndexEntry::from)
            .ok_or_else(|| PyKeyError::new_err(format!("({:?}, {:?})", key.0, key.1)))
    }

    fn __iter__(slf: PyRef<'_, Self>) -> PySectionIndexIter {
        let keys: Vec<(String, String)> = slf
            .inner
            .iter()
            .map(|(cv, _)| (cv.chapter().to_string(), cv.verse().to_string()))
            .collect();
        PySectionIndexIter { keys, index: 0 }
    }

    fn items(&self) -> Vec<((String, String), PySectionIndexEntry)> {
        self.inner
            .iter()
            .map(|(cv, entry)| {
                (
                    (cv.chapter().to_string(), cv.verse().to_string()),
                    PySectionIndexEntry::from(entry),
                )
            })
            .collect()
    }

    // === camelCase methods (Python backward compat) ===

    /// Build the section index from processed entries.
    fn makeBookSectionIndex<'py>(&mut self, _py: Python<'py>, entries: &PyInternalBibleEntryList) -> PyResult<()> {
        verbosity_println!(3, "Building section index for {} {}…", self.inner.work_name(), self.inner.bos_book_code());
        self.inner
            .build(entries.inner.clone())
            .map_err(|e| PyValueError::new_err(e.to_string()))
    }

    /// Get entries for a section by (C,V) key.
    fn getSectionEntries<'py>(&self, py: Python<'py>, key: (String, String)) -> PyResult<Bound<'py, PyInternalBibleEntryList>> {
        let cv = ChapterVerse::new(&key.0, &key.1);
        let entries = self.inner
            .get_section_entries(&cv)
            .map_err(|_| PyKeyError::new_err(format!("({:?}, {:?})", key.0, key.1)))?;
        Bound::new(py, PyInternalBibleEntryList::from(entries))
    }

    /// Get section entries with context markers.
    fn getSectionEntriesWithContext<'py>(&self, py: Python<'py>, key: (String, String)) -> PyResult<(Bound<'py, PyInternalBibleEntryList>, Vec<String>)> {
        let cv = ChapterVerse::new(&key.0, &key.1);
        let (entries, context) = self.inner
            .get_section_entries_with_context(&cv)
            .map_err(|_| PyKeyError::new_err(format!("({:?}, {:?})", key.0, key.1)))?;
        
        Ok((
            Bound::new(py, PyInternalBibleEntryList::from(entries))?,
            context.into_iter().map(|s| s.to_string()).collect(),
        ))
    }

    fn __repr__(&self) -> String {
        if self.inner.is_indexed() {
            format!(
                "InternalBibleBookSectionIndex object for {}:\n  {} index entries created from {} data entries",
                self.inner.bos_book_code(),
                self.inner.len(),
                self.inner.entries().len(),
            )
        } else {
            format!(
                "InternalBibleBookSectionIndex object for {}:\n  Index is empty",
                self.inner.bos_book_code(),
            )
        }
    }

    fn __str__(&self) -> String {
        self.__repr__()
    }

    // Pickling support using rkyv zero-copy serialization.
    // We pickle self.inner (the Rust struct) instead of the PyO3 wrapper.
    fn __getstate__(&self, py: Python) -> PyResult<Py<PyAny>> {
        let bytes = rkyv::to_bytes::<rkyv::rancor::Error>(&self.inner)
            .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
        Ok(PyBytes::new(py, &bytes).into())
    }

    fn __setstate__(&mut self, state: &Bound<'_, PyAny>) -> PyResult<()> {
        let bytes = crate::pickle_state::rkyv_bytes_from_state(state.extract::<&[u8]>()?)?;
        self.inner = rkyv::from_bytes::<InternalBibleBookSectionIndex, rkyv::rancor::Error>(bytes)
            .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
        self.inner.remove_word_numbers_from_clean_text(); // In case it's from an older version
        self.inner.share_contexts();
        Ok(())
    }
}

/// Iterator for PyInternalBibleBookSectionIndex, yields (C, V) string tuples.
#[pyclass]
pub struct PySectionIndexIter {
    keys: Vec<(String, String)>,
    index: usize,
}

#[pymethods]
impl PySectionIndexIter {
    fn __iter__(slf: PyRef<'_, Self>) -> PyRef<'_, Self> {
        slf
    }

    fn __next__(&mut self) -> Option<(String, String)> {
        let key = self.keys.get(self.index)?.clone();
        self.index += 1;
        Some(key)
    }
}

/// Build section indexes for all books in parallel.
#[pyfunction]
#[pyo3(name = "buildBibleSectionIndexes")]
pub fn py_build_bible_section_indexes<'py>(
    py: Python<'py>,
    books_dict: &Bound<'py, pyo3::types::PyDict>,
    work_name: &str,
) -> PyResult<Bound<'py, pyo3::types::PyDict>> {
    let mut books = IndexMap::new();
    for (key, value) in books_dict.iter() {
        let bbb: String = key.extract()?;
        let py_list: PyRef<PyInternalBibleEntryList> = value.extract()?;
        books.insert(bbb, py_list.inner.clone());
    }

    let results: IndexMap<String, InternalBibleBookSectionIndex> = books
        .into_par_iter()
        .map(|(bbb, entries)| {
            let mut index = InternalBibleBookSectionIndex::new(work_name, &bbb);
            let _ = index.build(entries);
            (bbb, index)
        })
        .collect();

    let dict = pyo3::types::PyDict::new(py);
    for (bbb, index) in results {
        dict.set_item(bbb, Bound::new(py, PyInternalBibleBookSectionIndex { inner: index })?)?;
    }
    Ok(dict)
}

#[cfg(test)]
mod tests {

    use super::*;
    use std::fs::File;
    use std::io::{BufRead, BufReader};

    #[test]
    #[ignore = "Test not finished yet"]
    fn test_oet_rv_haggai_section_indexing() {
        let file_path = "../../Tests/DataFilesForTests/OET-RV/OET-RV_HAG.ESFM";
        let file = File::open(file_path).expect("Could not open OET-RV Haggai ESFM file");
        let reader = BufReader::new(file);

        let mut raw_lines = Vec::new();
        for line in reader.lines() {
            let line = line.expect("Could not read line");
            if line.trim().is_empty() {
                continue;
            }
            let (marker, text) = match line.split_once(' ') {
                Some((m, t)) => (m, t),
                None => (line.as_str(), ""),
            };
            let marker = marker.strip_prefix('\\').unwrap_or(marker);
            raw_lines.push((marker.to_string(), text.to_string()));
        }
        
        // Results should match test_data/OET-RV_HAG_rawLines.txt
        let original_count = raw_lines.len();
        // println!("Original lines read: {}", original_count);
        assert_eq!(original_count, 81, "Expected 81 raw lines in Haggai OET-RV ESFM file");

        let options = crate::processing::ProcessLinesOptions::default();
        let _processed = crate::processing::process_lines(raw_lines, "HAG", "OET-RV", &options);
        // println!("Final OET-RV Haggai processed line entries: {}", processed.len());

        let _section_index  = PyInternalBibleBookSectionIndex::new("OET-RV", "HAG");
        println!("This test is UNFINISHED: Section index building and lookup not yet implemented for OET-RV Haggai");
        // section_index.build(pyo3::Python::<'_>, &PyInternalBibleEntryList::from(processed.clone())).expect("Failed to build section index for OET-RV Haggai");

        // let _ = index.getChapterEntriesWithContext("-1").expect("Failed to get chapter entries with context for Haggai intro");
    }
}
