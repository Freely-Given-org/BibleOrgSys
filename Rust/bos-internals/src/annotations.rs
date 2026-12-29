//! Information about words and spans of text that's kept beside the entries of a book,
//!     rather than inside them.
//!
//! See Documentation/InternalFormatReview.md for the design, and word_links.rs for the links to words in other texts.
//!
//! The words come from USFM `\w` fields, which is what the importers convert words with attributes to,
//!     and from ESFM word numbers, which are rows of a word table (see esfm.rs and word_tables.rs).
//! They're worked out from the entries whenever they're needed, so they're not in saved files.

use std::collections::HashMap;
use std::sync::{Arc, LazyLock};
use compact_str::CompactString;
use regex::Regex;

use crate::bos_markers::ExtraType;
use crate::entry::InternalBibleEntry;
use crate::entry_lists::InternalBibleEntryList;
use crate::esfm;
use crate::processing::{clean_note_text, clean_text, close_character_markers_in_note, NOTE_RE, WORD_FIELD_RE};
use crate::strongs::Strongs;

/// These private-use characters show where a word starts and ends while its text is being cleaned
const WORD_START: char = '\u{F8F0}';
const WORD_END: char = '\u{F8F1}';

/// The attributes of a word (except for its ID).
///
/// The names and values (and their order) are exactly the same as in the source, so nothing is lost.
#[derive(Debug, Clone, Default, PartialEq, Eq, Hash)]
pub struct WordAttributes {
    pairs: Vec<(CompactString, Box<str>)>,
}

impl WordAttributes {
    /// Handles strings like `lemma="grace" strong="H2580"`, or just `grace` (which is a lemma)
    pub fn parse(text: &str) -> Self {
        static ATTRIBUTE_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r#"([A-Za-z][\w:-]*)\s*=\s*"([^"]*)""#).unwrap());
        let mut pairs: Vec<(CompactString, Box<str>)> = ATTRIBUTE_RE.captures_iter(text).map(|caps| (caps[1].into(), caps[2].into())).collect();
        if pairs.is_empty() && !text.trim().is_empty() { pairs.push(("lemma".into(), text.trim().into())); }
        Self { pairs }
    }

    pub fn iter(&self) -> impl Iterator<Item = (&str, &str)> {
        self.pairs.iter().map(|(name, value)| (name.as_str(), &**value))
    }

    /// Returns the value of the first of these attributes that there is
    fn first_of(&self, names: &[&str]) -> Option<&str> {
        names.iter().find_map(|name| self.iter().find(|(n, _)| n == name)).map(|(_, value)| value).filter(|value| !value.is_empty())
    }

    pub fn get(&self, name: &str) -> Option<&str> { self.first_of(&[name]) }

    fn take(&mut self, name: &str) -> Option<Box<str>> {
        let index = self.pairs.iter().position(|(n, _)| n == name)?;
        Some(self.pairs.remove(index).1)
    }

    pub fn lemma(&self) -> Option<&str> { self.first_of(&["lemma", "x-lemma"]) }
    pub fn gloss(&self) -> Option<&str> { self.first_of(&["gloss", "x-gloss"]) }
    pub fn source_position(&self) -> Option<&str> { self.first_of(&["srcloc", "x-srcloc", "src", "x-src"]) }
    pub fn raw_strongs(&self) -> Option<&str> { self.first_of(&["strong", "x-strong"]) }

    /// The `default_language` is for numbers that don't say if they're Hebrew or Greek
    pub fn strongs(&self, default_language: char) -> Strongs {
        self.raw_strongs().map(|value| Strongs::parse(value, default_language)).unwrap_or_default()
    }

    /// Returns the name of the scheme (or an empty string if we can't tell) and the morphology code,
    ///     e.g., `OSHM` and `HC/Vqw3ms`, `robinson` and `N-NSF`, or `uW` and `He,C:Vqw3ms`.
    pub fn morphology(&self) -> Option<(&str, &str)> {
        let value = self.first_of(&["x-morph", "morph"])?;
        if ["He,", "Ar,", "Gr,"].iter().any(|language| value.starts_with(language)) { return Some(("uW", value)); }
        Some(match value.split_once(':') {
            Some((scheme, code)) if scheme.len() > 2 && scheme.chars().all(|c| c.is_ascii_alphanumeric()) => (scheme, code),
            _ => ("", value),
        })
    }
}

/// A word with attributes. (Its index in `BookAnnotations::words()` is its identity within the book.)
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Word {
    entry: u32,
    note: u32, // The index into the extras of the entry, or NONE if the word is in the main text
    start: u32, // Counts characters (not UTF-8 bytes) in the clean text (or in the clean text of the note)
    end: u32,
    attributes: u32,
}

const NONE: u32 = u32::MAX;

impl Word {
    /// The index of the entry (line) that the word is in
    pub fn entry_index(&self) -> usize { self.entry as usize }
    /// If it's in a note, the index of the note in the extras of the entry
    pub fn note_index(&self) -> Option<usize> { (self.note != NONE).then_some(self.note as usize) }
    /// Where the word starts and ends in the clean text of the entry or note (in characters),
    ///     or None if we couldn't work it out.
    pub fn span(&self) -> Option<(usize, usize)> { (self.start != NONE).then_some((self.start as usize, self.end as usize)) }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SpanKind {
    /// An `\add` field
    Added,
    /// An ESFM line (or verse) that's marked with how it relates to the one before it
    Parallelism,
}

/// Part of a line that has something to say about it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TextSpan {
    pub kind: SpanKind,
    /// e.g., `reworded`, or an empty string if it wasn't given
    pub subtype: &'static str,
    /// Did the translators mark it as less certain?
    pub is_uncertain: bool,
    entry: u32,
    start: u32, // Counts characters (not UTF-8 bytes) in the clean text, and doesn't include the code
    end: u32,
}

impl TextSpan {
    /// The index of the entry (line) that it's in
    pub fn entry_index(&self) -> usize { self.entry as usize }
    /// Where it starts and ends in the clean text (in characters)
    pub fn span(&self) -> (usize, usize) { (self.start as usize, self.end as usize) }
}

/// The words with ESFM word numbers
#[derive(Debug, Clone, Default)]
struct NumberedWords {
    rows: Vec<Box<[u32]>>, // Each distinct list of rows is only stored once
    words: Vec<Vec<u32>>, // The words with each of those lists
    word_rows: HashMap<u32, u32>, // The list for each word
    joiners: HashMap<u32, char>,
}

#[derive(Debug, Clone, Default)]
pub struct BookAnnotations {
    words: Vec<Word>,
    numbered: NumberedWords,
    spans: Vec<TextSpan>,
    is_esfm: bool,
    word_table_filename: Option<Box<str>>,
    source_ids: HashMap<u32, CompactString>, // The word IDs that were in the source, e.g., 01xeN
    unplaced_words: HashMap<u32, Box<str>>, // Only for the ones without a span
    attribute_sets: Vec<Arc<WordAttributes>>, // Each distinct set is only stored once
    verses: Vec<(u32, CompactString, CompactString)>, // The index of the first entry of each verse, then C and V
    default_language: char,
}

/// Used while we're building the annotations
#[derive(Default)]
struct Builder {
    annotations: BookAnnotations,
    attribute_indexes: HashMap<Arc<WordAttributes>, u32>,
    row_indexes: HashMap<Box<[u32]>, u32>,
}

/// Finds the marked parts of a text (in characters), where `marked` should be the same as `clean` without the marks.
fn marked_spans(marked: &str, clean: &str) -> Option<Vec<(usize, usize)>> {
    let mut spans = Vec::new();
    let (mut position, mut start) = (0, 0);
    for c in marked.chars() {
        match c {
            WORD_START => start = position,
            WORD_END => spans.push((start, position)),
            _ => position += 1,
        }
    }
    // Empty fields at the beginning, and notes at the end, can leave extra spaces
    let unmarked: String = marked.chars().filter(|c| !matches!(*c, WORD_START | WORD_END)).collect();
    let num_leading_spaces = |text: &str| text.chars().take_while(|c| c.is_whitespace()).count();
    let (num_extra, num_expected) = (num_leading_spaces(&unmarked), num_leading_spaces(clean));
    if unmarked.trim() != clean.trim() || spans.iter().any(|(start, _)| *start < num_extra) { return None; }
    Some(spans.into_iter().map(|(start, end)| (start - num_extra + num_expected, end - num_extra + num_expected)).collect())
}

impl Builder {
    fn add_word(&mut self, entry: usize, note: u32, word: &str, attributes: &str, span: Option<(usize, usize)>) {
        let mut attributes = WordAttributes::parse(attributes);
        let word_index = self.annotations.words.len() as u32;
        if let Some(id) = attributes.take("x-id") { self.annotations.source_ids.insert(word_index, (&*id).into()); }
        let attributes_index = self.attribute_indexes.get(&attributes).copied().unwrap_or_else(|| {
            let (index, attributes) = (self.annotations.attribute_sets.len() as u32, Arc::new(attributes));
            self.annotations.attribute_sets.push(attributes.clone());
            self.attribute_indexes.insert(attributes, index);
            index
        });
        if span.is_none() { self.annotations.unplaced_words.insert(word_index, clean_text(word, "").into()); }
        let (start, end) = span.map_or((NONE, NONE), |(start, end)| (start as u32, end as u32));
        self.annotations.words.push(Word { entry: entry as u32, note, start, end, attributes: attributes_index });
    }

    fn add_text_words(&mut self, entry_index: usize, entry: &InternalBibleEntry) {
        let Some(extras) = entry.extras() else { return; };
        let mut words = Vec::new(); // The word, its attributes, and where it ends in the adjusted text
        for extra in extras.iter().filter(|extra| extra.extra_type() == ExtraType::WordWithAttributes) {
            if let Some((word, attributes)) = extra.note_text().split_once('|') { words.push((word, attributes, extra.index())); }
        }
        if words.is_empty() { return; }

        // The words are straight before the indexes in the adjusted text
        let adjusted: Vec<char> = entry.adjusted_text().chars().collect();
        let mut marked = String::with_capacity(adjusted.len() * 2);
        let mut last = 0;
        for (word, _, end) in &words {
            let Some(start) = end.checked_sub(word.chars().count()).filter(|start| *start >= last && *end <= adjusted.len()) else { continue; };
            marked.extend(&adjusted[last..start]);
            marked.push(WORD_START); marked.extend(&adjusted[start..*end]); marked.push(WORD_END);
            last = *end;
        }
        marked.extend(&adjusted[last..]);
        // The processing used the original marker for the continued part of verses and chapters
        let marker = if entry.marker().ends_with('~') { entry.original_marker() } else { entry.marker() };
        let words: Vec<(&str, &str)> = words.into_iter().map(|(word, attributes, _)| (word, attributes)).collect();
        self.add_words(entry_index, NONE, &words, &clean_text(&marked, marker), entry.clean_text());
    }

    /// Notes only have the words themselves, so their attributes have to come from the original text
    fn add_note_words(&mut self, entry_index: usize, entry: &InternalBibleEntry) {
        let original = entry.original_text();
        if !original.contains('|') || !original.contains("w*") { return; }
        let Some(extras) = entry.extras() else { return; };
        let notes = extras.iter().enumerate().filter(|(_, extra)| matches!(extra.extra_type(), ExtraType::Footnote | ExtraType::Endnote | ExtraType::CrossRef));
        for ((note_index, note), field) in notes.zip(NOTE_RE.find_iter(original)) {
            let field = field.as_str();
            let (Some(start), Some(end)) = (field.find(char::is_whitespace), field.rfind('\\')) else { continue; };
            let field = field[start..end].trim_start();
            let words: Vec<(&str, &str)> = WORD_FIELD_RE.captures_iter(field)
                .map(|caps| (caps.get(1).or(caps.get(3)).unwrap().as_str(), caps.get(2).or(caps.get(4)).unwrap().as_str())).collect();
            if words.is_empty() { continue; }
            let marked = WORD_FIELD_RE.replace_all(field, |caps: &regex::Captures| format!("{WORD_START}{}{WORD_END}", caps.get(1).or(caps.get(3)).unwrap().as_str()));
            self.add_words(entry_index, note_index as u32, &words, &clean_note_text(&close_character_markers_in_note(&marked)), note.clean_note_text());
        }
    }

    /// `marked` is the text with the start and end of each word marked. It should be the same as the clean text without those.
    fn add_words(&mut self, entry_index: usize, note_index: u32, words: &[(&str, &str)], marked: &str, clean: &str) {
        let spans = marked_spans(marked, clean).filter(|spans| spans.len() == words.len());
        for (index, (word, attributes)) in words.iter().enumerate() {
            self.add_word(entry_index, note_index, word, attributes, spans.as_ref().map(|spans| spans[index]));
        }
    }

    /// Adds the words with ESFM word numbers from the text of a line (or from one of its notes)
    fn add_numbered_words(&mut self, entry_index: usize, note_index: u32, clean: &str) {
        for word in esfm::numbered_words(clean) {
            let word_index = self.annotations.words.len() as u32;
            self.add_word(entry_index, note_index, "", "", Some((word.span.start, word.span.end)));
            let numbered = &mut self.annotations.numbered;
            let rows: Box<[u32]> = word.rows.into();
            let rows_index = self.row_indexes.get(&rows).copied().unwrap_or_else(|| {
                let index = numbered.rows.len() as u32;
                numbered.rows.push(rows.clone());
                numbered.words.push(Vec::new());
                self.row_indexes.insert(rows, index);
                index
            });
            numbered.words[rows_index as usize].push(word_index);
            numbered.word_rows.insert(word_index, rows_index);
            if let Some(joiner) = word.joiner { numbered.joiners.insert(word_index, joiner); }
        }
    }

    /// The codes in ESFM files say what kind of span it is, but in other files they'd just be part of the text.
    fn add_spans(&mut self, entry_index: usize, entry: &InternalBibleEntry, is_esfm: bool) {
        let clean = entry.clean_text();
        let mut add = |kind, subtype, is_uncertain, start: usize, end: usize| {
            self.annotations.spans.push(TextSpan { kind, subtype, is_uncertain, entry: entry_index as u32, start: start as u32, end: end as u32 });
        };
        if is_esfm && let Some(subtype) = esfm::line_subtype(clean) && !entry.adjusted_text().starts_with('\\') {
            let start = 1 + clean.chars().skip(1).take_while(|c| c.is_whitespace()).count();
            add(SpanKind::Parallelism, subtype, false, start, clean.chars().count());
        }
        let Some(marked) = esfm::mark_added_fields(entry.adjusted_text(), WORD_START, WORD_END) else { return; };
        let marker = if entry.marker().ends_with('~') { entry.original_marker() } else { entry.marker() };
        for (start, end) in marked_spans(&clean_text(&marked, marker), clean).unwrap_or_default() {
            let text: String = clean.chars().skip(start).take(end - start).collect();
            let (subtype, is_uncertain, code_length) = if is_esfm { esfm::added_subtype(&text) } else { ("", false, 0) };
            add(SpanKind::Added, subtype, is_uncertain, start + code_length, end);
        }
    }
}

impl BookAnnotations {
    /// Finds all the words with attributes or word numbers, including the ones inside footnotes and cross-references
    pub fn new(entries: &InternalBibleEntryList, bos_book_code: &str) -> Self {
        let mut builder = Builder::default();
        builder.annotations.default_language = if bos_books_codes::is_old_testament_nr(bos_book_code) { 'H' }
                                                else if bos_books_codes::is_new_testament_nr(bos_book_code) { 'G' } else { ' ' };
        let mut chapter: CompactString = "-1".into();
        let mut is_esfm = false;
        for (entry_index, entry) in entries.iter().enumerate() {
            match entry.marker() {
                "c" => {
                    chapter = entry.clean_text().trim().into();
                    builder.annotations.verses.push((entry_index as u32, chapter.clone(), "0".into()));
                }
                "v" => builder.annotations.verses.push((entry_index as u32, chapter.clone(), entry.clean_text().trim().into())),
                _ => {}
            }
            if entry.is_end_marker() { continue; }
            if entry.marker() == "rem" {
                is_esfm |= esfm::is_header(entry.clean_text());
                if is_esfm && builder.annotations.word_table_filename.is_none() { builder.annotations.word_table_filename = esfm::word_table_filename(entry.clean_text()).map(Into::into); }
                continue;
            }
            builder.add_text_words(entry_index, entry);
            if is_esfm { builder.add_numbered_words(entry_index, NONE, entry.clean_text()); }
            builder.add_note_words(entry_index, entry);
            if is_esfm && let Some(extras) = entry.extras() {
                for (note_index, note) in extras.iter().enumerate().filter(|(_, extra)| matches!(extra.extra_type(), ExtraType::Footnote | ExtraType::Endnote | ExtraType::CrossRef)) {
                    builder.add_numbered_words(entry_index, note_index as u32, note.clean_note_text());
                }
            }
            builder.add_spans(entry_index, entry, is_esfm);
        }
        builder.annotations.is_esfm = is_esfm;
        builder.annotations
    }

    /// The words are in the same order as the text (but the words in the notes of a line are after the other words of the line)
    pub fn words(&self) -> &[Word] { &self.words }
    pub fn attribute_sets(&self) -> &[Arc<WordAttributes>] { &self.attribute_sets }
    /// Does it have an ESFM header?
    pub fn is_esfm(&self) -> bool { self.is_esfm }
    /// The file that the word numbers are rows of
    pub fn word_table_filename(&self) -> Option<&str> { self.word_table_filename.as_deref() }

    /// Did the word come from an ESFM word number (rather than from a `\w` field)?
    pub fn is_numbered(&self, word_index: usize) -> bool { self.numbered.word_rows.contains_key(&(word_index as u32)) }
    /// The rows of the word table that the word refers to (which is empty if it didn't have a number)
    pub fn table_rows(&self, word_index: usize) -> &[u32] { self.numbered.word_rows.get(&(word_index as u32)).map_or(&[], |index| &self.numbered.rows[*index as usize]) }
    /// What joins the word to the next one: `_`, `=`, or `÷`
    pub fn joiner(&self, word_index: usize) -> Option<char> { self.numbered.joiners.get(&(word_index as u32)).copied() }
    /// The number of different lists of rows (which each make a link)
    pub fn num_row_lists(&self) -> usize { self.numbered.rows.len() }
    /// Returns the rows, and the indexes of all the words that refer to them
    pub fn row_list(&self, index: usize) -> (&[u32], &[u32]) { (&self.numbered.rows[index], &self.numbered.words[index]) }
    /// The indexes of the lists of rows for these words, without any repeats
    pub fn row_lists_of_words(&self, word_indexes: &[usize]) -> Vec<usize> {
        let mut result: Vec<usize> = word_indexes.iter().filter_map(|index| self.numbered.word_rows.get(&(*index as u32))).map(|index| *index as usize).collect();
        result.sort_unstable();
        result.dedup();
        result
    }

    /// In the same order as the text
    pub fn spans(&self) -> &[TextSpan] { &self.spans }
    pub fn attributes(&self, word: &Word) -> &Arc<WordAttributes> { &self.attribute_sets[word.attributes as usize] }
    /// `H` for the Old Testament, `G` for the New Testament, or a space for other books
    pub fn default_language(&self) -> char { self.default_language }
    /// The word ID that was in the source, e.g., 01xeN
    pub fn source_id(&self, word_index: usize) -> Option<&str> { self.source_ids.get(&(word_index as u32)).map(CompactString::as_str) }

    /// The word itself, without any formatting
    pub fn word_text(&self, word_index: usize, entries: &InternalBibleEntryList) -> String {
        let word = &self.words[word_index];
        let Some((start, end)) = word.span() else { return self.unplaced_words[&(word_index as u32)].to_string(); };
        let Some(entry) = entries.get(word.entry_index()) else { return String::new(); };
        let text = match word.note_index() {
            None => entry.clean_text(),
            Some(note_index) => entry.extras().and_then(|extras| extras.iter().nth(note_index)).map_or("", |extra| extra.clean_note_text()),
        };
        text.chars().skip(start).take(end - start).collect()
    }

    /// The chapter and verse of an entry (as `-1` and `0` for lines before chapter 1)
    pub fn chapter_verse(&self, entry_index: usize) -> (&str, &str) {
        let index = self.verses.partition_point(|(first, _, _)| *first as usize <= entry_index);
        index.checked_sub(1).map_or(("-1", "0"), |index| (self.verses[index].1.as_str(), self.verses[index].2.as_str()))
    }

    /// Returns the ranges of entries that are in a chapter, or in a verse (which can be part of a verse range, e.g., 3 is in 3-4)
    fn entry_ranges(&self, chapter: &str, verse: Option<&str>) -> impl Iterator<Item = (u32, u32)> {
        self.verses.iter().enumerate().filter(move |(_, (_, c, v))| c == chapter && verse.is_none_or(|verse| is_in_verse(verse, v)))
            .map(|(index, (first, _, _))| (*first, self.verses.get(index + 1).map_or(NONE, |(next, _, _)| *next)))
    }

    /// Returns the indexes of the words in a chapter, or in a verse
    pub fn word_indexes(&self, chapter: &str, verse: Option<&str>) -> Vec<usize> {
        self.entry_ranges(chapter, verse)
            .flat_map(|(first, next)| self.words.partition_point(|word| word.entry < first)..self.words.partition_point(|word| word.entry < next)).collect()
    }

    /// Returns the indexes of the spans in a chapter, or in a verse
    pub fn span_indexes(&self, chapter: &str, verse: Option<&str>) -> Vec<usize> {
        self.entry_ranges(chapter, verse)
            .flat_map(|(first, next)| self.spans.partition_point(|span| span.entry < first)..self.spans.partition_point(|span| span.entry < next)).collect()
    }
}

fn is_in_verse(verse: &str, verse_field: &str) -> bool {
    if verse == verse_field { return true; }
    let Some((first, last)) = verse_field.split_once(['-', '–', '—']) else { return false; };
    let number = |text: &str| text.trim().trim_end_matches(|c: char| c.is_ascii_lowercase()).parse::<u16>().ok();
    match (number(first), number(verse), number(last)) {
        (Some(first), Some(verse), Some(last)) => (first..=last).contains(&verse),
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::processing::{process_lines, ProcessLinesOptions};

    fn make(lines: &[(&str, &str)], bos_book_code: &str) -> (InternalBibleEntryList, BookAnnotations) {
        let lines = lines.iter().map(|(marker, text)| (marker.to_string(), text.to_string())).collect();
        let entries = process_lines(lines, bos_book_code, "Test", &ProcessLinesOptions::default());
        let annotations = BookAnnotations::new(&entries, bos_book_code);
        (entries, annotations)
    }

    fn describe(entries: &InternalBibleEntryList, annotations: &BookAnnotations) -> Vec<String> {
        annotations.words().iter().enumerate().map(|(index, word)| {
            let (c, v) = annotations.chapter_verse(word.entry_index());
            let numbers: Vec<String> = annotations.attributes(word).strongs(annotations.default_language()).numbers.iter().map(|number| number.to_string()).collect();
            format!("{c}:{v} {}{} {}{}", if word.note_index().is_some() { "note " } else { "" }, annotations.word_text(index, entries), numbers.join("+"),
                    if word.span().is_none() { " unplaced" } else { "" })
        }).collect()
    }

    #[test]
    fn words_are_found_in_the_clean_text() {
        let (entries, annotations) = make(&[
            ("c", "1"), ("p", ""),
            ("v", r#"1 \va 5\va* The \add \+w big|strong="H1419"\+w*\add* \nd \+w Lord|lemma="YHWH" strong="H3068" x-id="01abc"\+w*\nd*, the // \w word|strong="H1697"\w* the \w Lord|strong="H3068" lemma="YHWH"\w*.\qs Selah\qs*"#),
            ("v", r#"2-3 \w Lord|lemma="YHWH" strong="H3068"\w*\f + \fr 1:2 \fk Lord \ft or \+w Adonai|strong="H136 a"\+w* Lord\f* said"#),
            ("v", r#"4 \w End|strong="H7093"\w*. \f + \ft Note\f*"#),
        ], "GEN");
        assert_eq!(describe(&entries, &annotations), ["1:1 big H1419", "1:1 Lord H3068", "1:1 word H1697", "1:1 Lord H3068", "1:2-3 Lord H3068", "1:2-3 note Adonai H136a", "1:4 End H7093"]);
        assert_eq!(annotations.source_id(1), Some("01abc"));
        assert_eq!(annotations.source_id(0), None);
        assert_eq!(annotations.words()[1].attributes, annotations.words()[4].attributes); // The ID isn't part of the attributes
        assert_eq!(annotations.attribute_sets().len(), 6); // The order of the attributes is kept
        assert_eq!(annotations.word_indexes("1", None), [0, 1, 2, 3, 4, 5, 6]);
        assert_eq!(annotations.word_indexes("1", Some("3")), [4, 5]);
        assert_eq!(annotations.word_indexes("1", Some("5")), [0usize; 0]);
        assert_eq!(annotations.word_indexes("2", None), [0usize; 0]);

        let (entries, annotations) = make(&[("c", "1"), ("p", ""), ("v", r#"1 \it \+wj \+wj* \w Sell|x="1"\w* it\it* \f + \ft Note\f*"#)], "LUK");
        assert_eq!(describe(&entries, &annotations), ["1:1 Sell "]);
    }

    #[test]
    fn esfm_words_and_spans() {
        let lines = [
            ("rem", "ESFM v0.7 RUT"), ("rem", "WORDTABLE X_word_table.tsv"), ("c", "1"), ("p", ""),
            ("v", r"1 ⇔ \add ?≈The man's¦3+4\add* \nd Lord¦5\nd* went¦6 \add !(Judah¦5)\add* out¦6\f + \ft See¦7\f*"), ("q1", r"≈so¦8 \add wild\add*"), ("q1", r"\add ≈then\add*"),
        ];
        let (entries, annotations) = make(&lines, "RUT");
        assert_eq!(annotations.word_table_filename(), Some("X_word_table.tsv"));
        let words: Vec<_> = (0..annotations.words().len()).map(|index| (annotations.word_text(index, &entries), annotations.table_rows(index))).collect();
        let expected: [(&str, &[u32]); 7] = [("man's", &[3, 4]), ("Lord", &[5]), ("went", &[6]), ("Judah", &[5]), ("out", &[6]), ("See", &[7]), ("so", &[8])];
        assert_eq!(words, expected.map(|(word, rows)| (word.to_string(), rows)));
        assert_eq!((annotations.num_row_lists(), annotations.row_list(1)), (5, (&[5u32][..], &[1u32, 3][..])));
        assert_eq!(annotations.row_lists_of_words(&annotations.word_indexes("1", Some("1"))), [0, 1, 2, 3, 4]);

        let describe = |entries: &InternalBibleEntryList, annotations: &BookAnnotations| -> Vec<String> {
            annotations.spans().iter().map(|span| {
                let (start, end) = span.span();
                let text: String = entries.get(span.entry_index()).unwrap().clean_text().chars().skip(start).take(end - start).collect();
                format!("{}{} {}", if span.is_uncertain { "?" } else { "" }, span.subtype, esfm::remove_word_numbers(&text))
            }).collect()
        };
        assert_eq!(describe(&entries, &annotations), ["swappedClauses ?≈The man's Lord went !(Judah) out", "?reworded The man's", "traditionalName (Judah)", "synonymous so wild", " wild", "reworded then"]);
        assert_eq!(annotations.span_indexes("1", Some("1")).len(), 6);

        // They're only codes if it's ESFM
        let (entries, annotations) = make(&lines[2..], "RUT");
        assert_eq!((annotations.words().len(), annotations.word_table_filename()), (0, None));
        assert_eq!(describe(&entries, &annotations), [" ?≈The man's", " !(Judah)", " wild", " ≈then"]);
    }

    #[test]
    fn attributes() {
        let attributes = WordAttributes::parse(r#"strong="c/1961" x-morph="OSHM:HC/Vqw3ms" srcloc="gnt5:51.1.2.1" x-other="1""#);
        assert_eq!((attributes.lemma(), attributes.raw_strongs(), attributes.source_position()), (None, Some("c/1961"), Some("gnt5:51.1.2.1")));
        assert_eq!(attributes.morphology(), Some(("OSHM", "HC/Vqw3ms")));
        assert_eq!(attributes.iter().last(), Some(("x-other", "1")));
        assert_eq!(WordAttributes::parse("grace").lemma(), Some("grace"));
        for (value, expected) in [("robinson:N-NSF", ("robinson", "N-NSF")), ("He,C:Vqw3ms", ("uW", "He,C:Vqw3ms")), ("N-NSF", ("", "N-NSF")), ("Gr,N,,,,,NFS,", ("uW", "Gr,N,,,,,NFS,"))] {
            assert_eq!(WordAttributes::parse(&format!(r#"x-morph="{value}""#)).morphology(), Some(expected));
        }
    }
}
