use serde_json::json;
use tor_persist::{DurableStateMgr, StateMgr};

pub(super) fn seed() {
    let owner = DurableStateMgr::provision().unwrap();
    owner.acquire().unwrap();
    let id = json!({"ed25519":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","rsa":"0000000000000000000000000000000000000000"});
    owner.store("guards",&json!({"default":{"guards":[{"id":id,"orports":["192.0.2.1:9001"],"confirmed_at":null,"unlisted_since":null,"added_at":"2026-01-01T00:00:00Z"}],"confirmed":[]},"lab_revision":0})).unwrap();
    owner.store("unrelated", &"kept").unwrap();
}
