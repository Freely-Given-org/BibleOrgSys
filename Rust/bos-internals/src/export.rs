//! Unified Rust Parallel Export Framework using Rayon.
//!
//! This module implements high-performance multi-threaded Bible book exporters,
//! for core parallel formats (PlainText and HTML5).

use std::collections::{HashMap, HashSet};
use std::fs::{self, File};
use std::io::{Write, BufWriter};
use std::path::Path;
use std::borrow::Cow;
use crate::entry::InternalBibleEntry;
use crate::entry_lists::InternalBibleEntryList;
use crate::bos_markers::ExtraType;
use crate::error::BosError;
use crate::inline_markup::{Keep, remove_optional_line_breaks, remove_milestones_and_attributes, remove_milestones_and_attributes_with_extras};
use crate::published_numbers::{published_chapter_number, with_published_verse_numbers};
use rayon::prelude::*;
use regex::Regex;
use std::sync::LazyLock;

// Import constants from usfm_markers dependency
use usfm_markers::{
    OFTEN_IGNORED_USFM_HEADER_MARKERS, USFM_ALL_INTRODUCTION_MARKERS, USFM_BIBLE_PARAGRAPH_MARKERS,
    USFM_PRECHAPTER_MARKERS,
};

/// Replaces potentially unsafe characters in a name to make it suitable for a filename.
/// Exact replacement logic matches BibleOrgSysGlobals.makeSafeFilename.
pub fn make_safe_filename(name: &str) -> String {
    name.replace('/', "-")
        .replace('\\', "_BACKSLASH_")
        .replace(':', "_COLON_")
        .replace(';', "_SEMICOLON_")
        .replace('#', "_HASH_")
        .replace('?', "_QUESTIONMARK_")
        .replace('*', "_ASTERISK_")
        .replace('<', "_LT_")
        .replace('>', "_GT_")
}

/// Returns the clean text of the entry, but with any alternate chapter or verse numbers (\ca and \va) in brackets, e.g., "(3:1)",
///     so that they don't run into the text or into the chapter number (as in UHB JOL 2:27 and 3)
fn plain_text_with_alternate_numbers(entry: &InternalBibleEntry) -> Cow<'_, str> {
    let adjusted_text = entry.adjusted_text();
    if !adjusted_text.contains(r"\ca ") && !adjusted_text.contains(r"\va ") { return Cow::Borrowed(entry.clean_text()); }
    static ALTERNATE_NUMBER_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\\+?(?:ca|va) ([^\\]*)\\\+?(?:ca|va)\*").unwrap());
    // The same as the marker removal when making the clean text in processing::line_fix_and_move_extras_out
    static MARKER_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\(?:t[hc][rc]?[0-9]+-[0-9]+|\+?[a-z0-9]+)(?:\*| )?").unwrap());
    let bracketed_text = ALTERNATE_NUMBER_RE.replace_all(adjusted_text, "(${1})");
    let bracketed_text = remove_milestones_and_attributes(&bracketed_text, Keep::NOTHING);
    let bracketed_text = remove_optional_line_breaks(&bracketed_text);
    Cow::Owned(MARKER_RE.replace_all(bracketed_text.trim_start(), "").into_owned())
}

/// Appends the text, but with any multiple spaces (e.g., left where a note between two spaces was removed) as a single space.
fn push_with_single_spaces(buffer: &mut String, text: &str) {
    if !text.contains("  ") { buffer.push_str(text); return; }
    let mut last_was_space = false;
    for ch in text.chars() {
        if ch != ' ' || !last_was_space { buffer.push(ch); }
        last_was_space = ch == ' ';
    }
}

/// How a line begins in the plain text of a book that has no verses, e.g., a preface or glossary (or None if it just continues the line).
///
/// The introduction paragraphs and headings are left out of ordinary books, but they're the main contents of these ones.
/// (The same as getVerselessLineStart in Formats/PlainTextBible.py.)
fn verseless_line_start(marker: &str) -> Option<&'static str> {
    if marker.starts_with("imt") { None } // These are handled with the other main titles
    else if matches!(marker, "is" | "is1" | "is2" | "iot" | "s" | "s1" | "s2" | "s3" | "s4" | "ms" | "ms1" | "ms2" | "ms3") { Some("\n\n") }
    else if matches!(marker, "tr" | "b" | "ib" | "nb") || USFM_ALL_INTRODUCTION_MARKERS.contains(&marker) || USFM_BIBLE_PARAGRAPH_MARKERS.contains(&marker) { Some("\n") }
    else { None }
}

/// Core parallel plain-text exporter.
pub fn export_to_text(
    books: &HashMap<String, InternalBibleEntryList>,
    output_path: &Path,
    column_width: usize,
) -> Result<HashSet<String>, BosError> {
    // Ensure both output directories exist
    let without_bom_dir = output_path.join("Without_ByteOrderMarker");
    fs::create_dir_all(output_path)
        .map_err(BosError::Io)?;
    fs::create_dir_all(&without_bom_dir)
        .map_err(BosError::Io)?;

    // Process all books in parallel via Rayon
    let ignored_markers: HashSet<String> = books
        .par_iter()
        .map(|(bbb, entry_list)| {
            let mut local_ignored = HashSet::new();
            let mut content = String::new();
            let mut text_buffer = String::new();
            let mut got_vp: Option<String> = None;

            let entry_list = with_published_verse_numbers(entry_list);
            let has_verses = entry_list.iter().any(|entry| entry.marker() == "v");
            for (entry_index, entry) in entry_list.iter().enumerate() {
                let marker = entry.marker();
                let plain_text = plain_text_with_alternate_numbers(entry);
                let text = plain_text.as_ref();

                // 1. Silent ignore added/custom markers
                if marker.starts_with('¬') || matches!(marker, "c#" | "v=" | "list" | "ilist") { // (list has its level number as the text)
                    continue;
                }

                // 2. Often ignored header markers
                let is_ignored_header = OFTEN_IGNORED_USFM_HEADER_MARKERS.contains(&marker)
                    || matches!(marker, "r" | "sp" | "cp" | "ie");

                if is_ignored_header {
                    local_ignored.insert(marker.to_string());
                } else if marker == "h" {
                    // EFFICIENCY COMMENT:
                    // In the Python code, the 'elif marker == h' branch is placed AFTER the check for
                    // OFTEN_IGNORED_USFM_HEADER_MARKERS. Since 'h' is actually IN OFTEN_IGNORED_USFM_HEADER_MARKERS,
                    // this branch is never hit in Python. We follow the exact same logic here to maintain byte-for-byte
                    // output compatibility, but note that this code is technically unreachable.
                    if !text_buffer.is_empty() {
                        content.push_str(&text_buffer);
                        text_buffer.clear();
                    }
                    content.push_str(&format!("{}\n\n", text));
                } else if !has_verses && let Some(line_start) = verseless_line_start(marker) {
                    if !text_buffer.trim().is_empty() { content.push_str(&text_buffer); }
                    text_buffer.clear();
                    text_buffer.push_str(line_start);
                    push_with_single_spaces(&mut text_buffer, text);
                } else if has_verses && USFM_ALL_INTRODUCTION_MARKERS.contains(&marker) {
                    local_ignored.insert(marker.to_string());
                } else if matches!(marker, "mt1" | "mt2" | "mt3" | "mt4" | "imt1" | "imt2" | "imt3" | "imt4") {
                    if !text_buffer.is_empty() {
                        content.push_str(&text_buffer);
                        text_buffer.clear();
                    }
                    let padding = (column_width.saturating_sub(text.chars().count())) / 2;
                    content.push_str(&format!("\n{}{}\n", " ".repeat(padding), text));
                } else if matches!(marker, "mte1" | "mte2" | "imte1" | "imte2") {
                    if !text_buffer.is_empty() {
                        content.push_str(&text_buffer);
                        text_buffer.clear();
                    }
                    let padding = (column_width.saturating_sub(text.chars().count())) / 2;
                    content.push_str(&format!("\n{}{}\n\n", " ".repeat(padding), text));
                } else if marker == "c" {
                    if !text_buffer.is_empty() {
                        content.push_str(&text_buffer);
                        text_buffer.clear();
                    }
                    content.push_str(&format!("\n\nChapter {}", published_chapter_number(&entry_list, entry_index).unwrap_or(text)));
                } else if marker == "c~" { // Anything after the chapter number, e.g., an alternate chapter number like "(4)"
                    if !text.is_empty() {
                        content.push(' ');
                        content.push_str(text);
                    }
                } else if marker == "vp#" {
                    got_vp = Some(text.to_string());
                } else if marker == "v" {
                    let mut v_num = text.to_string();
                    if let Some(vp) = got_vp.take() {
                        v_num = vp;
                    }
                    if !text_buffer.is_empty() {
                        content.push_str(&text_buffer);
                        text_buffer.clear();
                    }
                    content.push_str(&format!("\n{} ", v_num));
                } else if marker == "d" { // Psalm titles are part of the text, so put them on their own line
                    if !text.is_empty() {
                        content.push_str(&text_buffer);
                        text_buffer.clear();
                        text_buffer.push('\n');
                        push_with_single_spaces(&mut text_buffer, text);
                    }
                } else if matches!(
                    marker,
                    "p" | "pi1" | "pi2" | "pi3" | "s1" | "s2" | "s3" | "s4" | "ms1" | "ms2" | "ms3"
                ) {
                    local_ignored.insert(marker.to_string());
                } else if !text.is_empty() {
                    // Concatenate plain text segments separated by a space
                    if !text_buffer.is_empty() && !text_buffer.ends_with('\n') {
                        text_buffer.push(' ');
                    }
                    push_with_single_spaces(&mut text_buffer, text); // There can be a double space where a note was
                }
            }

            if !text_buffer.is_empty() {
                content.push_str(&format!("{}\n", text_buffer));
            }

            // Write the book file in parallel
            let filename = make_safe_filename(&format!("BOS-BibleWriter-{}.txt", bbb));
            let filepath_with_bom = output_path.join(&filename);
            let filepath_without_bom = without_bom_dir.join(&filename);

            // EFFICIENCY OPTIMIZATION:
            // Instead of looping over all books twice (once with BOM and once without),
            // we process the text in memory ONCE. Then we write to both files in parallel threads,
            // or sequentially on the same worker thread. This reduces CPU formatting overhead by 50%!
            
            // 1. Write without BOM
            if let Ok(file) = File::create(&filepath_without_bom) {
                let mut writer = BufWriter::new(file);
                let _ = writer.write_all(content.as_bytes());
            }

            // 2. Write with BOM
            if let Ok(file) = File::create(&filepath_with_bom) {
                let mut writer = BufWriter::new(file);
                // UTF-8 BOM is 0xEF, 0xBB, 0xBF
                let _ = writer.write_all(b"\xef\xbb\xbf");
                let _ = writer.write_all(content.as_bytes());
            }

            local_ignored
        })
        .reduce(HashSet::new, |mut a, b| {
            a.extend(b);
            a
        });

    Ok(ignored_markers)
}

// Struct to store accumulated HTML5 notes (thread-local / book-local)
struct Html5Globals<'a> {
    next_footnote_index: usize,
    next_endnote_index: usize,
    next_xref_index: usize,
    footnote_html5: Vec<String>,
    endnote_html5: Vec<String>,
    xref_html5: Vec<String>,
    unhandled_markers: HashSet<String>,
    figures: &'a HashMap<String, FigureHtml>,
}

/// How to show a figure (as decided by our caller, who knows if there's a file for the picture)
pub enum FigureHtml {
    /// The HTML for the picture (with its caption)
    Picture(String),
    /// Just show this caption as a footnote (if it isn't empty)
    Caption(String),
}

/// HTML classes for the character markers that format_html_verse_text doesn't handle individually
///   (keep these in step with HTML_OTHER_CHARACTER_CLASSES in BibleOrgSys/Formats/HTML5Bible.py and with ControlFiles/BibleBook.css)
static HTML_OTHER_CHARACTER_CLASSES: &[(&str, &str)] = &[
    ("em", "emphasis"), ("no", "normal"), ("sup", "superscript"), ("ord", "ordinal"),
    ("pn", "properName"), ("png", "geographicName"), ("addpn", "addedProperName"),
    ("dc", "deuterocanonical"), ("sls", "secondaryLanguageSource"), ("qt", "quotedText"), ("qac", "acrosticCharacter"),
    ("wg", "greekWord"), ("wh", "hebrewWord"), ("wa", "aramaicWord"), ("pro", "pronunciation"),
    ("lik", "listKey"), ("liv", "listValue"), ("liv1", "listValue"), ("liv2", "listValue"), ("liv3", "listValue"), ("litl", "listTotal"),
    ("jmp", "link"), ("xt", "crossReferenceTarget"), ("ndx", "indexEntry"),
];
static HTML_VP_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\vp [^\\]*\\vp\*").unwrap());
static HTML_CHARACTER_MARKER_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\\+?([a-z][a-z0-9]*)(?:\*| )").unwrap());

/// The ID of the chapter or verse that we're currently in, e.g., C3V16 (must be the same as the ID that the verse gets),
///   or CS3 before the first verse of a chapter, e.g., for a note in a psalm title.
///
/// We don't use the origin that's printed in the note, because that can be anything, e.g., 3.16 or 3,16 or 3:16a or just 16.
/// Returns None if there's nothing to link to, e.g., in an introduction.
fn html_anchor(c: &str, v: &str) -> Option<String> {
    if c.is_empty() || matches!(c, "-1" | "0") {
        None
    } else if v.is_empty() || matches!(v, "-1" | "0") {
        Some(format!("CS{c}"))
    } else {
        Some(format!("C{c}V{v}"))
    }
}

/// The numbers of the verses in a verse field which isn't just a number, e.g., 50 and 51 for 50-51, or 4 for 4a.
fn verse_numbers_in(v: &str) -> Vec<u16> {
    if v.parse::<u16>().is_ok() {
        return Vec::new();
    }
    let mut numbers = Vec::new();
    for part in v.split(',') {
        let mut found = part.split(|ch: char| !ch.is_ascii_digit()).filter_map(|digits| digits.parse::<u16>().ok());
        if let Some(first) = found.next() {
            let last = found.next_back().unwrap_or(first);
            numbers.extend(first..=last.clamp(first, first.saturating_add(200))); // (No chapter has more than 176 verses)
        }
    }
    numbers
}

/// The HTML for the origin of a note, with a link back to the place in the text if there is one.
fn note_origin_html(class: &str, origin_cv: &str, origin: &str, c: &str, v: &str) -> String {
    match html_anchor(c, v) {
        Some(anchor) => format!("<a class=\"{class}\" title=\"Go back up to {origin_cv} in the text\" href=\"#{anchor}\">{origin}</a> "),
        None => format!("<a class=\"{class}\">{origin}</a> "),
    }
}

fn live_local(text: &str) -> String {
    let mut t = text.replace("\\ior ", "<span class=\"outlineReferenceRange\">").replace("\\ior*", "</span>");
    static RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"([1-9][0-9]{0,2}):([1-9][0-9]{0,2})").unwrap());
    if let Some(captures) = RE.captures(&t) {
        let whole = captures.get(0).unwrap().as_str();
        let ch = captures.get(1).unwrap().as_str();
        let vs = captures.get(2).unwrap().as_str();
        t = t.replace(whole, &format!("<a class=\"CVReference\" href=\"#C{}V{}\">{}</a>", ch, vs, whole));
    }
    t
}

/// Escape any special HTML characters in the text of a note,
/// because a browser takes something like `<the>` for an unknown tag and doesn't display it,
/// and because the text of the note is also used in a title attribute.
///
/// Leaves any existing entities (e.g., `&nbsp;`) alone. (Must match escapeNoteText in HTML5Bible.py.)
fn escape_note_text(note_text: &str) -> Cow<'_, str> {
    static SPECIAL_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r#"&#?\w+;|[&<>"]"#).unwrap());
    SPECIAL_RE.replace_all(note_text, |captures: &regex::Captures| {
        match &captures[0] {
            "&" => "&amp;",
            "<" => "&lt;",
            ">" => "&gt;",
            "\"" => "&quot;",
            entity => entity,
        }
        .to_string()
    })
}

/// Hide any angle brackets in the text of a line, e.g., `<dust/dirt>`, because a browser takes them for an unknown tag and doesn't display it.
///
/// They're replaced by control characters (which are also single bytes, so the notes still fit in the right places)
///     until show_angle_brackets is used after we've added our own tags.
fn hide_angle_brackets(text: &str) -> Cow<'_, str> {
    if text.contains(['<', '>']) { Cow::Owned(text.replace('<', "\u{2}").replace('>', "\u{3}")) } else { Cow::Borrowed(text) }
}

/// Change the characters from hide_angle_brackets to HTML
fn show_angle_brackets(text: String) -> String {
    if text.contains(['\u{2}', '\u{3}']) { text.replace('\u{2}', "&lt;").replace('\u{3}', "&gt;") } else { text }
}

/// Change any links to web or email addresses, e.g., `\jmp Song 25|link-href="https://…"\jmp*`, to `\x1d` target `\x1f` text `\x1c`
///     (so they survive while the text is formatted) ready for finish_links or remove_links.
///
/// Other links, e.g., to `prj:RUT GEN 2:1`, are left with just their text, because a browser can't follow them
///     (and `javascript:` ones aren't safe to put on a web page).
fn mark_links(text: &str) -> Cow<'_, str> {
    // Allows other character markers inside the link
    static LINK_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\\+?jmp ((?:[^|\\]|\\\+?[a-ik-z][a-z0-9]*[ *])*)\|([^\\|]*)\\\+?jmp\*").unwrap());
    static HREF_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r#"link-href=(?:"|&quot;)(.*?)(?:"|&quot;)"#).unwrap()); // Notes are already escaped
    static ATTRIBUTE_NAME_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r#"^\s*[a-z][a-z0-9-]*=(?:"|&quot;)"#).unwrap());
    if !text.contains("jmp ") { return Cow::Borrowed(text); }
    LINK_RE.replace_all(text, |caps: &regex::Captures| {
        let (link_text, attributes) = (&caps[1], &caps[2]);
        let target = match HREF_RE.captures(attributes) {
            Some(href) => href.get(1).unwrap().as_str().trim(),
            None if ATTRIBUTE_NAME_RE.is_match(attributes) => "",
            None => attributes.trim(), // The default attribute is link-href
        };
        let lowercase_target = target.to_lowercase();
        if ["http://", "https://", "mailto:"].iter().any(|start| lowercase_target.starts_with(start))
        && !link_text.trim().is_empty() && !link_text.contains("<a ") { // HTML doesn't allow a link (e.g., a note caller) inside another one
            format!("\u{1d}{}\u{1f}{link_text}\u{1c}", escape_note_text(target))
        } else {
            format!("\\jmp {link_text}\\jmp*")
        }
    })
}
static MARKED_LINK_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new("\u{1d}([^\u{1f}]*)\u{1f}([^\u{1c}]*)\u{1c}").unwrap());

/// Change the links from mark_links to HTML
fn finish_links(text: &str) -> Cow<'_, str> {
    MARKED_LINK_RE.replace_all(text, r#"<a class="link" href="${1}">${2}</a>"#)
}

/// Change the links from mark_links to just their text, e.g., for a title attribute
fn remove_links(text: &str) -> Cow<'_, str> {
    MARKED_LINK_RE.replace_all(text, "${2}")
}

fn process_note(
    raw_contents: &str,
    globals: &mut Html5Globals<'_>,
    note_type: &str,
    _bbb: &str,
    c: &str,
    v: &str,
) -> String {
    let is_footnote = note_type == "footnote";
    let fn_index = if is_footnote {
        let idx = globals.next_footnote_index;
        globals.next_footnote_index += 1;
        idx
    } else {
        let idx = globals.next_endnote_index;
        globals.next_endnote_index += 1;
        idx
    };

    let raw_contents = &*mark_links(raw_contents);
    let marker_list = usfm_markers::get_marker_list_from_text(raw_contents, true, false);
    let mut _caller = String::new();
    let mut origin = String::new();
    let mut origin_cv = String::new();
    let mut fn_text = String::new();
    let mut fn_title = String::new();

    if !marker_list.is_empty() {
        let mut span_open = false;
        for info in marker_list {
            if span_open {
                fn_text.push_str("</span>");
                span_open = false;
            }
            match info.marker {
                None => {
                    _caller = info.text.to_string();
                }
                Some("fr") if !origin.trim().is_empty() => { // Later ones are sub-labels, e.g., b
                    fn_text.push_str(info.text);
                    fn_title.push_str(info.text);
                }
                Some("fr") => {
                    origin = info.text.to_string();
                    origin_cv = origin.clone();
                    if origin_cv.ends_with(':') || origin_cv.ends_with('.') {
                        origin_cv.pop();
                    }
                    origin_cv = origin_cv.trim().to_string();
                }
                Some("ft") => {
                    fn_text.push_str(info.text);
                    fn_title.push_str(info.text);
                }
                Some("fk") => {
                    fn_text.push_str(&format!("<span class=\"{}Keyword\">", note_type));
                    fn_text.push_str(info.text);
                    fn_title.push_str(info.text);
                    span_open = true;
                }
                Some("fq") => {
                    fn_text.push_str(&format!("<span class=\"{}TranslationQuotation\">", note_type));
                    fn_text.push_str(info.text);
                    fn_title.push_str(info.text);
                    span_open = true;
                }
                Some("fqa") => {
                    fn_text.push_str(&format!("<span class=\"{}AlternateTranslation\">", note_type));
                    fn_text.push_str(info.text);
                    fn_title.push_str(info.text);
                    span_open = true;
                }
                Some("fl") => {
                    fn_text.push_str(&format!("<span class=\"{}Label\">", note_type));
                    fn_text.push_str(info.text);
                    fn_title.push_str(info.text);
                    span_open = true;
                }
                Some(_) => {
                    fn_text.push_str(info.text);
                    fn_title.push_str(info.text);
                }
            }
        }
        if span_open {
            fn_text.push_str("</span>");
        }
    } else {
        let parts: Vec<&str> = raw_contents.splitn(2, ' ').collect();
        if parts.len() == 2 {
            _caller = parts[0].to_string();
            fn_text = parts[1].to_string();
            fn_title = parts[1].to_string();
        } else {
            fn_text = raw_contents.to_string();
            fn_title = raw_contents.to_string();
        }
    }

    let prefix = if is_footnote { "FNote" } else { "ENote" };
    let id_name = format!("{}{}", prefix, fn_index);
    let note_html5 = format!(
        "<a class=\"{}LinkSymbol\" title=\"{}\" href=\"#{}\">[fn]</a>",
        note_type, remove_links(&fn_title), id_name
    );

    let mut end_html5 = format!("<p id=\"{}\" class=\"{}\">", id_name, note_type);
    if !origin_cv.is_empty() {
        end_html5.push_str(&note_origin_html(&format!("{note_type}Origin"), &origin_cv, &origin, c, v));
    }
    end_html5.push_str(&format!(
        "<span class=\"{}Entry\">{}</span>",
        note_type, finish_links(&fn_text)
    ));
    end_html5.push_str("</p>");

    if is_footnote {
        globals.footnote_html5.push(end_html5);
    } else {
        globals.endnote_html5.push(end_html5);
    }

    note_html5
}

fn process_xref(
    raw_contents: &str,
    globals: &mut Html5Globals<'_>,
    _bbb: &str,
    c: &str,
    v: &str,
) -> String {
    let xref_index = globals.next_xref_index;
    globals.next_xref_index += 1;

    let raw_contents = &*mark_links(raw_contents);
    let marker_list = usfm_markers::get_marker_list_from_text(raw_contents, true, false);
    let mut _caller = String::new();
    let mut origin_cv = String::new();
    let mut xref_text = String::new();

    if !marker_list.is_empty() {
        for info in marker_list {
            match info.marker {
                None => {
                    _caller = info.text.to_string();
                }
                Some("xo") if !origin_cv.is_empty() => { // Later ones are sub-labels, e.g., b
                    xref_text.push_str(info.text);
                }
                Some("xo") => {
                    origin_cv = info.text.trim().to_string();
                    if origin_cv.ends_with(':') || origin_cv.ends_with('.') {
                        origin_cv.pop();
                    }
                    origin_cv = origin_cv.trim().to_string();
                }
                Some("xt") => {
                    xref_text.push_str(info.text);
                }
                Some(_) => {
                    xref_text.push_str(info.text);
                }
            }
        }
    } else {
        if raw_contents.starts_with("+ ") || raw_contents.starts_with("- ") {
            _caller = raw_contents[..1].to_string();
            xref_text = raw_contents[2..].trim().to_string();
        } else {
            xref_text = raw_contents.trim().to_string();
        }
    }

    let xref_html5 = format!(
        "<a class=\"xrefLinkSymbol\" title=\"{}\" href=\"#XRef{}\">[xr]</a>",
        remove_links(&xref_text), xref_index
    );

    let mut end_html5 = format!("<p id=\"XRef{}\" class=\"xref\">", xref_index);
    let mut final_origin_cv = origin_cv;
    if final_origin_cv.is_empty() {
        final_origin_cv = format!("{}:{}", c, v);
    }
    if !final_origin_cv.is_empty() {
        end_html5.push_str(&note_origin_html("xrefOrigin", &final_origin_cv, &final_origin_cv, c, v));
    }
    end_html5.push_str(&format!(
        "<span class=\"xrefEntry\">{}</span>",
        finish_links(&xref_text)
    ));
    end_html5.push_str("</p>");

    globals.xref_html5.push(end_html5);

    xref_html5
}

/// Formats the text of one line, including any notes and character markers.
///
/// Any angle brackets that aren't from our own tags must already be hidden by hide_angle_brackets.
fn format_html_verse_text(
    bbb: &str,
    c: &str,
    v: &str,
    given_text: &str,
    extras: Option<&crate::entry_extras::InternalBibleExtraList>,
    globals: &mut Html5Globals<'_>,
) -> String {
    let mut adj_text = given_text.to_string();
    let mut offset: usize = 0;
    
    if let Some(extras_list) = extras {
        for extra in extras_list.iter() {
            let extra_type = extra.extra_type();
            let extra_index = extra.index();
            let extra_text = extra.text();

            let byte_offset = given_text
                .char_indices()
                .nth(extra_index)
                .map(|(b_idx, _)| b_idx)
                .unwrap_or_else(|| given_text.len());

            let adj_index = byte_offset + offset;
            
            // Generate HTML for the extra
            let formatted_extra = match extra_type {
                ExtraType::Footnote => process_note(&escape_note_text(extra_text), globals, "footnote", bbb, c, v),
                ExtraType::Endnote => process_note(&escape_note_text(extra_text), globals, "endnote", bbb, c, v),
                ExtraType::CrossRef => process_xref(&escape_note_text(extra_text), globals, bbb, c, v),
                ExtraType::Figure => {
                    let figures = globals.figures;
                    match figures.get(extra_text) {
                        Some(FigureHtml::Picture(html)) => html.clone(),
                        Some(FigureHtml::Caption(caption)) if !caption.is_empty() => {
                            let origin = if matches!(c, "-1" | "0") || matches!(v, "-1" | "0") { String::new() } else { format!("\\fr {c}:{v} ") };
                            process_note(&escape_note_text(&format!("+ {origin}\\ft {caption}")), globals, "footnote", bbb, c, v)
                        }
                        _ => String::new(),
                    }
                }
                ExtraType::Strongs => String::new(),
                ExtraType::Semantic => String::new(),
                ExtraType::VersePublished => format!("\\vp {}\\vp*", extra_text),
                ExtraType::WordWithAttributes => String::new(),
            };
            
            // Insert it
            if adj_index <= adj_text.len() {
                adj_text.insert_str(adj_index, &formatted_extra);
                offset += formatted_extra.len();
            }
        }
    }

    let mut text = remove_optional_line_breaks(&mark_links(&adj_text)).into_owned();
    text = text.replace("\\ior ", "<span class=\"outlineReferenceRange\">").replace("\\ior*", "</span>");
    text = text.replace("\\bk ", "<span class=\"bookName\">").replace("\\bk*", "</span>");
    text = text.replace("\\+bk ", "<span class=\"bookName\">").replace("\\+bk*", "</span>");
    text = text.replace("\\iqt ", "<span class=\"introductionQuotedText\">").replace("\\iqt*", "</span>");

    text = text.replace("\\add ", "<span class=\"addedText\">").replace("\\add*", "</span>");
    text = text.replace("\\+add ", "<span class=\"addedText\">").replace("\\+add*", "</span>");
    text = text.replace("\\nd ", "<span class=\"divineName\">").replace("\\nd*", "</span>");
    text = text.replace("\\+nd ", "<span class=\"divineName\">").replace("\\+nd*", "</span>");
    text = text.replace("\\wj ", "<span class=\"wordsOfJesus\">").replace("\\wj*", "</span>");
    text = text.replace("\\+wj ", "<span class=\"wordsOfJesus\">").replace("\\+wj*", "</span>");
    text = text.replace("\\sig ", "<span class=\"signature\">").replace("\\sig*", "</span>");
    text = text.replace("\\+sig ", "<span class=\"signature\">").replace("\\+sig*", "</span>");
    for (marker, class) in [("tl", "foreignWords"), ("wl", "foreignWords"), ("pl", "paragraphLabel")] {
        if text.contains(&format!("\\{marker}")) || text.contains(&format!("\\+{marker}")) {
            text = text.replace(&format!("\\{marker} "), &format!("<span class=\"{class}\">")).replace(&format!("\\{marker}*"), "</span>");
            text = text.replace(&format!("\\+{marker} "), &format!("<span class=\"{class}\">")).replace(&format!("\\+{marker}*"), "</span>");
        }
    }
    for marker in ["\\ta ", "\\ta*", "\\+ta ", "\\+ta*", "\\rb ", "\\rb*", "\\+rb ", "\\+rb*"] { // Just use the main text (not the alternatives or the glosses)
        if text.contains(marker) { text = text.replace(marker, ""); }
    }
    if bbb == "GLS" {
        text = text.replace("\\k ", "<span class=\"glossaryKeyword\">").replace("\\k*", "</span>");
    } else {
        text = text.replace("\\k ", "<span class=\"keyword\">").replace("\\k*", "</span>");
    }
    text = text.replace("\\w ", "<span class=\"wordlistEntry\">").replace("\\w*", "</span>");
    text = text.replace("\\+w ", "<span class=\"wordlistEntry\">").replace("\\+w*", "</span>");
    text = text.replace("\\rq ", "<span class=\"quotationReference\">").replace("\\rq*", "</span>");
    text = text.replace("\\qs ", "<span class=\"Selah\">").replace("\\qs*", "</span>");
    text = text.replace("\\+qs ", "<span class=\"Selah\">").replace("\\+qs*", "</span>");
    text = text.replace("\\ca ", "<span class=\"alternativeChapterNumber\">(").replace("\\ca*", ")</span>");
    text = text.replace("\\va ", "<span class=\"alternativeVerseNumber\">(").replace("\\va*", ")</span>");

    // Direct formatting
    text = text.replace("\\bdit ", "<span class=\"boldItalic\">").replace("\\bdit*", "</span>");
    text = text.replace("\\+bdit ", "<span class=\"boldItalic\">").replace("\\+bdit*", "</span>");
    text = text.replace("\\it ", "<span class=\"italic\">").replace("\\it*", "</span>");
    text = text.replace("\\+it ", "<span class=\"italic\">").replace("\\+it*", "</span>");
    text = text.replace("\\bd ", "<span class=\"bold\">").replace("\\bd*", "</span>");
    text = text.replace("\\+bd ", "<span class=\"bold\">").replace("\\+bd*", "</span>");
    text = text.replace("\\sc ", "<span class=\"smallCaps\">").replace("\\sc*", "</span>");
    text = text.replace("\\+sc ", "<span class=\"smallCaps\">").replace("\\+sc*", "</span>");

    // Other character markers (in their plain and nested forms)
    for (marker, class) in HTML_OTHER_CHARACTER_CLASSES {
        if text.contains(&format!("\\{marker}")) || text.contains(&format!("\\+{marker}")) {
            text = text.replace(&format!("\\{marker} "), &format!("<span class=\"{class}\">")).replace(&format!("\\{marker}*"), "</span>");
            text = text.replace(&format!("\\+{marker} "), &format!("<span class=\"{class}\">")).replace(&format!("\\+{marker}*"), "</span>");
        }
    }
    if text.contains("\\vp ") { // Any that are shown have already been changed by with_published_verse_numbers
        text = HTML_VP_RE.replace_all(&text, "").into_owned();
    }
    if text.contains('\\') { // Any other character markers just show their text
        text = HTML_CHARACTER_MARKER_RE.replace_all(&text, |caps: &regex::Captures| {
            let marker = &caps[1];
            if marker.starts_with('f') || marker.starts_with('x') || marker == "ef" || marker == "ex" {
                caps[0].to_string() // Leave note markers alone
            } else {
                globals.unhandled_markers.insert(marker.to_string());
                String::new()
            }
        }).into_owned();
    }

    show_angle_brackets(finish_links(&balance_html_spans(&text)).into_owned())
}

static HTML_SPAN_TAG_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"<span[ >]|</span>").unwrap());

/// Make sure the spans in the formatted text of one line are closed in that line
///   (so that the verse and paragraph elements around them nest properly),
///   e.g., where a character marker isn't closed in the source (or is closed by an invalid marker).
/// Unmatched closing tags are removed, and any spans still open are closed at the end.
fn balance_html_spans(text: &str) -> String {
    if !text.contains("<span") && !text.contains("</span>") {
        return text.to_string();
    }
    let mut result = String::with_capacity(text.len() + 14);
    let mut depth = 0usize;
    let mut last_end = 0;
    for tag in HTML_SPAN_TAG_RE.find_iter(text) {
        if tag.as_str() == "</span>" {
            result.push_str(&text[last_end..tag.start()]);
            if depth > 0 {
                depth -= 1;
                result.push_str("</span>");
            } // else drop the unmatched closing tag
            last_end = tag.end();
        } else {
            depth += 1;
        }
    }
    result.push_str(&text[last_end..]);
    for _ in 0..depth {
        result.push_str("</span>");
    }
    result
}

/// Table cell markers, e.g., \\th1, \\tcr2, \\tc1-2
static TABLE_CELL_MARKER_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\(t[hc][rc]?\d+(?:-\d+)? ?)").unwrap());
/// The same, after their backslash is replaced (so they survive format_html_verse_text)
static TABLE_CELL_PLACEHOLDER_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\x1et([hc])([rc]?)\d+(?:-\d+)? ?").unwrap());

/// What's open in an HTML table
#[derive(Default)]
struct Html5TableState {
    have_open_table: bool,
    have_open_row: bool,
    open_cell: Option<&'static str>, // "th" or "td"
}

/// Format the text of a table row (or of a verse inside a table row) and write it as table cells
///   (the text before the first cell marker continues the open cell)
fn write_html_table_cells(
    writer: &mut crate::ml_writer::MlWriter,
    bbb: &str, c: &str, v: &str,
    text: &str,
    extras: Option<&crate::entry_extras::InternalBibleExtraList>,
    globals: &mut Html5Globals<'_>,
    table: &mut Html5TableState,
    have_open_verse: &mut bool,
) {
    // The cell markers keep their length (so the extras still fit) but lose their backslash while the text is formatted
    let placeholder_text = TABLE_CELL_MARKER_RE.replace_all(text, "\u{1e}${1}");
    let formatted = format_html_verse_text(bbb, c, v, &placeholder_text, extras, globals);
    let mut last_end = 0;
    let mut pending: Option<(&'static str, &'static str)> = None; // The cell tag and alignment class waiting for its text
    let write_text = |writer: &mut crate::ml_writer::MlWriter, table: &mut Html5TableState, have_open_verse: &mut bool,
                          cell: Option<(&'static str, &'static str)>, cell_text: &str| {
        if let Some((tag, class)) = cell { // Start a new cell
            if *have_open_verse {
                let _ = writer.write_line_close("span");
                *have_open_verse = false;
            }
            if let Some(open_tag) = table.open_cell.take() {
                let _ = writer.write_line_close(open_tag);
            }
            let attribs: &[(&str, &str)] = if class.is_empty() { &[] } else { &[("class", class)] };
            let _ = writer.write_line_open(tag, Some(attribs), None);
            table.open_cell = Some(tag);
        } else if table.open_cell.is_none() && !cell_text.trim().is_empty() { // Text without a cell marker
            let _ = writer.write_line_open("td", None, None);
            table.open_cell = Some("td");
        }
        let cell_text = cell_text.trim_end();
        if !cell_text.is_empty() {
            let _ = writer.write_line_text(cell_text, None);
        }
    };
    for caps in TABLE_CELL_PLACEHOLDER_RE.captures_iter(&formatted) {
        let whole = caps.get(0).unwrap();
        write_text(writer, table, have_open_verse, pending, &formatted[last_end..whole.start()]);
        let tag = if &caps[1] == "h" { "th" } else { "td" };
        let class = match &caps[2] { "r" => "tableCellRight", "c" => "tableCellCentre", _ => "" };
        pending = Some((tag, class));
        last_end = whole.end();
    }
    write_text(writer, table, have_open_verse, pending, &formatted[last_end..]);
}

/// Close whatever is open in the table (including the table itself)
fn close_html_table(writer: &mut crate::ml_writer::MlWriter, table: &mut Html5TableState, have_open_verse: &mut bool) {
    if *have_open_verse {
        let _ = writer.write_line_close("span");
        *have_open_verse = false;
    }
    if let Some(tag) = table.open_cell.take() {
        let _ = writer.write_line_close(tag);
    }
    if table.have_open_row {
        let _ = writer.write_line_close("tr");
        table.have_open_row = false;
    }
    if table.have_open_table {
        let _ = writer.write_line_close("table");
        table.have_open_table = false;
    }
}

fn get_ip_html_class(marker: &str) -> &'static str {
    match marker {
        "ip" => "introductionParagraph",
        "ipi" => "introductionParagraphIndented",
        "ipq" => "introductionQuoteParagraph",
        "ipr" => "introductionRightAlignedParagraph",
        "ipc" => "introductionCenteredParagraph",
        "im" => "introductionFlushLeftParagraph",
        "imi" => "introductionIndentedFlushLeftParagraph",
        "imq" => "introductionFlushLeftQuoteParagraph",
        "iq1" => "introductionPoetryParagraph1",
        "iq2" => "introductionPoetryParagraph2",
        "iq3" => "introductionPoetryParagraph3",
        "iex" => "introductionExplanation",
        _ => "introductionParagraph",
    }
}

fn get_pq_html_class(marker: &str) -> &'static str {
    match marker {
        "p" => "proseParagraph",
        "m" => "flushLeftParagraph",
        "pmo" => "embeddedOpeningParagraph",
        "pm" => "embeddedParagraph",
        "pmc" => "embeddedClosingParagraph",
        "pmr" => "embeddedRefrainParagraph",
        "pi1" => "indentedProseParagraph1",
        "pi2" => "indentedProseParagraph2",
        "pi3" => "indentedProseParagraph3",
        "mi1" | "mi" => "indentedFlushLeftParagraph",
        "mi2" => "indentedFlushLeftParagraph2",
        "mi3" => "indentedFlushLeftParagraph3",
        "po" => "openingParagraph",
        "lit" => "liturgicalParagraph",
        "cls" => "closureParagraph",
        "pc" => "centeredProseParagraph",
        "pr" => "rightAlignedProseParagraph",
        "ph1" => "hangingProseParagraph1",
        "ph2" => "hangingProseParagraph2",
        "ph3" => "hangingProseParagraph3",
        "q1" => "poetryParagraph1",
        "q2" => "poetryParagraph2",
        "q3" => "poetryParagraph3",
        "q4" => "poetryParagraph4",
        "qr" => "rightAlignedPoetryParagraph",
        "qc" => "centeredPoetryParagraph",
        "qd" => "poetryNoteParagraph",
        "qm1" => "embeddedPoetryParagraph1",
        "qm2" => "embeddedPoetryParagraph2",
        "qm3" => "embeddedPoetryParagraph3",
        _ => "proseParagraph",
    }
}

fn write_header(
    writer: &mut crate::ml_writer::MlWriter,
    my_bbb: &str,
    book_start_id: &str,
    bible_name: &str,
    book_order: &[String],
    book_names: &HashMap<String, String>,
    filename_dict: &HashMap<String, String>,
    control_dict: &HashMap<String, String>,
) -> Result<(), Box<dyn std::error::Error>> {
    writer.write_line_open("head", None, None)?;
    writer.write_line_text("<meta http-equiv=\"Content-Type\" content=\"text/html;charset=utf-8\">", None)?;
    writer.write_line_text("<link rel=\"stylesheet\" type=\"text/css\" href=\"BibleBook.css\">", None)?;
    if let Some(title) = control_dict.get("HTML5Title") {
        if !title.is_empty() {
            writer.write_line_open_close("title", title, None)?;
        }
    }
    writer.write_line_close("head")?;

    writer.write_line_open("body", None, None)?;

    writer.write_line_open("header", None, None)?;
    if my_bbb == "home" {
        writer.write_line_open_close("p", "Home", Some(&[("class", "homeNonlink")]))?;
    } else {
        writer.write_line_open_close("a", "Home", Some(&[("href", "index.html"), ("class", "homeLink")]))?;
    }
    if my_bbb == "about" {
        writer.write_line_open_close("p", "About", Some(&[("class", "homeNonlink")]))?;
    } else {
        writer.write_line_open_close("a", "About", Some(&[("href", "about.html"), ("class", "aboutLink")]))?;
    }

    writer.write_line_open_close("h1", bible_name, Some(&[("class", "mainHeader")]))?;

    if book_order.contains(&my_bbb.to_string()) {
        if let Some(ix) = book_order.iter().position(|r| r == my_bbb) {
            if ix > 0 {
                if let Some(prev_filename) = filename_dict.get(&book_order[ix - 1]) {
                    writer.write_line_open_close("a", "Previous book", Some(&[("href", prev_filename), ("class", "bookNav")]))?;
                }
            }
            if !book_start_id.is_empty() {
                writer.write_line_open_close("a", "Book start", Some(&[("href", &format!("#{book_start_id}")), ("class", "bookNav")]))?;
            }
            if ix < book_order.len() - 1 {
                if let Some(next_filename) = filename_dict.get(&book_order[ix + 1]) {
                    writer.write_line_open_close("a", "Next book", Some(&[("href", next_filename), ("class", "bookNav")]))?;
                }
            }
        }
    }
    writer.write_line_close("header")?;

    // Create the nav bar for books
    writer.write_line_open("nav", None, None)?;
    writer.write_line_open("ul", None, None)?;
    for bbb in book_order {
        let bk_name = book_names.get(bbb).map(|s| s.as_str()).unwrap_or(bbb.as_str());
        if bbb == my_bbb {
            writer.write_line_text(&format!("<li class=\"bookNameEntry\"><span class=\"currentBookName\">{}</span></li>", bk_name), None)?;
        } else {
            let filename = filename_dict.get(bbb).map(|s| s.as_str()).unwrap_or("");
            writer.write_line_text(&format!("<li class=\"bookNameEntry\"><a class=\"bookNameLink\" href=\"{}\">{}</a></li>", filename, bk_name), None)?;
        }
    }
    writer.write_line_close("ul")?;
    writer.write_line_close("nav")?;

    Ok(())
}

fn write_footer(
    writer: &mut crate::ml_writer::MlWriter,
    program_name: &str,
    program_version: &str,
    today_str: &str,
) -> Result<(), Box<dyn std::error::Error>> {
    writer.write_line_open("footer", None, None)?;
    writer.write_line_open("p", Some(&[("class", "footerLine")]), None)?;
    writer.write_line_open("a", Some(&[("href", "http://www.w3.org/html/logo/")]), None)?;
    writer.write_line_text("<img src=\"http://www.w3.org/html/logo/badge/html5-badge-h-css3-semantics.png\" width=\"165\" height=\"64\" alt=\"HTML5 Powered with CSS3 / Styling, and Semantics\" title=\"HTML5 Powered with CSS3 / Styling, and Semantics\">", None)?;
    writer.write_line_close("a")?;
    writer.write_line_text(&format!("This page automatically created {} by {} v{}", today_str, program_name, program_version), None)?;
    writer.write_line_close("p")?;
    writer.write_line_close("footer")?;
    writer.write_line_close("body")?;

    Ok(())
}

fn write_end_notes(
    writer: &mut crate::ml_writer::MlWriter,
    globals: &Html5Globals,
) -> Result<(), Box<dyn std::error::Error>> {
    if !globals.footnote_html5.is_empty() || !globals.endnote_html5.is_empty() || !globals.xref_html5.is_empty() {
        writer.write_line_open("div", None, None)?;
        
        if !globals.footnote_html5.is_empty() {
            writer.write_line_open_close("h3", "Footnotes", Some(&[("class", "footnotesHeader")]))?;
            writer.write_line_open("div", Some(&[("class", "footnoteLine")]), None)?;
            for line in &globals.footnote_html5 {
                writer.write_line_text(line, None)?;
            }
            writer.write_line_close("div")?;
        }
        
        if !globals.endnote_html5.is_empty() {
            writer.write_line_open_close("h3", "Endnotes", Some(&[("class", "endnotesHeader")]))?;
            writer.write_line_open("div", Some(&[("class", "endnoteLine")]), None)?;
            for line in &globals.endnote_html5 {
                writer.write_line_text(line, None)?;
            }
            writer.write_line_close("div")?;
        }
        
        if !globals.xref_html5.is_empty() {
            writer.write_line_open_close("h3", "Cross References", Some(&[("class", "xrefsHeader")]))?;
            writer.write_line_open("div", Some(&[("class", "xrefSection")]), None)?;
            for line in &globals.xref_html5 {
                writer.write_line_text(line, None)?;
            }
            writer.write_line_close("div")?;
        }
        
        writer.write_line_close("div")?; // endNotes
    }
    Ok(())
}

/// Core parallel HTML5 book exporter.
pub fn export_to_html5(
    books: &HashMap<String, InternalBibleEntryList>,
    output_path: &Path,
    bible_name: &str,
    book_order: &[String],
    book_names: &HashMap<String, String>,
    filename_dict: &HashMap<String, String>,
    control_dict: &HashMap<String, String>,
    program_name: &str,
    program_version: &str,
    today_str: &str,
    xref_callback: Option<&(dyn Fn(&str, &str) -> String + Sync)>, // Called with (text, BBB)
    figures: &HashMap<String, FigureHtml>, // The keys are the contents of the \fig fields
) -> Result<(HashSet<String>, HashSet<String>), BosError> {
    fs::create_dir_all(output_path).map_err(BosError::Io)?;

    let results: Vec<(HashSet<String>, HashSet<String>)> = books
        .par_iter()
        .map(|(bbb, entry_list)| {
            let mut local_ignored = HashSet::new();
            let mut local_unhandled = HashSet::new();

            let filename = filename_dict.get(bbb).cloned().unwrap_or_else(|| format!("{}.html", bbb));
            let filepath = output_path.join(&filename);

            let mut writer = crate::ml_writer::MlWriter::new(&filepath, crate::ml_writer::MlOutputType::Html);
            writer.set_human_readable(crate::ml_writer::HumanReadable::All, 2);
            
            if let Err(e) = writer.start('l', true, false) {
                println!("Error starting MlWriter for book {}: {:?}", bbb, e);
                return (local_ignored, local_unhandled);
            }
            
            if let Err(e) = writer.write_line_text("<!DOCTYPE html>", None) {
                println!("Error writing doctype for book {}: {:?}", bbb, e);
                return (local_ignored, local_unhandled);
            }
            
            if let Err(e) = writer.write_line_open("html", None, None) {
                println!("Error opening html tag for book {}: {:?}", bbb, e);
                return (local_ignored, local_unhandled);
            }

            // Some books don't have a 1:1, e.g., a preface or ESG, so then the first verse or chapter that we do have
            let (mut start_c, mut start_v) = ("", "");
            for entry in entry_list.iter() {
                if entry.marker() == "c" && start_c.is_empty() {
                    start_c = entry.clean_text();
                } else if entry.marker() == "v" && !start_c.is_empty() {
                    start_v = entry.clean_text();
                    break;
                }
            }
            let book_start_id = html_anchor(start_c, start_v).unwrap_or_default();
            if let Err(e) = write_header(&mut writer, bbb, &book_start_id, bible_name, book_order, book_names, filename_dict, control_dict) {
                println!("Error writing header for book {}: {:?}", bbb, e);
                return (local_ignored, local_unhandled);
            }

            let mut globals = Html5Globals {
                next_footnote_index: 0,
                next_endnote_index: 0,
                next_xref_index: 0,
                footnote_html5: Vec::new(),
                endnote_html5: Vec::new(),
                xref_html5: Vec::new(),
                unhandled_markers: HashSet::new(),
                figures,
            };

            let mut have_open_section = false;
            let mut have_open_paragraph = false;
            let mut have_open_list_item = false;
            let mut have_open_verse = false;
            let mut open_list: Option<String> = None; // The class of the open list paragraph
            let mut got_vp: Option<String> = None;
            let mut have_chapter_label = false;
            let mut got_chapter_text: Option<String> = None; // From a c~ line, e.g., an alternate chapter number
            let mut table = Html5TableState::default();
            let mut c = "-1".to_string();
            let mut v = "-1".to_string();

            // Close what's open (innermost first) so that the HTML elements nest properly
            //   (the flags are always kept right, even where a caller immediately opens something new)
            macro_rules! close_verse { () => { #[allow(unused_assignments)] {
                if have_open_verse {
                    let _ = writer.write_line_close("span");
                    have_open_verse = false;
                }
            } } }
            macro_rules! close_blocks { () => { #[allow(unused_assignments)] { // Closes the verse, list item, list and paragraph
                close_verse!();
                if have_open_list_item {
                    let _ = writer.write_line_close("span");
                    have_open_list_item = false;
                }
                if open_list.take().is_some() {
                    let _ = writer.write_line_close("p");
                }
                if have_open_paragraph {
                    let _ = writer.write_line_close("p");
                    have_open_paragraph = false;
                }
            } } }

            let entry_list = with_published_verse_numbers(entry_list);

            // Links can be to any verse, so those that are only in a verse range (or only in parts like 4a and 4b) need an ID as well,
            //  but each ID can only be used once
            let mut used_ids: HashSet<String> = HashSet::new();
            let mut id_c = "-1";
            for entry in entry_list.iter() {
                match entry.marker() {
                    "c" => id_c = entry.adjusted_text(),
                    "v" => { used_ids.insert(format!("C{}V{}", id_c, entry.adjusted_text())); }
                    _ => {}
                }
            }

            for entry in entry_list.iter() {
                let marker = entry.marker();
                // Milestones and attributes aren't part of the text that people read
                //   (but format_html_verse_text needs the targets of links, but outline entries already have a link to the verse, and the others are written without it)
                let keep = if matches!(marker, "io1" | "io2" | "io3" | "io4" | "c" | "c#" | "v" | "vp#" | "r" | "sr" | "mr") { Keep::WORDS } else { Keep::WORDS_AND_LINKS };
                let (new_text, new_extras) = match entry.extras() {
                    Some(extras) => remove_milestones_and_attributes_with_extras(entry.adjusted_text(), extras, keep),
                    None => (remove_milestones_and_attributes(entry.adjusted_text(), keep), None),
                };
                let new_text = hide_angle_brackets(&new_text);
                let text = new_text.as_ref();
                let extras = new_extras.as_ref().or(entry.extras());
                let has_extras = entry.has_extras();

                if marker.contains('¬') || (crate::bos_markers::custom_nesting::is_custom_nesting(marker) && marker != "iot") || marker == "v=" {
                    continue;
                }

                if USFM_PRECHAPTER_MARKERS.contains(&marker) && matches!(c.as_str(), "-1" | "0") { // (Can also have a rem line inside a chapter)
                    v = (v.parse::<i32>().unwrap_or(0) + 1).to_string();
                }

                // A table continues through verses inside its rows, but anything else ends it
                if table.have_open_table && !matches!(marker, "tr" | "v" | "v~" | "vp#") {
                    close_html_table(&mut writer, &mut table, &mut have_open_verse);
                }

                if OFTEN_IGNORED_USFM_HEADER_MARKERS.contains(&marker) || marker == "ie" {
                    local_ignored.insert(marker.to_string());
                } else if matches!(marker, "mt1" | "mt2" | "mt3" | "mt4" | "imt1" | "imt2" | "imt3" | "imt4") {
                    close_blocks!();
                    let t_class = if marker.starts_with("mt") { "mainTitle" } else { "introductionMainTitle" };
                    let marker_char = marker.chars().nth(2).unwrap_or('1');
                    let class_name = format!("{}{}", t_class, marker_char);
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals); // e.g., OET-LV Yō\sup ʼēl\sup*
                        if !formatted.is_empty() { // e.g., it only had a picture that we don't have the file for
                            let _ = writer.write_line_open_close("h1", &formatted, Some(&[("class", &class_name)]));
                        }
                    }
                } else if matches!(marker, "is1" | "is2") {
                    close_blocks!();
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let marker_char = marker.chars().nth(2).unwrap_or('1');
                        let class_name = format!("introductionSectionHeading{}", marker_char);
                        let _ = writer.write_line_open_close("h3", &formatted, Some(&[("class", &class_name)]));
                    }
                } else if matches!(marker, "ip" | "ipi" | "ipq" | "ipr" | "im" | "imi" | "imq" | "iq1" | "iq2" | "iq3" | "iex") {
                    close_blocks!();
                    if !have_open_section {
                        let _ = writer.write_line_open("section", Some(&[("class", "regularSection")]), None);
                        have_open_section = true;
                    }
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let class_name = get_ip_html_class(marker);
                        let _ = writer.write_line_open_close("p", &formatted, Some(&[("class", class_name)]));
                    }
                } else if marker == "iot" {
                    close_blocks!();
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let _ = writer.write_line_open_close("h3", &formatted, Some(&[("class", "introductionOutlineTitle")]));
                    }
                } else if matches!(marker, "io1" | "io2" | "io3" | "io4") {
                    close_blocks!();
                    if !text.is_empty() {
                        let marker_char = marker.chars().nth(2).unwrap_or('1');
                        let class_name = format!("introductionOutlineEntry{}", marker_char);
                        let formatted = format_html_verse_text(bbb, &c, &v, &live_local(text), None, &mut globals);
                        let _ = writer.write_line_open_close("p", &formatted, Some(&[("class", &class_name)]));
                    }
                } else if marker == "ib" {
                    close_blocks!();
                    let _ = writer.write_line_open_close("p", " ", Some(&[("class", "introductionBlankParagraph")]));
                } else if marker == "periph" {
                    close_blocks!();
                    if !text.is_empty() || has_extras { // The title of the division, e.g., Preface
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let _ = writer.write_line_open_close("h2", &formatted, Some(&[("class", "peripheralContent")]));
                    }
                } else if matches!(marker, "mte1" | "mte2" | "imte1" | "imte2") {
                    close_blocks!();
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let marker_char = marker.chars().nth(3).unwrap_or('1');
                        let class_name = format!("endTitle{}", marker_char);
                        let _ = writer.write_line_open_close("h1", &formatted, Some(&[("class", &class_name)]));
                    }
                } else if marker == "c" {
                    c = text.to_string(); // Verse IDs need this one, not any published chapter number
                    v = "0".to_string();
                    have_chapter_label = false;
                    if have_open_verse {
                        let _ = writer.write_line_close("span");
                        have_open_verse = false;
                    }
                    let _ = writer.write_line_open_close("span", " ", Some(&[("class", "chapterStart"), ("id", &format!("CS{}", text))]));
                } else if marker == "cp" {
                    local_ignored.insert(marker.to_string());
                } else if marker == "c~" { // Anything after the chapter number, e.g., \ca 4\ca* (written after the chapter number below)
                    if !text.is_empty() || has_extras {
                        got_chapter_text = Some(format_html_verse_text(bbb, &c, &v, text, extras, &mut globals));
                    }
                } else if marker == "cl" { // The label for this chapter (instead of the chapter number)
                    close_blocks!();
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let _ = writer.write_line_open_close("p", &formatted, Some(&[("class", "chapterLabel"), ("id", &format!("CT{}", c))]));
                        have_chapter_label = true;
                    }
                } else if marker == "c#" && have_chapter_label && got_chapter_text.is_none() {
                    // There's nothing more to write
                } else if marker == "c#" {
                    if !have_open_paragraph {
                        close_blocks!();
                        let _ = writer.write_line_open("p", Some(&[("class", "unknownParagraph")]), None);
                        have_open_paragraph = true;
                    }
                    if !have_chapter_label {
                        let _ = writer.write_line_open_close("span", text, Some(&[("class", "chapterNumber"), ("id", &format!("CT{}", c))]));
                        let _ = writer.write_line_open_close("span", "&nbsp;", Some(&[("class", "chapterNumberPostspace")]));
                    }
                    if let Some(chapter_text) = got_chapter_text.take() {
                        let _ = writer.write_line_open_close("span", &format!("{chapter_text} "), Some(&[("class", "chapterText")]));
                    }
                } else if marker == "vp#" {
                    got_vp = Some(text.to_string());
                } else if marker == "v" {
                    close_verse!();
                    if !have_open_paragraph && !have_open_list_item && !table.have_open_row {
                        close_blocks!();
                        let _ = writer.write_line_open("p", Some(&[("class", "unknownParagraph")]), None);
                        have_open_paragraph = true;
                    }
                    v = text.to_string();
                    let mut display_v = v.clone();
                    if let Some(vp) = got_vp.take() {
                        display_v = vp;
                    }
                    let _ = writer.write_line_open("span", Some(&[("class", "verse"), ("id", &format!("C{}V{}", c, v))]), None);
                    have_open_verse = true;
                    for number in verse_numbers_in(&v) {
                        let id = format!("C{}V{}", c, number);
                        if used_ids.insert(id.clone()) {
                            let _ = writer.write_line_open_close("span", "", Some(&[("id", &id)]));
                        }
                    }
                    if display_v == "1" {
                        let _ = writer.write_line_open_close("span", " ", Some(&[("class", "verseOnePrespace")]));
                        let _ = writer.write_line_open_close("span", &display_v, Some(&[("class", "verseOneNumber")]));
                        let _ = writer.write_line_open_close("span", "&nbsp;", Some(&[("class", "verseOnePostspace")]));
                    } else if !display_v.is_empty() {
                        let _ = writer.write_line_open_close("span", " ", Some(&[("class", "verseNumberPrespace")]));
                        let _ = writer.write_line_open_close("span", &display_v, Some(&[("class", "verseNumber")]));
                        let _ = writer.write_line_open_close("span", "&nbsp;", Some(&[("class", "verseNumberPostspace")]));
                    }
                } else if matches!(marker, "ms1" | "ms2" | "ms3") {
                    close_blocks!();
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let marker_char = marker.chars().nth(2).unwrap_or('1');
                        let class_name = format!("majorSectionHeading{}", marker_char);
                        let _ = writer.write_line_open_close("h2", &formatted, Some(&[("class", &class_name)]));
                    }
                } else if matches!(marker, "s1" | "s2" | "s3" | "s4") {
                    close_blocks!();
                    if marker == "s1" {
                        if have_open_section {
                            let _ = writer.write_line_close("section");
                        }
                        let _ = writer.write_line_open("section", Some(&[("class", "regularSection")]), None);
                        have_open_section = true;
                    }
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let marker_char = marker.chars().nth(1).unwrap_or('1');
                        let class_name = format!("sectionHeading{}", marker_char);
                        let _ = writer.write_line_open_close("h3", &formatted, Some(&[("class", &class_name)]));
                    }
                } else if matches!(marker, "r" | "sr" | "mr") {
                    close_blocks!();
                    if !have_open_section {
                        let _ = writer.write_line_open("section", Some(&[("class", "regularSection")]), None);
                        have_open_section = true;
                    }
                    let r_class = match marker {
                        "r" => "sectionCrossReference",
                        "sr" => "sectionReferenceRange",
                        "mr" => "majorSectionReferenceRange",
                        _ => "sectionCrossReference",
                    };
                    if !text.is_empty() {
                        let resolved = if let Some(cb) = xref_callback {
                            cb(text, bbb) // The book code is needed for references without a book name, e.g., \mr 1:1–6:28
                        } else {
                            text.to_string()
                        };
                        let _ = writer.write_line_open_close("p", &show_angle_brackets(resolved), Some(&[("class", r_class)]));
                    }
                } else if marker == "d" {
                    close_blocks!();
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let _ = writer.write_line_open_close("p", &formatted, Some(&[("class", "descriptiveTitle")]));
                    }
                } else if marker == "qa" { // Acrostic heading, e.g., "א (Alef)" in PSA 119
                    close_blocks!();
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let _ = writer.write_line_open_close("p", &formatted, Some(&[("class", "acrosticHeading")]));
                    }
                } else if marker == "cd" { // Chapter description
                    close_blocks!();
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let _ = writer.write_line_open_close("p", &formatted, Some(&[("class", "chapterDescription")]));
                    }
                } else if marker == "sp" {
                    close_blocks!();
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let _ = writer.write_line_open_close("p", &formatted, Some(&[("class", "speaker")]));
                    }
                } else if matches!(
                    marker,
                    "p" | "po" | "m" | "pmo" | "pm" | "pmc" | "pmr" | "pi1" | "pi2" | "pi3" | "mi1" | "mi" | "mi2" | "mi3" | "cls" | "pc" | "pr" | "ph1" | "ph2" | "ph3" | "lit" |
                    "q1" | "q2" | "q3" | "q4" | "qr" | "qc" | "qd" | "qm1" | "qm2" | "qm3"
                ) {
                    close_blocks!();
                    let class_name = get_pq_html_class(marker);
                    let _ = writer.write_line_open("p", Some(&[("class", class_name)]), None);
                    have_open_paragraph = true;
                } else if matches!(marker, "li1" | "li2" | "li3" | "li4" | "ili1" | "ili2") {
                    let is_li = marker.starts_with("li");
                    let m_idx = if is_li { 2 } else { 3 };
                    let m = marker.chars().nth(m_idx).unwrap_or('1').to_string();
                    let p_class = if is_li { format!("list{}", m) } else { format!("introductionList{}", m) };
                    let i_class = if is_li { format!("listItem{}", m) } else { format!("introductionListItem{}", m) };

                    close_verse!();
                    if have_open_list_item {
                        let _ = writer.write_line_close("span");
                        have_open_list_item = false;
                    }
                    if open_list.as_deref() != Some(p_class.as_str()) {
                        close_blocks!();
                        let _ = writer.write_line_open("p", Some(&[("class", &p_class)]), None);
                        open_list = Some(p_class.clone());
                    }
                    if is_li {
                        let _ = writer.write_line_open("span", Some(&[("class", &i_class)]), None);
                        have_open_list_item = true;
                    } else if !text.is_empty() {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let _ = writer.write_line_open_close("span", &formatted, Some(&[("class", &i_class)]));
                    }
                } else if marker == "b" {
                    close_blocks!();
                    let _ = writer.write_line_open_close("p", " ", Some(&[("class", "blankParagraph")]));
                } else if marker == "tr" {
                    if !table.have_open_row {
                        close_blocks!();
                    } else { // Close the previous row
                        close_verse!();
                        if let Some(tag) = table.open_cell.take() {
                            let _ = writer.write_line_close(tag);
                        }
                        let _ = writer.write_line_close("tr");
                    }
                    if !table.have_open_table {
                        let _ = writer.write_line_open("table", None, None);
                        table.have_open_table = true;
                    }
                    let _ = writer.write_line_open("tr", None, None);
                    table.have_open_row = true;
                    write_html_table_cells(&mut writer, bbb, &c, &v, text, extras, &mut globals, &mut table, &mut have_open_verse);
                } else if marker == "v~" && table.have_open_row {
                    if !text.is_empty() || has_extras {
                        write_html_table_cells(&mut writer, bbb, &c, &v, text, extras, &mut globals, &mut table, &mut have_open_verse);
                    }
                } else if matches!(marker, "v~") {
                    if !have_open_paragraph && !have_open_list_item {
                        let _ = writer.write_line_open("p", Some(&[("class", "unknownParagraph")]), None);
                        have_open_paragraph = true;
                    }
                    if !have_open_verse {
                        let _ = writer.write_line_open("span", Some(&[("class", "verse")]), None);
                        have_open_verse = true;
                    }
                    if !text.is_empty() || has_extras {
                        let formatted = format_html_verse_text(bbb, &c, &v, text, extras, &mut globals);
                        let _ = writer.write_line_open_close("span", &formatted, Some(&[("class", "verseText")]));
                    }
                } else if matches!(marker, "nb" | "cl¤" | "vp#") {
                    local_ignored.insert(marker.to_string());
                } else {
                    local_unhandled.insert(marker.to_string());
                }
            }

            close_html_table(&mut writer, &mut table, &mut have_open_verse);
            close_blocks!();
            if have_open_section {
                let _ = writer.write_line_close("section");
            }

            let _ = write_end_notes(&mut writer, &globals);
            let _ = write_footer(&mut writer, program_name, program_version, today_str);

            let _ = writer.write_line_close("html");
            let _ = writer.close(false);

            local_unhandled.extend(globals.unhandled_markers);
            (local_ignored, local_unhandled)
        })
        .collect();

    // Reduce vectors into the final two sets
    let mut final_ignored = HashSet::new();
    let mut final_unhandled = HashSet::new();
    for (ignored, unhandled) in results {
        final_ignored.extend(ignored);
        final_unhandled.extend(unhandled);
    }

    Ok((final_ignored, final_unhandled))
}

#[cfg(test)]
mod tests {
    use super::{balance_html_spans, escape_note_text, finish_links, mark_links, remove_links, plain_text_with_alternate_numbers, push_with_single_spaces, InternalBibleEntry};

    #[test]
    fn test_plain_text_with_alternate_numbers() {
        let entry = |marker: &str, adjusted_text: &str, clean_text: &str|
            InternalBibleEntry::new_unchecked(marker, marker, adjusted_text, adjusted_text, None, clean_text);
        // Lines without alternate numbers just use the clean text
        assert_eq!(plain_text_with_alternate_numbers(&entry("v~", r"In \nd the Lord\nd*", "In the Lord")), "In the Lord");
        // Alternate chapter and verse numbers are put in brackets (as in UHB JOL 2:27-28 and 3)
        assert_eq!(plain_text_with_alternate_numbers(&entry("v~", r"forever. \ca 3\ca*", "forever. 3")), "forever. (3)");
        assert_eq!(plain_text_with_alternate_numbers(&entry("v~", r#"\va 3:1\va* \w And|strong="H1961"\w* it"#, "3:1 And it")), "(3:1) And it");
        assert_eq!(plain_text_with_alternate_numbers(&entry("c~", r"\ca 4\ca*", "4")), "(4)");
    }

    #[test]
    fn test_push_with_single_spaces() {
        let mut buffer = String::from("Start ");
        push_with_single_spaces(&mut buffer, "no doubles");
        push_with_single_spaces(&mut buffer, " and  some   more");
        assert_eq!(buffer, "Start no doubles and some more");
    }

    #[test]
    fn test_escape_note_text() {
        assert_eq!(escape_note_text(r"+ \fr 1:1 \ft plain"), r"+ \fr 1:1 \ft plain");
        assert_eq!(escape_note_text(r#"add "<the>" & more"#), "add &quot;&lt;the&gt;&quot; &amp; more");
        // Existing entities aren't escaped again
        assert_eq!(escape_note_text("a&nbsp;b &#94; &lt;c&gt; d&e"), "a&nbsp;b &#94; &lt;c&gt; d&amp;e");
    }

    #[test]
    fn test_links() {
        for (text, expected_html, expected_text) in [
            (r#"See \jmp Song 25|link-href="https://a.b/c.htm?d=1&e=2#Top"\jmp*."#, r#"See <a class="link" href="https://a.b/c.htm?d=1&amp;e=2#Top">Song 25</a>."#, "See Song 25."),
            (r"\jmp a|http://a.b\jmp*, \+jmp b|mailto:c@d.e\+jmp*", r#"<a class="link" href="http://a.b">a</a>, <a class="link" href="mailto:c@d.e">b</a>"#, "a, b"),
            // The first link here doesn't have a target
            (r#"\jmp a\jmp* \jmp b \em c\em*|link-href="https://a.b"\jmp*"#, r#"\jmp a\jmp* <a class="link" href="https://a.b">b \em c\em*</a>"#, r"\jmp a\jmp* b \em c\em*"),
            // Already escaped (in a note)
            (r"\jmp a|link-href=&quot;https://a.b&quot;\jmp*", r#"<a class="link" href="https://a.b">a</a>"#, "a"),
        ] {
            assert_eq!(finish_links(&mark_links(text)), expected_html);
            assert_eq!(remove_links(&mark_links(text)), expected_text);
        }
        for attributes in [r#"link-href="javascript:alert(1)""#, r#"link-href="prj:RUT GEN 2:1""#, r#"link-id="https://a.b""#, ""] {
            assert_eq!(mark_links(&format!(r"\jmp a|{attributes}\jmp*")), r"\jmp a\jmp*");
        }
    }

    #[test]
    fn test_balance_html_spans() {
        assert_eq!(balance_html_spans("plain"), "plain");
        assert_eq!(balance_html_spans("<span class=\"a\">x</span> y"), "<span class=\"a\">x</span> y");
        // Unclosed spans are closed at the end, and unmatched closing tags are removed
        assert_eq!(balance_html_spans("<span class=\"a\">x <span class=\"b\">y"), "<span class=\"a\">x <span class=\"b\">y</span></span>");
        assert_eq!(balance_html_spans("x</span> <span>y</span></span>z"), "x <span>y</span>z");
    }
}
