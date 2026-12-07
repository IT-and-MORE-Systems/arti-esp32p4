use futures::{future::poll_fn, task::AtomicWaker};
use std::sync::{Arc, atomic::{AtomicU8, Ordering}};
use std::task::Poll;

const PENDING: u8 = 0;
const CANCELLED: u8 = 1;
const PUBLISHED: u8 = 2;

#[derive(Default)]
struct State { phase: AtomicU8, waiter: AtomicWaker }

/// One waiter and its cancellation authority. Never recycle the allocation.
#[derive(Clone, Default)]
pub struct Cancellation(Arc<State>);

impl Cancellation {
    pub fn cancel(&self) -> bool {
        let won = self.0.phase.compare_exchange(PENDING, CANCELLED, Ordering::AcqRel, Ordering::Acquire).is_ok();
        if won { self.0.waiter.wake(); }
        won
    }
    pub fn is_cancelled(&self) -> bool { self.0.phase.load(Ordering::Acquire) == CANCELLED }
    pub fn publish(&self) -> bool {
        self.0.phase.compare_exchange(PENDING, PUBLISHED, Ordering::AcqRel, Ordering::Acquire).is_ok()
    }
    // A channel can already have published while its reactor was running.
    // Other successful diagnostics arbitrate their result against cancellation here.
    pub(crate) fn finish_success(&self) -> bool {
        matches!(self.0.phase.compare_exchange(PENDING, PUBLISHED, Ordering::AcqRel, Ordering::Acquire),
                 Ok(_) | Err(PUBLISHED))
    }
    pub async fn cancelled(&self) {
        poll_fn(|cx| {
            self.0.waiter.register(cx.waker());
            if self.is_cancelled() { Poll::Ready(()) } else { Poll::Pending }
        }).await
    }
}
