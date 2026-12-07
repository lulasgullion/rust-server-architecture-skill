//! Shared technical resource configuration. Add real database/cache/SLS adapters here.
use std::{num::NonZeroU32, time::Duration};

#[derive(Clone, Copy, Debug)]
pub struct PoolLimits {
    pub max_connections: NonZeroU32,
    pub acquire_timeout: Duration,
}
