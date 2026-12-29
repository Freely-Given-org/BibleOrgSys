//! Published verse numbers (`\vp`) for exports that show the text for people to read.

use std::borrow::Cow;
use std::sync::LazyLock;
use regex::Regex;
use crate::bos_markers::ExtraType;
use crate::entry::{InternalBibleEntry, InternalBibleExtra};
use crate::entry_extras::InternalBibleExtraList;
use crate::entry_lists::InternalBibleEntryList;

static PUBLISHED_NUMBER_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\(\+?)vp ([^\\]*)\\\+?vp\*( ?)").unwrap());
static ALTERNATE_NUMBER_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\\+?va [^\\]*\\\+?va\*").unwrap());
static MARKER_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\(?:t[hc][rc]?[0-9]+-[0-9]+|\+?[a-z0-9]+)(?:\*| )?").unwrap());

/// Given the index of a `c` entry, returns the published chapter number (from `\cp`) if there is one.
pub fn published_chapter_number(entries: &InternalBibleEntryList, chapter_index: usize) -> Option<&str> {
    entries.iter().skip(chapter_index + 1)
        .find(|entry| entry.marker() != "c~") // There can be an alternate chapter number in between
        .filter(|entry| entry.marker() == "cp")
        .map(|entry| entry.clean_text().trim())
        .filter(|number| !number.is_empty())
}

/// Checks for text that people can read, i.e., not just spaces, markers, or an alternate verse number.
fn has_readable_text(text: &str) -> bool {
    !MARKER_RE.replace_all(&ALTERNATE_NUMBER_RE.replace_all(text, ""), "").trim().is_empty()
}

/// Returns the entries with the published verse numbers ready to be shown:
///   - a number at the start of a verse goes into a `vp#` entry before the `v` entry, because it's printed instead of the verse number
///   - any other number (e.g., where a verse contains the text of several published verses) becomes a `\va` field,
///         because exports show those in the text (in brackets).
///
/// The `v` entry isn't changed, so it still has the verse number that's used for links.
///
/// This is only for exports that people read. Other exports need the `vp` extras as they are.
pub fn with_published_verse_numbers(entries: &InternalBibleEntryList) -> Cow<'_, InternalBibleEntryList> {
    let has_published_number = |entry: &InternalBibleEntry| entry.extras().is_some_and(|extras| extras.iter().any(|extra| extra.extra_type() == ExtraType::VersePublished));
    if !entries.iter().any(has_published_number) { return Cow::Borrowed(entries); }

    let mut new_entries: Vec<InternalBibleEntry> = Vec::with_capacity(entries.len() + 16);
    let mut verse_position: Option<usize> = None; // Where the v entry is, if we haven't had any of its text yet
    for entry in entries.iter() {
        match entry.marker() {
            "v" => verse_position = Some(new_entries.len()),
            "c" | "¬v" => verse_position = None,
            _ => {}
        }
        let is_verse_text = matches!(entry.marker(), "v~" | "p~" | "tr");
        if has_published_number(entry) {
            let (new_entry, published_number) = separate_published_number(entry, is_verse_text && verse_position.is_some());
            if let (Some(number), Some(position)) = (published_number, verse_position.take()) {
                new_entries.insert(position, InternalBibleEntry::new_unchecked("vp#", "vp", &number, &number, None, &number));
            }
            new_entries.push(new_entry);
        } else {
            new_entries.push(entry.clone());
        }
        if is_verse_text && has_readable_text(entry.adjusted_text()) { verse_position = None; }
    }
    Cow::Owned(InternalBibleEntryList::from_vec(new_entries))
}

/// Takes the published number from the start of the text (if it's wanted and there is one) and puts any others into the text.
fn separate_published_number(entry: &InternalBibleEntry, want_first: bool) -> (InternalBibleEntry, Option<String>) {
    let old_text: Vec<char> = entry.adjusted_text().chars().collect();
    let mut new_text: Vec<char> = Vec::with_capacity(old_text.len());
    let mut new_extras = InternalBibleExtraList::new();
    let mut published_number = None;
    let mut taken_index = None; // Which of the numbers it was
    let mut number_count = 0;
    let mut last_index = 0;
    for extra in entry.extras().into_iter().flat_map(|extras| extras.iter()) {
        let index = extra.index().clamp(last_index, old_text.len());
        new_text.extend(&old_text[last_index..index]);
        last_index = index;
        if extra.extra_type() != ExtraType::VersePublished {
            new_extras.push(InternalBibleExtra::new_unchecked(extra.extra_type(), new_text.len(), extra.note_text(), extra.clean_note_text()));
            continue;
        }
        let number = MARKER_RE.replace_all(extra.note_text(), "").trim().to_string();
        let is_first = want_first && published_number.is_none() && !number.is_empty() && !has_readable_text(&old_text[..index].iter().collect::<String>());
        if is_first {
            taken_index = Some(number_count);
            published_number = Some(number);
        } else if !number.is_empty() {
            new_text.extend(format!("\\va {}\\va*", number.trim_matches(['(', ')'])).chars());
        }
        if is_first && new_text.last().is_none_or(|ch| *ch == ' ') && old_text.get(last_index) == Some(&' ') {
            last_index += 1; // Don't leave a double space
        }
        number_count += 1;
    }
    new_text.extend(&old_text[last_index..]);

    // Some exports use the original text
    let mut count = 0;
    let original_text = PUBLISHED_NUMBER_RE.replace_all(entry.original_text(), |captures: &regex::Captures| {
        count += 1;
        let number = captures[2].trim().trim_matches(['(', ')']);
        if taken_index == Some(count - 1) || number.is_empty() { String::new() }
        else { format!("\\{plus}va {number}\\{plus}va*{}", &captures[3], plus = &captures[1]) }
    });
    let new_entry = InternalBibleEntry::new_unchecked(entry.marker(), entry.original_marker(), &original_text, new_text.into_iter().collect::<String>(), Some(new_extras), entry.clean_text()); // (An empty list, as for other verse text)
    (new_entry, published_number)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::processing::{ProcessLinesOptions, line_fix_and_move_extras_out};

    fn show(lines: &[(&str, &str)]) -> Vec<(String, String, String)> {
        let entries = lines.iter().map(|(marker, text)| {
            let (adjusted, clean, extras) = line_fix_and_move_extras_out(text, "1", "1", "MAT", marker, &ProcessLinesOptions::default(), &mut Vec::new());
            InternalBibleEntry::new_unchecked(marker, marker, text, adjusted, (!extras.is_empty()).then_some(extras), clean)
        }).collect();
        let list = InternalBibleEntryList::from_vec(entries);
        with_published_verse_numbers(&list).iter().map(|entry| (entry.marker().to_string(), entry.adjusted_text().to_string(), entry.original_text().to_string())).collect()
    }

    fn expect(lines: &[(&str, &str)], expected: &[(&str, &str, &str)]) {
        let expected: Vec<_> = expected.iter().map(|(a, b, c)| (a.to_string(), b.to_string(), c.to_string())).collect();
        assert_eq!(show(lines), expected);
    }

    #[test]
    fn number_at_the_start_of_the_verse_is_moved() {
        expect(&[("v", "1"), ("v~", r"\vp 1b\vp* Alpha.")], &[("vp#", "1b", "1b"), ("v", "1", "1"), ("v~", "Alpha.", "Alpha.")]);
        // After an empty paragraph line, a note, or an alternate number
        expect(&[("v", "3"), ("q1", ""), ("v~", r"\vp 3c\vp* Delta.")], &[("vp#", "3c", "3c"), ("v", "3", "3"), ("q1", "", ""), ("v~", "Delta.", "Delta.")]);
        expect(&[("v", "4"), ("v~", r"\va 64\va* \vp 4d\vp* Epsilon.")], &[("vp#", "4d", "4d"), ("v", "4", "4"), ("v~", r"\va 64\va* Epsilon.", r"\va 64\va* Epsilon.")]);
        let lines = show(&[("v", "5"), ("v~", r"\f + \ft Note.\f*\vp 5f\vp* Eta.")]);
        assert_eq!((lines[0].1.as_str(), lines[2].1.as_str()), ("5f", "Eta."));
    }

    #[test]
    fn other_numbers_stay_in_the_text() {
        expect(&[("v", "2"), ("v~", r"Beta \vp 37)\vp* gamma.")], &[("v", "2", "2"), ("v~", r"Beta \va 37\va* gamma.", r"Beta \va 37\va* gamma.")]);
        expect(&[("v", "4"), ("v~", "Epsilon."), ("p", ""), ("v~", r"\vp 5\vp* Zeta.")], &[("v", "4", "4"), ("v~", "Epsilon.", "Epsilon."), ("p", "", ""), ("v~", r"\va 5\va* Zeta.", r"\va 5\va* Zeta.")]);
    }

    #[test]
    fn indexes_of_notes_still_fit() {
        let (adjusted, clean, extras) = line_fix_and_move_extras_out(r"\vp 1b\vp* Alp\f + \ft N\f*ha \vp 2\vp* be\f + \ft M\f*ta", "1", "1", "MAT", "v~", &ProcessLinesOptions::default(), &mut Vec::new());
        let list = InternalBibleEntryList::from_vec(vec![InternalBibleEntry::simple("v", "1"), InternalBibleEntry::new_unchecked("v~", "v", "x", adjusted, Some(extras), clean)]);
        let new_list = with_published_verse_numbers(&list);
        let entry = new_list.iter().last().unwrap();
        let indexes: Vec<usize> = entry.extras().unwrap().iter().map(|extra| extra.index()).collect();
        assert_eq!((entry.adjusted_text(), indexes), (r"Alpha \va 2\va* beta", vec![3, 18]));
    }

    #[test]
    fn entries_without_published_numbers_are_not_copied() {
        let list = InternalBibleEntryList::from_vec(vec![InternalBibleEntry::simple("v", "1")]);
        assert!(matches!(with_published_verse_numbers(&list), Cow::Borrowed(_)));
    }
}
