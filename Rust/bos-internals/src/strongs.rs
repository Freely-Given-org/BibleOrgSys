//! Strong's numbers.
//!
//! They're spelt differently in almost every source, e.g., all of these are H1254 with the letter a:
//!     `H1254a`, `c:H1254a` (unfoldingWord), `c/1254 a` (OSHB), `c,1254 a` (OET word tables), and `H9002/H1254A` (STEP).
//!
//! So here we take them apart. (The original spelling always stays in the attribute, so it can be exported again.)

use std::fmt;
use compact_str::CompactString;

/// STEP uses the numbers from H9001 for Hebrew prefixes, suffixes, and punctuation. (The last real one is H8674.)
const FIRST_AFFIX_NUMBER: u16 = 9000;

/// One Strong's number, e.g., H1254a
#[derive(Debug, Clone, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct StrongsNumber {
    /// `H` (Hebrew), `A` (Aramaic) or `G` (Greek), or a space if it's unknown
    pub language: char,
    pub number: u16,
    /// Distinguishes words that share a number, e.g., the `a` of H1254a (always lowercase, or empty)
    pub letter: CompactString,
}

impl StrongsNumber {
    /// Do they have the same number, ignoring any letters?
    pub fn is_same_number(&self, other: &Self) -> bool {
        self.number == other.number && self.language == other.language
    }
}

impl fmt::Display for StrongsNumber {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        if self.language != ' ' { write!(f, "{}", self.language)?; }
        write!(f, "{}{}", self.number, self.letter)
    }
}

/// Everything in a Strong's attribute
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Strongs {
    /// Hebrew prefixes, e.g., `c` and `b` from `c:b:H3605`, or `H9002` from `H9002/H1254A`
    pub prefixes: Vec<CompactString>,
    /// Usually only one, but some words have more, e.g., `G3756,G3361`
    pub numbers: Vec<StrongsNumber>,
    /// Hebrew suffixes, e.g., `H9023` from `H1004B/H9023`
    pub suffixes: Vec<CompactString>,
    /// Is this only part of a name with several words? e.g., `m/1035+` for the first word of ‘Beth-lehem’
    pub continues: bool,
}

impl Strongs {
    /// Takes a Strong's attribute apart.
    ///
    /// `default_language` is for numbers without a letter in front of them (a space if it's not known).
    pub fn parse(value: &str, default_language: char) -> Self {
        let mut result = Self::default();
        let mut can_take_letter = false; // Was the last token a number without a letter?
        let mut last_end = 0;
        for (start, token) in tokens(value) {
            let separator = &value[last_end..start];
            last_end = start + token.len();
            if let Some(number) = parse_number(token, default_language) {
                can_take_letter = false;
                if number.number == 0 { continue; }
                if number.number >= FIRST_AFFIX_NUMBER && number.language != 'G' {
                    if result.numbers.is_empty() { result.prefixes.push(token.into()); } else { result.suffixes.push(token.into()); }
                    continue;
                }
                can_take_letter = number.letter.is_empty();
                result.numbers.push(number);
            } else if token.len() == 1 && token.as_bytes()[0].is_ascii_lowercase() {
                if can_take_letter && separator == " " { // e.g., 1254 a
                    if let Some(last) = result.numbers.last_mut() { last.letter = token.into(); }
                } else if result.numbers.is_empty() { result.prefixes.push(token.into()); }
                else { result.suffixes.push(token.into()); }
                can_take_letter = false;
            } else { can_take_letter = false; }
        }
        result.continues = !result.numbers.is_empty() && value.trim_end().ends_with('+');
        result
    }
}

/// Returns each group of ASCII letters and digits along with its position. (Any that are joined to other letters aren't included.)
fn tokens(value: &str) -> impl Iterator<Item = (usize, &str)> {
    value.split(|c: char| !c.is_alphanumeric()).filter(|token| !token.is_empty() && token.is_ascii())
        .map(move |token| (token.as_ptr() as usize - value.as_ptr() as usize, token))
}

/// Handles numbers like H430, H0430, 1254, H1254a, and H7225G
///
/// unfoldingWord Greek numbers always have five digits, but the last one is an extension, e.g., G09760 is G976.
///     If it's not zero, e.g., G41775, then it's a word that doesn't have a real Strong's number, so the result has the number 0.
fn parse_number(token: &str, default_language: char) -> Option<StrongsNumber> {
    let first = token.chars().next()?.to_ascii_uppercase();
    let (language, rest) = if matches!(first, 'H' | 'G' | 'A') { (first, &token[1..]) } else { (default_language, token) };
    let digits_end = rest.find(|c: char| !c.is_ascii_digit()).unwrap_or(rest.len());
    let (mut digits, letter) = rest.split_at(digits_end);
    if digits.is_empty() || letter.len() > 1 { return None; }
    if first == 'G' && digits.len() == 5 {
        digits = if digits.ends_with('0') { &digits[..4] } else { "0" };
    }
    Some(StrongsNumber { language, number: digits.parse().ok()?, letter: letter.to_ascii_lowercase().into() })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn numbers(value: &str, default_language: char) -> String {
        Strongs::parse(value, default_language).numbers.iter().map(|number| number.to_string()).collect::<Vec<_>>().join(" ")
    }

    #[test]
    fn different_spellings_are_the_same() {
        for value in ["H1254a", "h1254a", "c:H1254a", "c:d:H1254a", "c/1254 a", "1254 a", "c,1254 a", "H9002/H1254A", "H01254a", "c/1254 a+"] {
            assert_eq!(numbers(value, 'H'), "H1254a", "{value}");
        }
    }

    #[test]
    fn numbers_and_languages() {
        for (value, expected) in [
            ("G976", "G976"), ("G09760", "G976"), ("G41775", ""), ("G00000", ""), ("G2532", "G2532"),
            ("H0430", "H430"), ("H7225G", "H7225g"), ("A12", "A12"), ("1234", "1234"), ("", ""), ("l", ""), ("word", ""),
            ("G3756,G3361", "G3756 G3361"), ("H1 H2", "H1 H2"), ("H1 H2a", "H1 H2a"), ("strong:G2316", "G2316"), ("H1234ab", ""), ("éH12", ""),
        ] { assert_eq!(numbers(value, ' '), expected, "{value}"); }
        assert_eq!(numbers("1961", 'H'), "H1961");
        assert_eq!(numbers("G976", 'H'), "G976"); // The default is only for numbers without a letter
        let (first, second) = (Strongs::parse("H1254a", ' '), Strongs::parse("c/1254 b", 'H'));
        assert!(first.numbers[0].is_same_number(&second.numbers[0]) && first.numbers[0] != second.numbers[0]);
    }

    #[test]
    fn affixes() {
        for (value, prefixes, suffixes, continues) in [
            ("c:b:H3605", "c b", "", false), ("c/1961", "c", "", false), ("m/1035+", "m", "", true), ("l", "l", "", false),
            ("H9003/H7225G", "H9003", "", false), ("H9001/H1004B/H9023", "H9001", "H9023", false), ("c,1254 a", "c", "", false),
        ] {
            let strongs = Strongs::parse(value, 'H');
            assert_eq!((strongs.prefixes.join(" ").as_str(), strongs.suffixes.join(" ").as_str(), strongs.continues), (prefixes, suffixes, continues), "{value}");
        }
    }
}
