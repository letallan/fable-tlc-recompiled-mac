// Standalone tests against the actual patched draw cache, no GPU dependency.
mod fast_map {
    include!(concat!(env!("FABLE_D9_SRC"), "/fast_map.rs"));
}
mod lru {
    include!(concat!(env!("FABLE_D9_SRC"), "/d3d9/draw/lru.rs"));
}
use lru::Entries;

#[test]
fn matching_variants_keep_insertion_order_while_eviction_uses_last_use() {
    let mut m = Entries::<u32, 3>::default();
    for value in [4, 5, 6] {
        assert!(!m.insert(0, value));
    }
    let (a, slot) = m.take(0, |v| *v == 4).unwrap();
    assert!(!m.put_back(slot, 0, a));
    assert!(m.insert(1, 7));
    assert!(m.take(0, |v| *v == 5).is_none());
    assert_eq!(m.take(0, |_| true).unwrap().0, 6);
    assert_eq!(m.take(0, |_| true).unwrap().0, 4);
    assert!(m.take(0, |_| true).is_none());
    assert!(!m.insert(1, 8));
    assert!(!m.insert(1, 9));
    assert!(m.insert(2, 10));
    assert!(m.take(1, |v| *v == 7).is_none());
}

#[test]
fn checked_out_memo_survives_clear_or_reuse_of_slot() {
    let mut m = Entries::<u32, 1>::default();
    assert!(!m.insert(1, 2));
    let (a, slot) = m.take(1, |_| true).unwrap();
    m.clear();
    assert!(!m.put_back(slot, 1, a));
    let (b, slot) = m.take(1, |_| true).unwrap();
    assert!(!m.insert(2, 3));
    assert!(m.put_back(slot, 1, b));
    assert_eq!(m.take(1, |_| true).unwrap().0, 2);
    assert!(m.take(2, |_| true).is_none());
}

fn compare<const LIMIT: usize>() {
    let mut memo = Entries::<u32, LIMIT>::default();
    let mut sequence = 0xc13e7601_u32;
    let mut next = || {
        sequence ^= sequence << 13;
        sequence ^= sequence >> 17;
        sequence ^= sequence << 5;
        sequence
    };
    // Specification: scan the variants from newest insertion, and on a
    // miss discard the least recently returned value across all keys.
    let mut reference: Vec<(u64, u32, u32)> = Vec::new();
    for clock in 1..=60000_u32 {
        if next() % 997 == 0 {
            reference.clear();
            memo.clear();
        }
        let key = (next() % 17) as u64;
        let mask = next() % 16;
        let wanted = next() & mask;
        let matches = |v: &u32| v & mask == wanted;
        let expected = reference.iter().rposition(|(k, v, _)| *k == key && matches(v));
        let result = memo.take(key, matches);
        assert_eq!(result.as_ref().map(|(v, _)| *v), expected.map(|i| reference[i].1));
        if let Some((v, slot)) = result {
            if next() % 9 == 0 {
                // A failed draw drops its borrowed memo.
                reference.remove(expected.unwrap());
            } else {
                reference[expected.unwrap()].2 = clock;
                assert!(!memo.put_back(slot, key, v));
            }
        } else {
            let full = reference.len() == LIMIT;
            if full {
                let oldest = reference.iter().enumerate().min_by_key(|(_, entry)| entry.2).unwrap().0;
                reference.remove(oldest);
            }
            reference.push((key, clock, clock));
            assert_eq!(memo.insert(key, clock), full);
        }
    }
    for (key, value, _) in reference {
        assert_eq!(memo.take(key, |v| *v == value).unwrap().0, value);
    }
    for key in 0..17 {
        assert!(memo.take(key, |_| true).is_none());
    }
}

#[test]
fn compare_with_linear_scan() {
    compare::<1>();
    compare::<7>();
    compare::<32>();
    compare::<1024>();
}
