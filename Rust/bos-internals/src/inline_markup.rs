// SPDX-License-Identifier: MPL-2.0
//! Remove USFM3 milestones, e.g., `\qt-s |who="Pilate"\*`, and attributes, e.g., the `|lang="ro"` in `\wl word|lang="ro"\wl*`
//!     from lines of Bible text.
//!
//! These are kept in the original and adjusted texts of an `InternalBibleEntry` (so that they can be exported again),
//!     but they're not part of the text that people read, so they're not in the clean text, and most exports need to remove them.

use std::borrow::Cow;
use std::sync::LazyLock;
use regex::Regex;

use crate::bos_markers::ExtraType;
use crate::entry::InternalBibleExtra;
use crate::entry_extras::InternalBibleExtraList;

/// Find the (byte) start and end indexes of the parts of the text to remove.
fn find_milestones_and_attributes(text: &str, keep_word_attributes: bool) -> Vec<(usize, usize)> {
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
            if marker == "fig" || (keep_word_attributes && matches!(marker, "w" | "wg" | "wh" | "wa")) { continue; }
            // Leave mismatched fields as they were
            if text[..attributes.start()].contains(&format!("{} ", &caps[2])) { spans.push((attributes.start(), attributes.end())); }
        }
        spans.sort_unstable();
    }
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

/// Remove milestones and attributes from the text.
///
/// Only one space is left if there's a space both before and after a milestone.
/// The attributes of word fields (e.g., `\w grace|strong="G5485"\w*`) can be kept, because some exports use the Strong's numbers.
pub fn remove_milestones_and_attributes(text: &str, keep_word_attributes: bool) -> Cow<'_, str> {
    let spans = find_milestones_and_attributes(text, keep_word_attributes);
    if spans.is_empty() { Cow::Borrowed(text) } else { Cow::Owned(remove_spans(text, &spans)) }
}

/// Remove milestones and attributes (except those of word fields) from the adjusted text of a line and from inside its notes,
///     and adjust the indexes of the extras to suit.
///
/// Returns None for the extras if they don't need to change.
pub fn remove_milestones_and_attributes_with_extras<'a>(text: &'a str, extras: &InternalBibleExtraList)
            -> (Cow<'a, str>, Option<InternalBibleExtraList>) {
    let spans = find_milestones_and_attributes(text, true);
    let is_note = |extra: &InternalBibleExtra| matches!(extra.extra_type(), ExtraType::Footnote | ExtraType::Endnote | ExtraType::CrossRef);

    let mut new_extras = None;
    if !extras.is_empty() && (!spans.is_empty() || extras.iter().any(|extra| is_note(extra) && extra.note_text().contains(['|', '*']))) {
        // The indexes of the extras count characters (not bytes)
        let char_spans: Vec<(usize, usize)> = spans.iter().map(|&(start, end)| (text[..start].chars().count(), text[..end].chars().count())).collect();
        new_extras = Some(InternalBibleExtraList::from_vec(extras.iter().map(|extra| {
            let index = extra.index();
            let removed: usize = char_spans.iter().filter(|span| span.0 < index).map(|&(start, end)| end.min(index) - start).sum();
            if is_note(extra) {
                InternalBibleExtra::new_unchecked(extra.extra_type(), index - removed,
                    remove_milestones_and_attributes(extra.note_text(), true), remove_milestones_and_attributes(extra.clean_note_text(), true))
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
            (r"Mismatched|attr\wl*", r"Mismatched|attr\wl*"),
        ] {
            assert_eq!(remove_milestones_and_attributes(text, false), expected);
        }
        let text = r#"\w grace|strong="G5485"\w*"#;
        assert_eq!(remove_milestones_and_attributes(text, true), text);
        assert_eq!(remove_milestones_and_attributes(text, false), r"\w grace\w*");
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
        let (new_text, new_extras) = remove_milestones_and_attributes_with_extras(text, &extras);
        let new_extras = new_extras.unwrap();
        assert_eq!(new_text, r"“He said \wl amen\wl*, then");
        let before = |n: usize| new_text.chars().take(new_extras.iter().nth(n).unwrap().index()).collect::<String>();
        assert_eq!(before(0), "“He said");
        assert_eq!(before(1), r"“He said \wl amen\wl*, then");
        assert_eq!(before(2), r"“He said \wl amen\wl*, then");
        assert_eq!(new_extras.iter().next().unwrap().note_text(), r"+ \ft Or \wl deus\wl*.");

        let (same_text, no_extras) = remove_milestones_and_attributes_with_extras("Plain", &InternalBibleExtraList::new());
        assert!(matches!(same_text, Cow::Borrowed("Plain")) && no_extras.is_none());
    }
}
