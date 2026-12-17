//WARNINGS_GO_HERE

//! Module handling USFM3Markers.
//! See http://ubsicap.github.io/usfm/
// Converted from Python to Rust by Gemini AI, May 2026 by RJH.

#![allow(non_snake_case)]

use phf::phf_map;
use compact_str::{CompactString, format_compact};
use std::collections::HashMap;
use std::error::Error;
use std::fmt;

/// STATIC USFM TABLES

/// Markers that are often ignored in USFM headers.
pub static OFTEN_IGNORED_USFM_HEADER_MARKERS: &[&str] = &[ "id","usfm","ide", "sts","h", "toc1","toc2","toc3", "cl¤", "rem" ];

/// All possible title markers, including numbered variants.
pub static USFM_ALL_TITLE_MARKERS: &[&str] = &[ "mt","mt1","mt2","mt3","mt4", "mte","mte1","mte2",
                      "imt","imt1","imt2","imt3","imt4", "imte","imte1","imte2" ];

/// Markers used specifically in introductions.
pub static USFM_INTRODUCTION_PARAGRAPH_MARKERS: &[&str] = &[ "ip","ipi", "im","imi", "ipq","imq","ipr","ipc",
                            "iq","iq1","iq2","iq3",
                           "iot", "io","io1","io2","io3","io4", "ili","ili1","ili2",
                           "iex","iqt" ]; // Doesn't include ie

/// All introduction markers including titles and headings.
pub static USFM_ALL_INTRODUCTION_MARKERS: &[&str] = &[
    "imt","imt1","imt2","imt3","imt4", "imte","imte1","imte2",
    "is","is1","is2", "ip","ipi", "im","imi", "ipq","imq","ipr","ipc",
    "iq","iq1","iq2","iq3",
    "iot", "io","io1","io2","io3","io4", "ili","ili1","ili2",
    "iex","iqt"
];

/// Markers for section headings.
///     Note: qa is in the USFM poetry category but is used as a heading (and qc is a poetry paragraph).
pub static USFM_ALL_SECTION_HEADING_MARKERS: &[&str] = &[ "s","s1","s2","s3","s4", "is","is1","is2", "qa" ];

/// Standard Bible paragraph markers.
pub static USFM_BIBLE_PARAGRAPH_MARKERS: &[&str] = &[ "p","po","pc","pr", "m","mi","mi1","mi2","mi3", "pm","pmo","pmc","pmr", "cls", "lit",
                            "pi","pi1","pi2","pi3", "ph","ph1","ph2","ph3",
                            "q","q1","q2","q3","q4", "qr","qc","qd", "qm","qm1","qm2","qm3",
                            "li","li1","li2","li3","li4" ];

/// All paragraph markers, including those for introductions.
pub static USFM_ALL_BIBLE_PARAGRAPH_MARKERS: &[&str] = &[
    "ip","ipi", "im","imi", "ipq","imq","ipr","ipc",
    "iq","iq1","iq2","iq3",
    "iot", "io","io1","io2","io3","io4", "ili","ili1","ili2",
    "iex","iqt",
    "p","po","pc","pr", "m","mi","mi1","mi2","mi3", "pm","pmo","pmc","pmr", "cls", "lit",
    "pi","pi1","pi2","pi3", "ph","ph1","ph2","ph3",
    "q","q1","q2","q3","q4", "qr","qc","qd", "qm","qm1","qm2","qm3",
    "li","li1","li2","li3","li4"
];

/// Markers that typically appear before the first chapter.
pub static USFM_PRECHAPTER_MARKERS: &[&str] = &[
    "id","usfm","ide", "sts","h", "toc1","toc2","toc3", "cl¤", "rem",
    "mt","mt1","mt2","mt3","mt4", "mte","mte1","mte2",
    "imt","imt1","imt2","imt3","imt4", "imte","imte1","imte2",
    "is","is1","is2", "ip","ipi", "im","imi", "ipq","imq","ipr","ipc",
    "iq","iq1","iq2","iq3",
    "iot", "io","io1","io2","io3","io4", "ili","ili1","ili2",
    "iex","iqt", "ie"
];

pub static USFM_ALL_MARKERS: &[&str] = &[
    "id","usfm","ide", "sts","h", "toc1","toc2","toc3", "cl¤", "rem",
    "mt","mt1","mt2","mt3","mt4", "mte","mte1","mte2",
    "imt","imt1","imt2","imt3","imt4", "imte","imte1","imte2",
    "is","is1","is2", "ip","ipi", "im","imi", "ipq","imq","ipr","ipc",
    "iq","iq1","iq2","iq3",
    "iot", "io","io1","io2","io3","io4", "ili","ili1","ili2",
    "iex","iqt", "ie",

    "ms","ms1","ms2","ms3", "mr","sr",
    "s","s1","s2","s3","s4","qa",
    "r","d","sp",

    "p","po","pc","pr", "m","mi","mi1","mi2","mi3", "pm","pmo","pmc","pmr", "cls", "lit",
    "pi","pi1","pi2","pi3", "ph","ph1","ph2","ph3",
    "q","q1","q2","q3","q4", "qr","qc","qd", "qm","qm1","qm2","qm3",
    "li","li1","li2","li3","li4",
    "b","nb",

    "c","ca","cl", "cp",
    "v","rem",

    "periph",
];

/// Markers that contain printable Scripture text or related content.
pub static USFM_PRINTABLE_MARKERS: &[&str] = &[
    "v","r","ms1",
    "mt","mt1","mt2","mt3","mt4", "mte","mte1","mte2",
    "imt","imt1","imt2","imt3","imt4", "imte","imte1","imte2",
    "is","is1","is2", "ip","ipi", "im","imi", "ipq","imq","ipr","ipc",
    "iq","iq1","iq2","iq3",
    "iot", "io","io1","io2","io3","io4", "ili","ili1","ili2",
    "iex","iqt",
    "s","s1","s2","s3","s4", "qa",
    "p","po","pc","pr", "m","mi","mi1","mi2","mi3", "pm","pmo","pmc","pmr", "cls", "lit",
    "pi","pi1","pi2","pi3", "ph","ph1","ph2","ph3",
    "q","q1","q2","q3","q4", "qr","qc","qd", "qm","qm1","qm2","qm3",
    "li","li1","li2","li3","li4"
];

/// Define commonly used sets of footnote markers
pub static FOOTNOTE_SETS: &[&[&str]] = &[
    &["fr", "fr*"],
    &["fr", "ft"], &["fr", "ft", "ft*"],
    &["fr", "fq"], &["fr", "fq", "fq*"],
    &["fr", "ft", "fq"], &["fr", "ft", "fq", "fq*"],
    &["fr", "fq", "ft"], &["fr", "fq", "ft", "ft*"],
    &["fr", "ft", "fv"], &["fr", "ft", "fv", "fv*"],
    &["fr", "fk", "ft"], &["fr", "fk", "ft", "ft*"],
    &["fr", "ft", "fq", "ft"], &["fr", "ft", "fq", "ft", "ft*"],
    &["fr", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "fv"], &["fr", "fq", "ft", "fq", "fv", "fv*"],
    &["fr", "fq", "ft", "fq", "fq"], &["fr", "fq", "ft", "fq", "fq", "fq*"],
    &["fr", "ft", "fq", "fv", "fq"], &["fr", "ft", "fq", "fv", "fq", "fq*"],
    &["fr", "fk", "ft", "fq", "ft"], &["fr", "fk", "ft", "fq", "ft", "ft*"],
    &["fr", "ft", "fq", "ft", "ft"], &["fr", "ft", "fq", "ft", "ft", "ft*"],
    &["fr", "ft", "fv", "fv*", "fq"], &["fr", "ft", "fv", "fv*", "fq", "fq*"],
    &["fr", "ft", "fv", "fv*", "fv"], &["fr", "ft", "fv", "fv*", "fv", "fv*"],
    &["fr", "ft", "fq", "ft", "fq", "ft"], &["fr", "ft", "fq", "ft", "fq", "ft", "ft*"],
    &["fr", "fq", "ft", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "ft", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "fq", "ft"], &["fr", "fq", "ft", "fq", "fq", "ft", "ft*"],
    &["fr", "fq", "ft", "fq", "fv", "fq"], &["fr", "fq", "ft", "fq", "fv", "fq", "fq*"],
    &["fr", "ft", "fq", "fv", "fv*", "fq"], &["fr", "ft", "fq", "fv", "fv*", "fq", "fq*"],
    &["fr", "ft", "fq", "fv", "fv*", "fv"], &["fr", "ft", "fq", "fv", "fv*", "fv", "fv*"],
    &["fr", "ft", "fq", "ft", "fv", "fv", "fq"], &["fr", "ft", "fq", "ft", "fv", "fv", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "ft", "fq", "ft"], &["fr", "fq", "ft", "fq", "ft", "fq", "ft", "ft*"],
    &["fr", "ft", "fq", "ft", "fq", "ft", "fq"], &["fr", "ft", "fq", "ft", "fq", "ft", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "ft", "fq", "fv"], &["fr", "fq", "ft", "fq", "ft", "fq", "fv", "fv*"],
    &["fr", "ft", "fq", "fv", "fq", "fv", "fq"], &["fr", "ft", "fq", "fv", "fq", "fv", "fq", "fq*"],
    &["fr", "fk", "ft", "fq", "ft", "fq", "ft"], &["fr", "fk", "ft", "fq", "ft", "fq", "ft", "ft*"],
    &["fr", "fq", "ft", "fq", "fv", "fv*", "fv"], &["fr", "fq", "ft", "fq", "fv", "fv*", "fv", "fv*"],
    &["fr", "ft", "fq", "ft", "fv", "fv*", "fq"], &["fr", "ft", "fq", "ft", "fv", "fv*", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "fv", "fv*", "ft"], &["fr", "fq", "ft", "fq", "fv", "fv*", "ft", "ft*"],
    &["fr", "ft", "fq", "fq", "fv", "fv*", "ft"], &["fr", "ft", "fq", "fq", "fv", "fv*", "ft", "ft*"],
    &["fr", "ft", "fq", "fq", "fv", "fv*", "fq"], &["fr", "ft", "fq", "fq", "fv", "fv*", "fq", "fq*"],
    &["fr", "fq", "fv", "fv*", "ft", "fq", "fv"], &["fr", "fq", "fv", "fv*", "ft", "fq", "fv", "fv*"],
    &["fr", "ft", "fk", "ft", "fk", "ft", "fk", "ft"], &["fr", "ft", "fk", "ft", "fk", "ft", "fk", "ft", "ft*"],
    &["fr", "fq", "ft", "fq", "ft", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "ft", "fq", "fq", "ft"], &["fr", "fq", "ft", "fq", "ft", "fq", "fq", "ft", "ft*"],
    &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "ft"], &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "ft", "ft*"],
    &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "fv"], &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "fv", "fv*"],
    &["fr", "ft", "fq", "ft", "fq", "fq", "ft", "fq"], &["fr", "ft", "fq", "ft", "fq", "fq", "ft", "fq", "fq*"],
    &["fr", "ft", "fq", "ft", "fq", "ft", "fq", "ft"], &["fr", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "ft*"],
    &["fr", "fq", "fv", "fq", "ft", "fq", "fv", "fq"], &["fr", "fq", "fv", "fq", "ft", "fq", "fv", "fq", "fq*"],
    &["fr", "ft", "fq", "ft", "fv", "fv*", "fq", "ft"], &["fr", "ft", "fq", "ft", "fv", "fv*", "fq", "ft", "ft*"],
    &["fr", "fq", "ft", "fq", "fv", "fv*", "ft", "fq"], &["fr", "fq", "ft", "fq", "fv", "fv*", "ft", "fq", "fq*"],
    &["fr", "ft", "fv", "fq", "ft", "fv", "fq", "fv", "fq"], &["fr", "ft", "fv", "fq", "ft", "fv", "fq", "fv", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "ft", "fq", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "ft", "fq", "fq", "ft", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "ft", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft"], &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "ft*"],
    &["fr", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq"], &["fr", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "fq*"],
    &["fr", "ft", "fv", "fv*", "fq", "ft", "fv", "fv*", "fq"], &["fr", "ft", "fv", "fv*", "fq", "ft", "fv", "fv*", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "fq", "ft"], &["fr", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "fq", "ft", "ft*"],
    &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "ft", "fq", "ft"], &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "ft", "fq", "ft", "ft*"],
    &["fr", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "fq*"],
    &["fr", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "ft"], &["fr", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "ft*"],
    &["fr", "ft", "fq", "fv", "fv*", "ft", "fq", "fv", "fv*", "fv"], &["fr", "ft", "fq", "fv", "fv*", "ft", "fq", "fv", "fv*", "fv", "fv*"],
    &["fr", "ft", "fq", "fv", "fv*", "fv", "fv*", "fv", "fv*", "fv"], &["fr", "ft", "fq", "fv", "fv*", "fv", "fv*", "fv", "fv*", "fv", "fv*"],
    &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "ft", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "ft", "fq", "fq", "ft", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "ft", "fq", "fq", "ft", "fq", "ft", "fq", "fq*"],
    &["fr", "ft", "fq", "ft", "fv", "fv*", "fq", "ft", "fv", "fv*", "fq"], &["fr", "ft", "fq", "ft", "fv", "fv*", "fq", "ft", "fv", "fv*", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "fq*"],
    &["fr", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq"], &["fr", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "ft", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "fv", "fv*", "fv", "fv*", "ft", "fq", "fv", "fv*", "fv"], &["fr", "fq", "ft", "fq", "fv", "fv*", "fv", "fv*", "ft", "fq", "fv", "fv*", "fv", "fv*"],
    &["fr", "ft", "fv", "fv*", "fq", "ft", "fv", "fv*", "fq", "ft", "fv", "fv*", "fq"], &["fr", "ft", "fv", "fv*", "fq", "ft", "fv", "fv*", "fq", "ft", "fv", "fv*", "fq", "fq*"],
    &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "fq"], &["fr", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "fq", "fq", "ft", "fq", "fq*"],
    &["fr", "ft", "fq", "fv", "fq", "fv", "fq", "fv", "fq", "fv", "fq", "fv", "fq", "fv", "fq", "fv", "fq", "fv", "fq"], &["fr", "ft", "fq", "fv", "fq", "fv", "fq", "fv", "fq", "fv", "fq", "fv", "fq", "fv", "fq", "fv", "fq", "fv", "fq", "fq*"],
    &["fr", "ft", "fq", "fv", "fv*", "fv", "fv*", "fv", "fv*", "fv", "fv*", "fv", "fv*", "fv", "fv*", "fv", "fv*", "fv"], &["fr", "ft", "fq", "fv", "fv*", "fv", "fv*", "fv", "fv*", "fv", "fv*", "fv", "fv*", "fv", "fv*", "fv", "fv*", "fv", "fv*"],
];

/// Define commonly used sets of cross-reference markers
pub static XREF_SETS: &[&[&str]] = &[
    &["xo", "xdc"], &["xo", "xdc", "xdc*"],
    &["xo", "xt"],&["xo", "xt", "xt*"],
    &["xo", "xt", "xk"],
    &["xo", "xt", "xdc"], &["xo", "xt", "xdc*"],
    &["xo", "xdc", "xt"], &["xo", "xdc", "xt", "xt*"],
    &["xo", "xt", "xo", "xt"], &["xo", "xt", "xo", "xt", "xt*"],
    &["xo", "xt", "xk", "xt"], &["xo", "xt", "xk", "xt", "xt*"],
    &["xo", "xt", "xdc", "xt"], &["xo", "xt", "xdc", "xt", "xt*"],
    &["xo", "xt", "xt", "xo", "xt"], &["xo", "xt", "xt", "xo", "xt", "xt*"],
    &["xo", "xt", "xo", "xt", "xdc"], &["xo", "xt", "xo", "xt", "xdc", "xdc*"],
    &["xo", "xt", "xo", "xt", "xo", "xt"], &["xo", "xt", "xo", "xt", "xo", "xt", "xt*"],
    &["xo", "xdc", "xt", "xt", "xo", "xt"], &["xo", "xdc", "xt", "xt", "xo", "xt", "xt*"],
    &["xo", "xt", "xdc", "xt", "xo", "xt"], &["xo", "xt", "xdc", "xt", "xo", "xt", "xt*"],
    &["xo", "xt", "xo", "xt", "xo", "xt", "xo", "xt"], &["xo", "xt", "xo", "xt", "xo", "xt", "xo", "xt", "xt*"],
    &["xo", "xt", "xdc", "xt", "xo", "xt", "xo", "xt"], &["xo", "xt", "xdc", "xt", "xo", "xt", "xo", "xt", "xt*"],
    &["xo", "xt", "xo", "xt", "xo", "xt", "xo", "xt", "xo", "xt"], &["xo", "xt", "xo", "xt", "xo", "xt", "xo", "xt", "xo", "xt", "xt*"],
    &["xo", "xt", "xo", "xt", "xo", "xt", "xo", "xt", "xo", "xt", "xo", "xt"], &["xo", "xt", "xo", "xt", "xo", "xt", "xo", "xt", "xo", "xt", "xo", "xt", "xt*"],
];

//STATIC_STRUCTS_GO_HERE

#[derive(Debug, PartialEq)]
pub enum LookupError<'a> {
    MarkerNotFound(&'a str),
}

impl<'a> fmt::Display for LookupError<'a> {
    #[inline]
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            LookupError::MarkerNotFound(m) => write!(f, "USFM marker '{}' not found", m),
        }
    }
}

impl Error for LookupError<'_> {}

#[inline]
fn get_array_index(marker: &str) -> Result<usize, LookupError<'_>> {
    USFM_MARKER_MAP.get(marker)
        .copied()
        .ok_or_else(|| LookupError::MarkerNotFound(marker))
}

/// Returns True if the given marker is valid.
#[inline]
/// Returns the numbered form of a numberable marker,
///     e.g., q + 2 gives q2, but milestones put the number before the -s/-e, e.g., qt-s + 1 gives qt1-s.
pub fn numbered_form(marker: &str, number: impl std::fmt::Display) -> CompactString {
    if let Some(base) = marker.strip_suffix("-s") { format_compact!("{base}{number}-s") }
    else if let Some(base) = marker.strip_suffix("-e") { format_compact!("{base}{number}-e") }
    else { format_compact!("{marker}{number}") }
}

pub fn is_valid_marker(marker: &str) -> bool {
    USFM_MARKER_MAP.contains_key(marker)
}

/// Returns True if the given marker is a newline marker.
pub fn is_newline_marker(marker: &str) -> bool {
    get_array_index(marker).map(|idx| USFM_MARKER_ARRAY[idx].level == USFMMarkerLevel::Newline).unwrap_or(false)
}

/// Returns True if the given marker is an internal (character) marker.
/// This includes character markers, but not footnote and xref markers.
pub fn is_internal_marker(marker: &str) -> bool {
    get_array_index(marker).map(|idx| USFM_MARKER_ARRAY[idx].level == USFMMarkerLevel::Internal).unwrap_or(false)
}

/// Returns True if the given marker is a note marker.
/// This includes figure, footnote and xref markers.
pub fn is_note_marker(marker: &str) -> bool {
    get_array_index(marker).map(|idx| USFM_MARKER_ARRAY[idx].level == USFMMarkerLevel::Note).unwrap_or(false)
}

/// Returns True if the given marker is deprecated.
pub fn is_deprecated_marker(marker: &str) -> bool {
    get_array_index(marker).map(|idx| USFM_MARKER_ARRAY[idx].deprecated).unwrap_or(false)
}

/// Returns the USFM version that added the marker, e.g., "3.0", or None if that's not known.
///
/// Most markers that are older than USFM 2.0 are given as "1.0".
pub fn get_marker_version_added(marker: &str) -> Option<&'static str> {
    // mi is an old marker, but its numbered levels were only added in USFM 3.1
    if matches!(marker, "mi1" | "mi2" | "mi3") { return Some("3.1"); }
    get_array_index(marker).ok().and_then(|idx| USFM_MARKER_ARRAY[idx].version_added)
}

/// Converts a USFM version number like "3.1" or "3.1.2" to numbers that can be compared.
///
/// Early versions like "2.05" came before "2.1", so they're handled as 2.0.5.
/// Returns None if the text doesn't start with a version number.
pub fn parse_usfm_version(version: &str) -> Option<(u8, u8, u8)> {
    let mut parts = version.split_whitespace().next()?.split('.');
    let major = parts.next()?.parse().ok()?;
    let minor_str = parts.next().unwrap_or("0");
    if minor_str.len() == 2 && minor_str.starts_with('0') {
        return Some((major, 0, minor_str.parse().ok()?));
    }
    Some((major, minor_str.parse().ok()?, parts.next().unwrap_or("0").parse().ok()?))
}

/// A marker that was added to USFM after the version that was asked about.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NewerMarker {
    pub marker: String,
    /// How many times the marker is used (not counting closing markers)
    pub count: usize,
    pub version_added: &'static str,
}

/// Finds the markers in the USFM text that were added after the given USFM version,
///     e.g., \\ref in a file that says it's \\usfm 3.0.
///
/// The results are in the order that the markers first appear.
/// Unknown markers, and markers where we don't know the version, are ignored.
/// Returns an empty list if the version isn't a valid version number.
pub fn get_newer_markers(text: &str, version: &str) -> Vec<NewerMarker> {
    let Some(wanted_version) = parse_usfm_version(version) else { return Vec::new() };
    let bytes = text.as_bytes();

    // Count each different marker first, so that we only need to look each one up once
    let mut counts: Vec<(&str, usize)> = Vec::new();
    let mut indexes: HashMap<&str, usize> = HashMap::new();
    let mut ix = 0;
    while let Some(offset) = text[ix..].find('\\') {
        ix += offset + 1;
        if bytes.get(ix) == Some(&b'\\') { ix += 1; continue; } // It's an escaped backslash
        if bytes.get(ix) == Some(&b'+') { ix += 1; } // It's a nested marker
        let start = ix;
        while bytes.get(ix).is_some_and(|b| b.is_ascii_lowercase()) { ix += 1; }
        if ix == start { continue; }
        while bytes.get(ix).is_some_and(|b| b.is_ascii_digit()) { ix += 1; }
        if bytes.get(ix) == Some(&b'-') && matches!(bytes.get(ix+1), Some(b's' | b'e')) { ix += 2; } // It's a milestone
        if bytes.get(ix) == Some(&b'*') { continue; } // It's a closing marker
        let index = *indexes.entry(&text[start..ix]).or_insert_with(|| { counts.push((&text[start..ix], 0)); counts.len() - 1 });
        counts[index].1 += 1;
    }

    counts.into_iter().filter_map(|(marker, count)| {
        let version_added = get_marker_version_added(marker)?;
        (parse_usfm_version(version_added)? > wanted_version)
            .then(|| NewerMarker { marker: marker.to_string(), count, version_added })
    }).collect()
}

/// Returns True if the given marker is compulsory.
pub fn is_compulsory_marker(marker: &str) -> bool {
    get_array_index(marker).map(|idx| USFM_MARKER_ARRAY[idx].compulsory).unwrap_or(false)
}

/// Returns True if the given marker can have a numerical suffix.
pub fn is_numberable_marker(marker: &str) -> bool {
    get_array_index(marker).map(|idx| USFM_MARKER_ARRAY[idx].highest_number_suffix.is_some()).unwrap_or(false)
}

/// Returns True if the given marker supports nesting.
pub fn is_nesting_marker(marker: &str) -> bool {
    get_array_index(marker).map(|idx| USFM_MARKER_ARRAY[idx].nests).unwrap_or(false)
}

/// Returns True if the marker's content is intended to be printed.
pub fn is_printed(marker: &str) -> bool {
    get_array_index(marker).map(|idx| USFM_MARKER_ARRAY[idx].printed).unwrap_or(false)
}

/// Normalize a marker to its standard numbered form if applicable.
/// E.g., "mt" -> "mt1", "s" -> "s1".
/// Returns the input marker if it's already normalized or not numberable.
pub fn normalize_marker(marker: &str) -> &str {
    match marker {
        "imt" => "imt1",
        "is" => "is1",
        "iq" => "iq1",
        "ili" => "ili1",
        "io" => "io1",
        "imte" => "imte1",
        "mt" => "mt1",
        "mte" => "mte1",
        "ms" => "ms1",
        "s" => "s1",
        "pi" => "pi1",
        "li" => "li1",
        "ph" => "ph1",
        "q" => "q1",
        "qm" => "qm1",
        "th" => "th1",
        "thr" => "thr1",
        "tc" => "tc1",
        "tcr" => "tcr1",
        "thc" => "thc1",
        "tcc" => "tcc1",
        "liv" => "liv1",
        "qt-s" => "qt1-s",
        "qt-e" => "qt1-e",
        _ => marker,
    }
}

/// If the marker is a numbered form above the highest level that USFM3 allows
///     (e.g., ili3, ili4, ms4, pi4), returns the highest valid form (e.g., ili2, ms3, pi3).
///
/// Returns None if the marker isn't a numbered form of a known marker,
///     or if its level is already valid.
///
/// Some resources (e.g., the UBS Handbook Series) do use these invalid levels,
///     so loaders can use this to keep the content (with a warning) rather than failing.
pub fn get_valid_marker_level(marker: &str) -> Option<&'static str> {
    let base = marker.trim_end_matches(|c: char| c.is_ascii_digit());
    if base.is_empty() || base.len() == marker.len() {
        return None; // No numeric suffix
    }
    let level: u32 = marker[base.len()..].parse().ok()?;
    let idx = get_array_index(base).ok()?;
    let entry = &USFM_MARKER_ARRAY[idx];
    if entry.marker != base { return None; } // e.g., toc4 isn't a numbered form of toc
    let highest = entry.highest_number_suffix? as u32;
    if level <= highest { return None; } // Already valid
    let valid = format_compact!("{}{}", base, highest);
    USFM_MARKER_MAP.get_key(valid.as_str()).copied()
}

/// Return 'N', 'O', 'A', 'S' for marker closure type:
/// "Never", "Optional", "Always", "Self".
pub fn get_marker_closure_type(marker: &str) -> Option<char> {
    get_array_index(marker).ok().map(|idx| {
        match USFM_MARKER_ARRAY[idx].closed {
            USFMMarkerClosed::No => 'N',
            USFMMarkerClosed::Always => 'A',
            USFMMarkerClosed::Optional => 'O',
            USFMMarkerClosed::SelfMarker => 'S',
        }
    })
}

/// Return "N", "S", "A" for marker content type:
/// "Never", "Sometimes", "Always".
pub fn get_marker_content_type(marker: &str) -> Option<char> {
    get_array_index(marker).ok().map(|idx| {
        match USFM_MARKER_ARRAY[idx].has_content {
            USFMMarkerContent::Never => 'N',
            USFMMarkerContent::Always => 'A',
            USFMMarkerContent::Sometimes => 'S',
        }
    })
}

/// Returns a marker without numerical suffixes, i.e., s1 -> s, q1 -> q, etc.
/// This "un-numbers" the marker if it has a numeric suffix.
pub fn to_raw_marker(marker: &str) -> Option<&'static str> {
    get_array_index(marker).ok().map(|idx| USFM_MARKER_ARRAY[idx].marker)
}

/// Returns a standard marker, i.e., s -> s1, q -> q1, etc. (but mi1 -> mi).
/// This ensures the marker has the standard '1' suffix if it is a numberable marker
/// and no suffix was provided.
pub fn to_standard_marker(marker: &str) -> Option<&'static str> {
    // mi only became numberable in USFM 3.1, so we keep the unnumbered form as standard
    //  (so that our USFM exports don't contain \mi1 which older USFM software rejects)
    if marker == "mi" || marker == "mi1" { return Some("mi"); }
    let idx = get_array_index(marker).ok()?;
    let entry = &USFM_MARKER_ARRAY[idx];
    if marker == entry.marker && entry.highest_number_suffix.is_some() {
        // It's a base marker that needs '1', e.g., "q" -> "q1"
        let standard = numbered_form(marker, 1);
        USFM_MARKER_MAP.get_key(standard.as_str()).copied()
    } else {
        // It's already a numbered marker (e.g., "q2") or not numberable (e.g., "p")
        // Return the static version of the input from the map
        USFM_MARKER_MAP.get_key(marker).copied()
    }
}

/// Return a short string indicating where the marker occurs, e.g. "Introduction", "Text".
/// Use get_occurs_in_list() to get a list of all possibilities.
pub fn marker_occurs_in(marker: &str) -> Option<&'static str> {
    get_array_index(marker).ok().map(|idx| USFM_MARKER_ARRAY[idx].occurs_in)
}

/// Returns the English name for a marker.
pub fn get_marker_english_name(marker: &str) -> Option<&'static str> {
    get_array_index(marker).ok().map(|idx| USFM_MARKER_ARRAY[idx].name_english)
}

/// Returns the description for a marker (or None).
pub fn get_marker_description(marker: &str) -> Option<&'static str> {
    get_array_index(marker).ok().and_then(|idx| USFM_MARKER_ARRAY[idx].description)
}

/// Returns a list of strings which marker_occurs_in can return.
pub fn get_occurs_in_list() -> Vec<&'static str> {
    let mut oi_list = Vec::new();
    for entry in USFM_MARKER_ARRAY.iter() {
        if !oi_list.contains(&entry.occurs_in) {
            oi_list.push(entry.occurs_in);
        }
    }
    oi_list
}

/// Returns a list of all possible internal markers.
/// This includes character markers, but not footnote and xref markers.
pub fn get_internal_markers_list() -> Vec<&'static str> {
    USFM_MARKER_ARRAY.iter()
        .filter(|m| m.level == USFMMarkerLevel::Internal)
        .map(|m| m.marker)
        .collect()
}

/// Returns a list of all possible character markers.
/// These are fields that need to be displayed inline with the text, albeit with special formatting.
/// This excludes footnote and xref markers.
pub fn get_character_markers_list(
    include_backslash: bool,
    include_end_markers: bool,
    include_nested_markers: bool,
    expand_numberable_markers: bool
) -> Vec<String> {
    let mut result = Vec::new();
    for entry in USFM_MARKER_ARRAY.iter() {
        if entry.level != USFMMarkerLevel::Internal { continue; }
        
        let valid_occurs = match entry.occurs_in {
            "Text" | "Canonical Text" | "Poetry" | "Table row" | "Introduction" | "Numbering" | "Acrostic verse" => true,
            _ => false,
        };
        
        if valid_occurs {
            let marker = entry.marker;
            let adj_marker = if include_backslash { format_compact!("\\{}", marker) } else { CompactString::new(marker) };
            
            result.push(adj_marker.to_string());
            
            if include_nested_markers {
                result.push(if include_backslash { format_compact!("\\+{}", marker) } else { format_compact!("+{}", marker) }.to_string());
            }
            
            if include_end_markers {
                // In Python: assert self.getMarkerClosureType( marker ) in ('A','S') or self.markerOccursIn(marker)=="Table row"
                result.push(format_compact!("{}*", adj_marker).to_string());
                if include_nested_markers {
                    result.push(if include_backslash { format_compact!("\\+{}*", marker) } else { format_compact!("+{}*", marker) }.to_string());
                }
            }
            
            if expand_numberable_markers {
                if let Some(highest) = entry.highest_number_suffix {
                    for digit in 1..=highest {
                        let m_with_digit = numbered_form(&adj_marker, digit);
                        result.push(m_with_digit.to_string());
                        
                        if include_nested_markers {
                            result.push(if include_backslash { format_compact!("\\+{}", numbered_form(marker, digit)) } else { format_compact!("+{}", numbered_form(marker, digit)) }.to_string());
                        }
                        
                        if include_end_markers {
                            result.push(format_compact!("{}*", m_with_digit).to_string());
                            if include_nested_markers {
                                result.push(if include_backslash { format_compact!("\\+{}*", numbered_form(marker, digit)) } else { format_compact!("+{}*", numbered_form(marker, digit)) }.to_string()); 
                            }
                        }
                    }
                }
            }
        }
    }
    result
}

/// Returns a list of all possible note markers.
/// This includes figure, footnote and xref markers.
/// These are fields that should not normally be displayed inline with the text.
pub fn get_note_markers_list() -> Vec<&'static str> {
    USFM_MARKER_ARRAY.iter()
        .filter(|m| m.level == USFMMarkerLevel::Note)
        .map(|m| m.marker)
        .collect()
}

/// Returns a container of typical footnote and xref sets.
/// Use select="fn" for footnotes, "xr" for cross-references, or "All" for both.
pub fn get_typical_note_sets(select: &str) -> Vec<&'static [&'static str]> {
    match select {
        "fn" => FOOTNOTE_SETS.to_vec(),
        "xr" => XREF_SETS.to_vec(),
        "All" => {
            let mut res = FOOTNOTE_SETS.to_vec();
            res.extend_from_slice(XREF_SETS);
            res
        }
        _ => Vec::new(),
    }
}

/// Returns a list of all possible new line markers depending on the parameter:
///     'Raw': Doesn't include q1, q2, ...
///     'Numbered': Doesn't include q
///     'Combined': Includes q, q1, q2, ...
///     'CanonicalText': Doesn't include id, h1, b, q
pub fn get_newline_markers_list(option: &str) -> Vec<String> {
    match option {
        "Raw" => {
            USFM_MARKER_ARRAY.iter()
                .filter(|m| m.level == USFMMarkerLevel::Newline)
                .map(|m| m.marker.to_string())
                .collect()
        }
        "Numbered" => {
            let mut res = Vec::new();
            for entry in USFM_MARKER_ARRAY.iter() {
                if entry.level != USFMMarkerLevel::Newline { continue; }
                if let Some(highest) = entry.highest_number_suffix {
                    for i in 1..=highest {
                        res.push(numbered_form(entry.marker, i).to_string());
                    }
                } else {
                    res.push(entry.marker.to_string());
                }
            }
            res
        }
        "Combined" => {
            let mut res = Vec::new();
            for entry in USFM_MARKER_ARRAY.iter() {
                if entry.level != USFMMarkerLevel::Newline { continue; }
                res.push(entry.marker.to_string());
                if let Some(highest) = entry.highest_number_suffix {
                    for i in 1..=highest {
                        res.push(numbered_form(entry.marker, i).to_string());
                    }
                }
            }
            res
        }
        "CanonicalText" => {
            let mut res = Vec::new();
            for entry in USFM_MARKER_ARRAY.iter() {
                if entry.level != USFMMarkerLevel::Newline { continue; }
                if entry.occurs_in != "Canonical Text" { continue; }
                if let Some(highest) = entry.highest_number_suffix {
                    for i in 1..=highest {
                        res.push(numbered_form(entry.marker, i).to_string());
                    }
                } else {
                    res.push(entry.marker.to_string());
                }
            }
            res
        }
        _ => Vec::new(),
    }
}

/// Removes all instances of the marker (if it exists) and its contents from the original_text.
///
/// marker parameter should not contain the backslash or the following space.
///
/// If closed_flag=Some(true), expects a close marker (otherwise does nothing).
/// If closed_flag=Some(false), goes to the next marker or end of line.
/// If closed_flag=None (unknown), stops at the first of closing marker, next marker, or end of line.
pub fn remove_usfm_character_field(marker: &str, original_text: &str, closed_flag: Option<bool>) -> CompactString {
    // dPrint( 'Quiet', DEBUGGING_THIS_MODULE, "removeUSFMCharacterField( {}, {}, {} )".format( original_text, marker, closed_flag ) )
    let mut text = CompactString::new(original_text);
    let open_pattern = format_compact!("\\{} ", marker);
    let close_pattern = format_compact!("\\{}*", marker);
    
    while let Some(ix) = text.find(open_pattern.as_str()) {
        let t_len = text.len();
        match closed_flag {
            None => {
                let ix_end = text[ix + open_pattern.len()..].find('\\')
                    .map(|rel| rel + ix + open_pattern.len());
                match ix_end {
                    None => {
                        // remove until end of line
                        text.truncate(ix);
                    }
                    Some(end) => {
                        if text[end..].starts_with(close_pattern.as_str()) {
                            // remove the end marker also
                            text.replace_range(ix..end + close_pattern.len(), "");
                        } else {
                            // leave the next marker in place
                            text.replace_range(ix..end, "");
                        }
                    }
                }
            }
            Some(true) => {
                if let Some(ix_end) = text[ix + open_pattern.len()..].find(close_pattern.as_str())
                    .map(|rel| rel + ix + open_pattern.len()) {
                    text.replace_range(ix..ix_end + close_pattern.len(), "");
                } else {
                    // logging.error( "removeUSFMCharacterField: no end marker for {!r} in {!r}".format( marker, original_text ) )
                    break;
                }
            }
            Some(false) => {
                let ix_end = text[ix + open_pattern.len()..].find('\\')
                    .map(|rel| rel + ix + open_pattern.len());
                match ix_end {
                    None => {
                        // remove until end of line
                        text.truncate(ix);
                    }
                    Some(end) => {
                        if end < t_len - 1 && text.as_bytes()[end + 1] == b'+' {
                            // We've hit an embedded marker
                            // logger = logging.critical if DEBUGGING_THIS_MODULE or BibleOrgSysGlobals.strictCheckingFlag or BibleOrgSysGlobals.debugFlag else logging.error
                            // logger( "removeUSFMCharacterField: doesn't handle embedded markers yet with {!r} in {!r}".format( marker, original_text ) )
                            break;
                        } else {
                            text.replace_range(ix..end, "");
                        }
                    }
                }
            }
        }
    }
    text
}

/// Makes a series of replacements to a line of USFM text.
/// This is designed for USFM character formatting fields that are explicitly closed
/// so it doesn't work with footnote or cross-reference fields where
/// the next open marker implicitly closes the previous marker.
///
/// Parameter 1 is a list of 3-tuples of the replacements to be made:
///     1/ The set of markers
///     2/ The replacement text for the opening marker
///     3/ The replacement text for the closing marker
/// Parameter 2 is the original text.
///
/// Produces warning messages if the opening and close markers don't match.
///
/// Returns the adjusted text.
pub fn replace_usfm_character_fields(replacements: &[(&[&str], &str, &str)], original_text: &str) -> CompactString {
    let mut text = CompactString::new(original_text);
    for (markers, open_rep, close_rep) in replacements {
        for &marker in *markers {
            // Handle the traditional USFM markers
            let open_m = format_compact!("\\{} ", marker);
            let close_m = format_compact!("\\{}*", marker);
            // openCount, closedCount = original_text.count( openMarker ), original_text.count( closeMarker )
            // if openCount > closedCount:
            //     logging.warning( "replaceUSFMCharacterFields: missing close marker for {!r} in {!r}".format( openMarker, original_text ) )
            // elif openCount < closedCount:
            //     logging.warning( "replaceUSFMCharacterFields: superfluous {!r} close marker in {!r}".format( closeMarker, original_text ) )
            text = text.replace(open_m.as_str(), open_rep).replace(close_m.as_str(), close_rep).into();
            
            // Handle the new v2.4 nested markers
            let nested_open_m = format_compact!("\\+{} ", marker);
            let nested_close_m = format_compact!("\\+{}*", marker);
            // openCount, closedCount = original_text.count( openMarker ), original_text.count( closeMarker )
            // if openCount > closedCount:
            //     logging.warning( "replaceUSFMCharacterFields: missing nested close marker for {!r} in {!r}".format( openMarker, original_text ) )
            // elif openCount < closedCount:
            //     logging.warning( "replaceUSFMCharacterFields: superfluous {!r} nested close marker in {!r}".format( closeMarker, original_text ) )
            text = text.replace(nested_open_m.as_str(), open_rep).replace(nested_close_m.as_str(), close_rep).into();
        }
    }
    text
}

/// Information about a USFM marker found in text.
#[derive(Debug, Clone)]
pub struct MarkerInfo<'a> {
    /// The marker (without backslash or space/asterisk), or None for initial text.
    pub marker: Option<&'a str>,
    /// Index of the backslash character in the text, measured in characters.
    pub index_of_backslash: usize,
    /// Next significant character after the marker name:
    /// ' ' for normal opening marker,
    /// '+' for nested opening marker,
    /// '-' for nested closing marker,
    /// '*' for normal closing marker,
    /// None for end of line or initial text.
    pub next_significant_char: Option<char>,
    /// Full marker text including the backslash (can be used to search for).
    pub full_marker_text: Option<&'a str>,
    /// Character context for the following text (list of markers, including this one).
    pub context: Vec<&'a str>,
    /// Index (to the result list) of the marker which closes this opening marker.
    pub closing_marker_index: Option<usize>,
    /// Text field from the marker until the next USFM.
    pub text: &'a str,
}

/// Given a text, return a list of the actual markers
/// (along with their positions and other useful derived information).
///
/// Returns a list of MarkerInfo containing:
/// 1: marker or None for initial text (if include_initial_text)
/// 2: indexOfBackslashCharacter in text string
/// 3: nextSignificantChar
///     ' ' for normal opening marker
///     '+' for nested opening marker
///     '-' for nested closing marker
///     '*' for normal closing marker
///     None for end of line.
/// 4: full marker text including the backslash (can be used to search for)
/// 5: character context for the following text (list of markers, including this one)
/// 6: index (to the result list of this function) of the
///     marker which closes this opening marker (or None if it's not an opening marker)
/// 7: text field from the marker until the next USFM
///     but any text preceding the first USFM is not returned anywhere unless include_initial_text is set.
pub fn get_marker_list_from_text(text: &str, include_initial_text: bool, _verify_markers: bool) -> Vec<MarkerInfo<'_>> {
    if text.is_empty() { return Vec::new(); }
    
    let mut first_result = Vec::new();
    let bytes = text.as_bytes();
    let text_len = bytes.len();
    
    let mut ix_bs = 0;
    let mut ix_char = 0;
    let count_chars = |start: usize, end: usize, bytes: &[u8]| {
        bytes[start..end].iter().filter(|&&b| b & 0xC0 != 0x80).count()
    };
    
    while ix_bs < text_len {
        if bytes[ix_bs] == b'\\' {
            let marker;
            let marker_char_index = ix_char;
            let mut iy = ix_bs + 1;
            if iy < text_len {
                let c1 = bytes[iy];
                if c1 == b'+' {
                    iy += 1;
                    if iy < text_len {
                        let start = iy;
                        while iy < text_len && !matches!(bytes[iy], b' ' | b'*' | b'\\' | b'|') { // A milestone can have | straight after the marker, e.g., \vid|MRK 4:26\*
                            iy += 1;
                        }
                        marker = &text[start..iy];
                        if iy < text_len {
                            if bytes[iy] == b' ' {
                                first_result.push((marker, ix_bs, marker_char_index, Some('+'), &text[ix_bs..iy+1]));
                            } else if bytes[iy] == b'*' {
                                first_result.push((marker, ix_bs, marker_char_index, Some('-'), &text[ix_bs..iy+1]));
                            } else {
                                first_result.push((marker, ix_bs, marker_char_index, Some('+'), &text[ix_bs..iy]));
                            }
                        } else {
                            first_result.push((marker, ix_bs, marker_char_index, Some('+'), &text[ix_bs..iy]));
                        }
                    }
                } else if c1 != b' ' && c1 != b'*' && c1 != b'\\' {
                    let start = iy;
                    while iy < text_len && !matches!(bytes[iy], b' ' | b'*' | b'\\' | b'|') {
                        iy += 1;
                    }
                    marker = &text[start..iy];
                    if iy < text_len {
                        if bytes[iy] == b' ' {
                            first_result.push((marker, ix_bs, marker_char_index, Some(' '), &text[ix_bs..iy+1]));
                        } else if bytes[iy] == b'*' {
                            first_result.push((marker, ix_bs, marker_char_index, Some('*'), &text[ix_bs..iy+1]));
                        } else {
                            first_result.push((marker, ix_bs, marker_char_index, None, &text[ix_bs..iy]));
                        }
                    } else {
                        first_result.push((marker, ix_bs, marker_char_index, None, &text[ix_bs..iy]));
                    }
                }
            }
            ix_char += count_chars(ix_bs, iy, bytes);
            ix_bs = iy;
        } else {
            let byte = bytes[ix_bs];
            ix_bs += 1;
            if byte & 0xC0 != 0x80 {
                ix_char += 1;
            }
        }
    }

    let mut second_result = Vec::new();
    let mut cx: Vec<&str> = Vec::new();
    for (j, &(m, ix, ix_char, x, mx)) in first_result.iter().enumerate() {
        if is_newline_marker(m) {
            cx.clear();
        } else {
            match x {
                Some(' ') | None => {
                    cx = vec![m];
                }
                Some('+') => {
                    cx.push(m);
                }
                Some('-') => {
                    if !cx.is_empty() { cx.pop(); }
                }
                Some('*') => {
                    cx.clear();
                }
                _ => {}
            }
        }
        
        let tx = if j >= first_result.len() - 1 {
            &text[ix + mx.len()..]
        } else {
            &text[ix + mx.len()..first_result[j+1].1]
        };
        second_result.push((m, ix, ix_char, x, mx, cx.clone(), tx));
    }

    let mut final_result = Vec::new();
    let r_len = second_result.len();
    for (j, &(m, _ix, ix_char, x, mx, ref context, tx)) in second_result.iter().enumerate() {
        let mut end_idx = None;
        if (x == Some(' ') || x == Some('+')) && !context.is_empty() {
            let cxi = context.len() - 1;
            for k in j + 1..r_len {
                let (_, _, _, _, _, ref context2, _) = second_result[k];
                if context2.len() <= cxi || context2[cxi] != m {
                    end_idx = Some(k);
                    break;
                }
            }
        }
        final_result.push(MarkerInfo {
            marker: Some(m),
            index_of_backslash: ix_char,
            next_significant_char: x,
            full_marker_text: Some(mx),
            context: context.clone(),
            closing_marker_index: end_idx,
            text: tx,
        });
    }

    if include_initial_text && !final_result.is_empty() {
        let ix1 = final_result[0].index_of_backslash; // NOTE: a character (not byte) index
        let ix1_byte = first_result[0].1; // The byte index (for slicing)
        if ix1 != 0 {
            let initial = MarkerInfo {
                marker: None,
                index_of_backslash: 0,
                next_significant_char: None,
                full_marker_text: None,
                context: Vec::new(),
                closing_marker_index: Some(1),
                text: &text[..ix1_byte],
            };
            let mut new_result = vec![initial];
            for mut info in final_result {
                if let Some(ref mut idx) = info.closing_marker_index {
                    *idx += 1;
                }
                new_result.push(info);
            }
            return new_result;
        }
    }

    final_result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_invalid_marker_levels() {
        for marker in ["ili3", "ili4", "is3", "is4", "iq4", "imte3", "mte3", "ms4", "pi4", "ph4", "qm4"] {
            assert!(!is_valid_marker(marker), "{marker} shouldn't be a valid USFM3 marker");
        }
        assert_eq!(get_valid_marker_level("ili3"), Some("ili2"));
        assert_eq!(get_valid_marker_level("ili4"), Some("ili2"));
        assert_eq!(get_valid_marker_level("ms4"), Some("ms3"));
        assert_eq!(get_valid_marker_level("pi4"), Some("pi3"));
        assert_eq!(get_valid_marker_level("q5"), Some("q4"));
        assert_eq!(get_valid_marker_level("ili2"), None); // Already valid
        assert_eq!(get_valid_marker_level("q4"), None); // Already valid
        assert_eq!(get_valid_marker_level("p"), None); // Not numbered
        assert_eq!(get_valid_marker_level("toc4"), None); // toc4 is its own marker (not a level of toc)
        assert_eq!(get_valid_marker_level("xyz3"), None); // Unknown
    }

    #[test]
    fn test_usfm_3_1_1_markers() {
        // New or changed in USFM 3.1 and 3.1.1 (see Documentation/USFM3Compliance.md)
        for marker in ["ipc", "mi1", "mi2", "mi3", "po", "lit", "qd", "p1", "p2", "k1", "k2", "esbe"] {
            assert!(is_newline_marker(marker), "{marker} should be a newline marker");
        }
        for marker in ["fe", "efe", "ef"] {
            assert!(is_note_marker(marker), "{marker} should be a note marker");
        }
        assert!(!is_valid_marker("e")); // The endnote marker is fe
        for marker in ["ref", "addpn", "efm", "liv5", "th12", "thr12", "tc12", "tcr12", "thc1", "tcc12", "qt5-s", "qt5-e", "t-s", "t-e"] {
            assert!(is_internal_marker(marker), "{marker} should be an internal marker");
        }
        assert!(!is_valid_marker("mi4"));
        assert!(!is_valid_marker("qt-s1")); // Milestone numbers go before the -s/-e
        assert_eq!(to_standard_marker("mi"), Some("mi"));
        assert_eq!(to_standard_marker("mi1"), Some("mi"));
        assert_eq!(to_standard_marker("mi2"), Some("mi2"));
        assert_eq!(to_standard_marker("qt-s"), Some("qt1-s"));
        assert_eq!(numbered_form("qt-e", 3).as_str(), "qt3-e");
        assert!(!is_deprecated_marker("pr")); // Restored in USFM 3.0
        assert!(is_deprecated_marker("ph"));
        assert!(get_newline_markers_list("Combined").contains(&"mi3".to_string()));
        assert!(get_character_markers_list(false, true, true, true).contains(&"+th12*".to_string()));
        assert!(get_character_markers_list(false, false, false, true).contains(&"qt5-s".to_string()));
        assert!(USFM_BIBLE_PARAGRAPH_MARKERS.contains(&"qd") && !USFM_ALL_SECTION_HEADING_MARKERS.contains(&"qc"));
    }

    #[test]
    fn test_usfm_3_2_markers() {
        // New in USFM 3.1.2 and 3.2 (see Documentation/USFM3Compliance.md)
        for marker in ["pl", "ta", "wl", "vid", "list-s", "list-e", "table-s", "table-e"] {
            assert!(is_internal_marker(marker), "{marker} should be an internal marker");
            assert!(!is_newline_marker(marker), "{marker} shouldn't be a newline marker");
        }
        for marker in ["ts-s", "ts-e", "t-s", "qt1-s"] { // Milestones don't start a new paragraph
            assert!(is_internal_marker(marker) && !is_newline_marker(marker), "{marker} should be an internal marker");
        }
        assert!(is_newline_marker("ts")); // Used by unfoldingWord on its own line
        assert!(!is_valid_marker("vid-s") && !is_valid_marker("list") && !is_valid_marker("table"));
        assert_eq!(get_marker_version_added("wl"), Some("3.1.2"));
        assert_eq!(get_marker_version_added("vid"), Some("3.1.2"));
        assert_eq!(get_marker_version_added("list-s"), Some("3.2"));
        assert_eq!(get_marker_version_added("table-e"), Some("3.2"));
        let list = get_marker_list_from_text(r"Text \vid|MRK 4:26\*more \wl amen|he\wl*", false, false);
        assert_eq!(list.iter().map(|info| info.marker.unwrap()).collect::<Vec<_>>(), ["vid", "wl", "wl"]);
    }

    #[test]
    fn test_version_added() {
        assert_eq!(get_marker_version_added("p"), Some("1.0"));
        assert_eq!(get_marker_version_added("lim"), Some("3.0"));
        assert_eq!(get_marker_version_added("lim2"), Some("3.0"));
        assert_eq!(get_marker_version_added("qt1-s"), Some("3.0"));
        assert_eq!(get_marker_version_added("ref"), Some("3.1"));
        assert_eq!(get_marker_version_added("mi"), Some("1.0"));
        assert_eq!(get_marker_version_added("mi2"), Some("3.1"));
        assert_eq!(get_marker_version_added("fn"), None); // Not known
        assert_eq!(get_marker_version_added("xyz"), None);
        for entry in USFM_MARKER_ARRAY.iter() { // Make sure that we can use all the versions in the table
            assert!(entry.version_added.is_none_or(|v| parse_usfm_version(v).is_some()), "{}", entry.marker);
        }
    }

    #[test]
    fn test_parse_usfm_version() {
        assert_eq!(parse_usfm_version("3.0"), Some((3, 0, 0)));
        assert_eq!(parse_usfm_version("3"), Some((3, 0, 0)));
        assert_eq!(parse_usfm_version(" 3.1.2 extra"), Some((3, 1, 2)));
        assert!(parse_usfm_version("2.05") < parse_usfm_version("2.1"));
        assert!(parse_usfm_version("2.1") < parse_usfm_version("2.3"));
        for bad in ["", "three", "3.x", "v3.0"] { assert_eq!(parse_usfm_version(bad), None, "{bad:?}"); }
    }

    #[test]
    fn test_get_newer_markers() {
        let found = |text: &str, version: &str| get_newer_markers(text, version).into_iter()
            .map(|m| (m.marker, m.count, m.version_added)).collect::<Vec<_>>();
        let text = "\\id GEN\n\\toca1 Título\n\\p\n\\v 1 \\qt1-s |who=\"God\"\\*A \\add \\+sup b\\+sup*\\add* \\sup c\\sup*\\qt1-e\\*\n\\p \\ref Gen 1\\ref*\n\\mi2 ÷";
        assert_eq!(found(text, "2.5"), [("toca1".to_string(), 1, "3.0"), ("qt1-s".to_string(), 1, "3.0"), ("sup".to_string(), 2, "3.0"),
            ("qt1-e".to_string(), 1, "3.0"), ("ref".to_string(), 1, "3.1"), ("mi2".to_string(), 1, "3.1")]);
        assert_eq!(found(text, "3.0"), [("ref".to_string(), 1, "3.1"), ("mi2".to_string(), 1, "3.1")]);
        assert!(found(text, "3.1").is_empty());
        assert!(found(text, "unknown").is_empty());
        assert!(found("Escaped \\\\ref, unknown \\zref and \\xyz, \\fn, end \\", "1.0").is_empty());
    }

    #[test]
    fn test_get_marker_list_initial_text_multibyte() {
        // Initial text with multi-byte characters before the first marker (character index != byte index)
        let text = "and÷you(pl)_say ˊĒsāv \\nd YHWH\\nd* he_says";
        let result = get_marker_list_from_text(text, true, false);
        assert_eq!(result[0].marker, None);
        assert_eq!(result[0].text, "and÷you(pl)_say ˊĒsāv ");
        assert_eq!(result[0].index_of_backslash, 0);
        assert_eq!(result[1].marker, Some("nd"));
        assert_eq!(result[1].index_of_backslash, text[..text.find('\\').unwrap()].chars().count());
    }

    #[test]
    fn test_valid_markers() {
        assert!(is_valid_marker("id"));
        assert!(is_valid_marker("p"));
        assert!(is_valid_marker("v"));
        assert!(is_valid_marker("q"));
        assert!(is_valid_marker("q1"));
        assert!(is_valid_marker("add"));
        assert!(!is_valid_marker("xyz"));
    }

    #[test]
    fn test_newline_markers() {
        assert!(is_newline_marker("id"));
        assert!(is_newline_marker("rem"));
        assert!(is_newline_marker("c"));
        assert!(is_newline_marker("v"));
        assert!(is_newline_marker("q"));
        assert!(is_newline_marker("q1"));
        assert!(!is_newline_marker("it"));
        assert!(!is_newline_marker("f"));
        assert!(!is_newline_marker("fig"));
    }

    #[test]
    fn test_to_raw_marker() {
        assert_eq!(to_raw_marker("q1"), Some("q"));
        assert_eq!(to_raw_marker("s2"), Some("s"));
        assert_eq!(to_raw_marker("p"), Some("p"));
        assert_eq!(to_raw_marker("xyz"), None);
    }

    #[test]
    fn test_to_standard_marker() {
        assert_eq!(to_standard_marker("q"), Some("q1"));
        assert_eq!(to_standard_marker("q1"), Some("q1"));
        assert_eq!(to_standard_marker("q2"), Some("q2"));
        assert_eq!(to_standard_marker("p"), Some("p"));
        assert_eq!(to_standard_marker("s"), Some("s1"));
        assert_eq!(to_standard_marker("s2"), Some("s2"));
        assert_eq!(to_standard_marker("s3"), Some("s3"));
        assert_eq!(to_standard_marker("s4"), Some("s4"));
        assert_eq!(to_standard_marker("s5"), None); // s5 is not a valid marker
        assert_eq!(to_standard_marker("xyz"), None);
    }

    #[test]
    fn test_marker_metadata() {
        assert_eq!(get_marker_closure_type("it"), Some('A'));
        assert_eq!(get_marker_closure_type("p"), Some('N'));
        assert_eq!(get_marker_content_type("p"), Some('S'));
        assert_eq!(marker_occurs_in("p"), Some("Canonical Text"));
        assert_eq!(get_marker_english_name("v"), Some("Verse number"));
    }

    #[test]
    fn test_remove_usfm_character_field() {
        let text = "\\v 1 This is some \\it italicised\\it* text.";
        assert_eq!(remove_usfm_character_field("it", text, Some(true)).as_str(), "\\v 1 This is some  text.");
        
        let text2 = "\\v 2 This \\it is\\it* \\bd more\\bd* complicated.";
        assert_eq!(remove_usfm_character_field("bd", text2, Some(true)).as_str(), "\\v 2 This \\it is\\it*  complicated.");
        
        // Test None closure (stops at next backslash)
        let text3 = "\\v 3 Text \\it italic \\bd bold";
        assert_eq!(remove_usfm_character_field("it", text3, None).as_str(), "\\v 3 Text \\bd bold");
    }

    #[test]
    fn test_replace_usfm_character_fields() {
        let text = "\\v 1 This is \\it italic\\it*.";
        let result = replace_usfm_character_fields(&[(&["it"], "<i>", "</i>")], text);
        assert_eq!(result.as_str(), "\\v 1 This is <i>italic</i>.");
        
        let text2 = "\\v 2 Nested \\+it italic\\+it* inside.";
        let result2 = replace_usfm_character_fields(&[(&["it"], "<i>", "</i>")], text2);
        assert_eq!(result2.as_str(), "\\v 2 Nested <i>italic</i> inside.");
    }

    #[test]
    fn test_marker_list_from_text() {
        let text = "\\v 1 This is \\it italic\\it*.";
        let markers = get_marker_list_from_text(text, false, false);
        assert_eq!(markers.len(), 3);
        assert_eq!(markers[0].marker, Some("v"));
        assert_eq!(markers[1].marker, Some("it"));
        assert_eq!(markers[1].next_significant_char, Some(' '));
        assert_eq!(markers[1].closing_marker_index, Some(2));
        assert_eq!(markers[2].marker, Some("it"));
        assert_eq!(markers[2].next_significant_char, Some('*'));
    }

    #[test]
    fn test_marker_list_from_text_unicode_indexes() {
        let text = "Aé \\v 1 This is \\it italic\\it*.";
        let markers = get_marker_list_from_text(text, false, false);
        assert_eq!(markers.len(), 3);
        assert_eq!(markers[0].marker, Some("v"));
        assert_eq!(markers[0].index_of_backslash, 3);
        assert_eq!(markers[1].marker, Some("it"));
        assert_eq!(markers[1].index_of_backslash, 16);
    }

    #[test]
    fn test_marker_list_with_initial_text() {
        let text = "Initial text \\v 1 \\it italic\\it*";
        let markers = get_marker_list_from_text(text, true, false);
        assert_eq!(markers.len(), 4);
        assert_eq!(markers[0].marker, None);
        assert_eq!(markers[0].text, "Initial text ");
        assert_eq!(markers[1].marker, Some("v"));
    }

    #[test]
    fn test_nested_markers() {
        let text = "\\v 1 \\add outer \\+it inner\\+it* and outer again\\add*";
        let markers = get_marker_list_from_text(text, false, false);
        assert_eq!(markers.len(), 5); // v, add, +it, +it*, add*
        
        assert_eq!(markers[1].marker, Some("add"));
        assert_eq!(markers[1].next_significant_char, Some(' '));
        assert_eq!(markers[1].context, vec!["add"]);
        
        assert_eq!(markers[2].marker, Some("it"));
        assert_eq!(markers[2].next_significant_char, Some('+'));
        assert_eq!(markers[2].context, vec!["add", "it"]);
        
        assert_eq!(markers[3].marker, Some("it"));
        assert_eq!(markers[3].next_significant_char, Some('-'));
        assert_eq!(markers[3].context, vec!["add"]);
    }

    #[test]
    fn test_list_functions() {
        let cm = get_character_markers_list(false, false, false, false);
        assert!(cm.contains(&"it".to_string()));
        assert!(cm.contains(&"bd".to_string()));
        assert!(!cm.contains(&"p".to_string()));
        
        let nl = get_newline_markers_list("Raw");
        assert!(nl.contains(&"p".to_string()));
        assert!(nl.contains(&"q".to_string()));
        assert!(!nl.contains(&"q1".to_string())); // Raw doesn't include numbered
        
        let nl_num = get_newline_markers_list("Numbered");
        assert!(nl_num.contains(&"q1".to_string()));
        assert!(!nl_num.contains(&"q".to_string())); // Numbered only
    }

    #[test]
    fn test_typical_note_sets() {
        let fn_sets = get_typical_note_sets("fn");
        assert!(fn_sets.contains(&&["fr", "fr*"][..]));
        
        let xr_sets = get_typical_note_sets("xr");
        assert!(xr_sets.contains(&&["xo", "xt"][..]));
    }
}
