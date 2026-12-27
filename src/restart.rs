// Included inside document so that only this test can pause the real write callback.
#[test]
#[ignore = "restart.py runs each phase in a separate process"]
fn restart_after_save_interruption() {
    let root = PathBuf::from(std::env::var_os("NOTE_TEST_ROOT").unwrap());
    assert!(root.is_absolute());
    let path = root.join("重開-test.md");
    let initial = "\u{feff}draft  \r\n\told 🌕\r\n";
    let updated = format!("\u{feff}{}🌱  \r\n", "測試\tline\r\n".repeat(8192));
    let cut = updated.find('🌱').unwrap() + 2;
    let phase = std::env::var("NOTE_TEST_STAGE").unwrap();
    let mut note = Document::open(&path).unwrap();
    let stop = |at: &str| -> ! {
        eprintln!("reached {at} pid={}", std::process::id());
        // Do not run Rust destructors on the staged file or the open note.
        std::process::exit(73)
    };

    match phase.as_str() {
        "partial" | "synced" | "published" => {
            assert_eq!(note.text(), initial);
            note.save_with(
                0,
                1,
                updated.clone(),
                || {
                    if phase == "synced" {
                        stop("synced")
                    }
                    Ok(())
                },
                |out, bytes| {
                    if phase == "partial" {
                        out.write_all(&bytes[..cut])?;
                        stop("partial")
                    }
                    out.write_all(bytes)
                },
            )
            .unwrap();
            assert_eq!(phase, "published");
            assert!(note.wrote_at(1));
            stop("published");
        }
        "retry" | "resume" => {
            assert_eq!(
                note.text(),
                if phase == "retry" { initial } else { &updated }
            );
            let mut stale = Document::open(&path).unwrap();
            let next = if phase == "retry" {
                updated
            } else {
                updated + "after\r\n"
            };
            note.save(0, 1, next.clone()).unwrap();
            assert!(note.wrote_at(1));
            assert!(stale.save(0, 1, "obsolete".into()).is_err());
            assert!(!stale.wrote_at(1));
            assert_eq!(Document::open(&path).unwrap().text(), next);
            eprintln!("verified {phase} pid={}", std::process::id());
        }
        _ => panic!("unexpected stage"),
    }
}
