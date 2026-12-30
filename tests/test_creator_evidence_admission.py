"""Process-level package admission tests for exact public Modrinth creator links."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CreatorEvidenceAdmission(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory(prefix="modding-creator-"))
        self.root = Path(self.temp)
        for name in ("tools", "data", "config"):
            shutil.copytree(ROOT / name, self.root / name, ignore=shutil.ignore_patterns("__pycache__"))
        self.live = self.root / "data/live/modrinth-current.json"
        self.bundle = self.root / "data/reviewed-bundle.json"
        self.before = self.bundle.read_bytes()
        self.source = json.loads(self.live.read_bytes())

    def build(self, data, *flags):
        self.live.write_text(json.dumps(data), encoding="utf-8")
        return subprocess.run(
            [sys.executable, "-B", *flags, str(self.root / "tools/build_reviewed_bundle.py")],
            cwd=self.root, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            capture_output=True, text=True, timeout=15,
        )

    def test_real_reviewed_bundle_bytes_are_preserved(self):
        run = self.build(self.source)
        self.assertEqual(run.returncode, 0, run.stderr)
        # Git may check out the tracked JSON with CRLF on Windows. The
        # generator's canonical UTF-8 output always uses LF.
        expected = self.before.replace(b"\r\n", b"\n")
        self.assertEqual(self.bundle.read_bytes(), expected)
        # Generated bundle uses compact, deterministic UTF-8 JSON; no facts or
        # string whitespace may be lost by formatting the outer JSON.
        payload = json.loads(expected)
        canonical = (json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
        self.assertEqual(expected, canonical)

    def test_same_creator_can_have_separately_scoped_projects(self):
        data = copy.deepcopy(self.source)
        first = data["creator_memberships"][0]
        other = next(p for p in data["projects"] if p["id"] != first["project_id"])
        second = {**first, "project_id": other["id"], "team_id": other["team"],
                  "observed_unix": other["observed_unix"], "observed_at": other["observed_at"],
                  "source_url_api": f"https://api.modrinth.com/v2/team/{other['team']}/members"}
        data["creator_memberships"] = [first, second]
        run = self.build(data)
        self.assertEqual(run.returncode, 0, run.stderr)
        memberships = [row for row in json.loads(self.bundle.read_bytes())["observations"]
                       if row["predicate"] == "provider_claim.team_membership"]
        self.assertEqual({r["entity_id"] for r in memberships}, {f"modrinth:creator:{first['id']}"})
        self.assertEqual(len(memberships), 2)
        self.assertEqual({json.loads(r["value"])["project_id"] for r in memberships},
                         {first["project_id"], other["id"]})

    def test_consistent_but_unapproved_project_is_not_published(self):
        data = copy.deepcopy(self.source)
        link = data["creator_memberships"][0]
        old = next(p for p in data["projects"] if p["id"] == link["project_id"])
        data["projects"].append({**old, "id": "unseen01",
                                 "source_url_api": "https://api.modrinth.com/v2/project/unseen01"})
        data["creator_memberships"].append({**link, "project_id": "unseen01"})
        run = self.build(data)
        self.assertNotEqual(run.returncode, 0, "novel project silently expanded publication scope")
        self.assertIn("Unverified Modrinth creator membership in reviewed projection", run.stderr)
        self.assertEqual(self.bundle.read_bytes(), self.before)

    def test_false_creator_project_links_are_refused_before_overwriting_last_good(self):
        link = self.source["creator_memberships"][0]
        different = next(p for p in self.source["projects"] if p["team"] != link["team_id"])
        cases = {
            "unobserved project": {"project_id": "unseen01"},
            "wrong existing project": {"project_id": different["id"]},
            "wrong team": {"team_id": different["team"]},
            "wrong route": {"source_url_api": f"https://api.modrinth.com/v2/team/{different['team']}/members"},
            "wrong profile": {"profile_url": "https://modrinth.com/user/other001"},
            "wrong account ID shape": {"id": "bad:id"},
            "different observation seconds": {"observed_unix": link["observed_unix"] + 1},
            "different exact observation time": {"observed_at": "2000-01-01T00:00:00+00:00"},
        }
        for name, change in cases.items():
            with self.subTest(case=name):
                data = copy.deepcopy(self.source)
                data["creator_memberships"][0].update(change)
                self.bundle.write_bytes(self.before)
                run = self.build(data, "-O")
                self.assertNotEqual(run.returncode, 0, "unverified edge packaged")
                self.assertIn("Unverified Modrinth creator membership in reviewed projection", run.stderr)
                self.assertEqual(self.bundle.read_bytes(), self.before)

    def test_duplicate_membership_stops_even_with_asserts_disabled(self):
        data = copy.deepcopy(self.source)
        duplicate = copy.deepcopy(data["creator_memberships"][0])
        duplicate["role"] = "PRIVATE-FIXTURE-MARKER"
        data["creator_memberships"].append(duplicate)
        run = self.build(data, "-O")
        self.assertNotEqual(run.returncode, 0, "ambiguous edge packaged")
        self.assertIn("Duplicate Modrinth creator membership in reviewed projection", run.stderr)
        self.assertNotIn("PRIVATE-FIXTURE-MARKER", run.stderr)
        self.assertEqual(self.bundle.read_bytes(), self.before)


if __name__ == "__main__":
    unittest.main()
