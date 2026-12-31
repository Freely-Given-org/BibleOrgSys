//! The codes that ESFM puts into the text, on top of USFM:
//!     - word numbers, e.g., `Israelis¦25551+25552`, which are rows of a word table (see word_tables.rs)
//!     - a character at the start of `\add` fields that says why something was added, e.g., `\add ≈reworded\add*`
//!     - a character at the start of poetry lines that says how the line relates to the one before it, e.g., `\q2 ≈and again`
//!     - alternative lines, e.g., `\zalts1 Another heading` (see bos_markers.rs).
//!
//! See https://github.com/Freely-Given-org/ESFM for the specification.

use std::borrow::Cow;
use std::ops::Range;
use std::sync::LazyLock;
use regex::{Captures, Regex};

use crate::bos_markers::alternative_for;
use crate::entry::{InternalBibleEntry, InternalBibleExtra};
use crate::entry_extras::InternalBibleExtraList;
use crate::entry_lists::InternalBibleEntryList;
use crate::processing::{clean_extra_text_with_word_numbers, clean_text};

pub(crate) const NUMBER_MARK: char = '¦';

/// What the first character of an `\add` field means (after any `?`, which means that it's less certain)
const ADDED_SUBTYPES: [(char, &str); 15] = [
    ('≈', "reworded"),
    ('!', "traditionalName"),
    ('#', "changedNumber"),
    ('@', "referent"), // Used instead of a pronoun
    ('*', "pronoun"), // Used instead of a referent
    ('>', "impliedInfo"),
    ('&', "owner"),
    ('≡', "elidedInfo"),
    ('%', "changedPerson"),
    ('$', "updatedMeasure"),
    ('^', "negated"),
    ('<', "directObject"),
    ('+', "article"),
    ('=', "copula"),
    ('?', ""),
];

/// What the first character of a line (or verse) means
const LINE_SUBTYPES: [(char, &str); 4] = [
    ('≈', "synonymous"),
    ('^', "antithetic"),
    ('→', "synthetic"),
    ('⇔', "swappedClauses"),
];

/// Returns the subtype (or an empty string), if it's less certain, and the number of characters in the code
pub fn added_subtype(text: &str) -> (&'static str, bool, usize) {
    let is_uncertain = text.starts_with('?');
    let rest = if is_uncertain { &text[1..] } else { text };
    let subtype = rest.chars().next().and_then(|first| ADDED_SUBTYPES.iter().find(|(c, subtype)| *c == first && !subtype.is_empty()));
    (subtype.map_or("", |(_, subtype)| subtype), is_uncertain, is_uncertain as usize + subtype.is_some() as usize)
}

/// Returns the subtype if the line starts with one of the codes (which are all one character)
pub fn line_subtype(text: &str) -> Option<&'static str> {
    let first = text.chars().next()?;
    LINE_SUBTYPES.iter().find(|(c, _)| *c == first).map(|(_, subtype)| *subtype)
}

/// Does this `\rem` line show that it's an ESFM file?
pub fn is_header(text: &str) -> bool { text.starts_with("ESFM v") }

/// Gets the filename from lines like `\rem WORDTABLE OET-LV_NT_word_table.tsv`
pub fn word_table_filename(rem_text: &str) -> Option<&str> {
    rem_text.strip_prefix("WORDTABLE ").map(str::trim).filter(|filename| !filename.is_empty())
}

/// Is this `\rem` line only for ESFM software?
fn is_control_line(rem_text: &str) -> bool {
    is_header(rem_text) || ["WORDTABLE ", "WORKDATA ", "FILEDATA "].iter().any(|start| rem_text.starts_with(start))
}

/// A word that's followed by one or more word table rows
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NumberedWord {
    /// Counts characters (not UTF-8 bytes), and doesn't include the number
    pub span: Range<usize>,
    pub rows: Vec<u32>,
    /// If it's joined to the next word, what joins them: `_` (the same original word), `=` or `÷` (the same original word, but another morpheme)
    pub joiner: Option<char>,
}

/// Finds the end of a list of rows like `25551+25552` that starts here
fn parse_rows(chars: &[char], start: usize) -> Option<(Vec<u32>, usize)> {
    let (mut rows, mut position) = (Vec::new(), start);
    loop {
        let end = position + chars[position..].iter().take_while(|c| c.is_ascii_digit()).count();
        if end == position || chars[position] == '0' { break; }
        rows.push(chars[position..end].iter().collect::<String>().parse().ok()?);
        position = end;
        if chars.get(position) != Some(&'+') { return Some((rows, position)); }
        position += 1;
    }
    if rows.is_empty() { None } else { Some((rows, position - 1)) } // The + wasn't part of it
}

/// Finds the words with numbers in clean text that still has its word numbers.
///     The spans are the places in the clean text without the numbers.
///
/// Words can have other characters inside them, e.g., `daughters-in-law`, `you(pl)`, `to/for`, and `Hierousalaʸm/(Yərūshālam)`.
pub fn numbered_words(text: &str) -> Vec<NumberedWord> {
    if !text.contains(NUMBER_MARK) { return Vec::new(); }
    let is_boundary = |c: char| c.is_whitespace()
        || matches!(c, NUMBER_MARK | '_' | '=' | '÷' | '—' | '–' | '…' | '“' | '”' | '‘' | '"' | '⟦' | '⟧' | '˓' | '˒' | '˱' | '˲' | ':' | ';' | '|' | '\\')
        || (c != '=' && ADDED_SUBTYPES.iter().any(|(code, _)| *code == c)) || LINE_SUBTYPES.iter().any(|(code, _)| *code == c);

    let chars: Vec<char> = text.chars().collect();
    let mut result = Vec::new();
    let (mut position, mut last_end) = (0, 0);
    while let Some(offset) = chars[position..].iter().position(|c| *c == NUMBER_MARK) {
        let end = position + offset;
        let Some((rows, rows_end)) = parse_rows(&chars, end + 1) else { position = end + 1; continue; };
        let mut start = end - chars[last_end..end].iter().enumerate().rev().take_while(|(index, c)| {
            !is_boundary(**c) || (**c == '?' && chars[last_end + index + 1] == ')') // e.g., Babulōn/(Bāⱱel?)
        }).count();
        let mut word_end = end;
        // Remove any punctuation from both ends, but only remove brackets if the matching one isn't also in the word
        while start < word_end && match chars[start] {
            '(' => !chars[start..word_end].contains(&')'),
            '[' => !chars[start..word_end].contains(&']'),
            c => matches!(c, ',' | '.' | '-' | '/' | '\'' | '’' | ')' | ']' | '§'),
        } { start += 1; }
        while start < word_end && match chars[word_end - 1] {
            ')' => !chars[start..word_end].contains(&'('),
            ']' => !chars[start..word_end].contains(&'['),
            c => c == ',',
        } { word_end -= 1; }
        if start == word_end && end > last_end && chars[end - 1] == '-' { (start, word_end) = (end - 1, end); } // An original word that's not translated
        let joiner = chars.get(rows_end).copied().filter(|c| matches!(c, '_' | '=' | '÷') && chars.get(rows_end + 1).is_some_and(|next| !next.is_whitespace()));
        result.push(NumberedWord { span: start..word_end, rows, joiner });
        (position, last_end) = (rows_end, rows_end);
    }

    let (mut num_chars, mut last_byte, mut num_removed) = (0, 0, 0);
    let mut numbers = NUMBERS_RE.find_iter(text).map(|number| {
        let start = num_chars + text[last_byte..number.start()].chars().count();
        let length = number.as_str().chars().count();
        (num_chars, last_byte) = (start + length, number.end());
        (start, length)
    }).peekable();
    for word in &mut result {
        while let Some((_, length)) = numbers.next_if(|(start, _)| *start < word.span.start) { num_removed += length; }
        word.span = word.span.start - num_removed..word.span.end - num_removed;
    }
    result
}

static NUMBERS_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"¦[1-9][0-9]*(?:\+[1-9][0-9]*)*").unwrap());

/// Removes the word numbers from any kind of text
pub fn remove_word_numbers(text: &str) -> Cow<'_, str> { NUMBERS_RE.replace_all(text, "") }

/// Finds the codes at the start of `\add` fields (in bytes)
fn added_code_ranges(text: &str) -> impl Iterator<Item = Range<usize>> + '_ {
    static ADDED_START_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\\+?add ").unwrap());
    ADDED_START_RE.find_iter(text).filter_map(|field| {
        let rest = &text[field.end()..];
        let length = rest.chars().take(added_subtype(rest).2).map(char::len_utf8).sum::<usize>();
        (length > 0).then_some(field.end()..field.end() + length)
    })
}

/// Finds everything that ESFM adds to USFM in the original or adjusted text of a line (in bytes)
fn code_ranges(text: &str) -> Vec<Range<usize>> {
    let mut result = Vec::new();
    if let Some(first) = text.chars().next().filter(|_| line_subtype(text).is_some()) {
        let length = first.len_utf8();
        result.push(0..length + text[length..].len() - text[length..].trim_start().len());
    }
    result.extend(NUMBERS_RE.find_iter(text).map(|numbers| numbers.range()));
    result.extend(added_code_ranges(text));
    result.sort_unstable_by_key(|range| range.start);
    result
}

fn remove_ranges(text: &str, ranges: &[Range<usize>]) -> String {
    let mut result = String::with_capacity(text.len());
    let mut last = 0;
    for range in ranges { result.push_str(&text[last..range.start]); last = range.end; }
    result.push_str(&text[last..]);
    result
}

/// Makes ordinary USFM out of the text of a line
pub fn remove_codes(text: &str) -> String { remove_ranges(text, &code_ranges(text)) }

/// Makes ordinary USFM out of the text of a footnote, etc., and also returns its clean text
///     (Notes aren't lines, so they can't start with the codes for parallel lines.)
fn extra_text_without_codes(extra: &InternalBibleExtra) -> (String, String) {
    let text = remove_word_numbers(extra.note_text());
    let ranges: Vec<_> = added_code_ranges(&text).collect();
    if ranges.is_empty() { return (text.into_owned(), extra.clean_note_text().to_string()); }
    let new_text = remove_ranges(&text, &ranges);
    let new_clean = clean_extra_text_with_word_numbers(extra.extra_type(), &new_text);
    (new_text, new_clean)
}

fn entry_without_codes(entry: &InternalBibleEntry) -> Option<InternalBibleEntry> {
    let (adjusted, original) = (entry.adjusted_text(), entry.original_text());
    if entry.marker() == "rem" || entry.is_end_marker() { return None; }
    let ranges = code_ranges(adjusted);
    let new_original = remove_codes(original);
    if ranges.is_empty() && new_original == original { return None; }

    let new_adjusted = remove_ranges(adjusted, &ranges);
    let marker = entry.processing_marker();
    let new_clean = if clean_text(adjusted, marker).trim() == entry.clean_text().trim() { clean_text(&new_adjusted, marker).trim().to_string() }
                    else { entry.clean_text().to_string() };
    let extras = entry.extras().map(|extras| extras.iter().map(|extra| {
        // The index counts characters in the adjusted text
        let byte_index = adjusted.char_indices().nth(extra.index()).map_or(adjusted.len(), |(index, _)| index);
        let removed: usize = ranges.iter().filter(|range| range.start < byte_index).map(|range| adjusted[range.start..range.end.min(byte_index)].chars().count()).sum();
        let (new_text, new_clean) = extra_text_without_codes(extra);
        InternalBibleExtra::new_unchecked(extra.extra_type(), extra.index() - removed, new_text, new_clean)
    }).collect::<Vec<_>>()).map(InternalBibleExtraList::from_vec);
    Some(InternalBibleEntry::new_unchecked(entry.marker(), entry.original_marker(), new_original, new_adjusted, extras, new_clean))
}

/// Returns a copy that's ordinary USFM, i.e., without any ESFM codes, control lines, or alternative lines (or None if it wasn't ESFM)
pub fn entries_without_codes(entries: &InternalBibleEntryList) -> Option<InternalBibleEntryList> {
    if !entries.iter().any(|entry| entry.marker() == "rem" && is_header(entry.clean_text())) { return None; }
    Some(InternalBibleEntryList::from_vec(entries.iter()
        .filter(|entry| if entry.marker() == "rem" { !is_control_line(entry.clean_text()) } else { alternative_for(entry.marker()).is_none() })
        .map(|entry| entry_without_codes(entry).unwrap_or_else(|| entry.clone())).collect()))
}

/// Used for marking the start and end of each `\add` field, while leaving everything else as it was
pub(crate) fn mark_added_fields(text: &str, start: char, end: char) -> Option<String> {
    static ADDED_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"(\\\+?add )(.*?)(\\\+?add\*)").unwrap());
    if !text.contains("add*") { return None; }
    match ADDED_RE.replace_all(text, |caps: &Captures| format!("{}{start}{}{end}{}", &caps[1], &caps[2], &caps[3])) {
        Cow::Borrowed(_) => None,
        Cow::Owned(marked) => Some(marked),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::processing::{process_lines, ProcessLinesOptions};

    fn words(text: &str) -> Vec<String> {
        let clean = remove_word_numbers(text);
        numbered_words(text).into_iter().map(|word| {
            let rows: Vec<String> = word.rows.iter().map(u32::to_string).collect();
            format!("{} {}{}", clean.chars().skip(word.span.start).take(word.span.len()).collect::<String>(), rows.join("+"), word.joiner.map_or(String::new(), |c| format!(" {c}")))
        }).collect()
    }

    #[test]
    fn numbered_words_are_found() {
        assert_eq!(words("in¦1 Beyt¦2-Lehem¦2 !(Bethlehem¦2) town, Mahlon¦3+4 (and¦5"), ["in 1", "Beyt 2", "Lehem 2", "Bethlehem 2", "Mahlon 3+4", "and 5"]);
        assert_eq!(words("And¦1÷they¦1_took¦1 to/for¦2=them(fs)¦2 Hierousalaʸm/(Yərūshālam)¦3 =was_Rab-¦4"), ["And 1 ÷", "they 1 _", "took 1", "to/for 2 =", "them(fs) 2", "Hierousalaʸm/(Yərūshālam) 3", "Rab- 4"]);
        assert_eq!(words("‘No'omi's¦1’—daughters-in-law¦2_ (the)¦3 ⟦Θίσβης¦4⟧ ?@that¦5 Maria¦6/Mariam¦6+"), ["No'omi's 1", "daughters-in-law 2", "(the) 3", "Θίσβης 4", "that 5", "Maria 6", "Mariam 6"]);
        assert_eq!(words("(not circumcised)¦1 thrift,¦2 who]¦3 §the¦4 Babulōn/(Bāⱱel?)¦5"), ["circumcised 1", "thrift 2", "who 3", "the 4", "Babulōn/(Bāⱱel?) 5"]);
        assert_eq!(words("a¦b c¦0 ¦5 saying¦6: -¦7 Is¦8"), [" 5", "saying 6", "- 7", "Is 8"]);
    }

    #[test]
    fn subtypes() {
        assert_eq!(added_subtype("≈mocking"), ("reworded", false, 1));
        assert_eq!(added_subtype("?≈mocking"), ("reworded", true, 2));
        assert_eq!(added_subtype("?where"), ("", true, 1));
        assert_eq!(added_subtype("where"), ("", false, 0));
        assert_eq!(added_subtype("??"), ("", true, 1));
        assert_eq!((line_subtype("⇔ And"), line_subtype("And ≈")), (Some("swappedClauses"), None));
    }

    #[test]
    fn codes_are_removed() {
        let lines = [("id", "RUT"), ("rem", "ESFM v0.7 RUT"), ("rem", "WORDTABLE X.tsv"), ("rem", "Checked"), ("c", "1"), ("p", ""),
                     ("v", r"1 ⇔ The¦12 \add ?≈man's¦3+4\add* \nd Lord¦5\nd*,\f + \ft See¦6\f* and¦7\f + \ft Two\f* 5+6"), ("q1", "≈so¦8"),
                     ("v", r"2 Five¦9\f + \fr 1:2 \ft About \add $24 kilograms\add* or \+add ?≈more¦10\+add*, = 5 > 4\f* bags")];
        let make = |lines: &[(&str, &str)]| process_lines(lines.iter().map(|(marker, text)| (marker.to_string(), text.to_string())).collect(), "RUT", "Test", &ProcessLinesOptions::default());
        let mut all_lines = lines.to_vec();
        all_lines.insert(5, ("zalts1", "Another heading"));
        let entries = make(&all_lines);
        assert_eq!(entries.iter().filter(|entry| entry.marker() == "zalts1").count(), 1);
        let result = entries_without_codes(&entries).unwrap();
        let mut plain_lines = lines.to_vec();
        plain_lines.drain(1..3);
        plain_lines[4].1 = r"1 The \add man's\add* \nd Lord\nd*,\f + \ft See\f* and\f + \ft Two\f* 5+6";
        plain_lines[5].1 = "so";
        plain_lines[6].1 = r"2 Five\f + \fr 1:2 \ft About \add 24 kilograms\add* or \+add more\+add*, = 5 > 4\f* bags";
        assert_eq!(result.as_slice(), make(&plain_lines).as_slice()); // Includes the indexes of the footnotes
        assert!(entries_without_codes(&result).is_none());
        assert!(entries_without_codes(&make(&lines[3..])).is_none()); // Not ESFM
    }
}
