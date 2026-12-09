//! Isolation group to Arti isolation token (see `transport.rs`, `arti.rs`).
use arti_client::IsolationToken;
use std::collections::HashMap;
use std::sync::Mutex;

/// Tokens kept; above this the table starts again. An equal tuple then gets
/// a new token (allowed: equal tuples may share a circuit, they need not);
/// a new token is never equal to an old one, so different groups never share.
const TOKENS_MAX: usize = 1024;

#[derive(Default)]
pub struct TokenMap(Mutex<HashMap<u64, IsolationToken>>);

impl TokenMap {
    /// The token of an isolation group, made on first use.
    pub fn token(&self, group: u64) -> IsolationToken {
        let mut m = self.0.lock().unwrap_or_else(|p| p.into_inner());
        if let Some(t) = m.get(&group) { return *t; }
        if m.len() >= TOKENS_MAX { m.clear(); }
        *m.entry(group).or_insert_with(IsolationToken::new)
    }

    /// Give a group a new token, so its next stream gets a new circuit.
    /// Used after an exit failed to reach the target (see `arti.rs`). The
    /// group is then isolated from its old circuit too: stricter, never looser.
    pub fn renew(&self, group: u64) -> IsolationToken {
        let mut m = self.0.lock().unwrap_or_else(|p| p.into_inner());
        if m.len() >= TOKENS_MAX { m.clear(); }
        let t = IsolationToken::new();
        m.insert(group, t);
        t
    }
}
