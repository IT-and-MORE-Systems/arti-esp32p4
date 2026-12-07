//! Offline port insertion point between selection and a Guard-dependent attempt.
use super::*;
use std::io;
use tor_persist::{
    DurableStateMgr,
    gate::{AttemptSink, GuardGate, Request},
};

pub(super) fn checkpoint_error(e: impl std::fmt::Display) -> GuardMgrError {
    tor_persist::gate::storage_error(io::Error::other(e.to_string())).into()
}

/// Owns the corresponding monitor until refusal, abandonment or a counted attempt.
pub struct GuardActivation {
    lifetime: ActivationLifetime,
    request: Arc<Request>,
    id: serde_json::Value,
    monitor: GuardMonitor,
    usable: GuardUsable,
}
struct ActivationLifetime {
    request: Arc<Request>,
    pending: bool,
}
impl Drop for ActivationLifetime {
    fn drop(&mut self) {
        if self.pending {
            self.request.cancel();
        }
    }
}

impl GuardActivation {
    /// Obtain the cancellation handle without taking a GuardMgr lock.
    pub fn request(&self) -> Arc<Request> {
        self.request.clone()
    }
    /// Record a synthetic connection and await the separate application usability decision.
    pub async fn counted_attempt(mut self, sink: &AttemptSink) -> io::Result<bool> {
        self.request.wait().await?;
        if !self.request.admit(&self.id, sink) {
            self.monitor.attempt_abandoned();
            return Err(io::ErrorKind::Interrupted.into());
        }
        self.lifetime.pending = false;
        self.monitor.succeeded();
        self.usable.await.map_err(io::Error::other)
    }
}

impl<R: Runtime> GuardMgr<R> {
    /// Bind storage and Guard selection to the very same owner before publishing the manager.
    pub fn new_checkpointed(
        runtime: R,
        owner: DurableStateMgr,
        config: &impl GuardMgrConfig,
    ) -> Result<Self, GuardMgrError> {
        let gate = GuardGate::start(&owner).map_err(checkpoint_error)?;
        let manager = Self::new(runtime, owner, config)?;
        manager.inner.lock().expect("Guard lock").gate = Some(Arc::new(gate));
        Ok(manager)
    }

    /// The caller can cancel immediately after capture. Dropping an unattempted
    /// monitor delivers Arti's default AttemptAbandoned through its status queue.
    pub fn checkpoint_selection(&self, usage: GuardUsage) -> io::Result<GuardActivation> {
        let mut inner = self.inner.lock().expect("Guard lock");
        let (hop, monitor, usable) = self
            .select_guard_locked(usage, &mut inner)
            .map_err(io::Error::other)?;
        let sample = hop
            .sample
            .as_ref()
            .ok_or_else(|| io::Error::other("fallback has no Guard sample"))?;
        let guard = GuardId::from_relay_ids(&hop);
        if inner.guards.guards(sample).contains(&guard) != Ok(true) {
            return Err(io::Error::other("selected Guard outside sample"));
        }
        let name = match sample {
            GuardSetSelector::Default => "default",
            GuardSetSelector::Restricted => "restricted",
            #[cfg(feature = "bridge-client")]
            GuardSetSelector::Bridges => "bridges",
        };
        let id = serde_json::to_value(guard)?;
        let gate = inner
            .gate
            .as_ref()
            .ok_or_else(|| io::Error::other("no Guard gate"))?;
        let (request, _worker_completion) =
            gate.submit(gate.revision()?, &inner.guards, Some((name, id.clone())))?;
        Ok(GuardActivation {
            lifetime: ActivationLifetime {
                request: request.clone(),
                pending: true,
            },
            request,
            id,
            monitor,
            usable,
        })
    }
}

/// Validate the real pinned schema before the hardware fixture is exercised.
pub fn validate_fixture(owner: &DurableStateMgr) -> io::Result<()> {
    owner
        .load::<GuardSets>(STORAGE_KEY)
        .map_err(io::Error::other)?
        .ok_or_else(|| io::Error::other("missing fixture"))?;
    Ok(())
}

#[cfg(all(test, feature = "durable-restart-test"))]
mod tests;
