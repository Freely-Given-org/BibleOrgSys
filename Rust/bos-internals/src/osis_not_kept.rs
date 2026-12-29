//! Counts the information in an OSIS file that the parser in osis.rs isn't able to store.
//!
//! This is a separate pass through the element tree, so it must be kept up-to-date with osis.rs,
//!     i.e., when the parser learns to store something else, then remove it from here.
//!
//! The descriptions are shown to users (e.g., 'Not kept: 306,785 word IDs'),
//!     so they're plural and in words that they should recognise.
//!     (The general ones match those in Python's NotKept.py.)

use std::collections::BTreeMap;

use crate::osis::{collect_book_divs, header_key, is_milestone, published_chapter_number, has_content, reference_target, seg_marker, Elem};

/// Description -> count
pub type NotKeptCounts = BTreeMap<String, usize>;

/// Attributes that only describe the structure (which we make for ourselves), or that are always the same
const STRUCTURAL_ATTRIBUTES: [&str; 3] = ["canonical", "sID", "eID"];

#[derive(Default)]
struct Counter {
    counts: NotKeptCounts,
    /// The current verse, e.g., 'Gen.1.1'
    verse: String,
    in_chapter: bool,
}

/// Count what's not kept from inside a book div
pub(crate) fn count_in_book_div(div: &Elem) -> NotKeptCounts {
    let mut counter = Counter::default();
    counter.attributes(div, None);
    if div.get("type") == Some("bookGroup") || div.get("type") == Some("testament") { // A group without any book divs
        counter.count("titles of groups of books", div.children.iter().take_while(|el| el.tag != "chapter").filter(|el| el.tag == "title").count());
    }
    if has_content(&div.text) { counter.lost_text_in(div); }
    counter.children(div);
    counter.counts
}

/// Count what's not kept from outside of the book divs, i.e., from the header, front matter, etc.
pub(crate) fn count_outside_books(text_element: &Elem) -> NotKeptCounts {
    let mut counter = Counter::default();
    for (name, value) in &text_element.attrs {
        if !value.is_empty() && !matches!(name.as_str(), "osisIDWork" | "osisRefWork" | "canonical") { counter.attribute(text_element, name); }
    }
    let mut elements = text_element.children.iter().peekable();
    if let Some(header) = elements.next_if(|el| el.tag == "header") { counter.header(header); }
    if let Some(front) = elements.next_if(|el| el.tag == "div" && el.get("type") == Some("front")) { counter.front_matter(front); }
    for el in elements { counter.outside_books(el); }
    counter.counts
}

impl Counter {
    fn count(&mut self, description: &str, count: usize) {
        if count > 0 { *self.counts.entry(description.to_string()).or_default() += count; }
    }

    fn attribute(&mut self, el: &Elem, name: &str) {
        let name = name.rsplit(':').next().unwrap_or(name);
        self.count(&format!("‘{name}’ attributes of ‘{}’ elements", el.tag), 1);
    }

    fn element(&mut self, el: &Elem) { self.count(&format!("‘{}’ elements", el.tag), 1); }

    /// An element that's not loaded, although its text is
    fn element_but_not_text(&mut self, el: &Elem) { self.count(&format!("‘{}’ elements (except for their text)", el.tag), 1); }

    fn lost_text_in(&mut self, el: &Elem) { self.count(&format!("pieces of text in ‘{}’ elements", el.tag), 1); }
    fn lost_text_after(&mut self, el: &Elem) { self.count(&format!("pieces of text after ‘{}’ elements", el.tag), 1); }

    fn header(&mut self, header: &Elem) {
        for el in &header.children {
            match el.tag.as_str() {
                "work" => {
                    let mut seen: Vec<&str> = Vec::new();
                    for sub in &el.children {
                        match header_key(&sub.tag) {
                            None => self.count(&format!("‘{}’ fields in the file header", sub.tag), 1),
                            Some(_) if !has_content(&sub.text) => {}
                            Some(key) => {
                                if seen.contains(&key) { self.count(&format!("extra ‘{}’ fields in the file header", sub.tag), 1); }
                                seen.push(key);
                                for (name, value) in &sub.attrs {
                                    if !value.is_empty() && !(key == "Rights" && name == "type") { self.attribute(sub, name); }
                                }
                                if !sub.children.is_empty() { self.lost_text_in(sub); } // Only the text before the first child is loaded
                            }
                        }
                    }
                }
                "workPrefix" => {}
                _ => self.count(&format!("‘{}’ fields in the file header", el.tag), 1), // e.g., revisionDesc
            }
        }
    }

    /// Only the titles are loaded
    fn front_matter(&mut self, front: &Elem) {
        for el in &front.children {
            if el.tag != "div" { self.count(&format!("‘{}’ elements in the front matter", el.tag), 1); continue; }
            for sub in &el.children {
                if sub.tag == "title" { self.visit(sub, el); }
                else { self.count(&format!("‘{}’ elements in the front matter", sub.tag), 1); }
            }
        }
    }

    /// Only the book divs are loaded
    fn outside_books(&mut self, el: &Elem) {
        match el.get("type") {
            Some("book") if el.tag == "div" => {}
            Some("bookGroup" | "testament") if el.tag == "div" => {
                let mut book_divs = Vec::new();
                collect_book_divs(std::iter::once(el), &mut book_divs);
                if book_divs.iter().any(|div| std::ptr::eq(*div, el)) { return; } // It gets loaded as if it's a book div
                for sub in &el.children {
                    if sub.tag == "title" { self.count("titles of groups of books", 1); } else { self.outside_books(sub); }
                }
            }
            Some(div_type) if el.tag == "div" => self.count(&format!("‘{div_type}’ divisions outside of the books"), 1),
            _ => self.count(&format!("‘{}’ elements outside of the books", el.tag), 1),
        }
    }

    fn children(&mut self, el: &Elem) {
        for sub in &el.children { self.visit(sub, el); }
    }

    /// Count what's not kept from this element (including from its children and its tail).
    /// This has to follow the various functions in osis.rs
    fn visit(&mut self, el: &Elem, parent: &Elem) {
        let tag = el.tag.as_str();
        let in_note = parent.tag == "note";
        let dropped = match parent.tag.as_str() {
            "table" => tag != "row",
            "row" => tag != "cell",
            "list" => !matches!(tag, "head" | "item"),
            "closer" => tag != "p",
            "catchWord" => tag != "catchWord",
            "note" => tag == "note",
            _ => false,
        };
        if dropped {
            if in_note { self.count("notes inside other notes", 1); } else { self.element(el); }
            if has_content(&el.tail) { self.lost_text_after(el); }
            return;
        }

        if matches!(tag, "chapter" | "verse") {
            if tag == "chapter" && (el.attr("osisID").is_some() || el.attr("sID").is_some()) { self.in_chapter = true; }
            if tag == "verse" && let Some(id) = el.attr("osisID").or(el.attr("sID")) { self.verse = id.to_string(); }
        }
        self.attributes(el, Some(parent));

        // Elements without anywhere to store what they mean
        match tag {
            "chapter" | "verse" | "title" | "p" | "lg" | "l" | "list" | "head" | "item" | "table" | "row" | "cell" | "div" | "closer" | "lb" | "speaker"
            | "divineName" | "hi" | "name" | "note" | "seg" | "transChange" | "w" | "foreign" | "signed" | "inscription" | "reference" | "q"
            | "milestone" | "catchWord" | "rdg" => {}
            "a" | "abbr" | "index" if !el.attrs.is_empty() => {} // It's the attributes that matter (and they've already been counted)
            "figure" => self.count("pictures", 1),
            _ => self.element_but_not_text(el),
        }

        // Text that has nowhere to go
        let text_is_lost = matches!(tag, "chapter" | "lg" | "list" | "table" | "row");
        if text_is_lost && has_content(&el.text) { self.lost_text_in(el); }
        let tail_is_lost = match tag {
            "chapter" | "list" | "head" | "item" | "row" | "cell" | "div" | "speaker" => true,
            "verse" => !(is_milestone(el) && el.attr("sID").is_some()),
            "title" => parent.tag == "title",
            "foreign" => parent.tag == "title",
            "seg" => el.get("type") == Some("x-harmony"),
            _ => false,
        };
        if tail_is_lost && has_content(&el.tail) { self.lost_text_after(el); }

        if matches!(parent.tag.as_str(), "title") && matches!(tag, "abbr" | "foreign") { // Only the text is loaded
            for sub in &el.children { self.element(sub); }
        } else { self.children(el); }
    }

    fn attributes(&mut self, el: &Elem, parent: Option<&Elem>) {
        for (name, value) in &el.attrs {
            if value.is_empty() || STRUCTURAL_ATTRIBUTES.contains(&name.as_str()) { continue; }
            if !self.special_attribute(el, name, value, parent) { self.attribute(el, name); }
        }
    }

    /// Returns true if the attribute was kept or if we counted it here
    fn special_attribute(&mut self, el: &Elem, name: &str, value: &str, parent: Option<&Elem>) -> bool {
        let parent_tag = parent.map_or("", |parent| parent.tag.as_str());
        let description = match (el.tag.as_str(), name) {
            ("chapter" | "verse", "osisID") => return true,
            ("chapter" | "verse", "n") => {
                let id = el.attr("osisID").or(el.attr("sID")).or(el.attr("eID")).unwrap_or("");
                if id.rsplit('.').next() == Some(value) { return true; }
                if el.tag == "chapter" && published_chapter_number(el, "").is_some() { return true; }
                format!("{} numbers that differ from the {} IDs", el.tag, el.tag)
            }
            ("div", "osisID") if el.get("type") == Some("book") => return true,
            ("div", "type") => match value {
                "book" | "bookGroup" | "testament" | "colophon" => return true,
                _ => format!("types of divisions (‘{value}’)"),
            },

            // Words
            ("w", "lemma" | "morph" | "gloss" | "type" | "src" | "n") => return true,
            ("w", "ID" | "id") => return true,

            // Notes
            ("note", "n") => return true,
            ("note", "type") => match value {
                "crossReference" | "footnote" | "x-index" => return true,
                _ => format!("types of notes (‘{value}’)"),
            },
            ("note", "osisRef") if value.split_once(':').map_or(value, |(_work, rest)| rest) == self.verse => return true, // It's the verse that it's in
            ("note", "osisID") => "note IDs".to_string(),
            ("rdg", "type") => format!("types of readings (‘{value}’)"),

            // References
            ("reference", "osisRef") => {
                if el.get("type") == Some("source") { return true; } // It's the verse that the note is about
                let only_text_is_loaded = parent_tag == "note" || (parent_tag == "p" && !self.in_chapter);
                if !only_text_is_loaded && reference_target(el).is_some() { return true; }
                "targets of references".to_string()
            }
            ("reference", "type") if matches!(value, "source" | "x-bookName") => return true,
            ("a", "href") => "web links".to_string(),

            // Character formatting
            ("hi", "type") => match value {
                "italic" | "bold" | "emphasis" | "small-caps" | "super" | "normal" | "acrostic" => return true,
                _ => format!("types of highlighting (‘{value}’)"),
            },
            ("seg", "type") => match value {
                // The character itself shows what it is
                "x-maqqef" | "x-sof-pasuq" | "x-paseq" | "x-reversednun" => return true,
                "x-harmony" if parent_tag != "note" => return true,
                "x-small" => "small letters".to_string(),
                "x-large" => "large letters".to_string(),
                "x-suspended" => "suspended letters".to_string(),
                "x-pe" | "x-samekh" => "open and closed paragraph marks (except for their letters)".to_string(),
                _ if seg_marker(el).is_some() => return true,
                _ => format!("types of segments (‘{value}’)"),
            },
            ("seg", "editions") if value == "dc" => return true,
            ("transChange", "type") => match value {
                "added" => return true,
                _ => format!("types of translators’ changes (‘{value}’)"),
            },
            ("name", "type") => match value {
                "geographic" | "person" => return true,
                _ => format!("types of names (‘{value}’)"),
            },
            ("q", "marker") => return true,
            ("q", "who") => match value {
                "Jesus" if !is_milestone(el) => return true,
                "Jesus" => if el.attr("sID").is_some() { "words of Jesus that aren’t inside a ‘q’ element".to_string() } else { return true },
                _ => if el.attr("sID").is_some() || el.attr("eID").is_none() { "speakers of quotations".to_string() } else { return true },
            },
            ("abbr", "expansion") => "expansions of abbreviations".to_string(),

            // Paragraphs, etc.
            ("title", "type") => match value {
                "main" | "chapter" | "parallel" | "acrostic" | "scope" | "psalm" | "section" => return true,
                _ => format!("types of titles (‘{value}’)"),
            },
            ("title" | "l" | "list", "level") => return true,
            ("p", "type") => {
                let code: String = value.chars().skip(2).collect();
                if usfm_markers::USFM_BIBLE_PARAGRAPH_MARKERS.contains(&code.as_str()) { return true; }
                format!("types of paragraphs (‘{value}’)")
            }
            ("l", "type") => match value {
                "x-qr" | "x-qc" | "x-qd" | "x-qm" => return true,
                _ => format!("types of poetry lines (‘{value}’)"),
            },
            ("item", "type") if value == "x-lf" || value.starts_with("x-indent-") || value.starts_with("x-lim-indent-") => return true,
            ("milestone", "type") => match value {
                "pb" | "x-sd" | "x-sd1" | "x-sd2" | "x-sd3" | "x-sd4" | "x-p" | "x-extra-p" => return true,
                _ => format!("types of milestones (‘{value}’)"),
            },
            ("cell", "role" | "align") => return true,
            _ => return false,
        };
        self.count(&description, 1);
        true
    }
}

#[cfg(test)]
mod tests {
    use crate::osis::parse_osis_str;

    fn counts_of(body: &str) -> Vec<(String, usize)> { all_counts_of(body, "").1 }

    /// Returns the counts from outside of the books, then the counts from the first book
    fn all_counts_of(body: &str, header_extra: &str) -> (Vec<(String, usize)>, Vec<(String, usize)>) {
        let results = parse_osis_str(&format!(r#"<osis><osisText osisIDWork="Test" xml:lang="en"><header><work osisWork="Test"><title>Test</title>{header_extra}</work></header>{body}</osisText></osis>"#)).unwrap();
        let mut book_counts = results.not_kept_in_books.into_iter();
        (results.not_kept_outside_books.into_iter().collect(), book_counts.next().map(|(_, counts)| counts.into_iter().collect()).unwrap_or_default())
    }

    fn in_verse(contents: &str) -> String {
        format!(r#"<div type="book" osisID="Gen" canonical="true"><chapter osisID="Gen.1" n="1"><p><verse osisID="Gen.1.1" n="1">{contents}</verse></p></chapter></div>"#)
    }

    fn entry(description: &str, count: usize) -> (String, usize) { (description.to_string(), count) }

    #[test]
    fn nothing_is_counted_if_everything_is_kept() {
        assert_eq!(counts_of(&in_verse(r#"In <w lemma="strong:H1" morph="x" id="01a">the</w> <hi type="bold">start</hi>, <reference osisRef="Mic.6.8">here</reference>
            <note type="crossReference" n="a" osisRef="Gen.1.1"><reference type="source" osisRef="Gen.1.1">1:1</reference></note> <q who="Jesus">I</q>"#)), []);
    }

    #[test]
    fn word_and_note_information_is_counted() {
        assert_eq!(counts_of(&in_verse(r#"<w lemma="1" POS="noun">One</w> <w POS="verb">two</w><note type="study" osisID="Gen.1.1!a">See <reference osisRef="Mic.6.8">Micah</reference></note>"#)),
            [entry("note IDs", 1), entry("targets of references", 1), entry("types of notes (‘study’)", 1), entry("‘POS’ attributes of ‘w’ elements", 2)]);
    }

    #[test]
    fn lost_text_is_counted() {
        let body = r#"<div type="book" osisID="Gen"><chapter sID="Gen.1" osisID="Gen.1"/>lost<verse sID="Gen.1.1" osisID="Gen.1.1"/>kept<verse eID="Gen.1.1"/>
            <table><head>Lost</head><row><cell>Kept</cell></row></table><seg type="x-small">k</seg><chapter eID="Gen.1"/></div>"#;
        assert_eq!(counts_of(body), [entry("pieces of text after ‘chapter’ elements", 1), entry("small letters", 1), entry("‘head’ elements", 1)]);
    }

    #[test]
    fn information_outside_the_books_is_counted() {
        let (outside, inside) = all_counts_of(&format!(r#"<div type="front"><div type="preface"><title>Kept</title><p>Lost</p></div></div>
            <div type="bookGroup"><title>Law</title>{}</div><div type="glossary"><p>Lost</p></div>"#, in_verse("kept")), "<creator>A</creator><creator>B</creator><date>2026</date>");
        assert_eq!(inside, []);
        assert_eq!(outside, [entry("extra ‘creator’ fields in the file header", 1), entry("titles of groups of books", 1),
            entry("‘date’ fields in the file header", 1), entry("‘glossary’ divisions outside of the books", 1),
            entry("‘lang’ attributes of ‘osisText’ elements", 1), entry("‘p’ elements in the front matter", 1)]);
    }
}
