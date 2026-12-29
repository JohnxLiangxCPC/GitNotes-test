use git2::{FetchOptions, PushOptions, RemoteRedirect, Repository, Signature, build::RepoBuilder};
use std::{fs, path::Path};
#[cfg(not(target_os = "ios"))]
use std::io;

const NOTE: &str = "測試 🌱.md";
const TRACK: &str = "refs/remotes/origin/main";
const MAIN: &str = "refs/heads/main";

fn note(stage: &str) -> String {
    format!("\u{feff}# Git Notes\r\n\r\n{stage} 🌱  \r\n")
}

fn check(repo: &Repository, stage: &str) {
    let want = note(stage);
    assert_eq!(fs::read(NOTE).unwrap(), want.as_bytes());
    let tree = repo.head().unwrap().peel_to_tree().unwrap();
    let id = tree.get_path(Path::new(NOTE)).unwrap().id();
    assert_eq!(repo.find_blob(id).unwrap().content(), want.as_bytes());
    assert!(repo.statuses(None).unwrap().is_empty());
}

fn check_denial(err: git2::Error) {
    let reason = "failed to parse supported auth schemes";
    let challenge = cfg!(windows)
        && err.code() == git2::ErrorCode::GenericError
        && err.class() == git2::ErrorClass::Os
        && (err.message() == reason || err.message().strip_prefix(reason).is_some_and(|s| s.starts_with(':')));
    println!("REJECT CREDENTIAL {:?} {:?} WinHTTP-challenge={challenge}", err.code(), err.class());
    assert!(err.code() == git2::ErrorCode::Auth || challenge);
}

fn run() -> Result<(), git2::Error> {
    let args: Vec<_> = std::env::args().collect();
    let mode = args[1].as_str();
    let url = &args[2];
    let ssh = url.starts_with("ssh://git@127.0.0.1:");
    assert!(ssh || url.starts_with("https://127.0.0.1:"));
    #[cfg(target_os = "ios")]
    let secret = {
        // simctl spawn need not inherit the launcher working directory or stdin.
        std::env::set_current_dir(&args[args.len() - 2]).expect("fixture workspace");
        fs::read_to_string(args.last().unwrap()).expect("fixture input")
    };
    #[cfg(not(target_os = "ios"))]
    let secret = io::read_to_string(io::stdin()).unwrap();
    let pin = fs::read(&args[3]).unwrap();
    let trusted = std::cell::Cell::new(false);
    let mut credential = Some(secret);
    let mut callbacks = git2::RemoteCallbacks::new();
    callbacks.certificate_check(|cert, host| {
        let matched = if ssh {
            cert.as_hostkey().and_then(|key| key.hash_sha256())
                .is_some_and(|hash| hash.as_slice() == pin.as_slice())
        } else {
            cert.as_x509().is_some_and(|x| x.data() == pin)
        };
        println!("Peer key match={matched} loopback={}", host == "127.0.0.1");
        if host != "127.0.0.1" || !matched {
            let class = if ssh { git2::ErrorClass::Ssh } else { git2::ErrorClass::Ssl };
            return Err(git2::Error::new(git2::ErrorCode::Certificate, class, "fixture pin"));
        }
        trusted.set(true);
        Ok(git2::CertificateCheckStatus::CertificateOk)
    });
    callbacks.credentials(|endpoint, user, allowed| {
        assert_eq!(endpoint, url);
        if ssh {
            assert!(trusted.get(), "SSH credential requested before pin check");
            assert_eq!(user, Some("git"));
            assert!(allowed.contains(git2::CredentialType::SSH_MEMORY));
            if let Some(passphrase) = credential.take() {
                let pem = fs::read_to_string(&args[4]).expect("read disposable key");
                println!("Checking in-memory key without a public-key file");
                return git2::Cred::ssh_key_from_memory("git", None, &pem, Some(&passphrase));
            }
            return Err(git2::Error::new(git2::ErrorCode::Auth, git2::ErrorClass::Ssh, "fixture retry"));
        }
        if let Some(pat) = credential.take() {
            git2::Cred::userpass_plaintext("fixture", &pat)
        } else {
            Err(git2::Error::new(git2::ErrorCode::Auth, git2::ErrorClass::Http, "fixture retry"))
        }
    });
    if mode == "clone" || mode == "wrong-pin" {
        let mut options = FetchOptions::new();
        options.remote_callbacks(callbacks).follow_redirects(RemoteRedirect::None);
        let result = RepoBuilder::new().fetch_options(options).clone(url.as_str(), Path::new("."));
        if mode == "wrong-pin" {
            let err = result.err().expect("wrong pin accepted");
            println!("REJECT PIN {:?} {:?}", err.code(), err.class());
            assert_eq!(err.code(), git2::ErrorCode::Certificate);
            assert!(!Path::new(NOTE).exists());
        } else {
            check(&result?, "初稿");
        }
    } else {
        let repo = Repository::open(".")?;
        if mode == "switch-ssh" || mode == "switch-https" {
            assert_eq!(ssh, mode == "switch-ssh");
            let local = repo.refname_to_id(MAIN)?;
            let previous = if ssh { "https://127.0.0.1:" } else { "ssh://git@127.0.0.1:" };
            assert!(repo.find_remote("origin")?.url().unwrap().starts_with(previous));
            repo.remote_set_url("origin", url)?;
            assert_eq!(local, repo.refname_to_id(MAIN)?);
        }
        let mut origin = repo.find_remote("origin")?;
        assert_eq!(origin.url(), Some(url.as_str()));
        if mode == "switch-https" {
            check(&repo, "本機");
            let local = repo.refname_to_id(MAIN)?;
            let mut options = FetchOptions::new();
            options.remote_callbacks(callbacks).follow_redirects(RemoteRedirect::None);
            origin.fetch(&["+refs/heads/main:refs/remotes/origin/main"], Some(&mut options), None)?;
            assert_eq!(repo.refname_to_id(TRACK)?, local);
            assert_eq!(repo.refname_to_id(MAIN)?, local);
            check(&repo, "本機");
        } else if mode == "pull" || mode == "switch-ssh" {
            check(&repo, "初稿");
            let mut options = FetchOptions::new();
            options.remote_callbacks(callbacks).follow_redirects(RemoteRedirect::None);
            origin.fetch(&["+refs/heads/main:refs/remotes/origin/main"], Some(&mut options), None)?;
            let tip = repo.refname_to_id(TRACK)?;
            assert_eq!(repo.graph_ahead_behind(repo.refname_to_id(MAIN)?, tip)?, (0, 1));
            repo.checkout_tree(&repo.find_object(tip, None)?, None)?;
            repo.find_reference(MAIN)?.set_target(tip, "fast forward")?;
            check(&repo, "更新");
            fs::write(NOTE, note("本機")).unwrap();
            let mut index = repo.index()?;
            index.add_path(Path::new(NOTE))?;
            index.write()?;
            let sig = Signature::now("Fixture", "fixture@example.org")?;
            let tree = repo.find_tree(index.write_tree()?)?;
            repo.commit(Some("HEAD"), &sig, &sig, "local", &tree, &[&repo.find_commit(tip)?])?;
            check(&repo, "本機");
        } else if mode == "revoked-fetch" {
            check(&repo, "本機");
            let local = repo.refname_to_id(MAIN)?;
            let before = repo.refname_to_id(TRACK)?;
            let mut options = FetchOptions::new();
            options.remote_callbacks(callbacks).follow_redirects(RemoteRedirect::None);
            let result = origin.fetch(&["+refs/heads/main:refs/remotes/origin/main"], Some(&mut options), None);
            check_denial(result.expect_err("revoked credential allowed a fetch"));
            assert_eq!(repo.refname_to_id(MAIN)?, local);
            assert_eq!(repo.refname_to_id(TRACK)?, before);
            check(&repo, "本機");
        } else {
            check(&repo, "本機");
            let local = repo.refname_to_id(MAIN)?;
            let before = repo.refname_to_id(TRACK)?;
            assert_eq!(repo.graph_ahead_behind(local, before)?, (1, 0));
            let mut callbacks = callbacks;
            callbacks.push_update_reference(|_, status| {
                if status.is_some() { Err(git2::Error::from_str("ref denied")) } else { Ok(()) }
            });
            let mut options = PushOptions::new();
            options.remote_callbacks(callbacks).follow_redirects(RemoteRedirect::None);
            let result = origin.push(&["refs/heads/main:refs/heads/main"], Some(&mut options));
            if mode == "revoked" {
                let err = result.expect_err("revoked credential allowed a push");
                check_denial(err);
                assert_eq!(repo.refname_to_id(TRACK)?, before);
            } else {
                assert_eq!(mode, "push");
                result?;
            }
            assert_eq!(repo.refname_to_id(MAIN)?, local);
            check(&repo, "本機");
        }
    }
    if ssh {
        assert_eq!(trusted.get(), mode != "wrong-pin");
        assert_eq!(credential.is_some(), mode == "wrong-pin");
    }
    println!("PASS {mode}");
    Ok(())
}

fn main() {
    if let Err(err) = run() {
        eprintln!("git2 error {:?} {:?}", err.code(), err.class());
        std::process::exit(1);
    }
}
