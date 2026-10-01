//! Small deterministic PRNG so the assistant's idle behaviour does not need an
//! extra dependency. Python uses `random`; exact stream parity is impossible and
//! unnecessary, so this is a documented substitute.

use std::time::{SystemTime, UNIX_EPOCH};

#[derive(Debug, Clone)]
pub struct Rng(u64);

impl Rng {
    pub fn new(seed: u64) -> Self {
        Self(seed | 1)
    }

    pub fn from_entropy() -> Self {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|duration| duration.as_nanos() as u64)
            .unwrap_or(0x9E37_79B9_7F4A_7C15);
        Self::new(nanos ^ (std::process::id() as u64) << 17)
    }

    pub fn next_u64(&mut self) -> u64 {
        // xorshift64*
        let mut x = self.0;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.0 = x;
        x.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }

    /// `random.random()` — a float in `[0, 1)`.
    pub fn f64(&mut self) -> f64 {
        (self.next_u64() >> 11) as f64 / (1u64 << 53) as f64
    }

    /// `random.uniform(lo, hi)`.
    pub fn uniform(&mut self, lo: f64, hi: f64) -> f64 {
        lo + self.f64() * (hi - lo)
    }

    /// `random.randint(lo, hi)` (inclusive).
    pub fn randint(&mut self, lo: i64, hi: i64) -> i64 {
        let (lo, hi) = (lo.min(hi), lo.max(hi));
        if lo == hi {
            return lo;
        }
        let span = (hi - lo + 1) as u64;
        lo + (self.next_u64() % span) as i64
    }

    pub fn range_usize(&mut self, lo: usize, hi: usize) -> usize {
        self.randint(lo as i64, hi as i64) as usize
    }

    /// `random.random() < probability`.
    pub fn chance(&mut self, probability: f64) -> bool {
        self.f64() < probability
    }

    pub fn choice<'a, T>(&mut self, items: &'a [T]) -> &'a T {
        let index = self.range_usize(0, items.len().saturating_sub(1));
        &items[index]
    }
}
