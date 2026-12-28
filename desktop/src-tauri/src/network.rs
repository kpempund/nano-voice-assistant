//! LiveKit takes the PC's addresses when it starts. The sound goes through one of them, so when
//! all have changed (another Wi-Fi, or a start before there was one) it must start again.

use std::collections::HashSet;
use std::net::Ipv4Addr;

use windows::Win32::NetworkManagement::IpHelper::{GetIpAddrTable, MIB_IPADDRTABLE};

pub type Addresses = HashSet<Ipv4Addr>;

/// Checks in a row, so that a short gap, as after sleep, does not count.
const CHECKS: u32 = 2;

pub struct Watch {
    taken: Addresses,
    changed: u32,
}

impl Watch {
    pub fn new(now: Addresses) -> Self {
        Self {
            taken: now,
            changed: 0,
        }
    }

    /// True if LiveKit must start again with the addresses of `now`.
    pub fn check(&mut self, now: Addresses) -> bool {
        // Without any address, WebRTC uses 127.0.0.1, which LiveKit always has.
        if now.is_empty() || !now.is_disjoint(&self.taken) {
            self.changed = 0;
            return false;
        }
        self.changed += 1;
        if self.changed < CHECKS {
            return false;
        }
        *self = Self::new(now);
        true
    }
}

/// The IPv4 addresses that other programs on this PC can use, without 127.0.0.1.
pub fn addresses() -> Addresses {
    let mut size = 0;
    // u32s, because the table must be aligned like its rows.
    let mut buffer: Vec<u32> = Vec::new();
    // The second call can find that the table has grown.
    for _ in 0..3 {
        let table = buffer.as_mut_ptr().cast::<MIB_IPADDRTABLE>();
        let given = (!buffer.is_empty()).then_some(table);
        if unsafe { GetIpAddrTable(given, &mut size, false) } == 0 && given.is_some() {
            let rows = unsafe {
                let count = (*table).dwNumEntries as usize;
                std::slice::from_raw_parts((&raw const (*table).table).cast(), count)
            };
            return rows
                .iter()
                .map(
                    |row: &windows::Win32::NetworkManagement::IpHelper::MIB_IPADDRROW_XP| {
                        Ipv4Addr::from(row.dwAddr.to_ne_bytes())
                    },
                )
                .filter(|a| !a.is_loopback() && !a.is_link_local() && !a.is_unspecified())
                .collect();
        }
        buffer = vec![0; size as usize / 4 + 1];
    }
    Addresses::new()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn set(last: &[u8]) -> Addresses {
        last.iter().map(|&n| Ipv4Addr::new(10, 0, 0, n)).collect()
    }

    #[test]
    fn one_address_that_stays_is_enough() {
        let mut watch = Watch::new(set(&[1, 2]));
        for _ in 0..5 {
            assert!(!watch.check(set(&[2, 3])));
        }
    }

    #[test]
    fn a_new_network_starts_it_again_once() {
        let mut watch = Watch::new(set(&[1]));
        assert!(!watch.check(set(&[2])));
        assert!(watch.check(set(&[2])));
        assert!(!watch.check(set(&[2])));
    }

    #[test]
    fn the_first_network_after_a_start_without_one_counts() {
        let mut watch = Watch::new(set(&[]));
        assert!(!watch.check(set(&[])));
        assert!(!watch.check(set(&[1])));
        assert!(watch.check(set(&[1])));
    }

    #[test]
    fn a_network_that_comes_back_does_not() {
        let mut watch = Watch::new(set(&[1]));
        assert!(!watch.check(set(&[])));
        assert!(!watch.check(set(&[2])));
        assert!(!watch.check(set(&[1])));
        assert!(!watch.check(set(&[2])));
    }

    #[test]
    fn reads_the_addresses_of_this_pc() {
        let found = addresses();
        assert!(found.iter().all(|a| !a.is_loopback()));
        // Whatever the PC uses to reach the network is one of them.
        let socket = std::net::UdpSocket::bind("0.0.0.0:0").unwrap();
        if socket.connect("192.0.2.1:9").is_ok() {
            if let std::net::IpAddr::V4(own) = socket.local_addr().unwrap().ip() {
                assert!(
                    own.is_unspecified() || found.contains(&own),
                    "{own} {found:?}"
                );
            }
        }
    }
}
