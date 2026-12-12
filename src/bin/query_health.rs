// Read-only JSON consumer for attributable, exact-scope health evidence.
use athena_mod_knowledge::{Store, health::HealthQueryError};
use serde_json::json;
use std::{
    env,
    ffi::OsString,
    io::{self, Write},
    process::ExitCode,
};

const USAGE: &str = "query_health [--json] DB ENTITY GAME_BUILD MOD_VERSION RUNTIME_CONTEXT NOW_UNIX MAX_AGE_SECONDS";
const VERSION: &str = env!("CARGO_PKG_VERSION");
const HELP: &str = "Read a reviewed SQLite snapshot without creating or migrating it. Supply exact scopes and nonnegative seconds. A report is evidence, not a compatibility verdict.";

struct Failure(u8, &'static str, String);

fn query(args: &[OsString], structured: bool) -> Result<String, Failure> {
    if let [flag] = args {
        if flag == "--help" || flag == "-h" {
            return Ok(if structured {
                json!({"usage":USAGE,"description":HELP,"output":"health report on stdout; structured errors on stderr",
                       "exit":{"0":"success","1":"database, evidence limit or output error","2":"invalid input"}}).to_string()
            } else {
                format!(
                    "{HELP}\nUsage: {USAGE}\n--json  Structured errors on stderr; successful reports are always JSON.\n--version  Print the package version."
                )
            });
        }
        if flag == "--version" || flag == "-V" {
            return Ok(if structured {
                json!({"name":"query_health","version":VERSION}).to_string()
            } else {
                format!("query_health {VERSION}")
            });
        }
    }

    let [db, entity, build, version, context, now, age] = args else {
        return Err(Failure(2, "usage", format!("Usage: {USAGE}")));
    };
    fn text(arg: &OsString) -> Result<&str, Failure> {
        arg.to_str()
            .ok_or_else(|| Failure(2, "encoding", "Expected Unicode arguments".into()))
    }
    let seconds = |arg: &OsString| {
        text(arg)?
            .parse::<i64>()
            .ok()
            .filter(|value| *value >= 0)
            .ok_or_else(|| Failure(2, "freshness", "Use nonnegative integer seconds".into()))
    };
    let (entity, build, version, context) =
        (text(entity)?, text(build)?, text(version)?, text(context)?);
    let (now, age) = (seconds(now)?, seconds(age)?);
    let store = Store::open_read_only(db).map_err(|_| {
        Failure(
            1,
            "database",
            "Cannot open a supported read-only snapshot; check the path, schema and permissions"
                .into(),
        )
    })?;
    let report = store
        .health_report(entity, build, version, context, now, age)
        .map_err(|err| {
            // Never echo arbitrary SQLite, path, parser or user-supplied diagnostics.
            match err.downcast_ref::<HealthQueryError>() {
                Some(e @ HealthQueryError::ExactScope(_)) => Failure(2, "scope", e.to_string()),
                Some(e @ HealthQueryError::Freshness) => Failure(2, "freshness", e.to_string()),
                Some(e) => Failure(1, "evidence_limit", e.to_string()),
                None => Failure(
                    1,
                    "query",
                    "Cannot read health evidence; verify the snapshot".into(),
                ),
            }
        })?;
    serde_json::to_string_pretty(&report)
        .map_err(|_| Failure(1, "output", "Cannot serialize the report".into()))
}

fn main() -> ExitCode {
    let args: Vec<_> = env::args_os().skip(1).collect();
    let (structured, args) = match args.as_slice() {
        [flag, rest @ ..] if flag == "--json" => (true, rest),
        [first, flag]
            if flag == "--json"
                && ["-h", "--help", "-V", "--version"]
                    .iter()
                    .any(|v| first == *v) =>
        {
            (true, &args[..1])
        }
        _ => (false, args.as_slice()),
    };
    let failure = match query(args, structured) {
        Ok(out) if writeln!(io::stdout().lock(), "{out}").is_ok() => return ExitCode::SUCCESS,
        Ok(_) => Failure(1, "output", "Cannot write the report".into()),
        Err(err) => err,
    };
    let Failure(status, code, message) = failure;
    if structured {
        let body = json!({"error":{"code":code,"message":message}});
        let _ = writeln!(io::stderr().lock(), "{body}");
        ExitCode::from(status)
    } else {
        // Historical example callers expect exit 1 on any error.
        let _ = writeln!(io::stderr().lock(), "Error: {message}");
        ExitCode::FAILURE
    }
}
