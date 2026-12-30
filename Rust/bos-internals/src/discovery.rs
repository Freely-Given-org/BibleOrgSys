//! Bible discovery logic for calculating statistics and identifying features.

use crate::entry_lists::InternalBibleEntryList;
use crate::bos_markers::ExtraType;
use crate::parsing::strip_word_ends_punctuation;
use indexmap::IndexMap;
use usfm_markers::is_printed;
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

// Use the BOS book codes (e.g., SA1 not 1SA) to decide which part of the Bible each book is in
pub use bos_books_codes::{is_deuterocanon_nr, is_new_testament_nr, is_old_testament_nr};

/// Counts for the whole Bible and for each of its parts.
#[derive(Debug, Clone, Copy, Serialize, Deserialize, Default, PartialEq, Eq)]
pub struct CountsByPart {
    pub all: u32,
    pub ot: u32,
    pub nt: u32,
    pub dc: u32,
    pub other: u32,
}

/// The part of the Bible that a book is in.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BiblePart { OT, NT, DC, Other }

impl BiblePart {
    pub fn of(bbb: &str) -> Self {
        if is_old_testament_nr(bbb) { BiblePart::OT }
        else if is_new_testament_nr(bbb) { BiblePart::NT }
        else if is_deuterocanon_nr(bbb) { BiblePart::DC }
        else { BiblePart::Other }
    }
}

impl CountsByPart {
    pub fn add(&mut self, part: BiblePart, count: u32) {
        self.all += count;
        match part {
            BiblePart::OT => self.ot += count,
            BiblePart::NT => self.nt += count,
            BiblePart::DC => self.dc += count,
            BiblePart::Other => self.other += count,
        }
    }
}

/// Discovery results for a single Bible book.
#[derive(Debug, Clone, Serialize, Deserialize, Default)]
#[serde(rename_all = "camelCase")]
pub struct BookDiscoveryResults {
    pub chapter_count: Option<u16>,
    pub verse_count: Option<u16>,
    pub completed_verse_count: u16,
    pub percentage_progress: Option<u8>,
    pub have_populated_cv_markers: bool,
    pub have_paragraph_markers: bool,
    pub have_introductory_markers: bool,
    pub have_main_headings: bool,
    pub main_headings_count: u16,
    pub have_section_headings: bool,
    pub section_headings_count: u16,
    pub have_section_references: bool,
    pub section_references_count: u16,
    pub have_tables: bool,
    pub have_lists: bool,
    pub figures_count: u16,
    pub have_footnotes: bool,
    pub have_footnote_origins: bool,
    pub footnotes_count: u16,
    pub have_cross_references: bool,
    pub have_cross_reference_origins: bool,
    pub cross_references_count: u16,
    pub section_references_parenthesis_ratio: f32,
    pub footnotes_period_ratio: f32,
    pub cross_references_period_ratio: f32,
    pub have_introductory_text: bool,
    pub have_verse_text: bool,
    pub have_nested_usf_markers: bool,
    pub seems_finished: Option<bool>,
    pub not_started: bool,
    pub partly_done: bool,
    pub word_count: u32,
    pub unique_word_count: u32,
    pub all_word_counts: HashMap<String, u32>,
    pub all_case_insensitive_word_counts: HashMap<String, u32>,
    pub main_text_word_counts: HashMap<String, u32>,
    pub main_text_case_insensitive_word_counts: HashMap<String, u32>,
}

/// Discovery results for an entire Bible.
#[derive(Debug, Clone, Serialize, Deserialize, Default)]
#[serde(rename_all = "camelCase")]
pub struct BibleDiscoveryResults {
    pub books: HashMap<String, BookDiscoveryResults>,
    pub all: AggregateDiscoveryResults,
}

/// Aggregated discovery results for all books.
#[derive(Debug, Clone, Serialize, Deserialize, Default)]
#[serde(rename_all = "camelCase")]
pub struct AggregateDiscoveryResults {
    pub ot_book_count: u16,
    pub ot_book_codes: Vec<String>,
    pub nt_book_count: u16,
    pub nt_book_codes: Vec<String>,
    pub dc_book_count: u16,
    pub dc_book_codes: Vec<String>,
    pub other_book_count: u16,
    pub other_book_codes: Vec<String>,
    pub not_started_book_codes: Vec<String>,
    pub ot_not_started_book_codes: Vec<String>,
    pub nt_not_started_book_codes: Vec<String>,
    pub dc_not_started_book_codes: Vec<String>,
    pub other_not_started_book_codes: Vec<String>,
    pub seems_finished_book_codes: Vec<String>,
    pub ot_seems_finished_book_codes: Vec<String>,
    pub nt_seems_finished_book_codes: Vec<String>,
    pub dc_seems_finished_book_codes: Vec<String>,
    pub other_seems_finished_book_codes: Vec<String>,
    pub partly_done_book_codes: Vec<String>,
    pub ot_partly_done_book_codes: Vec<String>,
    pub nt_partly_done_book_codes: Vec<String>,
    pub dc_partly_done_book_codes: Vec<String>,
    pub other_partly_done_book_codes: Vec<String>,
    pub percentage_progress_by_book: String,
    pub ot_percentage_progress_by_book: String,
    pub nt_percentage_progress_by_book: String,
    pub dc_percentage_progress_by_book: String,
    pub percentage_progress_by_verse: String,
    pub ot_percentage_progress_by_verse: String,
    pub nt_percentage_progress_by_verse: String,
    pub dc_percentage_progress_by_verse: String,
    pub verse_count: u32,
    pub ot_verse_count: u32,
    pub nt_verse_count: u32,
    pub dc_verse_count: u32,
    pub other_verse_count: u32,
    pub completed_verse_count: u32,
    pub ot_completed_verse_count: u32,
    pub nt_completed_verse_count: u32,
    pub dc_completed_verse_count: u32,
    pub other_completed_verse_count: u32,
    pub word_count: u32,
    pub all_word_counts: HashMap<String, u32>,
    pub all_case_insensitive_word_counts: HashMap<String, u32>,
    pub main_text_word_counts: HashMap<String, u32>,
    pub main_text_case_insensitive_word_counts: HashMap<String, u32>,
    pub section_references_parenthesis_flag: Option<bool>,
    pub footnotes_period_flag: Option<bool>,
    pub cross_references_period_flag: Option<bool>,

    // Boolean summary counts (counts of books having these features)
    pub have_populated_cv_markers: u16,
    pub ot_have_populated_cv_markers: u16,
    pub nt_have_populated_cv_markers: u16,
    pub dc_have_populated_cv_markers: u16,
    pub other_have_populated_cv_markers: u16,

    pub have_paragraph_markers: u16,
    pub ot_have_paragraph_markers: u16,
    pub nt_have_paragraph_markers: u16,
    pub dc_have_paragraph_markers: u16,
    pub other_have_paragraph_markers: u16,

    pub have_introductory_markers: u16,
    pub ot_have_introductory_markers: u16,
    pub nt_have_introductory_markers: u16,
    pub dc_have_introductory_markers: u16,
    pub other_have_introductory_markers: u16,

    pub have_main_headings: u16,
    pub ot_have_main_headings: u16,
    pub nt_have_main_headings: u16,
    pub dc_have_main_headings: u16,
    pub other_have_main_headings: u16,

    pub have_section_headings: u16,
    pub ot_have_section_headings: u16,
    pub nt_have_section_headings: u16,
    pub dc_have_section_headings: u16,
    pub other_have_section_headings: u16,

    pub have_section_references: u16,
    pub ot_have_section_references: u16,
    pub nt_have_section_references: u16,
    pub dc_have_section_references: u16,
    pub other_have_section_references: u16,

    pub have_tables: u16,
    pub ot_have_tables: u16,
    pub nt_have_tables: u16,
    pub dc_have_tables: u16,
    pub other_have_tables: u16,

    pub have_lists: u16,
    pub ot_have_lists: u16,
    pub nt_have_lists: u16,
    pub dc_have_lists: u16,
    pub other_have_lists: u16,

    pub have_footnotes: u16,
    pub ot_have_footnotes: u16,
    pub nt_have_footnotes: u16,
    pub dc_have_footnotes: u16,
    pub other_have_footnotes: u16,

    pub have_footnote_origins: u16,
    pub ot_have_footnote_origins: u16,
    pub nt_have_footnote_origins: u16,
    pub dc_have_footnote_origins: u16,
    pub other_have_footnote_origins: u16,

    pub have_cross_references: u16,
    pub ot_have_cross_references: u16,
    pub nt_have_cross_references: u16,
    pub dc_have_cross_references: u16,
    pub other_have_cross_references: u16,

    pub have_cross_reference_origins: u16,
    pub ot_have_cross_reference_origins: u16,
    pub nt_have_cross_reference_origins: u16,
    pub dc_have_cross_reference_origins: u16,
    pub other_have_cross_reference_origins: u16,

    pub have_introductory_text: u16,
    pub ot_have_introductory_text: u16,
    pub nt_have_introductory_text: u16,
    pub dc_have_introductory_text: u16,
    pub other_have_introductory_text: u16,

    pub have_verse_text: u16,
    pub ot_have_verse_text: u16,
    pub nt_have_verse_text: u16,
    pub dc_have_verse_text: u16,
    pub other_have_verse_text: u16,

    pub have_nested_usf_markers: u16,
    pub ot_have_nested_usf_markers: u16,
    pub nt_have_nested_usf_markers: u16,
    pub dc_have_nested_usf_markers: u16,
    pub other_have_nested_usf_markers: u16,

    // Totals for the whole Bible and each part
    pub chapters: CountsByPart,
    pub words: CountsByPart,
    pub main_headings: CountsByPart,
    pub section_headings: CountsByPart,
    pub section_references: CountsByPart,
    pub footnotes: CountsByPart,
    pub cross_references: CountsByPart,
    pub figures: CountsByPart,
}

impl BookDiscoveryResults {
    pub fn new() -> Self {
        Self {
            section_references_parenthesis_ratio: -1.0,
            footnotes_period_ratio: -1.0,
            cross_references_period_ratio: -1.0,
            ..Default::default()
        }
    }
}

/// Is it one of the New Testament verses that aren't in the oldest manuscripts, so are often left empty?
fn is_often_omitted_verse(bbb: &str, chapter: &str, verse: &str) -> bool {
    match (bbb, chapter) {
        ("MAT", "16") => matches!(verse, "3"),
        ("MAT", "17") => matches!(verse, "21"),
        ("MAT", "18") => matches!(verse, "11"),
        ("MAT", "23") => matches!(verse, "14"),
        ("MRK", "7") => matches!(verse, "16"),
        ("MRK", "9") => matches!(verse, "44" | "46"),
        ("MRK", "11") => matches!(verse, "26"),
        ("MRK", "15") => matches!(verse, "28"),
        ("MRK", "16") => verse.parse::<u8>().is_ok_and(|v| (9..=20).contains(&v)),
        ("LUK", "17") => matches!(verse, "36"),
        ("LUK", "22") => matches!(verse, "43" | "44"),
        ("LUK", "23") => matches!(verse, "17"),
        ("JHN", "5") => matches!(verse, "4"),
        ("JHN", "7") => matches!(verse, "53"),
        ("JHN", "8") => verse.parse::<u8>().is_ok_and(|v| (1..=11).contains(&v)),
        ("ACT", "8") => matches!(verse, "37"),
        ("ACT", "15") => matches!(verse, "34"),
        ("ACT", "24") => matches!(verse, "7"),
        ("ACT", "28") => matches!(verse, "29"),
        ("ROM", "16") => matches!(verse, "24"),
        _ => false,
    }
}

/// The verse that we're up to, and whether we've found any text (or a note) in it yet.
struct OpenVerse { number: String, has_content: bool }

/// Update the results after finding everything in a verse.
fn finish_verse(open_verse: Option<OpenVerse>, bbb: &str, chapter: &str, results: &mut BookDiscoveryResults) {
    let Some(OpenVerse { number, has_content }) = open_verse else { return };
    if has_content {
        results.completed_verse_count += 1;
    } else if !is_often_omitted_verse(bbb, chapter, &number) {
        results.seems_finished = Some(false);
    }
}

/// Perform discovery on a single Bible book.
///
/// A book seems finished if every verse has some text,
///     or a note (e.g., 'Verse 5 is omitted by the best authorities'),
///     or isn't in the oldest manuscripts.
pub fn discover_book(entries: &InternalBibleEntryList, bbb: &str) -> BookDiscoveryResults {
    let mut results = BookDiscoveryResults::new();
    let mut chapter = "1".to_string(); // Some single chapter books don't have a chapter number
    let mut open_verse: Option<OpenVerse> = None;
    let mut section_ref_parenth_count: u16 = 0;
    let mut footnotes_period_count: u16 = 0;
    let mut xrefs_period_count: u16 = 0;

    for entry in entries.iter() {
        let marker = entry.marker();
        if marker.starts_with('¬') {
            continue;
        }

        let clean_text = entry.clean_text();
        let extras = entry.extras();

        if marker == "c" {
            finish_verse(open_verse.take(), bbb, &chapter, &mut results);
            chapter = clean_text.split_whitespace().next().unwrap_or("").to_string();
            results.chapter_count = Some(results.chapter_count.unwrap_or(0) + 1);
        } else if marker == "v" {
            finish_verse(open_verse.take(), bbb, &chapter, &mut results);
            open_verse = Some(OpenVerse { number: clean_text.split_whitespace().next().unwrap_or("").to_string(), has_content: false });
            results.verse_count = Some(results.verse_count.unwrap_or(0) + 1);
            if results.chapter_count.is_none() {
                results.chapter_count = Some(1);
            }
            results.have_populated_cv_markers = true;
            if results.seems_finished.is_none() {
                results.seems_finished = Some(true);
            }
        } else if marker == "v~" {
            results.have_verse_text = true;
        } else if matches!(marker, "mt" | "mt1" | "mt2" | "mt3" | "mt4") {
            results.have_main_headings = true;
            results.main_headings_count += 1;
        } else if matches!(marker, "s" | "s1" | "s2" | "s3" | "s4") {
            // Not \qa: acrostic letter headings (e.g., Psalm 119, Lamentations) don't make sections
            results.have_section_headings = true;
            results.section_headings_count += 1;
        } else if marker == "r" && !clean_text.is_empty() {
            results.have_section_references = true;
            results.section_references_count += 1;
            if clean_text.starts_with('(') && clean_text.ends_with(')') {
                section_ref_parenth_count += 1;
            }
        } else if crate::bos_markers::paragraph_markers::is_paragraph(marker) {
            results.have_paragraph_markers = true;
            if !clean_text.is_empty() {
                results.have_verse_text = true;
            }
        } else if matches!(marker, "is" | "is1" | "ip" | "iot" | "io1") {
            results.have_introductory_markers = true;
            if !clean_text.is_empty() {
                results.have_introductory_text = true;
            }
        } else if marker == "tr" {
            results.have_tables = true;
        } else if marker == "li1" {
            results.have_lists = true;
        }

        if let Some(verse) = open_verse.as_mut()
        && (marker == "v~" || marker == "tr" || crate::bos_markers::paragraph_markers::is_paragraph(marker))
        && (!clean_text.is_empty() || extras.is_some_and(|extras| !extras.is_empty())) {
            verse.has_content = true;
        }

        if !clean_text.is_empty() {
            if clean_text.contains("\\+") {
                results.have_nested_usf_markers = true;
            }
            results.figures_count += clean_text.matches("\\fig ").count() as u16;
            if is_printed(marker) || matches!(marker, "v~") {
                count_words(marker, clean_text, true, &mut results);
            }
        }

        if let Some(extras) = extras {
            for extra in extras.iter() {
                let extra_type = extra.extra_type();
                let note_text = extra.note_text();
                let clean_note_text = extra.clean_note_text();

                if extra_type == ExtraType::Footnote {
                    results.have_footnotes = true;
                    results.footnotes_count += 1;
                    if note_text.contains("\\fr") {
                        results.have_footnote_origins = true;
                    }
                    if is_sentence_ended(clean_note_text) {
                        footnotes_period_count += 1;
                    }
                } else if extra_type == ExtraType::CrossRef {
                    results.have_cross_references = true;
                    results.cross_references_count += 1;
                    if note_text.contains("\\xo") {
                        results.have_cross_reference_origins = true;
                    }
                    if is_sentence_ended(clean_note_text) {
                        xrefs_period_count += 1;
                    }
                } else if extra_type == ExtraType::Figure { // Processing moves figures out of the text into the extras
                    results.figures_count += 1;
                }

                if !matches!(extra_type, ExtraType::Figure | ExtraType::WordWithAttributes) {
                    count_words(extra_type.type_str(), clean_note_text, false, &mut results);
                }
            }
        }
    }

    finish_verse(open_verse, bbb, &chapter, &mut results);

    results.unique_word_count = results.all_word_counts.len() as u32;

    if results.verse_count.is_none() {
        // Front matter, etc.
    } else {
        if !results.have_verse_text {
            results.seems_finished = Some(false);
        }
        if let Some(vc) = results.verse_count {
            results.percentage_progress = Some((results.completed_verse_count as f32 * 100.0 / vc as f32).round() as u8);
            if results.percentage_progress.unwrap_or(0) > 100 {
                results.percentage_progress = Some(100);
            }
        }
        results.not_started = !results.have_verse_text;
        results.partly_done = results.have_verse_text && !results.seems_finished.unwrap_or(false);
    }

    if results.section_references_count > 0 {
        results.section_references_parenthesis_ratio = section_ref_parenth_count as f32 / results.section_references_count as f32;
    }
    if results.footnotes_count > 0 {
        results.footnotes_period_ratio = footnotes_period_count as f32 / results.footnotes_count as f32;
    }
    if results.cross_references_count > 0 {
        results.cross_references_period_ratio = xrefs_period_count as f32 / results.cross_references_count as f32;
    }

    results
}

fn is_sentence_ended(text: &str) -> bool {
    let text = text.trim();
    text.ends_with('.') || text.ends_with('።') || text.ends_with(".”") || text.ends_with("’")
}

fn count_words(marker: &str, segment: &str, is_main: bool, results: &mut BookDiscoveryResults) {
    let words = segment.replace('—', " ").replace('–', " ");
    let words = words.split_whitespace();

    for (j, raw_word) in words.enumerate() {
        if marker == "c" || (marker == "v" && j == 1 && raw_word.chars().all(|c| c.is_ascii_digit())) {
            continue;
        }

        let mut word = raw_word.to_string();
        
        // Remove internal markers
        if word.contains('\\') {
            static MARKER_RE: std::sync::LazyLock<regex::Regex> = std::sync::LazyLock::new(|| {
                regex::Regex::new(r"\\\+?[a-z1-4]+\*?").unwrap()
            });
            word = MARKER_RE.replace_all(&word, "").to_string();
        }
        
        word = strip_word_ends_punctuation(&word);
        if word.is_empty() {
            continue;
        }
        
        if !word.chars().next().unwrap().is_alphanumeric() && word.len() > 1 {
            word = word.chars().skip(1).collect();
            word = strip_word_ends_punctuation(&word);
        }

        if word.is_empty() {
            continue;
        }

        // Check if it's a number or reference
        if word.chars().all(|c| c.is_ascii_digit() || ":-,.".contains(c)) {
            continue;
        }

        results.word_count += 1;
        let lc_word = word.to_lowercase();
        
        *results.all_word_counts.entry(word.clone()).or_insert(0) += 1;
        *results.all_case_insensitive_word_counts.entry(lc_word.clone()).or_insert(0) += 1;

        if is_main {
            *results.main_text_word_counts.entry(word).or_insert(0) += 1;
            *results.main_text_case_insensitive_word_counts.entry(lc_word).or_insert(0) += 1;
        }
    }
}

/// Perform discovery on an entire Bible, using multiple cores.
pub fn discover_bible(books: &IndexMap<String, InternalBibleEntryList>) -> BibleDiscoveryResults {
    let mut results = BibleDiscoveryResults::default();

    // Parallel book processing
    results.books = books.par_iter()
        .map(|(bbb, entries)| {
            (bbb.clone(), discover_book(entries, bbb))
        })
        .collect();

    aggregate_results(&mut results);
    results
}

fn aggregate_results(results: &mut BibleDiscoveryResults) {
    let agg = &mut results.all;
    let mut section_ref_ratios = Vec::new();
    let mut footnote_ratios = Vec::new();
    let mut xref_ratios = Vec::new();

    let mut total_progress_by_book: f32 = 0.0;
    let mut ot_progress_by_book: f32 = 0.0;
    let mut nt_progress_by_book: f32 = 0.0;
    let mut dc_progress_by_book: f32 = 0.0;

    for (bbb, bk) in &results.books {
        let is_old_testament_book = is_old_testament_nr(bbb);
        let is_new_testament_book = is_new_testament_nr(bbb);
        let is_deuterocanon_book = is_deuterocanon_nr(bbb);

        if is_old_testament_book {
            agg.ot_book_count += 1;
            agg.ot_book_codes.push(bbb.clone());
        } else if is_new_testament_book {
            agg.nt_book_count += 1;
            agg.nt_book_codes.push(bbb.clone());
        } else if is_deuterocanon_book {
            agg.dc_book_count += 1;
            agg.dc_book_codes.push(bbb.clone());
        } else {
            agg.other_book_count += 1;
            agg.other_book_codes.push(bbb.clone());
        }

        if bk.not_started {
            agg.not_started_book_codes.push(bbb.clone());
            if is_old_testament_book { agg.ot_not_started_book_codes.push(bbb.clone()); }
            else if is_new_testament_book { agg.nt_not_started_book_codes.push(bbb.clone()); }
            else if is_deuterocanon_book { agg.dc_not_started_book_codes.push(bbb.clone()); }
            else { agg.other_not_started_book_codes.push(bbb.clone()); }
        }
        if bk.seems_finished.unwrap_or(false) {
            agg.seems_finished_book_codes.push(bbb.clone());
            if is_old_testament_book { agg.ot_seems_finished_book_codes.push(bbb.clone()); }
            else if is_new_testament_book { agg.nt_seems_finished_book_codes.push(bbb.clone()); }
            else if is_deuterocanon_book { agg.dc_seems_finished_book_codes.push(bbb.clone()); }
            else { agg.other_seems_finished_book_codes.push(bbb.clone()); }
        }
        if bk.partly_done {
            agg.partly_done_book_codes.push(bbb.clone());
            if is_old_testament_book { agg.ot_partly_done_book_codes.push(bbb.clone()); }
            else if is_new_testament_book { agg.nt_partly_done_book_codes.push(bbb.clone()); }
            else if is_deuterocanon_book { agg.dc_partly_done_book_codes.push(bbb.clone()); }
            else { agg.other_partly_done_book_codes.push(bbb.clone()); }
        }

        // Manual expansion because macro concat_idents is unstable/tricky
        if bk.have_populated_cv_markers {
            agg.have_populated_cv_markers += 1;
            if is_old_testament_book { agg.ot_have_populated_cv_markers += 1; }
            else if is_new_testament_book { agg.nt_have_populated_cv_markers += 1; }
            else if is_deuterocanon_book { agg.dc_have_populated_cv_markers += 1; }
            else { agg.other_have_populated_cv_markers += 1; }
        }
        if bk.have_paragraph_markers {
            agg.have_paragraph_markers += 1;
            if is_old_testament_book { agg.ot_have_paragraph_markers += 1; }
            else if is_new_testament_book { agg.nt_have_paragraph_markers += 1; }
            else if is_deuterocanon_book { agg.dc_have_paragraph_markers += 1; }
            else { agg.other_have_paragraph_markers += 1; }
        }
        if bk.have_introductory_markers {
            agg.have_introductory_markers += 1;
            if is_old_testament_book { agg.ot_have_introductory_markers += 1; }
            else if is_new_testament_book { agg.nt_have_introductory_markers += 1; }
            else if is_deuterocanon_book { agg.dc_have_introductory_markers += 1; }
            else { agg.other_have_introductory_markers += 1; }
        }
        if bk.have_main_headings {
            agg.have_main_headings += 1;
            if is_old_testament_book { agg.ot_have_main_headings += 1; }
            else if is_new_testament_book { agg.nt_have_main_headings += 1; }
            else if is_deuterocanon_book { agg.dc_have_main_headings += 1; }
            else { agg.other_have_main_headings += 1; }
        }
        if bk.have_section_headings {
            agg.have_section_headings += 1;
            if is_old_testament_book { agg.ot_have_section_headings += 1; }
            else if is_new_testament_book { agg.nt_have_section_headings += 1; }
            else if is_deuterocanon_book { agg.dc_have_section_headings += 1; }
            else { agg.other_have_section_headings += 1; }
        }
        if bk.have_section_references {
            agg.have_section_references += 1;
            if is_old_testament_book { agg.ot_have_section_references += 1; }
            else if is_new_testament_book { agg.nt_have_section_references += 1; }
            else if is_deuterocanon_book { agg.dc_have_section_references += 1; }
            else { agg.other_have_section_references += 1; }
        }
        if bk.have_tables {
            agg.have_tables += 1;
            if is_old_testament_book { agg.ot_have_tables += 1; }
            else if is_new_testament_book { agg.nt_have_tables += 1; }
            else if is_deuterocanon_book { agg.dc_have_tables += 1; }
            else { agg.other_have_tables += 1; }
        }
        if bk.have_lists {
            agg.have_lists += 1;
            if is_old_testament_book { agg.ot_have_lists += 1; }
            else if is_new_testament_book { agg.nt_have_lists += 1; }
            else if is_deuterocanon_book { agg.dc_have_lists += 1; }
            else { agg.other_have_lists += 1; }
        }
        if bk.have_footnotes {
            agg.have_footnotes += 1;
            if is_old_testament_book { agg.ot_have_footnotes += 1; }
            else if is_new_testament_book { agg.nt_have_footnotes += 1; }
            else if is_deuterocanon_book { agg.dc_have_footnotes += 1; }
            else { agg.other_have_footnotes += 1; }
        }
        if bk.have_footnote_origins {
            agg.have_footnote_origins += 1;
            if is_old_testament_book { agg.ot_have_footnote_origins += 1; }
            else if is_new_testament_book { agg.nt_have_footnote_origins += 1; }
            else if is_deuterocanon_book { agg.dc_have_footnote_origins += 1; }
            else { agg.other_have_footnote_origins += 1; }
        }
        if bk.have_cross_references {
            agg.have_cross_references += 1;
            if is_old_testament_book { agg.ot_have_cross_references += 1; }
            else if is_new_testament_book { agg.nt_have_cross_references += 1; }
            else if is_deuterocanon_book { agg.dc_have_cross_references += 1; }
            else { agg.other_have_cross_references += 1; }
        }
        if bk.have_cross_reference_origins {
            agg.have_cross_reference_origins += 1;
            if is_old_testament_book { agg.ot_have_cross_reference_origins += 1; }
            else if is_new_testament_book { agg.nt_have_cross_reference_origins += 1; }
            else if is_deuterocanon_book { agg.dc_have_cross_reference_origins += 1; }
            else { agg.other_have_cross_reference_origins += 1; }
        }
        if bk.have_introductory_text {
            agg.have_introductory_text += 1;
            if is_old_testament_book { agg.ot_have_introductory_text += 1; }
            else if is_new_testament_book { agg.nt_have_introductory_text += 1; }
            else if is_deuterocanon_book { agg.dc_have_introductory_text += 1; }
            else { agg.other_have_introductory_text += 1; }
        }
        if bk.have_verse_text {
            agg.have_verse_text += 1;
            if is_old_testament_book { agg.ot_have_verse_text += 1; }
            else if is_new_testament_book { agg.nt_have_verse_text += 1; }
            else if is_deuterocanon_book { agg.dc_have_verse_text += 1; }
            else { agg.other_have_verse_text += 1; }
        }
        if bk.have_nested_usf_markers {
            agg.have_nested_usf_markers += 1;
            if is_old_testament_book { agg.ot_have_nested_usf_markers += 1; }
            else if is_new_testament_book { agg.nt_have_nested_usf_markers += 1; }
            else if is_deuterocanon_book { agg.dc_have_nested_usf_markers += 1; }
            else { agg.other_have_nested_usf_markers += 1; }
        }

        if let Some(p) = bk.percentage_progress {
            total_progress_by_book += p as f32;
            if is_old_testament_book { ot_progress_by_book += p as f32; }
            else if is_new_testament_book { nt_progress_by_book += p as f32; }
            else if is_deuterocanon_book { dc_progress_by_book += p as f32; }
        }

        agg.verse_count += bk.verse_count.unwrap_or(0) as u32;
        agg.completed_verse_count += bk.completed_verse_count as u32;
        if is_old_testament_book {
            agg.ot_verse_count += bk.verse_count.unwrap_or(0) as u32;
            agg.ot_completed_verse_count += bk.completed_verse_count as u32;
        } else if is_new_testament_book {
            agg.nt_verse_count += bk.verse_count.unwrap_or(0) as u32;
            agg.nt_completed_verse_count += bk.completed_verse_count as u32;
        } else if is_deuterocanon_book {
            agg.dc_verse_count += bk.verse_count.unwrap_or(0) as u32;
            agg.dc_completed_verse_count += bk.completed_verse_count as u32;
        } else {
            agg.other_verse_count += bk.verse_count.unwrap_or(0) as u32;
            agg.other_completed_verse_count += bk.completed_verse_count as u32;
        }

        agg.word_count += bk.word_count;
        let part = BiblePart::of(bbb);
        agg.chapters.add(part, bk.chapter_count.unwrap_or(0) as u32);
        agg.words.add(part, bk.word_count);
        agg.main_headings.add(part, bk.main_headings_count as u32);
        agg.section_headings.add(part, bk.section_headings_count as u32);
        agg.section_references.add(part, bk.section_references_count as u32);
        agg.footnotes.add(part, bk.footnotes_count as u32);
        agg.cross_references.add(part, bk.cross_references_count as u32);
        agg.figures.add(part, bk.figures_count as u32);

        if bk.section_references_parenthesis_ratio >= 0.0 {
            section_ref_ratios.push(bk.section_references_parenthesis_ratio);
        }
        if bk.footnotes_period_ratio >= 0.0 {
            footnote_ratios.push(bk.footnotes_period_ratio);
        }
        if bk.cross_references_period_ratio >= 0.0 {
            xref_ratios.push(bk.cross_references_period_ratio);
        }
    }

    // Parallel aggregation of word counts
    let all_word_counts_sources: Vec<&HashMap<String, u32>> = results.books.values().map(|bk| &bk.all_word_counts).collect();
    agg.all_word_counts = parallel_merge_word_counts(all_word_counts_sources);

    let all_ci_word_counts_sources: Vec<&HashMap<String, u32>> = results.books.values().map(|bk| &bk.all_case_insensitive_word_counts).collect();
    agg.all_case_insensitive_word_counts = parallel_merge_word_counts(all_ci_word_counts_sources);

    let main_text_word_counts_sources: Vec<&HashMap<String, u32>> = results.books.values().map(|bk| &bk.main_text_word_counts).collect();
    agg.main_text_word_counts = parallel_merge_word_counts(main_text_word_counts_sources);

    let main_text_ci_word_counts_sources: Vec<&HashMap<String, u32>> = results.books.values().map(|bk| &bk.main_text_case_insensitive_word_counts).collect();
    agg.main_text_case_insensitive_word_counts = parallel_merge_word_counts(main_text_ci_word_counts_sources);

    let num_books = results.books.len() as f32;
    if num_books > 0.0 {
        agg.percentage_progress_by_book = format!("{}%", (total_progress_by_book / num_books).round());
    }
    if agg.ot_book_count > 0 {
        agg.ot_percentage_progress_by_book = format!("{}%", (ot_progress_by_book / 39.0).round());
    }
    if agg.nt_book_count > 0 {
        agg.nt_percentage_progress_by_book = format!("{}%", (nt_progress_by_book / 27.0).round());
    }
    if agg.dc_book_count > 0 {
        agg.dc_percentage_progress_by_book = format!("{}%", (dc_progress_by_book / 15.0).round());
    }

    if agg.verse_count > 0 {
        agg.percentage_progress_by_verse = format!("{}%", (agg.completed_verse_count as f32 * 100.0 / agg.verse_count as f32).round());
    }
    if agg.ot_verse_count > 0 {
        agg.ot_percentage_progress_by_verse = format!("{}%", (agg.ot_completed_verse_count as f32 * 100.0 / agg.ot_verse_count as f32).round());
    }
    if agg.nt_verse_count > 0 {
        agg.nt_percentage_progress_by_verse = format!("{}%", (agg.nt_completed_verse_count as f32 * 100.0 / agg.nt_verse_count as f32).round());
    }
    if agg.dc_verse_count > 0 {
        agg.dc_percentage_progress_by_verse = format!("{}%", (agg.dc_completed_verse_count as f32 * 100.0 / agg.dc_verse_count as f32).round());
    }

    if !section_ref_ratios.is_empty() {
        let avg = section_ref_ratios.iter().sum::<f32>() / section_ref_ratios.len() as f32;
        agg.section_references_parenthesis_flag = Some(avg > 0.8);
    }
    if !footnote_ratios.is_empty() {
        let avg = footnote_ratios.iter().sum::<f32>() / footnote_ratios.len() as f32;
        agg.footnotes_period_flag = Some(avg > 0.7);
    }
    if !xref_ratios.is_empty() {
        let avg = xref_ratios.iter().sum::<f32>() / xref_ratios.len() as f32;
        agg.cross_references_period_flag = Some(avg > 0.7);
    }
}

/// Merge multiple word count maps in parallel using a reduction pattern.
fn parallel_merge_word_counts(sources: Vec<&HashMap<String, u32>>) -> HashMap<String, u32> {
    if sources.is_empty() {
        return HashMap::new();
    }
    
    sources.into_par_iter()
        .cloned()
        .reduce(HashMap::new, |mut acc, map| {
            for (word, count) in map {
                *acc.entry(word).or_insert(0) += count;
            }
            acc
        })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use crate::processing::{process_lines, ProcessLinesOptions};
    use bos_books_codes::is_valid_bos_book_code;

    /// Process simple (marker, text) lines for one book
    fn make_book(bos_book_code: &str, lines: &[(&str, &str)]) -> InternalBibleEntryList {
        let raw_lines = lines.iter().map(|(m, t)| (m.to_string(), t.to_string())).collect();
        process_lines(raw_lines, bos_book_code, "TEST", &ProcessLinesOptions::default())
    }

    #[test]
    fn test_aggregate_uses_bos_book_codes() {
        let mut results = BibleDiscoveryResults::default();
        for (bbb, chapters, words, footnotes) in [("SA1", 31, 100, 2), ("EZE", 48, 200, 3), ("JAM", 5, 40, 1), ("TOB", 14, 30, 0), ("PS2", 1, 10, 0)] {
            let mut bk = BookDiscoveryResults::new();
            bk.chapter_count = Some(chapters);
            bk.word_count = words;
            bk.footnotes_count = footnotes;
            results.books.insert(bbb.to_string(), bk);
        }
        aggregate_results(&mut results);
        let agg = &results.all;
        assert_eq!((agg.ot_book_count, agg.nt_book_count, agg.dc_book_count, agg.other_book_count), (2, 1, 1, 1));
        assert_eq!(agg.chapters, CountsByPart { all: 99, ot: 79, nt: 5, dc: 14, other: 1 });
        assert_eq!(agg.words, CountsByPart { all: 380, ot: 300, nt: 40, dc: 30, other: 10 });
        assert_eq!(agg.footnotes.all, 6);
        assert_eq!(agg.word_count, agg.words.all);
    }

    #[test]
    fn test_acrostic_headings_are_not_section_headings() {
        let mut books = IndexMap::new();
        books.insert("LAM".to_string(), make_book("LAM", &[
            ("id", "LAM Test"), ("c", "1"), ("qa", "ALEPH"), ("q1", ""), ("v", "1 How lonely sits the city."),
            ("qa", "BETH"), ("q1", ""), ("v", "2 She weeps bitterly in the night."),
        ]));
        let results = discover_bible(&books);
        assert!(!results.books["LAM"].have_section_headings);
        assert_eq!(results.books["LAM"].section_headings_count, 0);
        assert_eq!(results.all.have_section_headings, 0);

        books.insert("RUT".to_string(), make_book("RUT", &[
            ("id", "RUT Test"), ("c", "1"), ("s1", "Naomi loses her family"), ("p", ""), ("v", "1 In the days when the judges ruled."),
        ]));
        let results = discover_bible(&books);
        assert!(results.books["RUT"].have_section_headings);
        assert_eq!(results.all.have_section_headings, 1);
    }

    #[test]
    fn test_finished_books() {
        let start = [("id", "Test"), ("c", "1"), ("p", ""), ("v", "1 First words.")];
        let finished = |bbb: &str, lines: &[(&str, &str)]| {
            let results = discover_book(&make_book(bbb, &[&start, lines].concat()), bbb);
            assert_eq!(results.partly_done, results.seems_finished != Some(true));
            (results.seems_finished.unwrap(), results.completed_verse_count, results.verse_count.unwrap())
        };
        assert_eq!(finished("SIR", &[("v", "2 More words.")]), (true, 2, 2));
        assert_eq!(finished("SIR", &[("v", "2 \\f + \\fr 1:2 \\ft Verse 2 is omitted by the best authorities.\\f*"), ("v", "3 Words")]), (true, 3, 3));
        assert_eq!(finished("SIR", &[("v", "2"), ("q1", "Text on the next line"), ("v", "3 Words")]), (true, 3, 3));
        assert_eq!(finished("SIR", &[("v", "2"), ("v", "3 Words")]), (false, 2, 3));
        assert_eq!(finished("SIR", &[("v", "2 Words"), ("v", "3")]), (false, 2, 3)); // The last verse
        assert_eq!(finished("MAT", &[("c", "17"), ("p", ""), ("v", "1 Words"), ("v", "21"), ("v", "22 Words")]), (true, 3, 4)); // Not in the oldest manuscripts
        assert_eq!(finished("MAT", &[("c", "17"), ("p", ""), ("v", "1"), ("v", "21"), ("v", "22 Words")]), (false, 2, 4));
    }

    #[test]
    fn test_oet_lv_discovery() {
        let test_folder_path = "../../Tests/DataFilesForTests/OET-LV";
        let mut books = IndexMap::new();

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
                books.insert(bos_book_code.to_string(), processed);
            }
        }

        assert!(!books.is_empty(), "Should have loaded some books");
        let results = discover_bible(&books);

        // Basic verification
        assert!(results.books.contains_key("HAG"));
        let hag = &results.books["HAG"];
        assert_eq!(hag.chapter_count, Some(2));
        // OET-RV Haggai has 15 + 23 = 38 verses
        assert_eq!(hag.verse_count, Some(38));
        assert_eq!(hag.completed_verse_count, 38);
        assert!(hag.word_count > 0);
        assert_eq!(hag.seems_finished, Some(true));

        println!("OET-RV Progress: {}", results.all.percentage_progress_by_verse);
        assert!(!results.all.percentage_progress_by_verse.is_empty());
    }

    #[test]
    fn test_oet_rv_discovery() {
        let test_folder_path = "../../Tests/DataFilesForTests/OET-RV";
        let mut books = IndexMap::new();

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
                books.insert(bos_book_code.to_string(), processed);
            }
        }

        assert!(!books.is_empty(), "Should have loaded some books");
        let results = discover_bible(&books);

        // Basic verification
        assert!(results.books.contains_key("HAG"));
        let hag = &results.books["HAG"];
        assert_eq!(hag.chapter_count, Some(2));
        // OET-RV Haggai has 15 + 23 = 38 verses
        assert_eq!(hag.verse_count, Some(38));
        assert_eq!(hag.completed_verse_count, 38);
        assert!(hag.word_count > 0);
        assert_eq!(hag.seems_finished, Some(true));

        println!("OET-RV Progress: {}", results.all.percentage_progress_by_verse);
        assert!(!results.all.percentage_progress_by_verse.is_empty());
    }
}
