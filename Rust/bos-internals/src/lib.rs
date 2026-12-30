//! BibleOrgSys Internals - Core data structures for Bible text representation.
//!
//! This crate provides the internal data structures used by BibleOrgSys for
//! representing, indexing, and manipulating Bible text. It is based on the
//! USFM3 standard with BibleOrgSys extensions.
//!
//! # Overview
//!
//! The crate is organized into several modules:
//!
//! - [`entry`] - Core types for Bible entries and extras (footnotes, cross-refs)
//! - [`entry_list`] - Typed collections for entries and extras
//! - [`indexes`] - Fast lookup indexes (CV index, section index)
//! - [`markers`] - USFM marker types and constants
//! - [`chapter_verse`] - Chapter:Verse reference type
//! - [`parsing`] - Parsing utilities for USFM attributes
//! - [`error`] - Error types
//!
//! # Key Types
//!
//! ## Entry Types
//!
//! - [`InternalBibleEntry`] - A single line of Bible text with multiple levels:
//!   - Original text (full USFM)
//!   - Adjusted text (notes removed)
//!   - Clean text (formatting removed)
//! - [`InternalBibleExtra`] - An extracted annotation (footnote, cross-ref, etc.)
//!
//! ## Collections
//!
//! - [`InternalBibleEntryList`] - Collection of entries (the processed lines of a book)
//! - [`InternalBibleExtraList`] - Collection of extras for an entry
//!
//! ## References
//!
//! - [`ChapterVerse`] - A chapter:verse reference handling special cases like:
//!   - Introduction (chapter `-1`)
//!   - Verse suffixes (`17a`, `17b`)
//!   - Verse ranges (`17-25`)
//!   - Verse lists (`5,6,7`)
//!
//! ## Indexes
//!
//! - [`InternalBibleBookCVIndex`] - Fast verse lookup by chapter:verse
//! - [`InternalBibleBookSectionIndex`] - Section-based lookup for TOC navigation
//!
//! # Example
//!
//! ```
//! use bos_internals::{
//!     InternalBibleEntry, InternalBibleEntryList,
//!     InternalBibleExtra, InternalBibleExtraList,
//!     ExtraType, ChapterVerse,
//! };
//!
//! // Create entries
//! let mut entries = InternalBibleEntryList::new();
//! entries.push(InternalBibleEntry::simple("c", "1"));
//! entries.push(InternalBibleEntry::simple("v", "1"));
//! entries.push(InternalBibleEntry::simple("v~", "In the beginning..."));
//!
//! // Create a verse reference
//! let cv = ChapterVerse::new("1", "1");
//! assert_eq!(cv.chapter(), "1");
//! assert_eq!(cv.verse(), "1");
//!
//! // Create an extra (footnote)
//! let extra = InternalBibleExtra::new(
//!     ExtraType::Footnote,
//!     5,
//!     r"\fr 1:1 \ft Note text",
//!     "Note text",
//! ).unwrap();
//! ```
//!
//! # Feature Flags
//!
//! - `python` - Enable Python bindings via PyO3

// Re-export core modules
pub mod annotations;
pub mod chapter_verse;
pub mod checking;
pub mod companion_links;
pub mod discovery;
pub mod discovery_filenames;
pub mod format_discovery;
pub mod entry;
pub mod entry_lists;
pub mod entry_extras;
pub mod error;
pub mod esfm;
pub mod indexes;
pub mod inline_markup;
pub mod io;
pub mod bos_markers;
pub mod marker_ids;
pub mod ml_writer;
pub mod nesting;
pub mod note_origins;
pub mod notes;
pub mod osis;
pub mod osis_not_kept;
pub mod parsing;
pub mod processing;
pub mod published_numbers;
pub mod rkyv_with;
pub mod serialization;
pub mod strongs;
pub mod word_links;
pub mod word_tables;
pub mod xml_file;
pub mod export;

// Re-export commonly used types at crate root
pub use chapter_verse::ChapterVerse;
pub use discovery::{
    AggregateDiscoveryResults, BibleDiscoveryResults, BookDiscoveryResults, discover_book,
    discover_bible,
};
pub use format_discovery::{detect_bibles, BibleFormat, DetectedBible};
pub use entry::{InternalBibleEntry, InternalBibleExtra};
pub use entry_lists::InternalBibleEntryList;
pub use entry_extras::InternalBibleExtraList;
pub use error::{BosError, IndexError, LookupError, ParseError, ValidationError};
pub use indexes::{CVIndexEntry, InternalBibleBookCVIndex, InternalBibleBookSectionIndex, SectionIndexEntry};
pub use bos_markers::ExtraType;
pub use marker_ids::MarkerId;
pub use parsing::{
    UsfmFigureAttributes, WordWithAttributes, abbreviate, get_positive_leading_int,
    get_small_leading_int, parse_figure_attributes, parse_word_attributes,
    strip_word_ends_punctuation,
};
pub use processing::{ObjectType, ProcessLinesOptions, process_lines};
pub use export::{export_to_text, export_to_html5, FigureHtml};


use std::sync::atomic::{AtomicU8, AtomicBool, Ordering};

// A global atomic variable in Rust
pub static VERBOSITY_LEVEL: AtomicU8 = AtomicU8::new(2);
pub static STRICT_CHECKING_FLAG: AtomicBool = AtomicBool::new(false);
pub static DEBUG_FLAG: AtomicBool = AtomicBool::new(false);
/// Mission-critical mode: keep going despite formatting and other errors, even if that means changing the data (e.g., ili3 -> ili2)
pub static MISSION_CRITICAL_FLAG: AtomicBool = AtomicBool::new(false);

pub fn set_verbosity_level(level: u8) {
    // Store the level (0-4) using Relaxed ordering (fastest)
    VERBOSITY_LEVEL.store(level, Ordering::Relaxed);
}
pub fn get_verbosity_level() -> u8 {
    VERBOSITY_LEVEL.load(Ordering::Relaxed)
}

pub fn set_strict_checking_flag(value: bool) {
    STRICT_CHECKING_FLAG.store(value, Ordering::Relaxed);
}
pub fn have_strict_checking_flag() -> bool {
    STRICT_CHECKING_FLAG.load(Ordering::Relaxed)
}

pub fn set_mission_critical_flag(value: bool) {
    MISSION_CRITICAL_FLAG.store(value, Ordering::Relaxed);
}
pub fn have_mission_critical_flag() -> bool {
    MISSION_CRITICAL_FLAG.load(Ordering::Relaxed)
}

pub fn set_debug_flag(value: bool) {
    DEBUG_FLAG.store(value, Ordering::Relaxed);
}
pub fn have_debug_flag() -> bool {
    DEBUG_FLAG.load(Ordering::Relaxed)
}

// Internal Rust macro for displaying user messages based on verbosity level
#[macro_export]
macro_rules! verbosity_println {
    ($level:expr, $($arg:tt)*) => {
        if crate::get_verbosity_level() >= $level {
            println!($($arg)*);
        }
    };
}

