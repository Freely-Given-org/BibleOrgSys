//! OSIS XML Bible format parser.
//!
//! The file is read into a light element tree (each element keeps its text and tail,
//!     like Python's ElementTree), then each book div is converted (in parallel)
//!     into BOS raw lines with inline USFM character formatting,
//!     e.g., `\w word|strong="H1234"\w*` and `\f + \fq ketiv\fq* \fqa qere\fqa*\f*`.
//!
//! The conversion started from the Python OSISXMLBible loader (__loadFile and its validate… functions),
//!     which is now only a fallback. This one handles more elements, and any element that it doesn't know
//!     still has its text loaded, so no Scripture text should ever be lost.

use std::collections::HashMap;
use std::fs;
use std::path::Path;

use quick_xml::{Reader, XmlVersion};
use quick_xml::encoding::Decoder;
use quick_xml::events::{BytesStart, Event};
use rayon::prelude::*;

use crate::error::{BosError, ParseError};
use crate::osis_not_kept::{count_in_book_div, count_outside_books, NotKeptCounts};

/// Results of OSIS parsing.
pub struct OsisParseResults {
    /// Header metadata, using the same keys as the Python loader, e.g., 'Rights', 'Identifier'
    pub metadata: HashMap<String, String>,
    /// The same, but for any other works in the header (by name), e.g., the lexicon that the Strong's numbers refer to
    pub other_works: HashMap<String, HashMap<String, String>>,
    /// Every field in the header (because there can be several of the same kind, e.g., contributors), starting with the ones about the Bible
    pub header_fields: Vec<HeaderField>,
    /// (BBB, raw lines) in the order that they occur in the file
    pub books: Vec<(String, Vec<(String, String)>)>,
    /// (BBB, load errors), e.g., for elements that we don't know (although their text is still loaded)
    pub load_errors: Vec<(String, Vec<String>)>,
    /// Descriptions and counts of information that we couldn't store, for each BBB, e.g., 'speakers of quotations'
    pub not_kept_in_books: Vec<(String, NotKeptCounts)>,
    /// The same, but from outside of the books, e.g., from the header
    pub not_kept_outside_books: NotKeptCounts,
}

/// Markers that addLine doesn't standardise (from InternalBibleBook.py)
const BOS_CUSTOM_CONTENT_MARKERS: [&str; 7] = ["c~", "c#", "v=", "v~", "XXXp~", "cl¤", "vp#"];

// --------------------------------------------------------------------------------------------
// Element tree
// --------------------------------------------------------------------------------------------

/// One field from the header, e.g., `<contributor role="edt">A Person</contributor>`
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct HeaderField {
    /// The name of the work that it's about, or an empty string if it's about the file itself, e.g., `revisionDesc`
    pub work: String,
    /// e.g., `contributor`, or `osisText` (which only has attributes)
    pub tag: String,
    pub text: String,
    pub attributes: Vec<(String, String)>,
}

#[derive(Debug, Default)]
pub(crate) struct Elem {
    /// Local name (without any namespace prefix)
    pub(crate) tag: String,
    /// Unprefixed attribute names are stored as-is, others keep their prefix, e.g., 'xml:lang'
    pub(crate) attrs: Vec<(String, String)>,
    pub(crate) text: Option<String>,
    pub(crate) tail: Option<String>,
    pub(crate) children: Vec<Elem>,
}

impl Elem {
    /// Return the attribute value (even if it's empty)
    pub(crate) fn get(&self, name: &str) -> Option<&str> {
        self.attrs.iter().find(|(k, _)| k == name).map(|(_, v)| v.as_str())
    }

    /// Return the attribute value if it's not empty (i.e., Python truthiness)
    pub(crate) fn attr(&self, name: &str) -> Option<&str> {
        self.get(name).filter(|v| !v.is_empty())
    }

    /// All the text inside this element (but not its tail), like Python's itertext()
    fn itertext(&self, out: &mut String) {
        if let Some(text) = &self.text { out.push_str(text); }
        for child in &self.children {
            child.itertext(out);
            if let Some(tail) = &child.tail { out.push_str(tail); }
        }
    }
}

fn make_elem(start: &BytesStart, decoder: Decoder) -> Result<Elem, BosError> {
    let tag = String::from_utf8_lossy(start.local_name().as_ref()).into_owned();
    let mut attrs = Vec::new();
    for attr in start.attributes().with_checks(false) {
        let attr = attr.map_err(|e| xml_error(&e))?;
        let key = String::from_utf8_lossy(attr.key.as_ref()).into_owned();
        if key == "xmlns" || key.starts_with("xmlns:") { continue; } // ElementTree doesn't list these
        let value = attr.decoded_and_normalized_value(XmlVersion::Implicit1_0, decoder).map_err(|e| xml_error(&e))?.into_owned();
        attrs.push((key, value));
    }
    Ok(Elem { tag, attrs, ..Default::default() })
}

fn xml_error(err: &dyn std::fmt::Display) -> BosError {
    BosError::Parse(ParseError::Generic(format!("OSIS XML error: {err}")))
}

fn attach(stack: &mut [Elem], root: &mut Option<Elem>, elem: Elem) {
    if let Some(parent) = stack.last_mut() {
        parent.children.push(elem);
    } else if root.is_none() {
        *root = Some(elem);
    }
}

fn add_text(stack: &mut [Elem], text: &str) {
    if let Some(top) = stack.last_mut() {
        let slot = match top.children.last_mut() {
            Some(last_child) => &mut last_child.tail,
            None => &mut top.text,
        };
        slot.get_or_insert_with(String::new).push_str(text);
    }
}

/// Parse the XML into an element tree and return the root element.
fn parse_tree(content: &str) -> Result<Elem, BosError> {
    let mut reader = Reader::from_str(content);
    let mut stack: Vec<Elem> = Vec::new();
    let mut root = None;
    loop {
        match reader.read_event() {
            Ok(Event::Start(e)) => stack.push(make_elem(&e, reader.decoder())?),
            Ok(Event::Empty(e)) => {
                let elem = make_elem(&e, reader.decoder())?;
                attach(&mut stack, &mut root, elem);
            }
            Ok(Event::End(_)) => {
                if let Some(elem) = stack.pop() { attach(&mut stack, &mut root, elem); }
            }
            Ok(Event::Text(t)) => {
                let text = t.xml10_content().map_err(|e| xml_error(&e))?;
                add_text(&mut stack, &text);
            }
            Ok(Event::CData(t)) => {
                let text = t.xml10_content().map_err(|e| xml_error(&e))?;
                add_text(&mut stack, &text);
            }
            Ok(Event::GeneralRef(r)) => {
                if r.is_char_ref() {
                    if let Ok(Some(c)) = r.resolve_char_ref() {
                        add_text(&mut stack, c.encode_utf8(&mut [0; 4]));
                    }
                } else {
                    let name = r.decode().map_err(|e| xml_error(&e))?;
                    let text = match name.as_ref() {
                        "amp" => "&".to_string(),
                        "lt" => "<".to_string(),
                        "gt" => ">".to_string(),
                        "quot" => "\"".to_string(),
                        "apos" => "'".to_string(),
                        other => format!("&{other};"),
                    };
                    add_text(&mut stack, &text);
                }
            }
            Ok(Event::Eof) => break,
            Ok(_) => {} // Comments, processing instructions, the XML declaration, DOCTYPE
            Err(e) => return Err(xml_error(&e)),
        }
    }
    root.ok_or_else(|| xml_error(&"no root element"))
}

// --------------------------------------------------------------------------------------------
// Line breaks between words
// --------------------------------------------------------------------------------------------

/// There shouldn't be a space after one of these
const OPENING_PUNCTUATION: &str = "“‘«‹([¿¡";

/// Elements that can be in the middle of a line of text
const INLINE_TAGS: [&str; 14] = ["w", "transChange", "divineName", "hi", "name", "seg", "q", "foreign", "inscription", "signed", "reference", "abbr", "a", "catchWord"];

/// True for an element with words in it (so not for a milestone at the end of a quotation)
fn is_inline(el: &Elem) -> bool {
    INLINE_TAGS.contains(&el.tag.as_str()) && el.get("eID").is_none()
}

fn ends_with_line_break(text: &str) -> bool {
    text[text.trim_end().len()..].contains('\n')
}

/// Put a space before the text that follows an element, unless it has one already or starts with punctuation.
fn add_space_after(children: &mut [Elem], index: usize) {
    let next_is_inline = children.get(index + 1).is_some_and(is_inline);
    let tail = children[index].tail.get_or_insert_with(String::new);
    if tail.is_empty() { if next_is_inline { tail.push(' '); } }
    else if tail.starts_with(|c: char| c.is_alphanumeric() || OPENING_PUNCTUATION.contains(c)) { tail.insert(0, ' '); }
}

/// A line break in the XML is often just layout, but it might be the only space between two words,
///     e.g., `one⏎<hi>two</hi>`, `<hi>one⏎</hi>two`, `one⏎<note>…</note>two`, or `<w>one</w>⏎<w>two</w>`.
/// So replace those ones with a space (because line breaks at the end of any text are dropped later).
///
/// Returns true if the element ends with a line break that needs to become a space after the element.
/// (The Python loader has a function with the same name.)
fn keep_spaces_at_line_breaks(el: &mut Elem) -> bool {
    for ix in 0..el.children.len() {
        if keep_spaces_at_line_breaks(&mut el.children[ix]) { add_space_after(&mut el.children, ix); }
    }
    for ix in 0..el.children.len() {
        let (previous, following) = el.children.split_at_mut(ix);
        let after_word_element = previous.last().is_some_and(|previous| is_inline(previous) && previous.tag != "seg");
        let text = match previous.last_mut() { Some(previous) => &mut previous.tail, None => &mut el.text };
        let Some(text) = text.as_mut().filter(|text| ends_with_line_break(text)) else { continue };
        let next = &following[0];
        if text.trim().is_empty() {
            if after_word_element && is_inline(next) && next.tag != "seg" { *text = " ".to_string(); }
        } else if is_inline(next) && !text.trim_end().ends_with(|c| OPENING_PUNCTUATION.contains(c)) {
            text.truncate(text.trim_end().len());
            text.push(' ');
        } else if next.tag == "note" { // The space belongs after the note
            add_space_after(&mut el.children, ix);
        }
    }
    let last_text = match el.children.last() { Some(last) => &last.tail, None => &el.text };
    is_inline(el) && el.get("type") != Some("source") && last_text.as_deref().is_some_and(|text| !text.trim().is_empty() && ends_with_line_break(text))
}

// --------------------------------------------------------------------------------------------
// Text helpers (matching the Python loader)
// --------------------------------------------------------------------------------------------

/// Like Python's clean(): drop trailing newlines, turn tabs and newlines into spaces,
///     and reduce multiple spaces to one. (Leading and trailing spaces are kept.)
fn clean(text: &str) -> String {
    let text = text.trim_end_matches(['\n', '\r']);
    let mut result = String::with_capacity(text.len());
    let mut last_was_space = false;
    for c in text.chars() {
        let c = if matches!(c, '\t' | '\n' | '\r') { ' ' } else { c };
        if c == ' ' {
            if last_was_space { continue; }
            last_was_space = true;
        } else {
            last_was_space = false;
        }
        result.push(c);
    }
    result
}

/// clean() for an optional text or tail (None gives an empty string)
fn cl(text: &Option<String>) -> String {
    text.as_deref().map(clean).unwrap_or_default()
}

/// True if there's some text that isn't just whitespace
pub(crate) fn has_content(text: &Option<String>) -> bool {
    text.as_deref().is_some_and(|t| !t.trim().is_empty())
}

/// Append the tail unless it's only the line breaks and indents of the XML file
fn append_tail(book: &mut Book, el: &Elem) {
    if has_content(&el.tail) { book.append(&cl(&el.tail)); }
    else if el.tail.as_deref().is_some_and(|t| !t.is_empty() && !t.contains('\n')) { book.append(" "); } // A space between two elements
}

fn starts_with_digit(text: &str) -> bool {
    text.chars().next().is_some_and(char::is_numeric)
}

// --------------------------------------------------------------------------------------------
// Book lines
// --------------------------------------------------------------------------------------------

struct Book {
    bbb: String,
    lines: Vec<(String, String)>,
    errors: Vec<String>,
}

impl Book {
    fn new(bbb: &str) -> Self {
        Book { bbb: bbb.to_string(), lines: Vec::new(), errors: Vec::new() }
    }

    /// Like InternalBibleBook.addLine()
    fn add_line(&mut self, marker: &str, text: &str) {
        let marker = if BOS_CUSTOM_CONTENT_MARKERS.contains(&marker) { marker }
                     else { usfm_markers::to_standard_marker(marker).unwrap_or(marker) };
        self.lines.push((marker.to_string(), text.to_string()));
    }

    /// Like InternalBibleBook.appendToLastLine()
    ///     (including inserting a space if text would be joined straight onto a verse number)
    fn append(&mut self, additional: &str) {
        if additional.is_empty() { return; }
        if self.lines.is_empty() { self.add_line("p", ""); } // Shouldn't happen
        let mut line_index = self.lines.len() - 1;
        if line_index > 0 && self.lines[line_index].0 == "cp" && self.lines[line_index - 1].0 == "c" {
            line_index -= 1; // Anything after the chapter number (e.g., an alternate one) isn't part of the published chapter number
        }
        let (marker, text) = &mut self.lines[line_index];
        if let (Some(last), Some(first)) = (text.chars().last(), additional.chars().next())
        && !" *“‘(⌊—/־".contains(last) && !" .,?!;:”’\u{2003})⌋/\\|־".contains(first)
        && marker == "v" && text.chars().all(|c| c.is_ascii_digit()) {
            text.push(' ');
        }
        text.push_str(additional);
    }

    fn last_text(&self) -> &str {
        self.lines.last().map(|(_, text)| text.as_str()).unwrap_or("")
    }
}

// --------------------------------------------------------------------------------------------
// Inline (character-level) elements
// --------------------------------------------------------------------------------------------

/// Header information that the conversion needs
struct Context {
    /// From <workPrefix path="//w/@lemma" osisWork="Strong"/>, e.g., 'w/@lemma' -> 'Strong'
    work_prefixes: HashMap<String, String>,
}

/// Handle any inline element, including its children and its tail
///     (so that the text is always kept, even if we don't know the element)
fn inline(cx: &Context, book: &mut Book, el: &Elem, vm: &str) {
    match el.tag.as_str() {
        "divineName" => divine_name(cx, book, el, vm),
        "hi" => highlight(cx, book, el, vm),
        "name" => proper_name(cx, book, el, vm),
        "note" => note(cx, book, el, vm),
        "seg" => seg(cx, book, el, vm),
        "transChange" => trans_change(cx, book, el, vm),
        "w" => word(cx, book, el, vm),
        "figure" => figure(cx, book, el, vm),
        "foreign" => character_field(cx, book, el, Some("tl"), vm),
        "signed" => character_field(cx, book, el, Some("sig"), vm),
        "inscription" => character_field(cx, book, el, Some("sc"), vm),
        "reference" if el.get("type") == Some("x-bookName") => character_field(cx, book, el, Some("bk"), vm),
        "q" => {
            let marker = quote_marker(el);
            if let Some(marker) = marker { book.append(&format!("\\{marker} ")); }
            book.append(opening_quote_mark(el));
            book.append(&cl(&el.text));
            for sub in &el.children { inline(cx, book, sub, vm); }
            book.append(closing_quote_mark(el));
            if let Some(marker) = marker { close_field(book, marker); }
            append_tail(book, el);
        }
        "lb" => {
            book.append(" ");
            append_tail(book, el);
        }
        "reference" if let Some(loc) = reference_target(el) => { // e.g., \ref verse 8|MIC 6:8\ref*
            book.append("\\ref ");
            book.append(&cl(&el.text));
            for sub in &el.children { inline(cx, book, sub, vm); }
            book.append(&format!("|{loc}\\ref*"));
            append_tail(book, el);
        }
        "reference" | "abbr" | "a" | "index" | "milestone" => character_field(cx, book, el, None, vm),
        _ => {
            book.errors.push(format!("Unknown {vm:?} element ({}) in {:?} (its text is still loaded)", el.tag, cl(&el.text)));
            character_field(cx, book, el, None, vm);
        }
    }
}

/// A picture, e.g., `<figure src="CN01.jpg" size="col"><caption>John</caption><reference>1:1</reference></figure>`
///     becomes `\fig John|src="CN01.jpg" size="col" ref="1:1"\fig*`
fn figure(cx: &Context, book: &mut Book, el: &Elem, vm: &str) {
    // These characters would end the USFM field or the attribute too soon
    fn tidy(text: &str) -> String { clean(text).replace(['\\', '|'], "/").replace('"', "'").split_whitespace().collect::<Vec<_>>().join(" ") }
    let child_text = |tag: &str| {
        let mut text = String::new();
        for sub in el.children.iter().filter(|sub| sub.tag == tag) {
            if !text.is_empty() { text.push(' '); }
            sub.itertext(&mut text);
        }
        tidy(&text)
    };
    let mut caption = child_text("caption");
    if caption.is_empty() { caption = tidy(el.text.as_deref().unwrap_or("")); }
    let mut attributes = String::new();
    for (usfm_name, value) in [("alt", tidy(el.get("alt").unwrap_or(""))), ("src", tidy(el.get("src").unwrap_or(""))), ("size", tidy(el.get("size").unwrap_or(""))),
                               ("loc", tidy(el.get("location").unwrap_or(""))), ("copy", tidy(el.get("rights").unwrap_or(""))), ("ref", child_text("reference"))] {
        if !value.is_empty() { attributes.push_str(&format!(" {usfm_name}=\"{value}\"")); }
    }
    if !caption.is_empty() || !attributes.is_empty() { book.append(&format!("\\fig {caption}|{}\\fig*", attributes.trim_start())); }
    for sub in el.children.iter().filter(|sub| !matches!(sub.tag.as_str(), "caption" | "reference")) { inline(cx, book, sub, vm); } // e.g., a note
    append_tail(book, el);
}

/// An element that's just loaded as a USFM character field (or as plain text if there's no marker)
fn character_field(cx: &Context, book: &mut Book, el: &Elem, marker: Option<&str>, vm: &str) {
    if let Some(marker) = marker { book.append(&format!("\\{marker} ")); }
    book.append(&cl(&el.text));
    for sub in &el.children { inline(cx, book, sub, vm); }
    if let Some(marker) = marker { close_field(book, marker); }
    append_tail(book, el);
}

/// The USFM form of the target of a reference element (or None if there isn't a single target that we understand),
///     e.g., `MIC 6:8` from `osisRef="Mic.6.8"`, or `MIC 6:8-9` from `osisRef="Bible:Mic.6.8-Mic.6.9"`
pub(crate) fn reference_target(el: &Elem) -> Option<String> {
    if el.get("type").is_some() || !(has_content(&el.text) || !el.children.is_empty()) { return None; }
    let osis_ref = el.get("osisRef")?;
    let osis_ref = osis_ref.split_once(':').map_or(osis_ref, |(_work, rest)| rest);
    let parse = |id: &str| -> Option<(String, String, String)> {
        let mut parts = id.split('.');
        let bbb = bos_books_codes::osis_book_code_to_bos_book_code(parts.next()?, false).ok()?;
        let abbreviation = bos_books_codes::bos_book_code_to_usfm_abbrev(bbb).ok().flatten()?.to_uppercase();
        let (c, v) = (parts.next()?, parts.next().unwrap_or(""));
        let is_number = |s: &str| !s.is_empty() && s.chars().all(|ch| ch.is_ascii_digit());
        if parts.next().is_some() || !is_number(c) || !(v.is_empty() || is_number(v)) { return None; }
        Some((abbreviation, c.to_string(), v.to_string()))
    };
    let (start, end) = match osis_ref.split_once('-') { Some((start, end)) => (start, Some(end)), None => (osis_ref, None) };
    let (book, c, v) = parse(start)?;
    let first = if v.is_empty() { format!("{book} {c}") } else { format!("{book} {c}:{v}") };
    let Some(end) = end else { return Some(first) };
    let (end_book, end_c, end_v) = parse(end)?;
    if end_book != book || end_v.is_empty() != v.is_empty() { return None; }
    Some(if v.is_empty() { format!("{first}-{end_c}") } else if end_c == c { format!("{first}-{end_v}") } else { format!("{first}-{end_c}:{end_v}") })
}

/// Close a USFM character field (or remove it if there was nothing in it)
fn close_field(book: &mut Book, marker: &str) {
    let opener = format!("\\{marker} ");
    if let Some((_, text)) = book.lines.last_mut() && text.ends_with(&opener) {
        text.truncate(text.len() - opener.len());
    } else {
        book.append(&format!("\\{marker}*"));
    }
}

/// The words of Jesus are the only quotations with a USFM marker
///     (milestones, i.e., with sID and eID, aren't loaded as character fields because they often cross verses)
fn quote_marker(el: &Elem) -> Option<&'static str> {
    (el.get("who") == Some("Jesus") && !is_milestone(el)).then_some("wj")
}

/// The quotation mark isn't in the text if the marker attribute has it
fn opening_quote_mark(el: &Elem) -> &str {
    el.attr("marker").unwrap_or("")
}

/// (A milestone already added its mark, whether opening or closing)
fn closing_quote_mark(el: &Elem) -> &str {
    if is_milestone(el) { return ""; }
    match opening_quote_mark(el) {
        "“" | "„" => "”",
        "‘" | "‚" => "’",
        "«" => "»",
        "‹" => "›",
        mark => mark,
    }
}

pub(crate) fn is_milestone(el: &Elem) -> bool {
    el.children.is_empty() && (el.attr("sID").is_some() || el.attr("eID").is_some())
}

fn divine_name(cx: &Context, book: &mut Book, el: &Elem, vm: &str) {
    book.append(&format!("\\nd {}", cl(&el.text)));
    for sub in &el.children {
        inline(cx, book, sub, vm);
    }
    book.append("\\nd*");
    append_tail(book, el);
}

/// These ones don't have a USFM marker
const KNOWN_SEG_TYPES: [&str; 11] = ["section", "x-small", "x-large", "x-suspended", "x-ketiv",
    "x-maqqef", "x-sof-pasuq", "x-pe", "x-paseq", "x-samekh", "x-reversednun"];

/// The USFM character marker for a seg element
pub(crate) fn seg_marker(el: &Elem) -> Option<&str> {
    match el.get("type") {
        None if el.get("editions") == Some("dc") => Some("fdc"),
        Some("verseNumber") => Some("fv"),
        None => (has_content(&el.text) && el.text.as_deref().unwrap().trim().chars().all(char::is_numeric)).then_some("fv"),
        Some("keyword") => Some("fk"),
        Some("otPassage") => Some("qt"),
        // These ones (and x-MARKER for any other USFM character marker) are in our own exports
        Some("x-selah") => Some("qs"),
        Some("x-label") => Some("fl"),
        Some("x-witness") => Some("fw"),
        Some("x-published") => Some("xop"),
        Some("x-ot") => Some("xot"),
        Some("x-nt") => Some("xnt"),
        Some(seg_type) => seg_type.strip_prefix("x-").filter(|marker| usfm_markers::is_internal_marker(marker)),
        // Any others don't have a USFM marker, e.g., x-small, x-large, x-paseq, section
    }
}

fn seg(cx: &Context, book: &mut Book, el: &Elem, vm: &str) {
    let marker = seg_marker(el);
    if marker.is_none() && let Some(seg_type) = el.get("type") && !KNOWN_SEG_TYPES.contains(&seg_type) {
        book.errors.push(format!("Unknown {vm:?} seg type ({seg_type}) in {:?} (its text is still loaded)", cl(&el.text)));
    }
    match marker {
        Some(marker) => book.append(&format!("\\{marker} {}", cl(&el.text))),
        None if el.get("type") == Some("section") => book.append(&format!(" {} ", cl(&el.text))),
        None => book.append(&cl(&el.text)),
    }
    for sub in &el.children {
        inline(cx, book, sub, vm);
    }
    if let Some(marker) = marker { book.append(&format!("\\{marker}*")); }
    book.append(&cl(&el.tail));
}

fn word(cx: &Context, book: &mut Book, el: &Elem, vm: &str) {
    book.append(&format!("\\w {}", cl(&el.text)));
    for sub in &el.children {
        inline(cx, book, sub, vm);
    }
    let attributes = word_attributes(cx, el);
    if let Some(strong) = el.get("gloss").and_then(|gloss| gloss.strip_prefix("s:")) // Some Bibles have the Strong's number in the gloss
    && attributes.contains(&format!("strong=\"{strong}\"")) { book.append(&format!("\\str {strong}\\str*")); }
    book.append(&attributes);
    book.append("\\w*");
    book.append(&cl(&el.tail));
}

/// Split an OSIS lemma attribute into its Strong's numbers (separated by commas) and its lemma(s),
///     e.g., `strong:G3588 strong:G2464 lemma.TR:τον lemma.TR:ισαακ` gives `G3588,G2464` and `τον ισαακ`
/// A part without a prefix belongs to the one before it, e.g., the b in `strong:4129 b`.
///
/// This must match splitOSISLemma() in OSISXMLBible.py.
fn split_lemma(value: &str) -> (String, String) {
    let (mut numbers, mut lemmas): (Vec<String>, Vec<String>) = (Vec::new(), Vec::new());
    let mut in_numbers = false;
    for part in value.split_whitespace() {
        let (prefix, rest) = part.split_once(':').unwrap_or(("", part));
        let is_number = prefix == "strong" || prefix == "Strong";
        if is_number || prefix == "lemma" || prefix.starts_with("lemma.") {
            in_numbers = is_number;
            let list = if is_number { &mut numbers } else { &mut lemmas };
            if !rest.is_empty() && (is_number || !list.iter().any(|lemma| lemma == rest)) { list.push(rest.to_string()); }
        } else {
            let list = if in_numbers { &mut numbers } else { &mut lemmas };
            match list.last_mut() {
                Some(last) => { last.push(' '); last.push_str(part); }
                None => list.push(part.to_string()),
            }
        }
    }
    (numbers.join(","), lemmas.join(" "))
}

/// The attributes of an OSIS word for a USFM \w field, e.g., `|strong="b/7225" x-morph="HR/Ncfsa" x-id="01xeN"` (or an empty string)
fn word_attributes(cx: &Context, el: &Elem) -> String {
    let with_prefix = |path: &str, value: &str| match cx.work_prefixes.get(path) {
        Some(prefix) => format!("{prefix}:{value}"),
        None => value.to_string(),
    };
    let (strong, lemma) = el.get("lemma").map(|v| split_lemma(&with_prefix("w/@lemma", v))).unwrap_or_default();
    let morph = el.get("morph").map(|v| with_prefix("w/@morph", v));
    let mut gloss = el.get("gloss").map(str::to_string);

    let mut attributes: Vec<(&str, String)> = Vec::new();
    if !strong.is_empty() {
        attributes.push(("strong", strong));
    } else if let Some(g) = gloss.as_deref().filter(|g| g.starts_with("s:") && g.len() > 2) {
        attributes.push(("strong", g[2..].to_string()));
        gloss = None; // we've used it
    }
    for (name, value) in [("lemma", Some(lemma)), ("x-morph", morph),
                          ("x-wType", el.get("type").map(str::to_string)),
                          ("x-src", el.get("src").map(str::to_string)),
                          ("x-gloss", gloss),
                          ("x-xlit", el.get("xlit").map(str::to_string)), // Transliteration
                          ("x-cantillationLevel", el.get("n").map(str::to_string)),
                          ("x-id", el.get("ID").or_else(|| el.get("id")).map(str::to_string))] { // e.g., the permanent word IDs in the WLC
        if let Some(value) = value.filter(|v| !v.is_empty()) { attributes.push((name, value)); }
    }
    if attributes.is_empty() { return String::new(); }
    let joined: Vec<String> = attributes.iter().map(|(name, value)| format!("{name}=\"{value}\"")).collect();
    format!("|{}", joined.join(" "))
}

fn highlight(cx: &Context, book: &mut Book, el: &Elem, vm: &str) {
    let marker = match el.get("type") {
        Some("italic") => Some("it"),
        Some("bold") => Some("bd"),
        Some("emphasis") => Some("em"),
        Some("small-caps") => Some("sc"),
        Some("super") => Some("ord"),
        Some("normal") => Some("no"),
        Some("acrostic") => Some("qac"),
        _ => None, // Keep the text (even though we don't know the formatting)
    };
    match marker {
        Some(marker) if has_content(&el.text) || el.children.is_empty() => book.append(&format!("\\{marker} {}\\{marker}*", cl(&el.text))),
        _ => book.append(&cl(&el.text)),
    }
    for sub in &el.children { inline(cx, book, sub, vm); }
    append_tail(book, el);
}

/// A reading is loaded as \fqa (and any open \fq catchword is closed first)
fn rdg(cx: &Context, book: &mut Book, el: &Elem, vm: &str) {
    let last_text = book.last_text();
    let open_fq = last_text.rfind("\\fq ");
    if open_fq.is_some() && open_fq > last_text.rfind("\\fq*") { book.append("\\fq*"); }
    let has_reading = has_content(&el.text) || !el.children.is_empty();
    if has_reading {
        book.append(if book.last_text().ends_with(' ') { "\\fqa " } else { " \\fqa " });
    }
    if has_content(&el.text) { book.append(cl(&el.text).trim_start()); } // Skip any XML formatting whitespace
    for sub in &el.children {
        match sub.tag.as_str() {
            "w" => {
                let mut rdg_word = String::new();
                sub.itertext(&mut rdg_word);
                let mut rdg_word = clean(&rdg_word);
                if !rdg_word.is_empty() {
                    if book.last_text().ends_with('׀') { book.append(" "); } // Paseq is spaced as in the verse text
                    let mut attributes = word_attributes(cx, sub);
                    if el.get("type") == Some("x-qere") && sub.get("type").is_none() { // So it's like type="x-ketiv" for the word in the text
                        attributes.push_str(if attributes.is_empty() { r#"|x-wType="x-qere""# } else { r#" x-wType="x-qere""# });
                    }
                    if !attributes.is_empty() { rdg_word = format!("\\+w {rdg_word}{attributes}\\+w*"); }
                    book.append(&rdg_word);
                }
                book.append(&cl(&sub.tail));
            }
            "seg" => {
                if sub.get("type") == Some("x-paseq") && !book.last_text().ends_with(' ') { book.append(" "); }
                seg(cx, book, sub, vm);
            }
            _ => inline(cx, book, sub, vm),
        }
    }
    if has_reading {
        if let Some((_, text)) = book.lines.last_mut() { text.truncate(text.trim_end_matches(' ').len()); } // e.g., after the tail of the last word
        book.append("\\fqa*");
    }
    if has_content(&el.tail) { book.append(&cl(&el.tail)); }
}

fn proper_name(cx: &Context, book: &mut Book, el: &Elem, vm: &str) {
    let marker = if el.get("type") == Some("geographic") { "png" } else { "pn" };
    character_field(cx, book, el, Some(marker), vm);
}

fn trans_change(cx: &Context, book: &mut Book, el: &Elem, vm: &str) {
    book.append(&format!("\\add {}", cl(&el.text)));
    for sub in &el.children { inline(cx, book, sub, vm); }
    book.append(&format!("\\add*{}", cl(&el.tail)));
}

/// Can have nested references in some OSIS files (some of them are nested by mistake)
fn nested_reference_parts(cx: &Context, book: &mut Book, reference: &Elem, vm: &str) {
    for sub in &reference.children {
        if sub.tag == "reference" && !book.last_text().ends_with(' ') { book.append(" "); }
        inline(cx, book, sub, vm);
    }
}

/// Start a new field inside a note.
/// Any space at the start of its text goes before the marker, because a space after a marker is only part of the marker.
fn append_note_field(book: &mut Book, marker: &str, text: &str) {
    let trimmed = text.trim_start();
    let space = if trimmed.len() < text.len() && !book.last_text().ends_with(' ') { " " } else { "" };
    book.append(&format!("{space}\\{marker} {trimmed}"));
}

/// A cross-reference or footnote
fn note(cx: &Context, book: &mut Book, el: &Elem, vm: &str) {
    let note_n = el.attr("n");
    let note_type = match el.attr("type") {
        Some(note_type) => note_type,
        None if el.attrs.is_empty() || note_n.is_some() => "footnote",
        // Our own exports don't have a type for footnotes, but the source reference is inside the footnote
        None if has_content(&el.text) || !el.children.iter().any(|sub| sub.tag == "reference" && sub.get("type") != Some("source")) => "footnote",
        None if el.children.iter().any(|sub| sub.tag == "reference" && sub.get("type") == Some("source")) => "footnote",
        None => "crossReference",
    };
    let open_field = match note_type {
        "crossReference" => {
            book.append(&format!("\\x {}", note_n.unwrap_or("-")));
            Some("x")
        }
        "x-index" => {
            book.append(&format!("\\f {} ", note_n.unwrap_or("~")));
            Some("f")
        }
        "x-strongsMarkup" => {
            book.append(&format!("\\str {} ", note_n.unwrap_or("+ ")));
            Some("str")
        }
        _ => { // footnote, study, translation, variant, alternative, exegesis, etc.
            book.append(&format!("\\f {} ", note_n.unwrap_or("+")));
            Some("f")
        }
    };

    let note_text = el.text.as_deref().map(clean);
    let has_note_text = note_text.as_deref().is_some_and(|t| !t.trim().is_empty());
    if has_note_text {
        let note_text = note_text.as_deref().unwrap();
        match note_type {
            "crossReference" => book.append(&format!("\\xt {note_text}")),
            "footnote" => {
                if note_text.contains(':') && starts_with_digit(note_text) { // Probably starts with a chapter:verse reference
                    let trimmed = note_text.trim_start();
                    let split_at = trimmed.find(char::is_whitespace).unwrap_or(trimmed.len());
                    let rest = trimmed[split_at..].trim_start();
                    let (mut source_text, footnote_text) = if rest.is_empty() { (note_text.to_string(), "") }
                                                           else { (trimmed[..split_at].to_string(), rest) };
                    if !source_text.ends_with(' ') { source_text.push(' '); }
                    book.append(&format!("\\fr {source_text}"));
                    book.append(&format!("\\ft {footnote_text}"));
                } else {
                    book.append(&format!("\\ft {note_text}"));
                }
            }
            _ => book.append(&format!("\\ft {note_text}")),
        }
    }

    let mut have_anchor = false; // for a cross-reference
    for (ix, sub) in el.children.iter().enumerate() {
        match sub.tag.as_str() {
            "reference" => {
                let mut reference_text = sub.text.as_deref().unwrap_or("").trim().to_string();
                let mut reference_tail = sub.tail.as_deref().unwrap_or("").trim_start();
                if ix + 1 == el.children.len() { reference_tail = reference_tail.trim_end(); } // else keep any space before the next element
                let reference_type = sub.get("type");
                let linked_text = |text: &str| reference_target(sub).filter(|_| !text.is_empty()).map_or_else(|| clean(text), |loc| format!("\\ref {}|{loc}\\ref*", clean(text)));
                if !reference_text.is_empty() && reference_type.is_none() // Maybe we can infer the anchor reference
                && vm.matches('.').count() == 2 { // Something like Gen.1.3
                    let mut anchor = vm.split_once('.').unwrap().1.to_string(); // Just get the verse reference like "1.3"
                    if note_type == "crossReference" {
                        if has_note_text {
                            let note_text = note_text.as_deref().unwrap();
                            if note_text.contains(&anchor) || note_text.contains(&anchor.replace('.', ":"))
                            || (starts_with_digit(note_text) && (note_text.contains(':') || note_text.contains('.')) && note_text.contains('-')) {
                                anchor = note_text.to_string();
                            }
                        }
                        if !have_anchor { book.append(&format!("\\xo {anchor}")); }
                        have_anchor = true;
                        if reference_text.trim_end_matches(':').replace(':', ".") != anchor.trim().trim_end_matches(':').replace(':', ".") {
                            book.append(&format!(" \\xt {}", linked_text(&reference_text)));
                        }
                        nested_reference_parts(cx, book, sub, vm);
                        append_tail(book, sub);
                        continue;
                    }
                }
                match (note_type, reference_type) {
                    ("crossReference", Some("source")) => {
                        book.append(&format!("\\xo {} ", clean(&reference_text)));
                        have_anchor = true;
                    }
                    ("crossReference", _) => book.append(&format!("\\xt {}", linked_text(&reference_text))),
                    (_, Some("source")) => {
                        if !reference_text.ends_with(' ') { reference_text.push(' '); }
                        book.append(&format!("\\fr {}", clean(&reference_text)));
                    }
                    ("translation", None) => {
                        match &note_text {
                            Some(nt) if !nt.is_empty() => book.append(&format!("\\fr {reference_text} \\ft {nt}")),
                            _ => {
                                if !reference_text.is_empty() && !reference_text.ends_with(' ') { reference_text.push(' '); }
                                book.append(&format!("\\fr {reference_text}"));
                            }
                        }
                    }
                    _ => if !reference_text.is_empty() { book.append(&format!("\\xt {}", linked_text(&reference_text))); }
                }
                nested_reference_parts(cx, book, sub, vm);
                if !reference_tail.is_empty() {
                    let field = if note_type == "crossReference" { "xt" } else { "ft" };
                    let space = if sub.tail.as_deref().is_some_and(|tail| tail.starts_with(char::is_whitespace)) { " " } else { "" };
                    append_note_field(book, field, &format!("{space}{}", clean(reference_tail)));
                }
            }
            "q" => {
                let q_text = sub.text.as_deref().unwrap_or("").trim_start();
                let q_text = if sub.children.is_empty() { q_text.trim_end() } else { q_text }.replace('\n', "\\fp "); // Keep any space before the next element
                book.append(&format!("\\fq {q_text}"));
                for sub2 in &sub.children { inline(cx, book, sub2, vm); }
                if has_content(&sub.tail) { append_note_field(book, "ft", &cl(&sub.tail)); }
            }
            "catchWord" => {
                match note_type {
                    "footnote" => {
                        book.append(&format!("\\fq {}", cl(&sub.text)));
                        for sub2 in &sub.children { // Can have nested catchWords in some (horrible) OSIS files
                            if sub2.tag == "catchWord" {
                                book.append(&format!("\\fq {}", sub2.text.as_deref().unwrap_or("")));
                            }
                        }
                    }
                    "translation" | "variant" | "alternative" | "study" | "exegesis" | "x-index" => // e.g., KJV study notes
                        book.append(&format!("\\fq {}", cl(&sub.text))),
                    _ => {}
                }
                if sub.tail.as_deref().is_some_and(|t| !t.is_empty()) {
                    book.append(&format!("\\fq* {}", cl(&sub.tail).trim_start()));
                }
            }
            "rdg" => rdg(cx, book, sub, vm),
            "note" => book.errors.push(format!("Ignored a {vm:?} note inside another note")),
            _ => inline(cx, book, sub, vm),
        }
    }
    if let Some(open_field) = open_field { book.append(&format!("\\{open_field}*")); }
    book.append(&cl(&el.tail));
}

// --------------------------------------------------------------------------------------------
// Verses and titles
// --------------------------------------------------------------------------------------------

/// Handles a verse element and returns the new verse milestone:
///     the OSIS verse ID string for a start milestone,
///     '' for an end milestone,
///     'verseContainer.' + verse number for a container,
///     'verseContents#' + verse number + '#' + verse text for a verse contained within <verse>…</verse>
fn verse_element(book: &mut Book, el: &Elem) -> String {
    let osis_id = el.attr("osisID");
    let s_id = el.attr("sID");
    let e_id = el.attr("eID");
    if el.children.is_empty() && (s_id.is_some() || e_id.is_some()) { // it's a milestone
        let verse_milestone = match (s_id, osis_id, e_id) {
            (Some(s_id), Some(_), None) => s_id,
            _ => return String::new(), // An end milestone (or something we can't handle)
        };
        if let Some((first, second)) = verse_milestone.split_once('-') { // Something like Jas.1.7-Jas.1.8
            let bits1: Vec<&str> = first.split('.').collect();
            let bits2: Vec<&str> = second.split('.').collect();
            let v2 = if bits2.len() == 3 { bits2[2] } else { "999" };
            book.add_line("v", &format!("{}-{v2}", bits1.get(2).unwrap_or(&"")));
        } else {
            let bits: Vec<&str> = verse_milestone.split('.').collect();
            book.add_line("v", &format!("{} ", bits.get(2).unwrap_or(&"")));
        }
        book.append(&cl(&el.tail)); // This is the main text of the verse (follows the verse milestone)
        verse_milestone.to_string()
    } else { // not a milestone -- it's a verse container
        let Some(osis_id) = osis_id else { return String::new(); };
        let verse_number = osis_id.split('.').nth(2).unwrap_or("");
        match &el.text {
            Some(text) if !text.trim().is_empty() => format!("verseContents#{verse_number}#{text}"),
            _ => format!("verseContainer.{verse_number}"),
        }
    }
}

fn title(cx: &Context, book: &mut Book, el: &Elem, cm: &str, vm: &str) {
    let mut vm = vm.to_string(); // Any verse milestone here doesn't get passed back
    let title_text = cl(&el.text);
    if !title_text.is_empty() || el.children.iter().any(|sub| !matches!(sub.tag.as_str(), "title" | "verse" | "foreign")) {
        let level = el.attr("level").unwrap_or("");
        let marker = match el.attr("type") {
            Some("chapter") => "cl".to_string(),
            Some("main") if cm.is_empty() => format!("mt{level}"),
            _ if cm.is_empty() => format!("imt{level}"), // must be in the introduction if it's before all chapter milestones
            Some("parallel") => "r".to_string(),
            Some("acrostic") => "qa".to_string(),
            Some("scope") => (if el.children.iter().any(|sub| sub.tag == "reference") { "sr" } else { "mr" }).to_string(),
            _ if el.attr("canonical") == Some("true") => "d".to_string(),
            _ => format!("s{level}"), // let's guess that it's a section heading
        };
        book.add_line(&marker, &title_text);
    }
    for sub in &el.children {
        match sub.tag.as_str() {
            "title" => { // section reference(s)
                let sub_text = cl(&sub.text);
                if !sub_text.is_empty() {
                    let marker = if !cm.is_empty() { "sr".to_string() }
                                 else { format!("mt{}", sub.attr("level").unwrap_or("")) };
                    book.add_line(&marker, &sub_text);
                }
                for sub2 in &sub.children {
                    if sub2.tag == "reference" {
                        book.add_line("r", &format!("{}{}", cl(&sub2.text), cl(&sub2.tail)));
                    }
                }
            }
            "abbr" => book.append(&format!("{}{}", sub.text.as_deref().unwrap_or(""), sub.tail.as_deref().unwrap_or(""))),
            "foreign" => {
                let marker = if vm.contains("Ps") || el.attr("type") == Some("acrostic") { "qa" } else { "s" };
                book.add_line(marker, sub.text.as_deref().unwrap_or(""));
            }
            "verse" => vm = verse_element(book, sub),
            _ => inline(cx, book, sub, &vm), // e.g., w in a canonical Psalm title
        }
    }
}

// --------------------------------------------------------------------------------------------
// Book divisions
// --------------------------------------------------------------------------------------------

fn lookup_bbb(osis_code: &str) -> Option<&'static str> {
    bos_books_codes::osis_book_code_to_bos_book_code(osis_code, false).ok()
}

fn id_line_text(abbreviation: &str) -> String {
    format!("{} converted to USFM from OSIS by BOS Rust OSIS parser V{}",
            abbreviation.to_uppercase(), env!("CARGO_PKG_VERSION"))
}

/// The number (or letter) in the `n` attribute of a chapter, if it's different from the one in the ID, i.e., what USFM has in `\cp`
/// (Some files have something like "Psalm 1" there, which is a label, not a number.)
pub(crate) fn published_chapter_number<'e>(el: &'e Elem, chapter_number: &str) -> Option<&'e str> {
    el.attr("n").map(str::trim).filter(|number| !number.is_empty() && *number != chapter_number && !number.contains(char::is_whitespace))
}

/// Converts one book div (in the same way as Python's validateAndExtractBookDiv)
struct BookConverter<'a> {
    cx: &'a Context,
    books: Vec<Book>,
    bbb: String,
    /// The current chapter milestone (or 'chapterContainer.' + OSIS chapter ID)
    cm: String,
    /// The current verse milestone
    vm: String,
}

impl<'a> BookConverter<'a> {
    fn book(&mut self) -> &mut Book {
        self.books.last_mut().expect("book converter always has a book")
    }

    fn start_book(&mut self, bbb: &str, osis_id: &str) {
        let abbreviation = bos_books_codes::bos_book_code_to_usfm_abbrev(bbb).ok().flatten().unwrap_or(osis_id);
        let mut book = Book::new(bbb);
        book.add_line("id", &id_line_text(abbreviation));
        book.add_line("h", abbreviation);
        self.books.push(book);
        self.bbb = bbb.to_string();
    }

    fn start_chapter(&mut self, chapter_number: &str, el: &Elem) {
        self.book().add_line("c", chapter_number);
        if let Some(published_number) = published_chapter_number(el, chapter_number) { self.book().add_line("cp", published_number); }
    }

    /// Handles a chapter element and updates the chapter milestone
    fn chapter(&mut self, el: &Elem) {
        let osis_id = el.attr("osisID");
        let s_id = el.attr("sID");
        let e_id = el.attr("eID");
        if !el.children.is_empty() || (s_id.is_none() && e_id.is_none() && osis_id.is_none()) {
            self.cm = format!("chapterContainer.{}", osis_id.unwrap_or(""));
            return;
        }
        match (osis_id, s_id, e_id) {
            (Some(_), Some(s_id), None) => self.cm = s_id.to_string(),
            (None, None, Some(e_id)) => if self.cm == e_id { self.cm.clear(); },
            (Some(osis_id), None, None) => self.cm = osis_id.to_string(), // some OSIS formats use this
            _ => {}
        }
        if self.cm.is_empty() { return; }
        let Some(osis_id) = osis_id else { return; };
        let bits: Vec<&str> = osis_id.split('.').collect();
        if let Some(cm_bbb) = lookup_bbb(bits[0])
        && cm_bbb != self.bbb { // We've started on a new book
            // Move any final section heading of the previous book to be the main title of the new one
            let moved_title = match self.books.last_mut() {
                Some(previous) if previous.lines.len() > 5 && previous.lines.last().is_some_and(|(m, _)| m == "s1") =>
                    previous.lines.pop().map(|(_, text)| text),
                _ => None,
            };
            self.start_book(cm_bbb, bits[0]);
            if let Some(moved_title) = moved_title { self.book().add_line("mt1", &moved_title); }
            self.vm.clear();
        }
        let chapter_number = bits.get(1).copied().unwrap_or("");
        self.start_chapter(chapter_number, el);
    }

    fn verse(&mut self, el: &Elem) {
        self.vm = verse_element(self.books.last_mut().unwrap(), el);
        let verse_number = if let Some(verse_number) = self.vm.strip_prefix("verseContainer.") { verse_number }
                           else if let Some(contents) = self.vm.strip_prefix("verseContents#") { contents.split('#').next().unwrap_or("") }
                           else { return; };
        // It's a container so process the text and the subelements
        let text = if has_content(&el.text) { format!("{verse_number} {}", cl(&el.text)) } else { format!("{verse_number} ") };
        self.book().add_line("v", &text);
        for sub in &el.children { self.element(sub); }
    }

    /// Handles any element that can contain (or be) Scripture text, including its tail
    fn element(&mut self, el: &Elem) {
        match el.tag.as_str() {
            "chapter" => self.chapter_element(el),
            "verse" => self.verse(el),
            "title" => self.title(el),
            "p" => self.paragraph(el),
            "lg" => self.line_group(el),
            "l" => self.line(el),
            "list" => self.list(el, 1),
            "table" => self.table(el),
            "div" => self.sub_div(el),
            "closer" => self.closer(el),
            "lb" => {
                self.line_break();
                append_tail(self.book(), el);
            }
            "milestone" if matches!(el.get("type"), Some("pb" | "x-sd" | "x-sd1" | "x-sd2" | "x-sd3" | "x-sd4")) => {
                let marker = el.get("type").unwrap().trim_start_matches("x-").to_string();
                self.book().add_line(&marker, "");
                if has_content(&el.tail) { self.book().append(&cl(&el.tail)); }
            }
            "milestone" => self.milestone(el),
            "speaker" => {
                self.book().add_line("sp", &cl(&el.text));
                for sub in &el.children { self.element(sub); }
            }
            "q" => self.quotation(el),
            "figure" => {
                let needs_line = self.book().lines.last().is_none_or(|(marker, _)|
                    matches!(marker.as_str(), "id" | "c" | "cp" | "r" | "mr" | "sr" | "d") || marker.starts_with("mt") || marker.starts_with("imt")
                    || marker.strip_prefix('s').is_some_and(|level| level.chars().all(|c| c.is_ascii_digit()))); // It's not in a paragraph
                if needs_line {
                    let marker = if self.cm.is_empty() { "ip" } else { "p" };
                    self.book().add_line(marker, "");
                }
                inline(self.cx, self.books.last_mut().unwrap(), el, &self.vm);
            }
            "seg" if el.get("type") == Some("x-harmony") => self.book().add_line("r", &cl(&el.text)), // Parallel passages after a section heading
            _ => inline(self.cx, self.books.last_mut().unwrap(), el, &self.vm),
        }
    }

    /// A quotation can contain verse and chapter milestones, and whole paragraphs
    ///     (but USFM character fields have to be closed at the end of the line)
    fn quotation(&mut self, el: &Elem) {
        let marker = quote_marker(el);
        if let Some(marker) = marker { self.book().append(&format!("\\{marker} ")); }
        self.book().append(opening_quote_mark(el));
        self.book().append(&cl(&el.text));
        for sub in &el.children {
            let starts_line = matches!(sub.tag.as_str(), "chapter" | "verse" | "title" | "p" | "lg" | "l" | "list" | "table" | "div" | "lb" | "milestone")
                              && sub.attr("eID").is_none();
            let Some(marker) = marker.filter(|_| starts_line) else {
                self.element(sub);
                continue;
            };
            close_field(self.book(), marker);
            self.element(sub);
            if let Some((last_marker, text)) = self.book().lines.last_mut() { // Reopen it
                match last_marker.as_str() {
                    "c" => {}
                    "v" => { // after the verse number
                        let number_length = text.find(' ').unwrap_or(text.len());
                        let verse_text = text[number_length..].trim_start().to_string();
                        text.truncate(number_length);
                        text.push_str(&format!(" \\{marker} {verse_text}"));
                    }
                    _ => text.push_str(&format!("\\{marker} ")),
                }
            }
        }
        self.book().append(closing_quote_mark(el));
        if let Some(marker) = marker { close_field(self.book(), marker); }
        append_tail(self.book(), el);
    }

    fn title(&mut self, el: &Elem) {
        let book = self.books.last_mut().unwrap();
        // If a verse has only just started, then the heading goes before it, e.g., the acrostic headings in the KJV
        let verse_line = book.lines.pop_if(|(marker, text)| marker == "v" && !text.trim_end().contains(' '));
        title(self.cx, book, el, &self.cm, &self.vm);
        if let Some(verse_line) = verse_line {
            book.lines.push(verse_line);
            if has_content(&el.tail) { book.append(&cl(&el.tail)); }
        } else if has_content(&el.tail) { book.add_line("m", &cl(&el.tail)); }
    }


    fn line_break(&mut self) { self.book().add_line("m", ""); }

    fn milestone(&mut self, el: &Elem) {
        self.book().add_line("p", "");
        if has_content(&el.tail) { self.book().append(&cl(&el.tail)); }
    }

    fn table(&mut self, el: &Elem) {
        for row in el.children.iter().filter(|sub| sub.tag == "row") {
            self.book().add_line("tr", "");
            for (ix, cell) in row.children.iter().filter(|sub| sub.tag == "cell").enumerate() {
                let cell_type = if cell.get("role") == Some("label") { "th" } else { "tc" };
                let align = match cell.get("align") { Some("right") => "r", Some("center") => "c", _ => "" };
                let space = if ix > 0 && !self.book().last_text().ends_with(' ') { " " } else { "" };
                self.book().append(&format!("{space}\\{cell_type}{align}{} {}", ix + 1, cl(&cell.text).trim_start()));
                for sub in &cell.children { self.element(sub); }
            }
        }
        if has_content(&el.tail) { self.book().append(&cl(&el.tail)); }
    }

    fn line_group(&mut self, el: &Elem) {
        for sub in &el.children { self.element(sub); }
        if has_content(&el.tail) { self.book().add_line("m", &cl(&el.tail)); } // This is the main text of the verse (outside of the quotation indents)
    }

    /// A line of poetry
    fn line(&mut self, el: &Elem) {
        if is_milestone(el) { // <l sID="…"/>text<l eID="…"/>
            if el.attr("sID").is_some() { self.book().add_line(&format!("q{}", el.attr("level").unwrap_or("1")), &cl(&el.tail)); }
            else if has_content(&el.tail) { self.book().append(&cl(&el.tail)); }
            return;
        }
        let level = el.attr("level");
        let marker = match el.attr("type").and_then(|t| t.strip_prefix("x-")) {
            Some(code @ ("qr" | "qc" | "qd")) => code.to_string(),
            Some("qm") => format!("qm{}", level.unwrap_or("1")),
            _ => format!("q{}", level.unwrap_or("1")),
        };
        self.book().add_line(&marker, &cl(&el.text));
        for sub in &el.children { self.element(sub); }
        if has_content(&el.tail) { self.book().append(&cl(&el.tail)); }
    }

    fn list(&mut self, el: &Elem, level: usize) {
        for sub in &el.children {
            if sub.tag == "head" {
                self.book().add_line("lh", &cl(&sub.text));
                for sub2 in &sub.children { self.element(sub2); }
                continue;
            }
            if sub.tag != "item" { continue; }
            let in_chapter = !self.cm.is_empty();
            let marker = match sub.attr("type") { // These types are in our own exports
                Some("x-lf") => "lf".to_string(),
                Some(t) if t.starts_with("x-indent-") => format!("{}{}", if in_chapter { "li" } else { "ili" }, &t[9..]),
                Some(t) if t.starts_with("x-lim-indent-") => format!("lim{}", &t[13..]),
                _ if in_chapter => format!("li{level}"),
                _ => format!("io{level}"), // No chapter so we're in the introduction
            };
            if has_content(&sub.text) { self.book().add_line(&marker, &cl(&sub.text)); }
            else if sub.children.iter().any(|sub2| sub2.tag != "list") { self.book().add_line(&marker, ""); }
            for sub2 in &sub.children {
                if sub2.tag == "list" { self.list(sub2, level + 1); } else { self.element(sub2); }
            }
        }
    }

    fn paragraph(&mut self, el: &Elem) {
        let paragraph_code: Option<String> = el.attr("type").map(|t| t.chars().skip(2).collect());
        let contents = match &el.text {
            Some(text) if !text.is_empty() => clean(text), // A new paragraph in the middle of a verse, e.g., James 3:5b
            _ => String::new(),
        };
        let marker = match paragraph_code.as_deref() {
            Some(code) if usfm_markers::USFM_BIBLE_PARAGRAPH_MARKERS.contains(&code) => code.to_string(),
            _ if !self.cm.is_empty() => "p".to_string(),
            _ => "ip".to_string(), // Must be in the introduction
        };
        self.book().add_line(&marker, &contents);
        let mut just_finished_lg = false;
        for sub in &el.children {
            match sub.tag.as_str() {
                "verse" => {
                    if just_finished_lg { self.book().add_line("m", ""); } // Have a verse straight after a LG (without an intervening p)
                    self.verse(sub);
                }
                "reference" if self.cm.is_empty() && sub.get("type").is_none() => // in the introduction
                    character_field(self.cx, self.books.last_mut().unwrap(), sub, Some("ior"), &self.vm),
                _ => self.element(sub),
            }
            if matches!(sub.tag.as_str(), "verse" | "note" | "lg" | "reference" | "hi" | "lb") {
                just_finished_lg = sub.tag == "lg";
            }
        }
        if has_content(&el.tail) { self.book().append(&cl(&el.tail)); }
    }

    fn closer(&mut self, el: &Elem) {
        let text = format!("\\cls {}", cl(&el.text));
        self.book().append(&text);
        for sub in &el.children {
            if sub.tag == "p" { self.paragraph(sub); }
        }
        let text = format!("\\cls*{}", cl(&el.tail));
        self.book().append(&text);
    }

    /// A div inside the book div, e.g., a section or an introduction
    fn sub_div(&mut self, el: &Elem) {
        if el.get("type") == Some("colophon") { self.book().add_line("cls", &cl(&el.text)); }
        else if has_content(&el.text) { self.book().add_line("p", &cl(&el.text)); }
        for sub in &el.children { self.element(sub); }
    }

    /// A chapter element, which might be a container
    fn chapter_element(&mut self, el: &Elem) {
        let is_container = !el.children.is_empty() || ["osisID", "sID", "eID"].iter().all(|name| el.attr(name).is_none());
        self.chapter(el);
        if !is_container { return; }
        let chapter_number = el.attr("osisID").and_then(|id| id.split('.').nth(1)).unwrap_or("").to_string();
        self.start_chapter(&chapter_number, el);
        for sub in &el.children { self.element(sub); }
    }

    fn convert(&mut self, div: &Elem) {
        for el in &div.children { self.element(el); }
    }
}

/// Converts a book div into one (or occasionally more) books
fn convert_book_div(cx: &Context, div: &Elem) -> Vec<Book> {
    let mut osis_id = if matches!(div.get("type"), Some("bookGroup" | "testament")) { // a book group without book divs: start with the book of the first chapter
        div.children.iter().find(|el| el.tag == "chapter")
            .and_then(|el| el.attr("osisID").or(el.attr("sID")))
            .map_or("", |id| id.split('.').next().unwrap_or(""))
    } else { div.get("osisID").unwrap_or("") };
    if osis_id.len() > 3 && osis_id.ends_with(['1', '2', '3']) && osis_id[..osis_id.len() - 1].ends_with('.') {
        osis_id = &osis_id[..osis_id.len() - 2]; // Fix a bug in the Snowfall USFM to OSIS software (change 1Kgs.1 to 1Kgs)
    }
    let bbb = lookup_bbb(osis_id).unwrap_or("XXA");
    let mut converter = BookConverter { cx, books: Vec::new(), bbb: String::new(), cm: String::new(), vm: String::new() };
    converter.start_book(bbb, osis_id);
    converter.convert(div);
    converter.books
}

// --------------------------------------------------------------------------------------------
// Header and front matter
// --------------------------------------------------------------------------------------------

/// The metadata key for an element inside a work element in the header (or None if we can't store it)
pub(crate) fn header_key(tag: &str) -> Option<&'static str> {
    Some(match tag {
        "title" => "Title",
        "version" => "Version",
        "creator" => "Creator",
        "contributor" => "Contributor",
        "subject" => "Subject",
        "description" => "Description",
        "format" => "Format",
        "type" => "Type",
        "identifier" => "Identifier",
        "source" => "Source",
        "publisher" => "Publisher",
        "scope" => "Scope",
        "coverage" => "Coverage",
        "refSystem" => "RefSystem",
        "language" => "Language",
        "rights" => "Rights",
        _ => return None,
    })
}

/// Returns the metadata of each work in the header, i.e., (name, metadata)
fn parse_header(header: &Elem, work_prefixes: &mut HashMap<String, String>) -> Vec<(String, HashMap<String, String>)> {
    let mut works = Vec::new();
    for el in &header.children {
        match el.tag.as_str() {
            "work" => {
                let mut metadata = HashMap::new();
                for sub in &el.children {
                    let Some(key) = header_key(&sub.tag) else { continue; };
                    if let Some(text) = &sub.text {
                        let value = if key == "Publisher" { text.replace("&amp;", "&") } else { text.clone() };
                        metadata.insert(key.to_string(), value);
                    }
                    if key == "Rights" && let Some(copyright_type) = sub.attr("type") {
                        metadata.insert("CopyrightType".to_string(), copyright_type.to_string());
                    }
                }
                works.push((el.get("osisWork").unwrap_or("").to_string(), metadata));
            }
            "workPrefix" => {
                if let (Some(path), Some(work)) = (el.get("path"), el.get("osisWork")) {
                    work_prefixes.insert(path.chars().skip(2).collect(), work.to_string()); // Remove two leading slashes
                }
            }
            _ => {}
        }
    }
    works
}

/// Returns all the fields in the header, with the ones about the given work (the Bible) first
fn header_fields(header: &Elem, bible_work: &str) -> Vec<HeaderField> {
    fn text_of(el: &Elem) -> String {
        let mut text = el.text.clone().unwrap_or_default();
        for sub in &el.children { text.push(' '); text.push_str(&text_of(sub)); text.push(' '); text.push_str(sub.tail.as_deref().unwrap_or("")); }
        text.split_whitespace().collect::<Vec<_>>().join(" ")
    }
    let field = |work: &str, el: &Elem| HeaderField { work: work.to_string(), tag: el.tag.clone(), text: text_of(el), attributes: el.attrs.clone() };
    let mut fields = Vec::new();
    for el in &header.children {
        if el.tag == "work" { fields.extend(el.children.iter().map(|sub| field(el.get("osisWork").unwrap_or(""), sub))); }
        else { fields.push(HeaderField { work: String::new(), ..field("", el) }); }
    }
    fields.retain(|field| !field.text.is_empty());
    fields.sort_by_key(|field| if field.work == bible_work { 0 } else if field.work.is_empty() { 1 } else { 2 }); // It's a stable sort
    fields
}

/// Front matter titles go into an FRT book
fn convert_front_matter(cx: &Context, front: &Elem) -> Book {
    let mut book = Book::new("FRT");
    for el in &front.children {
        if el.tag != "div" { continue; }
        for sub in &el.children {
            if sub.tag == "title" { title(cx, &mut book, sub, "FrontMatter", "FrontMatter"); }
        }
    }
    book
}

// --------------------------------------------------------------------------------------------
// Entry points
// --------------------------------------------------------------------------------------------

pub fn parse_osis<P: AsRef<Path>>(path: P) -> Result<OsisParseResults, BosError> {
    let content = fs::read_to_string(&path).map_err(BosError::Io)?;
    parse_osis_str(&content)
}

/// Add the book divs from the given elements, including those inside testaments and book groups (which can be nested).
pub(crate) fn collect_book_divs<'a>(elements: impl Iterator<Item = &'a Elem>, book_divs: &mut Vec<&'a Elem>) {
    for el in elements.filter(|el| el.tag == "div") {
        match el.get("type") {
            Some("bookGroup" | "testament") => {
                let count_before = book_divs.len();
                collect_book_divs(el.children.iter(), book_divs);
                // Some OSIS Bibles have no book divs: the books just follow each other in the group, separated by chapter elements
                if book_divs.len() == count_before && el.children.iter().any(|sub| sub.tag == "chapter") { book_divs.push(el); }
            }
            Some("book") => book_divs.push(el),
            _ => {}
        }
    }
}

pub fn parse_osis_str(content: &str) -> Result<OsisParseResults, BosError> {
    let mut root = parse_tree(content)?;
    keep_spaces_at_line_breaks(&mut root);
    let text_element = if root.tag == "osisText" { &root }
                       else { root.children.iter().find(|el| el.tag == "osisText").ok_or_else(|| xml_error(&"no osisText element"))? };

    let (mut metadata, mut other_works, mut all_fields) = (HashMap::new(), HashMap::new(), Vec::new());
    let mut work_prefixes = HashMap::new();
    let mut elements = text_element.children.iter().peekable();
    if let Some(header) = elements.next_if(|el| el.tag == "header") {
        let mut works = parse_header(header, &mut work_prefixes);
        if !works.is_empty() {
            // The header can also describe other works, e.g., lexicons, so the Bible is the one with the name given in the osisIDWork attribute (or else the first one)
            let bible_index = works.iter().position(|(name, _)| Some(name.as_str()) == text_element.get("osisIDWork")).unwrap_or(0);
            let (bible_work, bible_metadata) = works.remove(bible_index);
            metadata = bible_metadata;
            all_fields = header_fields(header, &bible_work);
            all_fields.push(HeaderField { work: String::new(), tag: "osisText".into(), text: String::new(), attributes: text_element.attrs.clone() });
            other_works = works.into_iter().collect();
        }
    }
    let cx = Context { work_prefixes };

    let mut books: Vec<Book> = Vec::new();
    if let Some(front) = elements.next_if(|el| el.tag == "div" && el.get("type") == Some("front")) {
        books.push(convert_front_matter(&cx, front));
    }

    // Find the book divs (which might be inside testaments and/or book groups)
    let mut book_divs: Vec<&Elem> = Vec::new();
    collect_book_divs(elements, &mut book_divs);
    let converted: Vec<(Vec<Book>, NotKeptCounts)> = book_divs.par_iter().map(|div| (convert_book_div(&cx, div), count_in_book_div(div))).collect();
    let mut not_kept_in_books = Vec::new();
    for (div_books, counts) in converted {
        if !counts.is_empty() && let Some(book) = div_books.first() { not_kept_in_books.push((book.bbb.clone(), counts)); }
        books.extend(div_books);
    }

    Ok(OsisParseResults {
        load_errors: books.iter().filter(|book| !book.errors.is_empty()).map(|book| (book.bbb.clone(), book.errors.clone())).collect(),
        metadata,
        other_works,
        header_fields: all_fields,
        not_kept_in_books,
        not_kept_outside_books: count_outside_books(text_element),
        books: books.into_iter().filter(|book| !book.lines.is_empty()).map(|book| (book.bbb, book.lines)).collect(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn wrap(body: &str) -> String { wrap_with(body, "") }

    fn wrap_with(body: &str, header_extra: &str) -> String {
        format!(r#"<?xml version="1.0" encoding="UTF-8"?>
<osis xmlns="http://www.bibletechnologies.net/2003/OSIS/namespace">
  <osisText osisIDWork="Test" osisRefWork="Bible" xml:lang="en">
    <header>
      <work osisWork="Test"><title>Test</title><rights type="x-copyright">Public domain</rights></work>
      {header_extra}
    </header>
    {body}
  </osisText>
</osis>"#)
    }

    fn lines_of(body: &str) -> Vec<(String, String)> { lines_of_with(body, "") }

    fn lines_of_with(body: &str, header_extra: &str) -> Vec<(String, String)> {
        let results = parse_osis_str(&wrap_with(body, header_extra)).unwrap();
        assert_eq!(results.books.len(), 1, "{:?}", results.books);
        results.books.into_iter().next().unwrap().1
    }

    const WLC_PREFIX: &str = r#"<workPrefix path="//w/@lemma" osisWork="Strong"/>"#;

    fn line(marker: &str, text: &str) -> (String, String) { (marker.to_string(), text.to_string()) }

    #[test]
    fn header_with_several_works() {
        let results = parse_osis_str(&wrap_with(r#"<div type="book" osisID="Gen"><chapter sID="Gen.1" osisID="Gen.1"/></div>"#,
            r#"<work osisWork="Strong"><title>Strong’s</title><rights>Lexicon rights</rights><language>en</language></work>"#)).unwrap();
        assert_eq!(results.metadata["Title"], "Test");
        assert_eq!(results.metadata["Rights"], "Public domain");
        assert!(!results.metadata.contains_key("Language"), "{:?}", results.metadata);
        assert_eq!(results.other_works["Strong"]["Rights"], "Lexicon rights");
    }

    #[test]
    fn words_keep_their_ids_and_readings_keep_their_attributes() {
        let lines = lines_of_with(r#"<div type="book" osisID="Ruth"><chapter osisID="Ruth.2"><verse osisID="Ruth.2.1"><w type="x-ketiv" lemma="3045" morph="HVqrmsa" id="08Zu8">מידע</w><note type="variant"><catchWord>מידע</catchWord><rdg type="x-qere"><w lemma="4129 b" n="1.0" morph="HNcmsa" id="08QyS">מוֹדַ֣ע</w></rdg></note></verse></chapter></div>"#, WLC_PREFIX);
        let text = &lines.iter().find(|(_, text)| text.contains("מידע")).unwrap().1;
        assert!(text.contains(r#"x-id="08Zu8"\w*"#), "{text}");
        assert!(text.contains(r#"\fqa \+w מוֹדַ֣ע|strong="4129 b" x-morph="HNcmsa" x-cantillationLevel="1.0" x-id="08QyS" x-wType="x-qere"\+w*\fqa*"#), "{text}");
    }

    #[test]
    fn figures_are_not_loaded_as_text() {
        let lines = lines_of(r#"<div type="book" osisID="Mark"><title type="main" level="2"><figure src="logo.png" alt="Our &quot;logo&quot;" size="span"/></title><chapter osisID="Mark.1"><figure src="map.jpg"/><p><verse osisID="Mark.1.1">Found <figure src="CN01.tif" size="col" rights="© A &lt;Painter&gt;"><caption>John &amp; Jesus</caption><reference>1:1</reference></figure> text.</verse></p></chapter></div>"#);
        for expected in [line("mt2", r#"\fig |alt="Our 'logo'" src="logo.png" size="span"\fig*"#),
                         line("p", r#"\fig |src="map.jpg"\fig*"#),
                         line("v", r#"1 Found \fig John & Jesus|src="CN01.tif" size="col" copy="© A <Painter>" ref="1:1"\fig* text."#)] {
            assert!(lines.contains(&expected), "{expected:?} not in {lines:?}");
        }
    }

    #[test]
    fn references_keep_their_targets() {
        let text_of = |reference: &str| {
            let lines = lines_of(&format!(r#"<div type="book" osisID="Gen"><chapter osisID="Gen.1"><verse osisID="Gen.1.1">See {reference}.</verse></chapter></div>"#));
            lines.iter().find(|(_, text)| text.contains("See")).unwrap().1.clone()
        };
        assert!(text_of(r#"<reference osisRef="Mic.6.8">verse 8</reference>"#).contains(r"See \ref verse 8|MIC 6:8\ref*."));
        assert!(text_of(r#"<reference osisRef="Bible:Mic.6.8-Mic.6.9">verses 8-9</reference>"#).contains(r"\ref verses 8-9|MIC 6:8-9\ref*"));
        assert!(text_of(r#"<reference osisRef="Mic.6.8 Mic.7.1">there</reference>"#).contains("See there."));
    }

    #[test]
    fn header_metadata_and_book_start() {
        let results = parse_osis_str(&wrap(r#"<div type="book" osisID="Gen"><chapter sID="Gen.1" osisID="Gen.1"/></div>"#)).unwrap();
        assert_eq!(results.metadata.get("Rights").map(String::as_str), Some("Public domain"));
        assert_eq!(results.metadata.get("CopyrightType").map(String::as_str), Some("x-copyright"));
        let (bbb, lines) = &results.books[0];
        assert_eq!(bbb, "GEN");
        assert_eq!(lines[0].0, "id");
        assert!(lines[0].1.starts_with("GEN converted to USFM from OSIS"), "{lines:?}");
        assert_eq!(lines[1], line("h", "Gen"));
        assert_eq!(lines[2], line("c", "1"));
    }

    #[test]
    fn book_group_without_book_divs_is_split_at_chapters() {
        let results = parse_osis_str(&wrap(r#"<div type="bookGroup" canonical="true"><title>Law</title>
          <chapter osisID="Gen.1" canonical="true"/><verse sID="Gen.1.1" osisID="Gen.1.1"/>In the beginning.<p>¶</p>
          <title>Out of Egypt</title><chapter osisID="Exod.1" canonical="true"/><verse sID="Exod.1.1" osisID="Exod.1.1"/>These are the names.</div>"#)).unwrap();
        let bbbs: Vec<&str> = results.books.iter().map(|(bbb, _)| bbb.as_str()).collect();
        assert_eq!(bbbs, ["GEN", "EXO"]);
        let exodus = &results.books[1].1;
        assert_eq!(&exodus[2..], &[line("mt1", "Out of Egypt"), line("c", "1"), line("v", "1 These are the names.")]);
        assert_eq!(results.books[0].1.iter().filter(|(marker, _)| marker == "c").count(), 1);
    }

    #[test]
    fn books_inside_testaments_are_loaded() {
        let books = r#"<div type="book" osisID="Gen"><chapter osisID="Gen.1"/><verse sID="Gen.1.1" osisID="Gen.1.1"/>In the beginning.</div>
          <div type="book" osisID="Exod"><chapter osisID="Exod.1"/><verse sID="Exod.1.1" osisID="Exod.1.1"/>These are the names.</div>"#;
        for body in [format!(r#"<div type="testament" canonical="true"><title>Old Testament</title>{books}</div>"#),
                     format!(r#"<div type="testament"><div type="bookGroup"><title>Law</title>{books}</div></div>"#)] {
            // The XML declaration is optional
            for text in [wrap(&body), wrap(&body).split_once('\n').unwrap().1.to_string()] {
                let results = parse_osis_str(&text).unwrap();
                let bbbs: Vec<&str> = results.books.iter().map(|(bbb, _)| bbb.as_str()).collect();
                assert_eq!(bbbs, ["GEN", "EXO"], "{body}");
            }
        }
    }

    #[test]
    fn milestone_verses_keep_words_inline() {
        let lines = lines_of(r#"<div type="book" osisID="Gen"><chapter sID="Gen.1" osisID="Gen.1"/>
          <p><verse sID="Gen.1.1" osisID="Gen.1.1"/><w lemma="strong:H07225">In the beginning</w> <w lemma="strong:H0430" morph="x">God</w>.<verse eID="Gen.1.1"/></p>
          <chapter eID="Gen.1"/></div>"#);
        assert_eq!(&lines[2..], &[line("c", "1"), line("p", ""),
            line("v", r#"1 \w In the beginning|strong="H07225"\w* \w God|strong="H0430" x-morph="x"\w*."#)]);
    }

    #[test]
    fn line_breaks_between_words_become_spaces() {
        for (body, expected) in [
            ("Day\n<hi type=\"bold\">one</hi>\n  <hi type=\"bold\">two</hi>\nand <hi type=\"bold\">three\n</hi>more", "1 Day \\bd one\\bd* \\bd two\\bd* and \\bd three\\bd* more"),
            ("Day\n<note n=\"a\">X</note>one.\n<note n=\"b\">Y</note>\n", "1 Day\\f a \\ft X\\f* one.\\f b \\ft Y\\f*"), // Not before the note
            ("<w>one</w>\n<w>two</w>\n<seg type=\"x-maqqef\">־</seg><w>three</w>", "1 \\w one\\w* \\w two\\w*־\\w three\\w*"),
            ("<hi type=\"bold\">one\n</hi>, <hi type=\"bold\">two\n</hi><hi type=\"bold\">three</hi>\n", "1 \\bd one\\bd*, \\bd two\\bd* \\bd three\\bd*"),
            ("He said, “\n<q who=\"Jesus\" marker=\"\">Go\n</q>”", "1 He said, “\\wj Go\\wj*”"),
            ("One<note n=\"a\"><q>of the\n<divineName>Lord</divineName>.</q></note>", "1 One\\f a \\fq of the \\nd Lord\\nd*.\\f*"),
            ("One<note n=\"a\"><q>this\n</q>that <q>more</q> and</note>", "1 One\\f a \\fq this \\ft that \\fq more \\ft and\\f*"),
        ] {
            let lines = lines_of(&format!("<div type=\"book\" osisID=\"Gen\"><chapter osisID=\"Gen.1\"><verse osisID=\"Gen.1.1\">{body}</verse></chapter></div>"));
            assert_eq!(lines.last().unwrap(), &line("v", expected), "{body:?}");
        }
    }

    #[test]
    fn strongs_numbers_and_lemmas_are_separated() {
        for (value, strong, lemma) in [
            ("strong:G746 lemma:ἀρχή", "G746", "ἀρχή"), // From our own exports
            ("lemma:ἀρχή", "", "ἀρχή"),
            ("strong:H0853 strong:H01254", "H0853,H01254", ""), // KJV
            ("strong:G3588 strong:G2464 lemma.TR:τον lemma.TR:ισαακ", "G3588,G2464", "τον ισαακ"),
            ("strong:G3588 strong:G3588 lemma.TR:ο lemma.TR:ο", "G3588,G3588", "ο"),
            ("strong:c/4129 b", "c/4129 b", ""), // WLC with its work prefix
            ("strong:c:H1254a", "c:H1254a", ""),
            ("b/7225", "", "b/7225"), ("4129 b", "", "4129 b"), ("εἰμί#1", "", "εἰμί#1"), ("strong:", "", ""), ("", "", ""),
        ] {
            assert_eq!(split_lemma(value), (strong.to_string(), lemma.to_string()), "{value}");
        }
    }

    #[test]
    fn word_attributes_include_the_lemma_and_transliteration() {
        let lines = lines_of(r#"<div type="book" osisID="John"><chapter osisID="John.1"/><verse sID="John.1.1" osisID="John.1.1"/><w lemma="strong:G746 lemma:ἀρχή" xlit="Archē">Ἀρχὴ</w></div>"#);
        assert_eq!(lines.last(), Some(&line("v", r#"1 \w Ἀρχὴ|strong="G746" lemma="ἀρχή" x-xlit="Archē"\w*"#)));
    }

    #[test]
    fn work_prefix_is_applied_to_lemmas() {
        let lines = lines_of_with(r#"<div type="book" osisID="Gen"><chapter osisID="Gen.1"/><verse sID="Gen.1.1" osisID="Gen.1.1"/><w lemma="b/7225" morph="HR/Ncfsa">בְּ/רֵאשִׁ֖ית</w></div>"#, WLC_PREFIX);
        assert_eq!(lines.last().unwrap(), &line("v", r#"1 \w בְּ/רֵאשִׁ֖ית|strong="b/7225" x-morph="HR/Ncfsa"\w*"#));
    }

    #[test]
    fn note_with_reading_becomes_fq_and_fqa() {
        let lines = lines_of_with(r#"<div type="book" osisID="Jer"><chapter osisID="Jer.48"/><verse sID="Jer.48.44" osisID="Jer.48.44"/><w type="x-ketiv" lemma="d/5211" morph="HTd/Vqrmsa" id="24PtS">ה/ניס</w>
          <note type="exegesis">WLC has this word divided as <rdg>הניס</rdg>.</note>
          <note type="variant">
            <catchWord>הניס</catchWord>
            <rdg type="x-qere">
              <w lemma="d/5127" n="1.2.0.0" morph="HTd/Vqrmsa" id="24Rwm">הַ/נָּ֞ס</w>
            </rdg>
          </note>
          <w lemma="m/6440" morph="HR/Ncbpc" id="24Vrx">מִ/פְּנֵ֤י</w></div>"#, WLC_PREFIX);
        let verse = &lines.last().unwrap().1;
        assert!(verse.contains(r"\f + \ft WLC has this word divided as \fqa הניס\fqa*.\f*"), "{verse}");
        assert!(verse.contains(r#"\f + \fq הניס\fq* \fqa \+w הַ/נָּ֞ס|strong="d/5127" x-morph="HTd/Vqrmsa" x-cantillationLevel="1.2.0.0" x-id="24Rwm" x-wType="x-qere"\+w*\fqa*\f* \w"#), "{verse}");
        assert!(verse.ends_with(r#"\w מִ/פְּנֵ֤י|strong="m/6440" x-morph="HR/Ncbpc" x-id="24Vrx"\w*"#), "{verse}");
        assert!(!verse.contains('\n'), "{verse}");
    }

    #[test]
    fn study_note_catchword_is_kept() {
        let lines = lines_of(r#"<div type="book" osisID="Gen"><chapter osisID="Gen.1"/><verse sID="Gen.1.4" osisID="Gen.1.4"/>divided.<note type="study"><catchWord>the light from…</catchWord>: Heb. <rdg type="x-literal">between the light</rdg></note></div>"#);
        assert_eq!(lines.last().unwrap(), &line("v", r"4 divided.\f + \fq the light from…\fq* : Heb. \fqa between the light\fqa*\f*"));
    }

    #[test]
    fn cross_reference_and_poetry() {
        let lines = lines_of(r#"<div type="book" osisID="Ps"><chapter osisID="Ps.1"/>
          <lg><l level="1"><verse sID="Ps.1.1" osisID="Ps.1.1"/>Blessed<note type="crossReference" osisRef="Ps.1.1"><reference osisRef="Prov.4.14">Prov 4:14</reference></note> is</l><l level="2">the one</l></lg></div>"#);
        assert_eq!(&lines[3..], &[line("q1", ""), line("v", r"1 Blessed\x -\xo 1.1 \xt \ref Prov 4:14|PRO 4:14\ref*\x* is"), line("q2", "the one")]);
    }

    #[test]
    fn verse_number_never_joined_to_text() {
        let lines = lines_of(r#"<div type="book" osisID="Gen"><chapter osisID="Gen.1"/><verse osisID="Gen.1.1" sID="Gen.1.1"/>In<verse eID="Gen.1.1"/></div>"#);
        assert_eq!(lines.last().unwrap(), &line("v", "1 In"));
    }

    #[test]
    fn chapters_inside_poetry_are_loaded() {
        let lines = lines_of(r#"<div type="book" osisID="Ps"><chapter sID="Ps.1" osisID="Ps.1"/>
          <lg><l level="1"><verse sID="Ps.1.1" osisID="Ps.1.1"/>One <seg type="x-selah">Selah.</seg><verse eID="Ps.1.1"/></l>
            <chapter eID="Ps.1"/><chapter sID="Ps.2" osisID="Ps.2"/><l level="2"><verse sID="Ps.2.1" osisID="Ps.2.1"/>Two <transChange type="added">more</transChange></l></lg></div>"#);
        assert_eq!(&lines[2..], &[line("c", "1"), line("q1", ""), line("v", r"1 One \qs Selah.\qs*"),
                                  line("c", "2"), line("q2", ""), line("v", r"1 Two \add more\add*")]);
    }

    #[test]
    fn words_of_jesus_are_closed_at_each_verse() {
        let lines = lines_of(r#"<div type="book" osisID="Matt"><chapter osisID="Matt.5"/><p><verse sID="Matt.5.2" osisID="Matt.5.2"/>saying, <q who="Jesus" marker="">Blessed<verse eID="Matt.5.2"/><verse sID="Matt.5.3" osisID="Matt.5.3"/>are the <w>poor</w></q> he said.</p></div>"#);
        assert_eq!(&lines[4..], &[line("v", r"2 saying, \wj Blessed\wj*"), line("v", r"3 \wj are the \w poor\w*\wj* he said.")]);
    }

    #[test]
    fn quotation_marks_can_be_in_milestones() {
        let lines = lines_of(r#"<div type="book" osisID="Gen"><chapter osisID="Gen.1"/><verse sID="Gen.1.3" osisID="Gen.1.3"/>God said, <q sID="1" marker="“"/>Light!<q eID="1" marker="”"/> Then <q marker="‘">more</q>.</div>"#);
        assert_eq!(lines.last().unwrap(), &line("v", "3 God said, “Light!” Then ‘more’."));
    }

    #[test]
    fn tables_speakers_and_unknown_elements_keep_their_text() {
        let lines = lines_of(r#"<div type="book" osisID="Num"><chapter osisID="Num.7"/>
          <table><row><cell role="label">Day</cell><cell align="right">Tribe <hi type="bold">x</hi></cell></row></table>
          <speaker>Friends</speaker><p><verse sID="Num.7.1" osisID="Num.7.1"/>One <unknown>two</unknown> three</p></div>"#);
        assert_eq!(&lines[3..], &[line("tr", r"\th1 Day \tcr2 Tribe \bd x\bd*"), line("sp", "Friends"), line("p", ""), line("v", "1 One two three")]);
    }

    #[test]
    fn untyped_note_with_source_is_a_footnote() {
        let lines = lines_of(r#"<div type="book" osisID="Gen"><chapter osisID="Gen.1"/><verse sID="Gen.1.1" osisID="Gen.1.1"/>God<note osisRef="Gen.1.1" osisID="Gen.1.1!footnote.1"><reference type="source" osisRef="Gen.1.1">1:1 </reference>See <reference osisRef="Exod.1.1">Exo 1:1</reference> also.</note></div>"#);
        assert_eq!(lines.last().unwrap(), &line("v", r"1 God\f + \fr 1:1 \ft See \xt \ref Exo 1:1|EXO 1:1\ref* \ft also.\f*"));
    }

    #[test]
    fn acrostic_heading_goes_before_its_verse() {
        let lines = lines_of(r#"<div type="book" osisID="Ps"><chapter osisID="Ps.119"/><verse sID="Ps.119.1" osisID="Ps.119.1"/><title type="acrostic" canonical="true"><foreign n="א">ALEPH.</foreign></title>Blessed <w>are</w></div>"#);
        assert_eq!(&lines[3..], &[line("qa", "ALEPH."), line("v", r"1 Blessed \w are\w*")]);
    }

    #[test]
    fn colophon_text_is_kept() {
        let lines = lines_of(r#"<div type="book" osisID="Rom"><chapter osisID="Rom.16"/><verse sID="Rom.16.27" osisID="Rom.16.27"/>Amen.<verse eID="Rom.16.27"/>
          <div type="colophon" osisID="Rom.c">Written <transChange type="added">and sent</transChange> by Phebe.</div></div>"#);
        assert_eq!(lines.last().unwrap(), &line("cls", r"Written \add and sent\add* by Phebe."));
    }
}
