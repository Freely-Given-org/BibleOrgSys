//! High-performance Bible serialization using rkyv.

use std::fs::File;
use std::io::{Write, Read, BufWriter};
use std::path::Path;
use rkyv::{Archive, Serialize, Deserialize};
use crate::entry_lists::InternalBibleEntryList;
use crate::indexes::cv_index::{CVIndexEntry, InternalBibleBookCVIndex};
use crate::indexes::section_index::{SectionIndexEntry, InternalBibleBookSectionIndex};
use crate::chapter_verse::ChapterVerse;
use indexmap::IndexMap;
use crate::error::BosError;

// v4 widened the CV index entry count from u8 to u16.
//  The archived layout only differs in what was a zeroed padding byte, so v3 files are still read correctly.
// v5 saves the extras (footnote, cross-reference, etc.) indexes as character offsets into the adjusted text.
//  v3 and v4 files saved them as UTF-8 byte offsets, so they're converted when they're loaded.
const BOS_BIBLE_VERSION: u32 = 5;
const FIRST_CHAR_INDEXED_EXTRAS_BOS_BIBLE_VERSION: u32 = 5;
const OLDEST_READABLE_BOS_BIBLE_VERSION: u32 = 3;

/// Structure representing a serialized Bible book.
#[derive(Archive, Serialize, Deserialize)]
pub struct BOSBibleFile {
    pub version: u32,
    pub work_name: String,
    pub bos_book_code: String,
    pub entries: InternalBibleEntryList,
    pub cv_index_data: Option<IndexMap<ChapterVerse, CVIndexEntry>>,
    pub section_index_data: Option<IndexMap<ChapterVerse, SectionIndexEntry>>,
}

/// Save a Bible book and its indexes to a binary file.
pub fn save_bos_bible<P: AsRef<Path>>(
    path: P,
    work_name: &str,
    bos_book_code: &str,
    entries: InternalBibleEntryList,
    cv_index: Option<&InternalBibleBookCVIndex>,
    section_index: Option<&InternalBibleBookSectionIndex>,
) -> Result<(), BosError> {
    let file_data = BOSBibleFile {
        version: BOS_BIBLE_VERSION,
        work_name: work_name.to_string(),
        bos_book_code: bos_book_code.to_string(),
        entries,
        cv_index_data: cv_index.map(|idx| idx.index_data().clone()),
        section_index_data: section_index.map(|idx| idx.index_data().clone()),
    };

    let bytes = rkyv::to_bytes::<rkyv::rancor::Error>(&file_data).map_err(|e| {
        crate::error::BosError::Parse(crate::error::ParseError::Generic(format!("Serialization error: {}", e)))
    })?;

    let file = File::create(path).map_err(BosError::Io)?;
    let mut writer = BufWriter::new(file);
    writer.write_all(&bytes).map_err(BosError::Io)?;
    Ok(())
}

/// Load a Bible book from a binary file.
pub fn load_bos_bible<P: AsRef<Path>+Clone>(path: P) -> Result<BOSBibleFile, BosError> {
    let mut file = File::open(path.clone()).map_err(BosError::Io)?;
    let mut bytes = Vec::new();
    file.read_to_end(&mut bytes).map_err(BosError::Io)?;

    let mut deserialized = rkyv::from_bytes::<BOSBibleFile, rkyv::rancor::Error>(&bytes).map_err(|e| {
        crate::error::BosError::Parse(crate::error::ParseError::Generic(format!("Deserialization error: {}", e)))
    })?;

    if !(OLDEST_READABLE_BOS_BIBLE_VERSION..=BOS_BIBLE_VERSION).contains(&deserialized.version) {
        return Err(BosError::Parse(crate::error::ParseError::Generic(format!(
            "{} was saved in format {}, but this version of BibleOrgSys can only load formats {OLDEST_READABLE_BOS_BIBLE_VERSION} to {BOS_BIBLE_VERSION}",
            path.as_ref().display(), deserialized.version))));
    }
    if deserialized.version < FIRST_CHAR_INDEXED_EXTRAS_BOS_BIBLE_VERSION {
        for entry in deserialized.entries.iter_mut() {
            entry.convert_extras_byte_indexes_to_char_indexes();
        }
    }
    deserialized.entries.remove_word_numbers_from_clean_text();
    
    Ok(deserialized)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Files from versions that we don't know must give an error (and not a panic or nonsense)
    #[test]
    fn test_unknown_versions() {
        let path = std::env::temp_dir().join(format!("BOSSerializationTest{}.bin", std::process::id()));
        for (version, expect_ok) in [(OLDEST_READABLE_BOS_BIBLE_VERSION - 1, false), (OLDEST_READABLE_BOS_BIBLE_VERSION, true),
                                     (BOS_BIBLE_VERSION, true), (BOS_BIBLE_VERSION + 1, false)] {
            let file_data = BOSBibleFile { version, work_name: "Test".to_string(), bos_book_code: "MRK".to_string(),
                                           entries: InternalBibleEntryList::new(), cv_index_data: None, section_index_data: None };
            std::fs::write(&path, rkyv::to_bytes::<rkyv::rancor::Error>(&file_data).unwrap()).unwrap();
            let result = load_bos_bible(&path);
            std::fs::remove_file(&path).unwrap();
            assert_eq!(result.is_ok(), expect_ok, "version {version}");
            if let Err(error) = result { assert!(error.to_string().contains(&format!("format {version},")), "{error}"); }
        }
    }
}
