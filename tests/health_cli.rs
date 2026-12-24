//! Exercise the real binary. All fixtures are authored here; never open a user's catalog.
use athena_mod_knowledge::{Observation, Store};
use serde_json::{Value, json};
use std::{
    fs, io,
    path::PathBuf,
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

const CLI: &str = env!("CARGO_BIN_EXE_query_health");
const CANARY: &str = "not-for-output";
const CONTEXT: &str = "loader α; quoted \"scope\"";
static NEXT_FIXTURE: AtomicU64 = AtomicU64::new(0);

struct Fixture(PathBuf);

impl Fixture {
    fn new() -> Self {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        Self::new_at(nonce)
    }

    fn new_at(nonce: u128) -> Self {
        Self::allocate_at(nonce, || NEXT_FIXTURE.fetch_add(1, Ordering::Relaxed))
    }

    fn allocate_at(nonce: u128, mut next_sequence: impl FnMut() -> u64) -> Self {
        // Parallel tests can observe the same coarse Windows clock tick.
        // Allocate a separate directory atomically; never reuse or remove
        // another fixture's existing directory.
        for _ in 0..32 {
            let sequence = next_sequence();
            let dir = std::env::temp_dir().join(format!(
                "{CANARY} health {} {nonce} {sequence}",
                std::process::id()
            ));
            match fs::create_dir(&dir) {
                Ok(()) => return Self(dir.join("catalog α.sqlite")),
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(error) => panic!("failed to create isolated health fixture: {error}"),
            }
        }
        panic!("could not allocate isolated health fixture after 32 attempts")
    }

    fn run(&self, structured: bool, scope: &[&str]) -> Output {
        let mut command = Command::new(CLI);
        if structured {
            command.arg("--json");
        }
        command.arg(&self.0).args(scope).output().unwrap()
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        if self.0.exists() {
            fs::remove_file(&self.0).unwrap();
        }
        // Fail if even one unexpected sidecar was left behind; don't recursively delete.
        fs::remove_dir(self.0.parent().unwrap()).unwrap();
    }
}

fn success(out: &Output) -> Value {
    assert!(out.status.success() && out.stderr.is_empty());
    serde_json::from_slice(&out.stdout).unwrap()
}

fn refused(out: Output, exit: i32, code: &str) -> Value {
    assert_eq!(out.status.code(), Some(exit));
    assert!(out.stdout.is_empty());
    assert!(!String::from_utf8_lossy(&out.stderr).contains(CANARY));
    let body: Value = serde_json::from_slice(&out.stderr).unwrap();
    assert_eq!(body["error"]["code"], code);
    assert!(!body["error"]["message"].as_str().unwrap().is_empty());
    body
}

#[test]
fn concurrent_fixtures_are_unique_on_the_same_clock_tick() {
    use std::{collections::HashSet, sync::Barrier, thread};
    let barrier = Barrier::new(16);
    let fixtures = thread::scope(|scope| {
        let workers: Vec<_> = (0..16)
            .map(|_| {
                let barrier = &barrier;
                scope.spawn(move || {
                    barrier.wait();
                    Fixture::new_at(0)
                })
            })
            .collect();
        workers
            .into_iter()
            .map(|w| w.join().unwrap())
            .collect::<Vec<_>>()
    });
    let directories: HashSet<_> = fixtures.iter().map(|f| f.0.parent().unwrap()).collect();
    assert_eq!(directories.len(), fixtures.len());
    assert!(directories.iter().all(|dir| dir.is_dir()));
}

#[test]
fn fixture_collision_retries_without_touching_the_existing_directory() {
    let existing = Fixture::new_at(1);
    fs::write(&existing.0, b"existing fixture bytes").unwrap();
    let sequence: u64 = existing
        .0
        .parent()
        .unwrap()
        .file_name()
        .unwrap()
        .to_str()
        .unwrap()
        .split_whitespace()
        .last()
        .unwrap()
        .parse()
        .unwrap();
    let mut first_attempt = true;
    let fresh = Fixture::allocate_at(1, || {
        if std::mem::take(&mut first_attempt) {
            sequence
        } else {
            NEXT_FIXTURE.fetch_add(1, Ordering::Relaxed)
        }
    });
    assert_ne!(fresh.0.parent(), existing.0.parent());
    assert_eq!(fs::read(&existing.0).unwrap(), b"existing fixture bytes");
    assert!(!fresh.0.exists());
}

#[test]
fn discover_without_database_or_profile() {
    for opts in [["--json", "--help"], ["--help", "--json"]] {
        let help = success(&Command::new(CLI).args(opts).output().unwrap());
        assert!(help["usage"].as_str().unwrap().contains("RUNTIME_CONTEXT"));
    }
    let version = success(
        &Command::new(CLI)
            .args(["--version", "--json"])
            .output()
            .unwrap(),
    );
    assert_eq!(
        version,
        json!({"name":"query_health","version":env!("CARGO_PKG_VERSION")})
    );
    for flag in ["--help", "--version"] {
        let out = Command::new(CLI).arg(flag).output().unwrap();
        assert!(out.status.success() && out.stderr.is_empty());
        assert!(
            String::from_utf8(out.stdout)
                .unwrap()
                .contains("query_health")
        );
    }
}

#[test]
fn no_creation_or_argument_echo_on_errors() {
    let fixture = Fixture::new();
    let args = [CANARY, "build", "1", "runtime", "1", "0"];
    refused(fixture.run(true, &args), 1, "database");
    let plain = fixture.run(false, &args);
    assert_eq!(plain.status.code(), Some(1));
    assert!(plain.stdout.is_empty() && !String::from_utf8_lossy(&plain.stderr).contains(CANARY));
    for short in 0..args.len() {
        refused(fixture.run(true, &args[..short]), 2, "usage");
    }
    for invalid in ["-1", "18446744073709551616", CANARY] {
        let mut invalid_args = args;
        invalid_args[4] = invalid;
        refused(fixture.run(true, &invalid_args), 2, "freshness");
        invalid_args[4] = "1";
        invalid_args[5] = invalid;
        refused(fixture.run(true, &invalid_args), 2, "freshness");
    }
    assert!(!fixture.0.exists());
}

#[test]
fn failed_read_does_not_migrate_or_report_sqlite_internals() {
    let fixture = Fixture::new();
    let args = [CANARY, "build", "1", "runtime", "1", "0"];
    for (schema, code) in [(99, "database"), (1, "query")] {
        let db = rusqlite::Connection::open(&fixture.0).unwrap();
        db.pragma_update(None, "user_version", schema).unwrap();
        drop(db);
        let before = fs::read(&fixture.0).unwrap();
        let body = refused(fixture.run(true, &args), 1, code);
        assert!(!body.to_string().contains("observations"));
        assert_eq!(fs::read(&fixture.0).unwrap(), before);
    }
}

#[test]
fn backend_parity_exact_as_of_unknown_conflict_stale_and_policy_withdrawal() {
    let fixture = Fixture::new();
    let mut db = Store::open(&fixture.0).unwrap();
    db.register_game("fixture", "Fixture").unwrap();
    db.register_entity("example:mod", "fixture", "mod", "Fixture")
        .unwrap();
    db.set_source_policy("example", "https://example.org/policy", true, true, "v1")
        .unwrap();
    let row = |id: &str, assertion: &str, observed_unix: i64| Observation {
        id: id.into(),
        entity_id: "example:mod".into(),
        source_id: "example".into(),
        source_url: format!("https://example.org/{id}"),
        predicate: "health_claim_v1".into(),
        value: json!({"assertion":assertion,"authority":"community_report","lineage":"same",
            "status":"active","context":CONTEXT,"reported_unix":1})
        .to_string(),
        observed_unix,
        applicable_build: "build".into(),
        mod_version: "1".into(),
        completeness: "partial".into(),
        policy_revision: "v1".into(),
    };
    db.import_health_claims(&[row("a", "warning", 2), row("b", "works", 3)])
        .unwrap();
    let before = fs::read(&fixture.0).unwrap();
    for (context, now, state) in [
        (CONTEXT, "1", "unknown"),
        (CONTEXT, "2", "partial_evidence"),
        (CONTEXT, "3", "conflicting"),
        (CONTEXT, "30", "stale"),
        ("other", "3", "unknown"),
    ] {
        let args = ["example:mod", "build", "1", context, now, "5"];
        let structured = fixture.run(true, &args);
        let report = success(&structured);
        assert_eq!(report["state"], state);
        assert_eq!(report["compatibility_verdict"], "not_determined");
        let native = db
            .health_report(args[0], args[1], args[2], context, now.parse().unwrap(), 5)
            .unwrap();
        assert_eq!(report, native);
        assert_eq!(
            structured.stdout,
            format!("{}\n", serde_json::to_string_pretty(&native).unwrap()).as_bytes()
        );
        let plain = fixture.run(false, &args);
        assert_eq!(success(&plain), report);
        assert_eq!(plain.stdout, structured.stdout);
    }
    for (index, field) in [
        (1, "game build"),
        (2, "mod version"),
        (3, "runtime context"),
    ] {
        let mut args = [CANARY, "build", "1", CONTEXT, "3", "5"];
        args[index] = " UnKnOwN ";
        let body = refused(fixture.run(true, &args), 2, "scope");
        assert!(body["error"]["message"].as_str().unwrap().contains(field));
    }
    assert_eq!(fs::read(&fixture.0).unwrap(), before);
    db.set_source_policy("example", "https://example.org/policy", true, false, "v2")
        .unwrap();
    let out = fixture.run(true, &["example:mod", "build", "1", CONTEXT, "3", "5"]);
    assert_eq!(success(&out)["state"], "unknown");
}
