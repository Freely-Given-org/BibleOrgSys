//! Links from words to things that are in other files, e.g., Paratext's Enhanced Resources have `<wg target_links="00800100100036">Bethlehem</wg>`.
//!
//! The importer makes those into `\w Bethlehem|x-target-links="00800100100036"\w*`, so the links stay with the words.
//! But (like ESFM word numbers) they don't mean anything without the other files, so they're left out of ordinary exports.

use std::borrow::Cow;
use std::sync::LazyLock;
use regex::Regex;

use crate::bos_markers::ExtraType;
use crate::entry::{InternalBibleEntry, InternalBibleExtra};
use crate::entry_lists::InternalBibleEntryList;
use crate::esfm;
use crate::entry_extras::InternalBibleExtraList;
use crate::processing::main_word_fields;

/// Has the IDs of the original language words, separated by semicolons
pub const TARGET_LINKS: &str = "x-target-links";

/// Every one of the attributes ends with this, so it's a quick way to see if there are any
const LINKS_END: &str = "-links=\"";

/// Removes the links from the attributes of a word (or from anything with USFM words in it, but that can leave an empty attribute list behind)
fn remove_links(text: &str) -> Cow<'_, str> {
    static LINKS_RE: LazyLock<Regex> = LazyLock::new(|| {
        const LINK: &str = r#"x-(?:target|lexical|image|map|textual|thematic)-links="[^"]*""#;
        Regex::new(&format!(" {LINK}|{LINK} ?")).unwrap()
    });
    LINKS_RE.replace_all(text, "")
}

fn entry_without_links(entry: &InternalBibleEntry) -> Option<InternalBibleEntry> {
    static NO_ATTRIBUTES_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\|\s*(\\\+?w\*)").unwrap());
    let original = entry.original_text();
    if !original.contains(LINKS_END) { return None; }
    let new_original = NO_ATTRIBUTES_RE.replace_all(&remove_links(original), "$1").into_owned();

    // Words without any attributes keep their markers in the adjusted text, but others become extras (which are at the end of the word)
    let mut nested = main_word_fields(original).into_iter().map(|field| original[field].starts_with(r"\+w"));
    let mut insertions: Vec<(usize, &str, bool)> = Vec::new(); // The index (in characters), the marker, and whether it's a closing one
    let extras: Vec<InternalBibleExtra> = entry.extras().map_or_else(Vec::new, |extras| extras.iter().filter_map(|extra| {
        let mut index = extra.index();
        let mut text = Cow::Borrowed(extra.note_text());
        if extra.extra_type() == ExtraType::WordWithAttributes && let Some((word, attributes)) = extra.note_text().split_once('|') {
            let (opening, closing) = if nested.next() == Some(true) { (r"\+w ", r"\+w*") } else { (r"\w ", r"\w*") };
            let attributes = remove_links(attributes);
            if attributes.trim().is_empty() {
                insertions.push((index.saturating_sub(word.chars().count()), opening, false));
                insertions.push((index, closing, true));
                return None;
            }
            text = Cow::Owned(format!("{word}|{}", attributes.trim_start()));
        }
        index += insertions.iter().map(|(_, marker, _)| marker.len()).sum::<usize>(); // The extras are in order, so these are all before it
        Some(InternalBibleExtra::new_unchecked(extra.extra_type(), index, text.as_ref(), if extra.extra_type() == ExtraType::WordWithAttributes { text.as_ref() } else { extra.clean_note_text() }))
    }).collect());

    let mut adjusted = String::with_capacity(entry.adjusted_text().len() + insertions.len() * 4);
    let mut insertions = insertions.into_iter().peekable();
    for (index, c) in entry.adjusted_text().chars().map(Some).chain([None]).enumerate() {
        while let Some((_, marker, _)) = insertions.next_if(|(position, _, _)| *position == index) { adjusted.push_str(marker); }
        adjusted.extend(c);
    }
    Some(InternalBibleEntry::new_unchecked(entry.marker(), entry.original_marker(), new_original, adjusted,
        entry.extras().map(|_| InternalBibleExtraList::from_vec(extras)), entry.clean_text()))
}

/// Returns a copy of the entries for ordinary exports, i.e., without anything that needs another file to make sense of it:
///     no ESFM codes or control lines, and no links to the word tables of Enhanced Resources.
///
/// Returns None if there wasn't anything like that.
pub fn entries_without_table_links(entries: &InternalBibleEntryList) -> Option<InternalBibleEntryList> {
    let has_links = entries.iter().any(|entry| entry.original_text().contains(LINKS_END));
    let ordinary = esfm::entries_without_codes(entries);
    if !has_links { return ordinary; }
    Some(InternalBibleEntryList::from_vec(ordinary.as_ref().unwrap_or(entries).iter().map(|entry| entry_without_links(entry).unwrap_or_else(|| entry.clone())).collect()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::processing::{process_lines, ProcessLinesOptions};

    fn describe(lines: &[(&str, &str)], without_links: bool) -> Vec<String> {
        let lines = lines.iter().map(|(marker, text)| (marker.to_string(), text.to_string())).collect();
        let mut entries = process_lines(lines, "RUT", "Test", &ProcessLinesOptions::default());
        if without_links { entries = entries_without_table_links(&entries).unwrap(); }
        entries.iter().map(|entry| format!("{} {:?} {:?} {:?} {:?}", entry.marker(), entry.original_text(), entry.adjusted_text(), entry.clean_text(),
            entry.extras().map(|extras| extras.iter().map(|extra| (extra.extra_type(), extra.index(), extra.note_text().to_string(), extra.clean_note_text().to_string())).collect::<Vec<_>>()))).collect()
    }

    #[test]
    fn links_can_be_removed() {
        let text = |a: &str, b: &str, c: &str, d: &str, e: &str| format!(
            r#"1 \vp 1b\vp* “\w In{a}\w*\f + \fr 1:1 \ft Or \+w at|strong="H1"{b}\+w*\f* the, \nd \+w Bēt leḥem{c}\+w*\nd*\w x{d}\w*{e}\w y{d}\w*; \w God|strong="H430"\w*\x - \xo 1:1 \xt 2:3\x*"#);
        let with = text(r#"|x-target-links="1;2""#, r#" x-target-links="3" x-lexical-links="SDBH:a:1""#, r#"|x-image-links="a;b" x-target-links="4""#, r#"|x-target-links="5""#, "\u{200b}");
        let lines = [("c", "1"), ("p", "")];
        let get = |verse: &str, without_links| describe(&[&lines[..], &[("v", verse)]].concat(), without_links);
        assert_eq!(get(&with, true), get(&text("", "", "", "", "\u{200b}"), false));
        assert_eq!(get(r#"1 \w a|x-target-links="1" strong="H1"\w* \w b|strong="H2" x-target-links="2" x-id="9"\w*"#, true), get(r#"1 \w a|strong="H1"\w* \w b|strong="H2" x-id="9"\w*"#, false));

        let entries = process_lines(vec![("c".to_string(), "1".to_string()), ("v".to_string(), r#"1 \w a|strong="H1"\w*"#.to_string())], "RUT", "Test", &ProcessLinesOptions::default());
        assert!(entries_without_table_links(&entries).is_none());
    }
}
