// Synthetic process-to-process system credential test.
// The service is unique to this hosted runner job. No network or user input.
use keyring::{Entry, Error};
use sha2::{Digest, Sha256};
use zeroize::Zeroizing;

fn absent(entry: &Entry) -> bool {
    matches!(entry.get_password(), Err(Error::NoEntry))
}

fn matches_value(entry: &Entry, value: &str) -> bool {
    entry
        .get_password()
        .is_ok_and(|s| Zeroizing::new(s).as_str() == value)
}

fn main() {
    assert!(cfg!(any(windows, target_os = "macos", target_os = "ios")));
    let run = std::env::var("PROBE_ID").unwrap();
    assert!(run.len() == 32 && run.bytes().all(|b| b.is_ascii_hexdigit()));
    let service = format!("Isolated HTTPS probe {run}");
    let make = |path: &str, user: &str| {
        let key = Sha256::digest(format!("https://fixture.invalid/{path}.git\0{user}"));
        Entry::new(&service, &format!("{key:x}")).expect("construct entry")
    };
    let a = make("notes", "Test測試");
    let b = make("notes", "test測試");
    let other = make("archive", "Test測試");
    let entries = [&a, &b, &other];
    let original = "sample 初始 📝";
    let updated = "sample 更新 e\u{301}";
    let controls =
        || matches_value(&b, "synthetic B") && matches_value(&other, "synthetic archive");
    let phase = std::env::var("PROBE_PHASE").unwrap_or_else(|_| std::env::args().nth(1).unwrap());
    match phase.as_str() {
        "empty" => assert!(entries.into_iter().all(absent)),
        "store" => {
            assert!(entries.into_iter().all(absent));
            assert!(a.set_password(original).is_ok());
            assert!(b.set_password("synthetic B").is_ok());
            assert!(other.set_password("synthetic archive").is_ok());
        }
        "rotate" => {
            assert!(matches_value(&a, original) && controls());
            assert!(a.set_password(updated).is_ok());
        }
        #[cfg(windows)]
        "reject" => {
            assert!(matches_value(&a, updated) && controls());
            assert!(matches!(
                a.set_password(&"x".repeat(4096)),
                Err(Error::TooLong(_, _))
            ));
        }
        "remove" => {
            assert!(matches_value(&a, updated) && controls());
            assert!(a.delete_credential().is_ok());
        }
        "verify" => {
            assert!(absent(&a) && controls());
            assert!(b.delete_credential().is_ok());
            assert!(other.delete_credential().is_ok());
        }
        "cleanup" => {
            let mut ok = true;
            for entry in entries {
                ok &= matches!(entry.delete_credential(), Ok(()) | Err(Error::NoEntry));
            }
            assert!(ok);
        }
        _ => panic!("Unknown test phase"),
    }
    println!("passed {} {}", std::env::consts::OS, phase);
}
