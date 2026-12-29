//! The parts of footnotes, endnotes, and cross-references, and the targets of references.
//!
//! An `InternalBibleExtra` only has the note as a single string, e.g., `+ \fr 1:1 \fk truth: \ft Or \fqa fact`.

use std::borrow::Cow;
use std::sync::LazyLock;
use compact_str::CompactString;
use regex::Regex;

use crate::annotations::{byte_index, place_in_clean_text};
use crate::bos_markers::ExtraType;
use crate::entry::InternalBibleExtra;
use crate::entry_lists::InternalBibleEntryList;
use crate::processing::{clean_text, NOTE_RE};

/// The book code, chapter, and verse (which is an empty string if it's a whole chapter)
pub type Place = (&'static str, CompactString, CompactString);

/// Understands USFM and USX targets like `MIC 6:8`, `MIC 6:8-9`, `MIC 6:8-7:1`, and `MIC 6`, and returns the first and last places
///     (which are often the same).
pub fn parse_target(target: &str) -> Option<(Place, Place)> {
    static TARGET_RE: LazyLock<Regex> = LazyLock::new(|| {
        Regex::new(r"^([1-6A-Z][A-Z][A-Z1-6]) (\d+)(?::(\d+[a-z]?))?(?:[-–](?:([1-6A-Z][A-Z][A-Z1-6]) )?(\d+[a-z]?)(?::(\d+[a-z]?))?)?$").unwrap()
    });
    static TWO_VERSES_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"^(.+:)(\d+), ?(\d+)$").unwrap());
    let mut target = Cow::Borrowed(target.trim());
    if let Some(caps) = TWO_VERSES_RE.captures(&target) { // `LUK 3:21,22` is the same as `LUK 3:21-22` (but we can't do that for `LUK 3:21,25`)
        let (first, second): (u16, u16) = (caps[2].parse().ok()?, caps[3].parse().ok()?);
        if second != first.checked_add(1)? { return None; }
        target = Cow::Owned(format!("{}{first}-{second}", &caps[1]));
    }
    let caps = TARGET_RE.captures(&target)?;
    let get = |index: usize| caps.get(index).map(|group| group.as_str());
    let bbb_of = |abbreviation: &str| bos_books_codes::usfm_abbrev_to_bos_book_code(abbreviation, false).ok();
    let (bbb, c, v) = (bbb_of(get(1)?)?, get(2)?, get(3).unwrap_or(""));
    let start: Place = (bbb, c.into(), v.into());
    let end: Place = match (get(5), get(6)) {
        (None, _) => start.clone(),
        (Some(last), None) if v.is_empty() || get(4).is_some() => (get(4).map_or(Some(bbb), bbb_of)?, last.into(), "".into()), // MIC 6-7
        (Some(last), None) => (bbb, c.into(), last.into()), // MIC 6:8-9
        (Some(end_c), Some(end_v)) => (get(4).map_or(Some(bbb), bbb_of)?, end_c.into(), end_v.into()),
    };
    Some((start, end))
}

/// A footnote, endnote, or cross-reference
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Note {
    pub entry_index: usize,
    /// The index of the note in the extras of the entry
    pub note_index: usize,
    /// `f`, `fe`, `x`, or for study notes `ef`, `efe`, `ex`
    pub marker: &'static str,
    /// e.g., `+`, `-`, or `a`
    pub caller: String,
    /// e.g., `People` from `\cat People\cat*`
    pub category: String,
    /// The verse that the note says it's about, e.g., `1:3`
    pub origin: String,
    /// The marker and the text of each part (except for the origin and the category)
    pub parts: Vec<(CompactString, String)>,
    /// All the parts together
    pub text: String,
}

pub fn is_note(extra: &InternalBibleExtra) -> bool { matches!(extra.extra_type(), ExtraType::Footnote | ExtraType::Endnote | ExtraType::CrossRef) }

/// Splits up the string from an extra
fn parse_note(marker: &'static str, note_text: &str) -> Note {
    static FIELD_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\(\+?)([a-z]+[0-9]*)(\*| |$)").unwrap());
    let (caller, contents) = match note_text.trim_start().split_once(char::is_whitespace) {
        Some((caller, rest)) if !caller.starts_with('\\') => (caller, rest),
        _ => ("", note_text),
    };
    let default_marker = if marker.ends_with('x') { "xt" } else { "ft" };
    let mut note = Note { entry_index: 0, note_index: 0, marker, caller: caller.into(), category: String::new(), origin: String::new(), parts: Vec::new(), text: String::new() };

    let mut finish = |part_marker: &str, raw: &str| {
        let mut text = clean_text(raw, ""); // Removes any character formatting, attributes, etc.
        if raw.starts_with(' ') && !text.starts_with(' ') { text.insert(0, ' '); }
        match part_marker {
            "cat" => note.category = text.trim().into(),
            "fr" | "xo" => note.origin = text.trim().into(),
            _ => {
                if !text.trim().is_empty() {
                    match note.parts.last_mut() {
                        Some((last_marker, last_text)) if last_marker == part_marker && !matches!(part_marker, "fp" | "fv") => last_text.push_str(&text),
                        _ => note.parts.push((part_marker.into(), text.clone())),
                    }
                }
                note.text.push_str(&text);
            }
        }
    };
    let (mut current, mut enclosing) = (default_marker, default_marker); // Text after a closed field belongs to the field before it
    let (mut raw, mut last) = (String::new(), 0);
    for caps in FIELD_RE.captures_iter(contents) {
        let (is_nested, name, ending) = (!caps[1].is_empty(), caps.get(2).unwrap().as_str(), &caps[3]);
        if is_nested || !(name == "cat" || usfm_markers::is_note_marker(name)) { continue; } // It's formatting
        let whole = caps.get(0).unwrap();
        raw.push_str(&contents[last..whole.start()]);
        last = whole.end();
        if ending == "*" && name != current { continue; } // It must have already been closed
        if ending == "*" && let Some(index) = raw.rfind('|') { raw.truncate(index); } // The target of a reference isn't part of the text
        finish(current, &raw);
        raw.clear();
        (current, enclosing) = if ending == "*" { (enclosing, default_marker) }
                               else { (name, if matches!(current, "fr" | "xo" | "cat") { default_marker } else { current }) };
    }
    raw.push_str(&contents[last..]);
    finish(current, &raw);
    for (_, text) in &mut note.parts { *text = text.split_whitespace().collect::<Vec<_>>().join(" "); }
    note.text = note.text.split_whitespace().collect::<Vec<_>>().join(" ");
    note
}

/// Returns the notes in these entries, in the order that they're in the text
pub fn notes(entries: &InternalBibleEntryList, first: usize, next: usize) -> Vec<Note> {
    let mut result = Vec::new();
    for (entry_index, entry) in entries.iter().enumerate().take(next).skip(first) {
        let Some(extras) = entry.extras() else { continue; };
        if entry.is_end_marker() { continue; }
        // Study notes are stored in the same way as other notes, so we need the original text to see what it was
        let mut fields = NOTE_RE.find_iter(entry.original_text());
        for (note_index, extra) in extras.iter().enumerate().filter(|(_, extra)| is_note(extra)) {
            let field = fields.next().map_or("", |field| field.as_str());
            let marker = match (extra.extra_type(), field.starts_with(r"\e")) {
                (ExtraType::Endnote, false) => "fe",
                (ExtraType::Endnote, true) => "efe",
                (ExtraType::CrossRef, false) => "x",
                (ExtraType::CrossRef, true) => "ex",
                (_, false) => "f",
                (_, true) => "ef",
            };
            result.push(Note { entry_index, note_index, ..parse_note(marker, extra.note_text()) });
        }
    }
    result
}

/// Returns the place where the note goes in the clean text of its entry (in characters)
pub fn position(entries: &InternalBibleEntryList, note: &Note) -> Option<usize> {
    let entry = entries.get(note.entry_index)?;
    let place = byte_index(entry.adjusted_text(), entry.extras()?.iter().nth(note.note_index)?.index());
    place_in_clean_text(entry, &[place..place])?.first().map(|(start, _)| *start)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn targets() {
        let parse = |target: &str| parse_target(target).map(|(start, end)| {
            let describe = |(bbb, c, v): Place| format!("{bbb}_{c}:{v}");
            if start == end { describe(start) } else { format!("{} {}", describe(start.clone()), describe(end)) }
        });
        for (target, expected) in [("MIC 6:8", "MIC_6:8"), ("1CO 6:8-9", "CO1_6:8 CO1_6:9"), ("MIC 6:8-7:1", "MIC_6:8 MIC_7:1"), ("MIC 6", "MIC_6:"),
                                   ("MIC 6-7", "MIC_6: MIC_7:"), ("MIC 6:8-NAM 1:2", "MIC_6:8 NAH_1:2"), ("MIC 6:8b", "MIC_6:8b"), ("MIC 6:8,9", "MIC_6:8 MIC_6:9")] {
            assert_eq!(parse(target).as_deref(), Some(expected), "{target}");
        }
        for target in ["", "https://x.org", "XXX 1:1", "MIC", "MIC 6:8,11", "MIC 6:8-9,10", "prj:RVR60 GEN 1:1"] { assert_eq!(parse(target), None, "{target}"); }
    }

    fn describe(marker: &'static str, note_text: &str) -> String {
        let note = parse_note(marker, note_text);
        let parts: Vec<String> = note.parts.iter().map(|(marker, text)| format!("{marker}={text}")).collect();
        format!("{}|{}|{}|{}|{}", note.caller, note.category, note.origin, parts.join("|"), note.text)
    }

    #[test]
    fn note_parts() {
        assert_eq!(describe("f", r"+ \fr 1:1 \fk truth: \ft See \ref Mic 6:8|MIC 6:8\ref* or \fqa \+it fact\+it*\fqa*. End"),
            "+||1:1|fk=truth:|ft=See Mic 6:8 or|fqa=fact|ft=. End|truth: See Mic 6:8 or fact. End");
        assert_eq!(describe("ef", r"- \cat People\cat*\fr 1:2 \fq go: \ft Study \fv 3\fv* it \fp Next \fp para."),
            "-|People|1:2|fq=go:|ft=Study|fv=3|ft=it|fp=Next|fp=para.|go: Study 3 it Next para.");
        assert_eq!(describe("x", r"a \xo 1:1 \xt Exo 3:4; \xt Lev 5:6|LEV 5:6\xt*."), "a||1:1|xt=Exo 3:4; Lev 5:6.|Exo 3:4; Lev 5:6.");
        assert_eq!(describe("f", "* Simple"), "*|||ft=Simple|Simple");
        assert_eq!(describe("f", r"\ft No caller"), "|||ft=No caller|No caller");
    }
}
