//! Bible Organisational System - Main crate with Python bindings.
//!
//! This crate provides the main entry point for the Bible Organisational System
//! Rust implementation, including Python bindings via PyO3.
//!
//! The core internals are provided by the `bos-internals` crate.

/// Use a faster/scalable allocator for this cdylib's Rust allocations when the
/// `allocator-mimalloc` cargo feature is enabled (default: off). This module
/// holds the bulk of the in-memory Bible data, so its allocator choice matters.
#[cfg(feature = "allocator-mimalloc")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

pub mod annotation_bindings;
pub mod cv_index_bindings;
pub mod checking_bindings;
pub mod discovery_bindings;
pub mod extras_bindings;
pub mod io_bindings;
pub mod ml_writer_bindings;
pub mod osis_bindings;
mod pickle_state;
pub mod parsing_bindings;
pub mod processing_bindings;
pub mod section_index_bindings;
pub mod serialization_bindings;
pub mod xml_file_bindings;
pub mod export_bindings;

// Re-export everything from bos-internals for convenience
pub use bos_internals::*;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_chapter_verse() {
        let cv = ChapterVerse::new("1", "1");
        assert_eq!(cv.chapter(), "1");
        assert_eq!(cv.verse(), "1");
    }

    #[test]
    fn test_entry_list() {
        let mut entries = InternalBibleEntryList::new();
        entries.push(InternalBibleEntry::simple("c", "1"));
        assert_eq!(entries.len(), 1);
    }
}
