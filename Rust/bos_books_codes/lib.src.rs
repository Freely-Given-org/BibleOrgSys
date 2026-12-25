//WARNINGS_GO_HERE

#![doc = include_str!("../README.md")]
// Converted from Python to Rust by Gemini AI, May 2026 by Gemini for RJH.
// LAST_MODIFIED_DATE: 2026-05-19

#![allow(non_snake_case)]
// #![allow(unused)]

use std::error::Error;
use std::fmt;

use phf::phf_map;
use compact_str::{CompactString, format_compact};
// use std::collections::HashSet;

//STATIC_STRUCTS_GO_HERE


/// The error when a code isn't in the requested system.
#[derive(Debug, PartialEq)]
pub enum LookupError<'a> {
    /// The name of the system, and the code that wasn't found.
    AbbrevNotFound(&'a str, &'a str),
    // ValueIsNone(String),
}

impl<'a> fmt::Display for LookupError<'a> {
    #[inline]
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            LookupError::AbbrevNotFound(t,k) => write!(f, "{} abbreviation '{}' not found", t,k),
            // LookupError::ValueIsNone(k) => write!(f, "Key '{}' found but value is None", k),
        }
    }
}

impl Error for LookupError<'_> {}


/// Returns true if this is a BOS book code, e.g., `CO1`. (They're always UPPERCASE.)
#[inline]
pub fn is_valid_bos_book_code(bos_book_code: &str) -> bool {
    REFERENCE_ABBREVIATION_MAP.contains_key(bos_book_code)
}

#[inline]
fn get_array_index(bos_book_code: &str) -> Result<usize, LookupError<'_>> {
    REFERENCE_ABBREVIATION_MAP.get(bos_book_code)
        .copied()
        .ok_or_else(|| LookupError::AbbrevNotFound("Reference", bos_book_code))
}

/// Returns the referenceNumber 1..999 for the given book code (referenceAbbreviation).
pub fn get_reference_number(bos_book_code: &str) -> Result<u16, LookupError<'_>> {
    let array_index = get_array_index(bos_book_code)?;
    Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_reference_number)
}

/// Returns the sequence number for a given reference abbreviation.
pub fn get_sequence_number(bos_book_code: &str) -> Result<u16, LookupError<'_>> {
    let array_index = get_array_index(bos_book_code)?;
    Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_sequence_number)
}

/// Return the reference abbreviation for the given book number (reference number).
/// This is probably only useful in the range 1..66 (GEN..REV).
/// (After that, it specifies our arbitrary order.)
pub fn get_bos_book_code_from_reference_number(reference_number: u16) -> Option<&'static str> {
    BIBLE_BOOKS_CODES_ARRAY.iter()
        .find(|e| e.BOS_reference_number == reference_number)
        .map(|e| e.BOS_book_code)
}

/// Returns all the BOS book codes, including those for non-Biblical books and front and back matter.
#[inline]
pub fn get_all_bos_book_codes() -> &'static [&'static str] {
    ALL_REFERENCE_ABBREVIATIONS
}

/// Returns all the OSIS book codes, e.g., `1Cor`.
#[inline]
pub fn get_all_osis_book_codes() -> &'static [&'static str] {
    ALL_OSIS_ABBREVIATIONS
}

/// Returns all the USFM book codes, either in title case, e.g., `1Co`, or in UPPERCASE, e.g., `1CO`.
pub fn get_all_usfm_abbreviations(to_upper: bool) -> Vec<CompactString> {
    if to_upper {
        ALL_USFM_ABBREVIATIONS.iter()
            .map(|&s| CompactString::from(s).to_uppercase())
            .collect()
    } else {
        ALL_USFM_ABBREVIATIONS.iter()
            .map(|&s| CompactString::from(s))
            .collect()
    }
}

/// Returns the USFM code, USFM number, and BOS code for each book, e.g., `("Gen", "01", "GEN")`.
#[inline]
pub fn get_all_usfm_books_code_number_triples() -> &'static [(&'static str, &'static str, &'static str)] {
    USFM_CODE_NUMBER_TRIPLES
}

/// Returns the USFM code, USX number, and BOS code for each book, e.g., `("Gen", "001", "GEN")`.
#[inline]
pub fn get_all_usx_books_code_number_triples() -> &'static [(&'static str, &'static str, &'static str)] {
    USX_CODE_NUMBER_TRIPLES
}

/// Returns the USFM code, Bibledit number, and BOS code for each book, e.g., `("Gen", "1", "GEN")`.
#[inline]
pub fn get_all_bibledit_books_code_number_triples() -> &'static [(&'static str, &'static str, &'static str)] {
    BIBLEDIT_CODE_NUMBER_TRIPLES
}

/// Return a list of BBB codes in a sequence that could be used for the print order
/// if no further information is available.
/// If you supply a list of books, it puts your actual book codes into the default order.
pub fn get_sequence_list(my_list: Option<Vec<&str>>) -> Vec<&'static str> {
    match my_list {
        None => BOS_SEQUENCE_LIST.to_vec(),
        Some(list) => {
            let mut result = Vec::with_capacity(list.len());
            for &bbb1 in BOS_SEQUENCE_LIST {
                for bbb2 in &list {
                    if *bbb2 == bbb1 {
                        result.push(bbb1);
                        break;
                    }
                }
            }
            result
        }
    }
}

/// Returns true for the 39 books of the Protestant Old Testament.
///
/// `_nr` means 'not recommended': use a proper versification system instead if you have one.
pub fn is_old_testament_nr(bos_book_code: &str) -> bool {
    if let Ok(num) = get_reference_number(bos_book_code) {
        return 1 <= num && num <= 39;
    }
    false
}

/// Returns true for the 27 books of the New Testament.
///
/// `_nr` means 'not recommended': use a proper versification system instead if you have one.
pub fn is_new_testament_nr(bos_book_code: &str) -> bool {
    if let Ok(num) = get_reference_number(bos_book_code) {
        return 40 <= num && num <= 66;
    }
    false
}

/// Returns true for 15 common deuterocanonical books.
///
/// `_nr` means 'not recommended': use a proper versification system instead if you have one.
pub fn is_deuterocanon_nr(bos_book_code: &str) -> bool {
    matches!(bos_book_code, "TOB"|"JDT"|"ESG"|"WIS"|"SIR"|"BAR"|"LJE"|"PAZ"|"SUS"|"BEL"|"MA1"|"MA2"|"GES"|"LES"|"MAN")
}

/// Returns the CCEL (Christian Classics Ethereal Library) book number, e.g., `46` for `CO1`.
pub fn get_ccel_number_str(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].CCEL_number_str)
}

/// Returns a short abbreviation, e.g., `Ge` for `GEN`.
pub fn get_short_abbreviation(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].short_abbreviation)
}

/// Returns the SBL (Society of Biblical Literature) abbreviation, e.g., `1 Cor` for `CO1`.
pub fn get_sbl_abbreviation(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].SBL_abbreviation)
}

/// Returns the OSIS book code, e.g., `1Cor` for `CO1`.
///
/// For a book without an OSIS abbreviation, this returns its Sword book code
///     (which is the OSIS ID that CrossWire uses), e.g., `EpLao` for `LAO`.
pub fn bos_to_osis_book_code(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].OSIS_abbreviation
                            .or(BIBLE_BOOKS_CODES_ARRAY[idx].Sword_abbreviation))
}

/// Returns the Sword (CrossWire) book code, e.g., `1Cor` for `CO1`.
pub fn bos_to_sword_book_code(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].Sword_abbreviation)
}

/// Returns the two-character USFM book number, e.g., `47` for `CO1`.
///
/// Note that USFM skips 40, so `MAT` is `41`, and that some numbers contain a letter, e.g., `A0` for `FRT`.
pub fn bos_book_code_to_usfm_num_str(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].USFM_number_str)
}

/// Returns the three-digit USX book number, e.g., `046` for `CO1`.
pub fn get_usx_num_str(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].USX_number_str)
}

/// Returns the Unbound Bible book code, e.g., `46N` for `CO1`.
pub fn get_unbound_bible_code(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].Unbound_Code)
}

/// Returns the Bibledit book number, e.g., `46` for `CO1`.
pub fn get_bibledit_num_str(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].Bibledit_number_str)
}

/// Returns the BOS codes of books that might be used in place of this one, e.g., `EST`, `ESA`, and `ESC` for `ESG`.
///
/// Returns an empty list if there aren't any, or if the book code is invalid.
pub fn get_possible_alternative_books(bos_book_code: &str) -> Vec<&'static str> {
    get_array_index(bos_book_code).ok()
        .map(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].possible_alternative_books_codes.to_vec())
        .unwrap_or_default()
}

/// Returns the Logos Bible Software book number, e.g., `67` for `CO1`.
pub fn get_logos_num_str(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].Logos_number_str)
}

/// Returns the NET Bible book code, e.g., `1Co` for `CO1`.
pub fn bos_to_net_bible_book_code(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].NET_Bible_abbreviation)
}

/// Returns the Drupal Bible module book code, e.g., `1Co` for `CO1`.
pub fn bos_to_drupal_book_code(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].Drupal_Bible_abbreviation)
}

/// Returns the Byzantine text book code, e.g., `1CO` for `CO1`. (New Testament only)
pub fn get_byzantine_abbreviation(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].Byzantine_abbreviation)
}

/// Gets a list with the number of expected chapters for the given book code (reference abbreviation).
/// Why is it a list? Because some books have alternate possible numbers of chapters
/// depending on the Biblical tradition.
pub fn get_expected_chapters_list(bos_book_code: &str) -> Vec<u16> {
    if let Ok(idx) = get_array_index(bos_book_code) {
        match BIBLE_BOOKS_CODES_ARRAY[idx].expected_num_chapters {
            OptionalNumberOrTwoNumbers::Number(n) => vec![n],
            OptionalNumberOrTwoNumbers::TwoNumbers(nums) => vec![nums[0], nums[1]],
            OptionalNumberOrTwoNumbers::None => vec![],
        }
    } else {
        vec![]
    }
}

/// Returns the highest number of chapters that the book might have, or -1 if it doesn't have chapters or the book code is invalid.
pub fn get_max_chapters(bos_book_code: &str) -> i16 {
    let list = get_expected_chapters_list(bos_book_code);
    if list.is_empty() {
        -1
    } else {
        *list.iter().max().unwrap() as i16
    }
}

/// Returns the BOS codes of all the books that only have one chapter, e.g., `JDE`.
pub fn get_single_chapter_books_list() -> Vec<&'static str> {
    BIBLE_BOOKS_CODES_ARRAY.iter()
        .filter(|e| matches!(e.expected_num_chapters, OptionalNumberOrTwoNumbers::Number(1)))
        .map(|e| e.BOS_book_code)
        .collect()
}

/// Returns the OSIS codes of all the books that only have one chapter, e.g., `Jude`.
pub fn get_osis_single_chapter_books_list() -> Vec<&'static str> {
    BIBLE_BOOKS_CODES_ARRAY.iter()
        .filter(|e| matches!(e.expected_num_chapters, OptionalNumberOrTwoNumbers::Number(1)))
        .filter_map(|e| e.OSIS_abbreviation.or(e.Sword_abbreviation)) // As in bos_to_osis_book_code
        .collect()
}

/// Returns true if the book only has one chapter, e.g., `JDE`.
pub fn is_single_chapter_book(bos_book_code: &str) -> bool {
    if let Ok(idx) = get_array_index(bos_book_code) {
        return matches!(BIBLE_BOOKS_CODES_ARRAY[idx].expected_num_chapters, OptionalNumberOrTwoNumbers::Number(1));
    }
    false
}

/// Returns true if the book is divided into chapters, i.e., false for front matter, etc.
pub fn is_chapter_verse_book(bos_book_code: &str) -> bool {
    if let Ok(idx) = get_array_index(bos_book_code) {
        return !matches!(BIBLE_BOOKS_CODES_ARRAY[idx].expected_num_chapters, OptionalNumberOrTwoNumbers::None);
    }
    false
}

/// Returns the section where the book is usually placed, e.g., `OT`, `NT`, `DC` (deuterocanon), `FRT` (front matter), or `BAK` (back matter).
pub fn get_typical_section(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .and_then(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].typical_section)
}

/// Returns true for 116 Psalms that traditionally have a header field in the Hebrew (USFM /d field).
/// Otherwise returns false (for the other 34, plus for other books).
pub fn has_psalm_title(bbb: &str, c: &str) -> bool {
    if bbb != "PSA" || c.is_empty() || !c.as_bytes().iter().all(|&ch| ch.is_ascii_digit()) { return false; }
    !matches!(c, "0"| "1"|"2"| "10"| "33"| "43"| "71"| "91"| "93"|"94"|"95"|"96"|"97"|"99"|
                 "104"|"105"|"106"|"107"| "111"|"112"|"113"|"114"|"115"|"116"|"117"|"118"|"119"| "135"|"136"|"137"| "146"|"147"|"148"|"149"|"150")
}

/// Convert a BCV or BCVS reference to an integer especially so that references can be sorted.
/// If a verse is a verse span with a hyphen (e.g., '3-4'), it uses the value before the hyphen.
pub fn bcv_reference_to_int(bbb: &str, c: &str, v: &str, s: Option<&str>) -> i32 {
    let ref_num = get_reference_number(bbb).unwrap_or(999) as i32;
    let int_c = c.parse::<i32>().unwrap_or(0);
    let int_v = v.split('-').next().unwrap_or("0").parse::<i32>().unwrap_or(0);
    let int_s = match s {
        Some(val) if val.eq_ignore_ascii_case("a") => 0,
        Some(val) if val.eq_ignore_ascii_case("b") => 1,
        _ => 0,
    };

    ((ref_num * 100 + int_c) * 150 + int_v) * 10 + int_s
}

/// Sorts a list of references into Biblical order, using [`bcv_reference_to_int`].
///
/// `get_parts` must return the BOS book code, chapter, verse, and optional verse segment (e.g., `a`) of an item.
pub fn sort_bcv_references<T>(references: &mut [T], get_parts: impl Fn(&T) -> (&str, &str, &str, Option<&str>)) {
    references.sort_by_key(|r| {
        let (bbb, c, v, s) = get_parts(r);
        bcv_reference_to_int(bbb, c, v, s)
    });
}


/// Returns true if the storyline of the book continues through chapters,
/// i.e., the chapter divisions are artificial.
/// Returns false for books like Psalms where chapters are actual units.
pub fn continues_through_chapters(bos_book_code: &str) -> bool {
    !matches!(bos_book_code, "PSA" | "PS2" | "LAM")
}

/// Returns the name of the book in its original language, e.g., `Πρὸς Κορινθίους α` for `CO1`.
///
/// See [`get_english_name_nr`] for English names.
pub fn get_book_name(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .map(|idx| BIBLE_BOOKS_CODES_ARRAY[idx].original_language_book_name)
}

/// Returns the complete table entry for the book.
pub fn get_full_entry(bos_book_code: &str) -> Result<&'static BibleBooksCodesArrayEntry<'static>, LookupError<'_>> {
    let array_index = get_array_index(bos_book_code)?;
    Ok(&BIBLE_BOOKS_CODES_ARRAY[array_index])
}

/// Returns the first English name for a book.
/// Remember: These names are only intended as comments or for some basic module processing.
/// They are not intended to be used for a proper international human interface.
/// The first one in the list is supposed to be the more common.
///
/// `_nr` means 'not recommended': use names from a real versification or translation instead if you have them.
pub fn get_english_name_nr(bos_book_code: &str) -> Option<&'static str> {
    get_array_index(bos_book_code).ok()
        .map(|idx| {
            let guide = BIBLE_BOOKS_CODES_ARRAY[idx].book_name_English_guide;
            guide.split('/').next().unwrap_or(guide).trim()
        })
}

/// Returns all the English names for a book, with the most common one first, e.g., `Genesis` and `1 Moses`.
///
/// See the warnings at [`get_english_name_nr`].
pub fn get_english_name_list_nr(bos_book_code: &str) -> Vec<&'static str> {
    if let Ok(idx) = get_array_index(bos_book_code) {
        BIBLE_BOOKS_CODES_ARRAY[idx].book_name_English_guide
            .split('/')
            .map(|s| s.trim())
            .collect()
    } else {
        vec![]
    }
}

/// Change book codes like SA1 to the conventional 1SA
/// (or 1Sa using the titleCase flag or 1 SAM using the allowFourChars and with a space for insertChar).
/// BBB is always three characters starting with an UPPERCASE LETTER.
/// insertChar prevents 1SA (becomes 1-SA or whatever) from being mistaken for ISA.
pub fn tidy_bbb(bbb: &str, title_case: bool, allow_four_chars: bool, insert_char: &str) -> CompactString {
    if title_case {
        if allow_four_chars {
            match bbb {
                "RUT" => return CompactString::new("Ruth"),
                "SA1" => return format_compact!("1{}Sam", insert_char),
                "SA2" => return format_compact!("2{}Sam", insert_char),
                "CH1" => return format_compact!("1{}Chr", insert_char),
                "CH2" => return format_compact!("2{}Chr", insert_char),
                "EZR" => return CompactString::new("Ezra"),
                "PRO" => return CompactString::new("Prov"),
                "JOL" => return CompactString::new("Joel"),
                "AMO" => return CompactString::new("Amos"),
                "MA1" => return format_compact!("1{}Mac", insert_char),
                "MA2" => return format_compact!("2{}Mac", insert_char),
                "MA3" => return format_compact!("3{}Mac", insert_char),
                "MA4" => return format_compact!("4{}Mac", insert_char),
                "MRK" => return CompactString::new("Mark"),
                "LUK" => return CompactString::new("Luke"),
                "JHN" => return CompactString::new("John"),
                "ACT" => return CompactString::new("Acts"),
                "CO1" => return format_compact!("1{}Cor", insert_char),
                "CO2" => return format_compact!("2{}Cor", insert_char),
                "TI1" => return format_compact!("1{}Tim", insert_char),
                "TI2" => return format_compact!("2{}Tim", insert_char),
                "PE1" => return format_compact!("1{}Pet", insert_char),
                "PE2" => return format_compact!("2{}Pet", insert_char),
                "JN1" => return format_compact!("1{}Jhn", insert_char),
                "JN2" => return format_compact!("2{}Jhn", insert_char),
                "JN3" => return format_compact!("3{}Jhn", insert_char),
                "JDE" => return CompactString::new("Jude"),
                _ => {}
            }
        }
        let bbb_chars: Vec<char> = bbb.chars().collect();
        if bbb_chars.len() >= 3 && bbb_chars[2].is_ascii_digit() {
            return format_compact!("{}{}{}{}", bbb_chars[2], insert_char, bbb_chars[0], bbb_chars[1].to_lowercase());
        } else {
            return format_compact!("{}{}", bbb_chars[0], bbb[1..].to_lowercase());
        }
    }

    if allow_four_chars {
        match bbb {
            "DEU" => return CompactString::new("DEUT"),
            "JOS" => return CompactString::new("JOSH"),
            "RUT" => return CompactString::new("RUTH"),
            "SA1" => return format_compact!("1{}SAM", insert_char),
            "SA2" => return format_compact!("2{}SAM", insert_char),
            "CH1" => return format_compact!("1{}CHR", insert_char),
            "CH2" => return format_compact!("2{}CHR", insert_char),
            "EZR" => return CompactString::new("EZRA"),
            "PRO" => return CompactString::new("PROV"),
            "EZE" => return CompactString::new("EZEK"),
            "JOL" => return CompactString::new("JOEL"),
            "OBA" => return CompactString::new("OBAD"),
            "AMO" => return CompactString::new("AMOS"),

            "MRK" => return CompactString::new("MARK"),
            "LUK" => return CompactString::new("LUKE"),
            "JHN" => return CompactString::new("JOHN"),
            "ACT" => return CompactString::new("ACTS"),
            "CO1" => return format_compact!("1{}COR", insert_char),
            "CO2" => return format_compact!("2{}COR", insert_char),
            "TI1" => return format_compact!("1{}TIM", insert_char),
            "TI2" => return format_compact!("2{}TIM", insert_char),
            "PE1" => return format_compact!("1{}PET", insert_char),
            "PE2" => return format_compact!("2{}PET", insert_char),
            "JN1" => return format_compact!("1{}JHN", insert_char),
            "JN2" => return format_compact!("2{}JHN", insert_char),
            "JN3" => return format_compact!("3{}JHN", insert_char),
            "JDE" => return CompactString::new("JUDE"),

            "PAZ" => return format_compact!("PR{}AZ", insert_char),
            "LJE" => return format_compact!("L{}JER", insert_char),
            "DNG" => return format_compact!("G{}DAN", insert_char),
            "GES" => return format_compact!("G{}ESD", insert_char),
            "LES" => return format_compact!("L{}ESD", insert_char),
            "MA1" => return format_compact!("1{}MAC", insert_char),
            "MA2" => return format_compact!("2{}MAC", insert_char),
            "MA3" => return format_compact!("3{}MAC", insert_char),
            "MA4" => return format_compact!("4{}MAC", insert_char),
            "LAO" => return CompactString::new("LAOD"),

            _ => {}
        }
    }

    let bbb_chars: Vec<char> = bbb.chars().collect();
    if bbb_chars.len() >= 3 && bbb_chars[2].is_ascii_digit() {
        return format_compact!("{}{}{}", bbb_chars[2], insert_char, &bbb[0..2]);
    }

    CompactString::new(bbb)
}

/// Returns the USFM book code in title case, e.g., `1Co` for `CO1`.
///
/// Returns `Ok(None)` for a valid BOS book code that USFM doesn't have, e.g., `SAM` (1 and 2 Samuel together).
#[inline]
pub fn bos_book_code_to_usfm_abbrev<'a>(
    bos_book_code: &str,
) -> Result<Option<&'static str>, LookupError<'_>> {
    let array_index = *REFERENCE_ABBREVIATION_MAP.get(bos_book_code)
        .ok_or_else(|| LookupError::AbbrevNotFound("Reference", bos_book_code))?;

    Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].USFM_abbreviation)
        // .as_ref()
        // .ok_or_else(|| Box::new(LookupError::ValueIsNone(bos_book_code.to_string())) as Box<dyn Error>)?)
}

/// Returns the BOS book code for a USFM book code, e.g., `CO1` for `1Co`.
///
/// USFM files use UPPERCASE codes like `1CO`, so set `strict` to false to ignore the case.
#[inline]
// NOTE: This code doesn't exactly match the original Python code which always did to_uppercase() and better handled when the result was multiple abbreviations.
pub fn usfm_abbrev_to_bos_book_code<'a>(
    usfm_abbreviation: &'a str,
    strict: bool,
) -> Result<&'static str, LookupError<'a>> {
    if let Some(&array_index) = USFM_ABBREVIATION_MAP.get(usfm_abbreviation) {
        Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
    } else if !strict {
        if let Some(&array_index) = UPPERCASE_USFM_ABBREVIATION_MAP.get(usfm_abbreviation.to_uppercase().as_str()) {
            Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
        } else {
            Err(LookupError::AbbrevNotFound("USFM", usfm_abbreviation))
        }
    } else {
        Err(LookupError::AbbrevNotFound("USFM", usfm_abbreviation))
    }
}

/// Returns the BOS book code for an OSIS book code, e.g., `CO1` for `1Cor`.
///
/// If `strict` is false, this also ignores the case and accepts Sword book codes.
#[inline]
pub fn osis_book_code_to_bos_book_code<'a>(
    osis_book_code: &'a str,
    strict: bool,
) -> Result<&'static str, LookupError<'a>> {
    if let Some(&array_index) = OSIS_ABBREVIATION_MAP.get(osis_book_code) {
        Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
    } else if !strict {
        let uc = CompactString::from(osis_book_code).to_uppercase();
        if let Some(&array_index) = SWORD_ABBREVIATION_MAP.get(uc.as_str()) {
             Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
        } else {
            Err(LookupError::AbbrevNotFound("OSIS/Sword", osis_book_code))
        }
    } else {
        Err(LookupError::AbbrevNotFound("OSIS", osis_book_code))
    }
}

/// Returns the BOS book code for a Drupal Bible module book code.
#[inline]
pub fn drupal_book_code_to_bos_book_code<'a>(
    drupal_book_code: &'a str,
) -> Result<&'static str, LookupError<'a>> {
    // Drupal Bible files usually have the codes in UPPER CASE, e.g., GEN and 1SM (but our table has Gen and 1Sm)
    if let Some((_, &array_index)) = DRUPAL_BIBLE_ABBREVIATION_MAP.entries().find(|(code, _)| code.eq_ignore_ascii_case(drupal_book_code)) {
        Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
    } else {
        Err(LookupError::AbbrevNotFound("Drupal", drupal_book_code))
    }
}

/// Returns the BOS book code for an Unbound Bible book code, e.g., `CO1` for `46N`.
#[inline]
pub fn unbound_code_to_bos_book_code<'a>(
    unbound_code: &'a str,
) -> Result<&'static str, LookupError<'a>> {
    if let Some(&array_index) = UNBOUND_CODE_MAP.get(unbound_code) {
        Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
    } else {
        Err(LookupError::AbbrevNotFound("Unbound", unbound_code))
    }
}

/// Return the reference abbreviation string for the given short book code string.
/// NOTE: This tends to be more forgiving than more specific Bible code systems.
#[inline]
pub fn short_abbrev_to_bos_book_code<'a>(
    short_abbreviation: &'a str,
    strict: bool,
) -> Result<&'static str, LookupError<'a>> {
    let uc = CompactString::from(short_abbreviation).to_uppercase();
    if let Some(&array_index) = SHORT_ABBREVIATION_MAP.get(uc.as_str()) {
        Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
    } else if !strict {
        // Maybe it has a space in it?
        let no_space = uc.replace(' ', "");
        if let Some(&array_index) = SHORT_ABBREVIATION_MAP.get(no_space.as_str()) {
            Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
        } else if let Some(&array_index) = SBL_ABBREVIATION_MAP.get(uc.as_str()) {
            Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
        } else if let Some(&array_index) = NET_BIBLE_ABBREVIATION_MAP.get(uc.as_str()) {
            Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
        } else {
             Err(LookupError::AbbrevNotFound("Short/SBL/NET", short_abbreviation))
        }
    } else {
        Err(LookupError::AbbrevNotFound("Short", short_abbreviation))
    }
}

/// Returns the BOS book code for an SBL abbreviation, e.g., `CO1` for `1 Cor`. (Ignores the case.)
#[inline]
pub fn sbl_abbrev_to_bos_book_code<'a>(
    sbl_abbreviation: &'a str,
) -> Result<&'static str, LookupError<'a>> {
    let uc = CompactString::from(sbl_abbreviation).to_uppercase();
    if let Some(&array_index) = SBL_ABBREVIATION_MAP.get(uc.as_str()) {
        Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
    } else {
        Err(LookupError::AbbrevNotFound("SBL", sbl_abbreviation))
    }
}

/// Returns the BOS book code for a NET Bible book code, e.g., `CO1` for `1Co`. (Ignores the case.)
#[inline]
pub fn net_bible_abbrev_to_bos_book_code<'a>(
    net_bible_abbreviation: &'a str,
) -> Result<&'static str, LookupError<'a>> {
    let uc = CompactString::from(net_bible_abbreviation).to_uppercase();
    if let Some(&array_index) = NET_BIBLE_ABBREVIATION_MAP.get(uc.as_str()) {
        Ok(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
    } else {
        Err(LookupError::AbbrevNotFound("NET", net_bible_abbreviation))
    }
}

/// Returns the BOS book code for an English book name or abbreviation, e.g., `CO1` for `1 Corinthians` or `I Cor`.
///
/// This ignores the case and accepts thousands of variations.
pub fn english_name_to_bos_book_code(english_name: &str,) -> Option<&'static str> {
    let adj_english_name = CompactString::from(english_name).to_uppercase();
    if let Some(&array_index) = ENGLISH_NAME_MAP.get(adj_english_name.as_str()) {
        return Some(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
    }

    let pairs = [
        ("1.", "1"), ("I ", "1"), ("I.", "1"),
        ("2.", "2"), ("II ", "2"), ("II.", "2"),
        ("3.", "3"), ("III ", "3"), ("III.", "3"),
        ("4.", "4"), ("IV ", "4"), ("IV.", "4"),
        ("5.", "5"), ("V ", "5"), ("V.", "5"),
        ("6.", "6"), ("VI ", "6"), ("VI.", "6"),
    ];

    for (s1, s2) in pairs {
        if adj_english_name.starts_with(s1) {
            if let Some(&array_index) = ENGLISH_NAME_MAP.get(format_compact!("{}{}", s2, &adj_english_name[s1.len()..]).as_str()) {
                return Some(BIBLE_BOOKS_CODES_ARRAY[array_index].BOS_book_code)
            }
        }
    }

    None
}

// pub fn usfm_num_to_usfm_abbreviation(usfm_num_str: &str) -> Result<String, Box<dyn Error>> {
//     println!("usfm_num_to_usfm_bbb for {:?}", usfm_num_str);
//     if !&self.USFMNumberDict.contains_key(usfm_num_str) {
//         return Err("Invalid USFM number: '".to_owned() + &usfm_num_str + "'")?; // I never actually figured out why I need the question mark?
//     }
//     let bbbStringOrListOfStrings =
//         &self.USFMNumberDict[usfm_num_str].USFMAbbreviationOrAbbreviations;
//     match bbbStringOrListOfStrings {
//         StringOrListOfStrings::Abbreviation(bbb) => Ok(bbb.to_string()),
//         StringOrListOfStrings::ListOfAbbreviations(bbb_list) => Ok(bbb_list[0].to_string()),
//     }
// }

// pub fn usfm_num_to_bos_book_code(usfm_num_str: &str) -> Result<String, Box<dyn Error>> {
//     println!("usfm_num_to_usfm_bbb for {:?}", usfm_num_str);
//     if !&self.USFMNumberDict.contains_key(usfm_num_str) {
//         return Err("Invalid USFM number: '".to_owned() + &usfm_num_str + "'")?; // I never actually figured out why I need the question mark?
//     }
//     let bbbStringOrListOfStrings =
//         &self.USFMNumberDict[usfm_num_str].referenceAbbreviationOrAbbreviations;
//     match bbbStringOrListOfStrings {
//         StringOrListOfStrings::Abbreviation(bbb) => Ok(bbb.to_string()),
//         StringOrListOfStrings::ListOfAbbreviations(bbb_list) => Ok(bbb_list[0].to_string()),
//     }
// }

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn loaded_books_codes() {
        println!(
            "    Loaded Bible books codes data for {:?} books.",
            BIBLE_BOOKS_CODES_ARRAY.len()
        );
        assert_eq!(
            BIBLE_BOOKS_CODES_ARRAY.len(),
            REFERENCE_ABBREVIATION_MAP.len()
        );
        assert!(BIBLE_BOOKS_CODES_ARRAY.len() > USFM_ABBREVIATION_MAP.len());
    }

    #[test]
    fn test_is_valid_bos_book_code() {
        assert_eq!(is_valid_bos_book_code("SAM"), true);
        assert_eq!(is_valid_bos_book_code("SIM"), false);
    }

    #[test]
    fn test_bos_book_code_to_usfm_abbrev() {
        assert_eq!(bos_book_code_to_usfm_abbrev("EXO"), Ok(Some("Exo")));
        assert_eq!(bos_book_code_to_usfm_abbrev("CH1"), Ok(Some("1Ch")));
        println!(
            "    bos_book_code_to_usfm_abbrev for 'SAM' got {:?}",
            bos_book_code_to_usfm_abbrev("SAM")
        );
        println!(
            "    bos_book_code_to_usfm_abbrev for 'XyZ' got {:?}",
            bos_book_code_to_usfm_abbrev("XyZ")
        );
        assert_eq!(bos_book_code_to_usfm_abbrev("SAM"), Ok(None));
        assert!(matches!(bos_book_code_to_usfm_abbrev("XyZ"), Err(LookupError::AbbrevNotFound("Reference",ref key)) if *key == "XyZ"));
        assert!(matches!(bos_book_code_to_usfm_abbrev("XyZ"), Err(LookupError::AbbrevNotFound("Reference","XyZ"))));
    }

    #[test]
    fn test_usfm_to_bos_book_code() {
        assert_eq!(usfm_abbrev_to_bos_book_code("Exo", false), Ok("EXO"));
        assert_eq!(usfm_abbrev_to_bos_book_code("exo", false), Ok("EXO"));
        assert_eq!(usfm_abbrev_to_bos_book_code("1Ki", false), Ok("KI1"));
        assert_eq!(usfm_abbrev_to_bos_book_code("MAT", false), Ok("MAT"));
        assert_eq!(usfm_abbrev_to_bos_book_code("1PE", false), Ok("PE1"));
        assert!(usfm_abbrev_to_bos_book_code("XyZ", false).is_err());
        assert!(matches!(usfm_abbrev_to_bos_book_code("XyZ", false), Err(LookupError::AbbrevNotFound("USFM","XyZ"))));
        
        // Test strict=true (no fallback)
        assert_eq!(usfm_abbrev_to_bos_book_code("Exo", true), Ok("EXO"));
        assert!(usfm_abbrev_to_bos_book_code("exo", true).is_err());
    }

    #[test]
    fn test_osis_to_bos_book_code() {
        assert_eq!(osis_book_code_to_bos_book_code("Exod", true), Ok("EXO"));
        assert_eq!(osis_book_code_to_bos_book_code("EpLao", true), Ok("LAO")); // From the Sword book code
        assert!(osis_book_code_to_bos_book_code("XyZ", true).is_err());
        assert!(matches!(osis_book_code_to_bos_book_code("XyZ", true), Err(LookupError::AbbrevNotFound("OSIS","XyZ"))));
        // Test fallback
        assert_eq!(osis_book_code_to_bos_book_code("Exod", false), Ok("EXO"));
    }

    #[test]
    fn test_short_abbrev_to_bos_book_code() {
        assert_eq!(short_abbrev_to_bos_book_code("Ge", true), Ok("GEN"));
        assert_eq!(short_abbrev_to_bos_book_code("ge", true), Ok("GEN"));
        assert!(short_abbrev_to_bos_book_code("1 Sa", true).is_err());
        
        // Test fallbacks
        assert_eq!(short_abbrev_to_bos_book_code("1 Sa", false), Ok("SA1")); // space removal
        assert_eq!(short_abbrev_to_bos_book_code("Gen", false), Ok("GEN")); // SBL fallback
        assert_eq!(short_abbrev_to_bos_book_code("Sos", false), Ok("SNG")); // NET fallback
    }

    #[test]
    fn test_get_all_usfm_abbreviations() {
        let all = get_all_usfm_abbreviations(false);
        assert!(all.iter().any(|s| s == "Gen"));
        assert!(!all.iter().any(|s| s == "GEN"));

        let all_up = get_all_usfm_abbreviations(true);
        assert!(all_up.iter().any(|s| s == "GEN"));
        assert!(!all_up.iter().any(|s| s == "Gen"));
    }

    #[test]
    fn test_bcv_reference_to_int() {
        let gen1_1 = bcv_reference_to_int("GEN", "1", "1", None);
        let gen1_2 = bcv_reference_to_int("GEN", "1", "2", None);
        let exo1_1 = bcv_reference_to_int("EXO", "1", "1", None);
        
        assert!(gen1_1 < gen1_2);
        assert!(gen1_2 < exo1_1);
     
        let psa119_1 = bcv_reference_to_int("PSA", "119", "1", None);
        let psa119_1a = bcv_reference_to_int("PSA", "119", "1", Some("a"));
        let psa119_1b = bcv_reference_to_int("PSA", "119", "1", Some("b"));
     
        assert_eq!(psa119_1, psa119_1a);
        assert!(psa119_1a < psa119_1b);
    }
    
    #[test]
    fn test_tidy_bbb() {
        // Defaults: title_case=false, allow_four_chars=true, insert_char=""
        assert_eq!(tidy_bbb("SA1", false, true, ""), "1SAM");
        assert_eq!(tidy_bbb("SA1", true, true, ""), "1Sam");
        assert_eq!(tidy_bbb("SA1", true, false, ""), "1Sa");
        assert_eq!(tidy_bbb("SA1", true, true, "-"), "1-Sam");
        assert_eq!(tidy_bbb("SA1", true, true, " "), "1 Sam");
        assert_eq!(tidy_bbb("SA1", false, false, "-"), "1-SA");

        // Check standard 3-char codes
        assert_eq!(tidy_bbb("GEN", false, true, ""), "GEN");
        assert_eq!(tidy_bbb("GEN", true, true, ""), "Gen");

        // Check 4-char specific mappings
        assert_eq!(tidy_bbb("RUT", false, true, ""), "RUTH");
        assert_eq!(tidy_bbb("RUT", true, true, ""), "Ruth");
        assert_eq!(tidy_bbb("RUT", true, false, ""), "Rut");
    }

    #[test]
    fn test_english_name_to_bos_book_code() {
        assert_eq!(english_name_to_bos_book_code("Exodus"), Some("EXO"));
        assert_eq!(english_name_to_bos_book_code("Esther"), Some("EST"));
        assert_eq!(english_name_to_bos_book_code("Ester"), Some("EST"));
        assert_eq!(english_name_to_bos_book_code("Eccle"), Some("ECC"));
        assert_eq!(english_name_to_bos_book_code("1 Cor"), Some("CO1"));
        assert_eq!(english_name_to_bos_book_code("1 Co"), Some("CO1"));
        assert_eq!(english_name_to_bos_book_code("1Cor"), Some("CO1"));
        assert_eq!(english_name_to_bos_book_code("1Co"), Some("CO1"));
        assert_eq!(english_name_to_bos_book_code("1.Cor"), Some("CO1"));
        assert_eq!(english_name_to_bos_book_code("1.Co"), Some("CO1"));
        assert_eq!(english_name_to_bos_book_code("XyZ"), None);
    }

    #[test]
    fn test_book_metadata_lookups() {
        assert_eq!(get_bos_book_code_from_reference_number(1), Some("GEN"));
        assert_eq!(get_bos_book_code_from_reference_number(66), Some("REV"));
        assert_eq!(get_bos_book_code_from_reference_number(999), Some("UNK"));
        assert_eq!(get_bos_book_code_from_reference_number(1000), None);

        assert_eq!(get_ccel_number_str("GEN"), Some("1"));
        assert_eq!(get_short_abbreviation("GEN"), Some("Ge"));
        assert_eq!(get_sbl_abbreviation("GEN"), Some("Gen"));
        assert_eq!(bos_to_osis_book_code("GEN"), Some("Gen"));
        assert_eq!(bos_to_osis_book_code("LAO"), Some("EpLao")); // From the Sword book code
        assert_eq!(bos_to_osis_book_code("DNG"), Some("AddDan")); // The OSIS code is used rather than the Sword one (DanGr)
        assert_eq!(bos_to_sword_book_code("GEN"), Some("Gen"));
        assert_eq!(bos_book_code_to_usfm_num_str("MAT"), Some("41"));
        assert_eq!(get_usx_num_str("MAT"), Some("040"));
        assert_eq!(get_unbound_bible_code("GEN"), Some("01O"));
        assert_eq!(get_bibledit_num_str("MAT"), Some("40"));
        assert_eq!(get_logos_num_str("MAT"), Some("61"));
        assert_eq!(bos_to_net_bible_book_code("SNG"), Some("Sos"));
        assert_eq!(bos_to_drupal_book_code("SNG"), Some("Son"));
        assert_eq!(get_byzantine_abbreviation("MAT"), Some("MT"));
    }

    #[test]
    fn test_chapter_lookups() {
        assert_eq!(get_expected_chapters_list("EST"), vec![10]);
        assert_eq!(get_expected_chapters_list("PSA"), vec![150, 151]);
        assert_eq!(get_expected_chapters_list("XyZ"), Vec::<u16>::new());

        assert_eq!(get_max_chapters("PSA"), 151);
        assert_eq!(get_max_chapters("EST"), 10);
        assert_eq!(get_max_chapters("XyZ"), -1);

        assert!(is_single_chapter_book("PHM"));
        assert!(!is_single_chapter_book("GEN"));
        assert!(is_chapter_verse_book("GEN"));

        let osis_single = get_osis_single_chapter_books_list();
        assert!(osis_single.contains(&"Phlm"));
        assert!(!osis_single.contains(&"Gen"));
    }

    #[test]
    fn test_categorization() {
        // nr stands for "Not Recommended" (because ideally the proper versification functions should be used instead)
        assert!(is_old_testament_nr("GEN"));
        assert!(!is_old_testament_nr("TOB"));
        assert!(!is_old_testament_nr("MAT"));
        assert!(is_new_testament_nr("MAT"));
        assert!(!is_new_testament_nr("TOB"));
        assert!(!is_new_testament_nr("GEN"));
        assert!(is_deuterocanon_nr("TOB"));
        assert!(!is_deuterocanon_nr("GEN"));
        assert!(!is_deuterocanon_nr("MRK"));

        assert!(!is_old_testament_nr("FRT"));
        assert!(!is_new_testament_nr("FRT"));
        assert!(!is_deuterocanon_nr("FRT"));

        assert_eq!(get_typical_section("GEN"), Some("OT"));
        assert_eq!(get_typical_section("MAT"), Some("NT"));
        assert!(continues_through_chapters("GEN"));
        assert!(!continues_through_chapters("PSA"));
    }

    #[test]
    fn test_name_lookups() {
        assert_eq!(get_book_name("GEN"), Some("בְּרֵאשִׁית"));
        // nr stands for "Not Recommended" (because ideally the proper versification functions should be used instead)
        assert_eq!(get_english_name_nr("GEN"), Some("Genesis"));
        assert_eq!(get_english_name_list_nr("GEN"), vec!["Genesis", "1 Moses"]);
    }

    #[test]
    fn test_has_psalm_title() {
        assert!(!has_psalm_title("PSA", "1"));
        assert!(!has_psalm_title("PSA", "2"));
        assert!(has_psalm_title("PSA", "3"));
        assert!(has_psalm_title("PSA", "53"));
        assert!(!has_psalm_title("GEN", "2"));
        assert!(!has_psalm_title("PSA", "0"));
        assert!(!has_psalm_title("PSA", "-1"));
        assert!(!has_psalm_title("Psalm", "2"));
    }
}

//WARNINGS_GO_HERE
