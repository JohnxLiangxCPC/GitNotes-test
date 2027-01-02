use git2::{Commit, Repository, Signature};
use std::path::Path;

fn note(first: &str, last: &str) -> String {
    format!("\u{feff}# 行程  \r\n\r\n週一{first}。\r\n\r\n週三{last}。")
}

// Insert raw blobs so checkout filters and the runner's line endings cannot
// normalize the fixture before the three-way merge.
fn revision<'a>(repo: &'a Repository, body: &str, parents: &[&Commit]) -> Commit<'a> {
    let mut builder = repo.treebuilder(None).unwrap();
    let blob = repo.blob(body.as_bytes()).unwrap();
    builder.insert("note.md", blob, 0o100644).unwrap();
    let tree = repo.find_tree(builder.write().unwrap()).unwrap();
    let author = Signature::now("Test", "test@example.invalid").unwrap();
    let id = repo
        .commit(None, &author, &author, "edit", &tree, parents)
        .unwrap();
    repo.find_commit(id).unwrap()
}

fn check_merge(incoming: &str, expected: Option<&str>) {
    let dir = tempfile::tempdir().unwrap();
    let repo = Repository::init_bare(dir.path()).unwrap();
    let original = note("散步", "休息");
    let local = note("看展🌱", "休息");
    let base = revision(&repo, &original, &[]);
    let ours = revision(&repo, &local, &[&base]);
    let theirs = revision(&repo, incoming, &[&base]);
    let index = repo.merge_commits(&ours, &theirs, None).unwrap();
    let path = Path::new("note.md");
    let check = |stage, text: &str| {
        let entry = index.get_path(path, stage).unwrap();
        assert_eq!(repo.find_blob(entry.id).unwrap().content(), text.as_bytes());
    };
    if let Some(merged) = expected {
        assert!(!index.has_conflicts());
        assert_eq!(index.len(), 1);
        check(0, merged);
    } else {
        assert!(index.has_conflicts());
        assert!(index.get_path(path, 0).is_none());
        check(1, &original);
        check(2, &local);
        check(3, incoming);
    }
}

#[test]
fn disjoint_paragraphs_keep_bom_crlf_spaces_and_unterminated_last_line() {
    check_merge(&note("散步", "爬山"), Some(&note("看展🌱", "爬山")));
}

#[test]
fn overlapping_edits_keep_three_exact_inputs_for_manual_review() {
    check_merge(&note("爬山", "休息"), None);
}
