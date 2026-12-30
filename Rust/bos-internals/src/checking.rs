//! Bible Org Sys Internals - Validation and checking logic.
//!
//! The regular checks report things that might affect the loading of a Bible,
//!     e.g., chapter numbers out of sequence, or markers that aren't closed.
//! Checks of the actual text, e.g., speech marks and repeated words, are only done if they're asked for
//!     (see `CheckOptions`).
//!
//! NOTE: Messages must only mention markers that the user can find in their source files,
//!     so use `original_marker()` in them, and skip any entries that BOS added (like end markers).

use crate::entry::InternalBibleEntry;
use crate::entry_lists::InternalBibleEntryList;
use crate::bos_markers::{self};
use indexmap::IndexMap;
use rayon::prelude::*;

/// A single validation issue (error or warning).
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct ValidationIssue {
    pub priority: u16,
    pub message: String,
    pub book: String,
    pub chapter: String,
    pub verse: String,
    pub marker: String,
}

/// Aggregated results of a Bible check.
#[derive(Debug, Clone, Default, serde::Serialize, serde::Deserialize)]
pub struct CheckResults {
    pub issues: Vec<ValidationIssue>,
    pub newline_marker_errors: Vec<String>,
    pub internal_marker_errors: Vec<String>,
    pub note_marker_errors: Vec<String>,
    pub validation_errors: Vec<String>,
    pub priority_errors: Vec<(u16, String, (String, String, String))>,
    pub speech_mark_errors: Vec<String>,
    pub word_errors: Vec<String>,
    pub heading_errors: Vec<String>,
    pub introduction_errors: Vec<String>,
    pub newline_marker_counts: std::collections::HashMap<String, u32>,
    pub internal_marker_counts: std::collections::HashMap<String, u32>,
    pub note_marker_counts: std::collections::HashMap<String, u32>,
    pub functional_counts: std::collections::HashMap<String, u32>,
}

impl CheckResults {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn add_priority_error(&mut self, priority: u16, book: &str, chapter: &str, verse: &str, message: String) {
        self.priority_errors.push((priority, message, (book.to_string(), chapter.to_string(), verse.to_string())));
    }
}

/// Versification information for a Bible book.
#[derive(Debug, Clone, Default, serde::Serialize, serde::Deserialize)]
pub struct VersificationInfo {
    pub versification: Vec<(String, String)>,
    pub omitted_verses: Vec<(String, String)>,
    pub combined_verses: Vec<(String, String)>,
    pub reordered_verses: Vec<(String, String, String)>,
    pub versification_errors: Vec<String>,
    pub priority_errors: Vec<(u16, String, (String, String, String))>,
}

impl VersificationInfo {
    /// Save the error in both lists.
    fn add_error(&mut self, priority: u16, bos_book_code: &str, chapter: &str, verse: &str, message: String) {
        self.versification_errors.push(format!("{} {}:{} {}", bos_book_code, chapter, verse, message));
        self.priority_errors.push((priority, message, (bos_book_code.to_string(), chapter.to_string(), verse.to_string())));
    }
}

/// Added units information for a Bible book.
#[derive(Debug, Clone, Default, serde::Serialize, serde::Deserialize)]
pub struct AddedUnitsInfo {
    pub paragraph_references: Vec<(String, String, Option<String>)>,
    pub q_references: Vec<((String, String, Option<String>), i32)>,
    pub section_headings: Vec<((String, String), String, String)>,
    pub section_references: Vec<((String, String), String)>,
    pub words_of_jesus: Vec<((String, String), (String, i32, bool, bool))>,
    pub added_unit_errors: Vec<String>,
}

/// Discovery flags used for checking.
#[derive(Debug, Clone, Default)]
pub struct DiscoveryFlags {
    pub partly_done: bool,
    pub percentage_progress: f32,
    pub seems_finished: bool,
    pub have_main_headings: bool,
    pub have_introductory_text: bool,
}

/// Options for checking a Bible book.
///
/// The defaults are for the regular checks, i.e., only things that might affect the loading of the Bible.
#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct CheckOptions {
    pub check_sfms: bool,
    pub check_words: bool,
    pub check_headings: bool,
    pub check_introduction: bool,
    pub check_notes: bool,
    pub check_speech_marks: bool,
    pub check_added_units: bool,
    /// Also check the punctuation of headings and introductions (not just that they have some text)
    pub check_style: bool,
    pub opening_chars: String,
    pub closing_chars: String,
    pub leading_punct: String,
    pub trailing_punct: String,
}

impl Default for CheckOptions {
    fn default() -> Self {
        Self {
            check_sfms: true,
            check_words: false,
            check_headings: true,
            check_introduction: true,
            check_notes: false,
            check_speech_marks: false,
            check_added_units: false,
            check_style: false,
            opening_chars: "“‘«„‹".to_string(),
            closing_chars: "”’»”›".to_string(),
            leading_punct: " *“‘(⌊—/".to_string(),
            trailing_punct: " .,?!;:”’ )⌋/\\".to_string(),
        }
    }
}

/// Check if the entry has a marker that only BOS uses internally,
///     i.e., it won't be found in the source files.
fn is_internal_entry(entry: &InternalBibleEntry) -> bool {
    let marker = entry.marker();
    bos_markers::is_end_marker(marker)
        || bos_markers::custom_content::is_custom_content(marker)
        || (bos_markers::custom_nesting::is_custom_nesting(marker) && (marker != "iot" || entry.is_added()))
}

/// Port of `InternalBibleBook.validateMarkers`.
pub fn validate_processed_markers(
    entries: &InternalBibleEntryList,
    bos_book_code: &str,
    _work_name: &str,
    _strict_checking: bool,
) -> CheckResults {
    let mut results = CheckResults::new();
    let mut chapter = "-1".to_string();
    let mut verse = "-1".to_string();

    for (j, entry) in entries.iter().enumerate() {
        let marker = entry.marker();
        let original_marker = entry.original_marker();
        let text = entry.adjusted_text();

        // Keep track of location
        if marker == "c" {
            if !text.is_empty() {
                chapter = text.split_whitespace().next().unwrap_or(text).to_string();
            } else {
                results.validation_errors.push(format!("{} {}:{} Missing chapter number", bos_book_code, chapter, verse));
                results.add_priority_error(99, bos_book_code, &chapter, &verse, "Missing chapter number".to_string());
                if chapter == "-1" {
                    chapter = "1".to_string();
                }
            }
            verse = "0".to_string();
        } else if marker == "v" {
            if !text.is_empty() {
                verse = text.split_whitespace().next().unwrap_or(text).to_string();
            } else {
                results.validation_errors.push(format!("{} {}:{} Missing verse number", bos_book_code, chapter, verse));
                results.add_priority_error(86, bos_book_code, &chapter, &verse, "Missing verse number".to_string());
            }
        } else if chapter == "-1" && !matches!(marker, "headers" | "intro") {
            if let Ok(v) = verse.parse::<i32>() {
                verse = (v + 1).to_string();
            }
        }

        let line_location = format!("{} {}:{}", bos_book_code, chapter, verse);

        if marker == "id" {
            if j != 0 {
                results.validation_errors.push(format!("{} Marker 'id' should only appear as the first marker in a book but found on line {} in \\{}: {}", line_location, j + 1, original_marker, text));
                results.add_priority_error(99, bos_book_code, &chapter, &verse, "'id' marker should only be in first line of file".to_string());
            }
            *results.functional_counts.entry("Book ID".to_string()).or_insert(0) += 1;
        }
 else if marker == "h" {
            *results.functional_counts.entry("Book Header".to_string()).or_insert(0) += 1;
        } else if marker == "p" {
            *results.functional_counts.entry("Paragraphs".to_string()).or_insert(0) += 1;
        } else if marker == "r" {
            *results.functional_counts.entry("Section Cross-References".to_string()).or_insert(0) += 1;
        }

        if !is_internal_entry(entry) || marker == bos_markers::custom_content::CHAPTER_LABEL_BOOK {
            *results.newline_marker_counts.entry(original_marker.to_string()).or_insert(0) += 1;
        }

        if !is_internal_entry(entry) && !bos_markers::is_newline_marker(marker) && bos_markers::alternative_for(marker).is_none() {
            results.validation_errors.push(format!("{} Unexpected \\{} newline marker in Bible book (Text is {:?})", line_location, original_marker, text));
            results.add_priority_error(80, bos_book_code, &chapter, &verse, format!("Marker \\{} not expected at beginning of line", original_marker));
        }

        if bos_markers::is_deprecated_marker(marker) {
            results.validation_errors.push(format!("{} Deprecated \\{} newline marker in Bible book (Text is {:?})", line_location, original_marker, text));
            results.add_priority_error(90, bos_book_code, &chapter, &verse, format!("Newline marker \\{} is deprecated in USFM standard", original_marker));
        }

        if !text.is_empty() && text.contains('\\') {
            static MARKER_RE: std::sync::LazyLock<regex::Regex> = std::sync::LazyLock::new(|| {
                regex::Regex::new(r"\\(\+?[a-z][a-z0-9]*(?:-[se])?)").unwrap()
            });

            for cap in MARKER_RE.captures_iter(text) {
                let inside_marker = cap.get(1).unwrap().as_str();
                if bos_markers::is_newline_marker(inside_marker) {
                    results.validation_errors.push(format!("{} Marker \\{} must not appear within line in \\{}: {}", line_location, inside_marker, original_marker, text));
                    results.add_priority_error(90, bos_book_code, &chapter, &verse, format!("Newline marker \\{} should be at start of line", inside_marker));
                }
                if bos_markers::is_deprecated_marker(inside_marker) {
                    results.validation_errors.push(format!("{} Deprecated \\{} internal marker in Bible book (Text is {:?})", line_location, inside_marker, text));
                    results.add_priority_error(89, bos_book_code, &chapter, &verse, format!("Internal marker \\{} is deprecated in USFM standard", inside_marker));
                }
            }
        }
    }

    results
}

/// Port of `InternalBibleBook.getVersification`.
pub fn get_versification(
    entries: &InternalBibleEntryList,
    bos_book_code: &str,
    _work_name: &str,
) -> VersificationInfo {
    let mut info = VersificationInfo::default();
    let mut chapter_text = "-1".to_string();
    let mut chapter_number: i32 = -1;
    let mut last_chapter_number: i32 = -1;
    let mut last_verse_number_string = "0".to_string();
    let mut last_verse_text = "0".to_string(); // Can include a letter, e.g., 5a

    for (j, entry) in entries.iter().enumerate() {
        let marker = entry.marker();
        let text = entry.adjusted_text();

        if marker == "c" {
            if chapter_number == -1 {
                info.versification.push((chapter_text.clone(), (j as i32 - 1).to_string()));
            } else {
                info.versification.push((chapter_text.clone(), last_verse_number_string.clone()));
            }

            chapter_text = text.trim().to_string();
            if chapter_text.contains(' ') {
                chapter_text = chapter_text.split_whitespace().next().unwrap_or(&chapter_text).to_string();
                info.add_error(70, bos_book_code, &chapter_text, "0", format!("Unexpected space in chapter number field {:?}", text));
            }

            match chapter_text.parse::<i32>() {
                Ok(c) => chapter_number = c,
                Err(_) => {
                    chapter_number = if chapter_number == -1 { 1 } else { chapter_number + 1 };
                }
            }

            if chapter_number != last_chapter_number + 1 && (last_chapter_number != -1 || chapter_number != 1) {
                let message = if last_chapter_number == -1 {
                    format!("First chapter number is {chapter_number}")
                } else if chapter_number == last_chapter_number {
                    format!("Duplicated chapter number {chapter_number}")
                } else {
                    format!("Chapter numbers out of sequence: {chapter_number} after {last_chapter_number}")
                };
                let priority = if last_chapter_number == -1 { 60 } else { 98 };
                info.add_error(priority, bos_book_code, &chapter_text, "0", message);
            }
            last_chapter_number = chapter_number;
            last_verse_number_string = "0".to_string();
            last_verse_text = "0".to_string();
        } else if marker == "v" {
            if chapter_number == -1 && last_verse_text == "0" { // Only say it once
                info.add_error(97, bos_book_code, "-1", text, "Missing chapter number field before first verse".to_string());
            }
            if text.is_empty() { // validate_processed_markers() gives this a priority
                info.versification_errors.push(format!("{} {}:{} Missing verse number after verse {}", bos_book_code, chapter_text, last_verse_number_string, last_verse_number_string));
                continue;
            }

            let verse_text = text.to_string();
            let mut clean_verse_text = verse_text.clone();
            for c in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ[]()\\".chars() {
                clean_verse_text = clean_verse_text.replace(c, "");
            }

            let (verse_number_str, end_verse_number_str) = if clean_verse_text.contains('-') || clean_verse_text.contains('–') {
                let range_text = clean_verse_text.replace('–', "-");
                let bits: Vec<&str> = range_text.split('-').collect();
                let start = bits[0].to_string();
                let end = if bits.len() > 1 { bits[1].to_string() } else { start.clone() };
                
                info.combined_verses.push((chapter_text.clone(), verse_text.clone()));
                (start, end)
            } else if clean_verse_text.contains(',') {
                let bits: Vec<&str> = clean_verse_text.split(',').collect();
                let start = bits[0].to_string();
                let end = if bits.len() > 1 { bits[1].to_string() } else { start.clone() };
                
                info.combined_verses.push((chapter_text.clone(), verse_text.clone()));
                (start, end)
            } else {
                (clean_verse_text.clone(), clean_verse_text.clone())
            };

            let verse_number = verse_number_str.parse::<i32>().unwrap_or(999);
            let last_verse_number = last_verse_number_string.parse::<i32>().unwrap_or(999);

            // Verses can be split into segments, e.g., 5a then 5b, or 5 then 5a
            let is_next_segment = verse_number == last_verse_number && verse_text > last_verse_text
                && verse_text.ends_with(|c: char| c.is_ascii_alphabetic());
            if verse_number != last_verse_number + 1 && !is_next_segment {
                if verse_number <= last_verse_number {
                    let message = if verse_text == last_verse_text {
                        "Duplicated verse number".to_string()
                    } else {
                        format!("Verse numbers out of sequence: {verse_text} after {last_verse_text}")
                    };
                    info.add_error(95, bos_book_code, &chapter_text, &verse_text, message);
                    info.reordered_verses.push((chapter_text.clone(), last_verse_number_string.clone(), verse_text.clone()));
                } else {
                    let message = if verse_number == last_verse_number + 2 {
                        format!("Missing verse {}", last_verse_number + 1)
                    } else {
                        format!("Missing verses {}–{}", last_verse_number + 1, verse_number - 1)
                    };
                    info.add_error(50, bos_book_code, &chapter_text, &verse_text, message);
                    for n in (last_verse_number + 1)..verse_number {
                        info.omitted_verses.push((chapter_text.clone(), n.to_string()));
                    }
                }
            }
            last_verse_number_string = end_verse_number_str;
            last_verse_text = verse_text;
        }
    }

    info.versification.push((chapter_text, last_verse_number_string));
    info
}

/// Port of `InternalBibleBook.getAddedUnits`.
pub fn get_added_units(
    entries: &InternalBibleEntryList,
    bos_book_code: &str,
) -> AddedUnitsInfo {
    let mut info = AddedUnitsInfo::default();
    let mut chapter = "0".to_string();
    let mut verse = "0".to_string();

    for entry in entries.iter() {
        let marker = entry.marker();
        let text = entry.adjusted_text();

        if marker == "c" {
            chapter = text.split_whitespace().next().unwrap_or(text).to_string();
            verse = "0".to_string();
        } else if marker == "v" {
            if text.is_empty() {
                info.added_unit_errors.push(format!("{} Missing USFM verse number after v{}", bos_book_code, verse));
                continue;
            }
            verse = text.to_string();
        } else if marker == "p" {
            let mut suffix: Option<String> = None;
            loop {
                let current_ref = (chapter.clone(), verse.clone(), suffix.clone());
                if !info.paragraph_references.contains(&current_ref) {
                    info.paragraph_references.push(current_ref);
                    break;
                }
                suffix = match suffix {
                    None => Some("a".to_string()),
                    Some(s) => {
                        let next_char = (s.chars().next().unwrap() as u8 + 1) as char;
                        Some(next_char.to_string())
                    }
                };
            }
        } else if marker.starts_with('q') && marker.chars().nth(1).map_or(false, |c| c.is_ascii_digit()) {
            let level = marker[1..].parse::<i32>().unwrap_or(1);
            let mut suffix: Option<String> = None;
            loop {
                let current_ref = (chapter.clone(), verse.clone(), suffix.clone());
                if info.q_references.iter().all(|(r, _)| r != &current_ref) {
                    info.q_references.push((current_ref, level));
                    break;
                }
                suffix = match suffix {
                    None => Some("a".to_string()),
                    Some(s) => {
                        let next_char = (s.chars().next().unwrap() as u8 + 1) as char;
                        Some(next_char.to_string())
                    }
                };
            }
        } else if matches!(marker, "s1" | "s2" | "s3" | "s4" | "d" | "r" | "qa") {
            let adj_text = text.trim().replace("\\nd ", "").replace("\\nd*", "");
            info.section_headings.push(((chapter.clone(), verse.clone()), marker.to_string(), adj_text));
        }

        if marker == "r" {
            let mut section_ref_text = text.to_string();
            if section_ref_text.starts_with('(') && section_ref_text.ends_with(')') {
                section_ref_text = section_ref_text[1..section_ref_text.len()-1].to_string();
            }
            info.section_references.push(((chapter.clone(), verse.clone()), section_ref_text));
        }

        if text.contains("wj") {
            let wj_count = text.matches("wj").count() as i32 / 2;
            let wj_first = text.starts_with("\\wj ");
            let wj_last = text.ends_with("\\wj*");
            info.words_of_jesus.push(((chapter.clone(), verse.clone()), (entry.original_marker().to_string(), wj_count, wj_first, wj_last)));
        }
    }

    info
}

/// Join markers for a message, e.g., `\add, \nd`.
fn list_markers<'a>(markers: impl Iterator<Item = &'a &'a str>) -> String {
    markers.map(|marker| format!("\\{marker}")).collect::<Vec<_>>().join(", ")
}

/// Find any USFM attributes that aren't formatted like `|name="value" name="value"`,
///     e.g., `|link-href="https://x.org\jmp*` with a missing quote mark, because programs can't read those correctly.
///
/// Attributes without a name are ok, e.g., `\w gnat|gnats\w*`, so they're ignored.
///
/// Returns a message for each one.
fn find_malformed_attributes(text: &str) -> Vec<String> {
    use std::sync::LazyLock;
    static ATTRIBUTES_RE: LazyLock<regex::Regex> = LazyLock::new(|| {
        regex::Regex::new(r"\|(\s*[A-Za-z][A-Za-z0-9_-]*\s*=[^\\]*)(?:\\(\+?[a-z][a-z0-9]*(?:-[se])?)?\*)?").unwrap()
    });
    static CORRECT_RE: LazyLock<regex::Regex> = LazyLock::new(|| {
        regex::Regex::new(r#"^(?:\s*[A-Za-z][A-Za-z0-9_-]*\s*=\s*"[^"]*")+\s*$"#).unwrap()
    });

    if !text.contains('|') { return Vec::new(); }
    ATTRIBUTES_RE.captures_iter(text)
        .filter(|captures| !CORRECT_RE.is_match(&captures[1]))
        .map(|captures| {
            let place = captures.get(2).map_or(String::new(), |marker| format!("\\{} ", marker.as_str()));
            let found = if captures[0].chars().count() > 120 { captures[0].chars().take(120).chain("…".chars()).collect() } else { captures[0].to_string() };
            format!("The {place}attributes aren't formatted correctly (maybe a missing quote mark): {found}")
        })
        .collect()
}

/// Port of `InternalBibleBook.doCheckSFMs`.
pub fn do_check_sfms(
    entries: &InternalBibleEntryList,
    bos_book_code: &str,
    _work_name: &str,
    discovery: &DiscoveryFlags,
    _check_usfm_sequences: bool,
) -> CheckResults {
    let mut results = CheckResults::new();

    let mut empty_field_priority = 17;
    if discovery.partly_done { empty_field_priority = 47; }
    if discovery.percentage_progress > 95.0 { empty_field_priority = 87; }
    if discovery.seems_finished { empty_field_priority = 97; }

    let mut chapter = "-1".to_string();
    let mut verse = "-1".to_string();
    let mut section = bos_markers::MarkerSection::Other;
    let mut last_marker = "".to_string();

    for entry in entries.iter() {
        let marker = entry.marker();
        assert!(!marker.is_empty(), "Entry marker should never be empty");
        let original_marker = entry.original_marker();
        let text = entry.adjusted_text();
        let extras = entry.extras();
        let marker_text_empty = text.is_empty();

        if marker == "c" {
            if !text.is_empty() {
                chapter = text.split_whitespace().next().unwrap_or(text).to_string();
            }
            verse = "0".to_string();
        } else if marker == "v" {
            if !text.is_empty() {
                verse = text.split_whitespace().next().unwrap_or(text).to_string();
            }
        } else if chapter == "-1" && !matches!(marker, "headers" | "intro") {
            if let Ok(v) = verse.parse::<i32>() {
                verse = (v + 1).to_string();
            }
        }

        let line_location = format!("{} {}:{}", bos_book_code, chapter, verse);

        if entry.is_added() || marker == "v=" { // These aren't in the source file
            continue;
        }

        if marker_text_empty && extras.is_none_or(|extras| extras.is_empty()) && bos_markers::get_processed_marker_content_type(marker) == bos_markers::MarkerContentType::Always {
            results.add_priority_error(empty_field_priority, bos_book_code, &chapter, &verse, format!("Marker \\{} should always have text", original_marker));
            results.newline_marker_errors.push(format!("{} Marker \\{} should always have text", line_location, original_marker));
        }

        let new_section = bos_markers::marker_occurs_in(marker);
        if new_section != section
            && new_section != bos_markers::MarkerSection::Other // e.g., section headings and verse text don't change the section
            && !matches!(marker, "rem" | "sts" | "mte1" | "mte2") // These can be used after the headers
        {
            if section == bos_markers::MarkerSection::Other && new_section != bos_markers::MarkerSection::Header {
                if discovery.have_main_headings {
                    results.newline_marker_errors.push(format!("{} Missing Header section (went straight to {} section with \\{} marker)", line_location, new_section, original_marker));
                }
            } else if section != bos_markers::MarkerSection::Other && new_section == bos_markers::MarkerSection::Header
                && (chapter != "-1" || section == bos_markers::MarkerSection::Introduction) // Front and back matter books can have several titles
            {
                results.newline_marker_errors.push(format!("{} Didn't expect Header section after {} section (with \\{} marker)", line_location, section, original_marker));
            }
            section = new_section;
        }

        if marker == "nb" && matches!(last_marker.as_str(), "s" | "s1" | "s2" | "s3" | "s4" | "qa") {
            results.newline_marker_errors.push(format!("{} \\nb not allowed immediately after \\{} section heading", line_location, last_marker));
        }

        if marker != "rem" {
            // The original text still has the notes and word attributes in it
            for message in find_malformed_attributes(entry.original_text()) {
                results.internal_marker_errors.push(format!("{line_location} {message}"));
            }
        }

        if !text.is_empty() && text.contains('\\') {
            let mut hierarchy = Vec::new();
            static INT_MARKER_RE: std::sync::LazyLock<regex::Regex> = std::sync::LazyLock::new(|| {
                regex::Regex::new(r"\\(\+?[a-z][a-z0-9]*(?:-[se])?\*?)").unwrap()
            });

            for cap in INT_MARKER_RE.captures_iter(text) {
                let int_marker = cap.get(1).unwrap().as_str();
                *results.internal_marker_counts.entry(int_marker.to_string()).or_insert(0) += 1;
                if int_marker.ends_with('*') {
                    let closed_marker = &int_marker[..int_marker.len()-1];
                    let closure = bos_markers::get_marker_closure_type(closed_marker);
                    if closure == bos_markers::MarkerClosureType::Never {
                        results.internal_marker_errors.push(format!("{} Marker \\{} cannot be closed", line_location, closed_marker));
                    } else if hierarchy.last() == Some(&closed_marker) {
                        hierarchy.pop();
                    } else if hierarchy.contains(&closed_marker) {
                        results.internal_marker_errors.push(format!("{} Internal markers appear to overlap: \\{}* found when {} still open", line_location, closed_marker, list_markers(hierarchy.last().into_iter())));
                        hierarchy.retain(|open_marker| *open_marker != closed_marker); // So we don't also say that it's not closed
                    } else {
                        results.internal_marker_errors.push(format!("{} Unexpected internal closing marker: \\{}", line_location, int_marker));
                    }
                } else {
                    let closure = bos_markers::get_marker_closure_type(int_marker);
                    let is_standalone = int_marker.trim_start_matches('+').starts_with('z') // e.g., \z1
                        && !text[cap.get(0).unwrap().end()..].contains(&format!("\\{int_marker}*"));
                    if closure != bos_markers::MarkerClosureType::Never && !is_standalone {
                        hierarchy.push(int_marker);
                    }
                }
            }
            hierarchy.retain(|open_marker| bos_markers::get_marker_closure_type(open_marker) == bos_markers::MarkerClosureType::Always);
            if !hierarchy.is_empty() {
                results.internal_marker_errors.push(format!("{} These markers appear not to be closed: {}", line_location, list_markers(hierarchy.iter())));
            }
        }

        last_marker = marker.to_string();
    }

    results
}

/// Port of `InternalBibleBook.doCheckSpeechMarks`.
pub fn do_check_speech_marks(
    entries: &InternalBibleEntryList,
    bos_book_code: &str,
    opening_chars: &str,
    closing_chars: &str,
) -> CheckResults {
    let mut results = CheckResults::new();
    let mut speech_mark_errors = Vec::new();
    let mut open_speech_chars: Vec<char> = Vec::new();

    let mut chapter = "-1".to_string();
    let mut verse = "-1".to_string();

    for entry in entries.iter() {
        let marker = entry.marker();
        let text = entry.adjusted_text();
        let clean_text = entry.clean_text();

        if marker == "c" {
            if !text.is_empty() {
                chapter = text.split_whitespace().next().unwrap_or(text).to_string();
            }
            verse = "0".to_string();
        } else if marker == "v" {
            if !text.is_empty() {
                verse = text.split_whitespace().next().unwrap_or(text).to_string();
            }
        }

        let line_location = format!("{} {}:{}", bos_book_code, chapter, verse);

        for c in clean_text.chars() {
            if opening_chars.contains(c) {
                if open_speech_chars.last() == Some(&c) {
                    speech_mark_errors.push(format!("{} Improperly nested speech marks {} after {:?}", line_location, c, open_speech_chars));
                    results.add_priority_error(55, bos_book_code, &chapter, &verse, format!("Improperly nested speech marks {} after {:?}", c, open_speech_chars));
                }
                open_speech_chars.push(c);
            } else if closing_chars.contains(c) {
                let close_idx = closing_chars.find(c).unwrap();
                if open_speech_chars.is_empty() {
                    if c != '?' && c != '!' {
                        speech_mark_errors.push(format!("{} Unexpected {:?} speech closing character", line_location, c));
                        results.add_priority_error(52, bos_book_code, &chapter, &verse, format!("Unexpected {:?} speech closing character", c));
                    }
                } else {
                    let last_open = open_speech_chars.last().unwrap();
                    let open_idx = opening_chars.find(*last_open).unwrap();
                    if close_idx == open_idx {
                        open_speech_chars.pop();
                    } else if c != '?' && c != '!' {
                        speech_mark_errors.push(format!("{} Mismatched {:?} speech closing character after {:?}", line_location, c, open_speech_chars));
                        results.add_priority_error(51, bos_book_code, &chapter, &verse, format!("Mismatched {:?} speech closing character after {:?}", c, open_speech_chars));
                    }
                }
            }
        }

        if let Some(extras) = entry.extras() {
            for extra in extras.iter() {
                let mut note_open_chars = Vec::new();
                for c in extra.clean_note_text().chars() {
                    if opening_chars.contains(c) {
                        if note_open_chars.last() == Some(&c) {
                            speech_mark_errors.push(format!("{} Improperly nested speech marks {} after {:?} in note", line_location, c, note_open_chars));
                            results.add_priority_error(45, bos_book_code, &chapter, &verse, format!("Improperly nested speech marks {} after {:?} in note", c, note_open_chars));
                        }
                        note_open_chars.push(c);
                    } else if closing_chars.contains(c) {
                        let close_idx = closing_chars.find(c).unwrap();
                        if note_open_chars.is_empty() {
                            if c != '?' && c != '!' {
                                speech_mark_errors.push(format!("{} Unexpected {:?} speech closing character in note", line_location, c));
                                results.add_priority_error(43, bos_book_code, &chapter, &verse, format!("Unexpected {:?} speech closing character in note", c));
                            }
                        } else {
                            let last_open = note_open_chars.last().unwrap();
                            let open_idx = opening_chars.find(*last_open).unwrap();
                            if close_idx == open_idx {
                                note_open_chars.pop();
                            } else if c != '?' && c != '!' {
                                speech_mark_errors.push(format!("{} Mismatched {:?} speech closing character after {:?} in note", line_location, c, note_open_chars));
                                results.add_priority_error(42, bos_book_code, &chapter, &verse, format!("Mismatched {:?} speech closing character after {:?} in note", c, note_open_chars));
                            }
                        }
                    }
                }
                if !note_open_chars.is_empty() {
                    speech_mark_errors.push(format!("{} Unclosed {:?} speech marks at end of note", line_location, note_open_chars));
                    results.add_priority_error(47, bos_book_code, &chapter, &verse, format!("Unclosed {:?} speech marks at end of note", note_open_chars));
                }
            }
        }
    }

    if !open_speech_chars.is_empty() {
        results.validation_errors.push(format!("{} Unclosed {:?} speech marks at end of book", bos_book_code, open_speech_chars));
        results.add_priority_error(54, bos_book_code, &chapter, &verse, format!("Unclosed {:?} speech marks at end of book", open_speech_chars));
    }

    results.speech_mark_errors = speech_mark_errors;
    results
}

/// Hebrew punctuation that can stand alone between words (or begin or end one),
/// e.g., in the WLC: maqaf, paseq, sof pasuq and nun hafukha.
/// (These characters are only used in Hebrew script, so we don't need to check the language.)
pub const HEBREW_WORD_PUNCT_CHARS: &str = "\u{05BE}\u{05C0}\u{05C3}\u{05C6}";

/// Port of `InternalBibleBook.doCheckWords`.
pub fn do_check_words(
    entries: &InternalBibleEntryList,
    bos_book_code: &str,
    leading_punct: &str,
    trailing_punct: &str,
) -> CheckResults {
    let mut results = CheckResults::new();
    let mut word_errors = Vec::new();
    let mut last_word = String::new();
    let mut last_raw_word = String::new();

    let mut chapter = "-1".to_string();
    let mut verse = "-1".to_string();

    for entry in entries.iter() {
        let marker = entry.marker();
        let text = entry.adjusted_text();
        let clean_text = entry.clean_text();

        if marker == "c" {
            if !text.is_empty() {
                chapter = text.split_whitespace().next().unwrap_or(text).to_string();
            }
            verse = "0".to_string();
        } else if marker == "v" {
            if !text.is_empty() {
                verse = text.split_whitespace().next().unwrap_or(text).to_string();
            }
        }

        let line_location = format!("{} {}:{}", bos_book_code, chapter, verse);

        if !clean_text.is_empty() && (marker == "v~" || bos_markers::is_newline_marker(marker) || bos_markers::alternative_for(marker).is_some()) {
            let words = clean_text.replace('—', " ").replace('–', " ");
            for (j, raw_word) in words.split_whitespace().enumerate() {
                if (marker == "c" || marker == "v") && j == 0 && raw_word.chars().all(|c| c.is_ascii_digit()) {
                    continue;
                }

                let mut word = raw_word.to_string();
                while let Some(first) = word.chars().next() {
                    if !leading_punct.contains(first) && !HEBREW_WORD_PUNCT_CHARS.contains(first) { break; }
                    word.remove(0);
                }
                while let Some(last) = word.chars().last() {
                    if !trailing_punct.contains(last) && !HEBREW_WORD_PUNCT_CHARS.contains(last) { break; }
                    word.pop();
                }

                if !word.is_empty() {
                    if !word.chars().next().unwrap().is_alphanumeric() {
                        word_errors.push(format!("{} Have unexpected character starting word {:?}", line_location, word));
                    }

                    if word.to_lowercase() == last_word.to_lowercase() {
                        word_errors.push(format!("{} Have possible repeated word with {} {}", line_location, last_raw_word, raw_word));
                    }

                    last_word = word;
                    last_raw_word = raw_word.to_string();
                } else if raw_word.chars().any(|c| HEBREW_WORD_PUNCT_CHARS.contains(c)) {
                    last_word.clear(); // A paseq often marks a deliberately repeated word, so it's not a possible error
                }
            }
        }

        if let Some(extras) = entry.extras() {
            for extra in extras.iter() {
                let note_words = extra.clean_note_text().replace('—', " ").replace('–', " ");
                for raw_word in note_words.split_whitespace() {
                    let mut word = raw_word.to_string();
                    while !word.is_empty() && leading_punct.contains(word.chars().next().unwrap()) {
                        word.remove(0);
                    }
                    while !word.is_empty() && trailing_punct.contains(word.chars().last().unwrap()) {
                        word.pop();
                    }
                }
            }
        }
    }

    results.word_errors = word_errors;
    results
}

fn has_closing_punctuation(text: &str) -> bool {
    if text.is_empty() { return false; }
    let last = text.chars().last().unwrap();
    if ".።?!".contains(last) { return true; }
    if text.len() >= 2 {
        let second_last = text.chars().nth(text.chars().count() - 2).unwrap();
        if ".።".contains(second_last) && ")]\"'\"'”’»›".contains(last) {
            return true;
        }
    }
    false
}

/// Does this line contain a picture (e.g., a logo on a title page), so it doesn't need any text?
fn has_figure(entry: &InternalBibleEntry) -> bool {
    entry.extras().is_some_and(|extras| extras.iter().any(|extra| extra.extra_type() == bos_markers::ExtraType::Figure))
}

/// Port of `InternalBibleBook.doCheckHeadings`.
pub fn do_check_headings(
    entries: &InternalBibleEntryList,
    bos_book_code: &str,
    _discovery: &DiscoveryFlags,
    check_style: bool,
) -> CheckResults {
    let mut results = CheckResults::new();
    let mut heading_errors = Vec::new();

    let mut chapter = "-1".to_string();
    let mut verse = "-1".to_string();

    for (j, entry) in entries.iter().enumerate() {
        let marker = entry.marker();
        let text = entry.adjusted_text();

        if marker == "c" {
            if !text.is_empty() {
                chapter = text.split_whitespace().next().unwrap_or(text).to_string();
            }
            verse = "0".to_string();
        } else if marker == "v" {
            if !text.is_empty() {
                verse = text.split_whitespace().next().unwrap_or(text).to_string();
            }
        }

        let line_location = format!("{} {}:{}", bos_book_code, chapter, verse);

        if marker.starts_with("mt") {
            if text.is_empty() {
                if has_figure(entry) { continue; }
                heading_errors.push(format!("{} Missing title text for marker \\{}", line_location, entry.original_marker()));
                results.add_priority_error(59, bos_book_code, &chapter, &verse, "Missing title text".to_string());
            } else if check_style && (text.ends_with('.') || text.ends_with('።')) {
                heading_errors.push(format!("{} \\{} title ends with a period: {}", line_location, entry.original_marker(), text));
                results.add_priority_error(69, bos_book_code, &chapter, &verse, "Title ends with a period".to_string());
            }
        } else if matches!(marker, "s1" | "s2" | "s3" | "s4" | "qa") {
            if text.is_empty() {
                if has_figure(entry) { continue; }
                heading_errors.push(format!("{} Missing heading text for marker \\{}", line_location, entry.original_marker()));
                results.add_priority_error(58, bos_book_code, &chapter, &verse, "Missing heading text".to_string());
            } else if check_style && (text.ends_with('.') || text.ends_with('።')) {
                heading_errors.push(format!("{} \\{} heading ends with a period: {}", line_location, entry.original_marker(), text));
                results.add_priority_error(68, bos_book_code, &chapter, &verse, "Heading ends with a period".to_string());
            }
        } else if marker == "d" {
            if text.is_empty() {
                // In some versifications, the Psalm title is (or is in) the first verse, i.e., \d is followed by \v 1
                if entries.iter().skip(j + 1).find(|next_entry| !is_internal_entry(next_entry)).is_some_and(|next_entry| next_entry.marker() == "v") {
                    continue;
                }
                heading_errors.push(format!("{} Missing heading text for marker \\{}", line_location, entry.original_marker()));
                results.add_priority_error(57, bos_book_code, &chapter, &verse, "Missing heading text".to_string());
            } else if check_style && !text.ends_with(':') && !has_closing_punctuation(text) {
                heading_errors.push(format!("{} \\{} heading should have closing punctuation (period): {}", line_location, entry.original_marker(), text));
                results.add_priority_error(67, bos_book_code, &chapter, &verse, "Heading should have closing punctuation (period)".to_string());
            }
        }
    }

    results.heading_errors = heading_errors;
    results
}

/// Port of `InternalBibleBook.doCheckIntroduction`.
pub fn do_check_introduction(
    entries: &InternalBibleEntryList,
    bos_book_code: &str,
    check_style: bool,
) -> CheckResults {
    let mut results = CheckResults::new();
    let mut intro_errors = Vec::new();

    let mut chapter = "-1".to_string();
    let mut verse = "-1".to_string();

    for entry in entries.iter() {
        let marker = entry.marker();
        let text = entry.adjusted_text();
        let clean_text = entry.clean_text();

        if marker == "c" {
            if !text.is_empty() {
                chapter = text.split_whitespace().next().unwrap_or(text).to_string();
            }
            verse = "0".to_string();
        } else if marker == "v" {
            if !text.is_empty() {
                verse = text.split_whitespace().next().unwrap_or(text).to_string();
            }
        }

        let line_location = format!("{} {}:{}", bos_book_code, chapter, verse);

        if matches!(marker, "imt1" | "imt2" | "imt3" | "imt4" | "is1" | "is2") {
            if clean_text.is_empty() {
                if has_figure(entry) { continue; }
                intro_errors.push(format!("{} Missing heading text for marker \\{}", line_location, entry.original_marker()));
                results.add_priority_error(39, bos_book_code, &chapter, &verse, "Missing heading text".to_string());
            } else if check_style && (clean_text.ends_with('.') || clean_text.ends_with('።')) {
                intro_errors.push(format!("{} \\{} heading ends with a period: {}", line_location, entry.original_marker(), text));
                results.add_priority_error(49, bos_book_code, &chapter, &verse, "Heading ends with a period".to_string());
            }
        } else if marker == "iot" && !entry.is_added() {
            if clean_text.is_empty() {
                if has_figure(entry) { continue; }
                intro_errors.push(format!("{} Missing outline title text for marker \\{}", line_location, entry.original_marker()));
                results.add_priority_error(38, bos_book_code, &chapter, &verse, "Missing outline title text".to_string());
            } else if check_style && (clean_text.ends_with('.') || clean_text.ends_with('።')) {
                intro_errors.push(format!("{} \\{} heading ends with a period: {}", line_location, entry.original_marker(), text));
                results.add_priority_error(48, bos_book_code, &chapter, &verse, "Heading ends with a period".to_string());
            }
        } else if matches!(marker, "ip" | "ipi" | "im" | "imi") {
            if clean_text.is_empty() {
                if has_figure(entry) { continue; }
                intro_errors.push(format!("{} Missing introduction text for marker \\{}", line_location, entry.original_marker()));
                results.add_priority_error(36, bos_book_code, &chapter, &verse, "Missing introduction text".to_string());
            } else if check_style && !clean_text.ends_with(':') && !has_closing_punctuation(clean_text) {
                intro_errors.push(format!("{} \\{} introduction text does not have closing punctuation (period): {}", line_location, entry.original_marker(), text));
                results.add_priority_error(46, bos_book_code, &chapter, &verse, "Introduction text ends without closing punctuation (period)".to_string());
            }
        }
    }

    results.introduction_errors = intro_errors;
    results
}

/// Port of `InternalBibleBook.doCheckNotes`.
pub fn do_check_notes(
    entries: &InternalBibleEntryList,
    bos_book_code: &str,
    _discovery: &DiscoveryFlags,
) -> CheckResults {
    let mut results = CheckResults::new();
    let mut footnote_errors = Vec::new();
    let mut xref_errors = Vec::new();

    let mut chapter = "-1".to_string();
    let mut verse = "-1".to_string();

    for entry in entries.iter() {
        let marker = entry.marker();
        let text = entry.adjusted_text();

        if marker == "c" {
            if !text.is_empty() {
                chapter = text.split_whitespace().next().unwrap_or(text).to_string();
            }
            verse = "0".to_string();
        } else if marker == "v" {
            if !text.is_empty() {
                verse = text.split_whitespace().next().unwrap_or(text).to_string();
            }
        }

        let line_location = format!("{} {}:{}", bos_book_code, chapter, verse);

        if let Some(extras) = entry.extras() {
            for extra in extras.iter() {
                let extra_text = extra.note_text();
                let clean_extra_text = extra.clean_note_text();
                
                // Extract markers from extra_text
                static EXTRA_INT_MARKER_RE: std::sync::LazyLock<regex::Regex> = std::sync::LazyLock::new(|| {
                    regex::Regex::new(r"\\(\+?[a-z][a-z0-9]*(?:-[se])?\*?)").unwrap()
                });
                for cap in EXTRA_INT_MARKER_RE.captures_iter(extra_text) {
                    let int_marker = cap.get(1).unwrap().as_str();
                    *results.note_marker_counts.entry(int_marker.to_string()).or_insert(0) += 1;
                }

                if matches!(extra.extra_type(), crate::bos_markers::ExtraType::Footnote | crate::bos_markers::ExtraType::Endnote) {
                    if clean_extra_text.ends_with(' ') {
                        footnote_errors.push(format!("{} Footnote seems to have an extra space at end: {:?}", line_location, extra_text));
                        results.add_priority_error(32, bos_book_code, &chapter, &verse, "Extra space at end of footnote".to_string());
                    }
                } else if matches!(extra.extra_type(), crate::bos_markers::ExtraType::CrossRef) {
                    if clean_extra_text.ends_with(' ') {
                        xref_errors.push(format!("{} Cross-reference seems to have an extra space at end: {:?}", line_location, extra_text));
                        results.add_priority_error(30, bos_book_code, &chapter, &verse, "Extra space at end of cross-reference".to_string());
                    }
                }
            }
        }
    }

    results.note_marker_errors = footnote_errors;
    results.validation_errors = xref_errors;
    results
}

/// Port of `InternalBibleBook.doCheckCharacters`.
pub fn do_check_characters(
    _entries: &InternalBibleEntryList,
    _bos_book_code: &str,
) -> CheckResults {
    CheckResults::default()
}

/// Main entry point for checking a Bible book in Rust.
pub fn check_book(
    entries: &InternalBibleEntryList,
    bos_book_code: &str,
    work_name: &str,
    options: &CheckOptions,
    discovery: &DiscoveryFlags,
) -> CheckResults {
    let mut results = CheckResults::new();

    if options.check_sfms {
        let r = do_check_sfms(entries, bos_book_code, work_name, discovery, true);
        results.newline_marker_errors.extend(r.newline_marker_errors);
        results.internal_marker_errors.extend(r.internal_marker_errors);
        results.priority_errors.extend(r.priority_errors);
    }

    if options.check_speech_marks {
        let r = do_check_speech_marks(entries, bos_book_code, &options.opening_chars, &options.closing_chars);
        results.speech_mark_errors.extend(r.speech_mark_errors);
        results.priority_errors.extend(r.priority_errors);
        results.validation_errors.extend(r.validation_errors);
    }

    if options.check_words {
        let r = do_check_words(entries, bos_book_code, &options.leading_punct, &options.trailing_punct);
        results.word_errors.extend(r.word_errors);
        results.priority_errors.extend(r.priority_errors);
    }

    if options.check_headings {
        let r = do_check_headings(entries, bos_book_code, discovery, options.check_style);
        results.heading_errors.extend(r.heading_errors);
        results.priority_errors.extend(r.priority_errors);
    }

    if options.check_introduction {
        let r = do_check_introduction(entries, bos_book_code, options.check_style);
        results.introduction_errors.extend(r.introduction_errors);
        results.priority_errors.extend(r.priority_errors);
    }

    if options.check_notes {
        let r = do_check_notes(entries, bos_book_code, discovery);
        results.note_marker_errors.extend(r.note_marker_errors);
        results.priority_errors.extend(r.priority_errors);
        results.validation_errors.extend(r.validation_errors);
    }

    results
}

/// Perform validation checks on all books in parallel.
pub fn check_bible(
    books: &IndexMap<String, InternalBibleEntryList>,
    work_name: &str,
    options: &CheckOptions,
    discovery: &crate::discovery::BibleDiscoveryResults,
) -> IndexMap<String, CheckResults> {
    books
        .par_iter()
        .map(|(bbb, entries)| {
            let disc = discovery
                .books
                .get(bbb)
                .map(|r| DiscoveryFlags {
                    partly_done: r.partly_done,
                    percentage_progress: r.percentage_progress.unwrap_or(0) as f32,
                    seems_finished: r.seems_finished.unwrap_or(false),
                    have_main_headings: r.have_main_headings,
                    have_introductory_text: r.have_introductory_text,
                })
                .unwrap_or_default();
            let results = check_book(entries, bbb, work_name, options, &disc);
            (bbb.clone(), results)
        })
        .collect()
}

/// Validate processed markers for all books in parallel.
pub fn validate_bible_markers(
    books: &IndexMap<String, InternalBibleEntryList>,
    work_name: &str,
    strict_checking: bool,
) -> IndexMap<String, CheckResults> {
    books
        .par_iter()
        .map(|(bbb, entries)| {
            let results = validate_processed_markers(entries, bbb, work_name, strict_checking);
            (bbb.clone(), results)
        })
        .collect()
}

/// Get versification info for all books in parallel.
pub fn get_bible_versification(
    books: &IndexMap<String, InternalBibleEntryList>,
    work_name: &str,
) -> IndexMap<String, VersificationInfo> {
    books
        .par_iter()
        .map(|(bbb, entries)| {
            let info = get_versification(entries, bbb, work_name);
            (bbb.clone(), info)
        })
        .collect()
}

/// Get added units for all books in parallel.
pub fn get_bible_added_units(
    books: &IndexMap<String, InternalBibleEntryList>,
) -> IndexMap<String, AddedUnitsInfo> {
    books
        .par_iter()
        .map(|(bbb, entries)| {
            let info = get_added_units(entries, bbb);
            (bbb.clone(), info)
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use crate::processing::{process_lines, ProcessLinesOptions};
    use bos_books_codes::is_valid_bos_book_code;

    #[test]
    fn test_standalone_hebrew_punctuation_is_not_a_word_error() {
        let check = |text: &str| {
            let raw_lines = vec![
                ("id".to_string(), "GEN".to_string()), ("c".to_string(), "1".to_string()), ("p".to_string(), String::new()),
                ("v".to_string(), format!("1 {text}")),
            ];
            let entries = process_lines(raw_lines, "GEN", "Test", &ProcessLinesOptions::default());
            let options = CheckOptions::default();
            do_check_words(&entries, "GEN", &options.leading_punct, &options.trailing_punct).word_errors
        };
        // Paseq, nun hafukha, maqaf and sof pasuq standing alone, or attached to the start or end of a word
        assert_eq!(check("וַיֹּאמֶר ׀ אֱלֹהִים ׆ יְהִי ־ אוֹר ׃ ־עַל כֹּל׃ אֶחָד׀"), Vec::<String>::new());
        assert_eq!(check("אוֹר ׀ אוֹר"), Vec::<String>::new());
        assert_eq!(check("אוֹר אוֹר").len(), 1);
        // But other unexpected characters are still reported
        assert_eq!(check("אוֹר ¶אֶחָד").len(), 1);
        assert_eq!(check("אור ׀ ¶אחד")[0], "GEN 1:1 Have unexpected character starting word \"¶אחד\"");
    }

    #[test]
    fn test_malformed_attributes() {
        for text in [
            r#"\jmp here|link-href="https://x.org/a?b=c"\jmp*, \w gnat|gnats\w*, \jmp here|https://x.org/a?b=c\jmp*"#,
            r#"\zaln-s | x-strong="H1" x-lemma="" \*\w one|x-occurrence="1" x-occurrences="1"\w*\zaln-e\*"#,
        ] {
            assert!(find_malformed_attributes(text).is_empty(), "{text}");
        }
        for text in [
            r#"\jmp here|link-href="https://x.org\jmp*"#, r#"\jmp here|link-href=https://x.org"\jmp*"#, r#"\jmp here|link-href=https://x.org\jmp*"#,
            r#"\jmp a \+bd b\+bd* c|link-href=“https://x.org”\jmp*"#, r#"\w one|lemma="a strong="H1"\w*"#, r#"\jmp here|link-href="https://x.org" not closed"#,
        ] {
            assert_eq!(find_malformed_attributes(text).len(), 1, "{text}");
        }
    }

    #[test]
    fn test_milestones_and_new_character_markers_are_not_errors() {
        let check = |text: &str| {
            let raw_lines = vec![
                ("id".to_string(), "MRK".to_string()), ("c".to_string(), "1".to_string()), ("p".to_string(), String::new()),
                ("v".to_string(), format!("1 {text}")),
            ];
            let entries = process_lines(raw_lines, "MRK", "Test", &ProcessLinesOptions::default());
            let mut errors = validate_processed_markers(&entries, "MRK", "Test", true).validation_errors;
            errors.extend(do_check_sfms(&entries, "MRK", "Test", &DiscoveryFlags::default(), true).internal_marker_errors);
            errors
        };
        let errors = check(r#"\qt-s |who="Jesus"\*The \ta color|a-uk="colour"\ta* of \wl amen|he\wl*.\qt-e\* \ts-s\*"#);
        assert!(errors.is_empty(), "{errors:?}");
        assert_eq!(check(r"The \wl amen of it").len(), 1); // Not closed
    }

    #[test]
    fn test_oet_lv_checking() {
        let test_folder_path = "../../Tests/DataFilesForTests/OET-LV";

        let paths = fs::read_dir(test_folder_path).expect("Could not read OET-LV folder");
        for path in paths {
            let path = path.unwrap().path();
            if path.is_file() && path.extension().and_then(|s| s.to_str()) == Some("ESFM") {
                let filename = path.file_name().unwrap().to_str().unwrap();
                // OET-LV_HAG.ESFM -> HAG
                let bos_book_code = filename.split('_').nth(1).unwrap().split('.').next().unwrap();
                assert!(is_valid_bos_book_code(bos_book_code), "Invalid book code: {}", bos_book_code); // Not really required here, but a good test for bos_books_codes
                
                let content = fs::read_to_string(&path).expect("Could not read file");
                let mut raw_lines = Vec::new();
                for line in content.lines() {
                    if line.trim().is_empty() { continue; }
                    let (marker, text) = match line.split_once(' ') {
                        Some((m, t)) => (m, t),
                        None => (line, ""),
                    };
                    let marker = marker.strip_prefix('\\').unwrap_or(marker);
                    raw_lines.push((marker.to_string(), text.to_string()));
                }

                let options = ProcessLinesOptions::default();
                let processed = process_lines(raw_lines, bos_book_code, "OET-LV", &options);

                let results = check_book(&processed, bos_book_code, "OET-LV", &CheckOptions {
                    check_sfms: true,
                    check_speech_marks: true,
                    check_words: true,
                    check_headings: true,
                    check_introduction: true,
                    check_notes: true,
                    check_added_units: true,
                    check_style: true,
                    opening_chars: "“‘«‹".to_string(),
                    closing_chars: "”’»›".to_string(),
                    leading_punct: "([\"'“‘«‹".to_string(),
                    trailing_punct: ".,;:!?)]\"'”’»›".to_string(),
                }, &DiscoveryFlags {
                    have_introductory_text: true,
                    have_main_headings: true,
                    partly_done: false,
                    percentage_progress: 100.0,
                    seems_finished: true,
                });
                println!("Checked OET-LV {}: {} priority errors, {} newline marker errors, {} internal marker errors, {} speech mark errors, {} word errors, {} heading errors, {} introduction errors, {} note marker errors, {} validation errors", bos_book_code, results.priority_errors.len(), results.newline_marker_errors.len(), results.internal_marker_errors.len(), results.speech_mark_errors.len(), results.word_errors.len(), results.heading_errors.len(), results.introduction_errors.len(), results.note_marker_errors.len(), results.validation_errors.len());
                if bos_book_code == "HAG" && results.priority_errors.len() > 0 {
                    println!("Priority errors for OET-LV HAG:");
                    for error in results.priority_errors.iter() {
                        println!("  {:?}", error);
                    }
                }
            }
        }
    }

    #[test]
    #[ignore = "Test not finished yet"]
    fn test_oet_rv_checking() {
        let test_folder_path = "../../Tests/DataFilesForTests/OET-RV";

        let paths = fs::read_dir(test_folder_path).expect("Could not read OET-RV folder");
        for path in paths {
            let path = path.unwrap().path();
            if path.is_file() && path.extension().and_then(|s| s.to_str()) == Some("ESFM") {
                let filename = path.file_name().unwrap().to_str().unwrap();
                // OET-RV_HAG.ESFM -> HAG
                let bos_book_code = filename.split('_').nth(1).unwrap().split('.').next().unwrap();
                assert!(is_valid_bos_book_code(bos_book_code), "Invalid book code: {}", bos_book_code); // Not really required here, but a good test for bos_books_codes
                
                let content = fs::read_to_string(&path).expect("Could not read file");
                let mut raw_lines = Vec::new();
                for line in content.lines() {
                    if line.trim().is_empty() { continue; }
                    let (marker, text) = match line.split_once(' ') {
                        Some((m, t)) => (m, t),
                        None => (line, ""),
                    };
                    let marker = marker.strip_prefix('\\').unwrap_or(marker);
                    raw_lines.push((marker.to_string(), text.to_string()));
                }

                let options = ProcessLinesOptions::default();
                let processed = process_lines(raw_lines, bos_book_code, "OET-RV", &options);

                let results = check_book(&processed, bos_book_code, "OET-RV", &CheckOptions {
                    check_sfms: true,
                    check_speech_marks: true,
                    check_words: true,
                    check_headings: true,
                    check_introduction: true,
                    check_notes: true,
                    check_added_units: true,
                    check_style: true,
                    opening_chars: "“‘«‹".to_string(),
                    closing_chars: "”’»›".to_string(),
                    leading_punct: "([\"'“‘«‹".to_string(),
                    trailing_punct: ".,;:!?)]\"'”’»›".to_string(),
                }, &DiscoveryFlags {
                    have_introductory_text: true,
                    have_main_headings: true,
                    partly_done: false,
                    percentage_progress: 100.0,
                    seems_finished: true,
                });
                println!("Checked OET-RV {}: {} priority errors, {} newline marker errors, {} internal marker errors, {} speech mark errors, {} word errors, {} heading errors, {} introduction errors, {} note marker errors, {} validation errors", bos_book_code, results.priority_errors.len(), results.newline_marker_errors.len(), results.internal_marker_errors.len(), results.speech_mark_errors.len(), results.word_errors.len(), results.heading_errors.len(), results.introduction_errors.len(), results.note_marker_errors.len(), results.validation_errors.len());
                if bos_book_code == "HAG" && results.priority_errors.len() > 0 {
                    println!("Priority errors for OET-RV HAG:");
                    for error in results.priority_errors.iter() {
                        println!("  {:?}", error);
                    }
                }
            }
        }
    }
}
