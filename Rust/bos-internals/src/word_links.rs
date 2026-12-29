//! Links from groups of words to the original language words that they translate.
//!
//! See Documentation/InternalFormatReview.md for the design.
//!
//! They come from unfoldingWord alignment milestones, i.e., `\zaln-s |x-strong="H1961" … x-content="הָיָה"\*\w was|…\w*\zaln-e\*`.
//! The milestones are taken out of the lines before those are processed, so we remember which words they were around by counting the words.

use std::collections::HashMap;
use std::sync::LazyLock;
use regex::Regex;

use crate::annotations::{BookAnnotations, WordAttributes};
use crate::entry_lists::InternalBibleEntryList;
use crate::processing::{clean_text, main_word_fields};

/// Some consecutive words that are inside the same alignment.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Run {
    pub link: u32,
    pub first: u32, // These count the words with attributes in the book, except for the ones in notes
    pub last: u32,
    pub hash: u32, // of the letters of the words, so that we never link the wrong words
}

/// The links of a book, as they were in the source.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct WordLinks {
    /// The attributes of each different original language word, exactly as they were in the source
    pub sources: Vec<Box<str>>,
    /// The original language words (as indexes into `sources`) of each link
    pub links: Vec<Vec<u32>>,
    /// A link has more than one run if its words are separated, e.g., `sent` and `away` in `sent him away`
    pub runs: Vec<Run>,
}

fn hash_word(word: &str) -> u32 {
    let hash = |text: &str| text.chars().filter(|c| c.is_alphanumeric()).fold(0x811c_9dc5_u32, |hash, c| (hash ^ c as u32).wrapping_mul(0x0100_0193));
    if word.contains('\\') { hash(&clean_text(word, "")) } else { hash(word) }
}

fn combine(hash: u32, word_hash: u32) -> u32 { hash.wrapping_mul(31).wrapping_add(word_hash) }

impl WordLinks {
    /// The milestones should already have been checked, i.e., each group of nested starts has the same number of ends all together after it.
    /// (Any others are ignored.)
    pub fn from_lines<'a>(lines: impl Iterator<Item = (&'a str, &'a str)>) -> Self {
        static TOKEN_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(concat!(
            r"\\zaln-s\s*\|(?<source>[^\\]*)\\\*|(?<end>\\zaln-e\s*\\\*)|\\(?:f|fe|x|ef|efe|ex)(?:(?<note>\s)|(?<note_end>\*))|(?<verse>\\[cv]\s)",
            r"|\\(?:w\s+(?<word>(?:[^|\\]|\\\+?[a-vx-z]|\\\+?w[a-z])+)\|[^\\\*]+\\w\*|\+w\s+(?<nested>(?:[^|\\]|\\\+?[a-vx-z]|\\\+?w[a-z])+)\|[^\\\*]+\\\+w\*)")).unwrap());

        let mut text = String::new();
        for (marker, line) in lines {
            text.push('\\'); text.push_str(marker); text.push(' '); text.push_str(line); text.push('\n');
        }
        let mut result = Self::default();
        let mut source_indexes: HashMap<&str, u32> = HashMap::new();
        let mut verse_links: HashMap<Vec<u32>, u32> = HashMap::new(); // For finding separated words
        let (mut open, mut num_ends) = (Vec::new(), 0); // The current group of nested alignments
        let mut run: Option<Run> = None;
        let (mut num_words, mut in_note) = (0, false);
        for caps in TOKEN_RE.captures_iter(&text) {
            if let Some(source) = caps.name("source") {
                let source = source.as_str().trim();
                open.push(*source_indexes.entry(source).or_insert_with(|| {
                    result.sources.push(source.into());
                    result.sources.len() as u32 - 1
                }));
            } else if caps.name("end").is_some() {
                num_ends += 1;
                if num_ends < open.len() { continue; }
                if let Some(mut run) = run.take() {
                    run.link = *verse_links.entry(std::mem::take(&mut open)).or_insert_with_key(|sources| {
                        result.links.push(sources.clone());
                        result.links.len() as u32 - 1
                    });
                    result.runs.push(run);
                }
                open.clear(); num_ends = 0;
            } else if caps.name("note").is_some() { in_note = true;
            } else if caps.name("note_end").is_some() { in_note = false;
            } else if caps.name("verse").is_some() {
                verse_links.clear(); in_note = false;
            } else if let Some(word) = caps.name("word").or(caps.name("nested")).filter(|_| !in_note) {
                if !open.is_empty() {
                    let run = run.get_or_insert(Run { link: 0, first: num_words, last: num_words, hash: 0 });
                    run.last = num_words;
                    run.hash = combine(run.hash, hash_word(word.as_str()));
                }
                num_words += 1;
            }
        }
        result
    }
}

/// The links of a book after finding their words in the processed lines.
#[derive(Debug, Clone, Default)]
pub struct PlacedLinks {
    main_words: Vec<u32>, // The index of each word that's not in a note
    runs: Vec<Run>, // In the same order as the text
    link_runs: Vec<Vec<u32>>, // The runs of each link
    word_links: Vec<u32>, // The link for each word, or NONE
}

const NONE: u32 = u32::MAX;
/// How far to look if some words went missing (or got added) while the book was being loaded
const MAX_SHIFT: i64 = 100;

impl PlacedLinks {
    pub fn new(links: &WordLinks, annotations: &BookAnnotations, entries: &InternalBibleEntryList) -> Self {
        let main_words: Vec<u32> = (0..annotations.words().len()).filter(|index| annotations.words()[*index].note_index().is_none() && !annotations.is_numbered(*index)).map(|index| index as u32).collect();
        let hashes: Vec<u32> = main_words.iter().map(|index| hash_word(&annotations.word_text(*index as usize, entries))).collect();
        let moved = |run: &Run, shift: i64| -> Option<Run> {
            let (first, last) = (u32::try_from(run.first as i64 + shift).ok()?, u32::try_from(run.last as i64 + shift).ok()?);
            let words = hashes.get(first as usize..=last as usize)?;
            (words.iter().fold(0, |hash, word_hash| combine(hash, *word_hash)) == run.hash).then_some(Run { first, last, ..*run })
        };
        let mut shift = 0;
        let mut result = Self { runs: Vec::with_capacity(links.runs.len()), link_runs: vec![Vec::new(); links.links.len()], word_links: vec![NONE; annotations.words().len()], main_words: Vec::new() };
        for (index, run) in links.runs.iter().enumerate() {
            let placed = moved(run, shift).or_else(|| { // The next few links have to agree if the words have moved
                let next = &links.runs[index..links.runs.len().min(index + 4)];
                let new_shift = (1..=MAX_SHIFT).flat_map(|n| [shift + n, shift - n]).find(|new_shift| next.iter().all(|run| moved(run, *new_shift).is_some()))?;
                shift = new_shift;
                moved(run, shift)
            });
            let Some(run) = placed.filter(|run| result.runs.last().is_none_or(|last: &Run| last.last < run.first)) else { continue; };
            result.link_runs[run.link as usize].push(result.runs.len() as u32);
            for word in &main_words[run.first as usize..=run.last as usize] { result.word_links[*word as usize] = run.link; }
            result.runs.push(run);
        }
        result.main_words = main_words;
        result
    }

    pub fn num_runs(&self) -> usize { self.runs.len() }

    /// The indexes of the words of a link in `BookAnnotations::words()` (which is empty if we couldn't find them)
    pub fn word_indexes(&self, link: usize) -> Vec<usize> {
        self.link_runs[link].iter().flat_map(|run| {
            let run = &self.runs[*run as usize];
            self.main_words[run.first as usize..=run.last as usize].iter().map(|index| *index as usize)
        }).collect()
    }

    /// The links for these words, without any repeats
    pub fn links_of_words(&self, word_indexes: &[usize]) -> Vec<usize> {
        let mut links: Vec<usize> = word_indexes.iter().map(|index| self.word_links[*index]).filter(|link| *link != NONE).map(|link| link as usize).collect();
        links.sort_unstable();
        links.dedup();
        links
    }

    /// Returns the index of each line that needs milestones, with
    ///     the number of the word in the line (starting from zero), the milestones to go before it, and the ones to go after it.
    ///
    /// Any alignment that starts or ends in one of the `skip` lines is left out.
    pub fn milestones(&self, links: &WordLinks, annotations: &BookAnnotations, skip: &[usize]) -> Vec<(usize, Vec<(usize, String, String)>)> {
        let words = annotations.words();
        let mut result: Vec<(usize, Vec<(usize, String, String)>)> = Vec::new();
        let mut add = |main_word: u32, start: &str, end: &str| {
            let word = self.main_words[main_word as usize] as usize;
            let entry = words[word].entry_index();
            let number = word - words.partition_point(|word| word.entry_index() < entry); // The words in the notes come after the others
            if result.last().is_none_or(|(last_entry, _)| *last_entry != entry) { result.push((entry, Vec::new())); }
            let milestones = &mut result.last_mut().unwrap().1;
            if milestones.last().is_none_or(|(last_number, _, _)| *last_number != number) { milestones.push((number, String::new(), String::new())); }
            let (_, starts, ends) = milestones.last_mut().unwrap();
            starts.push_str(start); ends.push_str(end);
        };
        for run in &self.runs {
            if !skip.is_empty() && [run.first, run.last].iter().any(|word| skip.contains(&words[self.main_words[*word as usize] as usize].entry_index())) { continue; }
            let sources = &links.links[run.link as usize];
            add(run.first, &sources.iter().map(|source| format!(r"\zaln-s |{}\*", links.sources[*source as usize])).collect::<String>(), "");
            add(run.last, "", &r"\zaln-e\*".repeat(sources.len()));
        }
        result
    }

    /// Puts the milestones back into the original text of the lines that need them.
    ///
    /// Also returns the indexes of any lines where that wasn't possible.
    pub fn full_texts(&self, links: &WordLinks, annotations: &BookAnnotations, entries: &InternalBibleEntryList) -> (Vec<(usize, String)>, Vec<usize>) {
        let get_text = |entry_index: usize| entries.get(entry_index).map_or("", |entry| entry.original_text());
        let mut num_words: HashMap<usize, usize> = HashMap::new();
        for (_, word) in annotations.words().iter().enumerate().filter(|(index, word)| word.note_index().is_none() && !annotations.is_numbered(*index)) { *num_words.entry(word.entry_index()).or_default() += 1; }

        let mut milestones = self.milestones(links, annotations, &[]);
        let failed: Vec<usize> = milestones.iter().map(|(entry_index, _)| *entry_index)
            .filter(|entry_index| main_word_fields(get_text(*entry_index)).len() != num_words[entry_index]).collect();
        if !failed.is_empty() { milestones = self.milestones(links, annotations, &failed); }
        let mut result = Vec::with_capacity(milestones.len());
        for (entry_index, milestones) in milestones {
            let text = get_text(entry_index);
            let fields = main_word_fields(text);
            let mut new_text = String::with_capacity(text.len() * 3);
            let mut position = 0;
            for (number, starts, ends) in &milestones {
                let field = &fields[*number];
                new_text.push_str(&text[position..field.start]);
                new_text.push_str(starts); new_text.push_str(&text[field.clone()]); new_text.push_str(ends);
                position = field.end;
            }
            new_text.push_str(&text[position..]);
            result.push((entry_index, new_text));
        }
        (result, failed)
    }
}

/// The attributes of an original language word that only links have
impl WordAttributes {
    /// The word itself
    pub fn content(&self) -> Option<&str> { self.get("x-content") }
    /// Which one it is, if the verse has the same word more than once (starting from one)
    pub fn occurrence(&self) -> Option<u16> { self.get("x-occurrence")?.parse().ok() }
    /// How many times the verse has the word
    pub fn occurrences(&self) -> Option<u16> { self.get("x-occurrences")?.parse().ok() }
    /// The chapter and verse that the word is in (only given if the translation has a verse range)
    pub fn reference(&self) -> Option<&str> { self.get("x-ref") }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::processing::{process_lines, ProcessLinesOptions};

    fn start(word: &str) -> String { format!(r#"\zaln-s |x-strong="H1" x-content="{word}" x-occurrence="1"\*"#) }
    fn w(word: &str) -> String { format!(r#"\w {word}|x-occurrence="1"\w*"#) }
    const END: &str = r"\zaln-e\*";

    fn describe(links: &WordLinks, entries: &InternalBibleEntryList) -> Vec<String> {
        let annotations = BookAnnotations::new(entries, "GEN");
        let placed = PlacedLinks::new(links, &annotations, entries);
        links.links.iter().enumerate().map(|(index, sources)| {
            let sources: Vec<String> = sources.iter().map(|source| WordAttributes::parse(&links.sources[*source as usize]).content().unwrap().to_string()).collect();
            let words: Vec<String> = placed.word_indexes(index).into_iter().map(|word| annotations.word_text(word, entries)).collect();
            format!("{}={}", sources.join("+"), words.join("+"))
        }).collect()
    }

    fn process(lines: &[(String, String)]) -> InternalBibleEntryList {
        static MILESTONE_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\zaln-[^\\]*\\\*").unwrap());
        let lines = lines.iter().map(|(marker, text)| (marker.clone(), MILESTONE_RE.replace_all(text, "").into_owned())).collect();
        process_lines(lines, "GEN", "Test", &ProcessLinesOptions::default())
    }

    fn sample() -> Vec<(String, String)> {
        [("c", "1".to_string()), ("p", String::new()),
         ("v", format!(r#"1 {}{}{END}, “{}{} \f + \ft Or \+w {}|x="1"\+w*\f* {}{END}"#, start("a"), w("He"), start("b"), w("sent"), "let", w("off"))),
         ("q1", format!(r"{} \add {}{}{}\add*{END}{END} {}{}{END}.", w("the"), start("c"), start("d"), w(r"\nd Lord\nd*").replace(r"\w", r"\+w"), start("b"), w("away"))),
         ("v", format!("2 {}{}", start("a"), w("He"))), ("q1", format!("{}{END}", w("went")))]
            .map(|(marker, text)| (marker.to_string(), text)).to_vec()
    }

    #[test]
    fn links_are_exported_again() {
        let lines = sample();
        let links = WordLinks::from_lines(lines.iter().map(|(marker, text)| (marker.as_str(), text.as_str())));
        let entries = process(&lines);
        assert_eq!(describe(&links, &entries), ["a=He", "b=sent+off+away", "c+d=Lord", "a=He+went"]);
        assert_eq!((links.sources.len(), links.runs.len()), (4, 5));

        let annotations = BookAnnotations::new(&entries, "GEN");
        let placed = PlacedLinks::new(&links, &annotations, &entries);
        assert_eq!(placed.links_of_words(&annotations.word_indexes("1", Some("2"))), [3]);
        let (texts, failed) = placed.full_texts(&links, &annotations, &entries);
        assert!(failed.is_empty());
        assert!(texts.iter().any(|(_, text)| text.contains(&format!("“{}{} \\f + ", start("b"), w("sent")))), "{texts:?}");
        assert!(texts.iter().any(|(_, text)| *text == format!("{}{}", start("a"), w("He"))), "{texts:?}"); // The link continues in the next line
        let new_lines: Vec<(&str, &str)> = entries.iter().enumerate().filter(|(_, entry)| !entry.is_end_marker())
            .map(|(index, entry)| (entry.marker(), texts.iter().find(|(i, _)| *i == index).map_or(entry.original_text(), |(_, text)| text))).collect();
        assert_eq!(WordLinks::from_lines(new_lines.into_iter()), links);
    }

    #[test]
    fn wrong_words_are_never_linked() {
        let mut lines = sample();
        let links = WordLinks::from_lines(lines.iter().map(|(marker, text)| (marker.as_str(), text.as_str())));
        lines[2].1 = lines[2].1.replace(&w("He"), &format!("{} {}", w("Then"), w("He"))); // All the others have moved
        assert_eq!(describe(&links, &process(&lines)), ["a=He", "b=sent+off+away", "c+d=Lord", "a=He+went"]);
        lines[2].1 = lines[2].1.replace(&w("sent"), &w("let"));
        assert_eq!(describe(&links, &process(&lines)), ["a=", "b=away", "c+d=Lord", "a=He+went"]); // The next links have to agree
        let nothing = process(&[("c", "1"), ("p", ""), ("v", "1 No words")].map(|(marker, text)| (marker.to_string(), text.to_string())));
        assert_eq!(describe(&links, &nothing), ["a=", "b=", "c+d=", "a="]);
    }
}
