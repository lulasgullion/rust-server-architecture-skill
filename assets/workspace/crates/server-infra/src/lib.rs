//! Shared technical resource configuration. Add external adapters as needed.
use std::{num::NonZeroU32, time::Duration};

#[derive(Clone, Copy, Debug)]
pub struct PoolLimits {
    pub max_connections: NonZeroU32,
    pub acquire_timeout: Duration,
}
