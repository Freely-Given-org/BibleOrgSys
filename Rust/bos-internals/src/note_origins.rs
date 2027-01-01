//! Checking of footnote (`\fr`) and cross-reference (`\xo`) origin references.
//!
//! In USFM (and the formats derived from it: Paratext, USX, USFX, ESFM) the
//! origin field of a note records the chapter:verse that the note belongs to,
//! e.g., `\f + \fr 3:16 \ft ...\f*` or `\x - \xo 3:16: \xt ...\x*`.
//! As these fields are typed in by hand, they can get out of step with the
//! actual position of the note (e.g., after text has been moved or verses
//! renumbered). This module compares each origin field with the location of
//! the note in the processed lines.
//!
//! Matching is done by *overlap* of two chapter:verse spans, so that ranges
//! work in both directions:
//! - a note in a verse bridge `\v 4-5` may say `\fr 1:5` (or `1:4`, or `1:4-5`),
//! - a note in verse 5 may say `\fr 1:4-6` (a range spanning the note's verse),
//! - cross-chapter origins like `\fr 1:31-2:1` are also handled.
//!
//! Notes in non-verse lines (e.g., section headings or Psalm titles) are
//! allowed to refer to either the current verse or the following one,
//! because a heading precedes the verse that it introduces.
//!
//! Notes in the book introduction (before the first `\c`) are not checked.

use crate::bos_markers::ExtraType;
use crate::entry_lists::InternalBibleEntryList;

/// A chapter:verse position as (chapter, verse) for ordering comparisons.
type CVPos = (u32, u32);

/// What kind of problem was found with a note origin field.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum NoteOriginIssueKind {
    /// The origin reference was parsed but doesn't match the note's location.
    Mismatch,
    /// The origin field couldn't be parsed as a reference.
    Unparseable,
    /// The origin reference doesn't match the note's location, but the note
    /// text itself starts with a range that begins at the origin and covers the
    /// note's location, e.g., `\fr 10.6 \ft 10:6-8 Deut 30:12,14` placed at the
    /// end of verse 8. The origin should really give the whole range.
    RangeInNoteText,
    /// The origin uses an unusual character for a range, e.g., `\fr 25.1―25.2`
    /// with U+2015 horizontal bar. It's accepted, but an en dash (or hyphen) is preferred.
    /// (This is reported as well as any other issue with the same origin.)
    UnusualRangeSeparator,
}

/// Characters that we accept as range separators but which aren't usual in references.
pub const UNUSUAL_RANGE_SEPARATORS: [char; 2] = ['―', '−']; // U+2015 horizontal bar, U+2212 minus sign

/// A single problem found with a note origin field.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NoteOriginIssue {
    pub kind: NoteOriginIssueKind,
    /// `"fr"` or `"xo"`
    pub origin_marker: &'static str,
    /// The chapter number string where the note was found.
    pub chapter: String,
    /// The verse number string (possibly a range like `4-5`) where the note was found.
    pub verse: String,
    /// The source marker of the line containing the note (e.g., `v`, `s1`, `d`).
    pub line_marker: String,
    /// The (trimmed) contents of the origin field.
    pub origin: String,
    /// The full note text (for context in error messages).
    pub note_text: String,
}

/// Parsed contents of an origin field.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum OriginRef {
    /// A number without any chapter:verse separator, e.g., `\xo 5` (common in
    /// one-chapter books). It's ambiguous so it may be a verse in the current
    /// chapter, or else a chapter number.
    Bare(u32),
    /// An inclusive span of chapter:verse positions.
    Span(CVPos, CVPos),
}

/// Convert a single Unicode decimal digit to its value.
///
/// Handles ASCII and the common script-specific digit blocks, since some
/// translation projects use native digits in verse numbers and note origins.
fn digit_value(c: char) -> Option<u32> {
    if let Some(d) = c.to_digit(10) {
        return Some(d);
    }
    // Zero code points of contiguous 0-9 decimal digit blocks
    const ZEROS: [u32; 18] = [
        0x0660, 0x06F0, 0x0966, 0x09E6, 0x0A66, 0x0AE6, 0x0B66, 0x0BE6, 0x0C66, 0x0CE6, 0x0D66,
        0x0E50, 0x0ED0, 0x0F20, 0x1040, 0x17E0, 0x1810, 0xFF10,
    ];
    let cp = c as u32;
    ZEROS.iter().find(|&&z| cp >= z && cp <= z + 9).map(|&z| cp - z)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Token {
    Num(u32),
    /// `:` or `.` between chapter and verse
    ChapSep,
    /// hyphen or dashes
    RangeSep,
    /// `,` or `;` (or the Chinese or Arabic equivalents) between list items
    ListSep,
    /// Anything else -- parsing stops here
    Other,
}

/// Split a reference string into tokens.
///
/// Whitespace is skipped. A single lowercase letter directly after a number
/// (verse part suffix like `17a`) is skipped too.
fn tokenize(s: &str) -> Vec<Token> {
    let mut tokens = Vec::new();
    let mut chars = s.chars().peekable();
    while let Some(c) = chars.next() {
        if let Some(d) = digit_value(c) {
            let mut n = d;
            while let Some(&nc) = chars.peek() {
                match digit_value(nc) {
                    Some(nd) => {
                        n = n.saturating_mul(10).saturating_add(nd);
                        chars.next();
                    }
                    None => break,
                }
            }
            tokens.push(Token::Num(n));
            // Skip a single verse-part suffix letter like the 'a' in 17a
            if let Some(&nc) = chars.peek()
                && nc.is_ascii_lowercase()
            {
                let mut lookahead = chars.clone();
                lookahead.next();
                if lookahead.peek().is_none_or(|ac| !ac.is_alphabetic()) {
                    chars.next();
                }
            }
            continue;
        }
        let token = match c {
            ':' | '.' | '：' => Token::ChapSep, // Includes the full-width colon
            '-' | '‐' | '‑' | '‒' | '–' | '—' | '―' | '−' => Token::RangeSep, // See also UNUSUAL_RANGE_SEPARATORS
            ',' | ';' | '、' | '，' | '；' | '،' | '؛' => Token::ListSep, // Includes Chinese and Arabic punctuation
            _ if c.is_whitespace() => continue,
            _ => Token::Other,
        };
        tokens.push(token);
        if token == Token::Other {
            break;
        }
    }
    tokens
}

/// Parse a reference such as `3:16`, `3.16`, `3:16-18`, `3:16,18`, `1:31-2:1`,
/// `3:16a`, `3:16:` or a bare number `5`.
fn parse_reference(s: &str) -> Option<OriginRef> {
    let tokens = tokenize(s);
    let mut i = 0;

    // Parse a "num" or "num sep num" at position i; returns (Some(chapter), verse) or (None, num)
    let parse_item = |i: &mut usize| -> Option<(Option<u32>, u32)> {
        let Token::Num(first) = *tokens.get(*i)? else { return None };
        *i += 1;
        if tokens.get(*i) == Some(&Token::ChapSep)
            && let Some(&Token::Num(second)) = tokens.get(*i + 1)
        {
            *i += 2;
            return Some((Some(first), second));
        }
        Some((None, first))
    };

    let (first_chapter, first_num) = parse_item(&mut i)?;
    let Some(mut chapter) = first_chapter else {
        // No chapter separator at the start: a bare number (but allow e.g. `5-7` or `5,7`)
        // We only keep the first number as the matching is lenient anyway
        return Some(OriginRef::Bare(first_num));
    };
    let start = (chapter, first_num);
    let mut min = start;
    let mut max = start;

    // Now absorb any ranges and list items
    while let Some(Token::RangeSep | Token::ListSep) = tokens.get(i) {
        i += 1;
        let Some((c, v)) = parse_item(&mut i) else { break };
        if let Some(c) = c {
            chapter = c;
        }
        let pos = (chapter, v);
        min = min.min(pos);
        max = max.max(pos);
    }
    Some(OriginRef::Span(min, max))
}

/// Parse a verse number field like `5`, `5a`, `4-5` or `4,5` into an inclusive range.
fn parse_verse_field(s: &str) -> Option<(u32, u32)> {
    let tokens = tokenize(s);
    let Some(&Token::Num(first)) = tokens.first() else { return None };
    let (mut lo, mut hi) = (first, first);
    let mut i = 1;
    while let (Some(Token::RangeSep | Token::ListSep), Some(&Token::Num(n))) =
        (tokens.get(i), tokens.get(i + 1))
    {
        lo = lo.min(n);
        hi = hi.max(n);
        i += 2;
    }
    Some((lo, hi))
}

/// Extract the contents of the given origin marker (e.g., `fr`) from the note text.
///
/// Returns the text after `\fr ` up to the next backslash (trimmed),
/// or `None` if the marker isn't present.
#[cfg(test)]
fn extract_origin<'a>(note_text: &'a str, marker: &str) -> Option<&'a str> {
    extract_origin_and_rest(note_text, marker).map(|(origin, _)| origin)
}

/// Like [`extract_origin`], but also returns the note text that follows the
/// origin field, with the next marker (e.g., `\ft `) skipped.
fn extract_origin_and_rest<'a>(note_text: &'a str, marker: &str) -> Option<(&'a str, &'a str)> {
    let needle = format!("\\{marker}");
    let mut search_from = 0;
    while let Some(found) = note_text[search_from..].find(&needle) {
        let after = search_from + found + needle.len();
        // Make sure it's the whole marker (e.g., `\fr` not `\frx`)
        match note_text[after..].chars().next() {
            Some(c) if c.is_whitespace() => {
                let rest = &note_text[after..];
                let end = rest.find('\\').unwrap_or(rest.len());
                let mut following = &rest[end..];
                // Skip the following marker (and any closing \fr*), e.g., `\fr* \ft `
                while let Some(stripped) = following.strip_prefix('\\') {
                    let marker_end = stripped
                        .find(|c: char| c.is_whitespace())
                        .unwrap_or(stripped.len());
                    let skipped_marker = &stripped[..marker_end];
                    following = stripped[marker_end..].trim_start();
                    if !skipped_marker.ends_with('*') {
                        break;
                    }
                }
                return Some((rest[..end].trim(), following));
            }
            None => return Some(("", "")),
            _ => search_from = after,
        }
    }
    None
}

/// Does the origin reference fit the note location?
///
/// `loc_start` and `loc_end` are the inclusive verse span of the note's location
/// (within `chapter`).
fn origin_matches(origin: OriginRef, chapter: u32, loc_start: u32, loc_end: u32) -> bool {
    match origin {
        // Could be a verse number in this chapter, or else a chapter number
        OriginRef::Bare(n) => (loc_start..=loc_end).contains(&n) || n == chapter,
        // Spans overlap
        OriginRef::Span(start, end) => start <= (chapter, loc_end) && (chapter, loc_start) <= end,
    }
}

/// Does the note text start with a reference range which begins at the same
/// place as the origin and covers the note's location?
///
/// This handles notes placed at the end of a passage, e.g., `\fr 10.6 \ft 10:6-8 ...`
/// in verse 8. Requiring the same start as the origin avoids mistaking an
/// ordinary target reference (e.g., in `\xt`) for the note's scope.
fn note_text_range_covers(
    origin: OriginRef,
    following_text: &str,
    chapter: u32,
    loc_start: u32,
    loc_end: u32,
) -> bool {
    let OriginRef::Span(origin_start, _) = origin else { return false };
    match parse_reference(following_text) {
        Some(text_ref @ OriginRef::Span(text_start, _)) => {
            text_start == origin_start && origin_matches(text_ref, chapter, loc_start, loc_end)
        }
        _ => false,
    }
}

/// Check the `\fr` and `\xo` origin fields of all notes in a processed book
/// against the actual chapter:verse location of each note.
///
/// Returns a list of issues (empty if all is well).
pub fn check_note_origins(entries: &InternalBibleEntryList) -> Vec<NoteOriginIssue> {
    let mut issues = Vec::new();
    let mut chapter_str = String::from("-1");
    let mut verse_str = String::from("0");

    for entry in entries.iter() {
        let marker = entry.marker();
        match marker {
            "c" => {
                chapter_str = entry
                    .adjusted_text()
                    .split_whitespace()
                    .next()
                    .unwrap_or_default()
                    .to_string();
                verse_str = String::from("0");
                continue;
            }
            "v" => {
                verse_str = entry
                    .adjusted_text()
                    .split_whitespace()
                    .next()
                    .unwrap_or_default()
                    .to_string();
                continue;
            }
            _ => {}
        }

        let Some(extras) = entry.extras() else { continue };
        if extras.is_empty() || chapter_str == "-1" {
            continue; // We don't check notes in the book introduction
        }
        let (Some(chapter), Some((verse_start, verse_end))) =
            (parse_verse_field(&chapter_str).map(|(c, _)| c), parse_verse_field(&verse_str))
        else {
            continue; // Can't check if we don't know where we are
        };
        // Headings, Psalm titles, etc. can belong to the following verse
        let loc_end = if marker == "v~" { verse_end } else { verse_end + 1 };

        for extra in extras.iter() {
            let origin_marker = match extra.extra_type() {
                ExtraType::Footnote | ExtraType::Endnote => "fr",
                ExtraType::CrossRef => "xo",
                _ => continue,
            };
            let note_text = extra.note_text();
            let Some((origin, following_text)) = extract_origin_and_rest(note_text, origin_marker)
            else {
                continue;
            };

            if origin.contains(UNUSUAL_RANGE_SEPARATORS) {
                issues.push(NoteOriginIssue {
                    kind: NoteOriginIssueKind::UnusualRangeSeparator,
                    origin_marker,
                    chapter: chapter_str.clone(),
                    verse: verse_str.clone(),
                    line_marker: entry.original_marker().to_string(),
                    origin: origin.to_string(),
                    note_text: note_text.to_string(),
                });
            }

            // Allow for a leading book abbreviation, e.g., `\xo Gen 1:1`
            let parsed = parse_reference(origin).or_else(|| {
                origin.split_once(char::is_whitespace).and_then(|(_, rest)| parse_reference(rest))
            });
            let kind = match parsed {
                None => NoteOriginIssueKind::Unparseable,
                Some(origin_ref) if !origin_matches(origin_ref, chapter, verse_start, loc_end) => {
                    if note_text_range_covers(origin_ref, following_text, chapter, verse_start, loc_end) {
                        NoteOriginIssueKind::RangeInNoteText
                    } else {
                        NoteOriginIssueKind::Mismatch
                    }
                }
                Some(_) => continue, // All good
            };
            issues.push(NoteOriginIssue {
                kind,
                origin_marker,
                chapter: chapter_str.clone(),
                verse: verse_str.clone(),
                line_marker: entry.original_marker().to_string(),
                origin: origin.to_string(),
                note_text: note_text.to_string(),
            });
        }
    }
    issues
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::processing::{ProcessLinesOptions, process_lines};

    fn raw(lines: &[(&str, &str)]) -> Vec<(String, String)> {
        lines.iter().map(|(m, t)| (m.to_string(), t.to_string())).collect()
    }

    fn check(lines: &[(&str, &str)]) -> Vec<NoteOriginIssue> {
        let entries = process_lines(raw(lines), "GEN", "TEST", &ProcessLinesOptions::default());
        check_note_origins(&entries)
    }

    #[test]
    fn test_parse_reference() {
        use OriginRef::*;
        assert_eq!(parse_reference("3:16"), Some(Span((3, 16), (3, 16))));
        assert_eq!(parse_reference("3.16"), Some(Span((3, 16), (3, 16))));
        assert_eq!(parse_reference("3:16:"), Some(Span((3, 16), (3, 16))));
        assert_eq!(parse_reference("3:16a"), Some(Span((3, 16), (3, 16))));
        assert_eq!(parse_reference("3:16-18"), Some(Span((3, 16), (3, 18))));
        assert_eq!(parse_reference("3:16–18"), Some(Span((3, 16), (3, 18))));
        assert_eq!(parse_reference("25.1―25.2"), Some(Span((25, 1), (25, 2)))); // U+2015 horizontal bar
        assert_eq!(parse_reference("3:16b-18a"), Some(Span((3, 16), (3, 18))));
        assert_eq!(parse_reference("3:16, 18"), Some(Span((3, 16), (3, 18))));
        for origin in ["8:32、33", "8：32，33", "8:32；33", "٨:٣٢، ٣٣", "8:32؛ 33"] {
            assert_eq!(parse_reference(origin), Some(Span((8, 32), (8, 33))), "{origin}"); // Chinese and Arabic punctuation
        }
        assert_eq!(parse_reference("1:31-2:1"), Some(Span((1, 31), (2, 1))));
        assert_eq!(parse_reference("5"), Some(Bare(5)));
        assert_eq!(parse_reference("150:?"), Some(Bare(150)));
        assert_eq!(parse_reference("३:१६"), Some(Span((3, 16), (3, 16))));
        assert_eq!(parse_reference(""), None);
        assert_eq!(parse_reference("title"), None);
    }

    #[test]
    fn test_parse_verse_field() {
        assert_eq!(parse_verse_field("5"), Some((5, 5)));
        assert_eq!(parse_verse_field("5a"), Some((5, 5)));
        assert_eq!(parse_verse_field("4-5"), Some((4, 5)));
        assert_eq!(parse_verse_field("4,5"), Some((4, 5)));
        assert_eq!(parse_verse_field("x"), None);
    }

    #[test]
    fn test_extract_origin() {
        assert_eq!(extract_origin(r"+ \fr 1:2 \ft Note", "fr"), Some("1:2"));
        assert_eq!(extract_origin(r"+ \fr 1:2\fr* \ft Note", "fr"), Some("1:2"));
        assert_eq!(extract_origin(r"- \xo 1:3: \xt Gen 1:1", "xo"), Some("1:3:"));
        assert_eq!(extract_origin(r"+ \ft Note", "fr"), None);
        assert_eq!(extract_origin(r"+ \frx 1:2 \fr 1:3 \ft Note", "fr"), Some("1:3"));
    }

    #[test]
    fn test_matching_notes() {
        let issues = check(&[
            ("id", "GEN test"),
            ("ip", r"Intro\f + \fr 9:9 \ft Not checked in intro\f*"),
            ("c", "1"),
            ("s1", r"Heading\f + \fr 1:1 \ft For next verse\f*"),
            ("p", ""),
            ("v", r"1 Text\f + \fr 1:1 \ft Note\f*\x - \xo 1:1: \xt Jn 1:1\x*"),
            ("v", r"2 Text\f + \fr 1:2a \ft Note\f*"),
            ("s1", r"Heading\f + \fr 1:2 \ft For previous verse\f*"),
            ("p", ""),
            ("v", r"3-4 Bridge\f + \fr 1:4 \ft Note\f*\x - \xo 1:3-4 \xt Ref\x*"),
            ("v", r"5 Text\f + \fr 1:4-6 \ft Note\f*"),
            ("q1", r"Poetry continues verse 5\f + \fr 1:5 \ft Note\f*"),
            ("v", r"6 Text\x - \xo 6 \xt Ref\x*"),
            ("v", r"7 Text\f + \fr 1:7-2:1 \ft Note\f*\x - \xo Gen 1:7 \xt Ref\x*"),
            ("c", "2"),
            ("d", r"Title\f + \fr 2:0 \ft Note\f*"),
            ("v", r"1 Text\f + \fr 2.1 \ft Note\f*"),
        ]);
        assert!(issues.is_empty(), "Unexpected issues: {issues:#?}");
    }

    #[test]
    fn test_mismatched_notes() {
        let issues = check(&[
            ("id", "GEN test"),
            ("c", "1"),
            ("p", ""),
            ("v", r"1 Text\f + \fr 1:2 \ft Wrong verse\f*"),
            ("v", r"2-3 Bridge\x - \xo 1:4 \xt Wrong verse\x*"),
            ("v", r"4 Text\f + \fr 2:4 \ft Wrong chapter\f*"),
            ("v", r"5 Text\f + \fr 1:1-4 \ft Range ends before\f*"),
            ("v", r"6 Text\f + \fr v.6 \ft Unparseable\f*"),
        ]);
        let summary: Vec<_> = issues
            .iter()
            .map(|i| (i.kind, i.origin_marker, i.verse.as_str(), i.origin.as_str()))
            .collect();
        use NoteOriginIssueKind::*;
        assert_eq!(
            summary,
            vec![
                (Mismatch, "fr", "1", "1:2"),
                (Mismatch, "xo", "2-3", "1:4"),
                (Mismatch, "fr", "4", "2:4"),
                (Mismatch, "fr", "5", "1:1-4"),
                (Unparseable, "fr", "6", "v.6"),
            ]
        );
    }

    #[test]
    fn test_extract_origin_and_rest() {
        assert_eq!(
            extract_origin_and_rest(r"+ \fr 10.6 \ft 10:6-8 Deut", "fr"),
            Some(("10.6", "10:6-8 Deut"))
        );
        assert_eq!(
            extract_origin_and_rest(r"+ \fr 10.6\fr* \ft 10:6-8 Deut", "fr"),
            Some(("10.6", "10:6-8 Deut"))
        );
    }

    #[test]
    fn test_range_in_note_text() {
        use NoteOriginIssueKind::*;
        let issues = check(&[
            ("id", "GEN test"),
            ("c", "10"),
            ("p", ""),
            ("v", "1 Text"),
            ("v", "6 Text"),
            ("v", "7 Text"),
            // Passage-end notes which give their scope at the start of the note text
            ("v", r"8 Text\f + \fr 10.6 \ft 10:6-8 Deut 30:12,14\f*\f + \fr 10.7 \ft 10.7,8 Gen. 2:24\f*"),
            // Note text range doesn't start at the origin
            ("v", r"9 Text\f + \fr 10.6 \ft 10:7-9 Something\f*"),
            // Note text range doesn't reach the location
            ("v", r"10 Text\f + \fr 10.6 \ft 10:6-8 Something\f*"),
            // Note text has no range at all
            ("v", r"11 Text\f + \fr 10.10 \ft Something\f*"),
        ]);
        let summary: Vec<_> =
            issues.iter().map(|i| (i.kind, i.verse.as_str(), i.origin.as_str())).collect();
        assert_eq!(
            summary,
            vec![
                (RangeInNoteText, "8", "10.6"),
                (RangeInNoteText, "8", "10.7"),
                (Mismatch, "9", "10.6"),
                (Mismatch, "10", "10.6"),
                (Mismatch, "11", "10.10"),
            ]
        );
    }

    #[test]
    fn test_unusual_range_separator() {
        use NoteOriginIssueKind::*;
        let issues = check(&[
            ("id", "GEN test"),
            ("c", "25"),
            ("p", ""),
            ("v", "1 Text"),
            ("v", r"2 Text\f + \fr 25.1―25.2 \ft Note.\f* more."),
            ("v", r"3 Text\f + \fr 25.3–25.4 \ft Note.\f* more."),
        ]);
        let kinds: Vec<_> = issues.iter().map(|i| (i.kind, i.verse.as_str())).collect();
        assert_eq!(kinds, vec![(UnusualRangeSeparator, "2")]); // Accepted as a range, but flagged
    }

    #[test]
    fn test_heading_cannot_skip_two_verses() {
        let issues = check(&[
            ("id", "GEN test"),
            ("c", "1"),
            ("p", ""),
            ("v", "1 Text"),
            ("s1", r"Heading\f + \fr 1:3 \ft Too far ahead\f*"),
        ]);
        assert_eq!(issues.len(), 1);
        assert_eq!(issues[0].line_marker, "s1");
    }
}
