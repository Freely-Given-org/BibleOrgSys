//! Bible format discovery logic.
//!
//! This module provides logic for identifying various Bible formats in a given folder
//! or its subdirectories. It is intended to be faster than the original Python
//! implementation by using a single directory scan and parallel processing.

use std::fs;
use std::path::{Path, PathBuf};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use std::io::{BufRead, BufReader};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum BibleFormat {
    Pickled,
    TheWord,
    MySword,
    ESword,
    ESwordCommentary,
    MyBible,
    PalmDB,
    GoBible,
    Sword,
    Unbound,
    Drupal,
    YET,
    ESFM,
    PTX7,
    PTX8,
    ScriptureBurrito,
    USFM,
    USFM2,
    DBL,
    USX,
    USFX,
    OSIS,
    OpenSong,
    Zefania,
    Haggai,
    RoundtripXML,
    Beblia,
    BibleQuote,
    VerseView,
    CSV,
    Forge,
    VPL,
    BCV,
    EasyWorship,
    EPUB,
    PierceOnline,
}

impl BibleFormat {
    pub fn name(&self) -> &'static str {
        match self {
            BibleFormat::Pickled => "pickled Bible",
            BibleFormat::TheWord => "theWord Bible",
            BibleFormat::MySword => "MySword Bible",
            BibleFormat::ESword => "e-Sword Bible",
            BibleFormat::ESwordCommentary => "e-Sword Commentary",
            BibleFormat::MyBible => "MyBible Bible",
            BibleFormat::PalmDB => "PalmDB Bible",
            BibleFormat::GoBible => "GoBible Bible",
            BibleFormat::Sword => "Sword Bible",
            BibleFormat::Unbound => "Unbound Bible",
            BibleFormat::Drupal => "Drupal Bible",
            BibleFormat::YET => "YET Bible",
            BibleFormat::ESFM => "ESFM Bible",
            BibleFormat::PTX7 => "PTX7 Bible",
            BibleFormat::PTX8 => "PTX8 Bible",
            BibleFormat::ScriptureBurrito => "SB Bible",
            BibleFormat::USFM => "USFM Bible",
            BibleFormat::USFM2 => "USFM2 Bible",
            BibleFormat::DBL => "DBL Bible",
            BibleFormat::USX => "USX XML Bible",
            BibleFormat::USFX => "USFX XML Bible",
            BibleFormat::OSIS => "OSIS XML Bible",
            BibleFormat::OpenSong => "OpenSong XML Bible",
            BibleFormat::Zefania => "Zefania XML Bible",
            BibleFormat::Haggai => "Haggai XML Bible",
            BibleFormat::RoundtripXML => "Roundtrip XML Bible",
            BibleFormat::Beblia => "Beblia XML Bible",
            BibleFormat::BibleQuote => "BibleQuote Bible",
            BibleFormat::VerseView => "VerseView XML Bible",
            BibleFormat::CSV => "CSV Bible",
            BibleFormat::Forge => "Forge Bible",
            BibleFormat::VPL => "VPL Bible",
            BibleFormat::BCV => "BCV Bible",
            BibleFormat::EasyWorship => "EasyWorship Bible",
            BibleFormat::EPUB => "EPUB Bible",
            BibleFormat::PierceOnline => "Pierce Online Bible",
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DetectedBible {
    pub format: BibleFormat,
    pub path: PathBuf,
    pub name: String,
    pub confidence: u8, // 0-100
}

/// Metadata about a directory to avoid multiple scans.
pub struct DirectoryScan {
    pub path: PathBuf,
    pub files: Vec<String>,
    pub folders: Vec<String>,
}

impl DirectoryScan {
    pub fn scan(path: &Path) -> Self {
        let mut files = Vec::new();
        let mut folders = Vec::new();
        if let Ok(entries) = fs::read_dir(path) {
            for entry in entries.flatten() {
                let name = entry.file_name().to_string_lossy().to_string();
                if let Ok(ft) = entry.file_type() {
                    if ft.is_dir() {
                        folders.push(name);
                    } else if ft.is_file() {
                        files.push(name);
                    }
                }
            }
        }
        DirectoryScan {
            path: path.to_path_buf(),
            files,
            folders,
        }
    }
}

/// Main entry point for detecting Bibles in a folder and its subdirectories (1 level deep).
pub fn detect_bibles(root: &Path, strict: bool) -> Vec<DetectedBible> {
    let root_scan = DirectoryScan::scan(root);
    let mut results = Vec::new();

    // 1. Check root
    results.extend(check_scan(&root_scan, strict));

    // 2. Check subfolders (1 level deep)
    let sub_results: Vec<DetectedBible> = root_scan.folders.par_iter()
        .filter(|f| !is_commonly_ignored(f))
        .flat_map(|f| {
            let sub_path = root.join(f);
            let sub_scan = DirectoryScan::scan(&sub_path);
            check_scan(&sub_scan, strict)
        })
        .collect();
    
    results.extend(sub_results);
    results
}

fn is_commonly_ignored(name: &str) -> bool {
    matches!(name, ".git" | ".hg" | ".gitignore" | ".github" | "__MACOSX" | "__pycache__" | ".venv")
}

fn check_scan(scan: &DirectoryScan, strict: bool) -> Vec<DetectedBible> {
    let mut detected = Vec::new();

    if let Some(res) = check_pickled(scan, strict) { detected.push(res); }
    if let Some(res) = check_mysword(scan, strict) { detected.push(res); }
    if let Some(res) = check_theword(scan, strict) { detected.push(res); }
    if let Some(res) = check_esword(scan, strict) { detected.push(res); }
    if let Some(res) = check_mybible(scan, strict) { detected.push(res); }
    if let Some(res) = check_palmdb(scan, strict) { detected.push(res); }
    if let Some(res) = check_gobible(scan, strict) { detected.push(res); }
    if let Some(res) = check_sword(scan, strict) { detected.push(res); }
    if let Some(res) = check_extension(scan, ".EWB", BibleFormat::EasyWorship) { detected.push(res); }
    if let Some(res) = check_extension(scan, ".EPUB", BibleFormat::EPUB) { detected.push(res); }
    if let Some(res) = check_pierce_online(scan) { detected.push(res); }
    if let Some(res) = check_yet(scan, strict) { detected.push(res); }
    let ptx7 = check_ptx7(scan, strict);
    let ptx8 = check_ptx8(scan, strict);
    let is_paratext = ptx7.is_some() || ptx8.is_some();
    if let Some(res) = ptx7 { detected.push(res); }
    if let Some(res) = ptx8 { detected.push(res); }
    if let Some(res) = check_esfm(scan, strict) { detected.push(res); }
    if let Some(res) = check_forge(scan, strict) { detected.push(res); }
    if let Some(res) = check_scripture_burrito(scan, strict) { detected.push(res); }
    if let Some(res) = check_dbl(scan, strict) { detected.push(res); }
    // A Paratext project contains USFM files but should be opened as PTX7/8
    if !is_paratext {
        if let Some(res) = check_usfm(scan, strict) { detected.push(res); }
    }
    if let Some(res) = check_usx(scan, strict) { detected.push(res); }
    if let Some(res) = check_usfx(scan, strict) { detected.push(res); }
    if let Some(res) = check_osis(scan, strict) { detected.push(res); }
    if let Some(res) = check_roundtrip_xml(scan, strict) { detected.push(res); }
    if let Some(res) = check_beblia(scan, strict) { detected.push(res); }
    if let Some(res) = check_biblequote(scan, strict) { detected.push(res); }
    if let Some(res) = check_opensong(scan, strict) { detected.push(res); }
    if let Some(res) = check_zefania(scan, strict) { detected.push(res); }
    if let Some(res) = check_haggai(scan, strict) { detected.push(res); }
    if let Some(res) = check_verseview(scan, strict) { detected.push(res); }
    if let Some(res) = check_drupal(scan, strict) { detected.push(res); }
    if let Some(res) = check_bcv(scan, strict) { detected.push(res); }
    if let Some(res) = check_csv(scan, strict) { detected.push(res); }
    if let Some(res) = check_vpl(scan, strict) { detected.push(res); }
    if let Some(res) = check_unbound(scan, strict) { detected.push(res); }

    detected
}

/// Detects a format that's identified by its filename extension (which must be given in UPPER CASE).
fn check_extension(scan: &DirectoryScan, extension: &str, format: BibleFormat) -> Option<DetectedBible> {
    scan.files.iter().find(|f| f.to_uppercase().ends_with(extension)).map(|f| DetectedBible {
        format,
        path: scan.path.clone(),
        name: f.clone(),
        confidence: 100,
    })
}

/// Detects a folder containing a Larry Pierce "Online Bible" module (but not a dictionary or commentary, etc.)
///     (the same as isOnlineBibleFolder in PierceOnlineBible.py).
fn check_pierce_online(scan: &DirectoryScan) -> Option<DetectedBible> {
    let find = |name: &str| scan.files.iter().find(|f| f.eq_ignore_ascii_case(name));
    find("Text.Dat")?;
    find("TextNdx.Dat")?;
    let bytes = fs::read(scan.path.join(find("Version.Dat")?)).ok()?;
    // There's a flag for modules which aren't Bibles, and all Bibles have the 31,102 KJV verses
    if bytes.len() < 0x590 || bytes[0] != 8 || bytes[0x576] != 0 || u16::from_le_bytes([bytes[0x58a], bytes[0x58b]]) != 31_102 { return None; }
    Some(DetectedBible {
        format: BibleFormat::PierceOnline,
        path: scan.path.clone(),
        name: scan.path.file_name().map(|n| n.to_string_lossy().to_string()).unwrap_or_default(),
        confidence: 100,
    })
}

/// Reads the first few lines of a text file (without any Byte Order Mark).
fn read_first_lines(path: &Path, count: usize) -> Vec<String> {
    let Ok(file) = fs::File::open(path) else { return Vec::new(); };
    let mut lines: Vec<String> = BufReader::new(file).lines().take(count).map_while(Result::ok).collect();
    if let Some(first) = lines.first_mut() {
        if let Some(rest) = first.strip_prefix('\u{feff}') { *first = rest.to_string(); }
    }
    lines
}

/// Is this a line like `Ge 1:1 In the beginning` or `41001001<tab>In the beginning`
///         or `Genesis 1:1<tab>In the beginning` (from BibleHub.com -- the text can be empty if there's no OT)
///     (the same as _detectVPLType in VPLBible.py)?
fn is_vpl_line(line: &str) -> bool {
    if line.starts_with("Genesis 1:1\t") { return true; }
    let Some((first, rest)) = line.split_once([' ', '\t']) else { return false; };
    if first.len() == 8 && first.chars().all(|c| c.is_ascii_digit()) { return true; }
    if !(2..=5).contains(&first.chars().count()) || !first.chars().all(char::is_alphanumeric) { return false; }
    let Some((chapter, verse)) = rest.split([' ', '\t']).next().unwrap_or("").split_once([':', '.']) else { return false; };
    let is_number = |s: &str| (1..=3).contains(&s.len()) && s.chars().all(|c| c.is_ascii_digit());
    is_number(chapter) && verse.split(['-', '–', ',']).all(is_number)
}

fn check_pickled(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if let Some(f) = scan.files.iter().find(|f| f.to_uppercase().ends_with(".PICKLE")) {
        return Some(DetectedBible {
            format: BibleFormat::Pickled,
            path: scan.path.clone(),
            name: f.clone(),
            confidence: 100,
        });
    }
    None
}

/// Detects a folder of USFM book files (with a valid `\id` line near the top).
///
/// It's a USFM (3) Bible if any book file declares `\usfm 3` near the top,
/// otherwise it's a USFM2 Bible. ESFM files (starting with `\esfm`) are left for check_esfm.
fn check_usfm(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    let mut first_id: Option<String> = None;
    for f in &scan.files {
        let upper = f.to_uppercase();
        if is_ignored_extension(&upper) { continue; }
        if !(upper.ends_with(".USFM") || upper.ends_with(".SFM") || upper.ends_with(".SCP") || upper.ends_with(".TXT")) { continue; }
        let path = scan.path.join(f);
        let Some(id) = crate::discovery_filenames::get_code_from_usfm_id_line(&path) else { continue; };
        let Ok(file) = fs::File::open(&path) else { continue; };
        let mut is_esfm = false;
        let mut is_usfm3 = false;
        for (i, line_res) in BufReader::new(file).lines().take(5).enumerate() {
            let Ok(line) = line_res else { break; };
            let l = line.trim_start_matches('\u{feff}').to_lowercase();
            if i == 0 && l.starts_with("\\esfm") { is_esfm = true; break; }
            if l.starts_with("\\usfm 3") || l.starts_with("\\usfm3") { is_usfm3 = true; break; }
        }
        if is_esfm { continue; }
        if is_usfm3 {
            return Some(DetectedBible {
                format: BibleFormat::USFM,
                path: scan.path.clone(),
                name: id.to_string(),
                confidence: 100,
            });
        }
        if first_id.is_none() { first_id = Some(id.to_string()); }
    }
    first_id.map(|id| DetectedBible {
        format: BibleFormat::USFM2,
        path: scan.path.clone(),
        name: id,
        confidence: 90, // No version declared so slightly less sure
    })
}

/// Paratext 7 project files (UPPER-CASE) that suggest (or exclude) a PTX7 project.
const PTX7_MARKER_FILENAMES: &[&str] = &["AUTOCORRECT.TXT", "BOOKNAMES.XML", "CHECKINGSTATUS.XML", "COMMENTTAGS.XML",
    "LEXICON.XML", "PRINTDRAFTCONFIGBASIC.XML", "PROJECTUSERS.XML",
    "PROJECTUSERFIELDS.XML", "SPELLINGSTATUS.XML", "USFM-COLOR.STY"];
const PTX7_EXCLUDE_FILENAMES: &[&str] = &["LICENSE.JSON", "PROJECTUSERACCESS.XML", "SETTINGS.XML", "TERMRENDERINGS.XML", "UNIQUE.ID"];
const PTX7_MARKER_FILE_EXTENSIONS: &[&str] = &[".SSF", ".VRS", ".LDS"];
const PTX7_EXCLUDE_FILE_EXTENSIONS: &[&str] = &[".LDML"];
const PTX7_MARKER_THRESHOLD: i32 = 3;

/// Detects a Paratext 7 project folder (scored the same way as the Python PTX7BibleFileCheck).
fn check_ptx7(scan: &DirectoryScan, strict: bool) -> Option<DetectedBible> {
    let mut score = 0;
    for f in &scan.files {
        let upper = f.to_uppercase();
        if PTX7_MARKER_FILENAMES.contains(&upper.as_str()) { score += 1; }
        else if PTX7_EXCLUDE_FILENAMES.contains(&upper.as_str()) { score -= 2; }
        if PTX7_MARKER_FILE_EXTENSIONS.iter().any(|ext| upper.ends_with(ext)) { score += 1; }
        if PTX7_EXCLUDE_FILE_EXTENSIONS.iter().any(|ext| upper.ends_with(ext)) { score -= 2; }
    }
    if score < PTX7_MARKER_THRESHOLD { return None; }
    // Must also contain some USFM books
    let usfm = check_usfm(scan, strict)?;
    Some(DetectedBible {
        format: BibleFormat::PTX7,
        path: scan.path.clone(),
        name: usfm.name,
        confidence: 100,
    })
}

fn check_usx(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        if f.to_uppercase().ends_with(".USX") {
            let path = scan.path.join(f);
            if let Some(id) = crate::discovery_filenames::get_code_from_usx_xml(&path) {
                return Some(DetectedBible {
                    format: BibleFormat::USX,
                    path: scan.path.clone(),
                    name: id.to_string(),
                    confidence: 100,
                });
            }
        }
    }
    None
}

fn check_mysword(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if let Some(f) = scan.files.iter().find(|f| {
        let u = f.to_uppercase();
        // MySword commentaries, dictionaries, books, and journals have names like X.cmt.mybible
        u.ends_with(".MYBIBLE") && ![".CMT.MYBIBLE", ".DCT.MYBIBLE", ".BOK.MYBIBLE", ".JOR.MYBIBLE"].iter().any(|ending| u.ends_with(ending))
    }) {
        return Some(DetectedBible {
            format: BibleFormat::MySword,
            path: scan.path.clone(),
            name: f.clone(),
            confidence: 100,
        });
    }
    None
}

fn check_theword(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if let Some(f) = scan.files.iter().find(|f| {
        let u = f.to_uppercase();
        u.ends_with(".ONT") || u.ends_with(".OT") || u.ends_with(".NT") || u.ends_with(".BBL")
    }) {
        return Some(DetectedBible {
            format: BibleFormat::TheWord,
            path: scan.path.clone(),
            name: f.clone(),
            confidence: 90,
        });
    }
    None
}

fn check_osis(scan: &DirectoryScan, strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        let u = f.to_uppercase();
        if u.ends_with(".OSIS") || u.ends_with(".XML") {
            if strict {
                if let Ok(file) = fs::File::open(scan.path.join(f)) {
                    let reader = BufReader::new(file);
                    for line_res in reader.lines().take(5) {
                        if let Ok(line) = line_res {
                            if line.contains("<osis") {
                                return Some(DetectedBible {
                                    format: BibleFormat::OSIS,
                                    path: scan.path.clone(),
                                    name: f.clone(),
                                    confidence: 100,
                                });
                            }
                        }
                    }
                }
            } else if u.ends_with(".OSIS") {
                return Some(DetectedBible {
                    format: BibleFormat::OSIS,
                    path: scan.path.clone(),
                    name: f.clone(),
                    confidence: 80,
                });
            }
        }
    }
    None
}

fn check_scripture_burrito(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if scan.files.iter().any(|f| f == "metadata.json") && scan.folders.iter().any(|f| f == "ingredients") {
        return Some(DetectedBible {
            format: BibleFormat::ScriptureBurrito,
            path: scan.path.clone(),
            name: "Scripture Burrito".to_string(),
            confidence: 100,
        });
    }
    None
}

fn check_dbl(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    let has_usx_folder = |folders: &[String]| folders.iter().any(|f| f.starts_with("USX_") || f == "USX");
    // Bundles from DBL metadata version 2.1 on have the USX_1 folder inside a release folder
    if scan.files.iter().any(|f| f.to_lowercase() == "metadata.xml")
    && (has_usx_folder(&scan.folders)
        || scan.folders.iter().any(|f| f.to_lowercase() == "release" && has_usx_folder(&DirectoryScan::scan(&scan.path.join(f)).folders))) {
        return Some(DetectedBible {
            format: BibleFormat::DBL,
            path: scan.path.clone(),
            name: "DBL Bundle".to_string(),
            confidence: 100,
        });
    }
    None
}

fn check_mybible(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if let Some(f) = scan.files.iter().find(|f| {
        let u = f.to_uppercase();
        // Other databases that come with a MyBible Bible have names like X.dictionary.SQLite3
        u.ends_with(".SQLITE3") && ![".DICTIONARY.", ".COMMENTARIES.", ".CROSSREFERENCES.", ".SUBHEADINGS.", ".DEVOTIONS.", ".PLAN.", ".WORDS."].iter().any(|part| u.contains(part))
    }) {
        return Some(DetectedBible {
            format: BibleFormat::MyBible,
            path: scan.path.clone(),
            name: f.clone(),
            confidence: 90,
        });
    }
    None
}

fn check_esword(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if let Some(f) = scan.files.iter().find(|f| f.to_uppercase().ends_with(".BBLX")) {
        return Some(DetectedBible {
            format: BibleFormat::ESword,
            path: scan.path.clone(),
            name: f.clone(),
            confidence: 100,
        });
    }
    if let Some(f) = scan.files.iter().find(|f| {
        let u = f.to_uppercase();
        u.ends_with(".CMTI") || u.ends_with(".CMTX")
    }) {
        return Some(DetectedBible {
            format: BibleFormat::ESwordCommentary,
            path: scan.path.clone(),
            name: f.clone(),
            confidence: 100,
        });
    }
    None
}

fn check_zefania(scan: &DirectoryScan, strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        if f.to_uppercase().ends_with(".XML") {
            if strict {
                if let Ok(file) = fs::File::open(scan.path.join(f)) {
                    let first_lines: Vec<String> = BufReader::new(file).lines().take(40).map_while(Result::ok).collect();
                    if !first_lines.iter().any(|line| is_haggai_line(line)) {
                        for line in first_lines.iter().take(10) {
                            if line.contains("<XMLBIBLE") {
                                return Some(DetectedBible {
                                    format: BibleFormat::Zefania,
                                    path: scan.path.clone(),
                                    name: f.clone(),
                                    confidence: 100,
                                });
                            }
                        }
                    }
                }
            }
        }
    }
    None
}

fn check_opensong(scan: &DirectoryScan, strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        // OpenSong Bibles usually don't have a filename extension at all, e.g., KJV or NIV (but some have .xmm)
        if f.to_uppercase().ends_with(".XML") || f.to_uppercase().ends_with(".XMM") || !f.contains('.') {
            if strict {
                if let Ok(file) = fs::File::open(scan.path.join(f)) {
                    let first_lines: Vec<String> = BufReader::new(file).lines().take(30).map_while(Result::ok).collect();
                    // Roundtrip XML and Beblia XML Bibles also have a <bible> root element
                    let is_other_format = first_lines.iter().any(|line| {
                        line.contains("urn:BibleMultiConverter.RoundtripXML") || line.contains("<testament") || line.contains("<book ")
                    });
                    if !is_other_format && first_lines.iter().take(10).any(|line| line.contains("<bible")) {
                        return Some(DetectedBible {
                            format: BibleFormat::OpenSong,
                            path: scan.path.clone(),
                            name: f.clone(),
                            confidence: 100,
                        });
                    }
                }
            }
        }
    }
    None
}

fn check_sword(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if scan.folders.iter().any(|f| f == "mods.d") && scan.folders.iter().any(|f| f == "modules") {
        return Some(DetectedBible {
            format: BibleFormat::Sword,
            path: scan.path.clone(),
            name: "Sword Module".to_string(),
            confidence: 100,
        });
    }
    None
}

/// Detects a folder containing an Unbound Bible (the same as UnboundBibleFileCheck in UnboundBible.py),
///     e.g., `asv_utf8.txt` which starts with `#THE UNBOUND BIBLE (www.unboundbible.org)`.
///
/// The folder often also contains `asv_utf8_mapped_to_NRSVA.txt`, etc., but they're not separate Bibles.
fn check_unbound(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    scan.files.iter()
        .find(|f| f.ends_with("_utf8.txt")
            && read_first_lines(&scan.path.join(f), 1).first().is_some_and(|line| line.trim_end().starts_with("#THE UNBOUND BIBLE")))
        .map(|f| DetectedBible {
            format: BibleFormat::Unbound,
            path: scan.path.clone(),
            name: f.clone(),
            confidence: 100,
        })
}

fn check_csv(scan: &DirectoryScan, strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        let u = f.to_uppercase();
        if u.ends_with(".CSV") || u.ends_with(".TSV") {
            if strict {
                if let Ok(file) = fs::File::open(scan.path.join(f)) {
                    let reader = BufReader::new(file);
                    for line_res in reader.lines().take(5) {
                        if let Ok(line) = line_res {
                            if line.contains("Book") && line.contains("Chapter") && line.contains("Verse") {
                                return Some(DetectedBible {
                                    format: BibleFormat::CSV,
                                    path: scan.path.clone(),
                                    name: f.clone(),
                                    confidence: 90,
                                });
                            }
                        }
                    }
                }
            } else {
                return Some(DetectedBible {
                    format: BibleFormat::CSV,
                    path: scan.path.clone(),
                    name: f.clone(),
                    confidence: 50,
                });
            }
        }
    }
    None
}

fn check_vpl(scan: &DirectoryScan, strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        let u = f.to_uppercase();
        if u.ends_with(".SPB") {
            if strict {
                if let Ok(file) = fs::File::open(scan.path.join(f)) {
                    let reader = BufReader::new(file);
                    if let Some(Ok(line)) = reader.lines().next() {
                        let mut bits = line.split('\t');
                        if bits.next() == Some("##spDataVersion:")
                            && bits.next().map(|version| version.trim()) == Some("1") {
                            return Some(DetectedBible {
                                format: BibleFormat::VPL,
                                path: scan.path.clone(),
                                name: f.clone(),
                                confidence: 90,
                            });
                        }
                    }
                }
            }
        } else if (u.ends_with(".VPL") || u.ends_with(".TXT")) && strict {
            let lines = read_first_lines(&scan.path.join(f), 4);
            if lines.iter().any(|line| is_vpl_line(line)) || lines.first().is_some_and(|line|
                    line.starts_with("# language_name:") || line == "Chapter 1"
                    || line.split_whitespace().next().is_some_and(bos_books_codes::is_valid_bos_book_code)) {
                return Some(DetectedBible {
                    format: BibleFormat::VPL,
                    path: scan.path.clone(),
                    name: f.clone(),
                    confidence: 70,
                });
            }
        }
    }
    None
}

fn check_yet(scan: &DirectoryScan, strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        if f.to_uppercase().ends_with(".YET") {
            if strict {
                if let Ok(file) = fs::File::open(scan.path.join(f)) {
                    let reader = BufReader::new(file);
                    if let Some(Ok(line)) = reader.lines().next() {
                        if line.starts_with("info\t") {
                            return Some(DetectedBible {
                                format: BibleFormat::YET,
                                path: scan.path.clone(),
                                name: f.clone(),
                                confidence: 100,
                            });
                        }
                    }
                }
            } else {
                return Some(DetectedBible {
                    format: BibleFormat::YET,
                    path: scan.path.clone(),
                    name: f.clone(),
                    confidence: 80,
                });
            }
        }
    }
    None
}

fn check_ptx8(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if scan.files.iter().any(|f| f == "Settings.xml") {
        return Some(DetectedBible {
            format: BibleFormat::PTX8,
            path: scan.path.clone(),
            name: "Paratext 8/9 Project".to_string(),
            confidence: 100,
        });
    }
    None
}

fn check_esfm(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        let upper = f.to_uppercase();
        if upper.ends_with(".ESFM") || upper.ends_with(".SFM") {
            // Either the first line is \esfm or (usually) there's a remark near the top like \rem ESFM v0.6 GEN
            let lines = read_first_lines(&scan.path.join(f), 6);
            if lines.first().is_some_and(|line| line.starts_with("\\esfm")) || lines.iter().any(|line| line.starts_with("\\rem ESFM ")) {
                return Some(DetectedBible {
                    format: BibleFormat::ESFM,
                    path: scan.path.clone(),
                    name: f.clone(),
                    confidence: 100,
                });
            }
        }
    }
    None
}

fn check_forge(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        if f.to_uppercase().ends_with(".TXT") {
            let path = scan.path.join(f);
            if read_first_lines(&path, 1).first().is_some_and(|line| line.starts_with("; TITLE:")) {
                return Some(DetectedBible {
                    format: BibleFormat::Forge,
                    path: scan.path.clone(),
                    name: f.clone(),
                    confidence: 100,
                });
            }
        }
    }
    None
}

fn check_usfx(scan: &DirectoryScan, strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        if f.to_uppercase().ends_with(".XML") {
            if strict {
                if let Ok(file) = fs::File::open(scan.path.join(f)) {
                    let reader = BufReader::new(file);
                    for line_res in reader.lines().take(5) {
                        if let Ok(line) = line_res {
                            if line.contains("<usfx") {
                                return Some(DetectedBible {
                                    format: BibleFormat::USFX,
                                    path: scan.path.clone(),
                                    name: f.clone(),
                                    confidence: 100,
                                });
                            }
                        }
                    }
                }
            }
        }
    }
    None
}

/// Haggai XML developed from Zefania XML so also has an XMLBIBLE root, but only Haggai has these.
fn is_haggai_line(line: &str) -> bool {
    line.to_lowercase().contains("haggai_") || line.contains("<format>Haggai XML") || line.contains("<PARAGRAPH>") || line.contains("<VERSE ")
}

fn check_haggai(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if let Some(f) = scan.files.iter().find(|f| {
        let upper = f.to_uppercase();
        upper.ends_with(".HAG") || upper.ends_with(".XML") && {
            let lines = read_first_lines(&scan.path.join(f), 40);
            lines.iter().any(|line| line.contains("<XMLBIBLE")) && lines.iter().any(|line| is_haggai_line(line))
        }
    }) {
        return Some(DetectedBible {
            format: BibleFormat::Haggai,
            path: scan.path.clone(),
            name: f.clone(),
            confidence: 100,
        });
    }
    None
}

fn check_roundtrip_xml(scan: &DirectoryScan, strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        if f.to_uppercase().ends_with(".XML") {
            if strict {
                if let Ok(file) = fs::File::open(scan.path.join(f)) {
                    let reader = BufReader::new(file);
                    for line_res in reader.lines().take(15) {
                        if let Ok(line) = line_res {
                            if line.contains("urn:BibleMultiConverter.RoundtripXML") {
                                return Some(DetectedBible {
                                    format: BibleFormat::RoundtripXML,
                                    path: scan.path.clone(),
                                    name: f.clone(),
                                    confidence: 100,
                                });
                            }
                        }
                    }
                }
            }
        }
    }
    None
}

fn check_beblia(scan: &DirectoryScan, strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        if f.to_uppercase().ends_with(".XML") {
            if strict {
                if let Ok(file) = fs::File::open(scan.path.join(f)) {
                    let reader = BufReader::new(file);
                    let mut has_bible = false;
                    let mut has_beblia_marker = false;
                    let mut has_opensong_marker = false;
                    let mut has_osis = false;
                    let mut has_roundtrip = false;
                    for line_res in reader.lines().take(30) {
                        if let Ok(line) = line_res {
                            let ll = line.to_lowercase();
                            if ll.contains("<bible") { has_bible = true; }
                            if ll.contains("<testament") { has_beblia_marker = true; }
                            if ll.contains("<book") && ll.contains(" number=") { has_beblia_marker = true; }
                            if ll.contains("<b name=") || ll.contains("<c n=") || ll.contains("<v n=") { has_opensong_marker = true; }
                            if ll.contains("<osis") || ll.contains("<osistext") { has_osis = true; }
                            if line.contains("urn:BibleMultiConverter.RoundtripXML") { has_roundtrip = true; }
                        }
                    }
                    if has_bible && has_beblia_marker && !has_opensong_marker && !has_osis && !has_roundtrip {
                        return Some(DetectedBible {
                            format: BibleFormat::Beblia,
                            path: scan.path.clone(),
                            name: f.clone(),
                            confidence: 100,
                        });
                    }
                }
            }
        }
    }
    None
}

fn check_biblequote(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        if f.to_lowercase() == "bibleqt.ini" {
            return Some(DetectedBible {
                format: BibleFormat::BibleQuote,
                path: scan.path.clone(),
                name: f.clone(),
                confidence: 100,
            });
        }
    }
    None
}

fn check_verseview(scan: &DirectoryScan, strict: bool) -> Option<DetectedBible> {
    for f in &scan.files {
        if f.to_uppercase().ends_with(".XML") {
            if strict {
                if let Ok(file) = fs::File::open(scan.path.join(f)) {
                    let reader = BufReader::new(file);
                    let mut lines = reader.lines();
                    let _line1 = lines.next().and_then(|r| r.ok()).unwrap_or_default();
                    let line2 = lines.next().and_then(|r| r.ok()).unwrap_or_default();
                    let line3 = lines.next().and_then(|r| r.ok()).unwrap_or_default();
                    if line2.contains("<bible>") && line3.contains("<fname>") {
                        return Some(DetectedBible {
                            format: BibleFormat::VerseView,
                            path: scan.path.clone(),
                            name: f.clone(),
                            confidence: 100,
                        });
                    }
                }
            }
        }
    }
    None
}

fn check_drupal(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if let Some(f) = scan.files.iter().find(|f| {
        let upper = f.to_uppercase();
        upper.ends_with(".BC")
            || upper.ends_with(".TXT") && read_first_lines(&scan.path.join(f), 1).first().is_some_and(|line| line.trim_end() == "*Bible")
    }) {
        return Some(DetectedBible {
            format: BibleFormat::Drupal,
            path: scan.path.clone(),
            name: f.clone(),
            confidence: 100,
        });
    }
    None
}

fn check_bcv(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if let Some(f) = scan.files.iter().find(|f| f.to_uppercase().ends_with(".BCV")) {
        return Some(DetectedBible {
            format: BibleFormat::BCV,
            path: scan.path.clone(),
            name: f.clone(),
            confidence: 100,
        });
    }
    None
}

fn check_palmdb(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if let Some(f) = scan.files.iter().find(|f| f.to_uppercase().ends_with(".PDB")) {
        return Some(DetectedBible {
            format: BibleFormat::PalmDB,
            path: scan.path.clone(),
            name: f.clone(),
            confidence: 100,
        });
    }
    None
}

fn check_gobible(scan: &DirectoryScan, _strict: bool) -> Option<DetectedBible> {
    if scan.files.iter().any(|f| f.to_uppercase().ends_with(".JAR")) && scan.files.iter().any(|f| f.to_uppercase().ends_with(".LDS")) {
        return Some(DetectedBible {
            format: BibleFormat::GoBible,
            path: scan.path.clone(),
            name: "GoBible".to_string(),
            confidence: 100,
        });
    }
    None
}

fn is_ignored_extension(upper: &str) -> bool {
    crate::discovery_filenames::EXTENSIONS_TO_IGNORE.iter().any(|ext| upper.ends_with(ext))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Make a fresh temporary folder containing the given (filename, contents) files.
    fn make_folder(name: &str, files: &[(&str, &str)]) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("bos_format_discovery_{}_{}", name, std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        for (filename, contents) in files {
            fs::write(dir.join(filename), contents).unwrap();
        }
        dir
    }

    fn formats(dir: &Path) -> Vec<BibleFormat> {
        check_scan(&DirectoryScan::scan(dir), true).iter().map(|d| d.format).collect()
    }

    #[test]
    fn unbound_bible_is_detected() {
        let header = "#THE UNBOUND BIBLE (www.unboundbible.org)\r\n#name\tEnglish: Test\r\n";
        let mapped = format!("\r\n{header}");
        for files in [
            vec![("test_utf8.txt", header)],
            vec![("Readme.txt", "Readme"), ("book_names.txt", "01O\tGenesis\r\n"), ("test.html", "<html></html>"), ("test_mapping_to_NRSVA.txt", "#columns\r\n"),
                 ("test_utf8.txt", header), ("test_utf8_mapped_to_NRSVA.txt", &mapped)],
        ] {
            let dir = make_folder("unbound", &files);
            assert_eq!(formats(&dir), vec![BibleFormat::Unbound]);
            let _ = fs::remove_dir_all(&dir);
        }
    }

    #[test]
    fn other_text_files_are_not_unbound() {
        let names = ["GEN.txt", "EXO.txt", "LEV.txt", "NUM.txt", "DEU.txt", "JOS.txt", "notes_utf8.txt"];
        let dir = make_folder("not_unbound", &names.map(|name| (name, "Just some notes\n")));
        assert!(!formats(&dir).contains(&BibleFormat::Unbound));
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn usfm3_declared_is_usfm() {
        let dir = make_folder("usfm3", &[("41MATtest.usfm", "\\id MAT Test\n\\usfm 3.0\n\\c 1\n\\v 1 Text\n"),
                                         ("42MRKtest.usfm", "\\id MRK Test\n\\c 1\n\\v 1 Text\n")]);
        assert_eq!(formats(&dir), vec![BibleFormat::USFM]);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn undeclared_is_usfm2() {
        let dir = make_folder("usfm2", &[("41MATtest.usfm", "\\id MAT Test\n\\c 1\n\\v 1 Text\n"),
                                         ("copr.htm", "<html></html>")]);
        assert_eq!(formats(&dir), vec![BibleFormat::USFM2]);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn esfm_is_not_usfm2() {
        let dir = make_folder("esfm", &[("MAT.ESFM.SFM", "\\esfm\n\\id MAT Test\n\\c 1\n\\v 1 Text\n")]);
        assert!(!formats(&dir).contains(&BibleFormat::USFM2));
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn spb_version_one_is_vpl() {
        let dir = make_folder("spb", &[("Bible_English_NIV_UK.spb",
                                        "##spDataVersion:\t1\n##Title:\tTest\n##Abbreviation:\tTST\n")]);
        assert_eq!(formats(&dir), vec![BibleFormat::VPL]);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn unsupported_spb_version_is_not_vpl() {
        let dir = make_folder("spbunsupported", &[("Test.spb",
                                                   "##spDataVersion:\t2\n##Title:\tTest\n")]);
        assert!(!formats(&dir).contains(&BibleFormat::VPL));
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn ptx7_project_is_only_ptx7() {
        let dir = make_folder("ptx7", &[("TST01GEN.SCP", "\\id GEN Test\n\\c 1\n\\v 1 Text\n"),
                                        ("TEST.SSF", "<ScriptureText></ScriptureText>"),
                                        ("BookNames.xml", "<BookNames/>"),
                                        ("usfm-color.sty", "")]);
        assert_eq!(formats(&dir), vec![BibleFormat::PTX7]);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn ptx8_project_is_not_also_usfm() {
        let dir = make_folder("ptx8", &[("01GENTST.SFM", "\\id GEN Test\n\\c 1\n\\v 1 Text\n"),
                                        ("Settings.xml", "<ScriptureText></ScriptureText>")]);
        assert_eq!(formats(&dir), vec![BibleFormat::PTX8]);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn our_own_exports_are_detected() {
        for (name, filename, contents, format) in [
            ("esfm", "01GENBibleWriter.ESFM", "\u{feff}\\id GEN Test\n\\usfm 3.0\n\\ide UTF-8\n\\rem ESFM v0.5 GEN\n\\c 1\n", BibleFormat::ESFM),
            ("haggai", "Test.xml", "<?xml version=\"1.0\"?>\n<XMLBIBLE xsi:noNamespaceSchemaLocation=\"haggai_20130620.xsd\">\n", BibleFormat::Haggai),
            ("zefania", "Test.xml", "<?xml version=\"1.0\"?>\n<XMLBIBLE biblename=\"Test\">\n<VERS vnumber=\"1\">", BibleFormat::Zefania),
            ("mybible", "export.SQLite3", "", BibleFormat::MyBible),
            ("drupal", "Bible.txt", "\u{feff}*Bible\n#shortname fullname language\n", BibleFormat::Drupal),
            ("forge", "Bible.txt", "\u{feff}; TITLE: Test\n", BibleFormat::Forge),
            ("easyworship", "export.ewb", "", BibleFormat::EasyWorship),
            ("epub", "export.epub", "", BibleFormat::EPUB),
            ("opensong", "KJV", "<?xml version=\"1.0\"?>\n<bible n=\"Test\">\n<b n=\"Genesis\">\n", BibleFormat::OpenSong),
            ("vplbcv", "Test.txt", "Ge 1:1 In the beginning\nGe 1:2-3 And\n", BibleFormat::VPL),
            ("vplbiblehub", "slt.txt", "\u{feff}SLT\nSmith's Literal Translation\nGenesis 1:1\tIn the beginning\n", BibleFormat::VPL),
            ("vplbiblehubnt", "blb.txt", "Berean Literal Bible, Copyright\t\nThis is a draft.\t\nVerse\tBerean Literal Bible\nGenesis 1:1\t\n", BibleFormat::VPL),
            ("vpldigits", "Test.txt", "# language_name: Test\n41001001\tThe beginning\n", BibleFormat::VPL),
        ] {
            let dir = make_folder(&format!("own_{name}"), &[(filename, contents)]); // (Other tests running in parallel also have an esfm folder)
            assert_eq!(formats(&dir), vec![format], "{name}");
            let _ = fs::remove_dir_all(&dir);
        }
    }

    #[test]
    fn pierce_online_bible_but_not_dictionary() {
        for (name, flag, wanted) in [("olbbible", 0u8, vec![BibleFormat::PierceOnline]), ("olbdictionary", 1, vec![])] {
            let dir = make_folder(name, &[("Text.Dat", ""), ("textndx.dat", "")]);
            let mut bytes = vec![0u8; 0x590];
            bytes[0] = 8;
            bytes[0x576] = flag;
            bytes[0x58a..0x58c].copy_from_slice(&31_102u16.to_le_bytes());
            fs::write(dir.join("Version.Dat"), &bytes).unwrap();
            assert_eq!(formats(&dir), wanted, "{name}");
            let _ = fs::remove_dir_all(&dir);
        }
    }

    #[test]
    fn other_files_are_not_bibles() {
        let dir = make_folder("others", &[("notes.txt", "Some notes about 1:1 meetings\nIn 2020 we met\n"),
                                          ("X.dictionary.SQLite3", ""), ("X.commentaries.SQLite3", ""),
                                          ("X.cmt.mybible", ""), ("X.dct.mybible", ""), ("README", "Read me\n")]);
        assert_eq!(formats(&dir), vec![]);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn dbl_bundles_are_detected() {
        for (name, usx_folder) in [("dbl20", "USX_1"), ("dbl22", "release/USX_1")] {
            let dir = make_folder(name, &[("metadata.xml", "<DBLMetadata version=\"2.2.1\"/>")]);
            fs::create_dir_all(dir.join(usx_folder)).unwrap();
            fs::write(dir.join(usx_folder).join("JHN.usx"), "<usx version=\"3.0\">\n<book code=\"JHN\" style=\"id\"/>\n</usx>\n").unwrap();
            let detected = detect_bibles(&dir, true);
            assert_eq!(detected.iter().filter(|d| d.format == BibleFormat::DBL).count(), 1, "{name}");
            let _ = fs::remove_dir_all(&dir);
        }
        let dir = make_folder("dblrelease", &[("metadata.xml", "<DBLMetadata/>")]);
        fs::create_dir_all(dir.join("release").join("audio")).unwrap();
        assert_eq!(formats(&dir), vec![]);
        let _ = fs::remove_dir_all(&dir);
    }
}
