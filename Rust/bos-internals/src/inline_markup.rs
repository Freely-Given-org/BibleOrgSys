// SPDX-License-Identifier: MPL-2.0
//! Remove USFM3 milestones, e.g., `\qt-s |who="Pilate"\*`, and attributes, e.g., the `|lang="ro"` in `\wl word|lang="ro"\wl*`,
//!     and custom markers, e.g., `\z1` or `\zuntr DOM\zuntr*` (but not the text inside them), from lines of Bible text.
//!
//! These are kept in the original and adjusted texts of an `InternalBibleEntry` (so that they can be exported again),
//!     but they're not part of the text that people read, so they're not in the clean text, and most exports need to remove them.

use std::borrow::Cow;
use std::sync::LazyLock;
use regex::Regex;

use crate::bos_markers::ExtraType;
use crate::entry::InternalBibleExtra;
use crate::entry_extras::InternalBibleExtraList;

/// The attributes and markers that shouldn't be removed
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Keep {
    /// The attributes of words, e.g., `\w grace|strong="G5485"\w*`, because some exports use the Strong's numbers
    pub words: bool,
    /// The targets of references, e.g., `\ref 6:8|MIC 6:8\ref*`
    pub references: bool,
    /// The targets of links, e.g., `\jmp Song 25|link-href="https://…"\jmp*`
    pub links: bool,
    /// Custom markers (which USFM reserves `\z…` for), e.g., `\zuntr DOM\zuntr*`, because some formats have a place for them
    pub custom_markers: bool,
}
impl Keep {
    pub const NOTHING: Self = Self { words: false, references: false, links: false, custom_markers: false };
    pub const WORDS: Self = Self { words: true, ..Self::NOTHING };
    pub const WORDS_AND_LINKS: Self = Self { links: true, ..Self::WORDS };
}

/// Find the (byte) start and end indexes of the parts of the text to remove.
///
/// Unless they're kept, also finds the markers around references, e.g., `\ref 6:8|MIC 6:8\ref*` just leaves `6:8`.
fn find_milestones_and_attributes(text: &str, keep: Keep) -> Vec<(usize, usize)> {
    // Any self-closed milestone, including unfoldingWord \ts\* and custom \z…\* ones
    static MILESTONE_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\[a-z][a-z0-9-]*\s*(?:\|[^\\]*)?\\\*").unwrap());
    static ATTRIBUTES_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"(\|[^\\|]*)(\\\+?([a-z][a-z0-9]*))\*").unwrap());

    let mut spans: Vec<(usize, usize)> = Vec::new();
    if text.contains(r"\*") {
        for m in MILESTONE_RE.find_iter(text) {
            let mut end = m.end();
            // Only keep one space if there's one both before and after the milestone(s)
            if m.start() == 0 || text[..m.start()].ends_with(' ') || spans.last().is_some_and(|span| span.1 == m.start()) {
                end = text.len() - text[end..].trim_start_matches(' ').len();
            }
            spans.push((m.start(), end));
        }
        if spans.last().is_some_and(|span| span.1 == text.len()) { // Also remove any spaces before milestone(s) at the end
            let mut n = spans.len() - 1;
            while n > 0 && spans[n-1].1 == spans[n].0 { n -= 1; }
            spans[n].0 = text[..spans[n].0].trim_end_matches(' ').len();
        }
    }
    if text.contains('|') {
        for caps in ATTRIBUTES_RE.captures_iter(text) {
            let attributes = caps.get(1).unwrap();
            let marker = &caps[3];
            if marker == "fig" || (keep.words && matches!(marker, "w" | "wg" | "wh" | "wa"))
            || (keep.references && matches!(marker, "ref" | "xt")) || (keep.links && marker == "jmp") { continue; }
            // Leave mismatched fields as they were
            if text[..attributes.start()].contains(&format!("{} ", &caps[2])) { spans.push((attributes.start(), attributes.end())); }
        }
    }
    if !keep.references && text.contains(r"ref ") {
        static REF_MARKER_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\\+?ref(?: |\*)").unwrap());
        spans.extend(REF_MARKER_RE.find_iter(text).map(|m| (m.start(), m.end())));
    }
    if !keep.custom_markers && (text.contains(r"\z") || text.contains(r"\+z")) {
        static CUSTOM_MARKER_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\\+?z[a-z0-9]*(?:-[a-z0-9]+)*[ *]?").unwrap());
        let custom_spans: Vec<(usize, usize)> = CUSTOM_MARKER_RE.find_iter(text).map(|m| (m.start(), m.end()))
            .filter(|custom| !spans.iter().any(|span| span.0 < custom.1 && custom.0 < span.1)) // Milestones have already been found
            .collect();
        spans.extend(custom_spans);
    }
    spans.sort_unstable();
    spans
}

fn remove_spans(text: &str, spans: &[(usize, usize)]) -> String {
    let mut result = String::with_capacity(text.len());
    let mut last_index = 0;
    for &(start, end) in spans {
        result.push_str(&text[last_index..start]);
        last_index = end;
    }
    result.push_str(&text[last_index..]);
    result
}

/// Remove milestones, attributes, and custom markers from the text.
///
/// Only one space is left if there's a space both before and after a milestone.
pub fn remove_milestones_and_attributes(text: &str, keep: Keep) -> Cow<'_, str> {
    let spans = find_milestones_and_attributes(text, keep);
    if spans.is_empty() { Cow::Borrowed(text) } else { Cow::Owned(remove_spans(text, &spans)) }
}

/// Replace any USFM optional line breaks, e.g., `Yosefu, //wanawe`, with a single space (but not the `//` in a URL).
///
/// (The same as `USFM_OPTIONAL_LINE_BREAK_RE` in InlineMarkup.py)
pub fn remove_optional_line_breaks(text: &str) -> Cow<'_, str> {
    static OPTIONAL_LINE_BREAK_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"(?:^|\s+)//\s*|([^:])//(?:\s+|$)").unwrap());
    if text.contains("//") { OPTIONAL_LINE_BREAK_RE.replace_all(text, "$1 ") } else { Cow::Borrowed(text) }
}

/// Just keep the text of references, e.g., `\ref 6:8|MIC 6:8\ref*` becomes `6:8`.
pub fn remove_reference_markers(text: &str) -> Cow<'_, str> {
    static REFERENCE_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\\+?ref ([^\\|]*)(?:\|[^\\]*)?\\\+?ref\*").unwrap());
    if text.contains("ref ") { REFERENCE_RE.replace_all(text, "$1") } else { Cow::Borrowed(text) }
}

/// Remove the category of a study note, e.g., `\cat People\cat*`.
pub fn remove_note_category(note: &str) -> Cow<'_, str> {
    static CATEGORY_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\\\+?cat [^\\]*\\\+?cat\*").unwrap());
    if note.contains("cat ") { CATEGORY_RE.replace_all(note, "") } else { Cow::Borrowed(note) }
}

/// Remove the category of a study note, e.g., `\cat People\cat*`, along with any milestones and attributes.
fn clean_note(note: &str, keep: Keep) -> Cow<'_, str> {
    match remove_note_category(note) {
        Cow::Borrowed(_) => remove_milestones_and_attributes(note, keep),
        Cow::Owned(note) => Cow::Owned(remove_milestones_and_attributes(&note, keep).into_owned()),
    }
}

/// Remove milestones, attributes, and custom markers from the adjusted text of a line and from inside its notes,
///     and adjust the indexes of the extras to suit.
/// Also removes the categories of study notes.
///
/// Returns None for the extras if they don't need to change.
pub fn remove_milestones_and_attributes_with_extras<'a>(text: &'a str, extras: &InternalBibleExtraList, keep: Keep)
            -> (Cow<'a, str>, Option<InternalBibleExtraList>) {
    let spans = find_milestones_and_attributes(text, keep);
    let is_note = |extra: &InternalBibleExtra| matches!(extra.extra_type(), ExtraType::Footnote | ExtraType::Endnote | ExtraType::CrossRef);

    let mut new_extras = None;
    if !extras.is_empty() && (!spans.is_empty() || extras.iter().any(|extra| is_note(extra) && (extra.note_text().contains(['|', '*']) || extra.note_text().contains(r"\z")))) {
        // The indexes of the extras count characters (not bytes)
        let char_spans: Vec<(usize, usize)> = spans.iter().map(|&(start, end)| (text[..start].chars().count(), text[..end].chars().count())).collect();
        new_extras = Some(InternalBibleExtraList::from_vec(extras.iter().map(|extra| {
            let index = extra.index();
            let removed: usize = char_spans.iter().filter(|span| span.0 < index).map(|&(start, end)| end.min(index) - start).sum();
            if is_note(extra) {
                InternalBibleExtra::new_unchecked(extra.extra_type(), index - removed,
                    clean_note(extra.note_text(), keep), clean_note(extra.clean_note_text(), keep))
            } else {
                InternalBibleExtra::new_unchecked(extra.extra_type(), index - removed, extra.note_text(), extra.clean_note_text())
            }
        }).collect()));
    }
    let new_text = if spans.is_empty() { Cow::Borrowed(text) } else { Cow::Owned(remove_spans(text, &spans)) };
    (new_text, new_extras)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_remove_milestones_and_attributes() {
        for (text, expected) in [
            (r#"He said, \qt-s |who="Jesus"\*“Come.”\qt-e\* Then"#, "He said, “Come.” Then"),
            (r#"One \ts-s\* two"#, "One two"),
            (r#"One \ts-s\*"#, "One"),
            (r#"One \list-e\*\vid|h="Mark" ref="MRK 4:26"\*"#, "One"),
            (r#"\vid|MRK 4:26\* One"#, "One"),
            (r#"The \ta color|a-uk="colour"\ta* and \add a \+wl jeg|lang="ro"\+wl*\add*."#, r#"The \ta color\ta* and \add a \+wl jeg\+wl*\add*."#),
            ("No markers | here*", "No markers | here*"),
            (r"See \ref 6:8|MIC 6:8\ref* and \rq \+ref 2:4|GEN 2:4\+ref*\rq*.", r"See 6:8 and \rq 2:4\rq*."),
            (r"Mismatched|attr\wl*", r"Mismatched|attr\wl*"),
        ] {
            assert_eq!(remove_milestones_and_attributes(text, Keep::NOTHING), expected);
        }
        let text = r#"\w grace|strong="G5485"\w*"#;
        assert_eq!(remove_milestones_and_attributes(text, Keep::WORDS), text);
        assert_eq!(remove_milestones_and_attributes(text, Keep::NOTHING), r"\w grace\w*");
    }

    #[test]
    fn test_remove_custom_markers() {
        let keep_custom = Keep { custom_markers: true, ..Keep::WORDS };
        for (text, expected) in [
            (r"made \zuntr DOM\zuntr* the=heavens and=\zuntr DOM\zuntr* the=earth", "made DOM the=heavens and=DOM the=earth"),
            (r"\z1 In the \z1hilite days\z1hilite*", "In the days"),
            (r"\add \+z2hilite battle\+z2hilite*\add*, next", r"\add battle\add*, next"),
            (r"\z1", ""),
            (r#"\zaln-s |x-strong="H1"\*\w In|strong="H1"\w*\zaln-e\*"#, r#"\w In|strong="H1"\w*"#),
        ] {
            assert_eq!(remove_milestones_and_attributes(text, Keep::WORDS), expected);
            if !text.contains("zaln") { assert_eq!(remove_milestones_and_attributes(text, keep_custom), text); }
        }

        // “ is three bytes in UTF-8
        let text = r"“\z1 In \zuntr DOM\zuntr* the";
        let extras = InternalBibleExtraList::from_vec(vec![
            InternalBibleExtra::new_unchecked(ExtraType::Footnote, text.chars().count() - 4, r"+ \ft Or \zuntr DOM\zuntr*.", "+ Or DOM."),
            InternalBibleExtra::new_unchecked(ExtraType::Footnote, text.chars().count(), r"+ \ft End", "+ End"),
        ]);
        let (new_text, new_extras) = remove_milestones_and_attributes_with_extras(text, &extras, Keep::WORDS);
        assert_eq!(new_text, "“In DOM the");
        assert_eq!(new_extras.unwrap().iter().map(|extra| (extra.index(), extra.note_text().to_string())).collect::<Vec<_>>(),
            [(7, r"+ \ft Or DOM.".to_string()), (11, r"+ \ft End".to_string())]);
    }

    #[test]
    fn test_extras_indexes_are_adjusted() {
        // “ is three bytes in UTF-8
        let text = r#"“He \qt-s |who="Jesus"\*said \wl amen|he\wl*, then\qt-e\*"#;
        let index_after = |s: &str| text[..text.find(s).unwrap() + s.len()].chars().count();
        let extras = InternalBibleExtraList::from_vec(vec![
            InternalBibleExtra::new_unchecked(ExtraType::Footnote, index_after("said"), r#"+ \ft Or \wl deus|lang="la"\wl*."#, r#"+ Or \wl deus|lang="la"\wl*."#),
            InternalBibleExtra::new_unchecked(ExtraType::CrossRef, index_after(", then"), r"- \xt Gen 1:1", "- Gen 1:1"),
            InternalBibleExtra::new_unchecked(ExtraType::Footnote, text.chars().count(), r"+ \ft End", "+ End"),
        ]);
        let (new_text, new_extras) = remove_milestones_and_attributes_with_extras(text, &extras, Keep::WORDS);
        let new_extras = new_extras.unwrap();
        assert_eq!(new_text, r"“He said \wl amen\wl*, then");
        let before = |n: usize| new_text.chars().take(new_extras.iter().nth(n).unwrap().index()).collect::<String>();
        assert_eq!(before(0), "“He said");
        assert_eq!(before(1), r"“He said \wl amen\wl*, then");
        assert_eq!(before(2), r"“He said \wl amen\wl*, then");
        assert_eq!(new_extras.iter().next().unwrap().note_text(), r"+ \ft Or \wl deus\wl*.");

        let study_note = InternalBibleExtraList::from_vec(vec![
            InternalBibleExtra::new_unchecked(ExtraType::Footnote, 1, r"- \cat People\cat*\fr 1.1 \ft See \ref 2:3|GEN 2:3\ref*.", "")]);
        let (_, new_extras) = remove_milestones_and_attributes_with_extras("A", &study_note, Keep::WORDS);
        assert_eq!(new_extras.unwrap()[0].note_text(), r"- \fr 1.1 \ft See 2:3.");
        let (_, new_extras) = remove_milestones_and_attributes_with_extras("A", &study_note, Keep { references: true, ..Keep::WORDS });
        assert_eq!(new_extras.unwrap()[0].note_text(), r"- \fr 1.1 \ft See \ref 2:3|GEN 2:3\ref*.");

        let (same_text, no_extras) = remove_milestones_and_attributes_with_extras("Plain", &InternalBibleExtraList::new(), Keep::WORDS);
        assert!(matches!(same_text, Cow::Borrowed("Plain")) && no_extras.is_none());
    }
}
