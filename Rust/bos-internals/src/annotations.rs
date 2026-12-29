//! Information about words and spans of text that's kept beside the entries of a book,
//!     rather than inside them.
//!
//! See Documentation/InternalFormatReview.md for the design, and word_links.rs for the links to words in other texts.
//!
//! The words come from USFM `\w` fields, which is what the importers convert words with attributes to,
//!     from ESFM word numbers, which are rows of a word table (see esfm.rs and word_tables.rs),
//!     and from Strong's numbers that are by themselves, which is how some formats (e.g., MyBible) put them after a word.
//! They're worked out from the entries whenever they're needed, so they're not in saved files.

use std::collections::{HashMap, HashSet};
use std::hash::Hash;
use std::borrow::Cow;
use std::ops::Range;
use std::sync::{Arc, LazyLock};
use compact_str::CompactString;
use regex::Regex;

use crate::bos_markers::ExtraType;
use crate::companion_links::TARGET_LINKS;
use crate::entry::InternalBibleEntry;
use crate::entry_lists::InternalBibleEntryList;
use crate::esfm;
use crate::processing::{clean_note_text, clean_text, close_character_markers_in_note, NOTE_RE, WORD_FIELD_RE};
use crate::strongs::Strongs;
use crate::word_tables::Morpheme;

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

    /// The parts of a Hebrew or Aramaic word (including its prefixes and suffixes), or an empty list if it only has one.
    ///
    /// The parts are separated in the word itself, e.g., `בְּ/רֵאשִׁ֖ית`, and in the attributes, e.g., `strong="b/7225" x-morph="OSHM:HR/Ncfsa"`.
    pub fn morphemes(&self, word: &str) -> Vec<Morpheme> {
        let word = self.get("x-morphemes").unwrap_or(word); // e.g., the STEP text doesn't have the parts separated
        let Some((_, morphology)) = self.morphology() else { return Vec::new(); };
        let is_separator = |c: char| matches!(c, '/' | '\u{2060}');
        let is_uw = morphology.get(2..3) == Some(",");
        let codes: Vec<&str> = morphology[if is_uw { 3 } else { usize::from(morphology.starts_with(['H', 'A'])) }..].split(if is_uw { ':' } else { '/' }).collect();
        let texts: Vec<&str> = word.split(is_separator).collect();
        if texts.len() < 2 || texts.len() != codes.len() || !word.chars().any(|c| ('\u{05D0}'..='\u{05EA}').contains(&c)) { return Vec::new(); }
        let numbers = self.get("x-dstrong").or(self.raw_strongs()).unwrap_or("");
        let numbers: Vec<&str> = numbers.split(if is_uw { ':' } else { '/' }).map(|number| number.trim_end_matches('+')).collect();
        let glosses: Vec<&str> = self.gloss().map_or_else(Vec::new, |gloss| gloss.split('/').collect());
        let num_parts = texts.len();
        // The prefixes are first, and suffixes usually don't have a number
        let main_index = numbers.iter().position(|number| Strongs::parse(number, 'H').numbers.len() == 1);
        texts.into_iter().zip(codes).enumerate().map(|(index, (text, code))| Morpheme {
            text: text.to_string(),
            strongs: numbers.get(index).map_or(String::new(), |number| number.to_string()),
            morphology: code.to_string(),
            gloss: glosses.get(index).filter(|_| glosses.len() == num_parts).map_or(String::new(), |gloss| gloss.trim().to_string()),
            lemma: self.lemma().filter(|_| main_index == Some(index)).map_or(String::new(), str::to_string),
            source_id: String::new(),
        }).collect()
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
    /// A letter in a Hebrew text that shows a section break
    Section,
}

/// The two forms of a word in a Hebrew text
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Reading {
    /// What's written
    Ketiv,
    /// What's read aloud instead
    Qere,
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

/// Groups of words that refer to the same things in another file
#[derive(Debug, Clone)]
pub struct WordGroups<T> {
    references: Vec<Box<[T]>>, // Each distinct list is only stored once
    words: Vec<Vec<u32>>, // The words with each of those lists
    word_groups: HashMap<u32, u32>, // The list for each word
}

impl<T> Default for WordGroups<T> {
    fn default() -> Self { Self { references: Vec::new(), words: Vec::new(), word_groups: HashMap::new() } }
}

impl<T: Clone + Eq + Hash> WordGroups<T> {
    fn add(&mut self, indexes: &mut HashMap<Box<[T]>, u32>, word_index: u32, references: Box<[T]>) {
        let index = indexes.get(&references).copied().unwrap_or_else(|| {
            let index = self.references.len() as u32;
            self.references.push(references.clone());
            self.words.push(Vec::new());
            indexes.insert(references, index);
            index
        });
        self.words[index as usize].push(word_index);
        self.word_groups.insert(word_index, index);
    }

    /// The number of different lists
    pub fn len(&self) -> usize { self.references.len() }
    pub fn is_empty(&self) -> bool { self.references.is_empty() }
    /// Returns what the group refers to, and the indexes of all its words
    pub fn get(&self, index: usize) -> (&[T], &[u32]) { (&self.references[index], &self.words[index]) }
    /// Returns what a word refers to (which is often nothing)
    pub fn of_word(&self, word_index: usize) -> &[T] { self.word_groups.get(&(word_index as u32)).map_or(&[], |index| &self.references[*index as usize]) }
    /// The indexes of the groups that these words are in, without any repeats
    pub fn of_words(&self, word_indexes: &[usize]) -> Vec<usize> {
        let mut result: Vec<usize> = word_indexes.iter().filter_map(|index| self.word_groups.get(&(*index as u32))).map(|index| *index as usize).collect();
        result.sort_unstable();
        result.dedup();
        result
    }
}

#[derive(Debug, Clone, Default)]
pub struct BookAnnotations {
    words: Vec<Word>,
    rows: WordGroups<u32>, // From ESFM word numbers
    targets: WordGroups<CompactString>, // From the word IDs in Enhanced Resources
    joiners: HashMap<u32, char>,
    readings: HashMap<u32, Reading>,
    bare_numbers: HashSet<u32>, // Words that came from a Strong's number by itself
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
    target_indexes: HashMap<Box<[CompactString]>, u32>,
}

/// A word in the adjusted text of a line
struct FoundWord<'a> {
    start: usize, // in characters
    end: usize,
    word: Cow<'a, str>,
    attributes: Cow<'a, str>,
    is_bare_number: bool,
}

const fn is_hebrew(c: char) -> bool {
    matches!(c, '\u{0591}'..='\u{05BD}' | '\u{05BF}' | '\u{05C1}' | '\u{05C2}' | '\u{05C4}' | '\u{05C5}' | '\u{05C7}'..='\u{05F2}' | '\u{2060}')
}
const fn is_hebrew_vowel(c: char) -> bool { matches!(c, '\u{05B0}'..='\u{05BB}' | '\u{05C7}') }

/// Finds the word straight before a Strong's number (with only punctuation or the end of some formatting between them)
fn word_before(adjusted: &[char], number_index: usize) -> Range<usize> {
    let is_word_char = |c: char| c.is_alphanumeric() || matches!(c, '\'' | '’' | '-' | '\u{0300}'..='\u{036F}') || is_hebrew(c);
    let mut end = number_index;
    while end > 0 {
        let c = adjusted[end - 1];
        if c == '*' && let Some(length) = adjusted[..end].iter().rev().position(|c| *c == '\\') { end -= length + 1; } // e.g., \nd*
        else if c.is_whitespace() || is_word_char(c) || c == '\\' { break; }
        else { end -= 1; }
    }
    let mut start = end - adjusted[..end].iter().rev().take_while(|c| is_word_char(**c)).count();
    while start < end && !adjusted[start].is_alphanumeric() { start += 1; }
    if start == end { number_index..number_index } else { start..end }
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
    if unmarked.trim() != clean.trim() || spans.iter().any(|(start, end)| *start < num_extra && start != end) { return None; }
    Some(spans.into_iter().map(|(start, end)| (start.max(num_extra) - num_extra + num_expected, end.max(num_extra) - num_extra + num_expected)).collect())
}

impl Builder {
    fn add_word(&mut self, entry: usize, note: u32, word: &str, attributes: &str, span: Option<(usize, usize)>) {
        let mut attributes = WordAttributes::parse(attributes);
        let word_index = self.annotations.words.len() as u32;
        if let Some(id) = attributes.take("x-id") { self.annotations.source_ids.insert(word_index, (&*id).into()); }
        if let Some(targets) = attributes.take(TARGET_LINKS) {
            let targets: Box<[CompactString]> = targets.split(';').map(str::trim).filter(|target| !target.is_empty()).map(CompactString::from).collect();
            if !targets.is_empty() { self.annotations.targets.add(&mut self.target_indexes, word_index, targets); }
        }
        match attributes.get("x-wType") {
            Some("x-ketiv") => { self.annotations.readings.insert(word_index, Reading::Ketiv); }
            Some("x-qere") => { self.annotations.readings.insert(word_index, Reading::Qere); }
            _ => {}
        }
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
        static NUMBER_FIELD_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\str .*?\\str\*").unwrap());
        if !extras.iter().any(|extra| matches!(extra.extra_type(), ExtraType::WordWithAttributes | ExtraType::Strongs)) { return; }
        let adjusted: Vec<char> = entry.adjusted_text().chars().collect();
        let mut words: Vec<FoundWord> = Vec::new();
        for extra in extras.iter().filter(|extra| extra.index() <= adjusted.len()) {
            let (index, last) = (extra.index(), words.last().map_or(0, |word| word.end));
            if extra.extra_type() == ExtraType::WordWithAttributes && let Some((word, attributes)) = extra.note_text().split_once('|') {
                let word = NUMBER_FIELD_RE.replace_all(word, "");
                // The words are straight before the indexes in the adjusted text
                let Some(start) = index.checked_sub(word.chars().count()) else { continue; };
                while words.last().is_some_and(|word| word.is_bare_number && word.end > start) { words.pop(); } // The same number was also inside the word
                if start < words.last().map_or(0, |word| word.end) { continue; }
                words.push(FoundWord { start, end: index, word, attributes: attributes.into(), is_bare_number: false });
            } else if extra.extra_type() == ExtraType::Strongs {
                let number = extra.note_text().trim();
                if Strongs::parse(number, self.annotations.default_language).numbers.is_empty() { continue; }
                let mut place = word_before(&adjusted, index);
                if let Some(word) = words.last_mut() && word.is_bare_number && place == (word.start..word.end) && !place.is_empty() { // e.g., 2 numbers after 1 word
                    let numbers = format!("{},{number}\"", word.attributes.trim_end_matches('"'));
                    word.attributes = numbers.into();
                    continue;
                }
                if place.start < last { place = index..index; } // It must be for an original word that wasn't translated
                let word: String = adjusted[place.clone()].iter().collect();
                words.push(FoundWord { start: place.start, end: place.end, word: word.into(), attributes: format!("strong=\"{number}\"").into(), is_bare_number: true });
            }
        }
        if words.is_empty() { return; }

        let mut marked = String::with_capacity(adjusted.len() * 2);
        let mut last = 0;
        for word in &words {
            marked.extend(&adjusted[last..word.start]);
            marked.push(WORD_START); marked.extend(&adjusted[word.start..word.end]); marked.push(WORD_END);
            last = word.end;
        }
        marked.extend(&adjusted[last..]);
        // The processing used the original marker for the continued part of verses and chapters
        let marker = if entry.marker().ends_with('~') { entry.original_marker() } else { entry.marker() };
        let first_index = self.annotations.words.len();
        self.annotations.bare_numbers.extend(words.iter().enumerate().filter(|(_, word)| word.is_bare_number).map(|(index, _)| (first_index + index) as u32));
        let words: Vec<(&str, &str)> = words.iter().map(|word| (&*word.word, &*word.attributes)).collect();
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
            let first_index = self.annotations.words.len();
            self.add_words(entry_index, note_index as u32, &words, &clean_note_text(&close_character_markers_in_note(&marked)), note.clean_note_text());
            if words.iter().any(|(word, _)| word.contains(is_hebrew)) { self.add_note_readings(entry_index, entry, note_index, first_index); }
        }
    }

    /// In unfoldingWord's Hebrew Bible, a footnote like `Q \+w …\+w*` has the Qere of the word(s) before it
    ///     (but the WLC tells us about each word, so it's already done).
    fn add_note_readings(&mut self, entry_index: usize, entry: &InternalBibleEntry, note_index: usize, first_note_word: usize) {
        let Some(extras) = entry.extras() else { return; };
        let Some(note) = extras.iter().nth(note_index) else { return; };
        let (reading, other) = match note.clean_note_text().split_whitespace().find(|part| *part != "+") {
            Some("Q") => (Reading::Qere, Reading::Ketiv),
            Some("K") => (Reading::Ketiv, Reading::Qere),
            _ => return,
        };
        let readings = &mut self.annotations.readings;
        readings.extend((first_note_word..self.annotations.words.len()).map(|index| (index as u32, reading)));

        let first_word = self.annotations.words.partition_point(|word| (word.entry as usize) < entry_index);
        let num_before = extras.iter().take(note_index).filter(|extra| extra.extra_type() == ExtraType::WordWithAttributes).count();
        if num_before == 0 { return; }
        // The Ketiv is usually (but not always) written without any vowels, and it can be more than one word
        let clean: Vec<char> = entry.clean_text().chars().collect();
        let spans: Vec<Option<(usize, usize)>> = self.annotations.words[first_word..first_word + num_before].iter().map(Word::span).collect();
        let has_vowels = |index: usize| spans[index].is_none_or(|(start, end)| clean[start..end].iter().any(|c| is_hebrew_vowel(*c)));
        let is_joined = |index: usize| index > 0 && matches!((spans[index - 1], spans[index]), (Some((_, end)), Some((start, _))) if clean.get(end..start) == Some(&['־']));
        let mut last = num_before - 1;
        if other == Reading::Ketiv { // The note comes after the whole phrase, e.g., after ל⁠גאול־לִ֔⁠י, but only the first word is the Ketiv
            let mut index = last;
            while has_vowels(index) && is_joined(index) { index -= 1; }
            if !has_vowels(index) { last = index; }
        }
        for index in (0..=last).rev() {
            let word_index = (first_word + index) as u32;
            if spans[index].is_none() || index != last && (other == Reading::Qere || has_vowels(index) || readings.contains_key(&word_index)) { break; }
            readings.insert(word_index, other);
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
            self.annotations.rows.add(&mut self.row_indexes, word_index, word.rows.into());
            if let Some(joiner) = word.joiner { self.annotations.joiners.insert(word_index, joiner); }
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
        if clean.contains(['פ', 'ס', '׆']) && clean.contains(is_hebrew_vowel) {
            let is_letter = |c: Option<char>| c.is_some_and(is_hebrew);
            let chars: Vec<char> = clean.chars().collect();
            for (index, c) in chars.iter().enumerate() {
                let subtype = match c { 'פ' => "open", 'ס' => "closed", '׆' => "invertedNun", _ => continue };
                if !is_letter(index.checked_sub(1).map(|index| chars[index])) && !is_letter(chars.get(index + 1).copied()) { add(SpanKind::Section, subtype, false, index, index + 1); }
            }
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

    /// Did the word come from a `\w` field (rather than from an ESFM word number, or from a Strong's number by itself)?
    pub fn is_field(&self, word_index: usize) -> bool {
        self.rows.of_word(word_index).is_empty() && !self.bare_numbers.contains(&(word_index as u32))
    }
    /// The groups of words that refer to the same row(s) of the ESFM word table
    pub fn row_groups(&self) -> &WordGroups<u32> { &self.rows }
    /// The groups of words that refer to the same word ID(s) in a word table for Enhanced Resources
    pub fn target_groups(&self) -> &WordGroups<CompactString> { &self.targets }
    /// What joins the word to the next one: `_`, `=`, or `÷`
    pub fn joiner(&self, word_index: usize) -> Option<char> { self.joiners.get(&(word_index as u32)).copied() }
    /// Is this what's written, or what's read? (It's None if there's only one form.)
    pub fn reading(&self, word_index: usize) -> Option<Reading> { self.readings.get(&(word_index as u32)).copied() }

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

    /// The words along with any punctuation between them, but with ` & ` wherever they're separated by other words
    pub fn phrase(&self, word_indexes: &[usize], entries: &InternalBibleEntryList) -> String {
        let text_of = |word: &Word| -> &str {
            let Some(entry) = entries.get(word.entry_index()) else { return ""; };
            word.note_index().map_or(entry.clean_text(), |note_index| entry.extras().and_then(|extras| extras.iter().nth(note_index)).map_or("", |extra| extra.clean_note_text()))
        };
        let mut result = String::new();
        for (index, word_index) in word_indexes.iter().enumerate() {
            let word = &self.words[*word_index];
            if let Some(last_index) = index.checked_sub(1).map(|index| word_indexes[index]) {
                let last = &self.words[last_index];
                // The words in the notes of a line come after its other words
                let is_next = last_index < *word_index && if last.note == NONE { word.note == NONE && self.words[last_index + 1..*word_index].iter().all(|word| word.note != NONE) }
                              else { word.note == last.note && word.entry == last.entry && last_index + 1 == *word_index };
                match (last.span(), word.span()) {
                    _ if !is_next => result.push_str(" & "),
                    (Some((_, end)), Some((start, _))) if word.entry == last.entry && start >= end => result.extend(text_of(word).chars().skip(end).take(start - end)),
                    _ => result.push(' '),
                }
            }
            result.push_str(&self.word_text(*word_index, entries));
        }
        if self.is_esfm { esfm::remove_word_numbers(&result).into_owned() } else { result }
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
        let words: Vec<_> = (0..annotations.words().len()).map(|index| (annotations.word_text(index, &entries), annotations.row_groups().of_word(index))).collect();
        let expected: [(&str, &[u32]); 7] = [("man's", &[3, 4]), ("Lord", &[5]), ("went", &[6]), ("Judah", &[5]), ("out", &[6]), ("See", &[7]), ("so", &[8])];
        assert_eq!(words, expected.map(|(word, rows)| (word.to_string(), rows)));
        assert_eq!((annotations.row_groups().len(), annotations.row_groups().get(1)), (5, (&[5u32][..], &[1u32, 3][..])));
        assert_eq!(annotations.row_groups().of_words(&annotations.word_indexes("1", Some("1"))), [0, 1, 2, 3, 4]);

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
    fn strongs_numbers_by_themselves() {
        let words = |text: &str| {
            let (entries, annotations) = make(&[("c", "1"), ("p", ""), ("v", text)], "GEN");
            assert!((0..annotations.words().len()).all(|index| !annotations.is_field(index)));
            describe(&entries, &annotations)
        };
        // The number after a space is for an original word that's not translated
        assert_eq!(words(r"1 In the beginning\str 7225\str* \nd God\nd*\str 430\str* \add didn’t\add* create,\str 1254\str*\str 7 a\str* \str 853\str* the heaven\str 8064\str*."),
            ["1:1 beginning H7225", "1:1 God H430", "1:1 create H1254+H7a", "1:1  H853", "1:1 heaven H8064"]);
        assert_eq!(words(r"1 \str H1\str* word \str x\str*\f + \ft Note\f*"), ["1:1  H1"]);

        // Some Bibles have the same number inside a word field
        let (entries, annotations) = make(&[("c", "1"), ("p", ""), ("v", r#"1 The \w light\str G1\str*|strong="G1"\w* \w is|strong="G2"\w*\str G3\str*."#)], "MAT");
        assert_eq!(describe(&entries, &annotations), ["1:1 light G1", "1:1 is G2", "1:1  G3"]);
        assert_eq!([0, 1, 2].map(|index| annotations.is_field(index)), [true, true, false]);
    }

    #[test]
    fn hebrew_readings_and_sections() {
        let lines = [
            ("c", "1"), ("p", ""),
            ("v", r#"1 \w כִּי|strong="H1"\w* \w כי|strong="H2"\w* \w אם|strong="H3"\w*\f + \ft Q \+w כִּ֥י|strong="H4"\+w*\f* \w לֹא|strong="H5"\w* \f + \ft Q \+w ל֥וֹ|strong="H6"\+w*\f*\w אֶת|strong="H7"\w*׃ס"#),
            ("v", r#"2 \w ספר|strong="H8" x-wType="x-ketiv"\w*\f + \fq ספר\fq* \fqa \+w סֵפֶר|strong="H9" x-wType="x-qere"\+w*\fqa*\f* \w אִם|strong="H1"\w*\f + \ft Or \+w אם|strong="H3"\+w*\f*׃ פ"#),
            ("v", "3 The letter פ by itself"),
        ];
        let (_, annotations) = make(&lines, "RUT");
        let readings: Vec<_> = (0..annotations.words().len()).map(|index| annotations.reading(index)).collect();
        // (The words in the notes of a line are after its other words)
        let (k, q) = (Some(Reading::Ketiv), Some(Reading::Qere));
        assert_eq!(readings, [None, k, k, k, None, q, q, k, None, q, None]);
        let sections: Vec<_> = annotations.spans().iter().map(|span| (span.kind, span.subtype)).collect();
        assert_eq!(sections, [(SpanKind::Section, "closed"), (SpanKind::Section, "open")]);
    }

    #[test]
    fn words_with_target_ids() {
        let (entries, annotations) = make(&[
            ("c", "1"), ("p", ""),
            ("v", r#"1 \w Now|x-target-links="a"\w*, \w it|x-target-links="b;c" x-lexical-links="SDBH:x"\w* \w was|x-target-links="a"\w* \w so|strong="H1"\w*\f + \ft \+w Note|x-target-links="a"\+w*\f*"#),
            ("q1", r#"“\w It|x-target-links="b;c"\w*"#),
        ], "RUT");
        let targets = annotations.target_groups();
        let groups: Vec<_> = (0..targets.len()).map(|index| (targets.get(index).0.join("+"), targets.get(index).1.to_vec())).collect();
        assert_eq!(groups, [("a".to_string(), vec![0, 2, 4]), ("b+c".to_string(), vec![1, 5])]);
        assert_eq!(annotations.attributes(&annotations.words()[1]).iter().collect::<Vec<_>>(), [("x-lexical-links", "SDBH:x")]);
        assert_eq!(annotations.phrase(&[0, 1, 2, 3, 5], &entries), "Now, it was so It");
        assert_eq!(annotations.phrase(&[0, 2, 3, 4], &entries), "Now & was so & Note");
    }

    #[test]
    fn morphemes() {
        let describe = |attributes: &str, word: &str| WordAttributes::parse(attributes).morphemes(word).into_iter()
            .map(|part| [part.text, part.strongs, part.morphology, part.lemma, part.gloss].join(" ").trim_end().to_string()).collect::<Vec<_>>();
        assert_eq!(describe(r#"strong="b/7225" x-morph="OSHM:HR/Ncfsa""#, "בְּ/רֵאשִׁ֖ית"), ["בְּ b R", "רֵאשִׁ֖ית 7225 Ncfsa"]);
        assert_eq!(describe(r#"lemma="אִשָּׁה" strong="c:H0802" x-morph="He,C:Ncfsc:Sp3ms""#, "וְ\u{2060}אִשְׁתּ֨\u{2060}וֹ"), ["וְ c C", "אִשְׁתּ֨ H0802 Ncfsc אִשָּׁה", "וֹ  Sp3ms"]);
        assert_eq!(describe(r#"x-dstrong="H9003/H7225G" strong="H7225" x-morph="HR/Ncfsa" x-gloss="in/ beginning" x-morphemes="בְּ/רֵאשִׁ֖ית""#, "בְּרֵאשִׁ֖ית"), ["בְּ H9003 R  in", "רֵאשִׁ֖ית H7225G Ncfsa  beginning"]);
        for (attributes, word) in [(r#"strong="G976" x-morph="N-NSF""#, "a/b"), (r#"strong="376" x-morph="OSHM:HNcmsa""#, "אִ֣ישׁ"), (r#"strong="H1""#, "אִ֣ישׁ"), (r#"x-morph="HC/Np""#, "אִ/י/שׁ")] {
            assert_eq!(describe(attributes, word), [""; 0]);
        }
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
