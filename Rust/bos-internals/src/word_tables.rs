//! Word tables, i.e., TSV files with a row for each original language word (or morpheme),
//!     which the word numbers in ESFM files refer to.
//!
//! The columns aren't specified by ESFM, so here we recognise the ones by name that are in the OET tables.
//! The file isn't loaded until the first time that a row is needed (because the big ones are over 50 MB).
//!
//! The OET Old Testament word table has lists of rows in two more tables: one of morphemes, and one of lemmas.

use std::ops::Range;
use std::path::{Path, PathBuf};
use std::sync::{Arc, LazyLock, OnceLock};
use regex::Regex;

use crate::processing::clean_text;
use crate::strongs::Strongs;

/// The columns that we know about
#[derive(Debug, Default)]
struct Columns {
    reference: Option<usize>,
    row_type: Option<usize>,
    text: Option<usize>,
    lemma: Option<usize>,
    lemma_rows: Option<usize>,
    morpheme_rows: Option<usize>,
    glosses: Vec<usize>, // The first one that's not empty gets used
    morpheme_glosses: Vec<usize>,
    strongs: Option<usize>,
    has_extended_strongs: bool, // With an extra digit on the end
    morphology: Option<usize>,
    source_id: Option<usize>,
    role: Option<usize>,
    tags: Option<usize>,
}

impl Columns {
    fn new(names: &[String]) -> Self {
        let find = |name: &str| names.iter().position(|column| column == name);
        let find_first = |names: &[&str]| names.iter().find_map(|name| find(name));
        let find_all = |names: &[&str]| names.iter().filter_map(|name| find(name)).collect();
        Self {
            reference: find("Ref"),
            row_type: find("RowType"),
            text: find_first(&["Word", "GreekWord", "HebrewWord", "SourceWord", "WordOrMorpheme"]),
            lemma: find_first(&["Lemma", "GreekLemma", "HebrewLemma"]),
            lemma_rows: find("LemmaRowList"),
            morpheme_rows: find("MorphemeRowList"),
            glosses: find_all(&["ContextualWordGloss", "WordGloss", "OETGlossWords", "VLTGlossWords", "LexiconGloss"]),
            morpheme_glosses: find_all(&["ContextualMorphemeGlosses", "MorphemeGlosses", "ContextualMorphemeGloss", "MorphemeGloss"]),
            strongs: find_first(&["Strongs", "StrongsExt"]),
            has_extended_strongs: find("Strongs").is_none() && find("StrongsExt").is_some(),
            morphology: find("Morphology"),
            source_id: find("OSHBid"),
            role: find("Role"),
            tags: find("Tags"),
        }
    }
}

#[derive(Debug)]
struct Loaded {
    text: String,
    line_starts: Vec<u32>, // Including the header, so row 1 is the first one after that
    names: Vec<String>,
    columns: Columns,
}

impl Loaded {
    fn new(mut text: String) -> Result<Self, String> {
        if text.starts_with('\u{FEFF}') { text.drain(..'\u{FEFF}'.len_utf8()); } // Byte order mark
        if u32::try_from(text.len()).is_err() { return Err("The word table is too big".into()); }
        text.truncate(text.trim_end_matches(['\r', '\n']).len());
        let line_starts = std::iter::once(0).chain(text.match_indices('\n').map(|(index, _)| index as u32 + 1)).collect();
        let names: Vec<String> = text.lines().next().unwrap_or("").split('\t').map(str::to_string).collect();
        let columns = Columns::new(&names);
        Ok(Self { text, line_starts, names, columns })
    }

    fn row(&self, row: u32) -> Option<Vec<&str>> {
        let row = row as usize;
        let start = *self.line_starts.get(row).filter(|_| row > 0)? as usize;
        let end = self.line_starts.get(row + 1).map_or(self.text.len(), |next| *next as usize - 1);
        Some(self.text[start..end].trim_end_matches('\r').split('\t').collect())
    }
}

#[derive(Debug)]
pub struct WordTable {
    path: PathBuf,
    loaded: OnceLock<Result<Loaded, String>>,
    morphemes: OnceLock<Option<Arc<WordTable>>>,
    lemmas: OnceLock<Option<Arc<WordTable>>>,
}

/// Part of an original language word, e.g., a Hebrew prefix
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Morpheme {
    pub text: String,
    pub lemma: String,
    pub gloss: String,
    pub strongs: String,
    pub morphology: String,
    pub source_id: String,
}

/// A row from a word table. Everything is an empty string if it wasn't in the table.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct TableWord {
    /// All the columns exactly as they were in the table
    pub columns: Vec<(String, String)>,
    pub text: String,
    pub lemma: String,
    pub gloss: String,
    /// As it was in the table
    pub raw_strongs: String,
    pub strongs: Strongs,
    /// e.g., `HR/Ncfsa` (OSHM) or `····NFS` (CNTR)
    pub morphology: String,
    pub morphology_scheme: &'static str,
    /// The place in the original text, e.g., GEN_1:1w1
    pub position: String,
    pub source_id: String,
    pub role: String,
    /// The type of each tag, and the rest of it, e.g., (P,Abraham)
    pub tags: Vec<(char, String)>,
    pub morphemes: Vec<Morpheme>,
}

fn parse_rows(list: &str) -> Vec<Option<u32>> {
    if list.is_empty() { Vec::new() } else { list.split(',').map(|row| row.trim().parse().ok()).collect() }
}

/// Glosses can have USFM in them, e.g., `\nd YHWH\nd*`
fn clean_gloss(gloss: &str) -> String {
    if gloss.contains('\\') { clean_text(gloss, "") } else { gloss.to_string() }
}

impl WordTable {
    pub fn new(path: impl Into<PathBuf>) -> Self {
        Self { path: path.into(), loaded: OnceLock::new(), morphemes: OnceLock::new(), lemmas: OnceLock::new() }
    }

    pub fn path(&self) -> &Path { &self.path }
    pub fn is_loaded(&self) -> bool { self.loaded.get().is_some() }

    fn load(&self) -> Result<&Loaded, String> {
        self.loaded.get_or_init(|| {
            std::fs::read_to_string(&self.path).map_err(|error| error.to_string()).and_then(Loaded::new)
                .map_err(|error| format!("Unable to load word table {}: {error}", self.path.display()))
        }).as_ref().map_err(String::clone)
    }

    /// e.g., gets X_morpheme_table.tsv for X_word_table.tsv
    fn companion<'a>(&'a self, cell: &'a OnceLock<Option<Arc<WordTable>>>, name: &str) -> Option<&'a WordTable> {
        cell.get_or_init(|| {
            let filename = self.path.file_name()?.to_str().filter(|filename| filename.contains("_word_table"))?;
            let path = self.path.with_file_name(filename.replace("_word_table", name));
            path.is_file().then(|| Arc::new(WordTable::new(path)))
        }).as_deref()
    }

    /// The number of rows (without the header), so also the number of the last row
    pub fn num_rows(&self) -> Result<usize, String> { Ok(self.load()?.line_starts.len() - 1) }

    pub fn column_names(&self) -> Result<&[String], String> { Ok(&self.load()?.names) }

    /// Gets the word on a row (or None if there's no such row), where row 1 is the first one after the column names
    pub fn word(&self, row: u32) -> Result<Option<TableWord>, String> {
        let loaded = self.load()?;
        let Some(fields) = loaded.row(row) else { return Ok(None); };
        let columns = &loaded.columns;
        let get = |column: Option<usize>| column.and_then(|column| fields.get(column)).copied().unwrap_or("");
        let get_first = |columns: &[usize]| columns.iter().map(|column| get(Some(*column))).find(|value| !value.is_empty()).unwrap_or("");

        let row_type = get(columns.row_type);
        let is_note = row_type.contains("note"); // Then the text can have commas in it
        let raw_strongs = get(columns.strongs);
        let mut result = TableWord {
            columns: loaded.names.iter().cloned().zip(fields.iter().map(|field| field.to_string())).collect(),
            text: get(columns.text).to_string(),
            lemma: get(columns.lemma).to_string(),
            gloss: clean_gloss(get_first(&columns.glosses)),
            raw_strongs: raw_strongs.to_string(),
            morphology: get(columns.morphology).to_string(),
            position: get(columns.reference).to_string(),
            source_id: get(columns.source_id).to_string(),
            role: get(columns.role).to_string(),
            tags: get(columns.tags).split(';').filter_map(|tag| { let mut chars = tag.chars(); Some((chars.next()?, chars.as_str().to_string())) }).collect(),
            ..Default::default()
        };
        if columns.has_extended_strongs {
            // These are the same as the ones that unfoldingWord uses, but without the G and leading zeroes
            if !raw_strongs.is_empty() { result.strongs = Strongs::parse(&format!("G{raw_strongs:0>5}"), 'G'); }
            result.morphology_scheme = "CNTR";
        } else {
            result.strongs = Strongs::parse(raw_strongs, if columns.morpheme_rows.is_some() || columns.source_id.is_some() { 'H' } else { 'G' });
        }
        if columns.morpheme_rows.is_some() && !is_note { self.add_morphemes(&mut result, columns, &get, &get_first)?; }
        if (columns.morpheme_rows.is_some() || columns.source_id.is_some()) && !result.morphology.is_empty() && !result.morphology.starts_with("x-") {
            // The table shows Aramaic words in another column, but the codes start with the language
            result.morphology = format!("{}{}", if row_type.starts_with('A') { 'A' } else { 'H' }, result.morphology.replace(',', "/"));
            result.morphology_scheme = "OSHM";
        }
        Ok(Some(result))
    }

    fn add_morphemes<'a>(&self, word: &mut TableWord, columns: &Columns, get: &impl Fn(Option<usize>) -> &'a str, get_first: &impl Fn(&[usize]) -> &'a str) -> Result<(), String> {
        let lists = [word.text.as_str(), word.raw_strongs.as_str(), word.morphology.as_str(), get_first(&columns.morpheme_glosses)].map(|list| list.split(',').collect::<Vec<_>>());
        let rows = parse_rows(get(columns.morpheme_rows));
        let mut morphemes: Vec<Morpheme> = (0..rows.len().max(lists[0].len())).map(|index| {
            let part = |list: usize| lists[list].get(index).map_or(String::new(), |value| value.to_string());
            Morpheme { text: part(0), strongs: part(1), morphology: part(2), gloss: clean_gloss(&part(3)), ..Default::default() }
        }).collect();
        if let Some(table) = self.companion(&self.morphemes, "_morpheme_table") {
            let loaded = table.load()?;
            for (morpheme, row) in morphemes.iter_mut().zip(rows) {
                if let Some(fields) = row.and_then(|row| loaded.row(row)) { morpheme.source_id = loaded.columns.source_id.and_then(|column| fields.get(column)).map_or(String::new(), |id| id.to_string()); }
            }
        }
        if let Some(table) = self.companion(&self.lemmas, "_lemma_table") {
            let loaded = table.load()?;
            for (morpheme, row) in morphemes.iter_mut().zip(parse_rows(get(columns.lemma_rows))) {
                if let Some(fields) = row.and_then(|row| loaded.row(row)) { morpheme.lemma = loaded.columns.lemma.and_then(|column| fields.get(column)).map_or(String::new(), |lemma| lemma.to_string()); }
            }
        }
        // The main morpheme has a proper Strong's number (not just a letter), or otherwise it's the last one that has something
        let main = morphemes.iter().position(|morpheme| morpheme.strongs.starts_with(|c: char| c.is_ascii_digit()))
            .or_else(|| morphemes.iter().rposition(|morpheme| !morpheme.strongs.is_empty())).unwrap_or(0);
        if let Some(morpheme) = morphemes.get(main) {
            if word.lemma.is_empty() { word.lemma = morpheme.lemma.clone(); }
            // The IDs of morphemes have a letter on the end, but words that aren't divided don't
            if word.source_id.is_empty() { word.source_id = {
                let id = morpheme.source_id.as_str();
                if morphemes.len() > 1 { id.strip_suffix(|c: char| c.is_ascii_lowercase()).unwrap_or(id).to_string() } else { id.to_string() }
            }; }
        }
        word.text = word.text.replace(',', "");
        if word.gloss.is_empty() { word.gloss = morphemes.iter().map(|morpheme| morpheme.gloss.as_str()).filter(|gloss| !gloss.is_empty()).collect::<Vec<_>>().join("="); }
        word.morphemes = morphemes;
        Ok(())
    }
}

/// Gets the chapter and verse from a position like GEN_1:1w1
pub fn chapter_verse(position: &str) -> Option<&str> {
    static POSITION_RE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"^[A-Z0-9]{3}_([0-9]+[a-z]?:[0-9]+[a-z]?)(?:w|$)").unwrap());
    let range: Range<usize> = POSITION_RE.captures(position)?.get(1)?.range();
    Some(&position[range])
}

#[cfg(test)]
mod tests {
    use super::*;

    fn make(folder: &Path, filename: &str, rows: &[&str]) -> WordTable {
        std::fs::create_dir_all(folder).unwrap();
        std::fs::write(folder.join(filename), rows.join("\n") + "\n").unwrap();
        WordTable::new(folder.join(filename))
    }

    #[test]
    fn hebrew_words_have_morphemes() {
        let folder = std::env::temp_dir().join(format!("bos_word_tables_{}", std::process::id()));
        let table = make(&folder, "X_word_table.tsv", &[
            "Ref\tRowType\tMorphemeRowList\tLemmaRowList\tStrongs\tMorphology\tWord\tMorphemeGlosses\tContextualMorphemeGlosses\tWordGloss\tContextualWordGloss\tRole\tTags",
            "GEN_1:1w1\t\t1,2\t2,1\tb,7225\tR,Ncfsa\tבְּ,רֵאשִׁ֖ית\tin/on/at/with,beginning\tin,beginning\tin=beginning\t\tS\tY-4004;PGod",
            "GEN_31:47w4\tA\t3\t\t3026 a\tNp\tיְגַ֖ר\t\t\t\\nd Yəgar\\nd*\t\tO\t",
        ]);
        make(&folder, "X_morpheme_table.tsv", &["\u{FEFF}Ref\tOSHBid", "GEN_1:1w1a\t01xeca", "GEN_1:1w1b\t01xecb", "GEN_31:47w4\t01uf2"]);
        make(&folder, "X_lemma_table.tsv", &["\u{FEFF}Lemma\tGlosses", "רֵאשִׁית\tbeginning", "בְּ\tin"]);
        assert!(!table.is_loaded());

        let word = table.word(1).unwrap().unwrap();
        assert_eq!((word.text.as_str(), word.lemma.as_str(), word.gloss.as_str(), word.morphology.as_str(), word.morphology_scheme), ("בְּרֵאשִׁ֖ית", "רֵאשִׁית", "in=beginning", "HR/Ncfsa", "OSHM"));
        assert_eq!((word.strongs.numbers[0].to_string().as_str(), word.strongs.prefixes[0].as_str(), word.source_id.as_str()), ("H7225", "b", "01xec"));
        assert_eq!(word.tags, [('Y', "-4004".to_string()), ('P', "God".to_string())]);
        assert_eq!(word.morphemes[0], Morpheme { text: "בְּ".into(), lemma: "בְּ".into(), gloss: "in".into(), strongs: "b".into(), morphology: "R".into(), source_id: "01xeca".into() });
        assert_eq!(chapter_verse(&word.position), Some("1:1"));

        let word = table.word(2).unwrap().unwrap();
        assert_eq!((word.lemma.as_str(), word.gloss.as_str(), word.morphology.as_str(), word.source_id.as_str(), word.morphemes.len()), ("", "Yəgar", "ANp", "01uf2", 1));
        assert_eq!(word.strongs.numbers[0].to_string(), "H3026a");
        assert_eq!((table.num_rows(), table.word(0), table.word(3)), (Ok(2), Ok(None), Ok(None)));
        std::fs::remove_file(folder.join("X_lemma_table.tsv")).unwrap();
        assert!(WordTable::new(folder.join("X_lemma_table.tsv")).word(1).unwrap_err().contains("Unable to load word table"));
    }

    #[test]
    fn greek_words() {
        let folder = std::env::temp_dir().join(format!("bos_word_tables_g_{}", std::process::id()));
        let table = make(&folder, "Y.tsv", &["Ref\tGreekWord\tSRLemma\tGreekLemma\tOETGlossWords\tStrongsExt\tRole\tMorphology\tTags", "MAT_1:1w1\tΒίβλος\tbiblos\tβίβλος\t˓the˒ scroll\t9760\tN\t····NFS\tY26", "MAT_1:1w2\tτί\tti\tτί\twhy\t50845\tR\t\t"]);
        let word = table.word(1).unwrap().unwrap();
        assert_eq!((word.text.as_str(), word.lemma.as_str(), word.raw_strongs.as_str(), word.strongs.numbers[0].to_string().as_str(), word.morphology_scheme), ("Βίβλος", "βίβλος", "9760", "G976", "CNTR"));
        assert!(word.morphemes.is_empty());
        assert!(table.word(2).unwrap().unwrap().strongs.numbers.is_empty()); // Not a real Strong's number
    }
}
