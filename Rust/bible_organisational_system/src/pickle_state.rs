//! Version numbers for the native parts of pickled (saved) Bibles.
//!
//! The state of version 1 is only the rkyv bytes (as it always has been), so older files can still be loaded,
//!     and older versions of BOS can still load our files.
//!
//! If the layout of any of the pickled structs ever changes (even by adding a field), then:
//!     increment `PICKLE_STATE_VERSION`,
//!     start the state with `PICKLE_STATE_MAGIC` then the version number (as a little-endian u32) then four zero bytes
//!         (making 16 bytes altogether, so that the rkyv bytes which follow stay aligned), and
//!     convert any states of the earlier versions here.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

const PICKLE_STATE_VERSION: u32 = 1;

/// (0xFF is never in UTF-8 text)
const PICKLE_STATE_MAGIC: [u8; 8] = [0xFF, b'B', b'O', b'S', 0xFF, b'p', b'k', b'l'];

/// Returns the rkyv bytes from a pickled state,
///     or raises a ValueError (rather than misreading it) if it was saved by a later version of BOS.
pub fn rkyv_bytes_from_state(state: &[u8]) -> PyResult<&[u8]> {
    let Some(rest) = state.strip_prefix(&PICKLE_STATE_MAGIC) else { return Ok(state); }; // version 1
    let version = rest.first_chunk::<4>().map_or(0, |bytes| u32::from_le_bytes(*bytes));
    Err(PyValueError::new_err(format!(
        "This Bible was saved by a later version of BibleOrgSys (in native format {version}, but this version can only load format {PICKLE_STATE_VERSION})")))
}
