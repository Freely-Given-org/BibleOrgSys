//! Python bindings for OSIS XML parsing.

use pyo3::prelude::*;
use pyo3::types::PyDict;
use bos_internals::osis::parse_osis;
use std::path::Path;

#[pyfunction]
#[pyo3(name = "parseOsis")]
pub fn py_parse_osis<'py>(
    py: Python<'py>,
    path: &str,
) -> PyResult<Bound<'py, PyDict>> {
    let results = parse_osis(Path::new(path))
        .map_err(|e| pyo3::exceptions::PyRuntimeError::new_err(e.to_string()))?;

    let dict = PyDict::new(py);
    
    // Metadata
    let metadata_dict = PyDict::new(py);
    for (k, v) in results.metadata {
        metadata_dict.set_item(k, v)?;
    }
    dict.set_item("metadata", metadata_dict)?;
    dict.set_item("otherWorks", results.other_works)?;
    let mut header_fields = Vec::new();
    for field in results.header_fields {
        let field_dict = PyDict::new(py);
        field_dict.set_item("work", field.work)?;
        field_dict.set_item("tag", field.tag)?;
        field_dict.set_item("text", field.text)?;
        field_dict.set_item("attributes", field.attributes.into_iter().collect::<std::collections::HashMap<_, _>>())?;
        header_fields.push(field_dict);
    }
    dict.set_item("headerFields", header_fields)?;

    // Books
    let books_dict = PyDict::new(py);
    for (bbb, lines) in results.books {
        books_dict.set_item(bbb, lines)?;
    }
    dict.set_item("books", books_dict)?;

    // Load errors
    let load_errors_dict = PyDict::new(py);
    for (bbb, errors) in results.load_errors {
        load_errors_dict.set_item(bbb, errors)?;
    }
    dict.set_item("loadErrors", load_errors_dict)?;

    // Information that we couldn't store (a list because a BBB can occur more than once)
    dict.set_item("notKeptInBooks", results.not_kept_in_books)?;
    dict.set_item("notKeptOutsideBooks", results.not_kept_outside_books)?;

    Ok(dict)
}
