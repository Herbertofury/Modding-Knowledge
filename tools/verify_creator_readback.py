"""Exercise the native project-creator CLI against the checked-in package."""
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    engine = Path(sys.argv[1]).resolve(strict=True)
    root = Path(__file__).resolve().parent.parent
    archive = root / "artifacts/modding-knowledge-latest.sqlite.gz"
    manifest = json.loads((root / "artifacts/latest-validation.json").read_bytes())
    live = json.loads((root / "data/live/modrinth-current.json").read_bytes())
    packed = archive.read_bytes()
    require(sha(packed) == manifest["compressed_sha256"], "Packaged archive digest mismatch")
    raw = gzip.decompress(packed)
    require(sha(raw) == manifest["snapshot_sha256"], "Packaged SQLite digest mismatch")
    projects = {row["id"]: row["observed_unix"] for row in live["projects"]}
    memberships = {project: [] for project in projects}
    for row in live["creator_memberships"]:
        memberships[row["project_id"]].append((
            f'modrinth:creator:{row["id"]}', row["team_id"], row["profile_url"],
            row["source_url_api"], row["observed_unix"], row["role"], live["policy_revision"],
        ))

    with tempfile.TemporaryDirectory(prefix="modding-knowledge-creator-") as workdir:
        database = Path(workdir) / "published.sqlite"
        database.write_bytes(raw)
        missing = next(f"Z{i:07d}" for i in range(len(projects) + 1) if f"Z{i:07d}" not in projects)
        for project in [*projects, missing]:
            identifier = f"modrinth:project:{project}"
            completed = subprocess.run(
                [engine, database, identifier, "--modrinth-project-creators"],
                capture_output=True, check=True, timeout=15,
            )
            report = json.loads(completed.stdout)
            expected = memberships.get(project, [])
            actual = []
            for row in report["members"]:
                require(row["completeness"] == "partial", f"Unqualified completeness: {identifier}")
                require(row["observed_unix"] == projects.get(project), f"Observation mismatch: {identifier}")
                actual.append(tuple(row[key] for key in (
                    "account_id", "team_id", "profile_url", "source_url",
                    "observed_unix", "role", "policy_revision",
                )))
            require(report["project_id"] == identifier, f"Wrong identity: {identifier}")
            require(report["coverage"] == ("partial" if expected else "unknown"), f"Wrong coverage: {identifier}")
            require(sorted(actual) == sorted(expected), f"Creator evidence mismatch: {identifier}")
        require(sha(database.read_bytes()) == sha(raw), "CLI changed the extracted SQLite")
        require(list(Path(workdir).iterdir()) == [database], "CLI left SQLite side files")
    require(sha(archive.read_bytes()) == sha(packed), "CLI changed the packaged archive")
    print(f"Verified {len(projects)} published Modrinth projects, "
          f"{sum(map(len, memberships.values()))} creator records and one missing project")


if __name__ == "__main__":
    main()
