//! Python bindings for Bible export pipelines.

use pyo3::prelude::*;
use pyo3::types::{PyDict, PySet};
use std::collections::HashMap;
use std::path::Path;
use crate::cv_index_bindings::PyInternalBibleEntryList;
use crate::extras_bindings::PyInternalBibleExtraList;
use bos_internals::inline_markup::{Keep, remove_milestones_and_attributes, remove_milestones_and_attributes_with_extras};
use bos_internals::export::{export_to_text, export_to_html5, FigureHtml};
use bos_internals::published_numbers::with_published_verse_numbers;
use std::borrow::Cow;

/// Python-accessible wrapper for `export_to_text`.
#[pyfunction]
#[pyo3(name = "exportToText")]
pub fn py_export_to_text<'py>(
    py: Python<'py>,
    books_dict: &Bound<'py, PyDict>,
    output_path_str: &str,
    column_width: usize,
) -> PyResult<Bound<'py, PySet>> {
    let mut books = HashMap::new();
    for (key, value) in books_dict.iter() {
        let bbb: String = key.extract()?;
        let processed_lines_py = value.getattr("_processedLines")?;
        let entry_list_ref: PyRef<PyInternalBibleEntryList> = processed_lines_py.extract()?;
        books.insert(bbb, entry_list_ref.inner.clone());
    }

    let output_path = Path::new(output_path_str);
    let ignored_markers = py.detach(move || {
        export_to_text(&books, output_path, column_width)
    })
    .map_err(|e| pyo3::exceptions::PyRuntimeError::new_err(e.to_string()))?;

    let py_set = PySet::new(py, &ignored_markers)?;
    Ok(py_set)
}

/// Python-accessible wrapper for `export_to_html5`.
///
/// The figures have the contents of each \fig field as the keys, and then (True, HTML for the picture)
///     or (False, caption) if we only want to show the caption (as a footnote).
#[pyfunction]
#[pyo3(name = "exportToHtml5", signature = (books_dict, output_path_str, bible_name, book_order, book_names_dict, filename_dict_py, control_dict_py,
                                            program_name, program_version, today_str, xref_callback, figures=None))]
pub fn py_export_to_html5<'py>(
    py: Python<'py>,
    books_dict: &Bound<'py, PyDict>,
    output_path_str: &str,
    bible_name: &str,
    book_order: Vec<String>,
    book_names_dict: &Bound<'py, PyDict>,
    filename_dict_py: &Bound<'py, PyDict>,
    control_dict_py: &Bound<'py, PyDict>,
    program_name: &str,
    program_version: &str,
    today_str: &str,
    xref_callback: Option<Py<PyAny>>,
    figures: Option<HashMap<String, (bool, String)>>,
) -> PyResult<(Bound<'py, PySet>, Bound<'py, PySet>)> {
    let mut books = HashMap::new();
    for (key, value) in books_dict.iter() {
        let bbb: String = key.extract()?;
        let processed_lines_py = value.getattr("_processedLines")?;
        let entry_list_ref: PyRef<PyInternalBibleEntryList> = processed_lines_py.extract()?;
        books.insert(bbb, entry_list_ref.inner.clone());
    }

    let mut book_names = HashMap::new();
    for (key, value) in book_names_dict.iter() {
        let bbb: String = key.extract()?;
        let name: String = value.extract()?;
        book_names.insert(bbb, name);
    }

    let mut filename_dict = HashMap::new();
    for (key, value) in filename_dict_py.iter() {
        let bbb: String = key.extract()?;
        let filename: String = value.extract()?;
        filename_dict.insert(bbb, filename);
    }

    let mut control_dict = HashMap::new();
    for (key, value) in control_dict_py.iter() {
        let opt_name: String = key.extract()?;
        let opt_val: String = value.extract()?;
        control_dict.insert(opt_name, opt_val);
    }

    let output_path = Path::new(output_path_str);
    let figures: HashMap<String, FigureHtml> = figures.unwrap_or_default().into_iter()
        .map(|(figure_text, (is_picture, text))| (figure_text, if is_picture { FigureHtml::Picture(text) } else { FigureHtml::Caption(text) }))
        .collect();

    let xref_cb: Option<Box<dyn Fn(&str, &str) -> String + Sync>> = xref_callback.map(|cb| {
        let box_fn: Box<dyn Fn(&str, &str) -> String + Sync> = Box::new(move |text: &str, bbb: &str| -> String {
            Python::attach(|py| {
                if let Ok(res) = cb.call1(py, (text, bbb)) {
                    if let Ok(res_str) = res.extract::<String>(py) {
                        return res_str;
                    }
                }
                text.to_string()
            })
        });
        box_fn
    });
    let xref_cb_ref = xref_cb.as_ref().map(|cb| &**cb as &(dyn Fn(&str, &str) -> String + Sync));

    let res = py.detach(move || {
        export_to_html5(
            &books,
            output_path,
            bible_name,
            &book_order,
            &book_names,
            &filename_dict,
            &control_dict,
            program_name,
            program_version,
            today_str,
            xref_cb_ref,
            &figures,
        )
    });
    let (ignored, unhandled) = res.map_err(|e| pyo3::exceptions::PyRuntimeError::new_err(e.to_string()))?;

    let py_ignored = PySet::new(py, &ignored)?;
    let py_unhandled = PySet::new(py, &unhandled)?;
    
    Ok((py_ignored, py_unhandled))
}

/// Remove milestones, attributes (except those of word fields), and custom markers from the text of a line and from inside its notes,
///     and adjust the indexes of the extras to suit.
///
/// Normally only the text of references is left, but keepReferences leaves them with their targets, e.g., `\ref 6:8|MIC 6:8\ref*`.
/// Custom markers, e.g., `\zuntr DOM\zuntr*`, are for formats that have a place for them, so keepCustomMarkers leaves those.
#[pyfunction]
#[pyo3(name = "removeMilestonesAndAttributes", signature = (text, extras=None, keepReferences=false, keepCustomMarkers=false))]
#[allow(non_snake_case)]
pub fn py_remove_milestones_and_attributes<'py>(
    py: Python<'py>,
    text: &str,
    extras: Option<Bound<'py, PyInternalBibleExtraList>>,
    keepReferences: bool,
    keepCustomMarkers: bool,
) -> PyResult<(String, Option<Bound<'py, PyInternalBibleExtraList>>)> {
    let keep = Keep { references: keepReferences, custom_markers: keepCustomMarkers, ..Keep::WORDS };
    let Some(extras) = extras else { return Ok((remove_milestones_and_attributes(text, keep).into_owned(), None)); };
    let (new_text, new_extras) = remove_milestones_and_attributes_with_extras(text, &extras.borrow().inner, keep);
    let new_extras = match new_extras {
        Some(inner) => Bound::new(py, PyInternalBibleExtraList { inner })?,
        None => extras,
    };
    Ok((new_text.into_owned(), Some(new_extras)))
}

/// Get the entries with the published verse numbers ready for exports that people read, i.e.,
///     in a vp# entry before the v entry if the number is at the start of a verse, or else in the text as a \va field.
/// (Returns the same list if there aren't any published verse numbers.)
#[pyfunction]
#[pyo3(name = "withPublishedVerseNumbers")]
pub fn py_with_published_verse_numbers<'py>(
    py: Python<'py>,
    entries: Bound<'py, PyInternalBibleEntryList>,
) -> PyResult<Bound<'py, PyInternalBibleEntryList>> {
    let new_entries = match with_published_verse_numbers(&entries.borrow().inner) {
        Cow::Borrowed(_) => None,
        Cow::Owned(inner) => Some(inner),
    };
    match new_entries {
        Some(inner) => Bound::new(py, PyInternalBibleEntryList { inner }),
        None => Ok(entries),
    }
}
