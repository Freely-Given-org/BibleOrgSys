//! USFM marker types and constants.
//!
//! This module defines the various marker types used in Bible text representation,
//! based on the USFM3 standard and BibleOrgSys custom extensions.

use compact_str::CompactString;
pub use ::usfm_markers::{is_newline_marker, is_deprecated_marker, is_printed, normalize_marker};

/// Types of "extra" content (footnotes, cross-references, etc.)
/// that are extracted from the main text flow.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, rkyv::Archive, rkyv::Serialize, rkyv::Deserialize)]
pub enum ExtraType {
    /// Footnote (`fn` -> USFM marker `\f`)
    Footnote,
    /// Endnote (`en` -> USFM marker `\fe`)
    Endnote,
    /// Cross-reference (`xr` -> USFM marker `\x`)
    CrossRef,
    /// Figure (`fig` -> USFM marker `\fig`)
    Figure,
    /// Strong's number (`str` -> USFM marker `\str`)
    Strongs,
    /// Semantic/translation info (`sem` -> USFM marker `\sem`)
    Semantic,
    /// Word wrapper with full attributes (`ww` -> USFM marker `\ww`)
    WordWithAttributes,
    /// Published verse number (`vp` -> USFM marker `\vp`)
    VersePublished,
}

impl ExtraType {
    /// Get the USFM marker string for this extra type.
    #[inline]
    pub fn marker(&self) -> &'static str {
        match self {
            Self::Footnote => "f",
            Self::Endnote => "fe",
            Self::CrossRef => "x",
            Self::Figure => "fig",
            Self::Strongs => "str",
            Self::Semantic => "sem",
            Self::WordWithAttributes => "ww",
            Self::VersePublished => "vp",
        }
    }

    /// Get the internal type string (used in Python BOS).
    #[inline]
    pub fn type_str(&self) -> &'static str {
        match self {
            Self::Footnote => "fn",
            Self::Endnote => "en",
            Self::CrossRef => "xr",
            Self::Figure => "fig",
            Self::Strongs => "str",
            Self::Semantic => "sem",
            Self::WordWithAttributes => "ww",
            Self::VersePublished => "vp",
        }
    }

    /// Parse an extra type from its type string.
    pub fn from_type_str(s: &str) -> Option<Self> {
        match s {
            "fn" => Some(Self::Footnote),
            "en" => Some(Self::Endnote),
            "xr" => Some(Self::CrossRef),
            "fig" => Some(Self::Figure),
            "str" => Some(Self::Strongs),
            "sem" => Some(Self::Semantic),
            "ww" => Some(Self::WordWithAttributes),
            "vp" => Some(Self::VersePublished),
            _ => None,
        }
    }

    /// Parse an extra type from its USFM marker.
    pub fn from_marker(s: &str) -> Option<Self> {
        match s {
            "f" => Some(Self::Footnote),
            "fe" => Some(Self::Endnote),
            "x" => Some(Self::CrossRef),
            "fig" => Some(Self::Figure),
            "str" => Some(Self::Strongs),
            "sem" => Some(Self::Semantic),
            "ww" => Some(Self::WordWithAttributes),
            "vp" => Some(Self::VersePublished),
            _ => None,
        }
    }

    /// Get all extra types as a slice.
    pub fn all() -> &'static [ExtraType] {
        &[
            Self::Footnote,
            Self::Endnote,
            Self::CrossRef,
            Self::Figure,
            Self::Strongs,
            Self::Semantic,
            Self::WordWithAttributes,
            Self::VersePublished,
        ]
    }
}

impl std::fmt::Display for ExtraType {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}", self.type_str())
    }
}

/// Custom content markers used by BibleOrgSys.
///
/// These are markers that BOS adds to the internal representation
/// beyond standard USFM markers.
pub mod custom_content {
    /// `c~` - Anything after the chapter number on a `\c` line
    pub const CHAPTER_TEXT: &str = "c~";
    /// `c#` - The chapter number in the correct position to be printed
    pub const CHAPTER_NUMBER: &str = "c#";
    /// `v=` - Verse number (not to be printed) that following fields belong to
    pub const VERSE_BRIDGE: &str = "v=";
    /// `v~` - Verse text (anything after the verse number on a `\v` line)
    pub const VERSE_TEXT: &str = "v~";
    /// `p~` - Paragraph text (anything on a paragraph line like `\p`, `\q`, etc.) XXX
    // pub const PARAGRAPH_TEXT: &str = "XXXp~";
    /// `cl¤` - Chapter label BEFORE `\c 1` (represents text for "chapter" throughout book)
    pub const CHAPTER_LABEL_BOOK: &str = "cl¤";
    /// `vp#` - Published verse number converted to a separate newline field
    pub const VERSE_PUBLISHED: &str = "vp#";

    /// All custom content markers as a slice.
    pub const ALL: &[&str] = &[
        CHAPTER_TEXT,
        CHAPTER_NUMBER,
        VERSE_BRIDGE,
        VERSE_TEXT,
        //PARAGRAPH_TEXT,
        CHAPTER_LABEL_BOOK,
        VERSE_PUBLISHED,
    ];

    /// Check if a marker is a custom content marker.
    #[inline]
    pub fn is_custom_content(marker: &str) -> bool {
        ALL.contains(&marker)
    }
}

/// Custom nesting markers used by BibleOrgSys.
///
/// These markers are inserted to provide structure that may not be
/// explicit in the original USFM.
pub mod custom_nesting {
    /// `headers` - Header section marker
    pub const HEADERS: &str = "headers";
    /// `intro` - Inserted at the start of book introductions
    pub const INTRO: &str = "intro";
    /// `iot` - Introduction outline title (added if not already present)
    pub const INTRO_OUTLINE_TITLE: &str = "iot";
    /// `ilist` - Inserted at the start of introduction lists (before `\ili` markers)
    /// NOTE: We only do this at the outer level -- not for nested lists
    pub const INTRO_LIST: &str = "ilist";
    /// `chapters` - Inserted after introduction, before first Bible content
    pub const CHAPTERS: &str = "chapters";
    /// `list` - Inserted at the start of lists (before `\li#` markers)
    /// NOTE: We only do this at the outer level -- not for nested lists
    pub const LIST: &str = "list";
    /// `table` - Inserted at the start of tables (before `\tr` markers)
    pub const TABLE: &str = "table";

    /// All custom nesting markers as a slice.
    pub const ALL: &[&str] = &[HEADERS, INTRO, INTRO_LIST, CHAPTERS, LIST, TABLE, INTRO_OUTLINE_TITLE];

    /// Check if a marker is a custom nesting marker.
    #[inline]
    pub fn is_custom_nesting(marker: &str) -> bool {
        ALL.contains(&marker)
    }
}

/// Regular USFM nesting markers that require closing.
pub mod regular_nesting {
    /// Chapter marker
    pub const CHAPTER: &str = "c";
    /// Verse marker
    pub const VERSE: &str = "v";

    /// All regular nesting markers.
    pub const ALL: &[&str] = &[CHAPTER, VERSE];
}

/// Bible paragraph markers from USFM.
pub mod paragraph_markers {
    pub const P: &str = "p";
    pub const PO: &str = "po";
    pub const PC: &str = "pc";
    pub const PR: &str = "pr";
    pub const M: &str = "m";
    pub const MI: &str = "mi1"; // The standard form of mi (see usfm_markers::to_standard_marker)
    pub const MI2: &str = "mi2";
    pub const MI3: &str = "mi3";
    pub const PM: &str = "pm";
    pub const PMO: &str = "pmo";
    pub const PMC: &str = "pmc";
    pub const PMR: &str = "pmr";
    pub const CLS: &str = "cls";
    pub const PI1: &str = "pi1";
    pub const PI2: &str = "pi2";
    pub const PI3: &str = "pi3";
    pub const PH1: &str = "ph1";
    pub const PH2: &str = "ph2";
    pub const PH3: &str = "ph3";
    pub const Q1: &str = "q1";
    pub const Q2: &str = "q2";
    pub const Q3: &str = "q3";
    pub const Q4: &str = "q4";
    pub const QR: &str = "qr";
    pub const QC: &str = "qc";
    pub const QD: &str = "qd";
    pub const LIT: &str = "lit";
    pub const QM1: &str = "qm1";
    pub const QM2: &str = "qm2";
    pub const QM3: &str = "qm3";
    pub const LI1: &str = "li1";
    pub const LI2: &str = "li2";
    pub const LI3: &str = "li3";
    pub const LI4: &str = "li4";

    pub const NB: &str = "nb";

    /// All paragraph markers -- ones that contain verse text (so their text is placed into a following v~ field when processed),
    ///     i.e., the USFM 3.1 body paragraph and poetry markers (except b and qa)
    ///     plus the main text list items.
    pub const ALL: &[&str] = &[
        P, PO, PC, PR, M, MI, MI2, MI3, PM, PMO, PMC, PMR, CLS, PI1, PI2, PI3, PH1, PH2, PH3, LIT,
        Q1, Q2, Q3, Q4, QR, QC, QD, QM1, QM2, QM3, LI1, LI2, LI3, LI4, NB,
    ];

    /// Check if a marker is a paragraph marker.
    #[inline]
    pub fn is_paragraph(marker: &str) -> bool {
        ALL.contains(&marker)
    }
}

/// USFM introduction markers.
pub mod introduction_markers {
    pub const ALL: &[&str] = &[
        "imt", "imt1", "imt2", "imt3", "imt4", "is", "is1", "is2", "ip", "ipi", "im",
        "imi", "ipq", "imq", "ipr", "ipc", "iq", "iq1", "iq2", "iq3", "io", "io1", "io2", "io3", "io4",
        "iot", "ior", "ili1", "ili2", "iex", "ib",
    ];

    #[inline]
    pub fn is_introduction(marker: &str) -> bool {
        ALL.contains(&marker)
    }
}

/// USFM heading markers.
///
/// These close any open paragraph (and verse if it's ended) but don't contain verse text themselves.
/// (The USFM 3.1 'qa' acrostic heading is in the poetry category, but it's a heading.)
pub mod heading_markers {
    pub const ALL: &[&str] = &[
        "s1", "s2", "s3", "s4", "ms1", "ms2", "ms3", "is1", "is2", "qa", "d",
    ];

    #[inline]
    pub fn is_heading(marker: &str) -> bool {
        ALL.contains(&marker)
    }
}

/// USFM intro outline markers.
pub mod intro_outline_markers {
    pub const ALL: &[&str] = &["io1", "io2", "io3", "io4"];

    #[inline]
    pub fn is_intro_outline(marker: &str) -> bool {
        ALL.contains(&marker)
    }
}

/// USFM intro list markers.
pub mod intro_list_markers {
    pub const ALL: &[&str] = &["ili1", "ili2"];

    #[inline]
    pub fn is_intro_list(marker: &str) -> bool {
        ALL.contains(&marker)
    }
}

/// USFM main text list markers.
pub mod main_text_list_markers {
    pub const ALL: &[&str] = &["li1", "li2", "li3", "li4", "lh", "lf", "lim1", "lim2", "lim3", "lim4"];

    #[inline]
    pub fn is_main_text_list(marker: &str) -> bool {
        ALL.contains(&marker)
    }
}

/// Major section markers.
pub mod major_section_markers {
    pub const MS1: &str = "ms1";
    pub const MS2: &str = "ms2";
    pub const MS3: &str = "ms3";

    pub const ALL: &[&str] = &[MS1, MS2, MS3];

    #[inline]
    pub fn is_major_section(marker: &str) -> bool {
        ALL.contains(&marker)
    }
}

/// USFM title markers.
pub mod title_markers {
    pub const ALL: &[&str] = &["mt1", "mt2", "mt3", "mt4", "mte1", "mte2", "toc1", "toc2", "toc3", "h"];
}

/// Generate an end marker for a given marker.
///
/// End markers are prefixed with `¬` ('not' sign).
#[inline]
pub fn end_marker(marker: &str) -> CompactString {
    assert!(marker.len()>=1);
    let mut end = CompactString::from("¬");
    end.push_str(marker);
    end
}

/// Check if a marker is an end marker (starts with `¬`).
#[inline]
pub fn is_end_marker(marker: &str) -> bool {
    marker.len()>=2 && marker.starts_with('¬')
}

/// Get the base marker from an end marker (removes `¬` prefix).
#[inline]
pub fn base_of_end_marker(end_marker: &str) -> Option<&str> {
    end_marker.strip_prefix('¬')
}

/// Section heading markers that open a section which is closed with an end marker
///     (by the nesting code at load time).
///
/// They're ranked, i.e., a heading closes any open sections with the same or a lower level
///     (see crate::nesting::section_rank), so, e.g., an s1 section can contain s2 sections.
pub mod nested_section_markers {
    pub const ALL: &[&str] = &["is1", "is2", "ms1", "ms2", "ms3", "s1", "s2", "s3", "s4"];

    #[inline]
    pub fn is_nested_section(marker: &str) -> bool {
        ALL.contains(&marker)
    }
}

/// All markers that are nested (and thus get end markers when the Bible is loaded),
///     i.e., all the markers that can occur after the `¬` in an end marker.
///
/// This must match what the nesting code actually does.
pub fn all_nesting_markers() -> Vec<&'static str> {
    let mut markers: Vec<&'static str> = Vec::with_capacity(60);
    for group in [
        regular_nesting::ALL,
        custom_nesting::ALL,
        paragraph_markers::ALL,
        main_text_list_markers::ALL,
        nested_section_markers::ALL,
    ] {
        for marker in group {
            if *marker != custom_nesting::TABLE // Tables aren't nested (yet)
            && !markers.contains(marker) {
                markers.push(marker);
            }
        }
    }
    markers
}

/// Generate all end markers for nesting markers.
pub fn all_end_markers() -> Vec<CompactString> {
    all_nesting_markers().iter().map(|m| end_marker(m)).collect()
}

/// Content type for a USFM marker.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MarkerContentType {
    /// Always has content
    Always,
    /// Sometimes has content
    Sometimes,
    /// Never has content
    Never,
}

/// Closure type for a USFM marker.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MarkerClosureType {
    /// Always closed (e.g. \f ... \f*)
    Always,
    /// Optionally closed
    Optional,
    /// Never closed
    Never,
    /// Self-closing
    SelfClosed,
}

/// Section where a marker commonly occurs.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MarkerSection {
    Header,
    Introduction,
    Numbering,
    Text,
    CanonicalText,
    Poetry,
    TableRow,
    AcrosticVerse,
    Other,
}

impl std::fmt::Display for MarkerSection {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        let s = match self {
            Self::Header => "Header",
            Self::Introduction => "Introduction",
            Self::Numbering => "Numbering",
            Self::Text => "Text",
            Self::CanonicalText => "Canonical Text",
            Self::Poetry => "Poetry",
            Self::TableRow => "Table row",
            Self::AcrosticVerse => "Acrostic verse",
            Self::Other => "Other",
        };
        write!(f, "{}", s)
    }
}

/// Get the content type for a raw USFM marker.
pub fn get_raw_marker_content_type(marker: &str) -> MarkerContentType {
    let raw = normalize_marker(marker);
    match raw {
        "b" | "ib" | "ie" | "ts" => MarkerContentType::Never,
        _ if usfm_markers::get_marker_content_type(raw) == Some('N') => MarkerContentType::Never, // e.g., pb, sd1, esb
        _ => {
            if paragraph_markers::is_paragraph(raw) || heading_markers::is_heading(raw) || introduction_markers::is_introduction(raw) {
                MarkerContentType::Sometimes
            } else {
                MarkerContentType::Always
            }
        }
    }
}

/// Get the content type for a processed USFM marker.
pub fn get_processed_marker_content_type(marker: &str) -> MarkerContentType {
    let raw = normalize_marker(marker);
    if let Some(other) = alternative_for(raw) { return get_processed_marker_content_type(other); } // e.g., an empty \zaltd just shows where other Bibles have an empty \d
    match raw {
        "b" | "ib" | "ie" | "nb" | "ts" | "v" | "c" | "headers"|"¬headers" | "intro"|"¬intro" | "¬iot" | "chapters"|"¬chapters" => MarkerContentType::Never,
        _ if usfm_markers::get_marker_content_type(raw) == Some('N') => MarkerContentType::Never, // e.g., pb, sd1, esb
        _ => {
            if paragraph_markers::is_paragraph(raw) || heading_markers::is_heading(raw) || introduction_markers::is_introduction(raw) {
                MarkerContentType::Sometimes
            } else {
                MarkerContentType::Always
            }
        }
    }
}

/// Get the closure type for a USFM marker.
///
/// The '+' of a nested character marker, e.g., `+add`, is ignored.
/// Custom `z…` markers might be closed, e.g., `\zuntr DOM\zuntr*`, or stand alone, e.g., `\z1`.
pub fn get_marker_closure_type(marker: &str) -> MarkerClosureType {
    let raw = normalize_marker(marker.strip_prefix('+').unwrap_or(marker));
    match raw {
        "str" | "sem" | "ww" => MarkerClosureType::Always, // These are BOS additions
        _ => match usfm_markers::get_marker_closure_type(raw) { // From the markers table
            Some('A') => MarkerClosureType::Always,
            Some('O') => MarkerClosureType::Optional,
            None if raw.starts_with('z') && !raw.ends_with("-s") && !raw.ends_with("-e") => MarkerClosureType::Optional,
            _ => MarkerClosureType::Never, // Including self-closing milestones
        },
    }
}

/// Get the section where a marker commonly occurs.
pub fn marker_occurs_in(marker: &str) -> MarkerSection {
    let raw = normalize_marker(marker);
    if title_markers::ALL.contains(&raw) || matches!(raw, "id" | "ide" | "usfm" | "sts" | "rem") {
        MarkerSection::Header
    } else if introduction_markers::is_introduction(raw) {
        MarkerSection::Introduction
    } else if matches!(raw, "c" | "v" | "cp" | "vp" | "ca" | "va") {
        MarkerSection::Numbering
    } else if matches!(raw, "q1" | "q2" | "q3" | "q4" | "qr" | "qc" | "qa" | "qm" | "qm1" | "qm2" | "qm3") {
        MarkerSection::Poetry
    } else if matches!(raw, "li1" | "li2" | "li3" | "li4") {
        MarkerSection::Text
    } else if matches!(raw, "tr") { // removed character markers from here:  | "th" | "tc1" | "tc2" | "tc3" | "tc4" | "thr" | "tcr"
        MarkerSection::TableRow
    } else if matches!(raw, "qac") {
        MarkerSection::AcrosticVerse
    } else if paragraph_markers::is_paragraph(raw) {
        MarkerSection::Text
    } else {
        MarkerSection::Other
    }
}

/// ESFM has alternative lines, e.g., `\zalts1` is a heading that another translation uses, or that's wanted at a different place.
///     Returns the marker that it's an alternative for, e.g., `s1`.
pub fn alternative_for(marker: &str) -> Option<&str> {
    marker.strip_prefix("zalt").filter(|other| is_newline_marker(other))
}

/// Check if it's a line that isn't displayed with the text, i.e., a remark or an alternative line
pub fn is_remark(marker: &str) -> bool { marker == "rem" || alternative_for(marker).is_some() }

/// Check if a marker is a character marker (inline).
pub fn is_internal_marker(marker: &str) -> bool {
    !is_newline_marker(marker) && !is_end_marker(marker)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_extra_type_roundtrip() {
        for et in ExtraType::all() {
            let type_str = et.type_str();
            let parsed = ExtraType::from_type_str(type_str);
            assert_eq!(parsed, Some(*et));

            let marker = et.marker();
            let parsed_marker = ExtraType::from_marker(marker);
            assert_eq!(parsed_marker, Some(*et));
        }
    }

    #[test]
    fn test_alternative_lines() {
        assert_eq!((alternative_for("zalts1"), alternative_for("zaltd")), (Some("s1"), Some("d")));
        for marker in ["zalt", "zaltnd", "zaltzalts1", "zalt_s1", "zaln-s", "z1", "s1"] { assert_eq!(alternative_for(marker), None, "{marker}"); }
        assert!(is_remark("rem") && is_remark("zaltr") && !is_remark("r"));
        assert_eq!(get_processed_marker_content_type("zaltd"), MarkerContentType::Sometimes); // Same as \d
        assert_eq!(get_processed_marker_content_type("zaltr"), MarkerContentType::Always); // Same as \r
    }

    #[test]
    fn test_end_marker() {
        assert_eq!(end_marker("v"), "¬v");
        assert_eq!(end_marker("pc"), "¬pc");
        assert_eq!(end_marker("chapters"), "¬chapters");
    }

    #[test]
    fn test_is_end_marker() {
        assert!(is_end_marker("¬v"));
        assert!(is_end_marker("¬chapters"));
        assert!(!is_end_marker("v"));
        assert!(!is_end_marker("pc"));
    }

    #[test]
    fn test_base_marker() {
        assert_eq!(base_of_end_marker("¬v"), Some("v"));
        assert_eq!(base_of_end_marker("¬chapters"), Some("chapters"));
        assert_eq!(base_of_end_marker("v"), None);
    }

    #[test]
    fn test_custom_content() {
        assert!(custom_content::is_custom_content("v~"));
        assert!(custom_content::is_custom_content("c#"));
        assert!(!custom_content::is_custom_content("v"));
    }

    #[test]
    fn test_custom_nesting() {
        assert!(custom_nesting::is_custom_nesting("intro"));
        assert!(custom_nesting::is_custom_nesting("chapters"));
        assert!(!custom_nesting::is_custom_nesting("v"));
    }
}
